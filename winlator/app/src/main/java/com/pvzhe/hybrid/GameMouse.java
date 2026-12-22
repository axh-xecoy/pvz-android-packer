package com.pvzhe.hybrid;

import android.content.Context;
import android.widget.LinearLayout;

import com.winlator.xserver.Pointer;
import com.winlator.xserver.XServer;

/** Separate buttons leave the rest of the screen available for aiming and dragging. */
final class GameMouse extends LinearLayout {
    GameMouse(Context context, XServer server) {
        super(context);
        setMotionEventSplittingEnabled(true);
        setClickable(true);
        addButton(server, "左键", Pointer.Button.BUTTON_LEFT);
        addButton(server, "中键", Pointer.Button.BUTTON_MIDDLE);
        addButton(server, "右键", Pointer.Button.BUTTON_RIGHT);
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void addButton(XServer server, String label, Pointer.Button button) {
        GameKey key = new GameKey(getContext(), label, true,
                () -> server.injectPointerButtonPress(button),
                () -> server.injectPointerButtonRelease(button));
        int size = dp(GameKey.PAD_SIZE_DP);
        LayoutParams lp = new LayoutParams(size, size);
        if (getChildCount() > 0) lp.leftMargin = dp(GameKey.PAD_GAP_DP);
        addView(key, lp);
    }

    void releaseAll() {
        for (int i = 0; i < getChildCount(); ++i) ((GameKey) getChildAt(i)).release();
    }
}
