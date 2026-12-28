# 文档索引

[返回项目首页](../README.md) · [第一次打包](../README.md#打出第一个-apk) · [开发与实测记录](#开发与实测记录)

## 打包作者指南

| 任务 | 文档 |
| --- | --- |
| 安装开发工具、检查环境 | [构建环境](03-build-env.md) |
| 新建项目、设置名称与图标、用 BAT 或启动器启动游戏 | [项目配置](15-packager-quickstart.md) · [启动方式](15-packager-quickstart.md#选择启动方式) |
| 添加随机提示、用重复条目提高命中率 | [加载小贴士](15-packager-quickstart.md#加载小贴士) |
| 编辑 `controls.json`、布置按钮、制作 SVG 图标 | [控件指南](controls.md) · [键盘和鼠标映射表](controls-bind.md) |
| 预置存档、覆盖 C 盘、设置注册表 | [首次初始化与版本更新](initialization.md) |
| 设置加载页的文件管理入口，允许玩家导入、导出和恢复文件 | [开放目录与文件管理](exports.md) |
| 构建 Debug 或 Release、配置签名、递增编号、找到 APK | [构建与发布](release.md) |
| 排查黑屏、缺字、全屏和 3D 问题 | [兼容性与运行配置](compatibility.md) |
| 处理网页跳转、确认游戏窗口和退出时机 | [启动与恢复](02-boot-flow.md#当前打包版的启动与恢复) · [手机浏览器](02-boot-flow.md#从游戏打开网页) |
| 维护 `schemaVersion` 为 1 的旧式项目 | [传统 C/D 盘布局](drives.md) |
| 修改运行时、核对安装 ID 和原生库对齐、执行验证 | [Android 运行时与验证](runtime.md) |

## 开发与实测记录

想了解项目相对 Winlator 做过哪些优化，先读[优化回顾](65-optimization-retrospective.md)。关心实际帧率，先看[双机复测](78-release-321.md)和[原始数据](benchmarks/)。下面按问题归类，文件名保留原编号，方便对照提交和旧链接。

实验记录对应当时的版本、设备和测试场景。文中出现的旧路径、临时补丁和实验参数可能已经停用。当前默认行为以[打包作者指南](#打包作者指南)为准。

### 架构与交接

| 主题 | 记录 |
| --- | --- |
| 项目起点 | [基线选择](00-baseline.md) · [验收标准](01-seamless-spec.md) · [初期路线图](04-roadmap.md) · [通用打包器设计草案](14-reusable-packager-design.md) |
| 窗口与兼容性 | [启动链路](02-boot-flow.md) · [兼容性笔记](05-compatibility-notes.md) · [画面适配与输入](06-display-and-input.md) |
| 早期性能排查 | [分层量测](07-performance.md) · [交接简报](08-handoff-brief.md) · [证据复核](09-analysis-review.md) · [修复记录](10-fix-log.md) |
| 阶段交接 | [12 月 3 日交接](11-handoff-20261203-2211.md) · [后续修复](12-fix-20261203-2300.md) |
| 后续方案 | [早期独立管理器设想](68-exports-plan.md) · [重负载优化路线](70-heavy-scene-roadmap.md) |
| 启动扩展设想 | [游戏启动前运行修改器（实验性，未启用）](prestart-experiment.md) |

### 浓雾选卡与 DirectDraw

| 主题 | 记录 |
| --- | --- |
| 测试场景 | [选卡基线](13-fog-floor.md) · [渲染路径评估](16-renderer-study.md) · [调度与整帧回传](17-fog-scheduling.md) |
| 实验工具 | [DirectDraw 诊断模块](../scripts/native/ddraw-lab/README.md) · [Gladio 环形缓冲区等待测试](../scripts/native/README-ring-wait.md) |
| 减少渲染开销 | [GPU 复制](18-fog-gpu-copy.md) · [D3D7 提交](19-fog-submission.md) · [图集合批](20-fog-atlas.md) · [桌面 DX 补丁](21-dgvoodoo.md) |
| 分解帧时间 | [阶段计时](22-fog-phases.md) · [ARM64 离屏回放](23-fog-native-replay.md) · [真实纹理验证](24-fog-residency.md) · [CPU 热点](25-fog-cpu.md) |
| 主线程与队列 | [计数循环](26-fog-count.md) · [线程调度](27-fog-threads.md) · [Gladio 队列](28-fog-ring.md) · [主线程热点](29-fog-hot.md) |
| 冷启动与缓存 | [首次进关](30-fog-warmup.md) · [持久缓存](31-fog-cache.md) · [3.20.1 优化版](32-classic-release.md) |

### 骁龙与原生渲染

| 主题 | 记录 |
| --- | --- |
| Adreno 619 | [闪屏与恢复](33-adreno-session.md) · [CPU 和 D3D7 开销](34-adreno-cpu.md) · [图集合批](35-adreno-atlas.md) |
| 直接提交 | [ARM64 同步回传](36-adreno-direct.md) · [Gladio 上下文](37-adreno-gladio.md) · [分段提交](38-adreno-segments.md) · [绘制间隔](39-adreno-intervals.md) |
| GLES 方案 | [直接渲染](48-gles-scene.md) · [主线程热点](49-gles-cpu.md) · [等待与共享内存回收](57-gles-handoff.md) |

### Wine、Box64 与 ARM64

| 主题 | 记录 |
| --- | --- |
| 指令与兼容层 | [循环和调用](40-box64-arm64.md) · [32 位与 WoW64](41-box64-width.md) · [Sarek](42-sarek.md) · [Wine 文件与同步](43-wine-io.md) |
| 替代架构 | [Box64 变体](44-box64-variants.md) · [纯 32 位 Wine](45-wine32.md) · [ARM64 版 Wine](46-arm-wine.md) · [原生 Wine 与 Gladio](47-arm-gladio.md) |
| 转译器对照 | [自编版启动](50-box64-audio.md) · [CMP 和信号](51-box64-signals.md) · [比较与回跳](52-box64-loops.md) · [连续分支](53-box64-dispatch.md) |
| 热点与双机验证 | [连续扫描](54-box64-scan.md) · [成组扫描](55-box64-paired.md) · [首进停顿](56-box64-entry-profile.md) · [近调用返回](58-box64-return.md) · [双机对照](59-dual-scan.md) |
| 预转译探索 | [打包时预转译](60-box64-pretranslation.md) · [采样选区](61-aot-region.md) · [稀疏扫描](62-box64-split8.md) · [选卡实测](63-split8-game.md) |

### 启动、后台与实际对局

| 主题 | 记录 |
| --- | --- |
| 启动与片头 | [启动到选卡](66-startup-to-fog.md) · [图形查询](67-gladio-startup.md) · [片头七秒](69-gladio-logo.md) · [EA 标志淡入淡出](79-intro-fade.md) |
| 镜头平移 | [抽奖盒子开场与 GLX 纹理同步](80-glx-handoff.md) |
| 后台与音频 | [DirectSound 的战斗性能与启动音频](81-directsound.md) · [后台恢复](64-background-resume.md) · [Wine ALSA 调查稿](winealsa-issue-draft.md) · [Bugzilla 草稿](winealsa-bugzilla.txt) |
| 忧郁南瓜头 3 | [双机基线](71-pumpkin.md) · [混合状态](72-blend.md) · [绘制批次](73-scene-runs.md) · [长帧与重进](74-scene-cpu.md) · [字节指令对照](75-scene-byte.md) |
| 图鉴与整体验收 | [首开图鉴](76-almanac.md) · [纹理搬运](77-atlas-pixels.md) · [3.21 双机复测](78-release-321.md) |
| 挑战模式 | [二倍速战斗与翻页计时](82-challenge-timing.md) · [Box64 32 位间接调用优化](83-box64-leaf32.md) · [二倍速的优化空间与取舍](84-battle-budget.md) |
