# Android 运行时与验证

[返回首页](../README.md) · [文档索引](README.md) · [构建环境](03-build-env.md) · [签名与发布](release.md)

日常使用自定义安装 ID，只需在 `pack.json` 填写 `id` 并按常规流程打包。以下内容供修改运行时、复用已迁移归档或验证兼容性时参考。

## 自定义安装 ID

| 名称 | 职责 |
| --- | --- |
| `id` | 对应 Android 的 `applicationId`，决定安装身份。传统布局使用 `app.id` |
| `packId` | 应用私有目录内的游戏载荷标识。默认布局为 `default`，升级时保持不变 |
| `com.winlator` 命名空间 | Java 类、Manifest 组件与 JNI 符号相互引用。改安装 ID 时保留这些内部名称 |

自定义安装 ID 最长 23 个 ASCII 字符，至少两段，用点分隔。每段由字母开头，后续可用字母、数字和下划线。当前自定义 ID 只支持 Android 主用户。`com.winlator` 使用原运行时归档，其他 ID 由打包器自动生成并校验迁移副本。

`--validate-only` 会检查自定义 ID 和锁定的源归档哈希。在实际构建时，[归档迁移脚本](../scripts/stage-runtime-relocation.py) 在临时目录里改写旧 rootfs 路径前缀，保持字节长度和二进制偏移。应用首次启动时在私有目录中创建指向自身 `files/rootfs` 的相对软链接。原始归档保持不变。

验证会比对非迁移资产，以及迁移归档的成员顺序、类型、权限、链接与内容。只允许指定的同宽前缀替换，失败即停止。`PT_INTERP`、`RUNPATH` 和 `ld.so.cache` 的字符串位置保持不变，加载器和 Wine/XCB 的实际行为还需要真机验证。

### 复用迁移目录

手工生成和复用候选目录需要 `zstd`。下例假设项目的 `id` 为 `com.example.pvz`，`D:\out` 已存在，输出文件尚未使用。自动迁移无需这些参数。

```powershell
python scripts/stage-runtime-relocation.py winlator/app/src/main/assets artifacts/packager-relocation/pvz-candidate --application-id com.example.pvz
python scripts/pack-game.py 'D:\my-pack' --runtime-candidate artifacts/packager-relocation/pvz-candidate --validate-only
python scripts/pack-game.py 'D:\my-pack' --runtime-candidate artifacts/packager-relocation/pvz-candidate --output 'D:\out\my-game-debug.apk'
python scripts/pack-game.py 'D:\my-pack' --runtime-candidate artifacts/packager-relocation/pvz-candidate --variant release --output 'D:\out\my-game-release.apk'
```

指定 `--runtime-candidate` 时，预检也会核对候选内容和安装 ID。可用 [audit-runtime-paths.py](../scripts/audit-runtime-paths.py) 检查目录或 APK 中的 ELF、配置和归档链接。早期扫描允许已知的第三方 `com.termux` 和 `com.intel.vtune` 字符串，不能据此判断这些路径在运行中是否被使用。

## 16 KB 内存页检查

`pack-game.py` 对签名后的 Debug 和 Release APK 都会检查 `lib/arm64-v8a/` 中每个 ELF 文件的加载段对齐、文件偏移与虚拟地址的对应关系、RELRO 尾页是否误覆盖可写数据，并运行 `zipalign -c -P 16 4`。不合格时会停止打包，不生成发布记录。参见 [Android 内存页指南](https://developer.android.com/guide/practices/page-sizes)。

游戏包固定使用 ALSA。MIDI 合成使用 [FluidSynth 2.6.4 及其配套库](../winlator/app/src/main/cpp/midihandler/fluidsynth/README.md)。单独运行原始 Gradle 工程且不传 `gamePackDir` 时仍会包含 `src/legacy/` 中的 PulseAudio 13 和模块，保留原有的音频驱动选项。该旧版构建仍包含 5 个未对齐库。

以上检查只覆盖 Android 宿主库及 APK 文件布局。Wine、Box64 和游戏本体仍需在 `adb shell getconf PAGE_SIZE` 返回 `16384` 的 ARM64 设备上验证启动、音频及 3D 画面。此前记录中的 24 个对齐告警来自旧版游戏包。

成品报告 `*.apk.build-info.json` 中的 `arm64ElfBelow16KB` 应为空数组。历史记录中提到的旧包告警和原始 Gradle 构建的结果，要与当前打包器输出分开看。

## 宿主和原生客户端

- [Gladio](../gladio/) 与 [Vortek](../vortek/) 的客户端支持传入 socket 路径。独立交叉编译入口为 [build-gladio-native.ps1](../scripts/build-gladio-native.ps1) 和 [build-vortek-native.ps1](../scripts/build-vortek-native.ps1)。前者可用 `-Portable -Output <新路径>`，后者用 `-Output <新路径>`。这类 ARM64 客户端使用显式 socket 环境变量和 `$ORIGIN` 依赖搜索路径，不能代替完整的 rootfs。
- 经典渲染使用配套的 Gladio 客户端，支持环形缓冲区等待和异步上传。驱动版本变化后会重新解压驱动。具体启用条件见[渲染配置](compatibility.md#自动选择运行配置)。
- Android 宿主将 Vulkan 查询、纹理解码和调试转储缓存放在 `Context.getCacheDir()` 下。[prepare-runtime-configs.py](../scripts/prepare-runtime-configs.py) 可抽查和生成 Fontconfig、Pulse、ALSA、X11 Compose、ICD 等 7 个文本配置模板。离线模板检查不代表已支持 Android 多用户。

## 验证

在仓库根目录执行以下命令，检查配置校验、资源生成、构建参数、成品核对和按键布局。

```powershell
python -B -m unittest discover -s scripts -p 'test_*.py'
python -B -m unittest discover -s scripts/pack-smoke -p 'test_*.py'
```

[make-demo.py](../scripts/pack-smoke/make-demo.py) 可生成不含第三方游戏文件的 PE32 示例，覆盖中文和空格路径、C 盘载荷、独立的 C 盘工作目录。示例运行成功会写出 `PACK_SMOKE_OK`。游戏本体仍需单独测试。

### 旧式 C/D 盘升级探针

[verify-device.py](../scripts/pack-smoke/verify-device.py) 专用于两份旧式增量部署测试包，固定安装 ID 为 `com.xecoy.pvzhe`，要求版本编号分别为 1 和 2，且 `packId` 和签名一致。只能在尚未安装该 ID 的 ARM64 测试机上运行。不要用于已装同 ID 正式版的手机。

```powershell
python scripts/pack-smoke/verify-device.py --serial <ADB序列号> --aapt2 <AAPT2路径> --apksigner <apksigner路径> --v1 artifacts/packager-relocation/xecoy-upgrade-v1-experimental.apk --v2 artifacts/packager-relocation/xecoy-upgrade-v2-experimental.apk --evidence artifacts/packager-relocation/device-smoke
```

证据目录必须尚未创建。脚本会安装、重启、升级，并检查每阶段产生的新标记及已修改的配置和存档，结束后保留测试包与设备日志。默认 `game/` 布局的更新方式见[整目录替换规则](initialization.md)。

### 早期验证记录

以下结果来自 PLC110 的 4 KB 内核环境，使用的是当时的测试包。原有 `com.winlator` 安装保持不变。

| 测试 | 已验证的范围 |
| --- | --- |
| 安装隔离 | 独立 UID、私有 rootfs 别名、容器、Wine 服务和 X11 窗口。私有目录可按设备号和 inode 核验。设备不允许应用创建硬链接，部署使用 `renameat2(RENAME_NOREPLACE)` |
| PE32 启动 | 辅助程序通过 `CreateProcessW` 启动中文路径的 D 盘 EXE，支持 C 盘工作目录，初装、重启和旧式增量升级通过 |
| WGL | `com.xecoy.packprobe` 和 `com.xecoy.pvzhe` 均通过像素回读与 `SwapBuffers`，可见橙色三角形，渲染器为 Gladio |
| DDraw7 与 WinMM | DDraw7 的 120 次绘制和复制返回成功，截图没呈现三角形，日志还出现 `libEGL.so.1` 查找警告。音频探针收到了 `WHDR_DONE` 和 AudioTrack 路由记录，未人工听测 |
| 真实游戏 | 杂交版 3.20.1 能到达玩家守则、创建测试角色并进入冒险 1-1。重启后角色保留，未验证整关通关或战斗中途续玩 |
| 签名隔离 | 使用一次性密钥的 `com.xecoy.pvzrelease` 可独立安装并到达新用户页。测试密钥不用于正式发行 |
