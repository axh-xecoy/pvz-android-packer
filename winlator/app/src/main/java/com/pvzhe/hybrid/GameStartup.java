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

import java.nio.charset.StandardCharsets;

/** Wait for a visible frame, then smoothly finish the foreground loading animation. */
public final class GameStartup {
    private static final long FINISH_MS = 500;
    private static final long HOLD_MS = 100;
    private final FrameLayout parent;
    private final SurfaceView game;
    private final View cover;
    private final StartupProgress progress;
    public final LaunchChoice choice;
    private final Runnable firstFrame, ready;
    private volatile Handler reader;
    private final Runnable tick = this::updateProgress;
    private long elapsedMs, resumedAt;
    private long finishAt = -1, fullAt = -1;
    private int finishFrom;
    private boolean mapped, resumed, closed;

    public GameStartup(Activity activity, FrameLayout parent, SurfaceView game,
                       Runnable firstFrame, Runnable ready, android.os.Bundle state) {
        this.parent = parent;
        this.game = game;
        this.firstFrame = firstFrame;
        this.ready = ready;
        cover = activity.getLayoutInflater().inflate(R.layout.activity_boot, parent, false);
        BootActivity.bindBrand(activity, cover, activity.getIntent().getStringExtra(BootActivity.EXTRA_LOADING_TIP));
        cover.setClickable(true);
        cover.setElevation(12 * activity.getResources().getDisplayMetrics().density);
        ((TextView) cover.findViewById(R.id.boot_status)).setText(R.string.packaged_game_loading);
        progress = new StartupProgress(cover);
        progress.loading(0);
        parent.addView(cover);
        choice = new LaunchChoice(activity, cover, state);
    }

    // Wine uses the executable basename as the first WM_CLASS string. X11 STRING
    // is decoded as Latin-1 by Winlator even when Wine supplied UTF-8 bytes.
    public static boolean matchesWindow(String exeDos, String windowClass) {
        if (exeDos == null || windowClass.isEmpty()) return false;
        String name = exeDos.substring(exeDos.lastIndexOf('\\') + 1);
        if (name.equalsIgnoreCase(windowClass)) return true;
        String decoded = new String(windowClass.getBytes(StandardCharsets.ISO_8859_1), StandardCharsets.UTF_8);
        return name.equalsIgnoreCase(decoded);
    }

    private long activeTime() {
        return elapsedMs + (resumed ? SystemClock.uptimeMillis() - resumedAt : 0);
    }

    public void windowMapped() {
        mapped = true;
        startReader();
    }

    private void beginFinish() {
        if (closed || finishAt >= 0) return;
        stopReader();
        firstFrame.run();
        finishFrom = progress.current();
        finishAt = activeTime();
        cover.removeCallbacks(tick);
        if (resumed) cover.postOnAnimation(tick);
    }

    private void updateProgress() {
        if (!resumed || closed) return;
        long now = activeTime();
        if (finishAt < 0) {
            progress.loading(now);
            cover.postDelayed(tick, now < 30000 ? 100 : 500);
        } else if (fullAt < 0) {
            float fraction = Math.min(1f, (float) (now - finishAt) / FINISH_MS);
            progress.finish(finishFrom, fraction);
            if (fraction == 1f) fullAt = now;
            cover.postOnAnimation(tick);
        } else if (now - fullAt < HOLD_MS) {
            cover.postDelayed(tick, HOLD_MS - (now - fullAt));
        } else {
            ready.run();
        }
    }

    public void resume() {
        if (resumed || closed) return;
        resumed = true;
        resumedAt = SystemClock.uptimeMillis();
        updateProgress();
        startReader();
    }

    public void pause() {
        elapsedMs = activeTime();
        resumed = false;
        cover.removeCallbacks(tick);
        stopReader();
    }

    private void stopReader() {
        Handler current = reader;
        reader = null;
        if (current != null) current.getLooper().quitSafely();
    }

    public void close() {
        if (closed) return;
        closed = true;
        choice.close();
        pause();
        parent.removeView(cover);
    }

    private void startReader() {
        if (!mapped || !resumed || closed || finishAt >= 0 || reader != null) return;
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
                            if (reader == worker) beginFinish();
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
