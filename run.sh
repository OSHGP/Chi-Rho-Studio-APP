#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

check_python='import sys,sysconfig; sys.exit(not (sysconfig.get_platform() == "linux-x86_64" and sys.version_info >= (3, 12)))'
for python in .venv/bin/python python3 python3.12 python; do
    if command -v "$python" >/dev/null 2>&1 &&
        "$python" -I -c "$check_python" >/dev/null 2>&1; then
        if [[ "$python" == .venv/bin/python ]] && ! "$python" -I -c "import pip" >/dev/null 2>&1; then
            continue
        fi
        "$python" -E packaging/source_setup.py
        exec .venv/bin/python -E app.py "$@"
    fi
done

echo "Chi Rho Studio requires 64-bit Python 3.12 or newer on Linux." >&2
echo "Install Python with venv and pip and check docs/SOURCE_SETUP.md." >&2
exit 1
