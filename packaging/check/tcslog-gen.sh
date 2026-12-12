# The tcslog-gen package's checks, which tcs-helpers' make-check.sh puts
# into its installation check, /opt/tcs/libexec/check/tcslog-gen: see
# check.sh.in there for the functions they call and $files.

mkdir "$files/logs"

# The test-log writer: its version, a chain of three records written, and
# its refusal of a record format it does not know.
check_tcslog_gen() {
	check_output tcslog-gen "--version" "tcslog-gen " --version
	check_output tcslog-gen "writes a chain of three records" "msg 3" \
		"$files/logs" log .seg -n 3
	check_refusal tcslog-gen "refuses an unknown record format" \
		'unknown kind "bogus"' -f bogus:1 "$files/logs" log .seg
}
