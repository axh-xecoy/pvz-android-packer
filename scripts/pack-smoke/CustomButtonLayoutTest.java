package com.pvzhe.hybrid;

import com.winlator.renderer.ViewTransformation;
import com.pvzhe.hybrid.CustomButtonLayout.Axis;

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

    private static void testAdaptiveLayout() {
        // Run the same objects through viewport changes. At 2x density the
        // 48 dp targets need 12 + 48 px of black bar to reach their centers.
        CustomButtonLayout[] custom = new CustomButtonLayout[7];
        for (int i = 0; i < 6; ++i) custom[i] = new CustomButtonLayout("left", 0, 0, 96, 96);
        custom[6] = new CustomButtonLayout("", .25f, .75f, 168, 180);
        CustomButtonLayout[] all = CustomButtonLayout.withTools(4, 96, custom);
        CustomButtonLayout[] rows = CustomButtonLayout.rows(all);
        ViewTransformation v = new ViewTransformation();
        for (int[] test : new int[][]{
                {2048, 1536, 1080, 600, 1}, {2048, 1536, 800, 600, 0},
                {2560, 1600, 1080, 600, 1}, {2160, 1496, 1080, 600, 1},
                {2400, 1080, 1080, 600, 0},
                {2160, 1320, 1080, 600, 1}, {2160, 1319, 1080, 600, 0},
                {2160, 1318, 1080, 600, 0}, {2048, 1536, 1080, 600, 1}}) {
            int w = test[0], h = test[1];
            v.update(w, h, test[2], test[3]);
            Axis x = new Axis(w, 12, 12, v.viewOffsetX, w - v.viewOffsetX - v.viewWidth, 0, 0, 0);
            Axis y = new Axis(h, 12, 12, h - v.viewOffsetY - v.viewHeight, v.viewOffsetY, 0, 0, 0);
            CustomButtonLayout.placeAdaptive(all, rows, x, y, 40);
            for (CustomButtonLayout item : all) assert item.scale == 1;
            assert custom[6].left == 12 + .25f * (w - 24 - 168);
            assert custom[6].top == 12 + .75f * (h - 24 - 180);
            if (test[4] == 1) {
                for (int i = 0; i < 4; ++i) {
                    assert all[i].left == w - 12 - (4 - i) * 96;
                    assert all[i].top == all[0].top && all[i].top + 48 <= y.firstBar;
                }
                for (int i = 0; i < 6; ++i) {
                    assert custom[i].left == 12 + 96 * i;
                    assert custom[i].top == custom[0].top && custom[i].top + 48 >= h - y.lastBar;
                }
                // Both edges use the same 10–20 dp visible gap. 74 dp
                // of letterbox space centers the 40 dp ring with 17 dp gaps.
                int visibleGap = w == 2048 ? 40 : h == 1496 ? 34 : 20;
                assert all[0].top + 8 == visibleGap;
                assert h - custom[0].top - 96 + 8 == visibleGap;
            } else {
                for (int i = 0; i < 4; ++i) assert all[i].top == 12 + 96 * i;
                assert custom[0].top == (h - 576) / 2f;
            }
        }

        // Four corners, FPS reserve, non-square key, camera in the toolbar.
        CustomButtonLayout[] mixed = {
            new CustomButtonLayout("right-top", 0, 0, 84, 48, 4, 12),
            new CustomButtonLayout("left-top", 0, 0, 48, 48),
            new CustomButtonLayout("left-bottom", 0, 0, 48, 48),
            new CustomButtonLayout("right-bottom", 0, 0, 48, 48),
            new CustomButtonLayout("right", 0, 0, 48, 48)
        };
        all = CustomButtonLayout.withTools(4, 48, mixed);
        rows = CustomButtonLayout.rows(all);
        Axis x = new Axis(800, 6, 6, 0, 0, 70, 584, 610);
        Axis y = new Axis(600, 6, 6, 90, 90, 32, 0, 48);
        CustomButtonLayout.placeAdaptive(all, rows, x, y, 20);
        assert mixed[0].left == 710 && mixed[0].top == 8;
        assert mixed[1].left == 70 && mixed[1].top == 16;
        assert mixed[2].left == 6 && mixed[2].top == 536;
        assert mixed[3].left == 698 && mixed[4].left == 746;
        for (int i = 0; i < 4; i++) {
            assert all[i].top == 16 && !all[i].intersects(584, 0, 610, 48);
            if (i > 0) assert all[i].left >= all[i-1].left + 48;
        }
        x.reservePanels(216, 584);
        CustomButtonLayout.placeAdaptive(all, rows, x, y, 20);
        assert mixed[2].left == 216 && mixed[3].left == 488 && mixed[4].left == 536;
        assert mixed[0].left == 710 && mixed[1].left == 70;
        x.reservePanels(216, 320);
        CustomButtonLayout.placeAdaptive(all, rows, x, y, 20);
        assert mixed[2].left == 216 && mixed[3].left == 244 && mixed[4].left == 272;
        assert mixed[2].scale == 1 && mixed[3].scale == 1 && mixed[4].scale == 1;
        // Changing the bottom system inset reduces usable room.
        CustomButtonLayout.placeAdaptive(all, rows, x, new Axis(600, 6, 20, 40, 40, 32, 0, 0), 20);
        assert all[1].top == 54 && mixed[0].left == 710;

        // Opposite ends of a crowded row share compression without scaling.
        x = new Axis(300, 6, 6, 0, 0, 10, 0, 0);
        CustomButtonLayout.placeAdaptive(all, rows, x, y, 20);
        // The narrower leading key moves toward the widest key's center.
        assert mixed[1].left > 10 && mixed[1].left < 28 && mixed[0].left == 210;
        for (int i = 0; i < 4; ++i) {
            assert all[i].scale == 1 && all[i].left >= 10 && all[i].left + 48 <= 294;
            if (i > 0) assert all[i].left > all[i-1].left && all[i].left < all[i-1].left + 48;
        }
    }

    private static void testTabletCutouts() {
        // 16:10 tablet at 2x density. A 68px camera is local to its bounds,
        // not a 68px inset across the whole 88px bar.
        CustomButtonLayout[] custom = new CustomButtonLayout[6];
        for (int i = 0; i < custom.length; i++)
            custom[i] = new CustomButtonLayout("left", 0, 0, 96, 96);
        CustomButtonLayout[] all = CustomButtonLayout.withTools(4, 96, custom);
        CustomButtonLayout[] rows = CustomButtonLayout.rows(all);
        for (boolean top : new boolean[]{true, false}) {
            int t = top ? 0 : 1532;
            for (int l = 0; l <= 2560 - 72; l += 4) {
                Axis x = new Axis(2560, 12, 12, 0, 0, 0, l, l + 72);
                Axis y = new Axis(1600, 12, 12, 89, 88, 0, t, t + 68);
                CustomButtonLayout.placeAdaptive(all, rows, x, y, 40);
                for (int i = 0; i < all.length; i++) {
                    CustomButtonLayout key = all[i];
                    assert key.scale == 1 && key.top == (i < 4 ? 12 : 1492);
                    assert key.left >= 12 && key.left + 96 <= 2548;
                    assert !key.intersects(l, t, l + 72, t + 68);
                    if (i != 0 && i != 4) assert key.left >= all[i - 1].left + 96;
                }
                if (!top || l + 72 <= 2164) assert all[0].left == 2164;
                if (top || l >= 588) assert custom[0].left == 12;
            }
        }
    }

    public static void main(String[] args) {
        testBarSpacing();
        testAdaptiveLayout();
        testTabletCutouts();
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
