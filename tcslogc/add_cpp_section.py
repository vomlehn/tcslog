"""Put the C++ section into tcslogc.h, inside its include guard.

cbindgen writes the C declarations of tcslogc.h, under ``extern "C"``
where C++ includes them. The C++ interface -- classes that close their
handles themselves -- is written by hand, in cpp-section.inc, and this
filter puts it at the end of the header, before the include guard's
``#endif``, so that one header, tcslogc.h, serves C and C++ both.

Everything in cpp-section.inc from its ``#ifdef __cplusplus`` line on is
copied; the comment before it, which is for whoever edits the file, is
not.

usage: ... | python3 -I add_cpp_section.py cpp-section.inc > tcslogc.h
"""

import sys

GUARD_END = "#endif  /* TCSLOGC_H */"


def main() -> int:
    """Copies standard input to standard output with the section inserted.

    Returns:
        0, or 1 where the header has no include guard's end or the section
        no ``#ifdef __cplusplus``, each said on standard error.
    """
    header = sys.stdin.read().splitlines(keepends=True)
    with open(sys.argv[1], encoding="utf-8") as f:
        section = f.read().splitlines(keepends=True)
    starts = [i for i, line in enumerate(section)
              if line.strip() == "#ifdef __cplusplus"]
    ends = [i for i, line in enumerate(header)
            if line.rstrip("\n") == GUARD_END]
    if not starts or not ends:
        print("add_cpp_section.py: no include guard's end in the header, "
              "or no '#ifdef __cplusplus' in " + sys.argv[1], file=sys.stderr)
        return 1
    end = ends[-1]
    sys.stdout.writelines(header[:end])
    sys.stdout.writelines(section[starts[0]:])
    sys.stdout.write("\n")
    sys.stdout.writelines(header[end:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
