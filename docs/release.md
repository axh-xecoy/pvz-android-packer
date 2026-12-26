# 构建、签名与发布

[返回首页](../README.md) · [文档索引](README.md) · [构建环境](03-build-env.md) · [存档与升级](initialization.md)

以下命令从仓库根目录运行，默认使用 `app/`。维护独立项目时，在脚本名后加上项目路径，例如 `python scripts/pack-game.py 'D:\my-game' --validate-only`。

## 生成测试包

```powershell
python scripts/pack-game.py --validate-only
python scripts/pack-game.py
```

默认构建 Debug，使用调试证书。要与正式版并存，请在独立项目中设置不同的 `id`。同一个安装 ID 即使换了名称和图标也无法同时安装两个版本。

## 正式签名

首次发布时准备自己的签名密钥。更新已有应用时继续使用原证书。把 [.env.example](../.env.example) 复制到仓库根目录的 `.env`，填写以下四项。已有 `.env` 时直接编辑，保留原配置。

| 变量 | 用途 |
| --- | --- |
| `KEYSTORE_PATH` | 密钥库文件路径 |
| `KEYSTORE_PASS` | 密钥库密码 |
| `KEY_ALIAS` | 签名密钥的别名 |
| `KEY_PASS` | 该别名对应的密钥密码 |

也可以直接设置环境变量，或在实际构建 Release 时用 `--signing-env` 指定独立文件。环境变量优先于同名文件值。写在文件中的相对证书路径相对于该文件所在目录，环境变量中的相对路径相对于当前工作目录。旧项目可以继续使用整套 `GAME_PACK_*` 变量，名称见[签名配置读取逻辑](../scripts/pack_signing.py)。请备份密钥，不要提交私钥、密码或 `.env`。

```powershell
python scripts/pack-game.py --variant release --validate-only
python scripts/pack-game.py --variant release
```

第一条命令检查输入和已有的发布编号，不读取签名私钥，也不写发布记录。第二条才会加载私钥、构建 APK 并验证签名。`--signing-env` 只能与第二条命令配合。

## 版本号与升级

`version` 是安装界面显示的版本，写入 Android 的 `versionName`。`versionCode` 是覆盖升级用的整数。**通用打包命令不会按构建次数自动递增编号。** 用同一版本重新发布时，要手动提供更大的编号，同时确认输出路径尚未使用。

| 情况 | 如何设置 |
| --- | --- |
| 正常发版 | 在 `pack.json` 写 `"version": "1.2.3"`，省略 `versionCode`，或传 `--version 1.2.3` |
| 临时换版本 | `--version` 覆盖配置中的版本和编号，重新计算编号，不改写源文件或 `packId` |
| 同版本再次发布 | 保留版本号，用 `--version-code` 指定大于上一次的整数。它优先于配置和自动计算 |
| 沿用旧项目 | 不传 `--version` 时，已配置的版本和编号组合会原样使用。传统布局读取 `app.versionName` 与 `app.versionCode` |

### 自动编号

版本号按 SemVer 写成 `主版本.次版本.修订号`，可附加预发布标识和构建信息，例如 `3.20.1-rc.1+build.5`。`--version` 不接受 `v3.20.1`、`3.20` 或 `3.020.1`。

自动编号先计算 `2 × (主版本 × 1000000 + 次版本 × 1000 + 修订号)`，预发布版再加 1，正式版再加 2。主版本范围为 0–1049，次版本和修订号各为 0–999。超出范围时用 `--version-code`，取值 1–2100000000。

| `--version` | 自动编号 |
| --- | --- |
| `3.20.1-rc.1` 或 `3.20.1-rc.2` | 6040003 |
| `3.20.1` 或 `3.20.1+build.5` | 6040004 |
| `3.20.2` | 6040006 |

同一基础版本的不同预发布标识和构建信息不会产生不同的编号。手动提高编号后，下一次发版也请预检，确认自动编号已经超过手动值。

### 覆盖已有版本

成功生成 Release 后，打包器按安装 ID 更新本机的 `.packager/releases/<id>.json`。即使 APK 尚未分发，也会记下本次编号和证书。删除旧 APK 不会重置记录。Debug 不更新记录，记录也不会随 Git 同步。

换电脑或接手已有应用时，用 `--previous-apk` 指向上一版已签名的 APK。下例假设旧版是 `3.20.1`，新编号比旧版大。

```powershell
python scripts/pack-game.py --variant release --version 3.20.2 --previous-apk 'D:\out\game-3.20.1-release.apk' --validate-only
python scripts/pack-game.py --variant release --version 3.20.2 --previous-apk 'D:\out\game-3.20.1-release.apk'
```

打包器会验证旧包签名，核对安装 ID 与编号。实际构建时还会比较新旧证书。如果本机也有记录，两套检查都要通过。请同时保持 `packId` 和工作目录稳定，检查[游戏目录的替换规则](initialization.md#哪些数据会被替换)。

## 输出位置

默认路径为 `output/<id>/<version>/<id>-<version>-<debug或release>.apk`。例如 `output/com.example.pvz/1.0.0/com.example.pvz-1.0.0-debug.apk`。每次构建会生成三个文件。

| 文件 | 内容 |
| --- | --- |
| `*.apk` | 已签名安装包。用 `apksigner` 验证签名，`aapt2` 核对安装 ID 和版本字段 |
| `*.apk.sha256` | APK 的 SHA-256 与文件名 |
| `*.apk.build-info.json` | 安装 ID、版本、证书指纹、文件哈希、构建时间、Git 提交及工作区状态 |

打包器不会覆盖已有的 APK 或同名报告。使用 `--output` 时，先创建父目录，选择项目输入目录和 Android 源码树之外的新文件。`--output` 和 `--validate-only` 不能同时使用。

```powershell
python scripts/pack-game.py --variant release --version 3.20.1 --version-code 6040005 --output 'D:\out\game-6040005.apk'
```

打包时会复核 APK 中的清单与文件内容，并执行 [16 KB 对齐检查](runtime.md#16-kb-内存页检查)。构建命令不会自动安装。发布前还需在目标设备上检查首次启动、控件、音频、画面，以及覆盖安装后的存档。
