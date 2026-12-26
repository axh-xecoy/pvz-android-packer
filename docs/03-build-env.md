# 构建环境

<a name="03--构建环境"></a>

[返回首页](../README.md) · [文档索引](README.md) · [项目配置](15-packager-quickstart.md) · [构建与发布](release.md)

以下命令使用 PowerShell，工作目录为仓库根目录。Android Gradle 工程位于 `winlator/`。克隆主仓库即可获得 Android、Gladio 和 Vortek 的源码，日常打包使用配套的运行时归档。

<a name="当前打包环境"></a>

## 准备工具

| 工具 | 要求 |
| --- | --- |
| Python | 3.10 或更高。Pillow 负责位图图标，resvg-py 负责自定义 SVG 按钮 |
| Java | JDK 21，`JAVA_HOME` 指向 JDK 根目录 |
| Android SDK | 设置 `ANDROID_HOME` 或 `ANDROID_SDK_ROOT`，也可以在 `winlator/local.properties` 中设置 `sdk.dir` |
| Android 构建组件 | Android 35、Build Tools 35.0.0、CMake 3.22.1、NDK 24.0.8215888 |
| zstd | 自定义安装 ID 时放到 `PATH`，用于处理运行时归档 |

使用 Android SDK Manager 选择以上组件，或在 `sdkmanager` 可用时执行第一条命令。

```powershell
sdkmanager "platforms;android-35" "build-tools;35.0.0" "cmake;3.22.1" "ndk;24.0.8215888"
python -m pip install Pillow resvg-py
pwsh -File scripts/check-env.ps1 -CustomId
```

也可以用 `python scripts/pack_android.py --custom-id` 检查构建工具。使用原安装 ID `com.winlator` 时可以省略 `-CustomId` 或 `--custom-id`。项目使用仓库内的 Gradle 8.14.3 Wrapper，首次构建会下载缺少的依赖。

## 区分环境问题和配置问题

1. 环境检查失败时，先检查 `JAVA_HOME`、SDK 目录和缺少的组件。`java -version` 使用的 Java 可能与 `JAVA_HOME` 不同。
2. 环境检查通过后，在 [app/](../app/) 准备游戏和配置，运行 `python scripts/pack-game.py --validate-only`。这一步校验文件与配置，实际构建时还会重新检查工具链。
3. 运行 `python scripts/pack-game.py` 生成测试包。正式构建需要[配置签名](release.md#正式签名)。

<a name="旧版-pvz-构建"></a>

## 维护 Android 工程

日常打包不需要单独编译原生客户端。要重建 Gladio 或 Vortek，另备交叉编译 sysroot 和 NDK 29.0.13846066，通过脚本的 `-CrossRoot` 和 `-Ndk` 指定位置，详见[运行时开发](runtime.md)。

直接构建旧版 Android 工程适合检查宿主源码。该命令不会读取 `app/pack.json` 或打包当前游戏。

```powershell
Set-Location winlator
.\gradlew.bat :app:assembleDebug
```

旧工程的产物位于 `winlator/app/build/outputs/apk/debug/app-debug.apk`。

<a name="签名与调试"></a>

调试独立游戏包时使用启动组件 `<安装ID>/com.pvzhe.hybrid.BootActivity`，为测试包设置独立安装 ID。正式发布时按[签名指南](release.md#正式签名)配置自己的证书。

<a name="实测结果2026-12-02"></a>

### 早期构建记录

2026-12-02 的宿主 Debug 构建耗时 56 秒，产物 150.2 MB，包名 `com.winlator`，版本 11.2，`targetSdk` 为 28，目标 ABI 为 `arm64-v8a`。当时 `compressDebugAssets` 曾因 JVM 堆不足失败，已在 `winlator/gradle.properties` 中设置 `-Xmx6g`。同次构建还记录了 AGP 8.4.2 对 SDK 35 的提示和 904 条 Vortek 指针类型警告。历史体积和警告数不代表当前游戏包。
