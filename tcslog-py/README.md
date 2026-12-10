# tcslog for Python 3
The Python 3 interface to [tcslog](https://crates.io/crates/tcslog), the
TCS Onboard Log: flight software for on-vehicle logging in adverse
conditions, which stores telemetry in a log of
fixed-size segment files, for systems whose storage is bounded, and
recovers what it can after a crash or a lost file. It is being
integrated with NASA's cFS and JPL's F´ (F Prime).

The package gives `LogWrite`, `LogRead`, `WriteCallbacks` and the rest,
named as in Rust, with each of tcslog's errors an exception class. It is
pure Python over `ctypes`, calling tcslog's C library, `libtcslogc`, so
it needs no compiler and nothing outside the standard library. It is
fully typed, and ships `py.typed`.

## Installing

The package needs `libtcslogc`, which pip doesn't install: install tcslog
itself, whose `make install` installs the library, its C and C++
headers and this package together, then, in a virtual environment,

    pip install tcslog

PyPI publication is pending: until tcslog is on PyPI, pip answers `No
matching distribution found for tcslog`, and `pip install ./tcslog-py`
from a tcslog checkout installs the package instead.

The package finds the library through `TCSLOG_LIB`, if it is set, then
beside the package, then as `libtcslogc.so.1` in the `lib/` of the tree
it was installed into, then on the loader's path (`LD_LIBRARY_PATH`).

## Using it

```python
import tcslog

handler = tcslog.WriteCallbacks()
with tcslog.LogWrite(
    "log",
    "seg-",
    ".tcslog",
    tcslog.segment_file_header_len() + 4096,
    tcslog.Format.VARIABLE_TS_RC,
    handler,
) as w:
    w.write_str("batt=24.07V temp=-39C")

buf = bytearray(256)
with tcslog.LogRead("log", "seg-", ".tcslog") as r:
    while True:
        try:
            res = r.read(buf)
        except tcslog.Eof:
            break
        except tcslog.SessionEnd:
            continue
```

A writer's callbacks are told when a segment file fills, so that, as on
a vehicle, it can be sent and taken out of the log. A reader reads until
`Eof`; the other exceptions it raises, such as `SessionEnd` and
`ReadTruncated`, are news about the telemetry, not failures, and it goes
on after them. The record buffer is allocated once and used for every
read.

## License

Licensed under either of the Apache License, Version 2.0
(<http://www.apache.org/licenses/LICENSE-2.0>) or the MIT license
(<http://opensource.org/licenses/MIT>), at your option.

## Deliverables

- **PyPI:**
  - `tcslog`, the Python 3 interface to tcslog: `LogWrite`, `LogRead` and
    the rest, pure Python over `ctypes` (not yet published). Needs:
    - Python 3.8 or later: the system; not supplied.
    - `libtcslogc`, tcslog's C library: the `tcslog` rpm or deb, or
      tcslog's `make install`; not supplied by pip.
    - to build from source, setuptools 61 or later: PyPI; pip fetches it.

## See also

- [tcslog](https://crates.io/crates/tcslog): the library, in Rust, that
  this package calls through its C interface.
- [The tcslog manual](https://vomlehn.github.io/tcslog/docs/manual.html):
  what the library does, how to call it, and how it behaves.
- [tcslog-tools](https://crates.io/crates/tcslog-tools): command-line tools
  for inspecting segment files.
- [TCSpecial](https://vomlehn.github.io/tcspecial/): flight software that
  relays commands and telemetry between an operations center and a
  vehicle's devices; tcslog is one of the TCS projects around it.
