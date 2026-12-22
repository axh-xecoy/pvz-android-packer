# 00 · 基线选择

## 结论

**用 Winlator 11.2 源码重做，不在旧的 apktool 包上继续改。**

本项目最初基于 [Winlator 11.2 的 30aafbd 提交](https://github.com/brunodev85/winlator/commit/30aafbd)，Android 工程来自 [winlator-app](https://github.com/brunodev85/winlator-app)。以下内容记录当时的技术选型，当前打包流程见[打包指南](15-packager-quickstart.md)。

## 旧包（`E:\Work\pvzHE\Build-New\android-pack`，产物 `植物大战僵尸杂交版v3.5.apk`）

证据来自 `pack/apktool.yml` 与 `pack/assets/`：

| 项 | 旧包 | 影响 |
| --- | --- | --- |
| rootfs 格式 | `imagefs.txz`（160 MB） | 旧运行时，对应 Winlator 1.x–2.x 时代 |
| Box64 / Box86 | `box64-0.2.7` / `box86-0.3.0` | 32 位靠 box86，翻译效率低 |
| DX 层 | 容器配置用 `wined3d` | 没有 d8vk，D3D8 走 wined3d 更慢 |
| Turnip | 23.0.0 / 24.1.0 | 老驱动 |
| package | `com.winlator23` | 已被"直装版"生态用过的包名 |
| targetSdk | 30 | 无 ForegroundService 保活 |
| 结构 | `XrActivity`（VR）仍在 manifest | 老版本特征 |
| 改法 | apktool 反编译 + smali 改 | 上游一更新就全部重做 |

旧包的**有效资产**（不要浪费）：

- `pack/assets/game.tar`（241 MB）：已打包好的 3.20.1 游戏目录
- `pack/assets/default_container_config.json`：可用的容器参数（800×600 / turnip / alsa / zink 环境变量）
- `pack/res/mipmap-*`、`E:\Work\pvzHE\icon\`：品牌图
- `android.keystore`（`Build-New\android-pack\android.keystore`）：可复用的签名

## 新基线（本仓库）

| 项 | 11.2 | 对杂交版的意义 |
| --- | --- | --- |
| Wine | 10.x 代（WoW64） | x86-64 Wine WoW64 加载 32 位 PE，Box64 转译其 x86 代码。详见[位宽实测](41-box64-width.md) |
| Box64 | `0.4.4` | 比 0.2.7 快一大截，这是帧数的大头 |
| DX 层 | `d8vk-1.0` + `dxvk-2.4.1` + `cnc-ddraw` | **d8vk 专治 D3D8**，正好命中这个游戏的 `d3d8.dll` |
| Turnip | `26.2.0` | 骁龙 Adreno 的新驱动 |
| 保活 | `ForegroundService` | 切后台不掉线，回来秒回 |
| targetSdk | 28 | 绕过 Android 10+ "可写目录禁止 exec" 的限制，**必须保留** |

## 已知取舍

- `targetSdk 28` 不能上架 Google Play（无所谓，本来就上不了）。
- Android 工程根在 `winlator/`，模块在 `winlator/app/`，Gradle 构建命令在 `winlator/` 下执行。
- 本仓库用**部分克隆**拉取，`wine_addons/`（280 MB 的 gecko/mono msi）与
  `installable_components/`（40 MB）被 sparse-checkout 排除，构建不需要它们。
  若日后需要：`git sparse-checkout set --no-cone '/*'`。
