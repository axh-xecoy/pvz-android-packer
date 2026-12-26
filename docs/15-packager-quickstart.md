# 项目配置与启动

<a name="通用-windows-游戏离线-apk-打包器"></a>

[返回首页](../README.md) · [文档索引](README.md) · [构建环境](03-build-env.md) · [签名与发布](release.md)

## 默认项目

在仓库根目录执行 `python scripts/pack-game.py` 会读取 [app/pack.json](../app/pack.json)。传 `.` 或 `app` 也会选择同一目录。日常打包只改 `app/`，Android 工程在 `winlator/`。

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

把游戏目录里的文件直接复制进 `game/`，保留 DLL、字体和资源子目录。例如 `game/PlantsVsZombies.exe` 会出现在 Wine 的 `D:\PvZ\PlantsVsZombies.exe`。如果多套了一层游戏目录，请调整目录结构或按[子目录启动示例](#选择启动方式)设置 `exec`。

## 新建独立项目

需要同时维护几款游戏时，每款各建一个目录。命令中的路径可以包含空格。

```powershell
python scripts/pack-game.py init 'D:\my-game' --name '我的游戏' --app-id com.example.mygame --exe 'Game.exe'
```

`init` 只运行一次。它创建 `game/`、`overlay/` 和四个 JSON 文件。省略 `--app-id` 会生成独立安装 ID。把游戏文件放进 `D:\my-game\game\` 后，后续命令都把 `D:\my-game` 作为项目路径。

```powershell
python scripts/pack-game.py 'D:\my-game' --validate-only
python scripts/pack-game.py 'D:\my-game'
```

## 应用信息

下面是一份可独立使用的 `pack.json`。省略 `exec` 时，打包版直接运行工作目录里的 `Game.exe`。

```json
{
  "name": "我的植物大战僵尸改版",
  "shortName": "我的改版",
  "id": "com.example.mygame",
  "version": "1.0.0",
  "exe": "Game.exe"
}
```

| 字段 | 用途 |
| --- | --- |
| `name` | 安装界面和加载页的全名 |
| `shortName`（可选） | 桌面图标名称。省略时沿用全名，建议用 4～5 个汉字并在目标手机检查 |
| `id` | Android 安装 ID。每款游戏用独立 ID，更新时保持原值。自定义 ID 目前只支持 Android 主用户，最长 23 个 ASCII 字符 |
| `version` | SemVer 版本号。通过 `--version 1.2.3` 传入时可省略 |
| `exe` | 实际游戏的 EXE 文件名，用来匹配窗口、识别运行配置和提取图标。只填文件名 |
| `exec`（可选） | Windows 启动命令。省略时运行 `exe`，填写时仅执行这条命令 |
| `exports`（可选） | [文件管理](exports.md)的开放目录列表。省略或填写 `[]` 时隐藏入口 |

### 图标和高级字段

把 `icon.ico` 放在 `pack.json` 旁边即可更换图标。没有这个文件时，打包器尝试从游戏 EXE 提取，再回退到默认图标。显式填写的 `icon` 优先级最高。找到的图标损坏会报错，含 Windows 位图的 ICO 需要 Pillow。

| 可选字段 | 何时填写 |
| --- | --- |
| `icon` | 指定项目目录内的 PNG 或 ICO 相对路径，例如 `"branding/game.png"` |
| `versionCode` | 同一版本再次发布或需要延续旧编号时，见[版本号与升级](release.md#版本号与升级) |
| `cwd` | 改变游戏工作目录及 `game/` 在 D 盘的目标目录。默认 `D:/PvZ`，请保留专用目录 |
| `packId` | 默认 `default`。沿用已有容器时保持原值，详见[存档与升级](initialization.md) |
| `screenSize`、`presentFlipInvert` | 排查画面尺寸或翻转问题，见[兼容性](compatibility.md) |
| `preset`、`box64` | 手动选择渲染或转译方案，通常交给[自动识别](compatibility.md#自动选择运行配置) |

## 选择启动方式

| 使用场景 | `exec` 的 JSON 值 | `exe` 的 JSON 值 |
| --- | --- | --- |
| 直接启动游戏 | 省略 | `"Game.exe"` |
| 从子目录启动并传入参数 | `"bin\\Game.exe -window"` | `"Game.exe"` |
| 先运行批处理 | `".\\start.bat"` | `"Game.exe"` |
| 先运行无交互启动器 | `"Launcher.exe --start"` | `"Game.exe"` |

`exe` 和 `init --exe` 都只接受文件名。直接启动子目录里的游戏时，`exec` 的首个程序名应与 `exe` 一致，打包器会按命令里的子目录查找目标。若先运行脚本或另一个程序，目标游戏要放在 `game/` 根目录，`exe` 仍然写实际游戏的名称。

例如把 `start.bat` 和 `Game.exe` 放到同一个 `game/` 目录，配置如下。

```json
{
  "name": "我的游戏",
  "id": "com.example.mygame",
  "version": "1.0.0",
  "exe": "Game.exe",
  "exec": ".\\start.bat"
}
```

```bat
@echo off
Game.exe
```

也可把 `exec` 换成 `"Launcher.exe --start"`。脚本或无交互启动器负责启动游戏，打包器不会再启动第二次。加载页等待目标游戏的首个可见画面，命令行窗口不会提前触发切换。

直接启动游戏 EXE 时无需命令解释器。带参数的命令、脚本和其他启动器在手机上由 Wine 的 `cmd.exe` 执行。Windows 路径中的反斜杠和引号需要按 JSON 转义，例如 `"exec": "\"My Game.exe\" -window"`。打包时不会在电脑上执行这条命令。

游戏通过 Windows 默认浏览器关联打开 HTTP 或 HTTPS 链接时，打包版会交给手机处理，适合在游戏里跳转到更新页。游戏自行决定何时检查更新。[查看网页跳转示例与限制](02-boot-flow.md#从游戏打开网页)

## 加载小贴士

在 [tips.json](../app/tips.json) 里写一个 UTF-8 字符串数组，每项是一条非空提示。

```json
[
  "双指上下滑动，可以滚动列表。",
  "双指上下滑动，可以滚动列表。",
  "试试在帮助里查看常用快捷键。"
]
```

每次启动等概率抽取一个数组位置，从准备运行环境到游戏显示首帧都显示同一句。重复的条目会保留，所以上例中第一句话的出现概率为 2/3。相邻两次启动也可能抽到同一句。

提示显示在「游戏加载中……」下方。长句自动换行，最多显示三行，超出部分用省略号表示。可以用 `\n` 指定换行。删除文件或写 `[]` 时不占额外空间。

## 打包命令

```powershell
python scripts/pack-game.py --validate-only
python scripts/pack-game.py
```

校验结果会列出实际采用的安装 ID、版本、编号和图标来源。构建默认生成 Debug APK。首次发布、重复打包和覆盖安装请看[构建与发布](release.md)。

## 相关专题

| 任务 | 说明 |
| --- | --- |
| <a name="游戏和初始化文件"></a><a name="首次初始化与版本更新"></a><a name="文件覆盖和注册表预填"></a>预置文件与注册表 | [C 盘覆盖、存档路径和升级规则](initialization.md) |
| <a name="屏幕控件"></a><a name="自定义按钮"></a>屏幕控件 | [预设开关和自定义按钮](controls.md) · [键鼠映射表](controls-bind.md) |
| <a name="自动选择运行配置"></a><a name="加载页和后台运行"></a><a name="2d-和-3d-方向切换"></a>游戏兼容性 | [渲染、启动、后台恢复和 3D 切换](compatibility.md) |
| <a name="版本号与升级"></a><a name="生成-apk"></a>构建与升级 | [签名、版本编号、输出位置与发布检查](release.md) |
| <a name="传统-cd-盘布局"></a>维护旧项目 | [传统 C/D 盘布局](drives.md) |
| <a name="16-kb-内存页检查"></a><a name="验证"></a><a name="自定义安装-id当前支持范围"></a>运行时开发 | [安装 ID、16 KB 检查和真机验证](runtime.md) |
