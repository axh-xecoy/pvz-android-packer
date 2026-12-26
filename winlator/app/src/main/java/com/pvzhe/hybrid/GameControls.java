package com.pvzhe.hybrid;

import android.app.Activity;
import android.graphics.Rect;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.core.graphics.Insets;
import androidx.core.view.DisplayCutoutCompat;
import androidx.core.view.WindowInsetsCompat;

import com.winlator.R;
import com.winlator.widget.MouseGesture.Mode;
import com.winlator.widget.TouchpadView;
import com.winlator.xserver.XServer;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

import static android.view.ViewGroup.LayoutParams.WRAP_CONTENT;

/** The WASD pad and the button controlling it can each be enabled independently. */
public final class GameControls {
    private final Activity activity;
    private final FrameLayout root;
    private final XServer server;
    private final TouchpadView touchpad;
    private final ArrayList<View> tools = new ArrayList<>(4);
    private final RenderModeBadge fps = new RenderModeBadge();
    private final CustomButtons buttons;
    private View fpsView;
    private WasdPad pad;
    private GameKeyboard keyboard;
    private GameMouse mouse;
    private View keyboardButton, padButton;
    private LinearLayout mouseButton;
    private ImageView mouseIcon;
    private TextView mouseLabel;
    private boolean padEnabled;

    public GameControls(Activity activity, FrameLayout root, XServer server, TouchpadView touchpad,
                        String json) {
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
            fpsView = fps.start(activity);
            root.addView(fpsView, placement(Gravity.TOP | Gravity.LEFT, 6));
        }
        if (config.optBoolean("keyboard")) {
            keyboardButton = iconButton(R.drawable.ic_game_keyboard, "显示虚拟键盘", this::toggleKeyboard);
        }
        if (config.optBoolean("mouse")) {
            mouseButton = new LinearLayout(activity);
            mouseButton.setOrientation(LinearLayout.VERTICAL);
            mouseButton.setGravity(Gravity.CENTER);
            mouseIcon = new ImageView(activity);
            mouseLabel = new TextView(activity);
            mouseLabel.setGravity(Gravity.CENTER);
            mouseLabel.setIncludeFontPadding(false);
            mouseLabel.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11);
            mouseLabel.setTextColor(0xff8de9ff);
            mouseLabel.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            mouseButton.addView(mouseIcon);
            mouseButton.addView(mouseLabel);
            addButton(mouseButton, "鼠标", () -> {
                closeKeyboard();
                setMouseMode(touchpad.getMouseMode().next());
            });
            setMouseMode(Mode.DEFAULT);
        }
        if (config.optBoolean("input", json == null)) {
            Button text = new Button(activity, null, 0);
            text.setText("输入");
            text.setGravity(Gravity.CENTER);
            text.setIncludeFontPadding(false);
            text.setTextColor(0xffffffff);
            text.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13);
            addButton(text, "打开输入法", () -> {
                closePanel();
                GameTextInput.show(activity, server);
            });
        }
        if (config.optBoolean("wasdSwitch")) {
            padButton = iconButton(R.drawable.ic_game_wasd, "显示 WASD", () -> {
                padEnabled = pad.getVisibility() != View.VISIBLE;
                if (!closeKeyboard()) updatePad();
            });
        }
        JSONArray rows = config.optJSONArray("customs");
        buttons = new CustomButtons(root, server, tools, rows != null ? rows : new JSONArray());
        root.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> {
            if (r - l != or - ol || b - t != ob - ot) onWindowInsets(root.getRootWindowInsets());
            buttons.layout(fpsView, pad, mouse, keyboard);
        });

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

    private View iconButton(int icon, String description, Runnable action) {
        ImageButton view = new ImageButton(activity, null, 0);
        view.setImageResource(icon);
        view.setScaleType(ImageView.ScaleType.CENTER);
        addButton(view, description, action);
        return view;
    }

    private void addButton(View view, String description, Runnable action) {
        // The ring is inset by 4 dp on each side. Keep the entire 48 dp target clickable.
        view.setBackgroundResource(R.drawable.game_tool_button);
        view.setContentDescription(description);
        // A quick tap can still be in Android's pre-pressed state at ACTION_UP.
        Runnable highlight = GameKey.releaseHighlight(view);
        view.setOnClickListener(v -> {
            highlight.run();
            action.run();
        });
        tools.add(view);
    }

    private void updatePad() {
        if (pad == null) return;
        if (!padEnabled) pad.releaseAll();
        pad.setVisibility(padEnabled ? View.VISIBLE : View.GONE);
        if (padButton != null) {
            padButton.setSelected(padEnabled);
            padButton.setContentDescription(padEnabled ? "隐藏 WASD" : "显示 WASD");
        }
    }

    public void onWindowInsets(WindowInsets insets) {
        if (insets == null) return;
        WindowInsetsCompat window = WindowInsetsCompat.toWindowInsetsCompat(insets, root);
        layoutButtons(window);
        Insets safe = window.getInsets(
                WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.systemGestures()
                        | WindowInsetsCompat.Type.navigationBars());
        // Keep the two bottom rows aligned and mirror the larger inset on rotation.
        int side = dp(8) + Math.max(safe.left, safe.right);
        int padSide = Math.max(dp(20), side);
        int bottom = Math.max(dp(20), safe.bottom + dp(8));
        updateMargins(mouse, padSide, bottom);
        updateMargins(pad, padSide, bottom);
        updateMargins(keyboard, side, dp(8));
    }

    private void layoutButtons(WindowInsetsCompat window) {
        Insets bars = window.getInsets(WindowInsetsCompat.Type.navigationBars());
        Insets cutout = window.getInsets(WindowInsetsCompat.Type.displayCutout());
        Rect hole = new Rect();
        DisplayCutoutCompat display = window.getDisplayCutout();
        if (display != null) {
            // A camera on a long edge must not consume the entire letterbox bar.
            // With missing or disjoint bounds fall back to the safe edge insets.
            List<Rect> bounds = display.getBoundingRects();
            if (bounds.size() == 1 && !bounds.get(0).isEmpty()) {
                hole.set(bounds.get(0));
                cutout = display.getWaterfallInsets();
            }
        }
        int edge = Math.max(Math.max(bars.left, bars.right), Math.max(cutout.left, cutout.right));
        int top = Math.max(bars.top, cutout.top);
        int bottom = Math.max(bars.bottom, cutout.bottom);
        buttons.setInsets(Insets.of(edge, top, edge, bottom), hole);
    }

    private void updateMargins(View panel, int side, int bottom) {
        if (panel == null) return;
        FrameLayout.LayoutParams lp = (FrameLayout.LayoutParams) panel.getLayoutParams();
        if (lp.leftMargin == side && lp.rightMargin == side && lp.bottomMargin == bottom) return;
        lp.leftMargin = lp.rightMargin = side;
        lp.bottomMargin = bottom;
        panel.setLayoutParams(lp);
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
                padButton.setSelected(false);
                padButton.setContentDescription("显示 WASD");
            }
        }
        onWindowInsets(root.getRootWindowInsets());
        keyboard.bringToFront();
        keyboard.setVisibility(View.VISIBLE);
        keyboardButton.setSelected(true);
        keyboardButton.setContentDescription("隐藏虚拟键盘");
    }

    private boolean closeKeyboard() {
        if (keyboard == null || keyboard.getVisibility() != View.VISIBLE) return false;
        keyboard.releaseAll();
        keyboard.setVisibility(View.GONE);
        keyboardButton.setSelected(false);
        keyboardButton.setContentDescription("显示虚拟键盘");
        updatePad();
        return true;
    }

    private void setMouseMode(Mode mode) {
        boolean free = mode == Mode.FREE;
        if (free && mouse == null) {
            mouse = new GameMouse(activity, server);
            root.addView(mouse, placement(Gravity.BOTTOM | Gravity.LEFT, 20));
            onWindowInsets(root.getRootWindowInsets());
        }
        if (mouse != null) {
            if (!free) mouse.releaseAll();
            mouse.setVisibility(free ? View.VISIBLE : View.GONE);
        }
        touchpad.setMouseMode(mode);
        boolean compact = mode == Mode.SCROLL || mode == Mode.DRAG;
        int size = dp(compact ? 20 : 28);
        mouseIcon.setLayoutParams(new LinearLayout.LayoutParams(size, size));
        mouseIcon.setImageResource(mode == Mode.DRAG ? R.drawable.ic_game_grab : R.drawable.ic_game_mouse);
        if (compact) mouseIcon.setColorFilter(mouseLabel.getCurrentTextColor());
        else mouseIcon.clearColorFilter();
        mouseLabel.setVisibility(compact ? View.VISIBLE : View.GONE);
        String name = mode == Mode.SCROLL ? "滑动" : mode == Mode.DRAG ? "拖拽" : free ? "自由" : "默认";
        mouseLabel.setText(name);
        mouseButton.setSelected(free);
        mouseButton.setContentDescription("鼠标，" + name + "模式，点按切换");
    }

    private boolean closeMouse() {
        if (touchpad.getMouseMode() == Mode.DEFAULT) return false;
        setMouseMode(Mode.DEFAULT);
        return true;
    }

    public boolean closePanel() {
        return closeKeyboard() || closeMouse();
    }

    public void releaseAll() {
        touchpad.cancelTouchGesture();
        buttons.releaseAll();
        if (pad != null) pad.releaseAll();
        if (keyboard != null) keyboard.releaseAll();
        if (mouse != null) mouse.releaseAll();
    }

    public void destroy() {
        releaseAll();
        fps.stop();
    }
}
