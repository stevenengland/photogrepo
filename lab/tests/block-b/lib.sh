# Evidence helpers: every command is echoed with a "$ " prefix, followed by its raw output and exit code.
x() { echo "\$ $*"; "$@" 2>&1 | sed 's/^/  /'; local rc=${PIPESTATUS[0]}; echo "  [rc=$rc]"; return $rc; }
xs() { echo "\$ $1"; bash -c "$1" 2>&1 | sed 's/^/  /'; local rc=${PIPESTATUS[0]}; echo "  [rc=$rc]"; return $rc; }
h() { echo; echo "### $*"; }
