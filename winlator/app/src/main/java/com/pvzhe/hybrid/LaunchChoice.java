package com.pvzhe.hybrid;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.os.FileObserver;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.View;
import android.widget.TextView;

import com.winlator.R;

import java.io.File;
import java.io.IOException;
import java.io.RandomAccessFile;

/** UI-thread arbiter. The guest must wait for our reply before it can run exec. */
public final class LaunchChoice {
    private static final String FILES = "manage_files";
    private final Activity activity;
    private final View buttons;
    private final TextView status;
    private final boolean enabled;
    private final boolean recreated;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private FileObserver observer;
    private boolean closed;
    private volatile boolean selected;
    private Integer availableContainer;

    LaunchChoice(Activity activity, View root, Bundle state) {
        this.activity = activity;
        buttons = root.findViewById(R.id.boot_exports);
        enabled = activity.getResources().getBoolean(R.bool.pack_has_exports);
        recreated = state != null;
        status = root.findViewById(R.id.boot_status);
        if (!enabled) return;
        selected = state != null && state.getBoolean(FILES);
        if (selected) showSelection();
        else {
            buttons.setVisibility(View.VISIBLE);
            root.findViewById(R.id.boot_manage).setOnClickListener(v -> select());
        }
    }

    public void save(Bundle state) {
        state.putBoolean(FILES, selected);
    }

    public boolean filesSelected() {
        return selected;
    }

    // A graphics failure after deployment leaves no pending launch callback.
    void allowFileManagement(int containerId) {
        availableContainer = containerId;
    }

    void waitForDeployment() {
        availableContainer = null;
    }

    private void select() {
        if (closed || filesSelected()) return;
        selected = true;
        buttons.setVisibility(View.GONE);
        showSelection();
        if (availableContainer != null) open(availableContainer);
    }

    void showSelection() {
        status.setText("正在打开文件管理……");
    }

    public void open(int containerId) {
        close();
        Intent intent = new Intent(activity, ExportActivity.class);
        intent.putExtra("container_id", containerId);
        intent.putExtra("apk", activity.getApplicationInfo().sourceDir);
        activity.startActivity(intent);
        activity.finish();
    }

    // Called after clearing Wine's tmp folder and before spawning the guest.
    public synchronized String prepare(File tmp) throws IOException {
        if (!enabled) return null;
        if (closed) throw new IOException("启动已取消");
        if (recreated) {
            try {
                PackagedPayload.load(activity).ensureCExports(activity, activity.getIntent().getIntExtra("container_id", -1));
            } catch (org.json.JSONException e) {
                throw new IOException("无法读取开放目录配置", e);
            }
        }
        File channel = File.createTempFile("pack-choice-", ".tmp", tmp);
        observer = new FileObserver(channel.getAbsolutePath(), FileObserver.MODIFY) {
            @Override public void onEvent(int event, String path) {
                ui.post(() -> decide(channel));
            }
        };
        observer.startWatching();
        return "Z:\\tmp\\" + channel.getName();
    }

    private void decide(File channel) {
        if (closed || observer == null) return;
        observer.stopWatching();
        observer = null;
        buttons.setVisibility(View.GONE);
        closed = true;
        // Commit the hidden toolbar on the UI thread before granting permission.
        // A stopped surface may not receive a frame, so keep a bounded fallback.
        Runnable reply = new Runnable() {
            boolean sent;
            @Override public void run() {
                if (sent || activity.isFinishing() || activity.isDestroyed()) return;
                sent = true;
                try (RandomAccessFile out = new RandomAccessFile(channel, "rw")) {
                    if (out.read() != '?' || out.length() != 1) throw new IOException("启动请求无效");
                    out.write(filesSelected() ? 'F' : 'G');
                    Log.d("PVZHE", filesSelected() ? "launch choice: files" : "launch choice: game");
                } catch (IOException e) {
                    Log.e("PVZHE", "Cannot acknowledge launch", e);
                    activity.finishAndRemoveTask();
                }
            }
        };
        buttons.postOnAnimation(() -> ui.post(reply));
        ui.postDelayed(reply, 120);
    }

    public synchronized void close() {
        closed = true;
        if (observer != null) observer.stopWatching();
        observer = null;
        ui.removeCallbacksAndMessages(null);
        buttons.setVisibility(View.GONE);
    }
}
