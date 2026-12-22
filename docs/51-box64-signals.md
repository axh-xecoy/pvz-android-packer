# Box64 CMP 优化与 Android 信号处理对照

沿用[启动验证](50-box64-audio.md)的 32 位 EXE、Wine 10.10 WoW64、独立测试包与 GLES 预设。已将 CMP 接入打包器作为可选项，仓库的发布配置仍使用内置 Box64。

## 实际游戏结果

后续的[连续比较与循环回跳实验](52-box64-loops.md)在同一设备和原始 EXE 上进一步测得约 31–33 FPS，实验补丁尚未进入这里的预编译 CMP 版本。

2026-12-22，荣耀 ANY-AN00，Adreno 619，Android 13。普通打包流程的两个 Debug APK 都启用 `pvz-classic-gles`，保持 3D、全屏和 1080×600，使用相同的原版 3.20.1 EXE。只在实验组的 `app/pack.json` 增加 `"box64": "cmp"`。内置版为覆盖升级测试使用了更高的 versionCode，两个 APK 也使用了不同的显示名称以便核对。游戏进程执行文件和 GLES 映射均已核对。

| 构建 | 选卡第一页 FPS | 主线程 CPU 毫秒/帧 | 暂停菜单 FPS |
| --- | ---: | ---: | ---: |
| 内置 Box64 | 22.76 | 39.37 | 31.04 |
| 自编 GCC + CMP | 29.26 | 30.32 | 36.23 |

第一页呈现速度提高 28.6%，主线程 CPU 耗时下降 23.0%。主线程就绪排队约 0.2 ms/帧。这里比较的是两套完整运行库。为了进一步区分 CMP 的贡献，另用具备启动器检测和 Wine 日志的同一测试包，保持编译器与信号设置不变，采用基线、CMP、恢复基线的顺序。

| 顺序 | 第一段 FPS | 第二段 FPS | 暂停菜单 FPS |
| --- | ---: | ---: | ---: |
| 自编基线 | 22.83 | 22.95 | 31.24 |
| 同构建加 CMP | 27.98 | 28.49 | 35.63 |
| 恢复基线 | 22.68 | 22.72 | 31.15 |

合并前后两组基线窗口后，CMP 相对同工具链基线提升 23.9%，主线程 CPU 由 39.36 降到 31.41 ms/帧。诊断包的 CMP 版翻到第二页为 28.98 FPS，返回第一页后回桌面约八秒，从启动器重进，拒绝测试包的可选通知权限后恢复原画面，应用与游戏 PID 均未变，恢复后 29.04 FPS。

- 每组的选卡第一页取两个约九秒窗口，其他场景各取一个窗口。使用 SurfaceFlinger 游戏 SurfaceView 的连续实际呈现时间，先累计间隔数和时间再相除。CPU、排队取主线程 schedstat 首尾增量除以同窗口间隔数，采集命令之间有边界误差。[原始计数](benchmarks/any-an00-cmp-scenes.csv)中普通包未采诊断日志，日志字节数留空。运行 `python -B scripts/native/box64-lab/summarize_cmp.py` 可复算。
- 2388×1080 屏幕下，对[先前定义的卡片、文字、按钮和勾选框区域](48-gles-scene.md)分别取 RGB 字节摘要。五组在各区域的摘要均一致。没有验证整帧动画一致性。未开战、未绑核，未控制温度和频率。未覆盖其他芯片、长期后台、系统回收或 Release 性能，尚未达到 60 FPS。
- 两个普通 APK 使用相同测试包名和调试签名。6040024 的游戏进程执行 `files/box64-cmp/box64`，覆盖更新至未启用该选项的 6040025 后恢复执行 `files/rootfs/usr/local/bin/box64`。C 盘临时标记保留，两次 EXE 哈希一致。两个测试 APK 相差 6,573,003 字节。测试完成后已移除独立包。
- 自编运行库启动成功依赖本次设备上的 BAD_SIGNAL 选项。分别关闭基线和 CMP 版的此选项，两个变体都映射成功但在实际游戏进程中 `bass.dll` 的 PROCESS_ATTACH 返回 0。开启时二者都返回 1，且无需设置任何地址例外。尚未分离此选项内部两条分支的影响。

## 使用和回退

在打包配置最外层添加 `"box64": "cmp"`。仅支持 32 位 x86 入口。与渲染预设独立，以上结果只验证了 `pvz-classic-gles`。删除该字段并覆盖升级即可切回内置版。选择 CMP 时，打包器核对[预编译文件和 MIT 许可](../scripts/native/box64-lab/prebuilt/)，按当前安装 ID 调整加载器路径，随 APK 一起校验。独立目录保留最后一份 CMP 二进制以供复用。未启用的 APK 不含该附加二进制。

[比较指令补丁](../scripts/native/box64-lab/box64-v0.4.4-cmp.patch)只处理符合条件的 32 位寄存器与正立即数比较。仅在所需标志均由原生指令产生时走该分支，其余使用原路径。保持游戏逻辑、调用约定和 3D 配置不变。用实际发射器检查了 290,785 组编码与回退条件。五个运行库各自通过 584 项离屏检查。[五轮交错计时](benchmarks/any-an00-box64-signals.csv)中，CMP 相对同编译基线的内存计数和寄存器计数耗时分别下降约 26% 和 28%，间接调用未获同等收益。

## 版本标记

[上游 v0.4.4](https://github.com/ptitSeb/box64/tree/2f130fab1d6e1a4ee8a71dc60cfdfcc839ad192a) 的 [DynaCache 生成器](https://github.com/ptitSeb/box64/blob/v0.4.4/tools/gen_dynacache_hashes.py)会按路径排序，并使用相对路径和文件原始字节计算两项 24 位版本标记。在 Windows 主机上，Git 导出时的自动换行转换和 Python 的路径排序都会影响结果。旧构建仍使用了同一上游标签。直接将所有 CRLF 替换为 LF 也会改变仓库原本存储的字节。

| 输入 | 通用转译器 | ARM64 后端 |
| --- | --- | --- |
| 旧 Windows 构建 | 8ABA4B | 759467 |
| Git 原始字节，按 Linux 路径顺序 | 18A078 | 43D27E |
| Winlator 内置 0.4.4 | 18A078 | 43D27E |
| 本次 GCC 基线 | 18A078 | 43D27E |
| 本次 GCC + CMP | 18A078 | 0AC00B |

内置值和 GCC 基线值来自 AArch64 objdump 的 `--disassemble=ReadDynaCache`，对应[版本检查](https://github.com/ptitSeb/box64/blob/v0.4.4/src/tools/dynacache.c#L687-L696)的两组 24 位比较。标记只覆盖生成器选择的源码文件，不覆盖编译开关、信号处理、系统调用、链接器或所有运行库。标记一致无法证明可执行文件或源码完整一致。本次测试关闭磁盘转译缓存。

## 为什么测 BAD_SIGNAL

[上游 Android glibc 构建参数](https://github.com/ptitSeb/box64/blob/v0.4.4/.github/workflows/release.yml#L192-L195)包括 BAD_SIGNAL。内置 ELF 有对应的日志字符串，而[之前的自编基线](50-box64-audio.md)缺少该字符串，CMake 缓存也显示该选项关闭。

- [信号处理](https://github.com/ptitSeb/box64/blob/v0.4.4/src/libtools/signals.c#L932-L939)检查 SIGSEGV 的地址和映射记录，在符合条件时把未映射类型修正为访问权限类型。
- [系统调用处理](https://github.com/ptitSeb/box64/blob/v0.4.4/src/emu/x64syscall.c#L1048-L1055)也会根据此开关决定是否尝试 futex_waitv，实际差异还取决于目标头文件。
- 发现日志字符串仅表明二进制包含该分支，无法说明当前设备是否走过该分支。测试不改系统策略。

## 复现

两组均使用 Arm GNU Toolchain 13.3.Rel1、Release、ARM64、WINLATOR_GLIBC 和 SAVE_MEM。选择独立的新输出目录。Box64 使用 GCC 自带的 sysroot，探针仍使用 NDK 的 LLVM 工具。将以下变量指向本地环境后，在项目根目录执行。

```powershell
$lab = "scripts/native/box64-lab"
python -B "$lab/build_variants.py" $box64Source $llvm $sysroot $on --small-only --gcc $gcc --bad-signal
python -B "$lab/build_variants.py" $box64Source $llvm $sysroot $off --small-only --gcc $gcc --no-bad-signal
Copy-Item -LiteralPath "$off/small-base" -Destination "$on/off-base"
Copy-Item -LiteralPath "$off/small-cmp" -Destination "$on/off-cmp"
python -B "$lab/variants.py" $serial $newCsv --out $on --runtime $runtime --signal-pair --rounds 5
python -B "$lab/summarize_variants.py" --signal-pair $newCsv
```

预编译件取自开启 BAD_SIGNAL 的 `small-cmp`，由 Python `lzma.compress(image, preset=4)` 压缩。原始 ELF、压缩件和许可证的指纹保存在 [pack_runtime.py](../scripts/pack_runtime.py)。重新编译的二进制可能因编译时间、路径、工具链版本变化而不同，更新指纹前需重新验证。

其中 `$runtime` 指向含内置 box64、ld-linux-aarch64.so.1、libc.so.6、libm.so.6 和 libresolv.so.2 的目录。复算已有结果时只需运行最后一条命令并传入记录路径。
