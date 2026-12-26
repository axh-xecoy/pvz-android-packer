# 自定义按钮的键盘和鼠标映射表

在 [controls.json](../app/controls.json) 的 `customs` 中，每个按钮用一个 `bind` 字符串指定输入。下表列出全部可用值，区分大小写。每个灰色框内是一个独立值。配置示例和定位规则见[自定义按钮](15-packager-quickstart.md#自定义按钮)。

```json
{
  "customs": [
    { "side": "left-top", "label": "暂停", "bind": "SPACE" },
    { "side": "right-bottom", "label": "右键", "bind": "MOUSE_RIGHT" },
    { "x": 0.5, "y": 0.95, "label": "小键盘 1", "bind": "KP_1" }
  ]
}
```

## 键盘

| 按键 | 可填写的值 |
| --- | --- |
| 字母 | `A` `B` `C` `D` `E` `F` `G` `H` `I` `J` `K` `L` `M` |
| 字母 | `N` `O` `P` `Q` `R` `S` `T` `U` `V` `W` `X` `Y` `Z` |
| 主键盘数字 | `0` `1` `2` `3` `4` `5` `6` `7` `8` `9` |
| 功能键 | `F1` `F2` `F3` `F4` `F5` `F6` `F7` `F8` `F9` `F10` `F11` `F12` |
| 扩展功能键 | `F13` `F14` `F15` `F16` `F17` `F18` `F19` `F20` `F21` `F22` `F23` `F24` |
| 退出、空格、主回车、制表、退格 | `ESC` `SPACE` `ENTER` `TAB` `BKSP` |
| 插入、删除、行首、行尾 | `INSERT` `DEL` `HOME` `END` |
| Page Up、Page Down | `PRIOR` `NEXT` |
| 左、右、上、下 | `LEFT` `RIGHT` `UP` `DOWN` |
| 左、右 Shift | `SHIFT_L` `SHIFT_R` |
| 左、右 Ctrl | `CTRL_L` `CTRL_R` |
| 左、右 Alt | `ALT_L` `ALT_R` |
| 左、右 Windows 键、菜单键 | `WIN_L` `WIN_R` `MENU` |
| 大写锁定、数字锁定、滚动锁定 | `CAPS_LOCK` `NUM_LOCK` `SCROLL_LOCK` |
| Print Screen、Pause/Break | `PRTSCN` `PAUSE` |
| 反引号、减号、等号 | `GRAVE` `MINUS` `EQUAL` |
| 左方括号、右方括号、反斜杠 | `BRACKET_LEFT` `BRACKET_RIGHT` `BACKSLASH` |
| 分号、单引号、逗号、句点、斜杠 | `SEMICOLON` `APOSTROPHE` `COMMA` `PERIOD` `SLASH` |
| ISO 键盘左 Shift 旁的额外键 | `ISO_102` |
| 小键盘数字 | `KP_0` `KP_1` `KP_2` `KP_3` `KP_4` `KP_5` `KP_6` `KP_7` `KP_8` `KP_9` |
| 小键盘加、减、乘、除 | `KP_ADD` `KP_SUBTRACT` `KP_MULTIPLY` `KP_DIVIDE` |
| 小键盘小数点／删除、小键盘回车 | `KP_DEL` `KP_ENTER` |
| 静音、减小音量、增大音量 | `VOL_MUTE` `VOL_DOWN` `VOL_UP` |
| 上一首、播放／暂停、下一首、停止 | `MEDIA_PREV` `MEDIA_PLAY_PAUSE` `MEDIA_NEXT` `MEDIA_STOP` |
| 浏览器后退、前进、主页 | `BROWSER_BACK` `BROWSER_FORWARD` `BROWSER_HOME` |
| 浏览器刷新、停止、搜索、收藏 | `BROWSER_REFRESH` `BROWSER_STOP` `BROWSER_SEARCH` `BROWSER_FAVORITES` |

键名表示物理键位。比如游戏用空格暂停，就填 `"SPACE"`。只有游戏使用键盘的 Pause 键时才填 `"PAUSE"`。小键盘数字和导航功能由 Num Lock 状态决定。媒体、浏览器和 Windows 键发送给 Wine，实际响应取决于接收程序。手机系统音量、硬件 Fn 键和厂商专用宏键不在映射范围内。

## 鼠标

| 操作 | 可填写的值 |
| --- | --- |
| 左键、中键（按下滚轮）、右键 | `MOUSE_LEFT` `MOUSE_MIDDLE` `MOUSE_RIGHT` |
| 侧键 1、侧键 2 | `MOUSE_X1` `MOUSE_X2` |
| 滚轮向上、向下 | `WHEEL_UP` `WHEEL_DOWN` |
| 滚轮向左、向右 | `WHEEL_LEFT` `WHEEL_RIGHT` |
| 光标向左、向右移动 | `MOUSE_MOVE_LEFT` `MOUSE_MOVE_RIGHT` |
| 光标向上、向下移动 | `MOUSE_MOVE_UP` `MOUSE_MOVE_DOWN` |

## 操作方式

- **点按和长按**　键盘和鼠标按键随手指按下、松开。鼠标点击发生在当前光标位置。快速点两次左键可发送两次点击，双击由接收程序判定。
- **组合键**　分别设置两个按钮，例如先按住 `CTRL_L`，再点 `S`。每个 `bind` 只填一个值，不能拼成 `CTRL_L+S`。
- **移动和拖拽**　方向按钮点按微移，按住连续移动。按住左键的同时用另一根手指按方向按钮，松开左键结束拖拽。
- **滚轮**　每按一次滚动一格，长按不会连续滚动。中键点按和滚轮滚动是两个操作。
- **释放**　按钮只显示当前按压反馈。手势取消、切后台或按钮隐藏时会释放按键并停止移动。游戏中的加速、暂停等状态由游戏自己管理。
