package com.pvzhe.hybrid;

import android.content.Context;
import android.graphics.drawable.GradientDrawable;
import android.util.TypedValue;
import android.widget.LinearLayout;

import com.winlator.xserver.Pointer;
import com.winlator.xserver.XServer;

/** Separate buttons leave the rest of the screen available for aiming and dragging. */
final class GameMouse extends LinearLayout {
    GameMouse(Context context, XServer server) {
        super(context);
        setMotionEventSplittingEnabled(true);
        setClickable(true);
        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(12));
        bg.setColor(0xd010151e);
        setBackground(bg);
        int gap = dp(4);
        setPadding(gap, gap, gap, gap);
        addButton(server, "左键", Pointer.Button.BUTTON_LEFT);
        addButton(server, "中键", Pointer.Button.BUTTON_MIDDLE);
        addButton(server, "右键", Pointer.Button.BUTTON_RIGHT);
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void addButton(XServer server, String label, Pointer.Button button) {
        GameKey key = new GameKey(getContext(), label, false,
                () -> server.injectPointerButtonPress(button),
                () -> server.injectPointerButtonRelease(button));
        key.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15);
        LayoutParams lp = new LayoutParams(dp(60), dp(48));
        if (getChildCount() > 0) lp.leftMargin = dp(4);
        addView(key, lp);
    }

    void releaseAll() {
        for (int i = 0; i < getChildCount(); ++i) ((GameKey) getChildAt(i)).release();
    }
}
