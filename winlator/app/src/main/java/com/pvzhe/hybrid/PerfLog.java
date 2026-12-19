package com.pvzhe.hybrid;

import android.system.Os;
import android.system.OsConstants;
import android.util.Log;

import com.winlator.renderer.GLRenderer;
import com.winlator.xserver.extensions.GLXExtension;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.FileReader;
import java.io.IOException;
import java.nio.charset.StandardCharsets;

/**
 * 1 Hz 性能采样。
 *
 * 为什么要在设备上自己采样：这套栈的时间既不在游戏里也不在系统 profiling 里，
 * 而是分散在 box64（x86 翻译）、wined3d（D3D→GL）、gladio（GL 请求环）、
 * 我们的 X server/GL 服务端、以及最终合成上屏。只有每秒一行、把每一段的
 * 真实耗时都打出来，才能判断该优化哪一段，而不是靠猜。
 *
 * 输出：/sdcard/PvZHE/perf.txt（每次启动覆盖）
 */
public class PerfLog {
    private static final String TAG = "PVZHE";
    private static final String OUT_PATH = "/sdcard/PvZHE/perf.txt";
    private static volatile boolean running;
    private static Thread thread;
    private static volatile FileOutputStream out;

    public static void start(final boolean enabled) {
        if (!enabled || running) return;
        running = true;

        try {
            File f = new File(OUT_PATH);
            File dir = f.getParentFile();
            if (dir != null && !dir.exists()) dir.mkdirs();
            out = new FileOutputStream(f, false);
        }
        catch (IOException e) {
            Log.w(TAG, "perf: 无法打开 " + OUT_PATH + " : " + e);
        }

        GLXExtension glx = GLXExtension.instance;
        if (glx != null) glx.glPerfEnable(true);

        thread = new Thread(() -> {
            long lastNanos = System.nanoTime();
            CpuSample lastApp = readCpuSample("/proc/self/stat");
            CpuSample lastGame = findGameSample();
            long clockTicks = readClockTicks();
            long lastFrames = GLRenderer.frameCount;
            long lastFrameNanos = GLRenderer.frameNanos;
            long lastUploadNanos = GLRenderer.uploadNanos;
            long lastUploadCount = GLRenderer.uploadCount;
            double t = 0;
            writeLine("# t(s) gl_fps swap_ms gl_calls gl_ms flush_n flush_ms | app_cpu% game_cpu% | "
                    + "rd_frames rd_ms upload_n upload_ms | top gl calls");
            writeLine("# dt/game_dt=actual monotonic seconds; game_pid/starttime=PID/stat field 22; "
                    + "game_ut/game_st=cumulative USER_HZ ticks; clk_tck="
                    + (clockTicks > 0 ? Long.toString(clockTicks) : "N/A")
                    + "; N/A=unreadable/unidentified/new baseline (not idle)");

            while (running) {
                try {
                    Thread.sleep(1000);
                }
                catch (InterruptedException e) {
                    break;
                }

                long nowNanos = System.nanoTime();
                double dt = (nowNanos - lastNanos) / 1e9;
                t += dt;

                CpuSample app = readCpuSample("/proc/self/stat");
                CpuSample game = lastGame != null ? readGameSample(lastGame.pid) : null;
                if (game == null) game = findGameSample();
                String appCpu = cpuPercent(app, lastApp, clockTicks);
                String gameCpu = cpuPercent(game, lastGame, clockTicks);

                long frames = GLRenderer.frameCount;
                long frameNanos = GLRenderer.frameNanos;
                long uploadNanos = GLRenderer.uploadNanos;
                long uploadCount = GLRenderer.uploadCount;

                String glStats = "n/a";
                GLXExtension glxNow = GLXExtension.instance;
                if (glxNow != null) {
                    try {
                        String s = glxNow.glPerfDump();
                        if (s != null) glStats = s;
                    }
                    catch (Throwable th) {
                        glStats = "err:" + th;
                    }
                }

                int swapIndex = glStats.indexOf("swap n=");
                String swapPart = "";
                if (swapIndex >= 0) {
                    int end = glStats.indexOf(" |", swapIndex);
                    swapPart = end > swapIndex ? glStats.substring(swapIndex, end) : glStats.substring(swapIndex);
                }

                String line = String.format(java.util.Locale.US,
                        "%.0f %s | app=%s game=%s | rd=%d rdms=%.1f up_n=%d up_ms=%.1f"
                                + " | dt=%.6f game_pid=%s starttime=%s game_dt=%s game_ut=%s game_st=%s | %s",
                        t, swapPart,
                        appCpu, gameCpu,
                        frames - lastFrames, (frameNanos - lastFrameNanos) / 1e6,
                        uploadCount - lastUploadCount, (uploadNanos - lastUploadNanos) / 1e6,
                        dt, game != null ? Integer.toString(game.pid) : "N/A",
                        game != null ? Long.toString(game.starttime) : "N/A",
                        sameProcess(game, lastGame) ? String.format(java.util.Locale.US, "%.6f",
                                (game.nanos - lastGame.nanos) / 1e9) : "N/A",
                        game != null ? Long.toString(game.utime) : "N/A",
                        game != null ? Long.toString(game.stime) : "N/A", glStats);
                writeLine(line);

                lastNanos = nowNanos;
                lastApp = app;
                lastGame = game;
                lastFrames = frames;
                lastFrameNanos = frameNanos;
                lastUploadNanos = uploadNanos;
                lastUploadCount = uploadCount;
            }
        }, "pvzhe-perf");
        thread.setPriority(Thread.MIN_PRIORITY);
        thread.start();
        Log.i(TAG, "perf: 采样线程已启动 -> " + OUT_PATH);
    }

    public static void stop() {
        running = false;
        GLXExtension glx = GLXExtension.instance;
        if (glx != null) glx.glPerfEnable(false);
        if (thread != null) thread.interrupt();
        thread = null;
        try {
            if (out != null) out.close();
        }
        catch (IOException ignored) {}
        out = null;
    }

    private static void writeLine(String line) {
        FileOutputStream o = out;
        if (o == null) return;
        try {
            synchronized (PerfLog.class) {
                o.write((line + "\n").getBytes(StandardCharsets.UTF_8));
                o.flush();
            }
        }
        catch (IOException ignored) {}
    }

    private static final String GAME_EXE = "PlantsVsZombies.exe";

    private static final class CpuSample {
        final int pid;
        final String comm;
        final long utime, stime, starttime, nanos;

        CpuSample(int pid, String comm, long utime, long stime, long starttime, long nanos) {
            this.pid = pid;
            this.comm = comm;
            this.utime = utime;
            this.stime = stime;
            this.starttime = starttime;
            this.nanos = nanos;
        }
    }

    /** stat: comm 可含空格/括号；utime=14, stime=15, starttime=22。失败不能当成空闲。 */
    private static CpuSample readCpuSample(String path) {
        long before = System.nanoTime();
        try (BufferedReader r = new BufferedReader(new FileReader(path))) {
            String s = r.readLine();
            if (s == null) return null;
            int open = s.indexOf('(');
            int close = s.lastIndexOf(')');
            if (open < 0 || close <= open) return null;
            String[] f = s.substring(close + 1).trim().split("\\s+");
            // f[0]=state (field 3), f[19]=starttime (field 22).
            if (f.length < 20) return null;
            int pid = Integer.parseInt(s.substring(0, open).trim());
            long utime = Long.parseLong(f[11]);
            long stime = Long.parseLong(f[12]);
            long starttime = Long.parseLong(f[19]);
            if (pid <= 0 || utime < 0 || stime < 0 || starttime < 0) return null;
            return new CpuSample(pid, s.substring(open + 1, close), utime, stime, starttime,
                    before + (System.nanoTime() - before) / 2);
        }
        catch (Exception e) {
            return null; // Android /proc 权限或进程退出，均按未知处理。
        }
    }

    private static long readClockTicks() {
        try {
            return Os.sysconf(OsConstants._SC_CLK_TCK);
        }
        catch (Exception e) {
            return -1;
        }
    }

    private static boolean sameProcess(CpuSample a, CpuSample b) {
        return a != null && b != null && a.pid == b.pid && a.starttime == b.starttime;
    }

    private static String cpuPercent(CpuSample current, CpuSample previous, long clockTicks) {
        if (!sameProcess(current, previous) || clockTicks <= 0
                || current.nanos <= previous.nanos || current.utime < previous.utime
                || current.stime < previous.stime) return "N/A";
        double seconds = (current.nanos - previous.nanos) / 1e9;
        double ticks = (double) (current.utime - previous.utime)
                + (current.stime - previous.stime);
        return String.format(java.util.Locale.US, "%.0f", ticks * 100.0 / clockTicks / seconds);
    }

    private static String baseName(String path) {
        int slash = Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\'));
        return path.substring(slash + 1);
    }

    private static boolean commMatches(String comm, String executable) {
        // Linux TASK_COMM_LEN=16 (含 NUL)，不能要求完整 .exe 名称。
        String name = baseName(executable);
        return comm.equalsIgnoreCase(name.substring(0, Math.min(15, name.length())));
    }

    private static boolean isGameProcess(CpuSample sample) {
        String root = "/proc/" + sample.pid;
        try {
            String exe = Os.readlink(root + "/exe");
            if (exe.endsWith(" (deleted)")) exe = exe.substring(0, exe.length() - 10);
            if (GAME_EXE.equalsIgnoreCase(baseName(exe))) return true;
        }
        catch (Exception ignored) {} // Box64 的 exe 通常仍指向解释器；继续检查 argv。

        // 只接受完整 NUL 分隔参数/路径，不匹配 .exe.bak 或 shell 的整段命令文本。
        boolean gameArgument = false;
        String launcher = null;
        try (FileInputStream in = new FileInputStream(root + "/cmdline")) {
            byte[] buffer = new byte[32768];
            int used = 0;
            int count;
            while (used < buffer.length && (count = in.read(buffer, used, buffer.length - used)) > 0) {
                used += count;
            }
            int begin = 0;
            for (int i = 0; i < used; i++) {
                if (buffer[i] != 0) continue;
                String arg = new String(buffer, begin, i - begin, StandardCharsets.UTF_8);
                if (begin == 0) launcher = baseName(arg);
                if (GAME_EXE.equalsIgnoreCase(baseName(arg))) gameArgument = true;
                begin = i + 1;
            }
            // 不使用缓冲区末尾未闭合的参数，避免截断误匹配。
        }
        catch (Exception e) {
            return false;
        }
        if (!gameArgument) return false;
        if (commMatches(sample.comm, GAME_EXE)) return true;
        // Box64 会把 comm/argv[0] 改为 guest Wine ELF 的名字，不一定仍叫 box64。
        // 仅允许 Wine loader，不接受 sh、wineserver 或任意携带游戏路径的进程。
        return launcher != null && (launcher.equalsIgnoreCase("wine")
                || launcher.equalsIgnoreCase("wine64")
                || launcher.equalsIgnoreCase("wine-preloader")
                || launcher.equalsIgnoreCase("wine64-preloader"))
                && commMatches(sample.comm, launcher);
    }

    private static CpuSample readGameSample(int pid) {
        String path = "/proc/" + pid + "/stat";
        CpuSample before = readCpuSample(path);
        if (before == null || !isGameProcess(before)) return null;
        CpuSample after = readCpuSample(path);
        // 身份检查跨越多个 /proc 文件；拒绝扫描期间的 PID 重用或进程改名。
        return sameProcess(before, after) && before.comm.equals(after.comm) ? after : null;
    }

    private static CpuSample findGameSample() {
        String[] names = new File("/proc").list();
        if (names == null) return null;
        CpuSample best = null;
        for (String name : names) {
            if (name.isEmpty() || !Character.isDigit(name.charAt(0))) continue;
            try {
                CpuSample candidate = readGameSample(Integer.parseInt(name));
                if (candidate != null && (best == null
                        || (double) candidate.utime + candidate.stime > (double) best.utime + best.stime)) {
                    best = candidate;
                }
            }
            catch (NumberFormatException ignored) {}
        }
        return best;
    }
}
