# Adreno 619 闪屏与后台恢复

2026-12-21，HONOR ANY-AN00，Android 13，Adreno 619，GLES 3.2 V@0530.0。使用独立包名的 Debug 包，预设为 `pvz-classic-optimized`。仅进入菜单及生存模式 → 无尽模式·浓雾选卡。游戏内 3D 和全屏均勾选，注册表 `Is3D=1`，`FailureReason` 为空。未开战、未绑核、未调整系统设置。测试包已卸载。

## 画面与速度

原路径出现卡牌底图、文字、按钮和大块场景间歇消失，主菜单未观察到同样现象。在 2388×1080 的 Android 截图上，固定读取从 y=495 起的 8 行，在 x=245 到 2145 之前每隔 5 像素取 RGB 均值，截断到整数。每组取 24 张，不要求连续显示帧。若相邻两次有超过 12% 的采样点亮度绝对差超过 35，计一次大幅跳变。只在动画结束且页面静止后计数。这个指标可识别大范围闪烁，不能覆盖所有局部异常。

| 对照 | 大幅跳变 / 23 对 | 观察 |
| --- | ---: | --- |
| 原上传 | 16 | 角标 13、13、12、14、13、13、13、13 |
| 增加跨上下文同步并复用显示纹理 | 15 | 仍缺图，已撤回 |
| 仅改 Wine 映射缓冲刷新 | 17 | 仍缺图 |
| 仅把 BGRA 流改成 glBufferSubData | 0、0 | 角标 3、3、3、3、3、3、2、3 |
| 后一轮同页切回原上传 | 15 | 缺图重现 |
| 整次绘制颜色恒定时直接传颜色，其他颜色流用 glBufferSubData | 0、0 | 角标 14、14、13、14、13、12、13、13 |
| 同一方案暂停菜单、后台返回后第二页 | 各 0 | 菜单文字蓝灰色，能返回游戏和翻页 |

返回第一页后角标为 14、13、13、13、13、13、13、14。角标计 Gladio 每秒交换次数，采样时间和页面动画会影响数值。修正前后均约 13 次/秒，无法据此认定有提帧。此次定位到颜色流的无同步映射路径，驱动内部如何复用存储仍未证实。后续性能分析应在修正后的画面上同步测量游戏主线程、Gladio 请求线程和 GPU 耗时。

## 实现范围

[Gladio](../winlator/app/src/main/cpp/gladiorenderer/src/gl_context.c) 在宿主 GLES 上下文切换时检查 `GL_RENDERER`。仅 Adreno 且命中经典预设原有 BGRA 流校验时启用。两个颜色字段分别在所有顶点上恒定时，使用归一化后的常量属性，保留原 draw 的 first、位置、UV 和绘制顺序，绘制后还原属性值及启用状态。任一顶点的颜色或透明度变化，使用[受驱动同步的上传](../winlator/app/src/main/cpp/gladiorenderer/include/bgra_stream.h)。没有全局 glFinish。索引、实例化、混合布局和其他 GPU 保留原上传策略。

真机用实验开关在同一进程中对照。发布构建移除了开关，按渲染器选择路径，并将实际绘制留在原请求处理器中，便于区分属性准备与绘制计时。可在项目根目录运行以下检查。

```powershell
python -B scripts/native/test-bgra-colors.py
gcc -std=c11 -O2 -Wall -Wextra -Werror scripts/native/test-bgra-stream.c -o tmp/test-bgra-stream.exe
./tmp/test-bgra-stream.exe
python -B scripts/native/test-gladio-packets.py
python -B -m unittest discover -s scripts -p "test*.py"
```

## 切后台

以下记录对应早期使用前台服务的版本。当前打包版已改为[无通知暂停与恢复](64-background-resume.md)。

原包的前台服务默认关闭，打包版没有相应设置入口。原路径退回桌面约 20 秒后仍能返回，未复现反馈中的进程消失。修正版为打包会话默认启用[前台服务](../winlator/app/src/main/java/com/winlator/services/ForegroundService.java)，尊重已保存的显式选项。保留后台暂停和前台恢复逻辑，恢复时请求重绘。通知走桌面启动入口，避免清除游戏上方或下方的任务栈。未默认启用唤醒锁。Android 14 及以上使用 [specialUse 服务类型](https://developer.android.com/develop/background-work/services/fgs/service-types#special-use)。

两轮分别退回桌面约 70 秒和 72 秒，按桌面启动参数重新打开。前台服务记录为 `isForeground=true`，Android 和游戏 PID 均未变，游戏进程从暂停恢复运行，仍显示原暂停菜单。后一轮测试拒绝了通知权限，返回后实测能继续翻页。没有测试点通知、强制停止、锁屏、后台高内存压力、其他系统版本或其他 Adreno 驱动。用户划掉任务仍会退出。服务无法在进程被系统终止后还原未保存的局面。

## 发布核验

`3.20.1 / 6040014` 与 `6040013` 的包名、证书和 17 个载荷文件一致，已验证 ARM64 ELF 及 ZIP 的 16 KB 对齐。正式 APK 未安装到手机，本次真机数据来自独立测试包。

## 后台退出排查

在荣耀 ANY-AN00（Android 13）上，正式包的历史记录中出现过一次 `FORCE STOP`，描述包含 `iAwareF[SystemManager]`，当时进程重要性为 125。不能据此区分用户清理和自动策略。另一次是 `SIGKILL`，没有给出发起方。没有证据表明所有手机都在固定的秒数后退出。

同机独立测试包拒绝通知后，回桌面约 62 秒和 124 秒都能继续。长时间停留时，系统把宿主线程冻结在 `__refrigerator`，前台服务仍然存在。8 个 Wine 和游戏进程处于停止状态，CPU 时间没有继续累积。标题界面游戏进程的常驻内存仍约 1.3 GiB。暂停可减少计算，无法释放全部游戏状态。系统强制停止会丢失未保存的局面，重启服务也无法重建内存。

6040019 的恢复路径会记录发出暂停信号时的 PID 和进程创建时间。快速切回时即使进程状态尚未变为 T，也会向匹配进程发送 SIGCONT，取消仍在等待的停止信号。独立包连续四次快速切回，8 个进程每次均恢复，宿主和游戏 PID 均未改变。再次在游戏载入时回桌面 124 秒，宿主被系统冻结。切回后 8 个进程均恢复，原游戏进程的 CPU 时间从 20 秒继续增加到 33 秒，加载画面也继续推进。

Android 11 及以上的打包版在界面完全进入后台时，通过 [setProcessStateSummary](https://developer.android.com/reference/android/app/ActivityManager#setProcessStateSummary(byte%5B%5D)) 标记时间及前台服务状态。正常恢复或主动结束会清除标记。下次启动只检查最近一次主进程退出，24 小时内匹配到后台中断只写本机诊断日志。荣耀的覆盖安装也曾记录为 FORCE STOP，描述包含 installPackageLI，应先核对更新时间。标记不含路径、游戏画面或存档。

在有调试权限的设备上，可将下面的包名换成实际值。先记录宿主和游戏 PID，在桌面等待后再次记录，返回游戏后对比。退出信息优先看时间、原因、子原因及描述。若 PID 未变，重点检查 Wine 进程是否仍为 T 和画面能否重绘。若宿主仍在而游戏 PID 消失，还应排查游戏进程本身。系统摘要可被限流，日志也可能被厂商过滤。

```powershell
adb shell dumpsys activity services com.xecoy.pvzhe
adb shell dumpsys activity exit-info com.xecoy.pvzhe
adb shell ps -A -o USER,PID,STAT,TIME,RSS,NAME | Select-String 'com.xecoy.pvzhe|PlantsVsZombies|wineserver'
adb logcat -d -s GameSession:I
```
