# 03 · 构建环境

## 本机现状（已核实）

| 项 | 状态 |
| --- | --- |
| Android SDK | `C:\DevKit\Android`（`ANDROID_HOME` 已设） |
| platforms | `android-31` / `android-34` / `android-36` —— **缺 `android-35`**（`compileSdk 35` 需要） |
| build-tools | 34.0.0 / 35.0.0 / 36.0.0 |
| NDK | `29.0.13846066` —— **上游要求 24.0.8215888** |
| CMake | **未安装**（`externalNativeBuild` 需要 `cmake 3.22.1`） |
| JDK | `C:\Program Files\BellSoft\` 下已装 **8 / 11 / 17 / 21 / 25**；系统默认是 **25**，需切到 **21** |
| Gradle | wrapper 要求 8.14.5（本机缺失），但 `~\.gradle` 已缓存 **8.14.3**，已把 wrapper 改指 8.14.3 |
| 其他 | `adb`、`apktool`、`git`、`node` 均可用 |

## 补齐（一次性）

```powershell
sdkmanager "platforms;android-35" "cmake;3.22.1" "ndk;24.0.8215888"
```

NDK 24 约 1 GB；若磁盘/网速吃紧，也可以先试改 `app/app/build.gradle` 的
`ndkVersion` 到 29，但老版 virglrenderer 在 NDK 29 的 clang 上很可能编不过，
**建议按上游版本装**。

JDK 21 已经装好了，不需要再装。`scripts\build.ps1` 检测到当前 JDK > 21 时
会自动把 `JAVA_HOME` 指到 `C:\Program Files\BellSoft\LibericaJDK-21`。

## Gradle 发行包

上游 wrapper 指向 8.14.5，`services.gradle.org` 在国内常常龟速。
本机已完整缓存 **8.14.3**（含 `.ok` 标记），因此已把
`app/gradle/wrapper/gradle-wrapper.properties` 改为 8.14.3 —— AGP 8.4.2 完全兼容，
省掉 130 MB 下载。若你希望严格对齐上游，改回 8.14.5 即可（会重新下载）。

## 构建

工程根在子模块里，注意路径：

```powershell
cd E:\Work\pvzHE\pvzhe-for-android\app

# 首次会下载 Gradle 发行包（走镜像时可能较慢）
.\gradlew.bat :app:assembleDebug

# 产物
# app\build\outputs\apk\debug\app-debug.apk
```

> 网速原因，若 Gradle 下载卡住，可设置
> `GRADLE_OPTS=-Dorg.gradle.internal.http.socketTimeout=120000`，
> 或使用腾讯云/Maven 阿里镜像（改 `settings.gradle` 的 `repositories`）。

## 实测结果（2026-12-02）

环境补齐后一次编译通过：

```
BUILD SUCCESSFUL in 56s
app/app/build/outputs/apk/debug/app-debug.apk   150.2 MB
package=com.winlator  versionName=11.2  targetSdk=28  arm64-v8a
```

踩到的坑（已修复，见 `app/gradle.properties`）：

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `compressDebugAssets` → `Java heap space` | assets 里有 62 MB 的 `rootfs.tzst`，默认 JVM 堆不够 | `org.gradle.jvmargs=-Xmx6g` |
| `compileSdk = 35` 未测警告 | AGP 8.4.2 官方只测到 34 | `android.suppressUnsupportedCompileSdk=35`（仅警告，能编） |

另外编译期冒出 **904 条 vortek 的 `-Wincompatible-pointer-types` 警告**，属上游代码质量问题，
不影响产物，先不处理。

## 安装与调试

```powershell
adb install -r app\build\outputs\apk\debug\app-debug.apk
adb shell am start -n com.pvzhe.hybrid/.boot.BootActivity
adb logcat -s WinlatorDump:* wine:* Box64:* AndroidRuntime:E
```

`WinlatorDump` 是上游的容器日志 tag 前缀，排查 Wine 层问题主要看它。

## 签名（发布）

可复用已有 keystore：`E:\Work\pvzHE\Build-New\android-pack\android.keystore`。
**不要把 keystore 和口令提交进仓库**（见 `.gitignore`）。
