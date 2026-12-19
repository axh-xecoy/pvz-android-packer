package com.pvzhe.hybrid;

import android.annotation.SuppressLint;
import android.content.Context;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.MotionEvent;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.winlator.xserver.XKeycode;
import com.winlator.xserver.XServer;

/** Optional touch keys. Empty space passes through to the game's touchpad. */
public final class WasdPad extends FrameLayout {
    private final XServer server;

    public WasdPad(Context context, XServer server) {
        super(context);
        this.server = server;
        setMotionEventSplittingEnabled(true);
        addKey("W", XKeycode.KEY_W, 1, 0);
        addKey("A", XKeycode.KEY_A, 0, 1);
        addKey("S", XKeycode.KEY_S, 1, 1);
        addKey("D", XKeycode.KEY_D, 2, 1);
    }

    @SuppressLint("ClickableViewAccessibility")
    private void addKey(String label, XKeycode key, int column, int row) {
        float dp = getResources().getDisplayMetrics().density;
        TextView view = new TextView(getContext());
        view.setTag(key);
        view.setText(label);
        view.setTextSize(18);
        view.setTextColor(0xffffffff);
        view.setGravity(Gravity.CENTER);
        GradientDrawable background = new GradientDrawable();
        background.setColor(0x99000000);
        background.setStroke(Math.round(dp), 0x99ffffff);
        background.setCornerRadius(12 * dp);
        view.setBackground(background);
        view.setAlpha(0.65f);
        view.setOnTouchListener((v, event) -> {
            switch (event.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    v.setPressed(true);
                    v.setAlpha(1f);
                    server.injectKeyPress(key);
                    break;
                case MotionEvent.ACTION_UP:
                case MotionEvent.ACTION_CANCEL:
                    release(view);
                    break;
            }
            return true;
        });
        int size = Math.round(48 * dp);
        LayoutParams lp = new LayoutParams(size, size, Gravity.TOP | Gravity.LEFT);
        lp.leftMargin = Math.round((12 + 54 * column) * dp);
        lp.topMargin = Math.round(54 * row * dp);
        lp.bottomMargin = Math.round(12 * dp);
        addView(view, lp);
    }

    private void release(TextView view) {
        if (!view.isPressed()) return;
        view.setPressed(false);
        view.setAlpha(0.65f);
        server.injectKeyRelease((XKeycode) view.getTag());
    }

    public void releaseAll() {
        for (int i = 0; i < getChildCount(); ++i) release((TextView) getChildAt(i));
    }
}
