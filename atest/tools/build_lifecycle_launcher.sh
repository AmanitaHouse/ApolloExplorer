#!/usr/bin/env bash
# Rebuild ae_lifecycle_launcher with ApolloCrossDev (handle-ownership fix).
set -euo pipefail
ATEST="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ATEST/native/ae_lifecycle_launcher.c"
OUT="$ATEST/artifacts/ae_lifecycle_launcher"
PREFIX=""
for p in \
  /home/ami/ApolloCrossDev/Compilers/GCC-6.50-Stable \
  /home/ami/ApolloCrossDev/Compilers/GCC-6.50-Dev \
  "${HOME}/ApolloCrossDev/Compilers/GCC-6.50-Stable"
do
  if [[ -x "$p/bin/m68k-amigaos-gcc" ]]; then
    PREFIX="$p"
    break
  fi
done
if [[ -z "$PREFIX" ]]; then
  echo "NO_CROSSDEV" >&2
  exit 3
fi
export PATH="$PREFIX/bin:$PATH"
mkdir -p "$ATEST/artifacts"
m68k-amigaos-gcc -noixemul -O2 -m68040 -fomit-frame-pointer "$SRC" -o "$OUT"
sha256sum "$OUT" | tee "${OUT}.sha256"
ls -la "$OUT"
echo "PREFIX=$PREFIX"
