package com.pvzhe.hybrid;

import android.app.Activity;
import android.graphics.Bitmap;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.SystemClock;
import android.view.PixelCopy;
import android.view.Surface;
import android.view.SurfaceView;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.winlator.R;

/** Keep the branded loading screen above the guest until its surface contains a visible frame. */
public final class GameStartup {
    private final FrameLayout parent;
    private final SurfaceView game;
    private final View cover;
    private final StartupProgress progress;
    private final View reveal;
    private final Runnable tick = this::updateProgress;
    private long elapsedMs, resumedAt;
    private boolean frameReady;
    private final Runnable ready;
    private boolean mapped, resumed, closed;
    private volatile Handler reader;

    public GameStartup(Activity activity, FrameLayout parent, SurfaceView game, Runnable ready) {
        this.parent = parent;
        this.game = game;
        this.ready = ready;
        cover = activity.getLayoutInflater().inflate(R.layout.activity_boot, parent, false);
        BootActivity.bindBrand(activity, cover);
        cover.setClickable(true);
        cover.setElevation(12 * activity.getResources().getDisplayMetrics().density);
        ((TextView) cover.findViewById(R.id.boot_status)).setText(R.string.packaged_game_loading);
        progress = new StartupProgress(cover);
        progress.loading(0);
        // Manually revealing a black surface is not confirmation of a visible frame.
        reveal = cover.findViewById(R.id.boot_reveal);
        reveal.setOnClickListener(v -> ready.run());
        parent.addView(cover);
    }

    public void windowMapped() {
        mapped = true;
        startReader();
    }

    private void updateProgress() {
        if (!resumed || closed || frameReady) return;
        long activeMs = elapsedMs + SystemClock.elapsedRealtime() - resumedAt;
        progress.loading(activeMs);
        if (mapped && activeMs >= 15000) reveal.setVisibility(View.VISIBLE);
        cover.postDelayed(tick, activeMs < 30000 ? 100 : 500);
    }

    public void resume() {
        if (resumed || closed) return;
        resumed = true;
        resumedAt = SystemClock.elapsedRealtime();
        if (frameReady) {
            cover.post(ready);
            return;
        }
        updateProgress();
        startReader();
    }

    public void pause() {
        if (resumed) elapsedMs += SystemClock.elapsedRealtime() - resumedAt;
        resumed = false;
        cover.removeCallbacks(tick);
        cover.removeCallbacks(ready);
        Handler current = reader;
        reader = null;
        if (current != null) current.getLooper().quitSafely();
    }

    public void close() {
        if (closed) return;
        closed = true;
        pause();
        parent.removeView(cover);
    }

    private void startReader() {
        if (!mapped || !resumed || closed || reader != null) return;
        // Read only the game surface (not the loading screen) and never block the rendering thread.
        HandlerThread thread = new HandlerThread("game-first-frame");
        thread.start();
        Handler worker = new Handler(thread.getLooper());
        reader = worker;
        worker.post(new Runnable() {
            private final Bitmap sample = Bitmap.createBitmap(64, 36, Bitmap.Config.ARGB_8888);
            private final int[] pixels = new int[64 * 36];

            @Override public void run() {
                if (reader != worker) return;
                Surface surface = game.getHolder().getSurface();
                if (surface.isValid()) {
                    try {
                        PixelCopy.request(surface, sample, this::onCopy, worker);
                        return;
                    } catch (IllegalArgumentException ignored) {
                        // The surface can disappear between isValid and request during a rotation.
                    }
                }
                retry();
            }

            private void onCopy(int result) {
                if (reader != worker) return;
                if (result == PixelCopy.SUCCESS) {
                    sample.getPixels(pixels, 0, 64, 0, 0, 64, 36);
                    if (hasPicture(pixels)) {
                        cover.post(() -> {
                            if (reader != worker) return;
                            frameReady = true;
                            cover.removeCallbacks(tick);
                            progress.complete();
                            cover.postDelayed(ready, 150);
                        });
                        return;
                    }
                }
                retry();
            }

            private void retry() {
                if (reader == worker) worker.postDelayed(this, 300);
            }
        });
    }

    // A mouse cursor on the black Wine surface typically covers only one or two samples.
    static boolean hasPicture(int[] pixels) {
        int visible = 0;
        for (int color : pixels) {
            if ((color & 0x00e0e0e0) != 0 && ++visible >= 16) return true;
        }
        return false;
    }
}
