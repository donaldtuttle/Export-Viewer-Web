#!/bin/sh
# Rebuild the mobile decoder from unmodified libjpeg-turbo.
# Tested on Linux with Zig 0.13.0, CMake 3.31.6, make, curl and sha256sum.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
version=3.2.2
src=libjpeg-turbo-$version
curl -fsSL "https://github.com/libjpeg-turbo/libjpeg-turbo/releases/download/$version/$src.tar.gz" -o source.tar.gz
echo '6d47c2b56790451c118a7a5d6a905c7a0f0ca51ba7adeaf5321f576d95ed385a  source.tar.gz' | sha256sum -c -
tar xzf source.tar.gz
for cmd in cc ar ranlib; do
  args=
  if [ "$cmd" = cc ]; then args='-target wasm32-wasi'; fi
  printf '#!/bin/sh\nexec zig %s %s "$@"\n' "$cmd" "$args" > "zig$cmd"
  chmod +x "zig$cmd"
done
cat > toolchain.cmake <<CONFIG
set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR wasm32)
set(CMAKE_C_COMPILER "$PWD/zigcc")
set(CMAKE_AR "$PWD/zigar")
set(CMAKE_RANLIB "$PWD/zigranlib")
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)
CONFIG
cmake -S "$src" -B build -DCMAKE_TOOLCHAIN_FILE="$PWD/toolchain.cmake" \
  -DENABLE_SHARED=OFF -DENABLE_STATIC=ON -DWITH_SIMD=OFF -DWITH_TURBOJPEG=OFF \
  -DWITH_TOOLS=OFF -DWITH_TESTS=OFF -DCMAKE_BUILD_TYPE=MinSizeRel
cmake --build build --target jpeg-static -j4
./zigcc -Oz -mexec-model=reactor -Wl,--export=malloc -Wl,--export=decode \
  -Wl,--max-memory=0x6000000 -Wl,--strip-all -Ibuild -I"$src/src" \
  "$root/tools/jpeg-preview.c" build/libjpeg.a -o jpeg-preview.wasm
install -m 644 jpeg-preview.wasm "$root/jpeg-preview.wasm"
