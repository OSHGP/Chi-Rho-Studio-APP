#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Pinned comparison target:
# Official CEF "Current Stable Build (Preferred)" dated 2026-08-13.
CEF_VERSION="151.3.17+gf059e67+chromium-151.0.7922.138"
CEF_PLATFORM="linux64"
CEF_SHA256="5dc507373fb863a2fad9f73d3b5b8603b20c05c451cd1f15e54fe1fed09a7240"

CEF_HOME="$ROOT/.cef151"
ARCHIVE_DIR="$CEF_HOME/archives"
EXTRACT_DIR="$CEF_HOME/extract"

TARBALL="cef_binary_${CEF_VERSION}_${CEF_PLATFORM}.tar.bz2"
EXTRACTED_NAME="${TARBALL%.tar.bz2}"

# '+' is valid in a URL path, but encode it to match the official CEF examples.
ENCODED_TARBALL="${TARBALL//+/%2B}"
BASE_URL="https://cef-builds.spotifycdn.com"
URL="$BASE_URL/$ENCODED_TARBALL"
SHA1_URL="$URL.sha1"

ARCHIVE="$ARCHIVE_DIR/$TARBALL"
SHA1_FILE="$ARCHIVE.sha1"
CEF_ROOT="$EXTRACT_DIR/$EXTRACTED_NAME"

mkdir -p "$ARCHIVE_DIR" "$EXTRACT_DIR"

echo "[CEF151] Version:  $CEF_VERSION"
echo "[CEF151] Platform: $CEF_PLATFORM"
echo "[CEF151] Local:    $CEF_HOME"
echo

if [[ ! -f "$ARCHIVE" ]]; then
  echo "[CEF151] Downloading standard binary distribution..."
  echo "  $URL"
  curl --fail --location --retry 3 --retry-delay 2 \
    --output "$ARCHIVE.part" "$URL"
  INPUT="$ARCHIVE.part"
else
  echo "[CEF151] Reusing downloaded archive:"
  echo "  $ARCHIVE"
  INPUT="$ARCHIVE"
fi

echo "[CEF151] Downloading official SHA-1..."
curl --fail --location --retry 3 --retry-delay 2 \
  --output "$SHA1_FILE" "$SHA1_URL"

EXPECTED="$(tr -d '[:space:]' < "$SHA1_FILE")"
ACTUAL="$(sha1sum "$INPUT" | awk '{print $1}')"

if [[ -z "$EXPECTED" || "$ACTUAL" != "$EXPECTED" ]]; then
  echo "[CEF151] SHA-1 verification FAILED" >&2
  echo "  expected: $EXPECTED" >&2
  echo "  actual:   $ACTUAL" >&2
  exit 10
fi

echo "[CEF151] SHA-1 verified: $ACTUAL"
if ! printf '%s  %s\n' "$CEF_SHA256" "$INPUT" | sha256sum -c -; then
  echo "[CEF151] SHA-256 mismatch. Move the failed SDK archive aside and retry." >&2
  exit 10
fi
if [[ "$INPUT" != "$ARCHIVE" ]]; then
  mv -- "$INPUT" "$ARCHIVE"
fi

if [[ ! -d "$CEF_ROOT" ]]; then
  echo "[CEF151] Extracting..."
  tar -xjf "$ARCHIVE" -C "$EXTRACT_DIR"
else
  echo "[CEF151] Reusing extracted SDK:"
  echo "  $CEF_ROOT"
fi

for required in \
  "$CEF_ROOT/CMakeLists.txt" \
  "$CEF_ROOT/cmake/FindCEF.cmake" \
  "$CEF_ROOT/include/cef_version.h" \
  "$CEF_ROOT/include/cef_app.h" \
  "$CEF_ROOT/libcef_dll/CMakeLists.txt" \
  "$CEF_ROOT/Release/libcef.so" \
  "$CEF_ROOT/Resources/icudtl.dat"; do
  if [[ ! -e "$required" ]]; then
    echo "[CEF151] Required SDK component missing:" >&2
    echo "  $required" >&2
    exit 11
  fi
done

ln -sfn "$CEF_ROOT" "$CEF_HOME/current"

echo
echo "[CEF151] Ready."
echo "CEF_ROOT:"
echo "  $CEF_ROOT"
echo
echo "Current symlink:"
echo "  $CEF_HOME/current"
echo
echo "Build next with:"
echo "  ./build_linux.sh ./.cef151/current"
