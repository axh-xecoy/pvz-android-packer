# DirectDraw 诊断模块

这是 [浓雾选卡实验](../../../docs/19-fog-submission.md) 的测试代码。只用于可丢弃的独立包，打包流程不会读取本目录。原型会改变锁定时机，在进程内安装异常处理器。不要把测试 DLL 放进正式游戏目录。

## 准备

1. 准备与项目 Wine 匹配的 [Wine 10.10 DirectDraw 源码](https://github.com/wine-mirror/wine/tree/wine-10.10/dlls/ddraw) 工作副本。保留上游许可。对干净副本执行 `python instrument.py <副本中 dlls/ddraw 的路径>`。脚本在写入前核对替换点，重复运行会拒绝修改。
2. 用匹配的 Wine 头文件和导入库编译 i386 PE 版 ddraw。必须重新编译该目录的所有对象，内部结构发生了变化。本仓库不分发 Wine 源码、测试 DLL、APK 或签名。实测采用本机 MinGW 头文件、LLVM 和项目内置 Wine 的导出表，测试 DLL 只覆盖本游戏需要的接口。
3. 将生成的 `ddraw.dll` 放在独立包游戏副本的 EXE 旁。只在独立包的 Wine 环境中设置 `WINEDLLOVERRIDES=ddraw=n,b`。用 `C:\trial.log` 是否持续增长确认模块加载。D3D7 计数在 DLL 内产生。完整性能数据还需要 Gladio 交换间隔和调用计数，见实验文档。

## 模式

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

用 `python instrument.py --batch <干净副本中 dlls/ddraw 的路径>` 加入[图集实验](../../../docs/20-fog-atlas.md)。此构建额外识别三个小写 ASCII 字母。它们都保留模式 7 的读回和提交优化。日志中 `m=7`，用 `batch` 区分。

| trial.mode | batch | 行为 |
|---|---:|---|
| 7 | 0 | 维持原提交顺序，逐次绘制 |
| a | 1 | 只合并同纹理绘制 |
| b | 2 | 使用图集，合并同页绘制 |
| c | 3 | 使用图集，每次立即提交 |

先做模式 9 的像素核对。切至 b 建立图集并核对画面，再开始交错计时。采样要求 `errors`、`mapfail`、`fail` 和 `off` 为零。`offered` 是进入队列判断的原始绘制次数，`accepted` 是被队列接收的次数，`atlas` 只计使用图块的次数，`batches` 是队列实际提交数，包含单次提交。计时段内实际提交次数应等于 `offered - accepted + batches`。模式 7 不进队列，直接使用 `draw` 计数。

当前代码包含颜色回退，首版 CSV 只作为对照记录。本地测试使用实际队列和边缘填充函数，用模拟纹理代替 Wine 对象。覆盖跨图块合并、UV 换算、三角形顶点顺序、行距、边缘填充、彩色顶点回退、不支持的状态和队列上限。不能替代真机图像对照。

```sh
gcc -std=c11 -O2 -Wall -Wextra -Werror test-atlas.c -o test-atlas.exe
./test-atlas.exe
python summarize.py ../../../docs/benchmarks/plc110-fog-atlas.csv
python summarize.py ../../../docs/benchmarks/plc110-fog-atlas-fixed.csv
python summarize.py ../../../docs/benchmarks/plc110-menu-atlas-fixed.csv
```
