#!/system/bin/sh
# Run as the com.winlator UID with that application's X server already up.
# This script deliberately never points Wine at the production prefix or game files.
set -eu
R=/data/data/com.winlator/files/rootfs
LAB=/data/data/com.winlator/files/fex-smoke
H=$LAB/noble
MODE=${1:-}
case "$MODE" in box-ddraw|fex-cmd|fex-ddraw|fex-list) ;; *) echo 'usage: box-ddraw | fex-cmd | fex-ddraw | fex-list' >&2; exit 2;; esac
export USER=winlator DISPLAY=:0
export ANDROID_SYSVSHM_SERVER="$R/tmp/.sysvshm/SM0"
glibc_libs="$R/usr/lib:$R/lib"
export WINE_D3D_CONFIG=csmt=0
export WINEDLLOVERRIDES='mscoree,mshtml=;ddraw,wined3d=b'
export WINEDEBUG="${WINEDEBUG:--all}"
export PATH="$R/usr/local/bin:$R/usr/bin:/system/bin"

case "$MODE" in
  box-ddraw)
    export HOME="$LAB/box-home" TMPDIR="$LAB/box-tmp" WINEPREFIX="$LAB/box-prefix"
    export WINELOADER="$R/opt/wine/bin/wine" WINESERVER="$R/opt/wine/bin/wineserver"
    export WINEDLLPATH="$R/opt/wine/lib/wine" BOX64_LD_LIBRARY_PATH="$R/lib/x86_64-linux-gnu"
    export WINEESYNC=1 BOX64_DYNAREC_DIRTY=2 PVZHE_RING_WAIT=hint PVZHE_RING_SPIN=65536 PVZHE_ASYNC_FLUSH=1
    mkdir -p "$HOME" "$TMPDIR" "$WINEPREFIX"
    export LD_LIBRARY_PATH="$glibc_libs"
    exec "$R/usr/local/bin/box64" "$WINELOADER" "$LAB/ddraw7-smoke.exe"
    ;;
  *)
    export HOME="$LAB/fex-home" TMPDIR="$LAB/fex-tmp" WINEPREFIX="$LAB/fex-prefix"
    if [ "${PVZ_FEX_APP_DOMAIN:-0}" = 1 ]; then
      export WINEPREFIX="$LAB/fex-app-prefix"
      if [ -f "$LAB/target-ddraw" ]; then MODE=fex-ddraw; fi
    fi
    export WINEDLLPATH="$H/usr/lib/wine"
    export HODLL=libwow64fex.dll
    export WINELOADER="$H/usr/lib/wine/aarch64-unix/wine" WINESERVER="$H/usr/bin/wineserver"
    mkdir -p "$HOME" "$TMPDIR" "$WINEPREFIX"
    export LD_LIBRARY_PATH="$H/usr/lib/wine/aarch64-unix:$H/usr/lib/aarch64-linux-gnu:$glibc_libs"
    if [ "$MODE" = fex-list ]; then
      "$R/ld.so" --list "$H/usr/lib/wine/aarch64-unix/wine"
      "$R/ld.so" --list "$H/usr/bin/wineserver"
      for lib in ntdll opengl32 winex11; do
        echo "--- $lib.so ---"
        "$R/ld.so" --list "$H/usr/lib/wine/aarch64-unix/$lib.so"
      done
      exit 0
    fi
    export LD_PRELOAD="$LAB/wine-socket-dir.so"
    if [ "$MODE" = fex-cmd ]; then
      exec "$WINELOADER" 'C:\windows\syswow64\cmd.exe' /c echo FEX32_OK
    fi
    "$WINELOADER" 'C:\windows\system32\reg.exe' add 'HKCU\Software\Wine\X11 Driver' /v UseEGL /d N /f
    export WINEDEBUG="${WINEDEBUG},+wgl"
    exec "$WINELOADER" "$LAB/ddraw7-smoke.exe"
    ;;
esac
