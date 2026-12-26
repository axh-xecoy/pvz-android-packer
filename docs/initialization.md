# 首次初始化与版本更新

[返回首页](../README.md) · [文档索引](README.md) · [项目配置](15-packager-quickstart.md) · [签名与发布](release.md)

这里说明默认 `app/` 布局。游戏文件在安装或覆盖升级后的首次启动时部署。使用旧式 `C/`、`D/` 目录的项目另见[传统布局](drives.md)。

## 哪些数据会被替换

| 输入 | 首次初始化 | 覆盖升级 |
| --- | --- | --- |
| `overlay/` | 写入 C 盘，替换同名文件 | 完全跳过，保留玩家修改，不恢复被删文件，不追加新版预设 |
| `registry.json` | 游戏启动前预填 | 完全跳过，不重设、不补缺、不追加 |
| `game/` | 安装完整游戏目录 | 整体替换，包括清除旧版独有、被修改或玩家新增的文件 |
| `controls.json` | 使用当前布局 | 直接使用新版定义，删除的控件不再出现 |
| `tips.json` | 启动时随机抽取一条 | 从新版提示中抽取，省略文件或填空数组时隐藏 |

即使首版的 `overlay/` 为空、`registry.json` 是 `[]`，升级也不会补写后来新增的内容。玩家删除了预置文件，下次启动或更新都不会把文件补回来。普通重启不会替换游戏目录。

**先确认游戏实际把存档写在哪里。** 如果存档就在游戏目录里，覆盖升级会把它和旧版游戏一起删除。请在发布前让游戏将存档写到 Wine 的 `C:\ProgramData` 或用户的 `AppData`。把初始存档放进覆盖目录并不会改变游戏自己的读写路径。

在 [`exports`](exports.md) 中声明的 C 盘目录每次启动都会检查并递归补建。补建只创建缺失目录，不会重新写入初始化文件。

## 覆盖 C 盘文件

`app/overlay/` 的根目录对应当前应用容器的 `C:\`。首次初始化时同名文件会被替换，电脑和其他应用的文件不受影响。

| 输入文件 | 启动后的位置 |
| --- | --- |
| `app/overlay/game.ini` | `C:\game.ini` |
| `app/overlay/Games/MyGame/settings.ini` | `C:\Games\MyGame\settings.ini` |
| `app/overlay/Users/xuser/AppData/Roaming/MyGame/save.dat` | `C:\users\xuser\AppData\Roaming\MyGame\save.dat` |
| `app/overlay/ProgramData/MyGame/options.ini` | `C:\ProgramData\MyGame\options.ini` |

以经典杂交版的预置角色为例，把同一份存档的 `users.dat`、`user1.dat` 和 `user1.HEd` 放在 `app/overlay/ProgramData/PopCap Games/PlantsVsZombies/pvzHE/yourdata/`。例如旧版 `archive.tar` 顶层已有 `ProgramData/`，只需把其中的存档按原目录解压到 `app/overlay/`。这些文件由本地打包者提供，Git 默认忽略。首次安装会直接读取该角色，升级不改动已有玩家的存档。

保持原始相对路径，不要使用符号链接、越界路径或只差大小写的重名文件。`game/` 和 `overlay/` 根部的空 `.gitkeep` 只为保留目录而存在，打包会跳过它。`C:\windows\pack-launch.exe` 和 `C:\windows\pack-launch.dat` 由打包器保留。

## 注册表预填

[registry.json](../app/registry.json) 顶层直接写数组。游戏启动前，Windows 启动助手通过 Wine 的注册表 API 写入各项。没有预设时写 `[]`。下面是演示数据，只有游戏实际读取对应键值时才会生效。

```json
[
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
    "value": "D:\\PvZ"
  }
]
```

每项只接受 `key`、`name`、`type`、`value` 四个字段，都要填写。每包最多 256 项，同一路径下不能重复声明同名值。`name` 填 `""` 表示默认值。

| `type` | `value` 的格式 |
| --- | --- |
| `REG_SZ` | 字符串，例如 `"D:\\PvZ"` |
| `REG_EXPAND_SZ` | 可含环境变量的字符串，例如 `"%APPDATA%\\MyGame"` |
| `REG_DWORD` | 0 到 4294967295 的整数，不带引号 |
| `REG_BINARY` | 1 到 2048 字节的连续十六进制字节对，例如 `"00abff"` |

`key` 支持 `HKCU`、`HKLM` 和对应的全名。子键路径与值名分别最多 255 个 UTF-16 代码单元，字符串值最多 4096 个，不得包含 NUL。写入使用 32 位注册表视图，Wine 可能将 `HKLM\Software` 映射到 `Wow6432Node`。

仓库里的注册表样例包含杂交版的 3D 检测结果。换游戏时请先核对这些值，详见[显示与 3D 设置](compatibility.md#切换-2d-和-3d)。不要把账户凭据或个人存档当作示例发布，打进 APK 的内容可以被读取。

## 覆盖升级前的检查

1. 用相同的安装 ID 和签名，递增 [versionCode](release.md#版本号与升级)。保持 `packId` 和 `cwd` 不变。默认 `packId` 为 `default`，不同安装 ID 的私有数据相互隔离。
2. 为 `cwd` 选择游戏专用的 D 盘目录，默认是 `D:\PvZ`。D 盘其他目录保持原样。升级需要足够的空间暂存整份新游戏。
3. 用独立的测试安装 ID 先装旧版，创建一份测试存档，再覆盖新版。确认存档和玩家设置保留、旧游戏独有文件消失、新控件和提示生效。

打包版先解包并按清单校验文件，再切换整个游戏目录，最后清理旧目录。解包、校验或目录切换失败时保留旧目录，下次启动重试。运行时管理的启动助手、图形组件和浏览器关联有自己的更新规则。

清除应用数据或更换 `packId` 会重新初始化环境。旧测试容器 `pvzhe-classic` 不会自动迁移到 `default`。
