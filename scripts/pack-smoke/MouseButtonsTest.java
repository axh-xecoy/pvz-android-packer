package com.pvzhe.hybrid;

import static com.pvzhe.hybrid.MouseButtons.Key.*;

/** Assert emitted events, including duplicate and late touch releases. */
public final class MouseButtonsTest {
    public static void main(String[] args) {
        StringBuilder events = new StringBuilder();
        MouseButtons mouse = new MouseButtons((key, active) ->
                events.append(active ? "+" : "-").append(key));
        for (MouseButtons.Key key : MouseButtons.Key.values()) {
            mouse.press(key);
            mouse.lift(key);
            mouse.lift(key);
            assert events.toString().equals("+" + key + "-" + key) : events;
            events.setLength(0);

            assert mouse.toggleSticky();
            mouse.press(key);
            mouse.lift(key);
            assert events.toString().equals("+" + key) : events;
            mouse.press(key);
            mouse.lift(key);
            assert !mouse.toggleSticky();
            assert events.toString().equals("+" + key + "-" + key) : events;
            events.setLength(0);
        }

        // Existing touches must not become stuck when switching the mode.
        mouse.press(LEFT);
        assert mouse.toggleSticky();
        mouse.press(MIDDLE);
        mouse.lift(MIDDLE);
        mouse.press(RIGHT);
        mouse.press(UP);
        mouse.lift(UP);
        mouse.press(DOWN);
        mouse.lift(DOWN);
        assert events.toString().equals("+LEFT+MIDDLE+RIGHT+UP-UP+DOWN") : events;
        assert !mouse.toggleSticky();
        mouse.lift(LEFT);
        mouse.lift(RIGHT);
        assert events.toString().equals("+LEFT+MIDDLE+RIGHT+UP-UP+DOWN-DOWN-MIDDLE-RIGHT-LEFT") : events;

        events.setLength(0);
        assert mouse.toggleSticky();
        mouse.press(UP);
        mouse.press(LEFT);
        mouse.reset();
        mouse.reset();
        mouse.lift(LEFT);
        mouse.lift(UP);
        mouse.press(LEFT);
        mouse.lift(LEFT);
        assert events.toString().equals("+UP+LEFT-UP-LEFT+LEFT-LEFT") : events;
    }
}
