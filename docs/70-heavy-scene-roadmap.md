# 32 位 PVZ 重负载优化路线

**目标是在原始 32 位 EXE、3D 开启的条件下，让真实战斗尽量接近原生游戏的响应和帧时间。** 我用重负载场景决定下一轮架构，保留浓雾选卡、片头和菜单做回归。首轮实测见[忧郁南瓜头 3](71-pumpkin.md)。两台手机还没有同场景的 Bionic 成绩。

## 先明确“接近原生”怎么验收

如果该版游戏目标为 60 帧，每帧预算是 16.67 ms。先在 Windows 上记录同一 EXE、同一存档和操作下的游戏速度、有效画面更新率与停顿，确认哪些阶段在桌面本来也会掉帧。Windows 参照可以说明体验差距，硬件不同，不能直接换算转译损失。

同机可以做两种更严格的比较。把相同的绘制命令和资源交给 ARM64 渲染器离屏回放，测图形部分的上限。把高频 x86 运算的等价合成负载分别编成 x86 与 ARM64，使用相同数据和校验结果，测代码生成还有多少空间。两种局部上限都不能替代完整游戏的实测。只有拿到同版本引擎源码并构建同机 ARM64 版本，才有直接比较整款游戏原生性能的基线。

我建议优先验收真实战斗的模拟速度、有效帧间隔 P99、1% low 和输入响应，其次看平均 FPS、功耗和温度。保持原版与其他改版可用，不改 EXE、不按地址识别游戏、不绑核、不强制高刷。插帧单列，不能用来通过性能验收。

## 哪一层值得重做

当前自动选择 `pvz-classic-gles` 和 `scan` 时，CPU 执行与画面提交大致如下。普通预设、带自定义 DLL 的游戏和不支持的场景可能走不同路径，测试时以进程实际加载和每帧计数为准。

```text
32 位 EXE 及游戏库 → Box64 生成 ARM64 代码
    ├─ Windows API → Wine x86-64 / WoW64 → 宿主库、wineserver
    └─ DirectDraw / D3D7
          ├─ 支持的场景 → 共享命令与资源 → ARM64 Gladio 合批 → GLES
          └─ 其他操作 → WineD3D → Gladio 请求通道 → GLES
                 ↓
        窗口纹理复制 → Android GLRenderer 合成 → 游戏图层呈现
```

| 现有证据 | 对新场景的意义 |
|---|---|
| [3.20.1 双机选卡](59-dual-scan.md)里荣耀主线程约 17.71 ms/呈现，天玑约 10.05 ms | 若新场景同样由单线程限制，荣耀即使省去所有显示等待也可能达不到 60。战斗要重新测。 |
| [旧版首进采样](56-box64-entry-profile.md)里，荣耀首进最长间隔的 48.1% 主线程 CPU 样本落在透明像素处理，稳定后消失 | 首进卡顿与持续低帧分开立项。采样中的 EXE 包含转译后的 ARM64 代码，不能把它一概归因于游戏算法。 |
| [现有直接提交](48-gles-scene.md)已能合批，且有[提前交接](57-gles-handoff.md) | 战斗中要计入被拒绝的命令、纹理更新和回退代价。成功提交次数无法代表覆盖了多少工作。 |
| [片头查询优化](69-gladio-logo.md)改善了揭幕后的前几秒 | 保留成果，后续不以启动提速推断战斗提速。 |

### 方向 A · 热点代码直接生成更好的 ARM64

我的第一候选是为 32 位 x86 热点做两级动态转译。保留现有 Box64 快速编译，冷代码不承担重优化成本。用低开销采样找出战斗中重复执行、跨多个基本块的循环，再对少量热点做更深的优化。

1. 记录每帧最热的指令区间、循环次数、跨块跳转与间接调用目标分布、重编译和失效次数。分离编译器本身、生成代码、Wine 模块、宿主函数和线程等待。
2. 先离线复现排名最高的一段通用运算。比较现有 scan、优化后的 ARM64 及手写等价参考实现。重点看寄存器反复写回、x86 标志位计算、循环不变量、跨块分派和可安全并行的像素运算。保留稀疏、密集和边界输入。
3. 只有热点足够集中才实现跨块优化。用入口条件和侧出口恢复原状态，处理标志位、浮点舍入、异常顺序、跨页访问和代码失效。不能证明等价就退回当前转译器。禁止假设整片内存均可提前读取，禁止跳过同步或缓存游戏逻辑结果。
4. 离线分析可生成热点提示，设备端依 CPU 能力生成机器码。提示丢失、版本变化或遇到其他改版都应正常运行。[预转译边界](60-box64-pretranslation.md)和[离屏收益未完全转化为游戏收益的实例](63-split8-game.md)是这条路线的回归依据。

这条路线直接针对游戏执行时间。若采样显示每个热点都很小，优先找普遍存在的调用约定和分派开销，暂缓专门的向量模板。

### 方向 B · 把高频 D3D7 工作和呈现从 Wine 路径移出

先在 [Wine 交接点](../scripts/native/classic/scene-end.inc)和[原生通道](../winlator/app/src/main/cpp/gladiorenderer/src/scene_channel.c)补齐同一帧的提交、接受、回退原因、纹理重传字节与等待时间。现有 `PVZ_SCENE_STATS` 在接收端统计，生产者在提交之前就能因绘制次数过少、目标或线程变更取消交接。这些操作不会出现在接收端的拒绝次数里。分母要从 D3D7 入口开始统计，再按耗时和绘制量计算覆盖率。把当前执行、同命令 ARM64 回放和仅渲染目标变化的测试分开。

- **提交受限时**，把能够验证的整段 D3D7 状态变化编码进有序命令，ARM64 持有纹理、图集与资源代数。测试有界双缓冲交接。遇到锁面、读回、目标切换、窗口或上下文变化，先按顺序完成已提交命令。未提交部分可退回 Wine，已提交的透明绘制不得重放。测输入延迟，防止通过加深队列换取高帧率。
- **呈现受限时**，当前 [GLX 更新](../winlator/app/src/main/java/com/winlator/xserver/extensions/GLXExtension.java)使用 [glCopyTexImage2D](../winlator/app/src/main/java/com/winlator/renderer/Texture.java) 再交给 [GLRenderer](../winlator/app/src/main/java/com/winlator/renderer/GLRenderer.java)。先验证同一应用内共享渲染目标和显式完成信号，减少整帧复制。单一全屏窗口再试独立 Surface 或硬件缓冲区直呈。弹窗、遮挡、方向变化和后台恢复保留原合成路径。单独验证光标、键鼠、黑边、色道和触控坐标。
- **GPU 受限时**，固定命令序列，只在离屏降低渲染目标尺寸，结合可获得的 GPU 时间或完成信号判断填充与过度绘制。用相同输入再比较 GLES 与 Vulkan。只看 GPU 使用率无法判断瓶颈。

### 方向 C · Bionic、原生 Wine 与转译器对照

我查了两个公开实现。玩家发来的截图没有标明构建号，无法确定具体分支、驱动、转译器或插帧状态。以下只针对核对过的源码快照。

| 公开实现 | 我核对到的内容 |
|---|---|
| [Ludashi 5.0 启动器](https://github.com/StevenMXZ/Winlator-Ludashi/blob/88d076dbd3c8353d7282472670b3eef088b26368/app/src/main/java/com/winlator/cmod/xenvironment/components/GuestProgramLauncherComponent.java#L516-L585) | 普通容器可走 Box64。ARM64EC Wine 可通过 HODLL 选择 FEX 或 WowBox64。DisplayX 有独立的配置和 Vulkan 层开关。 |
| [CMOD Bionic 启动器](https://github.com/coffincolors/winlator/blob/49bfb90fce932107cf6a7c1af62f910e7a1a2bfd/app/src/main/java/com/winlator/cmod/xenvironment/components/BionicProgramLauncherComponent.java#L369-L401) | 同样区分普通 Box64 和 ARM64EC 路径。Bionic 这个名字无法说明具体游戏用了哪一种。 |
| [Ludashi 的 DirectDraw 组件选择](https://github.com/StevenMXZ/Winlator-Ludashi/blob/88d076dbd3c8353d7282472670b3eef088b26368/app/src/main/java/com/winlator/cmod/contents/D7VKManager.java#L26-L45) | WineD3D、dd7to9 和 D7VK 等是不同选择。看见 DXVK 字样仍需核对 ddraw.dll、后续 DLL 和驱动。 |
| [DisplayX 缓冲区接收](https://github.com/StevenMXZ/Winlator-Ludashi/blob/88d076dbd3c8353d7282472670b3eef088b26368/app/src/main/cpp/winlator/renderer/displayx.cpp#L249-L268) | 通过 Unix socket 接收硬件缓冲区句柄。[Android NDK](https://developer.android.com/ndk/reference/group/a-hardware-buffer)支持跨进程共享同一缓冲区。仍要测实际复制次数、栅栏等待与显示队列。 |
| [窗口更新回调](https://github.com/StevenMXZ/Winlator-Ludashi/blob/88d076dbd3c8353d7282472670b3eef088b26368/app/src/main/java/com/winlator/cmod/XServerDisplayActivity.java#L633-L655)和 [HUD 计数](https://github.com/StevenMXZ/Winlator-Ludashi/blob/88d076dbd3c8353d7282472670b3eef088b26368/app/src/main/java/com/winlator/cmod/widget/WinlatorHUD.java#L418-L429) | HUD 可累计窗口回调或原生计数，[另有生成帧统计](https://github.com/StevenMXZ/Winlator-Ludashi/blob/88d076dbd3c8353d7282472670b3eef088b26368/app/src/main/java/com/winlator/cmod/widget/WinlatorHUD.java#L715-L727)。截图中的 120 不能直接等同于 120 次游戏逻辑更新，也不能据此断定存在插帧或计数错误。 |

我按上述提交获取 [Ludashi 的 Box64 0.4.5 归档](https://github.com/StevenMXZ/Winlator-Ludashi/blob/88d076dbd3c8353d7282472670b3eef088b26368/app/src/main/assets/box64/box64-0.4.5.tzst)和 [CMOD 的 0.3.7 归档](https://github.com/coffincolors/winlator/blob/49bfb90fce932107cf6a7c1af62f910e7a1a2bfd/app/src/main/assets/box86_64/box64-0.3.7.tzst)，核对 Git blob 后只读解析 ELF，未执行外部二进制。两者均用 `/system/bin/linker64`，依赖 `libc.so` 和额外的 SysV 信号量库。CMOD 还依赖 `libandroid-spawn.so`。项目 [scan](../scripts/pack_runtime.py) 使用随包的 glibc 加载器和 `libc.so.6`。移植需要匹配整套宿主 ABI、动态库、进程启动和同步机制。

实验分两步。第一步比较玩家实际配置和本项目在同一设备上的整套体验，记录所有组件版本。第二步才做归因。用同一版 Box64 源码和相同 scan 改动构建 glibc 与 Bionic 样本，再决定是否值得移植 Wine、图形和音频组件。任何不能独立控制的差异都在结果中列出，不把换整套运行时的收益归给 libc。

ARM64 Wine 单列一组。先验证事件往返、32 位 Windows 调用成本、JIT 代码失效和音频时钟，过关后再跑完整战斗。过去的 [Hangover 实验](47-arm-gladio.md)在荣耀上很慢，[Sarek 测试](42-sarek.md)也有画面错误。这两次实验与玩家的 Bionic 配置并不等价。只借鉴设计，移入外部代码或分发二进制前另核许可证和对应源码。

## 收到重负载场景后怎样做决定

1. **固定样本。** 记录游戏版本和文件摘要、初始存档副本、进入步骤、游戏内速度、分辨率、3D、关卡、波次和关键事件。没有可重复回放时，用同一波次和相近单位数量对齐，记录随机差异。每轮从副本恢复，正式存档不参与。
2. **先跑干净基线。** 保留独立包和同一签名策略。每机先跑完整流程，冷启动与同进程重进分开。分别标记片头、首次进场、稳定战斗、压力峰值、暂停和恢复。若场景可持续，建议取至少 60 秒稳定段，再做长时热稳定性对照。测试版和发布版分开报告。
3. **再做采样。** 同步记录主线程实际 CPU、可运行排队、阻塞、转译热点、绘制批次、回退、上传、Gladio 和系统呈现。用同一帧序号或明确的时钟映射对齐。线程并行区间不得相加。统计模拟时间与现实时间之比。对可复现的输入，记录触摸到可见反馈，画面验证用离线抽样，避免持续录屏影响正式计时。
4. **先算上限。** 若某段占串行关键路径比例为 p，局部加速 k 倍，整体上限估算为 `1 / (1 - p + p / k)`。例如占 20% 的部分完全消除也只到 1.25 倍。要达到 3 倍，即使局部提速 5 倍，也要覆盖约 83.3% 的原时间。CPU 样本比例不能直接代替墙钟关键路径比例。帧率触顶时比较余量和尾部延迟。
5. **选择大改。** 大量时间在转译后的游戏代码就优先 A。D3D7 回退、资源上传或呈现等待占主导就优先 B。若空事件、系统调用或运行时占主导，先推进 C。若首进与重进的差距最大，拆解资源解码、透明像素预处理、首次着色器编译和上传，再决定哪种结果可安全复用。缓存必须有输入版本、失效和退路。
6. **做同机交叉验证。** 候选与基线交错运行，各至少三次，报告每轮与中位数。给出帧时间曲线、平均 FPS、1% low、P99、最长停顿、超预算比例、输入响应和温度。1% low 取最慢 1% 间隔均值的倒数，数量向上取整。分开报告游戏提交、实际呈现、重复与生成帧，无法测得的项留空。最后检查 3D、中文、颜色、方向、鼠标键盘、后台音频恢复和存档一致性。

第一轮交付是一张重负载场景的耗时分布图、当前路径的瓶颈证据、最值得重写的模块及预计可回收的毫秒数。证据不足时保留现有发布路径。
