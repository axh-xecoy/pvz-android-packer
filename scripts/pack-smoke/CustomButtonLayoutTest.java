package com.pvzhe.hybrid;

import com.winlator.renderer.ViewTransformation;

public final class CustomButtonLayoutTest {
    private static void testBarSpacing() {
        ViewTransformation viewport = new ViewTransformation();
        for (int[] device : new int[][]{{2388, 1080, 144, 18, 60}, {2800, 1272, 168, 21, 70}}) {
            int w = device[0], h = device[1], size = device[2], edge = device[3], cap = device[4];
            viewport.update(w, h, 1080, 600);
            int l = viewport.viewOffsetX, r = w - viewport.viewWidth - l;
            CustomButtonLayout left = new CustomButtonLayout("left", 0, 0, size, size);
            CustomButtonLayout free = new CustomButtonLayout("", 0, 1, size, size);
            CustomButtonLayout right = new CustomButtonLayout("right-bottom", 0, 0, size, size);
            CustomButtonLayout[] all = CustomButtonLayout.withTools(1, size,
                    new CustomButtonLayout[]{left, free, right});
            CustomButtonLayout.place(all, edge, edge, w - edge, h - edge, edge);
            for (CustomButtonLayout item : all) item.alignInBar(w, l, r, cap);
            assert left.left + size / 2f == l / 2f;
            assert right.left + size / 2f == w - r / 2f;
            assert all[0].left == right.left && free.left == edge;
            assert left.left == (w == 2388 ? 39 : 43.5f);

            // Re-layout after a viewport change, with one narrow and one very wide bar.
            CustomButtonLayout.place(all, edge, edge, w - edge, h - edge, edge);
            for (CustomButtonLayout item : all) item.alignInBar(w, size + 2 * edge, 600, cap);
            assert left.left == edge;
            assert w - right.left - size + size / 12 == cap && right.left == all[0].left;
            CustomButtonLayout.place(all, edge, edge, w - edge, h - edge, edge);
            for (CustomButtonLayout item : all) item.alignInBar(w, 0, 0, cap);
            assert left.left == edge && right.left == w - edge - size;
        }
        // A 24 dp circle has 12 dp transparent padding. Respect the visible
        // 20 dp cap, and never move outward through a larger system inset.
        CustomButtonLayout small = new CustomButtonLayout("left-top", 0, 0, 48, 48, 12);
        CustomButtonLayout wide = new CustomButtonLayout("left-bottom", 0, 0, 84, 48, 4);
        CustomButtonLayout[] keys = {small, wide};
        CustomButtonLayout.place(keys, 6, 6, 794, 354, 0);
        for (CustomButtonLayout item : keys) item.alignInBar(800, 80, 80, 20);
        assert small.left == 8 && wide.left == 6;
        CustomButtonLayout.place(keys, 30, 6, 770, 354, 0);
        small.alignInBar(800, 200, 200, 20);
        assert small.left == 30;
    }

    public static void main(String[] args) {
        testBarSpacing();
        CustomButtonLayout[] keys = new CustomButtonLayout[9];
        for (int i = 0; i < 7; i++) keys[i] = new CustomButtonLayout("left", 0, 0, 48, 48);
        CustomButtonLayout rect = keys[7] = new CustomButtonLayout("", 1, 1, 84, 48);
        CustomButtonLayout right = keys[8] = new CustomButtonLayout("right", 0, 0, 64, 64);
        CustomButtonLayout.place(keys, 24, 6, 790, 354, 0);
        for (int i = 0; i < 7; i++) {
            assert keys[i].scale == 1 && keys[i].left == 24;
            assert keys[i].top == 12 + i * 48;
        }
        assert rect.left == 706 && rect.top == 306;
        assert right.left == 726 && right.top == 148;
        assert !keys[3].intersects(20, 212, 216, 340);
        assert keys[4].intersects(20, 212, 216, 340);

        // Cutout moved, reduced height and FPS reserve. Overlap without shrinking or clipping.
        CustomButtonLayout.place(keys, 6, 6, 755, 300, 38);
        for (int i = 0; i < 7; i++) {
            assert keys[i].scale == 1 && keys[i].left == 6;
            assert Math.abs(keys[i].top - (38 + i * 214f / 6)) < .001f;
        }
        assert keys[6].top + 48 == 300;
        assert rect.left == 671 && rect.top == 252;

        // Six 48dp targets at 3x density. The cutout is 90px deep, but only
        // 60px high. Keep both side margins at 18px, even after a rotation.
        for (boolean left : new boolean[]{true, false}) {
            String side = left ? "left" : "right";
            int l = 18, r = 2370;
            CustomButtonLayout[] six = new CustomButtonLayout[6];
            for (int i = 0; i < six.length; i++) six[i] = new CustomButtonLayout(side, 0, 0, 144, 144);
            CustomButtonLayout.place(six, l, 18, r, 1062, 0);
            CustomButtonLayout.avoidCutout(six, side, 18, 1062, 510, 570);
            for (int i = 0; i < six.length; i++) {
                assert six[i].scale == 1 && six[i].left == (left ? 18 : 2226);
                assert six[i].top == 78 + i * 144 + (i < 3 ? 0 : 60);
            }
            for (float y : new float[]{0, .5f, 1}) {
                CustomButtonLayout free = new CustomButtonLayout("", left ? 0 : 1, y, 144, 144);
                CustomButtonLayout.place(new CustomButtonLayout[]{free}, l, 18, r, 1062, 0);
                free.avoidFreeCutout(18, 1062, 510, 570);
                assert free.left == (left ? 18 : 2226);
                assert free.top == (y == .5f ? 570 : 18 + 900 * y);
                if (y == .5f) {
                    free.avoidFreeCutout(18, 1062, 580, 640);
                    assert free.top == 436;
                }
            }
        }
        // Equal room above and below. Move the middle target down,
        // overlapping the lower targets rather than shifting the column inward.
        CustomButtonLayout.place(keys, 6, 6, 790, 354, 0);
        CustomButtonLayout.avoidCutout(keys, "left", 6, 354, 170, 190);
        assert keys[3].top == 190 && keys[4].top < keys[3].top + 48;
        for (int i = 0; i < 7; i++) {
            assert keys[i].left == 6 && keys[i].scale == 1;
            assert keys[i].top >= 6 && keys[i].top + 48 <= 354;
        }

        // Interleaved configuration, distinct origins, top-to-bottom order in
        // each group, space for the FPS counter and the toolbar.
        CustomButtonLayout[] mixed = {
            new CustomButtonLayout("right-bottom", 0, 0, 48, 48),
            new CustomButtonLayout("left", 0, 0, 48, 48),
            new CustomButtonLayout("right-top", 0, 0, 48, 48),
            new CustomButtonLayout("left-bottom", 0, 0, 48, 48),
            new CustomButtonLayout("left-top", 0, 0, 48, 48),
            new CustomButtonLayout("right-bottom", 0, 0, 48, 48),
            new CustomButtonLayout("", .5f, .5f, 48, 48)
        };
        CustomButtonLayout[] combined = CustomButtonLayout.withTools(4, 48, mixed);
        CustomButtonLayout.place(combined, 6, 6, 794, 354, 30);
        for (int i = 0; i < 4; i++) assert combined[i].top == 6 + 48 * i;
        assert mixed[0].top == 258 && mixed[0].left == 746 && mixed[5].top == 306;
        assert mixed[2].top == 198 && mixed[2].left == 746;
        assert mixed[4].top == 30 && mixed[1].top == 168 && mixed[3].top == 306;
        assert mixed[6].top == 156 && mixed[6].left == 376;
        CustomButtonLayout.place(combined, 6, 6, 794, 318, 30);
        assert mixed[2].scale == 1 && mixed[0].scale == 1;
        for (int i = 0; i < 4; i++) assert combined[i].top == 6 + 44 * i;
        assert mixed[2].top == 182 && mixed[0].top == 226 && mixed[5].top == 270;
        // A top-aligned column skips the cutout without shifting its first item.
        CustomButtonLayout.place(combined, 6, 6, 794, 390, 30);
        CustomButtonLayout.avoidCutout(combined, "right", 6, 390, 298, 322);
        assert mixed[2].left == 746 && mixed[2].top == 198;
        assert mixed[0].top == 250 && mixed[5].top == 342;

        // Free positioning spans the available area even at the edges.
        // A right-hand toolbar changes the available space, never the x anchor.
        for (int n = 0; n <= 20; n++) {
            CustomButtonLayout free = new CustomButtonLayout("", 1, n / 20f, 72, 48);
            CustomButtonLayout.place(new CustomButtonLayout[]{free}, 6, 6, 794, 354, 0);
            free.reserveTop(198, 354);
            free.avoidFreeCutout(198, 354, 270, 282);
            assert free.left == 722 && free.scale == 1;
            assert free.top >= 198 && free.top + free.h() <= 354;
            assert free.top + free.h() <= 270 || free.top >= 282;
        }

        // Regression: the four toolbar buttons used to reserve 576px. With
        // eight buttons the entire column should have the same 900/7px pitch.
        CustomButtonLayout[] custom = {
            new CustomButtonLayout("right-top", 0, 0, 144, 144),
            new CustomButtonLayout("right-top", 0, 0, 144, 144),
            new CustomButtonLayout("right-bottom", 0, 0, 144, 144),
            new CustomButtonLayout("right-bottom", 0, 0, 144, 144)
        };
        for (int enabled = 0; enabled <= 4; enabled++) {
            CustomButtonLayout[] all = CustomButtonLayout.withTools(enabled, 144, custom);
            CustomButtonLayout.place(all, 18, 18, 2370, 1062, 0);
            for (int i = 0; i < all.length; i++) {
                assert all[i].left == 2226 && all[i].scale == 1;
                if (enabled == 4) assert Math.abs(all[i].top - (18 + 900f * i / 7)) < .001f;
                else if (i < enabled + 2) assert all[i].top == 18 + i * 144;
                else assert all[i].top == 1062 - (all.length - i) * 144;
            }
            if (enabled == 4) {
                CustomButtonLayout.avoidCutout(all, "right", 18, 1062, 510, 570);
                for (int i = 0; i < 8; i++) {
                    assert all[i].scale == 1 && all[i].left == 2226;
                    assert all[i].top == (i < 4 ? 18 : 570) + i % 4 * 116;
                }
            }
        }

        // Dense, mixed-size targets. Exercise all camera heights on both edges.
        for (String side : new String[]{"left", "right"}) {
            for (int n = 1; n <= 32; n++) {
                CustomButtonLayout[] dense = new CustomButtonLayout[n];
                for (int i = 0; i < n; i++)
                    dense[i] = new CustomButtonLayout(side, 0, 0, 48, 48 + (i * 23) % 64);
                for (int cut = 0; cut <= 360; cut += 3) {
                    CustomButtonLayout.place(dense, 6, 6, 794, 354, 0);
                    CustomButtonLayout.avoidCutout(dense, side, 6, 354, cut, cut + 26);
                    float prev = 0;
                    for (CustomButtonLayout item : dense) {
                        assert item.left == (side.equals("left") ? 6 : 746);
                        assert item.scale == 1;
                        assert item.top >= 5.999f && item.top + item.h() <= 354.001f;
                        assert item.top + item.h() <= cut + .001f || item.top >= cut + 25.999f;
                        float center = item.top + item.h() / 2;
                        assert center >= prev - .001f;
                        prev = center;
                    }
                }
            }
        }
    }
}
