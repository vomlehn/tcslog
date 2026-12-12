# Makefile for automated Rust project creation with Claude Code

# Run every recipe under bash with pipefail. Without it, the exit
# status of a pipeline is the status of its last stage, so a failing
# `cargo build ... | tee build.out` would report success and `make
# install` would happily install a stale binary.
SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c

# Portable command abstractions (override per-OS as needed)
RM      := rm -f
RMDIR   := rm -rf

# Extra flags for `cargo build`; `make release` sets it to --release.
RELEASE =

# The version, from the workspace's Cargo.toml, which every crate here
# and the packages take.
VERSION := $(shell sed -n 's/^version = "\(.*\)"/\1/p' Cargo.toml)
# The C ABI's version, which is not the package's: a whole number in
# tcslogc/abi-version, from which tcslogc/build.rs sets the shared
# library's soname, so that the soname and the installed names cannot
# disagree. Bump it only when the ABI changes incompatibly -- a
# function's signature or behaviour changed incompatibly or a function
# removed, or a struct or enum the header exposes changed in layout or
# values -- as build.rs says at more length.
ABI     := $(strip $(file < tcslogc/abi-version))
SONAME  := libtcslogc.so.$(ABI)

# Where `make install-files` puts everything: /opt/tcs, the tree the TCS
# packages share under FHS 3.0's /opt/<package>, so that one PATH entry
# and one loader directory serve them all. DESTDIR stages the install
# for packaging. A developer installing somewhere of their own sets
# PREFIX, such as PREFIX=$HOME.
PREFIX  ?= /opt/tcs
DESTDIR ?=
# Whether install-files also writes the hooks outside $(PREFIX) that make an
# installed /opt/tcs usable without being told where it is: the loader's
# directory in /etc/ld.so.conf.d, PATH and PKG_CONFIG_PATH in
# /etc/profile.d, and Python's path in a .pth file. Off unless asked
# for, so that an install touches nothing in /etc or /usr that its
# installer did not mean it to; `make stage` asks, the packages being
# where these belong. Each is named after this package, so no two TCS
# packages own the same file.
HOOKS   ?= 0
# Whether install-files strips what it installs; see it below.
STRIP   ?= 1
# tcs-helpers, the packaging scripts the TCS projects share: a checkout
# of https://github.com/vomlehn/tcs-helpers, beside this one unless
# TCS_HELPERS names another, used where it is rather than installed.
# Installing and packaging check it first: see the tcs-helpers target.
TCS_HELPERS ?= $(abspath $(CURDIR)/../tcs-helpers)
# The head pandoc includes in each page it makes, which tcs-helpers
# shares among the projects: table cells top-aligned.
PANDOC_HEAD = $(TCS_HELPERS)/pages/pandoc-head.html
TCS_HELPERS_REQUIRED := 0.20.0

BINDIR  := $(DESTDIR)$(PREFIX)/bin
SBINDIR := $(DESTDIR)$(PREFIX)/sbin
CHECKDIR := $(DESTDIR)$(PREFIX)/libexec/check
INCDIR  := $(DESTDIR)$(PREFIX)/include
LIBDIR  := $(DESTDIR)$(PREFIX)/lib
PCDIR   := $(LIBDIR)/pkgconfig
DOCDIR  := $(DESTDIR)$(PREFIX)/share/doc/tcslog
GEN_DOCDIR := $(DESTDIR)$(PREFIX)/share/doc/tcslog-gen
EXDIR   := $(DESTDIR)$(PREFIX)/share/examples/tcslog
# What install puts there: the header, for C and C++ alike, both
# libraries, so a consumer can link either
# statically or dynamically, and the documents a reader of the installed
# tree needs. Cargo names the libraries after the crate, libtcslogc;
# they are installed as libtcslogc, the name tcslogc/build.rs gives the
# shared one's soname.
CAPI_HEADERS := tcslogc/include/tcslogc.h
# The programs a person runs, in bin: tcslog-gen, a verification tool,
# which only the tcslog-gen package installs. They are also what
# tcslog-gen-links links into /usr/local/bin, written into it as it is
# installed, so that it never touches another TCS package's programs in
# the same bin.
PROGRAMS := tcslog-gen
# The packages, each installed by its install-<package>: see install-files.
PACKAGES := tcslog tcslog-gen
DOCS     := README.md LICENSE-APACHE LICENSE-MIT CHANGELOG.md \
	docs/manual.html docs/design.html docs/segment-file.svg docs/log-life.svg
EXAMPLES := tcslogc/examples/downlink.c tcslogc/examples/wrapper.cpp \
	tcslog-py/examples/downlink.py tcslog/examples/sample.rs
# The hooks HOOKS=1 installs name /opt/tcs, so they are refused with any
# other PREFIX rather than installed pointing at the wrong tree.
ifeq ($(HOOKS),1)
ifneq ($(PREFIX),/opt/tcs)
$(error HOOKS=1 installs files that name /opt/tcs; give PREFIX=/opt/tcs \
	or leave HOOKS unset)
endif
endif

# The Python 3 interpreter, for the package's tests and its install,
# and the linter and type checker `make check` holds the package to.
# Neither tool ships with Python; see README.md for installing them.
PYTHON := python3
RUFF   := ruff
MYPY   := mypy
# Where `make install-files` puts the Python 3 package: the same directory
# for every Python 3, so the path has no minor version in it to go
# stale when Python is upgraded. Python does not search it unless told
# to, by PYTHONPATH or by the .pth file HOOKS=1 installs.
PYDIR ?= $(PREFIX)/lib/python3/site-packages

# The C and C++ compilers for the binding's smoke test, and the warnings
# it is held to. -Werror because a warning in a 180-line test is a
# mistake in the test, not noise to scroll past. The test is one file in
# the common subset of the two languages; -x c++ is what makes a C++
# driver compile a file named .c as C++.
CC            := cc
CXX           := c++
CAPI_CFLAGS   := -Wall -Wextra -Werror -std=c11
CAPI_CXXFLAGS := -x c++ -Wall -Wextra -Werror -std=c++11
# The C++ interface's own test, held to -pedantic and built without
# exceptions or RTTI, which is what shows tcslogc.h's C++ section needs
# neither.
WRAPPER_CXXFLAGS := -Wall -Wextra -Werror -pedantic -std=c++11 \
	-fno-exceptions -fno-rtti
# What `make capi-memcheck` adds. -g so a report names lines rather
# than addresses, and no optimization so the frames are the real ones.
CAPI_SAN_FLAGS := -fsanitize=address,undefined -fno-omit-frame-pointer -g -O0
# Where cargo puts what it builds: target, or CARGO_TARGET_DIR where that
# is set, as portable-packages sets it for its container's build. The
# staticlib the smoke test links is in DEBUG_DIR; `make release` does not
# move it, because RELEASE reaches cargo and not this. What is installed
# is in RELEASE_DIR.
CARGO_OUT   := $(or $(CARGO_TARGET_DIR),target)
DEBUG_DIR   := $(CARGO_OUT)/debug
RELEASE_DIR := $(CARGO_OUT)/release

# Default target
.PHONY: all
all: build		## Build the project (default target)

# Display help. Every entry is the `##` comment on the target's own
# rule, so the list cannot drift from the set of targets that exist.
.PHONY: help
help:			## Show this help
	@echo "Makefile for Rust Project with Claude Code"
	@echo ""
	@echo "Usage:"
	@grep -hE '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) \
		| sed 's/:.*## /|/' \
		| awk -F'|' '{printf "  make %-15s - %s\n", $$1, $$2}'

# Build the project. The subshell groups the whole build so that one
# `tee` captures all of it.
.PHONY: build
build:	docs		## Build the Rust project
	echo "Building the project..."
	cargo build $(RELEASE)
	echo "[OK] Build complete"

.PHONY: docs
docs:
	$(MAKE) -C docs

# The top page, made from README.md: what the project's site gives at its
# top, which GitHub Pages serves from this directory.
index.html: README.md
	pandoc --standalone --shift-heading-level-by=-1 --toc --toc-depth=3 \
		--include-in-header=$(PANDOC_HEAD) \
		--metadata toc-title="Table of Contents" \
		--metadata pagetitle=tcslog README.md -o index.html

# The pages crates.io and PyPI show, each made from the package's README:
# the crate's, generated from its doc comment, and the Python package's
tcslog/index.html: tcslog/README.md
	pandoc --standalone --shift-heading-level-by=-1 --toc --toc-depth=3 \
		--include-in-header=$(PANDOC_HEAD) \
		--metadata toc-title="Table of Contents" \
		--metadata pagetitle="tcslog: the crate" tcslog/README.md \
		-o tcslog/index.html

tcslog-py/index.html: tcslog-py/README.md
	pandoc --standalone --shift-heading-level-by=-1 --toc --toc-depth=3 \
		--include-in-header=$(PANDOC_HEAD) \
		--metadata toc-title="Table of Contents" \
		--metadata pagetitle="tcslog: the Python package" \
		tcslog-py/README.md -o tcslog-py/index.html

# Every page committed beside its source: the top page, the packages'
# pages, and the documents.
.PHONY: html
html: index.html tcslog/index.html tcslog-py/index.html docs	## Build index.html and the HTML documents

# Run tests
.PHONY: test
test:			## Run all tests
	@echo "Running tests..."
	cargo test
	$(MAKE) -C test
	$(MAKE) capi-test
	$(MAKE) python-test
	@echo "[OK] Tests complete"

# Build and run the C binding's smoke test: tcslogc/examples/smoke.c
# compiled against the generated header and linked against the
# staticlib, which is what a C or C++ consumer does. The Rust unit tests
# in tcslogc call the same functions as Rust, so they would pass a
# header that described the wrong argument order; only this catches
# that.
#
# It is compiled and run twice, as C and as C++: a header whose
# `extern "C"` block or enum declarations a C++ compiler mishandles is
# as broken for a C++ caller as a wrong one is for everyone.
#
# Each log is written into a temporary directory that is removed
# afterwards whether the test passed or not.
.PHONY: capi-test
capi-test:		## Run the C binding's smoke test as C and as C++
	@echo "Running the C binding smoke test..."
	cargo build $(RELEASE) -p tcslogc
	tmp=$$(mktemp -d -t tcslog-capi.XXXXXXXXXX); \
	trap 'rm -rf "$$tmp"' EXIT; \
	mkdir $$tmp/c $$tmp/cxx; \
	$(CC) $(CAPI_CFLAGS) -o $$tmp/smoke-c tcslogc/examples/smoke.c \
		-I tcslogc/include -L $(DEBUG_DIR) -l:libtcslogc.a; \
	$(CXX) $(CAPI_CXXFLAGS) -o $$tmp/smoke-cxx tcslogc/examples/smoke.c \
		-I tcslogc/include -L $(DEBUG_DIR) -l:libtcslogc.a; \
	$(CXX) $(WRAPPER_CXXFLAGS) -o $$tmp/wrapper \
		tcslogc/examples/wrapper.cpp \
		-I tcslogc/include -L $(DEBUG_DIR) -l:libtcslogc.a; \
	mkdir $$tmp/wrap; \
	echo "-- as C"; $$tmp/smoke-c $$tmp/c; \
	echo "-- as C++"; $$tmp/smoke-cxx $$tmp/cxx; \
	echo "-- through the C++ classes"; $$tmp/wrapper $$tmp/wrap
	@echo "[OK] C/C++ binding smoke test passed"

# Run the Python 3 interface's tests, which drive tcslog-py through the
# scenarios smoke.c drives the C/C++ binding through. TCSLOG_LIB names
# the library cargo just built, so an installed copy elsewhere on the
# loader's path cannot stand in for it.
.PHONY: python-test
python-test:		## Run the Python 3 interface's tests
	@echo "Running the Python 3 interface tests..."
	cargo build $(RELEASE) -p tcslogc
	TCSLOG_LIB=$(abspath $(DEBUG_DIR))/libtcslogc.so \
		PYTHONPATH=$(abspath tcslog-py) \
		$(PYTHON) -m unittest discover -s tcslog-py/tests
	@echo "[OK] Python 3 interface tests passed"

# Run the smoke test, as C and as C++, under the address and
# undefined-behaviour sanitizers, which is what checks the handles for
# leaks and double frees: they are boxed on the Rust side and released
# from C, and nothing else here would notice if a close leaked one.
#
# The Rust staticlib is built without sanitizers, which is enough:
# LeakSanitizer intercepts the process's allocator, and Rust's default
# allocator on this platform is the system one, so a box leaked across
# the boundary is still reported. ASAN_OPTIONS asks for the leak check
# at exit, which is on by default on Linux and off elsewhere.
#
# Not part of `make test`: it needs a compiler with the sanitizers,
# which not every toolchain this builds on has.
.PHONY: capi-memcheck
capi-memcheck:		## Run the C/C++ smoke test under ASan and UBSan
	@echo "Running the C binding smoke test under sanitizers..."
	cargo build $(RELEASE) -p tcslogc
	tmp=$$(mktemp -d -t tcslog-capi-san.XXXXXXXXXX); \
	trap 'rm -rf "$$tmp"' EXIT; \
	mkdir $$tmp/c $$tmp/cxx; \
	$(CC) $(CAPI_CFLAGS) $(CAPI_SAN_FLAGS) -o $$tmp/smoke-c \
		tcslogc/examples/smoke.c \
		-I tcslogc/include -L $(DEBUG_DIR) -l:libtcslogc.a; \
	$(CXX) $(CAPI_CXXFLAGS) $(CAPI_SAN_FLAGS) -o $$tmp/smoke-cxx \
		tcslogc/examples/smoke.c \
		-I tcslogc/include -L $(DEBUG_DIR) -l:libtcslogc.a; \
	$(CXX) $(WRAPPER_CXXFLAGS) $(CAPI_SAN_FLAGS) -o $$tmp/wrapper \
		tcslogc/examples/wrapper.cpp \
		-I tcslogc/include -L $(DEBUG_DIR) -l:libtcslogc.a; \
	mkdir $$tmp/wrap; \
	export ASAN_OPTIONS=detect_leaks=1 UBSAN_OPTIONS=halt_on_error=1; \
	echo "-- as C"; $$tmp/smoke-c $$tmp/c; \
	echo "-- as C++"; $$tmp/smoke-cxx $$tmp/cxx; \
	echo "-- through the C++ classes"; $$tmp/wrapper $$tmp/wrap
	@echo "[OK] No leak or undefined behaviour reported"

# Regenerate tcslogc/include/tcslogc.h from tcslogc/src/lib.rs. Needs
# `cargo install cbindgen`, as `make check` does. cbindgen indents only
# with spaces, so unexpand turns its eight-column indents into tabs.
# cbindgen copies the doc comments as rustdoc wrote them, so
# rustdoc_to_doxygen.py rewrites their Arguments and Returns sections as
# the @param and @return commands a C reader's tools know. The C++
# interface is written by hand in tcslogc/cpp-section.inc, and
# add_cpp_section.py puts it at the end of the header, inside its include
# guard, so that tcslogc.h is the one header for C and C++.
.PHONY: header
header:			## Regenerate the C header from tcslogc/src/lib.rs
	cd tcslogc && cbindgen --config cbindgen.toml --crate tcslogc \
		--output include/tcslogc.h.tmp \
		&& unexpand --first-only -t 8 include/tcslogc.h.tmp \
		| $(PYTHON) -I rustdoc_to_doxygen.py \
		| $(PYTHON) -I add_cpp_section.py cpp-section.inc \
		> include/tcslogc.h \
		&& rm include/tcslogc.h.tmp
	@echo "[OK] tcslogc/include/tcslogc.h regenerated"

# The hooks HOOKS=1 installs, outside $(PREFIX). The .pth file goes
# where Debian's python3 looks; `make rpm` moves it to where the RPM's
# Python looks.
LDCONF  := $(DESTDIR)/etc/ld.so.conf.d/tcslog.conf
PROFILE := $(DESTDIR)/etc/profile.d/tcslog.sh
GEN_PROFILE := $(DESTDIR)/etc/profile.d/tcslog-gen.sh
PTH     := $(DESTDIR)/usr/lib/python3/dist-packages/tcslog.pth

# Stop, saying what to do, unless the tcs-helpers checkout is there and
# at least TCS_HELPERS_REQUIRED.
.PHONY: tcs-helpers
tcs-helpers:		## Check the tcs-helpers checkout
	@if [ ! -x "$(TCS_HELPERS)/bin/tcs-helpers" ]; then \
		echo "No tcs-helpers checkout at $(TCS_HELPERS): clone" \
			"https://github.com/vomlehn/tcs-helpers beside this" \
			"repository, or set TCS_HELPERS to where it is." >&2; \
		exit 1; \
	fi
	@"$(TCS_HELPERS)/bin/tcs-helpers" --require $(TCS_HELPERS_REQUIRED)

# Fail where the Rust this would be built with is not the newest stable:
# see "The newest stable Rust" in tcs-helpers' README. rust-toolchain.toml
# keeps the build on the stable channel; this notices a newer release.
.PHONY: rust-current
rust-current: tcs-helpers	## Fail unless Rust is the newest stable
	"$(TCS_HELPERS)/bin/rust-current"

# Install the tools building, testing, checking, documenting and packaging
# this project need, with the system's own package manager, under sudo:
# see bin/install-tools, which a container can run as root too. DRY_RUN=1
# shows the commands and runs none; PACKAGING=0 leaves out what only make
# packages and make lint-packages need.
.PHONY: install-tools
install-tools:		## Install the tools building this needs
	TCS_HELPERS=$(TCS_HELPERS) bin/install-tools \
		$(if $(filter 1,$(DRY_RUN)),--dry-run) \
		$(if $(filter 0,$(PACKAGING)),--no-packaging)

# Copy everything into place under $(DESTDIR)$(PREFIX): what `make
# install` once did, kept for development and for `make stage`, which
# cuts the packages from it; `make install` installs the packages. Two
# packages, because a package with operational code holds nothing else:
# tcslog, the operational code, and tcslog-gen, the verification tool and
# the examples. install-tcslog and install-tcslog-gen install one each,
# and are the whole account of which file is in which.
#
# What is copied is built for release: into tcslog-gen, tcslog-gen and the
# examples; into tcslog, the headers in include; the shared library under its soname, with its
# development name linked to it, and the static one; a pkg-config file
# naming the real prefix; the Python 3 package; and the documents and
# examples. The Rust library is not installed, a Rust program taking it
# through cargo. An example that starts with "#!" is a script to run, so
# it is installed executable and the rest are not.
#
# Under STRIP=1, the default, what is installed is stripped as it is
# installed: the program and the shared library of every symbol nothing
# links against, and the static library of its debugging information
# alone, since a program linking it still needs its symbols. That takes
# the packages, which are cut from an install, from tens of megabytes to
# a few. STRIP=0 keeps everything as cargo built it, for a debugger.
#
# The Python package goes in with pip, so that it has the metadata pip
# and importlib.metadata read, but from a copy of tcslog-py made for
# the purpose: pip builds in the directory it is given, and a build left
# in the source tree by `sudo make install-files` would be root's. --no-index
# keeps it off the network, and --target puts it in $(PYDIR) whatever
# Python the build machine has. The direct_url.json pip writes would name
# that copy, which is gone by then, so it is removed.
#
# THIRD-PARTY-NOTICES, which tcs-helpers' third-party-notices.py writes,
# lists the crates compiled into the programs and the library, with the
# licence notices each requires to go with every copy.
.PHONY: install-files
install-files: $(addprefix install-,$(PACKAGES)) ## Build, strip, copy under PREFIX

# The operational code: the library, its headers, pkg-config file and
# Python package, and the documents. The header installed is the one
# committed, which make check holds to its sources: regenerating it here
# would need cbindgen wherever packages are built, the Ubuntu 22.04
# container of portable-packages included, and would install whatever
# that cbindgen wrote rather than what was checked.
.PHONY: install-tcslog
install-tcslog: docs tcs-helpers
	@echo "Installing tcslog $(VERSION) to $(DESTDIR)$(PREFIX)..."
	cargo build --release -p tcslogc
	install -D -m 644 -t $(INCDIR) $(CAPI_HEADERS)
	install -D -m 644 $(RELEASE_DIR)/libtcslogc.so $(LIBDIR)/$(SONAME)
	ln -sf $(SONAME) $(LIBDIR)/libtcslogc.so
	install -D -m 644 $(RELEASE_DIR)/libtcslogc.a $(LIBDIR)/libtcslogc.a
	if [ "$(STRIP)" = 1 ]; then \
		strip --strip-unneeded $(LIBDIR)/$(SONAME); \
		strip --strip-debug $(LIBDIR)/libtcslogc.a; \
	fi
	install -d $(PCDIR)
	sed -e 's|@PREFIX@|$(PREFIX)|' -e 's|@VERSION@|$(VERSION)|' \
		packaging/tcslogc.pc.in > $(PCDIR)/tcslogc.pc
	chmod 644 $(PCDIR)/tcslogc.pc
	tmp=$$(mktemp -d -t tcslog-py.XXXXXXXXXX); \
	trap 'rm -rf "$$tmp"' EXIT; \
	cp -R tcslog-py/pyproject.toml tcslog-py/tcslog $$tmp/; \
	$(RMDIR) $$tmp/tcslog/__pycache__; \
	$(PYTHON) -m pip install --quiet --no-deps --no-build-isolation \
		--no-index --no-cache-dir --no-compile --upgrade \
		--root-user-action=ignore \
		--target $(DESTDIR)$(PYDIR) $$tmp
	dist=$(DESTDIR)$(PYDIR)/tcslog-$(VERSION).dist-info; \
	$(RM) $$dist/direct_url.json; \
	sed -i '/^tcslog-[^/]*\.dist-info\/direct_url\.json,/d' $$dist/RECORD
	install -D -m 644 -t $(DOCDIR) $(DOCS)
	$(THIRD_PARTY_NOTICES) . $(DOCDIR)/THIRD-PARTY-NOTICES tcslog \
		tcslogc
	if [ "$(HOOKS)" = 1 ]; then \
		install -D -m 644 packaging/hooks/tcslog.conf $(LDCONF); \
		install -D -m 644 packaging/hooks/tcslog.sh $(PROFILE); \
		install -D -m 644 packaging/hooks/tcslog.pth $(PTH); \
	fi
	@echo "[OK] Installed under $(DESTDIR)$(PREFIX)"
	@# Staged with DESTDIR, the path is not this machine's to check.
	@if [ -z "$(DESTDIR)" ] && ! $(PYTHON) -c \
		'import sys; sys.exit("$(PYDIR)" not in sys.path)'; then \
		echo "     $(PYDIR) is not on Python's path;" \
			"add it to PYTHONPATH"; \
	fi
	@echo "     Compile against it with:"
	@echo "       cc  prog.c   \$$(pkg-config --cflags --libs tcslogc)"
	@echo "       c++ prog.cpp \$$(pkg-config --cflags --libs tcslogc)"
	@echo "     with PKG_CONFIG_PATH=$(PREFIX)/lib/pkgconfig, and from"
	@echo "     Python 3 with:"
	@echo "       import tcslog"

# The verification tool and the examples: tcslog-gen, which makes chains
# of log files to test with, and the programs that show each interface.
.PHONY: install-tcslog-gen
install-tcslog-gen: tcs-helpers
	@echo "Installing tcslog-gen $(VERSION) to $(DESTDIR)$(PREFIX)..."
	cargo build --release -p tcslog-gen
	install -D -m 755 -t $(BINDIR) $(addprefix $(RELEASE_DIR)/,$(PROGRAMS))
	if [ "$(STRIP)" = 1 ]; then \
		strip --strip-unneeded $(addprefix $(BINDIR)/,$(PROGRAMS)); \
	fi
	install -d $(SBINDIR)
	sed -e 's|@PACKAGE@|tcslog-gen|g' -e 's|@PREFIX@|$(PREFIX)|g' \
		-e 's|@PROGRAMS@|$(PROGRAMS)|g' \
		$(TCS_HELPERS)/packaging/links.sh.in \
		> $(SBINDIR)/tcslog-gen-links
	chmod 755 $(SBINDIR)/tcslog-gen-links
	$(MAKE_CHECK) tcslog-gen $(PREFIX) "$(PROGRAMS)" \
		packaging/check/tcslog-gen.sh $(CHECKDIR)/tcslog-gen
	install -D -m 644 -t $(GEN_DOCDIR) LICENSE-APACHE LICENSE-MIT
	$(THIRD_PARTY_NOTICES) . $(GEN_DOCDIR)/THIRD-PARTY-NOTICES \
		tcslog-gen tcslog-gen
	for f in $(EXAMPLES); do \
		mode=644; \
		[ "$$(head -c 2 $$f)" != '#!' ] || mode=755; \
		install -D -m $$mode -t $(EXDIR) $$f; \
	done
	if [ "$(HOOKS)" = 1 ]; then \
		install -D -m 644 packaging/hooks/tcslog-gen.sh $(GEN_PROFILE); \
	fi

# Removes what install-files put there, honouring the same variables,
# HOOKS included. Nothing else in those directories is touched.
#
# The links `make links` made in $(LINKDIR) go first, while the script
# that knows which they are is still there, so that nothing is left
# pointing at programs that are gone. A failure there, such as a
# LINKDIR that does not exist, stops nothing.
.PHONY: uninstall-files
uninstall-files:	## Remove what install-files put under PREFIX
	@echo "Removing tcslog and tcslog-gen from $(DESTDIR)$(PREFIX)..."
	-$(SBINDIR)/tcslog-gen-links --remove --dir $(LINKDIR)
	$(RM) $(addprefix $(BINDIR)/,$(PROGRAMS)) $(SBINDIR)/tcslog-gen-links \
		$(CHECKDIR)/tcslog-gen
	$(RM) $(INCDIR)/tcslogc.h
	$(RM) $(LIBDIR)/$(SONAME) $(LIBDIR)/libtcslogc.so \
		$(LIBDIR)/libtcslogc.a $(PCDIR)/tcslogc.pc
	$(RMDIR) $(DESTDIR)$(PYDIR)/tcslog \
		$(DESTDIR)$(PYDIR)/tcslog-$(VERSION).dist-info
	$(RMDIR) $(DOCDIR) $(GEN_DOCDIR) $(EXDIR)
	if [ "$(HOOKS)" = 1 ]; then \
		$(RM) $(LDCONF) $(PROFILE) $(GEN_PROFILE) $(PTH); \
	fi
	@echo "[OK] Uninstalled from $(DESTDIR)$(PREFIX)"

# Where `make links` links the installed programs, and from where
# uninstall-files removes them: see tcs-helpers' packaging.mk.
LINKDIR ?= /usr/local/bin

# The packaging targets -- install, uninstall, stage, deb, rpm, packages,
# lint-packages, links and unlinks -- are tcs-helpers' packaging.mk's,
# shared by the TCS projects; see it for what each does. This repository
# has two packages, tcslog and tcslog-gen, each staged by its own
# install-<package> and built from packaging/deb/<package> and
# packaging/rpm/<package>.spec; tcslog's is also given the library's ABI
# version. Without a tcs-helpers checkout new enough to have
# install-packages.sh, which came with the install target in 0.4.0, there
# is nothing to include that has every target here, and the targets stop
# as the tcs-helpers target says.
STAGE_TARGET  = install-$$package
RPM_DEFINES   = --define "tcs_abi $(ABI)"
LINT_SCRIPTS := bin/make-releases
ifneq ($(wildcard $(TCS_HELPERS)/packaging/install-packages.sh),)
include $(TCS_HELPERS)/packaging/packaging.mk
else
.PHONY: install
install: tcs-helpers
.PHONY: uninstall
uninstall: tcs-helpers
.PHONY: stage
stage: tcs-helpers
.PHONY: deb
deb: tcs-helpers
.PHONY: rpm
rpm: tcs-helpers
.PHONY: packages
packages: tcs-helpers
.PHONY: portable-packages
portable-packages: tcs-helpers
.PHONY: lint-packages
lint-packages: tcs-helpers
.PHONY: links
links: tcs-helpers
.PHONY: unlinks
unlinks: tcs-helpers
.PHONY: check-stage
check-stage: tcs-helpers
.PHONY: check-installed
check-installed: tcs-helpers
endif

# Clean build artifacts
.PHONY: clean
clean:			## Remove build artifacts
	@echo "Cleaning build artifacts..."
	-cargo clean
	$(RM) build.out
	$(RMDIR) build
	$(RMDIR) tcslog-py/tcslog/__pycache__ tcslog-py/tests/__pycache__
	$(MAKE) -C docs clean
	@echo "[OK] Clean complete"

# Clean everything including generated source
.PHONY: distclean
distclean: clean	## Remove build artifacts and all generated files
	@echo "Removing all generated files..."
	$(RM) Cargo.lock
	$(RMDIR) target
	$(MAKE) -C docs distclean
	@echo "[OK] Project reset"

# Check code quality
# The library's README is generated from its own documentation, so
# checking it is checking that the two have not drifted. Intralinks are
# stripped rather than resolved: resolving them wants a pinned nightly,
# and `SegId` reads as well as a link to it in a README.
.PHONY: check
check:			## Run cargo check, clippy, fmt, ruff, mypy, and more
	@$(MAKE) --no-print-directory rust-current
	@echo "Running cargo check..."
	cargo check --all-targets
	# The read-only configuration, which nothing else here builds: the
	# scenario suite reaches it only through tcslog-tools, so a `write`
	# item exported without its cfg compiled fine until that suite ran.
	cargo check -p tcslog --no-default-features
	cargo clippy --all-targets -- -D warnings
	cargo fmt -- --check
	# The fuzz crate is outside the workspace, so the two lines above do
	# not reach it. Checked on stable; only running it needs nightly.
	cargo fmt --manifest-path fuzz/Cargo.toml -- --check
	cargo clippy --manifest-path fuzz/Cargo.toml --all-targets \
		-- -D warnings
	cargo rdme --check -w tcslog --intralinks-strip-links
	@echo "Checking the C header is current..."
	cd tcslogc && cbindgen --config cbindgen.toml --crate tcslogc \
		--output /dev/stdout 2>/dev/null \
		| unexpand --first-only -t 8 \
		| $(PYTHON) -I rustdoc_to_doxygen.py \
		| $(PYTHON) -I add_cpp_section.py cpp-section.inc \
		| diff -u include/tcslogc.h - \
		|| { echo "tcslogc/include/tcslogc.h is out of date;" \
			"run 'make header'" 1>&2; \
		     exit 1; }
	@echo "Checking the Python 3 package..."
	cd tcslog-py && $(RUFF) check . && $(RUFF) format --check . && $(MYPY) .
	@echo "Checking the Python package version matches the crates..."
	py=$$(sed -n 's/^version = "\(.*\)"/\1/p' tcslog-py/pyproject.toml); \
	[ "$(VERSION)" = "$$py" ] \
		|| { echo "tcslog-py/pyproject.toml is $$py," \
			"the crates $(VERSION)" 1>&2; \
		     exit 1; }
	@echo "Checking the Python package loads the installed soname..."
	grep -q '^_INSTALLED_NAME = "$(SONAME)"$$' \
		tcslog-py/tcslog/__init__.py \
		|| { echo "tcslog-py/tcslog/__init__.py: _INSTALLED_NAME" \
			"is not \"$(SONAME)\"" 1>&2; \
		     exit 1; }
	$(MAKE) --no-print-directory operational-names
	$(MAKE) --no-print-directory release-set

# Fail where operational code -- tcslog and tcslogc, which fly, and the
# Python package -- is built from or imports code with a non-operational
# name, a name with a hyphen or an underscore after tcs or tcslog, such as
# tcslog-gen's or tcslog-tools', or where categories.toml leaves a
# directory out of every category or disagrees with a name. The rules, and
# the check, are tcs-helpers' operational-names, which every TCS project
# runs; its README says more.
.PHONY: operational-names
operational-names: tcs-helpers	## Check names and code categories
	$(TCS_HELPERS)/bin/operational-names \
		--pyproject tcslog-py/pyproject.toml

# Fail where a TCS deliverable this is built from -- a crate on crates.io
# or a Python distribution -- is at another version than the release
# set's, or taken from a checkout of another project rather than from
# crates.io. The set, and the check, are tcs-helpers' release-set: see
# "The release set" in its README.
.PHONY: release-set
release-set: tcs-helpers	## Check deliverables are the release set's
	"$(TCS_HELPERS)/bin/release-set"

# Have git run tcs-helpers' pre-commit hook in this checkout, which checks
# the names when a commit changes a dependency, and remakes the page of each
# document a commit changes and adds it to the commit.
.PHONY: hooks
hooks: tcs-helpers		## Have git run tcs-helpers' pre-commit hook
	git config core.hooksPath "$(TCS_HELPERS)/githooks"

# Fuzz the reader: each target in fuzz/ for FUZZ_TIME seconds, starting
# from and adding to the corpus under fuzz/corpus. Needs a nightly
# toolchain and `cargo install cargo-fuzz`. Not part of `make test`,
# being open-ended: a failure leaves the input that caused it under
# fuzz/artifacts, which `cargo +nightly fuzz run <target> <file>`
# replays. See docs/design.rst, "Fuzzing". FUZZ_FLAGS goes to
# `cargo fuzz run`: CI names the target there, since the prebuilt
# cargo-fuzz it installs is a musl binary and defaults to building for
# musl, where the sanitizer cannot run.
FUZZ_TIME    := 60
FUZZ_TARGETS := damaged_log arbitrary_files
FUZZ_FLAGS   :=
.PHONY: fuzz
fuzz:			## Fuzz each target for FUZZ_TIME seconds (nightly)
	cd fuzz && for t in $(FUZZ_TARGETS); do \
		cargo +nightly fuzz run $(FUZZ_FLAGS) $$t -- \
			-max_total_time=$(FUZZ_TIME) -max_len=8192 \
			|| exit 1; \
	done
	@echo "[OK] No fuzz target failed in $(FUZZ_TIME)s each"

# Type-check the whole workspace for a platform other than the one
# building it, which is what keeps a Unix-only construct from creeping
# back in: design.rst asks for code that works beyond Linux. Not part
# of `make check`, needing `rustup target add $(CROSS_TARGET)` first.
CROSS_TARGET := x86_64-pc-windows-gnu
.PHONY: cross-check
cross-check:		## Type-check the workspace for CROSS_TARGET (Windows)
	cargo check --workspace --all-targets --target $(CROSS_TARGET)
	@echo "[OK] The workspace type-checks for $(CROSS_TARGET)"

# Regenerate the library's README from tcslog/src/lib.rs. Needs
# `cargo install cargo-rdme`, as `make check` does.
.PHONY: readme
readme:			## Regenerate tcslog/README.md from the library docs
	cargo rdme -w tcslog --intralinks-strip-links
	@echo "[OK] tcslog/README.md regenerated"

# Format code
.PHONY: format
format:			## Format the code with cargo fmt and ruff
	cargo fmt
	cd tcslog-py && $(RUFF) format .

# Create release build. Reuses `build` so there is one build path.
.PHONY: release
release: test		## Build with optimizations into target/release
	@echo "Creating release build..."
	$(MAKE) build RELEASE=--release
	@echo "[OK] Release binaries are in target/release/"
