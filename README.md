# tcslog
Flight software: the TCS Onboard Log, for on-vehicle logging in adverse conditions -- a small segmented telemetry log library for storage-bounded systems, which recovers what it can from lost or damaged storage

Summary
=======
Provides functions for reading and writing logs. Logs are segmented,
allowing for:

o   Piece by piece uploads

o   Recovery from errors

Languages
---------
Tcslog supports **Rust**, **C/C++**, and **Python 3**, with the same
operations under the same names in all three:

o   Rust: the `tcslog` crate.

o   C/C++: `tcslogc`, a C ABI whose header compiles, and is tested, as
    both C and C++.

o   Python 3: `tcslog-py`, a pure-Python package over `ctypes`, calling
    the C ABI's shared library.

A log written from any of them reads in the other two.

All three are operational code, which a mission depends on while it
operates; `tcslog-gen`, the fuzz targets and the tests are verification
tools, and `categories.toml` puts each directory in its category, as "Code
categories" in
[tcs-helpers' README](https://github.com/vomlehn/tcs-helpers#code-categories)
defines them.

Memory
------
Writing a record and reading a record allocate nothing, in any of the
three languages; records are read into a buffer the caller owns. The
few places that do allocate -- opening a log, clearing one, the Rust
iterator, and, in Python, the objects Python makes for every value --
are listed, with why each is unavoidable, in
[the manual](https://vomlehn.github.io/tcslog/docs/manual.html).

Status
------
0.7.0 is on [crates.io](https://crates.io/crates/tcslog), and its .deb and
RPM packages, which hold the C/C++ library and the Python package, are on
[GitHub](https://github.com/vomlehn/tcslog/releases/tag/v0.7.0). PyPI
publication of the Python package is pending.

Installation
------------
For C, C++ and Python, install the package from the
[v0.7.0 release](https://github.com/vomlehn/tcslog/releases/tag/v0.7.0),
giving its path, `./` included:

```sh
curl -LO https://github.com/vomlehn/tcslog/releases/download/v0.7.0/tcslog_0.7.0-1_amd64.deb
sudo apt install ./tcslog_0.7.0-1_amd64.deb
```

or, on Fedora and Red Hat's, `tcslog-0.7.0-1.x86_64.rpm` with
`sudo dnf install`. For Rust, add the crate, and give the machine's timer
resolution when it is built, as the manual says:

```sh
cargo add tcslog@0.7
```

For Python, `pip install tcslog` once it is on PyPI; PyPI publication is
pending, and until then the package comes with the .deb and RPM.
The `tcslog-gen` package, which makes test logs, installs a check of its
program, which takes a few seconds and needs no `sudo`: it prints `ok:`
or `FAIL:` for each check, and exits 0 if all passed:

```sh
/opt/tcs/libexec/check/tcslog-gen
```

[Installing](https://vomlehn.github.io/tcslog/docs/manual.html#installing),
in the manual, says where everything goes, how to check it, and how to
install from a checkout.

Getting started
---------------
[Getting Started](https://vomlehn.github.io/tcslog/docs/manual.html#getting-started),
in the manual, writes a log, reads it back, sends its files away, loses
one and reads what is left, in a few short programs in Python, C and
Rust, showing what each prints. If something goes wrong, see
[Troubleshooting](https://vomlehn.github.io/tcslog/docs/manual.html#troubleshooting).

Commands
--------
`tcslog-dump` and `tcslog-dumphdr`, which print a log and a segment
file's header, are [tcslog-tools](https://github.com/vomlehn/tcslog-tools),
in its own repository, as they only read a log:

```sh
cargo install --locked tcslog-tools
```

Integration with cFS and F´
---------------------------
Work is under way on using Tcslog with NASA's core Flight System (cFS), as a
cFS library whose filled segments go down through CFDP, and with JPL's F´
(F Prime), as a component whose segments go down through FileDownlink. The
plan, shared with tcspecial and tcs-xtce, is in tcspecial's
[`docs/third-party.rst`](https://github.com/vomlehn/tcspecial/blob/main/docs/third-party.rst).

> **Note:** integration with cFS and F´ is a work in progress. None of it is
> built yet, and the plan may change as it is.

Documentation
-------------
- [The manual](https://vomlehn.github.io/tcslog/docs/manual.html)
  (`docs/manual.rst`): what the library does, installing it, getting
  started, how to call it from Rust, C, C++ and Python, how it behaves,
  and troubleshooting.
- [The design](https://vomlehn.github.io/tcslog/docs/design.html)
  (`docs/design.rst`): the specification the library is held to.
- The package pages, as crates.io and PyPI show them:
  [the `tcslog` crate](tcslog/index.html), from `tcslog/README.md`, and
  [the `tcslog` Python package](tcslog-py/index.html), from
  `tcslog-py/README.md`.

All three are listed in [the documents' index](docs/index.html).

Building
--------
From a checkout, with the two checkouts the tests and the packaging use
beside it:

```sh
git clone https://github.com/vomlehn/tcs-helpers.git ../tcs-helpers
git clone https://github.com/vomlehn/tcslog-tools.git ../tcslog-tools
make install-tools
cp .cargo/config.toml.example .cargo/config.toml
make build
make test
make check
```

[Building from the Source](https://vomlehn.github.io/tcslog/docs/manual.html#building-from-the-source),
in the manual, says what each step needs and does, and how to install
what you built, make the packages, and work on the C/C++ binding, the
Python package and the documentation.

License
-------
Licensed under either of

o   Apache License, Version 2.0 ([LICENSE-APACHE](LICENSE-APACHE) or
    <http://www.apache.org/licenses/LICENSE-2.0>)

o   MIT license ([LICENSE-MIT](LICENSE-MIT) or
    <http://opensource.org/licenses/MIT>)

at your option.

Unless you explicitly state otherwise, any contribution intentionally submitted
for inclusion in the work by you, as defined in the Apache-2.0 license, shall be
dual licensed as above, without any additional terms or conditions.

Deliverables
------------
- **crates.io:**
  - [`tcslog`](https://crates.io/crates/tcslog), the Onboard Log as a Rust
    library: `LogWrite` and `LogRead`, which write a log of segment files
    and read it back, recovering from lost or damaged segments. Needs:
    - a Rust toolchain, 1.75 or later: [rustup](https://rustup.rs) or the
      system; not supplied.
    - `thiserror`: crates.io; Cargo fetches it.
  - `tcslogc`, the C ABI over `tcslog`, which `libtcslogc` and its
    headers are built from (not yet published). Needs:
    - a Rust toolchain, 1.75 or later: [rustup](https://rustup.rs) or the
      system; not supplied.
    - `tcslog`, the same version: this repository; Cargo builds it.
  - `tcslog-gen`, the `tcslog-gen` command, a verification tool that
    writes chains of segment files to test readers with (not yet
    published). Needs:
    - a Rust toolchain, 1.75 or later: [rustup](https://rustup.rs) or the
      system; not supplied.
    - `tcslog`, the same version: this repository; Cargo builds it.
    - `clap`: crates.io; Cargo fetches it.
- **rpm:**
  - `tcslog`, the operational code, under `/opt/tcs`: the header
    `tcslogc.h`, for C and C++, `libtcslogc.so.1`, `libtcslogc.a`,
    `tcslogc.pc`, the `tcslog` Python 3 package and the documentation
    (0.7.0 is on
    [GitHub](https://github.com/vomlehn/tcslog/releases/tag/v0.7.0)). Needs:
    - the C library and `libgcc_s`: the distribution; installed with it.
    - Python 3, for its Python package: the distribution; recommended, so
      installed unless weak dependencies are off.
  - `tcslog-gen`, a verification tool, and the examples: the
    `tcslog-gen` command, `tcslog-gen-links`, which links it into
    `/usr/local/bin`, and the examples of tcslog in Rust, C, C++ and Python
    (0.7.0 is on
    [GitHub](https://github.com/vomlehn/tcslog/releases/tag/v0.7.0)). Needs:
    - the C library and `libgcc_s`: the distribution; installed with it.
    - `tcslog`, for the examples: built with it; recommended, so installed
      unless weak dependencies are off.
    - Python 3, for the examples: the distribution; recommended, so
      installed unless weak dependencies are off.
- **deb:**
  - `tcslog`, the operational code, under `/opt/tcs`: the header
    `tcslogc.h`, for C and C++, `libtcslogc.so.1`, `libtcslogc.a`,
    `tcslogc.pc`, the `tcslog` Python 3 package and the documentation
    (0.7.0 is on
    [GitHub](https://github.com/vomlehn/tcslog/releases/tag/v0.7.0)). Needs:
    - `libc6` and `libgcc-s1`: the distribution; installed with it.
    - `python3`, for its Python package: the distribution; recommended,
      so installed unless recommends are off.
  - `tcslog-gen`, a verification tool, and the examples: the
    `tcslog-gen` command, `tcslog-gen-links`, which links it into
    `/usr/local/bin`, and the examples of tcslog in Rust, C, C++ and Python
    (0.7.0 is on
    [GitHub](https://github.com/vomlehn/tcslog/releases/tag/v0.7.0)). Needs:
    - `libc6` and `libgcc-s1`: the distribution; installed with it.
    - `tcslog`, for the examples: built with it; recommended, so installed
      unless recommends are off.
    - `python3`, for the examples: the distribution; recommended, so
      installed unless recommends are off.
- **PyPI:**
  - `tcslog`, the Python 3 interface to tcslog: `LogWrite`, `LogRead` and
    the rest, pure Python over `ctypes` (PyPI publication pending). Needs:
    - Python 3.8 or later: the system; not supplied.
    - `libtcslogc`, tcslog's C library: the `tcslog` rpm or deb, or
      tcslog's `make install`; not supplied by pip.
    - to build from source, setuptools 61 or later: PyPI; pip fetches it.

See also
--------
- [The tcslog manual](https://vomlehn.github.io/tcslog/docs/manual.html):
  installing it, getting started, what the library does, how to call it,
  how it behaves, and troubleshooting.
- [The tcslog design](https://vomlehn.github.io/tcslog/docs/design.html):
  the specification the library is held to.
- The package pages, as crates.io and PyPI show them:
  [tcslog](https://vomlehn.github.io/tcslog/tcslog/index.html) (crate) and
  [tcslog](https://vomlehn.github.io/tcslog/tcslog-py/index.html) (PyPI).
- [tcslog-tools](https://vomlehn.github.io/tcslog-tools/): the
  `tcslog-dump` and `tcslog-dumphdr` commands, which read a log.
- [TCSpecial](https://vomlehn.github.io/tcspecial/): flight software that
  relays commands and telemetry between an operations center and a
  vehicle's devices; tcslog is one of the TCS projects around it.
