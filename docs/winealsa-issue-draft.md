# Downstream investigation of choppy playback after a five-minute pause

**Local notes only.** The Android results below come from a third-party wrapper. They do not establish that an unmodified Wine development build reproduces the symptom.

## Before filing at WineHQ

- Follow the [WineHQ reporting guidelines](https://gitlab.winehq.org/wine/wine/-/wikis/Bugs). Check [Bugzilla](https://bugs.winehq.org/), [Known Issues](https://gitlab.winehq.org/wine/wine/-/wikis/Known-Issues) and [AppDB](https://appdb.winehq.org/) for duplicates. The Bugzilla search is still pending.
- Reproduce with the latest unmodified development Wine, a fresh prefix, default settings and no third-party wrapper. Record the actual audio backend. If ALSA requires a separate configuration, distinguish that run from the default one.
- Write a short English report about one symptom. Name the reproducing application and version in the summary. Include the exact Wine build, OS, architecture, audio hardware and driver, steps, expected and observed results. Attach the complete terminal output as a text file after checking for private information. Link the official download if available.
- The local workaround and test code were generated with LLM assistance. Do not submit that code to WineHQ. See the [Developer FAQ](https://gitlab.winehq.org/wine/wine/-/wikis/Developer-FAQ) and [Clean Room Guidelines](https://gitlab.winehq.org/wine/wine/-/wikis/Clean-Room-Guidelines).

## Observed on Android

In Plants vs. Zombies Hybrid Edition 3.20.1, playback became choppy after returning to the fog survival seed selection screen following five minutes on the home screen. The same session resumed and the interface remained responsive. The continuous 48 kHz stream dropped from about 100 to 64 batches of 480 frames per second.

## Scope

Observed with Wine 10.10-based x86_64 Unix ALSA driver, a PE32 game under WoW64, Box64 and an Android ALSA bridge. The application suspends the guest processes with SIGSTOP and resumes them with SIGCONT. Its monotonic clock keeps advancing. A stock Linux end-to-end reproduction and a PE64 application test are still outstanding.

The same narrowing appears in [Wine 10.10](https://github.com/wine-mirror/wine/blob/wine-10.10/dlls/winealsa.drv/alsa.c#L1634-L1664) and [the inspected development source](https://github.com/wine-mirror/wine/blob/5a66c3e86945710eba479f35374e317de3bb853a/dlls/winealsa.drv/alsa.c#L1519-L1548) in `alsa_timer_loop`.

## Proposed reproduction on stock Wine

1. Run a continuous 48 kHz render stream with the default configuration. Record which audio backend actually loaded and the callback cadence. Repeat separately with ALSA if necessary.
2. Suspend the client process that owns the stream for 300 seconds, keeping the host awake. Resume that process without reopening the stream.
3. Compare the first computed delay and subsequent callback cadence with a shorter pause, for example 125 seconds. Log the 64-bit deadline error before conversion, the narrowed adjustment and the next delay.

## Isolated arithmetic reproduction

With a QPC frequency of 10 MHz and a period of 100,000 ticks, let the current timestamp exceed the scheduled deadline by 3,000,000,000 ticks. The true error is negative. The signed 32-bit conversion on x86_64 produces +1,294,967,296. Clamping that value to half a period adds 5 ms to the 10 ms wait, increasing the lag further.

I ran the relevant arithmetic instructions from the shipped x86_64 driver in a standalone native x86_64 harness. No game, emulation or audio backend was required for this arithmetic test.

| Ticks late | Current computed wait | With local change |
| ---: | ---: | ---: |
| 0 | 10 ms | 10 ms |
| 1,250,000,000 | 5 ms | 10 ms |
| 2,147,483,648 | 5 ms | 10 ms |
| 2,147,483,649 | 15 ms | 10 ms |
| 3,000,000,000 | 15 ms | 10 ms |

## Local comparison only

The local experiment used a signed 64-bit time difference and reset the deadline after more than one second of lateness. The threshold was a downstream choice.

With the same Android test package and a new guest process, changing only the Wine ALSA timer arithmetic restored normal playback after the same five-minute pause. Over approximately 20 seconds after the initial transition, the continuous stream went from 30,678 to 47,974 frames/s and from 63.91 to 100 batches/s. Its underrun count stopped increasing during that window. Playback was also confirmed by listening.
