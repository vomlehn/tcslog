=========================
Tcslog User Documentation
=========================

.. contents:: Table of Contents
   :depth: 3
   :local:

Introduction
============

Tcslog, the TCS Onboard Log, is flight software for on-vehicle logging in
adverse conditions. It stores telemetry on board a vehicle that cannot send it
home as it is produced. Spacecraft, autonomous underwater vehicles, buoys, and
balloons all spend long stretches out of contact, and all of them have a storage
budget fixed long before launch. Tcslog is built for that situation: it keeps
telemetry in a form that can be handed down in small pieces whenever a link
appears, and it keeps it in a form that still yields most of its contents after
part of the storage has gone bad.

A Tcslog log is a directory of *segment files*. Each one is at most a
size the caller chooses, and its name is a caller-chosen prefix and
suffix wrapped around an identifier. Records are appended to the file
being written; when it is full, Tcslog hands it to a function the caller
supplied and opens the next one.

Supported languages
-------------------

Tcslog supports **Rust**, **C/C++**, and **Python 3**, and all three
offer the same operations under the same names:

Rust
    The ``tcslog`` crate, which the rest of this manual describes first.

C/C++
    The ``tcslogc`` binding: a C ABI and a header, ``tcslogc.h``, that
    compiles as C and as C++ and is tested as both, and for C++ also has
    the same interface as classes. See `Calling From C/C++`_.

Python 3
    The ``tcslog`` package in ``tcslog-py``: pure Python over
    ``ctypes``, calling the C ABI's shared library. See
    `Calling From Python 3`_.

A log written from any one of them reads in the other two: the stored
format does not depend on which language wrote it.

Advantages in normal operation
------------------------------

**The storage a log occupies is known in advance.** The writer fills a
segment file to exactly the maximum and continues the record in the next
one, so nothing is padded and no file is left short of its own accord.
Two kinds are short because the writer stopped rather than because it
rolled: the file currently being written, and the file that ended each
earlier session. Every other file is exactly the maximum size, so the
number of files times that size is the space a log occupies, and is an
upper bound on it in every case. A mission can commit a storage budget
to telemetry and know it will be honoured.

**Data leaves in small pieces.** Telemetry is handed over a file at a
time, as each one fills, rather than as one growing file that must be
sent whole. A pass over a ground station that is too short for the whole
log is still long enough for some of it, and what has already gone down
is a set of files that can simply be skipped.

**Storage can be freed a piece at a time.** If storage starts to run
low, part of a log can be deleted without deleting all of it: each
segment file is a file of its own, and the rest of the log still reads
without it. A segment file's name says when it was created -- its
identifier is the creation time in nanoseconds since the UNIX epoch, as
four groups of four lower-case hexadecimal digits, so the names sort in
the order the files were made -- which makes it easy to choose what
goes: the oldest data, the newest, or files picked at random from all
through the log, thinning it evenly rather than cutting off one end. A
reader treats a deleted file as a lost one (see `Advantages when things
go wrong`_): it reports the gap and carries on, and what goes is that
file's records and at most one more that straddled its boundary. It can
only report what it can see, though: files deleted from before or
between the surviving files of a session are counted, but a session's
last files, or a whole session, may go without a trace. Leave alone the
file the writer has open, which while it runs is the newest one.

**No allocation once running.** Writing a record and reading a record
allocate nothing, so a Tcslog log can be written and read on a system
with a fixed memory budget and no heap to grow. Records are read into a
buffer the caller owns, and the internal buffers a segment file name and
path need are reserved once and reused, so even rolling from one segment
file to the next allocates nothing.

``tcslog/tests/no_alloc.rs`` holds the library to this: a counting
allocator fails the test if writing records across rolls, or reading
them across files and past a lost one, allocates anything, in any of the
three formats.

The exceptions are all operations a caller asks for explicitly, and
each says so where it is described:

- opening, where ``LogRead::new`` and ``LogWrite::new`` reserve those
  buffers and enumerate the directory, which no platform offers without
  allocating. That costs a few allocations plus about two per directory
  entry, the standard library allocating each entry's name as it lists
  them; only platform-specific directory calls would avoid it, at the
  price of the portability the library keeps;
- ``LogWrite::clear``, which enumerates the directory again;
- ``LogRead::iter``, whose records own their payloads;
- ``LogRead::take_opened_headers``;
- ``format_timestamp`` and ``record_trailer``, which render for display
  and return a ``String``;
- an I/O error the operating system reports, which may carry an
  allocated description.

The C/C++ binding adds only the handle each open returns -- see
`Allocation in the C/C++ binding`_ -- and the Python 3 interface what
Python itself allocates for every object -- see `Allocation in
Python`_.

**Metadata only where it is wanted.** Three record layouts are offered,
from one that stores payload bytes and nothing else to one that stamps
every record with the time it was written and its position in the run.
The cost of the metadata is paid only by the logs that use it. See
`Record Formats`_.

**The caller decides what durability costs.** Two callbacks decide how
hard Tcslog works to get bytes onto stable storage: one runs after every
record, and one runs when a segment file fills. A log that must survive
an unplanned reset can flush at every record; one that must keep up with
a fast sensor need not.

Advantages when things go wrong
-------------------------------

Stored telemetry gets damaged. A sector goes bad, a file is lost in a
reset part way through a write, a copy off the vehicle drops a file. What
distinguishes Tcslog is what a reader can still do with the remains.

**Damage is contained.** Splitting a log into segment files puts a bound
on what any single failure costs: the records in the damaged file, and at
most one more that happened to straddle its boundary. Everything else in
the log still reads. The bound is a choice the caller makes, because the
segment file size is a parameter: smaller files mean less telemetry lost
per failure.

**The reader recovers by itself.** On finding a file missing,
unreadable, or cut short, the reader gives up the record it was in the
middle of, finds the start of the next whole record in the first file
that opens cleanly, and carries on. It does not stop, and it does not
need to be reset. The only thing that ends a read is running out of
files.

**Losses are reported, not hidden.** A reader that quietly returned a
smaller log would be worse than one that failed, because nothing
downstream would know that the gap in the telemetry was a gap rather
than a quiet spell. Tcslog reports every loss it finds, and reports how
many files' worth went missing. Losses that fall exactly on a record
boundary are caught too, which is the case a naive reader misses
entirely: both sides of such a gap look perfectly ordinary.

**Nothing is invented.** The reader will not stitch bytes from either
side of a gap into a record and hand it over. Where the surviving bytes
cannot be shown to be one record, the record is reported lost. A
plausible-looking record that was never written is a worse outcome than a
missing one, because it cannot be told from real telemetry.

**Partial records are still telemetry.** Bytes that reached the caller
before a gap are real measurements, and are handed over rather than
discarded, marked so that a record cut short cannot be mistaken for a
whole one.

**A renamed or copied file is still readable.** Each segment file
carries its own identity, so a file that has been renamed, or copied out
of its directory, can still be identified and its contents examined.

Alternatives
------------

The main alternative is Linux's ``logrotate``: a program writes one
growing log file, and ``logrotate``, run periodically, renames it once it
passes a size or an age and starts a fresh one, keeping a set number of
old ones. For a program that only ever runs on Linux, and whose log is
only ever read on the machine that wrote it, that is often enough.
Tcslog is for when it is not.

**It is Linux only.** ``logrotate`` is part of Linux distributions, and
the other operating systems a vehicle's computers may run, such as
real-time operating systems, do not offer it. Tcslog is a library linked
into the program that writes the log, so it goes wherever the program
goes.

**Its control of storage space is not deterministic.** ``logrotate``
looks at a log only when it runs, so between runs the file grows without
bound: a burst of telemetry can fill the storage before the next run
comes. When it does rotate, the old file is whatever size it had reached.
Tcslog rolls at the moment a segment file reaches its maximum, and every
file but the one being written is exactly that size, so the space a log
occupies is known in advance. See `Advantages in normal operation`_.

**It does not handle segments lost on the vehicle.** A rotated file
holds no record of which file it is or what came before it, so a reader
cannot tell that one has gone missing, nor whether the first line of the
next one is whole. Tcslog's segment files say where they belong, and its
reader finds a lost file, says how much was lost, and carries on from the
next whole record. See `Advantages when things go wrong`_.

Installing
==========

Tcslog comes three ways, and which to take depends on the language a
program is written in:

* **C, C++ and Python** take the ``tcslog`` package, a .deb or an RPM,
  which holds the C library, its header and the Python package. See
  `From the packages`_.
* **Rust** takes the ``tcslog`` crate from crates.io. See `With cargo,
  for Rust`_.
* **Looking at a log** from the command line takes tcslog-tools. See
  `Inspecting a log: tcslog-tools`_.

To build tcslog itself, see `Building from the Source`_.

From the packages
-----------------

The packages are for x86-64 Linux with glibc 2.34 or later, such as
Ubuntu 22.04, Debian 12 and Fedora 35 or later. ``tcslog`` is the
library; ``tcslog-gen``, which writes test logs, and the examples are a
package of their own, and most programs don't need it.

1. Download the package for your system from the `v0.7.0 release
   <https://github.com/vomlehn/tcslog/releases/tag/v0.7.0>`__::

      # Debian, Ubuntu
      curl -LO https://github.com/vomlehn/tcslog/releases/download/v0.7.0/tcslog_0.7.0-1_amd64.deb
      # Fedora, Red Hat
      curl -LO https://github.com/vomlehn/tcslog/releases/download/v0.7.0/tcslog-0.7.0-1.x86_64.rpm

2. Install it, giving the file's path, ``./`` included, so that the
   installer takes the file rather than looking for a package of that
   name::

      sudo apt install ./tcslog_0.7.0-1_amd64.deb
      sudo dnf install ./tcslog-0.7.0-1.x86_64.rpm

3. Log out and in again, or run ``. /etc/profile.d/tcslog.sh``, so that
   pkg-config finds the library.

4. Check it::

      pkg-config --modversion tcslogc
      python3 -c 'import tcslog; print(tcslog.format_version())'

   They print ``0.7.0``, the library's version, and ``(1, 1, 0)``, the
   version of the stored format it writes.

To remove it: ``sudo apt remove tcslog`` or ``sudo dnf remove tcslog``.

Where the packages put things
-----------------------------

Everything installs under ``/opt/tcs``, the tree the TCS packages share,
which is FHS 3.0's ``/opt/<package>``, in two packages, since a package
with operational code holds nothing else. ``tcslog``, the operational
code, installs:

.. table:: What the tcslog package installs

   ==============================================  =============================
   ``include/tcslogc.h``                            the header, for C and C++
   ``lib/libtcslogc.so.1``                         the shared library,
                                                   with ``libtcslogc.so``
                                                   linked to it
   ``lib/libtcslogc.a``                            the static library
   ``lib/pkgconfig/tcslogc.pc``                    its pkg-config file
   ``lib/python3/site-packages/tcslog/``           the Python 3 package
   ``share/doc/tcslog/``                           this manual, the design,
                                                   README, licences, changelog
   ==============================================  =============================

``tcslog-gen``, a verification tool, with the examples, installs:

.. table:: What the tcslog-gen package installs

   ==============================================  =============================
   ``bin/tcslog-gen``                              writes test logs
   ``sbin/tcslog-gen-links``                       links it into
                                                   ``/usr/local/bin``
   ``libexec/check/tcslog-gen``                    checks the installation
   ``share/doc/tcslog-gen/``                       licences and notices
   ``share/examples/tcslog/``                      the examples
   ==============================================  =============================

The packages also install files outside ``/opt/tcs``, each named after
its package so that no two TCS packages own one. ``tcslog`` installs:

* ``/etc/ld.so.conf.d/tcslog.conf``, so the loader finds the library;
* ``/etc/profile.d/tcslog.sh``, which adds ``/opt/tcs/lib/pkgconfig`` to
  ``PKG_CONFIG_PATH``, unless it is there already; and
* ``tcslog.pth`` in the system Python's own directory, which puts
  ``/opt/tcs/lib/python3/site-packages`` on Python's path: in
  ``/usr/lib/python3/dist-packages`` for the .deb; the RPM writes it into
  the installed python3's ``/usr/lib/python3.X/site-packages`` when it is
  installed, and again when python3 is upgraded.

``tcslog-gen`` installs ``/etc/profile.d/tcslog-gen.sh``, which adds
``/opt/tcs/bin`` to ``PATH``.

Login shells find ``/opt/tcs/bin`` through
``/etc/profile.d/tcslog-gen.sh``, but sudo, cron and other minimal
environments do not read it, and so do not find the programs. To make
them available everywhere, link them into ``/usr/local/bin``, which is
on every one of those paths, sudo's ``secure_path`` included::

    sudo /opt/tcs/sbin/tcslog-gen-links            # link them
    sudo /opt/tcs/sbin/tcslog-gen-links --remove   # undo it

``--dir`` names another directory, such as ``/opt/bin``. It links only
this package's own programs, written into it when it was installed, so
it never touches another TCS package's; it leaves anything already in
the way alone, says so, and exits 1 once it has linked the rest. It is
never run for you: removing the package removes its links, from
``/usr/local/bin`` and ``/opt/bin``, but installing it makes none, the
choice being the administrator's. After ``make install``, ``sudo make
links`` and ``sudo make unlinks`` do the same, with ``LINKDIR`` naming
the directory.

Checking the installation
-------------------------

The ``tcslog-gen`` package installs a check of its program, which
anyone can run once it is installed, with no ``sudo``, network or
display::

    /opt/tcs/libexec/check/tcslog-gen

It has ``tcslog-gen`` give its version, write a chain of three records
and refuse a record format it does not know, in a temporary directory it
removes. Each check prints a line, ``ok: <program> <what>`` or ``FAIL:
<program> <what>: <why>`` followed by the program's last lines of
output; a summary ends it. It exits 0 if every check passed, 1 if any
failed, and 2 if the program is missing. A failure usually means the
package was damaged: install it again.

For C and C++
-------------

Include the one header, from C and from C++ alike, and let pkg-config
give the flags::

    #include "tcslogc.h"             /* from C and from C++ */

    cc  prog.c   $(pkg-config --cflags --libs tcslogc)
    c++ prog.cpp $(pkg-config --cflags --libs tcslogc)

``pkg-config --static --libs tcslogc`` adds what a program linking the
static library needs besides it. A copy installed without the package's
hooks, as `Building from the Source`_ describes, needs
``PKG_CONFIG_PATH=/opt/tcs/lib/pkgconfig`` to build and
``LD_LIBRARY_PATH=/opt/tcs/lib`` to run. `Calling From C/C++`_ says how
to use it.

For Python
----------

The ``tcslog`` package installs the Python package too, and its
``tcslog.pth`` puts it on the system Python's path, so ``import tcslog``
works with nothing set. It runs on Python 3.8 or later and needs nothing
outside the standard library. The library's Python package is also
meant for PyPI::

    pip install tcslog

PyPI publication is pending: until tcslog is on PyPI, pip answers ``No
matching distribution found for tcslog``. Until then, in a virtual
environment, which doesn't read the system's ``.pth`` files, install the
package from a checkout of this repository, with the .deb or RPM
installed for the library::

    pip install ./tcslog-py

With cargo, for Rust
--------------------

Name the crate as a dependency::

    [dependencies]
    tcslog = "0.7"

Or, working inside a checkout of this repository::

    [dependencies]
    tcslog = { path = "../tcslog" }

Then build as usual::

    cargo build

A writer needs the machine's timer resolution, given when the crate is
built, as `The timer resolution`_ below says. `6. Write and read a log
from Rust`_ is a complete program that writes a log and reads it back.

Note that ``()`` as the callbacks does nothing when a segment file
fills, which leaves the files in the directory. That suits development
and the examples. A program storing telemetry in earnest should
pass a handler of its own, implementing ``send``; see `Handing over a
segment file`_.

The timer resolution
--------------------

A segment file is identified by the time it was created, so Tcslog needs
to know how finely the writer's clock advances: when two files are named
within one tick of it, the writer waits for the clock to move on, and it
has to be told how long that is. The value is supplied at build time, in
nanoseconds, as ``TIMER_RESOLUTION``. Nothing is guessed for you, since a
figure guessed in the source would be wrong on some machine.

**It need not be exact.** The true figure is hard to come by: nothing in
the Rust standard library reports it, and what ``thread::sleep`` actually
waits for a given duration is only loosely bounded -- on Linux it is
subject to the scheduler's timer slack rather than to any stated clock
granularity. So a writer corrects a value that proves too small, by the
rule in `Learning the timer resolution`_, and ``timer_resolution()``
reports what it arrived at. A value of 1 is a reasonable place to
start.

The usual way is a per-machine Cargo configuration file, which keeps the
value out of the source tree. Copy the example and edit it::

    cp .cargo/config.toml.example .cargo/config.toml
    $EDITOR .cargo/config.toml

It holds::

    [env]
    TIMER_RESOLUTION = "1"

Either way works; the environment variable can also be given on the
command line::

    TIMER_RESOLUTION=1 cargo build

**Supplying nothing is allowed, and is reported at run time.** Left unset,
the value is zero: the crate builds, and ``LogWrite::new`` then refuses to
open a log and reports ``TimerResolutionZero``. That is deliberate. A
program taking Tcslog from a registry has no ``.cargo/config.toml`` of
this repository's, and a build that stopped would leave it with a failure
inside somebody else's build script rather than anything it could act on;
an error from ``LogWrite::new`` names itself and says what to set. Zero is
also the one value the widening rule cannot correct, doubling it leaving
it zero, so it cannot simply be treated as a small number.

A value that is not a nanosecond count does stop the build. Not setting
the variable says nobody said; setting it to nonsense says somebody said
something wrong, which is worth stopping for.

Reading a log needs no timer resolution, because nothing is being
created. A program that only reads can take the crate without the
default features and supply no value at all::

    [dependencies]
    tcslog = { version = "0.7", default-features = false }

The real-time clock must be set
-------------------------------

**The system's real-time clock must hold the correct time before any
Tcslog function is called.** On a system that acquires the time from
elsewhere -- a ground station, a GPS receiver, an NTP server, a
real-time clock chip read at boot -- that acquisition has to complete
first.

``LogWrite::new`` checks what it can. Most systems leave an unset clock
at the UNIX epoch or before it, so a clock that does not read later than
the epoch is taken as unset and refused with ``ClockError``; the log is
not created and nothing is written. A clock that is set but wrong cannot
be detected, and Tcslog does not try: the times it records are then
wrong by however much the clock is, and nothing later corrects them.

The reason the requirement is this strict, rather than a matter of tidy
timestamps, is in `The clock a writer keeps`_: a writer reads the
real-time clock exactly once, when it is constructed, and a correction
arriving after that does not reach the identifiers already minted.

Inspecting a log: tcslog-tools
------------------------------

``tcslog-dump`` reads a whole log and prints it, and ``tcslog-dumphdr``
prints one segment file's header. They are a separate crate,
``tcslog-tools``, in its own repository: they only read a log, so they
want neither the library's ``write`` feature nor the build-time timer
resolution that comes with it, and someone who only needs to look at a
log should not have to build the writing side to do it. Install both
from the registry::

    cargo install tcslog-tools

or as the ``tcslog-tools`` package, a .deb or an RPM from its `GitHub
releases <https://github.com/vomlehn/tcslog-tools/releases>`__, which
installs both under ``/opt/tcs/bin``.

Their own documentation -- installing them, their arguments, and their
options -- is ``docs/tcslog-tools.rst`` in the `tcslog-tools repository
<https://github.com/vomlehn/tcslog-tools>`_.

Getting Started
===============

This chapter writes a log, reads it back, sends its files away as a
vehicle would, loses one of them, and reads what is left, in a few
short programs: in Python, which needs nothing compiled, then reading
the same log from C and writing one from Rust. Each step shows what it
prints. The times and the segment file names you see will be your own.

Before you start
----------------

* For Python and C, install the ``tcslog`` package, as `From the
  packages`_ says. For Rust, have a Rust toolchain, 1.75 or later, from
  https://rustup.rs.
* Make a directory to work in, and ``cd`` into it.
* Check that the system's clock is set: ``date`` should print today.
  `The real-time clock must be set`_ says why it matters.

1. Write a log
--------------

1. Save this as ``write-log.py``. It writes ten records, each a short
   piece of text, into a log in the directory ``demo-log``, whose
   segment files are named ``tlm-``, an identifier, and ``.seg``. Each
   segment file holds at most 64 bytes of records, so that ten fill
   several::

      import os

      import tcslog

      os.makedirs("demo-log", exist_ok=True)
      callbacks = tcslog.WriteCallbacks()  # keep filled files in the log
      with tcslog.LogWrite("demo-log", "tlm-", ".seg",
                           tcslog.segment_file_header_len() + 64,
                           tcslog.Format.VARIABLE_TS_RC, callbacks) as log:
          for i in range(1, 11):
              log.write_str(f"temp={20 + i}C")
      print("wrote 10 records")

   ``Format.VARIABLE_TS_RC`` stores each record with the time it was
   written and its number; `Record Formats`_ gives the others.

2. Run it, and look at the log::

      $ python3 write-log.py
      wrote 10 records
      $ ls demo-log
      tlm-18ef-f418-51e5-5d06.seg
      tlm-18ef-f418-51e6-46c7.seg
      tlm-18ef-f418-51e6-bb85.seg
      tlm-18ef-f418-51e7-313b.seg
      tlm-18ef-f418-51e7-8d81.seg

   Each identifier is the time its segment file was started, in
   hexadecimal, so the names sort in the order they were written.

2. Read it back
---------------

1. Save this as ``read-log.py``. It reads the log named on its command
   line, ``demo-log`` unless another is given, and prints each record's
   number, when it was written, and its text. The exceptions it catches
   besides ``Eof`` are news about the log, not failures, and it reads on
   after them::

      import sys

      import tcslog

      log_dir = sys.argv[1] if len(sys.argv) > 1 else "demo-log"
      buf = bytearray(256)
      with tcslog.LogRead(log_dir, "tlm-", ".seg") as log:
          while True:
              try:
                  res = log.read(buf)
              except tcslog.Eof:
                  break
              except tcslog.SessionEnd:
                  print("-- end of session --")
                  continue
              except tcslog.ReadTruncated as e:
                  print(f"-- {e.lost} segment file(s) lost --")
                  continue
              text = buf[:res.n].decode()
              when = tcslog.format_timestamp(res.timestamp)
              print(f"{res.record_count:3}  {when}  {text}")

2. Run it::

      $ python3 read-log.py
        1  2026-12-10T17:19:21.634536220Z  temp=21C
        2  2026-12-10T17:19:21.634546763Z  temp=22C
        3  2026-12-10T17:19:21.634552490Z  temp=23C
      ...
       10  2026-12-10T17:19:21.634637061Z  temp=30C

3. Run ``python3 write-log.py`` again, then ``python3 read-log.py``.
   The second run of the writer was a second *session*, which numbers
   its records from 1 again, and the reader says where it starts::

        9  2026-12-10T17:19:21.634632964Z  temp=29C
       10  2026-12-10T17:19:21.634637061Z  temp=30C
      -- end of session --
        1  2026-12-10T17:19:21.735520039Z  temp=21C
        2  2026-12-10T17:19:21.735529965Z  temp=22C

3. Send the files away
----------------------

A vehicle doesn't keep its log: it sends each segment file home once
the file is full, and takes it out of the log. The writer calls ``send``
on its callbacks with each file it has filled, and with the last one
when it is closed.

1. Start again with an empty log: ``rm -r demo-log``.

2. Save this as ``send-log.py``. Its ``send`` moves each file into
   ``outbox``, standing in for a radio::

      import os
      import shutil

      import tcslog


      class Outbox(tcslog.WriteCallbacks):
          """Moves each filled segment file into outbox/, ready to send."""

          def send(self, path: str) -> None:
              shutil.move(path, "outbox")
              print("sent", os.path.basename(path))


      os.makedirs("demo-log", exist_ok=True)
      os.makedirs("outbox", exist_ok=True)
      with tcslog.LogWrite("demo-log", "tlm-", ".seg",
                           tcslog.segment_file_header_len() + 64,
                           tcslog.Format.VARIABLE_TS_RC, Outbox()) as log:
          for i in range(1, 11):
              log.write_str(f"temp={20 + i}C")

3. Run it::

      $ python3 send-log.py
      sent tlm-18ef-f418-5dfa-ffc7.seg
      sent tlm-18ef-f418-5dfd-049b.seg
      sent tlm-18ef-f418-5dfe-17e3.seg
      sent tlm-18ef-f418-5e00-6a3f.seg
      sent tlm-18ef-f418-5e01-650b.seg

   ``demo-log`` is now empty, and ``outbox`` holds the five files. On
   the ground, the files received are a log like any other:
   ``python3 read-log.py outbox`` reads all ten records from them.

4. Lose a file, and read what is left
-------------------------------------

1. Delete the second file, as if it never arrived::

      rm outbox/tlm-18ef-f418-5dfd-049b.seg

   (Use the second name ``ls outbox`` gives you.)

2. Read the rest::

      $ python3 read-log.py outbox
        1  2026-12-10T17:19:21.837282727Z  temp=21C
        2  2026-12-10T17:19:21.837293220Z  temp=22C
      -- 1 segment file(s) lost --
        6  2026-12-10T17:19:21.837545799Z  temp=26C
        7  2026-12-10T17:19:21.837551962Z  temp=27C
        8  2026-12-10T17:19:21.837556119Z  temp=28C
        9  2026-12-10T17:19:21.837623148Z  temp=29C
       10  2026-12-10T17:19:21.837627447Z  temp=30C

   The reader found the gap, said how many files were missing, and went
   on from the first whole record after it. Records 3 to 5 had bytes in
   the lost file, so they are gone; the record numbers show which.
   `Advantages when things go wrong`_ says what else a reader recovers
   from.

5. Read the log from C
----------------------

A log reads the same in every language. This C program reads the log
``write-log.py`` writes.

1. Run ``python3 write-log.py`` to have a log in ``demo-log`` again.

2. Save this as ``read-log.c``::

      /* Reads back the log write-log.py wrote, from C. */
      #include <stdio.h>

      #include "tcslogc.h"

      int main(void)
      {
              struct TcslogRead *log;
              TcslogStatus status = tcslog_read_open("demo-log", "tlm-",
                                                     ".seg", &log);

              if (status != TCSLOG_STATUS_OK) {
                      fprintf(stderr, "can't open the log: %s\n",
                              tcslog_status_str(status));
                      return 1;
              }
              for (;;) {
                      uint8_t buf[256];
                      char when[TCSLOG_TIMESTAMP_STR_LEN + 1];
                      struct TcslogReadResult res;

                      status = tcslog_read_record(log, buf, sizeof buf, &res);
                      if (status == TCSLOG_STATUS_EOF)
                              break;
                      if (status == TCSLOG_STATUS_SESSION_END) {
                              printf("-- end of session --\n");
                              continue;
                      }
                      if (status != TCSLOG_STATUS_OK) {
                              printf("-- %s --\n", tcslog_status_str(status));
                              continue;
                      }
                      tcslog_format_timestamp(res.timestamp, when,
                                              sizeof when);
                      printf("%3llu  %s  %.*s\n",
                             (unsigned long long)res.record_count, when,
                             (int)res.n, (const char *)buf);
              }
              tcslog_read_close(log);
              return 0;
      }

3. Build it and run it::

      $ cc -o read-log read-log.c $(pkg-config --cflags --libs tcslogc)
      $ ./read-log
        1  2026-12-10T17:19:41.263224003Z  temp=21C
        2  2026-12-10T17:19:41.263234288Z  temp=22C
      ...

   The same file builds as C++, with ``c++ -x c++`` in place of ``cc``.
   `Calling From C/C++`_ says more, and `The C++ interface`_ gives the
   header's classes.

6. Write and read a log from Rust
---------------------------------

1. Make a project, and add the crate::

      cargo new first-log
      cd first-log
      cargo add tcslog@0.7

2. Tell the build the machine's timer resolution, which a writer needs
   and nothing guesses (`The timer resolution`_ says why); 1 nanosecond
   is a fine start. Make ``.cargo/config.toml`` in the project,
   holding::

      [env]
      TIMER_RESOLUTION = "1"

3. Replace ``src/main.rs`` with::

      use tcslog::{
          Format, LogError, LogRead, LogWrite, SEGMENT_FILE_HEADER_LEN,
      };

      fn main() {
          // An error said in words, rather than in the Debug form that
          // returning it from main would print.
          if let Err(e) = run() {
              eprintln!("demo: {e}");
              std::process::exit(1);
          }
      }

      fn run() -> Result<(), LogError> {
          std::fs::create_dir_all("demo-log")?;

          // Write ten records, with segment files of 64 bytes of records each
          let mut log = LogWrite::new(
              "demo-log",
              "tlm-",
              ".seg",
              SEGMENT_FILE_HEADER_LEN + 64,
              Format::VariableTsRc,
              (), // no callbacks: filled files stay in the log
          )?;
          for i in 1..=10 {
              log.write_str(&format!("temp={}C", 20 + i))?;
          }
          drop(log); // flushes the last segment file

          // Read them back
          let mut log = LogRead::new("demo-log", "tlm-", ".seg")?;
          let mut buf = [0u8; 256];
          loop {
              match log.read(&mut buf) {
                  Ok(res) => {
                      let payload = &buf[..res.n as usize];
                      println!("{}", String::from_utf8_lossy(payload));
                  }
                  Err(LogError::Eof) => break,
                  Err(LogError::SessionEnd) => println!("-- end of session --"),
                  Err(LogError::ReadTruncated { lost, .. }) => {
                      println!("-- {lost} segment file(s) lost --");
                  }
                  Err(e) => return Err(e),
              }
          }
          Ok(())
      }

4. Run it::

      $ cargo run -q
      temp=21C
      temp=22C
      ...
      temp=30C

   `Functions`_ describes ``LogWrite`` and ``LogRead``, and `Callbacks
   With a Context`_ how a Rust program hands its files over.

7. Look at a log from the command line
--------------------------------------

``tcslog-dump``, in tcslog-tools, prints any log, whatever wrote it,
without a program of your own. With tcslog-tools installed (`Inspecting
a log: tcslog-tools`_)::

    $ tcslog-dump demo-log tlm- .seg --text
        temp=21C (8 bytes, ts=2026-12-10T17:19:41.263224003Z, rc=1)
        ...

Where to go next
----------------

* `Concepts`_ names the parts of a log, and `Record Formats`_ and
  `Managing Storage Space`_ say how to choose a format and size a log.
* `Running the sample`_ and the examples the ``tcslog-gen`` package
  installs in ``/opt/tcs/share/examples/tcslog`` are complete programs
  in Rust, C, C++ and Python.
* If something didn't go as shown, see `Troubleshooting`_.

Concepts
========

Segment file
    One file of a log. It holds a header followed by records. At most
    ``seg_size_max`` bytes, and exactly that many unless it is the last
    one of a run.

Log
    A directory together with a prefix and a suffix. Every file in that
    directory whose name begins with the prefix and ends with the suffix
    is a segment file of that log. One directory can therefore hold
    several unrelated logs, distinguished by their prefixes.

Record
    One unit of telemetry: a payload supplied by the caller, together
    with whatever metadata the log's format adds. A record may be larger
    than a segment file, in which case it continues into the next one.

Session
    Everything one ``LogWrite`` writes. Constructing a ``LogWrite``
    starts a session, and so does the first write after ``clear()``. A
    reader reports a boundary between one session and the next before
    returning the records of the later one.

    Sessions matter because a new one begins whenever writing was
    interrupted -- deliberately, or by a fault. Record numbering restarts
    with each session, so a reader that did not announce the boundary
    would appear to hand back two records with the same number.

.. figure:: segment-file.svg
   :alt: A segment file is its 53-byte header, then records, each a data
         header and its payload, up to seg_size_max bytes. A record that
         does not fit continues into the next file of the session, whose
         header's remaining field says how many bytes of it are owed. The
         header's nine fields and their sizes are shown, and each format's
         data header: none for Fixed, 4 bytes for VariableSimple, 18 for
         VariableTsRc.
   :width: 100%

   What a segment file holds: its header, then records, each a data
   header and a payload. A record that does not fit continues into the
   next file. `Record Formats`_ says what each format's data header holds.

How the pieces work together, in the life of a log that a vehicle sends
home a file at a time, as `Getting Started`_ does:

.. figure:: log-life.svg
   :alt: On the vehicle, a program writes records with LogWrite into a
         log directory, a new segment file started as each fills. As each
         fills, send moves it out of the log to the radio. The downlink
         may lose a file: here file 2. On the ground, LogRead reads the
         files received: records 1 and 2, then one segment file lost,
         then records 6 to 10.
   :width: 100%

   A log from the vehicle to the ground. The writer hands each file it
   fills to ``send``; on the ground, the files that arrive are a log like
   any other, and the reader says where files went missing.

Record Formats
==============

The format is chosen when a log is created and cannot change within it.
It fixes what each record may hold and how much every record costs
beyond its payload.

In the table, *data header* is the per-record bookkeeping Tcslog adds
ahead of the payload; the byte count given is what each record costs in
addition to its payload bytes. ``RecSize`` is the type holding a payload
length, which is a 32-bit unsigned integer, so ``RecSize::MAX`` is
4294967295. ``Timestamp`` and ``RecordCount`` are both 64-bit unsigned
integers.

.. table:: Record formats
   :widths: 12 14 30 44

   +----------------+----------------+---------------------------------+----------------------------------------+
   | Format         | Payload size   | Data header elements            | When to use it                         |
   |                | (bytes)        |                                 |                                        |
   +================+================+=================================+========================================+
   | ``Fixed(n)``   | Exactly ``n``, | None. **0 bytes per record.**   | Telemetry of one fixed shape: a        |
   |                | which must be  |                                 | sensor frame, a fixed-width status     |
   |                | from 1 to      | Records sit directly against    | word, a packed structure. The most     |
   |                | ``RecSize::    | one another, since a reader     | compact choice, because a record       |
   |                | MAX``.         | already knows how long each     | costs nothing beyond its payload.      |
   |                |                | one is.                         | Use it when the length will not        |
   |                |                |                                 | change for the life of the log, and    |
   |                |                |                                 | when the payload already carries       |
   |                |                |                                 | whatever timing the ground needs.      |
   |                |                |                                 | A payload of any other length,         |
   |                |                |                                 | including an empty one, is refused.    |
   +----------------+----------------+---------------------------------+----------------------------------------+
   | ``Variable     | 0 to           | ``n``: ``RecSize``. The number  | Telemetry of varying size that         |
   | Simple``       | ``RecSize::    | of payload bytes in this        | already carries its own timestamp:     |
   |                | MAX`` - 4.     | record.                         | text messages, packets from a bus      |
   |                |                |                                 | that stamps them, anything already     |
   |                | Empty records  | **4 bytes per record.**         | timed upstream. Pays for a length      |
   |                | are allowed.   |                                 | and nothing else. This is the usual    |
   |                |                |                                 | choice when records vary in size.      |
   +----------------+----------------+---------------------------------+----------------------------------------+
   | ``Variable     | 0 to           | ``n``: ``RecSize``. The number  | Telemetry that must be dated and       |
   | TsRc``         | ``RecSize::    | of payload bytes in this        | counted by the logger rather than by   |
   |                | MAX`` - 18.    | record.                         | its source: sensors that report no     |
   |                |                |                                 | time of their own, or a log that must  |
   |                | Empty records  | ``timestamp``: ``Timestamp``.   | show the order and spacing of what it  |
   |                | are allowed.   | When the record was written, as | received. The record count also        |
   |                |                | nanoseconds since the UNIX      | reveals a gap in a session directly.   |
   |                |                | epoch. Generated by Tcslog.     | The widest data header of the three,   |
   |                |                |                                 | so the least suited to very short      |
   |                |                | ``record count``:               | records: eighteen bytes of bookkeeping |
   |                |                | ``RecordCount``. This record's  | on a four-byte payload is mostly       |
   |                |                | position within its session,    | bookkeeping.                           |
   |                |                | starting at 1. Generated by     |                                        |
   |                |                | Tcslog.                         |                                        |
   |                |                |                                 |                                        |
   |                |                | **18 bytes per record.**        |                                        |
   +----------------+----------------+---------------------------------+----------------------------------------+

Choosing a segment file size
----------------------------

``seg_size_max`` must be strictly greater than
``SEGMENT_FILE_HEADER_LEN`` plus one data header for the format in use; a
file that could not hold a single data header would leave the writer
nowhere to put a record. Anything less is refused with
``SegSizeTooSmall``.

Beyond that floor the size is a trade. A smaller segment file loses less
telemetry when one is damaged, and lets data go down in finer pieces. A
larger one spends less of the log on per-file headers and rolls less
often. Sizing the file so that a whole number of records fits exactly is
worth doing where records have a fixed size, because then no record ever
straddles a boundary and no record is ever at risk from the loss of two
files instead of one.

Note that ``seg_size_max`` counts the whole file, header included, which
is why ``SEGMENT_FILE_HEADER_LEN`` is public: a caller wanting a
particular amount of telemetry per file adds the two.

Managing Storage Space
======================

A log takes as much space as its segment files, and Tcslog keeps that
bounded only as long as filled files leave. Each filled file is handed to
``send`` (see `Handing over a segment file`_), and what becomes of it after
that is the program's: the files it has taken stay on the disk until it
sends, moves or deletes them. Most storage trouble is files piling up
there, because the downlink cannot keep up or because whatever takes them
has stopped. This section says how to plan for that, how to watch for it
and what to do when it happens.

What takes up the space
-----------------------

Three kinds of file are in a log's directory:

1. **The file being written.** One per log, at most ``seg_size_max`` bytes.

2. **Filled files not yet handed over.** Normally none: ``send`` is called
   as each one fills, and at the next start for any found then.

3. **Files ``send`` has taken and not yet got rid of.** These are renamed
   out of the log's naming pattern -- a program usually adds a suffix of
   its own -- and wait there until the program deals with them. tcspecial,
   for example, adds ``.segsend`` and runs a program called ``segsend`` on
   each, one at a time.

Each full file is exactly ``seg_size_max`` bytes, so the space a log takes
is very nearly the number of its files times ``seg_size_max``.

Sizing the budget
-----------------

Work out the most the files of the third kind can come to, and give the
log at least that much space, with room to spare.

1. **Find how fast the log fills.** Add up the records written each second
   and the bytes each takes, payload and bookkeeping (see `Record
   Formats`_). Call it *R* bytes a second.

2. **Find the longest time nothing can go down.** The longest gap between
   ground passes, plus the longest a pass can be missed. Call it *T*
   seconds.

3. **Multiply, and add a margin.** *R* × *T* is what piles up while
   nothing leaves; double it, at least, for the passes that are short or
   lost. A log written at 200 bytes a second through a 12-hour gap gathers
   200 × 43,200 = 8,640,000 bytes, about 8.3 MiB: give it 17 MiB or more.

4. **Check the file count.** With 64 KiB segment files, 17 MiB is about 272
   files. Every start scans the log's directory (see `Handing over a
   segment file`_), so a budget of many thousands of small files makes
   each start slower; a larger ``seg_size_max`` keeps the count down (see
   `Choosing a segment file size`_).

Keeping the log on a file system of its own
-------------------------------------------

Put the log directory on a file system of its own, a partition or a
loop-mounted image, so that a log that fills its space fills nothing
else, and the rest of the system keeps the space it needs. On a desk, an
image file does; a vehicle gives the log a partition sized as above.

.. code-block:: console

   $ truncate -s 32M telemetry.img
   $ mkfs.ext4 -q telemetry.img
   $ sudo mkdir -p /var/opt/tcs/telemetry
   $ sudo mount -o loop telemetry.img /var/opt/tcs/telemetry

A disk quota on the user that writes the log does as well where a file
system cannot be given.

Watching how full it is
-----------------------

Look at three figures, on the vehicle or in what it sends down about
itself:

1. **How full the file system is.**

   .. code-block:: console

      $ df -h /var/opt/tcs/telemetry
      Filesystem      Size  Used Avail Use% Mounted on
      /dev/loop7       27M  2.1M   23M   9% /var/opt/tcs/telemetry

2. **How many files are waiting.** With tcspecial's suffix:

   .. code-block:: console

      $ ls /var/opt/tcs/telemetry/*.segsend | wc -l
      3

   One or two is a log being handed over as it should be. A count that
   grows from pass to pass is a downlink that is falling behind, or a
   program taking the files that has stopped.

3. **How much space they take.**

   .. code-block:: console

      $ du -ch /var/opt/tcs/telemetry/*.segsend | tail -1
      192K    total

A tcspecial whose ``segsend`` is not there, or cannot be run, says so in
every beacon, whose status flag reads ``ask-status``, and QUERY_STATUS
says which it is. Its filled files wait, as above, until a start that has
a ``segsend``.

When the downlink falls behind
------------------------------

When the waiting files grow faster than they go down, choose one of these,
in this order:

1. **Send less.** Lower the rate at which records are written, or log
   fewer things, until the waiting count stops growing.

2. **Send what matters first.** The program that takes the files may send
   the newest first, so that the ground sees what is happening now, and
   catch up on the older ones later.

3. **Free space a file at a time.** Delete the oldest waiting files, or
   every other one to thin the log evenly. Each file's name holds the time
   it was made, so a plain sort lists them oldest first:

   .. code-block:: console

      $ ls /var/opt/tcs/telemetry/*.segsend | sort | head -n 10 | xargs rm --

   A reader reports each missing file as a gap and reads on (see
   `Advantages when things go wrong`_); what is lost is that file's
   records, and at most one more that straddled its boundary. Delete only
   files that have been handed over -- those with the program's suffix --
   never the one being written or a file still in the log's pattern.

When the space runs out
-----------------------

Nothing stops at once. The write that finds no room fails; the file it
was writing is given up, handed to ``send`` and replaced by a fresh one,
and the caller is told with ``IoError`` (see `When a write fails`_). Each
write after that tries again, and succeeds as soon as there is room. So
the records written while the space is full are lost, and nothing before
them. Free some space, by any of the ways above, and the log carries on by
itself.

After a restart
---------------

At every start ``LogWrite::new`` hands each segment file it finds in the
log's pattern to ``send``: the file that was being written when the
program stopped, and any filled ones it had not yet handed over. Files the
program had already taken, renamed out of the pattern, are its own to
pick up; tcspecial hands every ``.segsend`` file it finds to ``segsend``
again as it starts. So a restart sends nothing twice from Tcslog's side
and loses nothing on the disk, but the files waiting then still need room
until they have gone.

Callbacks With a Context
========================

Because ``WriteCallbacks`` is a trait, the callbacks reach whatever the
implementation holds -- a radio handle, a queue of files awaiting a
downlink pass, a counter. That is the usual reason to implement it on
something other than a unit struct:

.. code-block:: rust

    use std::path::Path;
    use tcslog::{Format, LogWrite, WriteCallbacks, SEGMENT_FILE_HEADER_LEN};

    struct Downlink<'a> {
        queued: &'a mut usize,
    }

    impl WriteCallbacks for Downlink<'_> {
        fn send(&mut self, path: &Path) -> std::io::Result<()> {
            std::fs::remove_file(path)?;   // a real one would queue it
            *self.queued += 1;
            Ok(())
        }
    }

    let mut queued = 0;
    {
        let mut log = LogWrite::new(
            "/var/telemetry", "seg-", ".tcslog",
            SEGMENT_FILE_HEADER_LEN + 65_536,
            Format::VariableSimple,
            Downlink { queued: &mut queued },
        )?;
        log.write_str("attitude nominal")?;
    }
    println!("{queued} file(s) queued");

What each method is obliged to do is in `Callbacks: WriteCallbacks`_:
in particular ``send`` must leave no file at the path it was
given.

Handing the handler over, or lending it
---------------------------------------

Passing the handler by value gives it to the writer, which lends it
back through ``LogWrite::handler`` and ``LogWrite::handler_mut``.
Passing ``&mut handler`` instead leaves it with the caller:

.. code-block:: rust

    let mut downlink = Downlink { queued: 0 };
    {
        let mut log = LogWrite::new(
            dir, "seg-", ".tcslog", size, Format::VariableSimple,
            &mut downlink,
        )?;
        log.write_str("attitude nominal")?;
    }
    println!("{} file(s) queued", downlink.queued);

That is usually what to do when the state matters after the log is
closed. The writer's own drop flushes the segment file still open and
hands it to ``send``, so a count kept inside a handler the writer owns
cannot be read once that has happened, where a handler the caller still
holds can.

``LogWrite`` is generic over the implementation, with ``()`` as the
default type, so ``LogWrite`` named without a parameter is a writer with
no callbacks.

Calling From C/C++
==================

The code producing telemetry on a flight system is often C or C++, and
a library that code cannot call is one that does not get used where the
data is. So a C or C++ program reaches the same two interfaces through
``tcslogc``, a crate in this workspace that presents ``LogWrite`` and
``LogRead`` as a C ABI. It is a separate crate because a C interface has
to be built as a shared and a static library, which a crate cannot be
only when asked, and because the unsafe code an ABI needs is then
confined to it: the library itself contains none.

Nothing about the log changes. A log written from C or C++ is read by
a Rust or Python caller and the other way round, the stored format being
the same one.

Everything in this chapter applies to C and C++ alike, and for C++ the
header has classes besides; see `The C++ interface`_. The header
declares its functions inside ``extern "C"`` when compiled as C++, and
gives its enums a fixed ``int32_t`` or ``uint32_t`` underlying type
there, so a C++ program includes it, calls it, and links against it
exactly as a C program does. ``make capi-test`` compiles the binding's
smoke test once as C11 and once as C++11 and runs both, so a header
that only one of the two compilers accepted would fail the tests.

The library's version
---------------------

The shared library's soname is ``libtcslogc.so.1``. The ``1`` is the
ABI's version, not the package's: it is the whole number in
``tcslogc/abi-version``, from which ``tcslogc/build.rs`` sets the
soname and the Makefile the installed names, so the two cannot
disagree. It is bumped only when the ABI changes incompatibly -- when a
function's signature or behaviour changes incompatibly, or a function is
removed, or a struct or enum the header exposes changes its layout or
its values -- and then a program built against the old ABI is refused
by the loader rather than started against the new one. Adding a
function, or a status after the last, changes nothing a built program
relies on and does not bump it. In this repository the libraries cargo builds
keep the crate's name, ``libtcslogc``, which is what the tests and
examples here link; only an install renames them.

``TIMER_RESOLUTION`` is a build-time value of the Rust library, so it is
fixed when the library is built and a C caller cannot supply it. See
`The timer resolution`_; a library built without it
reports ``TCSLOG_STATUS_TIMER_RESOLUTION_ZERO`` when a writer is opened.

How the interface is shaped
---------------------------

Every function returns a ``TcslogStatus``, and everything the caller
wants back is written through a pointer argument. That is what lets a C
caller check an outcome without ambiguity: no status can be confused
with data, and no out-parameter has to double as an error signal.

``TCSLOG_STATUS_OK`` is zero and every other code is positive, so ``if
(status)`` reads as "something happened". The first five are not
failures at all -- they are what the library reports about the telemetry
itself, and a caller carries on after each. The full list, with the
``LogError`` and Python exception each corresponds to and what to do
about it, is `Every outcome, in each language`_; ``tcslog_status_str``
gives a short description of any of them at runtime.

The numbers are ABI. Once a program has been compiled against the
header they are fixed, so a code's value never changes and a new one is
only ever added after the last.

Handles are opaque. ``tcslog_write_open`` and ``tcslog_read_open``
produce one, leaving it null if they fail, and ``tcslog_write_close``
and ``tcslog_read_close`` release one. Both closers accept null, as
``free`` does, and a handle must not be used after being closed.

Three functions need no handle, being what a caller wants before it has
one. None can fail, so each returns its answer directly rather than a
status::

    uint32_t    tcslog_segment_file_header_len(void);
    void        tcslog_format_version(uint32_t *major, uint32_t *minor,
                                      uint32_t *patch);
    const char *tcslog_status_str(TcslogStatus status);

Three more render and parse the text forms a log uses, into a buffer
the caller supplies::

    TcslogStatus tcslog_seg_id_format(uint64_t id, char *buf, size_t cap);
    TcslogStatus tcslog_seg_id_parse(const char *text, uint64_t *out);
    TcslogStatus tcslog_format_timestamp(uint64_t ts, char *buf, size_t cap);

``tcslog_seg_id_format`` renders an identifier as it appears in a
segment file's name, which is ``SegId``'s ``Display``, and
``tcslog_seg_id_parse`` is ``SegId::parse``. ``tcslog_format_timestamp``
renders a record's timestamp as ``format_timestamp`` does. Each
rendering has a fixed length, ``TCSLOG_SEG_ID_STR_LEN`` and
``TCSLOG_TIMESTAMP_STR_LEN``, and a buffer must hold that and a NUL; a
shorter one is refused with ``TCSLOG_STATUS_BUFFER_TOO_SMALL`` and left
untouched.

``tcslog_segment_file_header_len`` is the C route to
``SEGMENT_FILE_HEADER_LEN``, which ``seg_size_max`` is given relative
to, so a caller wanting a particular amount of telemetry per file adds
the two rather than hard-coding a length this build might not agree
with. ``tcslog_format_version`` is the route to the three version
constants; any of its pointers may be null for a caller wanting only
some of them. ``tcslog_status_str`` renders a status as a static string
that never needs freeing, and gives one even for a value it does not
recognize, so a program compiled against an older header still prints
something.

Writing
-------

``tcslog_write_open(dir, prefix, suffix, seg_size_max, format_tag, fixed_len, cb, out)``
    Begins writing, as ``LogWrite::new`` does and with the same
    arguments, except that the format is an integer tag --
    ``TCSLOG_FORMAT_FIXED``, ``TCSLOG_FORMAT_VARIABLE_SIMPLE``, or
    ``TCSLOG_FORMAT_VARIABLE_TS_RC`` -- and ``fixed_len`` carries the
    record length, which is read only for the first of those. A tag
    outside the three is refused with
    ``TCSLOG_STATUS_INVALID_FORMAT``. ``cb`` is this writer's callbacks
    and the context to hand them, and may be null for none; see
    `Callbacks from C/C++`_.

``tcslog_write_record(h, data, len, written)``
    Writes one record of ``len`` bytes. ``written``, when it is not
    null, is left holding what the record occupied in the log, its data
    header included. A ``len`` of zero is allowed and ``data`` may then
    be null.

``tcslog_write_flush(h)``
    Flushes the segment file being written, and reports a failure to do
    so.

``tcslog_write_clear(h)``
    Removes every segment file of this log.

``tcslog_write_timer_resolution(h, out)``
    Writes the resolution in force, which is the build-time value unless
    the writer found it too small and widened it.

``tcslog_write_session_id(h, out)``, ``tcslog_write_current_segment_id(h, out)``
    Write the identifier of the session being written and of the
    segment file being written, as ``LogWrite::session_id`` and
    ``LogWrite::current_segment_id`` return them.

``tcslog_write_last_meta(h, out)``
    Fills a ``TcslogRecordMeta`` -- ``meta``, ``timestamp`` and
    ``record_count`` -- with the metadata minted for the last record
    written, as ``LogWrite::last_meta`` returns it.

``tcslog_write_close(h)``
    Closes the writer. The segment file being written is flushed and, if
    it holds any records, handed to ``send`` -- so the records written
    last are not stranded in a file the caller was never told about.
    That file is short, unlike every other file ``send`` is given.

    A close cannot report a failure, so an error from that flush or from
    ``send`` is discarded. A caller that needs to know the last records
    reached storage calls ``tcslog_write_flush`` first, which does
    report.

Reading
-------

``tcslog_read_open(dir, prefix, suffix, out)``
    Begins reading, as ``LogRead::new`` does.

``tcslog_read_record(h, buf, cap, result)``
    Reads the next record into ``buf``. ``result`` is filled whatever
    the status, so its fields can be read without checking first, and
    holds:

    ``n``
        Payload bytes placed in the buffer, which are real telemetry
        whichever status came with them: the whole record on
        ``TCSLOG_STATUS_OK``, the bytes recovered of a record cut short on
        ``TCSLOG_STATUS_READ_TRUNCATED``, and the front of a record too
        large for the buffer on ``TCSLOG_STATUS_READ_OVERFLOW``.

    ``meta``, ``timestamp``, ``record_count``
        Which of the three metadata shapes the record had, and, for
        ``TCSLOG_META_VARIABLE_TS_RC``, the time it was written and its
        position in the session. The latter two are zero for the other
        shapes. They are filled whenever ``n`` is, so the front of a
        record that came with ``TCSLOG_STATUS_READ_TRUNCATED`` or
        ``TCSLOG_STATUS_READ_OVERFLOW`` is described as a whole one
        would be; a record whose data header was lost reports
        ``TCSLOG_META_VARIABLE_SIMPLE``.

    ``lost``
        Segment files found missing, on
        ``TCSLOG_STATUS_READ_TRUNCATED``. Zero where a record was cut
        short with no file missing at all.

``tcslog_read_segments_opened(h, out)``
    Writes the number of segment files this reader has opened.

``tcslog_read_last_meta(h, out)``
    Fills a ``TcslogRecordMeta`` with the metadata of the record most
    recently decoded, as ``LogRead::last_meta`` returns it.

``tcslog_read_current_header(h, out, present)``
    Fills a ``TcslogSegmentHeader`` with the header of the segment file
    now open and sets ``*present`` to 1, or sets ``*present`` to 0 when
    none is open, as ``LogRead::current_header`` returns ``None``.

``tcslog_read_collect_opened_headers(h, enable)``
    Turns header retention on, for non-zero ``enable``, or off, as
    ``LogRead::collect_opened_headers`` does.

``tcslog_read_take_opened_headers(h, out, cap, n)``
    Moves up to ``cap`` of the retained headers, oldest first, into the
    array at ``out`` and writes how many to ``*n``. Those that did not
    fit stay retained, so a caller drains them by calling until ``*n``
    comes back less than ``cap``. This is
    ``LogRead::take_opened_headers_into``, which allocates nothing,
    rather than ``take_opened_headers``, which returns a ``Vec``.

``tcslog_read_close(h)``
    Releases the reader.

The rule is the Rust one: read again until ``TCSLOG_STATUS_EOF``.
Everything else is news about the telemetry rather than a failure of the
reader, and `What a caller should do with each outcome`_ applies
unchanged -- including what it says about
``TCSLOG_STATUS_READ_OVERFLOW``, which is worth repeating because it is
the one code whose name invites the wrong reading. The buffer holds the
front of the record and the rest of it is gone, skipped rather than
kept; reading again returns the record after it, not another attempt at
this one. A buffer that overflowed once is too small for the log, and
the remedy is a bigger buffer next time rather than a retry now.

Callbacks from C/C++
--------------------

A writer is given its callbacks when it is opened, in a
``TcslogCallbacks`` that also carries the context they are handed back::

    typedef struct {
            int (*send)(void *ctx, const char *path);
            int (*record_complete)(void *ctx, int fd);
            void (*timer_resolution_adjusted)(void *ctx,
                                              uint64_t resolution_ns);
            void *ctx;
    } TcslogCallbacks;

    struct downlink { const char *dir; int queued; };

    static int on_send(void *ctx, const char *path) {
            struct downlink *d = (struct downlink *)ctx;  /* cast for C++ */
            /* must leave nothing at `path` */
            d->queued++;
            return 0;
    }

    struct downlink d = { "/var/downlinked", 0 };
    TcslogCallbacks cb = { on_send, NULL, NULL, &d };
    tcslog_write_open(dir, "seg-", ".tcslog", seg_size_max,
                      TCSLOG_FORMAT_VARIABLE_SIMPLE, 0, &cb, &w);

Any of the three pointers may be null, which is that callback unset, and
``cb`` itself may be null for none at all. ``ctx`` is never examined: it
may be null, a pointer to anything, or an integer cast to a pointer.

The structure is copied, so it need not outlive the call -- overwriting
it afterwards does not reach the writer. The ``ctx`` it holds is used
until the writer is closed and the library does not own it, so that must
outlive the writer.

Each writer has its own, so two logs in one process can have different
callbacks and different contexts. This is ``WriteCallbacks`` on the Rust
side, which the binding implements once and aims at whichever C or C++
functions a writer was opened with. A C++ callback is an ordinary
function, or a lambda with no captures, since the pointer must be a
plain function pointer; state a C++ caller would capture goes in
``ctx`` instead.

``send`` and ``record_complete`` return an ``int``: zero for success,
and anything else makes the write that triggered the callback report
``TCSLOG_STATUS_IO_ERROR``. That is the right answer for a ``send`` that
could not take a file -- the storage bound the log was given has stopped
holding, and the caller needs to know. ``record_complete`` is handed a
descriptor the library still owns, so it must not close it. That is on
Unix; elsewhere a file is a handle rather than a descriptor and does not
fit the ``int``, so ``record_complete`` is handed -1 and learns only that
a record ended.

What ``send`` has to do is what it has to do in Rust: when it returns
there must be no file at the path it was given and none matching the
log's naming pattern. See `Callbacks: WriteCallbacks`_.

The C++ interface
-----------------

A C++ program may call the C functions above directly, and everything in
this chapter applies to it. The same header, ``tcslogc.h``, has the
alternative, which only C++ sees: the same interface in classes named as
in Rust, which close their handles themselves.

.. code-block:: c++

    #include "tcslogc.h"

    struct Downlink : tcslog::WriteCallbacks {
            int queued = 0;
            int send(const char *path) {
                    /* must leave nothing at `path` */
                    queued++;
                    return 0;
            }
    };

    Downlink handler;
    tcslog::LogWrite w;
    if (w.open(dir, "seg-", ".tcslog", seg_size_max,
               tcslog::Format::variable_ts_rc(),
               &handler) == TCSLOG_STATUS_OK) {
            w.write_str("attitude nominal");
    }   /* w closes when it goes out of scope */

    tcslog::LogRead r;
    r.open(dir, "seg-", ".tcslog");
    char buf[256];
    tcslog::ReadResult res;
    while (r.read(buf, sizeof buf, res) != TCSLOG_STATUS_EOF) {
            /* as in C: carry on past SESSION_END, READ_TRUNCATED,
             * READ_OVERFLOW */
    }

``LogWrite`` and ``LogRead`` are closed until ``open`` succeeds, are
closed by ``close`` or when destroyed, and can be moved but not copied,
so each handle is closed exactly once. Every method returns the C
``Status``, as the functions do, and its name is the Rust method's:
``write``, ``write_str``, ``flush``, ``clear``, ``timer_resolution``,
``session_id``, ``current_segment_id``, ``last_meta``, ``read``,
``read_str``, ``segments_opened``, ``current_header``,
``collect_opened_headers`` and ``take_opened_headers_into``. Values come
back through reference parameters. ``Format::fixed(n)``,
``Format::variable_simple()`` and ``Format::variable_ts_rc()`` are the
three formats.

A writer's callbacks are the methods of a class derived from
``tcslog::WriteCallbacks``, with the signatures shown there. They are
not virtual: ``open`` sees the handler's own type and installs only the
methods that type defines itself, so one left alone is a null pointer to
the library and costs nothing per record. The handler is the context,
and must outlive the writer.

The header is C++11 and needs neither exceptions nor RTTI: nothing in it
throws, and it builds with ``-fno-exceptions -fno-rtti``. It allocates
nothing either. ``make capi-test`` runs ``tcslogc/examples/wrapper.cpp``,
which is built with those flags and replaces the global ``operator new``
with one that counts, and checks that the count stays at zero.

Allocation in the C/C++ binding
-------------------------------

Writing, reading, flushing, and the queries allocate nothing, as in the
library: a record is read into the caller's buffer, and the path handed
to ``send`` is built in a buffer the writer reserved when it was opened.
What allocates is confined to calls a caller makes once, or asks for
explicitly:

- ``tcslog_write_open`` and ``tcslog_read_open`` allocate the handle,
  and the library allocates the buffers it then reuses and the
  directory listing it opens from. This is unavoidable: the handle is
  opaque, and its size depends on the Rust standard library the binding
  was built with, so a C/C++ caller could not reserve storage for it.
  The matching close frees it.
- ``tcslog_write_clear`` enumerates the directory, which no platform
  offers without allocating.
- An I/O error the operating system reports may carry an allocated
  description, which is freed before the call returns. A callback's
  failure does not allocate.

``make capi-memcheck`` runs the smoke test, as C and as C++, under the
address sanitizer, which checks that every handle opened is freed.

Panics do not cross the boundary
--------------------------------

Letting a panic unwind out of a C or C++ function is undefined behaviour, so
every function catches one and reports ``TCSLOG_STATUS_PANIC`` instead.
A caller that sees it should treat the handle as unusable: the panic
happened part way through an operation and the binding cannot say how
far.

A complete program
------------------

Writing a log and reading it back:

.. code-block:: c

    #include <stdio.h>
    #include <string.h>
    #include "tcslogc.h"

    /* Handed each filled segment file, and the one still open when the
     * writer is closed. A real one must leave no file at the path it is
     * given, as the Callbacks from C section above says; this program
     * reads the log back below, so it reports what it was handed and
     * leaves the file where it is. */
    static int on_send(void *ctx, const char *path) {
            (void)ctx;
            printf("send: handed %s\n", path);
            return 0;
    }

    /* Nothing to do: not flushing trades a window in which a reset
     * loses the last record for the throughput of not flushing. */
    static int on_record_complete(void *ctx, int fd) {
            (void)ctx;
            (void)fd;
            return 0;
    }

    static void on_timer_resolution_adjusted(void *ctx, uint64_t ns) {
            (void)ctx;
            (void)ns;
    }

    int main(void) {
            /* Copied by the open below, so it may live on this stack. The
             * `ctx` is null here because none of the three needs one. */
            TcslogCallbacks cb = {
                    on_send,
                    on_record_complete,
                    on_timer_resolution_adjusted,
                    NULL,
            };

            TcslogWrite *w = NULL;
            TcslogStatus s = tcslog_write_open(
                    "/var/telemetry", "seg-", ".tcslog",
                    tcslog_segment_file_header_len() + 1024,
                    TCSLOG_FORMAT_VARIABLE_TS_RC, 0, &cb, &w);
            if (s != TCSLOG_STATUS_OK) {
                    fprintf(stderr, "open: %s\n", tcslog_status_str(s));
                    return 1;
            }

            const char *msg = "attitude nominal";
            s = tcslog_write_record(w, (const uint8_t *)msg, strlen(msg), NULL);
            if (s != TCSLOG_STATUS_OK) {
                    fprintf(stderr, "write: %s\n", tcslog_status_str(s));
                    tcslog_write_close(w);
                    return 1;
            }
            tcslog_write_close(w);

            TcslogRead *r = NULL;
            s = tcslog_read_open("/var/telemetry", "seg-", ".tcslog", &r);
            if (s != TCSLOG_STATUS_OK) {
                    fprintf(stderr, "open for reading: %s\n",
                            tcslog_status_str(s));
                    return 1;
            }

            for (;;) {
                    unsigned char buf[4096];
                    TcslogReadResult result;
                    s = tcslog_read_record(r, buf, sizeof buf, &result);
                    if (s == TCSLOG_STATUS_EOF) {
                            break;
                    }
                    if (s == TCSLOG_STATUS_OK) {
                            printf("#%lu %.*s\n",
                                   (unsigned long)result.record_count,
                                   (int)result.n, buf);
                    } else if (s == TCSLOG_STATUS_READ_TRUNCATED) {
                            printf("lost %lu file(s); %u byte(s) recovered\n",
                                   (unsigned long)result.lost, result.n);
                    } else if (s != TCSLOG_STATUS_SESSION_END) {
                            fprintf(stderr, "read: %s\n", tcslog_status_str(s));
                            tcslog_read_close(r);
                            return 1;
                    }
            }
            tcslog_read_close(r);
            return 0;
    }

A longer one, with a ``send`` callback that takes each filled segment
file out of the log the way a vehicle would, is
``tcslogc/examples/downlink.c`` in the repository.
``bin/run-capi-example`` builds it as C and runs it against a temporary
directory, and ``bin/run-capi-example --cxx`` builds the same file as
C++. Both it and the program above are written in the common subset of
C and C++, which costs only an explicit cast from ``void *``.

Calling From Python 3
=====================

A Python 3 program reaches the same two interfaces through the
``tcslog`` package in ``tcslog-py``. It is pure Python over ``ctypes``,
calling the very functions of the C ABI a C or C++ program calls, so it
needs nothing compiled beyond that library and has no dependencies
outside the standard library. A log written from Python is read from
Rust or C/C++, and the other way round.

How the package finds the library
---------------------------------

The package finds the library by looking, in order, at the
``TCSLOG_LIB`` environment variable, which names the file; beside the
package; as ``libtcslogc.so.1`` in the ``lib`` directory of the tree the
package was installed into, three directories up from it; on the system
loader's search path, which ``LD_LIBRARY_PATH`` extends; and in
``target/release`` then ``target/debug`` of the repository the package
sits in. So an installed package needs neither variable.

How the Python interface is shaped
----------------------------------

The names are the Rust crate's, with Python's conventions where the two
differ:

.. list-table:: The same names in Rust, C/C++ and Python
   :header-rows: 1
   :widths: 30 38 32

   * - Rust
     - C/C++
     - Python 3
   * - ``LogWrite::new(...)``
     - ``tcslog_write_open``
     - ``LogWrite(...)``
   * - ``LogWrite::write``
     - ``tcslog_write_record``
     - ``LogWrite.write``
   * - ``LogWrite::write_str``
     - ``tcslog_write_record``
     - ``LogWrite.write_str``
   * - ``LogWrite::flush``
     - ``tcslog_write_flush``
     - ``LogWrite.flush``
   * - ``LogWrite::clear``
     - ``tcslog_write_clear``
     - ``LogWrite.clear``
   * - ``LogWrite::timer_resolution``
     - ``tcslog_write_timer_resolution``
     - ``LogWrite.timer_resolution``
   * - dropping a ``LogWrite``
     - ``tcslog_write_close``
     - ``LogWrite.close``, or ``with``
   * - ``LogRead::new(...)``
     - ``tcslog_read_open``
     - ``LogRead(...)``
   * - ``LogRead::read``
     - ``tcslog_read_record``
     - ``LogRead.read``
   * - ``LogRead::read_str``
     - ``tcslog_read_record``
     - ``LogRead.read_str``
   * - ``LogRead::iter``
     - --
     - ``LogRead.iter``, or ``for``
   * - ``LogRead::segments_opened``
     - ``tcslog_read_segments_opened``
     - ``LogRead.segments_opened``
   * - ``LogWrite::session_id``
     - ``tcslog_write_session_id``
     - ``LogWrite.session_id``
   * - ``current_segment_id``
     - ``tcslog_write_current_segment_id``
     - ``LogWrite.current_segment_id``
   * - ``LogWrite::last_meta``
     - ``tcslog_write_last_meta``
     - ``LogWrite.last_meta``
   * - ``LogRead::last_meta``
     - ``tcslog_read_last_meta``
     - ``LogRead.last_meta``
   * - ``LogRead::current_header``
     - ``tcslog_read_current_header``
     - ``LogRead.current_header``
   * - ``collect_opened_headers``
     - ``tcslog_read_collect_opened_headers``
     - ``LogRead.collect_opened_headers``
   * - ``take_opened_headers``
     - --
     - ``LogRead.take_opened_headers``
   * - ``take_opened_headers_into``
     - ``tcslog_read_take_opened_headers``
     - --
   * - ``SegmentHeader``
     - ``TcslogSegmentHeader``
     - ``SegmentHeader``
   * - ``SegId`` and ``SegId::parse``
     - ``tcslog_seg_id_format``, ``_parse``
     - ``SegId``, ``SegId.parse``
   * - ``format_timestamp``
     - ``tcslog_format_timestamp``
     - ``format_timestamp``
   * - ``Meta`` from ``last_meta``
     - ``TcslogRecordMeta``
     - ``RecordMeta``
   * - dropping a ``LogRead``
     - ``tcslog_read_close``
     - ``LogRead.close``, or ``with``
   * - ``WriteCallbacks``
     - ``TcslogCallbacks``
     - ``WriteCallbacks``
   * - ``Format::Fixed(n)``
     - ``TCSLOG_FORMAT_FIXED``, ``n``
     - ``Format.fixed(n)``
   * - ``Format::VariableSimple``
     - ``TCSLOG_FORMAT_VARIABLE_SIMPLE``
     - ``Format.VARIABLE_SIMPLE``
   * - ``Format::VariableTsRc``
     - ``TCSLOG_FORMAT_VARIABLE_TS_RC``
     - ``Format.VARIABLE_TS_RC``
   * - ``Meta``
     - ``TcslogMeta``
     - ``Meta``
   * - ``ReadResult``
     - ``TcslogReadResult``
     - ``ReadResult``
   * - ``Record``
     - --
     - ``Record``
   * - ``LogError::Eof`` and the rest
     - ``TCSLOG_STATUS_EOF`` and the rest
     - ``Eof`` and the rest
   * - ``SEGMENT_FILE_HEADER_LEN``
     - ``tcslog_segment_file_header_len``
     - ``segment_file_header_len()``
   * - ``VERSION_*``
     - ``tcslog_format_version``
     - ``format_version()``

The table is the whole of the reading and writing interface, and the
three columns cover the same ground. What is Rust's alone is what only
a Rust caller could use: ``LogWrite::handler`` and ``handler_mut``,
which Python offers as the ``handler`` property and C/C++ has no need
of, holding its own ``ctx``; ``SegmentHeader``'s encoding to and from
bytes, and ``SeqId``, which are for tools that take segment files apart;
and ``record_trailer``, the support binaries' output format. C/C++ has
``take_opened_headers_into`` rather than ``take_opened_headers``, so
that it allocates nothing, and Python the other way round, there being
no list it could fill without making one.

Failures are exceptions, one class for each ``LogError`` variant and
each ``TcslogStatus``, all subclasses of ``tcslog.LogError`` and named
after the Rust variant: ``Eof``, ``SessionEnd``, ``ReadTruncated``,
``ReadOverflow``, ``IoError``, and so on, each with a ``status``
attribute giving its C value. As in Rust, ``Eof`` ends a read loop, and
``SessionEnd``, ``ReadTruncated`` and ``ReadOverflow`` are news about
the telemetry that a caller reads past; `What a caller should do with
each outcome`_ applies unchanged. ``ReadTruncated`` carries ``n`` and
``lost``, and ``ReadOverflow`` carries ``n``, the bytes that reached the
buffer; both carry ``result``, a ``ReadResult`` describing them.

``LogRead.read`` takes a writable buffer the caller owns, such as a
``bytearray``, and returns a ``ReadResult`` -- ``n``, ``meta``,
``timestamp``, and ``record_count`` -- whose ``n`` bytes at the front
of the buffer are the record. ``LogWrite.write`` takes any bytes-like
object and returns the bytes the record occupied, its data header
included.

Callbacks from Python
---------------------

A writer's callbacks are the methods of a ``tcslog.WriteCallbacks``
subclass, passed as the last argument when it is opened::

    class Downlink(tcslog.WriteCallbacks):
        def __init__(self, dest):
            self.dest, self.queued = dest, 0

        def send(self, path):
            # must leave nothing at `path`
            os.rename(path, os.path.join(self.dest, os.path.basename(path)))
            self.queued += 1

    w = tcslog.LogWrite(
        dir,
        "seg-",
        ".tcslog",
        seg_size_max,
        tcslog.Format.VARIABLE_SIMPLE,
        Downlink("/var/downlinked"),
    )

The object itself is the context, so two writers with two handler
objects keep their state apart, as ``ctx`` does in C/C++. Only the
methods a subclass overrides are installed; one left alone is a null
pointer to the library and costs nothing per record.

``send`` and ``record_complete`` report failure by raising. The write
that triggered the callback then raises ``tcslog.IoError``, with the
callback's exception as its ``__cause__``. ``record_complete`` is
handed the descriptor of a file the library still owns, as in C/C++,
and must not close it.

Allocation in Python
--------------------

The library underneath allocates nothing to write or read a record,
and the package keeps to that as far as Python allows. ``LogRead.read``
places the record in the caller's buffer rather than returning a new
``bytes``. Each handle keeps the out-parameters it hands to C for its
whole life. The ``ctypes`` view of a caller's buffer is made the first
time that buffer is passed and kept until a different one is, so
reading into, or writing from, the same buffer again makes no new view;
while a handle holds the view the buffer cannot be resized, which is
what keeps the address C was given valid, and closing the handle
releases it. ``bytes`` passed to ``LogWrite.write`` go to C in place.

What remains cannot be avoided in Python:

- Every value a call returns is a Python object: the ``ReadResult`` a
  read returns, the integers in it, and the integer a write returns.
- Every exception is an object, so each ``Eof``, ``SessionEnd``,
  ``ReadTruncated`` or ``ReadOverflow`` allocates one. These arrive once
  per session, loss, or log, not once per record.
- A read-only buffer other than ``bytes``, such as a ``memoryview`` of
  one, is copied before a write, since C must be given a stable address
  and ``ctypes`` can take one only from ``bytes`` or a writable buffer.
- Calling a ``WriteCallbacks`` method makes the Python objects its
  arguments need; the path ``send`` is given is a ``str``.
- Opening a handle allocates it, as in C/C++ and Rust, together with a
  ``ctypes`` callback object for each method the handler overrides.
- ``LogRead.iter`` allocates a ``bytes`` per record and a 64 KiB buffer
  per iterator, as ``LogRead::iter`` does in Rust.

A complete Python program
-------------------------

Writing a log and reading it back:

.. code-block:: python

    import tempfile
    import tcslog

    class Counting(tcslog.WriteCallbacks):
        # A real send must leave no file at the path it is given; this
        # program reads the log back below, so it only counts.
        def __init__(self):
            self.sent = 0

        def send(self, path):
            self.sent += 1

    log_dir = tempfile.mkdtemp()
    seg_size_max = tcslog.segment_file_header_len() + 4096

    with tcslog.LogWrite(log_dir, "seg-", ".tcslog", seg_size_max,
                         tcslog.Format.VARIABLE_TS_RC, Counting()) as w:
        for msg in ("attitude nominal", "battery 71 percent"):
            w.write_str(msg)
        w.flush()

    buf = bytearray(256)        # allocated once, reused for every read
    with tcslog.LogRead(log_dir, "seg-", ".tcslog") as r:
        while True:
            try:
                res = r.read(buf)
            except tcslog.Eof:
                break
            except (tcslog.SessionEnd, tcslog.ReadTruncated,
                    tcslog.ReadOverflow):
                continue
            print(res.record_count, buf[:res.n].decode())

A longer one, the counterpart of ``downlink.c``, is
``tcslog-py/examples/downlink.py``; ``bin/run-python-example`` runs it
against a temporary directory. ``make python-test`` runs the package's
tests, which drive it through the scenarios the C/C++ smoke test
drives the binding through.

Functions
=========

Everything below is reached through the crate root, for example
``use tcslog::LogWrite;``. Reading and writing both advance internal
state, so those methods take ``&mut self``.

Writing: LogWrite
-----------------

``LogWrite::new(dir, prefix, suffix, seg_size_max, format, handler) -> Result<LogWrite<H>, LogError>``
    Begins writing a log, in a new session. Every segment file already in
    ``dir`` whose name matches the prefix and suffix is handed to the
    ``send`` callback before this session's first segment file is
    created, so a new ``LogWrite`` never appends to what it finds: it
    takes the older files off the library's hands and starts afresh.

    ``dir``
        Name of the directory that is to hold the segment files. It must
        already exist; this function does not create it.

    ``prefix``
        String forming the first part of every segment file name. Must
        not contain a path separator.

    ``suffix``
        String forming the last part of every segment file name. Must not
        contain a path separator.

    ``seg_size_max``
        Largest a segment file may grow, in bytes, counting its header.
        Must be strictly greater than ``SEGMENT_FILE_HEADER_LEN`` plus
        one data header for ``format``.

    ``format``
        How records are to be laid out. See `Record Formats`_.

    ``handler``
        An implementation of ``WriteCallbacks``, whose methods are
        invoked as records complete and segment files fill. The writer
        takes ownership of it; ``()`` is the implementation for a caller
        with no callbacks of its own. See `Callbacks: WriteCallbacks`_.

    *Returns* the new writer, with its first segment file created, or one
    of ``TimerResolutionZero``, ``ClockError`` (the real-time clock does
    not read later than the UNIX epoch, so it has not been set -- see
    `The real-time clock must be set`_), ``TimestampOverflow``,
    ``PathDelimiterNotAllowed``, ``NameTooLong``, ``SegSizeTooSmall``, ``FixedLenMismatch`` (for ``Format::Fixed(0)``),
    ``InvalidPathname``, or ``IoError``.

    The real-time clock is read once, here, and paired with the monotonic
    clock; every time this writer records afterwards is measured from that
    pairing. See `The clock a writer keeps`_.

``LogWrite::write(&mut self, msg) -> Result<u32, LogError>``
    Writes a byte array to the log as one record. The record may span
    segment files; each time the current one fills, the ``send`` callback
    is invoked with its path and a fresh file is opened. The
    ``record_complete`` callback is invoked once every byte has been
    written.

    ``msg``
        The payload bytes to store.

    *Returns* the total number of bytes written, counting the per-record
    data header as well as the payload, or one of ``FixedLenMismatch``
    (the format is ``Fixed(n)`` and ``msg`` is not ``n`` bytes, an empty
    payload included), ``PayloadTooLarge``, or ``IoError``. A timestamp
    cannot fail here: the clock a record is stamped from was validated
    when the writer was constructed.

``LogWrite::write_str(&mut self, msg) -> Result<u32, LogError>``
    Writes the UTF-8 bytes of a string as one record, by calling
    ``write``.

    ``msg``
        The text to store.

    *Returns* what ``write`` returns, and the same errors.

``LogWrite::flush(&mut self) -> Result<(), LogError>``
    Flushes buffered data for the segment file being written to storage.
    There is nothing to do when no segment file is open.

    *Returns* nothing on success, or ``IoError`` if the underlying flush
    fails.

``LogWrite::clear(&mut self) -> Result<(), LogError>``
    Removes every one of this log's segment files from the directory,
    including the one being written, which is closed first. The records
    in them are discarded, including a record part way through being
    written, and the ``send`` callback is **not** invoked for any of
    them: that callback hands a file to the caller, and these are being
    thrown away.

    The writer stays usable and is left with no segment file open. The
    next ``write`` begins a new session, numbering its records from one
    again. Until then, ``session_id`` and ``current_segment_id`` still
    report the cleared session, which names files that no longer exist.

    *Returns* nothing on success, or ``IoError`` if enumerating the
    directory or removing a file fails. The open segment file is closed
    before either is attempted, so it is closed even when the removal
    that follows fails.

``LogWrite::session_id(&self) -> SegId``
    *Returns* the identifier of this session's first segment file, which
    every segment file of the session carries and which is what a reader
    watches for a change in.

``LogWrite::current_segment_id(&self) -> SegId``
    *Returns* the identifier of the segment file being written.

``LogWrite::timer_resolution(&self) -> u64``
    *Returns* how finely this writer believes its clock advances, in
    nanoseconds: the build-time ``TIMER_RESOLUTION`` to begin with, and
    whatever the rule in `Learning the timer resolution`_ has widened it
    to since. A value above the one supplied says the supplied one was
    too small for this machine, and is the figure the next build should
    be given.

``LogWrite::last_meta(&self) -> Meta``
    *Returns* the metadata stored with the most recently written record.
    For ``Format::VariableTsRc`` this is how a caller learns the
    timestamp and record count that were written, since Tcslog generates
    both rather than taking them from the caller.

``LogWrite::handler(&self) -> &H``
    *Returns* a borrow of the handler the writer was given, for reading
    what the callbacks have recorded while the log is still open.

``LogWrite::handler_mut(&mut self) -> &mut H``
    *Returns* the same borrowed mutably. The writer invokes the handler
    only from ``new``, ``write``, ``flush``, ``clear`` and its own drop,
    so there is no call in progress for this to interfere with.

    Both borrow rather than return the handler, which is why state to be
    read after the writer is gone belongs either behind a reference the
    handler holds or in a handler lent with ``&mut``. See `Handing the
    handler over, or lending it`_.

``LogWrite::SEGMENT_FILE_HEADER_LEN``
    The length of a segment file header in bytes, as a constant. An alias
    for the crate-level constant of the same name, repeated here because
    ``seg_size_max`` is given relative to it.

``drop``
    Dropping a ``LogWrite`` flushes the segment file being written and
    hands it to ``send`` if it holds any records, so that the records
    written last are not stranded in a file the caller was never told
    about. A destructor cannot report a failure, so errors from the flush
    and from ``send`` are discarded; call ``flush`` first if you need to
    know.

Reading: LogRead
----------------

``LogRead::new(dir, prefix, suffix) -> Result<LogRead, LogError>``
    Opens an existing log for reading. No segment file is opened yet: the
    first read finds the start of the first record by the same path a
    read recovering from a fault takes, so a log whose opening files are
    already gone needs no special handling from the caller.

    ``dir``
        Name of the directory holding the segment files.

    ``prefix``
        String forming the first part of the segment file names. Must not
        contain a path separator.

    ``suffix``
        String forming the last part of the segment file names. Must not
        contain a path separator.

    *Returns* the new reader, or one of ``PathDelimiterNotAllowed``,
    ``NameTooLong``, ``InvalidPathname``, ``NoSegmentFiles`` (no file in the directory
    matches, so there is no log there), or ``IoError``.

``LogRead::read(&mut self, buf) -> Result<ReadResult, LogError>``
    Reads the next record's payload into ``buf``.

    ``buf``
        Buffer to receive the payload. If the payload is longer, the
        first ``buf.len()`` bytes are copied and ``ReadOverflow`` is
        returned carrying that same count, so that a filled buffer can be
        told from a complete record. The rest of that payload is
        discarded, so the following read begins at the next record rather
        than inside this one.

    *Returns* a ``ReadResult`` giving how many bytes were placed in
    ``buf`` and the metadata the record carried, or one of ``Eof`` (the
    log is finished), ``SessionEnd`` (once at each session boundary),
    ``ReadTruncated`` (telemetry was lost; see `Theory of Operation`_),
    ``ReadOverflow``, or ``IoError``.

``LogRead::read_str(&mut self, buf) -> Result<ReadResult, LogError>``
    Equivalent to ``read``, named for callers whose payloads are text. It
    takes the same byte buffer rather than a string, because a payload
    recovered in part need not be valid UTF-8.

    ``buf``
        Buffer to receive the payload.

    *Returns* what ``read`` returns, and the same errors.

``LogRead::iter(&mut self) -> LogReadIter``
    *Returns* an iterator over the remaining records, yielding ``Record``
    values that own their payloads. This is a convenience that gives up
    the crate's no-allocation guarantee; ``read`` is what a caller bound
    by that guarantee uses. A payload longer than the iterator's internal
    buffer of 64 KiB is yielded cut to it. A caller with records that
    long should size its own buffer and use ``read``, which reports the
    overflow.

    Session boundaries are skipped, as are records of which no byte
    survived. A record of which some bytes did survive -- cut short by a
    loss, or longer than that buffer -- is yielded with ``truncated``
    set, so that the front of a record is not mistaken here for the
    whole of one.

    Two things this interface cannot report. How much was lost: the count
    of missing files that ``ReadTruncated`` carries has no place on a
    record, so a caller that must account for a loss rather than merely
    notice it uses ``read``. And the difference between a finished log
    and failed storage: iteration ends at either, an ``IoError`` being
    something an iterator has no way to hand back. Under ``read`` that
    error arrives as an error and the reader is still fit to continue
    past it, which is the other reason a caller reading a log that may be
    damaged should prefer ``read``.

``LogRead::current_header(&self) -> Option<&SegmentHeader>``
    *Returns* the header of the segment file now open, or ``None``
    whenever none is: before the first read, and after a read that
    returned ``Eof``, ``SessionEnd``, or ``ReadTruncated``. A
    ``ReadOverflow`` leaves the file open.

``LogRead::segments_opened(&self) -> u64``
    *Returns* how many segment files the reader has opened. A record
    spanning several files only ever reports the one it ended in, so this
    tally, rather than a count of the headers the caller has seen, is
    what describes a log's extent.

``LogRead::collect_opened_headers(&mut self, enable)``
    Asks the reader to retain the header of every segment file it opens,
    for a caller that wants to report on the files a read passed through.

    ``enable``
        Whether to retain headers from now on.

    Retention is off by default and must be: the headers accumulate until
    taken, so a caller that never took them would grow the buffer without
    bound.

``LogRead::take_opened_headers(&mut self) -> Vec<SegmentHeader>``
    *Returns* the headers retained since the last call, oldest first, and
    removes them from the reader. Taking them before examining a read's
    result puts each header ahead of the records it carried, and lets a
    read that ended the log still report the files it opened.

Callbacks: WriteCallbacks
-------------------------

A trait, implemented on whatever the callbacks need to reach. The
writer is generic over the implementation, so it sits inside the
``LogWrite`` with no allocation and no dynamic dispatch, and a call
costs what calling the method costs.

``send`` must be implemented. The other two have defaults -- doing
nothing, and reporting a widened resolution on standard error -- so an
implementation names only what it wants beyond ``send``::

    struct ShipIt {
        radio: Radio,
    }

    impl WriteCallbacks for ShipIt {
        fn send(&mut self, path: &Path) -> std::io::Result<()> {
            self.radio.queue(path)
        }
    }

``()`` implements the trait with a ``send`` that does nothing, which is
how to say that filled segment files are to stay in the directory::

    let mut log = LogWrite::new(dir, "seg-", ".tcslog", size, format, ())?;

``send`` has no default on purpose. A log that never sends fills its
directory, and the bound on storage is the whole reason the log is
segmented, so not sending has to be chosen rather than inherited.

``record_complete(&mut self, file: &mut File) -> std::io::Result<()>``
    Invoked after each record has been written, with the segment file the
    record ended in.

    What it does is the caller's choice of priority. Flushing the file
    trades throughput for a smaller window in which an unplanned reset
    loses the record; doing nothing makes the opposite trade. An error
    returned here reaches the caller of ``write`` as ``IoError``, after
    the record's bytes have already been written.

``send(&mut self, path: &Path) -> std::io::Result<()>``
    Invoked with the full path of a segment file whose data section has
    filled, and also with each pre-existing segment file that
    ``LogWrite::new`` finds.

    *Returns* success, or an error that reaches the caller of ``write``
    as ``IoError``.

``timer_resolution_adjusted(&mut self, resolution_ns: u64)``
    Invoked when the timer resolution has been widened, with the value
    now in force in nanoseconds.

    A widening says the build-time ``TIMER_RESOLUTION`` is below what
    this machine needs -- see `Learning the timer resolution`_ for when
    that is concluded. It is reported once per doubling, and not at all
    for a first collision, which computes no new value, nor once the
    value has saturated and a doubling leaves it unchanged.

    *Returns* nothing, and the writer waits and retries whatever the
    callback does. It is a notification, not a decision.

**Detecting a too-small resolution.** Taking no return value, this
callback leaves the choice of what a widening means with the caller, and
the two reasonable answers point in opposite directions.

A deployed system will usually want to record the value and carry on. The
widening is the writer repairing itself: the log is unharmed, every record
is written, and the only cost is the wait that was spent discovering the
right figure. Stopping a vehicle's telemetry over it would trade a sound
log for no log.

A system under development will usually want the opposite. A too-small
value is a configuration fault, and the easiest place to act on it is
where it was found, so a callback that panics or aborts here stops the
program with the faulty value in hand. That is the reason this is a
callback rather than something the library decides: the same code should
be able to behave both ways.

The default does the conservative half -- it prints a message naming the
new value on standard error and returns, so the log keeps being written
and the figure is not lost. The value passed is the one to put in
``TIMER_RESOLUTION`` for the next build.

.. _Handing over a segment file:

**Handing over a segment file.** ``send`` is how a segment file leaves
Tcslog's care. It may do anything appropriate:

- compress the file and move it elsewhere;
- send it down;
- tell a controller that another file is ready;
- flush it, to narrow the window in which a reset could damage it.

When it returns there must be no file at the path it was given, and none
matching the log's naming pattern. That is the contract, and it is what
makes the storage bound hold: the space is no longer being accounted for
by the library. ``()``'s ``send``, which does nothing, therefore lets
segment files accumulate, and is not suitable for a log that runs for
long -- which is why the method has no default and ``()`` has to be
asked for by name.

**Rename the file rather than leave it.** The cheapest way to satisfy the
contract is to rename the file to something that cannot be a segment file
name of this log -- a name that does not both begin with the prefix and
end with the suffix -- and to work on it under that name. A rename within
a directory is a metadata operation; a copy is not.

It also keeps the file out of what ``LogWrite::new`` has to look at.
Constructing a writer enumerates the log's directory, parses the
identifier out of every name matching the prefix and suffix, and sorts
them. That one scan does two jobs -- it finds the files to hand to
``send``, and it supplies the clock seed described in `The clock a writer
keeps`_ -- and it costs time in proportion to how many such files there
are. A ``send`` that leaves them in the log's namespace makes every later
``LogWrite::new`` pay for all of them, and hands each of them over again.
On a system that opens a log at every restart, that cost grows without
bound.

A file renamed out of the namespace stops seeding the clock as well. That
is the contract working as intended rather than something lost: once
``send`` has taken a file, the library accounts for it no further.

Results and errors
------------------

``ReadResult``
    What one successful read produced. ``n`` is the number of payload
    bytes placed in the caller's buffer, and ``meta`` is the metadata the
    record carried.

``Record``
    One record's payload with its metadata, as produced by
    ``LogRead::iter``: ``meta``; ``payload``, which owns its bytes; and
    ``truncated``, which is true when those bytes are the front of a
    record rather than the whole of one. This is the one public
    structure that allocates.

``Meta``
    The metadata a record carried, which follows the log's format:
    ``Fixed`` and ``VariableSimple`` carry none, and
    ``VariableTsRc(Timestamp, RecordCount)`` carries the time the record
    was written and its position within its session.

``Format``
    Which record layout a log uses: ``Fixed(RecSize)``,
    ``VariableSimple``, or ``VariableTsRc``. ``data_header_len()`` gives
    what one record costs beyond its payload, and ``fixed_len()`` gives
    the ``n`` of ``Fixed``, or zero for the others. ``tag()`` gives the
    single byte stored in the segment header -- 0, 1 and 2 in the order
    above -- which is also the ``format_tag`` the C interface takes, the
    two sides sharing one set of values.

``SegId``
    A segment file's identifier: nanoseconds since the UNIX epoch, taken
    when the file was created, from the clock described in `The clock a
    writer keeps`_. It increases with time but is not dense, so it cannot
    be used to count files or to notice a gap between two of them.
    Displaying one yields a fixed-length string of ``SegId::STR_LEN``
    characters, which is the part of a segment file name between the
    prefix and the suffix. ``parse`` reads one back from that form, and
    ``from_u64`` and ``as_u64`` convert to and from the underlying
    count of nanoseconds.

``SeqId``
    A segment file's position within its session. Unlike ``SegId`` this
    does count, and it is what lets a reader see that a file is missing.
    ``SeqId::ZERO`` is the value opening a session, ``next`` is the step
    to the one after -- saturating, because a counter that wrapped to
    zero would present itself as a session's first segment file -- and
    ``from_u64`` and ``as_u64`` convert.

``SegmentHeader``
    What a segment file's header holds, as reported by
    ``LogRead::current_header`` and ``LogRead::take_opened_headers``:
    ``segment_id``, ``session_id``, ``max_size``, ``remaining``,
    ``format``, ``sequence``, and ``version_minor``, the minor number of
    the stored format version the file was written in, which decides how
    long its ``VariableTsRc`` data headers are.

    It also converts, which is what lets a program read a segment file's
    header without opening the log it belongs to -- what
    ``tcslog-dumphdr`` does for a file that has been renamed or copied
    out of its directory. ``read_from`` and ``write_to`` take a stream,
    ``from_bytes`` and ``to_bytes`` the on-disk encoding, and the two
    reading directions refuse a header that does not match the layout
    with ``InvalidHeader`` or ``VersionMismatch``.

    ``data_section_len(max_size)`` gives the bytes a segment file of that
    maximum leaves for data, and ``data_len()`` the same for this
    header's own ``max_size``, so that a caller need not repeat the
    subtraction or know the header's length to do it.

``RecSize``, ``Timestamp``, ``RecordCount``
    The types of a payload length, a record timestamp, and a record
    count. See `Record Formats`_.

``PREFIX_SUFFIX_MAX_CHARS``
    The most characters a prefix or a suffix may have, 16.

``RECORD_COUNT_MAX``
    The largest record count a data header holds, 2\ :sup:`48` - 1. The
    record after a session's last count begins a new session; see
    `Limitations`_.

``VERSION_MAJOR``, ``VERSION_MINOR``, ``VERSION_PATCH``
    The version of the stored format this build reads and writes, so that
    a caller can report it or refuse a log it was not built for.

``format_timestamp(ts) -> String``
    Renders a ``Timestamp`` as an ISO 8601 UTC date and time with
    nanosecond precision, for example
    ``2026-09-21T16:45:12.123456789Z``.

    ``ts``
        Nanoseconds since the UNIX epoch.

    *Returns* the rendered string.

``record_trailer(payload_len, meta) -> String``
    Renders a record's length and its metadata as the parenthesised
    trailer the support binaries print after a payload, so that a record
    reads the same coming out of a log as it did going in.

    ``payload_len``
        Number of payload bytes the record holds.

    ``meta``
        The metadata the record carried.

    *Returns* the trailer, parentheses included.

``LogError``
    Returned by everything that can fail. Nothing in the library panics,
    and no variant exists that nothing raises.

    ``ClockError``
        The real-time clock did not read later than the UNIX epoch when
        ``LogWrite::new`` was called, which is what an unset clock reads
        on most systems. No log was created. See `The real-time clock
        must be set`_.

    ``Eof``
        No more records are available.

    ``FixedLenMismatch``
        The format is ``Fixed(n)`` and the payload is not ``n`` bytes; an
        empty payload under ``Fixed(n)`` is this error. Also returned for
        a format of ``Fixed(0)``, which no log may use.

    ``InvalidHeader``
        The bytes offered do not form a segment file header.

    ``InvalidPathname``
        The directory, prefix, and suffix do not combine into a usable
        path, or the named directory is not a directory.

    ``IoError``
        An underlying I/O operation failed. Carries the cause.

    ``NameTooLong``
        The prefix or suffix is longer than ``PREFIX_SUFFIX_MAX_CHARS``
        (16) characters.

    ``NoSegmentFiles``
        No file in the directory matches the prefix and suffix, so there
        is no log there to read.

    ``PathDelimiterNotAllowed``
        The prefix or suffix contains a path separator.

    ``PayloadTooLarge``
        The payload exceeds ``RecSize::MAX``, or its length plus its data
        header would exceed the count ``write`` returns.

    ``ReadOverflow(n)``
        The record was longer than the supplied buffer. ``n`` is how many
        bytes reached the front of it; they are real telemetry. The rest
        of the record was skipped, so the next read starts at the
        following one.

    ``ReadTruncated { lost, n }``
        Telemetry was lost. ``lost`` is how many segment files are
        missing, and is zero when no file is missing and the damage was
        inside one that survived. ``n`` is how many payload bytes of the
        cut-short record reached the front of the buffer; those bytes are
        real telemetry and may be used. It is zero when the record was
        cut short before any payload was reached. The next read
        resynchronizes.

    ``SegSizeTooSmall``
        The requested ``seg_size_max`` leaves no room for a record.

    ``SessionEnd``
        Every record of the session just read has been returned, and the
        next segment file belongs to a different session. The read after
        this one returns that session's first record.

    ``TimerResolutionZero``
        The build-time timer resolution is zero, so no wait could
        separate two segment identifiers, and doubling zero cannot change
        that. No log was created. This is what an unset
        ``TIMER_RESOLUTION`` gives, so it is what a program that has
        supplied no value sees. See `The timer resolution`_.

    ``TimestampOverflow``
        The clock has reached 2554-07-21T23:34:33.709551615Z, the last
        time a ``Timestamp`` holds, so no segment ID or record timestamp
        can be made.

    ``VersionMismatch``
        The segment file was written by a version of the stored format
        this build cannot read.

What a caller should do with each outcome
=========================================

Reading a log produces one of six outcomes. What each asks of a caller
follows; that the reader is always fit to continue is the subject of
`Progress is guaranteed`_.

``Ok``
    A whole record. Use ``n`` bytes of the buffer.

``SessionEnd``
    Writing was interrupted here, deliberately or by a fault. Record
    numbering restarts after this point, so anything downstream counting
    records should be told. Read again for the next session's first
    record.

``ReadTruncated``
    Telemetry was lost. ``lost`` files are missing, or the damage was
    inside a file that survived if it is zero. The first ``n`` bytes of
    the buffer are real telemetry from the record that was cut short and
    may be used, marked so they cannot be mistaken for a whole record.
    Read again; the reader recovers.

``ReadOverflow``
    The record did not fit. The first ``n`` bytes of the buffer are the
    front of it; the rest is gone. If this happens, the buffer is too
    small for this log. Read again for the next record.

``Eof``
    The log is finished.

``IoError``
    The storage itself failed. Read again: the reader gives up the file
    it was on and resynchronizes. Persistent errors from every file mean
    the storage, not the log, needs attention.

Taken together, these reduce to one rule: read again until ``Eof``. Every
other outcome is news about the telemetry -- a session boundary, a loss, a
buffer too small, a bad sector -- and none of them is a reason to stop
reading or to do anything to the reader first. A caller can write one loop
that reads until the log is finished and treats everything else as an
annotation on the records it got.

Every outcome, in each language
===============================

Each outcome and failure has one name in each language, and one C
status code, which is also each Python exception's ``status``. Codes 16
to 20 come from the C interface's checks and have no ``LogError``; C
names are ``TCSLOG_STATUS_`` and the name given. Codes 0 to 4 are not
failures: `What a caller should do with each outcome`_ explains them.

.. list-table:: Every outcome and failure, in Rust, C and Python
   :header-rows: 1
   :widths: 5 22 20 20 33

   * - Code
     - C (``TCSLOG_STATUS_``...)
     - Rust ``LogError``
     - Python
     - What to do
   * - 0
     - ``OK``
     - --
     - --
     - Carry on: the call did what was asked.
   * - 1
     - ``EOF``
     - ``Eof``
     - ``Eof``
     - Stop reading: the log is finished.
   * - 2
     - ``SESSION_END``
     - ``SessionEnd``
     - ``SessionEnd``
     - Tell anything counting records that numbering restarts; read again.
   * - 3
     - ``READ_TRUNCATED``
     - ``ReadTruncated``
     - ``ReadTruncated``
     - Telemetry was lost. Use the ``n`` bytes, marked as part of a record;
       read again.
   * - 4
     - ``READ_OVERFLOW``
     - ``ReadOverflow``
     - ``ReadOverflow``
     - Use the ``n`` bytes as the record's front; give later reads a larger
       buffer; read again.
   * - 5
     - ``CLOCK_ERROR``
     - ``ClockError``
     - ``ClockError``
     - Set the real-time clock, then create the writer again.
   * - 6
     - ``FIXED_LEN_MISMATCH``
     - ``FixedLenMismatch``
     - ``FixedLenMismatch``
     - Write exactly ``n`` bytes to a ``Fixed(n)`` log; ``n`` is at least 1.
   * - 7
     - ``INVALID_HEADER``
     - ``InvalidHeader``
     - ``InvalidHeader``
     - The bytes offered are not a segment file header; check where they came
       from.
   * - 8
     - ``INVALID_PATHNAME``
     - ``InvalidPathname``
     - ``InvalidPathname``
     - Check that the directory exists and is a directory, and the prefix and
       suffix.
   * - 9
     - ``IO_ERROR``
     - ``IoError``
     - ``IoError``
     - Reading: read again, and the reader moves on. Writing: check the
       storage.
   * - 10
     - ``NO_SEGMENT_FILES``
     - ``NoSegmentFiles``
     - ``NoSegmentFiles``
     - Check the directory, prefix and suffix name the log you meant.
   * - 11
     - ``PATH_DELIMITER_NOT_ALLOWED``
     - ``PathDelimiterNotAllowed``
     - ``PathDelimiterNotAllowed``
     - Take the ``/`` out of the prefix or suffix.
   * - 12
     - ``PAYLOAD_TOO_LARGE``
     - ``PayloadTooLarge``
     - ``PayloadTooLarge``
     - Split the payload into smaller records.
   * - 13
     - ``SEG_SIZE_TOO_SMALL``
     - ``SegSizeTooSmall``
     - ``SegSizeTooSmall``
     - Raise ``seg_size_max``; see `Limitations`_.
   * - 14
     - ``TIMER_RESOLUTION_ZERO``
     - ``TimerResolutionZero``
     - ``TimerResolutionZero``
     - Give ``TIMER_RESOLUTION`` a value when building; see `The timer
       resolution`_.
   * - 15
     - ``VERSION_MISMATCH``
     - ``VersionMismatch``
     - ``VersionMismatch``
     - Read the file with a tcslog new enough for its format.
   * - 16
     - ``NULL_ARGUMENT``
     - --
     - ``NullArgument``
     - Pass a valid pointer where one is required.
   * - 17
     - ``NOT_UTF8``
     - --
     - ``NotUtf8``
     - Pass names and text as UTF-8.
   * - 18
     - ``PANIC``
     - --
     - ``Panic``
     - A bug in tcslog: report it, with what led to it.
   * - 19
     - ``INVALID_FORMAT``
     - --
     - ``InvalidFormat``
     - Give a ``format_tag`` of 0, 1 or 2.
   * - 20
     - ``BUFFER_TOO_SMALL``
     - --
     - ``BufferTooSmall``
     - Give a larger text buffer.
   * - 21
     - ``NAME_TOO_LONG``
     - ``NameTooLong``
     - ``NameTooLong``
     - Shorten the prefix or suffix to 16 characters or fewer.
   * - 22
     - ``TIMESTAMP_OVERFLOW``
     - ``TimestampOverflow``
     - ``TimestampOverflow``
     - The clock reads past 2554; check it.

Limitations
===========

Format version
    This release writes segment files in version 1.1.0 of the stored
    format (``VERSION_MAJOR``, ``VERSION_MINOR`` and ``VERSION_PATCH``),
    and reads files whose version is 1.0.\ *x* or 1.1.\ *x*: the same
    major version, and a minor version no greater than its own. Version
    1.1 widened a ``VariableTsRc`` record count from 32 bits to 48 (see
    Record count, below); a version 1.0 file, as tcslog 0.5 wrote, is read
    with its 32-bit counts. Any other file, among them those of version
    0.1.0 that tcslog 0.4.3 and earlier wrote, is refused with
    ``VersionMismatch``.

Record size
    A ``Fixed(n)`` record's payload is exactly ``n`` bytes, and ``n`` is
    from 1 to 4294967295. A payload and its data header together fit in
    32 bits, so a ``VariableSimple`` payload is 0 to 4294967291 bytes and
    a ``VariableTsRc`` one 0 to 4294967277. A longer payload is refused
    with ``PayloadTooLarge``, and a ``Fixed`` payload of any other length
    with ``FixedLenMismatch``. A record may be larger than a segment
    file: it continues into the next one.

    The bytes each record's data header takes, ahead of its payload,
    depend on the format and on the version of the stored format:

    .. table:: A record's data header, in bytes

       =======  =====  ==================  ================
       Version  Fixed  ``VariableSimple``  ``VariableTsRc``
       =======  =====  ==================  ================
       1.0      0      4                   16
       1.1      0      4                   18
       =======  =====  ==================  ================

Segment file size
    ``seg_size_max`` is 32 bits, so a segment file is at most 4294967295
    bytes, its 53-byte header included. It must be more than the header
    and one data header: at least 54 bytes for ``Fixed``, 58 for
    ``VariableSimple`` and 72 for ``VariableTsRc``. See `Choosing a
    segment file size`_.

    The header's length is fixed by the on-disk format's version, of
    which only the major and minor numbers matter here:

    .. table:: A segment file header's length

       =======  ============
       Version  Header bytes
       =======  ============
       1.0      53
       =======  ============

Dates
    Timestamps and segment file identifiers are 64-bit unsigned counts of
    nanoseconds since the UNIX epoch, 1970-01-01T00:00:00Z. The latest
    they can hold is 2554-07-21T23:34:33.709551615Z. A writer refuses a
    real-time clock that reads the epoch itself with ``ClockError``, and
    from the moment the clock reaches that latest time, creating a writer,
    writing a ``VariableTsRc`` record and starting a segment file all fail
    with ``TimestampOverflow``.

Record count
    A ``VariableTsRc`` record's count starts at 1 in each session and is
    stored in 48 bits, so a session counts at most ``RECORD_COUNT_MAX``,
    281474976710655 (2\ :sup:`48` - 1), records: at 100,000 records a
    second, about 89 years of them. A version 1.0 file stores it in 32
    bits, at most 4294967295, under 12 hours at that rate. The record
    after the last count begins a new
    session, which counts it 1, and a reader reports the session boundary
    before it, as after any other. A wrapped count would number two
    records of one session alike; `the design
    <https://vomlehn.github.io/tcslog/docs/design.html#data-header-format>`__
    gives the reasons. The sequence number of a session's segment files is 64
    bits, and stops at its largest value rather than wrapping.

Reading
    The record iterator reads a record's payload into a 64 KiB buffer by
    default, its data header being read separately, and returns a longer
    record cut short and marked as truncated; ``read`` with a caller's
    buffer reports ``ReadOverflow`` instead. ``tcslog-dump``, in
    tcslog-tools, reads into 64 KiB as well, and its ``--rec-size``
    option takes an unsigned integer, at least 1, that is the largest
    payload in bytes it reads without truncation. A reader lists the
    log's files once, when it is opened, so it doesn't see files written
    after that.

One writer per log
    Nothing locks a log. A new ``LogWrite`` first hands every segment
    file already in the log to ``send``, so a second writer on the same
    directory, prefix and suffix would send away the files of the first.

File names
    A segment file's name is the prefix, a 19-character identifier and
    the suffix, and the prefix and the suffix are at most 16 characters
    (``PREFIX_SUFFIX_MAX_CHARS``) each, so a name is at most 51
    characters. A longer prefix or suffix is refused with
    ``NameTooLong``, and one holding ``/`` or ``\`` with
    ``PathDelimiterNotAllowed``.
    The file system must be able to create a file only if it doesn't
    already exist, as Tcslog names new files that way.

Theory of Operation
===================

What a segment file carries
---------------------------

Everything in this section rests on three things each segment file
records about itself, beyond the telemetry:

Which session it belongs to
    Every segment file of one session names that session, so a reader
    sees one session end and the next begin by watching this change.

Where it sits in its session
    A count starting at zero for a session's first file and rising by one
    for each file after it. Because it is a dense count, a jump in it is
    proof that files between the two are gone. The identifier in a file's
    name cannot do this job: it is the time the file was created, so it
    rises but skips unpredictably, and no gap in it means anything.

How much of the first record it holds is owed to an earlier file
    A record can be larger than a segment file, so a file may open part
    way through one. This count says how many bytes of that record are
    still to come, starting at the beginning of this file. It is zero
    when the file opens with a fresh record. This is what lets a reader
    both continue a record across files and, when recovering, skip past
    the unusable front of one.

The writer
----------

``LogWrite::new`` hands over whatever segment files it finds, so the
library stops accounting for their storage, and then starts a session by
creating that session's first segment file. Each new file is named for
the time it was created, as read from the clock described in `The clock a
writer keeps`_. If a file of that name already exists -- which means two
were created within one tick of that clock -- the writer sleeps for twice
the clock's resolution and tries again; since the clock never goes
backwards, the next reading is larger than every previous one, so the
retry terminates quickly. What it does when the resolution it was given
is too short for that is `Learning the timer resolution`_.

``write`` appends the record's bookkeeping and then its payload. The
record goes in wherever the current file has room for even one byte of
it, and the file rolls only when it is exactly full. That is what makes
every segment file but a session's last exactly ``seg_size_max`` bytes:
nothing is padded, because nothing needs to be.

There is one exception, and it matters. If the current file is already
exactly full when a record is about to begin, the writer rolls *before*
starting the record rather than after. Rolling afterwards would make the
new file claim that its first bytes were owed to an earlier file, and a
reader would then skip, as the unreadable tail of something else, a
record that in fact began right there.

Rolling means: flush and close the file, hand it to ``send``, and create
the next one, recording in it how much of the record in progress is still
owed. A record spanning several files therefore rolls several times, and
``send`` sees each file as it completes.

Dropping a ``LogWrite`` flushes the file being written and hands it to
``send`` if it holds any records, so the last records written are not
stranded in a file nobody was told about.

The clock a writer keeps
------------------------

A segment file's identifier is the time it was created, in nanoseconds
since the UNIX epoch, and a reader relies on those identifiers sorting
into the order the files were written: it collects the files by name,
sorts them, and replays them in that order.

The system's real-time clock cannot be trusted to give identifiers that
sort that way. It is not a rising clock. NTP can step it, an operator
can set it, and a time fix from a ground station can correct it, each of
which can move it backwards. A file created after such a step takes an
identifier below one created before it, and then the reader's two
sources of order disagree: it replays the files in identifier order but
checks them by the dense sequence number in each header. Seeing sequence
2 where it expected 0, it concludes that files are missing. The log is
whole, every record is on disk, and the reader reports segment files
lost and hands the records back out of order. A fault would be announced
the same way, so there would be no telling the two apart.

The monotonic clock has the opposite problem. It never goes backwards,
but it has no epoch: its zero point is an arbitrary moment, different
after every boot, and the standard library offers no way to read a value
out of it. It can say how much time has passed and nothing else, so it
cannot name a file and cannot be a timestamp.

A writer therefore keeps a clock made of both. When it is constructed it
reads the real-time clock once and takes a monotonic reading alongside
it, and keeps the difference between them -- the distance from the UNIX
epoch to that monotonic reading. Every time it needs afterwards, for a
segment identifier or a record timestamp, is that difference plus
however far the monotonic clock has advanced since. The result is
nanoseconds since the UNIX epoch, exactly as before, but its ordering
comes from a clock that cannot step.

Two consequences follow, and both are deliberate.

The real-time clock is read once per writer, so it has to be right by
then. That is the requirement in `The real-time clock must be set`_. A
clock set after a writer was constructed, or corrected afterwards, does
not affect the times that writer records: it goes on measuring from the
epoch it captured. This is what makes a step harmless, and it is equally
what makes a late correction ineffective. Opening a new ``LogWrite``
takes a fresh reading; ``clear()`` deliberately does not, since a session
begun after a backward step would otherwise take identifiers below those
of files already in the directory.

Each writer anchors on its own reading, so a backward step between two of
them would leave the later writer behind the identifiers the earlier one
minted. What the later writer has to go on is those identifiers
themselves: they are the only surviving record of the earlier clock. It
therefore takes the highest identifier in the directory -- from the same
scan that hands the pre-existing files to ``send`` -- and, if its own
clock does not already read past that, moves its epoch forward until it
does.

The epoch moves once rather than each identifier being clamped. A clamped
clock would mint the same value over and over until real time caught up,
and since a file of that name exists already, the writer would retry for
as long as that took. Moving the epoch instead leaves a clock that
advances normally from its new starting point.

This covers the files still in the log's directory, which is all a reader
of that directory can see. It does not cover files ``send`` has already
taken: the new writer has no record of their identifiers, so if the
real-time clock was stepped backwards after they were shipped, what
received them can still be given later files with earlier identifiers.
Only the real-time clock being correct from the start prevents that,
which is the requirement above.

On Linux the monotonic clock is ``CLOCK_MONOTONIC``, which NTP slews but
never steps. A writer's clock therefore follows real time's *rate*,
staying as close to it as a slewed clock is, while being immune to its
jumps -- so the times recorded do not drift away from real time over a
long run. ``CLOCK_MONOTONIC`` does not advance while the system is
suspended, so a writer that outlives a suspend records times short by
however long it lasted; the standard library exposes no clock that counts
suspended time.

Learning the timer resolution
-----------------------------

The retry above rests on the supplied ``TIMER_RESOLUTION`` really being as
coarse as the clock. That figure is awkward to establish: it is a property
of the machine, the standard library does not report it, and the sleep it
is used for is bounded only loosely -- a ``thread::sleep`` of a stated
length may return later than asked, and on Linux how much later is set by
the scheduler's timer slack rather than by any clock granularity. A value
that has to be right would be a poor thing to ask a caller for.

So the value is treated as a first guess, and a writer corrects it. One
collision is ordinary: it is the event the resolution exists to resolve,
and the wait that follows is expected to clear it. A second collision
while naming the same file is different -- the wait did not clear it, so
the value is too short for this machine. The writer doubles the
resolution, waits again, and doubles it again for every further
collision, until an attempt finds a free name.

What it arrived at is kept and used from then on, so a log pays the cost
of learning it once rather than at every roll. It only ever grows: a
resolution large enough to break the tie once is large enough next time,
and letting it decay would re-learn the same thing at the cost of another
collision.

``timer_resolution()`` reports the figure in force. A value above the one
supplied says the supplied one was too small, and is the figure to give
the next build -- which is the practical way to arrive at a number for a
machine whose resolution is unknown: start at 1, run, and read it back.

Each widening is also announced through the
``timer_resolution_adjusted`` callback, so a caller need not poll for it.
What to do about it is the caller's choice, and `Callbacks:
WriteCallbacks`_ sets out the two usual answers.

Doubling cannot rescue a resolution of zero, which stays zero however
often it is doubled. That is why ``LogWrite::new`` refuses that value
outright, with ``TimerResolutionZero``, rather than leaving the retry to
discover that it cannot widen its way out -- and why an unset
``TIMER_RESOLUTION``, which leaves zero behind, is refused there rather
than corrected here.

The cost of filling every file
------------------------------

Letting a record begin wherever there is room means a record's
bookkeeping can straddle a boundary, with its payload length split across
two files. This is a deliberate trade, and it has a price worth stating
plainly.

If the earlier of those two files is lost, that record cannot be
recovered even though its payload bytes may be perfectly intact: the
surviving tail of a split length cannot be told from the tail of a longer
one, so there is no way to know where the payload begins. Losing one
segment file therefore costs the records it held and, if a record's
bookkeeping straddled its boundary, that one record as well.

What is bought is that a segment file's length means something. Every one
but a session's last is exactly ``seg_size_max``, so the storage a log
occupies follows from the file count alone, and a short file is
unambiguous evidence of damage rather than something the writer does in
the ordinary course of events.

When a write fails
------------------

If writing to a segment file fails, the file is given up rather than
retried: its contents can no longer be trusted. It is closed and handed
to ``send``, a fresh file is opened so the next write has somewhere to
go, and the original error is reported to the caller. The record being
written is abandoned, so the new file begins with a fresh record. A
failure to create that replacement is itself reported, and the next
``write`` tries again.

The upshot for a caller is that a failed ``write`` is not the end of the
log. The error says that record did not make it; the next call carries
on.

The reader
----------

``LogRead::new`` lists the directory, keeps the files whose names match
the prefix and suffix, and sorts them by the identifiers in those names.
Since an identifier is the time the file was created, that sorts them
oldest to newest. Nothing is opened yet.

The reader keeps one piece of state that drives everything below: a flag
saying "find a record boundary before reading anything." It is set when
the reader is built, so the very first read takes the same path as a read
recovering from damage. There is one way into the telemetry rather than
two, and the case of a log whose opening files are already gone is
handled on the ordinary path instead of needing its own.

Each read then:

1. reports the end of the log if nothing is left to read;
2. if the flag is set, finds the start of the next whole record, and
   clears the flag;
3. reads the record's bookkeeping, if the format has any;
4. reads that many payload bytes into the caller's buffer, crossing into
   further segment files as needed;
5. if the record was longer than the buffer, skips the rest of it, so
   that the next read starts at the following record.

Before a segment file may be used
---------------------------------

A file must satisfy all of the following, or it is passed over:

- it opens, and its length can be obtained;
- it is at least long enough to hold a header;
- it identifies itself as a Tcslog segment file;
- its stored format version is one this build can read;
- its record format is one of the defined ones;
- the identifier stored in it matches the one in its name, which catches
  a file that has been renamed or copied;
- it is no larger than the maximum size it declares for itself.

A file failing any of these is skipped silently. No error reaches the
caller for the file itself and no distinction is drawn between the
reasons, because to a reader a file it cannot use is a file it does not
have. The loss surfaces the same way a deleted file's does, through the
gap in the count that the surviving neighbours show. A corrupt segment
file and a missing one are therefore reported alike, which is the
behaviour a caller can actually rely on.

Crossing from one segment file into the next
--------------------------------------------

A record may span files, so mid-record the reader crosses into the next
one. Before consuming a single byte of it, three things must hold.

**The new file must owe exactly what is outstanding.** If the reader has
already taken some of this record from earlier files, the new file must
say that precisely the rest is still owed. If it has taken none -- the
previous file ended exactly at a record boundary -- the new file must say
it owes nothing, marking a fresh record. Any other value means this is
not the continuation of the record in hand: either the tail was in a file
that is gone, or what is stored has been corrupted.

**The count must step by one.** The new file's position within its
session must be exactly one more than the previous file's. This check is
needed *in addition* to the first, and the reason is worth spelling out.
The first check is blind to a file lost exactly on a record boundary: in
that case both surrounding files say they owe nothing, which is just what
the reader expects, so the crossing is accepted and whole files' worth of
records vanish with no error raised. The count catches it, and says how
many files went.

**The file being left must have been full.** Every file but a session's
last is exactly the maximum size, so one that ran out early and is
followed by another of its session was cut short, by a failed write or a
damaged sector. Neither check above sees that. The count steps by one,
since no file is missing, and the next file can owe exactly what the
record in hand still needs by coincidence, when what it owes is in fact
the tail of a later record. Accepting the crossing would splice that
tail onto this record's front and hand back something that was never
written -- which is how this check came to be added: fuzzing found it.
The loss is reported with no files missing, since none are; only bytes
are.

One crossing cannot be checked the first way, and it is the one the
writer does produce: a crossing part way through a record's bookkeeping,
before the reader knows how long the record is. It must not be waved
through -- the bytes after the boundary would be spliced onto the partial
bookkeeping and whatever they decoded to returned as a record, in
practice something dated decades away carrying bytes that were never one
record. So the check is deferred rather than skipped. Every byte taken so
far is bookkeeping, so the rest of it is known, and the new file must owe
at least that much; whatever it owes beyond that is the payload, which
fixes the payload length exactly. The reader then compares that against
the length the completed bookkeeping decodes to, and rejects the crossing
if they disagree, or if a second crossing inside the same bookkeeping
implies a different length.

This last check is weaker than the others, and is not written as though
it were not. Every other crossing is checked against a total learned
before the damage, which is evidence from the intact side. This one
compares a value derived from the damaged side against bookkeeping
decoded from the damaged side, so bookkeeping that happens to decode to
exactly the implied length is accepted. That is a numeric coincidence
rather than anything an intact log can produce, but it is not the
structural impossibility the other checks rest on.

When a crossing is refused, the reader gives the file back to its pending
list so that it will be re-examined as the start of a fresh record, sets
the resynchronize flag, and reports ``ReadTruncated`` with the number of
files missing and the number of payload bytes that did reach the caller.

Losses ahead of a session
-------------------------

Both checks above happen at a crossing, so neither can see files lost
*before* the first surviving file of a session: nothing crosses into it,
and what it says it is owed describes a record whose opening files are
gone. The reader therefore also checks that the first file it opens for a
session sits at position zero. A non-zero position is the count of files
lost ahead of it, and is reported before any record of that session is
handed back. The file itself is sound, so it is kept and the records that
did survive are still returned by later reads.

Without this check, a reader handed a session whose opening files were
lost would begin part way through it and report nothing at all.

Resynchronizing
---------------

With the flag set, the next read finds the start of the next whole
record. It opens segment files in turn until one offers a record
boundary:

- If what a file says it is owed covers its whole data section, every
  byte of it belongs to a record that began in a file which is not
  available. No fresh record can be found there, so the file is given up
  and the search moves on.

- Otherwise, the reader skips past the bytes the file says are owed --
  the unrecoverable tail of an earlier record -- and the byte after them
  begins a fresh record. A file that is owed nothing is not a special
  case: skipping nothing leaves the position exactly at the fresh
  record's first byte.

Both of those give up the record that continued into the file. What the
file says it is owed tells the reader how many of that record's bytes are
still to come, but not where the record started, and without its
bookkeeping a whole payload cannot be told from the tail of one.

Recovering a record whose bookkeeping was lost
----------------------------------------------

There is one case where arithmetic settles it, and the reader tries it
before giving up. Suppose exactly one segment file is missing, the file
after it continues a record, and that record's length was known before
the gap, because its bookkeeping was read. Then:

- the missing file held a full data section, since a record only carries
  over into the next file when the current one is exactly full;
- the interrupted record owed a known number of bytes; subtract those
  from the data section size, and what is left is the room the gap had
  for records of its own;
- if that room is exactly the size of one record's bookkeeping, the gap
  held the bookkeeping of the record continuing into this file and
  nothing else of it -- no payload byte of it, and no complete record
  ahead of it, because even an empty record costs bookkeeping of its own.

In that case the record's payload begins at the first byte of this file's
data section, and its length is what the file says it is owed. The record
is returned normally, and the reader is then already at the next record
boundary.

Any other value for that room leaves a choice between payload bytes lost
from the front of the continuing record and whole records lost ahead of
it, and nothing stored settles that, so the record is given up as
described above. Room smaller than one record's bookkeeping is one of
those values: the gap held the front of some bookkeeping whose tail
begins this file, and neither piece can be read without the other.

This recovery applies only to ``VariableSimple``, whose bookkeeping holds
nothing but the payload length that the "owed" count supplies.
``VariableTsRc`` also carries a timestamp and a record count, which
cannot be reconstructed, and ``Fixed`` has no per-record bookkeeping for
a gap to swallow.

Progress is guaranteed
----------------------

Wherever the reader arms the resynchronize flag, the next read makes
progress. Finding the next record start either opens a file successfully,
clearing the flag and yielding the next record, or runs out of files and
reports the end of the log. No error can leave the reader positioned
inside a file such that the next read produces nonsense, and no error
leaves it unable to continue. A caller may therefore treat
``ReadTruncated`` as news about the telemetry rather than as a failure of
the reader, and simply read again.

Troubleshooting
===============

Each entry starts with what you see, and says what it means and what to
do. `What a caller should do with each outcome`_ covers the errors a
program meets while it runs, and `Results and errors`_ lists them all.

Installing it
-------------

``Unable to locate package tcslog_0.7.0-1_amd64.deb``
    ``apt`` was given the file's name without a path. Give the path:
    ``sudo apt install ./tcslog_0.7.0-1_amd64.deb``.

``Package tcslogc was not found in the pkg-config search path.``
    The shell was started before the package was installed, so
    ``/opt/tcs/lib/pkgconfig`` isn't on its ``PKG_CONFIG_PATH``: log out
    and in again, or run ``. /etc/profile.d/tcslog.sh``. For a copy
    installed without the package's hooks, set
    ``PKG_CONFIG_PATH=/opt/tcs/lib/pkgconfig``.

``ERROR: No matching distribution found for tcslog``, from pip
    PyPI publication is pending. Take the Python package from the .deb
    or RPM, or install it from a checkout, as `For Python`_ says.

``ModuleNotFoundError: No module named 'tcslog'``
    The Python running isn't the system's, whose path the package's
    ``tcslog.pth`` extends: most often it is a virtual environment's.
    In the environment, run ``pip install ./tcslog-py`` from a checkout,
    or set ``PYTHONPATH=/opt/tcs/lib/python3/site-packages``.

Building a program
------------------

``fatal error: tcslogc.h: No such file or directory``
    The compiler wasn't given the header's directory. Build with
    ``$(pkg-config --cflags --libs tcslogc)``, as `For C and C++`_
    shows.

``error while loading shared libraries: libtcslogc.so.1: cannot open shared object file``
    The loader can't find the library. The package's
    ``/etc/ld.so.conf.d/tcslog.conf`` tells it where; for a copy
    installed without it, set ``LD_LIBRARY_PATH=/opt/tcs/lib``.

Running a program
-----------------

``Error: TimerResolutionZero``, from a Rust program
    The tcslog crate was built without a timer resolution, so it won't
    open a log for writing. Set ``TIMER_RESOLUTION``, in
    ``.cargo/config.toml`` or the environment, and build again; see `The
    timer resolution`_. The packages' library was built with one, so C,
    C++ and Python programs don't meet this.

``ClockError``
    The system's clock reads the UNIX epoch or earlier: it hasn't been
    set. Set it before opening a log; see `The real-time clock must be
    set`_.

``InvalidPathname``: ``directory, prefix, or suffix cannot name a log``
    The directory doesn't exist, or isn't a directory. A writer doesn't
    make it: make it first, as ``write-log.py`` does with
    ``os.makedirs``.

``NoSegmentFiles``: ``no segment files``, opening a reader
    No file in the directory is named with that prefix and suffix. Python
    says which it looked for: ``no segment files in DIR named
    PREFIX*SUFFIX``. Check them against the files' names: in ``tlm-18ef-f418-51e5-5d06.seg``,
    the prefix is ``tlm-`` and the suffix ``.seg``, each with its
    punctuation.

``SegSizeTooSmall``: ``segment size leaves no room for a record``
    The segment file size given to the writer leaves no room for one
    record's data header after its own header. Give the header's length
    plus the room for records, as
    ``segment_file_header_len() + 64`` does; `Choosing a segment file
    size`_ says how to choose.

Building from the Source
========================

Build tcslog yourself to work on it, or where no package serves. A Rust
program needs none of this: it takes the crate from crates.io, as `With
cargo, for Rust`_ says.

Requirements
------------

A Rust toolchain of version 1.75 or later. Tcslog depends on nothing
outside the standard library except a small error-handling helper, so
using the crate needs nothing else installed. Building this repository
-- the C library, the documents, the tests and the packages -- needs
more, which ``make install-tools`` installs: it is
``bin/install-tools``, which uses apt-get or dnf, and which a container
can run as root too. ``DRY_RUN=1`` shows the commands and runs none, and
``PACKAGING=0`` leaves out the packaging tools. It says what it cannot
install: a Rust older than 1.75, a Python older than 3.11 (the Python
package itself runs on 3.8; building and checking need 3.11, for
tcs-helpers' ``tomllib``), and the checkouts below. tcslog needs nothing
of TCSpecial's, and is used with it or on its own.

Building and testing
--------------------

1. Clone the two checkouts the tests and the packaging use beside this
   one, then install the tools, which ``make install-tools`` takes how to
   install from tcs-helpers::

      git clone https://github.com/vomlehn/tcs-helpers.git ../tcs-helpers
      git clone https://github.com/vomlehn/tcslog-tools.git ../tcslog-tools
      make install-tools

2. Say the machine's timer resolution, which the writer is built with
   and nothing guesses (see `The timer resolution`_): copy the example,
   whose 1 ns is a fine place to start, or give ``TIMER_RESOLUTION=<ns>``
   on each make or cargo line. A library built without one -- and so a
   package built without one -- builds, but refuses to open a log for
   writing, and ``make test`` fails::

      cp .cargo/config.toml.example .cargo/config.toml

3. Build, test and check::

      make build        # the crates, the C library, tcslog-gen, and docs/'s HTML
      make test         # every test: Rust, the C/C++ and Python bindings, test/
      make check        # clippy, rustfmt, ruff, mypy, the README, the names

``make build`` compiles the library, ``tcslogc`` (``libtcslogc.so`` and
``.a``), and ``tcslog-gen``, and builds the user documentation under
``docs/``. The two checkouts beside this one are what ``make test`` and
``make check`` use: tcs-helpers' make rules and name check, and
tcslog-tools' readers, which the error-recovery suite under ``test/``
drives; installing and packaging use tcs-helpers too. ``bin/tcslog-tool``
finds the tcslog-tools checkout, expecting ``../tcslog-tools``;
``TCSLOG_TOOLS`` points it elsewhere. The rest of the targets, each
described below or by ``make help``::

    make header        # regenerate tcslogc.h with cbindgen
    make readme        # regenerate tcslog/README.md with cargo-rdme
    make docs          # the HTML under docs/ alone
    make capi-test     # the C/C++ binding's test
    make capi-memcheck # it again under the sanitizers
    make python-test   # the Python package's tests
    make fuzz          # the fuzz targets, on a nightly toolchain with cargo-fuzz
    make cross-check   # type-check for Windows, after
                       # `rustup target add x86_64-pc-windows-gnu`
    make format        # format the Rust and Python
    make release       # test, then build optimised into target/release
    make hooks         # have git run tcs-helpers' pre-commit hook
    make clean         # remove what was built

Beyond the tests
----------------

``make test`` answers whether a scenario still produces what it produced
before, which is not the same as whether what it produces is right.
``bin/verify-helper`` is for the second question: name any of the
scenarios under ``test/`` and it shows each one's segment files as the
reader will find them, then the records the reader made of them, pausing
after each until ENTER::

    ./bin/verify-helper combined_12-10 corrupt_12-10

``make fuzz`` goes past the scenarios anyone thought of: two cargo-fuzz
targets under ``fuzz/`` damage real logs and build logs from arbitrary
bytes, and require that the reader never panics, always reaches the end,
and -- when the damage only removes bytes -- never returns a record that
was not written. It needs a nightly toolchain and ``cargo install
cargo-fuzz``; ``FUZZ_TIME`` sets the seconds per target, 60 by default,
and CI runs it on every push.

The C/C++ binding
-----------------

``tcslogc/include/tcslogc.h`` is generated from ``tcslogc/src/lib.rs``
by ``cbindgen`` and is not written by hand: ``make header`` regenerates
it and ``make check`` fails if it is out of date, the same arrangement
``tcslog/README.md`` has with the library's doc comment. That needs a
tool ``cargo`` does not ship: ``cargo install cbindgen``.

``./bin/run-capi-example``, or ``./bin/run-capi-example --cxx`` for C++,
builds ``tcslogc/examples/downlink.c`` against the header, runs it
against a temporary directory, and shows what is left. The example
writes telemetry twice: once with a ``send`` callback that renames each
filled segment file out of the log's namespace, which is what a vehicle
does with telemetry it has downlinked, and once with no callback at all,
which is what a log looks like before a ground station comes into view.
It then reads back what remains.

``make capi-test`` compiles ``tcslogc/examples/smoke.c`` against the
header, once as C and once as C++, links the staticlib, and drives ten
scenarios through the ABI -- a round trip, the fixed format, a refused
format tag, a record too large for the buffer, a segment file deleted
from the middle of the log, a ``send`` callback that refuses, a cleared
log, the resolution callback, two writers with two contexts, and null
arguments. ``make test`` runs it, because it is the only test that would
catch a header describing the wrong argument order -- the Rust unit
tests in ``tcslogc`` call the same functions as Rust.
``tcslogc/examples/wrapper.cpp`` tests the C++ classes the same way.

``make capi-memcheck`` runs the same program, as C and as C++, under the
address and undefined-behaviour sanitizers, which is what checks the
handles for leaks and double frees: they are boxed in Rust and released
from C, and nothing else here would notice a close that leaked one. It
is not part of ``make test``, needing a compiler that has the
sanitizers.

The Python package
------------------

``./bin/run-python-example`` runs ``tcslog-py/examples/downlink.py``,
the Python counterpart of ``downlink.c``. ``make python-test`` runs the
package's tests, which drive it through the scenarios ``smoke.c`` drives
the C/C++ binding through; ``make test`` includes them.

The package is fully typed and ships ``py.typed``, so a type checker
reads its annotations. ``make check`` holds it to ``ruff check``, ``ruff
format``, and ``mypy --strict``, as it holds the crates to clippy and
rustfmt. ``make install-tools`` installs both; where it cannot, or to
use other versions, put them in a virtual environment and point ``make``
at them::

    python3 -m venv ~/.venvs/tcslog-lint
    ~/.venvs/tcslog-lint/bin/pip install ruff mypy
    make check RUFF=~/.venvs/tcslog-lint/bin/ruff MYPY=~/.venvs/tcslog-lint/bin/mypy

The documentation
-----------------

``tcslog/README.md`` is not written by hand. It is generated from the
library's own documentation in ``tcslog/src/lib.rs``, so the two cannot
drift: ``make readme`` regenerates it and ``make check`` fails if it is
out of date. Edit the doc comment, not the README. The whole of it is
generated, so what the README says is also what docs.rs shows. That
needs a tool ``cargo`` does not ship: ``cargo install cargo-rdme``.

There are two documents under ``docs/``, and they are easy to confuse.
This manual, ``docs/manual.rst``, is the user guide: what the library
does, how to call it, and how it behaves. ``docs/design.rst`` is the
specification. The sources were originally generated from it as a
Claude Code prompt, which is where its old name,
``docs/tcslog-prompt.rst``, came from, but it no longer generates
anything; it is read rather than run. Both documents are maintained by
hand, and a change in behaviour belongs in both.
``docs/tcslog-prompt.rst`` is a deprecated stub that records the rename
and nothing else. ``make -C docs`` renders them to HTML.

Installing what you built
-------------------------

Installing and packaging use tcs-helpers
(https://github.com/vomlehn/tcs-helpers), the packaging scripts and make
rules the TCS projects share, from a checkout of it beside this one: clone
it there first, with ``git clone https://github.com/vomlehn/tcs-helpers.git
../tcs-helpers``. It is used where it is, never installed, and
``TCS_HELPERS=<path>`` names a checkout elsewhere. ``make tcs-helpers``
checks that it is there and new enough, which installing and packaging do
first.

``make install`` builds both packages, described below, as you, and
then installs the one this system takes with its own installer: the
.deb with ``apt-get`` on Debian and Ubuntu, the RPM with ``dnf``, or
``yum`` where there is no dnf, on Fedora and Red Hat's, and with
``zypper`` on SUSE's, each of which installs what the package depends
on too. Only the installer runs as root, under ``sudo``, which asks for
your password then; ``SUDO=<command>`` names another, and nothing is
used when make runs as root. ``make uninstall`` removes the package with
the same installer::

    make install                # build the packages, install this system's
    make install DRY_RUN=1      # show what install would do; change nothing
    make uninstall              # remove the package
    make uninstall DRY_RUN=1    # show what uninstall would do

``DRY_RUN=1`` runs the installer's own mode for showing what it would
do -- ``apt-get -s``, ``dnf --assumeno``, ``zypper --dry-run`` -- without
sudo, so that nothing is installed or removed. Which system this is
comes from the ``ID`` and ``ID_LIKE`` of ``/etc/os-release``, not from
which tools are present, since a Debian system may have ``rpm`` too. On
a system it does not know, ``make install`` stops and says so; there,
or to install the other kind, ``PACKAGE_FORMAT=deb`` or
``PACKAGE_FORMAT=rpm`` chooses the kind and ``INSTALLER=<command>`` the
installer, one of ``apt-get``, ``apt``, ``dpkg``, ``dnf``, ``yum``,
``zypper`` and ``rpm``. If the kind the system takes was not built,
because ``dpkg-deb`` or ``rpmbuild`` is missing, it stops, saying which
to install.

Or copy the files into place straight from the repository root, without
a package, for development, which is what ``make install`` once did::

    sudo make install-files             # under /opt/tcs, nothing in /etc
    sudo make install-files HOOKS=1     # with the three files above
    make install-files PREFIX=$HOME/tcs # somewhere of your own
    make install-files DESTDIR=/tmp/stage

``DESTDIR`` stages the copy, and ``make uninstall-files`` removes it
again, honouring the same variables; ``make install`` takes neither, and
stops if given one. ``make install-files`` strips as the packages do,
and ``STRIP=0`` keeps it from doing so. The hooks are left out unless
``HOOKS=1`` asks for them, so that a copy touches nothing in
``/etc`` its installer did not mean it to, and they need the default
``PREFIX``, since they name ``/opt/tcs``. Then build against it as `For
C and C++`_ and `For Python`_ say.

Packages
--------

``make deb`` and ``make rpm`` build the two packages in
``build/packages``, ``tcslog_<version>-1_<arch>.deb`` and
``tcslog-<version>-1.<arch>.rpm`` and the same for ``tcslog-gen``, and
``make packages`` builds both kinds. The ``1`` is the package's release,
for a package rebuilt from the same source; ``DEB_REVISION`` sets it for
both. Each package's two kinds are made from one copy of its files into
``build/stage/<package>`` (``make stage``, with ``make
install-tcslog`` and ``make install-tcslog-gen``), so they hold the same
files. Building them
needs, besides cargo and ``cbindgen``, Python's ``pip`` and
``setuptools``, ``rst2html`` from docutils, and ``dpkg-shlibdeps`` from
dpkg-dev. ``make rpm`` needs ``rpmbuild``,
which Debian has as ``sudo apt install rpm``; where it is missing it
says so and builds nothing, without failing, as ``make deb`` does
without ``dpkg-deb``, so that ``make packages`` builds what it can.

That copy strips what it installs, unless ``STRIP=0``: ``tcslog-gen``
and the shared library with ``strip --strip-unneeded``, which leaves
only the symbols a program is linked against, and the static library
with ``strip --strip-debug``, which removes only debugging information,
since a program linking it needs the rest. The RPM is kept from
stripping on its own, so that it and the .deb hold the same bytes.
``make packages STRIP=0`` builds both unstripped, for a debugger: about
25 MB installed rather than 16.

The .deb also carries what Debian expects of every package, outside
``/opt/tcs`` as those files are: ``/usr/share/doc/tcslog/copyright``,
in Debian's machine-readable format, and ``changelog.Debian.gz``, both
made as the package is built, from ``LICENSE-MIT`` and the version;
lintian's overrides, in ``/usr/share/lintian/overrides/tcslog``; and a
trigger that has dpkg run ``ldconfig`` once the library is installed or
removed. The RPM says the same in its own ``License``, ``%changelog``,
``%post`` and ``%postun``. An example that is a script, starting with
``#!``, is installed executable.

``make lint-packages`` checks the packages ``make packages`` built with
lintian and rpmlint, and the shell scripts they run or install with
shellcheck: the hooks and ``tcslog-gen-links`` as the stage has them, the
.deb's maintainer scripts, the packaging scripts and
``bin/make-releases``. It skips, in a line, any of the three that is
not installed, and fails on any finding that is not overridden. What is
overridden is intended, and says why: for lintian in
``packaging/deb/<package>/lintian-overrides``, which each .deb carries, and
for rpmlint in ``packaging/rpm/rpmlint.toml``, which is not shipped.

``make portable-packages`` builds the packages in a Podman container on
Ubuntu 22.04, so that they install on systems as old as that, and ``make
publish-release`` publishes them as a GitHub release with ``gh``: both
are tcs-helpers', whose README says what they need.

Running the sample
------------------

The ``sample`` example writes a small demonstration log, so that it and
``tcslog-dump`` form a runnable pair for someone meeting the crate for
the first time. It is an example of the library crate, so it needs no
separate build step and is compiled by ``cargo test`` along with
everything else.

It takes the log directory, prefix, and suffix as positional arguments,
in that order -- the same three ``tcslog-dump`` takes, so a log written
by one is read back by the other::

    cargo run --example sample -- /tmp/demo demo- .seg --verbose
    ./bin/tcslog-tool tcslog-dump /tmp/demo demo- .seg --verbose

``bin/run-sample`` does the same against a temporary directory, lists
the segment files it wrote, and deletes the directory afterwards::

    ./bin/run-sample --verbose

The example's source, ``tcslog/examples/sample.rs``, is the shortest
complete illustration of the writing side: the segment size it picks,
the callbacks it supplies, and what it does with the session ID.

See Also
========

`Tcslog design <https://vomlehn.github.io/tcslog/docs/design.html>`__
    The Tcslog specification: the on-disk format, the public interfaces,
    the status codes and their ABI numbers, and the behaviour the library
    is required to have.

`tcs-xtce manual <https://vomlehn.github.io/tcs-xtce/docs/manual.html>`__
    tcs-xtce turns an XTCE description of telemetry and command packets
    into Rust, C, C++ and Python code that encodes and decodes them. The
    manual says how to generate that code and use it.

`tcslog-tools <https://vomlehn.github.io/tcslog-tools/docs/tcslog-tools.html>`__
    tcslog-dump and tcslog-dumphdr, the command-line programs that read the
    logs Tcslog writes: one prints the records a whole log yields, the other
    one segment file's header.

