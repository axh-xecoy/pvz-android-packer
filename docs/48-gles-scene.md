# 在 Gladio 内直接提交 D3D7 场景

当前可选组件使用[提前交接与延迟回收](57-gles-handoff.md)。下文记录最初的同步版本及其测量条件。

2026-12-22，荣耀 ANY-AN00，Android 13，Adreno 619。经典杂交版 3.20.1 原始 32 位 EXE，3D 和全屏开启，1080×600。在生存模式的无尽浓雾选卡页，保留同一份 EXE，Gladio 直接提交的最终构建实测 22.25–23.75 FPS，自适应图集为 14.74–15.04 FPS。其他芯片、实际战斗和长时间切后台尚未验证。

后续的[主线程采样](49-gles-cpu.md)定位了剩余约 40 ms 的 CPU 开销。在同一渲染预设上，[额外启用 Box64 CMP](51-box64-signals.md) 后，普通 Debug 包选卡页实测 29.26 FPS。

## 使用

将 [app/pack.json](../app/pack.json) 的 `preset` 设置为 `pvz-classic-gles`，按[快速打包](15-packager-quickstart.md)构建。只在打包快照中加入 `ddraw.dll`。要求 32 位 x86 入口，启动目录与 EXE 所在目录相同，且不含同名 DLL。游戏仍须开启 3D。覆盖升级会保留用户的 3D 设置。

- 需要原始 EXE 和自适应图集时，选择 `pvz-classic-renderer`。
- 需要 Wine 内置 DirectDraw 时，选择 `pvz-classic`。
- 仓库中既有的 [`pvz-classic-optimized`](32-classic-release.md) 会修改打包副本里的指定 EXE。本轮没有用它当基线，也未更改发布配置。

## 工作方式

保留项目的 Box64、x86-64 Wine 及 WoW64。沿用原窗口、触摸映射和 Wine 首次绘制，将后续符合条件的有序绘制在当前 Gladio 的 GLES 上下文中合并提交。这样减少了经 WineD3D 逐次设置状态和提交的次数。无需在两个渲染器间逐帧读回和上传整张画面。

[Wine 侧](../scripts/native/classic/scene_profile.py)只接受单线程 D3D7、指定 32 位颜色格式和 1080×600 目标等条件。遇到不支持的操作时，未提交的部分按序交回 Wine。支持的前段可在无纹理绘制前先行提交。[Android 侧](../winlator/app/src/main/cpp/gladiorenderer/src/scene_channel.c)核对序号、长度、状态、顶点、纹理代数、视口和帧缓冲，保存并还原 GLES 状态。上下文失效或布局不再可用时要求重传。提交前可以取消，开始写目标之后不重画同一批半透明图元。提交后的 GL 错误可能损坏当前帧，后续关闭快路径。

每次启动在应用私有的 Wine `Z:\tmp` 创建独立映射。完整映射 71,966,028 字节，约 68.6 MiB，包含最多 64 MiB 的纹理更新区。需要额外的私有存储和 GPU 纹理空间。双方映射成功并删除文件名后才开始传输顶点及纹理。不能分配或连接时保留 Wine 路径。无诊断模式文件、截图导出或外部渲染进程。

## 实际呈现帧率

独立 Debug 包，原始 EXE 的 SHA-256 为 `dbb1251b225bb5079c0b24b71625d8901cf26dadbddbb2d8180bfb8be9cd9da4`。Gladio DLL 和图集 DLL 的 SHA-256 由[打包器](../scripts/pack_classic.py)校验。设备上核对了两个进程映射同一已解除文件名关联的对象。Wine 参照组移走测试包游戏目录内的 DLL，核对进程实际加载了 `i386-windows/ddraw.dll`。没有操作正式版或修改系统调度。

| 顺序 | 渲染组件 | 第一页 A | 第一页 B | 第二页 | 暂停菜单 | 返回后悬停提示 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| gles | 直接提交 | 22.25 | 23.57 | 23.66 | 31.67 | 27.33 |
| atlas | 自适应图集 | 14.74 | 15.04 | 14.93 | 20.09 | 17.76 |
| restart | 恢复直接提交 | 22.33 | 23.29 | 23.57 | 31.34 | 27.09 |
| final | 直接提交，最终测试包 | 22.25 | 23.38 | 23.75 | 28.92 | 26.60 |
| wine | Wine 内置参照 | 5.68 | 未测 | 5.63 | 6.63 | 6.10 |

前三组使用相同 APK，切换测试包内的 DLL 后重启。最终包调整了临时映射位置、直接从内存解析命令并复用纹理布局。Wine 参照沿用最终包的宿主，未连接绘制通道。第一包在提示框界面回桌面约 6 秒后从图标恢复，游戏和 Android 主进程 PID 保持，恢复后为 26.96 FPS。未测试系统回收进程。

用 SurfaceFlinger 的游戏 SurfaceView BLAST 层第二列呈现时间计算。每个窗口 101 个时间戳、100 个间隔，各窗口不重叠。第一页 A、B 属于同一次进入后的两个窗口，未覆盖首次载入。最终包第二页平均帧间隔约 42.1 ms，P95 为 50.41 ms。图集组分别约 67.0 ms 和 83.55 ms。只有一台实机，各轮没有锁频或控制温度，不能从小幅波动归因。此前的[主线程分段](39-adreno-intervals.md)和[ARM64 Wine 对照](47-arm-gladio.md)使用不同计量方法，不与本表直接相减。

## 画面核对

[区域统计](benchmarks/any-an00-gles-regions.csv)中 g1、b1、g2、z1、w1 按上表顺序对应五组。屏幕 2388×1080，第二页返回第一页后暂停。采用左上包含、右下排除的 RGB 区域。changed 为任一通道不同的像素数，over_one 为任一通道绝对差超过 1 的像素数，mean_abs 按全部颜色通道计算。

- 文字 (1035,365)–(1272,515)、按钮 (1015,611)–(1341,745)、勾选框 (1300,396)–(1410,535) 在五组中完全相同。
- 卡片 (272,235)–(796,957) 共 378,328 像素。三次直接提交结果完全相同。与 Wine 对比，150 个像素的通道差超过 1，最大 25，均位于裁剪区域相对坐标 (383,623)–(417,633)。其他位置各通道差不超过 1。图集参照与 Wine 在整个采样区内各通道差不超过 1。
- 历史绘制记录在该位置有线性缩小的纹理。尚无同帧证据区分过滤、坐标精度或源数据差异。未对单张卡做特殊处理。以上核对不代表全屏、动画或所有战斗场景一致。

## 复核

[呈现记录](benchmarks/any-an00-gles-present.csv)仅保留时间戳。用下列命令复算并运行打包器测试。

```powershell
python -B scripts/native/classic/summarize-scene.py
python -B -m unittest discover -s scripts -p 'test_*.py'
```

重建 DLL 需要与 [Classic 模块](32-classic-release.md)相同的 Wine 10.10、LLVM、MinGW 和 NDK 输入。在已设置 ANDROID_HOME 的环境执行 `python -B scripts/native/classic/build.py --scene --out tmp/scene-check`。核对输出与固定指纹，避免将诊断 DLL 当作发布组件。[离屏回归](../scripts/native/classic/test-scene.c)在两个 EGL 上下文中校验冷启动、纹理复用、混合、背景、状态恢复、错误序号、长度及取消。
