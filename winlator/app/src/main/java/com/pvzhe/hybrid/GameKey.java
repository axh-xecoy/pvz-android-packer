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
    static final int PAD_SIZE_DP = 60;
    static final int PAD_GAP_DP = 8;

    private final Runnable pressAction, releaseAction;
    private boolean down;

    GameKey(Context context, XServer server, XKeycode code, String label, boolean pad) {
        this(context, label, pad, () -> server.injectKeyPress(code), () -> server.injectKeyRelease(code));
    }

    GameKey(Context context, String label, boolean pad, Runnable press, Runnable release) {
        super(context);
        pressAction = press;
        releaseAction = release;
        setText(label);
        setGravity(Gravity.CENTER);
        setIncludeFontPadding(false);
        setTextColor(0xffffffff);
        boolean single = label.length() == 1;
        setTextSize(TypedValue.COMPLEX_UNIT_DIP, pad ? (single ? 22 : 17) : (single ? 15 : 12));
        StateListDrawable bg = new StateListDrawable();
        bg.addState(new int[]{android.R.attr.state_pressed}, keyBackground(0xff146681, pad));
        if (pad) bg.addState(new int[]{android.R.attr.state_selected}, keyBackground(0xdd146681, true));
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
                    pressAction.run();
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
        releaseAction.run();
    }
}
