# 可复用游戏 APK 打包器：设计草案

本草案不是已实现的打包命令。复用当前已经验证过的运行时，不把帧率实验或换 FEX 纳入打包器迁移。

## 输入项目

```text
my-game/
├── pack.json
├── icon.png
├── D/                   # 可选，完整的便携游戏目录，直接映射为 D:\
│   └── Game.exe
└── C/                   # 可选，现有 Wine C:\ 的增量，不是第二份 C 盘
    └── Program Files/
        └── Example/
```

```json
{
  "schemaVersion": 1,
  "app": {
    "id": "com.xecoy.pvzhe",
    "name": "示例游戏",
    "icon": "icon.png",
    "versionName": "1.0.0",
    "versionCode": 1
  },
  "launch": {
    "exe": "D:/Game.exe",
    "cwd": "D:/",
    "args": []
  },
  "runtime": {
    "profile": "wined3d-gladio",
    "screenSize": "1080x600"
  }
}
```

`launch.exe` 也可用 `C:/Program Files/Example/Game.exe`；省略 `cwd` 时用 EXE 所在目录。参数用数组，不接受任意 shell 命令。构建期校验启动文件、路径大小写冲突、盘符、越界、符号链接和输入版本。随后由现有 Windows 启动器按 Windows 规则传参，不能把数组拼进 Android shell。`runtime.profile` 是兼容性选择，不自动保证所有 Windows 程序都可运行。PvZ 的特殊注册表和启动设置变为显式兼容预设，不应作用到默认通用项目。

## 部署和升级

- 构建时将输入编进 APK，资源、应用名、图标及签名由构建目录生成，不污染运行时源码。首次启动离线部署到应用私有目录；不经过共用的 `/sdcard/PvZHE`。正式包默认关闭外部 `env.txt`、外部 `libGL.so` 替换等开发入口。
- 先部署 Wine 模板，再合并 `C/` 到实际容器前缀的 `drive_c`，映射 `D/` 后启动。覆盖模板中系统文件是有风险的显式选项，不默认允许；安装注册表可另做增量，不能把整份 `user.reg` 当项目配置替换。首版支持已安装的游戏文件，不承诺自动跑安装器。
- 用版本和文件清单记录完成的部署；失败不留下“已完成”标记。同一 APK 多次启动不得覆盖用户后来改过的文件。升级首版应保守：只自动升级仍与上一版出厂内容相同或尚未存在的文件，保留用户新增/改写文件，并报告冲突；不靠整个目录重解包做升级。不能预设所有游戏都把存档放在特定目录。
- `applicationId` 决定 Android 安装身份，Java `namespace`、类名和 JNI 符号继续使用现有 `com.winlator`。两个不同 ID 的包应可共存。同 ID 覆盖安装须使用同一签名，换 ID 不会继承旧包存档。发布签名由调用者提供，不将密码放进项目 JSON。

## 包名是运行时迁移，不只是 Gradle 配置

- Gradle/Manifest：把 ID 作为构建参数，保持 namespace；审计 Provider authority、Intent/component 查找和外部调试目录。现有 FileProvider 已使用 `${applicationId}`，不是所有 `com.winlator` 都应该替换。
- Android/guest 进程边界：从 `Context.getFilesDir()` / `getCacheDir()` 出发，将 rootfs 与 X11、Gladio、Vortek、共享内存等路径传给各自运行时；新增包名必须检查 Unix socket 路径的字节上限。不能把 Java 包路径混同成 app data 根目录。
- 预构建 rootfs 与组件：这次只读扫描了 25 个资产归档，仅基础 rootfs 就有 165 个文件含旧包私有路径（含 6 个 ELF `PT_INTERP`、140 个 `DT_RUNPATH` 命中）；基础归档之外还在 Box64、rootfs patches、Gladio、Vortek、Turnip、VirGL 和容器模板中发现路径或链接。应逐一核查 `ld.so.cache`、Wine 临时/NLS 路径、Fontconfig、ALSA/PulseAudio、Vulkan ICD 配置、归档符号链接及驱动组件。目标是尽量让路径可重定位；必须使用绝对路径的 ELF 解释器应采用明确的解释器启动/生成策略，而不是全局定长字符串替换。预制包内的硬编码不被改 Java/CMake 自动消除。
- 已有 Box64 `PT_INTERP` 补丁只处理一个 ELF 的一个字段，而且限于原有空间；补丁成功不代表 Wine、X11 或 OpenGL 加载成功。旧兼容笔记记录了 `com.xecoy.pvzhe` 的连锁失败。是否必须重建整个 rootfs 尚待逐组件验证，但至少要替换或重建不能可靠重定位的组件。

## 推荐交付顺序

1. **同 ID 通用核心**：通过 JSON 及输入目录组装 APK；先用小型 Win32 测试程序分别验证从 C/D 启动、非 ASCII 路径、参数/工作目录、首次离线部署和二次启动不覆写，然后回归 PvZ。默认 ID 保持原值，不把同 ID 包宣传为可共存。
2. **可自定义 ID**：对运行时依赖做重定位后，在同一设备同时安装 `com.winlator` 与 `com.xecoy.pvzhe`，分别以冷安装跑通私有目录解包、Box64/Wine、窗口、GLX 3D、音频、退出与重启。新包不能依赖原包的路径；必要时增加只装新包的独立环境测试。检查再安装/升级不抹掉旧存档。这一步实测之前，不把自定义 ID 标为可用。
