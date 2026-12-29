#!/bin/sh
set -eu
mkdir -p arm-debs sysroot
cd arm-debs
echo "deb [arch=arm64,amd64] http://deb.debian.org/debian bookworm main" > /work/bookworm.list
get() { apt-get -o Dir::State::status=/dev/null -o APT::Architecture=arm64 -o APT::Architectures::=amd64 -o Dir::Etc::sourcelist=/work/bookworm.list -o Dir::Etc::sourceparts=- -o APT::Get::List-Cleanup=0 -o Acquire::Retries=3 "$@"; }
get update
get download libc6 libc6-dev linux-libc-dev libgcc-s1 libgcc-12-dev libstdc++-12-dev libstdc++6 libx11-xcb-dev libxcb1-dev libxcb-dri3-dev libxcb-present-dev libxcb-randr0-dev libxcb-shm0-dev libxcb-sync-dev libxcb-xfixes0-dev libxcb-shape0-dev libxrandr-dev libxshmfence-dev libwayland-dev libx11-dev libxext-dev libxrender-dev x11proto-dev libxau-dev libxdmcp-dev libdrm-dev libffi-dev libpthread-stubs0-dev libx11-6 libx11-xcb1 libxcb1 libxcb-dri3-0 libxcb-present0 libxcb-randr0 libxcb-shm0 libxcb-sync1 libxcb-xfixes0 libxcb-shape0 libxrandr2 libxshmfence1 libwayland-client0 libwayland-server0 libwayland-cursor0 libwayland-egl1 libxext6 libxrender1 libxau6 libxdmcp6 libffi8 libwayland-bin:amd64 libxcb-render0-dev libxcb-render0 libxcb-xkb-dev libxcb-xkb1 libxcb-dri2-0-dev libxcb-dri2-0 libxfixes-dev libxfixes3 libxcb-glx0-dev libxcb-glx0
for f in *.deb;do dpkg-deb -x "$f" ../sysroot;done
../sysroot/usr/bin/wayland-scanner --version
