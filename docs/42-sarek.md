# Sarek 32 位双机实测

2026-12-22。保留当前 WineD3D 和 Gladio 配置。Sarek 能在两台手机上画出 3D 浓雾选卡，但还没有足以支持切换默认后端的性能或兼容性证据。

## 测试条件

独立 Debug 包，经典杂交版 3.20.1 原始 i386 EXE，1080×600。只测启动、菜单和生存模式的无尽浓雾选卡第一页，未开战。两台手机的独立包都已卸载。未修改系统、正式包、正式存档或项目游戏目录。

使用 [DXVK-Sarek v1.15.0](https://github.com/pythonlover02/dxvk-sarek/releases/tag/v1.15.0) 的配套 x32 文件。核对发布包 SHA-256，并复核 APK 内的三个文件。将两个 DLL 同放在测试副本的 `D:\PvZ`，替换实验用的 DirectDraw 代理。设置 `WINEDLLOVERRIDES=ddraw,d3d9=n,b`、`DXVK_HUD=fps`，通过进程映射及 D3D9 日志确认实际加载。未另测项目内置 D7VK。

| 文件 | SHA-256 |
|---|---|
| dxvk-sarek-1.15.0.tar.gz | `fba453585fdd1bc14ad0670278857b87b1ab2a694f29ef17e08a9f9a4cc159cc` |
| PlantsVsZombies.exe | `dbb1251b225bb5079c0b24b71625d8901cf26dadbddbb2d8180bfb8be9cd9da4` |
| ddraw.dll | `6144c400b1fcdf42094bb8e6e2963e7b5004b7ce50b1a75da22fbdd36e8cd2af` |
| d3d9.dll | `2499d7018dcc2667b8bf2c2464b0209551c6a65a59573182911ac68b2af02dd6` |

## 实机观察

| 设备和路径 | 3D 浓雾选卡 | 画面 |
|---|---|---|
| 天玑 9400+，Mali-G925，Vortek 原配置 | 首次启动崩溃 | 未取得有效帧率 |
| 同机，屏蔽两项能力声明 | 手动开启 3D 后进入选卡，重启后再次需要手动开启 | 初次上下镜像，在 Vortek 窗口关闭 Y 翻转后方向正常 |
| 骁龙，Adreno 619，Vortek | 约 8 FPS | 上下镜像，未见整屏红蓝互换 |
| 同机，Turnip 26.2.0 | 约 12–13 FPS | 上下镜像、红蓝互换，调整 DRI3 导出纹理后仍可复现 |

帧率取自游戏画面内的 DXVK HUD 瞬时读数。外层 GL 计数器在 Vulkan 出图时仍可显示 0。天玑重启后的 2D 帧率排除，手动开启后没有取得方向正确的稳定计时窗口。骁龙此前[分段提交实验](41-box64-width.md)的两个默认窗口为 20.84 和 20.22 FPS，使用整窗交换数计时。两轮数据仅供选型参考，不据此计算加速比。

## 复查路径

- 天玑崩溃栈包含 `vt_handle_vkCmdBindVertexBuffers` 和 `libGLES_mali.so`，故障地址为 `0x20`。[特性查询](../winlator/app/src/main/cpp/vortekrenderer/src/vulkan_helper.c#L461)强制返回 `robustBufferAccess2` 和 `nullDescriptor` 为真，[设备创建](../winlator/app/src/main/cpp/vortekrenderer/src/request_handler.c#L173)却移除了对应结构。仅在测试副本将两项同时改为 `VK_FALSE`，日志确认 0/0，之后能启用 3D。两个变量同时改变，尚不能断言其中哪一项导致崩溃。依赖这些能力的其他后端可能直接拒绝设备。
- 在 [Vortek 窗口缓冲区](../winlator/app/src/main/java/com/winlator/xenvironment/components/VortekRendererComponent.java#L117)取得 GPUImage 后调用 `texture.setFlipY(false)`，天玑再次手动开启 3D 后观察到方向正常。未修改 GLX 共用逻辑。
- 骁龙 Turnip 已从进程映射确认加载 `libvulkan_freedreno.so`。在 [DRI3 的 bufferFromPixmap](../winlator/app/src/main/java/com/winlator/xserver/extensions/DRI3Extension.java#L116) 设置 `flipY=false` 和 `swapRB=false` 没有消除异常。[Present](../winlator/app/src/main/java/com/winlator/xserver/extensions/PresentExtension.java#L181) 还可能把像素复制到单独的窗口目标，[copyFromSource](../winlator/app/src/main/java/com/winlator/renderer/Texture.java) 不传递这两个标记。下次先记录实际走过的导入、复制和显示分支及目标纹理格式，再决定是否调整窗口。当前没有这条分支的运行时证据。

这些改动只用于独立包。继续研究性能时优先计量原始 EXE 在 Wine 高频接口中的主线程时间、阻塞时间与每帧调用次数，避免把显卡驱动切换和 CPU 转译收益混在一起。
