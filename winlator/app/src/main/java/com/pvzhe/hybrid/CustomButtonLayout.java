package com.pvzhe.hybrid;

/** Screen-space geometry, independent of Wine's desktop resolution and aspect ratio. */
final class CustomButtonLayout {
    final String side;
    private final int anchor, visualInset;
    final int width, height;
    private final float x, y;
    float left, top, scale;

    CustomButtonLayout(String side, float x, float y, int width, int height) {
        this(side, x, y, width, height, Math.round(width / 12f)); // 4 dp on a 48 dp tool
    }

    CustomButtonLayout(String side, float x, float y, int width, int height, int visualInset) {
        int dash = side.indexOf('-');
        this.side = dash < 0 ? side : side.substring(0, dash);
        anchor = dash < 0 ? 0 : side.endsWith("-top") ? -1 : 1;
        this.x = x;
        this.y = y;
        this.width = width;
        this.height = height;
        this.visualInset = visualInset;
    }

    float h() {
        return height * scale;
    }

    // The visible button and its larger hit target have the same center.
    // Cap the gap to the visible edge, preserving any required system inset.
    void alignInBar(int screenWidth, int leftBar, int rightBar, int maxGap) {
        if (side.isEmpty() || scale <= 0) return;
        boolean onLeft = side.equals("left");
        float hitWidth = width * scale;
        float gap = ((onLeft ? leftBar : rightBar) - hitWidth) * .5f;
        gap = Math.min(gap, maxGap - visualInset * scale);
        left = onLeft ? Math.max(left, gap) : Math.min(left, screenWidth - hitWidth - gap);
    }

    private void fit(int w, int h) {
        // A single oversized target is the only reason to change its size.
        scale = Math.max(0f, Math.min(1f, Math.min((float)w / width, (float)h / height)));
    }

    // Toolbar buttons precede the author's right-top group in the same column.
    static CustomButtonLayout[] withTools(int count, int size, CustomButtonLayout[] custom) {
        CustomButtonLayout[] all = new CustomButtonLayout[count + custom.length];
        for (int i = 0; i < count; i++) all[i] = new CustomButtonLayout("right-top", 0, 0, size, size);
        System.arraycopy(custom, 0, all, count, custom.length);
        return all;
    }

    static void place(CustomButtonLayout[] items, int left, int top, int right, int bottom, int leftStart) {
        for (CustomButtonLayout item : items) {
            if (!item.side.isEmpty()) continue;
            item.fit(right - left, bottom - top);
            item.left = left + item.x * (right - left - item.scale * item.width);
            item.top = top + item.y * (bottom - top - item.h());
        }
        stack(items, "left", left, right, Math.max(top, leftStart), bottom);
        stack(items, "right", left, right, top, bottom);
    }

    private static int collect(CustomButtonLayout[] items, String side, CustomButtonLayout[] column) {
        int count = 0;
        for (int a = -1; a <= 1; a++) {
            for (CustomButtonLayout item : items) {
                if (item.anchor == a && side.equals(item.side)) column[count++] = item;
            }
        }
        return count;
    }

    private static void stack(CustomButtonLayout[] items, String side, int left, int right, int top, int bottom) {
        CustomButtonLayout[] column = new CustomButtonLayout[items.length];
        int count = collect(items, side, column);
        if (count == 0) return;
        float total = 0;
        for (int i = 0; i < count; i++) {
            CustomButtonLayout item = column[i];
            item.fit(right - left, bottom - top);
            item.left = side.equals("left") ? left : right - item.scale * item.width;
            total += item.h();
        }
        if (compress(column, 0, count, top, bottom, total)) return;
        float slack = bottom - top - total;
        float y = top;
        for (int i = 0; i < count; i++) {
            CustomButtonLayout item = column[i];
            item.top = y + (item.anchor + 1) * slack * .5f;
            y += item.h();
        }
    }

    // Contract the distances between centers, not the targets. At maximum
    // overlap they all share the tallest target's center, even with mixed sizes.
    private static boolean compress(CustomButtonLayout[] column, int from, int to,
                                    int top, int bottom, float total) {
        int space = Math.max(0, bottom - top);
        if (from >= to || total <= space) return false;
        float tallest = 0;
        total = 0;
        for (int i = from; i < to; i++) {
            CustomButtonLayout item = column[i];
            if (item.h() > space) item.scale = (float)space / item.height;
            tallest = Math.max(tallest, item.h());
            total += item.h();
        }
        float factor = total <= tallest ? 0 : Math.max(0, (space - tallest) / (total - tallest));
        float before = 0;
        for (int i = from; i < to; i++) {
            CustomButtonLayout item = column[i];
            item.top = top + factor * before + (1 - factor) * (tallest - item.h()) * .5f;
            before += item.h();
        }
        return true;
    }

    void reserveTop(int start, int bottom) {
        if (top >= start) return;
        top = start;
        if (h() > bottom - start) scale = (float)Math.max(0, bottom - start) / height;
    }

    // The hit rectangle stays on its original horizontal anchor. A tie goes down.
    void avoidFreeCutout(int top, int bottom, int gapTop, int gapBottom) {
        if (!side.isEmpty() || this.top >= gapBottom || this.top + h() <= gapTop) return;
        int above = gapTop - top, below = bottom - gapBottom;
        int room = Math.max(0, Math.max(above, below));
        if (h() > room) scale = (float)room / height;
        this.top = above > below ? gapTop - h() : gapBottom;
    }

    static void avoidCutout(CustomButtonLayout[] items, String side, int top, int bottom,
                            int gapTop, int gapBottom) {
        if (gapTop >= bottom || gapBottom <= top) return;
        CustomButtonLayout[] column = new CustomButtonLayout[items.length];
        int count = collect(items, side, column);
        int first = 0, last = count;
        float upper = 0, lower = 0;
        while (first < last && column[first].top + column[first].h() <= gapTop)
            upper += column[first++].h();
        while (first < last && column[last - 1].top >= gapBottom)
            lower += column[--last].h();
        if (first == last) return;

        // Move the highest or lowest affected key into the roomier interval.
        // Account for siblings already on that side and keep their visual order.
        int above = Math.max(0, gapTop - top), below = Math.max(0, bottom - gapBottom);
        while (first < last) {
            boolean up = above - upper > below - lower;
            if (up && column[first].h() > above && below > above) up = false;
            if (!up && column[last - 1].h() > below && above > below) up = true;
            if (up) upper += column[first++].h();
            else lower += column[--last].h();
        }
        if (!compress(column, 0, first, top, gapTop, upper)) {
            float limit = gapTop;
            for (int i = first - 1; i >= 0; i--) {
                CustomButtonLayout item = column[i];
                limit = item.top = Math.min(item.top, limit - item.h());
            }
        }
        if (!compress(column, first, count, gapBottom, bottom, lower)) {
            float limit = gapBottom;
            for (int i = first; i < count; i++) {
                CustomButtonLayout item = column[i];
                item.top = Math.max(item.top, limit);
                limit = item.top + item.h();
            }
        }
    }

    boolean intersects(int l, int t, int r, int b) {
        return left < r && top < b && left + scale * width > l && top + h() > t;
    }
}
