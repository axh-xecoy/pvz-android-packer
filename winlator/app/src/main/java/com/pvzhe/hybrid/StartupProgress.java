package com.pvzhe.hybrid;

import android.view.View;
import android.widget.ProgressBar;
import android.widget.TextView;

import com.winlator.R;

/** One scale across file preparation, waiting for the window and the final animation. */
final class StartupProgress {
    private static final int PREPARED = 250;
    private static final int FULL = 1000;
    private final ProgressBar bar;
    private final TextView label;
    private int lastPercent = -1;

    StartupProgress(View root) {
        bar = root.findViewById(R.id.boot_progress);
        label = root.findViewById(R.id.boot_percent);
        bar.setMax(FULL);
    }

    void prepare(int percent) {
        show(Math.max(bar.getProgress(), Math.min(100, percent) * PREPARED / 100));
    }

    // At 15 s ~78%, at 30 s ~89%, at 60 s ~96%. Only a visible game frame can finish.
    static int estimate(long elapsedMs) {
        double scale = 1.0 + Math.max(0L, elapsedMs) / 18000.0;
        return Math.min(990, (int) (FULL - (FULL - PREPARED) / (scale * scale)));
    }

    void loading(long elapsedMs) {
        show(estimate(elapsedMs));
    }

    int current() {
        return bar.getProgress();
    }

    void finish(int from, float fraction) {
        // Animate text and bar together. A second ProgressBar animation would trail the label.
        float smooth = fraction * fraction * (3f - 2f * fraction);
        int value = fraction >= 1f ? FULL : Math.min(FULL - 1, from + Math.round((FULL - from) * smooth));
        show(value, false);
    }

    private void show(int value) {
        show(value, lastPercent >= 0);
    }

    private void show(int value, boolean animate) {
        if (bar.getProgress() != value) bar.setProgress(value, animate);
        int percent = value / 10;
        if (percent != lastPercent) {
            lastPercent = percent;
            label.setText(percent + "%");
            label.setVisibility(View.VISIBLE);
        }
    }

    void hide() {
        label.setVisibility(View.GONE);
        lastPercent = -1;
        bar.setProgress(0);
    }
}
