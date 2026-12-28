package com.winlator.widget;

import static com.winlator.widget.MouseGesture.Mode.*;

public final class MouseGestureTest extends MouseGesture {
    private final StringBuilder events = new StringBuilder();
    private boolean available = true;
    private Runnable pending;

    private MouseGestureTest() { super(32); }
    private boolean repositioned = true;
    protected boolean moveTo(float x, float y) {
        events.append((int)x).append(',').append((int)y).append(' ');
        return repositioned;
    }
    protected boolean pressLeft() {
        if (available) events.append("press ");
        return available;
    }
    protected void releaseLeft() { events.append("release "); }
    protected void scroll(boolean up) { events.append(up ? "up " : "down "); }
    protected void schedule(Runnable action, int delayMs) {
        assert pending == null && delayMs > 0;
        pending = action;
    }
    protected void unschedule(Runnable action) {
        if (pending == action) pending = null;
    }
    private void step(String expected) {
        assert pending != null;
        Runnable action = pending;
        pending = null;
        action.run();
        expect(expected);
    }
    private void expect(String expected) {
        assert events.toString().trim().equals(expected) : events;
        events.setLength(0);
    }

    public static void main(String[] args) {
        MouseGestureTest m = new MouseGestureTest();
        assert m.mode() == DEFAULT && DEFAULT.next() == SCROLL
                && SCROLL.next() == FREE && FREE.next() == DEFAULT;
        // No toolbar interaction is needed to drag on first launch.
        m.down(0, 12, 16);
        m.expect("12,16");
        m.step("press");
        m.step("");
        m.move(0, 20, 24);
        m.up(0, 30, 40);
        m.expect("20,24 30,40");
        m.step("release");
        m.setMode(SCROLL);
        m.down(7, 10, 100);
        m.move(7, 22, 82);
        m.move(7, 45, 33);
        m.up(7, 45, 70);
        m.expect("10,100 down down up");
        m.down(1, 20, 30);
        m.up(1, 20, 32);
        m.expect("20,30");

        m.setMode(DEFAULT);
        m.down(3, 10, 30);
        m.move(3, 20, 40);
        m.expect("10,30");
        m.step("press");
        m.move(3, 22, 42);
        m.up(4, 90, 90);
        m.expect("");
        m.step("22,42");
        m.move(3, 26, 46);
        m.up(3, 30, 50);
        m.expect("26,46 30,50");
        m.step("release");
        m.cancel();
        m.expect("");

        // Even a swipe that ends before the first callback has four distinct phases.
        m.down(2, 11, 12);
        m.up(2, 98, 99);
        m.expect("11,12");
        m.step("press");
        m.step("98,99");
        m.step("release");
        m.down(2, 11, 12);
        m.up(2, 11, 12);
        m.expect("11,12");
        m.step("press");
        m.step("release");
        assert m.pending == null;

        // Repeating a tap on the same page arrow needs only the press interval.
        m.repositioned = false;
        m.down(2, 11, 12);
        m.up(2, 11, 12);
        m.expect("11,12 press");
        m.step("release");
        assert m.pending == null;
        m.down(2, 11, 12);
        m.up(2, 50, 62);
        m.expect("11,12 press");
        m.step("50,62");
        m.step("release");
        m.repositioned = true;

        m.down(1, 100, 200);
        m.expect("100,200");
        m.step("press");
        m.setMode(FREE);
        assert m.pending == null;
        m.up(1, 130, 200);
        m.down(5, 30, 100);
        m.up(5, 40, 110);
        m.expect("release 30,100 40,110");

        m.setMode(DEFAULT);
        m.down(4, 9, 9);
        m.cancel();
        m.move(4, 8, 8);
        m.up(4, 7, 7);
        m.expect("9,9");
        assert m.pending == null;
        m.down(4, 9, 9);
        m.expect("9,9");
        m.step("press");
        m.step("");
        m.up(4, 7, 7);
        m.cancel();
        m.cancel();
        m.expect("7,7 release");
        assert m.pending == null;
        m.available = false; // A physical mouse already owns the left button.
        m.down(4, 1, 2);
        m.expect("1,2");
        m.step("");
        m.up(4, 5, 6);
        m.expect("");
        assert m.pending == null;
    }
}
