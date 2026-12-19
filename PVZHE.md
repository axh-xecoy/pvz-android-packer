# pvzhe-for-android

把《植物大战僵尸杂交版 v3.20.1》（32 位 Win32 / D3D8 / SexyAppFramework 魔改引擎）
封装成一款**看起来就是原生手游**的 Android APK。

目标不是"能在手机上跑"，而是：

> 双击桌面图标 → 游戏画面。全程看不到容器、Wine、XServer、Box64。

## 上游

本仓库是 [brunodev85/winlator](https://github.com/brunodev85/winlator) 的 fork（LGPL-2.1）。

- 基线版本：**Winlator 11.2**（`winlator/` 源码来自 `brunodev85/winlator-app`）
- 基线提交：`30aafbd`（Update box64 from installable components）
- 保留 `upstream` 远端以便跟进上游修复

## 为什么不能只改图标

| 事实 | 出处 | 后果 |
| --- | --- | --- |
| 唯一桌面入口是 `MainActivity` | `winlator/app/src/main/AndroidManifest.xml` | 改图标只是给"容器管理器"换皮 |
| 游戏画面在 `XServerDisplayActivity`，`exported="false"` | 同上 | 外部 App **无法**用 Intent 直接调起，做壳子这条路走不通 |
| 容器列表 / 设置 / 输入映射编辑器都在同一个 APK | `ContainersFragment`、`SettingsFragment`、`InputControlsFragment` | 不删代码，用户迟早滑进 Winlator 界面 |

真正的"直启"契约藏在上游代码里（`winlator/app/src/main/java/com/winlator/ShortcutsFragment.java`）：

```java
Intent intent = new Intent(activity, XServerDisplayActivity.class);
intent.putExtra("container_id", shortcut.container.id);
intent.putExtra("shortcut_path", shortcut.file.getPath());
activity.startActivity(intent);
```

我们做的事就是：**用自己的入口 Activity 把这两行 extra 拼好**，并让"容器和游戏"
在用户看不见的地方自动就位。

## 目录

```
pvzhe-for-android/
├── winlator/             # winlator-app 源码（Android 工程主体）
├── android_alsa/         # 音频服务（CMake）
├── glibc_patches/        # glibc 补丁
├── input_controls/       # 上游自带的 .icp 触控配置
├── vortek/               # Vulkan 渲染器源码
├── gladio/               # 图形层源码
├── docs/                 # 本项目文档（基线 / 无感规范 / 启动链路 / 构建 / 路线图）
├── app/                  # 打包配置、图标、游戏本体和覆盖文件
├── scripts/              # 构建与打包脚本
└── PVZHE.md              # 本文件
```

## 文档

| 文档 | 内容 |
| --- | --- |
| [docs/00-baseline.md](docs/00-baseline.md) | 基线选择，以及与旧 apktool 包 v3.5 的对比 |
| [docs/01-seamless-spec.md](docs/01-seamless-spec.md) | "无感"验收标准（12 条） |
| [docs/02-boot-flow.md](docs/02-boot-flow.md) | 启动链路、改造点清单、首次安装策略 |
| [docs/03-build-env.md](docs/03-build-env.md) | 本机构建环境与缺口 |
| [docs/04-roadmap.md](docs/04-roadmap.md) | P0–P3 分阶段计划 |

## 状态

- [x] 拉取上游源码（镜像 `ghfast.top`，部分克隆，跳过 `wine_addons`）
- [ ] 原版 Winlator 11.2 编译通过
- [ ] 手动跑通 3.20.1（验证帧数/中文/音频）
- [ ] P0 直启
- [ ] P1 去 UI + 品牌
- [ ] P2 首次启动优化 + 触控
- [ ] P3 机型适配

## 合规

- 上游为 **LGPL-2.1**：对外分发本 fork 必须公开 App 层修改。
- 游戏资源版权属 PopCap / 潜艇伟伟迷，**不得公开分发**；本仓库只放脚本与补丁，
  游戏文件通过 `app/game/` 本地注入（已被 gitignore）。
