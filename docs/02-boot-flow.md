# 02 · 启动链路与改造点

> 路径均相对于仓库根 `pvzhe-for-android/`。
> Android 工程根 = `winlator/`，模块目录 = `winlator/app/`。

## 当前打包版的启动与恢复

入口是 `com.pvzhe.hybrid.BootActivity`。准备好容器后，它将 EXE、工作目录、APK 路径和控件配置传给 `XServerDisplayActivity`。以下等待时间从显示页进入前台起算，不包含首次解包。

- 只显示 Wine 桌面或任务栏时仍在等待。首个有类名、可渲染且不属于 `explorer.exe` 的窗口会关闭启动提示。这个条件也允许显示应用自己的错误框。
- 连续在前台等 60 秒仍未出现窗口，可以继续等，也可以结束本次启动，返回启动页。切到后台暂停计时，回来重新计时。等待期间若收到窗口，自动收起提示。
- 启动组件报错、启动进程结束或手动退出后，返回启动页，点击后再启动。重试会重建原生渲染进程，不清除容器、存档或用户设置。
- 真机排查时同时检查 `PVZHE` 日志中的 `setupXEnvironment done`、`map cls=`、`guest launcher exited` 和系统 `events` 缓冲区的 `am_kill`。仅看到 `wineserver` 和 `explorer.exe` 不能说明游戏仍在运行。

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
