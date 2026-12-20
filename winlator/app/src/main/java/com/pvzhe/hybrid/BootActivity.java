package com.pvzhe.hybrid;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.WindowManager;
import android.widget.ProgressBar;
import android.widget.TextView;

import com.winlator.R;
import com.winlator.XServerDisplayActivity;

/**
 * 唯一入口：显示品牌页 → 自动部署 → 直接进游戏。
 * 用户全程看不到容器列表、设置页、文件管理器。
 */
public class BootActivity extends Activity implements Provisioner.Progress {

    private static final String PREFS = "pvzhe";
    private static final String KEY_ATTEMPT = "attempt";
    private static final String KEY_LAST_LAUNCH_AT = "last_launch_at";
    private static final String KEY_RAPID_COUNT = "rapid_count";
    private static final String KEY_PACK_APK_UPDATE = "pack_apk_update";
    private static final long RAPID_WINDOW_MS = 90_000L;
    private static final int MAX_RAPID_LAUNCHES = 3;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private TextView statusView;
    private ProgressBar progressView;
    private boolean started;
    private boolean launched;
    private boolean waitingForRetry;
    private boolean packaged;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        setContentView(R.layout.activity_boot);
        statusView = findViewById(R.id.boot_status);
        progressView = findViewById(R.id.boot_progress);

        packaged = GameProfile.isPackagedBuild(this);
        if (packaged) {
            TextView title = findViewById(R.id.boot_title);
            title.setText(getApplicationInfo().loadLabel(getPackageManager()));
            TextView subtitle = findViewById(R.id.boot_subtitle);
            try {
                subtitle.setText(getPackageManager().getPackageInfo(getPackageName(), 0).versionName);
            } catch (PackageManager.NameNotFoundException ignored) {
                subtitle.setVisibility(View.GONE);
            }
        }
        if (packaged && savedInstanceState != null && savedInstanceState.getBoolean("launched")) {
            launched = true;
        } else if (packaged || !requestStoragePermission()) start();
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        out.putBoolean("launched", launched || waitingForRetry);
    }

    private boolean requestStoragePermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M
                && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE)
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE}, 1);
            return true;
        }
        return false;
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        start();
    }

    private void start() {
        if (started) return;

        // 崩溃循环闸门：如果短时间内被反复拉起（进程崩溃后系统会重建 Activity），
        // 就不许再自动进游戏，停在提示页等用户点。否则用户看到的就是「反复退出重进」。
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        long now = System.currentTimeMillis();
        long lastLaunchAt = prefs.getLong(KEY_LAST_LAUNCH_AT, 0);
        long updateTime = 0;
        if (packaged) {
            try {
                updateTime = getPackageManager().getPackageInfo(getPackageName(), 0).lastUpdateTime;
            } catch (PackageManager.NameNotFoundException ignored) {}
            if (updateTime != 0 && updateTime != prefs.getLong(KEY_PACK_APK_UPDATE, 0)) lastLaunchAt = 0;
        }
        int rapidCount = now - lastLaunchAt < RAPID_WINDOW_MS ? prefs.getInt(KEY_RAPID_COUNT, 0) + 1 : 0;

        if (rapidCount >= MAX_RAPID_LAUNCHES) {
            showCrashLoop(rapidCount);
            return;
        }

        SharedPreferences.Editor launchState = prefs.edit()
                .putLong(KEY_LAST_LAUNCH_AT, now)
                .putInt(KEY_RAPID_COUNT, rapidCount);
        if (updateTime != 0) launchState.putLong(KEY_PACK_APK_UPDATE, updateTime);
        launchState.apply();

        started = true;

        final int attempt = prefs.getInt(KEY_ATTEMPT, 0);

        new Thread(() -> {
            try {
                GameProfile profile = GameProfile.load(this, attempt);
                Provisioner.Result result = Provisioner.ensure(this, profile, this);
                ui.post(() -> launch(result, profile));
            } catch (Throwable t) {
                ui.post(() -> fail(t));
            }
        }, "pvzhe-boot").start();
    }

    /** 连续 N 次快速失败后停手，给出可读的原因而不是继续崩 */
    private void showCrashLoop(int count) {
        if (progressView != null) progressView.setVisibility(View.INVISIBLE);
        statusView.setText("游戏连续启动失败 " + count + " 次，已停止自动重试\n"
                + (packaged ? "可以点这里再试一次" : "可以点这里再试一次；如果仍然失败，把 /sdcard/PvZHE/probe.txt 发出来"));
        statusView.setOnClickListener(v -> {
            statusView.setOnClickListener(null);
            getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                    .putInt(KEY_RAPID_COUNT, 0)
                    .putLong(KEY_LAST_LAUNCH_AT, 0)
                    .apply();
            if (progressView != null) progressView.setVisibility(View.VISIBLE);
            statusView.setText("正在重试…");
            started = false;
            start();
        });
    }

    @Override
    public void onProgress(String message, int percent) {
        ui.post(() -> {
            statusView.setText(message);
            progressView.setProgress(percent);
        });
    }

    private void launch(Provisioner.Result result, GameProfile profile) {
        Intent intent = new Intent(this, XServerDisplayActivity.class);
        // Android can recreate the display activity directly after killing a
        // background process. The original intent survives, static fields do not.
        intent.putExtra("present_flip_auto", profile.autoPresentFlip);
        intent.putExtra("present_flip_invert", profile.presentFlipInvert);
        intent.putExtra("container_id", result.containerId);
        intent.putExtra("exec_path", result.execPath);
        if (packaged) {
            intent.putExtra("packaged_apk", getApplicationInfo().sourceDir);
            intent.putExtra("classic_gladio", profile.packagedPayload.classicTuning);
            intent.putExtra("controls_text_input", profile.packagedPayload.textInput);
            intent.putExtra("controls_wasd", profile.packagedPayload.wasd);
            intent.putExtra("controls_fps", profile.packagedPayload.fps);
            intent.putExtra("packaged_exe_dos", result.packagedExeDos);
            intent.putExtra("packaged_cwd_dos", result.packagedCwdDos);
        }
        launched = true;
        startActivity(intent);
        // 不 finish：游戏异常退出时回到这里，由 onResume 判断是否要提示重试，
        // 避免「启动失败 → 被拉起 → 再失败」的无限循环。
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (launched && statusView != null) {
            // 从游戏界面退回来 = 启动失败或用户退出
            launched = false;
            waitingForRetry = true;
            progressView.setVisibility(View.INVISIBLE);
            statusView.setText("游戏已退出\n点击重新启动");
            statusView.setOnClickListener(v -> {
                statusView.setOnClickListener(null);
                waitingForRetry = false;
                progressView.setVisibility(View.VISIBLE);
                statusView.setText("正在启动…");
                if (packaged) {
                    // Recreate process-wide native renderer state only on explicit retry.
                    com.winlator.core.AppUtils.restartApplication(this);
                    return;
                }
                started = false;
                start();
            });
        }
    }

    private void fail(Throwable t) {
        String message = t.getMessage();
        statusView.setText("启动失败：" + (message != null ? message : t.getClass().getSimpleName())
                + "\n点击重试");
        progressView.setVisibility(View.INVISIBLE);
        statusView.setOnClickListener(v -> {
            statusView.setOnClickListener(null);
            progressView.setVisibility(View.VISIBLE);
            statusView.setText("正在重试…");
            started = false;
            start();
        });
    }
}
