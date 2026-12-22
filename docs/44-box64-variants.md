# 32 位游戏的 Wine 路径和 Box64 转译对照

2026-12-22。正式包继续使用项目内置 Box64。自编版有局部收益，但包括未打 CMP 补丁的基线在内，四个版本都未通过游戏启动。

[后续启动验证](50-box64-audio.md)确认游戏进程中的 DLL 映射成功，但进程附加失败，独立探针可以初始化音频设备。

后续已用同一个 Windows 探针[对照纯 32 位 Wine、WoW64 与 ESYNC](45-wine32.md)。

## Wine 实际运行方式

在荣耀 ANY-AN00 的独立包中检查原始 PlantsVsZombies.exe 进程。内置 Box64 和自编两级表基线都观察到以下结构。

- 前缀 system.reg 标有 `#arch=win64`。Wine 的 lib/wine 里有 i386-windows、x86_64-windows、x86_64-unix，没有 i386-unix。
- 进程实际执行文件是 ARM64 Box64。映射中同时有 x86_64-unix/wine、x86_64-unix/ntdll.so、i386-windows 的 kernel32.dll 和 ntdll.dll、x86_64-windows 的 ntdll.dll、wow64.dll、wow64cpu.dll、wow64win.dll。
- 结合[文件头和旧采样](41-box64-width.md)，可以确认是新 WoW64。只看前缀位数无法区分新旧 WoW64。

32 位 Windows 代码可在同一位宽下连续执行。跨到 64 位服务时，[Wine 的 WoW64 层](https://www.winehq.org/pipermail/wine-announce/2022-January/000544.html)处理 32 位 NT 调用和部分 Unix 库入口的参数转换。Box64 则把不同位宽的 x86 代码块转译给 ARM64。切换到纯 32 位 Wine 需要另一套兼容的 Wine、Unix 库和执行环境，现有包不能只改 WINEARCH。以前的位宽对照没有调用 Wine，本轮也没有测纯 32 位 Wine。

## 启动和 3D 实测

独立 Debug 包、原始经典杂交版 3.20.1、[分段渲染 v 模式](38-adreno-segments.md)，不绑核。内置版首轮已核对 3D 和全屏。下表记录 GL 交换与同窗口主线程 CPU 总时间。分别按交换数除以墙钟秒数、CPU 毫秒除以交换数计算。两个窗口都没有回传错误、拒绝、中止或分段回退。

| 画面 | 交换数 | 墙钟 ns | 主线程 CPU ns | FPS | CPU ms/帧 |
|---|---:|---:|---:|---:|---:|
| 无尽浓雾选卡第一页 | 336 | 16183130567 | 14182625914 | 20.76 | 42.21 |
| 暂停菜单 | 264 | 9116682132 | 8094866717 | 28.96 | 30.66 |

自编版均提示 `Can't find bass.dll`。文件在游戏目录中，大小 92,216 字节。两级表基线这一轮启用了更保守的参数，包括 SAFEFLAGS=2、DIRTY=0、CALLRET=0，不能视作同配置帧率对照。恢复内置 Box64 和默认参数后，核对进程执行文件哈希，确认原目录的 bass.dll 已映射，标题载入画面恢复。未开战，结束后已卸载独立包，清理临时截图并还原临时工程。

报错本身无法区分加载失败、依赖解析失败和音频初始化失败。内置运行时的 ELF 标记为 GCC 13.3，含额外的加载器依赖和 RUNPATH。自编版为 Clang 21 和 LLD，尚未证实与内置版使用相同补丁。下一步先让无改动基线通过启动，比较 Wine 加载状态及 BASS 初始化返回值，再做单变量对照。

## 两台设备的离屏测试

测试程序是静态 x86-64 ELF，进入 32 位兼容代码执行工作负载，不经过 Wine 或游戏。内置版与四个自编版均通过每台设备 584 项分支和标志位检查。五轮轮换运行顺序，每轮包括两个布局。每进程每模式取六次热样本的中位数，再取五轮中位数。相对降幅按同轮配对后取中位数。峰值为整个测试进程的 getrusage 读数。

下表为相邻目标相隔 16 字节的结果。扫描一次遍历 563 个位置并跳过 4 个，用内存计数。间接调用一组轮换 128 个目标。耗时单位为线程 CPU 纳秒。

| 构建 | 骁龙扫描 | 骁龙间接调用 | 天玑扫描 | 天玑间接调用 |
|---|---:|---:|---:|---:|
| 内置 | 1214.88 | 1973.26 | 771.49 | 1196.10 |
| 三级表基线 | 1215.14 | 1976.07 | 771.67 | 1195.84 |
| 三级表 + CMP | 900.56 | 2023.23 | 764.08 | 1188.34 |
| 两级表基线 | 1214.31 | 1400.03 | 776.62 | 1208.58 |
| 两级表 + CMP | 900.60 | 1392.32 | 763.65 | 1215.97 |

骁龙的转译日志显示，五处立即数比较各从 MOVZ 和 SUBS 缩为一条 CMP。三级表下扫描耗时下降 25.9%，天玑下降 1.0%。若改用寄存器计数，分别下降 27.4% 和 17.3%。测试程序的计数方式不改变游戏。

两级表使间接 CALL 的生成指令数从 20 降到 18。骁龙密集间接调用耗时下降 29.1%，目标间隔扩大到 16 KiB 后降幅为 15.9%。天玑分别增加 1.1% 和 1.9%。稀疏布局的基线峰值内存从 6.78 增至 26.11 MiB、从 10.75 增至 30.12 MiB。此值受目标分布影响，不能推算真实游戏增量。两项耗时降幅不能相加或换算成游戏帧率。

## 复算和复测

在项目根目录执行 `python -B scripts/native/box64-lab/summarize_variants.py`，校验[骁龙](benchmarks/any-an00-box64-variants.csv)与[天玑](benchmarks/plc110-box64-variants.csv)共 5,100 行。每个进程另含三次预热记录。

Windows 复测需 NDK 29、NASM、CMake、Ninja、Git、zstd、ADB、带 X11 头文件的 Debian ARM64 glibc 2.36 交叉编译目录。下列命令中 `$src` 为包含上游 Box64 v0.4.4 提交 2f130fab 的本地仓库，`$bin` 为 NDK LLVM bin 目录，`$sysroot` 指向 usr/aarch64-linux-gnu，输出目录需全新。最后一条仅用于明确指定的测试设备。

```powershell
python -B scripts/native/box64-lab/build.py $bin --out tmp/bx-runtime
python -B scripts/native/box64-lab/build_variants.py $src $bin $sysroot tmp/bx-new
python -B scripts/native/box64-lab/check_patch.py tmp/bx-new/src
python -B scripts/native/box64-lab/variants.py $serial tmp/bx-new/results.csv --runtime tmp/bx-runtime --out tmp/bx-new
```

small 为 SAVE_MEM=ON，large 为 OFF。固定 BOX64_DYNAREC_SEP=1，关闭配置文件和持久缓存。构建脚本从独立源码归档应用补丁，二次构建通过，但不同构建目录的成品哈希有差异。测试脚本与自编二进制不进入发布流程。
