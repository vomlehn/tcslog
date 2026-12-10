"""Python 3 interface to tcslog, the TCS Onboard Log, a segmented telemetry
log for on-vehicle logging in adverse conditions.

This module presents the same interface as the Rust crate and the C/C++
binding, through :mod:`ctypes` over ``libtcslogc``, the shared library
``tcslogc`` builds. It has no dependencies beyond the standard library
and is not compiled: it calls the very functions a C or C++ program
calls, so a log written from any of the three languages reads in the
other two.

Names follow the Rust crate. Records are written with :class:`LogWrite`
and read with :class:`LogRead`; failures are raised as subclasses of
:class:`LogError`, one per variant of the Rust ``LogError`` and of the C
``TcslogStatus``, carrying what the variant carries. As in Rust,
:class:`Eof`, :class:`SessionEnd`, :class:`ReadTruncated` and
:class:`ReadOverflow` are news about the telemetry rather than failures,
and a read loop continues past all but the first.

Allocation
----------
The library underneath allocates nothing to write or read a record, and
this module keeps to that as far as Python allows:

* :meth:`LogRead.read` places a record in a buffer the caller owns and
  reuses, rather than returning a new ``bytes``.
* Each handle keeps the out-parameters it hands to C for its whole life,
  rather than making them per call.
* The ctypes view of the caller's buffer is made the first time a buffer
  is passed and kept until a different one is, so reading into, or
  writing from, the same buffer again makes no new view. While a handle
  holds that view the buffer cannot be resized, which is what keeps the
  address C was given valid; :meth:`LogRead.close` and
  :meth:`LogWrite.close` release it.
* ``bytes`` passed to :meth:`LogWrite.write` go to C in place.

What remains is unavoidable in Python, and is documented here as the
rest of tcslog documents its exceptions:

* Every value a call returns is a Python object: the
  :class:`ReadResult` a read returns, the integers in it, and the integer
  a write returns. CPython allocates these, there being no way to return
  a value without an object to hold it.
* Every exception is an object, so each :class:`Eof`,
  :class:`SessionEnd`, :class:`ReadTruncated` or :class:`ReadOverflow`
  allocates one. These arrive once per session, loss, or log rather
  than once per record.
* A read-only buffer other than ``bytes``, such as a ``memoryview`` of
  one, is copied before a write, since C must be given a stable address
  and ctypes can take one only from ``bytes`` or a writable buffer.
* Calling a :class:`WriteCallbacks` method from C makes the Python
  objects its arguments need: the path ``send`` is given is a ``str``.
* Opening a handle allocates it, as it does in C/C++ and Rust, along
  with the ctypes callback objects for the methods the handler overrides.
* :meth:`LogRead.iter`, whose records own their payloads, allocates a
  ``bytes`` per record and a 64 KiB buffer per iterator, as in Rust.
* :meth:`LogRead.take_opened_headers` returns a new list, as Rust's
  returns a ``Vec``; the headers reach it through an array the reader
  made when it was opened. :func:`format_timestamp` and ``str`` of a
  :class:`SegId` return a new ``str``.

The library is found by looking, in order, at the ``TCSLOG_LIB``
environment variable, which names the file; beside this module; in the
``lib`` directory of the tree ``make install`` put this module in, three
directories up as ``libtcslogc.so.1``; on the system loader's search
path, which ``LD_LIBRARY_PATH`` extends; and in ``target/release`` then
``target/debug`` of the repository this module sits in.
"""

import ctypes
import ctypes.util
import dataclasses
import enum
import os
import sys
from pathlib import Path
from types import TracebackType
from typing import (
    Any,
    ClassVar,
    Dict,
    Iterator,
    List,
    NamedTuple,
    Optional,
    Tuple,
    Type,
    Union,
)

__all__ = [
    "BufferTooSmall",
    "ClockError",
    "Eof",
    "FixedLenMismatch",
    "Format",
    "FormatTag",
    "InvalidFormat",
    "InvalidHeader",
    "InvalidPathname",
    "IoError",
    "LogError",
    "LogRead",
    "LogWrite",
    "Meta",
    "NoSegmentFiles",
    "NotUtf8",
    "NullArgument",
    "Panic",
    "NameTooLong",
    "PREFIX_SUFFIX_MAX_CHARS",
    "PathDelimiterNotAllowed",
    "PayloadTooLarge",
    "ReadOverflow",
    "ReadResult",
    "ReadTruncated",
    "RECORD_COUNT_MAX",
    "Record",
    "RecordMeta",
    "SEG_ID_STR_LEN",
    "SegId",
    "SegmentHeader",
    "TIMESTAMP_STR_LEN",
    "SegSizeTooSmall",
    "SessionEnd",
    "Status",
    "TimerResolutionZero",
    "TimestampOverflow",
    "VersionMismatch",
    "WriteCallbacks",
    "format_timestamp",
    "format_version",
    "segment_file_header_len",
    "status_str",
]

# Size of the buffer LogRead.iter reads into, as in the Rust crate.
_ITER_BUF_LEN = 64 * 1024

# The name the library is installed under on an ELF platform, which is
# its soname, set by tcslogc/build.rs: `make install` puts this module
# in lib/python3/site-packages/tcslog/ and the library in lib/ of the
# same tree. `make check` holds the 1 to tcslogc/abi-version, the ABI
# version this module is written against.
_INSTALLED_NAME = "libtcslogc.so.1"


def _lib_name() -> str:
    """Names the shared library tcslogc builds on this platform.

    Returns:
        Its file name: ``libtcslogc.dylib`` on macOS, ``tcslogc.dll``
        on Windows and ``libtcslogc.so`` elsewhere.

    """
    if sys.platform == "darwin":
        return "libtcslogc.dylib"
    if sys.platform == "win32":
        return "tcslogc.dll"
    return "libtcslogc.so"


def _load() -> ctypes.CDLL:
    """Loads the shared library, from the first place that has it.

    Looks in turn at the path in ``TCSLOG_LIB``, beside this module, in
    the ``lib`` directory of the installed tree this module is in,
    wherever the loader finds ``libtcslogc.so.1`` or ``tcslogc``, and in
    the release and then the debug build directory of the repository
    this module is in.

    Returns:
        The loaded library.

    Raises:
        OSError: If ``TCSLOG_LIB`` names a library that cannot be loaded,
                 or no place has it.

    """
    env = os.environ.get("TCSLOG_LIB")
    if env:
        return ctypes.CDLL(env)
    name = _lib_name()
    here = Path(__file__).resolve().parent
    beside = here / name
    if beside.exists():
        return ctypes.CDLL(str(beside))
    elf = sys.platform not in ("darwin", "win32")
    # lib/python3/site-packages/tcslog/__init__.py, so lib is three up.
    # Looked for before the loader's path, so that an installed package
    # takes the library installed with it rather than another one the
    # loader happens to find first.
    installed = here.parent.parent.parent / _INSTALLED_NAME
    if elf and installed.exists():
        return ctypes.CDLL(str(installed))
    if elf:
        try:
            return ctypes.CDLL(_INSTALLED_NAME)
        except OSError:
            pass
    try:
        return ctypes.CDLL(ctypes.util.find_library("tcslogc") or name)
    except OSError:
        pass
    # tcslog-py/tcslog/__init__.py, so the repository is two up.
    root = here.parent.parent
    for profile in ("release", "debug"):
        built = root / "target" / profile / name
        if built.exists():
            return ctypes.CDLL(str(built))
    raise OSError(
        f"cannot find {name}: build it with `cargo build -p tcslogc`, "
        "install it with `make install`, or name it in TCSLOG_LIB"
    )


_lib = _load()


class Status(enum.IntEnum):
    """What a call reported: the C ``TcslogStatus``, with the same values.

    Callers rarely see one of these directly, since every status but
    ``OK`` is raised as the :class:`LogError` subclass of the same name.
    """

    OK = 0
    EOF = 1
    SESSION_END = 2
    READ_TRUNCATED = 3
    READ_OVERFLOW = 4
    CLOCK_ERROR = 5
    FIXED_LEN_MISMATCH = 6
    INVALID_HEADER = 7
    INVALID_PATHNAME = 8
    IO_ERROR = 9
    NO_SEGMENT_FILES = 10
    PATH_DELIMITER_NOT_ALLOWED = 11
    PAYLOAD_TOO_LARGE = 12
    SEG_SIZE_TOO_SMALL = 13
    TIMER_RESOLUTION_ZERO = 14
    VERSION_MISMATCH = 15
    NULL_ARGUMENT = 16
    NOT_UTF8 = 17
    PANIC = 18
    INVALID_FORMAT = 19
    BUFFER_TOO_SMALL = 20
    NAME_TOO_LONG = 21
    TIMESTAMP_OVERFLOW = 22


class Meta(enum.IntEnum):
    """Which metadata a record carried: the Rust ``Meta`` and C ``TcslogMeta``.

    With ``VARIABLE_TS_RC`` the timestamp and record count are in the
    ``timestamp`` and ``record_count`` of the :class:`ReadResult` or
    :class:`Record`; with the other two those are zero.
    """

    FIXED = 0
    VARIABLE_SIMPLE = 1
    VARIABLE_TS_RC = 2


class FormatTag(enum.IntEnum):
    """The record layouts a log may use: the C ``TcslogFormat``."""

    FIXED = 0
    VARIABLE_SIMPLE = 1
    VARIABLE_TS_RC = 2


@dataclasses.dataclass(frozen=True)
class Format:
    """A log's record layout: the Rust ``Format``.

    Use :meth:`fixed` for fixed-length records, and the class attributes
    ``Format.VARIABLE_SIMPLE`` and ``Format.VARIABLE_TS_RC`` for the
    other two. ``tag`` is a :class:`FormatTag` value; another is refused
    as :class:`InvalidFormat` when a writer is opened.
    """

    tag: int
    fixed_len: int = 0

    VARIABLE_SIMPLE: ClassVar["Format"]
    VARIABLE_TS_RC: ClassVar["Format"]

    @classmethod
    def fixed(cls, n: int) -> "Format":
        """Every record holds exactly ``n`` payload bytes and no header."""
        return cls(FormatTag.FIXED, n)


# Assigned after the class, which cannot hold instances of itself while
# it is being defined.
Format.VARIABLE_SIMPLE = Format(FormatTag.VARIABLE_SIMPLE)
Format.VARIABLE_TS_RC = Format(FormatTag.VARIABLE_TS_RC)


class ReadResult(NamedTuple):
    """What one successful read produced: the Rust ``ReadResult``.

    ``n`` payload bytes were placed at the front of the caller's buffer.
    """

    n: int
    meta: Meta
    timestamp: int = 0
    record_count: int = 0


class Record(NamedTuple):
    """One record's payload with its metadata, as :meth:`LogRead.iter` yields.

    ``truncated`` is true when ``payload`` is the front of a record whose
    remainder was lost or did not fit the iterator's buffer, so that a
    partial record cannot be mistaken for a whole one.
    """

    meta: Meta
    payload: bytes
    truncated: bool
    timestamp: int = 0
    record_count: int = 0


class RecordMeta(NamedTuple):
    """A record's metadata: the Rust ``Meta`` and C ``TcslogRecordMeta``.

    What :meth:`LogWrite.last_meta` and :meth:`LogRead.last_meta` return.
    """

    meta: Meta
    timestamp: int = 0
    record_count: int = 0


# The lengths of the text forms, without a NUL: the C
# TCSLOG_SEG_ID_STR_LEN and TCSLOG_TIMESTAMP_STR_LEN, and the Rust
# SegId::STR_LEN and TIMESTAMP_STR_LEN.
SEG_ID_STR_LEN = 19
TIMESTAMP_STR_LEN = 30
# The largest record count a data header holds, as TCSLOG_RECORD_COUNT_MAX
# and the Rust RECORD_COUNT_MAX: the record after a session's last count
# begins a new session.
RECORD_COUNT_MAX = (1 << 48) - 1
# The most characters a prefix or a suffix may have, as the C
# TCSLOG_PREFIX_SUFFIX_MAX_CHARS and the Rust PREFIX_SUFFIX_MAX_CHARS.
PREFIX_SUFFIX_MAX_CHARS = 16


class SegId(int):
    """A segment file identifier: the Rust ``SegId``.

    An ``int`` whose ``str`` is the form that appears in a segment file's
    name, four dash-separated groups of four lower-case hexadecimal
    digits.
    """

    def __str__(self) -> str:
        buf = ctypes.create_string_buffer(SEG_ID_STR_LEN + 1)
        _raise(_seg_id_format(self, buf, len(buf)))
        return buf.value.decode()

    def __repr__(self) -> str:
        return f"SegId({str(self)!r})"

    @classmethod
    def parse(cls, text: str) -> "SegId":
        """Parses the form ``str`` gives, raising :class:`InvalidPathname`
        for text in any other form."""
        out = ctypes.c_uint64()
        _raise(_seg_id_parse(text.encode(), ctypes.byref(out)))
        return cls(out.value)


class SegmentHeader(NamedTuple):
    """The header that opens a segment file: the Rust ``SegmentHeader``
    and C ``TcslogSegmentHeader``."""

    segment_id: SegId
    session_id: SegId
    max_size: int
    remaining: int
    format: Format
    sequence: int


class LogError(Exception):
    """Base of every error tcslog raises: the Rust ``LogError``.

    ``status`` is the C ``TcslogStatus`` the error corresponds to.
    """

    status = Status.OK

    def __init__(self, *args: object) -> None:
        super().__init__(*args or (status_str(self.status),))


class ClockError(LogError):
    """The real-time clock does not read later than the UNIX epoch."""

    status = Status.CLOCK_ERROR


class Eof(LogError):
    """The log has no more records. Not a failure: it ends a read loop."""

    status = Status.EOF


class FixedLenMismatch(LogError):
    """A fixed-format payload is not the record length, or that length is 0."""

    status = Status.FIXED_LEN_MISMATCH


class InvalidHeader(LogError):
    """A segment file's header could not be read."""

    status = Status.INVALID_HEADER


class InvalidPathname(LogError):
    """The directory, prefix, or suffix cannot name a log."""

    status = Status.INVALID_PATHNAME


class IoError(LogError):
    """The operating system, or a callback, reported an error.

    When a :class:`WriteCallbacks` method raised, that exception is this
    one's ``__cause__``.
    """

    status = Status.IO_ERROR


class NoSegmentFiles(LogError):
    """The directory holds no segment file of this log."""

    status = Status.NO_SEGMENT_FILES


class PathDelimiterNotAllowed(LogError):
    """A prefix or suffix contains the path separator."""

    status = Status.PATH_DELIMITER_NOT_ALLOWED


class PayloadTooLarge(LogError):
    """The payload is larger than a record can hold."""

    status = Status.PAYLOAD_TOO_LARGE


class ReadOverflow(LogError):
    """The record was larger than the buffer.

    ``n`` bytes of real telemetry reached the front of the buffer, and
    ``result`` describes them as a :class:`ReadResult` would. The rest of
    the record was skipped, so the next read starts at the record after
    it.
    """

    status = Status.READ_OVERFLOW

    def __init__(self, result: ReadResult):
        super().__init__()
        self.result = result
        self.n = result.n


class ReadTruncated(LogError):
    """Telemetry was lost; read again to continue.

    ``n`` bytes recovered of a record cut short are at the front of the
    buffer, described by ``result``, and ``lost`` segment files were
    found missing.
    """

    status = Status.READ_TRUNCATED

    def __init__(self, result: ReadResult, lost: int):
        """Makes the exception for a truncated read.

        Args:
            result: What the read placed in the buffer.
            lost:   The number of segment files found missing.

        """
        super().__init__()
        self.result = result
        self.n = result.n
        self.lost = lost


class SegSizeTooSmall(LogError):
    """``seg_size_max`` leaves no room for a data record."""

    status = Status.SEG_SIZE_TOO_SMALL


class SessionEnd(LogError):
    """Writing stopped and started again here; read again to continue."""

    status = Status.SESSION_END


class TimerResolutionZero(LogError):
    """The library was built without ``TIMER_RESOLUTION``."""

    status = Status.TIMER_RESOLUTION_ZERO


class VersionMismatch(LogError):
    """A segment file was written by a version this build cannot read."""

    status = Status.VERSION_MISMATCH


class NullArgument(LogError):
    """A required argument was missing. Indicates a bug in this module."""

    status = Status.NULL_ARGUMENT


class NotUtf8(LogError):
    """A directory, prefix, or suffix is not valid UTF-8."""

    status = Status.NOT_UTF8


class Panic(LogError):
    """The library panicked; the handle it happened on is unusable."""

    status = Status.PANIC


class InvalidFormat(LogError):
    """The format tag is not one of the three formats."""

    status = Status.INVALID_FORMAT


class BufferTooSmall(LogError):
    """A buffer for text is too short for it. Indicates a bug in this module."""

    status = Status.BUFFER_TOO_SMALL


class NameTooLong(LogError):
    """A prefix or suffix is longer than :data:`PREFIX_SUFFIX_MAX_CHARS`."""

    status = Status.NAME_TOO_LONG


class TimestampOverflow(LogError):
    """The clock is past the last time a timestamp holds, in 2554."""

    status = Status.TIMESTAMP_OVERFLOW


_ERRORS: Dict[int, Type[LogError]] = {
    cls.status: cls
    for cls in (
        ClockError,
        Eof,
        FixedLenMismatch,
        InvalidHeader,
        InvalidPathname,
        IoError,
        NoSegmentFiles,
        PathDelimiterNotAllowed,
        PayloadTooLarge,
        SegSizeTooSmall,
        SessionEnd,
        TimerResolutionZero,
        VersionMismatch,
        NullArgument,
        NotUtf8,
        Panic,
        InvalidFormat,
        BufferTooSmall,
        NameTooLong,
        TimestampOverflow,
    )
}


class _CallbacksStruct(ctypes.Structure):
    pass


_SendFn = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p)
_RecordCompleteFn = ctypes.CFUNCTYPE(
    ctypes.c_int, ctypes.c_void_p, ctypes.c_int
)
_TimerResolutionAdjustedFn = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_uint64
)

_CallbacksStruct._fields_ = [
    ("send", _SendFn),
    ("record_complete", _RecordCompleteFn),
    ("timer_resolution_adjusted", _TimerResolutionAdjustedFn),
    ("ctx", ctypes.c_void_p),
]


class _ReadResultStruct(ctypes.Structure):
    _fields_ = [
        ("n", ctypes.c_uint32),
        ("meta", ctypes.c_int32),
        ("timestamp", ctypes.c_uint64),
        ("record_count", ctypes.c_uint64),
        ("lost", ctypes.c_uint64),
    ]

    def value(self) -> ReadResult:
        return ReadResult(
            self.n, Meta(self.meta), self.timestamp, self.record_count
        )


class _RecordMetaStruct(ctypes.Structure):
    _fields_ = [
        ("meta", ctypes.c_int32),
        ("timestamp", ctypes.c_uint64),
        ("record_count", ctypes.c_uint64),
    ]

    def value(self) -> RecordMeta:
        return RecordMeta(Meta(self.meta), self.timestamp, self.record_count)


class _SegmentHeaderStruct(ctypes.Structure):
    _fields_ = [
        ("segment_id", ctypes.c_uint64),
        ("session_id", ctypes.c_uint64),
        ("remaining", ctypes.c_uint64),
        ("sequence", ctypes.c_uint64),
        ("max_size", ctypes.c_uint32),
        ("format_tag", ctypes.c_uint32),
        ("fixed_len", ctypes.c_uint32),
    ]

    def value(self) -> SegmentHeader:
        """Converts the structure C filled in to its Python form.

        Returns:
            The header, its identifiers as :class:`SegId` and its format
            as a :class:`Format`.

        """
        return SegmentHeader(
            SegId(self.segment_id),
            SegId(self.session_id),
            self.max_size,
            self.remaining,
            Format(FormatTag(self.format_tag), self.fixed_len),
            self.sequence,
        )


# How many headers LogRead.take_opened_headers drains per call into C.
_HEADER_CHUNK = 16

_P = ctypes.c_void_p
_Status = ctypes.c_int32


def _declare(name: str, restype: Any, *argtypes: Any) -> Any:
    """Gives a function of the library its C signature.

    Args:
        name:      The function's name in the library.
        restype:   The ctypes type it returns, or None for ``void``.
        *argtypes: The ctypes types of its parameters, in order.

    Returns:
        The function, ready to call.

    """
    f = getattr(_lib, name)
    f.restype = restype
    f.argtypes = argtypes
    return f


_format_version = _declare(
    "tcslog_format_version",
    None,
    ctypes.POINTER(ctypes.c_uint32),
    ctypes.POINTER(ctypes.c_uint32),
    ctypes.POINTER(ctypes.c_uint32),
)
_segment_file_header_len = _declare(
    "tcslog_segment_file_header_len", ctypes.c_uint32
)
_status_str = _declare("tcslog_status_str", ctypes.c_char_p, _Status)
_write_open = _declare(
    "tcslog_write_open",
    _Status,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_uint32,
    ctypes.c_uint32,
    ctypes.c_uint32,
    ctypes.POINTER(_CallbacksStruct),
    ctypes.POINTER(_P),
)
_write_record = _declare(
    "tcslog_write_record",
    _Status,
    _P,
    _P,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_uint32),
)
_write_flush = _declare("tcslog_write_flush", _Status, _P)
_write_clear = _declare("tcslog_write_clear", _Status, _P)
_write_timer_resolution = _declare(
    "tcslog_write_timer_resolution",
    _Status,
    _P,
    ctypes.POINTER(ctypes.c_uint64),
)
_write_close = _declare("tcslog_write_close", None, _P)
_read_open = _declare(
    "tcslog_read_open",
    _Status,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.POINTER(_P),
)
_read_record = _declare(
    "tcslog_read_record",
    _Status,
    _P,
    _P,
    ctypes.c_size_t,
    ctypes.POINTER(_ReadResultStruct),
)
_read_segments_opened = _declare(
    "tcslog_read_segments_opened", _Status, _P, ctypes.POINTER(ctypes.c_uint64)
)
_read_close = _declare("tcslog_read_close", None, _P)
_write_session_id = _declare(
    "tcslog_write_session_id", _Status, _P, ctypes.POINTER(ctypes.c_uint64)
)
_write_current_segment_id = _declare(
    "tcslog_write_current_segment_id",
    _Status,
    _P,
    ctypes.POINTER(ctypes.c_uint64),
)
_write_last_meta = _declare(
    "tcslog_write_last_meta", _Status, _P, ctypes.POINTER(_RecordMetaStruct)
)
_read_last_meta = _declare(
    "tcslog_read_last_meta", _Status, _P, ctypes.POINTER(_RecordMetaStruct)
)
_read_current_header = _declare(
    "tcslog_read_current_header",
    _Status,
    _P,
    ctypes.POINTER(_SegmentHeaderStruct),
    ctypes.POINTER(ctypes.c_int),
)
_read_collect_opened_headers = _declare(
    "tcslog_read_collect_opened_headers", _Status, _P, ctypes.c_int
)
_read_take_opened_headers = _declare(
    "tcslog_read_take_opened_headers",
    _Status,
    _P,
    ctypes.POINTER(_SegmentHeaderStruct),
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
)
_seg_id_format = _declare(
    "tcslog_seg_id_format",
    _Status,
    ctypes.c_uint64,
    ctypes.c_char_p,
    ctypes.c_size_t,
)
_seg_id_parse = _declare(
    "tcslog_seg_id_parse",
    _Status,
    ctypes.c_char_p,
    ctypes.POINTER(ctypes.c_uint64),
)
_format_timestamp = _declare(
    "tcslog_format_timestamp",
    _Status,
    ctypes.c_uint64,
    ctypes.c_char_p,
    ctypes.c_size_t,
)


def format_version() -> Tuple[int, int, int]:
    """The stored format version this build reads and writes.

    Returns:
        The version as ``(major, minor, patch)``.

    """
    major, minor, patch = (
        ctypes.c_uint32(),
        ctypes.c_uint32(),
        ctypes.c_uint32(),
    )
    _format_version(
        ctypes.byref(major), ctypes.byref(minor), ctypes.byref(patch)
    )
    return (major.value, minor.value, patch.value)


def segment_file_header_len() -> int:
    """The bytes a segment file's own header occupies."""
    return int(_segment_file_header_len())


def format_timestamp(ts: int) -> str:
    """Renders nanoseconds since the UNIX epoch as an ISO 8601 UTC date and
    time with nanosecond precision, such as
    ``2026-09-21T16:45:12.123456789Z``."""
    buf = ctypes.create_string_buffer(TIMESTAMP_STR_LEN + 1)
    _raise(_format_timestamp(ts, buf, len(buf)))
    return buf.value.decode()


def status_str(status: int) -> str:
    """A short description of a :class:`Status`."""
    text: bytes = _status_str(status)
    return text.decode()


def _raise(status: int) -> None:
    """Raises the exception for a status the library returned.

    Args:
        status: A ``TcslogStatus`` value.

    Raises:
        LogError: The subclass for ``status``, or :class:`LogError`
                  itself naming a status this module does not know;
                  nothing is raised for :attr:`Status.OK`.

    """
    if status != Status.OK:
        cls = _ERRORS.get(status)
        if cls is None:
            raise LogError(f"{status_str(status)} ({status})")
        raise cls()


# What write and read accept: any bytes-like object, though only these
# three are named for a type checker, there being no type for "supports
# the buffer protocol" before Python 3.12.
BytesLike = Union[bytes, bytearray, memoryview]

# What a log's directory may be given as.
PathArg = Union[str, bytes, "os.PathLike[str]", "os.PathLike[bytes]"]


class _Pin:
    """The ctypes view of a caller's buffer, and the address C is given.

    Holding the view keeps the buffer exported, so it cannot be resized
    or moved; that is what lets the address be reused while the same
    buffer keeps being passed.
    """

    __slots__ = ("obj", "view", "ptr", "cap")

    def __init__(self, obj: object, mv: memoryview) -> None:
        """Pins a buffer, taking its address unless it is empty.

        Args:
            obj: The caller's buffer, kept to recognize it when it is
                 passed again.
            mv:  A writable byte view of ``obj``.

        """
        self.obj = obj
        self.cap: int = mv.nbytes
        self.view: Optional[ctypes.c_char] = None
        self.ptr: Optional[int] = None
        if self.cap:
            self.view = ctypes.c_char.from_buffer(mv)
            self.ptr = ctypes.addressof(self.view)


def _pin_buffer(current: Optional[_Pin], obj: BytesLike) -> _Pin:
    """The pin for ``obj``, reusing ``current`` when it is the same buffer.

    Args:
        current: The pin last made, or None if there is none.
        obj:     The buffer the library is to be given.

    Returns:
        ``current`` if it pins ``obj``, otherwise a new pin of ``obj``.

    Raises:
        TypeError: If ``obj`` is read-only.

    """
    if current is not None and current.obj is obj:
        return current
    mv = memoryview(obj).cast("B")
    if mv.readonly:
        raise TypeError("a writable buffer, such as a bytearray, is needed")
    return _Pin(obj, mv)


def _path_arg(p: PathArg) -> bytes:
    path = os.fspath(p)
    return path if isinstance(path, bytes) else path.encode()


class WriteCallbacks:
    """What a writer calls back into: the Rust ``WriteCallbacks`` trait.

    Subclass it and override the methods wanted; a method left as it is
    here is not installed at all, so it costs nothing. Raising from
    ``send`` or ``record_complete`` makes the write that triggered it
    raise :class:`IoError`, with the exception as its ``__cause__``.
    """

    def send(self, path: str) -> None:
        """A segment file at ``path`` is being handed over.

        When this returns there must be no file left at ``path`` and none
        matching the log's naming pattern.
        """

    def record_complete(self, fd: int) -> None:
        """A record ended in the segment file open on ``fd``.

        The library owns ``fd``: do not close it. On a platform other
        than Unix, where a file is not a descriptor, ``fd`` is -1.
        """

    def timer_resolution_adjusted(self, resolution_ns: int) -> None:
        """The build-time timer resolution was too small for this machine
        and was widened to ``resolution_ns``, the figure to build with
        next time."""


def _overrides(handler: WriteCallbacks, name: str) -> bool:
    """Tells whether a handler provides its own version of a callback.

    Args:
        handler: The callbacks a writer was given.
        name:    The callback's method name, such as ``"send"``.

    Returns:
        True if ``handler``'s class overrides the method of
        :class:`WriteCallbacks`, or, for a name that class lacks,
        if ``handler`` has a callable attribute of that name.

    """
    method = getattr(type(handler), name, None)
    if method is None:
        return callable(getattr(handler, name, None))
    return method is not getattr(WriteCallbacks, name)


class LogWrite:
    """A writer: the Rust ``LogWrite`` and C ``TcslogWrite``.

    Opens a log in ``dir`` whose segment files are named ``prefix`` +
    identifier + ``suffix``, each at most ``seg_size_max`` bytes, holding
    records laid out as ``format``. ``handler``, a :class:`WriteCallbacks`,
    is what the writer calls back into, and may be omitted for none.

    Close it with :meth:`close`, or use it as a context manager. A close
    flushes the segment file being written and hands it to ``send``.

    Args:
        dir:          The log's directory.
        prefix:       What each segment file's name starts with.
        suffix:       What each segment file's name ends with.
        seg_size_max: The most bytes a segment file may occupy, its own
                      header included.
        format:       How the records are laid out.
        handler:      The callbacks, or None for none.

    Raises:
        LogError: The subclass for whatever made the open fail.

    """

    def __init__(
        self,
        dir: PathArg,
        prefix: str,
        suffix: str,
        seg_size_max: int,
        format: Format,
        handler: Optional[WriteCallbacks] = None,
    ) -> None:
        self._h = _P()
        # Out-parameters, made once and reused by every call.
        self._written = ctypes.c_uint32()
        self._u64 = ctypes.c_uint64()
        self._meta = _RecordMetaStruct()
        # An exception a callback raised, re-raised once C returns.
        self._pending: Optional[BaseException] = None
        self._handler = handler
        self._pin: Optional[_Pin] = None

        cb = _CallbacksStruct()
        if handler is not None:
            if _overrides(handler, "send"):
                cb.send = _SendFn(self._on_send)
            if _overrides(handler, "record_complete"):
                cb.record_complete = _RecordCompleteFn(self._on_record_complete)
            if _overrides(handler, "timer_resolution_adjusted"):
                cb.timer_resolution_adjusted = _TimerResolutionAdjustedFn(
                    self._on_timer_resolution_adjusted
                )
        # The C side copies the structure, but the function pointers in
        # it are only valid while these objects live.
        self._cb = cb

        status = _write_open(
            _path_arg(dir),
            _path_arg(prefix),
            _path_arg(suffix),
            seg_size_max,
            format.tag,
            format.fixed_len,
            ctypes.byref(cb),
            ctypes.byref(self._h),
        )
        self._check(status)

    # The three trampolines C calls. Each is installed only when the
    # handler overrides the method, so the handler is never None here.
    def _on_send(self, _ctx: Optional[int], path: bytes) -> int:
        """Passes a segment file being handed over to the handler's send.

        Args:
            _ctx: The context pointer C passes, unused.
            path: The segment file's path.

        Returns:
            0 on success, or 1 if ``send`` raised, the exception being
            kept for :meth:`_check` to re-raise.

        """
        try:
            assert self._handler is not None
            self._handler.send(path.decode())
            return 0
        except BaseException as e:  # noqa: BLE001 -- must not unwind into C
            self._pending = e
            return 1

    def _on_record_complete(self, _ctx: Optional[int], fd: int) -> int:
        """Passes the end of a record to the handler's record_complete.

        Args:
            _ctx: The context pointer C passes, unused.
            fd:   The descriptor of the segment file open, or -1.

        Returns:
            0 on success, or 1 if ``record_complete`` raised, the
            exception being kept for :meth:`_check` to re-raise.

        """
        try:
            assert self._handler is not None
            self._handler.record_complete(fd)
            return 0
        except BaseException as e:  # noqa: BLE001
            self._pending = e
            return 1

    def _on_timer_resolution_adjusted(
        self, _ctx: Optional[int], resolution_ns: int
    ) -> None:
        """Passes a widened resolution to the handler's
        timer_resolution_adjusted, keeping any exception it raises for
        :meth:`_check` to re-raise.

        Args:
            _ctx:          The context pointer C passes, unused.
            resolution_ns: The resolution now in force, in nanoseconds.

        """
        try:
            assert self._handler is not None
            self._handler.timer_resolution_adjusted(resolution_ns)
        except BaseException as e:  # noqa: BLE001
            self._pending = e

    def _check(self, status: int) -> None:
        """Raises what a call into C, and any callback it made, failed with.

        Args:
            status: The ``TcslogStatus`` the call returned.

        Raises:
            LogError:      The subclass for ``status``, chained from the
                           exception a callback raised, if any.
            BaseException: An exception a callback raised during a call
                           that succeeded, or one, such as
                           KeyboardInterrupt, that is not an
                           ``Exception``.

        """
        pending, self._pending = self._pending, None
        if status == Status.OK:
            if pending is not None:
                # Only timer_resolution_adjusted can fail without the
                # call failing, having no way to report it.
                raise pending
            return
        if pending is not None and not isinstance(pending, Exception):
            raise pending  # KeyboardInterrupt and the like, unwrapped
        try:
            _raise(status)
        except LogError as e:
            raise e from pending

    def _handle(self) -> ctypes.c_void_p:
        if not self._h:
            raise ValueError("I/O operation on a closed LogWrite")
        return self._h

    @property
    def handler(self) -> Optional[WriteCallbacks]:
        """The callbacks this writer was given."""
        return self._handler

    def write(self, msg: BytesLike) -> int:
        """Writes ``msg``, any bytes-like object, as one record.

        ``bytes`` and writable buffers are passed to the library in
        place, the latter pinned as the module documentation describes;
        any other read-only buffer is copied first.

        Args:
            msg: The record's payload.

        Returns:
            The bytes the record occupied in the log, its data header
            included.

        Raises:
            ValueError: If the writer is closed.
            LogError:   The subclass for whatever made the write fail.

        """
        h = self._handle()
        data: Union[bytes, int, None]
        if isinstance(msg, bytes):
            data, n = msg, len(msg)
        elif self._pin is not None and self._pin.obj is msg:
            data, n = self._pin.ptr, self._pin.cap
        else:
            mv = memoryview(msg).cast("B")
            if mv.readonly:
                data, n = bytes(mv), mv.nbytes
            else:
                self._pin = _Pin(msg, mv)
                data, n = self._pin.ptr, self._pin.cap
        self._check(_write_record(h, data, n, ctypes.byref(self._written)))
        return self._written.value

    def write_str(self, msg: str) -> int:
        """Writes the UTF-8 bytes of ``msg`` as one record."""
        return self.write(msg.encode())

    def flush(self) -> None:
        """Flushes the segment file now being written."""
        self._check(_write_flush(self._handle()))

    def clear(self) -> None:
        """Removes every segment file of this log, leaving it empty."""
        self._check(_write_clear(self._handle()))

    def timer_resolution(self) -> int:
        """The timer resolution this writer is working with.

        Returns:
            The resolution, in nanoseconds.

        """
        self._check(
            _write_timer_resolution(self._handle(), ctypes.byref(self._u64))
        )
        return self._u64.value

    def session_id(self) -> SegId:
        """The identifier of the session being written, which is that of
        its first segment file."""
        self._check(_write_session_id(self._handle(), ctypes.byref(self._u64)))
        return SegId(self._u64.value)

    def current_segment_id(self) -> SegId:
        """The identifier of the segment file being written.

        Returns:
            The identifier.

        """
        self._check(
            _write_current_segment_id(self._handle(), ctypes.byref(self._u64))
        )
        return SegId(self._u64.value)

    def last_meta(self) -> RecordMeta:
        """The metadata minted for the most recently written record."""
        self._check(_write_last_meta(self._handle(), ctypes.byref(self._meta)))
        return self._meta.value()

    def close(self) -> None:
        """Closes the writer. Closing twice does nothing.

        A close cannot report a failure; call :meth:`flush` first to
        know the last records reached storage.
        """
        self._pin = None
        if self._h:
            h, self._h = self._h, _P()
            _write_close(h)
            # The close's send has no way to report, as in C and Rust.
            self._pending = None

    def __enter__(self) -> "LogWrite":
        return self

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()

    def __del__(self) -> None:
        h = getattr(self, "_h", None)
        if h:
            self.close()


class LogRead:
    """A reader: the Rust ``LogRead`` and C ``TcslogRead``.

    Opens the log in ``dir`` whose segment files are named ``prefix`` +
    identifier + ``suffix``. Close it with :meth:`close`, or use it as a
    context manager.

    Args:
        dir:    The log's directory.
        prefix: What each segment file's name starts with.
        suffix: What each segment file's name ends with.

    Raises:
        LogError: The subclass for whatever made the open fail, such as
                  :class:`NoSegmentFiles`.

    """

    def __init__(self, dir: PathArg, prefix: str, suffix: str) -> None:
        self._h = _P()
        self._result = _ReadResultStruct()
        self._u64 = ctypes.c_uint64()
        self._meta = _RecordMetaStruct()
        self._header = _SegmentHeaderStruct()
        self._present = ctypes.c_int()
        self._headers = (_SegmentHeaderStruct * _HEADER_CHUNK)()
        self._n = ctypes.c_size_t()
        self._pin: Optional[_Pin] = None
        status = _read_open(
            _path_arg(dir),
            _path_arg(prefix),
            _path_arg(suffix),
            ctypes.byref(self._h),
        )
        # The library's words name no directory and no file name, so the
        # one failure that is most often a wrong directory or name says
        # which were given.
        if status == Status.NO_SEGMENT_FILES:
            raise NoSegmentFiles(
                f"no segment files in {os.fsdecode(dir)} named "
                f"{prefix}*{suffix}: check the directory, the prefix and "
                "the suffix"
            )
        _raise(status)

    def _handle(self) -> ctypes.c_void_p:
        if not self._h:
            raise ValueError("I/O operation on a closed LogRead")
        return self._h

    def read(self, buf: BytesLike) -> ReadResult:
        """Reads the next record into ``buf``, a writable bytes-like object.

        ``buf`` stays pinned, unable to be resized, until a different
        buffer is passed or the reader is closed; see the module
        documentation.

        Args:
            buf: Where the record is placed.

        Returns:
            A :class:`ReadResult` whose ``n`` bytes at the front of
            ``buf`` are the record.

        Raises:
            Eof:        At the end of the log.
            LogError:   :class:`SessionEnd`, :class:`ReadTruncated` and
                        :class:`ReadOverflow` are followed by reading
                        again, and the last two carry what reached
                        ``buf``; any other subclass is a failure.
            ValueError: If the reader is closed.
            TypeError:  If ``buf`` is read-only.

        """
        h = self._handle()
        pin = self._pin = _pin_buffer(self._pin, buf)
        r = self._result
        status = _read_record(h, pin.ptr, pin.cap, ctypes.byref(r))
        if status == Status.OK:
            return r.value()
        if status == Status.READ_OVERFLOW:
            raise ReadOverflow(r.value())
        if status == Status.READ_TRUNCATED:
            raise ReadTruncated(r.value(), r.lost)
        _raise(status)
        raise AssertionError("unreachable")

    def read_str(self, buf: BytesLike) -> ReadResult:
        """As :meth:`read`, for callers whose payloads are UTF-8 text.

        Takes the same byte buffer, since a payload recovered in part
        need not be valid UTF-8.
        """
        return self.read(buf)

    def iter(self) -> Iterator[Record]:
        """An iterator over the remaining records, yielding :class:`Record`.

        Skips session boundaries and records of which no byte survived,
        and marks a partial record ``truncated``. Ends at the end of the
        log and also at an :class:`IoError`, which it cannot report; a
        caller that must tell the two apart uses :meth:`read`.

        Yields:
            Each remaining record, as a :class:`Record`.

        """
        buf = bytearray(_ITER_BUF_LEN)
        while True:
            try:
                r = self.read(buf)
                truncated = False
            except (ReadOverflow, ReadTruncated) as e:
                if e.n == 0:
                    continue
                r, truncated = e.result, True
            except SessionEnd:
                continue
            except LogError:
                return
            payload = bytes(memoryview(buf)[: r.n])
            yield Record(
                r.meta, payload, truncated, r.timestamp, r.record_count
            )

    def __iter__(self) -> Iterator[Record]:
        return self.iter()

    def segments_opened(self) -> int:
        """The number of segment files this reader has opened."""
        _raise(_read_segments_opened(self._handle(), ctypes.byref(self._u64)))
        return self._u64.value

    def last_meta(self) -> RecordMeta:
        """The metadata of the record most recently decoded, which is what
        describes the bytes a :class:`ReadOverflow` or :class:`ReadTruncated`
        left in the buffer."""
        _raise(_read_last_meta(self._handle(), ctypes.byref(self._meta)))
        return self._meta.value()

    def current_header(self) -> Optional[SegmentHeader]:
        """The header of the segment file now open, or ``None`` when none
        is: before the first read, and after one that raised :class:`Eof`,
        :class:`SessionEnd` or :class:`ReadTruncated`.

        Returns:
            The header, or None.

        """
        _raise(
            _read_current_header(
                self._handle(),
                ctypes.byref(self._header),
                ctypes.byref(self._present),
            )
        )
        return self._header.value() if self._present.value else None

    def collect_opened_headers(self, enable: bool) -> None:
        """Asks the reader to retain, or stop retaining, the header of every
        segment file it opens. Off by default, since the headers
        accumulate until taken."""
        _raise(_read_collect_opened_headers(self._handle(), 1 if enable else 0))

    def take_opened_headers(self) -> List[SegmentHeader]:
        """Removes and returns the headers retained since the last call.

        Returns:
            The headers, oldest first.

        """
        h = self._handle()
        out: List[SegmentHeader] = []
        while True:
            _raise(
                _read_take_opened_headers(
                    h, self._headers, _HEADER_CHUNK, ctypes.byref(self._n)
                )
            )
            n = self._n.value
            out.extend(self._headers[i].value() for i in range(n))
            if n < _HEADER_CHUNK:
                return out

    def close(self) -> None:
        """Closes the reader. Closing twice does nothing."""
        self._pin = None
        if self._h:
            h, self._h = self._h, _P()
            _read_close(h)

    def __enter__(self) -> "LogRead":
        return self

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()

    def __del__(self) -> None:
        h = getattr(self, "_h", None)
        if h:
            self.close()
