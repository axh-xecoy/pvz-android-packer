# 经典杂交版 3.20.1 优化版

`6040013` 使用 [pvz-classic-optimized](../app/pack.json)。旧版 `6040012` 沿用 `pvz-classic`。包名、packId 和签名相同。Android 仍要求使用主用户。更新保留 C 盘和注册表，完整替换 D 盘游戏目录，已有用户的 3D 设置会保留。

## 打包与回退

[打包器](../scripts/pack-game.py)对该预设执行以下检查。

- [版本校验](../scripts/pack_classic.py)只接受原始 EXE 的 SHA-256 为 `dbb1251b225bb5079c0b24b71625d8901cf26dadbddbb2d8180bfb8be9cd9da4`。输入目录内已有同名 DirectDraw DLL、游戏目录与启动目录不一致、二进制模块指纹不符均停止打包。
- 只对构建快照应用[向量计数和透明像素计算](../scripts/native/classic/classic.asm)，新增一节只读可执行的 PE 代码。游戏仍是 i386，经过 Box64。原文件与用户的 `app/game/` 保持不变。
- 单独放入由 Wine 10.10 构建的 `ddraw.dll`。启用整面只读锁的延迟读取、D3D7 状态和顶点复用、保序图集合批。实际发生读取时映射原表面，后续恢复普通读取。彩色顶点保留原绘制路径。没有实验模式文件、性能计数日志或贴图捕获。
- 优化版使用 `gladio-1.1-pvz2`。连续且空间充足的小包一次发布，环绕或空间不足时沿用原分段方式。接收端只对声明该模式的连接在数据不足时短睡一次。沿用原窗口、自动方向判断和 WineD3D。未绑核，未启用 Box64 持久缓存或 ARM64 旁路绘制。

若需回退，把 `preset` 改回 `pvz-classic`，提高 `versionCode`，使用同一签名构建并覆盖升级。无需清除游戏数据。其他游戏可省略预设。切换游戏版本时不要仅更新指纹，代码位置、数据结构及计算语义都要重新核验。

## 手机复测

PLC110，1080×600，使用单独包名的 Release。生存模式 → 无尽模式·浓雾，选卡第一页。每组从左上角读取 12 次数字，间隔约 1.42 秒，表中均值为读数算术平均值。该数字来自 Gladio 的交换计数，截屏与系统调度均可能影响结果。没有测量屏幕呈现时间或战斗帧率。

| 进入方式 | 12 次读数 | 均值 |
|---|---|---:|
| 独立包首次启动 | 33、32、31、32、32、33、33、33、31、29、32、30 | 31.75 |
| 返回关卡页再进 | 42、43、44、43、44、41、44、44、42、44、37、41 | 42.42 |
| 重启进程后首次进入 | 40、37、42、42、42、43、44、43、44、46、36、35 | 41.17 |

翻到第二页并返回，菜单方向正常，3D 和全屏已勾选，菜单文字呈蓝灰色。鼠标悬停在未满足条件的开始按钮上时，曾短暂出现游戏提示 `<Missing NOT_PLANTCARD_LOCK>`，本轮未确认来源。未选卡、未开战。独立包随后移除。未在手机上覆盖正式包，也没有做新旧正式包同场对照。

独立包与发布包的 17 个文件内容、启动与运行参数、ARM64 渲染库匹配。Gladio 客户端分别还原各自的包名路径后与源资产一致。新包与 `6040012` 的游戏载荷差异只有 EXE 和新增 DLL。已通过签名、ARM64 ELF 和 ZIP 的 16 KB 对齐检查。

## 重建模块

常规打包直接使用[已校验的模块](../scripts/native/classic/prebuilt/)。DirectDraw 基于 [Wine 10.10](https://github.com/wine-mirror/wine/tree/wine-10.10/dlls/ddraw)，保留上游 LGPL-2.1-or-later 许可，见[许可证](../LICENSE)。[构建脚本](../scripts/native/classic/build.py)复用 [DirectDraw 源码改动](../scripts/native/ddraw-lab/instrument.py)，在临时目录移除实验控制和计数。用匹配的 Wine 源码树和实际运行时的 i386-windows 目录重建，供导入表检查。工具包括 Python、NDK 29、NASM、GNU objcopy、MinGW 头文件与 i386 导入库。默认产出在本机 `.packager/classic/`，不会自动替换发布模块。

```powershell
python -B scripts/native/classic/build.py --sources D:\src\wine-10.10 --wine D:\wine\lib\wine\i386-windows
pwsh -File scripts/build-gladio-native.ps1 -PacketMode -ClassicArchive tmp/gladio-1.1-pvz2.tzst
python -B scripts/native/test-gladio-packets.py
python -B -m unittest discover -s scripts -p "test*.py"
python -B scripts/pack-game.py --validate-only
```

更新模块时同时核验 `scripts/pack_classic.py` 的预期哈希。更新 Gladio 时还要同步更新驱动版本后缀与 `scripts/pack_runtime.py` 的校验值。
