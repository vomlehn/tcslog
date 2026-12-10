=============
TcsLog Design
=============
.. contents:: Table of Contents
   :depth: 4
   :local:

Introduction
============
This is the design specification for Tcslog: the on-disk format, the
public interfaces, the status codes and their ABI numbers, and the
behaviour the library is required to have. It states what the code must
do, and a change in behaviour belongs here as well as in the user
manual, ``docs/manual.rst``.

Tcslog, the TCS Onboard Log, is flight software for on-vehicle logging in
adverse conditions: a library for logging telemetry data on board, for systems
such as spacecraft and autonomous underwater vehicles that must store telemetry
onboard until opportunities arise for transmission. It is written in Rust and
supports three languages, all of which are required: Rust, C/C++, and Python 3.
Each must offer the same operations under the same names, and a log written from
any one must read in the other two. Wherever C is supported, C++ must be
supported too.

The deliverable is a Cargo workspace of three crates and one Python
package: ``tcslog``, the library and its Rust interface; ``tcslogc``,
the C/C++ ABI over it, specified under "The C/C++ Interface";
``tcslog-gen``, specified under "Support Binaries"; and ``tcslog-py``,
the Python 3 interface, specified under "The Python 3 Interface". The
library also carries the ``sample`` example specified there,
``tcslogc`` the two C/C++ programs named under "The C/C++ Binding",
and ``tcslog-py`` its tests and an example. Only ``tcslog`` is published
to a registry: a C/C++ consumer links what ``tcslogc`` builds and
includes the header beside it, neither of which cargo delivers, a Python
consumer installs ``tcslog-py`` with pip, and ``tcslog-gen`` exists for
the test suite. The
workspace shares one version, which is the crate version. The on-disk
format described here carries its own version, in VERSION_MAJOR,
VERSION_MINOR and VERSION_PATCH, and moves only when what is written
changes; a release that alters the API alone leaves it where it was.
The build-time timer resolution is supplied to every crate as described
under "Segment IDs".

Two further binaries, ``tcslog-dump`` and ``tcslog-dumphdr``, are
specified under "Support Binaries" but are not part of this workspace.
They are the ``tcslog-tools`` crate in its own repository, because they
only read a log: they take the library with its ``write`` feature off and
so need no timer resolution, and someone who only wants to read a log
should not have to build the writing side. The error-recovery suite
drives them from there through ``bin/tcslog-tool``.

It can be used in conjunction with live transmission of telemetry data
to ensure data from corrupted live transmission can be recovered. It
divides log storage into segment files to allow downlinking in small
batches and to easily skip data that has already been downlinked. 

In the event that some of the data stored onboard cannot be read, the format
of the the segment files allow skipping corrupted data and resynchronizing
with the telemetry data boundaries on a segment file granularity.

Data Storage
------------
When creating a Tcslog log, the maximum number of bytes that will be stored
onboard is specified, allowing confidence that the log data will not fill
available storage. Each segment file is limited to seg_size\ :sub:`max` bytes.
When that limit is reached, the segment file is passed to a user-defined
function and responsibility for managing that storage transitions to
user-defined code.

.. note::

    The maximum number of bytes is the sum of telemetry data and headers
    for segment files and data records. A small amount of extra space is
    generally required for file metadata, which may depend on file name
    size, segment file size, etc.

The Tcslog approach differs from approaches using the Linux logrotate
utility as logrotate is not strictly tied to the actual storage used,
relying instead of periodic checking.

Since error recovery is done on a segment file basis, the smaller the
segment file, the less telemetry data will be lost.

Every segment file but the last one of a session is exactly
seg_size\ :sub:`max` bytes. The storage a log occupies is therefore the
number of segment files multiplied by that size, give or take the last
one, with no per-file shortfall to account for.

There are several log formats, trading storage efficiency for automatic
recording of meta data.

Segment File Names
------------------
In addition to the value of seg_size\ :sub:`max` supplied during log file
creation, two more parameters are
specified when creating the tcslog interface: prefix and suffix. These are
strings that, respectively, appear at the beginning and end of the
name of the segment file.

Sandwiched between the prefix and suffix is a string corresponding to the
segment file ID. The segment file ID is an unsigned integer value. To
convert it to the string used in the segment file ID, it is converted to
a zero-filled hexadecimal string, where the alphabetic characters are all
in lower case. A dash ('-') is inserted after each group of four characters
in the converted string. For example, if the segment file ID is
0x1234abcd5678efabu64, the segment file name will
be the prefix, followed by the string "1234-abcd-5678-efab", ending with
the suffix.

The prefix and suffix uniquely identify a Tcslog log file. The segment file
IDs gradually increases as new segment files are created. It may be the
case that Tcslog operations are interrupted deliberately or due to a fault.
In this case, a new session is created and, when the log is being read,
Tcslog will indicate the beginning of a new session. Session boundary
identification is particularly important when record count metadata is
being used as there is no way for Tcslog to determine that records have
been lost and, thus, it is up to user code to determine how to handle
this.

Dynamic Memory Allocation
-------------------------
Writing a record and reading a record allocate nothing, making this well
suited for embedded systems with limited memory. The buffers a segment
file name and path need are reserved once and reused, so even rolling
from one segment file to the next allocates nothing.

The exceptions are each an operation a caller asks for explicitly
rather than something the steady state does:

o   Opening, where LogWrite::new() and LogRead::new() reserve the
    buffers above, copy the prefix and suffix, and enumerate the log's
    directory. No platform this library targets offers a directory scan
    without allocating.

o   LogWrite::clear(), which enumerates the directory again.

o   LogRead::iter(), whose Record values own their payloads. This is why
    the iterator is offered alongside read() rather than in place of it.

o   LogRead::take_opened_headers(), which hands back a Vec of the
    headers retained since the last call.

o   format_timestamp() and record_trailer(), which render for display
    and return a String. They are for tools that show a log, not for
    the path that writes or reads one.

o   An io::Error the operating system reports, which may carry an
    allocated description. An error this library constructs itself must
    be a bare error kind, which does not allocate.

The C/C++ binding adds one: the opaque handle each open returns, which a
C/C++ caller cannot reserve storage for because its size depends on the
Rust standard library the binding was built with. The Python 3
interface adds what Python allocates for every object, as "The Python 3
Interface" lists; it must still read into a buffer the caller owns, and
must not make a new ctypes object per call for a buffer passed again.

Each is documented as allocating where it is specified, and in the user
manual. Any allocation added later that cannot be avoided must be
documented the same way, with why it cannot be avoided. A caller bound to
a fixed memory budget can therefore write and read a log for as long as it
likes without one, provided it uses read() rather than iter() and does not
clear the log; what it cannot avoid is the allocation of opening the log
in the first place.

Telemetry Storage Format
------------------------
There are several formats in which telemetry can be started, ranging from
a highly efficient fixed record size, to a variable record size including
timestamps and record counts.

Customization
-------------
Callbacks are provided that allow for handling segment file as they fill
and require further processing. There is also a provision for calling functions
that can flush data and/or metadata for segment files to ensure that data
is written to stable storage, such as flush().

Buffering
---------
I/O is generally buffered but the flush() function can be used to ensure
data is written to storage.

File Format
===========
All segment files start with a header, followed by a data section. The 
data section consists of data records, which may be broken across the
data sections of two or more segment files.

Data records consist of a data header, possibly of zero length, followed
by some number of bytes of telemetry data. Some segment files formats
permit the number of bytes of telemetry data in a data record to be zero,
some do not.

Data records may be broken across sequential segment files to allow all
segment files to have a uniform size of seg_size\ :sub:`max` bytes.

Segment Header Format
---------------------
The segment file header length is the same for all formats, and is 53
bytes. The total length of a segment file must
be less than or equal to seg_size\ :sub:`max`.

The fields are packed in this order, with no padding between them, at
these offsets and lengths in bytes::

    offset  length  field
         0       8  type
         8       4  version
        12       8  segment ID
        20       8  session ID
        28       4  max size
        32       8  remaining
        40       1  data format tag
        41       4  data format argument
        45       8  sequence

The format tag is one byte and the argument that follows it is the n of
Fixed, unused by the other formats. The segment file header contains the
following:

type
    This is an ASCII string that identifies this as a TcsLog file. It has the
    value "tcslogsf". This must be the first data in the file.

version
    This is a four-character ASCII string. All characters must be in the range
    from '0' to '9'. The first two characters are the major version number, the
    next character is the minor version number, and the last character is the
    patch number. This must follow the type field.

    A given version of Tcslog can read a segment file whose major version
    number equals its own and whose minor version number is less than or
    equal to its own. Major versions must match: a differing major means
    the layout itself differs. A greater minor version means the file may
    use something this build does not know about, so it is refused, while
    a lesser or equal one is readable by the usual software convention. A
    character outside '0' to '9' anywhere in the field is refused as well,
    since a field that does not parse cannot be compared. The patch number
    takes no part in the decision. A file this build cannot read yields
    VersionMismatch.

segment ID
    Segment ID for this segment file. This must match the segment ID portion
    of the segment file name. This is an u64 value. This is provided to be
    able to recover from accidental file renaming.

session ID
    The session ID is the segment ID of the first segment file created for
    a session. The segment ID of the first segment file appears in the
    session ID field of all segment files for that session. This allows
    detection of the beginning of a new session because the new session will
    have a different segment ID.

max size
    The maximum size, in bytes, of a segment file. This is seg_size\ :sub:`max`.

remaining
    The number of bytes at the start of this segment's data section that
    are the tail of a data record whose first byte was written to an
    earlier segment file. Zero when the data section starts with a fresh
    record -- the common case for the first segment of a session and for
    every segment whose predecessor ended exactly at a record boundary.
    May be greater than the size of the data section, in which case the
    continuing record extends into one or more later segment files and
    no fresh record begins in this segment.

    The count covers every byte of that record still to come, its data
    header included. A header that straddles the boundary has its
    leading bytes in the earlier segment file and its tail among these,
    so some of the bytes counted here may be header rather than payload.

    The reader uses this field to locate the start of the first fresh
    record in a segment it has just opened during resync: the first
    ``remaining`` bytes of the data section belong to a record that
    began in an earlier, possibly missing, segment file and cannot be
    reassembled from this one alone, so they are skipped; the next byte
    begins a fresh record. That holds however the earlier record was
    split, which is why the skip needs no knowledge of the format.

data format
    Several formats are supported for storing data, which have different 
    tradeoffs for
    
    o   storage efficiency
    
    o   allowable telemetry data length

    o   support for automatically supplied metadata

    All formats allow data records to be split across the data section of
    multiple segment files, so completed segment files will generally contain
    seg_size\ :sub:`max` bytes. However, system failures or resources
    limitations may cause shorter segment files to be produced.

    Supported data formats are:

    Fixed(n)
        All records must have n bytes.
        The value of n must be at least one and less than or equal to
        RecSize.MAX. This is the most compact storage format, at the price of
        having to use fixed-length telemetry data records.

        The data header for this format is of zero size. The value of
        the ``remaining`` field in a segment file's header is the number
        of bytes at the start of that segment's data section that belong
        to a record whose first byte was in an earlier segment. If the
        record whose bytes occupy the start of the data section began
        exactly at that data section (a fresh-record boundary), or if
        the segment starts a new session, ``remaining`` is zero.
        Otherwise, letting ``offset`` denote the number of bytes of the
        continuing record that were already written to earlier segments,

            remaining = n - offset

        and after the reader skips those ``remaining`` bytes, the next
        byte of the data section is the first byte of a fresh record.

    VariableSimple
        Records may have from zero to RecSize.MAX bytes. This will generally
        used when the telemetry data being stored already contains a
        timestamp.

    VariableTsRc
        Records may have from zero to RecSize.MAX bytes.
        Each data record will be accompanied by a timestamp, which is a
        nanosecond-resolution, 64-bit offset from the UNIX epoch. This
        value will be returned when data is read.

sequence
    Zero-based index of this segment file within its session. Resets to
    zero for the first segment of a new session and increments by one
    for each subsequent roll. Stored as a u64, so the counter cannot
    realistically overflow during a single session.

    Rationale: segment IDs are wall-clock timestamps, not a dense
    integer sequence, so they cannot be used to count segments or
    detect gaps. The sequence field is the canonical dense counter,
    and it plays a distinct role from the remaining field in
    loss detection.

    Without a sequence field, the reader's only continuity signal is
    remaining. That catches losses that fall inside a data record --
    the surviving segment's remaining will not match the outstanding
    byte count owed to the in-progress record -- but it is blind to
    losses that fall on record-aligned segment boundaries. In that
    case the segment before the gap ends with the reader owing zero
    bytes, and the segment after the gap has remaining = 0, which is
    exactly what the reader expects; the reader continues silently
    and the records that lived in the lost segments vanish with no
    error raised.

    With a sequence field, the reader also checks that the new
    segment's sequence equals the previous segment's sequence plus
    one. A jump makes the gap visible even when remaining agrees on
    both sides, and it reports how many segments were lost.

    Both of those checks run at a crossing, so neither can see
    segments lost before the first segment of a session that
    survives: nothing crosses into it, and its own remaining field
    describes a record whose opening segments are gone. The reader
    therefore also checks that the first segment it opens for a
    session has sequence = 0. A non-zero value is the count of
    segments lost ahead of it. Without this check a reader handed a
    session whose opening segments were lost would begin part way
    through it and report nothing at all.

    The three checks together upgrade the reader's guarantee from "no
    in-progress record was silently truncated" to "no segment in the
    session was silently dropped."

    The field also lets recovery tools reassemble a session by
    session_id + sequence when file names have been changed, since
    segment file names carry the timestamp-based segment ID and are
    not reliable if the files have been renamed or copied.

Data Header Format
------------------
The data section consists of alternating data headers and telemetry data, which
are written sequentially to the data sections of segment files. The size of the
data section, in bytes, is:

    seg_size\ :sub:`max` - size of segment header

There are multiple types of data headers, depending on the format specified in
the segment file header. Each is packed with no padding, and its fields
appear in the order given below, so the sizes are zero bytes for
Fixed(n), four for VariableSimple, and eighteen for VariableTsRc
(sixteen in version 1.0 of the format, whose record count was 4 bytes):

    Fixed(n)

        The data header is zero length, i.e. each telemetry data record is
        logically contiguous with the preceding telemetry data record.

    VariableSimple

        There is one field in the data header for this format:

        n

            Number of telemetry data bytes in the data record.

    VariableTsRc

        The data header has the same initial field as the VariableSimple
        format, plus the following:

        timestamp

            Offset from the UNIX epoch with nanosecond resolution, represented
            as a Timestamp value.

        record count

            The record count is one for the first record of a session
            and increments by one for each record after it. It is of
            type RecordCount, a u64 in memory, and is stored in 6 bytes,
            little-endian, so it is at most RECORD_COUNT_MAX, 2^48 - 1.
            Version 1.0 of the format stored it in 4 bytes, at most
            2^32 - 1, and a reader reads such a file's counts so.
            A session that has counted that many records ends there: the
            write of the next record closes the current segment file,
            sends it as a roll does, and starts a new session, whose
            first record is counted one.

            Why 48 bits, and why a new session. The count is in every
            record, so its width is paid for by every record: 48 bits
            rather than 64 saves two bytes of an eighteen-byte header,
            which matters most for the short records the format is
            used for. Version 1.0's 32 bits saved two more, but a busy
            log reached the end of them -- at 100,000 records a
            second, in under 12 hours -- where 48 bits last about 89
            years at that rate. Reaching the end is still possible,
            so it has to be an ordinary event rather than an error. Wrapping the count to one, or to zero,
            within the session would number two records of the session
            alike, and a reader could no longer tell a repeated record
            from a new one, or see a loss as a gap in the count. A
            reader already treats a count that starts again at one as
            the start of a session, so beginning a new session is the
            one way to start the count again that every reader
            understands: the session boundary it reports says exactly
            what happened. A new session needs a new segment file,
            since a session is identified by its first file, so the
            current file is closed and sent first.

            The count belongs to the session,
            not to the log: a new LogWrite starts a session, and so does
            the first write() after clear(), each beginning again at
            one. That is why a reader must report a session boundary
            before handing back the records that follow it.

Segment IDs
-----------
The segment ID is the time since the UNIX epoch, with nanosecond resolution.
When a segment file is created, the current time is read and the prefix and
suffix added to produce the name of a segment file. Tcslog attempts to create
a new segment file with name. If the file already exists, it sleeps, then
gets a new current time and tries to create the file again.
This ensures that it
will quickly find an unused segment ID.

The current time is not read from the real-time clock each time. The
real-time clock does not increase monotonically: NTP, an operator, or a
time fix from the ground can step it backwards, and a segment file created
after such a step would take an ID below one created before it. A reader
replays segment files in ID order but validates them by the dense sequence
number in each header, so the two would disagree and it would report an
intact log as one missing segment files.

A LogWrite therefore reads the real-time clock exactly once, when it is
constructed, and keeps the difference between that reading and a monotonic
clock reading taken alongside it. Every segment ID and record timestamp it
mints afterwards is that difference plus however far the monotonic clock
has advanced since: nanoseconds since the UNIX epoch, as before, but
ordered by a clock that cannot step. clear() does not re-read the
real-time clock, since a session begun after a backward step would
otherwise take IDs below those of files already in the directory.

Because the real-time clock is read once, it must hold the correct time
before any Tcslog function is called; a correction arriving later does not
reach the IDs already minted. Most systems leave an unset real-time clock
at the UNIX epoch or before it, so LogWrite::new() refuses a clock that
does not read later than the epoch, returning ClockError without creating
the log. A clock that is set but wrong cannot be detected and is not
checked for.

Each LogWrite anchors on its own reading, so a backward step of the
real-time clock between two of them would leave the later one behind the
IDs the earlier one minted. The IDs in the directory are the only record
of the earlier clock, so LogWrite::new() takes the highest of them -- from
the same scan that hands the pre-existing segment files to the send
callback -- and moves its epoch forward if its own clock does not already
read past that. The epoch moves once; clamping each ID to one past the
highest would instead mint a single value until real time caught up, and
the retry above would spin on the file that already has that name. This
covers the files still in the directory, not files the send callback has
already taken.

By sleeping for twice the timer resolution, the next time the writer's
clock is read, it must be greater than the previous value. Since that
clock never decreases, it must be greater than any previous time of this
writer and so is unique.

The sleep time is twice the system-dependent time resolution, used in the
Rust thread::sleep() function. This value is named
TIMER_RESOLUTION and is specified in nanoseconds.

TIMER_RESOLUTION is a starting point, not a figure that has to be right.
It is hard to establish from outside: nothing in the Rust standard
library reports it, and what thread::sleep() actually waits for a given
duration is bounded only loosely -- on Linux by the scheduler's timer
slack rather than by any stated clock granularity. So a writer corrects a
value that proves too small. One collision while naming a segment file is
ordinary, being the event the resolution exists to resolve. If the sleep
that follows does not clear it -- a second collision on the same file --
the value is too short for this machine, so the writer doubles the
resolution and sleeps again, doubling once more for each further
collision, until an attempt finds a free name. The value it arrives at is
kept and used from then on, so the cost of learning it is paid once
rather than at every roll, and it only ever grows.

LogWrite::timer_resolution() reports the value in force. One above the
value supplied says the supplied one was too small and is the figure the
next build should be given, which is how a number is arrived at for a
machine whose resolution is unknown: start at 1, run, and read it back.
Zero is the one value this cannot correct, since doubling it leaves it
zero, which is why LogWrite::new() refuses it.

TIMER_RESOLUTION must not be defined in the code proper but is supplied
from outside as an environment variable, either from .cargo/config.toml
(see .cargo/config.toml.example) or on the command line.
The tcslog/build.rs file is then used to define it in the code.

Nothing is guessed for it. Left unset it is zero: the crate still
builds, and LogWrite::new() then refuses to open a log and reports
TimerResolutionZero. The crate has to build without a value, because a
dependent taking tcslog from a registry has no .cargo/config.toml of
this repository's and a build that stopped would leave it with a failure
inside somebody else's build script rather than anything it could act
on. A value that is not a nanosecond count is a build failure: not
setting the variable says nobody said, while setting it to nonsense says
somebody said something wrong.

Operations
==========
Tcslog supports two broad categories of operations: reading and writing.

Write-Related Operations
------------------------

Initialization for Writing
~~~~~~~~~~~~~~~~~~~~~~~~~~
Call the user function send() for all existing segment files. Then
create a new segment file, called the current segment file.

Writing Telemetry Data
~~~~~~~~~~~~~~~~~~~~~~
When the user calls an appropriate write function with telemetry data, the
telemetry data is logically appended to the data header to form a logical data
record. The data header
depends on the format and may be zero length.

A logical data record's data header may be split across two segment
files. The writer starts a record wherever the current segment file has
room for even one byte, and rolls only when the file is exactly full, so
every segment file but a session's last is exactly
seg_size\ :sub:`max` bytes. No padding is ever written, because none is
needed to reach that size.

The cost is paid when a segment file is lost or cut short part way
through a header: the payload length is spread across two files, and the
surviving tail of a little-endian length cannot be told from the tail of
a longer one, so the reader cannot find where the payload begins. That
record is lost even though its payload bytes may be intact, and the
reader must report the loss rather than return anything for it. Losing
one segment file therefore costs the records whose bytes it held and, if
a header straddles its boundary, the one record that straddled. A
uniform file length is worth that: it lets a caller compute the storage
a log occupies from the number of segment files alone, and it makes a
short file unambiguous evidence of damage rather than something the
writer does in the ordinary course of events.

If writing the remaining bytes in the logical data record would cause the segment
file to grow longer than
seg_size\ :sub:`max`
write enough bytes from the logical data record to grow the segment file to
seg_size\ :sub:`max`
bytes. Then, close the current segment file, call the send() function, 
and create a new segment file.

If there are too few bytes remaining in the logical data record to grow
the segment file larger than 
seg_size\ :sub:`max`
bytes, append all remaining bytes from the logical data record to the
segment file.
and return to the caller. Do not close the current segment file, call
send(), or create a new segment file.

Error Handling
^^^^^^^^^^^^^^
If an error happens when writing to the current segment file, close the
segment file, call send(), and create a new segment file. Errors
occuring during creation of a new segment file terminate the write
operation and propagate to the caller.

Segment File Creation
~~~~~~~~~~~~~~~~~~~~~
When there current segment file fills, i.e. its length is seg_size\ :sub:`max`,
the file is closed and the send() function is called with the
name of the file.

When send() returns there must not be a file
with the name it was passed. This can mean, among other things:

o   The file was downlinked and deleted.

o   The file was renamed for later downlinking

The important thing is that the space for the former segment file is no longer
being managed by Tcslog.

After these, and possibly other, checks, are made a new segment file is created.
This becomes the current segment file.  After this, a segment file header is
written.
The value in the ``remaining`` field is the number of bytes of the
previous segment's last data record that continue at the start of the
new segment's data section. If the previous segment ended exactly at a
data record boundary, ``remaining`` is zero. A roll must not be
performed while ``remaining`` would otherwise be armed to the full
record size (i.e., before any byte of the current record has been
written to the previous segment); the writer must roll first, then
begin the record in the new segment, so that the fresh-record start
is unambiguously encoded as ``remaining = 0``.

That is the only roll the writer performs before a record. It does not
roll to keep a data header whole: a record begins wherever there is room
for a byte of it, and its header runs into the next segment file if the
current one fills first.

Every segment file but a session's last is therefore exactly
seg_size\ :sub:`max` bytes. A shorter one is either the segment the
writer is still filling, which is the last of its session, or a file
damaged after it was written. A reader must still take the file's own
length as the end of its data section, since it cannot tell those two
apart by length alone; what the length no longer does is describe a
segment the writer closed early of its own accord.

Error Handling
^^^^^^^^^^^^^^
When a segment file cannot be created,
a LogError value specific to the create
operation is returned, containing the io::Error 
code returned by the that operation. Likewise, if the segment
file header cannot be written, a LogError containing an io::Error
is returned.

If an operation related to the contents of a segment file, such as getting
the length (though this should normally be maintained internally by Tcslog),
write, seek, etc. a LogError value identifying that operation and
containing the error returned by that function, should be returned. The file
is closed and the
file name is placed on the send FIFO. The segment ID is incremented
unless it is already SegId\ :sub:`max`.

Deleting a Log
~~~~~~~~~~~~~~
Logwrite::clear() can be called to delete all segment files for a log.
It starts by closing any open segment files, then goes
through all existing segment files in the given directory that match the
prefix, suffix, and all possible segment IDs, deleting each one. Closing
first is what makes the deletion complete: an open segment file cannot be
removed on every supported platform, and one left behind would still read
back as a log.

The send() callback is not called for the files deleted. It exists to
hand a segment file to user code, and these are being discarded.

Afterwards the LogWrite has no current segment file and no log exists in
the directory for a reader to open. The writer stays usable: the next
write() starts a new session, whose first segment file carries sequence
zero and whose records are numbered from one. Continuing the cleared
session's sequence instead would leave a single segment file claiming a
position with nothing ahead of it, which the reader is required to report
as that many lost segment files -- a log that had just been emptied
deliberately would come back as a log damaged by a fault.

Read-Related Operations
-----------------------
The LogRead struct provides for reading data records from a log. It must
tolerate two independent classes of fault:

o   I/O errors when reading the current segment file (bad sectors, an
    unreadable header, a short read).

o   Missing segment files, i.e. a gap in the sequence of segment IDs
    returned by the initial directory scan. A gap may skip a segment
    that held the middle of a multi-segment data record, or it may
    skip whole records that lived entirely within the missing file.

In either case, the reader must discard whatever record was in progress,
resynchronize on the next segment file that opens cleanly, and continue
returning subsequent records. The reader is permitted to return an error
to the caller for the record that was lost, but the reader itself must
remain usable: the very next call must recover, not repeat the failure.
The only condition under which reading ends is exhaustion of the segment
file list.

Recovery is coordinated through two pieces of LogRead state: the
resync flag, described under "Reading Data Records" below, and the
recovery hint a rejected crossing leaves for the resync that follows
it, described under "Recovering a Data Record Whose Header Was Lost."

Initialization
~~~~~~~~~~~~~~
The read process begins by creating a list of segment files that match
the given prefix and suffix. Each name is parsed back into its segment
file ID and the list is sorted on those IDs. Since the segment file ID
increases with time, the list is consequently sorted from oldest to
newest. Sorting the parsed IDs and sorting the names alphabetically give
the same order, because the ID is rendered as fixed-width zero-filled
hexadecimal; the parsed form is used because it is the order that is
actually meant. Processing starts with the oldest segment file and
proceeds to the newest one.

If the segment file list is empty, an error code is returned indicating that
the log could not be found.

Initialization opens no segment file. It leaves the reader with the
pending list, no current segment file, and resynchronization armed, so
that the first read finds the start of the first data record by the same
path a read recovering from a fault takes. There is one way into the data
rather than two, and the case of a log whose opening segment files are
already gone is handled on the ordinary path instead of needing its own.

Find the Next Data Record Start
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Finding the next data record starts with asserting that there is no
current segment file, i.e. there may not be an open segment file.

This process starts by trying to open the next segment file, which becomes the
current segment file. If this fails and there are no more items in the
segment file list, an error is returned indicating the log ended prematurely.
If the open fails and there are more items in the segment list, repeat
trying to open the next segment file.

If the next segment file could be opened, perform the usual segment file
header validation. Then:

o   If the ``remaining`` field value is greater than or equal to the
    size of the data section: the entire data section belongs to a
    data record that began in an earlier segment file which is not
    available (either because it was lost, or because we are resyncing
    after a fault), so no fresh record can be located here. Discard
    the segment and go back to trying to open the next segment file.

o   Otherwise the ``remaining`` field value is less than the size of
    the data section: skip past the first ``remaining`` bytes of the
    data section, which are the unrecoverable tail of a record from a
    prior segment, and treat the following byte as the first byte of a
    fresh data record. Note that ``remaining = 0`` -- the fresh-record
    boundary case -- is not special here: skipping zero bytes leaves
    the read position exactly at the fresh record's first byte.

Both of the cases above discard the record that continues into the
segment being resynchronized in. The ``remaining`` field says how many
of that record's bytes are still to come but not where the record
started, and without its data header there is no way to tell a whole
payload from the tail of one whose front is gone. Before applying them,
however, the reader must check the one case where arithmetic settles
it.

This process therefore has two outcomes, and the record-reading layer
must distinguish them:

o   A fresh start. The read position is at the first byte of a data
    record, its data header included, and reading proceeds normally.

o   A recovered start. The read position is at the first payload byte
    of a data record whose data header was lost with a missing segment
    file, and that payload's length is already known. There is no data
    header left to read.

Recovering a Data Record Whose Header Was Lost
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
A rejected crossing knows two things the resync that follows it cannot
work out for itself: which segment file the crossing opened, and how
many bytes the interrupted record still owed when the gap was found.
It must leave both behind as a recovery hint, and does so only when
the sequence check counted exactly one lost segment file and the
record's total size was already known, that being the only case the
recovery below can use. A rejection that does not meet both leaves no
hint, and the resync then falls back on the two cases above.

The hint is good for exactly one attempt. It describes the segment
file now at the front of the pending list, so the resync takes it when
it opens that file and discards it whether or not it applies: a hint
held over would be tested against a segment file it says nothing
about. A session boundary discards it too, along with the rest of the
per-session bookkeeping, since no record crosses one.

When the resync follows a crossing that was rejected for a gap of
exactly one segment file, and the segment now being examined is the one
that crossing opened, and its ``remaining`` field is non-zero, every
byte the missing segment held is accounted for:

o   The missing segment held a full data section. The segment after it
    continues a data record, so the missing segment ended part way
    through one, and a mid-record roll happens only when a segment file
    has reached ``seg_size_max``.

o   The data record the gap interrupted owed a known number of bytes,
    because its data header was read before the gap. Subtract those
    from the data section size; call the result the room the gap had
    for data records of its own.

o   If that room equals the format's data header size exactly, the gap
    held the data header of the record that continues into this segment
    and nothing else of it: no payload byte of that record, and no
    complete record ahead of it, because even a zero-length record
    costs a data header of its own. The record's payload therefore
    begins at the first byte of this segment's data section and is
    ``remaining`` bytes long. Return it as a normal data record: the
    read position is then already at the next record boundary and the
    resync flag is cleared.

Any other value for that room leaves a choice between payload bytes
lost from the front of the continuing record and whole records lost
ahead of it, which nothing on disk resolves; the record must then be
discarded as described above. Room smaller than a data header is one of
those values: the gap held the leading bytes of a header whose tail
begins this segment, and neither piece can be read without the other.

The recovery is attempted only when exactly one segment file is
missing. The size of a larger gap is no longer the obstacle -- every
segment file but a session's last is exactly ``seg_size_max`` bytes, so
a gap of *k* files held exactly *k* data sections -- but reaching the
record that continues out of such a gap means accounting for the whole
records that lay within it, which this specification does not require.
A reader may implement it; none is obliged to.

This recovery applies only to the ``VariableSimple`` format, whose data
header holds nothing but the payload length that ``remaining``
supplies. A ``VariableTsRc`` data header also carries the timestamp and
record count, which cannot be reconstructed, and a ``Fixed`` log has no
data header for a gap to swallow.

The record is read from there as any other, with one difference in its
bookkeeping: the bytes of the data header the gap swallowed count as
consumed, and the record's total size is that header's length plus the
recovered payload length. A recovered record is not confined to the
segment file it was found in, and a crossing within it is then checked
against the record as a whole, exactly as for a record whose data
header was read. Counting the lost header as unread bytes instead
would put every such check off by the header's length and reject a
sound crossing.

A Worked Example
^^^^^^^^^^^^^^^^
The error-recovery suite's ``combined_12-10`` scenario, and its
``hex-combined_12-10`` twin, exercise this. The log is
``VariableSimple`` with a ``seg_size_max`` of 63 bytes, so each data
section holds 10 bytes, and ten 12-byte records are written, each
costing a 4-byte data header and so 16 bytes of the record stream. The
second segment file, sequence 1, is deleted; it held stream bytes 10
through 19:

o   Record 1 keeps its data header, stream bytes 0 through 3, and its
    first six payload bytes, stream bytes 4 through 9, in sequence 0.
    Its last six payload bytes were in the deleted file.

o   Record 2's data header, stream bytes 16 through 19, was entirely
    within the deleted file. Its payload occupies stream bytes 20
    through 29, the whole of sequence 2's data section, and stream
    bytes 30 and 31 at the front of sequence 3's.

Reading record 1 exhausts sequence 0 with 10 of the record's 16 bytes
consumed, and crosses into sequence 2. The crossing fails both checks:
``remaining`` is 12 where the 6 bytes still owed were required, and the
sequence jumps from 0 to 2. The jump counts one lost segment file and
record 1's total size is known, so the reader leaves the hint --
sequence 2's segment ID, 6 bytes owed -- pushes that file back, and
reports record 1 truncated with the six payload bytes it did recover.

The resync reopens sequence 2 and finds the hint. The gap held one
10-byte data section; record 1 still owed 6 of those bytes, leaving 4
bytes of room, which is exactly one data header and no more. So the gap
held record 2's data header and nothing else of record 2, and sequence
2's ``remaining`` of 12 is the whole payload length rather than the
tail of a longer one. The reader starts the record with 4 bytes
consumed of a 16-byte total, reads 10 payload bytes from sequence 2,
crosses into sequence 3 -- whose ``remaining`` of 2 is what the record
still owes, and whose sequence follows -- and returns record 2 entire.
No byte of record 2 survived in the log outside its payload, and the
reader still produced its length.


Validating a New Segment File
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Each time the reader takes the next segment file from its pending list,
it must satisfy all of the following before becoming the current segment
file:

o   The file can be opened and its length obtained.

o   Its length is at least the segment file header length. A file too
    short to hold a header cannot be one.

o   The type is "tcslogsf".

o   The version is one this build can read, by the rule given under
    "Segment Header Format". This is a comparison of the parsed major and
    minor numbers and not a match against the literal string this build
    writes, which would refuse files it is required to accept.

o   The data format tag is one of the defined values, and its argument is
    non-zero when the tag is that of Fixed.

o   The segment ID matches the segment part of the segment file name.

o   The segment file size is less than or equal to the value of max size
    read from the segment file header.

A file failing any of these is skipped and the reader moves to the next
one in the pending list. It is skipped silently: no error reaches the
caller for the file itself, and no distinction is drawn between the
reasons, because to a reader a segment it cannot use is a segment it does
not have. The loss surfaces the way a deleted file's would, through the
sequence gap the surviving neighbours show, so a corrupt segment and a
missing one are reported alike. This is also why no error variant may
exist for these conditions: nothing would ever construct it.

At the end of reading the segment file header, the next position to read
will the beginning of the data section. The new segment file becomes the
current segment file.

Reading Data Buffers
~~~~~~~~~~~~~~~~~~~~
Data buffers are implemented as byte arrays and read from the data section.
If there is no current segment file, the next segment file is opened. If
there is no next segment file, an end of log indication is returned,
otherwise, the segment file header is read, propagating any errors.

As many bytes as are required to fill the data buffer are then read from the current location in the segment file.
If an error occurs, an error code is returned indicating the error and the
number of bytes successfully read into the beginning of the data buffer.
If the data buffer is not filled, the current segment file is closed, a
new one opened--propagating any errors--and reading to the data buffer
continued until the entire data buffer has been successfully read.

If there are more bytes in the read buffer to be read and either there are no
more segment files available, or there is another segment file available
but its session ID is different from the session ID of the segment file
from which the previously read bytes have been obtained,
an error indicating that the read has been truncated is returned, along
with a ReadResult value.

Segment Boundary Validation
~~~~~~~~~~~~~~~~~~~~~~~~~~~
Whenever a read that spans segment files crosses from one segment file
into the next, before consuming any bytes from the new segment's data
section the reader must confirm the following:

o   The new segment's ``remaining`` field equals the number of bytes
    of the current data record that were in the previous segment's
    tail. Concretely, if the reader has already consumed one or more
    bytes of the current record from earlier segment(s), the new
    segment's ``remaining`` must equal ``total_record_size -
    bytes_consumed``. If the reader has consumed zero bytes of the
    current record -- meaning the previous segment ended exactly at a
    record boundary and this is a boundary crossing rather than a
    mid-record crossing -- the new segment's ``remaining`` must be
    zero, marking a fresh record starting at the new segment's data
    section. Any other value means the new segment does not contain
    the continuation of the current record: either the current
    record's tail was in a segment file that has been lost, or the
    on-disk data was corrupted. (Segment IDs are wall-clock
    timestamps, not a dense integer sequence, so ID-based contiguity
    checks are not meaningful; the ``remaining`` field is the
    authority for in-record continuation.)

o   The new segment's sequence field equals the previous segment's
    sequence plus one. A jump means one or more segments between the
    two were lost. This check is required in addition to the remaining
    check because the remaining check is blind to losses that fall on
    record-aligned segment boundaries: in that case both surrounding
    segments show remaining = 0 and the remaining check silently
    accepts the crossing even though whole segments' worth of records
    have vanished. See the sequence field description under "Segment
    Header Format" for the full rationale. On sequence-jump the
    reader must respond identically to the remaining-field failure:
    close the segment, push its ID to the front of the pending list,
    set the resync flag, and return the read-truncated error.

o   The segment being left held a full data section. Every segment
    file but a session's last is exactly ``seg_size_max`` bytes, so one
    that ended early and is followed by another of its session was cut
    short, and the bytes it lost cannot be counted. Neither check above
    sees this: the sequence advances by one, and the new segment's
    ``remaining`` can equal what the current record still owes by
    coincidence, when it is in fact the tail of a later record --
    accepting the crossing would then splice that record's bytes onto
    this one's front and return the result as a record that was never
    written. The reader must reject the crossing as for the two failures
    above, reporting ``lost`` as zero since no segment file is missing,
    and must leave no recovery hint, the hint's arithmetic assuming the
    file before the gap was full. (Fuzzing found this; see "Fuzzing".)

The number of bytes still owed to the in-progress record cannot be
computed until the current record's data header has been fully decoded,
since Variable* record sizes come from the header itself. A crossing
part way through a header therefore has no owed-byte count to check
against, and that is the one case the writer does produce.

It must not be let through unchecked. The bytes after the boundary
would be spliced onto the partial header and whatever they decode to
returned as a record: in practice a segment identifier read as a
timestamp, giving a record dated decades away carrying a payload of
bytes that were never one. The check is deferred rather than skipped.

Every byte of the record consumed so far is a header byte, so the rest
of the header is its length less what has been read, and the new
segment's remaining field must cover at least that much. Whatever it
holds beyond that is the payload, which fixes the payload length
exactly. An intact log satisfies this by construction, remaining being
the writer's own count of the bytes of this record still to come. The
reader therefore:

o   Rejects the crossing at once if remaining is too small to hold the
    rest of the header.

o   Otherwise records the payload length that remaining implies, and
    checks it against the length the completed header decodes to. A
    disagreement means the bytes that finished the header were not this
    record's, and the crossing is rejected.

o   Rejects the crossing if a second crossing inside the same header
    implies a different payload length.

A rejection is handled exactly as any other failed crossing: the
offending segment is pushed back, resync is armed, and the read-
truncated error is returned. The record is lost and the resync picks up
at the next record the surviving segment can offer, which may be several
records further on.

This check is weaker than the others in one respect, and a reader should
not be written as though it were not. Every other crossing is validated
against a total learned from a header read before the gap, which is
evidence from the intact side of the damage. This one compares a value
derived from the damaged side against a header decoded from the damaged
side, so a garbage header that happens to decode to exactly the implied
length is accepted. That is a numeric coincidence rather than anything
an intact log can produce, but it is not the structural impossibility
the other checks rest on.

Both checks above run at a crossing and so cannot see segments lost
before the first segment of a session that survives: no crossing
reaches it. The reader must therefore also check, when it opens the
first segment it can read for a session, that that segment's sequence
field is zero. A non-zero value means that many segments were lost
ahead of it, and the reader must report the read-truncated error with
that count before returning any record from the session. The segment
itself is sound, so the reader keeps it and the records that did
survive are still returned by subsequent reads.

If the check fails, the reader must:

o   Record the recovery hint, when the sequence check counted exactly
    one lost segment file and the current record's total size was
    already known: the segment ID the crossing opened and the number
    of bytes the record still owed. See "Recovering a Data Record
    Whose Header Was Lost."

o   Close the newly opened segment file and push its segment ID back to
    the front of the pending list so it will be re-examined as the start
    of a fresh record.

o   Set the resync flag.

o   Return control to the record-reading layer with an error indicating
    that the read has been truncated, along with a ReadResult value.
    successfully read from the previous segment(s).

The record-reading layer will then, on the next call, honor the resync
flag by invoking "Find the Next Data Record Start" against the pushed-back
segment file, which uses that segment's own remaining field to locate a
fresh record boundary.

Skipping To Data Record End
~~~~~~~~~~~~~~~~~~~~~~~~~~~
In the case where the user supplied a buffer smaller than the length of the
telemetry data, it is necessary to skip over the rest of the data record
to find the segment file and data section data to find where the next
record begins. This is only done when data has been successfully read
into the user buffer, so errors at this stage will not affect the
status returned. If errors are encountered during skipping, however,
the resync flag is set to true to indicate error recovery must occur the next
time a record is
read.

Reading Data Records
~~~~~~~~~~~~~~~~~~~~
The reader owns a boolean resync flag, initialized to true when
LogRead::new() returns. Setting the flag to true on construction ensures
that the very first read finds a valid record start using "Find the Next
Data Record Start" rather than assuming the first pending segment file's
data section already begins on a record boundary.

The read function proceeds as follows:

1.  If no more items remain in the segment file list and no segment is
    currently open, return an end of log indication.

2.  If the resync flag is set, invoke "Find the Next Data Record Start."
    If it returns an error, leave the resync flag set and propagate the
    error to the caller -- the caller may retry, and the reader will
    resume the search on the next call. If it succeeds, clear the resync
    flag and continue.

3.  If step 2 reported a recovered start, the data header was the one
    the gap swallowed: take the payload length the recovery settled,
    count that header's length as consumed, and go to step 4 without
    reading anything. Otherwise, if the format has a non-zero data
    header, read it. If any read error occurs (I/O error, or a
    segment-boundary validation failure as described under "Segment
    Boundary Validation"), set the resync flag and propagate the
    error. Do not attempt to interpret partial header bytes.

4.  Using the payload length taken from the data header (or the fixed
    size, for Format::Fixed), read the telemetry data into the
    user-supplied buffer. If any read error occurs, set the resync flag
    and propagate the error. On success, if the number of bytes read
    matches the payload length and fit within the buffer, return the
    number of bytes read.

5.  If the payload length exceeded the caller's buffer, there is
    telemetry data remaining for this data record that did not fit. Skip
    to the end of that record. The number of bytes in the data section
    to skip is the difference between the payload length and the buffer
    size. If any error occurs during the skip, set the resync flag but
    do not disturb the ReadOverflow result -- the caller has already
    received valid bytes for this record, and the resync flag guarantees
    the next call will recover.

At every point where the resync flag is set on error, the reader is
guaranteed to make forward progress on the next call: "Find the Next Data
Record Start" either opens a new segment successfully (clearing the flag
and yielding the next record), or exhausts the pending list and returns
end of log. In no case may an error leave the reader pointing at a
position within a segment that would cause the next call to produce
garbage.

Public Data Structures
======================
Tcslog provides several public data structures used for operations on log
files. Some are interfaces, which requires that the user create structures
to implement log operations. Others provide results of various sorts.

Every signature below is the one the code must present, including the
mutability of the receiver: reading and writing both advance internal
state, so those methods take ``&mut self``.

LogWrite
--------
This interface is used for writing to logs. It is generic over the
WriteCallbacks implementation it was given, declared as
LogWrite<H: WriteCallbacks = ()>, so that the implementation is stored
inline and its methods are called without dynamic dispatch, and so that
LogWrite named without a parameter is a writer with no callbacks of its
own. Among its members are:

pub fn new(dir: &str, prefix: &str, suffix: &str, seg_size_max: u32, format: Format, handler: H) -> Result<LogWrite<H>, LogError>

    Begin writing a log, in a new session.

    dir             Name of the directory holding the segment files. It
                    must already exist; this function does not create it.

    prefix          String that is the first part of the segment file
                    names that make up the log file. Must not contain a
                    filesystem delimiter.

    suffix          String used as the end of the segment file name. Must
                    not contain a filesystem delimiter.

    seg_size_max    Maximum number of bytes in a segment file. It must be
                    strictly greater than the segment file header plus one
                    data header for the chosen format. A segment file that
                    could not hold a single data header would leave the
                    writer with nowhere to put a record.

    format          Format for segment files

    handler         An implementation of WriteCallbacks, whose methods
                    are called at various points in operations. The
                    writer takes ownership of it; () is the
                    implementation to pass for no callbacks at all.

    Every segment file already in dir whose name matches the prefix and
    suffix is handed to the send callback before the new session's first
    segment file is created. A new LogWrite therefore does not append to
    what it finds: it takes responsibility for the older files off the
    library's hands and starts a session of its own.

    The errors are TimerResolutionZero when the build-time timer
    resolution is zero, ClockError when the real-time clock does not read
    later than the UNIX epoch and so has not been set,
    TimestampOverflow when the clock is past the last time a Timestamp
    holds, PathDelimiterNotAllowed for a prefix or suffix holding a path
    separator, NameTooLong for one longer than PREFIX_SUFFIX_MAX_CHARS
    (16) characters, SegSizeTooSmall for a seg_size_max that is
    not strictly greater than the segment header plus one data header,
    FixedLenMismatch for Format::Fixed(0), InvalidPathname when dir does
    not name a directory, and IoError from directory enumeration, the
    send callback, segment file creation, or the header write.

pub const SEGMENT_FILE_HEADER_LEN: u32

    The length of the segment file header, in bytes. An alias for the
    crate-level constant of the same name, provided here because
    seg_size_max is specified relative to it.

pub fn session_id(&self) -> SegId

    The segment ID of this session's first segment file, which is the
    value written to the session ID field of every segment file in the
    session.

pub fn current_segment_id(&self) -> SegId

    The segment ID of the segment file being written.

pub fn timer_resolution(&self) -> u64

    How finely this writer believes its clock advances, in nanoseconds:
    the build-time TIMER_RESOLUTION to begin with, and whatever the
    widening rule under `Segment IDs`_ has raised it to since. A value
    above the one supplied says the supplied one was too small for this
    machine and is the figure the next build should be given.

pub fn last_meta(&self) -> Meta

    The metadata minted for the most recently written record. For
    Format::VariableTsRc this is how a caller learns the timestamp and
    record count that were stored, since those are generated as the data
    header is built rather than supplied by the caller.

pub fn handler(&self) -> &H

    The handler the writer was given, borrowed rather than returned.
    This is how a caller reads what its own callbacks have recorded
    while the writer is still open.

pub fn handler_mut(&mut self) -> &mut H

    The same, borrowed mutably. The writer invokes the handler only from
    new(), write(), flush(), clear() and its own drop, so a caller
    holding this borrow cannot interrupt a call in progress.

    These two borrow instead of returning the handler because a field
    cannot be moved out of a type with a destructor without unsafe code,
    which this library does not use. The last segment file is handed to
    send() by the writer's own drop, so state that must be read after
    the writer is gone belongs behind a reference or a shared handle the
    handler holds rather than in the handler itself. Passing &mut
    handler in place of the handler is the other way to arrange that;
    see WriteCallbacks_.

pub fn write_str(&mut self, msg: &str) -> Result<u32, LogError>

    Write the UTF-8 bytes of a string as one record, by calling write().

pub fn write(&mut self, msg: &[u8]) -> Result<u32, LogError>

    Write a byte array to the log file as one data record.

    self            Reference to LogWrite

    msg             Reference to array of bytes to write

    Returns the total number of bytes written, counting the per-record
    data header as well as the payload.

    The record may span segment files. Each time the current file fills,
    the send callback is invoked with its path and a fresh segment file
    is opened.

    When there is no current segment file, which is the state clear()
    leaves behind, a new session is started before the record is built.
    It must happen in that order: starting a session restarts the record
    count, so building the data header first would stamp this record
    with the cleared session's count and then issue that same number
    again to the record after it.

    The user callback function record_complete() is called after all
    bytes have been written. This may flush data if data integrity is
    the priority, otherwise it may do nothing if performance is the
    priority.

    FixedLenMismatch is returned if the format is Fixed(n) and the
    length of msg is anything other than n. A zero-length payload is
    that same error rather than one of its own, since zero differs from
    n like any other wrong length. PayloadTooLarge is returned if
    msg.len() exceeds RecSize::MAX, and also if the payload plus its
    data header would exceed the u32 this function returns -- a count
    that wrapped would understate what was written. IoError is returned
    as encountered, along with any error from creating a segment file on
    a roll or from the record_complete() and send() callbacks.

    No clock error can arise here. The real-time clock is read once, by
    LogWrite::new(), which refuses an unset one before the log exists;
    the timestamps and segment IDs this function mints come from the
    pairing that reading established and from the monotonic clock, which
    does not fail. ClockError is therefore a constructor error only.

pub fn flush(&mut self) -> Result<(), LogError>

    Flush buffered data for the current segment file to mass storage.
    Returns IoError if the underlying flush fails.

pub fn clear(&mut self) -> Result<(), LogError>

    Remove every one of this log's segment files from the directory,
    including the one being written.

    The current segment file is closed before any name is unlinked. Not
    every platform this library targets permits removing an open file,
    and closing it is also what makes clearing complete rather than
    partial: a log cleared down to its last segment still reads back as
    a log, which is not what a caller reclaiming storage asked for.

    The records in those files are discarded, including a record part
    way through being written. The send() callback is not called for any
    of them. That callback hands a segment file to user code, and these
    files are being thrown away rather than handed anywhere.

    The writer remains usable and is left with no current segment file.
    The next write() begins a new session, whose first segment file
    carries sequence zero and numbers its records from one. Beginning a
    new session is required rather than merely tidy: continuing the
    cleared session's numbering would leave a lone segment file claiming
    a position with nothing before it, which a reader must report as
    that many segment files lost.

    Until that write, current_segment_id() and session_id() still report
    the cleared session's identifiers, which name files that no longer
    exist.

    IoError is returned if directory enumeration or file removal fails.
    The current segment file is closed before either is attempted, so it
    is closed even when the removal that follows fails.

fn drop(&mut self)

    The Drop implementation, not an inherent method. If the current
    segment file has data in the data section, flush it and call the user
    callback function send(). Then proceed with the rest of processing
    drop is expected to do.

    A destructor has no way to report a failure and must not panic, so
    errors from the flush and from send() are discarded here. This is the
    one place in the library where an error is dropped rather than
    returned.

LogRead
-------
The LogRead interface is used for reading from logs. Its members include:

pub fn new(dir: &str, prefix: &str, suffix: &str) -> Result<LogRead, LogError>

    Open an existing log for reading. The directory must already hold at
    least one segment file matching the prefix and suffix.

    dir             Name of the directory holding the segment files

    prefix          String that is the first part of the segment file
                    names that make up the log file. Must not contain a
                    filesystem delimiter.

    suffix          String used as the end of the segment file name. Must
                    not contain a filesystem delimiter.

    The errors are PathDelimiterNotAllowed for a prefix or suffix holding
    a path separator, NameTooLong for one longer than
    PREFIX_SUFFIX_MAX_CHARS (16) characters, InvalidPathname when dir
    does not name a directory,
    NoSegmentFiles when no file in it matches the pattern, and IoError on
    directory enumeration failure.

pub fn read(&mut self, buf: &mut [u8]) -> Result<ReadResult, LogError>

    Read the next record's payload into buf.

    self            Reference to LogRead

    buf             Buffer to receive the payload

    If the payload is longer than buf, the first buf.len() bytes are
    copied and ReadOverflow is returned carrying that same count, so the
    caller can tell a filled buffer from a complete record. The rest of
    the payload is discarded so that the following read begins at the
    next record rather than in the middle of this one.

    Eof is returned when the segment list is exhausted, SessionEnd once
    at each session boundary, ReadTruncated when a mid-record gap or
    corruption is found, and IoError on underlying failure. On any
    failure other than Eof, SessionEnd, and ReadOverflow the reader arms
    its resynchronization flag and gives up any partly opened segment, so
    that the next call recovers as described under "Find the Next Data
    Record Start." ReadOverflow is not a failure of that kind: the
    segment stays open and the read position stays valid.

pub fn read_str(&mut self, buf: &mut [u8]) -> Result<ReadResult, LogError>

    Equivalent to read(), named for callers whose payloads are UTF-8
    text. It takes the same byte buffer, since a partially recovered
    payload need not be valid UTF-8.

pub fn iter(&mut self) -> LogReadIter<'_>

    An iterator over the remaining records, yielding Record values. A
    Record owns its payload, so the iterator is a convenience that gives
    up the crate's no-allocation guarantee; read() is what a caller bound
    by that guarantee uses.

    Records are read into a buffer of the iterator's own, fixed at 64
    KiB, and a payload longer than that is yielded cut to it. Session
    boundaries are skipped, as are records of which no byte survived. A
    record of which some bytes survived must be yielded with truncated
    set rather than skipped or handed over unmarked: the bytes are real
    telemetry, and the mark is what keeps the front of a record from
    passing as the whole of one.

    Iteration ends at the end of the log and also at an I/O failure,
    which an iterator cannot hand back. Two things therefore cannot be
    reached through this interface -- the count of files a loss cost,
    which has no place on a record, and the difference between a
    finished log and failed storage -- and read() is where a caller
    needing either goes. That is the price of the convenience, and it is
    why iter() is offered alongside read() rather than in place of it.

pub fn current_header(&self) -> Option<&SegmentHeader>

    The header of the segment file now open, or None whenever none is:
    before the first read, and after a read that returned Eof,
    SessionEnd, or ReadTruncated. A ReadOverflow leaves the segment open.

pub fn segments_opened(&self) -> u64

    The number of segment files the reader has opened. A record spanning
    several segments only ever reports the one it ended in, so this tally,
    not a count of headers seen by the caller, is what describes a log's
    extent.

pub fn last_meta(&self) -> Meta

    The metadata of the record most recently decoded. A read that ends
    in ReadOverflow, or in ReadTruncated with bytes recovered, has put
    the front of a record in the caller's buffer and returned an error
    rather than a ReadResult; this is that record's metadata. A record
    whose data header was lost with the segment file carrying it
    reports Meta::VariableSimple. Before the first read it reports
    Meta::VariableSimple.

pub fn take_opened_headers_into(&mut self, out: &mut [SegmentHeader]) -> usize

    Move the oldest retained headers into out, as many as fit, and
    return how many. Those that do not fit stay retained, in order, for
    the next call. This allocates nothing, which is why the C/C++
    interface offers it rather than take_opened_headers().

pub fn collect_opened_headers(&mut self, enable: bool)

    Ask the reader to retain the header of every segment file it opens.
    Retention is off by default and must be, because the headers
    accumulate until taken and a caller that never takes them would grow
    the buffer without bound.

pub fn take_opened_headers(&mut self) -> Vec<SegmentHeader>

    Remove and return the headers retained since the last call. Taking
    them before examining a read's result puts each header ahead of the
    records it carried, and lets a read that ended the log still report
    the segments it opened.

LogError
--------
    Enum used to return error values. Its variants are:

    ClockError

        The real-time clock did not read later than the UNIX epoch when
        LogWrite::new() was called, so it has not been set.

    Eof

        No more data records are available.

    FixedLenMismatch

        The format is Fixed(n) and the payload length is not n. A
        zero-length payload under Fixed(n) is this error. It is also
        returned for a format of Fixed(0), which no log may use.

    InvalidHeader

        The segment file header did not match the on-disk layout: the
        type field is not "tcslogsf", or the format tag is not one of the
        defined values, or it is Fixed with a length of zero.

    InvalidPathname

        The prefix and suffix cannot be combined with a segment file ID
        and a directory name to form a valid path name, or the named
        directory is not one.

    IoError(io::Error)

        An error occurred from an I/O operation.

    NameTooLong

        The prefix or suffix is longer than PREFIX_SUFFIX_MAX_CHARS (16)
        characters.

    NoSegmentFiles

        No file in the directory matches the prefix and suffix, so there
        is no log there to read.

    PathDelimiterNotAllowed

        The prefix or suffix contains a path separator.

    PayloadTooLarge

        A payload larger than RecSize::MAX was supplied to a write, or
        one whose length plus its data header exceeds the byte count
        write() returns.

    ReadOverflow(u32)

        There was too much telemetry data in the data record to fit in
        the supplied buffer. The value indicates the actual number
        of bytes or characters placed in the buffer.

    ReadTruncated { lost: u64, n: RecSize }

        A crossing between segment files found a continuation that does
        not belong after the current one: a gap in the sequence, or a
        remaining field that does not match the bytes still owed to the
        record in progress. The record was cut short and the next read
        resynchronizes.

        lost is how many segment files the sequence shows are missing at
        that crossing, and is zero when the sequence is intact and the
        crossing was refused because the surviving segment is itself
        corrupt or short. n is how many payload bytes of the cut-short
        record reached the front of the caller's buffer; those bytes are
        real telemetry and the caller may use them. It is zero when the
        record was cut short before any payload was reached, which is the
        case while a data header was being decoded and ahead of a
        session's first surviving segment.

    SegSizeTooSmall

        The requested seg_size_max is not strictly greater than the
        segment file header plus one data header for the format in use.
        This must not take any argument.

    SessionEnd

        All records from a previous session have been read and a segment
        file header has been read with a different session ID. The next
        read operation will return the first record of the next session,
        if there is one.

    TimerResolutionZero

        The build-time timer resolution is zero, so segment ID generation
        could not make progress, and doubling zero cannot change that.
        Zero is what an unset TIMER_RESOLUTION leaves, so this is what a
        dependent that has supplied no value sees.

    TimestampOverflow

        The clock is at or past 2554-07-21T23:34:33.709551615Z, the last
        time a Timestamp holds, so neither a segment ID nor a record
        timestamp can be minted.

    VersionMismatch

        The segment file was written by an incompatible version of
        Tcslog.

    No variant may exist that nothing constructs. A variant for a
    condition the code has chosen not to distinguish is dead code under a
    name that suggests coverage the library does not have: either the
    check that raises it exists, or the variant does not.

ReadResult
----------
    Structure returning the result of a read operation. It has the following
    elements:

    n

        Number of bytes stored in the buffer, of type RecSize. This may
        be less than or equal to the buffer size.

    meta

        Object of type Meta containing format-specific data.

Record
------
    One record's payload together with its metadata, produced by
    LogRead::iter(). It holds meta, of type Meta; payload, which owns its
    bytes; and truncated, a bool. This is the one public structure that
    allocates, which is why the iterator that yields it is offered
    alongside read() rather than in place of it.

    truncated must be false for a record handed over entire and true
    when the bytes in payload are the front of a record whose remainder
    did not reach the iterator, whether because a segment file carrying
    it was lost or damaged or because the record was longer than the
    iterator's buffer. The field is required rather than a convenience:
    the bytes of a partial record cannot be told from a whole record's,
    the library's contract is that a loss is reported and not hidden,
    and an unmarked partial record is the quiet substitution of a
    smaller log for the real one that read() exists to refuse. A caller
    needing to know why a record is short, or how much went missing,
    uses read().

Meta
----
    Enum specifying a Format-dependent result from a read:

    Fixed

        The log file uses fixed-length records.

    VariableSimple

        The record uses a variable length record with no additional metadata

    VariableTsRc(Timestamp, RecordCount)

        This record uses a variable length record with a timestamp
        and record count.

Format
------
    Enum selecting how records are laid out in the data section, with
    variants Fixed(RecSize), VariableSimple, and VariableTsRc as
    described under "Segment Header Format". It provides tag(), the
    single byte stored in the segment header, which is 0, 1, and 2 in
    that order; fixed_len(), the n of Fixed and zero for the others; and
    data_header_len(), the on-disk size of one data header, which is
    zero, four, and eighteen bytes respectively; data_header_len_in(minor)
    gives it for a file of an earlier minor format version, sixteen for a
    VariableTsRc file of version 1.0.

SegmentHeader
-------------
    The in-memory form of a segment file header, holding segment_id,
    session_id, max_size, remaining, format, and sequence as described
    under "Segment Header Format", and version_minor, the minor number of
    the format version the file was written in, which decides the length
    of its VariableTsRc data headers. It converts to and from the on-disk
    byte encoding and reads from and writes to a stream, rejecting a
    header that does not match the layout. It also reports the data
    section length implied by a given maximum size, so that callers need
    not repeat the subtraction.

Version Constants
-----------------
    VERSION_MAJOR, VERSION_MINOR and VERSION_PATCH, the three numbers of
    the on-disk format this build writes and reads, are public, so that a
    caller can report the version or refuse a log it was not built for
    without parsing a segment file itself. All three are written to the
    version field of every segment header. The first two are what the
    compatibility rule under "Segment Header Format" compares against;
    the patch number is stored and reported but takes no part in that
    decision, which is why it is published alongside them rather than
    left internal.

RecSize, Timestamp, and RecordCount
-----------------------------------
    RecSize is the type used to contain the size of the telemetry portion
    of a data record. For the on-disk format version 1.0.0 it is defined
    to be u32. Timestamp and RecordCount are the types of the two
    VariableTsRc metadata fields, both u64: a Timestamp is nanoseconds
    since the UNIX epoch, and a RecordCount is one for a session's first
    record and one more for each record after it. A RecordCount is
    stored in 48 bits (32 in version 1.0 files), and RECORD_COUNT_MAX,
    2^48 - 1, is the largest; see "Data Header Format".

WriteCallbacks
--------------
    This trait declares the callbacks used during log writing
    operations. An implementation is whatever the callbacks need to
    reach -- a radio handle, a queue of files awaiting a downlink pass,
    a counter -- and every method takes &mut self, so they reach it.
    Through 0.2.x this was a structure of three bare fn pointers, which
    had nowhere to keep any such state.

    LogWrite is generic over the implementation rather than holding a
    trait object, so the implementation is stored inline in the writer
    with no heap allocation, and a call costs what calling the method
    costs rather than an indirect call through a pointer.

    send is the one method with no default and must be implemented. A
    log that never sends fills its directory, and the bound on storage
    is the whole reason the log is segmented, so not sending is required
    to be something the caller states rather than something a default
    does quietly. () implements the trait with a send that does nothing,
    which is where that statement is made, and () is LogWrite's default
    type parameter, so LogWrite named without one is a writer with no
    callbacks. The other two methods have defaults, so an implementation
    names only what it wants beyond send.

    &mut H implements the trait for any implementation H, so a caller
    may lend an implementation rather than give it up and read its state
    once the writer has been dropped. The writer's drop hands the last
    segment file to send, so a count kept in an implementation the
    writer owns cannot be read after that, where one the caller still
    holds can. The other way to reach it is LogWrite_'s handler and
    handler_mut, which borrow what the writer owns while it is still
    open.

    record_complete(&mut self, file: &mut File) -> std::io::Result<()>

        Called after each data record is written, with the segment file
        the record ended in. It is up to the implementation what this
        does. It may flush the given file, do nothing, or do something
        else.

        That choice is a trade: flushing trades throughput for a smaller
        window in which an unplanned reset loses the record, and doing
        nothing makes the opposite trade, which is why the library does
        not make it. The default does nothing.

        An error returned here reaches the caller of the write that
        triggered the callback.

    send(&mut self, path: &Path) -> std::io::Result<()>

        Transfer ownership of a segment file from Tcslog to user code.
        Called with the full path of a segment file whose data section
        has filled, and also with each pre-existing segment file that
        LogWrite::new() finds.

        User code may do anything appropriate, such as:

        o   Compress the file and move it to another location

        o   Downlink the file

        o   Notify controllers that the file is now completed.

        Upon return, the file must be deleted or renamed such that there is not
        file with the given path name and that it does not match the pattern
        for any segment file names for this log.

        The cheapest way to satisfy that is a rename to a name that
        cannot be a segment file name of this log, which within a
        directory is a metadata operation where a copy is not. It also
        takes the file out of what a later LogWrite::new() has to look
        at: constructing a writer enumerates the directory, parses the
        identifier out of every matching name and sorts them, and that
        one scan is both what finds the files to hand over here and what
        seeds the writer's clock. A send that leaves files in the log's
        namespace makes every later LogWrite::new() pay for all of them,
        and hands each of them over again.

        This function may perform other operations. It may, for example,
        be helpful to flush data to the file in order to reduce the chance
        of corruption due to a system restart.

        An error returned here says the storage bound the log was given
        has stopped holding, so it reaches the caller of the write that
        triggered the callback rather than being swallowed.

    timer_resolution_adjusted(&mut self, resolution_ns: u64)

        Called when the timer resolution has been widened, with the value
        now in force in nanoseconds. See `Segment IDs`_ for when a
        widening is concluded. It is called once per doubling, and not
        for a first collision, which computes no new value, nor once the
        value has saturated and a doubling leaves it unchanged.

        It returns nothing, and the writer waits and retries whatever the
        implementation does, so it is a notification rather than a
        decision. That leaves the choice of what a widening means with
        user code, and the two reasonable answers differ.

        A deployed system will usually record the value and continue. The
        widening is the writer correcting itself: the log is unharmed and
        every record is written, so stopping telemetry over it would
        trade a sound log for no log.

        A system under development will usually prefer the opposite. A
        too-small value is a configuration fault, and the easiest place
        to act on it is where it was found, so an implementation that
        panics or aborts here stops the program with the faulty value in
        hand. That is why this is a callback rather than something the
        library decides: the same code must be able to behave both ways.

        The default takes the conservative half, printing a message
        naming the new value on standard error and returning, so the log
        keeps being written and the figure is not lost. Silence would be
        the wrong default: a widening says the build was given a value
        this machine does not meet, and nothing else makes that visible.
        The value passed is the one to put in TIMER_RESOLUTION for the
        next build.

SegId
-----
This is the data structure that holds the segment file ID. Segment file IDs
are based on u64 values and are times since the UNIX epoch, so they
increase but are not dense: they cannot be used to count segment files or
to detect a gap, which is what the sequence field of the segment header is
for. What makes them increase is the writer's own clock rather than the
real-time clock, which can be stepped backwards; see `Segment IDs`_.

Using an u64 value as the segment ID assures that a huge number of segment
files can be created. Nanosecond timestamps that fit in a u64 run to
2554-07-21T23:34:33.709551615Z, so a log's segment IDs cannot collide
within any plausible mission. All ones is kept back as the end of that
range: a clock reading there or later is not a time the log can record,
and the writer's clock reports TimestampOverflow rather than stopping at
the last value, which would mint the same segment ID again and again and
stamp every later record with one time.

Converting this value into a string yields something of fixed length, with
a value known as SegId::STR_LEN, which is 19: sixteen hexadecimal digits
and the three dashes that group them.

SeqId
-----
The type of the segment header's sequence field, wrapping a u64. It offers
a zero constant for the value that opens a session, a saturating step to
the next value, and conversion to and from little-endian bytes for the
header. The step saturates rather than wrapping, because a sequence that
wrapped to zero would present itself as the first segment of a session.

Free Functions
--------------
    format_timestamp(ts: Timestamp) -> String

        Render a Timestamp as an ISO 8601 UTC date and time with
        nanosecond precision, for example 2026-09-21T16:45:12.123456789Z.
        The conversion is done in the crate rather than through a
        date-and-time crate, so that the dependency set stays minimal.
        It allocates the String it returns.

    write_timestamp<W: fmt::Write + ?Sized>(w: &mut W, ts: Timestamp) -> fmt::Result

        The same rendering written to w, allocating nothing. Every
        rendering is TIMESTAMP_STR_LEN (30) characters, since a u64 of
        nanoseconds reaches only the year 2554.

    record_trailer(payload_len: usize, meta: Meta) -> String

        Render a record's length and its format-specific metadata as the
        parenthesised trailer the binaries print after a payload. Both
        tcslog-gen and tcslog-dump use it, so a record reads the same
        coming out as it did going in.

The C/C++ Interface
===================
``tcslogc`` in this workspace presents ``LogWrite`` and ``LogRead``
to a C or C++ caller. It is a separate crate because a C interface must be
built as a ``cdylib`` and a ``staticlib``, which a crate cannot be
conditionally, and because the ``unsafe`` an ABI needs is then confined
to it: the library crate itself contains none.

The header, ``tcslogc/include/tcslogc.h``, is generated from the crate's
source by ``cbindgen`` and is not written by hand. ``make header``
regenerates it and ``make check`` fails if it is out of date, so a
header that no longer describes the binding cannot reach a caller.

cbindgen copies each function's doc comment as rustdoc has it, so
``tcslogc/rustdoc_to_doxygen.py`` rewrites the comments' ``# Arguments``
and ``# Returns`` sections as Doxygen ``@param`` and ``@return``
commands, which is what a C or C++ reader's tools understand.

The header must compile as C11 and as C++11 and mean the same in both:
its functions are declared inside ``extern "C"`` when compiled as C++,
and its enums are given a fixed underlying type there, so a C++ caller
includes it, calls it, and links it exactly as a C caller does. Every C
example and test program is written in the common subset of the two
languages and is compiled as both.

Calling Convention
------------------
Every function returns a status, and every value the caller wants back
is written through an out-parameter. No function reports a failure by
returning a value that could also be data, and no out-parameter is
written on a failure except where this specification says otherwise.

A function must not let a panic unwind into C, that being undefined
behaviour. Each one catches a panic and reports ``TCSLOG_STATUS_PANIC``
instead. A caller that sees it must treat the handle as unusable: the
panic happened part way through an operation and the binding cannot say
how far.

Handles are opaque. ``tcslog_write_open`` and ``tcslog_read_open``
produce one and leave ``*out`` null if they fail; ``tcslog_write_close``
and ``tcslog_read_close`` release one and accept null, as ``free``
does. A handle must not be used after it has been closed.

Strings are NUL-terminated and must be valid UTF-8, a log's directory,
prefix, and suffix all being Rust strings underneath. One that is not is
refused with ``TCSLOG_STATUS_NOT_UTF8`` rather than replaced or
truncated.

Functions Taking No Handle
--------------------------
Three functions are not operations on a log and so take no handle. They
are what a caller needs before it has one, and none of them can fail:

o   ``tcslog_segment_file_header_len`` returns the bytes a segment file's
    own header occupies. ``seg_size_max`` must leave room for this and
    for one data header, so this is the floor a caller computes its own
    figure from rather than hard-coding a number this build might not
    agree with.

o   ``tcslog_format_version`` writes the stored format version this build
    reads and writes, through three ``uint32_t`` out-parameters, any of
    which may be null for a caller wanting only some of them. It is the
    C route to the three version constants, and exists for the same
    reason they are public: a caller can report the version, or refuse a
    log it was not built for, without parsing a segment header itself.
    The compatibility rule it feeds is the one under "Segment Header
    Format" -- major equal, minor no greater.

o   ``tcslog_status_str`` returns a static NUL-terminated description of
    a status, never null and never needing to be freed. An unrecognized
    value must give a string rather than null, so that a caller compiled
    against an older header still prints something.

Three more render and parse the text forms a log uses, and allocate
nothing:

o   ``tcslog_seg_id_format(id, buf, cap)`` renders an identifier as
    SegId's Display does, and ``tcslog_seg_id_parse(text, out)`` parses
    it as SegId::parse() does, refusing other text with
    ``TCSLOG_STATUS_INVALID_PATHNAME``.

o   ``tcslog_format_timestamp(ts, buf, cap)`` renders a timestamp as
    format_timestamp() does, through write_timestamp().

A rendering has a fixed length, ``TCSLOG_SEG_ID_STR_LEN`` (19) or
``TCSLOG_TIMESTAMP_STR_LEN`` (30), and the buffer must hold that and a
NUL. A shorter one must be refused with
``TCSLOG_STATUS_BUFFER_TOO_SMALL`` before anything is written to it,
rather than truncated: a truncated identifier names a different file.

Queries
-------
Every query a LogWrite or LogRead offers a caller has a function here,
so that a C/C++ caller can learn what a Rust caller can:

o   ``tcslog_write_session_id``, ``tcslog_write_current_segment_id`` and
    ``tcslog_write_last_meta``; ``tcslog_read_segments_opened``,
    ``tcslog_read_last_meta`` and ``tcslog_read_current_header``.
    Metadata is reported in a ``TcslogRecordMeta`` of ``meta``,
    ``timestamp`` and ``record_count``, and a header in a
    ``TcslogSegmentHeader`` whose ``format_tag`` and ``fixed_len`` give
    its Format. ``tcslog_read_current_header`` sets an ``int``
    ``*present`` to 0, and leaves the header alone, when no segment file
    is open.

o   ``tcslog_read_collect_opened_headers`` and
    ``tcslog_read_take_opened_headers``. The latter is
    take_opened_headers_into(), filling a caller's array of ``cap``
    entries and writing the count to ``*n``, so that taking headers
    allocates nothing.

What is not offered is what a C/C++ caller has no use for: handler()
and handler_mut(), the caller holding its own ``ctx``; SegmentHeader's
byte encoding and SeqId, which are for tools that take segment files
apart; and record_trailer(), the support binaries' output format.

Status Codes
------------
The numbers are ABI. Once a C program has been compiled against the
header they are fixed, so a code's value must never change and a new
code must only ever be added after the last. Nothing may be removed: a
code that stops being produced keeps its number.

The first five are not failures. They are what the library reports as
news about the telemetry, and a caller continues after each -- though
after ``TCSLOG_STATUS_READ_OVERFLOW`` it continues at the following
record, the overflowed one having been skipped past:

.. table:: The status codes that are not failures

   ==== ================================ ============================================================
   Code Name                             Meaning
   ==== ================================ ============================================================
   0    ``TCSLOG_STATUS_OK``             The call did what was asked.
   1    ``TCSLOG_STATUS_EOF``            No more records. A read loop ends here.
   2    ``TCSLOG_STATUS_SESSION_END``    Writing stopped and started again; read again.
   3    ``TCSLOG_STATUS_READ_TRUNCATED`` Telemetry lost; ``n`` and ``lost`` say how much. Read again.
   4    ``TCSLOG_STATUS_READ_OVERFLOW``  Record larger than the buffer; ``n`` is its captured front.
   ==== ================================ ============================================================

The rest are failures. Each maps one-to-one onto a ``LogError``
variant, except the last five, which the binding itself produces:

.. table:: The failure status codes

   ==== ============================================ ==========================================
   Code Name                                         ``LogError``
   ==== ============================================ ==========================================
   5    ``TCSLOG_STATUS_CLOCK_ERROR``                ``ClockError``
   6    ``TCSLOG_STATUS_FIXED_LEN_MISMATCH``         ``FixedLenMismatch``
   7    ``TCSLOG_STATUS_INVALID_HEADER``             ``InvalidHeader``
   8    ``TCSLOG_STATUS_INVALID_PATHNAME``           ``InvalidPathname``
   9    ``TCSLOG_STATUS_IO_ERROR``                   ``IoError``
   10   ``TCSLOG_STATUS_NO_SEGMENT_FILES``           ``NoSegmentFiles``
   11   ``TCSLOG_STATUS_PATH_DELIMITER_NOT_ALLOWED`` ``PathDelimiterNotAllowed``
   12   ``TCSLOG_STATUS_PAYLOAD_TOO_LARGE``          ``PayloadTooLarge``
   13   ``TCSLOG_STATUS_SEG_SIZE_TOO_SMALL``         ``SegSizeTooSmall``
   14   ``TCSLOG_STATUS_TIMER_RESOLUTION_ZERO``      ``TimerResolutionZero``
   15   ``TCSLOG_STATUS_VERSION_MISMATCH``           ``VersionMismatch``
   16   ``TCSLOG_STATUS_NULL_ARGUMENT``              none: a null pointer where one is required
   17   ``TCSLOG_STATUS_NOT_UTF8``                   none: a string that is not UTF-8
   18   ``TCSLOG_STATUS_PANIC``                      none: a panic caught at the boundary
   19   ``TCSLOG_STATUS_INVALID_FORMAT``             none: a ``format_tag`` outside the three
   20   ``TCSLOG_STATUS_BUFFER_TOO_SMALL``           none: a text buffer too short for the text
   21   ``TCSLOG_STATUS_NAME_TOO_LONG``              ``NameTooLong``
   22   ``TCSLOG_STATUS_TIMESTAMP_OVERFLOW``         ``TimestampOverflow``
   ==== ============================================ ==========================================

``tcslog_status_str``, above, renders any of these at runtime, including
a value this build does not recognize.

Record Formats
--------------
``tcslog_write_open`` takes the format as a ``uint32_t`` tag, with the
library's own values: 0 fixed, 1 variable-simple, 2 variable-tsrc. The
header declares them as ``TcslogFormat`` for naming, but the parameter
is the integer type rather than the enum: a value outside the three
would be an invalid enum, and refusing it as
``TCSLOG_STATUS_INVALID_FORMAT`` is required instead.

What a Read Produces
--------------------
``tcslog_read_record`` fills a ``TcslogReadResult`` whatever it returns,
so its fields can be read without first checking the status. Which of
them mean anything does depend on the status:

o   ``n`` is the payload bytes placed in the caller's buffer, which are
    real telemetry whichever status came with them: the whole record on
    ``TCSLOG_STATUS_OK``, the bytes recovered of a record cut short on
    ``TCSLOG_STATUS_READ_TRUNCATED``, and the front of a record too large
    for the buffer on ``TCSLOG_STATUS_READ_OVERFLOW``. In that last case
    the rest of the record was skipped, so the next read starts at the
    record after it.

o   ``meta`` says which of the three metadata shapes the record had, and
    ``timestamp`` and ``record_count`` hold the timestamp and the
    position in the session when it is the variable-tsrc shape. They are
    zero otherwise, rather than left as they were. All three are filled
    whenever ``n`` is non-zero, from LogRead::last_meta() when the
    status is ``TCSLOG_STATUS_READ_TRUNCATED`` or
    ``TCSLOG_STATUS_READ_OVERFLOW``, so the front of a record is
    described as a whole one would be.

o   ``lost`` is the number of segment files found missing, on
    ``TCSLOG_STATUS_READ_TRUNCATED``. It is zero where a record was cut
    short with no file missing at all, which is a truncation the sequence
    cannot explain.

Callbacks
---------
A writer is given its callbacks when it is opened, in a
``TcslogCallbacks`` holding the three function pointers and the ``void
*ctx`` each is handed back. Any pointer may be null, which is that
callback unset, and the structure itself may be null for none.

The structure must be copied into the writer rather than borrowed: the
caller's own may be reused or discarded the moment the open returns, so
overwriting it afterwards must not reach the writer. The ``ctx`` it
holds is the caller's, used until the writer is closed and owned by
nothing here, so it must outlive the writer. ``ctx`` is never examined:
null, a pointer to anything, or an integer cast to a pointer are all
alike to the binding.

Each writer therefore has its own callbacks and its own context, which
is the point: two logs in one process may have different ones. On the
Rust side this is ``WriteCallbacks``, which the binding implements once,
holding the C function pointers and the context for the writer it
belongs to.

Handing a file to ``send`` must not allocate. The writer's handler
reserves, when it is opened, a buffer long enough for the longest path
the log can name, and builds each NUL-terminated path in it. A
callback's non-zero return becomes a bare ``io::ErrorKind``, which does
not allocate either.

The C++ Interface
-----------------
The C/C++ interface as C++ classes is a section of ``tcslogc.h`` itself,
under ``#ifdef __cplusplus`` after the C declarations: one header serves C
and C++, never a ``.h`` and a ``.hpp`` for one interface. It is written by
hand in ``tcslogc/cpp-section.inc``, and ``make header`` puts it inside the
generated header's include guard (``tcslogc/add_cpp_section.py``), so that
``make check`` holds the whole header to its sources. It must be inline
C++11, must build with ``-fno-exceptions -fno-rtti``, and
must allocate nothing.

``tcslog::LogWrite`` and ``tcslog::LogRead`` own a handle each. They are
closed until ``open`` succeeds, closed by ``close`` and by their
destructors, and movable but not copyable, so a handle is closed exactly
once. Every method returns the C status and is named for the Rust
method it reaches; values come back through reference parameters.
``tcslog::Format`` gives the three formats as ``fixed(n)``,
``variable_simple()`` and ``variable_ts_rc()``.

Callbacks are the methods of a class derived from
``tcslog::WriteCallbacks``, whose own methods do nothing. They are not
virtual. ``LogWrite::open`` is a template over the handler's type, and
installs a method only when that type defines it rather than inheriting
it, so an unset callback is null to the library as it is in C. The
handler is the ``ctx``.

``tcslogc/examples/wrapper.cpp`` tests it, built with ``-pedantic
-fno-exceptions -fno-rtti`` and with a global ``operator new`` that
counts, which must read zero at the end.

The Python 3 Interface
======================
``tcslog-py`` presents ``LogWrite`` and ``LogRead`` to Python 3 as the
``tcslog`` package. It is pure Python over ``ctypes``, calling the
functions of the C/C++ interface in the shared library ``tcslogc``
builds, so it requires nothing compiled beyond that library and nothing
outside the standard library. It covers what the C/C++ interface
covers.

The library is found by looking, in order, at the ``TCSLOG_LIB``
environment variable, which names the file; beside the package; on the
system loader's search path; and in ``target/release`` then
``target/debug`` of the repository the package sits in.

Names
-----
Names follow the Rust crate: ``LogWrite``, ``LogRead``,
``WriteCallbacks``, ``Format``, ``Meta``, ``ReadResult``, ``Record``,
``LogError``, and methods ``write``, ``write_str``, ``flush``,
``clear``, ``timer_resolution``, ``session_id``,
``current_segment_id``, ``last_meta``, ``read``, ``read_str``,
``iter``, ``segments_opened``, ``current_header``,
``collect_opened_headers`` and ``take_opened_headers``. Alongside them
are ``SegmentHeader``; ``SegId``, an ``int`` whose ``str`` is its
rendering, with ``SegId.parse``; ``RecordMeta``, what ``last_meta``
returns; and ``format_timestamp``. ``LogWrite(...)`` and
``LogRead(...)`` take the arguments ``new`` takes, and both close on ``close()``, at the end of a
``with`` block, or when collected. ``Format.fixed(n)``,
``Format.VARIABLE_SIMPLE`` and ``Format.VARIABLE_TS_RC`` are the three
formats. ``format_version()``, ``segment_file_header_len()`` and
``status_str()`` are the functions taking no handle; ``Status`` holds
the C status numbers.

Errors
------
Every status but ``TCSLOG_STATUS_OK`` is raised as an exception: a
subclass of ``tcslog.LogError`` named after the corresponding LogError
variant, or after the status for the four only the binding reports
(``NullArgument``, ``NotUtf8``, ``Panic``, ``InvalidFormat``), each with
a ``status`` attribute holding its number. ``ReadTruncated`` carries
``n`` and ``lost``, ``ReadOverflow`` carries ``n``, and both carry
``result``, a ``ReadResult`` describing the bytes that reached the
buffer.

Reading and Writing
-------------------
``LogRead.read(buf)`` reads into ``buf``, which must be a writable
buffer the caller owns, and returns a ``ReadResult`` of ``n``, ``meta``,
``timestamp`` and ``record_count``. ``LogWrite.write(msg)`` takes any
bytes-like object and returns the bytes the record occupied, its data
header included. ``LogRead.iter()`` yields ``Record`` values of
``meta``, ``payload``, ``truncated``, ``timestamp`` and
``record_count``, behaving as LogRead::iter() does.

Callbacks
---------
A writer's callbacks are the methods of a ``WriteCallbacks`` subclass:
``send(path)``, ``record_complete(fd)`` and
``timer_resolution_adjusted(resolution_ns)``. Only a method the
subclass overrides is installed; any other is passed to the C/C++
interface as null. The handler object is the context, so each writer
has its own. A method reports failure by raising; the exception must not
cross into C, so it is caught, the callback returns non-zero, and the
call that triggered it raises ``IoError`` with the caught exception as
its ``__cause__``.

Allocation
----------
The package must keep allocation off the per-record path as far as
Python allows. Each handle keeps the out-parameters it passes to C for
its whole life. ``read`` and ``write`` keep the ctypes view of a
writable buffer until a different one is passed or the handle is
closed, so a buffer passed again needs no new view; holding the view
pins the buffer, which is what keeps the address valid. ``bytes`` are
passed to C in place.

What Python cannot avoid must be documented in the package and in the
user manual: the objects every return value and every exception is; a
copy of a read-only buffer other than ``bytes`` before a write; the
objects a callback's arguments need; the handle and its ctypes callback
objects at open; and ``iter``'s buffer and per-record ``bytes``.

``send`` and ``record_complete`` return an ``int``: zero for success,
and anything else makes the write that triggered the callback report
``TCSLOG_STATUS_IO_ERROR``. ``record_complete`` is handed a file
descriptor the library still owns and must not close it. Only Unix has
descriptors; on any other platform a file is a handle that does not fit
the ``int``, and the binding must hand -1 rather than widen the argument
and break every caller built against the header.

The binding must build wherever the library does. ``make cross-check``
type-checks the workspace for Windows, which is what keeps a Unix-only
construct from reaching code outside a ``cfg(unix)``. What each is
obliged to do is what the corresponding method is obliged to do in
Rust; see WriteCallbacks_.

Support Binaries
================
Three binaries and one example are specified here: ``tcslog-gen`` in
this workspace, ``tcslog-dump`` and ``tcslog-dumphdr`` in the
``tcslog-tools`` repository, and the ``sample`` example in the library
crate. The three binaries are what the error-recovery test suite drives,
and that suite compares their output against stored files, so the output
wording specified below is part of the requirement rather than an
illustration of it.

``tcslogc`` carries two C/C++ programs of its own, ``smoke.c`` and
``downlink.c``, and ``tcslog-py`` a test suite and ``downlink.py``. They
are specified under "The C/C++ Binding" and "The Python 3 Interface"
under Testing rather than here, being what tests and illustrates the
interfaces rather than tools for working with a log.

tcslog-gen
----------
Writes a log of generated records, giving a test segment files to
damage. It takes the log directory, prefix, and suffix as positional
arguments in that order, creating the directory if it does not exist,
and accepts:

o   ``-f``/``--format`` ``KIND:LEN`` or ``KIND:MIN..MAX``, where KIND is
    ``fixed``, ``variable-simple``, or ``variable-tsrc``. ``fixed``
    accepts only a single length; the variable kinds accept either form.

o   ``-d``/``--data-size`` bytes, the size of each segment file's data
    section, excluding the segment header. The log is created with
    seg_size\ :sub:`max` of ``SEGMENT_FILE_HEADER_LEN + data_size``, so
    a test states the data section it wants and needs no knowledge of the
    header length.

o   ``-n``/``--number``, the count of data records to write.

o   ``-v``/``--verbose``, which adds the record format and the segment,
    header, and data-section sizes ahead of the records, and the record
    count and root file name after them.

The payload of record *i*, counting from one, begins with ``#i`` and a
space, and continues with the group ``123456789`` and a space repeated
until the record's length is reached, then cut to exactly that length.
Every record therefore names itself, which is what lets a stored expected file
pin the identity and order of the records a damaged log yields rather
than only their number. A format given as a range picks each length from
a pseudo-random generator held to a fixed seed, so the same parameters
produce the same sequence of lengths on every run. Both properties are
required: the stored files are worthless without them.

One line per record must be printed as it is written, giving the record
number, the payload, and the trailer described for ``tcslog-dump``.

tcslog-dump
-----------
Reads a log back. It takes the directory, prefix, and suffix as
positional arguments, and accepts ``-t``/``--text`` to choose between
hex and text rendering, and ``-v``/``--verbose``.

Records are read into a buffer of a fixed 256 bytes named by a single
constant. That constant is what makes the read-overflow path reachable
from a command line, so it must stay fixed rather than being sized to the
log being read.

Without ``--verbose`` the output is one line per record and nothing else.
``--verbose`` adds, and must add only, the following:

o   A block per segment file traversed, printed before the record it
    carried, giving the file name and every header field. Every segment a
    read traversed must be reported, not merely the one a record ended
    in: a record spanning several segments begins in one that naming only
    the current segment never mentions. Segment headers are to be
    collected for printing only when ``--verbose`` is in effect, since a
    run that never prints them would otherwise buffer them forever.

o   ``    -- {lost} missing segment file(s); resynchronizing --`` when a
    truncated read reports a non-zero count of lost segment files, and
    ``    -- corrupted or truncated segment file; resynchronizing --``
    when it reports zero. The second wording claims no lost file because
    none was: the sequence was intact and the crossing was refused for
    damage within a surviving segment.

o   ``    (payload larger than 256-byte buffer; {n} bytes captured,
    remainder discarded)`` after a record that overflowed the buffer.

o   ``--- End of Session---``, preceded by a blank line, at a session
    boundary.

o   ``read {total} message(s) across {n} file(s)`` at the end, where the
    file count comes from the reader's own tally of segments opened
    rather than from counting the headers printed, which undercounts
    whenever a record spanned segments. A further line
    ``{n} segment file(s) lost`` follows it when any were.

Bytes that reached the buffer before a gap, and bytes captured before an
overflow, are real telemetry and must be printed rather than discarded,
marked so that neither can be mistaken for a whole record. A usage error
exits with status 2 after printing the help text.

tcslog-dumphdr
--------------
Prints one segment file's header on a single line, as
``segment_id=``, ``session_id=``, ``max_size=``, ``remaining=``,
``format=``, and ``sequence=`` pairs separated by commas, with the two
identifiers rendered as timestamps rather than as the dashed hexadecimal
that names the file.

It reads the file named on its command line, or standard input when none
is named, and must never consult the file's name, so that it also serves
a segment file that has been renamed or copied out of its log -- the case
in which the name is exactly what cannot be trusted. Only the header is
read, leaving the stdin form usable on a pipe whose writer is still
running. A read failure exits 1, a usage error exits 2.

sample
------
An example of the library crate, at ``tcslog/examples/sample.rs``, rather
than a crate of its own: it is the shortest complete illustration of the
writing side, so it belongs with the API it illustrates and is compiled
by ``cargo test`` along with everything else.

Writes a small demonstration log, taking the directory, prefix, and
suffix as positional arguments -- the same three ``tcslog-dump`` takes --
so that it and ``tcslog-dump`` form a runnable pair for someone new to
the crate. It caps the segment size low enough to force rollover after a
handful of records, so the chain it leaves has several segment files to
inspect, and it supplies a ``send`` callback that announces each
completed segment file rather than doing nothing, so the handover point
is visible. ``-v``/``--verbose`` adds the sizes it chose, a column ruler,
and a closing count.

``bin/run-sample`` runs it against a temporary directory, lists the
segment files it wrote, and deletes the directory afterwards.

Testing
=======
Testing has four layers and all four are required, with fuzzing and an
allocation check beside them. Unit tests inside
the crates reach the library through its API, where a fault can be
injected directly. The error-recovery suite under ``test/`` reaches it
the way a user does, through ``tcslog-gen`` and ``tcslog-dump``, with
the faults applied to the bytes on disk. The C/C++ layer reaches it the
way a C or C++ program does, across the ABI, which neither of the others
crosses. The Python 3 layer reaches it the way a Python program does,
through ``ctypes`` and across that same ABI.

Unit Tests
----------
Make sure to do the following:

o   Test Format::Fixed records that do not span multiple segment files and
    those that do, including spanning of both one segment file and more
    than one segment file.

o   Verify zero length Variable and VariableTsRc records, records that don't
    span segment files, and very long records that span multiple segment
    files

o   Make sure corrupt header skipping is tested in code that opens the next
    segment

o   Check that sessions are correctly detected and that errors preceding and
    following yield the expected number of data records.

o   Where it makes sense, all tests should be tested with each segment file
    format.

o   Simulate write errors to verify error propagation and that the next call to
    write() creates a new segment file.

o   Simulate file creation failure to verify error propagation and that the
    next call to write() creates a new segment file.

o   Simulate the correct behavior in the presence for faults:

    -   Missing and unreadable segment files

    -   Read failures when:

        *   In data records that don't span segment files

        *   In the beginning, middle, and end of data records that span multiple
            segment files

o   Verify that the callback function send() is called exactly as many times as
    there are segment files with data in the data section.

o   Ensure the callback function record_complete() is called each time
    a data record is written and no more times than that.

o   Verify that the user callback function sent() is called when the LogWrite
    drop() function is invoked.

o   Check that every segment file but a session's last is exactly
    seg_size\ :sub:`max` bytes, for each of the variable formats, and
    that a data header does straddle a boundary when one falls inside it.

o   Check that a segment file cut short part way through a data header
    yields the read-truncated error rather than a record, and that the
    reader then recovers and returns the records after it. A reader that
    spliced the bytes after the boundary onto the partial header would
    return a record the writer never wrote, so assert that every record
    returned is one that was written.

o   Check that clear() leaves no segment file in the directory, starting
    from a log whose segment files include both a closed one and the one
    still open, and that a reader then finds no log there at all.

o   Check that the first write() after clear() starts a new session, with
    a new session identifier and its record count restarted at one, and
    that the log then reads back as exactly the records written after the
    clear, with no loss reported.

o   Check that iter() marks a partial record and only a partial record.
    Both causes need a case, a lost segment file and a payload past the
    iterator's buffer, and the assertion must run both ways: every record
    marked truncated is a proper prefix of one that was written, and
    every record not marked is one that was written whole. A flag set on
    everything would pass a test that only looked for it somewhere, and
    would have a caller discarding good telemetry.

Error-Recovery Test Suite
-------------------------
A suite under ``test/`` generates a log, damages the segment files, reads
the log back, and compares the result against a stored file. It checks
both halves of what the reader owes a caller: which records survive, and
what the reader says it lost. A reader that quietly dropped records while
producing a plausible-looking subset would pass the first check and fail
the second.

Layout and Naming
~~~~~~~~~~~~~~~~~
The directory holds a ``Makefile``, a stored-file directory
``expected/``, and one script per test case. The driver
``error-recovery-common`` lives in ``bin/`` alongside the other
hand-run tools, as do two aids: ``dump-before``, which dumps a
directory of segment files, and ``verify-helper``.

``verify-helper`` exists because of the limit on what stored files can
establish. The suite answers whether a case still produces what it
produced before; it cannot answer whether what it produces is right,
since the stored file was itself written from the tools' output. That
second question is the one a person has to settle, and this walks them
through it: named any number of cases, it runs each in turn, showing
the segment files as the reader will find them and then the records the
reader made of them, stopping after each until ENTER is pressed, so
that a person decides whether the second follows from the first.

It is the tool to reach for when a regeneration's diff has to be
reviewed, which is exactly when the stored files have stopped being
evidence.

Each case is a short script that sets the format, data-section size,
record count, and the damage it wants as shell variables, then runs the
driver with those as options followed by ``"$@"`` so that a flag given to
the case reaches the driver. A comment at the top states what the case
establishes and why nothing else covers it.

A case's file name must match what it does, because a name is how a
reader of the directory judges what is covered:

o   The script's basename and the basename of its stored files must be
    the same string. A case stores two: ``<name>.expected`` for the
    verbose capture and ``<name>-records.expected`` for the records-only
    one, the suffix being the only thing that may differ from the
    script's name.

o   The name states the format when it is not ``variable-simple``:
    ``tsrc-`` for ``variable-tsrc`` and ``fixed`` for ``Format::Fixed``.
    A ``variable-simple`` case needs no marker.

o   A trailing ``_<record>-<data>`` records the format's record length
    and the data-section size, so that two cases differing only in
    geometry are distinguishable. Where the format spec is a range the
    record part is the range itself, giving
    ``_<min>-<max>-<data>`` -- as in ``variable_0-33-10``, which is
    lengths from zero to thirty-three against a ten-byte data section.
    Three numbers rather than two is how a range case is told from a
    fixed-length one at a glance.

o   A name that disagrees with what the script does is an error, not an
    untidiness: it overstates the coverage the directory has.

The Driver
~~~~~~~~~~
``error-recovery-common`` does the work; the cases only supply
parameters. It must change to ``test/`` before doing anything else,
naming that directory relative to its own rather than simply using its
own, since it sits in ``bin/`` and its stored files do not. Cargo
locates both the workspace manifest and the ``.cargo/config.toml`` that
supplies the build-time timer resolution by walking up from the working
directory, so resolving any of the three against the caller's directory
instead would leave the cases runnable only from the test directory. No
option takes a path, so nothing is left pointing at the caller's
directory.

Segment files are generated into a fresh temporary directory, removed by
a single exit trap so that the removal happens however the run ends. The
options are:

o   ``-e`` names the expected file within ``expected/`` and is
    required. A missing file is an error that names ``-g`` rather than a
    silent pass.

o   ``-f``, ``-s``, ``-n``, and ``-S`` set the record format, the
    data-section size, the record count, and the number of generation
    passes. Each pass beyond the first writes a further session into the
    same directory, so that the reader must end one session before
    reading the next.

o   ``-d``, ``-c``, ``-t``, ``-V``, ``-I``, and ``-O`` each take a list
    of segment file indices to damage, described below.

o   ``-q`` compares the records alone, dropping ``--verbose`` from the
    tcslog-dump run. What is captured is what is compared, so this also
    chooses which stored file is used: ``<name>-records.expected``
    rather than ``<name>.expected``. The log is generated and damaged
    identically either way, so the two forms are the same run read two
    ways rather than two runs.

o   ``-H`` compares the hexadecimal rendering, dropping ``--text`` from
    the tcslog-dump run. The rendering is the only difference:
    everything the reader reports about loss and recovery is the same
    either way, which is what makes the two forms comparable. Records
    are otherwise stored as ASCII, that being the form a failing diff
    can be read in.

o   ``-g`` writes the stored file from this run instead of comparing
    against it. Which file it writes follows ``-q``, so regenerating
    both forms of a case means running it twice.

o   ``-k`` keeps the temporary directory and prints its path, and ``-r``
    and ``-x`` hexdump the segment files before and after the damage.
    These are for working on a case by hand, as is ``-h``, which prints
    the option summary.

Indices start at one, and the word ``last`` stands for the
highest-numbered segment file. How many files a run produces depends on
the format and the sizes, so ``last`` can only be resolved after
generating the log. An index naming no segment file must fail the run:
accepted silently, it would leave a case asserting less than it appears
to. So must an index whose file an earlier action already removed.

The damage each option applies must be exactly this, since the stored
files record the reader's response to it:

o   ``-d`` deletes the file.

o   ``-c`` overwrites the eight-byte file-type magic with zeros. The file
    remains, so its neighbours' sequence numbers still step over it and
    the reader sees the same gap a deleted file would leave -- which is
    the point: a corrupt segment and a missing one are the same event to
    a reader, and only a test that leaves the file in place proves it.

o   ``-t`` cuts the file to the header plus half of the data bytes the
    file actually holds. Half of the nominal data section is wrong: a
    session's last segment file is shorter than
    seg_size\ :sub:`max`, and truncating to a larger size would pad it
    with zeros instead of cutting it, quietly substituting a different
    kind of damage for the one the case asked for. The header survives,
    so the sequence is intact and a record running off the short end is a
    truncation the sequence cannot explain -- the case where the lost
    count must be zero.

o   ``-V`` sets the version field to a major this build cannot read.

o   ``-I`` inverts a byte of the stored segment identifier so that it no
    longer matches the identifier in the file name, as a renamed or
    copied file would not.

o   ``-O`` pads the file one byte past the maximum size its own header
    declares, which the format forbids.

Comparison
~~~~~~~~~~
One ``--verbose`` capture is the whole comparison, held against one
stored file. That capture carries the records, the per-segment header
blocks, the truncation and overflow notices, the session markers and the
totals, in the order the reader produced them, so the stored file fixes
not only what was reported but how the reports interleave: which segment
each record came from, which session a loss fell in, which record a
notice follows. What must not be done is to split the records and the
diagnostics into two captures and keep only those: comparing each list
separately asserts neither against the other and none of that ordering,
which is where a reader that recovered the right records and attributed
them to the wrong place would hide. The combined capture is therefore
the comparison that has to exist, and is what a case runs by default.

A second stored file per case holds the records-only capture, which
``-q`` selects in place of the first. It is an addition rather than the
split just ruled out -- the combined capture is not removed, and a case
run either way still gets one whole capture held against one stored
file. What it buys is tcslog-dump's quiet rendering, whose exact record
lines nothing else pins: the check below establishes that the
verbose-only lines are absent from that mode, which is not the same as
establishing that what remains is right. Both files are stored, so
either form runs without regenerating the other, and ``regenerate``
rewrites both -- rebuilding one alone would leave the other being
compared against output the tools no longer produce.

Comparing the header blocks is the point of capturing them. Of their
fields only the two identifiers fail to repeat: ``max_size``,
``remaining``, ``format`` and ``sequence`` are fixed by the log and the
damage done to it, and ``remaining`` and ``sequence`` are the two fields
the reader's loss detection rests on. A suite that discards them cannot
see a reader that computes either one wrongly unless the surviving
record set happens to change with it.

Two kinds of value in that capture cannot be stored as they stand:

o   Segment identifiers are wall-clock timestamps, so neither they nor
    the file names built from them ever repeat. Each distinct one is
    replaced by a label numbered in order of first appearance. This
    keeps the values out of the comparison while holding what they say:
    that two segments belong to one session, or that a later segment
    opens a new one. Masking them all alike would discard exactly that.
    A label that appears as some segment's session while never appearing
    as a segment of its own is itself the evidence that the segment
    which opened that session is gone.

o   The ``variable-tsrc`` format stamps every record with the time it
    was written. Those are replaced by a single label rather than
    numbered ones, because whether two records share a timestamp depends
    on the clock's granularity and is not a distinction the reader is
    making. Every other field, the record count included, is compared
    exactly.

Without ``--verbose`` the tool prints records and nothing else. A
capture cannot show the absence of what it does not contain, so every
run of a case, in either form, also runs the tool without the flag and
checks that output directly for the absence of every verbose-only line.
That check is what keeps a verbose-only line from leaking into the quiet
mode; the records-only stored file above is what fixes the lines that
belong there.

Because the stored files are written from the tools' own output, they
record what the tools currently do, and a regeneration captures a
regression as readily as a fix. Regenerating is therefore a reviewed
operation: the resulting diff is the thing to read.

The two hexdumps that ``-r`` and ``-x`` produce, and ``dump-before``,
must skip ``SEGMENT_FILE_HEADER_LEN`` bytes before dumping the data
section, so that no part of the header is presented as though it were
telemetry, and must invoke ``tcslog-dumphdr`` for the header itself --
the library crate has no binary to run.

Cases
~~~~~
The suite covers the following. Cases are grouped so that a group can be
run alone while working on the behaviour it covers.

o   Whole segment files lost from a ``Format::Fixed`` log, with a record
    per segment, a record filling a segment exactly, and a record
    spanning segments: lengths of one, eight, and five bytes against
    data sections of one, eight, and seventeen. A further case truncates
    a data section rather than deleting the file.

o   Whole segment files lost from a ``variable-simple`` log, both at
    fixed record lengths and at lengths drawn from a range, including a
    record that ends exactly on a segment boundary and a case that
    deletes the last segment file -- the one whose loss a reader is most
    likely to mistake for a clean end of log.

o   The same for ``variable-tsrc``, whose data header is the wider of the
    two and so offers the most bytes that a resynchronizing reader could
    misread as a record length.

o   A gap that swallowed exactly one whole data header and no payload
    byte of the record it belonged to, in ``variable-tsrc``. This is the
    one gap whose arithmetic settles where the record after it begins,
    so a reader can locate that record and still must not return it: the
    lost header carried a timestamp and a record count that nothing on
    disk rebuilds. Finding a boundary and being entitled to the record
    at it are different things, and this is the case that separates
    them.

o   Both of tcslog-dump's renderings, hex and text, over one log and one
    set of damage, so that each is covered end to end and the two stored
    files can be read against each other.

o   Damage that leaves the file in place, in both variable formats: an
    unopenable header, which still leaves a sequence gap, and a short
    data section, which leaves the sequence intact and so must be
    reported with a lost count of zero. One case applies a deletion, an
    unopenable header, and a short data section to different segment
    files of one log, to show that the reader's accounting survives
    recovering repeatedly.

o   Files the reader must refuse outright rather than read with the wrong
    assumptions: an unreadable version, a stored segment identifier that
    disagrees with the file name, and a file larger than the maximum size
    its own header declares. All three are settled before the header's
    format tag is consulted, so one format exercises them and a case per
    format would assert nothing further.

o   A record too large for the caller's buffer, in both variable
    formats. This one does need a case per format: the count reported is
    of payload bytes, so a data header charged against the caller's
    buffer would show up as a differing count, and the two formats'
    headers differ in width.

o   Several sessions in one directory with a segment file missing from
    one of them, so that the reader must end each session before reading
    the next and must attribute the loss to the right one.

The parameters behind those groups are the following. Format is the
``-f`` spec, which carries the record length; data section is ``-s`` and
records is ``-n``; damage is the remaining options, described above. A
row stands for more than one case only where the cases share a format
spec, a data-section size and a record count, differing in the damage
alone -- so a row is one log geometry, and the damages listed against it
are what that one geometry is asked to survive. A case whose geometry
differs from every row's is a row of its own, however small the
difference: two cases that look combinable but are not share no stored
file and prove nothing about each other.

.. list-table:: The cases
   :header-rows: 1
   :widths: 21 20 8 7 17 27

   * - Case
     - Format
     - Data section
     - Records
     - Damage
     - Establishes
   * - ``recovery-fixed_1-1``
     - ``fixed:1``
     - 1
     - 5
     - ``-d 1 3 4``
     - One record per segment file.
   * - ``recovery-fixed_8-8``
     - ``fixed:8``
     - 8
     - 4
     - ``-d 2``
     - A record filling the data section exactly.
   * - ``recovery-fixed_5-17``, ``fixed-truncated_5-17``
     - ``fixed:5``
     - 17
     - 20
     - ``-d 1 3 4``; ``-t 3``
     - A record spanning segments, and a short data section in a format
       with no stored record length to check.
   * - ``variable_0-10-17``
     - ``variable-simple:0..10``
     - 17
     - 20
     - ``-d 1 3 4``
     - Lengths drawn from a range that stays inside the data section.
   * - ``variable_0-33-10``
     - ``variable-simple:0..33``
     - 10
     - 20
     - ``-d 1 3 4``
     - Lengths drawn from a range wider than the data section, so
       records span segments and some span more than one.
   * - ``variable-exact_6-20``
     - ``variable-simple:6``
     - 20
     - 8
     - ``-d 3``
     - A record ending exactly on a segment boundary, which the other
       variable cases never reach.
   * - ``variable-last_12-10``
     - ``variable-simple:12``
     - 10
     - 3
     - ``-d last``
     - The final segment lost while a record still runs into it, which
       must not read as a clean end of log.
   * - ``corrupt_12-10``, ``truncated_12-10``, ``version_12-10``,
       ``segid_12-10``, ``oversize_12-10``
     - ``variable-simple:12``
     - 10
     - 5
     - ``-c 2``; ``-t 2``; ``-V 2``; ``-I 2``; ``-O 2``
     - One damaged segment in an otherwise whole log, each kind against
       the same geometry so the stored files differ only by the reader's
       response to the damage.
   * - ``combined_12-10``
     - ``variable-simple:12``
     - 10
     - 10
     - ``-d 2 -c 6 -t 10``
     - Three kinds of damage in one log, on separate segments, so the
       accounting survives recovering repeatedly.
   * - ``hex-combined_12-10``
     - ``variable-simple:12``
     - 10
     - 10
     - ``-d 2 -c 6 -t 10 -H``
     - The same log and damage read as hexadecimal rather than as the
       ASCII the rest of the suite stores, which covers the other of
       tcslog-dump's two renderings end to end. The exception to the
       one-row-per-geometry rule for the same reason the overflow pair
       is: the geometry is shared deliberately, so that comparing the
       two stored files shows what the flag changes and what it does
       not -- the payload lines differ and every header block, loss
       notice and total is identical.
   * - ``variable-tsrc_0-10-21``
     - ``variable-tsrc:0..10``
     - 21
     - 20
     - ``-d 1 3 4``
     - Whole segments lost from the format with the wider data header.
   * - ``tsrc-truncated_10-24``, ``tsrc-corrupt_10-24``
     - ``variable-tsrc:10``
     - 24
     - 6
     - ``-t 2``; ``-c 2``
     - Damage leaving the file in place where the data header offers the
       most bytes a resync could misread as a length.
   * - ``tsrc-lost-header_8-20``
     - ``variable-tsrc:8``
     - 20
     - 6
     - ``-d 2``
     - A gap of one segment file that swallowed exactly one whole data
       header and no payload byte of the record it belonged to. The
       geometry is chosen for it: 8 payload bytes plus a 16-byte data
       header is 24 against a 20-byte data section, so record 1 owes 4
       bytes of file 2 and the remaining 16 are precisely record 2's
       data header, whose payload then begins at the first byte of file
       3. That is the one gap whose arithmetic settles where the next
       record starts, and ``combined_12-10`` does recover it in
       ``variable-simple``, where the surviving ``remaining`` field
       accounts for the whole of the lost header. Here the header also
       carried a timestamp and a record count, which nothing on disk
       rebuilds, so record 2 must be given up rather than handed back
       with invented metadata. This is the case that distinguishes
       "the reader found the record boundary" from "the reader may
       therefore return the record".
   * - ``overflow_300-64``, ``tsrc-overflow_300-64``
     - ``variable-simple:300`` and ``variable-tsrc:300``
     - 64
     - 3
     - none
     - A record too large for the caller's buffer. The exception to the
       rule above: the two cases share a geometry and differ by format,
       because the reported count is of payload alone and the formats'
       data headers differ in width.
   * - ``sessions_8-40``
     - ``variable-simple:8``
     - 40
     - 6
     - ``-S 3 -d 3``
     - Three sessions in one directory with the loss in the middle one.

The Makefile
~~~~~~~~~~~~
One target per case, gathered into one target per group, with ``test``
running every group.

Every case target passes ``$(VERBOSE_EXPECTED)`` to its script, which is
empty by default and compares the verbose captures. ``make test
VERBOSE_EXPECTED=-q`` compares the records-only captures instead. One
variable rather than a second set of targets, because the two forms
differ only in a flag the driver already takes, and because a case added
to the wrong one of two target sets would be silently uncovered in the
other.

A ``regenerate`` target rewrites every stored file, which means running
each case twice, once per form. Rebuilding one form alone would leave
the other compared against output the tools no longer produce, and the
failure would surface in a later run with nothing to connect it to the
regeneration. It must find the cases by walking the directory's
executable files and skipping the ``Makefile`` and the stored-file
directory by name; the driver and ``dump-before`` need no exclusion, as
they are not in the directory being walked. Matching case names against
a pattern instead leaves the target silently doing nothing the first
time the cases are renamed.

Fuzzing
-------
The error-recovery suite covers the damage someone thought of. ``fuzz/``
holds two cargo-fuzz targets that cover the damage nobody did, run by
``make fuzz`` for ``FUZZ_TIME`` seconds each on a nightly toolchain:

o   ``damaged_log`` writes a real log -- format, segment size, records
    and sessions all chosen by the fuzzer -- then deletes segment files,
    cuts them short, spoils their headers, or overwrites bytes, and
    reads it back with a buffer of the fuzzer's choosing. When the
    damage only takes bytes away, every record returned whole must be
    one that was written, in the order written, and every partial one
    the front of one that was written: the reader invents nothing.
    Overwritten bytes cannot be told from telemetry without a checksum,
    which the format does not carry, so then only the next two
    requirements are checked.

o   ``arbitrary_files`` builds up to eight segment files from raw bytes
    or from headers the reader accepts around fields and data sections
    the fuzzer chooses, reaching parsing no writer's output would.

In both, the reader must not panic and must reach the end of the log
within a number of reads bounded by the size of the log. The first ran
for minutes before finding a reader that spliced records across a
segment file cut short; the third bullet under "Segment Boundary
Validation" is the requirement that fixed it, and
``a_segment_file_cut_short_mid_session_is_not_stitched_over`` in the API
tests keeps it fixed.

CI runs each target for a minute on every push. A failure leaves its
input under ``fuzz/artifacts``; ``cargo +nightly fuzz run <target>
<file>`` replays it, and it belongs in the API tests once understood.

Allocation
----------
``tcslog/tests/no_alloc.rs`` installs a counting global allocator and
requires that writing records, across rolls, and reading them, across
segment files and past a lost one, allocate nothing in any of the three
formats. A further test checks the counter counts, without which the
first would pass vacuously. Opening a log is not counted: it allocates
in proportion to the directory's entries, the standard library
allocating each entry's name as it lists them, which only
platform-specific directory calls would avoid.

The C/C++ Binding
-----------------
Nothing in the two Rust layers compiles a C or C++ program, so nothing
in them would catch a header that no longer matches the binding or a
signature that is wrong in C or C++ but fine in Rust. Three checks cover that, and each
is a ``make`` target:

o   ``make check`` regenerates the header with cbindgen and fails if it
    differs from the one in the tree. The header is generated, not
    written, so this is what keeps a stale one from reaching a caller --
    and the status numbers being ABI, a header that disagrees with the
    binding is worse than no header.

o   ``make capi-test`` compiles ``tcslogc/examples/smoke.c`` against
    the header in the tree, once as C and once as C++, links each
    against the staticlib cargo built, and runs both. Compiling is half
    the test: a signature a C or C++ compiler rejects is a signature no
    caller can use, whatever the Rust side thinks of it, and the
    compilers are held to ``-Wall -Wextra -Werror`` with ``-std=c11``
    and ``-std=c++11`` so that a warning counts. The staticlib rather than the shared object,
    there being no install step here to put one where a loader would
    find it.

o   ``make capi-memcheck`` runs that same program, as C and as C++,
    under the address and undefined-behaviour sanitizers. This is the layer where a pointer
    the binding mishandles can be caught at all: the Rust crates contain
    no ``unsafe``, and all of the binding's is reached only from C.

``tcslogc/examples/downlink.c``, run by ``bin/run-capi-example``
against a temporary directory, is the C/C++ counterpart of ``sample``: a
complete program a newcomer can read, exercising the callbacks rather
than only the read and write calls. ``bin/run-capi-example --cxx``
compiles it as C++.

The Python 3 Interface
----------------------
``make python-test`` builds the shared library and runs the package's
tests under ``tcslog-py/tests``, with ``TCSLOG_LIB`` naming the library
just built so that an installed copy cannot stand in for it. They drive
the package through the scenarios ``smoke.c`` drives the C/C++ binding
through, and also check that a buffer passed again is not given a new
ctypes view and that a closed handle releases its buffer. ``make test``
runs them. ``make check`` fails if the version in
``tcslog-py/pyproject.toml`` differs from the workspace's.

``tcslog-py/examples/downlink.py``, run by ``bin/run-python-example``,
is the Python counterpart of ``downlink.c``.

Restrictions
============
Values written to segment files are packed, that is, there are no padding
values. All numerical values are written in little-endian format, so
all objects whose values are read and written to and from the file must
have to_le_bytes() and from_le_bytes() functions.

It is an error if seg_size\ :sub:`max` is less than or equal to the number of
bytes in the file used for the segment header and the number of bytes
used for one data header.

No dynamic memory allocation may be done by writing a record or reading
a record, in any of the three languages, save by the operations named
under "Dynamic Memory Allocation", which a caller reaches only by asking
for them. Every allocation that cannot be avoided must be documented,
with why.

o   Prefix and suffix values must not contain the path delimiters. If they
    do, the return value must be LogError::PathDelimiterNotAllowed

o   Prefix and suffix values must be at most PREFIX_SUFFIX_MAX_CHARS (16)
    characters each, so that a segment file's name, with its 19-character
    segment ID, is at most 51 characters. If they are longer, the return
    value must be LogError::NameTooLong

o   LogError values must be returned instead of panicking.

o   All functions must be preceded by documentation specifying the
    purpose of the function, the usage of parameters, and return values.

o   Avoid operating-system-specific constructs, so that the code works
    on Linux, Windows, VxWorks and FreeRTOS.

o   Departures from Rust style conventions are errors rather than
    untidiness. ``cargo fmt -- --check`` and ``cargo clippy -- -D
    warnings`` are what settle this, and ``make check`` runs both.
    The Python 3 package is held to the same standard by ``ruff check``,
    ``ruff format --check`` and ``mypy --strict``, configured in
    ``tcslog-py/pyproject.toml``, which ``make check`` also runs. The
    package is fully annotated and ships ``py.typed``.

o   No dead code. A function, a variant or a field that nothing reaches
    is a name suggesting coverage the library does not have, which is
    the same rule the LogError chapter states for its variants.

o   Check for spelling.

Ideally, no dynamic memory allocation would be done at all, if it can be
avoided.

Use of AI
=========
The algorithms here were worked out by hand and are spelled out above;
the code implementing them was written with Claude Code, which was also
used to review the code and the documentation it produced, with the
conclusions folded back into this file.

This file was once the prompt that the sources were generated from,
which is where its old name, ``docs/tcslog-prompt.rst``, came from. That
stopped being true several releases before the rename: it is a
specification now, maintained by hand and read rather than run, and the
code is not regenerated from it. The user manual, ``docs/manual.rst``,
was generated from this file originally and is likewise maintained by
hand now.

See Also
========

`Tcslog manual <https://vomlehn.github.io/tcslog/docs/manual.html>`__
    Tcslog is flight software that stores telemetry on board a vehicle that
    is often out of contact. The manual says how to write a log, read it
    back, and what each outcome of reading means.

`tcs-xtce manual <https://vomlehn.github.io/tcs-xtce/docs/manual.html>`__
    tcs-xtce turns an XTCE description of telemetry and command packets
    into Rust, C, C++ and Python code that encodes and decodes them. The
    manual says how to generate that code and use it.

`tcslog-tools <https://vomlehn.github.io/tcslog-tools/docs/tcslog-tools.html>`__
    tcslog-dump and tcslog-dumphdr, the command-line programs that read the
    logs Tcslog writes: one prints the records a whole log yields, the other
    one segment file's header.
