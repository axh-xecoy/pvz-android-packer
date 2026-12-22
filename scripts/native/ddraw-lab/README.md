# DirectDraw 诊断模块

这是 [浓雾选卡实验](../../../docs/19-fog-submission.md) 的测试代码。诊断 DLL 仅用于可丢弃的独立包。原型会改变锁定时机，在进程内安装异常处理器。不要把测试 DLL 放进正式游戏目录。[优化预设](../../../docs/32-classic-release.md)使用单独编译、移除了实验控制和日志的模块。

[Gladio 直接渲染预设](../../../docs/48-gles-scene.md)与离屏测试共用命令校验、纹理驻留和 GLES 绘制代码。打包器使用 `classic/build.py --scene` 生成的固定模块及 `scene_channel.c`，不使用本目录的诊断入口、模式文件或截图回传。

## 准备

1. 准备与项目 Wine 匹配的 [Wine 10.10 DirectDraw 源码](https://github.com/wine-mirror/wine/tree/wine-10.10/dlls/ddraw) 工作副本。保留上游许可。对干净副本执行 `python instrument.py <副本中 dlls/ddraw 的路径>`。脚本在写入前核对替换点，重复运行会拒绝修改。
2. 用匹配的 Wine 头文件和导入库编译 i386 PE 版 ddraw。必须重新编译该目录的所有对象，内部结构发生了变化。本仓库不分发 Wine 源码、测试 DLL、APK 或签名。实测采用本机 MinGW 头文件、LLVM 和项目内置 Wine 的导出表，测试 DLL 只覆盖本游戏需要的接口。
3. 将生成的 `ddraw.dll` 放在独立包游戏副本的 EXE 旁。只在独立包的 Wine 环境中设置 `WINEDLLOVERRIDES=ddraw=n,b`。用 `C:\trial.log` 是否持续增长确认模块加载。D3D7 计数在 DLL 内产生。完整性能数据还需要 Gladio 交换间隔和调用计数，见实验文档。

## 模式

使用 Gladio 同上下文诊断时，`gladio_scene.c` 独占创建 `tl-gl.bin`。强制停止独立包后，上一进程留下的文件会让下次连接失败。确认测试进程已退出后，移走测试包 C 盘中的该映射与本次诊断日志，再重启。每个窗口都要检查 `armed` 增量为正且等于 `returned` 增量。只看模式值会把回退到 Wine 的数据混进来。见[重启对照](../../../docs/41-box64-width.md)。

[主线程与绘制间隔](../../../docs/39-adreno-intervals.md)进一步拆分了调用内外的耗时。`--direct --profile` 还会写出 `intervals.csv`、`thread.csv` 和 `positions.csv`。用 `python -B summarize_intervals.py` 复算四轮记录。

[选卡分段提交与主线程计时](../../../docs/38-adreno-segments.md)在同上下文实验上增加 `t`、`u`、`v` 三组增量对照。组合 `--direct --profile` 会另写 `phase.csv` 和 `gaps.csv`。用 `python -B summarize_segments.py` 复算两轮记录。

[Gladio 同上下文实验](../../../docs/37-adreno-gladio.md)复用下方的诊断 DLL，另在 Android 工程副本运行 `gladio_probe.py`。用 `o` 与 `s` 对照。原型仍有首次提交拒绝、提示框回退及单上下文限制，未启用正式集成。

独立的[同步回传实验](../../../docs/36-adreno-direct.md)使用 `--batch --capture --resident --direct` 构建诊断 DLL。该组合默认启用自适应图集，读取 `C:\atlas.mode`，记录到 `C:\atlas.log`。实验结果显示同步回传显著降低帧率。此选项仅供复核，打包器的预设未启用它。

内部 C 盘根目录的 `trial.mode` 读取首个 ASCII 数字。前缓冲更新时每约 500 ms 刷新一次。文件缺失或值无效时走模式 0。每行日志记录读取后的模式和截至此时的累计值，求差时应丢弃切换边界。

| 数值 | 行为 |
|---:|---|
| 0 | 同一 DLL 的原映射和绘制路径，保留计数 |
| 1 | 延迟映射整面只读锁 |
| 2 | 跳过状态一致的部分 D3D7 设置 |
| 4 | 在设备私有的流缓冲里复用内容一致的顶点 |
| 3、5、6、7 | 上述位的组合 |
| 9 | 阳性对照，第一次在辅助线程触发读取，其余在调用线程读取，逐字节核对原映射 |

在自然访问实验前运行模式 9，要求 `cross > 0`、`hits = forced = checked > 0`、`fail = off = 0`。自然访问一旦触发真实读取，后续锁恢复常规映射，此时需停止 GPU 组的性能对照。失去前台、进入其他场景、应用重启、设备过热都应结束当前测量。

## 本地核验

在本目录下执行以下命令。测试使用小容量模拟流缓冲，验证完整内容比较、步长差异、回绕、超长输入、状态块录制和上传失败回退。它不覆盖 Wine 的设备重置或异常处理。

```sh
gcc -std=c11 -O2 -Wall -Wextra -Werror test-cache.c -o test-cache.exe
./test-cache.exe
python summarize.py ../../../docs/benchmarks/plc110-fog-submission.csv
```

汇总脚本只适用于本次计时口径和字段，校验每段的时间范围、模式、直方图、分位数及计数器后按总时长合并。

## 可选的图集合批对照

用 `python instrument.py --batch <干净副本中 dlls/ddraw 的路径>` 加入[图集实验](../../../docs/20-fog-atlas.md)。此构建额外识别小写 ASCII 字母 a 到 j。它们都保留模式 7 的读回和提交优化。日志中 `m=7`，用 `batch` 区分。

| trial.mode | batch | 行为 |
|---|---:|---|
| 7 | 0 | 维持原提交顺序，逐次绘制 |
| a | 1 | 只合并同纹理绘制 |
| b | 2 | 使用图集，合并同页绘制 |
| c | 3 | 使用图集，每次立即提交 |
| d、e | 4、5 | 大小绘制共享私有顶点流，只有 d 对大块顶点做内容复用 |
| f、g | 6、7 | 4096×2048 图集，转换到 BGRA，g 另用共享流并预留 2 MiB |
| h | 8 | b 的图集布局，共享流并预留 2 MiB |
| i、j | 9、10 | 4096×4096 单页，j 另用共享流并预留 2 MiB |

d 到 j 仅供探索。i、j 尚未上机，本轮[帧时间对照](../../../docs/22-fog-phases.md)只使用 0、1、7 和 b。

先做模式 9 的像素核对。切至 b 建立图集并核对画面，再开始交错计时。采样要求 `errors`、`mapfail`、`fail` 和 `off` 为零。`offered` 是进入队列判断的原始绘制次数，`accepted` 是被队列接收的次数，`atlas` 只计使用图块的次数，`batches` 是队列实际提交数，包含单次提交。计时段内实际提交次数应等于 `offered - accepted + batches`。模式 7 不进队列，直接使用 `draw` 计数。

当前代码包含颜色回退，首版 CSV 只作为对照记录。本地测试使用实际队列和边缘填充函数，用模拟纹理代替 Wine 对象。覆盖跨图块合并、UV 换算、三角形顶点顺序、行距、边缘填充、彩色顶点回退、不支持的状态和队列上限。不能替代真机图像对照。

```sh
gcc -std=c11 -O2 -Wall -Wextra -Werror test-atlas.c -o test-atlas.exe
./test-atlas.exe
python summarize.py ../../../docs/benchmarks/plc110-fog-atlas.csv
python summarize.py ../../../docs/benchmarks/plc110-fog-atlas-fixed.csv
python summarize.py ../../../docs/benchmarks/plc110-menu-atlas-fixed.csv
```

## 可选的帧时间探针

对干净副本运行 `python instrument.py --batch --profile <副本中 dlls/ddraw 的路径>`。每次启动前移走独立包内上次的 `C:\phase.csv`，避免不同进程的序号混在一起。只有成功 Flip 才会划分帧。切换模式后丢弃过渡段，按完整的八帧组截取。日志没有标题行，字段顺序见 `summarize_frames.py` 的 `COLUMNS`。字母模式编码为 `10 + batch`。

`kind` 为 0 时仅测间隔，为 1 时计最外层调用，为 2 时测空时钟对。汇总时每个模式都需要三种样本。可省略 `--blocks` 单独分析帧日志。附加分段 CSV 时，序号范围需与输入帧逐段匹配。

```sh
python -B test_frames.py
python -B summarize_frames.py ../../../docs/benchmarks/plc110-fog-phases.csv --blocks ../../../docs/benchmarks/plc110-fog-phase-blocks.csv
```

## D3D7 采集与 ARM64 离屏回放

对应[三帧实测](../../../docs/23-fog-native-replay.md)。在上述 Wine 10.10 干净副本上运行 `python instrument.py --batch --capture <副本中 dlls/ddraw 的路径>`，按准备步骤构建 i386 DLL。只有启用 `--capture` 后，`trial.mode` 的小写 k 才会在模式 7 下采集数据。先做模式 9 自检，切到 7，等场景稳定后写入 k，在三个完整的主表面 Flip 间隔后将模式改回 7。再次采集会覆盖旧文件，先确认上次的文件已移走。

`C:\draw0.tl` 到 `C:\draw2.tl` 是小端的[帧头、状态表、命令数组和顶点数组](packet.h)。仅在独立包内取出三份文件，放在忽略的临时目录。文件含绘制参数，不分发。采集只覆盖本实验的 DrawPrimitive 子集。输入限于自己生成的 1080×600 单目标帧，错误标志、截断或无法支持的组合会中止实验。禁止将回放用的临时编号当作跨帧资源句柄。

以下命令从本目录运行。主机测试不传帧文件也能验证模拟输入。汇总程序可以单独读取仓库内的计时 CSV，附加本地的三个 `.tl` 路径可检查布局和顶点变化。

```sh
gcc -std=c11 -O2 -Wall -Wextra -Werror test-replay.c -o test-replay.exe
./test-replay.exe
python -B summarize_replay.py ../../../docs/benchmarks/plc110-tl-replay.csv ../../../docs/benchmarks/plc110-tl-bridge.csv
aarch64-linux-android26-clang -O2 -Wall -Wextra -Werror replay.c -lEGL -lGLESv3 -o replay
```

把 ARM64 可执行文件与三个输入放在 Android 上同一专用临时目录，在该目录运行以下命令。两次实验均不依赖安装包。测试完成后移走结果并清理该临时目录。

```sh
./replay draw0.tl draw1.tl draw2.tl > replay.csv
./replay --bridge draw0.tl draw1.tl draw2.tl > bridge.csv
```

`single`、`page`、`array` 共用合成纹理数组，只比较提交边界。`--bridge` 在同一次运行中交错比较 `array` 和双进程 `bridge`。每次用一个固定输入验证传输，每组末帧与该输入的逐次绘制参考图比较。结果只用于离屏分析。

## 真实纹理旁路

在干净的 Wine 10.10 ddraw 副本上运行 `instrument.py <路径> --batch --capture --resident`，按上文重新编译。观察器只用于私有测试包，不能把共享文件放到外部存储。主机与 NDK 的构建命令如下。

```sh
gcc -std=c11 -O2 -Wall -Wextra -Werror test-residency.c -o test-residency.exe
./test-residency.exe
aarch64-linux-android26-clang -DTL_LIVE -O2 -Wall -Wextra -Werror replay.c -lEGL -lGLESv3 -o observer
```

在独立包的 Wine C 盘根目录，以应用身份启动 `observer --observe 120`，将 `trial.mode` 切到小写 `l` 做同帧校验或 `m` 只计时。两种模式均沿用 7 的显示路径。每轮完成后切回 7，等生产端解除映射再运行下一轮。只导出 CSV 统计。观察器正常退出时删除含临时纹理的 `tl-match.bin`，异常退出后应停止测试包并清理私有临时文件。详见[驻留实验](../../../docs/24-fog-residency.md)。

## Box64 主线程样本

只在独立调试包中启用 `BOX64_DYNAREC_PERFMAP=1`，确保映射可写到该包私有目录。对同一进程的每个采样段保留 `simpleperf dump` 文本和采样时的 `/proc/PID/maps`，例如 `A.dump` 与 `A.maps`。使用同一进程产生的 ARM64 指令映射，不能跨重启沿用。采集事件为固定频率的 cpu-clock。按[本次 EXE](../../../docs/25-fog-cpu.md)的相对地址区间归类示例为

```sh
python -B test_profile_box64.py
python -B profile_box64.py --pid "$PID" --jit "perf-$PID.map" --exe PlantsVsZombies.exe --region 0x530000 0x530061 A B C D E F
```

其他游戏或版本要重新确认模块和区间。脚本只统计主线程，地址复用且标签冲突时计入 unresolved。原始映射与采样文件留在忽略的临时目录。

## 独立计数基准

[计数实验](../../../docs/26-fog-count.md)中的 `count-entries.c` 只依赖输入数组。测试覆盖四种按 4 字节对齐的起始位置、全零、每个位置单独非零、全非零和不同密度的伪随机数组。两种构建分别选择 SSE2 和 NEON。主机需要支持 SSE2，ARM64 构建产物需在相应目标设备上运行。

```sh
gcc -std=c11 -O3 -Wall -Wextra -Werror -msse2 count-entries.c test-count.c -o test-count.exe
./test-count.exe
aarch64-linux-android26-clang -O3 -Wall -Wextra -Werror count-entries.c test-count.c -o test-count-arm64
```

这里没有修改 EXE 的功能，也不会自动参与 Android 打包。独立程序只校验计算结果，不能用于推算游戏帧率。

## 输入快照与线程调度

[复用实验](../../../docs/27-fog-threads.md)保留了原有的向量计数路径。每个生产者独占一份清零的 `struct count_snapshot`，调用期间必须保持全部 563 个输入元素可读、稳定。验证程序同时检查命中次数、失效次数和实际结果。

```sh
gcc -std=c11 -O3 -Wall -Wextra -Werror -msse2 count-entries.c count-cache.c test-count-cache.c -o test-count-cache.exe
./test-count-cache.exe
aarch64-linux-android26-clang -O3 -Wall -Wextra -Werror count-entries.c count-cache.c test-count-cache.c -o test-cache-arm64
python -B summarize_count.py ../../../docs/benchmarks/plc110-fog-reuse.csv
python -B summarize_count.py ../../../docs/benchmarks/plc110-fog-priority.csv
```
