package com.pvzhe.hybrid;

import android.content.Context;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.widget.LinearLayout;

import com.pvzhe.hybrid.MouseButtons.Key;
import com.winlator.R;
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
        LinearLayout top = row();
        sticky = new GameKey(context, "粘滞", true, this::toggleSticky, () -> {});
        addKey(top, sticky, R.drawable.ic_game_pin);
        addButton(top, "上滑", Key.UP, R.drawable.ic_game_scroll_up);
        addButton(top, "下滑", Key.DOWN, R.drawable.ic_game_scroll_down);
        LinearLayout bottom = row();
        addButton(bottom, "左键", Key.LEFT, R.drawable.ic_game_left);
        addButton(bottom, "中键", Key.MIDDLE, R.drawable.ic_game_middle);
        addButton(bottom, "右键", Key.RIGHT, R.drawable.ic_game_right);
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

    private void addButton(LinearLayout row, String label, Key key, int icon) {
        GameKey view = new GameKey(getContext(), label, true,
                () -> buttons.press(key), () -> buttons.lift(key));
        keys.put(key, view);
        addKey(row, view, icon);
    }

    private void addKey(LinearLayout row, GameKey key, int icon) {
        key.setGravity(Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        key.setPadding(0, dp(10), 0, 0);
        key.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12);
        key.setCompoundDrawablesWithIntrinsicBounds(0, icon, 0, 0);
        key.setCompoundDrawablePadding(dp(3));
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
