package com.winlator.widget;

/** One touch owns a mouse gesture until the original finger lifts or the stream is cancelled. */
public abstract class MouseGesture {
    public enum Mode {
        DEFAULT, SCROLL, DRAG, FREE;

        public Mode next() {
            return values()[(ordinal() + 1) % values().length];
        }
    }

    // Wine may deliver a press with the right event coordinates while GetCursorPos
    // already points at a later move. Keep both ends observable to polling games.
    private static final int AIM_MS = 34, GRAB_MS = 34, DROP_MS = 24;
    private enum Drag { IDLE, AIMING, GRABBING, MOVING, DROPPING }
    private final Runnable advance = this::advanceDrag;
    private Drag drag = Drag.IDLE;
    private float latestX, latestY;
    private boolean moved;
    private final float step;
    private Mode mode = Mode.DEFAULT;
    private int finger = -1;
    private float wheelY;

    protected MouseGesture(float step) {
        this.step = step;
    }

    protected abstract void moveTo(float x, float y);
    protected abstract boolean pressLeft();
    protected abstract void releaseLeft();
    protected abstract void scroll(boolean up);
    protected abstract void schedule(Runnable action, int delayMs);
    protected abstract void unschedule(Runnable action);

    public Mode mode() { return mode; }

    void setMode(Mode mode) {
        cancel();
        this.mode = mode;
    }

    void down(int id, float x, float y) {
        cancel();
        if (mode == Mode.DEFAULT) return;
        finger = id;
        moveTo(x, y);
        wheelY = y;
        if (mode == Mode.DRAG) {
            latestX = x;
            latestY = y;
            moved = false;
            drag = Drag.AIMING;
            schedule(advance, AIM_MS);
        }
    }

    void move(int id, float x, float y) {
        if (id != finger || finger < 0) return;
        if (mode == Mode.DRAG) {
            if (latestX == x && latestY == y) return;
            latestX = x;
            latestY = y;
            moved = true;
            if (drag == Drag.MOVING) moveTo(x, y);
            return;
        }
        if (mode != Mode.SCROLL) {
            moveTo(x, y);
            return;
        }
        // Anchor the cursor on the list and preserve sub-step travel between events.
        int ticks = (int)((y - wheelY) / step);
        wheelY += ticks * step;
        for (int i = 0; i < Math.abs(ticks); i++) scroll(ticks > 0);
    }

    void up(int id, float x, float y) {
        if (id != finger || finger < 0) return;
        move(id, x, y);
        finger = -1;
        if (drag == Drag.MOVING) drop();
        // A short swipe may end before the press. Finish it in order at the
        // recorded endpoint. A system CANCEL, unlike UP, aborts it immediately.
    }

    private void advanceDrag() {
        switch (drag) {
            case AIMING:
                if (!pressLeft()) {
                    cancel();
                    return;
                }
                drag = Drag.GRABBING;
                schedule(advance, GRAB_MS);
                break;
            case GRABBING:
                drag = Drag.MOVING;
                if (moved) moveTo(latestX, latestY);
                if (finger < 0) drop();
                break;
            case DROPPING:
                cancel();
                break;
        }
    }

    private void drop() {
        drag = Drag.DROPPING;
        schedule(advance, DROP_MS);
    }

    void cancel() {
        finger = -1;
        if (drag == Drag.IDLE) return;
        unschedule(advance);
        boolean held = drag != Drag.AIMING;
        drag = Drag.IDLE;
        if (held) releaseLeft();
    }
}
