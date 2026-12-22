package com.pvzhe.hybrid;

import android.app.Activity;
import android.graphics.drawable.GradientDrawable;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.core.graphics.Insets;
import androidx.core.view.WindowInsetsCompat;

import com.winlator.widget.TouchpadView;
import com.winlator.xserver.XServer;

import org.json.JSONException;
import org.json.JSONObject;

import static android.view.ViewGroup.LayoutParams.WRAP_CONTENT;

/** The WASD pad and the button controlling it can each be enabled independently. */
public final class GameControls {
    private final Activity activity;
    private final FrameLayout root;
    private final XServer server;
    private final TouchpadView touchpad;
    private final RenderModeBadge fps = new RenderModeBadge();
    private WasdPad pad;
    private GameKeyboard keyboard;
    private GameMouse mouse;
    private TextView keyboardButton, mouseButton, padButton;
    private boolean padEnabled;

    public GameControls(Activity activity, FrameLayout root, XServer server, TouchpadView touchpad,
                        String json, Runnable input) {
        this.activity = activity;
        this.root = root;
        this.server = server;
        this.touchpad = touchpad;
        JSONObject config;
        try {
            config = json == null ? new JSONObject() : new JSONObject(json);
        } catch (JSONException e) {
            throw new IllegalArgumentException("Invalid packaged controls", e);
        }

        if (config.optBoolean("fps", json == null)) {
            root.addView(fps.start(activity), placement(Gravity.TOP | Gravity.LEFT, 6));
        }

        LinearLayout column = new LinearLayout(activity);
        column.setOrientation(LinearLayout.VERTICAL);
        if (config.optBoolean("keyboard")) {
            keyboardButton = button(column, "键盘", this::toggleKeyboard);
        }
        if (config.optBoolean("mouse")) {
            mouseButton = button(column, "鼠标", this::toggleMouse);
            mouseButton.setContentDescription("显示鼠标按键");
        }
        if (config.optBoolean("input", json == null)) {
            button(column, "输入法", () -> {
                closePanel();
                input.run();
            });
        }
        if (config.optBoolean("wasdSwitch")) {
            padButton = button(column, "WASD", () -> {
                padEnabled = pad.getVisibility() != View.VISIBLE;
                if (!closeKeyboard()) updatePad();
            });
        }
        if (column.getChildCount() > 0) {
            root.addView(column, placement(Gravity.TOP | Gravity.RIGHT, 10));
        }

        padEnabled = config.optBoolean("wasd");
        if (padEnabled || padButton != null) {
            pad = new WasdPad(activity, server);
            root.addView(pad, placement(Gravity.BOTTOM | Gravity.RIGHT, 20));
            updatePad();
        }
    }

    private int dp(int value) {
        return Math.round(value * activity.getResources().getDisplayMetrics().density);
    }

    private FrameLayout.LayoutParams placement(int gravity, int inset) {
        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, gravity);
        int margin = dp(inset);
        lp.setMargins(margin, margin, margin, margin);
        return lp;
    }

    private TextView button(LinearLayout column, String label, Runnable action) {
        TextView view = new TextView(activity);
        view.setText(label);
        view.setGravity(Gravity.CENTER);
        view.setIncludeFontPadding(false);
        view.setTextColor(0xffffffff);
        view.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14);
        view.setOnClickListener(v -> action.run());
        style(view, false);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(dp(58), dp(32));
        if (column.getChildCount() > 0) lp.topMargin = dp(6);
        column.addView(view, lp);
        return view;
    }

    private void style(TextView view, boolean active) {
        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(16));
        bg.setColor(active ? 0xdd135b78 : 0x87000000);
        bg.setStroke(dp(1), active ? 0xff8de9ff : 0x66ffffff);
        view.setBackground(bg);
        view.setSelected(active);
    }

    private void updatePad() {
        if (pad == null) return;
        if (!padEnabled) pad.releaseAll();
        pad.setVisibility(padEnabled ? View.VISIBLE : View.GONE);
        if (padButton != null) {
            style(padButton, padEnabled);
            padButton.setContentDescription(padEnabled ? "隐藏 WASD" : "显示 WASD");
        }
    }

    public void onWindowInsets(WindowInsets insets) {
        if ((keyboard == null && mouse == null) || insets == null) return;
        Insets safe = WindowInsetsCompat.toWindowInsetsCompat(insets, root).getInsets(
                WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.systemGestures()
                        | WindowInsetsCompat.Type.navigationBars());
        if (mouse != null) {
            FrameLayout.LayoutParams lp = (FrameLayout.LayoutParams) mouse.getLayoutParams();
            int left = Math.max(dp(20), safe.left + dp(8));
            int bottom = Math.max(dp(20), safe.bottom + dp(8));
            if (lp.leftMargin != left || lp.bottomMargin != bottom) {
                lp.leftMargin = left;
                lp.bottomMargin = bottom;
                mouse.setLayoutParams(lp);
            }
        }
        if (keyboard == null) return;
        // Mirror the larger inset so that a cutout on either side never shifts the center.
        int side = dp(8) + Math.max(safe.left, safe.right);
        FrameLayout.LayoutParams lp = (FrameLayout.LayoutParams) keyboard.getLayoutParams();
        if (lp.leftMargin == side && lp.rightMargin == side) return;
        lp.leftMargin = lp.rightMargin = side;
        keyboard.setLayoutParams(lp);
    }

    private void toggleKeyboard() {
        if (closeKeyboard()) return;
        closeMouse();
        if (keyboard == null) {
            keyboard = new GameKeyboard(activity, server);
            FrameLayout.LayoutParams lp = placement(Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL, 8);
            lp.width = FrameLayout.LayoutParams.MATCH_PARENT;
            keyboard.setElevation(dp(8));
            root.addView(keyboard, lp);
        }
        // Both panels contain W/A/S/D. Never let two touch targets own the same key.
        if (pad != null) {
            pad.releaseAll();
            pad.setVisibility(View.GONE);
            if (padButton != null) {
                style(padButton, false);
                padButton.setContentDescription("显示 WASD");
            }
        }
        onWindowInsets(root.getRootWindowInsets());
        keyboard.bringToFront();
        keyboard.setVisibility(View.VISIBLE);
        style(keyboardButton, true);
    }

    private boolean closeKeyboard() {
        if (keyboard == null || keyboard.getVisibility() != View.VISIBLE) return false;
        keyboard.releaseAll();
        keyboard.setVisibility(View.GONE);
        style(keyboardButton, false);
        updatePad();
        return true;
    }

    private void toggleMouse() {
        if (closeMouse()) return;
        closeKeyboard();
        if (mouse == null) {
            mouse = new GameMouse(activity, server);
            root.addView(mouse, placement(Gravity.BOTTOM | Gravity.LEFT, 20));
            onWindowInsets(root.getRootWindowInsets());
        }
        touchpad.setManualButtons(true);
        mouse.setVisibility(View.VISIBLE);
        style(mouseButton, true);
        mouseButton.setContentDescription("隐藏鼠标按键");
    }

    private boolean closeMouse() {
        if (mouse == null || mouse.getVisibility() != View.VISIBLE) return false;
        mouse.releaseAll();
        touchpad.setManualButtons(false);
        mouse.setVisibility(View.GONE);
        style(mouseButton, false);
        mouseButton.setContentDescription("显示鼠标按键");
        return true;
    }

    public boolean closePanel() {
        return closeKeyboard() || closeMouse();
    }

    public void releaseAll() {
        if (pad != null) pad.releaseAll();
        if (keyboard != null) keyboard.releaseAll();
        if (mouse != null) mouse.releaseAll();
    }

    public void destroy() {
        releaseAll();
        fps.stop();
    }
}
