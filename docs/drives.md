# 传统 C/D 盘布局

[返回首页](../README.md) · [文档索引](README.md) · [默认项目布局](15-packager-quickstart.md) · [签名与发布](release.md)

已有项目使用 `schemaVersion: 1`、`app` 和 `launch` 对象时，按本页维护。新建 PVZ 项目推荐使用 `game/` 布局，便于整体替换游戏目录和配置 `controls.json`、`tips.json`。

## 创建项目

在仓库根目录先按[环境指南](03-build-env.md)完成检查。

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

示例引用了目录树中的 `icon.png`。如果没有这个文件，删除 `app.icon` 字段即可。

- `D/` 是 D 盘内容，`C/` 只补充实际 Wine 前缀里的文件，`overlay/` 用于主动覆盖 C 盘文件。EXE 至少出现在一个盘里。无需 `main.pak`。
- `app.icon` 可选，支持项目内的 PNG 和 ICO。省略时依次尝试项目根目录的 `icon.ico`、游戏 EXE、默认图标。
- 省略 `launch.cwd` 默认使用 EXE 所在目录。显式指定时必须是载荷中实际存在的目录。`args` 省略或留空数组。
- 建议在首次发布前设置稳定的 `packId`，后续重命名游戏或 EXE 时保持此值不变。未提供时由应用名、ID 和入口路径派生，并不随版本或内容改变。
- 从干净安装导出游戏目录，不放私人存档。工具拒绝非普通文件、符号链接、Windows 名称/大小写冲突和目录逃逸。它不运行 Windows 安装器。

## 初始化和更新

- `C/` 和 `D/` 按文件增量部署。更新时，旧版已被玩家修改的文件和未跟踪存档会保留。默认布局中的 `game/` 则会整体替换，切换布局前请用独立包验证。
- `overlay/` 与 `pack.json` 同级，仅首次初始化时覆盖 Wine C 盘。`C/` 和 `overlay/` 不能指向同一个文件，`C/windows/` 受保护。具体限制见[文件覆盖](initialization.md#覆盖-c-盘文件)。
- 注册表数组放在 `pack.json` 顶层的 `registry` 字段，与 `app`、`launch` 并列。数组内容与[注册表预填示例](initialization.md#注册表预填)相同，仍只预填一次。
- `versionName` 和 `versionCode` 写在 `app` 对象里，命令行覆盖方式与[默认布局](release.md#版本号与升级)相同。`launch.exe` 在此布局使用完整的 Wine 路径。

## 已有样例

[杂交版 3.20.1 的旧式 pack.json](examples/classic/pack.json) 以 `D:/PvZ/PlantsVsZombies.exe` 为入口，并在首次初始化时预填 `Test3D` 检测结果。它只包含配置，使用了当时的版本号、安装 ID 和容器标识。维护已有应用时保留自己的 `app.id` 和 `packId`，按需参考 `runtime` 和 `registry`。
