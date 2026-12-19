# 03 · 构建环境

## 当前打包环境

克隆主仓库即可获得 Android、Gladio 和 Vortek 源码。项目根目录是唯一的 Git 工作目录，Gradle 工程位于 `winlator/`。运行时资产按原始字节检出，便于校验和复用迁移归档。

准备 Python 3.10+ 和 JDK 21，将 `JAVA_HOME` 指向 JDK。设置 `ANDROID_HOME` 或在 `winlator/local.properties` 中指定 `sdk.dir`。使用 SDK Manager 安装以下组件。自定义安装 ID 还需要 PATH 中的 `zstd`。

```powershell
sdkmanager "platforms;android-35" "build-tools;35.0.0" "cmake;3.22.1" "ndk;24.0.8215888"
pwsh -File scripts/check-env.ps1 -CustomId
```

只生成原安装 ID 的包可省略 `-CustomId`。打包器会在实际构建前检查同一组工具。使用仓库中的 Gradle 8.14.3 wrapper，首次构建会下载缺少的依赖。通用 APK 使用[打包指南](15-packager-quickstart.md)。原生客户端单独编译需要对应的交叉编译 sysroot 和 NDK 29.0.13846066，可用 `-CrossRoot` 和 `-Ndk` 指定位置，日常打包无需编译这两个客户端。

## 旧版 PvZ 构建

```powershell
Set-Location winlator
.\gradlew.bat :app:assembleDebug
# 当前目录下的产物为 app\build\outputs\apk\debug\app-debug.apk
```

## 实测结果（2026-12-02）

环境补齐后一次编译通过：

```
BUILD SUCCESSFUL in 56s
winlator/app/build/outputs/apk/debug/app-debug.apk   150.2 MB
package=com.winlator  versionName=11.2  targetSdk=28  arm64-v8a
```

踩到的坑（已修复，见 `winlator/gradle.properties`）：

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `compressDebugAssets` → `Java heap space` | assets 里有 62 MB 的 `rootfs.tzst`，默认 JVM 堆不够 | `org.gradle.jvmargs=-Xmx6g` |
| `compileSdk = 35` 未测警告 | AGP 8.4.2 官方只测到 34 | `android.suppressUnsupportedCompileSdk=35`（仅警告，能编） |

另外编译期冒出 **904 条 vortek 的 `-Wincompatible-pointer-types` 警告**，属上游代码质量问题，
不影响产物，先不处理。

## 签名与调试

使用自己的签名密钥，按[打包指南](15-packager-quickstart.md)提供环境变量。请勿提交密钥和密码。要在已有稳定版的设备上调试，先用独立安装 ID 构建测试包，确认与已安装的应用不同。启动组件格式为 `<安装ID>/com.pvzhe.hybrid.BootActivity`。
