FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979
WORKDIR /work
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=3 install -y --no-install-recommends build-essential meson ninja-build glslang-tools pkg-config python3-mako python3-packaging python3-yaml python3-ply python3-pycparser llvm-19-dev libclang-19-dev clang-19 libclc-19-dev libclc-19 libllvmspirvlib-19-dev lld-19 ca-certificates git curl flex bison zlib1g-dev libexpat1-dev libdrm-dev libzstd-dev libelf-dev wayland-protocols libwayland-bin xz-utils zip unzip
COPY sysroot.sh cross.ini ./
RUN sh sysroot.sh
COPY *.patch ./
COPY build.sh ./
ENTRYPOINT ["sh", "/work/build.sh"]
