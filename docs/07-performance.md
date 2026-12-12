# 07 · 性能：逐层量测与优化路线

> **2026-12-03 复核提示：本文含历史阶段数据与已撤回的推论。** 尤其“`BOX64_NODYNAREC=1`为纯解释器”“select驻留样本证明每帧上万次零超时调用”“抖动排除锁帧”“低服务端计时排除整个渲染关键路径”均不成立。`rd/rdms`是绘制回调次数/累计耗时，不是回读或每帧耗时，也不包含回调后的框架EGL swap。以[09 · 交接复核](<09-analysis-review.md>)的修正和证据边界为准。

> 目标：把「进入游戏慢」和「对局卡」这两件事，从猜测变成可量测的数字，再据此改。
> 所有数字都来自设备内自采样（`/sdcard/PvZHE/perf.txt`，1 Hz），不是推断。

## 0. 量测手段（已实现，可随时复现）

| 计数器 | 位置 | 含义 |
| --- | --- | --- |
| `gl calls= / ms=` | gladio 服务端请求线程 | 每秒 GL 请求数、服务端处理总耗时 |
| `swap n= / ms=` | 同上 | 每秒上屏次数（真实 fps）与 `SwapDisplayBuffers` 耗时 |
| `app= / game=` | `PerfLog` 读 `/proc/<pid>/stat` | 应用进程、wine 进程的 CPU（100 = 1 核） |
| `rd= / rdms=` | `GLRenderer.onDrawFrame` | 合成线程每秒帧数与每帧耗时（含 `eglSwapBuffers` 阻塞） |
| `up_n= / up_ms=` | `GLXExtension.updateWindowContent` | 每帧把 GL 结果搬进窗口纹理的耗时 |
| `top:` | 同上 | 按耗时排序的 GL 调用（名字 + 次数 + 毫秒） |
| `draw: shader= attr= gl=` | `gd_handle_glDrawArrays` | 单次 draw 的三段拆分：着色器更新 / 顶点数组搬运 / 真正 glDraw |
| `aN[d= kb= max= vbo= in=]` | `readUnboundVertexArrays` | 每个顶点属性槽：draw 次数、总字节、单次最大字节、来自 VBO 还是内联 |
| `(bgra off= str= ty= sz= dc=)` | 同上 | BGRA 槽的偏移、步长、类型、size、drawCount |

`perf.txt` 每次启动覆盖；`PerfLog` 以 1 Hz 写入，采样线程本身 `MIN_PRIORITY`。

## 1. 一个完整帧到底走了多长的路

```
游戏逻辑 (x86, box64)
  └─ d3d8.dll (wine builtin)            ← 3D 加速开关决定走这里还是纯 ddraw
      └─ wined3d (x86, box64)           ← D3D8 → OpenGL 翻译，wined3d_cs 线程
          └─ libGL.so.1.7.0 = gladio 客户端 (x86_64, box64)
              └─ 共享内存环形缓冲 (64 MB)
                  └─ gladio 服务端线程（我们，ARM64 原生）
                      └─ EGL/GLES → Mali-G925
```

上屏多走一段：

```
wined3d present → glGetTexImage（整帧 1080x600 回读，GPU→CPU）
                → glTexSubImage2D（再传回 GPU 写进 ddraw 表面纹理）
                → SwapDisplayBuffers → updateWindowContent（copyFromReadBuffer）
                → GLRenderer 合成（2800x1272 一个 quad）→ eglSwapBuffers
```

**结论：一帧里有两次整帧往返（readback + upload），以及每帧数千次 GL 调用。**
每次 GL 调用都要跨越「box64 解释的 x86 客户端 → 共享内存环 → ARM 服务端」，
单次成本远高于原生 GL —— 所以这条链的**调用次数**和**每次搬运的字节数**才是关键指标。

## 2. 实测数据（OnePlus PLC110 / Mali-G925 / 1080x600 场景）

### 2.1 主菜单（静置，3D 加速开）

| 指标 | 数值 |
| --- | --- |
| 上屏帧率 | 21–28 fps |
| 应用进程 CPU | 111–121 %（1.1–1.2 核） |
| GL 请求数 | 71k–87k 次/秒 |
| GL 服务端总耗时 | 464–490 ms/秒（约 46–49 % 单核） |
| `glDrawArrays` | 5.5k–6.6k 次/秒，214–236 ms/秒 |
| `glFlushMappedBufferRange` | 11k–13k 次/秒，109–119 ms/秒 |
| `glGetTexImage` | 22–28 次/秒，92–125 ms/秒（≈4.5 ms/帧） |
| `glBindBuffer` | 33k–40k 次/秒（0.14 µs/次，服务端便宜，客户端贵） |
| 合成线程 | 8–10 ms/帧（`rdms`，含 eglSwapBuffers 阻塞） |

同一画面、仅切换「3D 加速」开关：`21–26 fps` ↔ `19–20 fps`，GL 调用量与耗时几乎一致。
**也就是说：在菜单里 3D 与 2D 走的是同一套 wined3d→gladio 链路，3D 开关本身不是瓶颈。**
（3D 开关真正的意义是对局内的贴图正确性 + 游戏自己的渲染路径，见 06 文档。）

### 2.2 draw 内部拆分（关键发现）

```
draw: shader=0.3ms  attr=202~226ms  gl=10ms  verts=26322  imm=0
a5[d=5518 kb=1608154 max=512k vbo=5518 in=0]
a6[d=5518 kb=1608154 max=512k vbo=5518 in=0]
```

- 每次 draw 平均只画 **4 个顶点**（26322 / 6568）。
- 但每次 draw 往服务端送 **约 291 KB** 顶点数据，单次最大 **512 KB**。
- 这些字节的搬运（BGRA 交换 + 上传 VBO）占了 `attr` 段的 200 ms/秒，
  即应用侧 GL 耗时的一半。

换算：`5518 draw/s × 291 KB ≈ 1.6 GB/s` 的顶点数据在「客户端 memcpy → 共享内存 →
服务端交换 → 上传 GPU」这条路上白跑，而真正被用到的只有最后那么几十个字节。
**这是当前最有价值的优化点。**

### 2.4 对局内（1-1 关卡，3D 加速开）

| 指标 | 数值 |
| --- | --- |
| 上屏帧率 | **4–5 fps** |
| `glDrawArrays` | 6.8k–7.2k 次/秒 ≈ **1500 次/帧** |
| GL 服务端总耗时 | 377–417 ms/秒 |
| 应用进程 CPU | 110–115 % |
| `glGetTexImage` | 4–5 次/秒，17–22 ms/秒（≈4.4 ms/帧，整帧回读） |
| `glFlushMappedBufferRange` | 13.5k–14.4k 次/秒，137–166 ms/秒 |
| 合成线程 | 1.9–17.4 ms/帧（波动大，说明在等 GPU） |

对局内的关键数量级：**每帧 1500 次 draw**，每次 draw 都要走一遍
「box64 客户端打包 → 环 → 服务端解析 → 顶点指针 → glDrawArrays」。
即使单次只要 25 µs，光这条链就 37 ms/帧，这就是 4–5 fps 的直接来源。

### 2.3 加载阶段（标题画面「载入中」，优化前）

| 指标 | 数值 |
| --- | --- |
| 上屏帧率 | 6–9 fps |
| 游戏进程 CPU | ~0.9 核（主线程 33 %、wined3d_cs 24 %、另一线程 22 %） |
| 应用进程 CPU | 52–76 % |
| GL 服务端耗时 | 145–190 ms/秒（约 15–19 %） |
| 文件系统 | 每次「未命中」lookup：/sdcard 约 200 µs，内部存储约 20 µs |

加载慢的主因在游戏进程（box64 翻译游戏自身的资源扫描），GL 只占约 1/5。
但**帧率与加载进度强相关**（游戏按帧推进加载动画/资源），所以缩短每帧渲染路径
同样会缩短加载时间——和用户观察一致。

## 3. 优化清单（按收益/风险排序）

### P0 · 只搬运「这次 draw 真正用到」的顶点区间 —— 已实装，收益确认

现状（改前）：每次 draw 上传整个顶点数组（最多 512 KB），实际只用 `drawCount × stride` 字节。
实测参数：`a5/a6[d=5663 kb≈1.5e6 max=511k](bgra off=16/20 str=32 ty=5121 sz=32993 dc=4)`
——步长 32 字节、每次 draw 只画 **4 个顶点**，却上传 ~271 KB，99.9 % 是白搬。

改法：`readUnboundVertexArrays` 增加 `trimFirst` 参数（`glDrawArrays` 传真实 `first`，
索引类 draw 传 -1 表示不裁剪）；BGRA 槽按
`[off + first*stride, off + (first+count)*stride)` 截取后再交换/上传。
缓冲区仍声明为 `byteCount` 大小、属性指针仍是 `off`，所以 `first` 与其它属性的寻址语义不变。

改后实测（同一台设备、同一画面）：

| 指标 | 改前 | 改后 |
| --- | --- | --- |
| 每次 draw 的 BGRA 上传字节 | ~271 KB | ~128 B（`up_kb` 1.5e6 → 1.3–1.9e3） |
| `draw: attr=` | 187–226 ms/秒 | 25–43 ms/秒 |
| `glDrawArrays` 总耗时 | 196–236 ms/秒 | 36–56 ms/秒 |
| GL 服务端总耗时（菜单） | 464–490 ms/秒 | 295–318 ms/秒 |
| 加载画面帧率 | 6–9 fps | **36 fps** |

⚠️ 踩坑记录（重要）：**不能**把这块 VBO 复用成「只增长 + glBufferSubData」。
一旦复用同一块缓冲，Mali 会在每次 SubData 上等待上一批 draw 读完，
实测单次 draw 从 ~25 µs 恶化到 **0.86 ms**（加载画面掉回 3–4 fps）。
必须每次 `glBufferData(size, NULL)`（orphan 新存储）+ 只写用到的小片。

### P1 · 干掉每帧的整帧回读
`glGetTexImage`（1080x600×4B ≈ 2.6 MB）每帧一次、约 4.5 ms，属于 GPU 停顿。
真正的解法是让 wined3d present 走 GPU→GPU 的 blit（`glBlitFramebuffer` /
`glCopyImageSubData`），而不是「回读到客户端再传回去」。
这条要么改 wined3d 的 present 路径，要么在 gladio 服务端把
`glGetTexImage + glTexSubImage2D` 的固定搭配短路成一次 GPU 拷贝——后者需要
在协议层识别「同一纹理、同一尺寸、紧接着上传」的模式，属于有风险的启发式。

### P2 · 减少 GL 调用次数（客户端侧）
`glBindBuffer` 每秒 3–4 万次、`glFlushMappedBufferRange` 每秒 1 万次，
每次都要跨进程通信。这部分成本主要在 box64 解释的 gladio 客户端里，
服务端能做的只有：把 `FlushMappedBufferRange` 的 `map/copy/unmap`（已试过
`glBufferSubData`，反而更慢，已回退）、以及把 `SetCurrentRenderWindow`、
`SwapDisplayBuffers` 的同步点数量压到最低。

### P3 · 服务端空闲自旋
`RingBuffer_waitForRead` 在 500 次 `thrd_yield()` 后才 `usleep(100 µs)`。
GL 请求线程因此在空转时也吃 0.2–0.4 核（实测 `Thread-13` 占 39 %，
而请求处理只占 15–17 %）。把自旋次数降到 32–64，可把这份 CPU 让给
box64 的游戏线程；代价是空闲后第一个请求多等一次 100 µs 睡眠。

### P4 · 合成路径
`rdms` 8–10 ms/帧，说明 `eglSwapBuffers` 在等 GPU（整帧回读 + 3.5 MP 合成都在排队）。
P1 落地后这项会自然下降；另外 `updateWindowContent` 里的
`copyFromReadBuffer`（每帧 0.5–1.3 ms）可以省掉，直接让合成器绑定显示缓冲的纹理。

## 4. 结论（给决策用）

1. 现在的瓶颈**不是**「3D 加速没开」或「GL 实现太慢」，而是**每帧搬运的数据量**：
   顶点数据 1.6 GB/s（其中 99.9 % 是没用的）、整帧回读 2.6 MB/帧。
2. 因此优化顺序应当是：先把顶点区间裁剪（P0）做实，再处理整帧回读（P1），
   最后才是调用次数与服务端细节（P2/P3）。
3. box64 侧（游戏 + wined3d 的 x86 翻译）稳定在 ~0.9 核，是「单线程性能天花板」；
   任何应用侧优化只能把「双方共同受限」中的一半压力卸掉，不能凭空超过它。
   想再往上，需要换更强 dynarec 配置或减少 wined3d 的翻译工作量（需要 wined3d 源码）。

## 5. 「为什么卡在 20 fps？」——实测归因（2026-12-03）

问题：无论优化前后，帧率总在 20 fps 上下，让人怀疑有隐藏锁帧。

### 5.1 不是锁帧，是吞吐

服务端在每次 `SwapDisplayBuffers` 时记录「相邻两次 present 的间隔」：

| 采样 | 帧率 | 间隔 avg | min | max |
|---|---|---|---|---|
| 加载画面 | 17–20 | 50.5–63.2 ms | 24.3 ms | 201.6 ms |

间隔抖动 24–200 ms，**不是 50.0 ± 0.5 ms 的定值**。所以不存在 20 fps 的定时器/节拍限制；
20 只是「每帧真的要 50 ms 左右」的结果。顺带排除了「刷新率整数量化」（面板峰值 144 Hz，
20 不是 144 的整数分之一）。

### 5.2 GL 侧有大量余量，所以改 GL 不会提帧

同一时刻服务端（gladio server）每秒只忙 140–250 ms，即每帧 10–14 ms；
而帧周期是 50–60 ms。GL 侧再优化，最多也只能碰这十几毫秒里的一小部分。

### 5.3 瓶颈在 guest：主线程 71% 的 CPU 花在内核态

对 `PlantsVsZombies.exe` 主线程取 `/proc/<pid>/stat` 的 utime/stime 增量：

```
5 秒内 utime +121 ticks, stime +303 ticks  →  85% 占满一个核，其中 71% 是内核态
```

配套反证（都不是原因）：

| 变量 | 结果 |
|---|---|
| `BOX64_NODYNAREC=1`（纯解释器） | 18 fps（vs 17），**基本不变** |
| `BOX64_RDTSC_1GHZ=1` | 18 fps，不变 |
| `WINEESYNC=0` | 17 fps，不变 |
| minflt/majflt、VmSwap | 48 次/秒、0 次、无 swap → **不是缺页/内存压力** |
| 设备整体 | 8 核里约 4.6 核空闲 → **不是算力不够** |

`dynarec` 开关不影响帧率，说明这 71% 的内核时间**不是翻译 x86 指令**。

### 5.4 内核时间全是 `select(0,NULL,NULL,NULL,&tv)`

用 `/proc/<pid>/task/<tid>/syscall` 高频采样（每 5 ms 一次），主线程状态分布：

```
pselect6 (nr=72) 133 次 / running 66 次 / ppoll 1 次
```

参数恒为 `pselect6(0, NULL, NULL, NULL, &timespec, NULL)` —— 一个**没有任何 fd 的纯超时等待**。
再用 `/proc/.../syscall` 末尾的 PC 值对 `/proc/<pid>/maps` 反查：

```
pc = 0x6fd2584854  →  6fd24a0000-6fd262b0000 libc.so.6 (+0xE4854)
```

即 guest 里某段 x86 代码调用 `select()`，被 box64 转发到宿主 glibc 的 `select`，
每次都是一次真正的宿主系统调用。每帧约 35–40 ms 的 guest CPU 里，约 30 ms 是这些调用。

### 5.5 结论与下一步

1. **20 fps 是吞吐上限，不是锁帧**：每帧 guest 侧要烧 ~35–40 ms CPU（71% 在内核态），
   帧周期因此落在 50–60 ms。这也解释了为什么之前所有 GL 管线优化对帧率没有可见效果。
2. 真正该砍的是「每帧上万次、超时为 0 的 `select()`」。它不是游戏逻辑，也不是 GL 实现，
   而是 wine/wow64+box64 的等待/让出路径被高频调用。
3. 下一步的判定实验：把 `ddraw` 换成不经过 wined3d/GL 的路径（或临时关掉 3D），
   再看 `select` 采样是否消失 —— 用来区分这段自旋属于「wined3d/呈现链路」还是
   「游戏+win32 等待链路」。定位到具体调用方之后，才有机会把每帧 30 ms 的内核态
   开销砍掉，届时帧率有望翻倍。
