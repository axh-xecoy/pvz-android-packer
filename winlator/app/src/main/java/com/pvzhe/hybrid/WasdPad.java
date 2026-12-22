package com.pvzhe.hybrid;

import android.content.Context;
import android.view.Gravity;
import android.widget.FrameLayout;

import com.winlator.xserver.XKeycode;
import com.winlator.xserver.XServer;

/** Empty space passes through to the game's touchpad. */
final class WasdPad extends FrameLayout {
    private static final int KEY_SIZE_DP = 60;
    private static final int GAP_DP = 8;

    WasdPad(Context context, XServer server) {
        super(context);
        setMotionEventSplittingEnabled(true);
        addKey(server, "W", XKeycode.KEY_W, 1, 0);
        addKey(server, "A", XKeycode.KEY_A, 0, 1);
        addKey(server, "S", XKeycode.KEY_S, 1, 1);
        addKey(server, "D", XKeycode.KEY_D, 2, 1);
    }

    private void addKey(XServer server, String label, XKeycode key, int column, int row) {
        float dp = getResources().getDisplayMetrics().density;
        int size = Math.round(KEY_SIZE_DP * dp);
        int step = size + Math.round(GAP_DP * dp);
        LayoutParams lp = new LayoutParams(size, size, Gravity.TOP | Gravity.LEFT);
        lp.leftMargin = column * step;
        lp.topMargin = row * step;
        addView(new GameKey(getContext(), server, key, label, true), lp);
    }

    void releaseAll() {
        for (int i = 0; i < getChildCount(); ++i) ((GameKey) getChildAt(i)).release();
    }
}
