package com.pvzhe.hybrid;

import android.content.Context;
import android.graphics.drawable.GradientDrawable;
import android.widget.LinearLayout;

import com.winlator.xserver.XKeycode;
import com.winlator.xserver.XServer;

import static com.winlator.xserver.XKeycode.*;

/** Send key events to the guest directly, without opening an Android input connection. */
final class GameKeyboard extends LinearLayout {
    private final XServer server;

    GameKeyboard(Context context, XServer server) {
        super(context);
        this.server = server;
        setOrientation(VERTICAL);
        setMotionEventSplittingEnabled(true);
        setClickable(true); // Gaps between keys must not click through into the game.
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(0xe810151e);
        bg.setCornerRadius(dp(10));
        setBackground(bg);
        int inset = dp(4);
        setPadding(inset, inset, inset, inset);

        row(KEY_ESC, KEY_F1, KEY_F2, KEY_F3, KEY_F4, KEY_F5, KEY_F6, KEY_F7, KEY_F8,
                KEY_F9, KEY_F10, KEY_F11, KEY_F12, KEY_DEL);
        row(KEY_GRAVE, KEY_1, KEY_2, KEY_3, KEY_4, KEY_5, KEY_6, KEY_7, KEY_8, KEY_9, KEY_0,
                KEY_MINUS, KEY_EQUAL, KEY_BKSP);
        row(KEY_TAB, KEY_Q, KEY_W, KEY_E, KEY_R, KEY_T, KEY_Y, KEY_U, KEY_I, KEY_O, KEY_P,
                KEY_BRACKET_LEFT, KEY_BRACKET_RIGHT, KEY_BACKSLASH);
        row(KEY_CAPS_LOCK, KEY_A, KEY_S, KEY_D, KEY_F, KEY_G, KEY_H, KEY_J, KEY_K, KEY_L,
                KEY_SEMICOLON, KEY_APOSTROPHE, KEY_ENTER);
        row(KEY_SHIFT_L, KEY_Z, KEY_X, KEY_C, KEY_V, KEY_B, KEY_N, KEY_M, KEY_COMMA,
                KEY_PERIOD, KEY_SLASH, KEY_UP, KEY_SHIFT_R);
        row(KEY_CTRL_L, KEY_ALT_L, KEY_SPACE, KEY_HOME, KEY_END, KEY_PRIOR, KEY_NEXT,
                KEY_LEFT, KEY_DOWN, KEY_RIGHT);
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void row(XKeycode... codes) {
        LinearLayout row = new LinearLayout(getContext());
        row.setMotionEventSplittingEnabled(true);
        int gap = dp(2);
        for (XKeycode code : codes) {
            String name = label(code);
            float width = code == KEY_SPACE ? 5 : name.length() >= 4 ? 1.6f : 1;
            LayoutParams lp = new LayoutParams(0, LayoutParams.MATCH_PARENT, width);
            lp.setMargins(gap, gap, gap, gap);
            row.addView(new GameKey(getContext(), server, code, name, false), lp);
        }
        addView(row, new LayoutParams(LayoutParams.MATCH_PARENT, dp(35)));
    }

    private static String label(XKeycode key) {
        switch (key) {
            case KEY_ESC: return "Esc";
            case KEY_DEL: return "Del";
            case KEY_GRAVE: return "`";
            case KEY_MINUS: return "-";
            case KEY_EQUAL: return "=";
            case KEY_BKSP: return "⌫";
            case KEY_TAB: return "Tab";
            case KEY_BRACKET_LEFT: return "[";
            case KEY_BRACKET_RIGHT: return "]";
            case KEY_BACKSLASH: return "\\";
            case KEY_CAPS_LOCK: return "Caps";
            case KEY_SEMICOLON: return ";";
            case KEY_APOSTROPHE: return "'";
            case KEY_ENTER: return "Enter";
            case KEY_SHIFT_L:
            case KEY_SHIFT_R: return "Shift";
            case KEY_COMMA: return ",";
            case KEY_PERIOD: return ".";
            case KEY_SLASH: return "/";
            case KEY_CTRL_L: return "Ctrl";
            case KEY_ALT_L: return "Alt";
            case KEY_SPACE: return "Space";
            case KEY_HOME: return "Home";
            case KEY_END: return "End";
            case KEY_PRIOR: return "PgUp";
            case KEY_NEXT: return "PgDn";
            case KEY_LEFT: return "←";
            case KEY_UP: return "↑";
            case KEY_DOWN: return "↓";
            case KEY_RIGHT: return "→";
            default: return key.name().substring(4); // KEY_A, KEY_1, KEY_F1 ...
        }
    }

    void releaseAll() {
        for (int i = 0; i < getChildCount(); ++i) {
            LinearLayout row = (LinearLayout) getChildAt(i);
            for (int j = 0; j < row.getChildCount(); ++j) ((GameKey) row.getChildAt(j)).release();
        }
    }
}
