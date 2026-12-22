# pvz-android-packer

将 Windows 游戏打包成独立的 Android APK。自定义内容放在 [app/](app/)，Winlator 的 Android 工程放在 [winlator/](winlator/)，构建产物写入 `output/`。

## 自定义应用

| 文件或目录 | 用途 |
| --- | --- |
| [app/pack.json](app/pack.json) | 应用名称、安装 ID、版本和游戏入口 |
| `app/icon.ico` | 可选应用图标。缺少时提取游戏 EXE 图标，再无可用图标时使用默认图标 |
| `app/game/` | 游戏本体，直接放入 `PlantsVsZombies.exe`、`main.pak`、DLL 和字体 |
| `app/overlay/` | 仅首次初始化时覆盖 Wine C 盘 |
| [app/registry.json](app/registry.json) | 仅首次初始化时预填注册表，无预填时写 `[]` |
| [app/controls.json](app/controls.json) | 开关帧率、WASD 面板和切换按钮、输入法、虚拟键盘 |

打包器自动识别已验证的经典杂交版 3.20.1 原始 EXE，选择 [Gladio 直接渲染](docs/48-gles-scene.md) 和 [Box64 扫描优化](docs/59-dual-scan.md)，保留原始 EXE。其他游戏默认使用通用配置。具体条件及手动覆盖见[打包指南](docs/15-packager-quickstart.md)。

[controls.json](app/controls.json) 只需填写五个布尔开关。左上角显示帧率，右上角依次显示「键盘」「输入法」「WASD」。「键盘」直接向游戏发送按键，「输入法」用于输入文字。右下角方向键默认显示。希望初始隐藏并保留切换按钮时，将 `wasd` 改为 `false`，保留 `wasdSwitch` 为 `true`。打包版不提供 Winlator 侧栏，游戏结束后直接退出应用。

**覆盖升级时**保持安装 ID 和签名不变。默认容器标识为 `default`，不同安装 ID 的应用各自使用私有目录。旧测试容器 `pvzhe-classic` 不迁移，切换时会重新初始化。后续升级时，程序保留原有 C 盘数据和注册表，完整替换游戏目录，并使用新版控件。请把存档放在 C 盘，游戏目录内的本地文件会在升级时清除。

## 快速打包

准备 Python 3.10+、JDK 21 和 [Android 构建工具](docs/03-build-env.md)，将 `zstd` 加入 PATH。在仓库根目录运行以下命令。

```powershell
python -m pip install Pillow
pwsh -File scripts/check-env.ps1 -CustomId
python scripts/pack-game.py --validate-only
python scripts/pack-game.py
```

默认打包本仓库的 `app/`，生成 Debug APK、SHA-256 校验文件和构建报告，不自动安装。发布版使用 `--variant release`，需要配置签名并提高版本编号。详见[打包、版本号与签名指南](docs/15-packager-quickstart.md)。

## 打包其他游戏

```powershell
python scripts/pack-game.py init 'D:\my-game' --name '我的游戏' --exe 'D:/Game/Game.exe'
# 将 Game.exe 和相关文件放进 D:\my-game\game\
python scripts/pack-game.py 'D:\my-game' --version 1.2.3 --validate-only
python scripts/pack-game.py 'D:\my-game' --version 1.2.3
```

新建项目只需初始化一次。应用安装 ID 由 `id` 指定，内部的 `com.winlator` 引用保持原样。自定义 ID 目前仅支持 Android 主用户。仓库中的游戏和覆盖文件默认不入库，配置和 `icon.ico` 会由 Git 跟踪，请勿将密码或私人数据写入配置。

## 上游与许可

本项目基于 [Winlator](https://github.com/brunodev85/winlator) 开发。参见[上游说明与第三方致谢](winlator/README.md)、[LGPL-2.1 许可证](LICENSE)和[早期 PvZ 构建记录](PVZHE.md)。
