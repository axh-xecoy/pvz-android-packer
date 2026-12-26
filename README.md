# pvz-android-packer

把 32 位 Windows 版《植物大战僵尸》及其改版打包成独立 Android APK。游戏文件、名称、图标、存档初始值和屏幕控件都放在 [app/](app/)。日常打包只需改这个目录。

## 1. 放入游戏文件

仓库不包含游戏本体。把有权使用的游戏文件放入 `app/game/`，保留原有目录结构。下面以 `PlantsVsZombies.exe` 为例。打包其他版本时，按实际文件名和资源目录调整。

```text
app/game/
├── PlantsVsZombies.exe
├── main.pak
├── bass.dll
└── fonts/
```

| 位置 | 如何填写 |
| --- | --- |
| [app/pack.json](app/pack.json) | 设置名称、安装 ID、版本和启动方式 |
| [app/tips.json](app/tips.json) | 可选。每次启动随机显示一条加载小贴士 |
| `app/icon.ico` | 可选。省略时先尝试从 EXE 提取图标，再回退到默认图标 |
| [app/controls.json](app/controls.json) | 选择预设控件，或用 `customs` 添加快捷键 |
| [app/icons/](app/icons/) | 可选。自定义按钮使用的 SVG 图标 |
| `app/overlay/` | 可选。首次启动时按目录结构写入 Wine 的 C 盘。例如 `app/overlay/ProgramData/MyGame/options.ini` 会写入 `C:/ProgramData/MyGame/options.ini` |
| [app/registry.json](app/registry.json) | 首次启动时写入的注册表项。无需预填时写 `[]` |

## 2. 设置应用名和入口

以下示例可以作为新项目的 `app/pack.json`。请换成自己的名称、安装 ID 和启动文件名。

### 直接启动游戏

```json
{
  "name": "我的植物大战僵尸改版",
  "shortName": "我的改版",
  "id": "com.example.mygame",
  "version": "1.0.0",
  "exe": "PlantsVsZombies.exe"
}
```

打包器默认把 `app/game/` 映射到 Wine 的 `D:\PvZ`，并在该目录下启动游戏。位于目录根部的文件只需写文件名。

| 字段 | 用途 |
| --- | --- |
| `name` | 安装界面和加载页显示的全名 |
| `shortName`（可选） | 桌面图标下显示的名称。省略时使用 `name` |
| `id` | Android 安装 ID。每款游戏应使用独立 ID，存档随应用隔离。自定义 ID 目前仅支持 Android 主用户 |
| `version` | SemVer 版本号，也可用 `--version 1.2.3` 指定。通常自动生成 `versionCode`，覆盖升级时需高于上次发布值 |
| `exe` | 实际游戏的 EXE 文件名，用于识别游戏窗口、选择运行配置和提取图标 |
| `exec`（可选） | Windows 启动命令。省略时直接运行工作目录中由 `exe` 指定的文件 |

上面的配置会直接运行 `D:\PvZ\PlantsVsZombies.exe`，无需再写一遍 `exec`。即使启动命令中已经包含游戏文件名，也必须填写 `exe`。

**路径和参数都写在 `exec` 里。** `exe` 不接受盘符、目录、`.\` 前缀或参数。JSON 中的反斜杠写成 `\\`。

### 先执行脚本或启动器

如果需要先执行 `app/game/start.bat`，再由脚本启动游戏，可这样填写。

```json
{
  "name": "我的植物大战僵尸改版",
  "id": "com.example.mygame",
  "version": "1.0.0",
  "exec": ".\\start.bat",
  "exe": "PlantsVsZombies.exe"
}
```

`start.bat` 可以从下面两行开始，按需在启动游戏前加入准备步骤。

```bat
@echo off
PlantsVsZombies.exe
```

如果使用无交互启动器，把 `exec` 换成它的命令，例如 `"exec": "Launcher.exe --start"`，让 `exe` 保留实际游戏的文件名。脚本或启动器负责启动游戏，打包器不会再启动一次。加载页会等目标游戏出现可见画面，命令行窗口不会触发切换。

### 在加载页显示小贴士

在 `app/tips.json` 里写一个字符串数组。每次启动随机抽取一项，显示在「游戏加载中……」下方，直到进入游戏。省略文件或写 `[]` 即可隐藏。

```json
[
  "双指上下滑动，可以滚动列表。",
  "双指上下滑动，可以滚动列表。",
  "试试在帮助里查看常用快捷键。"
]
```

每个位置被抽到的机会相同。上例中，双指滑动的提示出现两次，显示概率为 2/3。

### 在手机浏览器中打开网页

当游戏通过 Windows 系统默认浏览器打开 HTTP 或 HTTPS 链接时，打包器会将网址转交给安卓系统，优先使用手机的默认浏览器。例如，游戏自行检测到新版本后，可以用这种方式跳转到发布页。无需在 `pack.json` 中配置网址。游戏内嵌的网页和普通网络请求不受影响。[查看调用示例](docs/02-boot-flow.md#从游戏打开网页)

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

帧率默认隐藏。调试时将 `fps` 设为 `true` 即可在左上角显示帧率。右上角的圆形按钮按下表从上到下排列。关闭任意一项后，其余按钮自动补位。

| 按钮 | 开关 | 何时使用 |
| --- | --- | --- |
| 键盘图标 | `keyboard` | 发送 Esc、方向键、字母等游戏按键 |
| 鼠标图标 | `mouse` | 每点一次，依次切换默认、滑动、拖拽、自由四种模式 |
| 输入 | `input` | 用手机输入法编辑文字。「发送并回车」会在文字末尾追加回车，留空时只发回车 |
| WASD 四键图标 | `wasdSwitch` | 随时显示或隐藏右下角方向键，初始状态由 `wasd` 决定 |

**如何操作鼠标？** 游戏启动时使用默认模式。点右上角的鼠标图标切换模式，按系统返回键可直接恢复默认。

| 模式 | 按钮外观 | 手势 |
| --- | --- | --- |
| 默认 | 白色鼠标 | 单指轻点模拟左键，双指上下滑动滚动列表。即使 `mouse` 为 `false` 也可使用 |
| 滑动 | 小鼠标和「滑动」 | 单指在列表上向上或向下划，模拟滚轮 |
| 拖拽 | 抓手和「拖拽」 | 单指按住目标移动，松手放下 |
| 自由 | 整个圆钮亮起 | 触摸画面只移动光标。左下角可操作左、中、右键和滚轮 |

**如何保持按键？** 在自由模式中点「粘滞」，再点「左键」保持按下。移动光标到目标位置后再点「左键」放下。中键、右键和两个滚动键也能这样切换。关闭「粘滞」、退出自由模式或切到后台都会释放按键并停止滚动。

### 自定义游戏快捷键

在 `controls.json` 中增加 `customs`，每个按钮可以单独选择排列定位或自由定位。请从 [键盘和鼠标 `bind` 完整映射表](docs/controls-bind.md) 选择游戏使用的键名。数字键也用字符串，例如主键盘的 `"1"` 和小键盘的 `"KP_1"`。

```json
{
  "keyboard": true,
  "customs": [
    { "side": "left-top", "label": "暂停", "bind": "SPACE" },
    { "side": "right-bottom", "label": "铲子", "bind": "1", "icon": "icons/shovel.svg", "iconPosition": "top" },
    { "x": 0.5, "y": 0.95, "label": "右键", "bind": "MOUSE_RIGHT" }
  ]
}
```

| 排列定位 `side` | 左侧 | 右侧 |
| --- | --- | --- |
| 靠上 | `left-top` | `right-top` |
| 居中 | `left` | `right` |
| 靠下 | `left-bottom` | `right-bottom` |

同组自定义按钮按配置顺序从上往下排。已开启的键盘、鼠标、输入法和 WASD 开关排在 `right-top` 最前面，和右侧自定义按钮一起计算间距。

游戏画面两侧有黑边时，左右两列按钮会尽量在各自的黑边里居中。默认圆形按钮的外圈距屏幕边缘 10 dp，黑边够宽时最多增加到 20 dp。系统要求的安全距离优先。

自由定位时省略 `side`，同时填写 0 到 1 的 `x`、`y`。左上角为 `0, 0`，右下角为 `1, 1`。横屏翻转后会重新计算位置。

遇到挖孔时，按钮只沿竖直方向移动，优先移到剩余空间较多的一侧，一样多时向下移。同列空间不足时，整列一起压缩间距，允许重叠，保持屏幕边距。自由定位也允许按钮重叠。

纯文字按钮可以用 `\n` 换行。提供 `icon` 时默认只显示 SVG。在同一个按钮上加 `"iconPosition": "top"` 或 `"iconPosition": "bottom"`，可将图标放在文字上方或下方。

按下时按钮亮起，松手时立即释放按键，高亮再保留 100 毫秒。暂停、加速等效果由游戏决定。没有快捷键需求时可删除整个 `customs`。更多位置、大小和鼠标绑定示例见[自定义按钮](docs/15-packager-quickstart.md#自定义按钮)。

## 4. 校验并打包

准备 Python 3.10+、JDK 21 和 [Android 构建工具](docs/03-build-env.md)，将 `zstd` 加入 PATH。在仓库根目录运行以下命令。

```powershell
python -m pip install Pillow resvg-py
pwsh -File scripts/check-env.ps1 -CustomId
python scripts/pack-game.py --validate-only
python scripts/pack-game.py
```

校验通过后，最后一条命令会把 Debug APK、SHA-256 校验文件和构建报告写入 `output/<id>/<version>/`，不会自动安装。重复构建时可用 `--output` 指定新的 APK 路径。发布时使用 `--variant release`，请先按[发布指南](docs/15-packager-quickstart.md)配置签名。

**覆盖升级前请确认存档位置。** 保持安装 ID 和签名不变。升级会完整替换游戏目录并更新控件，游戏目录里的自建文件也会被移除。请把存档放在 C 盘。已有的 C 盘和注册表会保留，`overlay/` 与 `registry.json` 只在首次初始化时写入，后来删除的文件也不会被补回。

## 打包其他游戏

可以为每款游戏单独建一个目录。以下命令只需初始化一次。

```powershell
python scripts/pack-game.py init 'D:\my-game' --name '我的游戏' --exe 'Game.exe'
# 将 Game.exe 和配套文件放入 D:\my-game\game\，再执行下面两行
python scripts/pack-game.py 'D:\my-game' --version 1.2.3 --validate-only
python scripts/pack-game.py 'D:\my-game' --version 1.2.3
```

打包器会识别使用 DirectDraw 的 32 位 PVZ 一代原版和改版，推断桌面尺寸，并自动选择渲染和 Box64 优化。自动模式保留原始 EXE 和游戏自带的 `ddraw.dll`、`d3dim700.dll`。部分中文原版依赖 `gdi42.dll` 和 `font/`，请一并保留。运行 `--validate-only` 可查看识别结果。若画面黑屏或被裁切，可在 `pack.json` 中指定游戏的实际分辨率，例如 `"screenSize": "800x600"`。详见[打包指南](docs/15-packager-quickstart.md#自动选择运行配置)。

本仓库默认忽略游戏和覆盖文件，配置和 `icon.ico` 会由 Git 跟踪。请勿将密码或私人数据写入配置。

## 开发手记

[从 Winlator 到独立 APK：我如何优化 32 位 PVZ](docs/65-optimization-retrospective.md) 记录了我为什么选择浓雾选卡页做基准、怎样定位渲染和转译开销，以及哪些实验最终进入了正式版。

[杂交版 3.21 双机复测](docs/78-release-321.md) 记录了片头、图鉴和「忧郁南瓜头 3」实战中的帧率、长帧与剩余瓶颈，附逐帧数据。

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
