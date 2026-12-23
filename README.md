# pvz-android-packer

把 32 位 Windows 版《植物大战僵尸》及其改版打包成独立 Android APK。游戏文件、名称、图标、存档初始值和屏幕控件都放在 [app/](app/)。日常打包只需改这个目录。

## 1. 放入游戏文件

仓库不包含游戏本体。把有权使用的游戏文件放到 `app/game/`，让 EXE 直接位于目录内。以本仓库配置为例，文件位置应为 `app/game/PlantsVsZombies.exe`，同目录放 `main.pak`、DLL、字体等配套文件。

| 位置 | 如何填写 |
| --- | --- |
| [app/pack.json](app/pack.json) | 设置名称、安装 ID、版本和 EXE 路径 |
| `app/icon.ico` | 可选。省略时先尝试从 EXE 提取图标，再回退到默认图标 |
| [app/controls.json](app/controls.json) | 选择要显示的屏幕控件 |
| `app/overlay/` | 可选。首次启动时按目录结构写入 Wine 的 C 盘。例如 `app/overlay/ProgramData/MyGame/options.ini` 会写入 `C:/ProgramData/MyGame/options.ini` |
| [app/registry.json](app/registry.json) | 首次启动时写入的注册表项。无需预填时写 `[]` |

## 2. 设置应用名和入口

编辑 `app/pack.json`。下面是新项目的示例，打包自己的游戏时请换成自己的安装 ID。

```json
{
  "name": "植物大战僵尸杂交版",
  "shortName": "经典杂交版",
  "id": "com.example.pvz",
  "version": "1.0.0",
  "exe": "D:/PvZ/PlantsVsZombies.exe"
}
```

- **名称**　安装和加载时使用 `name`。桌面图标下使用可选的 `shortName`，省略时沿用全名。建议用 4～5 个汉字，减少桌面截断。
- **路径**　`exe` 是游戏在容器里的路径。按上例，打包器将 `app/game/` 映射到 `D:/PvZ/`，无需再建一层 `PvZ` 文件夹。
- **版本**　`version` 使用 SemVer，可在命令行用 `--version 1.2.3` 覆盖。通常自动生成 Android 版本编号。更新已有应用请检查 `versionCode` 大于上次发布值。
- **安装 ID**　不同游戏使用不同的 `id`，各自的存档互相隔离。无需修改源码里的 `com.winlator`。自定义 ID 目前仅支持 Android 主用户。

游戏里的「查看新版本」等按钮可以直接调用 Windows 的默认浏览器打开 HTTP 或 HTTPS 链接。打包版会把网址交给手机浏览器，无需在 `pack.json` 里配置更新地址。版本检测和链接内容由游戏决定。[查看调用示例和适用范围](docs/02-boot-flow.md#从游戏打开网页)

## 3. 选择屏幕控件

编辑 `app/controls.json`。只保留需要的开关即可，省略等同于 `false`，写 `{}` 可隐藏全部控件。

```json
{
  "fps": false,
  "keyboard": true,
  "mouse": true,
  "input": true,
  "wasdSwitch": true,
  "wasd": false
}
```

帧率默认隐藏。调试时将 `fps` 设为 `true` 即可在左上角显示帧率。右上角从上到下依次显示以下按钮，关闭任意一项后其余按钮自动补位。

| 按钮 | 开关 | 何时使用 |
| --- | --- | --- |
| 键盘 | `keyboard` | 发送 Esc、方向键、字母等游戏按键 |
| 鼠标 | `mouse` | 展开左下角的左键、中键、右键，再点一次恢复普通触控 |
| 输入法 | `input` | 用手机输入法输入中文等文字 |
| WASD | `wasdSwitch` | 随时显示或隐藏右下角方向键，初始状态由 `wasd` 决定 |

**如何滚动列表？** 将两根手指并排放在游戏画面上，同时向上或向下滑动，就能模拟鼠标滚轮。这个手势无需开启 `mouse`。如果鼠标面板已展开，先点「鼠标」或按系统返回键收起。

**如何点右键或拖拽？** 点「鼠标」展开面板，此时触摸画面只移动光标。先点目标定位光标，再点「右键」。要拖拽，按住面板上的「左键」，用另一根手指滑动画面，松开「左键」即可放下。

## 4. 校验并打包

准备 Python 3.10+、JDK 21 和 [Android 构建工具](docs/03-build-env.md)，将 `zstd` 加入 PATH。在仓库根目录运行以下命令。

```powershell
python -m pip install Pillow
pwsh -File scripts/check-env.ps1 -CustomId
python scripts/pack-game.py --validate-only
python scripts/pack-game.py
```

校验通过后，最后一条命令会把 Debug APK、SHA-256 校验文件和构建报告写入 `output/<id>/<version>/`，不会自动安装。重复构建时可用 `--output` 指定新的 APK 路径。发布时使用 `--variant release`，请先按[发布指南](docs/15-packager-quickstart.md)配置签名。

**覆盖升级前请确认存档位置。** 保持安装 ID 和签名不变。升级会完整替换游戏目录并更新控件，游戏目录里的自建文件也会被移除。请把存档放在 C 盘。已有的 C 盘和注册表会保留，`overlay/` 与 `registry.json` 只在首次初始化时写入，后来删除的文件也不会被补回。

## 打包其他游戏

可以为每款游戏单独建一个目录。以下命令只需初始化一次。

```powershell
python scripts/pack-game.py init 'D:\my-game' --name '我的游戏' --exe 'D:/Game/Game.exe'
# 将 Game.exe 和配套文件放入 D:\my-game\game\，再执行下面两行
python scripts/pack-game.py 'D:\my-game' --version 1.2.3 --validate-only
python scripts/pack-game.py 'D:\my-game' --version 1.2.3
```

打包器会识别使用 DirectDraw 的 32 位 PVZ 一代原版和改版，推断桌面尺寸，并自动选择渲染和 Box64 优化。自动模式保留原始 EXE 和游戏自带的 `ddraw.dll`、`d3dim700.dll`。部分中文原版依赖 `gdi42.dll` 和 `font/`，请一并保留。运行 `--validate-only` 可查看识别结果。若画面黑屏或被裁切，可在 `pack.json` 中指定游戏的实际分辨率，例如 `"screenSize": "800x600"`。详见[打包指南](docs/15-packager-quickstart.md#自动选择运行配置)。

本仓库默认忽略游戏和覆盖文件，配置和 `icon.ico` 会由 Git 跟踪。请勿将密码或私人数据写入配置。

## 开发手记

[从 Winlator 到独立 APK：我如何优化 32 位 PVZ](docs/65-optimization-retrospective.md) 记录了我为什么选择浓雾选卡页做基准、怎样定位渲染和转译开销，以及哪些实验最终进入了正式版。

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
