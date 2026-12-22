# 自编 Box64 的启动验证

2026-12-22，荣耀 ANY-AN00，Adreno 619。沿用[直接提交](48-gles-scene.md)、原版 32 位 EXE、3.20.1、相同游戏目录与同一独立测试包。正式版和正式存档未参与，测试包已卸载。没有把实验运行库、诊断代码、地址或例外规则加进发布配置。

后续的[信号处理开关对照](51-box64-signals.md)已在同一台设备上解决自编 GCC 版启动问题。本文记录的是启用该选项之前的结果。

## 先看加载结果

[早期实验](44-box64-variants.md)遇到游戏提示 `Can't find bass.dll`。本次记录 Wine 的 loaddll、module 通道，同时核对实际游戏进程的 Box64 文件哈希。在失败样本中，Wine 找到了原生 DLL 并映射到 0x13DB0000，调用入口时 PROCESS_ATTACH 返回 0，随后卸载。内置版同一地址返回 1。两边均出现过找不到 BASS_SetGlobalVolumes 的提示，无法单凭该提示解释差别。

| 运行库 | 单独加载及初始化设备 | 游戏中默认路径 | 临时限制部分代码转译 |
| --- | --- | --- | --- |
| Winlator 内置 0.4.4 | 通过 | 进入浓雾选卡和暂停菜单 | 通过标题，进入更新公告 |
| Clang 21 基线 | 通过 | 初始化失败 | 到达标题，点开始退出 |
| Clang 21 + CMP | 通过 | 未复测 | 到达标题，点开始退出 |
| Arm GCC 13.3.1 基线 | 通过 | 初始化失败 | 未测 |
| Arm GCC 13.3.1 + CMP | 通过 | 初始化失败 | 到达标题，点开始退出 |

自编版均为上游 2f130fab、SAVE_MEM=ON、WINLATOR_GLIBC=ON。Clang 与 GNU 构建的链接器、头文件和 C 运行库环境也有差异。内置 ELF 标注 GCC 13.3，未确认完整源码及构建选项。换用相近版本的 GCC 不足以解决问题。GCC CMP 版额外关闭热页检测、DIRTY、CALLRET 和 SEP，核对日志确认参数生效，仍然初始化失败。

## 分离进程和映射地址

测试文件为 D:\PvZ\bass.dll，92,216 字节，SHA-256 为 `3627adef7e04dd7aa9b8e116d0afc11dcee40d0e09d573210a4f86bdc81a80b6`。探针只在已知输入的临时前缀运行。

- [设备检查](../scripts/native/box64-lab/audio-check.inc)在测试启动器创建游戏进程之前执行。检查四个导出函数、版本 0x20002，分别用设备 0 和 -1 执行 BASS_Init 和 BASS_Free。这说明启动器进程能初始化设备，不能证明游戏进程能播放声音。
- [映射检查](../scripts/native/box64-lab/relocated-audio.c)在单独的 PE32 进程中按顺序加载并卸载三次，先使用首选地址，再保留首选区域，最后预留较低的空闲区。内置版及两份 Clang 构建都得到 0x10000000、0x00B60000、0x13DB0000，版本一致，卸载成功。第三次加载已有先前两次的进程状态，仅能说明在这个探针中，使用该地址仍可成功。
- 临时限制转译只用于诊断，覆盖本次映射的后半部分，范围为 [0x13DD1000, 0x13DF1000)。Clang 和 GCC 的 CMP 版均通过玩家守则，单独点开始后在 0x5A55C1 处记录到游戏线程访问地址 0x3C，随后退出。内置版在相同限制下能进入更新公告。没有确认导致异常的上游原因。仅在标题出现的 60 FPS 不计入选卡结果。

## 同包内置版复核

[原始计数](benchmarks/any-an00-audio-stock.csv)按顺序对应选卡第一页两段及暂停菜单。3D 和全屏已勾选。使用 SurfaceFlinger 的游戏 SurfaceView 呈现时间，按完整间隔数除以墙钟时间。主线程 CPU 取 schedstat 增量除以间隔数。选卡两段为 21.14、21.36 FPS 和 42.84、42.52 ms/帧，菜单为 28.88 FPS 和 31.52 ms/帧。选卡期间每段日志增加约 214 KB。采集存在边界误差，不能从与[之前窗口](49-gles-cpu.md)的差异推断性能回退。所有未进选卡的构建均无有效对照帧率。

## 复核工具

在仓库根目录用独立新目录构建。LLVM 取 Android NDK 29 的 bin 目录，头文件来自 MinGW-w64。准备好同一临时前缀，清理旧探针输出后分别运行 device.exe 和 relocated-audio.exe。将 C 盘根目录的 audio-check.bin 和 relocated.bin 取回同一结果目录，检查完整性、调用结果及映射地址。实际设备检查曾嵌入临时启动器，独立 device.exe 只用于复核同一段检查代码。

```powershell
python -B scripts/native/box64-lab/audio_probe.py build $llvm $mingwInclude $out
python -B scripts/native/box64-lab/audio_probe.py check $results
python -B -m unittest discover -s scripts/native/box64-lab
```

构建 GNU 对照组可向 [build_variants.py](../scripts/native/box64-lab/build_variants.py) 追加 `--small-only --gcc <aarch64-none-linux-gnu-gcc.exe>`。Box64 使用交叉工具链自带的 sysroot，离屏探针仍用 LLVM。使用 [Arm GNU Toolchain](https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads) 13.3.Rel1 Windows 版，下载包已核对[官方 SHA-256](https://developer.arm.com/-/media/Files/downloads/gnu/13.3.rel1/binrel/arm-gnu-toolchain-13.3.rel1-mingw-w64-i686-aarch64-none-linux-gnu.zip.sha256asc)。
