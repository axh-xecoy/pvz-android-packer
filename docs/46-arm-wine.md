# 用 ARM64 Wine 运行 32 位程序

后续[同步、画面和浓雾选卡实测](47-arm-gladio.md)发现，两种 ARM64 Wine 组合在游戏里的表现均落后于项目原路径。下面的短程序成绩不能用于预测游戏帧率。

2026-12-22，荣耀 ANY-AN00，骁龙平台。**保留现有发布配置，优先验证 ARM64 Wine + FEX 的本地同步与实际绘制。** FEX 在有分支的计数和短函数调用中明显提速，但两种 ARM64 Wine 配置的事件轮询均逐次访问 wineserver。只替换 CPU 转译器不会自动解决这个问题。

## 对照方法

三条路径都执行同一套自编 i386 Windows 程序，使用 WoW64，逐项检查结果。与[上轮纯 32 位对照](45-wine32.md)相比，这次改变了运行 Wine 本身的架构。

| 代号 | Wine 的 Unix 侧及服务端 | 32 位代码的执行方式 |
|---|---|---|
| W | 项目内置 Wine 10.10，x86-64，启用 ESYNC | 实验室编译的 Box64 0.4.4，含 BOX32 和单客户端适配，非发布包二进制 |
| B | Hangover 12.0-rc3，原生 ARM64 | wowbox64.dll |
| F | 同 B | libwow64fex.dll |

用 [Hangover 的 HODLL 选择机制](https://github.com/AndreRH/hangover)切换 B 和 F。检查加载记录与每次启动的后端标记。游戏一侧的 x86 指令仍需转译，DirectDraw 探针也加载了 i386 DLL。W 与另两组的 Wine 版本、补丁、转译器及配置均有差别，不能把所有差距都归因于 ARM64。B 与 F 的对照更能说明同一套 Wine 下更换转译器的效果。

每项测试按 WBF、BFW、FWB、FBW、BWF、WFB 交错运行，每次启动新进程。五项共 90 次计时启动、2,808 条记录，另做模块和服务端跟踪。计时使用 QueryPerformanceCounter，丢弃每个进程的第一轮，先取进程内中位数，再取六个进程的中位数。未绑定核心。下表按每次操作的墙钟耗时计算，越小越好。

| 操作 | W | B | F |
|---|---:|---:|---:|
| [带跳过条件的 563 项扫描](benchmarks/any-an00-armwine-cpu-tuned.csv) | 1219.71 ns | 1218.09 ns | 899.23 ns |
| 去掉跳过分支，用寄存器计数 | 563.01 ns | 550.01 ns | 558.23 ns |
| 128 次直接调用短函数 | 1256.16 ns | 431.89 ns | 357.53 ns |
| 128 次间接调用短函数 | 1983.74 ns | 648.31 ns | 705.53 ns |
| [D3D7 AddRef 和 Release](benchmarks/any-an00-armwine-dd.csv) | 81.37 ns | 74.91 ns | 52.78 ns |
| 从 DirectDraw7 查询 D3D7 接口并释放 | 120.77 ns | 122.81 ns | 76.15 ns |
| [GetCurrentThreadId](benchmarks/any-an00-armwine-clock.csv) | 11.90 ns | 6.82 ns | 4.57 ns |
| QueryPerformanceCounter | 236.40 ns | 219.68 ns | 324.62 ns |
| [WaitForSingleObject(event, 0)](benchmarks/any-an00-armwine-wait.csv) | 1.39 µs | 280.33 µs | 264.99 µs |

前四行取自 cpu-tuned，仅 W 加载项目的动态转译参数和 SEP=1。B、F 在两次 CPU 测试中保持各自默认值。[第一轮 CPU 对照](benchmarks/any-an00-armwine-cpu.csv)的带条件扫描为 1219.41、1218.46、899.58 ns。B 的间接调用在两批中从 947.33 变为 648.31 ns，存在明显波动，不能据此断定 B 在这项上稳定领先 F。

## 哪些结果能指导架构选择

1. **CPU 热点的形状决定收益。** 在[相同汇编](../scripts/native/box64-lab/guest.asm)上，带跳过条件的计数耗时降低 26.3%，W 六个进程的中位数范围为 1218.06–1223.30 ns，F 为 896.75–901.31 ns。直接调用的吞吐提高到 3.51 倍，间接调用为 2.81 倍。简化分支并改用寄存器的合成循环几乎持平。未修改或运行游戏 EXE。
2. **已有接口可用性证据，缺少实际绘制证据。** [探针](../scripts/native/box64-lab/pe_ddraw.c)创建 DirectDraw7，查询 IDirect3D7，三组的 EnumDevices 都回调三次。每轮执行 32,768 对调用。F 的接口查询和释放耗时低 36.9%。离屏环境缺少显示驱动，未建立可绘制的 GL 上下文，未测绘制提交、画面、窗口适配或帧率。
3. **等待需要单独处理。** 单独开启服务端日志后，对未置位的自动复位事件做六轮各 512 次零超时等待。W 每轮均为 0 个服务端 select 请求，B 和 F 每轮均为 512 个请求和 512 次 TIMEOUT。F 的单次等待耗时约为 W 的 190 倍。这个比值只适用于这类轮询。上轮关闭 ESYNC 后 W 同类等待也达到 308.08 µs。另在以往 14 份游戏进程映射快照中都看到了 ESYNC 共享区，只能证明已映射，无法据此推算每帧等待次数或所有对象走哪条路径。

[此前的浓雾选卡实测](43-wine-io.md)中，原始 EXE 和实验渲染路径每帧用时 49.23 ms，主线程执行占 43.64 ms。即使其余时间全部消失，达到 60 FPS 仍需把主线程执行时间至少压缩 61.8%。当前短调用结果只能用来筛选候选架构。下一步先验证可在目标手机上工作的本地同步机制，对照超时、置位、复位与跨线程唤醒，再用 Gladio 创建上下文并执行带像素核对的 D3D7 绘制。两项通过后再评估独立包的实际帧时间。

## 复算和重建

运行 `python -B scripts/native/box64-lab/arm_results.py` 校验记录顺序、轮次、操作数和时长并打印中位数及范围。单元测试使用 `python -B -m unittest discover -s scripts/native/box64-lab`。

沿用[上轮工具链](45-wine32.md)和 build_wine_lab.py 生成的目录。使用 Python 3.11 或更新版本、NASM、ar、zstd 以及 [Hangover 12.0-rc3](https://github.com/AndreRH/hangover/releases/tag/hangover-12.0-rc3) 的 hangover_12.0-rc3_debian12_bookworm_arm64.tar。构建脚本核对 SHA-256 为 `97eacf6da93a43e2d939dfea0a7e610847154d8a23e65bf5f3286bee5763c266`，仅提取实验所需组件。输出目录须为新路径。

```powershell
python -B scripts/native/box64-lab/build_arm_wine.py tmp/wine-build $bin $sysroot $hangoverTar tmp/arm-wine
```

仅上述步骤不会访问设备。显式指定测试机运行 `python -B scripts/native/box64-lab/run_arm_wine.py $serial tmp/arm-wine tmp/arm-results` 才会推送并执行程序。使用独立临时目录、单客户端 socketpair 和预置的最小前缀，禁用 wineboot。ARM64 适配库将 Wine 临时路径重定向到实验目录，并让 Wine 对相应 PE 私有可写段采用自身的 pread 回退。FEX 所需的 CPU 特征由辅助程序从系统公开的寄存器读取，仅写入临时前缀。这套适配只适合离屏探针。

本轮使用分阶段脚本，手机临时目录已清理，未安装 APK、修改系统设置或访问存档。整理后的构建、路径重定位和数据复算在本机验证通过，CPU 与 DirectDraw 探针重建后的 .text 与实测版逐字节相同。合并后的自动运行脚本尚未在手机上重跑。
