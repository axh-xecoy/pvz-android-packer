package com.pvzhe.hybrid;

import android.app.ActivityManager;
import android.app.ApplicationExitInfo;
import android.content.Context;
import android.os.Build;
import android.util.Log;

import java.nio.charset.StandardCharsets;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

/** Android keeps this short marker with the process exit record, even after a SIGKILL. */
public final class GameSession {
    private static final String TAG = "GameSession";
    private static final AtomicBoolean checked = new AtomicBoolean();
    private static boolean marked;

    private GameSession() {}

    public static void markBackground(Context context, boolean promoted) {
        if (Build.VERSION.SDK_INT < 30 || marked) return;
        String state = "game-bg/" + (promoted ? "fgs/" : "none/") + System.currentTimeMillis();
        marked = setState(context, state.getBytes(StandardCharsets.US_ASCII));
    }

    public static void clearBackground(Context context) {
        if (marked && setState(context, null)) marked = false;
    }

    private static boolean setState(Context context, byte[] data) {
        try {
            context.getSystemService(ActivityManager.class).setProcessStateSummary(data);
            return true;
        } catch (RuntimeException ignored) {
            // Rate limited on some systems. Diagnostics must never interrupt game lifecycle.
            return false;
        }
    }

    /** Run on the existing environment worker once launch has been dispatched. */
    public static void logLastExit(Context context) {
        if (Build.VERSION.SDK_INT < 30 || !checked.compareAndSet(false, true)) return;
        try {
            ActivityManager am = context.getSystemService(ActivityManager.class);
            for (ApplicationExitInfo exit : am.getHistoricalProcessExitReasons(context.getPackageName(), 0, 16)) {
                if (!context.getApplicationInfo().processName.equals(exit.getProcessName())) continue;
                logBackgroundExit(exit);
                break;
            }
        } catch (RuntimeException ignored) {
            // Exit history is optional.
        }
    }

    private static void logBackgroundExit(ApplicationExitInfo exit) {
        byte[] state = exit.getProcessStateSummary();
        if (state == null || System.currentTimeMillis() - exit.getTimestamp() > TimeUnit.DAYS.toMillis(1)) return;
        String marker = new String(state, StandardCharsets.US_ASCII);
        if (!marker.startsWith("game-bg/")) return;
        long seconds = (exit.getTimestamp() - Long.parseLong(marker.substring(marker.lastIndexOf('/') + 1))) / 1000;
        if (seconds < 0) return;
        int reason = exit.getReason();
        Log.i(TAG, "Previous background exit: " + seconds + "s, fgs=" + marker.startsWith("game-bg/fgs/")
                + ", reason=" + reason + ", status=" + exit.getStatus() + ", importance=" + exit.getImportance());
    }
}
