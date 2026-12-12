#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ $# -ge 1 ]]; then
  CEF_ROOT="$(realpath "$1")"
elif [[ -e "$ROOT/.cef151/current" ]]; then
  CEF_ROOT="$(realpath "$ROOT/.cef151/current")"
else
  echo "Usage: $0 /path/to/CEF-standard-distribution" >&2
  echo "Or first run: ./setup_cef151.sh" >&2
  exit 2
fi
BUILD="$ROOT/build"
STAGE="$ROOT/stage"
OUT="$BUILD/Release"

for required in \
  "$CEF_ROOT/CMakeLists.txt" \
  "$CEF_ROOT/cmake/FindCEF.cmake" \
  "$CEF_ROOT/include/cef_app.h" \
  "$CEF_ROOT/libcef_dll/CMakeLists.txt" \
  "$CEF_ROOT/Release/libcef.so" \
  "$CEF_ROOT/Resources/icudtl.dat" \
  "$CEF_ROOT/LICENSE.txt"; do
  if [[ ! -e "$required" ]]; then
    echo "Required CEF component is missing: $required" >&2
    exit 3
  fi
done

if [[ "$(uname -m)" != x86_64 ]]; then
  echo "The Chi Rho Studio CEF runtime requires Linux x86-64." >&2
  exit 3
fi
if ! grep -Fxq '#define CEF_VERSION "151.3.17+gf059e67+chromium-151.0.7922.138"' \
  "$CEF_ROOT/include/cef_version.h"; then
  echo "Use the pinned Linux x86-64 CEF SDK from setup_cef151.sh." >&2
  exit 3
fi
if [[ -e "$STAGE" || -L "$STAGE" ]]; then
  echo "Move the existing CEF runtime at $STAGE aside before rebuilding." >&2
  exit 3
fi
rm -rf -- "$BUILD"

echo "[CRS CEF] Configuring against $CEF_ROOT"
cmake -S "$ROOT" -B "$BUILD" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCEF_ROOT="$CEF_ROOT" \
  -DUSE_SANDBOX=ON \
  -DCMAKE_SUPPRESS_REGENERATION=ON

echo "[CRS CEF] Building..."
cmake --build "$BUILD" \
  --config Release \
  --target crs_cef_osr_helper \
  -j "$(nproc 2>/dev/null || echo 4)"

if [[ ! -x "$OUT/crs_cef_osr_helper" ]]; then
  echo "Build succeeded but expected helper was not found at:" >&2
  echo "  $OUT/crs_cef_osr_helper" >&2
  exit 4
fi

# CEF's COPY_FILES macros have already put libcef.so, icudtl.dat, .pak files,
# locales, and other runtime payload beside the executable in $OUT.
TEMP_STAGE="$(mktemp -d "$ROOT/.stage-linux.XXXXXXXX")"
trap 'rm -rf -- "$TEMP_STAGE"' EXIT
cp -a "$OUT/." "$TEMP_STAGE/"
cp -a "$CEF_ROOT/LICENSE.txt" "$TEMP_STAGE/LICENSE.txt"
python3 -E "$ROOT/../packaging/source_runtime.py" record-linux-build "$TEMP_STAGE"
mv -T --no-clobber "$TEMP_STAGE" "$STAGE"
if [[ -d "$TEMP_STAGE" ]]; then
  echo "A CEF runtime appeared at $STAGE during the build. It was preserved." >&2
  exit 5
fi
echo "Staged sandboxed CEF helper: $STAGE/crs_cef_osr_helper"
echo "Run as a regular user with user namespaces and seccomp available."
