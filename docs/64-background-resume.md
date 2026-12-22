# 打包游戏切后台后恢复

2026-12-22。目标是从桌面返回原来的 3D 选卡页，无需玩家授予通知权限，也不增加打包配置。

## 复现经过

天玑 PLC110 的原版在桌面停留 125 秒时，前台服务仍在，Android 宿主、Wine 辅助程序和游戏共 9 个进程均存活。返回前台后，日志按以下顺序出现。

| 相对时间 | 事件 |
| --- | --- |
| 0 ms | 宿主向 8 个进程发送 SIGCONT |
| 1 ms | 首条 X connection to :0 broken |
| 53 ms | 客体启动器退出，状态为 1 |
| 56 ms | 游戏界面调用 finishAndRemoveTask |
| 97 ms | 前台服务收到 onTaskRemoved |
| 605 ms | 宿主主动向自己发送 SIGKILL |

只看系统的退出记录容易把最后的 SIGKILL 当成原因。此处游戏连接先断开，宿主随后执行了退出逻辑。单独移除前台服务后，天玑依然在恢复时断开 X 连接。荣耀 ANY-AN00 的前两版均能正常切回，但让无服务版的测试宿主短暂停止再恢复，也会丢掉游戏进程。

## 修改范围

- 仅 [打包构建](../winlator/app/src/packaged/AndroidManifest.xml) 移除 Winlator 前台服务、通知、前台服务相关权限和唤醒锁。打包游戏不再启动或更新服务，保留 Wine 暂停和恢复及前台重绘。普通 Winlator 构建不使用这份清单。没有变更 targetSdk、安装包 ID、游戏、存档格式或 3D 后端。
- [连接循环](../winlator/app/src/main/cpp/winlator/src/xconnector_epoll.c) 以前遇到任何负返回值就退出，随后关闭全部客户端。现在遇到 [epoll_wait 的 EINTR](https://man7.org/linux/man-pages/man2/epoll_wait.2.html) 继续等待。其他错误仍会记录并退出，主动关闭仍走原有的 shutdownFd。
- poll、accept、读写和文件描述符传输遇到 EINTR 时重试。发送部分成功时仅补发剩余数据，避免重复传递描述符。EOF 和真实错误仍按断开处理。
- [Android 官方说明](https://developer.android.com/develop/ui/views/notifications/notification-permission)区分前台服务所需的通知对象和用户的通知授权。此前仅删权限声明仍可能弹窗。现在打包版不创建该服务及其通知渠道。

## 原生回归测试

[独立测试](../scripts/native/test-xconnector-resume.c)编译实际 XOutputStream 实现，通过本地 socketpair 注入中断和短写。两台设备均验证完整字节序列、恰好一次有效的描述符传递、EOF 和 EBADF。使用 NDK LLVM 编译，在测试机临时目录运行后清理。

```powershell
& "$llvm/clang.exe" --target=aarch64-linux-android26 -O2 '-Wl,-z,max-page-size=16384' -Iwinlator/app/src/main/cpp/winlator/include scripts/native/test-xconnector-resume.c -o "$out/socket-test"
```

## 双机对照

在独立 Debug 包中使用相同的 3.20.1 游戏、初始存档和 3D 浓雾无尽选卡页。先点 Home，等待后从启动图标返回，核对进程 PID 和启动时间，再点击翻页。前台服务版在两台机上都未获通知授权，但服务实际已升为前台。其余版本没有通知弹窗。

| 构建 | 天玑 PLC110 | 荣耀 ANY-AN00 |
| --- | --- | --- |
| fgs，保留前台服务 | 125 秒后切回时游戏退出 | 125 秒后能翻页 |
| paused，去掉服务 | 125 秒后切回时游戏退出 | 125 秒后能翻页，单独短暂停住宿主后游戏退出 |
| retry，再加原生连接修复 | 300 秒后能翻页，短暂停住宿主后也能翻页 | 300 秒后能翻页，短暂停住宿主后也能翻页，听到杂音 |

短暂停住的对照只在 8 个客体进程全部暂停后进行，向测试包自己的宿主发送 SIGSTOP，350 毫秒后发送 SIGCONT。它检验系统调用受中断后的恢复能力。自然切回时没有直接捕获到 errno，不能据此推断所有机型的后台退出都由 EINTR 引起。

[原始汇总](benchmarks/background-resume.csv) 的 elapsed_s 从 Home 命令返回开始计时。pre 是按 Home 前，post 是重新启动入口约 3 秒后，stop 前缀表示短暂停住宿主。ticks 表示从对应 pre 样本起累计的 CPU 时钟滴答。进程消失时对应计数留空。

retry 在后台 30 到 300 秒之间，两机的宿主和 8 个客体进程合计 CPU 滴答均未增加。300 秒时总 PSS 分别约 1638 和 1653 MiB，另有约 125 和 440 MiB 的 SwapPss。去掉服务后宿主 oom_score_adj 从 200 变为 430 和 700，系统内存紧张时可能更容易回收宿主。没有模拟内存压力、长时间锁屏或强制停止，不能承诺无限期保留现场。

## 恢复时的声音

单独恢复荣耀仍有叠音或杂音，单独恢复天玑听感正常。原来后台只暂停客体进程，Android 端没有同步管理音轨。荣耀的音频管理器在返回桌面后仍将两条音轨标为 started，即使混音器已停止读取。两条音轨本身不能证明有两个游戏实例，冷启动也有持续有声和间歇有声的两路输出。

打包版的 [ALSA 服务](../winlator/app/src/main/java/com/winlator/xenvironment/components/ALSAServerComponent.java) 随游戏暂停。[播放端](../winlator/app/src/main/java/com/winlator/alsaserver/ALSAClient.java) 先暂停再按 [AudioTrack 的缓冲语义](https://developer.android.com/reference/android/media/AudioTrack#flush()) 清掉尚未播放的数据。原本在播放的音轨等下一次写入再恢复。客体明确停止或暂停的音轨不会被强制开启。阻塞写入期间不占用生命周期锁，丢弃的旧数据仍计入客体指针，避免重复提交。

单独清缓冲仍能复现。荣耀 audio 版暂停 300 秒后，持续有声的音轨从每秒约 100 批、48000 帧降到 64 批、30720 帧，缓冲欠载计数每秒增加约 90。另一路即便输出静音也有欠载。天玑 clean 版暂停 125 秒返回后两路均约 48000 帧/秒。audio 版的临时统计只记录批次数、帧数、有声批次和欠载数，没有保存音频。clean 版移除了统计并收紧了中断短写的处理。

### Wine ALSA 定时器

[Wine 10.10 的 alsa_timer_loop](https://github.com/wine-mirror/wine/blob/wine-10.10/dlls/winealsa.drv/alsa.c#L1634-L1664) 把两个 64 位计数器之差赋给 int。每秒一千万个计数，落后超过 214.7483648 秒时可能翻转符号。落后 300 秒会把负误差截成正数，10 毫秒周期被拉长为 15 毫秒。更长的暂停还可能再次回绕，因此无法用单一秒数预测每次的听感。此处是计时线程停止而计数器继续走，不能直接类推到所有系统休眠。

在 x86_64 Linux 上另用原版 WineHQ 12.0-rc3 复测。PE32 和 PE64 客户端分别加载 i386 和 x86_64 的 winealsa.so。两组的音频事件频率均从每秒 100 次，在暂停 125 秒后升至约 194 次，在暂停 215 秒或 300 秒后降至约 65.8 次。[六组数据](benchmarks/winealsa-resume.csv)使用 ALSA null 设备，验证了回调异常与位数无关。没有输出实际声音。

本地临时修正保留 64 位差值，落后超过 1 秒就以当前时刻重排下一次唤醒。阈值是本项目的选择。仅加宽变量还会让线程长时间追赶旧时钟。用原库和修正版的计时指令在原生 x86_64 上独立验证了边界，详见[上游问题草稿](winealsa-issue-draft.md)。尚未在原生 Linux 上用完整 Wine 和 PE64 程序听测。

[WineAudioClock](../winlator/app/src/main/java/com/pvzhe/hybrid/WineAudioClock.java) 仅在打包版启动、Wine 尚未运行时处理当前私有运行库。原文件长度、SHA-256 和输出 SHA-256 都受校验。已经处理过的库以及其他版本跳过，同目录原子替换。根文件系统归档、EXE、注册表和游戏存档均不改动。升级 Wine 时应先核对上游是否已修正再移除临时修正，不能直接沿用偏移。

可用 `python -B -m unittest scripts/test_wine_audio_clock.py` 重新从 rootfs 取出原库并用 NASM 汇编[源码](../scripts/native/winealsa-clock.asm)，核对 Java 输出、重复执行以及不同版本跳过。需要 JDK、zstd 和 NASM。

### 定时修正版复测

clock 对照在上面各自的测试包中停止测试进程，仅替换私有 Wine 驱动后重启，分别在桌面放置 5 分钟再返回。两台手机上的 9 个进程均与暂停前相同，回到原选卡页并可翻页。天玑通过 Android 混音器的播放计数观察到持续音轨约 4.8 万帧/秒。荣耀单机听测恢复正常。

荣耀持续有声的音乐轨，跳过跨暂停的统计区间和恢复后首个过渡区间，取随后的 20 个完整统计区间。

| 方案 | 采样秒数 | 每秒写入批数 | 每秒提交音频帧 | 首尾欠载计数 |
| --- | ---: | ---: | ---: | ---: |
| audio，暂停并清缓冲 | 20.137 | 63.91 | 30678 | 175 → 1882 |
| clock，再修正 Wine 定时 | 20.151 | 100.00 | 47974 | 18 → 18 |

这里只统计音乐轨。翻页后另一路在无声时仍会发生欠载，点击翻页有音效时可恢复正常提交速度。未对战斗音效做压力测试。最终集成了自动部署的 APK 已通过构建和 16 KB 对齐校验。设备对照直接替换了同哈希的测试库，未在正式版上执行升级。
