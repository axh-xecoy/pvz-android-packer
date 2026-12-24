package com.pvzhe.hybrid;

import android.content.Context;
import android.view.MotionEvent;
import android.widget.LinearLayout;

import com.pvzhe.hybrid.MouseButtons.Key;
import com.winlator.xserver.Pointer;
import com.winlator.xserver.XServer;

import java.util.EnumMap;

/** Separate buttons leave the rest of the screen available for aiming and dragging. */
final class GameMouse extends LinearLayout {
    private final XServer server;
    private final MouseButtons buttons = new MouseButtons(this::change);
    private final EnumMap<Key, GameKey> keys = new EnumMap<>(Key.class);
    private final GameKey sticky;
    private Pointer.Button wheel;
    private final Runnable repeat = new Runnable() {
        @Override public void run() {
            if (wheel == null) return;
            scroll();
            postDelayed(this, 100);
        }
    };

    GameMouse(Context context, XServer server) {
        super(context);
        this.server = server;
        setOrientation(VERTICAL);
        setMotionEventSplittingEnabled(true);
        setClickable(true);
        LinearLayout top = row();
        sticky = new GameKey(context, "粘滞", true, this::toggleSticky, () -> {});
        addKey(top, sticky);
        addButton(top, "上滑", Key.UP);
        addButton(top, "下滑", Key.DOWN);
        LinearLayout bottom = row();
        addButton(bottom, "左键", Key.LEFT);
        addButton(bottom, "中键", Key.MIDDLE);
        addButton(bottom, "右键", Key.RIGHT);
    }

    private void toggleSticky() {
        sticky.setSelected(buttons.toggleSticky());
    }

    private LinearLayout row() {
        LinearLayout row = new LinearLayout(getContext());
        row.setMotionEventSplittingEnabled(true);
        LayoutParams lp = new LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT);
        if (getChildCount() > 0) lp.topMargin = dp(GameKey.PAD_GAP_DP);
        addView(row, lp);
        return row;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void addButton(LinearLayout row, String label, Key key) {
        GameKey view = new GameKey(getContext(), label, true,
                () -> buttons.press(key), () -> buttons.lift(key));
        keys.put(key, view);
        addKey(row, view);
    }

    private void addKey(LinearLayout row, GameKey key) {
        int size = dp(GameKey.PAD_SIZE_DP);
        LayoutParams lp = new LayoutParams(size, size);
        if (row.getChildCount() > 0) lp.leftMargin = dp(GameKey.PAD_GAP_DP);
        row.addView(key, lp);
    }

    private void change(Key key, boolean active) {
        keys.get(key).setSelected(active);
        Pointer.Button button;
        switch (key) {
            case LEFT: button = Pointer.Button.BUTTON_LEFT; break;
            case MIDDLE: button = Pointer.Button.BUTTON_MIDDLE; break;
            case RIGHT: button = Pointer.Button.BUTTON_RIGHT; break;
            default:
                removeCallbacks(repeat);
                wheel = null;
                if (active) {
                    wheel = key == Key.UP ? Pointer.Button.BUTTON_SCROLL_UP : Pointer.Button.BUTTON_SCROLL_DOWN;
                    scroll();
                    postDelayed(repeat, 350);
                }
                return;
        }
        if (active) server.injectPointerButtonPress(button);
        else server.injectPointerButtonRelease(button);
    }

    // Wheel detents are complete press/release pairs, even for a sustained scroll.
    private void scroll() {
        server.injectPointerButtonPress(wheel);
        server.injectPointerButtonRelease(wheel);
    }

    @Override public boolean dispatchTouchEvent(MotionEvent event) {
        if (event.getActionMasked() == MotionEvent.ACTION_CANCEL) releaseAll();
        return super.dispatchTouchEvent(event);
    }

    @Override protected void onDetachedFromWindow() {
        releaseAll();
        super.onDetachedFromWindow();
    }

    void releaseAll() {
        buttons.reset();
        sticky.setSelected(false);
        sticky.release();
        for (GameKey view : keys.values()) view.release();
    }
}
