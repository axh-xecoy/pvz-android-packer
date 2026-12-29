# 二次开发指南

[项目首页](../README.md) · [文档索引](README.md) · [构建环境](03-build-env.md) · [签名与发布](release.md)

这份指南写给准备维护自己发行版的开发者。下面以给游戏加一个可收起的「帮助」面板为例，走完从修改源码到验证 APK 的过程。示例只在自己的分支中实现，主项目没有预置这个按钮。

## 先确定改哪里

| 需求 | 建议入口 |
| --- | --- |
| 给游戏已有的快捷键配图标、文字或组合键 | 先查 [控件指南](controls.md)和[键鼠映射表](controls-bind.md)，能用配置完成就无需改源码 |
| 给某一款游戏增加折叠面板、状态显示、专用交互 | 在自己的分支改 Android 控件层，随 APK 一起发布 |
| 自己维护 Windows 启动器 | 把可分发的启动器放进 `game/`，按[启动方式](15-packager-quickstart.md#选择启动方式)设置 `exe` 和 `exec` |
| 修改画面比例、触摸位置或窗口识别 | 先看[启动与恢复](02-boot-flow.md)和[运行时说明](runtime.md)，再检查下文的显示链路 |

游戏专用逻辑、版本适配和测试由发行版维护者负责。建议把它们放进单独的类，尽量减少对通用启动和渲染代码的改动。文件管理的 [exports.json](exports.md) 只负责开放目录。导入文件不会给它注册启动行为。

## 1. 先打出一份能运行的基线包

Fork 仓库并克隆到本地，按[构建环境](03-build-env.md)准备工具。在仓库根目录执行下列命令。示例使用独立的项目目录和安装 ID，方便与原版并排测试。

```powershell
git switch -c feature/help-panel
python scripts/pack-game.py init 'D:\pvz-lab' --name '我的测试版' --app-id com.example.pvzlab --exe 'PlantsVsZombies.exe'
```

将有权使用的游戏文件放进 `D:\pvz-lab\game\`，确认其中直接包含 `PlantsVsZombies.exe`、对应 DLL 和资源。按实际情况替换文件名。随后执行以下命令。

```powershell
python scripts/pack-game.py 'D:\pvz-lab' --validate-only
python scripts/pack-game.py 'D:\pvz-lab'
```

安装输出的 Debug APK，先确认能看到游戏主菜单、正常退出并立即重开。记录当前提交和设备型号。后续修改 Android 源码也用同一条打包命令验证，这样会带上游戏配置和资源。

只需在项目的 `pack.json` 中设置自己的 `id`。保留 Java 包名和运行时内部路径，原因见[自定义安装 ID](runtime.md#自定义安装-id)。测试包拥有独立数据，若需要同一份存档，先备份再通过文件管理导入副本。

## 2. 给工具栏加一个可收起的面板

游戏画面会按窗口裁切，额外的 Windows 窗口可能被裁掉或挡住游戏。随游戏显示的面板可以直接放在当前 Activity 的 Android 视图内，复用已有的按钮布局，无需申请系统悬浮窗权限。

打开 [GameControls.java](../winlator/app/src/main/java/com/pvzhe/hybrid/GameControls.java)。在构造函数的 `JSONArray rows = config.optJSONArray("customs");` **之前**插入下面的示例。此处已有所用的 Android 类导入。

```java
Button help = new Button(activity, null, 0);
help.setText("帮助");
help.setTextColor(0xffffffff);
help.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13);
help.setGravity(Gravity.CENTER);
help.setIncludeFontPadding(false);

TextView panel = new TextView(activity);
panel.setText("单指拖动，双指滚动。\n点此收起");
panel.setTextColor(0xffffffff);
panel.setBackgroundColor(0xe622282d);
panel.setPadding(dp(16), dp(12), dp(16), dp(12));
panel.setVisibility(View.GONE);
panel.setOnClickListener(v -> panel.setVisibility(View.GONE));
root.addView(panel, placement(Gravity.CENTER, 16));

addButton(help, "显示或收起帮助", () -> {
    boolean show = panel.getVisibility() != View.VISIBLE;
    if (show) closePanel();
    panel.setVisibility(show ? View.VISIBLE : View.GONE);
});
```

重新打包安装。工具栏应多出「帮助」，点它显示说明，再点按钮或说明即可收起。点说明时，游戏不应同时收到点击。面板外仍能操作游戏。

插入顺序很重要。`addButton` 先把按钮加入 `tools`，随后 [CustomButtons](../winlator/app/src/main/java/com/pvzhe/hybrid/CustomButtons.java) 在构造时计算工具数量并添加到界面。按钮会和现有控件一起参与间距压缩和挖孔避让。示例中居中的说明框只占内容大小，适合短提示。长期显示的面板建议默认折叠，并实测两种横屏方向。

### 要让它可以通过配置关闭

示例默认在本分支的所有游戏里显示。若要改成可选项，在自己的分支同步改三处。

1. 在 [pack-game.py](../scripts/pack-game.py) 的 `DEFAULT_CONTROLS` 字典加入 `"help": False`。`controls_config` 会校验布尔值并把缺失项设为关闭。
2. 在 `GameControls` 里用 `if (config.optBoolean("help", false)) { ... }` 包住上面的代码。
3. 在测试项目的 `controls.json` 中加入 `"help": true`。分别验证省略、关闭、开启和误写成字符串四种情况。最后一种应在打包前报错。

该字段只在你的分支有效。原版打包器会拒绝未知字段。普通快捷键仍然可以直接使用 `customs`。

## 3. 接入游戏生命周期

| 阶段 | 源码入口 | 修改时要注意 |
| --- | --- | --- |
| 准备容器和资源 | [BootActivity](../winlator/app/src/main/java/com/pvzhe/hybrid/BootActivity.java) · [PackagedPayload](../winlator/app/src/main/java/com/pvzhe/hybrid/PackagedPayload.java) | 把耗时的读取和解压放到工作线程。升级会整体替换默认游戏目录 `D:\PvZ`，持久数据放在独立位置，见[初始化与升级](initialization.md) |
| 选择文件管理或游戏 | [LaunchChoice](../winlator/app/src/main/java/com/pvzhe/hybrid/LaunchChoice.java) · [ExportActivity](../winlator/app/src/main/java/com/pvzhe/hybrid/ExportActivity.java) | 两条路径互斥。进入文件管理时不要启动游戏相关任务 |
| 确认游戏已显示 | [GameStartup](../winlator/app/src/main/java/com/pvzhe/hybrid/GameStartup.java) · [XServerDisplayActivity](../winlator/app/src/main/java/com/winlator/XServerDisplayActivity.java) | `exec` 可以先启动其他程序，`exe` 始终填真实游戏文件名。只在游戏就绪后开始需要画面的工作，参考 `onStartupComplete` |
| 布局与输入 | [CustomButtonLayout](../winlator/app/src/main/java/com/pvzhe/hybrid/CustomButtonLayout.java) · [TouchpadView](../winlator/app/src/main/java/com/winlator/widget/TouchpadView.java) | 区分手机屏幕、实际游戏画面和虚拟桌面坐标。检查黑边、裁切、旋转和多指操作 |
| 结束交互 | [GameControls](../winlator/app/src/main/java/com/pvzhe/hybrid/GameControls.java) · [GameSession](../winlator/app/src/main/java/com/pvzhe/hybrid/GameSession.java) | 失焦和暂停时通过 `releaseAll()` 释放按键。销毁时通过 `destroy()` 移除回调、停止后台任务并释放资源 |

示例只显示静态文字。若增加实时数据，建议面板可见时才刷新，关闭、切后台或退出时停止。不要在绘制回调或触摸事件里同步等待读写。需要返回键优先关闭面板时，把面板保存为成员变量，在 `closePanel()` 中收起后返回 `true`。

## 4. 验证与发布

从仓库根目录运行基础测试，再用测试项目验证真机行为。

```powershell
python -B -m unittest discover -s scripts/pack-smoke -p 'test_*.py'
python scripts/pack-game.py 'D:\pvz-lab' --validate-only
```

- **输入**。打开和收起面板，交替使用键盘、鼠标和 WASD。按住按钮切后台，返回后确认没有卡键、重复触发或遮挡。
- **画面**。分别检查左右横屏、挖孔屏、带黑边的画面以及游戏切换 3D 后的触摸位置。
- **生命周期**。冷启动、游戏内退出后立即重开、进入文件管理再退出。确认不会重复创建面板或遗留后台任务。
- **升级**。用同一测试 ID 和证书覆盖升级，检查存档、旧配置、首次初始化和游戏目录替换。发布前再跑一次签名 Release。

发布自己的版本时，使用自己的安装 ID、证书和递增的构建号。按[构建与发布](release.md)保存构建报告，按[开源许可](../README.md#开源许可)保留上游说明并提供对应源码。请勿提交私钥、玩家存档或未经授权的游戏文件。
