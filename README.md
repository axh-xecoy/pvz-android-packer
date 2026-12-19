# pvz-android-packer

把已有的 Windows 游戏目录打成可独立安装的 Android APK。支持 D 盘资源、C 盘增量、应用名、图标和安装 ID；不会自动安装 APK，也不会替换手机上的稳定版。

仓库直接包含 Android、Gladio 和 Vortek 源码，克隆后在根目录开发、提交和构建。无需初始化子模块。通用入口是 [pack-game.py](scripts/pack-game.py)。

## 打包经典杂交版

日常只需编辑 [payload/](payload/)。将自己的游戏文件放到 `payload/game/`，按需创建 `payload/overlay/`。包名、名称、版本和启动路径在根目录的 [pack.json](pack.json) 中。

| 输入 | 用途 |
| --- | --- |
| `payload/game/` | 游戏本体，直接放入 `PlantsVsZombies.exe`、`main.pak`、DLL 和字体 |
| `payload/overlay/` | 仅首次初始化时覆盖 Wine C 盘，之后不补回缺失文件 |
| [payload/registry.json](payload/registry.json) | 仅首次初始化时预填注册表，无预填时写 `[]` |
| [payload/controls.json](payload/controls.json) | 控制文字输入、WASD 和帧率显示 |

**更新规则** 保持安装 ID、签名和 `packId` 不变。升级时保留原有 C 盘数据和注册表，完整替换游戏目录，控件以新版本为准。即使新版增加了初始化文件或注册表项，已有玩家也不会收到。请把需要长期保存的数据放在 C 盘，游戏目录内的本地文件会在升级时清除。

在仓库根目录运行以下命令。只传打包参数时默认使用这里的项目。

```powershell
python scripts/pack-game.py --validate-only
python scripts/pack-game.py --variant release
```

Release 需要[配置签名](docs/15-packager-quickstart.md)。后续升级应提高版本编号。游戏和覆盖文件默认不入库，两个 JSON 是可跟踪的配置，请勿写入密码或个人信息。

## 打包其他游戏

使用 Python 3.10+、JDK 21 和 [Android 构建工具](docs/03-build-env.md)。新项目默认使用独立安装包名，需要在 PATH 中提供 `zstd`。在仓库根目录运行以下 PowerShell 命令。

```powershell
pwsh -File scripts/check-env.ps1 -CustomId
# 仅首次运行。已有 pack.json 的项目跳过 init。
python scripts/pack-game.py init 'D:\my-game-pack' --name '我的游戏' --exe 'D:/Game/Game.exe'
# 将游戏目录复制到 D:\my-game-pack\D\Game，确认 Game.exe 存在。
python scripts/pack-game.py 'D:\my-game-pack' --version 1.2.3 --validate-only
python scripts/pack-game.py 'D:\my-game-pack' --version 1.2.3
```

默认生成 Debug APK、SHA-256 校验文件和构建报告，位于 `output/<安装包名>/<版本>/`。正式签名用 `--variant release`。切换电脑或首次接手已发布的包时，建议加上 `--previous-apk 上一版.apk` 校验升级条件。

保留生成的 `pack.json`。其中 `app.id` 决定安装身份，`packId` 用于识别游戏数据。修改安装包名只需配置 `app.id`，不要全局替换源码中的 `com.winlator`。已有 `com.winlator` 安装的设备请使用独立 ID 测试。自定义 ID 仍属实验功能，只支持 Android 主用户。

要随游戏装入预设，把文件按 C 盘结构放在 `overlay/`，例如 `overlay/users/xuser/AppData/Roaming/MyGame/config.ini`。注册表预填写入 `pack.json` 的 `registry` 数组。详见[文件覆盖和注册表预填](docs/15-packager-quickstart.md#文件覆盖和注册表预填)、[打包、版本号与签名指南](docs/15-packager-quickstart.md)和[旧版 PvZ 构建说明](PVZHE.md)。

## 上游 Winlator

<p align="center">
	<img src="logo.png" width="376" height="128" alt="Winlator Logo" />
</p>

<p align="center">
	<a href="https://winlator.org/">
		<img src="https://img.shields.io/badge/winlator-website-42a5f5?style=flat-square" />
	</a>
	<a href="https://github.com/brunodev85/winlator/releases">
		<img src="https://img.shields.io/github/downloads/brunodev85/winlator/v11.2.0/total.svg?style=flat-square&label=downloads@v11.2" />
	</a>
	<a href="https://github.com/brunodev85/winlator/stargazers">
		<img src="https://img.shields.io/github/stars/brunodev85/winlator?style=flat-square&logo=github&color=ffb300" />
	</a>
</p>

# Winlator

Winlator is an Android application that lets you to run Windows (x86_64) applications with Wine and Box86/Box64.

# Installation

1. Download and install the APK (Winlator_11.2.apk) from [GitHub Releases](https://github.com/brunodev85/winlator/releases)
2. Launch the app and wait for the installation process to finish

----

[![Play on Youtube](https://img.youtube.com/vi/ETYDgKz4jBQ/3.jpg)](https://www.youtube.com/watch?v=ETYDgKz4jBQ)
[![Play on Youtube](https://img.youtube.com/vi/9E4wnKf2OsI/2.jpg)](https://www.youtube.com/watch?v=9E4wnKf2OsI)
[![Play on Youtube](https://img.youtube.com/vi/czEn4uT3Ja8/2.jpg)](https://www.youtube.com/watch?v=czEn4uT3Ja8)
[![Play on Youtube](https://img.youtube.com/vi/eD36nxfT_Z0/2.jpg)](https://www.youtube.com/watch?v=eD36nxfT_Z0)
[![Play on Youtube](https://img.youtube.com/vi/GHBKmzGmhoo/1.jpg)](https://www.youtube.com/watch?v=GHBKmzGmhoo)

----

# Useful Tips

- If you are experiencing instability issues, try changing the Box64 preset in Container Settings -> Advanced Tab.
- For applications that use .NET Framework, try installing `Wine Mono` found in Start Menu -> System Tools -> Installers.
- If some older games don't open, try adding the environment variable `MESA_EXTENSION_MAX_YEAR=2003` in Container Settings -> Environment Variables.
- Try running the games using the shortcut on the Winlator home screen, there you can define individual settings for each game.
- To display low resolution games correctly, try to enabling the `Force Fullscreen` option in the shortcut settings.
- To improve stability in games that uses Unity Engine, try changing the Box64 preset to `Stability` or in the shortcut settings add the exec argument `-force-gfx-direct`.
- If you are experiencing audio crackling, try increasing the average latency in ALSA/PulseAudio configuration. Old games like Unreal Gold resolve audio issues by increasing this value to 90ms.

# Credits and Third-party apps

- GLIBC Patches by [Termux Pacman](https://github.com/termux-pacman/glibc-packages)
- Wine ([winehq.org](https://www.winehq.org/))
- Box86/Box64 by [ptitseb](https://github.com/ptitSeb)
- Mesa (Turnip/Zink/VirGL) ([mesa3d.org](https://www.mesa3d.org))
- DXVK ([github.com/doitsujin/dxvk](https://github.com/doitsujin/dxvk))
- VKD3D ([gitlab.winehq.org/wine/vkd3d](https://gitlab.winehq.org/wine/vkd3d))
- CNC DDraw ([github.com/FunkyFr3sh/cnc-ddraw](https://github.com/FunkyFr3sh/cnc-ddraw))

Special thanks to all the developers involved in these projects.<br>
Thank you to all the people who believe in this project.
