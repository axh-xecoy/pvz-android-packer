#!/bin/sh
set -eu
cd /work
rev=f43437501d8cd8c0733327adaf87d818d86ce64b
curl -fLsS --retry 3 "https://codeload.github.com/JimVulkan/mali-panvk/tar.gz/$rev" -o source.tgz
echo "3b3d2fe26f9c66828904a17bc9ee3a19d332405aa106f426f7398a21c64521c6  source.tgz" | sha256sum -c -
mkdir src
tar -xzf source.tgz --strip-components=1 -C src
cd src
for patch in /work/*.patch; do
    git apply --check "$patch"
    git apply "$patch"
done
export PATH="/usr/lib/llvm-19/bin:$PATH"
export WAYLAND_SCANNER=/work/sysroot/usr/bin/wayland-scanner
export CC=clang-19 CXX=clang++-19
sh build-glibc.sh /work/cross.ini
cp dist/mali-panvk-glibc-27.0.0-devel.zip /out/driver.zip
sha256sum build-glibc/libvulkan_panfrost.so
