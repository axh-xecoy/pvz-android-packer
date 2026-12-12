package com.pvzhe.hybrid;

import android.os.Environment;
import android.os.SystemClock;
import android.util.Log;

import com.winlator.renderer.FullscreenTransformation;
import com.winlator.renderer.GLRenderer;
import com.winlator.renderer.ViewTransformation;
import com.winlator.widget.XServerView;
import com.winlator.xserver.Window;
import com.winlator.xserver.XLock;
import com.winlator.xserver.XServer;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.util.List;

/**
 * 运行时可观测性探针。
 *
 * 为什么需要它：这套运行时的画面问题（裁切/黑边/黑屏）全部取决于
 * 「X 屏幕尺寸 → 各窗口的实际几何 → 渲染层的换算」这三段数据。
 * 没有这三段就只能靠猜，而猜一次就是一次 6 分钟的编译 + 安装。
 *
 * 所以这里在启动后若干时间点把整棵 X 窗口树原样落盘到
 *   /sdcard/PvZHE/probe.txt
 * 同时在 logcat 打一份。任何时候只要这个文件存在，现场就能被复现。
 */
public final class Probe {

    private static final String TAG = "PVZHE";
    private static final int[] DELAYS_MS = {8000, 15000, 25000, 40000, 70000};

    private Probe() {
    }

    public static void start(final XServerView view, final XServer xServer) {
        if (view == null || xServer == null) return;

        for (final int delay : DELAYS_MS) {
            view.postDelayed(() -> {
                try {
                    dump(view, xServer, delay);
                }
                catch (Throwable t) {
                    Log.e(TAG, "probe failed", t);
                }
            }, delay);
        }

        watchThreadDumpTrigger(view);
    }

    /**
     * 现场排障通道：只要 /sdcard/PvZHE/dump.trigger 存在，就把所有 Java 线程栈写到
     * /sdcard/PvZHE/threads.txt 并删掉触发器。
     * 用来回答「到底哪个线程在烧 CPU」这种问题，不用连 profiler。
     */
    private static void watchThreadDumpTrigger(final XServerView view) {
        view.postDelayed(new Runnable() {
            @Override
            public void run() {
                try {
                    File trigger = new File(dir(), "dump.trigger");
                    if (trigger.exists()) {
                        if (trigger.delete()) dumpThreads();
                    }
                }
                catch (Throwable ignored) {
                }
                view.postDelayed(this, 2000);
            }
        }, 2000);
    }

    private static void dumpThreads() {
        StringBuilder sb = new StringBuilder(16384);
        sb.append("==== thread dump at ").append(System.currentTimeMillis()).append('\n');
        for (java.util.Map.Entry<Thread, StackTraceElement[]> entry : Thread.getAllStackTraces().entrySet()) {
            Thread thread = entry.getKey();
            sb.append('\n').append("\"").append(thread.getName()).append("\" id=").append(thread.getId())
              .append(" state=").append(thread.getState()).append('\n');
            for (StackTraceElement element : entry.getValue()) {
                sb.append("    at ").append(element).append('\n');
            }
        }
        File out = new File(dir(), "threads.txt");
        try (java.io.Writer w = new java.io.OutputStreamWriter(
                new java.io.FileOutputStream(out, false), "UTF-8")) {
            w.write(sb.toString());
        }
        catch (Exception e) {
            Log.e(TAG, "thread dump failed", e);
        }
        Log.d(TAG, "thread dump written: " + out.getAbsolutePath());
    }

    private static File dir() {
        return new File(Environment.getExternalStorageDirectory(), GameProfile.EXTERNAL_DIR_NAME);
    }

    private static void dump(XServerView view, XServer xServer, int elapsedMs) {
        StringBuilder sb = new StringBuilder(4096);
        sb.append("---- probe t=").append(elapsedMs).append("ms");
        sb.append(" uptime=").append(SystemClock.uptimeMillis() / 1000).append("s\n");

        GLRenderer renderer = view.getRenderer();
        sb.append("screen=").append(xServer.screenInfo.width).append('x').append(xServer.screenInfo.height);
        if (renderer != null) {
            ViewTransformation vt = renderer.viewTransformation;
            sb.append("  view=").append(vt.viewWidth).append('x').append(vt.viewHeight)
              .append(" off=").append(vt.viewOffsetX).append(',').append(vt.viewOffsetY)
              .append(" aspect=").append(String.format(java.util.Locale.US, "%.5f", vt.aspect));
            sb.append("  forceWinFullscreen=").append(renderer.isForceWindowsFullscreen());
        }
        sb.append('\n');

        try (XLock lock = xServer.lock(XServer.Lockable.WINDOW_MANAGER)) {
            Window root = xServer.windowManager.rootWindow;
            appendWindow(sb, root, 0);
            sb.append("cursor=").append(xServer.pointer.getX()).append(',').append(xServer.pointer.getY())
              .append(" focused=").append(xServer.windowManager.getFocusedWindow() != null
                    ? xServer.windowManager.getFocusedWindow().id : -1).append('\n');
        }

        appendRegistry(sb);
        sb.append(com.winlator.xserver.XRequestStats.summaryAndReset());

        String text = sb.toString();
        Log.d(TAG, text);
        write(text);
    }

    /**
     * 游戏把窗口/分辨率状态存在 wineprefix 的 user.reg 里（PopCap 系游戏一贯如此）。
     * 这里把相关段落原样带出来，用来判断「1080x600 全屏」到底是游戏内写死还是可配置。
     */
    private static void appendRegistry(StringBuilder sb) {
        try {
            File reg = registryFile;
            if (reg == null || !reg.isFile()) {
                sb.append("registry: not found\n");
                return;
            }
            java.io.BufferedReader r = new java.io.BufferedReader(
                    new java.io.InputStreamReader(new java.io.FileInputStream(reg), "UTF-8"));
            String line;
            String lastSection = "";
            int hits = 0;
            sb.append("registry ^ = recent interesting lines from ").append(reg.getAbsolutePath()).append('\n');
            while ((line = r.readLine()) != null) {
                if (line.startsWith("[")) {
                    lastSection = line;
                }
                else if (hits < 80 && (line.contains("PopCap") || line.contains("PlantsVsZombies")
                        || line.contains("ScreenMode") || line.contains("screenmode")
                        || line.contains("Resolution") || line.contains("resolution")
                        || line.contains("width") || line.contains("height"))) {
                    if (!lastSection.isEmpty()) {
                        sb.append("  ").append(lastSection).append('\n');
                        lastSection = "";
                    }
                    sb.append("  ").append(line).append('\n');
                    hits++;
                }
            }
            r.close();
            if (hits == 0) sb.append("  (no match)\n");
        }
        catch (Throwable t) {
            sb.append("registry: ").append(t).append('\n');
        }
    }

    private static File registryFile;

    public static void setRegistryFile(File file) {
        registryFile = file;
    }

    private static void appendWindow(StringBuilder sb, Window w, int depth) {
        for (int i = 0; i < depth; i++) sb.append("  ");
        sb.append('[').append(w.id).append("] ");
        String cls = w.getClassName();
        if (!cls.isEmpty()) sb.append("cls=").append(cls).append(' ');
        String name = w.getName();
        if (!name.isEmpty()) sb.append("name=\"").append(name).append("\" ");
        sb.append("type=").append(w.getType());
        sb.append(" m=").append(w.attributes.isMapped());
        sb.append(" v=").append(w.attributes.isViewable());
        if (w.attributes.isOverrideRedirect()) sb.append(" ovr");
        sb.append(" xy=").append(w.getX()).append(',').append(w.getY());
        sb.append(" wh=").append(w.getWidth()).append('x').append(w.getHeight());
        sb.append(" kid=").append(w.getChildCount());
        if (w.isDesktopWindow()) sb.append(" DESKTOP");
        if (w.hasNoDecorations()) sb.append(" nodeco");
        if (w.hasDecoration(com.winlator.xserver.Decoration.TITLE)) sb.append(" title");
        if (w.hasDecoration(com.winlator.xserver.Decoration.BORDER)) sb.append(" border");
        FullscreenTransformation ft = w.getFullscreenTransformation();
        if (ft != null) {
            sb.append(" ft=").append(ft.x).append(',').append(ft.y)
              .append(' ').append(ft.width).append('x').append(ft.height);
        }
        sb.append('\n');

        List<Window> children = w.getChildren();
        for (int i = 0; i < children.size(); i++) appendWindow(sb, children.get(i), depth + 1);
    }

    private static void write(String text) {
        File dir = new File(Environment.getExternalStorageDirectory(), GameProfile.EXTERNAL_DIR_NAME);
        if (!dir.isDirectory() && !dir.mkdirs()) return;
        File out = new File(dir, "probe.txt");
        try (Writer w = new OutputStreamWriter(new FileOutputStream(out, true), "UTF-8")) {
            w.write(text);
            w.write("\n");
        }
        catch (IOException ignored) {
        }
    }
}
