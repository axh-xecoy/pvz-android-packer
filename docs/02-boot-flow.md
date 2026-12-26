# 02 · 启动链路与改造点

[文档索引](README.md) · [启动方式](15-packager-quickstart.md#选择启动方式) · [运行配置](compatibility.md)

路径均相对于仓库根目录。Android 工程位于 `winlator/`，应用模块位于 `winlator/app/`。

## 当前打包版的启动与恢复

入口是 `com.pvzhe.hybrid.BootActivity`。准备好容器后，它将 EXE、工作目录、APK 路径和控件配置传给 `XServerDisplayActivity`。以下等待时间从显示页进入前台起算，不包含首次解包。

配置[文件管理](exports.md)后，玩家可以在执行游戏命令前选择另一条路径。部署过程中点选会先完成部署，然后直接进入文件管理。若 Wine 已在启动，`pack-launch.exe` 在创建进程前通过本次启动专用的临时文件请求许可。Android 主线程先隐藏入口，再回复启动或取消。启动助手收到取消信号后退出，管理器等待 Wine 释放容器才允许访问文件。缺少许可或超时时禁止执行游戏命令。文件管理关闭后退出当前任务。

- 打包版按 Wine 窗口的 `WM_CLASS` 与目标 EXE 文件名匹配，忽略大小写。首个匹配的可渲染窗口映射后，开始采样游戏画面。游戏窗口仍为黑屏时保留加载页。检测到可见画面后，停止采样，进度条和百分比从当前值平滑走到 100%（约 500 毫秒），停留约 100 毫秒后移除加载页。
- 连续在前台等 60 秒仍未检测到游戏画面，可以继续等或退出。切到后台暂停动画，回到前台后继续。等待超时从回到前台时重新计时，检测到画面时自动收起提示。
- 未指定启动命令时，启动助手等待游戏 EXE 结束。使用命令时，先等待命令结束，再检查目标游戏是否仍在运行，若仍在运行则等待它退出。游戏结束或手动退出后，打包版关闭当前任务。再次启动不清除容器、存档或用户设置。
- 真机排查时同时检查 `PVZHE` 日志中的 `setupXEnvironment done`、`map cls=`、`guest launcher exited` 和系统 `events` 缓冲区的 `am_kill`。仅看到 `wineserver` 和 `explorer.exe` 不能说明游戏仍在运行。

## 从游戏打开网页

游戏在前台运行时，可以通过 Windows 默认浏览器关联打开网页。例如，游戏可以用下面的调用打开一个发布页。

```cpp
ShellExecuteW(nullptr, L"open", L"https://example.com/releases?v=1#latest",
              nullptr, nullptr, SW_SHOWNORMAL);
```

打包版将 Wine 容器中默认的 HTTP 和 HTTPS 打开命令指向 `winhandler.exe /url`，避免内置 `winebrowser.exe` 转发部分短链接时丢失请求。已有容器会在升级后首次启动时更新默认关联，保留自行指定的处理程序。Android 通过 `ACTION_VIEW` 打开网址，优先使用默认浏览器。未选定浏览器时由系统处理。返回方式取决于浏览器，也可以从最近任务切回游戏。

- 仅转发 HTTP 和 HTTPS 网页。不会将本地文件、自定义协议或 Android Intent 链接交给外部应用。
- 游戏自己发出的网络请求、内嵌网页和直接启动指定浏览器 EXE 的操作不经过这条通道。打包器不检测版本，也不代替游戏下载安装更新。
- 手动验证时，可用 `scripts/pack-smoke/make-demo.py` 的 `--browser` 选项生成 32 位测试程序。将生成的 `D/离线 演示/启动测试.exe` 复制为独立测试项目的 `game/Probe.exe`，将 `exe` 设为 `Probe.exe`。分别启动两次，选「是」测试 22 字节短链接，选「否」测试带查询参数和片段的长链接。检查手机浏览器收到的地址和切回后的窗口，测试域名无需能访问。

## 早期设计参考

```
Launcher（桌面图标）
 └─ BootActivity  ← 新写，唯一 android.intent.action.MAIN + LAUNCHER
     ├─ 首次运行 → Provisioner（解包 / 建容器 / 装游戏 / 写配置）
     └─ 每次启动 → 检查就绪 → startActivity(XServerDisplayActivity)
                     intent.putExtra("container_id", 1)
                     intent.putExtra("shortcut_path", "/home/xuser/Desktop/PvZ.lnk")
                     └─ XServerDisplayActivity（上游，不改渲染）
                         └─ XServer → Wine → PlantsVsZombies.exe
```

## 上游契约（不要改，直接用）

`winlator/app/src/main/java/com/winlator/ShortcutsFragment.java`：

```java
Intent intent = new Intent(activity, XServerDisplayActivity.class);
intent.putExtra("container_id", shortcut.container.id);
intent.putExtra("shortcut_path", shortcut.file.getPath());
activity.startActivity(intent);
```

`XServerDisplayActivity` 在 manifest 里是 `exported="false"` —— **这正是为什么要 fork**：
外部壳子 App 调不起来它。

## 改造点清单

| # | 文件 | 改动 | 阶段 |
| --- | --- | --- | --- |
| 1 | `winlator/app/src/main/AndroidManifest.xml` | `MainActivity` 去掉 LAUNCHER；新增 `BootActivity` 为唯一入口；删 `XrActivity` | P0 |
| 2 | `winlator/app/src/main/java/com/winlator/boot/BootActivity.java` | 新写：Splash + 就绪检查 + 直启 | P0 |
| 3 | `winlator/app/src/main/java/com/winlator/boot/Provisioner.java` | 新写：解包 rootfs / 建容器 / 装游戏 / 生成快捷方式 / 写标记 | P0 |
| 4 | `winlator/app/src/main/java/com/winlator/container/ContainerManager.java` | 增加 `createPresetContainer()`，绕过新建容器对话框 | P0 |
| 5 | `winlator/app/src/main/res/values/strings.xml` | 品牌替换（含 `app_name`） | P1 |
| 6 | `winlator/app/src/main/res/mipmap-*` | 换图标（源：`E:\Work\pvzHE\icon\`，旧包 `pack/res/mipmap-*`） | P1 |
| 7 | `ContainersFragment` / `ShortcutsFragment` / `SettingsFragment` / `InputControlsFragment` / `ControlsEditorActivity` / `AboutDialog` | **删除**（连同 layout / menu 资源） | P1 |
| 8 | `XServerDisplayActivity` | 去掉"容器设置 / 任务管理器 / 输入编辑器"入口；返回键改为退出确认 | P1 |
| 9 | `winlator/app/src/main/assets/pvzhe/game/` | 游戏载荷（gitignore），首次解到 `D:\PvZ` | P0 |
| 10 | `winlator/app/src/main/assets/pvzhe/pvz.icp` | PvZ 专用触控配置 | P2 |
| 11 | `services/ForegroundService` + `BootActivity` | 保活策略：切后台不销毁容器 | P2 |
| 12 | `BootActivity` | 启动超时提示，退出后由用户手动重试 | P2 |

## 预置容器配置（写死，不弹窗）

来自旧包可用值 `Build-New\android-pack\pack\assets\default_container_config.json`，
在 11.2 上建议调整如下：

| 项 | 建议值 | 理由 |
| --- | --- | --- |
| screenSize | `800x600` | 游戏原生比例，翻译开销最小 |
| graphicsDriver | `turnip` | 骁龙；天玑/麒麟回退 `virgl` |
| dxwrapper | **`d8vk`**（旧包用的 wined3d） | 专转 D3D8，帧数更好 |
| audioDriver | `alsa`，延迟调高 | bass/fmod 易爆音 |
| box64Preset | `PERFORMANCE` / 自定义 Big-Block | 单线程瓶颈 |
| envVars | `WINEESYNC=1`、`MESA_GL_VERSION_OVERRIDE` 按需 | 兼容性兜底 |
| drives | `D:` → app 外部私有目录 | 游戏可外部更新，不必重装 APK |

## 首次安装策略

| 方案 | 用户等待 | 实现 | 采用 |
| --- | --- | --- | --- |
| A. 现装现解（上游流程） | 60–120 s | 直接调 `RootFSInstaller` | P0 先用 |
| B. 预烘焙前缀 | 15–30 s | 真机跑一次 → 打包 `filesDir` → 首次只解压 | **P2 目标** |
| C. 出厂预置 | 0 s | 需 root / 定制 ROM | 不做 |

## 触控方案

- 让触摸 = **绝对坐标鼠标**：点哪光标到哪 + 左键，适合 PvZ 的"点卡片 → 点格子"
- 覆盖层只留：`右键`（铲子/取消）、`鼠标模式切换`、`退出`
- 进游戏引导开 **自动收集阳光**（游戏内控制台），可砍掉大部分点击
- 实现走上游数据驱动的 `.icp`（`assets/inputcontrols/profiles/` + `InputControlsManager`），不改渲染

## 风险与验证方法

| 风险 | 验证 | 兜底 |
| --- | --- | --- |
| 中文字体（`gdi42.dll` 是 Windows 专用钩子） | 进主菜单看文字 | 字体装进 prefix `C:\windows\Fonts` + 写注册表 |
| `wininet.dll` 联网检查导致白屏 | 首次启动观察 | 容器 hosts 屏蔽域名 / 断网启动 |
| 32 位 PE 跑不起来 | `wine` 日志看 wow64 | 换容器 Wine 版本 / 改 Box64 preset |
| d8vk 花屏 | 对比 dxvk-2.4.1 | 容器配置回落 `dxvk` |
| 后期卡顿 | 无尽模式 30 波测帧 | 降分辨率 / Big-Block / 绑大核 |
| 音频爆音 | 放技能/收阳光 | ALSA 延迟 90 ms 起 |
