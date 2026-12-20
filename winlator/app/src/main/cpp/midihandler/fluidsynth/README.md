# FluidSynth for ARM64 Android

The MIDI bridge uses the [FluidSynth 2.6.4 Android API 24 release](https://github.com/FluidSynth/fluidsynth/releases/tag/v2.6.4). The archive `fluidsynth-v2.6.4-android24.zip` has SHA-256 `cad75bcb19fc0d4f8cf3cf64401496e4486ae78730ae2bc48ce6e1115f1ed127`. See the [source](https://github.com/FluidSynth/fluidsynth/tree/v2.6.4), [build instructions](https://www.fluidsynth.org/wiki/BuildingForAndroid/) and [license](LICENSE).

The headers under `include/` come from that archive with whitespace normalized. The ten shared libraries under its `lib/arm64-v8a/` were stripped with Android NDK 29.0.13846066 `llvm-strip --strip-unneeded` and placed in `src/main/jniLibs/arm64-v8a/`. They provide FluidSynth, the asset loader, Oboe, libsndfile, FLAC, Ogg, Opus and Vorbis. Keep the project's separate `libc++_shared.so` in this directory.

The bridge links to FluidSynth directly. Its Android build no longer depends on the older GLib, PCRE, libinstpatch or OpenMP libraries. When upgrading, check the full set of `DT_NEEDED` entries in the final APK and test synthesis with the bundled SoundFont.
