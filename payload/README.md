# payload/ · 游戏载荷（不入库）

这里放最终要打进 APK 的游戏文件。**整个 `payload/` 被 `.gitignore` 排除**，
因为游戏资源版权属 PopCap / 潜艇伟伟迷，不能进代码仓库。

## 需要的东西

把 `E:\Work\pvzHE\Game\植物大战僵尸杂交版v3.20.1\` 下的文件放进 `payload/game/`：

```
payload/game/
├── PlantsVsZombies.exe
├── main.pak              # 215 MB，加密资源包
├── bass.dll
├── gdi42.dll             # 字体钩子，Windows 专用，Wine 下多半用不到（保留无妨）
└── fonts/                # 需要中文字体时一起带上
```

启动器 `pvzhe-launcher-ex-2.exe` **不要放**——我们直接拉 `PlantsVsZombies.exe`。

## 两种用法

1. **打进 APK**（默认）：构建脚本会把 `payload/game/` 塞进
   `app/app/src/main/assets/pvzhe/game/`，首次启动解到容器 `D:\PvZ`。
2. **外部注入**（开发期推荐）：`adb push payload/game /sdcard/Android/data/<包名>/files/game`，
   改代码优先读外部目录，免得每次重打 230 MB。

## 当前状态

已从 `E:\Work\pvzHE\Game\植物大战僵尸杂交版v3.20.1\` 复制到位（约 258 MB）。

## 注意：不要用旧包的 game.tar

`Build-New\android-pack\pack\assets\game.tar` 里确实是**同一套目录结构**
（`Program Files (x86)/pvzHE/`），但那是 **v3.5 时期**的游戏，不是 3.20.1。
它只适合用来参考"装到哪个路径、带哪些文件"，**不要拿它当载荷**。

它同时包含 `ProgramData/`、`AppData/` 之类的安装痕迹，说明旧方案是
"把游戏塞进 C 盘 Program Files + 带存档"，我们在 11.2 上改用 `D:\PvZ` 更干净。
