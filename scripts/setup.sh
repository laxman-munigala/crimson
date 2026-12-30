#!/usr/bin/env bash
# Install the pinned Blood compiler and build bin/bt. Everything stays inside this folder.
# Run it again after changing engine/. The other scripts set up what else they need.
set -euo pipefail
cd "$(dirname "$0")/.."

version=0.0.26
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64) build=linux-x86_64 sum=48d8559540831112ae35d5699db990eec5176566eee8e3ac29505fd34e62c1e6 ;;
  Linux-aarch64) build=linux-arm64 sum=5dfb7513c951b806aa32caf6c2bfedefd07e509571634624f5f27062ad219870 ;;
  Darwin-arm64) build=macos-arm64 sum=d057a989731a975d68da322a5cee546b72dff5a0553ae9a7df0bf3cdbe2bf028 ;;
  *) echo "error: Blood has no build for $(uname -s) $(uname -m); on Windows, use WSL" >&2; exit 1 ;;
esac
if [ "$(uname -s)" = Darwin ]; then how="xcode-select --install"; else how="sudo apt install clang curl  (on Ubuntu or Debian)"; fi
for tool in clang curl; do
  command -v "$tool" >/dev/null || { echo "error: $tool is needed. Install it with: $how" >&2; exit 1; }
done
found=$(clang --version | head -1)
major=$(echo "$found" | grep -oE 'version [0-9]+' | grep -oE '[0-9]+')
[ "${major:-0}" -ge 16 ] || { echo "error: clang 16 or newer is needed, but this is: $found" >&2; exit 1; }

if [ "$(.blood/blood --version 2>/dev/null | grep -oF "$version" | head -1)" != "$version" ]; then
  echo "Installing Blood $version"
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  file=blood-$version-$build.tar.gz
  curl -fsSL -o "$work/$file" "https://github.com/anomalyco/blood/releases/download/v$version/$file"
  if command -v sha256sum >/dev/null; then got=$(sha256sum "$work/$file"); else got=$(shasum -a 256 "$work/$file"); fi
  [ "${got%% *}" = "$sum" ] || { echo "error: $file does not match its published checksum" >&2; exit 1; }
  mkdir "$work/out"
  tar -xzf "$work/$file" -C "$work/out"
  top=$(dirname "$(find "$work/out" -name blood -type f | head -1)")
  rm -rf .blood
  mv "$top" .blood
fi

echo "Building bin/bt"
mkdir -p bin
(cd engine && ../.blood/blood build -o ../bin/bt)

echo "Ready. Try: scripts/backtest.sh examples/01-ema-cross-daily.json"
