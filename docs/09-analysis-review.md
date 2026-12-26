# 09 · 交接复核：先修正证据链，再定位加载等待

> 这是一份早期测试记录。`artifacts/` 下的文件只保存在当时的本地环境中，仓库未收录这些产物。[返回文档索引](README.md)

时间：2026-12-03，Asia/Shanghai。范围：代码审查、上游 v0.4.4 核查、已连接设备只读取证。**未重启游戏、未修改设备环境、未部署 APK；尚未定位加载完成条件，也没有验证性能提升。**

## 1. 首先撤回的推论

### 1.1 “关闭 dynarec 无影响”实验无效

`BOX64_NODYNAREC` 是禁用动态块的**地址范围**，不是布尔值。v0.4.4 的 `parseRange()` 遇到不包含 `-` 的值直接返回。因此 `BOX64_NODYNAREC=1` 并未证明切换为解释器；不能据此推导“32 位代码没有 dynarec 收益”。真正全局开关是 `BOX64_DYNAREC=0`。

来源：[官方 USAGE](https://github.com/ptitSeb/box64/blob/v0.4.4/docs/USAGE.md#box64_nodynarec)、[env.c](https://github.com/ptitSeb/box64/blob/v0.4.4/src/tools/env.c)。本地[启动器](<../winlator/app/src/main/java/com/winlator/xenvironment/components/GuestProgramLauncherComponent.java#L185-L215>)默认显式启用 dynarec，之后才应用外部环境覆盖。以后对照必须保留有效设置日志、检查 rc 覆盖，不能只记录写入的参数。

`BOX64_PROFILE=fastest` 也不是充分对照：profile 通过 `SET_BOX64ENV_IF_EMPTY` 填默认值，而本地 Performance 已显式设置多项参数，未必被 profile 改动。不能把这次“无变化”当作排除翻译成本的证据。

### 1.2 Box32 不等于 WoW64 执行 32 位 PE

上游 `BOX32` 构建选项为 Linux i386 ELF 增加支持；x86-64 Wine WoW64 可在不启用 Box32 的 Box64 上执行 32 位 Windows PE。v0.4.4 的 `EmuRun()` 根据 CS 判断 `is32bits` 后取得动态块并进入原生执行，不能由“Box32 实验性”推导“32 位 PE 无 dynarec”。

来源：[官方 WINE.md](https://github.com/ptitSeb/box64/blob/v0.4.4/docs/WINE.md)、[dynarec.c](https://github.com/ptitSeb/box64/blob/v0.4.4/src/dynarec/dynarec.c)、[CMakeLists.txt](https://github.com/ptitSeb/box64/blob/v0.4.4/CMakeLists.txt)。官方确实提醒该 WoW64 组合下 32 位 WineD3D 性能可能较差，但这只是方向，不是本游戏病因证明。

### 1.3 `select` 驻留样本 ≠ 调用次数 ≠ 内核 CPU 归因

`/proc/TID/syscall` 快照回答的是“观察时它处于哪个 syscall”，睡得越久越容易被采到。133/200 个样本落在 pselect6，不能推出每秒/每帧调用多少次。参数中的 timespec **地址**也不能证明 timespec **内容**为零。

`stime` 是实际执行内核代码的 CPU 时间，普通睡眠阻塞时间不计入它。高 `stime` 与大量睡眠驻留可以同时存在；不能把两份不同口径的数据直接相乘，再声称内核时间全花在 select。

PC 落在宿主 libc 只能定位当前系统调用入口，不能确定 guest 上游调用者。历史 Wine 确实有有限时 `NtDelayExecution → select(0,...)` 路径，见 [Wine 9.0 sync.c](https://github.com/wine-mirror/wine/blob/wine-9.0/dlls/ntdll/unix/sync.c)；但 [当前 Wine master](https://github.com/wine-mirror/wine/blob/master/dlls/ntdll/unix/sync.c)有限时等待已用 nanosleep，**必须核对设备实际 Wine 构建，不能靠旧讨论认定调用栈**。

### 1.4 帧间隔抖动不能排除帧率上限

50 ms 目标节拍叠加超时、漏帧、队列追赶，观测点仍可能出现 24–200 ms 抖动。已有统计只排除了“服务端这一测点严格等间隔”，不能排除游戏节拍或上限。面板**峰值**144 Hz 也不能代替当时实际刷新率。

## 2. 本轮现场硬证据

### 2.1 实际 gladio 客户端已经是 ARM64 原生库

通过 `exec-out + run-as + dd` 读取实际 ELF 头，结果见架构记录（`artifacts/analysis-20261203-elf.json`）：

| 文件角色 | ELF Class | e_machine |
|---|---|---|
| Wine loader | ELF64 | 62，x86-64 |
| Wine x86_64-unix ntdll | ELF64 | 62，x86-64 |
| rootfs libGL.so.1.7.0 | ELF64 | 183，AArch64 |
| box64 | ELF64 | 183，AArch64 |

进程 maps（`artifacts/analysis-20261203-waits.txt#L817-L823`）映射的 libGL inode 为 **2349432**，与设备 `stat` 对该文件得到的 inode 一致；文件大小 435496 B。设备外部驱动覆盖文件也存在，大小相同，但本轮没有比对二者 hash，不能仅由大小宣称内容相同。

因此当前现场应按 **32 位 PE → x86-64 Wine WoW64 Unix 部分（Box64）→ ARM64 gladio 客户端 → 共享环 → ARM64 服务端**理解。具体原生桥接行为还需调用栈核实，但“gladio 客户端本体每条指令都经 x86 翻译”已与二进制证据不符。

### 2.2 新旧阶段渲染负载不相同

保存的性能日志末段（`artifacts/analysis-20261203-perf.txt#L1165-L1173`）：swap 每周期约 13–18，服务端计时约 662–726 ms/周期，App CPU 约 125–136%。末行 15 swap / 708.4 ms，相当于约 **47.2 ms 服务端分派墙钟/次 swap**，不是旧样本中的 10–14 ms。

同一末行 mapped flush 为 268.33 ms、draw 为 211.31 ms、整帧回读为 146.99 ms。本轮没有观察 GUI 确认对应场景，不能把末段命名为加载、菜单或对局；更不能混入旧场景做优化前后对照。

### 2.3 主线程高内核 CPU 重现，但零 fd select 未在本轮重现

带时间戳采样（`artifacts/analysis-20261203-waits-timed.txt`）与汇总（`artifacts/analysis-20261203-waits-timed.summary.json`）：

- begin/end 快照标记间隔约 **10.206 s**；各线程顺序读取，不是原子快照，百分比为近似值。
- 主线程 6934：utime +218 / stime +637 ticks，约 **83.8% 单核**；schedstat 运行 +8.562 s、运行队列等待 +1.295 s。
- wined3d_cs 6973：utime +246 / stime +395 ticks，约 **62.8% 单核**；运行 +6.408 s、运行队列等待 +1.370 s。
- 主线程 40 个 syscall 采样全部为 `running`；这不能说明没有 select，只说明本时间窗和采样方式没有捕获到它，也不能把 `running` 当成纯用户态执行。
- 两个 audio_client_ti 各约 3.2% 单核。音频相关日志反复出现 null buffer，但未证明它导致加载停顿。

实际采样周期明显长于请求的 50 ms：远端 shell 的进程启动、输出与文件读取有开销；首版 `/proc/uptime` 在 run-as 域不可读，已改为记录设备 epoch 时间及宿主总耗时。**不能按 `samples × interval` 计算真实时间，也不能称本脚本无扰动。**

同一进程确实忙碌，而 PerfLog 的 `game=0` 因而不能直接作为游戏闲置证据；还需定位是 PID 选错还是读取失败。

## 3. 代码确认的同步成本与统计边界

1. [服务端请求循环](<../winlator/app/src/main/cpp/gladiorenderer/src/gl_context.c#L237-L241>)先 `gl_recv()` 完整收包，再开始请求计时；环等待/收包成本不计入 `gl ms`。计时是 CPU 侧分派墙钟，不是 GPU 时间，因此低 `gl ms` 不足以排除 IPC 或图形关键路径。
2. [客户端 busyWait](<../gladio/include/events.h#L88-L94>)先 `thrd_yield()`，达到阈值后每轮 `usleep(100)`；默认阈值500。服务端也有同类循环，阈值64。环并不是纯通知式等待；高频 yield/短睡和跨线程握手值得优先量化，但还不能直接归因观察到的 pselect6。
3. glXSwapBuffers、glGetTexImage 存在持客户端全局锁发请求并同步等回复的路径。低服务端负载仍可能意味着客户端在等待多个细粒度同步点。
4. [swap 统计位置](<../winlator/app/src/main/cpp/gladiorenderer/src/gl_context.c#L272-L294>)是服务端请求处理点/计数，不是显示器呈现时间；`swap n` 应称 swap 处理次数，近似吞吐，不应无条件称最终屏幕 FPS。
5. [copyFromReadBuffer](<../winlator/app/src/main/java/com/winlator/renderer/Texture.java#L162-L167>)调用 `glCopyTexImage2D`，不是第二次 GPU→CPU 全帧回读。应描述为 GPU framebuffer→texture 拷贝。
6. `rd` 实际是 GLRenderer.onDrawFrame 回调次数；`rdms` 是这些回调总耗时，并非回读次数、并非每帧平均值，也不覆盖回调结束后框架的 EGL swap。
7. [PerfLog](<../winlator/app/src/main/java/com/pvzhe/hybrid/PerfLog.java#L174-L192>)按 cmdline contains + 最大累计 ticks 选 PID，不保证身份精确，读取异常又返回零；必须输出 PID、启动时间和读取成功状态。`swap n` 等计数也未除以实际 dt；周期约1秒而非严格1秒。

## 4. 下一轮优先级：先测什么，满足什么条件才动手

### A. 一次启动同时采全阶段，避免反复盲 A/B

先改**观测**而非渲染策略：

- PerfLog 输出真实 dt、game PID/starttime、独立 utime/stime、读取错误状态；失败写 N/A 而不是0。
- 客户端按线程统计 GL 全局锁等待、环 read/write 等待次数/墙钟、yield 次数、短睡次数；服务端增加 gl_recv 总等待及收包计时。按秒聚合，禁止逐次刷日志。
- 标记启动、首次游戏帧、加载停顿开始、首次菜单等事件；游戏内完成事件若拿不到，至少人工标记时间，不能凭进度条百分比推断。
- 加载线程、主线程、wined3d_cs 同窗采集 CPU、I/O、等待；先找“谁还在工作、谁在等谁”。

**分叉标准**：若停顿期主线程睡眠而加载线程持续资源 I/O，追文件/资源工作；若加载线程不工作但主线程反复等待，追等待对象和就绪条件；若大量墙钟落在环握手，则优先客户端锁/轮询/批处理，而不是换翻译器。

### B. 真正取 select 调用者

优先有限窗口的调用聚合探针：调用方模块/返回地址、请求 timeout 内容、调用次数、返回值/errno、持续时间分布。先确定实际原生/翻译边界，再选择宿主 ARM64 shim 或 Box64 包装入口探针；**不要先假定要 i686 LD_PRELOAD**。同时覆盖 sched_yield、nanosleep/usleep 路径，避免只盯住一个被驻留采样放大的 syscall。

`BOX64_LOG=2 + BOX64_TRACE_FILE` 并不自动提供完整 guest 调用栈，不建议直接开全量指令 trace。无 root 的附加采样受 Android UID/SELinux/性能权限共同限制；run-as 同 UID 不是必然成功保证。

### C. 之后才做有效单变量 A/B

- 有效 dynarec 开/关：`BOX64_DYNAREC=1/0`，核实最终配置；解释器测试设置明确时限，避免再次完整等待18分钟。
- 关音频、wined3d command-stream threading、呈现/等待策略分别单独改，不混改。启用 fsync 前核实该 Wine 构建及内核支持，不能只写变量便认定生效。
- 首次运行/热缓存、场景、设备温度和实际刷新率尽量固定；至少重复基线以识别长启动自然波动。
- 当证据指向关键路径后，再决定改环等待、批处理、回读链路还是更换 Wine/翻译器。现阶段没有足够证据宣称必须换 FEX 或 arm64EC。

## 5. 本轮产物与复现

新增[只读采样脚本](<../scripts/collect-wait-evidence.py>)：不重启、不写设备配置、不覆盖已有输出。需要 PATH 中有 adb 和 Python 3。

```powershell
python 'E:\Work\pvzHE\pvzhe-for-android\scripts\collect-wait-evidence.py' `
  --serial 192.168.0.102:34499 --samples 40 `
  --output 'E:\Work\pvzHE\pvzhe-for-android\artifacts\fresh-waits.txt'
```

保留首版原始快照（`artifacts/analysis-20261203-waits.txt`）（uptime不可读，不用于绝对CPU占比）、带时钟快照（`artifacts/analysis-20261203-waits-timed.txt`）、ELF核查（`artifacts/analysis-20261203-elf.json`）、Perf快照（`artifacts/analysis-20261203-perf.txt`）和logcat快照（`artifacts/analysis-20261203-logcat.txt`）。本轮未改游戏/应用功能代码，未覆盖已有未提交优化。
