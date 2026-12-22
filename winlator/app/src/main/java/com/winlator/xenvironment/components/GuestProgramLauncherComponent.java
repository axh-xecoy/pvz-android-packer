package com.winlator.xenvironment.components;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Process;

import androidx.preference.PreferenceManager;

import com.winlator.box64.Box64Preset;
import com.winlator.box64.Box64PresetManager;
import com.winlator.core.Callback;
import com.winlator.core.DefaultVersion;
import com.winlator.core.EnvVars;
import com.winlator.core.FileUtils;
import com.winlator.core.GeneralComponents;
import com.winlator.core.LocaleHelper;
import com.winlator.core.ProcessHelper;
import com.winlator.widget.LogView;
import com.winlator.xconnector.UnixSocketConfig;
import com.winlator.xenvironment.EnvironmentComponent;
import com.winlator.xenvironment.RootFS;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.util.HashMap;
import java.util.List;

public class GuestProgramLauncherComponent extends EnvironmentComponent {
    private String guestExecutable;
    private boolean cmpBox64;

    public void setCmpBox64(boolean enabled) {
        cmpBox64 = enabled;
    }
    private static int pid = -1;
    private static long generation;
    private EnvVars envVars;
    private String box64Preset = Box64Preset.CONSERVATIVE;
    private Callback<Integer> terminationCallback;
    private static final Object lock = new Object();
    private final HashMap<Integer, Long> suspended = new HashMap<>();

    @Override
    public void start() {
        synchronized (lock) {
            stop();
            extractBox64File();
            copyDefaultBox64RCFile();
            pid = execGuestProgram(++generation);
            if (pid < 0 && com.pvzhe.hybrid.GameProfile.isPackagedBuild(environment.getContext())) {
                throw new IllegalStateException("Could not start guest launcher");
            }
        }
    }

    @Override
    public void stop() {
        synchronized (lock) {
            suspended.clear();
            if (pid != -1) {
                generation++;
                Process.killProcess(pid);
                pid = -1;
            }
        }
    }

    public Callback<Integer> getTerminationCallback() {
        return terminationCallback;
    }

    public void setTerminationCallback(Callback<Integer> terminationCallback) {
        this.terminationCallback = terminationCallback;
    }

    public String getGuestExecutable() {
        return guestExecutable;
    }

    public void setGuestExecutable(String guestExecutable) {
        this.guestExecutable = guestExecutable;
    }

    public EnvVars getEnvVars() {
        return envVars;
    }

    public void setEnvVars(EnvVars envVars) {
        this.envVars = envVars;
    }

    public String getBox64Preset() {
        return box64Preset;
    }

    public void setBox64Preset(String box64Preset) {
        this.box64Preset = box64Preset;
    }

    private int execGuestProgram(long session) {
        RootFS rootFS = environment.getRootFS();
        File rootDir = rootFS.getRootDir();

        EnvVars envVars = new EnvVars();
        addBox64EnvVars(envVars);
        LocaleHelper.setEnvVars(envVars);

        envVars.put("HOME", rootDir+RootFS.HOME_PATH);
        envVars.put("USER", RootFS.USER);
        envVars.put("TMPDIR", rootDir+"/tmp");
        envVars.put("DISPLAY", ":0");
        envVars.put("PATH", rootDir+rootFS.getWinePath()+"/bin:"+rootDir+"/usr/local/bin:"+rootDir+"/usr/bin");
        envVars.put("LD_LIBRARY_PATH", rootFS.getLibDir().getPath());
        envVars.put("BOX64_LD_LIBRARY_PATH", rootDir+"/lib/x86_64-linux-gnu");
        envVars.put("ANDROID_SYSVSHM_SERVER", rootDir+UnixSocketConfig.SYSVSHM_SERVER_PATH);

        if (this.envVars != null) envVars.putAll(this.envVars);

        // 显式告诉 wine 它自己的位置：包名改动后 argv[0] 不再是 wine，
        // wine 会因此找不到 loader（"could not exec the wine loader"）。
        String wineBinDir = rootDir + rootFS.getWinePath() + "/bin";
        envVars.put("WINELOADER", wineBinDir + "/wine");
        envVars.put("WINESERVER", wineBinDir + "/wineserver");
        envVars.put("WINEDLLPATH", rootDir + rootFS.getWinePath() + "/lib/wine");

        File shmDir = new File(rootDir, "/tmp/shm");
        if (!shmDir.isDirectory()) shmDir.mkdirs();

        // 开发/调优用：/sdcard/PvZHE/env.txt 里每行 KEY=VALUE 会覆盖上面所有设置。
        // 有了它，调 box64 参数、临时开 box64 profiler 都不用重新打包 APK。
        if (!com.pvzhe.hybrid.GameProfile.isPackagedBuild(environment.getContext())) {
            applyEnvOverrideFile(envVars);
        }

        // 正常情况下 Provisioner 已把 box64 的 PT_INTERP 改写到当前包路径，可直接 exec。
        // 若补丁没打上（例如 rootfs 不完整），退回用 rootfs loader 显式拉起。
        File box64File = new File(rootDir, "/usr/local/bin/box64");
        if (cmpBox64) {
            File dir = new File(environment.getContext().getFilesDir(), com.pvzhe.hybrid.GameProfile.CMP_DIRECTORY);
            box64File = new File(dir, "box64");
            if (!box64File.isFile() || !box64File.canExecute()) throw new IllegalStateException("Missing Box64 CMP");
            envVars.put("PATH", dir.getAbsolutePath() + ":" + envVars.get("PATH"));
            envVars.put("BOX64_DYNAREC_SEP", "1");
        }
        File loaderFile = new File(rootDir, "/ld.so");
        String command = box64File.getPath() + " " + guestExecutable;
        // The separate relocation test APK already has a package-specific PT_INTERP.
        // Do not mask missing relocation by executing a legacy fallback loader.
        if (!com.winlator.BuildConfig.EXPERIMENTAL_RUNTIME && !loaderFile.exists()) {
            File fallbackLoader = new File(rootDir, "/lib/ld-linux-aarch64.so.1");
            if (fallbackLoader.isFile()) {
                command = fallbackLoader.getPath() + " " + box64File.getPath() + " " + guestExecutable;
            }
        }

        return ProcessHelper.exec(command, envVars, rootDir, (status) -> {
            synchronized (lock) {
                if (session != generation) return;
                pid = -1;
            }
            if (terminationCallback != null) terminationCallback.call(status);
        });
    }

    /**
     * 读取 /sdcard/PvZHE/env.txt（每行 KEY=VALUE，# 开头为注释）并写入 guest 环境。
     * 纯粹为了方便调参：改完不重启 App 也不用重新打包，下次启动游戏即生效。
     */
    private static void applyEnvOverrideFile(EnvVars envVars) {
        File file = new File(android.os.Environment.getExternalStorageDirectory(), "PvZHE/env.txt");
        if (!file.isFile()) return;
        try (BufferedReader reader = new BufferedReader(new FileReader(file))) {
            String line;
            while ((line = reader.readLine()) != null) {
                line = line.trim();
                if (line.isEmpty() || line.startsWith("#")) continue;
                int eq = line.indexOf('=');
                if (eq <= 0) continue;
                envVars.put(line.substring(0, eq).trim(), line.substring(eq + 1).trim());
            }
        }
        catch (Throwable ignored) {}
    }

    private void extractBox64File() {        Context context = environment.getContext();
        SharedPreferences preferences = PreferenceManager.getDefaultSharedPreferences(context);
        String box64Version = preferences.getString("box64_version", DefaultVersion.BOX64);
        String currentBox64Version = preferences.getString("current_box64_version", "");

        if (!box64Version.equals(currentBox64Version)) {
            GeneralComponents.extractFile(GeneralComponents.Type.BOX64, context, box64Version, DefaultVersion.BOX64);
            preferences.edit().putString("current_box64_version", box64Version).apply();
        }
    }

    private void copyDefaultBox64RCFile() {
        Context context = environment.getContext();
        RootFS rootFS = environment.getRootFS();
        FileUtils.copy(context, "box64/default.box64rc", new File(rootFS.getRootDir(), "/etc/config.box64rc"));
    }

    private void addBox64EnvVars(EnvVars envVars) {
        Context context = environment.getContext();
        RootFS rootFS = environment.getRootFS();
        SharedPreferences preferences = PreferenceManager.getDefaultSharedPreferences(context);
        int box64Logs = preferences.getInt("box64_logs", 0);
        boolean saveToFile = preferences.getBoolean("save_logs_to_file", false);

        envVars.put("BOX64_NOBANNER", box64Logs >= 1 ? "0" : "1");
        envVars.put("BOX64_DYNAREC", "1");
        envVars.put("BOX64_UNITYPLAYER", "0");
        envVars.put("BOX64_DYNACACHE", "0");

        if (box64Logs >= 1) {
            envVars.put("BOX64_LOG", "1");
            envVars.put("BOX64_DYNAREC_MISSING", "1");

            if (box64Logs == 2) {
                envVars.put("BOX64_SHOWSEGV", "1");
                envVars.put("BOX64_DLSYM_ERROR", "1");
                envVars.put("BOX64_TRACE_FILE", "stderr");

                if (saveToFile) {
                    File parent = (new File(preferences.getString("log_file", LogView.getLogFile().getPath()))).getParentFile();
                    if (parent != null && parent.isDirectory()) {
                        File traceDir = new File(parent, "trace");
                        if (!traceDir.isDirectory()) traceDir.mkdirs();
                        FileUtils.clear(traceDir);

                        envVars.put("BOX64_TRACE_FILE", traceDir+"/box64-%pid.txt");
                    }
                }
            }
        }

        envVars.putAll(Box64PresetManager.getEnvVars(context, box64Preset));

        File box64RCFile = new File(rootFS.getRootDir(), "/etc/config.box64rc");
        envVars.put("BOX64_RCFILE", box64RCFile.getPath());
    }

    @Override
    public void onPause() {
        synchronized (lock) {
            if (pid != -1) {
                List<ProcessHelper.PStat> processes = ProcessHelper.getChildProcesses();
                for (int i = processes.size()-1; i >= 0; i--) {
                    ProcessHelper.PStat process = processes.get(i);
                    if (process.guestProcess && process.state != ProcessHelper.PState.STOPPED) {
                        suspended.put(process.pid, process.startTicks);
                        ProcessHelper.suspendProcess(process.pid);
                    }
                }
            }
        }
    }

    @Override
    public void onResume() {
        synchronized (lock) {
            if (pid != -1) {
                List<ProcessHelper.PStat> processes = ProcessHelper.getChildProcesses();
                for (int i = 0; i < processes.size(); i++) {
                    ProcessHelper.PStat process = processes.get(i);
                    // A pending SIGSTOP can still show R/S/D during a fast return or OEM thaw.
                    // SIGCONT cancels it. Match the birth time so a reused PID isn't resumed.
                    Long ticks = suspended.remove(process.pid);
                    if (process.guestProcess && (ticks != null ? ticks == process.startTicks
                            : process.state == ProcessHelper.PState.STOPPED)) {
                        ProcessHelper.resumeProcess(process.pid);
                    }
                }
            }
        }
    }
}