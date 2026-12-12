# 3D 路径下限：无尽模式·浓雾选卡

验收场景：生存模式第一屏第 4 项「无尽模式：浓雾」，同一选卡第一页，不选卡、不开始战斗。设备为 PLC110，分辨率 1080×600、WineD3D / Gladio、3D 开启。只统计画面稳定后的静置区间，主菜单帧率不能替代该场景。实验需要记录温度/热状态；比较时尽量同温、同画面、同 draw/swap，不跨游戏模式。

## 2026-12-04 初始实测

- 加直方图之前，旧修色包同画面取得 10.05 秒、约 6.86 swaps/s；区间里已记到 232.4 ms 的 swap 间隔；随后检查 Android Thermal Status 为 2、SKIN 42.3°C。这组不能直接跟更低温的实验结果比较，也不能单凭热状态归因。
- 添加 1 ms 分桶后，装回 Box64 路径测量：t=146..190、45.16 秒 / 563 个 swap，12.47 swaps/s，约 1857.4 次 `glDrawArrays` / swap。P50 80–<81 ms，P95 99–<100 ms，P99 109–<110 ms，最大 117.7 ms，>50 ms 563/563 (100%)；附近热状态 1。原始 trace 位于 `artifacts/pvzhe-fog-gap-baseline.txt`。
- 样本定义是服务端开始处理相邻 GLX swap 请求的间隔，不是 Android SurfaceFlinger 的物理上屏时间；后者如果需要可单独用系统 trace 核对。分析脚本 `scripts/summarize-swap-gaps.py --start 146 --end 190 <log>`。
- 第一阶段过线标准：同场景静置、热状态可比的 A/B/A 中，P95 至少低于 50 ms，不用偶尔超过 20 fps 代替；报告 P99 和 >50 ms 率。每组至少 300 个间隔，预热、开始/结束截图，分别记录热态。如果译码器不够，继续查每 draw 的提交/上传/同步成本。

## 可并行的两条实验

1. Hangover 11.16 / FEX 2608 的 Noble AArch64/glibc 官方包。与设备现有 rootfs 的 glibc 2.39 匹配。用独立 prefix、独立 Wine 二进制和配置，不改现有 Wine 或玩家存档。使用 `HODLL=libwow64fex.dll` 选择的是 PE32 的模拟模块，不是 x64 ARM64EC 模块。先编译无 CRT 的 DDraw7 HAL 三角形 `scripts/fex-smoke/ddraw7-smoke.c`，分别用 Box64 / 新 Wine 验证；新 Wine 只有真的加载 FEX、原 AArch64 Gladio 并有 GL draw/swap 才算通过。独立 X11/GLX 兼容性与动态库加载未预判通过。
2. 仍用 Box64 的 packed BGRA 实验只压缩独立颜色流的记录：从 stride=32 的两个颜色字段拷至 stride=8，保留原 draw `first`、`gl_VertexID` 和普通顶点属性。数据从 128 B 降到 32 B，实际 orphan 容量上限从约 512 KiB 到约 128 KiB，调用次数不变。对比实际 `glBufferData(NULL)` 时间；若主要是每次调用的固定成本，下一步测试无重叠写入、按页 orphan 的 arena，而不是继续微调大小。即使旧测量的全部 attr 开销都消失，也不应假定单靠这一点便足够跨过验收线。

## 压缩颜色流的对照

| 组 | swaps/s | draw/swap | P95 | P99 | orphan 请求大小 | `glBufferData` 时间 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A1，关闭 | 12.60 | 1860.9 | 99–<100 ms | 108–<109 ms | 约 256 KiB | 初版日志可重算 |
| B2，真正启用 | 7.76 | 1856.6 | 164–<165 ms | 176–<177 ms | 63.8 KiB | 7.22 µs/次 |
| A2，关闭 | 12.03 | 1855.1 | 103–<104 ms | 114–<115 ms | 256.2 KiB | 6.91 µs/次 |

B2 有 636,634/636,634 个 grouped orphan 真正走压缩，和 A1 的静态卡牌区、顶部槽像素逐点 RGB 一致。B2/A2 结束时电池温度均 40.0°C、系统热状态均为 2，但实验未锁频，不能将 B2 的全部劣化归因于压缩。请求容量降 4×，实测 orphan 调用没有省时间，P95 也没有改善，因此**不启用**。此前 B1 因 GLSL 路径仍缓存 ARB 对象触发过严判定，packed n=0，不能用于证明加速或回退。实验开关移到应用私有目录，真机确认已删除，保留默认关闭。

## FEX 可行性进度

- Noble [Hangover 11.16](https://github.com/AndreRH/hangover/releases/tag/hangover-11.16) 镜像传输后按官方资产 SHA-256 核验。只解包到应用私有 `files/fex-smoke/noble`；为隔离的 wine/wineserver 设现有 glibc loader，解决默认 `/tmp/.wine-*` 目录不可写的探针侧适配。依赖预检确认 winex11 使用原 rootfs 的 libX11/libxcb；libxcb 含正确的 Gladio 使用的 X0 地址。
- 在 `adb run-as` 的 SELinux domain（`runas_app`）启动，PE `.text` 的 `mprotect(..., PROT_READ|PROT_EXEC)` 返回 errno 13；这不是翻译器挂掉。将同一 probe 由应用进程启动，同时切换到全新隔离前缀，不改 SELinux 或系统设置，日志确认 `libwow64fex.dll` 加载、FEX 启动并打印 `FEX32_OK`。实际游戏仍未切换。Wine 11 由隔离前缀注册表 `UseEGL=N` 选择与正式包一致的 GLX。
- DDraw7 HAL probe 随后在正常 app domain 加载 FEX，Wine 的 `GL renderer: Gladio`、`Server GLX vendor: Winlator` 来自 probe 线程，DDraw 的 HAL 创建、120 次绘制/搬运 API 返回成功并打印 `DDRAW7_HAL_OK`。但底层日志有 `glBlitFramebuffer` 的 `GL_INVALID_OPERATION`、GL context 清理失败和 FEX 退出时 SEH 栈错误，还没有像素或正常退出验证；这只能证明已接通，不能称为完整图形通过。证据存于 `artifacts/fex-smoke/fex-ddraw.log`。
- 测试 sidecar APK 保存在 `artifacts/fex-smoke/app-fex-sidecar-debug.apk`，Java 中一次性调试入口已移除；设备恢复修色版稳定 APK。下一阶段先修 probe 的呈现和退出，并在克隆游戏数据与独立前缀中跑同一浓雾选卡，测试构建避免并行启动 Box64（sidecar 适合查兼容性，不可用于比帧率）。可在同一 Hangover 切 `HODLL` 做 FEX/WoW64 Box64 对照，再与正式 Box64 全栈基线比较。

## 若换译码器仍过不了 50 ms

比继续调整每 draw 私有 orphan 大小更直接的方案：让本来就驻留在 VBO 的 normalized `GL_BGRA` 颜色属性走正常 GLES 四通道取数，在匹配的顶点着色器输入处做 `.bgra` 解释，避免每 draw 重复发两份颜色切片、转换以及建立私有 VBO。Gladio 两端需协商能力，且应保留对客户端内存、非归一化、旧着色器模式和无法保证 flush 可见性的原路径。准备实现前，先以固定 R/B 不对称的颜色和最小 GL/D3D7 probe 验证地址、VAO 状态、着色器取数与 Vulkan 无关；不能把这个方案的可能收益当成现有测量。
