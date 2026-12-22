# Downstream investigation of choppy playback after a five-minute pause

**Local notes only.** The Linux experiment measures audio event timing on unmodified Wine. The separate Android experiment includes a listening test on a third-party wrapper.

## Before filing at WineHQ

- Follow the [WineHQ reporting guidelines](https://gitlab.winehq.org/wine/wine/-/wikis/Bugs). Check [Bugzilla](https://bugs.winehq.org/), [Known Issues](https://gitlab.winehq.org/wine/wine/-/wikis/Known-Issues) and [AppDB](https://appdb.winehq.org/) for duplicates. The Bugzilla search is still pending.
- Check for a newer development build before filing. An audible reproduction on a real ALSA output is still outstanding. The headless test below used a virtual sink.
- Write a short English report about one symptom. Name the reproducing application and version in the summary. Include the exact Wine build, OS, architecture, audio hardware and driver, steps, expected and observed results. Attach the complete terminal output as a text file after checking for private information. Link the official download if available.
- The local workaround and test code were generated with LLM assistance. Do not submit that code to WineHQ. See the [Developer FAQ](https://gitlab.winehq.org/wine/wine/-/wikis/Developer-FAQ) and [Clean Room Guidelines](https://gitlab.winehq.org/wine/wine/-/wikis/Clean-Room-Guidelines).

## Linux timing experiment

WineHQ wine-devel 12.0~rc3~trixie-1, x86_64 Linux 6.1.0-44-amd64, isolated Debian 13 userspace, Xvfb and libasound 1.2.14. WineHQ package hashes were verified against its signed repository index. No Box64, Winlator, game binaries, Wine patches or DLL overrides were used.

The initial default audio endpoint check failed because the isolated environment had no physical sound devices. For the timing test the user-level ALSA default PCM was set to the null sink. The test prefix was copied from a newly initialized prefix. The loaded modules were verified in each process's memory map. PE32 used i386-unix/winealsa.so and PE64 used x86_64-unix/winealsa.so. This is a different 32-bit execution path from the Android build.

1. Open a shared, event-driven WASAPI render stream at the mix format. Both clients reported 48 kHz, a 10 ms device period and a 2400-frame buffer. Prime the buffer and refill available space with silence on each event.
2. Count event wakeups in roughly one-second intervals using elapsed time. Wait indefinitely for each event. A pilot with a four-second wait timed out across the suspension and was excluded.
3. After five seconds of playback, send SIGSTOP to the Windows client process, keep the host and wineserver running, then send SIGCONT after the chosen interval. Keep the same stream open.
4. Discard the initial interval and the interval spanning the stop. Compare the remaining baseline intervals with the first 30 complete intervals after resuming. Each architecture and duration used its own process. These are observed event wakeups, not frames played or a direct measurement of the timer's sleep requests.

All six clients started at 100 events per second. [Measured rates](benchmarks/winealsa-resume.csv) after resuming on 2026-12-22 were as follows.

| Suspension | PE32 events/s | PE64 events/s |
| --- | ---: | ---: |
| 125 s | 194.231 | 194.220 |
| 215 s | 65.811 | 65.789 |
| 300 s | 65.806 | 65.809 |

The direction of the change reverses between 125 and 215 seconds for both client architectures, consistent with the [Wine 12.0-rc3 timer arithmetic](https://github.com/wine-mirror/wine/blob/wine-12.0-rc3/dlls/winealsa.drv/alsa.c#L1519-L1548). One trial per condition establishes a timing reproduction on this host. No listening test was performed on Linux.

## Observed on Android

In Plants vs. Zombies Hybrid Edition 3.20.1, playback became choppy after returning to the fog survival seed selection screen following five minutes on the home screen. The same session resumed and the interface remained responsive. The continuous 48 kHz stream dropped from about 100 to 64 batches of 480 frames per second.

## Scope

Observed with a Wine 10.10-based x86_64 Unix ALSA driver, a PE32 game under WoW64, Box64 and an Android ALSA bridge. The application suspends the guest processes with SIGSTOP and resumes them with SIGCONT. Its monotonic clock keeps advancing.

The same narrowing appears in [Wine 10.10](https://github.com/wine-mirror/wine/blob/wine-10.10/dlls/winealsa.drv/alsa.c#L1634-L1664) and [the inspected development source](https://github.com/wine-mirror/wine/blob/5a66c3e86945710eba479f35374e317de3bb853a/dlls/winealsa.drv/alsa.c#L1519-L1548) in `alsa_timer_loop`.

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
