package com.pvzhe.hybrid;

import android.app.Activity;
import android.app.Dialog;
import android.os.Handler;
import android.os.Looper;
import android.util.DisplayMetrics;
import android.view.Window;
import android.view.WindowManager.LayoutParams;
import android.widget.EditText;

import com.winlator.R;
import com.winlator.xserver.XKeycode;
import com.winlator.xserver.XServer;

/**
 * 把文字逐字注入到 Wine 里当前有焦点的窗口。
 *
 * 走 X11 keysym：X 服务端把 keysym 写进一个空闲的自定义键位并发 MappingNotify
 * （这套机制 InputDeviceManager.onKeyPress 里本来就在用），Wine 再按 keysym
 * 转成字符。非 ASCII 用 0x01000000|码点 的 unicode keysym 形式，中文也能进。
 *
 * 为什么不直接把输入法挂到游戏窗口上：一加的系统输入法一旦被判定为「安全输入」，
 * 会对整个窗口做安全打码——整屏变黑、连截屏都是黑的。所以文字统一先在我们自己
 * 的输入面板里输入（那里系统输入法工作完全正常），再逐字送进游戏。
 */
public final class GameTextInput {

    /**
     * 字与字之间必须留出间隔：Wine 会把「MappingNotify + KeyPress」攒到一批里处理，
     * 连续发会把所有按键都解析成最后一次设置的那个键位（实测全变成同一个字符）。
     */
    private static final long CHAR_INTERVAL_MS = 60;

    private GameTextInput() {
    }

    public static void show(Activity activity, XServer server) {
        Dialog dialog = new Dialog(activity, R.style.GameInputDialog);
        dialog.setContentView(R.layout.game_text_input);
        dialog.setCanceledOnTouchOutside(false);
        EditText input = dialog.findViewById(R.id.game_input_text);
        dialog.findViewById(R.id.game_input_cancel).setOnClickListener(v -> dialog.dismiss());
        dialog.findViewById(R.id.game_input_send).setOnClickListener(v -> {
            type(server, input.getText());
            dialog.dismiss();
        });
        dialog.findViewById(R.id.game_input_enter).setOnClickListener(v -> {
            // Queue Enter after the last character, including when sending Enter alone.
            type(server, input.getText().toString() + "\n");
            dialog.dismiss();
        });
        DisplayMetrics metrics = activity.getResources().getDisplayMetrics();
        Window window = dialog.getWindow();
        window.setLayout(Math.min(Math.round(424 * metrics.density), Math.round(metrics.widthPixels * 0.92f)),
                LayoutParams.WRAP_CONTENT);
        input.requestFocus();
        window.setSoftInputMode(LayoutParams.SOFT_INPUT_STATE_ALWAYS_VISIBLE | LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        dialog.show();
    }

    public static void type(final XServer xServer, final CharSequence text) {
        if (xServer == null || text == null) return;
        final String chars = text.toString();
        final Handler handler = new Handler(Looper.getMainLooper());
        final int[] index = {0};

        Runnable step = new Runnable() {
            @Override
            public void run() {
                while (index[0] < chars.length()) {
                    int cp = chars.codePointAt(index[0]);
                    index[0] += Character.charCount(cp);

                    if (cp == '\n' || cp == '\r') {
                        tapKey(xServer, XKeycode.KEY_ENTER, 0);
                    }
                    else if (cp == '\b') {
                        tapKey(xServer, XKeycode.KEY_BKSP, 0);
                    }
                    else if (cp < 0x100) {
                        tapKey(xServer, XKeycode.KEY_CUSTOM_1, cp);
                    }
                    else {
                        tapKey(xServer, XKeycode.KEY_CUSTOM_1, 0x01000000 | cp);
                    }

                    handler.postDelayed(this, CHAR_INTERVAL_MS);
                    return;
                }
            }
        };
        handler.post(step);
    }

    public static void pressEnter(XServer xServer) {
        tapKey(xServer, XKeycode.KEY_ENTER, 0);
    }

    public static void pressBackspace(XServer xServer) {
        tapKey(xServer, XKeycode.KEY_BKSP, 0);
    }

    private static void tapKey(XServer xServer, XKeycode keycode, int keysym) {
        xServer.injectKeyPress(keycode, keysym);
        xServer.injectKeyRelease(keycode);
    }
}
