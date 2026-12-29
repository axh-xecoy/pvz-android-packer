package com.pvzhe.hybrid;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.WindowManager;
import android.widget.ProgressBar;
import android.widget.TextView;

import androidx.core.graphics.Insets;
import androidx.core.view.WindowInsetsCompat;

import com.winlator.R;
import com.winlator.XServerDisplayActivity;
import com.winlator.container.GraphicsDrivers;

import java.util.Random;

/**
 * 唯一入口：显示品牌页 → 自动部署 → 直接进游戏。
 * 部署完成前已选择目录时直接进入文件管理，不创建 Wine 会话。
 */
public class BootActivity extends Activity implements Provisioner.Progress {

    private static final String PREFS = "pvzhe";
    static final String EXTRA_LOADING_TIP = "loading_tip";
    private static final String KEY_ATTEMPT = "attempt";

    private final Handler ui = new Handler(Looper.getMainLooper());
    private TextView statusView;
    private ProgressBar progressView;
    private StartupProgress startupProgress;
    private String loadingTip;
    private boolean started;
    private boolean packaged;
    private LaunchChoice choice;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (!isTaskRoot() && Intent.ACTION_MAIN.equals(getIntent().getAction())) {
            finish();
            return;
        }
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        setContentView(R.layout.activity_boot);
        statusView = findViewById(R.id.boot_status);
        progressView = findViewById(R.id.boot_progress);

        packaged = GameProfile.isPackagedBuild(this);
        if (packaged) {
            View root = getWindow().getDecorView();
            if (savedInstanceState != null) {
                loadingTip = savedInstanceState.getString(EXTRA_LOADING_TIP);
            } else {
                // Sample a slot, not a distinct string. Repeated entries carry more weight.
                String[] tips = getResources().getStringArray(R.array.pack_loading_tips);
                if (tips.length > 0) loadingTip = tips[new Random().nextInt(tips.length)];
            }
            bindBrand(this, root, loadingTip);
            startupProgress = new StartupProgress(root);
            choice = new LaunchChoice(this, root, savedInstanceState);
        }
        if (packaged || !requestStoragePermission()) start();
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putString(EXTRA_LOADING_TIP, loadingTip);
        if (choice != null) choice.save(state);
    }

    static void bindBrand(Activity activity, View screen, String loadingTip) {
        if (loadingTip != null) {
            TextView tip = screen.findViewById(R.id.boot_tip);
            tip.setText(loadingTip);
            tip.setVisibility(View.VISIBLE);
        }
        android.widget.ImageView icon = screen.findViewById(R.id.boot_icon);
        icon.setImageDrawable(activity.getApplicationInfo().loadIcon(activity.getPackageManager()));
        icon.setVisibility(View.VISIBLE);
        TextView title = screen.findViewById(R.id.boot_title);
        title.setText(activity.getApplicationInfo().loadLabel(activity.getPackageManager()));
        View credit = screen.findViewById(R.id.boot_credit);
        credit.setVisibility(View.VISIBLE);
        credit.setOnApplyWindowInsetsListener((view, insets) -> {
            // The game drawer consumes system bars before dispatching to the cover.
            android.view.WindowInsets root = view.getRootWindowInsets();
            Insets safe = WindowInsetsCompat.toWindowInsetsCompat(root != null ? root : insets, view)
                    .getInsets(WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.navigationBars());
            view.setPadding(safe.left, safe.top, safe.right, 0);
            return insets;
        });
        TextView subtitle = screen.findViewById(R.id.boot_subtitle);
        try {
            subtitle.setText(activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0).versionName);
        } catch (PackageManager.NameNotFoundException ignored) {
            subtitle.setVisibility(View.GONE);
        }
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
        started = true;
        if (choice != null) choice.waitForDeployment();
        if (loadingTip != null) findViewById(R.id.boot_tip).setVisibility(View.VISIBLE);
        if (packaged) startupProgress.prepare(0);

        final int attempt = getSharedPreferences(PREFS, MODE_PRIVATE).getInt(KEY_ATTEMPT, 0);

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

    @Override
    public void onProgress(String message, int percent) {
        ui.post(() -> {
            if (choice != null && choice.filesSelected()) choice.showSelection();
            else if (packaged && percent >= 100) statusView.setText(R.string.packaged_game_loading);
            else statusView.setText(message);
            if (packaged) startupProgress.prepare(percent);
            else {
                progressView.setIndeterminate(percent >= 100);
                if (percent < 100) progressView.setProgress(percent);
            }
        });
    }

    private void launch(Provisioner.Result result, GameProfile profile) {
        if (isFinishing() || isDestroyed()) return;
        if (choice != null && choice.filesSelected()) {
            choice.open(result.containerId);
            return;
        }
        // Finish deployment before reporting driver errors so a retry cannot
        // reinstall the game and file management remains available.
        if (result.backend.error != null) {
            if (choice != null) choice.allowFileManagement(result.containerId);
            fail(new IllegalStateException(result.backend.error));
            return;
        }
        if (choice != null) choice.close();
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
            intent.putExtra("optimized_classic", profile.packagedPayload.optimizedClassic);
            intent.putExtra("gles_scene", profile.packagedPayload.glesScene);
            intent.putExtra("legacy_d3d7", profile.packagedPayload.legacyD3D7);
            if (result.backend != Dx11Switch.Backend.CLASSIC) {
                intent.putExtra("packaged_dx11_driver", result.backend == Dx11Switch.Backend.TURNIP
                        ? GraphicsDrivers.TURNIP : GraphicsDrivers.VORTEK);
            }
            intent.putExtra("cmp_box64", profile.packagedPayload.cmpBox64);
            intent.putExtra("controls_json", profile.packagedPayload.controlsJson);
            intent.putExtra(EXTRA_LOADING_TIP, loadingTip);
            intent.putExtra("packaged_exe_dos", result.packagedExeDos);
            intent.putExtra("packaged_cwd_dos", result.packagedCwdDos);
        }
        if (isFinishing() || isDestroyed()) return;
        startActivity(intent);
        // The display owns the task now. Only pre-launch failures offer a retry.
        finish();
    }

    private void fail(Throwable t) {
        findViewById(R.id.boot_tip).setVisibility(View.GONE);
        if (packaged) startupProgress.hide();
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
