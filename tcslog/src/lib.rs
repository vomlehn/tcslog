//! Tcslog, the TCS Onboard Log, is flight software for on-vehicle logging in
//! adverse conditions. It stores telemetry on board a vehicle that cannot send
//! it home as it is produced. Spacecraft, autonomous underwater vehicles,
//! buoys, and balloons all spend long stretches out of contact, and all of them
//! have a storage budget fixed long before launch. Tcslog is built for that
//! situation: it keeps telemetry in a form that can be handed down in small
//! pieces whenever a link appears, and it keeps it in a form that still yields
//! most of its contents after part of the storage has gone bad.
//!
//! Tcslog supports three languages: **Rust**, **C/C++**, and
//! **Python 3**. This crate is the Rust interface. The code producing
//! telemetry on such a vehicle is often C or C++, so `tcslogc`, in the
//! same repository, presents the library as a C ABI with a header that
//! compiles as either -- see *Calling from C/C++* below -- and
//! `tcslog-py` presents that same ABI to Python 3 -- see *Calling from
//! Python 3*. All three offer the same operations under the same names,
//! and a log written from any one reads in the other two.
//!
//! Work is under way on using Tcslog with NASA's core Flight System
//! (cFS) and JPL's F´ (F Prime): the plan is in tcspecial's
//! [`docs/third-party.rst`][third-party].
//!
//! [third-party]:
//! https://github.com/vomlehn/tcspecial/blob/main/docs/third-party.rst
//! That work is in progress: none of it is built yet.
//!
//! A Tcslog log is a directory of *segment files*. Each one is at most a
//! size the caller chooses, and its name is a caller-chosen prefix and
//! suffix wrapped around a [`SegId`]. Records are appended to the file
//! being written; when it is full, Tcslog hands it to a function the
//! caller supplied and opens the next one.
//!
//! Records are written with [`LogWrite`] and read with [`LogRead`].
//!
//! # Advantages in normal operation
//!
//! **The storage a log occupies is known in advance.** The writer fills a
//! segment file to exactly the maximum and continues the record in the
//! next one, so nothing is padded and no file is left short of its own
//! accord. Two kinds are short because the writer stopped rather than
//! because it rolled: the file currently being written, and the file
//! that ended each earlier session. Every other file is exactly the
//! maximum size, so the number of files times that size is the space a
//! log occupies, and is an upper bound on it in every case. A mission can
//! commit a storage budget to telemetry and know it will be honoured.
//!
//! **Data leaves in small pieces.** Telemetry is handed over a file at a
//! time, as each one fills, rather than as one growing file that must be
//! sent whole. A pass over a ground station that is too short for the
//! whole log is still long enough for some of it, and what has already
//! gone down is a set of files that can simply be skipped.
//!
//! **No allocation once running.** Writing a record and reading a record
//! allocate nothing, so a Tcslog log can be written and read on a system
//! with a fixed memory budget and no heap to grow. Records are read into
//! a buffer the caller owns, and the internal buffers a segment file name
//! and path need are reserved once and reused, so even rolling from one
//! segment file to the next allocates nothing.
//!
//! The exceptions are all operations a caller asks for explicitly, and
//! each says so where it is described: opening, where
//! [`LogRead::new`] and [`LogWrite::new`] reserve those buffers and
//! enumerate the directory, which no platform offers without
//! allocating; [`LogWrite::clear`], which enumerates it again;
//! [`LogRead::iter`], whose records own their payloads;
//! [`LogRead::take_opened_headers`]; [`format_timestamp`] and
//! [`record_trailer`], which render for display and return a `String`;
//! and an I/O error the operating system reports, which may carry an
//! allocated description. The C/C++ binding adds only the handle each
//! open returns, and the Python 3 interface what Python itself
//! allocates for every object; both document theirs.
//!
//! **Metadata only where it is wanted.** Three record layouts are
//! offered, from one that stores payload bytes and nothing else to one
//! that stamps every record with the time it was written and its
//! position in the run. The cost of the metadata is paid only by the logs
//! that use it. See [Record formats](#record-formats).
//!
//! **The caller decides what durability costs.** Two callbacks decide
//! how hard Tcslog works to get bytes onto stable storage: one runs
//! after every record, and one runs when a segment file fills. A log
//! that must survive an unplanned reset can flush at every record; one
//! that must keep up with a fast sensor need not.
//!
//! # Advantages when things go wrong
//!
//! Stored telemetry gets damaged. A sector goes bad, a file is lost in a
//! reset part way through a write, a copy off the vehicle drops a file.
//! What distinguishes Tcslog is what a reader can still do with the
//! remains.
//!
//! **Damage is contained.** Splitting a log into segment files puts a
//! bound on what any single failure costs: the records in the damaged
//! file, and at most one more that happened to straddle its boundary.
//! Everything else in the log still reads. The bound is a choice the
//! caller makes, because the segment file size is a parameter: smaller
//! files mean less telemetry lost per failure.
//!
//! **The reader recovers by itself.** On finding a file missing,
//! unreadable, or cut short, the reader gives up the record it was in
//! the middle of, finds the start of the next whole record in the first
//! file that opens cleanly, and carries on. It does not stop, and it
//! does not need to be reset. The only thing that ends a read is running
//! out of files.
//!
//! **Losses are reported, not hidden.** A reader that quietly returned a
//! smaller log would be worse than one that failed, because nothing
//! downstream would know that the gap in the telemetry was a gap rather
//! than a quiet spell. Tcslog reports every loss it finds, and reports
//! how many files' worth went missing. Losses that fall exactly on a
//! record boundary are caught too, which is the case a naive reader
//! misses entirely: both sides of such a gap look perfectly ordinary.
//!
//! **Nothing is invented.** The reader will not stitch bytes from either
//! side of a gap into a record and hand it over. Where the surviving
//! bytes cannot be shown to be one record, the record is reported lost.
//! A plausible-looking record that was never written is a worse outcome
//! than a missing one, because it cannot be told from real telemetry.
//!
//! **Partial records are still telemetry.** Bytes that reached the
//! caller before a gap are real measurements, and are handed over rather
//! than discarded, marked so that a record cut short cannot be mistaken
//! for a whole one.
//!
//! **A renamed or copied file is still readable.** Each segment file
//! carries its own identity, so a file that has been renamed, or copied
//! out of its directory, can still be identified and its contents
//! examined.
//!
//! # Setup
//!
//! Two things have to be in place before a log can be written. Neither
//! is needed to read one, so a program that only reads can take the
//! crate with `default-features = false` and skip this section.
//!
//! **The real-time clock must hold the correct time.** A writer reads it
//! once, when it is constructed, pairs it with the monotonic clock, and
//! measures every segment identifier and record timestamp from that
//! pairing -- which is what keeps identifiers in creation order when NTP
//! or an operator steps the real-time clock backwards. Because it is
//! read once, a correction arriving later does not reach the identifiers
//! already minted, so a clock that does not read later than the UNIX
//! epoch, which is what an unset clock reads on most systems, is refused
//! with [`LogError::ClockError`] rather than used.
//!
//! **`TIMER_RESOLUTION` must be set when building with the `write`
//! feature.** It is how finely this machine's clock advances, in
//! nanoseconds, and nothing guesses it: left unset the crate still
//! builds, but opening a log reports
//! [`LogError::TimerResolutionZero`]. Set it in `.cargo/config.toml`:
//!
//! ```toml
//! [env]
//! TIMER_RESOLUTION = "1"
//! ```
//!
//! or on the command line, as `TIMER_RESOLUTION=1 cargo build`.
//!
//! It need not be exact. A writer that finds the value too small doubles
//! it, goes on doubling until a segment file name is free, and keeps
//! what it arrived at; the figure in force is reported back, and is the
//! one to build with next time. So starting at `1` and reading it back
//! is a fine way to find it.
//!
//! Both requirements, and the reasoning behind them, are set out at
//! length in the user manual, `docs/manual.rst` in [the
//! repository](https://github.com/vomlehn/tcslog).
//!
//! # Writing
//!
//! ```no_run
//! use tcslog::{Format, LogWrite, SEGMENT_FILE_HEADER_LEN};
//!
//! # fn main() -> Result<(), tcslog::LogError> {
//! let mut log = LogWrite::new(
//!     "/var/telemetry",                 // an existing directory
//!     "seg-",                           // file name prefix
//!     ".tcslog",                        // file name suffix
//!     SEGMENT_FILE_HEADER_LEN + 65_536, // bytes per segment file
//!     Format::VariableTsRc,
//!     (),                               // no callbacks; see below
//! )?;
//!
//! log.write_str("attitude nominal")?;
//! # Ok(())
//! # }
//! ```
//!
//! [`WriteCallbacks`] is where a filled segment file leaves this
//! library's care. It is a trait: implement it on whatever your
//! callbacks need to reach -- a radio handle, a queue of files awaiting
//! a downlink pass, a counter -- and the writer owns that and lends it
//! back on every call. `&mut handler` may be passed in place of the
//! handler itself, which leaves it with the caller to read once the log
//! is closed, and `()` implements the trait for no callbacks at all.
//!
//! `send` is the one method you must write. It is called with the path
//! of each filled segment file and must leave no file of that name
//! behind -- compress it, downlink it, or rename it out of the log's
//! naming pattern. A log that never sends fills its directory, which is
//! why not sending is `()` rather than a default.
//!
//! # Reading
//!
//! Reading needs no timer resolution, so a program that only reads can
//! take the crate without its default features:
//!
//! ```toml
//! [dependencies]
//! tcslog = { version = "0.6", default-features = false }
//! ```
//!
//! ```no_run
//! use tcslog::{LogError, LogRead, Meta, RecSize};
//!
//! # fn handle(_payload: &[u8], _meta: Meta) {}
//! # fn note_loss(_lost: u64, _n: RecSize) {}
//! # fn main() -> Result<(), LogError> {
//! let mut log = LogRead::new("/var/telemetry", "seg-", ".tcslog")?;
//! let mut buf = [0u8; 4096];
//!
//! loop {
//!     match log.read(&mut buf) {
//!         Ok(result) => handle(&buf[..result.n as usize], result.meta),
//!         Err(LogError::Eof) => break,
//!         // Writing was interrupted here; record numbering restarts.
//!         Err(LogError::SessionEnd) => continue,
//!         // Telemetry was lost. `lost` files are missing, and the
//!         // first `n` bytes are real telemetry from a record that was
//!         // cut short.
//!         Err(LogError::ReadTruncated { lost, n }) => note_loss(lost, n),
//!         Err(e) => return Err(e),
//!     }
//! }
//! # Ok(())
//! # }
//! ```
//!
//! The rule is: read again until [`LogError::Eof`]. Every other outcome
//! is news about the telemetry, not a failure of the reader.
//!
//! # Record formats
//!
//! - `Fixed(n)`: no per-record overhead. Stores the payload, of exactly
//!   `n` bytes.
//! - `VariableSimple`: 4 bytes per record. Stores a length, then the
//!   payload, of that many bytes.
//! - `VariableTsRc`: 18 bytes per record. Stores a length, a timestamp
//!   and a 48-bit record number, then the payload, of that many bytes.
//!
//! # Tools
//!
//! [`tcslog-tools`](https://github.com/vomlehn/tcslog-tools) provides
//! `tcslog-dump`, which prints a log, and `tcslog-dumphdr`, which prints
//! one segment file's header without consulting its name -- for files
//! renamed or copied out of their directory.
//!
//! # Calling from C/C++
//!
//! `tcslogc`, in the same repository, presents these two interfaces as
//! a C ABI: `tcslog_write_open` and `tcslog_write_record` for writing,
//! `tcslog_read_open` and `tcslog_read_record` for reading, with every
//! function returning a status and every result written through an
//! out-parameter. Its header, `tcslogc.h`, compiles as C and as C++, and
//! is tested as both; `tcslogc.hpp` presents the same interface to C++
//! as classes named as here, needing no exceptions, RTTI, or heap.
//! `make install` installs the header and the libraries as a package
//! under `/opt/tcs`, and `make install-files` copies them under a prefix
//! of your choosing. A log written from C or C++ and one written from
//! Rust are the same log; the stored format does not depend on which side
//! wrote it.
//!
//! # Calling from Python 3
//!
//! `tcslog-py`, in the same repository, is a Python 3 package, `tcslog`,
//! with the classes and methods named here -- `LogWrite`, `LogRead`,
//! `WriteCallbacks`, `Format`, `Meta`, `ReadResult`, `Record`, and a
//! `LogError` subclass for each variant of [`LogError`]. It is pure
//! Python over `ctypes`, calling the C ABI's shared library, so it needs
//! nothing compiled beyond that library. `make install` installs it
//! with the C/C++ binding.
//!
//! # Documentation
//!
//! - [The tcslog manual](https://vomlehn.github.io/tcslog/docs/manual.html) is
//!   the full user guide, including the theory of operation.
//! - [The tcslog design](https://vomlehn.github.io/tcslog/docs/design.html) is
//!   the specification the library is held to.
//!
//! Their sources are `docs/manual.rst` and `docs/design.rst` in
//! [the repository](https://github.com/vomlehn/tcslog).
//!
//! # License
//!
//! Licensed under either of Apache License, Version 2.0 or the MIT license, at
//! your option. Unless you explicitly state otherwise, any contribution
//! intentionally submitted for inclusion in the work by you, as defined in the
//! Apache-2.0 license, shall be dual licensed as above, without any additional
//! terms or conditions.
//!
//! # Deliverables
//!
//! - **crates.io:**
//!   - [`tcslog`](https://crates.io/crates/tcslog), the Onboard Log as a Rust
//!     library: `LogWrite` and `LogRead`, which write a log of segment files
//!     and read it back, recovering from lost or damaged segments. Needs:
//!     - a Rust toolchain, 1.75 or later: [rustup](https://rustup.rs) or the
//!       system; not supplied.
//!     - `thiserror`: crates.io; Cargo fetches it.
//!
//! # See also
//!
//! - [The tcslog manual](https://vomlehn.github.io/tcslog/docs/manual.html):
//!   what the library does, how to call it, and how it behaves, with the
//!   theory of operation.
//! - [The tcslog design](https://vomlehn.github.io/tcslog/docs/design.html):
//!   the specification the library is held to.
//! - [tcslog-tools](https://crates.io/crates/tcslog-tools): command-line tools
//!   for inspecting segment files.
//! - [TCSpecial](https://vomlehn.github.io/tcspecial/): flight software that
//!   relays commands and telemetry between an operations center and a
//!   vehicle's devices; tcslog is one of the TCS projects around it.
//!
#![warn(missing_docs)]

mod error;
mod format;
mod header;
mod read;
mod segid;
mod seq_id;
mod util;
#[cfg(feature = "write")]
mod write;

pub use error::LogError;
pub use format::{Format, Meta};
pub use header::{
    SegmentHeader, SEGMENT_FILE_HEADER_LEN, VERSION_MAJOR, VERSION_MINOR,
    VERSION_PATCH,
};
pub use read::{LogRead, LogReadIter, ReadResult, Record};
pub use segid::SegId;
pub use seq_id::SeqId;
pub use util::{
    format_timestamp, record_trailer, write_timestamp, PREFIX_SUFFIX_MAX_CHARS,
    TIMESTAMP_STR_LEN,
};
#[cfg(feature = "write")]
pub use write::{LogWrite, WriteCallbacks};

/// The type that holds the size of a data record's telemetry payload.
///
/// For on-disk format version 1.0.0 this is `u32`, so
/// `RecSize::MAX` is the largest payload a record may hold.
pub type RecSize = u32;

/// Nanoseconds since the UNIX epoch, the form in which
/// [`Format::VariableTsRc`] stamps each record.
pub type Timestamp = u64;

/// Position of a record within its session: one for the first record,
/// one more for each record after it.
///
/// The count belongs to the session rather than to the log, so it
/// restarts at one whenever a new session begins -- which is why a
/// reader must report a session boundary before handing back the records
/// that follow it.
///
/// It is stored in 48 bits (32 in format 1.0 files, which are still
/// read), so a session counts at most [`RECORD_COUNT_MAX`] records: the
/// writer begins a new session for the record after that.
pub type RecordCount = u64;

/// The largest [`RecordCount`] a data header holds, 2^48 - 1.
pub const RECORD_COUNT_MAX: RecordCount = (1 << 48) - 1;
