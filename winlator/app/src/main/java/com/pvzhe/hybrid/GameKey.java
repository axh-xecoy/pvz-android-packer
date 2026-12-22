package com.pvzhe.hybrid;

import android.annotation.SuppressLint;
import android.content.Context;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.widget.TextView;

import com.winlator.xserver.XKeycode;
import com.winlator.xserver.XServer;

/** One touch owns a key until release, cancellation or a panel/focus change. */
@SuppressLint({"AppCompatCustomView", "ClickableViewAccessibility"})
final class GameKey extends TextView {
    private final XServer server;
    private final XKeycode code;
    private boolean down;

    GameKey(Context context, XServer server, XKeycode code, String label, boolean pad) {
        super(context);
        this.server = server;
        this.code = code;
        setText(label);
        setGravity(Gravity.CENTER);
        setIncludeFontPadding(false);
        setTextColor(0xffffffff);
        setTextSize(TypedValue.COMPLEX_UNIT_DIP, pad ? 22 : (label.length() > 1 ? 12 : 15));
        StateListDrawable bg = new StateListDrawable();
        bg.addState(new int[]{android.R.attr.state_pressed}, keyBackground(0xff146681, pad));
        bg.addState(new int[0], keyBackground(pad ? 0x77000000 : 0xf3343e4c, pad));
        setBackground(bg);
    }

    private GradientDrawable keyBackground(int color, boolean pad) {
        float dp = getResources().getDisplayMetrics().density;
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(color);
        if (pad) bg.setStroke(Math.round(dp), 0x77ffffff);
        bg.setCornerRadius((pad ? 15 : 6) * dp);
        return bg;
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                if (!down) {
                    down = true;
                    setPressed(true);
                    server.injectKeyPress(code);
                }
                break;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                release();
                break;
        }
        return true;
    }

    void release() {
        if (!down) return;
        down = false;
        setPressed(false);
        server.injectKeyRelease(code);
    }
}
