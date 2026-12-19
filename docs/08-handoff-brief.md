# PvZ Hybrid for Android —— 技术现状简报（供外部分析）

> **最新接手入口：** 请先阅读[2026-12-03 22:11 冻结交接](<11-handoff-20261203-2211.md>)，其中区分了已验证的加载改善、仍未解决的低帧率与尚未编译部署的新修复。

> **2026-12-03 后续复核：本简报保留为历史记录，不应将以下推论继续当成已证实结论。** `BOX64_NODYNAREC=1` 不是关闭 dynarec；Box32 与 Wine WoW64 的32位 PE执行不可混同；select 驻留采样不能证明调用频率/timeout为零/内核CPU归因；帧间隔抖动不能排除节拍上限。现场实际 libGL 已核实为 ARM64，且新阶段服务端耗时约700ms/周期。修正、现场证据和下一轮方案见[09 · 交接复核](<09-analysis-review.md>)。

生成时间：2026-12-03 21:0x
目标：把 PC 版《植物大战僵尸杂交版 v3.20.1》（32 位 Win32，DirectDraw/D3D7）
封装成一个“点图标直接进游戏”的 Android 应用。

---

## 1. 用户视角的三个问题（按优先级）

| 优先级 | 症状 | 用户原话要点 |
|---|---|---|
| P0 | **进入游戏极慢**（几分钟），且这会让每轮测试都很长 | “为什么进入游戏超级慢” |
| P1 | 进关卡后非常卡（约 4–5 fps） | “游戏真的太卡了” |
| P2 | 帧率似乎锁在 20 fps，任何场景都难过 21 | “哪怕是到21fps，我都可以认为没有锁帧” |

用户已确认：**3D 加速确实是生效的**（生存模式浓雾无尽里雾的渲染与 PC 3D 加速一致）。
设备是当代旗舰（天玑 9400+），用户合理质疑“2009 年的 2D 游戏不该这么慢，是不是中间层开销太大”。

---

## 2. 运行栈（从游戏到屏幕）

```
PlantsVsZombies.exe  (x86 32-bit PE, box64 Box32)
  └─ d3d8.dll / ddraw.dll / d3d7  (wine, x86，box64 翻译)
       └─ wined3d (x86, box64)
            └─ libGL.so.1.7.0  = gladio 客户端 (x86，box64)
                 └─ 共享内存环 (64 MB) ──► gladio 服务端线程 (本项目自研，aarch64 原生)
                      └─ EGL/GLES ──► Mali-G925 MC12
```

上屏链路（每次 present）：
`glGetTexImage` 整帧回读 ~2.6 MB → `glTexSubImage2D` → `SwapDisplayBuffers`
→ Java `GLXExtension.updateWindowContent` → `copyFromReadBuffer`（再拷一次 2.6 MB）
→ 合成器把该纹理画成 quad → `eglSwapBuffers`。

另有 Winlator 自带的 **Java X server**，winex11 通过 unix socket 与它通信。

### 关键版本/配置

- box64 `v0.4.4`（`Box64 arm64 v0.4.4 with Dynarec built on Aug 3 2026`），
  banner：`Dynarec for ARM64, with extension: ASIMD AES CRC32 PMULL ATOMICS SHA1 SHA2 USCAT FLAGM FLAGM2 FRINT AFP`，
  `Will use hardware counter measured at 13.0 MHz emulating 3.3 GHz`，`Wine64 detected`。
- box64 预设 = `Performance`：
  `BIGBLOCK=3 FASTNAN=1 FASTROUND=1 FORWARD=512 NATIVEFLAGS=1 SAFEFLAGS=1
   STRONGMEM=0 WEAKBARRIER=2 X87DOUBLE=0 CALLRET=1 WAIT=1 DYNAREC=1 DYNACACHE=0`
- rootfs：aarch64 glibc 2.39（`ld-linux-aarch64.so.1`），wine 为 **experimental wow64**。
- 容器配置：`screenSize=1080x600`、`dxWrapper=wined3d`、`ddrawWrapper=wined3d`、
  `force3DAcceleration=true`、`forceFullscreen=false`、`presentSwapRB=true`、`envVars=WINEESYNC=1`。
- 启动命令：
  `box64 wine explorer /desktop=nogui,1080x600 C:\windows\winhandler.exe /dir D: "PlantsVsZombies.exe"`
- 设备：OnePlus PLC110（天玑 9400+ / MT6991）、Mali-G925-Immortalis MC12、8 核、
  11.4 GB RAM、2800x1272、面板峰值 144 Hz、Android 17；adb `192.168.0.102:34499`。
- 游戏窗口固定 1080x600。

---

## 3. 已测到的数据（都是设备上实测，不是估算）

### 3.1 采样口径（重要，避免误读）

`/sdcard/PvZHE/perf.txt` 每秒一行，字段：

```
t(s) swap n=<本秒上屏次数> ms=<耗时> | app=<应用CPU%> game=<游戏CPU%> |
rd=<回读帧数> rdms= | up_n= up_ms= | gl <GL调用数>/<ms> | top: ... |
draw: shader= attr= gl= verts= imm= | bgra ... | a5[...] | vabuf ... | gap n= avg= min= max=
```

**第一列是累计秒数 t，不是 fps**；真实 fps = `swap n=`。
（我前期曾把它当 fps 读，导致“加载画面 85 fps”之类的错误结论，已作废。）

### 3.2 帧率与帧间隔

| 场景 | fps（swap n） | 说明 |
|---|---|---|
| 加载画面 | 8–20 | 波动大 |
| 主菜单 | 约 21–28（早前 A/B） | |
| 关卡内 1-1 | 4–5 | 用户体感“非常卡” |

present 间隔分布（加载画面，fps 17–20 时）：
`avg 50.5–63.2 ms，min 24.3 ms，max 201.6 ms`。
→ 抖动大，**不是 50.0 ms 定值**，所以不是定时器锁帧；20 fps 是吞吐结果。

### 3.3 GL 侧（gladio 服务端）有明显余量

典型一秒（fps≈11，游戏在加载）：

```
gl calls=12848 ms=139.5 | swap n=11 ms=3.6 | flush n=11836 ms=1.5
top: glGetTexImage n=11 ms=70.77
     glFlushMappedBufferRange n=2024 ms=37.43
     glDrawArrays n=1012 ms=10.21
     glTexSubImage2D n=11 ms=9.03
     SwapDisplayBuffers n=11 ms=3.58
draw: shader=0.1 attr=5.8 gl=4.1 verts=4048
vabuf n=2024 avg=94k max=157k first=5036
```

即服务端每秒忙 **140–250 ms**，每帧 10–14 ms，而帧周期 50–60 ms 以上。
→ 单纯优化 GL 管线无法提高帧率（这也解释了之前一轮 GL 优化的失败）。

### 3.4 guest 侧 CPU

进程总占用约 0.6–0.9 核（8 核里约 4.6 核空闲，**不是算力不足**）。
卡在加载画面时的逐线程快照（utime / stime，单位 100 Hz ticks，syscall 号）：

| tid | comm | utime | stime | 当前 syscall |
|---|---|---|---|---|
| 6934 | PlantsVsZombies（主线程） | 4863 | **13146** | 72 pselect6 |
| 6973 | wined3d_cs | 4968 | 5211 | 98 |
| 7074 | PlantsVsZombies | 2413 | **9951** | running |
| 7049 | PlantsVsZombies | 534 | 1468 | 72 pselect6 |
| 7072/7122 | audio_client_ti | ~100 | ~1050 | 72 |
| 其余 | — | 0–640 | 0–290 | 73 ppoll |

主线程 5 秒增量一次测得 `utime +121 / stime +303`，即 **85% 占满一个核，其中 71% 是内核态**。
另一阶段测得 `utime +105 / stime +214`（10 s）。

### 3.5 内核时间花在哪：`select(0,NULL,NULL,NULL,&tv)`

对主线程 `/proc/<pid>/task/<tid>/syscall` 每 5 ms 采样 200 次：

```
72 (pselect6) 133 次 / running 66 次 / 73 (ppoll) 1 次
```

参数恒为 `pselect6(0, NULL, NULL, NULL, &timespec, NULL)` —— **不带任何 fd 的纯超时等待**。
把该记录末尾的 PC 对 `/proc/<pid>/maps` 反查：

```
pc = 0x6fd2584854  →  6fd24a0000-6fd262b0000 r-xp  .../usr/lib/libc.so.6  (+0xE4854)
```

即：**guest 里某段 x86 代码调用 `select()`，被 box64 转发成宿主 glibc 的真实系统调用**。
（wine 的 `NtDelayExecution`/Sleep 在“零 fd”时正是用 `select(0,NULL,NULL,NULL,&tv)` 实现，
参见 wine-devel 讨论。）

补充：连续 600 次（不 sleep）采样时全部落在 `running`；某一 1.5 s 窗口里
`UTIME_D=0 STIME_D=0`（完全不占 CPU）。也就是说**有时是真的在睡，有时是在高频进出**，
两者我都观测到过，尚未定量拆开。

### 3.6 已排除的因素（都做了对照实验）

| 变量 | 结果 | 结论 |
|---|---|---|
| `BOX64_NODYNAREC=1`（纯解释器） | 帧率不变；用户态 105→75 ticks/10s（反而更少） | **dynarec 关掉毫无影响** |
| `BOX64_PROFILE=fastest` | 17–19 fps 不变 | 该项不是 profiler，是 dynarec 优化档位；无效 |
| `BOX64_RDTSC_1GHZ=1` | 18 fps 不变 | 不是时基问题 |
| `WINEESYNC=0` | 17 fps 不变（ut 90 / st 210） | 不是 esync |
| `minflt/majflt`、`VmSwap` | 48 次/秒、0、无 swap | 不是缺页/内存压力 |
| 设备整体 | 8 核里 ~4.6 核 idle | 不是算力不足 |
| 刷新率 | 面板峰值 144 Hz；20 不是其整数分之一 | 不太像 vsync 整数量化 |

**dynarec 开关完全无影响**这一点很关键：它意味着这条 32 位（Box32）路径要么根本没走 dynarec，
要么瓶颈完全不在指令翻译。上游 Box32 是默认关闭的构建选项、且长期标注“实验性”。

### 3.7 P0 现场：加载卡住的直接观察

在“載入中……”画面连续截图 20 张（95 秒）：

- 进度条填充分恒为 **41.0%**，一格没动；
- 除左上角帧率角标外，**像素级零差异**（diff bbox = None，changed pixels = 0）；
- 但期间仍然以 8–20 fps 在 present；
- 进程持续烧 0.6–0.9 核，其中大部分是内核态 `select` 时间。

用户提醒（重要，避免我误判）：**进度条可能只是“匀速走到头了”，之后一直在等某个就绪条件**，
所以“画面静止”不等于死锁；要判断的是它在等什么、等多久、是否与帧数绑定。

---

## 4. 已经建立的可靠结论

1. 20 fps 不是锁帧：present 间隔抖动 24–200 ms，非定值；且加载期帧率在 8–20 之间浮动。
2. GL/gladio 侧有大量余量（每帧 10–14 ms / 帧周期 50–60 ms+），GPU 侧不是瓶颈。
3. guest 侧把大量 CPU 花在**内核态**，且集中在 `select(0,NULL,NULL,NULL,&tv)` 这类零 fd 等待上。
4. dynarec 开关对帧率和用户态时间都没有影响 —— 32 位路径基本没有从 dynarec 获益。
5. 不存在内存压力、缺页风暴、算力不足。
6. 关卡内（4–5 fps）与加载期（8–20 fps）是两个不同量级的负载，暂时不能用一个原因解释。

## 5. 尚不确定、需要外部协助的点

1. **谁在调用 `select()`**，以及为什么高频。已知调用者是 guest 内某段 x86 代码（经 box64 转发到
   glibc `select`），但拿不到用户态调用栈（无 root，`simpleperf` 无法 attach 到不同 uid 的子进程，
   `/proc/<pid>/stack` 需要 root）。
   可选的取证手段：box64 的 `BOX64_LOG=2` + `BOX64_TRACE_FILE`（体量极大）、
   重编 box64 加探针、或向 guest 注入 i686 LD_PRELOAD 垫片（缺 i686 sysroot）。
2. **加载期的等待与帧数是否绑定**：即“加载慢”能否靠提高 fps 直接缩短，
   还是它在等一个与帧率无关的就绪条件（用户倾向后者）。
3. **Box32 在 box64 0.4.4 里到底有没有 dynarec**、能否开启、开了对这类游戏是什么量级。
4. 是否存在已知的 “wine+wow64+box32 下 PvZ 类游戏（BASS 音频、ddraw）
   加载停在某个百分比、画面静止但持续 present” 的案例。
5. 呈现链路 3 帧级延迟的猜测未证实（改 120 Hz 的那次测试被场景变化污染，已回滚）。

## 6. 计划（按优先级）

1. **P0 定位加载停顿**：给“启动→主菜单”打时间戳基线，做 A/B：
   `WINEESYNC=0`、`WINEFSYNC=1`、`timeBeginPeriod` 相关、以及关音频（BASS）各跑一次，
   看停顿是否消失或缩短。这一步不改代码，只改 `/sdcard/PvZHE/env.txt`，成本最低。
2. **取证 select 调用方**：优先试 `BOX64_LOG=2 + BOX64_TRACE_FILE`（截短时间窗），
   不行再考虑重编 box64 打点。
3. **削 present 成本**：去掉每帧 `glGetTexImage` 整帧回读（改用共享纹理/FBO 直读），
   这是服务端最大单项；虽不直接提帧，但会降低每帧固定开销与延迟。
4. **重负载（关卡内）方向**：若确认 32 位无 dynarec，则真正的出路是换 32 位翻译器
   （带 Box32 dynarec 的 box64 构建 / FEX-Emu / arm64EC 容器），而不是继续调 GL。

## 7. 环境、目录、设备、命令（对接必读）

### 7.1 主机目录（Windows）

| 用途 | 路径 |
|---|---|
| 仓库根 | `E:\Work\pvzHE\pvzhe-for-android` |
| Gradle 工程 / APK 模块 | `E:\Work\pvzHE\pvzhe-for-android\app`（真正的模块目录是 `app\app`） |
| 构建脚本 | `E:\Work\pvzHE\pvzhe-for-android\scripts\build.ps1` |
| 产物 APK | `E:\Work\pvzHE\pvzhe-for-android\app\app\build\outputs\apk\debug\app-debug.apk`（约 152 MB） |
| gladio 渲染服务端（C，编进 APK） | `E:\Work\pvzHE\pvzhe-for-android\app\app\src\main\cpp\gladiorenderer` |
| winlator 原生层（事件/时间等） | `E:\Work\pvzHE\pvzhe-for-android\app\app\src\main\cpp\winlator` |
| **gladio 客户端源码（x86，跑在 guest 里）** | `E:\Work\pvzHE\pvzhe-for-android\gladio`（`src/main.c`、`src/gl_calls.c`、`src/ring_buffer.c`、`include/events.h`、`build.sh`） |
| 性能/架构文档 | `E:\Work\pvzHE\pvzhe-for-android\docs`（`07-performance.md`、`08-handoff-brief.md`） |
| 截图与抓包产物 | `E:\Work\pvzHE\pvzhe-for-android\artifacts` |
| Java 侧关键文件 | `winlator\app\src\main\java\com\pvzhe\hybrid\{BootActivity,Provisioner,GameProfile,PerfLog,RenderModeBadge}.java`、`com\winlator\xserver\extensions\GLXExtension.java`、`com\winlator\XServerDisplayActivity.java` |
| 交叉编译临时区（编 aarch64 版 libGL 用） | `E:\Work\pvzHE\gladio-build`（`debs/`、`sysroot/`、`stubs/libc.so`、`build/libGL.so.1.7.0`、`libGL.orig.so` 备份） |
| 原始 PC 游戏目录 | `E:\Work\pvzHE\Game\植物大战僵尸杂交版v3.20.1` |

注：当前 shell 的工作目录会被重置到游戏目录，**所有命令请用绝对路径**。

### 7.2 设备

| 项 | 值 |
|---|---|
| 型号 | OnePlus PLC110（天玑 9400+ / MT6991） |
| GPU | Mali-G925-Immortalis MC12（驱动 49.1.0） |
| 屏幕 | 2800x1272 横屏，面板峰值 144 Hz |
| 内存 | 11.4 GB |
| 系统 | Android 17 |
| adb 连接 | `adb -s 192.168.0.102:34499`（无线调试，端口 34499） |
| root | **无**（`su` 不存在、`adb root` 被 production build 拒绝；`setprop security.perf_harden 0` 可以设，但 simpleperf 仍无法 attach 到不同 uid 的子进程） |
| 应用包名 | `com.winlator`（不能改，改名要重建 rootfs） |
| 入口 Activity | `com.winlator/com.pvzhe.hybrid.BootActivity` |
| 游戏进程 | `PlantsVsZombies.exe`（与 app 同 uid `u0_a406`，可用 `run-as com.winlator` 读其 `/proc`） |

### 7.3 设备内路径

| 路径 | 说明 |
|---|---|
| `/data/data/com.winlator/files/rootfs` | aarch64 glibc 2.39 rootfs（wine + box64 在这里） |
| `…/rootfs/usr/local/bin/box64` | box64 v0.4.4（30 MB） |
| `…/rootfs/usr/lib/libGL.so.1.7.0` | gladio 客户端（x86），由 assets 里的 `graphics_driver/gladio-1.1.tzst` 解压 |
| `/sdcard/PvZHE/perf.txt` | 1 Hz 全链路性能采样（每次启动覆盖） |
| `/sdcard/PvZHE/env.txt` | **调参入口**：每行 `KEY=VALUE`，覆盖 guest 环境变量 |
| `/sdcard/PvZHE/libGL.so.1.7.0` | 开发用驱动覆盖：存在时 Debug 包会自动把它拷进 rootfs |
| `/sdcard/PvZHE/probe.txt` | 启动失败时 Provisioner 写的诊断日志 |
| `/sdcard/PvZHE/config.json` | 容器/画像配置（screenSize、dxWrapper、force3DAcceleration 等） |

### 7.4 常用命令

构建（PowerShell，2–20 秒）：

```powershell
pwsh -NoProfile -File 'E:\Work\pvzHE\pvzhe-for-android\scripts\build.ps1' -Config Debug
```

安装 + 干净重启（**注意 `-S` 必须带，`rm shared_prefs/pvzhe.xml` 用来清崩溃闸门计数器**）：

```bash
D=192.168.0.102:34499
adb -s $D install -r 'E:/Work/pvzHE/pvzhe-for-android/app/app/build/outputs/apk/debug/app-debug.apk'
adb -s $D shell "am force-stop com.winlator"
adb -s $D shell "pkill -f 'box64|wine|winhandler'"
adb -s $D shell "run-as com.winlator rm -f shared_prefs/pvzhe.xml"
adb -s $D shell am start -S -n com.winlator/com.pvzhe.hybrid.BootActivity
```

看采样 / 看日志 / 截图：

```bash
adb -s $D shell "tail -1 /sdcard/PvZHE/perf.txt"        # 最后一行（1 秒粒度）
adb -s $D shell "tail -f /sdcard/PvZHE/perf.txt"        # 实时
adb -s $D logcat -c && adb -s $D shell "logcat -d" | grep -E 'PVZHE|BOX64'
adb -s $D exec-out screencap -p > shot.png
```

给 guest 注入环境变量（**目前最省事的实验手段，不用重打包**）：

```bash
printf 'BOX64_LOG=1\nWINEESYNC=0\n' > env.txt
adb -s $D push env.txt /sdcard/PvZHE/env.txt
# 重启游戏后生效；用完删掉：
adb -s $D shell "rm -f /sdcard/PvZHE/env.txt"
```

读取 guest 线程的真实 CPU / 系统调用（无 root 也能做，靠 `run-as`）：

```bash
GP=$(adb -s $D shell "pidof PlantsVsZombies.exe" | tr -d '\r')
# 主线程 utime/stime（字段 14/15）与当前系统调用
adb -s $D shell "run-as com.winlator sh -c 'cat /proc/$GP/task/$GP/stat; cat /proc/$GP/task/$GP/syscall'"
# 逐线程 syscall 采样（每 5ms 一次，可做直方图）
adb -s $D shell "run-as com.winlator sh -c 'for i in \$(seq 1 200); do read -r n r < /proc/$GP/task/$GP/syscall; echo \$n; sleep 0.005; done'"
```

开发用驱动覆盖（改 gladio 客户端时不必重打 rootfs）：

```bash
adb -s $D push libGL.so.1.7.0 /sdcard/PvZHE/libGL.so.1.7.0
# 重启 App，logcat 里应出现：gladio: 已用 /sdcard/PvZHE/libGL.so.1.7.0 覆盖驱动
```

上位机脚本建议用 **bash**（`C:\Program Files\Git\bin\bash.exe`）而不是 PowerShell，
少踩引号转义的坑；图像分析用 `python`（`/c/Program Files/Python/Python312/python`，已装 Pillow）。

### 7.5 已踩过的坑（避免重复劳动）

- `perf.txt` 第一列是 **累计秒数 t**，不是 fps；fps = 同一行 `swap n=`。
- 反复 `am force-stop` 会触发 App 的崩溃循环闸门（90 秒内 3 次），停在提示页；
  清 `shared_prefs/pvzhe.xml` 即可，不是真的崩溃。
- 服务端 VB 环形缓冲复用是**倒退**（`attr` 10→250 ms/s，120→27 fps），已回退为每 draw 孤儿分配。
- `adb shell run-as ... cat` 读二进制会被 CRLF 破坏，要用 `exec-out`。
- 无线 adb 偶尔掉线，重连：`adb connect 192.168.0.102:34499`。
- 每轮完整“启动→菜单”约 3–18 分钟，因此**任何 A/B 实验都很贵**，这也是 P0 要先解决加载慢的原因。

## 8. 本项目已做的代码改动（供理解数据来源）

- `gladio/src/main.c`：`writeUnboundVertexArrays()` 只发 `[first, first+count)` 区间
  （原来每次 draw 发整个顶点数组，平均 271 KB、峰值 512 KB；现约 125 B/draw）。
- `gladiorenderer/src/gl_context.c`：新增 vabuf / gap / attr / bgra 等统计，
  服务端把小片数据按 `first*stride` 放回（孤儿分配，实测比环形缓冲快：
  环形缓冲把 `attr` 从 ~10 提到 ~250 ms/s、120→27 fps，已回退）。
- `PerfLog.java`、`RenderModeBadge.java`（左上角真实 fps 角标，取 `glSwapCount()` 差值）。
- `GuestProgramLauncherComponent.java`：`/sdcard/PvZHE/env.txt` 环境变量覆盖钩子。
- `docs/07-performance.md`：前几轮优化的完整实测记录。
