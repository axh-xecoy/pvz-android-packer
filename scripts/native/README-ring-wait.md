# Client ring opt-in CPU hint: standalone verification

Only production change: `gladio/src/ring_buffer.c`. Public events, Android server,
shared headers/layout, protocol and cursor/status memory orders are unchanged.

- Default or any `PVZHE_RING_WAIT` other than exactly `hint`: original busyWait.
- `PVZHE_RING_WAIT=hint`: CPU hint (`yield` on ARM, `pause` on x86), then the existing
  100us sleep; no scheduler yield in the hint portion.
- `PVZHE_RING_SPIN`: decimal digits only, 1..65536, default 2048 for missing/invalid
  values (including signs, spaces, zero, overflow or out-of-range).
- Environment is read once using pthread_once at first RingBuffer_create. Set it
  before starting the process; changing it afterward intentionally has no effect.
- The hint counter saturates, never wraps back into spinning. EXIT checks retain
  their existing position and semantics.

## Compile on this Windows checkout (no APK)

```powershell
$cc = 'C:\DevKit\Android\ndk\24.0.8215888\toolchains\llvm\prebuilt\windows-x86_64\bin\aarch64-linux-android30-clang.cmd'
& $cc -std=gnu11 -O2 -Wall -Wextra -Werror -pthread -I gladio/include scripts/native/test-ring-wait.c gladio/src/ring_buffer.c -llog -o artifacts/test-ring-wait-arm64
```

For regular desktop Linux (glibc), link without Android log:

```sh
cc -std=gnu11 -O2 -Wall -Wextra -Werror -pthread -I gladio/include \
  scripts/native/test-ring-wait.c gladio/src/ring_buffer.c -o /tmp/test-ring-wait
```

## Suggested Android runtime commands (not executed by this agent)

Wait for the current private-resource A/B to finish before changing client mode.
The executable below is a separate native test, not the game client and not an APK.
Android API30+ is required by the chosen compile target.

```sh
adb push artifacts/test-ring-wait-arm64 /data/local/tmp/test-ring-wait
adb shell chmod 755 /data/local/tmp/test-ring-wait
adb shell 'unset PVZHE_RING_WAIT PVZHE_RING_SPIN; /data/local/tmp/test-ring-wait'
adb shell 'PVZHE_RING_WAIT=hint /data/local/tmp/test-ring-wait'
adb shell 'PVZHE_RING_WAIT=hint PVZHE_RING_SPIN=1 /data/local/tmp/test-ring-wait'
adb shell 'PVZHE_RING_WAIT=hint PVZHE_RING_SPIN=64 /data/local/tmp/test-ring-wait'
adb shell 'PVZHE_RING_WAIT=hint PVZHE_RING_SPIN=65536 /data/local/tmp/test-ring-wait'
adb shell 'PVZHE_RING_WAIT=hint PVZHE_RING_SPIN=0 /data/local/tmp/test-ring-wait'
adb shell 'PVZHE_RING_WAIT=hint PVZHE_RING_SPIN=65537 /data/local/tmp/test-ring-wait'
adb shell 'PVZHE_RING_WAIT=hint PVZHE_RING_SPIN=invalid /data/local/tmp/test-ring-wait'
adb shell 'PVZHE_RING_WAIT=other /data/local/tmp/test-ring-wait'
```

Every invocation is a fresh process. Expected output includes PASS for SPSC/wrap,
EXIT empty-read, EXIT full-write, then `PASS: all ring wait tests`; exit status 0.
This behavioral test does not expose the private parsed spin value, so invalid
value invocations test safe operation, not timing proof of the numeric fallback.
The executable prints requested environment, not an assertion of effective policy.

## Coverage and limitations

- Real RingBuffer implementation, inherited MAP_SHARED mapping across fork.
- 50,000 records with per-byte sequence-dependent validation; producer and consumer
  deliberately pause at different points to force empty/full waits.
- 97-byte records with initial cursor `UINT32_MAX-96`, so first commit is exactly
  zero; both uint32 wrap and physical ring boundary copying are exercised.
- EXIT while read blocked on empty and write blocked on full, child/parent watchdogs.
- Single logical producer and consumer only. No claim of MPMC safety.
- Function API only; existing RING_* macro zero-cursor commit bug is not changed.
- No separate virtual-address remapping, no create/memset race test, no futex test
  (this production change introduces no futex), no game/performance validation.
- Standalone Android ARM64 and x86_64 builds passed with NDK r24, API30 and
  `-Wall -Wextra -Werror`. Neither binary was executed here. No device was operated
  and no APK was built. WSL was unavailable, so no desktop Linux runtime test.

For actual client A/B, first finish resource-location A/B; hold resources/csmt
constant and compare legacy versus hint. Measure loading time, frame times and
absolute CPU/syscalls rather than only sample percentages. Rollback is simply
removing `PVZHE_RING_WAIT=hint` (and restarting the process).
