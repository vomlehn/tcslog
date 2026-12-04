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
    both C and C++. See *C/C++ interface* below.

o   Python 3: `tcslog-py`, a pure-Python package over `ctypes`. See
    *Python 3 interface* below.

A log written from any of them reads in the other two.

All three are operational code, which a mission depends on while it
operates; `tcslog-gen`, the fuzz targets and the tests are verification
tools, and `categories.toml` puts each directory in its category, as "Code
categories" in
[tcs-helpers' README](https://github.com/vomlehn/tcs-helpers#code-categories)
defines them.

Integration with cFS and F´
---------------------------
Work is under way on using Tcslog with NASA's core Flight System (cFS), as a
cFS library whose filled segments go down through CFDP, and with JPL's F´
(F Prime), as a component whose segments go down through FileDownlink. The
plan, shared with tcspecial and tcs-xtce, is in tcspecial's
[`docs/third-party.rst`](https://github.com/vomlehn/tcspecial/blob/main/docs/third-party.rst).

> **Note:** integration with cFS and F´ is a work in progress. None of it is
> built yet, and the plan may change as it is.

Memory
------
Writing a record and reading a record allocate nothing, in any of the
three languages; records are read into a buffer the caller owns. The
few places that do allocate -- opening a log, clearing one, the Rust
iterator, and, in Python, the objects Python makes for every value --
are listed, with why each is unavoidable, in `docs/manual.rst`.

Building
--------
From the repository root, first install the tools building, testing,
checking and packaging need, with apt-get or dnf; `DRY_RUN=1` shows the
commands and runs none, and `PACKAGING=0` leaves out the packaging tools.
It is `bin/install-tools`, which a container can run as root too, and it
says what it cannot install: a Rust older than 1.75, a Python older than
3.11 (the Python package itself runs on 3.8; building and checking need
3.11, for tcs-helpers' `tomllib`), and the checkouts below. tcslog needs
nothing of TCSpecial's, and is used with it or on its own.

Then say the machine's timer resolution, which the writer is built with
and nothing guesses (see `docs/manual.rst`, "The timer resolution"): copy
the example, whose 1 ns is a fine place to start, or give
`TIMER_RESOLUTION=<ns>` on each make or cargo line. A library built
without one -- and so a package built without one -- builds, but refuses
to open a log for writing, and `make test` fails.

```sh
make install-tools
cp .cargo/config.toml.example .cargo/config.toml
git clone https://github.com/vomlehn/tcs-helpers.git ../tcs-helpers
git clone https://github.com/vomlehn/tcslog-tools.git ../tcslog-tools
make build        # the crates, the C library, tcslog-gen, and docs/'s HTML
make test         # every test: Rust, the C/C++ and Python bindings, test/
make check        # clippy, rustfmt, ruff, mypy, the README, the names
```

`make build` compiles the library, `tcslogc` (`libtcslogc.so` and `.a`),
and `tcslog-gen`, and builds the user documentation under `docs/`. The
two checkouts beside this one are what `make test` and `make check` use:
tcs-helpers' make rules and name check, and tcslog-tools' readers, which
the error-recovery suite under `test/` drives; installing and packaging
use tcs-helpers too. The rest of the targets, each described below or by
`make help`:

```sh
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
```

`make portable-packages` builds the packages in a Podman container on
Ubuntu 22.04, so that they install on systems as old as that, and `make
publish-release` publishes them as a GitHub release with `gh`: both are
tcs-helpers', whose README says what they need.

Installing
----------
Everything installs under `/opt/tcs`, the tree the TCS packages share
(FHS 3.0's `/opt/<package>`), in two packages, since a package with
operational code holds nothing else:

- `tcslog`, the operational code: the one header for C and C++,
  `tcslogc.h`, in `include/`; `libtcslogc.so.1` (with `libtcslogc.so`
  linked to it) and `libtcslogc.a` in `lib/`; a pkg-config file in
  `lib/pkgconfig/`; the Python 3 package in
  `lib/python3/site-packages/`; and the documentation under `share/doc/`.
- `tcslog-gen`, a verification tool, and the examples: `tcslog-gen`, which
  writes test logs, in `bin/`; `tcslog-gen-links`, which links it into
  `/usr/local/bin`, in `sbin/`; and the examples under
  `share/examples/tcslog/`.

As a package, built from a checkout. Installing and packaging use
[tcs-helpers](https://github.com/vomlehn/tcs-helpers), the packaging scripts
and make rules the TCS projects share, from a checkout of it beside this
one, so clone it there first; it is used where it is, never installed, and
`TCS_HELPERS=<path>` names a checkout elsewhere. `make tcs-helpers` checks
that it is there and new enough, which installing and packaging do first.

```sh
git clone https://github.com/vomlehn/tcs-helpers.git ../tcs-helpers
make install              # build the packages, install this system's
make install DRY_RUN=1    # show what install would do; change nothing
make uninstall            # remove the packages
make uninstall DRY_RUN=1  # show what uninstall would do
```

`make install` builds the packages, below, as you, and then installs
the kind this system takes with its usual installer: the .deb with
`apt-get` on Debian and Ubuntu, the RPM with `dnf` (or `yum`) on Fedora
and Red Hat's, or with `zypper` on SUSE's, each of which installs what
the package depends on too. Only that step runs as root, under `sudo`,
which asks for your password then; `SUDO=<command>` names another, and
none is used when make runs as root. `make uninstall` removes the
packages with the same installer. `DRY_RUN=1` has the installer show
what it would do -- `apt-get -s`, `dnf --assumeno`, `zypper --dry-run`
-- without sudo, changing nothing.

The system is known by the `ID` and `ID_LIKE` of `/etc/os-release`, not
by which tools it has. On one it does not know, `make install` says so
and stops; there, or to install the other kind, `PACKAGE_FORMAT=deb` or
`PACKAGE_FORMAT=rpm` chooses the kind, and `INSTALLER=<command>` the
installer (`apt-get`, `apt`, `dpkg`, `dnf`, `yum`, `zypper` or `rpm`).
If the kind it needs was not built, because `dpkg-deb` or `rpmbuild` is
missing, it says which to install.

The packages themselves:

```sh
make deb                # build/packages/tcslog{,-gen}_<version>-1_<arch>.deb
make rpm                # build/packages/tcslog{,-gen}-<version>-1.<arch>.rpm
make packages           # both kinds
make packages STRIP=0   # both kinds, unstripped
```

Each package's .deb and RPM are made from one install into
`build/stage/<package>` (`make stage`), so they hold the same files.
That install strips what it installs: the program and shared library
with `strip --strip-unneeded`, the static
library with `strip --strip-debug`, which keeps the symbols a program
links against. `STRIP=0` keeps everything as cargo built it, for a
debugger: about 25 MB installed rather than 16. The `-1` is the package's
release, `DEB_REVISION` for both, for a package rebuilt from the same
source. Building them needs, besides cargo and cbindgen, `python3-pip`,
`python3-setuptools`, `python3-docutils` (for `rst2html`) and
`dpkg-dev`. `make rpm` needs `rpmbuild` (`sudo apt install rpm` on
Debian) and says so, without failing, where it is missing, as `make deb`
does without `dpkg-deb`. The packages
also install files outside `/opt/tcs`, each named after its package:
`tcslog` installs `/etc/ld.so.conf.d/tcslog.conf`, so the loader finds the
library; `/etc/profile.d/tcslog.sh`, which adds `/opt/tcs/lib/pkgconfig`
to `PKG_CONFIG_PATH`; and a `tcslog.pth` in the system Python's own
directory (`/usr/lib/python3/dist-packages` on Debian; on Fedora the
RPM writes it into the installed python3's
`/usr/lib/python3.X/site-packages`, and moves it when python3 is
upgraded), so `import tcslog` works. `tcslog-gen` installs
`/etc/profile.d/tcslog-gen.sh`, which adds `/opt/tcs/bin` to `PATH`.

The .deb also carries what Debian expects of every package, outside
`/opt/tcs` as the hooks are: `/usr/share/doc/tcslog/copyright`, in
Debian's machine-readable format, and `changelog.Debian.gz`, both made
as the package is built from `LICENSE-MIT` and the version; lintian's
overrides in `/usr/share/lintian/overrides/tcslog`; and a trigger that
has dpkg run `ldconfig` once the library is installed or removed. The
RPM says the same in its own `License`, `%changelog`, `%post` and
`%postun`. `make lint-packages` checks the packages that `make packages`
built with lintian and rpmlint, and their shell scripts with shellcheck.
It skips, in a line, any of the three that is not installed, and fails
on any finding that is not overridden; each override says why it is
intended, in `packaging/deb/<package>/lintian-overrides` and
`packaging/rpm/rpmlint.toml`.

Login shells find `/opt/tcs/bin` through `/etc/profile.d/tcslog-gen.sh`, but
sudo, cron and other minimal environments do not read it, and do not
find the programs. To make them available everywhere, link them into
`/usr/local/bin`, which is on every one of those paths, sudo's
`secure_path` included:

```sh
sudo /opt/tcs/sbin/tcslog-gen-links            # link them
sudo /opt/tcs/sbin/tcslog-gen-links --remove   # undo it
```

`--dir` names another directory, such as `/opt/bin`. It links only this
package's programs, leaves anything already in the way alone and says
so, and is never run for you: removing the package removes its links,
but installing it makes none. After `make install`, `sudo make links` and
`sudo make unlinks` do the same, with `LINKDIR` naming the directory.

Or copied straight from a checkout, without a package, for development,
which is what `make install` once did:

```sh
sudo make install-files             # under /opt/tcs, nothing in /etc
sudo make install-files HOOKS=1     # with the three files above
make install-files PREFIX=$HOME/tcs # somewhere of your own
make install-files DESTDIR=/tmp/stage # into a staging directory
```

`DESTDIR` stages the copy, and `make uninstall-files` removes it again,
honouring the same variables; `make install` takes neither, and stops if
given one. `make install-files` strips as the packages do, and `STRIP=0`
keeps it from doing so. `HOOKS=1` needs the default `PREFIX`,
since the files it installs name `/opt/tcs`. Without the hooks, point
the tools at the tree yourself:

```sh
export PKG_CONFIG_PATH=/opt/tcs/lib/pkgconfig
export LD_LIBRARY_PATH=/opt/tcs/lib
export PYTHONPATH=/opt/tcs/lib/python3/site-packages
```

The build bakes in the `TIMER_RESOLUTION` it is given, from
`.cargo/config.toml` or the environment, as *Building* says (see
`docs/manual.rst`, "The timer resolution"); a library built without one
refuses to open a log for writing.

From C or C++, through pkg-config:

```c
#include "tcslogc.h"             /* from C and from C++ alike */
```

```sh
cc  prog.c   $(pkg-config --cflags --libs tcslogc)
c++ prog.cpp $(pkg-config --cflags --libs tcslogc)
```

From Python 3, the package finds the library installed beside it with
nothing set. In a virtual environment, pip installs the package alone,
which then finds the library as *Python 3 interface* below describes:

```sh
pip install ./tcslog-py
```

From Rust, the library is the `tcslog` crate, taken from crates.io or as
a path dependency, and `tcslog-gen` installs with cargo:

```sh
cargo install --path tcslog-gen --root /opt/tcs
```

Trying it out
-------------
```sh
./bin/run-sample --verbose
```

Writes a sample log into a temporary directory, lists the segment files, and
removes the directory again. The example's source is
`tcslog/examples/sample.rs`.

Tools
-----
`tcslog-dump` and `tcslog-dumphdr` are the
[tcslog-tools](https://github.com/vomlehn/tcslog-tools) crate, in its own
repository, because they only read a log and so need neither the `write`
feature nor the build-time timer resolution it requires:

```sh
cargo install --locked tcslog-tools
```

The error-recovery suite under `test/` drives both, from a checkout rather
than an install, so running `make test` needs that checkout, cloned as
*Building* says. `bin/tcslog-tool` finds it, expecting
`../tcslog-tools` beside this repository; set `TCSLOG_TOOLS` to look
elsewhere.

`make test` answers whether a scenario still produces what it produced
before, which is not the same as whether what it produces is right.
`bin/verify-helper` is for the second question: name any of the scenarios
under `test/` and it shows each one's segment files as the reader will
find them, then the records the reader made of them, pausing after each
until ENTER.

```sh
./bin/verify-helper combined_12-10 corrupt_12-10
```

`make fuzz` goes past the scenarios anyone thought of: two cargo-fuzz
targets under `fuzz/` damage real logs and build logs from arbitrary
bytes, and require that the reader never panics, always reaches the end,
and -- when the damage only removes bytes -- never returns a record that
was not written. It needs a nightly toolchain and `cargo install
cargo-fuzz`; `FUZZ_TIME` sets the seconds per target, 60 by default, and
CI runs it on every push.

C/C++ interface
---------------
The code producing telemetry on a flight system is often C or C++, and a
library that code cannot call is one that does not get used where the
data is, so `tcslogc` presents `LogWrite` and `LogRead` to a C or C++
caller. The header wraps its declarations in `extern "C"` for C++, so
the same header and libraries serve both. For C++ alone the header also
has classes: `tcslog::LogWrite`, `tcslog::LogRead` and `tcslog::WriteCallbacks`,
named as in Rust, closing their handles themselves, and needing no
exceptions, RTTI, or heap. `make capi-test` runs its test,
`tcslogc/examples/wrapper.cpp`. It is a
separate crate because a C interface has to be built as a `cdylib` and a
`staticlib`, which a crate cannot be conditionally, and because the
`unsafe` an ABI needs is then confined to it: the library crate itself
contains none.

`make install` installs the headers and both libraries, as `libtcslogc`;
see *Installing* above. In this repository the libraries cargo builds
keep the crate's name, `libtcslogc`, which is what the tests and
examples here link.

The `1` in `libtcslogc.so.1` is the ABI's version, not the package's. It
is the whole number in `tcslogc/abi-version`, from which
`tcslogc/build.rs` sets the soname and the Makefile the installed
names, and it is bumped only when the ABI changes incompatibly: when a
function's signature or behaviour changes incompatibly, or one is
removed, or a struct or enum the header exposes changes its layout or
values. A program built against one ABI version is then never started
against another. Adding a function, or a status after the last, does
not bump it.

`tcslogc/include/tcslogc.h` is generated from `tcslogc/src/lib.rs` by
`cbindgen` and is not written by hand: `make header` regenerates it and
`make check` fails if it is out of date, the same arrangement
`tcslog/README.md` has with the library's doc comment. That needs a tool
`cargo` does not ship:

```sh
cargo install cbindgen
```

Every function returns a `TcslogStatus` and writes what the caller wanted
through an out-parameter, so no status can be confused with data. The
status numbers are ABI, and `docs/design.rst` specifies them along
with the rest of the interface.

A writer is given its callbacks when it is opened, in a
`TcslogCallbacks` that also carries the `void *ctx` handed back to each
of them, so two logs in one process can have different callbacks and
different contexts. On the Rust side that is the `WriteCallbacks` trait,
which a caller implements on whatever its callbacks need to reach.

```sh
./bin/run-capi-example          # as C
./bin/run-capi-example --cxx    # the same file as C++
```

Builds `tcslogc/examples/downlink.c` against the header, runs it
against a temporary directory, and shows what is left. The example
writes telemetry twice: once with a `send` callback that renames each
filled segment file out of the log's namespace, which is what a vehicle
does with telemetry it has downlinked, and once with no callback at all,
which is what a log looks like before a ground station comes into view.
It then reads back what remains.

`make capi-test` is the other half of that: it compiles
`tcslogc/examples/smoke.c` against the header, once as C and once as
C++, links the staticlib, and drives ten scenarios through the ABI -- a
round trip, the fixed format, a refused format tag, a record too large
for the buffer, a segment file deleted from the middle of the log, a
`send` callback that refuses, a cleared log, the resolution callback,
two writers with two contexts, and null arguments. `make test`
runs it, because it is the only test that would catch a header
describing the wrong argument order -- the Rust unit tests in `tcslogc`
call the same functions as Rust.

`make capi-memcheck` runs the same program, as C and as C++, under the address and
undefined-behaviour sanitizers, which is what checks the handles for
leaks and double frees: they are boxed in Rust and released from C, and
nothing else here would notice a close that leaked one. It is not part
of `make test`, needing a compiler that has the sanitizers.

Python 3 interface
------------------
`tcslog-py` is the `tcslog` Python 3 package: `LogWrite`, `LogRead`,
`WriteCallbacks` and the rest, named as in Rust, with each `LogError`
variant an exception class. It is pure Python over `ctypes`, calling the
C ABI's shared library, so it needs no compiler and nothing outside the
standard library:

`make install` installs it along with the C/C++ binding, into
`$(PREFIX)/lib/python3/site-packages`, a path with no Python minor
version in it, using `pip --target` on a copy of `tcslog-py`; `PYDIR`
overrides where it goes. Python searches there once told to, by
`PYTHONPATH` or by the `.pth` file a package installs. In a virtual
environment, `pip install ./tcslog-py` works too.

The package finds the library through `TCSLOG_LIB`, if set, then beside
the package, then as `libtcslogc.so.1` in the `lib/` of the tree it was
installed into, then on the loader's path (`LD_LIBRARY_PATH`), then in
this repository's `target/` directory.

```sh
./bin/run-python-example
```

Runs `tcslog-py/examples/downlink.py`, the Python counterpart of
`downlink.c`. `make python-test` runs the package's tests, which drive
it through the scenarios `smoke.c` drives the C/C++ binding through;
`make test` includes them.

The package is fully typed and ships `py.typed`, so a type checker reads
its annotations. `make check` holds it to `ruff check`, `ruff format`,
and `mypy --strict`, as it holds the crates to clippy and rustfmt.
`make install-tools` installs both; where it cannot, or to use other
versions, put them in a virtual environment and point `make` at them:

```sh
python3 -m venv ~/.venvs/tcslog-lint
~/.venvs/tcslog-lint/bin/pip install ruff mypy
make check RUFF=~/.venvs/tcslog-lint/bin/ruff MYPY=~/.venvs/tcslog-lint/bin/mypy
```

Documentation
-------------
`tcslog/README.md` is not written by hand. It is generated from the
library's own documentation in `tcslog/src/lib.rs`, so the two cannot
drift: `make readme` regenerates it and `make check` fails if it is out of
date. Edit the doc comment, not the README. The whole of it is generated,
so what the README says is also what docs.rs shows. That needs a tool
`cargo` does not ship:

```sh
cargo install cargo-rdme
```

There are also two documents under `docs/`, listed in
[its index](docs/index.html), and they are easy to confuse.

`docs/manual.rst` is the user guide: what the library does, how to call it,
and how it behaves. `make -C docs` renders it to
[`docs/manual.html`](docs/manual.html).

`docs/design.rst` is the specification, rendered to
[`docs/design.html`](docs/design.html). The sources were originally
generated from it as a Claude Code prompt, which is where its old name,
`docs/tcslog-prompt.rst`, came from, but it no longer generates anything;
it is read rather than run. Both documents are now maintained by hand, and
a change in behaviour belongs in both.

`docs/tcslog-prompt.rst` is a deprecated stub that records the rename and
nothing else ([`docs/tcslog-prompt.html`](docs/tcslog-prompt.html)).

Each package has the page crates.io or PyPI shows, made from its README:
[the `tcslog` crate](tcslog/index.html), from `tcslog/README.md`, and
[the `tcslog` Python package](tcslog-py/index.html), from
`tcslog-py/README.md`.

Making Changes
--------------
Changes were originally made from a single "master" Claude prompt. They
are now made directly, whether by hand or by using Claude.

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
  - `tcslog`, the operational code, under `/opt/tcs`: the headers
    `tcslogc.h` and `tcslogc.hpp`, `libtcslogc.so.1`, `libtcslogc.a`,
    `tcslogc.pc`, the `tcslog` Python 3 package and the documentation
    (0.6.0, which held `tcslog-gen` too, is on
    [GitHub](https://github.com/vomlehn/tcslog/releases/tag/v0.6.0)). Needs:
    - the C library and `libgcc_s`: the distribution; installed with it.
    - Python 3, for its Python package: the distribution; recommended, so
      installed unless weak dependencies are off.
  - `tcslog-gen`, a verification tool, and the examples: the
    `tcslog-gen` command, `tcslog-gen-links`, which links it into
    `/usr/local/bin`, and the examples of tcslog in Rust, C, C++ and Python
    (not yet published). Needs:
    - the C library and `libgcc_s`: the distribution; installed with it.
    - `tcslog`, for the examples: built with it; recommended, so installed
      unless weak dependencies are off.
    - Python 3, for the examples: the distribution; recommended, so
      installed unless weak dependencies are off.
- **deb:**
  - `tcslog`, the operational code, under `/opt/tcs`: the headers
    `tcslogc.h` and `tcslogc.hpp`, `libtcslogc.so.1`, `libtcslogc.a`,
    `tcslogc.pc`, the `tcslog` Python 3 package and the documentation
    (0.6.0, which held `tcslog-gen` too, is on
    [GitHub](https://github.com/vomlehn/tcslog/releases/tag/v0.6.0)). Needs:
    - `libc6` and `libgcc-s1`: the distribution; installed with it.
    - `python3`, for its Python package: the distribution; recommended,
      so installed unless recommends are off.
  - `tcslog-gen`, a verification tool, and the examples: the
    `tcslog-gen` command, `tcslog-gen-links`, which links it into
    `/usr/local/bin`, and the examples of tcslog in Rust, C, C++ and Python
    (not yet published). Needs:
    - `libc6` and `libgcc-s1`: the distribution; installed with it.
    - `tcslog`, for the examples: built with it; recommended, so installed
      unless recommends are off.
    - `python3`, for the examples: the distribution; recommended, so
      installed unless recommends are off.
- **PyPI:**
  - `tcslog`, the Python 3 interface to tcslog: `LogWrite`, `LogRead` and
    the rest, pure Python over `ctypes` (not yet published). Needs:
    - Python 3.8 or later: the system; not supplied.
    - `libtcslogc`, tcslog's C library: the `tcslog` rpm or deb, or
      tcslog's `make install`; not supplied by pip.
    - to build from source, setuptools 61 or later: PyPI; pip fetches it.

See also
--------
- [The tcslog manual](https://vomlehn.github.io/tcslog/docs/manual.html):
  what the library does, how to call it, and how it behaves.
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
