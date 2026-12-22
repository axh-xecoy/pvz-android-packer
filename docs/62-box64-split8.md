# 把稀疏扫描优化接入 Box64 动态转译器

2026-12-22。实验版 `split8` 能在两台手机上加快符合条件的稀疏循环。当前保留为研究补丁，正式打包仍用 `scan`。没有改游戏、安装 APK 或增加打包参数。

## 双机结果

每次读取 559 项。表中给出相对正式版 `scan` 的扫描吞吐量倍数。固定输入反复使用同一组位置，轮换输入使用 32 个数组。

| 非零项数 | 骁龙 ANY-AN00 固定 | 骁龙轮换 | 天玑 PLC110 固定 | 天玑轮换 |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 1.37 | 1.26 | 1.94 | 1.78 |
| 3 | 1.37 | 1.21 | 1.91 | 1.73 |
| 13 | 1.32 | 1.19 | 1.74 | 1.65 |
| 66 | 1.20 | 1.08 | 1.15 | 1.16 |
| 280 | 0.99 | 0.99 | 0.99 | 0.99 |
| 557 | 1.00 | 1.00 | 1.00 | 1.00 |
| 559 | 1.00 | 1.00 | 1.00 | 1.00 |

13 项非零、位置轮换时，按轮配对的 CPU 用时中位降幅为骁龙 16.3%、天玑 39.5%。两机各 12 轮均胜出。以同工具链重新编译的 hoist8 为对照，分别为 1.19 和 1.70 倍，仍各胜 12 轮。280 项非零、位置轮换时，骁龙只胜 0 轮，天玑只胜 1 轮。这个小幅回退需要纳入取舍。

三种 Box64 分别运行同一份合成 x86 程序。每种布局 12 轮，三个版本的六种排列各两轮。每种密度执行 8 组，每组 8,192 次，核对全部计数，丢弃前两组计时。以每轮剩余六组的 CPU 时间中位数计算配对比值，再取 12 轮中位数。未绑核，未控制温度和频率。原始数据见[骁龙固定](benchmarks/any-an00-jit-region.csv)、[骁龙轮换](benchmarks/any-an00-jit-rotate.csv)、[天玑固定](benchmarks/plc110-jit-region.csv)、[天玑轮换](benchmarks/plc110-jit-rotate.csv)。

## 适用范围与限制

[上轮离线实验](61-aot-region.md)在编译前就知道整个循环的形状。这次由 [Box64 补丁](../scripts/native/box64-lab/box64-v0.4.4-split8.patch)在运行时沿用 hoist8 的模式检查，识别 32 位索引、零比较、条件跳转、排除项和有界回边。没有绑定游戏地址、包名或设备。仍然由 Box64 负责转译其余代码。

原路径每读取一项就更新两个寄存器。新路径逐项读取、立即检查，连续八项为零才合并更新。遇到非零项，按实际读到的位置更新两次寄存器，然后交回原比较和分支。排除项附近、尾段、地址可能回绕或下一组会跨越 4 KiB 边界时，保留逐项处理。非零项频繁出现时，提前退出和重新进入的代价会抵消收益。

- 两台手机都通过标志位、回边、返回、分派、616 组边界检查、513 个提前退出位置和 8 个真实保护页异常位置。异常处理程序校验故障地址、客体指令指针、索引和 LEA 目标寄存器。
- [回放脚本](../scripts/native/box64-lab/check_split.py)从真机转译日志提取合成程序的 66 条 ARM64 指令。每台的固定布局各通过 2,127 组检查，覆盖读取地址和顺序、寄存器、比较结果 NZCV、未对齐页尾和负索引。采集日志和计时分开执行。
- 页边界检查依赖映射在组内保持稳定。若另一线程在此期间改变内存权限，或异步信号恰好出现在合并更新途中，仍缺少精确的客体现场恢复。普通保护页检查不能证明这些情形安全。
- [后续双机实测](63-split8-game.md)已测量 3D 浓雾选卡页帧时间。真实游戏当前命中频率和非零分布仍未知。发布前还要解决异步现场恢复问题。

## 复现

汇总使用仓库内 CSV 和 Python 标准库。构建使用 Box64 v0.4.4 源码、Arm GNU 交叉工具链、NDK LLVM、CMake、Ninja、NASM 和 Unicorn 2.1.4。使用新的构建目录和 CSV 文件名。设备端仅在随机临时目录运行，完成后清理。

```powershell
$lab = 'scripts/native/box64-lab'
python -B "$lab/summarize_region.py" --jit
python -B "$lab/summarize_region.py" --rebuilt
python -B "$lab/build_variants.py" $source $llvm $runtime $jit --gcc $gcc --small-only --bad-signal --experiment split8
python -B "$lab/aot_region.py" $llvm $fixed
python -B "$lab/aot_region.py" $llvm $rotate --rotating
python -B "$lab/measure_region.py" $serial $fixed $fixedCsv --runtime $runtime --jit $jit
python -B "$lab/measure_region.py" $serial $rotate $rotateCsv --runtime $runtime --jit $jit
```
