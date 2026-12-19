# 05 · 兼容性笔记（实测踩坑记录）

设备：OnePlus PLC110 / 天玑 MT6991 / **Mali** GPU / Android 17 / 4 KB 页
基线：Winlator 11.2 源码 + 杂交版 3.20.1

---

## 1. applicationId 不能随便改（最重要）

`com.xecoy.pvzhe` 试过，**全线失败**。原因不是缺配置，而是 Winlator 的 rootfs
**完全不可重定位**：

| 位置 | 写死的路径 |
| --- | --- |
| `box64` 的 ELF `PT_INTERP` | `/data/data/com.winlator/files/rootfs/lib/ld-linux-aarch64.so.1` |
| `etc/ld.so.cache` | `/data/data/com.winlator/...` |
| 几乎所有 `.so` 的 `RUNPATH` | `/data/data/com.winlator/files/rootfs/usr/lib` |
| `wineserver` / `ntdll.so` / `nsiproxy.so` | tmp 目录、NLS 路径 |
| `etc/fonts/fonts.conf`、`alsa.conf` | 同前缀 |

现象链：改包名 → `box64` exec 报 `ENOENT`（解释器找不到）→ 改 interp 后又报
`wineserver: mkdir /data/data/com.winlator/...`。

**结论**：想用 `com.xecoy.pvzhe`，必须**自建 rootfs**（debootstrap arm64 + 自编
wine/box64 + 重新生成 ld.so.cache）。这就是"自研栈"路线的入场券。

当前选择：`applicationId = com.winlator`，品牌在图标/名称/启动页上做，用户不可见包名。

> 预留能力：`Provisioner.patchBox64Interp()` 可以在设备上原地改写 box64 的
> `PT_INTERP`（只读判断 → 需要才写），为将来换包名留了半条路；但 ld.so.cache 仍需重建。

---

## 2. 画面上下翻转 = flipY，不是屏幕方向

设备上表现为"上下镜像"（不是 180° 旋转）。原因：Vortek（Mali 等非 Adreno）
路径下 native 传给 GLX 的 `flipY` 与 GL 路径相反。

修复：`GLXExtension.updateWindowContent()` 里按驱动取反
（`VortekFlipHack.setInvert(graphicsDriver == vortek)`）。

**教训**：manifest 的 `screenOrientation` 与这个现象无关，改它只会把手机拿反。

---

## 3. 分辨率：不要猜游戏分辨率

踩过的坑：
- 桌面 `800x600` → 游戏窗口更宽 → **右侧被裁**
- 桌面 `auto`（按屏幕 2.2:1 算成 1600x732）→ 游戏变成中间小窗口 + 标题栏乱码（winhandler 中文编码）

正解（当前生效）：
1. 容器桌面固定 **4:3 / 1024x768**（保证大于游戏窗口）
2. 容器 extra `forceFullscreen=1` → 窗口铺满桌面，标题栏消失
3. 渲染层 `ViewTransformation` 用 `min()` 等比 fit 到物理屏 → **任何屏幕比例都不裁切**，只会有黑边

适配逻辑与设备分辨率无关，所以多机型表现一致：
`游戏 4:3 → 铺满 4:3 桌面 → 等比缩放进任意屏幕`。

---

## 4. 16 KB 页对齐

Android 15+ 会检查 ELF 的 `p_align`。NDK 24 默认 4 KB → 启动弹"不符合 16 KB 对齐"。

- 已修：`winlator/app/src/main/cpp/CMakeLists.txt` 加 `add_link_options(-Wl,-z,max-page-size=16384)`，
  自家 5 个 target 全部变成 16384
- 未修：`jniLibs` 里**预编译**的第三方库（pulseaudio、fluidsynth、glib 等）仍是 4096
- 影响面：该弹窗**只在 debuggable 应用上出现**，release 包不弹

---

## 5. `Text file busy` 的坑

`Provisioner` 每次启动都会检查 box64 的 interp。若以 `"rw"` 打开而 box64 正被
上一轮进程占用，会 `error=26 ETXTBSY`，表现为启动卡在 `Starting up...`。

修复：先以 `"r"` 只读判断，确实需要改写才用 `"rw"`；并在启动前清理残留 wine 进程。

---

## 6. 日志

调试版（debuggable）会把 wine/box64 的 stdout/stderr 打到 logcat：

```
adb logcat -s PVZHE:V        # 阶段日志 + wine/box64 输出
adb logcat -G 32M            # 先加大缓冲区，否则会被 60fps 的 Surface 日志冲掉
```

关键阶段标记：`step: setupWineSystemFiles / extractGraphicsDriverFiles /
changeWineAudioDriver / setupXEnvironment / exec pid=...`
