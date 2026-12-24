package com.pvzhe.hybrid;

import java.util.EnumSet;

/** Logical holds outlive a touch only if they started in sticky mode. */
final class MouseButtons {
    enum Key { UP, DOWN, LEFT, MIDDLE, RIGHT }
    interface Output { void change(Key key, boolean active); }

    private final Output output;
    private final EnumSet<Key> held = EnumSet.noneOf(Key.class);
    private final EnumSet<Key> latched = EnumSet.noneOf(Key.class);
    private boolean sticky;

    MouseButtons(Output output) { this.output = output; }

    boolean toggleSticky() {
        sticky = !sticky;
        if (!sticky) {
            for (Key key : latched.clone()) release(key);
        }
        return sticky;
    }

    void press(Key key) {
        if (latched.contains(key)) {
            release(key);
            return;
        }
        if (key == Key.UP) release(Key.DOWN);
        if (key == Key.DOWN) release(Key.UP);
        if (!held.add(key)) return;
        if (sticky) latched.add(key);
        output.change(key, true);
    }

    void lift(Key key) {
        if (!latched.contains(key)) release(key);
    }

    private void release(Key key) {
        latched.remove(key);
        if (held.remove(key)) output.change(key, false);
    }

    void reset() {
        sticky = false;
        for (Key key : held.clone()) release(key);
    }
}
