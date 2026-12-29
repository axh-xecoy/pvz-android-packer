# pvz-android-packer

把 32 位 Windows 版《植物大战僵尸》及其改版打包成独立 Android APK。玩家点桌面图标就能进入游戏。打包作者在 [app/](app/) 里配置游戏、图标、屏幕按键和首次启动数据。

[构建环境](docs/03-build-env.md) · [项目配置](docs/15-packager-quickstart.md) · [控件指南](docs/controls.md) · [签名与发布](docs/release.md) · [全部文档](docs/README.md)

<a name="1-放入游戏文件"></a>
<a name="2-设置应用名和入口"></a>

## 打出第一个 APK

1. 按[环境指南](docs/03-build-env.md)准备 Python 3.10+、JDK 21、Android SDK 和 `zstd`。
2. 如需保留仓库示例，可[新建独立项目](docs/15-packager-quickstart.md#新建独立项目)。以下以默认项目为例。把有权使用的游戏文件放进 `app/game/`，保留 DLL、字体和资源的相对路径。仓库不含游戏本体。
3. 用自己的配置替换 [app/pack.json](app/pack.json)。例如游戏入口在 `app/game/PlantsVsZombies.exe`，可以这样写。

```json
{
  "name": "我的植物大战僵尸改版",
  "shortName": "我的改版",
  "id": "com.example.pvz",
  "version": "1.0.0",
  "exe": "PlantsVsZombies.exe"
}
```

<a name="直接启动游戏"></a>
<a name="先执行脚本或启动器"></a>

`exe` 只填实际游戏的文件名。需要先运行批处理或启动器时，另加可选字段 `"exec": "Launcher.exe"`，见[启动命令示例](docs/15-packager-quickstart.md#选择启动方式)。每款游戏请使用独立的安装 ID。

仓库中的图标、注册表、控件、开放目录和小贴士是杂交版示例。换游戏时，请换掉或移除 `icon.ico`，按需修改其余配置。将 `registry.json`、`exports.json` 或 `tips.json` 写成 `[]` 可分别清空对应预设。`controls.json` 写成 `{}` 可隐藏屏幕按钮。默认支持单指轻点、拖拽和双指上下滚动。

<a name="4-校验并打包"></a>

在仓库根目录运行以下命令，依次安装依赖、检查环境、校验配置并打包。

```powershell
python -m pip install Pillow resvg-py
pwsh -File scripts/check-env.ps1 -CustomId
python scripts/pack-game.py --validate-only
python scripts/pack-game.py
```

最后一条命令生成 Debug APK、校验文件和构建报告，放在 `output/<id>/<version>/`。示例对应 `output/com.example.pvz/1.0.0/`。打包器不会自动安装。要与正式版并存测试，请为测试包单独设置 `id`。

## 按需配置

| 我想做什么 | 从哪里开始 |
| --- | --- |
| <a name="打包其他游戏"></a>修改名称、图标、启动命令，或给另一款游戏建独立目录 | [项目配置与启动](docs/15-packager-quickstart.md) |
| <a name="在加载页显示小贴士"></a>在加载页随机显示一句提示，调整出现概率 | [tips.json](docs/15-packager-quickstart.md#加载小贴士) |
| <a name="3-选择屏幕控件"></a><a name="自定义游戏快捷键"></a>设置键盘、鼠标、输入法、WASD 或自定义按钮 | [controls.json 完整指南](docs/controls.md) · [键鼠映射表](docs/controls-bind.md) |
| 预置存档、覆盖 C 盘文件、写入注册表 | [首次初始化与升级](docs/initialization.md) |
| 在加载页开放文件管理，让玩家导入、导出存档或游戏资源 | [exports.json](docs/exports.md) |
| 设置版本号、签名、生成 Release APK | [构建与发布](docs/release.md) |
| 排查黑屏、中文缺字、画面裁切或 3D 方向 | [兼容性与运行配置](docs/compatibility.md) |
| <a name="在手机浏览器中打开网页"></a>从游戏调用手机浏览器打开网页 | [网页跳转](docs/02-boot-flow.md#从游戏打开网页) |

**升级前先核对存档位置。** 默认布局会整体替换游戏目录，包括玩家在该目录新增的文件。请让游戏把存档写到 Wine 的 C 盘。升级时保持安装 ID、签名和 `packId` 一致，`overlay/` 和 `registry.json` 只在首次初始化时生效。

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
