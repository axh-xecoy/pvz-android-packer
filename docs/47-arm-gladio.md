# 原生 ARM64 Wine 的同步、显示与浓雾选卡

后续[Gladio 直接渲染预设](48-gles-scene.md)保留项目的 x86-64 Wine 和 Box64，直接比较了同一份原始 EXE 下的实际呈现速度。

2026-12-22，荣耀 ANY-AN00，Adreno 619，Android 13。保留项目现有的 Wine 10.10、Box64 和 ESYNC。两种 ARM64 Wine 组合均能运行 32 位程序和全屏 3D，但在这台手机的浓雾选卡页上都比原路径慢。以下实验没有修改游戏 EXE、绑核、调整优先级或替换发布资产。

## 实际游戏

同一独立 Debug 包，经典杂交版 3.20.1，原始 EXE 的 SHA-256 为
`dbb1251b225bb5079c0b24b71625d8901cf26dadbddbb2d8180bfb8be9cd9da4`，
各轮使用同一个渲染版 ddraw.dll
`ce96c500e71fdedc0d09b54e61935ea0bb9f7db5aee464c86325ed087ff80d54`。
分辨率 1080×600，Is3D=1，测试范围是启动、生存无尽浓雾第一页和菜单，未选卡或开战。每次启动前恢复独立测试注册表。两种 ARM64 Wine 都加载与项目 DirectDraw 配套的 i386 WineD3D，放在实验环境的 i386-windows 目录。只放在游戏目录时未能正确配对。实验前缀禁用 wineboot，复制测试包的注册表和用户数据，写入 ARM64 处理器特征。有混音线程，未验证声音质量。

| 顺序与标识 | Wine 与转译器 | 选卡交换率 /s | 墙钟 ms/帧 | 主线程 CPU ms/帧 | 菜单交换率 /s |
|---|---|---:|---:|---:|---:|
| wb | 项目 x86-64 Wine + Box64，输入修复前 | 15.46 | 64.70 | 60.16 | 20.48 |
| fi | Hangover ARM64 + FEX | 0.44 | 2286.57 | 2136.71 | 未测到 |
| bi | Hangover ARM64 + wowbox64 | 2.64 | 378.98 | 295.31 | 2.69 |
| wc | 回到项目 x86-64 Wine + Box64，输入修复后 | 15.43 | 64.83 | 59.94 | 20.79 |

每行取[交换记录](benchmarks/any-an00-armwine-swaps.csv)的 fogA。Gladio 在同一主线程每 16 次成功交换后记录单调时钟和线程 CPU 时钟。交换率按交换数除以总时间，未测显示面板实际呈现次数或单帧分位数。四组 fogA 分别包含 192、16、32、144 次交换。fi 在选卡页尝试打开菜单但未看到弹出，其 16 次交换包含触控尝试。bi 和 wc 的菜单均确认 3D 和全屏已勾选。wb 和 wc 的第二窗口分别为 15.46 和 15.76，返回选卡时分别为 17.95 和 18.15，返回时指针悬在卡片上，场景有别。两次原路径结果接近，不能据此声称输入修正提速。

fi 的[约 73 秒采样](benchmarks/any-an00-armwine-jit.csv)中，/proc 的第一段 FEXMemJIT 可执行映射五次从约 121–126 MiB 的驻留量切到另一地址的 1–6 MiB。base_index 表示地址编号，swaps 是最近的 16 次交换计数。期间主线程消耗大量 CPU 时间。这支持继续检查转译代码的重复生成或失效，但不能仅凭映射变化确定失效原因。该组还包含每秒一次的进程内存统计读取，另几组没有。没有采集游戏内指令。

即使把 wc 第一段主线程未在 CPU 上运行的约 4.89 ms 全部省掉，维持相同 CPU 工作量和执行速度时也只能达到约 16.7 次/秒。这个估计只适用于当前串行路径。要大幅提速，优先减少主线程执行的工作。[同一 GL 上下文的分段提交](38-adreno-segments.md)已有更好的结果，仍需解决完整性和恢复问题。当前对照同时涉及 Wine 版本、转译器、同步方式和软件适配，不能由此推断所有 ARM64 Wine 或所有 GPU 的表现。

## 先验证显示与输入

- 修正 Gladio 创建默认 GLX 上下文时解引用空属性列表的问题，释放创建请求和回复，绑定失败时正确释放互斥锁。实验版用未映射 X 窗口提供 Wine 请求的内部 pbuffer。尚未实现通用离屏表面。
- 在 ARM64 Wine 上，高地址映射使 WoW64 返回一份低地址副本。跟踪显示顶点提交时共享区仍是零。实验版向 Wine 预留低地址内存，只在刚获得且已核对的范围映射共享缓冲区。该实现限 4 KiB 页，分配失败时不能保证画面正确，禁止作为通用发布配置。
- [全屏 Flip 探针](benchmarks/any-an00-armwine-flip.csv)的 f23、f24 只改变上述低地址映射。f23 两次复制，第一轮五个点全为背景色。f24 有 121 次直接映射、零复制、120 次交换，三轮共 15 点通过，退出码为 0。f25、b26 使用 Hangover 自带 DirectDraw 和 WineD3D 时也通过。窗口 Blt 在原路径和实验路径都曾出现读回正确而屏幕黑的情况。全屏结果不代表窗口 Blt 已修复。探针含主动延时，不作性能基准。
- Wine 抓取指针后，按下原先只送给窗口上的普通监听器，松开却根据移动掩码分发。修正前连续三次点击只见 ButtonRelease。修正后按抓取监听器和对应按钮事件掩码分发，记录到成对的 WM_LBUTTONDOWN 和 WM_LBUTTONUP，并实测通过守则、公告、选卡和菜单。计时组已关闭详细输入日志。

## 独立的双线程验证

沿用[上一轮](46-arm-wine.md)的三个离屏环境和六种交错顺序。18 个进程共 360 条记录，去掉每进程首轮，先取进程内中位数，再取六个进程的中位数。测试目录未看到 /dev/ntsync 字符设备。W 启用 ESYNC，另两组使用 Hangover 12.0-rc3。离屏 W 的自编 Box64 与游戏测试所用的项目版不同。

| 单次耗时 | W | wowbox64 | FEX |
|---|---:|---:|---:|
| 空事件轮询 ns | 6659.77 | 251990.14 | 289124.32 |
| 空本地状态轮询 ns | 13.39 | 103.45 | 28.53 |
| 两个事件往返 µs | 235.60 | 595.37 | 815.40 |
| 本地状态往返 µs | 188.09 | 137.30 | 155.81 |

每轮 256 次事件轮询、262144 次本地轮询。跨线程往返预热 8 次，计时 128 次，逐次核对序号。本地方案只用于自编程序内部的单生产者、单消费者通信，配合原子操作和 [WaitOnAddress](https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-waitonaddress)。它不保留任意句柄、多对象、跨进程或 APC 语义，未替换游戏事件。FEX 往返快约 5.23 倍的结果只适用于这个探针。

## 复核

在仓库根目录执行。离屏重测需按上篇重新构建含 handoff.exe 的目录，运行 run_arm_wine.py 时加 --handoff。下列复算和单元测试不使用设备。

```powershell
python -B scripts/native/box64-lab/arm_results.py --handoff docs/benchmarks/any-an00-armwine-handoff.csv
python -B scripts/fex-smoke/summarize-swaps.py docs/benchmarks/any-an00-armwine-swaps.csv
python -B -m unittest discover -s scripts/native/box64-lab
python -B scripts/native/test-glx-context.py
python -B scripts/native/test-gladio-packets.py
```

构建全屏探针时给 scripts/fex-smoke/build-probe.py 加 --flip。实验 Gladio 用 scripts/build-gladio-native.ps1 的 -Portable -PacketMode -LabSwapTiming 和独立 -Output，ARM64 Wine 组再加 -LabPbuffer -LabLowMap。实际游戏依赖临时 Android 工程副本和私有启动脚本，以上命令只复算记录，未提供一键发布或安装入口。测试包已卸载。
