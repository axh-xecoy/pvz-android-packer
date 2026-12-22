# 06 · 画面适配与文字输入（实测修正）

这一篇记录 2026-12-03 那一轮排查的**实测数据**和对应的代码改动。
结论都来自设备上的真实测量（`/sdcard/PvZHE/probe.txt` + 截图逐像素测量），不是推测。

设备：OnePlus PLC110 / MT6991 / Mali / 2800×1272 横屏 / Android 17。

---

## 1. 画面：黑边和裁切的真正成因

### 实测数据

`Probe` 把整棵 X 窗口树落盘后，看到的关键事实：

```
screen=1080x600                      ← 我们建的虚拟桌面
[3]                       1080x600   ← root 的第一个子窗口
  [explorer.exe "Wine Desktop"] 1080x600  DESKTOP  (v=false)
    [plantsvszombies.exe]  1086x625  ← 游戏顶层窗口（含 22px 标题栏）
      [client]             1080x600  ← 游戏客户区
```

而游戏自己会调 `ChangeDisplaySettings(1080x600)`：

| 我们给的桌面 | 结果 |
|---|---|
| 1024×768 | 游戏切全屏 1080×600，**explorer 桌面被改成 1080×600**，X 屏幕仍是 1024×768 → 右侧裁掉 56px、下方黑 168px |
| 1080×600 | 完全吻合 → 画面完整（左右各 255px 黑边，来自 1.8 vs 2.2 的宽高比差） |
| 1400×636 / 2659×1216 | 游戏**不切全屏**（窗口化 1086×625），D3D 画面全黑 |

也就是说：**虚拟桌面尺寸和 X 屏幕尺寸都不该决定画面**，
真正要铺到屏幕上的只有「游戏客户区」那一个矩形。

### 改动

`GLRenderer` 新增「场景矩形」（runtime，不写死）：

- `refreshSceneRect()`：在窗口树里找**面积最大的、已映射可见的叶子窗口**（跳过 desktop 窗口）
  → 这就是游戏客户区。
- `refreshViewTransformation()`：用 `ViewTransformation` 把该矩形等比铺满 SurfaceView，
  多出来的部分才留黑边；窗口坐标统一减去场景原点。
- `forceWindowsFullscreen` 强制关闭：那套 `FullscreenTransformation` 会和场景矩形叠加成二次缩放。

效果（2800×1272 屏幕、1080×600 客户区）：
`view=2290x1272 offset=255,0` —— 上下无黑边、无裁切、左右各 9%。

### 仍然存在的取舍

游戏客户区固定 1.8 宽高比，手机屏幕 2.2。等比铺满就一定留 9% 左右黑边；
要完全无边只能横向拉伸 22%（2D 美术会变形）。目前选的是**等比铺满**。

---

## 2. 文字输入：两个上游 bug

### 现象
游戏里点输入框弹不出键盘；用 `adb input text` 或自己的输入面板注入文字时，
游戏收到的全是同一个乱码字符（先是 `t`，修一半后是 `3`）。

### 根因一：`GetKeyboardMapping` 回复是错的（X11 协议层）
`KeyboardRequests.getKeyboardMapping` 每个 keycode 只回了 1 个 keysym（应为 2 个），
`length` 字段也写成了 `count`（应为 `count * keysyms_per_keycode`）。
于是客户端拿到的整张键盘映射整体错位 —— Wine 按 keycode 反查到的字符自然是错的。

### 根因二：`keysyms` 数组大小不对
`Keyboard.KEYS_COUNT=248` 但数组只分配了 248 个 int，索引却按 `keycode*2` 计算。
自定义键位（大 keycode）一写就越界，修完根因一后立刻变成
`ArrayIndexOutOfBoundsException: length=248; index=248` 崩溃。

修法：`new int[KEYS_COUNT * KEYSYMS_PER_KEYCODE]`，并在回复里对越界 keycode 回 0。

### 根因三：连续注入会被批处理
即使映射对了，连续发「MappingNotify + KeyPress」时 Wine 会把它们攒成一批处理，
所有按键都解析成最后一次设置的键位。必须**逐字间隔 60ms** 发送（`GameTextInput`）。

### 输入面板
不把输入法直接挂到游戏窗口上：一加/讯飞一旦判定为「安全输入」，
会给整个窗口打码 —— 整屏变黑、连 `screencap` 都是黑的（实测）。
所以做成：右上角半透明「输入」按钮 → 独立弹窗里用系统输入法（中文正常）→
逐字注入游戏。非 ASCII 用 `0x01000000|码点` 的 unicode keysym。

### 已知遗留
PvZ「新用户」对话框的**确定**按钮：注入文字后按钮会短暂可用又变灰
（游戏只在输入框处于焦点时才启用它，而鼠标移到按钮上就失焦）。
文字本身已经正确进入输入框，这个按钮的启用逻辑还需要再攻一次。

---

## 3. 触控

- 默认改成**绝对映射**（`move_cursor_to_touchpoint=true`）：手指落点即鼠标落点。
  原来是「相对移动 + 点光标所在处」，手机上等于点不到东西。
- `TouchpadView.updateXform()` 改为复用渲染层的 `ViewTransformation` + 场景原点，
  否则有黑边时触点和画面是错位的。
  顺带修了原来 `k*p - offset`（应为 `(p-offset)*k`）的旧算法。
- 单击时左键保持按下 60ms：零间隔的按下/抬起会被游戏整帧吞掉（PvZ 对话框按钮实测）。
- 普通触控下，两指靠近并上下滑动会发送滚轮事件。两指分得较远时，一指保持不动、另一指移动可能触发左键拖拽。打开鼠标面板后，触摸画面只负责定位，按键由面板控制。

### 多指手势中断后的点击检查

在 Android 模拟器里可以复现 [#1](https://github.com/axh-xecoy/pvz-android-packer/issues/1) 描述的一种情况。先用两指触发左键拖拽，再让第三指落下，向 `TouchpadView` 发送 `ACTION_CANCEL`。此时系统可能不再逐指发送抬起事件。旧代码清空了触点，左键却仍处于按下状态，后续单击无法再次按下左键。

回归时检查取消后左键已松开，下一次单指轻点能产生新的按下和松开事件。再跳过取消事件，直接发送新一轮 `ACTION_DOWN`，确认能从残留触点恢复。两种情况都无需切换鼠标面板，清理时也不应松开由外接鼠标单独按下的键。

---

## 4. 调试基础设施

`Probe.java`：启动后在 8/15/25/40/70 秒把 X 窗口树 + 渲染几何 + wine 注册表片段
追加写入 `/sdcard/PvZHE/probe.txt`，同时打 logcat。

有了它，这一轮所有判断都是一次编译拿到的数据，不用反复试。
