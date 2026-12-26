package com.pvzhe.hybrid;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Rect;
import android.graphics.drawable.BitmapDrawable;
import android.graphics.drawable.InsetDrawable;
import android.os.SystemClock;
import android.util.TypedValue;
import android.view.View;
import android.widget.FrameLayout;

import androidx.core.graphics.Insets;

import com.pvzhe.hybrid.CustomButtonLayout.Axis;
import com.winlator.R;
import com.winlator.widget.XServerView;
import com.winlator.xserver.Pointer;
import com.winlator.xserver.XKeycode;
import com.winlator.xserver.XServer;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.io.InputStream;
import java.util.HashMap;
import java.util.List;

/** Only the keys intercept touches. Gaps and the rest of the display belong to the game. */
final class CustomButtons {
    private final FrameLayout root;
    private final XServerView display;
    private final List<View> tools;
    private final CustomButtonLayout[] items, rowsLayout;
    private final GameKey[] keys;
    private final String[] bindings;
    private final float density;
    private Insets safe = Insets.NONE;
    private final Rect cutout = new Rect();

    CustomButtons(FrameLayout root, XServer server, List<View> tools, JSONArray rows) {
        this.root = root;
        display = server.getRenderer().xServerView;
        Context context = root.getContext();
        density = context.getResources().getDisplayMetrics().density;
        this.tools = tools;
        int size = dp(48);
        for (View tool : tools) {
            tool.setPivotX(0);
            tool.setPivotY(0);
            root.addView(tool, size, size);
        }
        CustomButtonLayout[] custom = new CustomButtonLayout[rows.length()];
        keys = new GameKey[rows.length()];
        bindings = new String[rows.length()];
        HashMap<String, Binding> outputs = new HashMap<>();
        root.setMotionEventSplittingEnabled(true);
        try {
            for (int i = 0; i < rows.length(); i++) {
                JSONObject row = rows.getJSONObject(i);
                String bind = bindings[i] = row.getString("bind");
                Binding output = outputs.computeIfAbsent(bind, name -> new Binding(server, name));
                String label = row.optString("label", bind);
                boolean rect = "rect".equals(row.optString("shape"));
                int w = rect ? row.optInt("width", 76) : row.optInt("size", 40);
                int h = rect ? row.optInt("height", 40) : w;
                int width = dp(Math.max(48, w + 8));
                int height = dp(Math.max(48, h + 8));
                int dx = (width - dp(w)) / 2, dy = (height - dp(h)) / 2;
                custom[i] = new CustomButtonLayout(row.optString("side"), (float)row.optDouble("x", 0),
                        (float)row.optDouble("y", 0), width, height, dx, dy);
                GameKey key = keys[i] = new GameKey(context, label, true, output::press, output::release);
                key.setContentDescription(label.replace("\n", ""));
                key.setPivotX(0);
                key.setPivotY(0);
                key.setAlpha((float)row.optDouble("opacity", 1));
                if (rect) {
                    key.setBackground(new InsetDrawable(key.getBackground(), dx, dy, dx, dy));
                } else {
                    key.setBackgroundResource(R.drawable.game_tool_button);
                    if (w < 40) key.setBackground(new InsetDrawable(key.getBackground(), dx - dp(4)));
                }
                if (row.has("icon")) {
                    String hash = row.getJSONObject("icon").getString("sha256");
                    try (InputStream in = context.getAssets().open("packaged/controls/" + hash + ".png")) {
                        Bitmap image = BitmapFactory.decodeStream(in);
                        if (image == null) throw new IOException("Unreadable button icon");
                        BitmapDrawable icon = new BitmapDrawable(context.getResources(), image);
                        icon.setFilterBitmap(true);
                        String position = row.optString("iconPosition", "only");
                        if ("only".equals(position)) {
                            key.setCenteredIcon(icon, Math.round(dp(Math.min(w, h)) * .7f));
                        } else {
                            setStackedContent(key, icon, "top".equals(position), w, h, width, height);
                        }
                    }
                } else {
                    int inset = dp(rect ? 2 : 5);
                    key.setPadding(dx + inset, dy + inset, dx + inset, dy + inset);
                    key.setMaxLines(2);
                    int maxSize = Math.min(22, Math.round(h * (label.contains("\n") ? .30f : .33f)));
                    key.setAutoSizeTextTypeUniformWithConfiguration(7, Math.max(8, maxSize),
                            1, TypedValue.COMPLEX_UNIT_DIP);
                }
                root.addView(key, width, height);
            }
        } catch (IOException | JSONException e) {
            throw new IllegalArgumentException("Invalid packaged button", e);
        }
        items = CustomButtonLayout.withTools(tools.size(), size, custom);
        rowsLayout = CustomButtonLayout.rows(items);
    }

    private void setStackedContent(GameKey key, BitmapDrawable icon, boolean above, int w, int h,
                                   int width, int height) {
        // A square icon gets the toolbar mouse's 20 dp / 11 dp proportions. A short
        // horizontal symbol leaves more room for the label. Both share one hit target.
        Bitmap bitmap = icon.getBitmap();
        float scale = Math.min(dp(w) * .60f / bitmap.getWidth(), dp(h) * .50f / bitmap.getHeight());
        int iconWidth = Math.max(1, Math.round(bitmap.getWidth() * scale));
        int iconHeight = Math.max(1, Math.round(bitmap.getHeight() * scale));
        boolean low = iconHeight < dp(h) * .32f;
        int gap = low ? dp(2) : 0;
        icon.setBounds(0, 0, iconWidth, iconHeight);
        key.setCompoundDrawables(null, above ? icon : null, null, above ? null : icon);
        key.setCompoundDrawablePadding(gap);
        key.setMaxLines(1);
        float textSize = Math.min(dp(20), dp(Math.min(w, h)) * (low ? .325f : .275f));
        key.setTextSize(TypedValue.COMPLEX_UNIT_PX, textSize);
        float labelWidth = key.getPaint().measureText(key.getText().toString());
        float available = dp(w) * .68f;
        if (labelWidth > available) key.setTextSize(TypedValue.COMPLEX_UNIT_PX, textSize * available / labelWidth);
        int vertical = Math.max(0, (height - iconHeight - gap - key.getLineHeight()) / 2);
        int horizontal = (width - dp(w)) / 2;
        key.setPadding(horizontal, vertical, horizontal, vertical);
    }

    private int dp(int value) {
        return Math.round(density * value);
    }

    void setInsets(Insets insets, Rect hole) {
        if (safe.equals(insets) && cutout.equals(hole)) return;
        safe = insets;
        cutout.set(hole);
        root.requestLayout();
    }

    private static boolean visible(View v) {
        return v != null && v.getVisibility() == View.VISIBLE;
    }

    private static boolean covered(CustomButtonLayout item, View panel) {
        return visible(panel) && item.intersects(panel.getLeft(), panel.getTop(), panel.getRight(), panel.getBottom());
    }

    private static void position(View view, CustomButtonLayout item) {
        view.setScaleX(item.scale);
        view.setScaleY(item.scale);
        view.setX(item.left);
        view.setY(item.top);
    }

    // The tool buttons and all anchored keys share spacing and camera avoidance.
    void layout(View fps, View pad, View mouse, View keyboard) {
        int margin = dp(6);
        if (visible(fps)) {
            // Position the badge before reserving its actual bounds for the keys.
            int left = Math.max(margin, safe.left), top = Math.max(margin, safe.top);
            if (!cutout.isEmpty() && cutout.intersects(left, top, left + fps.getWidth(), top + fps.getHeight()))
                top = cutout.bottom;
            fps.offsetLeftAndRight(left - fps.getLeft());
            fps.offsetTopAndBottom(top - fps.getTop());
        }
        if (items.length == 0) return;
        Axis x = new Axis(root.getWidth(), Math.max(margin, safe.left), Math.max(margin, safe.right),
                display.getLeftBarWidth(), display.getRightBarWidth(),
                visible(fps) ? fps.getRight() : 0, cutout.left, cutout.right);
        Axis y = new Axis(root.getHeight(), Math.max(margin, safe.top), Math.max(margin, safe.bottom),
                display.getTopBarHeight(), display.getBottomBarHeight(),
                visible(fps) ? fps.getBottom() : 0, cutout.top, cutout.bottom);
        x.reservePanels(visible(mouse) ? mouse.getRight() + margin : 0,
                visible(pad) ? pad.getLeft() - margin : root.getWidth());
        CustomButtonLayout.placeAdaptive(items, rowsLayout, x, y, dp(20));

        for (int i = 0; i < tools.size(); i++) position(tools.get(i), items[i]);
        for (int i = 0; i < keys.length; i++) {
            CustomButtonLayout item = items[tools.size() + i];
            // Free positions retain their own anchors, clearing only the tools
            // in their path, using the actual post-layout rectangles.
            if (item.side.isEmpty()) {
                int start = visible(fps) && item.left < fps.getRight() ? y.fpsEnd : y.start;
                for (int j = 0; j < tools.size(); j++) {
                    CustomButtonLayout tool = items[j];
                    if (item.left + item.scale * item.width > tool.left && item.left < tool.left + tool.scale * tool.width)
                        start = Math.max(start, (int)Math.ceil(tool.top + tool.h()));
                }
                item.reserveTop(start, y.end);
                if (!cutout.isEmpty() && item.intersects(cutout.left, cutout.top, cutout.right, cutout.bottom))
                    item.avoidFreeCutout(start, y.end, cutout.top, cutout.bottom);
            }
            GameKey key = keys[i];
            String bind = bindings[i];
            boolean pointer = bind.startsWith("MOUSE_") || bind.startsWith("WHEEL_");
            boolean sharedKey = (visible(keyboard) && !pointer) || (visible(mouse) && pointer)
                    || (visible(pad) && bind.length() == 1 && "WASD".contains(bind));
            boolean hide = item.scale <= 0 || sharedKey || covered(item, pad) || covered(item, mouse)
                    || covered(item, keyboard) || covered(item, fps);
            if (hide || key.getX() != item.left || key.getY() != item.top) key.release();
            position(key, item);
            key.setVisibility(hide ? View.INVISIBLE : View.VISIBLE);
        }
    }

    void releaseAll() {
        for (GameKey key : keys) key.release();
    }

    // Mirrored buttons may bind the same key. Only the final finger releases it.
    private final class Binding implements Runnable {
        private final XServer server;
        private final XKeycode key;
        private final Pointer.Button button;
        private final boolean wheel;
        private final int dx, dy;
        private long lastMove;
        private int fingers;

        Binding(XServer server, String name) {
            this.server = server;
            int x = 0, y = 0;
            switch (name) {
                case "MOUSE_LEFT": button = Pointer.Button.BUTTON_LEFT; break;
                case "MOUSE_MIDDLE": button = Pointer.Button.BUTTON_MIDDLE; break;
                case "MOUSE_RIGHT": button = Pointer.Button.BUTTON_RIGHT; break;
                case "MOUSE_X1": button = Pointer.Button.BUTTON_X1; break;
                case "MOUSE_X2": button = Pointer.Button.BUTTON_X2; break;
                case "WHEEL_UP": button = Pointer.Button.BUTTON_SCROLL_UP; break;
                case "WHEEL_DOWN": button = Pointer.Button.BUTTON_SCROLL_DOWN; break;
                case "WHEEL_LEFT": button = Pointer.Button.BUTTON_SCROLL_CLICK_LEFT; break;
                case "WHEEL_RIGHT": button = Pointer.Button.BUTTON_SCROLL_CLICK_RIGHT; break;
                case "MOUSE_MOVE_UP": button = null; y = -1; break;
                case "MOUSE_MOVE_DOWN": button = null; y = 1; break;
                case "MOUSE_MOVE_LEFT": button = null; x = -1; break;
                case "MOUSE_MOVE_RIGHT": button = null; x = 1; break;
                default: button = null;
            }
            dx = x;
            dy = y;
            key = button == null && x == 0 && y == 0 ? XKeycode.valueOf("KEY_" + name) : null;
            wheel = name.startsWith("WHEEL_");
        }

        void press() {
            if (wheel) {
                server.injectPointerButtonPress(button);
                server.injectPointerButtonRelease(button);
            } else if (fingers++ == 0) {
                if (key != null) server.injectKeyPress(key);
                else if (button != null) server.injectPointerButtonPress(button);
                else {
                    lastMove = SystemClock.uptimeMillis();
                    server.injectPointerMoveDelta(4 * dx, 4 * dy);
                    root.postOnAnimation(this);
                }
            }
        }

        @Override public void run() {
            if (fingers == 0) return;
            // Half a guest pixel per millisecond, independent of display refresh.
            long now = SystemClock.uptimeMillis();
            int pixels = (int)(Math.min(64, now - lastMove) / 2);
            if (pixels > 0) {
                lastMove = now - ((now - lastMove) & 1);
                server.injectPointerMoveDelta(pixels * dx, pixels * dy);
            }
            root.postOnAnimation(this);
        }

        void release() {
            if (wheel || --fingers != 0) return;
            if (key != null) server.injectKeyRelease(key);
            else if (button != null) server.injectPointerButtonRelease(button);
            else root.removeCallbacks(this);
        }
    }
}
