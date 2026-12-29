# pvz-android-packer

把 32 位 Windows 版《植物大战僵尸》一代及其改版打包成独立 APK。玩家安装后点桌面图标即可启动游戏，无需另装 Winlator。

游戏包面向运行 Android 8.0 及以上系统的 ARM64 设备。使用自定义安装 ID 时，目前仅支持 Android 主用户。

[构建环境](docs/03-build-env.md) · [项目配置](docs/15-packager-quickstart.md) · [控件指南](docs/controls.md) · [签名与发布](docs/release.md) · [全部文档](docs/README.md)

## 打出第一个 APK

以下步骤使用 [app/](app/) 中的《植物大战僵尸杂交版》配置。仓库不含游戏本体和启动器，请自行准备有权使用的文件。

### 1. 检查构建环境

按[环境指南](docs/03-build-env.md)准备 Python 3.10+、JDK 21、Android SDK 和 `zstd`。以下命令均在仓库根目录的 PowerShell 中运行。

```powershell
python -m pip install Pillow resvg-py
pwsh -File scripts/check-env.ps1 -CustomId
```

<a name="1-放入游戏文件"></a>
<a name="2-设置应用名和入口"></a>

### 2. 放入游戏文件

把游戏目录里的文件直接复制到 `app/game/`，保留 DLL、字体和资源的相对路径。按仓库配置，`PlantsVsZombies.exe` 和 `pvzHE-Launcher.exe` 都放在 `app/game/` 根目录。

### 3. 确认启动方式

杂交版的 [app/pack.json](app/pack.json) 已配置好应用名称、版本和启动入口。

```json
{
  "name": "植物大战僵尸杂交版",
  "shortName": "经典杂交版",
  "id": "com.xecoy.pvzhe",
  "version": "3.21.1",
  "versionCode": 6042034,
  "exe": "PlantsVsZombies.exe",
  "exec": "pvzHE-Launcher.exe"
}
```

<a name="直接启动游戏"></a>
<a name="先执行脚本或启动器"></a>

这份配置先执行 `exec` 指定的启动器。启动器检测更新后启动游戏，打包器根据 `exe` 识别游戏窗口。**没有启动器时，删除 `exec` 这一行和上一行末尾的逗号**，即可直接运行 `PlantsVsZombies.exe`。

**准备打包其他改版，或与已安装的正式版并存？** 请使用独立的安装 ID（`id`）。建议[新建独立项目](docs/15-packager-quickstart.md#新建独立项目)，避免沿用杂交版的图标、快捷键、注册表和存档路径。

### 4. 校验并打包

```powershell
python scripts/pack-game.py --validate-only
python scripts/pack-game.py
```

第一条命令只校验输入。第二条生成 Debug APK、校验文件和构建报告，不会自动安装。按上面的配置，安装包位于 `output/com.xecoy.pvzhe/3.21.1/com.xecoy.pvzhe-3.21.1-debug.apk`。

同一版本再次打包时，脚本不会覆盖已有文件。可用 `--output` 指定新文件名。正式发布请按[签名与发布指南](docs/release.md)生成 Release APK。

## 按需配置

默认支持单指轻点、拖拽和双指上下滚动。屏幕按钮、加载提示和文件管理入口均在打包时配置。

| 我想做什么 | 从哪里开始 |
| --- | --- |
| <a name="打包其他游戏"></a>修改名称、图标、启动命令，或给另一款游戏建独立目录 | [项目配置与启动](docs/15-packager-quickstart.md) |
| <a name="在加载页显示小贴士"></a>在加载页随机显示一句提示，调整出现概率 | [tips.json](docs/15-packager-quickstart.md#加载小贴士) |
| <a name="3-选择屏幕控件"></a><a name="自定义游戏快捷键"></a>设置键盘、鼠标、输入法、WASD 或自定义按钮 | [controls.json 完整指南](docs/controls.md) · [键鼠映射表](docs/controls-bind.md) |
| 预置存档、覆盖 C 盘文件、写入注册表 | [首次初始化与升级](docs/initialization.md) |
| 在加载页开放文件管理，让玩家导入、导出存档或游戏资源 | [exports.json](docs/exports.md) |
| 设置版本号、签名、生成 Release APK | [构建与发布](docs/release.md) |
| 查看经典 D3D7 与 DX11 的自动选择规则 | [图形驱动选择](docs/compatibility.md#自动识别-dx11) |
| 排查黑屏、中文缺字、画面裁切或 3D 方向 | [兼容性与运行配置](docs/compatibility.md) |
| <a name="在手机浏览器中打开网页"></a>从游戏调用手机浏览器打开网页 | [网页跳转](docs/02-boot-flow.md#从游戏打开网页) |

## 发布更新前

**先核对存档位置。** 默认布局下，覆盖升级后首次启动会整体替换 `D:\PvZ`，玩家在该目录新增的文件也会被删除。请确认游戏把存档写到 Wine 的 C 盘。`overlay/` 和 `registry.json` 只在首次初始化时生效，升级时不会再次应用。

沿用原来的安装 ID（`id`）和签名，并确保[版本编号](docs/release.md#版本号与升级)高于上一次发布值。发布前请用旧版存档做一次[覆盖升级测试](docs/initialization.md#覆盖升级前的检查)。

<a name="开发手记"></a>

## 开发与实测

想在自己的发行版中添加游戏内面板或修改运行时，可以从[二次开发指南](docs/secondary-development.md)开始。

[文档索引](docs/README.md)按主题整理了运行时实现、方案草案和实测记录。想了解相对上游做过哪些优化，可从[优化回顾](docs/65-optimization-retrospective.md)和[杂交版 3.21 双机复测](docs/78-release-321.md)读起。

## 开源许可

本项目沿用 Winlator 的 [GNU LGPL 2.1](LICENSE)。各第三方组件保留自身的版权声明与许可证。打包器的开源许可不授予游戏程序、素材、图标或玩家存档的分发权。

打包器将许可证和[上游说明](NOTICE.txt)放入 APK 的 `assets/packaged/`。分发修改版时，请保留版权和许可声明，标明修改内容与日期，并按相应许可证向接收者提供该版本的对应源代码和构建所需文件。仅附上原版 Winlator 链接无法说明本项目所做的修改。

## 致谢

感谢 [brunodev85](https://github.com/brunodev85) 和 [Winlator](https://github.com/brunodev85/winlator) 社区。本项目以 [Winlator Android 工程](https://github.com/brunodev85/winlator-app) 为基础，增加了独立 APK 打包、游戏直启、触控面板和运行时适配。这里是独立维护的衍生项目。

也感谢 [Wine](https://www.winehq.org/)、[Box64](https://github.com/ptitSeb/box64)、[Gladio](gladio/) 和 [Vortek](vortek/) 等项目的贡献者。更多依赖见 [Winlator 的第三方致谢](winlator/README.md)。

<p align="center">
  <a href="https://github.com/brunodev85/winlator">
    <img src="winlator/logo.png" width="188" alt="Winlator" />
  </a>
</p>
