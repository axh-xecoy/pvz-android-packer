# 10 · 性能修复进行记录

日期：2026-12-03，Asia/Shanghai。**进行中，尚未宣布修复完成。**

> 用户于22:11要求交接，后续工作已暂停；最新源码/实际安装版本的区别、未验证修复及接手顺序以[11 · 冻结交接](<11-handoff-20261203-2211.md>)为准。

## 回退基线

- [设备原 APK](<../artifacts/fix-baseline-20261203.apk>)、[原 ARM64 libGL](<../artifacts/fix-baseline-native-libGL.so>)、[原外部配置](<../artifacts/fix-baseline-config.json>)已保存。
- 启动时原本无外部 env 文件；本轮新增外部 env 用于明确的实验。全部静态资源原件和 Wine 前缀存档保持不动。
- [起始画面](<../artifacts/fix-baseline-20261203.png>)确认在主菜单，角标16 fps。

## 1. 已突破：无 root 同 UID simpleperf 可用

以 run-as 执行 `simpleperf record --in-app`。`--in-app` 避免了默认尝试修改系统 perf 属性导致的失败；内核符号地址仍受限，但宿主用户态符号和 DWARF 栈可用。

原菜单 [CPU 热点](<../artifacts/fix-cpu-baseline-report.txt>)：

- wined3d_cs 的 thrd_yield：28.58%。
- 主线程 __sched_yield：22.68%。
- 主线程 getrusage：15.85%。
- 合计67.11%，属于本次采样的 CPU 热点比例，不是墙钟占比。

有限采样命令示例：

```text
adb -s 192.168.0.102:34499 shell "run-as com.winlator simpleperf record --in-app -e cpu-clock -f 99 --call-graph dwarf,8192 --duration 6 -p PID -o files/trial.data"
```

## 2. 观测修复：已构建并部署

- [PerfLog](<../winlator/app/src/main/java/com/pvzhe/hybrid/PerfLog.java>)输出实际dt、游戏PID/starttime/utime/stime，读取失败使用N/A；现场能够正确识别新游戏PID25598，原`game=0`误导已消除。
- [服务端](<../winlator/app/src/main/cpp/gladiorenderer/src/gl_context.c>)增加完整收包墙钟recv_n/recv_ms、请求线程CPU req_cpu_ms，修正“抖动排除锁帧”注释。recv含空闲且跨周期长等待归入返回周期，不能当作CPU。
- 两轮Debug APK构建成功，源/目标Java8弃用与既有原生告警未阻断构建。

## 3. 实验A：关闭 WineD3D command-stream threading

外部实验环境见[env记录](<../artifacts/fix-env-csmt0.txt>)，核心为 `WINE_D3D_CONFIG=csmt=0`。其他额外变更为启动诊断日志与观测代码，不能称和历史样本完全同构。

[启动日志](<../artifacts/fix-csmt0-start-logcat.txt#L2233>)明确输出 `Setting multithreaded command stream to 0.`，不是只写变量便假定生效。Wine 10.10 [上游实现](https://github.com/wine-mirror/wine/blob/wine-10.10/dlls/wined3d/wined3d_main.c)确认该环境格式。

[有界试验](<../artifacts/trial-csmt0-20261203/result.json>)启动后300秒仍处加载画面，[最后截图](<../artifacts/trial-csmt0-20261203/shot-00300.0.png>)已人工核对。关闭CSMT未单独解决加载慢；本轮没获得完整到菜单耗时，不拿300秒当完成耗时。

[加载CPU报告](<../artifacts/fix-cpu-csmt0-load-report.txt>)与[DWARF调用链](<../artifacts/fix-cpu-csmt0-load-callgraph.txt>)：

- 原主线程 sched_yield/getrusage 大热点不再出现在此加载采样的主要条目；因场景不同，不能直接当作同菜单量化提升。
- 主线程 `glFlushMappedBufferRange → RingBuffer_read → thrd_yield` 得到正面栈证据，thrd_yield仍占24.62%。
- 加载线程25753有 openat64、fstatat64、getdents64 明显成本，需把资源查找和渲染等待分开解决。

## 4. 加载真正工作内容：大量外部资源路径探测

新增[只读原生采样器](<../scripts/native/probe-syscalls.c>)，不ptrace停止、不注入、不写游戏内存，只读 syscall 状态，必要时 process_vm_readv 读取路径。

[加载线程采样](<../artifacts/fix-load-path-residency.txt>)：2000个请求采样，真实约2.972秒；openat驻留333、新fstatat驻留345、getdents驻留442，路径内存读取失败0次。**这些是驻留样本，不是实际调用次数。**

路径包括重复的D盘根目录、`.ciopfs`标记，以及 reanim/particles 下大量图片名、多个扩展名/下划线变体。D盘实际是 Android共享存储 `/storage/emulated/0/PvZHE`，其中只有主pak、EXE、DLL、fonts和控制文件，并没有这些散图目录。游戏在包内取资源前仍发生大量昂贵的外部路径探测。

这比“卡着就绪条件”的纯猜测更具体：至少这个时间窗中，加载线程在持续做资源路径工作，并非完全不工作。

## 5. 实验B：私有静态资源缓存（进行中）

新增 `container.gameStorage=private`，默认仍external。代码位于[配置画像](<../winlator/app/src/main/java/com/pvzhe/hybrid/GameProfile.java>)、[资源准备](<../winlator/app/src/main/java/com/pvzhe/hybrid/Provisioner.java>)。

只复制EXE/main.pak、可选bass/gdi42 DLL及fonts到应用内部files/game，原件不删除，env/config/perf/libGL和userdata不复制，Wine前缀不变。按size+mtime跳过已有缓存，临时文件同步后原子替换，失败报错，不静默回退。

本轮维持csmt=0与原libGL，只改变资源目录。[第一轮截图](<../artifacts/trial-private-csmt0-20261203/shot-00030.0.png>)确认20–30秒之间已到“点击开始”并显示游戏提示，不是仍在加载；后续人为等待提示约100秒不可算进资源加载时间。D盘符号链接已核实指向应用内部files/game。[后续重复启动](<../artifacts/trial-hint-20261203/events.json>)约30.609秒出现提示，[再一轮](<../artifacts/trial-async-verified-20261203/events.json>)约27.719秒出现提示。后两轮同时有客户端实验，不作为严格的纯存储A/B，但支持启动改善可重复。

## 6. 等待与上传实验继续推进（尚未解决P1）

- [共享环原生测试](<../scripts/native/test-ring-wait.c>)已在Android设备真实运行，legacy、hint默认值及65536自旋均通过跨进程SPSC 50000条数据、32位/物理环绕、空读与满写EXIT测试。证据：[legacy](<../artifacts/fix-ring-tests.txt>)、[hint](<../artifacts/fix-ring-tests-hint.txt>)。
- 新客户端hint=65536、csmt=0、private，在同一1-1首句对白下，最后20周期均值约3.88 swap/s；此前旧native驱动同对白最后20周期约1.25 swap/s。不同驱动编译和时间/温度仍是干扰，不能称精确3.1倍正式收益。主要问题仍存在。[有效环境](<../artifacts/fix-hint-effective-env.json>)已从实际进程读取核对。
- 加入默认关闭、能力协商的mapped flush快照异步协议，避免只为共享源生命周期同步等待。新客户端只在服务端广告专有扩展且显式开关=1时使用；旧端继续12字节+ack。额外payload拥有独立快照，服务器不写回共享源。
- 异步协议确实生效：按已部署ELF符号地址用process_vm_readv只读核查静态协商flag=1，见[运行期核查](<../artifacts/fix-async-runtime-flag.txt>)；不能仅凭环境变量假定生效。
- 然而异步版本同对白仍约3 swap/s，未形成性能改善。新的[DWARF调用链](<../artifacts/fix-async-dialogue-callgraph.txt>)显示瓶颈移至 `glCheckFramebufferStatus → RingBuffer_read`（24.58%）和 `glUnmapBuffer → glFlushMappedBufferRange → memcpy`（13.88%）。不把无收益实验固化为成功结论。
- 自动导航曾把Android残留旧Surface误认新启动完成（0.844秒），该次结果作废；脚本现要求新启动走完整顺序，并忽略前5秒旧画面。有效重试完成了提示→标题→菜单→第一章→1-1对白序列。

当前正在修正mapped flush相对映射偏移及explicit-unmap语义、实现保守失效的FBO状态缓存，并审查合并相同BGRA源的重复上传。所有功能实验仍需重新构建和实机验证。

## 后续

1. 完成私有资源对照及同菜单/同关卡验证。
2. 共享环先试不改协议的可选CPU hint短自旋，保留短睡退避；必须先通过Android原生跨进程环测试，再部署客户端。
3. 如仍需futex，参考[独立并发设计审查](<../artifacts/ring-futex-review-20261203.md>)，不先替换已验证链路。
4. 只有启动、关卡改善可重复且无明显回归后，才固化默认配置/驱动资源并宣布完成。
