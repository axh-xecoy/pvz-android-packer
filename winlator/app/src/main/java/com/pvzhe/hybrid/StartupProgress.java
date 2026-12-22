package com.pvzhe.hybrid;

import android.view.View;
import android.widget.ProgressBar;
import android.widget.TextView;

import com.winlator.R;

/** One scale across file preparation and the wait for the first visible game frame. */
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

    // At 15 s ~78%, at 30 s ~89%, at 60 s ~96%. Only a real frame can finish.
    static int estimate(long elapsedMs) {
        double scale = 1.0 + Math.max(0L, elapsedMs) / 18000.0;
        return Math.min(990, (int) (FULL - (FULL - PREPARED) / (scale * scale)));
    }

    void loading(long elapsedMs) {
        show(estimate(elapsedMs));
    }

    void complete() {
        show(FULL);
    }

    private void show(int value) {
        if (bar.getProgress() != value) bar.setProgress(value, lastPercent >= 0);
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
