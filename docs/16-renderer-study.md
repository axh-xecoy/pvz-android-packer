# 经典杂交版的 3D 渲染路径评估

2026-12-20，PLC110，MT6991，Mali-G925-Immortalis MC12。研究约束为保留游戏内 3D、原有分辨率、窗口适配和触控。没有切换已安装游戏的后端或修改注册表。后续的骁龙实测见 [Adreno 619 和后台恢复](33-adreno-session.md)。

## 结论

[Sarek 32 位双机实测](42-sarek.md)中，天玑需要处理 Vortek 能力声明和画面方向，骁龙 Turnip 仍有镜像和颜色错误。暂时保留原来的 3D 后端。

[Adreno 619 主线程与 D3D7 实测](34-adreno-cpu.md)显示，修正闪屏后，浓雾选卡第一页平均每帧 77.36 毫秒，游戏主线程运行占 72.78 毫秒。另一轮计时中，D3D7 绘制调用是已测出的最大单项。下一步优先减少游戏主线程逐次提交的工作量。

[优化版 Release 6040013](32-classic-release.md)已将向量计数、透明像素处理、延迟读回、D3D7 合批和 Gladio 整包提交接入独立预设。下文的早期实验结论按各轮当时的配置记录。

[Box64 缓存与透明像素实测](31-fog-cache.md)确认了跨进程缓存命中。关闭详细日志后的只读配置仍慢于当前配置。透明像素优化有望缩短首次加载，选卡阶段仍有大量图集切页。

[首进与重进对照](30-fog-warmup.md)定位到首次加载时的透明像素处理热点。卡牌到位后的速率变化还与主线程就绪排队有关。[Box64 指令归类](29-fog-hot.md)进一步区分了游戏逻辑、Wine 调用与转译器本体。

[Gladio 队列对照](28-fog-ring.md)显示，合批和向量计数同时开启时，整包发布配合空队列短睡让浓雾选卡从每秒提交 29.63 次提高到 39.94 次。原始计数下未见稳定收益，通用包保留原等待策略。

[主线程 CPU 采样](25-fog-cpu.md)显示，合批后游戏内一个计数循环约占主线程 CPU 样本的 35%。[实际纹理与同帧对照](24-fog-residency.md)验证了 ARM64 旁路的增量上传，尚未接管窗口显示。

[D3D7 调用分段实测](22-fog-phases.md)记录了逐次提交与图集合批的帧时间和线程排队时间。[ARM64 离屏回放](23-fog-native-replay.md)用三帧真实命令和合成纹理验证了跨页合批与双进程传输。

[后续的调度和像素对照](17-fog-scheduling.md)记录了单机绑核实验的适用范围、整帧回传的去向和相邻绘制的状态变化。实验中的核心编号没有用作打包默认值。

优先在现有 WineD3D → Gladio → 系统 GLES 驱动路径中减少上游状态切换和同步。下一步若开发专用路径，让它只接管已验证的 D3D7 绘制子集，最终仍由原来的 X11 窗口和 Android 合成器显示。任何不能保持 3D 的候选均不启用。原版 3D 路径是回退目标。

[GameProfile](../winlator/app/src/main/java/com/pvzhe/hybrid/GameProfile.java) 默认组合是 `vortek,gladio`、`wined3d` 和 Wine 内建 `ddraw`。前两个名字分别指向 Vulkan 和 OpenGL 路径。XServerDisplayActivity 启动 Vortek 服务不意味着 WineD3D 每一帧都经过 Vulkan。现有 GL 请求计数、GLX 交换记录和 GLES 调用指向 Gladio。

| 路径 | 设备与驱动 | 适配和性能判断 |
|---|---|---|
| 当前 WineD3D + Gladio | 使用手机提供的 GLES。在本机是 Arm 驱动，兼容的骁龙上可走 Adreno GLES | 已有[浓雾实测](13-fog-floor.md)。保留窗口和 3D 行为，先优化这一条 |
| D3D7 专用路径 + 原生 GLES | 同样使用厂商驱动。需有 ARM64 端执行绘制，尽早把批次传出 x86 客户端 | 有机会减少 WineD3D 状态处理和请求数量。尚无游戏内实现或帧率证据 |
| D7VK 1.11 + Vortek + 系统 Vulkan | 本机驱动存在能力缺口，旧测试出现 DirectDrawCreateEx 失败 | 不作为本机默认。D7VK 仍有 D3D9 后端、DDraw 交互和呈现适配成本 |
| D7VK + Turnip | 只在支持对应 Adreno 型号的构建上评测 | 需要骁龙实机逐项确认 Vulkan 能力、加载的驱动和显示路径。不能外推到 Mali |
| WineD3D + Zink + Vulkan | Zink 把 OpenGL 转为 Vulkan | 仍保留上游的 WineD3D 提交工作。没有同机收益证据，优先级较低 |

[Turnip 是 Mesa 的 Adreno Vulkan 驱动](https://docs.mesa3d.org/drivers/freedreno.html)，与高通随系统提供的驱动分开比较。[Zink 的作用和依赖见 Mesa 文档](https://docs.mesa3d.org/drivers/zink.html)。比较的基本单位应为同一设备上的完整渲染路径，不能仅按芯片品牌排序。

### 本机 Vulkan 风险

`adb shell cmd gpu vkjson` 报告 Vulkan 1.3.278，普通 `robustBufferAccess` 为真，但扩展列表不含 `VK_EXT_robustness2` 或 `VK_KHR_robustness2`。基础特性中 `fillModeNonSolid`、`shaderClipDistance`、`shaderCullDistance`、`textureCompressionBC` 为假。本项目内置的 [D7VK 1.11](https://github.com/WinterSnowfall/d7vk/blob/v1.11/README.md) 使用 DXVK 的 D3D9 后端。其[声明的 D3D9 基线](https://github.com/WinterSnowfall/d7vk/blob/v1.11/VP_DXVK_requirements.json#L191-L219)包括上述特性和 robustness2。能力不符是兼容性风险，历史启动失败的唯一原因没有被隔离确认。直接编写只使用真机现有功能的 Vulkan 渲染器不必继承 D7VK 的全部要求。

本项目 [Vortek 查询层](../winlator/app/src/main/cpp/vortekrenderer/src/vulkan_helper.c) 会将部分客体查询值改成支持，例如 `robustBufferAccess2` 和 `nullDescriptor`。[创建设备时](../winlator/app/src/main/cpp/vortekrenderer/src/request_handler.c) 又移除了对应结构。因此客体枚举结果不能独立证明驱动正确实现这些功能。未改动该兼容逻辑。

## 离屏验证

[原生探针](../scripts/native/gles-batch.c) 通过 EGL pbuffer 使用系统 OpenGL ES 3.2，驱动 r49p1。1080×600，1,850 个 52×56 的合成图块，静态顶点，深度测试、透明混合、加法混合。每 50 个图块才改变状态，允许保序合批。共 5 轮轮换顺序，每项每轮预热 4 帧，计时约 460 ms。帧末 glFinish，因此墙钟包含等待。表中每列取 5 轮对应统计量的中位数，P95 并非合并所有帧后的分位数。

| 图块/批 | 绘制/帧 | 总样本 | P50 ms | P95 ms | 提交线程平均 CPU ms |
|---:|---:|---:|---:|---:|---:|
| 1 | 1850 | 524 | 4.15 | 6.13 | 2.00 |
| 2 | 925 | 633 | 3.40 | 5.15 | 1.55 |
| 10 | 185 | 841 | 2.55 | 4.22 | 1.04 |
| 50 | 37 | 873 | 2.51 | 4.04 | 0.95 |
| 1，加一次整帧 RGBA 读回 | 1850 | 227 | 9.87 | 12.10 | 6.74 |

25 组末帧均与单次绘制的参考图逐字节相同。热状态开始和结束都为 0。驱动启动时输出一次读取 large_page_conf 失败的提示，EGL 初始化、GL 错误检查和图像校验均通过。详细数字见[原始数据](benchmarks/plc110-gles-batch.csv)。

这组数据只回答原生驱动处理这份合成工作量的成本。游戏有动态顶点、不同贴图、混合与矩阵状态、模拟执行、窗口和输入开销。合成负载刻意适合合批，不能直接用它推算游戏 FPS，也不能用游戏帧时间减去探针耗时估算纯转译耗时。[Arm 关于流水线、读回与合批的说明](https://developer.arm.com/community/arm-community-blogs/b/mobile-graphics-and-gaming-blog/posts/mali-performance-1-checking-the-pipeline)可辅助理解同步成本。

### 实际游戏的优化顺序

1. 先在原 GL 路径采集相邻绘制的纹理、采样、矩阵、渲染目标、裁剪和混合状态。前次详细样本 Bprof 共 107 个交换，平均每帧约 1,845 次绘制、1,724 次纹理绑定、1,845 次矩阵更新和 11,075 次缓冲区绑定。调用次数不等于不同状态数量。统计连续可合并长度，不跨半透明顺序、写后读或渲染目标边界。
2. 核实每帧一次的 glGetTexImage 来自哪张纹理、读多少字节、何时需要返回。该调用在 Bprof 约 10.6 ms/帧，包含等待。后续真机采样确认了 2,592,000 字节的整帧读回，见文末。若属于 CPU 锁定或游戏 3D 加法混合自检，需要保留读回的正确时序和颜色。优先消除能证明多余的读后立即回传。
3. 如果能保序合批，尽量放在 WineD3D 发出逐个 GL 请求之前。只合并 Android 端最后一次绘制仍会保留上游 CPU 成本。若尝试专用 D3D7 路径，先验证设备枚举、贴图锁定、Blt/Flip、色键、深度与透明混合以及资源丢失恢复。首个原型以完整场景为开关，不在两套后端间混用未经同步的纹理。
4. 目标为 24 次提交/秒时，每帧约 41.7 ms。现有同屏 AB 为 15.32 次/秒，平均约 65.3 ms，需要再省约 23.6 ms。额外线程样本中游戏主线程单独占用约 51 ms CPU/帧。应实测上游省下的工作量，不能按离屏探针的倍数承诺三倍性能。

## 窗口与 3D 验收

- [GLRenderer.refreshSceneRect](../winlator/app/src/main/java/com/winlator/renderer/GLRenderer.java) 从 X 窗口树确定客户区，[TouchpadView.updateXform](../winlator/app/src/main/java/com/winlator/widget/TouchpadView.java) 用同一缩放和偏移反算点击。复用原 drawable、坐标和输入层。在 2800×1272 横屏上，1080×600 等比显示理论宽约 2290 像素，两侧各约 255 像素。检查首尾卡、上沿菜单、底部按钮、输入层、切后台恢复和窗口/全屏切换。
- [Gladio](../winlator/app/src/main/cpp/gladiorenderer/src/gl_context.c) 按几何绘制和颜色复制更新方向，[GLXExtension](../winlator/app/src/main/java/com/winlator/xserver/extensions/GLXExtension.java) 决定翻转并保留 RGBA。新增批处理指令也要标记真实几何绘制，最后一次 blit 不能覆盖该信号，空交换保留上一帧方向。Vortek 走 [GPUImage](../winlator/app/src/main/java/com/winlator/renderer/GPUImage.java) 的硬件缓冲路径，不能直接继承 GLX 方向逻辑。用角标、红蓝不对称颜色、文字和准星核对方向与通道。
- [registry.json](../app/registry.json) 的 Is3D 和 Test3D/DisplayGUID 只在首次初始化写入。已有存档升级时不覆盖。更换设备实现可能触发游戏重新自检，必须同时验证全新容器、已有容器升级和重启。要求游戏内 3D 保持开启，有真实 3D 绘制、混合和读回证据，文字、雾层及叠加特效正确。仅有勾选框或注册表值不算通过。窗口化与关闭 3D 是独立操作。
- 比较手机时分别记录系统 GLES、系统 Vulkan 和实际可加载的 Turnip 版本。在同机同画面、同温度范围执行 A/B/A，选卡第一页每组至少 300 个间隔，记录 P95、P99、超过 50 ms 比例及真实场景截图。离屏和全游戏分别报告。

### 在其他 Android ARM64 设备复测

使用 Android NDK 的 aarch64-linux-android26-clang 编译上述 C 文件，命令见文件头。通过 adb 将可执行文件放在专用临时路径，执行一次后删除。程序不需要安装 APK 或接触存档。只使用同一版本探针与同类运行环境的数据比较，特别记录驱动、温度和并发 GPU 负载。

## 2026-12-20 补测收包等待和整帧读回

PLC110 独立调试包，1080×600，浓雾选卡第一页，固定同一局且不选卡。全新容器中 Is3D=1，FailureReason 为空。详细采样中约 1849–1860 次 glDrawArrays/交换，每次交换一次 glGetTexImage。实际纹理为 1080×600 的 BGRA，类型为 GL_UNSIGNED_INT_8_8_8_8_REV，每次 2,592,000 字节。启动时另有 4×4 的自检读回。两者不能混用缓存或跳帧。

测试包只在每秒采样时读取私有目录的实验开关。收包实验在包头未就绪时最多执行 128 次 ARM yield 指令并检查写指针，再回到现有等待路径。读回实验对不超过 4 MiB 的四字节 BGRA 图像复用连接的输出缓冲区，原地交换红蓝时跳过对绿和透明度的重复写入。保持原有同步、读回次数和传输协议。

下表为同一进程按时间顺序测得的 Gladio 交换请求，关闭逐请求计时。每段切换后留出至少 3 秒，再取 24 或 25 个采样窗口。系统热状态均为 0，未锁频。P95、P99 为 1 ms 桶的下界。

| 设置 | 间隔数 | 交换/秒 | P95 (ms) | P99 (ms) |
| --- | ---: | ---: | ---: | ---: |
| 基线 | 435 | 17.99 | 69 | 73 |
| 复用读回缓冲区 | 396 | 16.37 | 82 | 87 |
| 两项同时开启 | 320 | 13.19 | 82 | 84 |
| 仅收包短等待 | 321 | 13.21 | 82 | 85 |
| 基线复测 | 323 | 13.32 | 81 | 85 |
| 复用读回缓冲区复测 | 292 | 11.59 | 101 | 107 |
| 最后一次基线 | 278 | 11.02 | 104 | 108 |
| 同一进程切后台后恢复，基线 | 373 | 17.64 | 71 | 74 |

第二轮复测的两段不足 300 个间隔，只作趋势参考。最后一行取恢复后的连续 21 个窗口。首次复用实验期间，设置不变，前 13 个窗口每秒 18–21 次，后 10 个窗口每秒 12–14 次。游戏主进程每次交换的 CPU 时间从初始约 51 ms 变到首次基线复测约 65 ms。另抽样 95 次线程 stat，50 次两个线程的最近运行核都为 CPU 7。该字段只反映最近一次调度，无法证明同时争用或因果关系。切后台约 3 秒再恢复后，原进程同一画面短期回到 17.64 次/秒。后续需要结合调度时间线、频率和 GPU 等待，区分持续负载下的系统调度和程序开销。

两项实验均未证实有稳定增益，未带入正式版。没有关闭 3D，也未降低分辨率、跳过读回或调整系统调度。启动故障注入后、首次注册表导入前便升级的测试容器触发了游戏 3D 自检失败，已排除其全部性能数据。升级不会补写初始化注册表。
