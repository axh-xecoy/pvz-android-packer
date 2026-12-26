# 通用 Windows 游戏离线 APK 打包器

工具：`scripts/pack-game.py`。按现有仓库的 Android SDK/NDK 配置，使用 Python 3.10+ 和 Gradle 支持的 JDK（本机已验证 JDK 21）。路径可以包含空格；以当前仓库的实际路径为准。

## 默认项目

不传项目路径、指定 `.` 或指定 `app` 时，在仓库根目录执行打包命令都会读取 [app/pack.json](../app/pack.json)。Android 工程在 `winlator/`，修改游戏配置无需进入该目录。

```text
app/
├── pack.json        应用信息和游戏启动入口
├── icon.ico         可选的桌面图标
├── game/            游戏本体，默认映射至 D:/PvZ
├── overlay/         覆盖 Wine C 盘，空目录可省略
├── registry.json    注册表项数组
├── tips.json        可选的加载小贴士
├── controls.json    屏幕控件和自定义按钮
└── icons/           可选的 SVG 按钮图标
```

新项目使用以下最小配置。也可以用 `init` 自动生成这个目录。

```json
{
  "name": "我的游戏",
  "id": "com.example.game",
  "version": "1.0.0",
  "exe": "Game.exe"
}
```

- `name` 是安装时和游戏加载页使用的完整名称。
- `shortName`（可选）指定桌面图标下显示的名称。省略时沿用 `name`，填写时必须是非空字符串。建议用 4～5 个汉字，在目标手机上检查桌面显示。
- `id` 决定 Android 安装身份。默认项目自动使用内部标识 `default`，无需填写 `packId`。不同安装 ID 的容器和游戏目录分别位于各自的应用私有目录内。旧测试容器 `pvzhe-classic` 不迁移，切换后按首次安装初始化。
- `version` 为显示版本，可用 `--version` 替代。通常自动生成 Android 版本编号，需要手动递增时设置 `versionCode`。
- `exe` 只能填写实际游戏的 EXE 文件名。打包器使用它识别游戏窗口、选择运行配置和提取图标，不从 `exec` 推断文件名。
- `exec`（可选）指定 Windows 启动命令。省略时直接运行工作目录中由 `exe` 指定的文件。默认工作目录 `cwd` 是 `D:/PvZ`，对应 `game/`。
- 在 `pack.json` 旁放置 `icon.ico` 即可自定义图标，打包器优先选择大尺寸、高色深的图像。没有 ICO 时自动从 EXE 提取，再无图标时使用默认图标。显式指定的 `icon` 相对路径优先级最高，支持 PNG 和 ICO。已放入的图标损坏时会报错。当前图标含 Windows 位图，需提前执行 `python -m pip install Pillow`。

### 选择启动方式

| 使用场景 | `exec` 的 JSON 值 | `exe` 的 JSON 值 |
| --- | --- | --- |
| 直接启动游戏 | 省略 | `"Game.exe"` |
| 从子目录启动并传入参数 | `"bin\\Game.exe -window"` | `"Game.exe"` |
| 先运行批处理 | `".\\start.bat"` | `"Game.exe"` |
| 先运行无交互启动器 | `"Launcher.exe --start"` | `"Game.exe"` |

默认布局下，`exe` 和初始化参数 `--exe` 都不接受路径或参数。使用脚本或启动器时，把目标游戏放在 `game/` 根目录，并让脚本或启动器负责启动它。窗口识别按 EXE 文件名匹配，命令行窗口不会提前结束加载。

直接启动单个游戏 EXE 时不经过命令解释器。带参数的命令、脚本和其他启动器由 Wine 的 `cmd.exe` 执行，请按 Windows 命令行规则引用带空格的路径。例如 `"exec": "\"My Game.exe\" -window"`。打包器不会在打包电脑上执行这些命令。

### 游戏和初始化文件

1. 在 `game/` 下直接放 `PlantsVsZombies.exe`、`main.pak`、`bass.dll`、`gdi42.dll` 和 `fonts/` 等运行文件。无需额外套一层 `PvZ/`。工具将目录挂到 `cwd`，省略时使用 `D:/PvZ`。这个布局要求 EXE 在 D 盘的游戏目录内。
2. 将 `options.ini` 放入 `app/overlay/ProgramData/MyGame/`，首次启动时会写入 `C:\ProgramData\MyGame\options.ini`。覆盖规则见下文。两个输入目录根部的空文件 `.gitkeep` 只在 Git 中保留目录结构，打包时会跳过。
3. [registry.json](../app/registry.json) 顶层直接写数组，格式为下文示例中 `registry` 的值。没有预设时写 `[]`。此布局不接受在 `pack.json` 里重复声明注册表项。
4. 在 [controls.json](../app/controls.json) 定义控件。配置在打包时读取，改动后重新打包。

### 加载小贴士

[tips.json](../app/tips.json) 是可选的 UTF-8 字符串数组。每项写一条非空提示，允许重复。每次启动等概率抽取一个数组位置，从准备运行环境到游戏显示首帧都沿用这一条。比如 `["甲", "乙", "甲"]` 中，「甲」的概率为 2/3，「乙」为 1/3。

提示显示在加载状态下方。长句自动换行，最多显示三行，超出部分用省略号表示。可以用 `\n` 指定换行。删除文件或写 `[]` 时不显示提示，也不占用额外空间。

### 屏幕控件

以下是默认配置。每项只接受 `true` 或 `false`，省略的项视为关闭。`{}` 隐藏所有控件。旧配置请用 `input` 取代 `textInput`，去掉分组和位置字段。

```json
{
  "fps": false,
  "wasd": false,
  "wasdSwitch": true,
  "input": true,
  "keyboard": true,
  "mouse": true
}
```

`fps` 控制左上角的帧率。右上角从上到下依次显示以下四个圆形按钮，关闭任一项后其余按钮会自动补位。键盘、鼠标和 WASD 面板展开时，对应的按钮会亮起。

- `keyboard` 显示键盘图标。点开屏幕虚拟键盘后，字母、数字、方向键、Esc、F1–F12 等按键直接发送给游戏。再次点击或按系统返回键可收起。
- `mouse` 显示鼠标图标。点按依次切换默认、滑动、拖拽、自由模式。按返回键、打开键盘或输入法都会恢复默认。WASD 可独立使用。
- `input` 显示「输入」。使用手机输入法编辑文字，点「发送」将文字输入游戏，或点「发送并回车」在文字末尾追加回车。留空时可直接发送回车。
- `wasdSwitch` 显示 WASD 四键图标。点按切换右下角方向键。`wasd` 单独决定方向键启动时是否显示。

| 鼠标模式 | 右上角按钮 | 操作 |
| --- | --- | --- |
| 默认 | 白色鼠标 | 单指轻点模拟左键，双指上下滑动模拟滚轮。即使 `mouse` 为 `false` 也能双指滚动 |
| 滑动 | 小鼠标和「滑动」亮起 | 单指在列表上划动，向上划对应滚轮向下，向下划对应滚轮向上 |
| 拖拽 | 抓手和「拖拽」亮起 | 光标先移到触点，再按住左键跟随手指。松手时先移到终点再释放 |
| 自由 | 整个圆钮亮起 | 触摸画面只移动光标。左下角第一排是「粘滞、上滑、下滑」，第二排是「左键、中键、右键」 |

自由模式下，滚动键点一次滚动一格，长按连续滚动。开启「粘滞」后，其他五个键点一次保持，再点一次释放。左、中、右键可以同时保持，切换滚动方向会停止原方向。关闭「粘滞」立即释放所有保持的键。退出自由模式、失去焦点或切到后台也会停止滚动、释放按键并关闭粘滞。

| wasd | wasdSwitch | 启动时的方向键 | 右上角 WASD 按钮 |
| --- | --- | --- | --- |
| false | false | 隐藏 | 隐藏 |
| false | true | 隐藏 | 可点击开启 |
| true | false | 显示 | 隐藏 |
| true | true | 显示 | 可点击关闭 |

启动页和游戏页支持随手机翻转切换两个横屏方向，竖持手机时仍保持横屏。虚拟键盘显示在其他游戏控件上方，水平居中。键盘左右留白均取系统报告的两侧安全边距中较大的一侧，再加 8 dp。摄像头换到另一侧时无需重新配置。游戏画面和触控范围保持不变。

鼠标和 WASD 面板底部对齐，距屏幕两侧和底部至少 20 dp，并为摄像头和系统手势留出安全距离。两组按键都使用独立的半透明按钮，大小为 60 × 60 dp，间距为 8 dp。虚拟键盘和方向键支持多点触控。打开虚拟键盘会暂时收起方向键，关闭时恢复原状态。隐藏面板、失焦或切后台时会松开按键。

打包版不显示 Winlator 侧栏，返回手势和四指点击都不会调出菜单。游戏进程结束后应用直接退出，启动前的部署错误仍提供重试入口。

### 自定义按钮

在 `controls.json` 中加入可选的 `customs` 数组，最多 32 个按钮。示例中的键位仅作演示，按游戏自己的快捷键配置替换。

```json
{
  "keyboard": true,
  "mouse": true,
  "customs": [
    { "side": "left-top", "label": "暂停", "bind": "SPACE" },
    { "side": "left", "label": "僵尸", "bind": "2", "icon": "icons/health.svg", "iconPosition": "bottom" },
    { "side": "left-bottom", "label": "铲子", "bind": "1", "icon": "icons/shovel.svg", "iconPosition": "top", "size": 44 },
    { "side": "right-top", "label": "右键", "bind": "MOUSE_RIGHT" },
    { "x": 0.25, "y": 1, "label": "向下滚动", "bind": "WHEEL_DOWN", "shape": "rect", "width": 84, "height": 40, "opacity": 0.8 }
  ]
}
```

| 字段 | 用法 |
| --- | --- |
| `side` | 左列有 `left-top`、`left`、`left-bottom`，右列有 `right-top`、`right`、`right-bottom`。靠上组贴顶，左侧预留 FPS 的位置。靠下组贴底，中间组在剩余空间内居中。每组内的自定义按钮按数组顺序自上而下排列 |
| `x`、`y` | 自由定位时用这两个数替代 `side`。0 到 1 表示扣除安全边距和按钮尺寸后的相对位置，左上角为 `0, 0`，右下角为 `1, 1`。坐标包括游戏两边的黑边。允许重叠，配置时应给每个按钮留出能单独点到的区域 |
| `bind` | 必填。从[键盘和鼠标映射表](controls-bind.md)选择一个键名，数字键写成 `"1"` |
| `label`、`icon` | 至少提供一项。纯文字按钮允许用 `\n` 指定一次换行。图标路径相对于 `app/`，例如 `icons/shovel.svg` |
| `iconPosition` | 有图标时默认 `only`，只显示图标，文字用作无障碍名称。选 `top` 或 `bottom` 时，必须同时提供图标和单行文字，图标分别位于文字上方或下方 |
| `shape` | 默认 `circle`，直径 `size` 默认 40 dp，触控区默认 48 dp，与右上角工具按钮相同。`rect` 为圆角矩形，`width`、`height` 默认 76、40 dp。尺寸可填 24 至 160 的整数 |
| `opacity` | 叠加在按钮原有配色上的不透明度，大于 0 且不超过 1，默认 1 |

每个按钮选 `side` 或 `x`、`y` 其中一种定位方式，同一数组可混用。

- **内置按钮**　启用的键盘、鼠标、输入法、WASD 开关依次排在 `right-top` 的自定义按钮之前。右侧整列共享可用高度。比如右上有 4 个内置键，右下有 4 个同尺寸的自定义键，空间不足时会一起压缩这 8 个键之间的 7 处间距。
- **两侧留白**　排列定位和内置工具栏按实际画面边界计算位置。以默认直径 40 dp 的圆形按钮为例，黑边宽 74 dp 时，按钮外圈到屏幕边缘和游戏画面各留 17 dp。黑边窄时保留原有的 10 dp 边距，宽时最多增加到 20 dp。系统安全距离优先。自由定位的 `x`、`y` 不参与这项调整。
- **避让挖孔**　根据系统给出的挖孔边界识别相交的按钮。保持横向位置，往剩余空间多的一侧移动，上下一样多时向下移动。排列定位会把已有按钮占用的高度扣掉。横屏翻转后按新的边界重排。
- **空间不足**　屏幕边距不变，排列定位压缩按钮间距，必要时压到负值，让按钮部分重叠。自由定位将相对坐标换算到屏幕内，也允许重叠。只有单个按钮本身就大于可用区域时才会缩小该按钮。
- **点击范围**　按钮重叠的地方由后添加的按钮接收触摸。建议把常用按钮分到不同的角，避免一个按钮完全挡住另一个。

手指按下时发送按键，松开或取消触摸时立即释放。正常松手后高亮至少保留 100 毫秒，连点时从最后一次松手重新计时。滚轮每次按下一格，鼠标方向键按住持续移动。按钮不跟踪游戏内部状态，失焦、切后台或被面板遮挡时会松键。打开虚拟键盘时暂时隐藏键盘快捷键，自由鼠标和 WASD 展开时也会隐藏冲突键，关闭后恢复。

使用图标时先执行 `python -m pip install Pillow resvg-py`。把独立的 UTF-8 SVG 文件放在 `app/icons/` 下，每个文件最多 256 KiB。推荐使用带 `viewBox` 的浅色图形和透明背景，将文字转为轮廓。图文混排时图标保留原始宽高比，适合在文字下放置横向血条等静态标识。打包器在构建时把图标渲染为透明 PNG，校验后单独写入 APK，不写入游戏目录或存档。

### 加载页和后台运行

启动时显示进度条和百分比。前 25% 对应文件准备进度，之后按前台加载时间估算，先快后慢，最多显示 99%。游戏窗口仍为黑屏时保留加载页。检测到首个可见画面后，进度条和百分比从当前位置平滑走到 100%，短暂停留后自动进入游戏。切到后台时暂停计时和动画。前台连续等待 60 秒仍无画面时，可以选择继续等待或退出。

打包版不请求通知权限，不展示常驻通知。进入游戏后切到桌面会暂停游戏，点桌面图标或从最近任务返回即可继续。无需在 `pack.json` 中配置后台选项。首次启动尚未完成时，运行环境可能会先完成初始化再暂停。

暂停只保留当前内存中的游戏现场。系统回收进程、强制停止或主动退出后，未保存的局面可能丢失。后台诊断仅记录在本机，不在加载页显示。详见[后台恢复实测](64-background-resume.md)。

### 自动选择运行配置

正常打包无需填写 `preset` 或 `box64`。打包器从 32 位 x86 EXE 中查找 DirectDraw 接口和 PVZ 一代引擎的特征。自动模式保留 EXE 原始字节，不依赖版本号、文件名或特定版本的哈希。加壳或更换了图形接口的改版可能无法识别，此时沿用通用配置。

运行 `python scripts/pack-game.py --validate-only`。若输出 `Detected PvZ DirectDraw`，请查看同一行的虚拟桌面尺寸、渲染预设和 Box64 版本。

- **画布尺寸**由程序中反复出现的宽高参数推断。两类证据不一致或有多个候选时沿用默认的 1080×600。遇到黑屏、裁切或识别错误，优先核对游戏的原始分辨率。手动填写的 `screenSize` 优先，例如 `"screenSize": "880x600"`。
- **全屏与 3D 加速**分别处理。自动模式识别到经典引擎的窗口检查逻辑，且桌面尺寸与检测出的画布一致时，每次启动前会清除 Wine 容器里 `HKCU\Software\PopCap\PlantsVsZombies` 下的 `ScreenMode`。游戏会重新检查窗口能否放下，取消全屏时可看到游戏自带的 `No Windowed Mode` 提示。玩家仍可在对局中开关 3D 加速，启动器会保留 `Is3D` 选择。此功能无需修改游戏 EXE。
- **渲染优化**要求工作目录与 EXE 同目录，且没有自带 `ddraw.dll` 或 `d3dim700.dll`。满足条件时默认启用 [Box64 scan](59-dual-scan.md) 和 [Gladio 直接渲染](48-gles-scene.md)。渲染器按本帧的 D3D7 目标尺寸投影。视口不匹配或场景不支持时，未提交的绘制交回 Wine。
- **旧版中文字体**需要保留游戏附带的 `gdi42.dll` 和 `font/`。打包器检测到旧版 D3D7 设备创建接口后，在应用私有 Wine 容器的 `SysWOW64` 部署适配组件，游戏目录不再重复放置。换成无需适配的版本时会恢复打包器管理的 Wine 组件。无需更改系统语言或安装额外字体。
- **已有补丁**会原样保留。游戏可能通过系统路径加载 DirectDraw，光看游戏目录里有没有 `ddraw.dll` 无法确认实际加载了哪一份。

如需手动指定，显式的 `preset` 会关闭整套自动选择。`pvz-classic` 使用 Wine 内置 DirectDraw，`pvz-classic-gles` 和 [pvz-classic-renderer](35-adreno-atlas.md) 会加入渲染 DLL。[pvz-classic-optimized](32-classic-release.md) 仅适用于指定版本，会修改打包副本中的 EXE。32 位 x86 程序可以显式指定 `box64` 为 `cmp` 或 `scan`。如需恢复内置 Box64，可显式指定 `preset` 并省略 `box64`。

**兼容性实测**（荣耀 ANY-AN00，Adreno 619）。以下独立测试包均直接启动原始游戏 EXE，使用相同的 3D 注册表初始值，未附带桌面启动器。测试范围仅到启动和菜单。

| 游戏样本 | 桌面尺寸 | 进程实际加载的 DirectDraw | 观察结果 |
| --- | --- | --- | --- |
| 中文原版，含 `gdi42.dll` 和 `font/` | 800×600 | SysWOW64 中的适配 DLL | “点击开始”“新用户”和按钮中文正常 |
| 杂交版 2.0 | 880×600 | 游戏目录中的优化 DLL | 同包名覆盖中文原版后，Wine 组件恢复，GLES 直接提交成功，新用户界面中文正常 |
| 杂交版 2.6.1、3.19 | 1080×600 | 游戏目录中的优化 DLL | GLES 通道已连接，玩家守则页正常显示 |

前两个样本使用 1080×600 时均出现持续黑屏。中文原版在关闭打包器优化、使用 Wine 内置 DirectDraw 时仍有乱码。以上结果只适用于所测样本，其他汉化补丁、存档或设备可能有不同结果。

### 打包命令

```powershell
python scripts/pack-game.py --validate-only
# 配置发布签名后构建。已有同版本发布记录时需递增 versionCode。
python scripts/pack-game.py --variant release
# 另建一个同样采用四项输入的独立项目
python scripts/pack-game.py init 'D:\another-pack' --exe 'Game.exe'
```

如果此前发布时手动提高了 `versionCode`，请检查新编号是否高于上次发布值。必要时用 `--version-code` 指定更大的编号。

## 首次初始化与版本更新

以下规则适用于默认的 `app/` 结构，部署发生在安装或覆盖升级后的第一次启动。用相同的安装 ID、签名和 `packId` 更新同一游戏，保持 `cwd` 指向该游戏专用的 D 盘目录。

| 输入 | 首次初始化 | 覆盖升级 |
| --- | --- | --- |
| `overlay/` | 写入 C 盘，替换同名文件 | 完全跳过，保留玩家修改，不恢复被删文件，不追加新版预设 |
| `registry.json` | 游戏启动前预填 | 完全跳过，不重设、不补缺、不追加 |
| `game/` | 安装完整游戏目录 | 整体替换，包括清除旧版独有、被修改或玩家新增的文件 |
| `controls.json` | 使用当前布局 | 直接使用新版定义，删除的控件不再出现 |
| `tips.json` | 启动时随机抽取一条 | 从新版提示中抽取，省略文件或填空数组时隐藏 |

首次发布时即使覆盖目录是空的、注册表是 `[]`，后续更新也不会向已有容器补写。普通重启不替换游戏目录。卸载并清除数据或改用新的 `packId` 会创建独立的初始化环境。

若要预置经典杂交版角色，把同一份存档的 `users.dat`、`user1.dat` 和 `user1.HEd` 放在 `app/overlay/ProgramData/PopCap Games/PlantsVsZombies/pvzHE/yourdata/`。例如旧版 `archive.tar` 顶层已有 `ProgramData/`，只需把其中的存档按原目录解压到 `app/overlay/`。这些文件由本地打包者提供，Git 默认忽略。首次安装会直接读取该角色，升级不改动已有玩家的存档。

**存档应写入 C 盘**，例如 `C:\ProgramData` 或 `AppData`。默认只替换 `D:\PvZ` 内的游戏文件，D 盘其他目录保持原样。更新需要足够空间暂存整份新游戏。打包器先解包并按清单校验每个文件，再一次切换目录，最后清理旧目录。解包、校验或目录切换失败时保留旧目录，下一次启动重试。Wine 的 `C:\windows\pack-launch.exe` 和 `pack-launch.dat` 属于启动器内部文件，更新时仍由打包器管理。

## 传统 C/D 盘布局

在项目根目录执行 `pwsh -File scripts/check-env.ps1 -CustomId` 检查环境。只用旧包名时可以省略 `-CustomId`。也可运行 `python scripts/pack_android.py --custom-id`。

```powershell
python scripts/pack-game.py init 'D:\my-pack' --layout drives --name '我的游戏' --app-id com.example.game --exe 'D:/Game Folder/Game.exe'
```

`init` 只初始化一次，不覆盖已有配置。省略 `--app-id` 会生成一个独立安装 ID。已有 C/D 盘目录时会自动选取唯一 EXE，有多个时用 `--exe` 指定。空项目默认创建 D 盘目录并预填 `D:/Game.exe`。保留并备份生成的 `pack.json`，避免丢失稳定的 `packId` 和安装 ID。输入目录示例如下。

```text
my-pack/
├── pack.json
├── icon.png
├── D/
│   └── Game Folder/
│       └── Game.exe
└── C/
    └── ProgramData/
        └── Game/
            └── settings.ini
```

```json
{
  "schemaVersion": 1,
  "packId": "my-game",
  "app": {
    "id": "com.example.game",
    "name": "我的游戏",
    "icon": "icon.png",
    "versionName": "1.0.0"
  },
  "launch": {
    "exe": "D:/Game Folder/Game.exe",
    "args": []
  },
  "runtime": {
    "profile": "wined3d-gladio",
    "screenSize": "1080x600"
  }
}
```

- `D/` 是 D 盘内容，`C/` 只补充实际 Wine 前缀里的文件，`overlay/` 用于主动覆盖 C 盘文件。EXE 至少出现在一个盘里。无需 `main.pak`。
- `app.icon` 可选，支持项目内的 PNG 和 ICO。省略时依次尝试项目根目录的 `icon.ico`、游戏 EXE、默认图标。
- 省略 `launch.cwd` 默认使用 EXE 所在目录。显式指定时必须是载荷中实际存在的目录；`args` 首版省略或留空。
- 建议在首次发布前设置稳定的 `packId`，后续重命名游戏或 EXE 时保持此值不变。未提供时由应用名、ID 和入口路径派生，并不随版本或内容改变。
- 从干净安装导出游戏目录，不放私人存档。工具拒绝非普通文件、符号链接、Windows 名称/大小写冲突和目录逃逸。它不运行 Windows 安装器。

## 文件覆盖和注册表预填

传统布局将 `overlay/` 与 `pack.json` 放在同一目录。默认项目在下表所有输入路径前加 `app/`。`init` 会创建这个目录，已有项目可以自行新建。它指向**本应用、本游戏容器的 Wine C 盘**，与游戏 EXE 的位置无关，不会写入电脑或其他应用。

| 输入文件 | 启动后的位置 |
| --- | --- |
| `overlay/game.ini` | `C:\game.ini` |
| `overlay/Games/MyGame/settings.ini` | `C:\Games\MyGame\settings.ini` |
| `overlay/Users/xuser/AppData/Roaming/MyGame/save.dat` | `C:\users\xuser\AppData\Roaming\MyGame\save.dat` |
| `overlay/ProgramData/MyGame/options.ini` | `C:\ProgramData\MyGame\options.ini` |

**仅首次初始化容器时应用 `overlay/`。** 同名文件会被替换。后续启动和升级均跳过整个覆盖目录。传统布局中的 `C/` 和 `D/` 为混合用途目录，仍按文件增量部署。不要用两个目录指向同一文件。路径不能越界或经过符号链接。只有显式的 `overlay/` 可以写入 Wine 的 `windows`，其中 `pack-launch.exe` 和 `pack-launch.dat` 由打包器保留。

注册表项在启动游戏 EXE 前通过 Wine 的 Windows API 写入。传统布局在 `pack.json` 顶层增加如下字段，与 `app`、`launch` 同级。默认项目只将方括号及其内容写入 `app/registry.json`。

```json
{
  "registry": [
    {
      "key": "HKCU\\Software\\MyGame",
      "name": "SavePath",
      "type": "REG_EXPAND_SZ",
      "value": "%APPDATA%\\MyGame"
    },
    {
      "key": "HKCU\\Software\\MyGame",
      "name": "Enable3D",
      "type": "REG_DWORD",
      "value": 1
    },
    {
      "key": "HKLM\\Software\\MyGame",
      "name": "InstallDir",
      "type": "REG_SZ",
      "value": "D:\\Game Folder"
    }
  ]
}
```

- 支持 `HKCU`、`HKLM` 和对应的全名。使用 32 位启动器所在的注册表视图，Wine 可能把 `HKLM\\Software` 映射到 `Wow6432Node`。值名写 `""` 表示默认值。不要填写密码或私人凭据，清单可从 APK 中读取。
- `REG_SZ` 和 `REG_EXPAND_SZ` 使用字符串，`REG_DWORD` 使用 0 到 4294967295 的整数。`REG_BINARY` 使用连续的十六进制字节对，限 1 到 2048 字节，例如 `"00abff"`。每包最多 256 项，不允许重复键值。
- 每项只接受 `key`、`name`、`type`、`value`。整个列表仅在首次初始化时写入，成功后启动器移除初始化指令。

## 2D 和 3D 方向切换

经典杂交版通过 `app/registry.json` 在首次安装时设置 `Is3D=1`，并写入当前 WineD3D 显示设备对应的 `Test3D` 缓存（包括二进制 `DisplayGUID`）。更新不会重写这些值，玩家仍可在游戏选项中切换 3D。更换 Wine 版本或显示驱动后需重新验证设备标识和实际画面。

两种经典预设使用随包提供的 Gladio 客户端，支持环形缓冲区等待和异步上传。优化预设额外启用整包提交。驱动版本参与缓存判断，升级后会重新解压驱动。其他游戏继续使用原版 Gladio。客户端源码位于 `gladio/`，重建方法见 `scripts/build-gladio-native.ps1`。

自动模式下，Gladio 结合绘制请求和实际上屏时读取的缓冲区判断画面方向。切换到 2D 时，Wine 可能将画面上下翻转后复制到显示缓冲区。读取这次复制的目标时，Gladio 会抵消翻转。读取原图时则保留原方向。没有新画面的重复提交沿用上次方向。

使用内置 `pvz-classic-gles` 时，DirectDraw 还会向 Gladio 标记软件画面，避免把 GPU 辅助复制误判为 3D 绘制。这个信号只供相同尺寸的画面使用一次。传统布局可配置 `"runtime": {"presentFlipInvert": "auto"}`，也可保留已有的布尔值。该选项不改变 Android 屏幕旋转设置，也不强制游戏开启 3D。

**兼容性提示**　骁龙 695 上的杂交版 3.21.1 在冒险模式 1-1 中多次开关 3D 后，菜单和战斗画面方向正常。在同一设备上，使用 `gdi42.dll` 的 800×600 中文原版在 2D 下部分文字乱码，对局中关闭 3D 后还可能持续黑屏。该版本建议保持 3D 开启。

[传统 C/D 布局下的经典杂交版 3.20.1 示例](examples/classic/pack.json)只包含配置，入口为 `D:/PvZ/PlantsVsZombies.exe`。它还在首次初始化时预填该游戏的 `Test3D` 检测缓存，清除先前记录的 `Additive blend not supported.`。这组值仅针对这个游戏。已有独立安装包的项目请保留自己的 `app.id` 和 `packId`，按需合并 `runtime` 和 `registry`。

验证时，分别在主菜单和对局的暂停菜单中关闭 3D，再重新开启。检查切换后的第一张可见画面、后续动画和文字方向。Debug 日志的 `PackPresent` 会记录纹理翻转标志 `flipY` 的变化，单凭这个标志无法判断游戏是否开启了 3D。将游戏切到后台并让进程重建后，从最近任务恢复也应保持正向。上述示例使用版本号 `3.20.1` 和升级编号 `6040005`，复现这一版时直接使用配置中的版本字段。

## 版本号与升级

`--version` 指定本次 APK 的 SemVer 版本，原样写入 Android 的 `versionName` 和包内清单，同时重新计算 `versionCode`。这会覆盖输入配置里的两个版本字段，不改写源文件，也不改变 `packId`。先用 `--validate-only` 查看实际生效的两个值。

```powershell
python scripts/pack-game.py 'D:\my-pack' --version 3.20.1 --validate-only
# versionName=3.20.1 versionCode=6040004
python scripts/pack-game.py 'D:\my-pack' --version 3.20.1 --output 'D:\out\game-3.20.1.apk'
```

- 传入 `--version` 时，配置里的两个版本字段都可以省略。格式为 `主版本.次版本.修订号`，可加预发布标识和构建信息，如 `3.20.1-rc.1+build.5`。不接受 `v3.20.1`、`3.20` 或 `3.020.1`。
- 不传 `--version` 时，默认读取 `version`，传统布局读取 `app.versionName`。只写此字段时按 SemVer 自动编号。已有的 `versionName` 和 `versionCode` 组合仍可原样使用，包括旧版的 `"1.0"` 和 `1`。
- 自动编号为 `2 × (主版本 × 1000000 + 次版本 × 1000 + 修订号)`，预发布版再加 1，正式版再加 2。主版本范围为 0–1049，次版本与修订号各为 0–999。超出范围时请指定 `--version-code`。
- `--version-code` 优先级最高，取值为 1–2100000000。自动编号不区分同一基础版本的多个预发布标识，也忽略 `+构建信息`。例如 `3.20.1-rc.1` 和 `3.20.1-rc.2` 都会得到 6040003。连续发布时可为这两版及正式版分别指定 `--version-code 100`、`101`、`102`，前提是上次发布的编号小于 100。

每次成功生成 Release APK 后，打包器按安装包名保存最近一次构建记录到本仓库的 `.packager/releases/<app.id>.json`。同包名后续 Release 的编号必须更大，签名证书必须一致。该记录独立于输出目录，不随 Git 同步。它记录本机成功构建的版本，即使你尚未分发。Debug 不更新这份记录。

首次接手已有应用、换电脑或 CI 构建时，可指定上次分发的 APK。程序会验签并读取旧包的安装 ID、编号和证书，实际构建时再和本次签名密钥核对。若本地也有记录，两项检查均须通过。请同时保持 `packId` 不变。

```powershell
python scripts/pack-game.py 'D:\my-pack' --variant release --version 3.20.2 --previous-apk 'D:\out\game-3.20.1-release.apk'
```

`--validate-only` 不加载签名私钥，不写发布记录。配合 `--variant release` 可以预查版本号，配合 `--previous-apk` 还能验旧包和核对包名。最终签名只在实际构建时检查。

## 生成 APK

```powershell
python scripts/pack-game.py 'D:\my-pack' --validate-only
python scripts/pack-game.py 'D:\my-pack' --variant debug --output 'D:\out\my-game-test.apk'
```

省略 `--output` 会自动创建 `output/<app.id>/<版本>/<app.id>-<版本>-<debug或release>.apk`。指定输出时父目录须存在。已有 APK 或同名报告均不会覆盖。每次生成的文件包括

- `*.apk`，已用 SDK 的 apksigner 验签，并用 aapt2 核对包名和两个版本字段。Release 还会与所选密钥别名的证书核对。
- `*.apk.sha256`，包含 APK 的 SHA-256 和文件名。
- `*.apk.build-info.json`，记录安装 ID、版本、证书指纹、文件哈希、构建时间、Git 提交和工作区状态。成功构建时 `arm64ElfBelow16KB` 应为空数组。

工具**不会安装 APK**。新增 C/D 文件只进入本次 APK 的生成目录；不会改动运行时源码目录。APK 内按内容 SHA-256 存放 ASCII 名称的资产，清单保留真实 Windows 路径；生成后重新核对 APK 内清单和每一份数据。

打包器默认 `debug`，使用 Android 调试签名。`--variant release` 与关卡构建器使用同一组签名变量：`KEYSTORE_PATH`、`KEYSTORE_PASS`、`KEY_ALIAS`、`KEY_PASS`。可复制仓库的 [.env.example](../.env.example) 为 `.env`，也可在 CI 直接注入环境变量，或用 `--signing-env` 指定独立文件。环境变量优先于同名文件值；文件内相对证书路径以该文件所在目录为准。旧 `GAME_PACK_*` 仍可作为另一整组变量使用。请保管自己的私钥，不要提交 `.env` 或密钥库。原始 Gradle 构建不再内置旧签名；若要更新已有安装，必须使用与原安装一致的证书。

**不要安装到已有同包名稳定版的手机上做首版测试。** 即使名称、图标不同，同一个安装包名也不能并存。要并存安装，请使用下面的自定义 ID 流程。

## 16 KB 内存页检查

`pack-game.py` 对签名后的 Debug 和 Release APK 都会检查 `lib/arm64-v8a/` 中每个 ELF 文件的加载段对齐、文件偏移与虚拟地址的对应关系、RELRO 尾页是否误覆盖可写数据，并运行 `zipalign -c -P 16 4`。不合格时会停止打包，不生成发布记录。参见 [Android 内存页指南](https://developer.android.com/guide/practices/page-sizes)。

游戏包固定使用 ALSA。MIDI 合成使用 [FluidSynth 2.6.4 及其配套库](../winlator/app/src/main/cpp/midihandler/fluidsynth/README.md)。单独运行原始 Gradle 工程且不传 `gamePackDir` 时仍会包含 `src/legacy/` 中的 PulseAudio 13 和模块，保留原有的音频驱动选项。该旧版构建仍包含 5 个未对齐库。

以上检查只覆盖 Android 宿主库及 APK 文件布局。Wine、Box64 和游戏本体仍需在 `adb shell getconf PAGE_SIZE` 返回 `16384` 的 ARM64 设备上验证启动、音频及 3D 画面。此前记录中的 24 个对齐告警来自旧版游戏包。

## 验证

`python -B -m unittest discover -s scripts -p test_pack_game.py -v` 验证输入、资源 staging、构建参数和成品核对。`scripts/pack-smoke/make-demo.py` 可生成无第三方游戏文件的 PE32 示例（D 盘带中文及空格路径、C 盘载荷、独立 C 盘工作目录）；运行后预期显示 `PACK_SMOKE_OK`。实际游戏兼容性须逐游戏测试；构建与验签通过不等于真机启动通过。

已验证示例 Debug APK 的品牌、版本、启动 Activity、内容哈希和与遗留 PvZ 构建的签名隔离；Release 用一次性测试密钥完成构建和验签。不传打包参数的普通 Debug 构建不包含示例载荷，默认调试签名；显式传入完整签名环境变量时也可使用指定密钥。同包名的通用包仅做了宿主构建验收；真机运行测试用独立 ID，未覆盖稳定版。

自定义 ID 迁移的前置工具：`scripts/audit-runtime-paths.py` 可扫描目录或最终 APK 里的 ELF、配置和归档链接；Gladio/Vortek 的客户端源码已支持由 Android 传入 socket 路径，并分别通过宿主边界测试。默认 APK 保留原运行时归档；自定义 ID 使用下面的重定位归档，不依赖这些独立构建的客户端。

第二阶段的可独立复测产物：`scripts/build-gladio-native.ps1 -Portable -Output <新路径>` 和 `scripts/build-vortek-native.ps1 -Output <新路径>` 生成要求显式 socket 环境变量、以 `$ORIGIN` 搜索依赖的 ARM64 guest 客户端；不是替换完整 rootfs 的工具。Android 宿主 Vulkan 查询、纹理解码、调试转储的缓存来自 `Context.getCacheDir()`。`scripts/prepare-runtime-configs.py` 只抽查并生成 7 个已知文本配置模板（Fontconfig、Pulse、ALSA、X11 Compose、ICD），未改原归档、不改二进制，运行时接入尚未完成。配置原路径复原 SHA-256 全一致，替换为 `com.xecoy.pvzhe` 用户 10 的目录也通过。

## 自定义安装 ID（当前支持范围）

- `id`（传统布局中的 `app.id`）对应 Gradle 的 `applicationId`，是系统用于区分安装的包名。打包器读取它后自动选择运行时。`com.winlator` 直接复用原归档，其他 ID 在临时目录自动生成并完整校验迁移副本。
- 源码中的 `namespace com.winlator`、Java 类名、Manifest 中的 Activity 和 `Java_com_winlator_…` 等 JNI 符号互相引用。全局替换可能使系统找不到类或原生函数。修改安装 ID 时保留这些引用。
- `packId` 是游戏载荷的标识，独立于安装包名。更新版本时保持不变。
- 单独预检自定义 ID 会检查 ID 格式、长度和 所有锁定的源归档哈希。若同时提供 `--runtime-candidate`，会进一步验证该候选包全部内容。自动迁移在构建时执行。校验失败会停止打包，不会回退到旧包名。

`stage-runtime-relocation.py` 针对锁定 SHA-256 的现有归档生成候选包，不修改原文件。`com.xecoy.pvzhe` 实验方案把共同的旧 rootfs 前缀改写为同等字节宽度的应用私有别名；APK 在主用户下自行创建指向自己的 `files/rootfs` 的相对软链接。这样 `PT_INTERP`、`RUNPATH` 和二进制内路径的位置保持不变。`ld.so.cache` 的字符串位置也保持不变，但其排序与加载行为、Wine/XCB 实际调用仍必须真机验证。自定义 ID 支持 Debug 及自己签名的 Release。包名须满足 Android 标识符格式且能放入固定宽度（至多 23 个 ASCII 字符）；当前实现只支持主用户。生成和核验归档需要在 PATH 中有 `zstd`。

以下是可选的手工流程，适合复用已有迁移目录。

```powershell
python scripts/stage-runtime-relocation.py winlator/app/src/main/assets artifacts/packager-relocation/xecoy-candidate --application-id com.xecoy.pvzhe
# 先把打包输入中的 id（传统布局为 app.id）设为 com.xecoy.pvzhe，再生成全新的输出文件。
python scripts/pack-game.py 'D:\my-pack' --runtime-candidate artifacts/packager-relocation/xecoy-candidate --output 'D:\out\my-game-debug.apk'
# Release 用自己的 .env 或签名环境变量；后续更新使用同一密钥。
python scripts/pack-game.py 'D:\my-pack' --runtime-candidate artifacts/packager-relocation/xecoy-candidate --variant release --output 'D:\out\my-game-release.apk'
```

实验打包会在本次构建的快照上重新比对完整资产树：非迁移资产必须逐字节相同；所有迁移归档的成员逐项检查顺序、类型、权限、链接及内容。仅预定的同宽前缀变更可通过，不能靠提交一份自报哈希的清单夹带其他文件。实验 APK 源归档和最终 APK 已过哈希、签名及旧包私有路径扫描；扫描允许预先记录的第三方 `com.termux` 和 `com.intel.vtune` 字符串，不能据此证明这些路径绝不会被用到。遗留 PvZ Debug 也重新构建成功。PLC110 真机已验证隔离安装、私有 rootfs 别名、载荷部署、Wine 服务启动和 X11 窗口。应用私有目录的两个路径是绑定挂载，必要时按设备号和 inode 验证；文件部署用 `renameat2(RENAME_NOREPLACE)`，因为此设备禁止应用创建硬链接。通用模式现在用可从源码复编的 PE32 helper 在 Wine 中调用 `CreateProcessW`，不再把中文游戏路径交给旧 winhandler。PLC110 上中文 D 盘 EXE、C 盘工作目录、载荷写入、重新启动与 v1→v2 升级均通过；升级后未修改的出厂文件更新，修改过的配置和未追踪存档仍在。同机两个应用 UID 不同，原 `com.winlator` 的安装更新时间保持不变。升级验收从已经建立的实验前缀复测。随后在不存在的第二个 ID `com.xecoy.packprobe` 上完整首次安装，由该 APK 自建 rootfs 和容器；WGL 确认 `GL_VENDOR=ARM`、`GL_RENDERER=Gladio`，像素回读与 `SwapBuffers` 通过，并拍到橙色三角形和蓝色背景。`com.xecoy.pvzhe` 上也通过了同一 WGL 探针。另以两份不同 `packId` 的探针覆装实验 APK：DDraw7 HAL 对新容器返回 `DDRAW7_HAL_OK`（120 次 DrawPrimitive/Blt），但抓取的画面未呈现三角形，不能认定 3D 显示已验收；日志另有 Box64 查找原生 `libEGL.so.1` 的警告。WinMM 探针在另一新容器收到 `WHDR_DONE` 并写出标记，Android 音频历史记录也确认该应用 UID 的 AudioTrack 启动、路由、停止，未进行人工听测。创建两个新容器后，原演示容器的测试存档仍在。

真实游戏验证：以本机 PvZ 3.20.1 原 EXE、`main.pak`、DLL 和字体制作 `com.xecoy.packprobe` 测试包，在 PLC110 上已加载到游戏的「玩家守则」界面。早期测试以 `runtime.presentFlipInvert: true` 修正纯 2D 画面，该固定值不适合运行中切换 3D。现在建议用上面的自动模式。APK 更新后会重置上一个包版本的启动失败计数，存档和容器保持不变。随后在独立测试包中通过触摸及 Android 按键输入建立 `Packsmoke` 档案，进入冒险第 1 章 1-1，实际画面正常。重启测试包后，私有 Wine C 盘的 `users.dat` SHA-256 未变，并回到有既有档案的主菜单；没有验证整关通关或关卡中途进度恢复。Debug APK 在 PLC110 上仍会显示系统的 16 KB 对齐兼容提醒：稳定 APK 和这份测试 APK 都含同一组 24 个 4 KB PT_LOAD 对齐的 Android 宿主库，不能把弹窗当成新包名迁移故障，也不能把 Debug 能运行当作已支持全部 16 KB 设备。使用一次性测试密钥签名的非调试 Release（`com.xecoy.pvzrelease`）也完成了 PLC110 首次安装和启动，进入游戏「新用户」界面，没有继承其它包的档案；应用内创建独立角色并进入冒险 1-1，未显示 Debug 的系统提示。PLC110 的内核页大小是 4096 字节，未卸载其它包验证，也不将此结果外推到真正 16 KB 内核设备。一次性签名仅用于验收，不可当正式签名长期使用。稳定版 APK 前后只读 SHA-256 均与留档一致，未访问其存档。

有 ARM64 设备后，可用 `scripts/pack-smoke/verify-device.py --serial <ADB序列号> --aapt2 <AAPT2路径> --apksigner <apksigner路径> --v1 artifacts/packager-relocation/xecoy-upgrade-v1-experimental.apk --v2 artifacts/packager-relocation/xecoy-upgrade-v2-experimental.apk --evidence artifacts/packager-relocation/device-smoke` 复测。脚本先校验两包 ID、版本和 packId，要求主 ABI 是 ARM64，且实验包尚未安装；只对实验 ID 进行安装和覆盖升级。三个阶段都要求 Windows EXE 写出新的 marker；升级后应更新未改过的出厂文件，保留改过的配置和额外存档。证据目录必须不存在；脚本不会卸载任何包，也不会清空设备日志。
