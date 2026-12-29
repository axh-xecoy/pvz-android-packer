package com.pvzhe.hybrid;

import android.content.Context;
import android.system.Os;
import android.system.OsConstants;
import android.util.Log;

import com.winlator.core.EnvVars;
import com.winlator.core.GPUHelper;
import com.winlator.xenvironment.RootFS;

import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.StandardCopyOption;
import java.util.Locale;
import java.util.concurrent.TimeUnit;

/** Bundled glibc ICD for compatible Mali devices. Keep its libraries and Box64 overrides out of the shared Wine prefix. */
public final class PanVkRuntime {
    private static final String TAG = "PanVK";
    private static final String[] FILES = {"libvulkan_panfrost.so", "libwayland-client.so.0",
            "libxcb-xfixes.so.0", "libxshmfence.so.1", "libffi.so.8", "probe"};

    static boolean candidate(Context context) {
        return Dx11Switch.supportsPanVk(GPUHelper.glGetRenderer(context), Os.sysconf(OsConstants._SC_PAGESIZE))
                && new File("/dev/mali0").canRead();
    }

    private static File directory(Context context) {
        return new File(context.getNoBackupFilesDir(), "panvk-r11");
    }

    private static String libraryPath(Context context) {
        return directory(context) + ":" + RootFS.find(context).getLibDir();
    }

    private static void write(File file, String text) throws IOException {
        File tmp = File.createTempFile("pan", ".tmp", file.getParentFile());
        try {
            Files.write(tmp.toPath(), text.getBytes(StandardCharsets.UTF_8));
            Files.move(tmp.toPath(), file.toPath(), StandardCopyOption.REPLACE_EXISTING);
        } finally {
            tmp.delete();
        }
    }

    private static void install(Context context, File dir) throws Exception {
        Files.createDirectories(dir.toPath());
        if (!dir.getCanonicalFile().equals(dir.getAbsoluteFile())) throw new IOException("Invalid driver directory");
        File marker = new File(dir, "installed");
        String build = Long.toString(context.getPackageManager().getPackageInfo(context.getPackageName(), 0).lastUpdateTime);
        boolean current = marker.isFile() && marker.length() < 32
                && build.equals(new String(Files.readAllBytes(marker.toPath()), StandardCharsets.UTF_8));
        for (String name : FILES) {
            File dest = new File(dir, name);
            if (current && Files.isRegularFile(dest.toPath(), LinkOption.NOFOLLOW_LINKS)) continue;
            File tmp = File.createTempFile("pan", ".tmp", dir);
            try (InputStream in = context.getAssets().open("packaged/panvk/" + name)) {
                Files.copy(in, tmp.toPath(), StandardCopyOption.REPLACE_EXISTING);
                if (name.equals("probe") && !tmp.setExecutable(true, true)) throw new IOException("Cannot execute probe");
                Files.move(tmp.toPath(), dest.toPath(), StandardCopyOption.REPLACE_EXISTING);
            } finally {
                tmp.delete();
            }
        }
        if (!current) write(marker, build);
    }

    static boolean prepare(Context context, String exe) {
        if (!candidate(context)) return false;
        String name = new File(exe).getName().toLowerCase(Locale.ROOT);
        if (name.matches(".*[\\[\\]*?].*")) return false;
        File dir = directory(context);
        try {
            install(context, dir);
            File icd = new File(dir, "icd.json");
            JSONObject driver = new JSONObject().put("api_version", "1.3.370").put("library_arch", "64")
                    .put("library_path", new File(dir, FILES[0]).getAbsolutePath());
            write(icd, new JSONObject().put("file_format_version", "1.0.1").put("ICD", driver).toString());
            // A broken native driver must not take the Android activity down with it.
            File loader = new File(RootFS.find(context).getRootDir(), "lib/ld-linux-aarch64.so.1");
            ProcessBuilder builder = new ProcessBuilder(loader.getPath(), "--library-path",
                    libraryPath(context), new File(dir, "probe").getPath()).directory(dir);
            builder.environment().clear();
            builder.environment().put("HOME", dir.getPath());
            builder.environment().put("VK_DRIVER_FILES", icd.getPath());
            builder.redirectErrorStream(true).redirectOutput(new File("/dev/null"));
            long started = android.os.SystemClock.elapsedRealtime();
            Process probe = builder.start();
            try {
                if (!probe.waitFor(6, TimeUnit.SECONDS)) {
                    Log.w(TAG, "Vulkan draw probe timed out");
                    return false;
                }
                if (probe.exitValue() != 0) {
                    Log.w(TAG, "Vulkan draw probe failed, exit=" + probe.exitValue());
                    return false;
                }
            } finally {
                if (probe.isAlive()) probe.destroyForcibly();
            }
            try (InputStream in = context.getAssets().open("box64/default.box64rc");
                 java.io.BufferedReader reader = new java.io.BufferedReader(
                         new java.io.InputStreamReader(in, StandardCharsets.UTF_8))) {
                StringBuilder config = new StringBuilder();
                for (String line; (line = reader.readLine()) != null; ) config.append(line).append('\n');
                write(new File(dir, "box64rc"), config + "\n[" + name + "]\nBOX64_MMAP32=0\n");
            }
            Log.i(TAG, "GPU draw and DMA-BUF readback passed in "
                    + (android.os.SystemClock.elapsedRealtime() - started) + " ms");
            return true;
        } catch (Exception e) {
            if (e instanceof InterruptedException) Thread.currentThread().interrupt();
            Log.w(TAG, "PanVK initialization failed", e);
            return false;
        }
    }

    public static void configure(Context context, EnvVars vars) {
        File dir = directory(context);
        vars.put("LD_LIBRARY_PATH", libraryPath(context));
        vars.put("VK_DRIVER_FILES", new File(dir, "icd.json").getPath());
        vars.put("VK_ICD_FILENAMES", new File(dir, "icd.json").getPath());
        vars.put("XDG_RUNTIME_DIR", dir.getPath());
        vars.put("BOX64_RCFILE", new File(dir, "box64rc").getPath());
    }
}
