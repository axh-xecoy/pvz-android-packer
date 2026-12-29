package com.pvzhe.hybrid;

import android.content.Context;
import android.content.res.AssetManager;
import android.system.Os;
import android.util.Log;

import com.winlator.container.Container;
import com.winlator.container.ContainerManager;
import com.winlator.core.FileUtils;
import com.winlator.core.WineRegistryEditor;
import com.winlator.core.TarCompressorUtils;
import com.winlator.xenvironment.RootFS;
import com.winlator.xenvironment.RootFSInstaller;

import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/**
 * 首次启动的自动部署：装 rootfs → 铺游戏文件 → 建容器 → 返回启动参数。
 *
 * 所有步骤幂等：已完成的部分直接跳过，所以每次冷启动调用它也只花几十毫秒。
 */
public class Provisioner {
    public static void syncD3D7(Context context, Container container, RootFS root, boolean enabled) throws IOException {
        PackagedPayload.syncD3D7(context, container, root, enabled);
    }

    private static final String PACK_ID_EXTRA = "packagedPayloadId";

    public interface Progress {
        void onProgress(String message, int percent);
    }

    public static class Result {
        public int containerId;
        public String execPath;
        public File gameDir;
        /** Packaged builds only: host directory for the explicitly selected guest working directory. */
        public String cwdOverride;
        public String packagedExeDos;
        public String packagedCwdDos;
        Dx11Switch.Backend backend = Dx11Switch.Backend.CLASSIC;
    }

    public static synchronized Result ensure(Context context, GameProfile profile, Progress progress) throws Exception {
        Result result = new Result();
        PackagedPayload payload = profile.packagedPayload;
        if (payload != null) {
            // The launcher can exit seconds before Wine finishes saving the prefix.
            // Wait on the boot worker, before touching the prefix or clearing /tmp.
            File tmp = RootFS.find(context).getTmpDir();
            long waited = WineServerWait.awaitExit(tmp, android.os.Process.myUid(), 12_000);
            if (waited > 0) Log.d("PVZHE", "Previous Wine server released after " + waited + "ms");
        }

        // 桌面尺寸 = 设备真实分辨率（见 DeviceInfo.screenSize），
        // 不依赖"先跑一次再学"，保证首次启动就是完整画面。
        ExperimentalRuntime.prepare(context);
        ensureRootFS(context, progress);
        if (!com.winlator.BuildConfig.EXPERIMENTAL_RUNTIME) patchBox64Interp(context, progress);
        if (payload != null) {
            try {
                WineAudioClock.install(RootFS.find(context).getRootDir());
            } catch (IOException e) {
                Log.w("PVZHE", "Keeping the original Wine audio driver", e);
            }
        }
        File gameDir = payload == null ? ensureGameFiles(context, profile, progress)
                : payload.preparePrivateRoot(context);
        result.gameDir = gameDir;

        Container container = ensureContainer(context, profile, gameDir, progress);
        result.containerId = container.id;
        if (payload == null) {
            result.execPath = new File(gameDir, profile.exeName).getAbsolutePath();
        } else {
            result.backend = payload.deploy(context, gameDir, container.getRootDir(), container.id, progress);
            result.execPath = payload.hostExe(container.getRootDir(), gameDir).getAbsolutePath();
            result.cwdOverride = payload.hostCwd(container.getRootDir(), gameDir).getAbsolutePath();
            result.packagedExeDos = payload.exeDos();
            result.packagedCwdDos = payload.cwdDos();
        }

        progress.onProgress("正在启动游戏", 100);
        return result;
    }

    // ------------------------------------------------------------ 1. rootfs

    private static void ensureRootFS(Context context, Progress progress) throws Exception {
        RootFS rootFS = RootFS.find(context);
        if (rootFS.isValid() && rootFS.getVersion() >= RootFSInstaller.LATEST_VERSION) return;

        progress.onProgress("正在准备运行环境", 2);

        final File rootDir = rootFS.getRootDir();
        if (rootDir.isDirectory()) {
            File[] files = rootDir.listFiles();
            if (files != null) {
                for (File file : files) {
                    String name = file.getName();
                    if (file.isDirectory() && (name.equals("home") || name.equals("opt"))) continue;
                    FileUtils.delete(file);
                }
            }
        } else {
            rootDir.mkdirs();
        }

        final long total = TarCompressorUtils.getContentLength(
                TarCompressorUtils.Type.ZSTD, context, RootFSInstaller.FILENAME, rootDir);
        final long[] done = {0};

        boolean ok = TarCompressorUtils.extract(TarCompressorUtils.Type.ZSTD, context,
                RootFSInstaller.FILENAME, rootDir, (file, size) -> {
                    if (size > 0 && total > 0) {
                        done[0] += size;
                        int pct = 2 + (int) ((float) done[0] / total * 36);
                        progress.onProgress("正在准备运行环境", Math.min(pct, 38));
                    }
                    return file;
                });

        if (!ok) throw new IllegalStateException("运行环境解包失败");

        rootFS.createRFSVersionFile(RootFSInstaller.LATEST_VERSION);
    }

    /** 只读检查 box64 当前的 PT_INTERP 是否还需要改写 */
    private static boolean needsInterpPatch(File box64, String desiredPath) {
        try (java.io.RandomAccessFile raf = new java.io.RandomAccessFile(box64, "r")) {
            byte[] ident = new byte[4];
            raf.readFully(ident);
            if (ident[0] != 0x7f || ident[1] != 'E' || ident[2] != 'L' || ident[3] != 'F') return false;

            raf.seek(0x20);
            long phoff = Long.reverseBytes(raf.readLong());
            raf.seek(0x36);
            int phentsize = Short.reverseBytes(raf.readShort()) & 0xFFFF;
            raf.seek(0x38);
            int phnum = Short.reverseBytes(raf.readShort()) & 0xFFFF;

            for (int i = 0; i < phnum; i++) {
                long off = phoff + (long) i * phentsize;
                raf.seek(off);
                if (Integer.reverseBytes(raf.readInt()) != 3) continue;

                raf.seek(off + 8);
                long dataOff = Long.reverseBytes(raf.readLong());
                raf.seek(off + 32);
                long dataSize = Long.reverseBytes(raf.readLong());
                if (dataSize <= 0 || dataSize > 4096) return false;

                byte[] current = new byte[(int) dataSize];
                raf.seek(dataOff);
                raf.readFully(current);
                int end = 0;
                while (end < current.length && current[end] != 0) end++;
                String currentPath = new String(current, 0, end, "US-ASCII");
                if (currentPath.equals(desiredPath)) return false;
                return !new File(currentPath).exists();
            }
        }
        catch (Exception ignored) {
        }
        return false;
    }

    /**
     * box64 的 PT_INTERP 是编译期硬编码的绝对路径：
     *   /data/data/com.winlator/files/rootfs/lib/ld-linux-aarch64.so.1
     * 换了 applicationId 之后内核找不到这个 loader，exec 直接报 ENOENT。
     *
     * 这里把该字符串原地改写成当前包下的短路径，并在同一位置放一个 loader。
     * 必须在设备上做：路径依赖安装后的真实包名。
     */
    private static void patchBox64Interp(Context context, Progress progress) {
        try {
            File rootDir = RootFS.find(context).getRootDir();
            File box64 = new File(rootDir, "usr/local/bin/box64");
            File realLoader = new File(rootDir, "lib/ld-linux-aarch64.so.1");
            if (!box64.isFile() || !realLoader.isFile()) return;

            // 短路径：/data/data/<pkg>/files/rootfs/ld.so —— 比原来那段短，可原地覆盖
            File shortLoader = new File(rootDir, "ld.so");
            if (!shortLoader.exists()) {
                FileUtils.copy(realLoader, shortLoader);
                FileUtils.chmod(shortLoader, 0755);
            }

            byte[] desired = shortLoader.getAbsolutePath().getBytes("US-ASCII");

            // 先只读判断：路径仍有效就不碰文件，避免 ETXTBSY（box64 可能正在被上一轮进程占用）
            if (!needsInterpPatch(box64, shortLoader.getAbsolutePath())) return;

            java.io.RandomAccessFile raf = new java.io.RandomAccessFile(box64, "rw");
            try {
                byte[] ident = new byte[4];
                raf.readFully(ident);
                if (ident[0] != 0x7f || ident[1] != 'E' || ident[2] != 'L' || ident[3] != 'F') return;

                raf.seek(0x20);
                long phoff = Long.reverseBytes(raf.readLong());
                raf.seek(0x36);
                int phentsize = Short.reverseBytes(raf.readShort()) & 0xFFFF;
                raf.seek(0x38);
                int phnum = Short.reverseBytes(raf.readShort()) & 0xFFFF;

                for (int i = 0; i < phnum; i++) {
                    long off = phoff + (long) i * phentsize;
                    raf.seek(off);
                    if (Integer.reverseBytes(raf.readInt()) != 3) continue; // PT_INTERP

                    raf.seek(off + 8);
                    long dataOff = Long.reverseBytes(raf.readLong());
                    raf.seek(off + 32);
                    long dataSize = Long.reverseBytes(raf.readLong());
                    if (desired.length + 1 > dataSize) return;

                    byte[] current = new byte[(int) dataSize];
                    raf.seek(dataOff);
                    raf.readFully(current);
                    int end = 0;
                    while (end < current.length && current[end] != 0) end++;
                    String currentPath = new String(current, 0, end, "US-ASCII");

                    // 原路径在本包下依然有效（未改 applicationId）时不做任何改动
                    if (currentPath.equals(shortLoader.getAbsolutePath()) || new File(currentPath).exists()) {
                        return;
                    }

                    byte[] buf = new byte[(int) dataSize];
                    System.arraycopy(desired, 0, buf, 0, desired.length);
                    raf.seek(dataOff);
                    raf.write(buf);
                    return;
                }
            }
            finally {
                raf.close();
            }
        }
        catch (Exception ignored) {
            // 打不上就交给 GuestProgramLauncherComponent 的 loader 前缀兜底
        }
    }

    // ------------------------------------------------------------ 2. 游戏文件
    private static File ensureGameFiles(Context context, GameProfile profile, Progress progress) throws Exception {
        File gameDir = profile.externalDir;

        if (!gameDir.isDirectory() && !gameDir.mkdirs()) {
            // 外部存储不可写，退到应用私有目录
            gameDir = new File(context.getExternalFilesDir(null), "game");
            gameDir.mkdirs();
        }

        File exe = new File(gameDir, profile.exeName);
        File pak = new File(gameDir, "main.pak");
        if (exe.isFile() && pak.isFile()) {
            progress.onProgress("已检测到游戏文件", 88);
            return selectGameStorage(context, profile, gameDir, progress);
        }

        progress.onProgress("正在部署游戏资源（约 250 MB）", 40);

        AssetManager am = context.getAssets();
        String[] roots = am.list(profile.assetPayloadPath);
        if (roots == null || roots.length == 0) {
            throw new IllegalStateException("APK 内没有游戏资源，请手动放入 " + gameDir);
        }

        int totalFiles = countAssets(am, profile.assetPayloadPath);
        final int[] copied = {0};
        copyAssetDir(am, profile.assetPayloadPath, gameDir, () -> {
            copied[0]++;
            if (totalFiles > 0) {
                int pct = 40 + (int) ((float) copied[0] / totalFiles * 46);
                progress.onProgress("正在部署游戏资源", Math.min(pct, 86));
            }
        });

        FileUtils.writeString(new File(gameDir, ".pvzhe_ready"), profile.exeName);
        return selectGameStorage(context, profile, gameDir, progress);
    }

    private static File selectGameStorage(Context context, GameProfile profile, File external,
                                          Progress progress) throws Exception {
        if ("external".equalsIgnoreCase(profile.gameStorage)) {
            Log.i("PVZHE", "gameStorage=external gameDir=" + external.getAbsolutePath());
            return external;
        }
        if (!"private".equalsIgnoreCase(profile.gameStorage)) {
            throw new IOException("不支持的 container.gameStorage: " + profile.gameStorage);
        }

        progress.onProgress("正在准备私有游戏资源缓存", 88);
        File source = external.getCanonicalFile();
        File filesRoot = context.getFilesDir().getCanonicalFile();
        File target = checkedCacheChild(filesRoot, "game");
        ensureCacheDirectory(target);
        // 白名单：不复制 userdata、config/env/perf、libGL 或其他外部控制文件。
        copyStaticResource(source, target, profile.exeName, true);
        copyStaticResource(source, target, "main.pak", true);
        copyStaticResource(source, target, "bass.dll", false);
        copyStaticResource(source, target, "gdi42.dll", false);
        File fonts = checkedCacheChild(source, "fonts");
        if (fonts.exists()) {
            if (!fonts.isDirectory()) throw new IOException("字体目录无效: " + fonts);
            copyStaticDirectory(fonts, checkedCacheChild(target, "fonts"));
        }
        Log.i("PVZHE", "gameStorage=private gameDir=" + target.getAbsolutePath()
                + " source=" + source.getAbsolutePath());
        return target;
    }

    /** 父目录已经过校验；拒绝路径组件和符号链接逃逸（不跟随 fonts 内的链接）。 */
    private static File checkedCacheChild(File parent, String name) throws IOException {
        if (name.isEmpty() || name.equals(".") || name.equals("..")
                || name.indexOf('/') >= 0 || name.indexOf('\\') >= 0) {
            throw new IOException("非法资源文件名: " + name);
        }
        File child = new File(parent, name).getAbsoluteFile();
        if (!child.equals(child.getCanonicalFile())) {
            throw new IOException("资源路径含符号链接或越界: " + child);
        }
        return child;
    }

    private static void ensureCacheDirectory(File directory) throws IOException {
        if (!directory.isDirectory() && !directory.mkdirs()) {
            throw new IOException("无法创建私有资源目录: " + directory);
        }
    }

    private static void copyStaticDirectory(File source, File target) throws IOException {
        ensureCacheDirectory(target);
        String[] names = source.list();
        if (names == null) throw new IOException("无法读取资源目录: " + source);
        for (String name : names) {
            File child = checkedCacheChild(source, name);
            if (child.isDirectory()) {
                copyStaticDirectory(child, checkedCacheChild(target, name));
            } else {
                copyStaticResource(source, target, name, true);
            }
        }
    }

    private static void copyStaticResource(File sourceDir, File targetDir, String name,
                                           boolean required) throws IOException {
        File source = checkedCacheChild(sourceDir, name);
        File target = checkedCacheChild(targetDir, name);
        if (!source.exists() && !required) return;
        if (!source.isFile()) throw new IOException("缺少或无法读取游戏资源: " + source);
        if (target.exists() && !target.isFile()) {
            throw new IOException("私有资源目标不是文件: " + target);
        }
        long size = source.length();
        long mtime = source.lastModified();
        if (target.isFile() && target.length() == size && target.lastModified() == mtime) return;
        if (targetDir.getUsableSpace() < size) {
            throw new IOException("私有游戏缓存空间不足，需要 " + size + " 字节: " + targetDir);
        }

        // 同目录临时文件，关闭并同步后原子替换；失败保留旧缓存，不回退外部。
        File temporary = File.createTempFile(".pvzhe-resource-", ".tmp", targetDir);
        try {
            long copied = 0;
            try (InputStream in = new FileInputStream(source);
                 FileOutputStream out = new FileOutputStream(temporary)) {
                byte[] buffer = new byte[64 * 1024];
                int length;
                while ((length = in.read(buffer)) != -1) {
                    out.write(buffer, 0, length);
                    copied += length;
                }
                out.getFD().sync();
            }
            if (copied != size || source.length() != size || source.lastModified() != mtime) {
                throw new IOException("复制期间游戏资源发生变化: " + source);
            }
            if (!temporary.setLastModified(mtime)) {
                throw new IOException("无法保留资源修改时间: " + temporary);
            }
            try {
                Os.rename(temporary.getAbsolutePath(), target.getAbsolutePath());
            } catch (Exception e) {
                throw new IOException("原子替换私有游戏资源失败: " + target, e);
            }
        } catch (IOException e) {
            throw new IOException("私有游戏资源缓存失败（不回退外部）: " + source + " -> " + target, e);
        } finally {
            if (temporary.exists() && !temporary.delete()) {
                Log.w("PVZHE", "无法清理私有资源临时文件: " + temporary);
            }
        }
    }

    private static int countAssets(AssetManager am, String path) {
        int count = 0;
        try {
            String[] children = am.list(path);
            if (children == null || children.length == 0) return 1;
            for (String child : children) {
                count += countAssets(am, path + "/" + child);
            }
        } catch (Exception ignored) {
        }
        return count;
    }

    private static void copyAssetDir(AssetManager am, String assetPath, File dstDir, Runnable onFile) throws Exception {
        String[] children = am.list(assetPath);
        if (children == null || children.length == 0) {
            if (!dstDir.getParentFile().exists() && !dstDir.getParentFile().mkdirs()) {
                throw new IllegalStateException("无法创建目录 " + dstDir.getParent());
            }
            try (InputStream in = am.open(assetPath);
                 OutputStream out = new FileOutputStream(dstDir)) {
                byte[] buf = new byte[64 * 1024];
                int len;
                while ((len = in.read(buf)) > 0) out.write(buf, 0, len);
            }
            onFile.run();
            return;
        }

        if (!dstDir.isDirectory() && !dstDir.mkdirs()) {
            throw new IllegalStateException("无法创建目录 " + dstDir);
        }
        for (String child : children) {
            copyAssetDir(am, assetPath + "/" + child, new File(dstDir, child), onFile);
        }
    }

    // ------------------------------------------------------------ 3. 容器

    private static Container ensureContainer(Context context, GameProfile profile, File gameDir, Progress progress)
            throws Exception {
        progress.onProgress("正在创建运行容器", 90);

        ContainerManager manager = new ContainerManager(context);
        PackagedPayload payload = profile.packagedPayload;
        for (Container existing : manager.getContainers()) {
            String existingPackId = existing.getExtra(PACK_ID_EXTRA);
            boolean matches = payload == null
                    ? existingPackId.isEmpty() && profile.containerName.equals(existing.getName())
                    : payload.packId.equals(existingPackId);
            if (matches) {
                if (payload != null) PackagedPayload.checkedContainerRoot(context, existing.getRootDir(), existing.id);
                applySettings(existing, profile, gameDir);
                existing.saveData();
                verifyPackagedContainer(existing, payload, gameDir);
                return existing;
            }
        }

        JSONObject data = new JSONObject();
        data.put("name", profile.containerName);
        data.put("screenSize", profile.screenSize);
        data.put("graphicsDriver", profile.graphicsDriver);
        data.put("dxwrapper", profile.dxWrapper);
        data.put("audioDriver", profile.audioDriver);
        data.put("box64Preset", profile.box64Preset);
        data.put("envVars", profile.envVars);
        data.put("wincomponents", profile.winComponents);
        data.put("drives", "D:" + gameDir.getAbsolutePath());
        data.put("hudMode", 0);
        data.put("startupSelection", Container.STARTUP_SELECTION_ESSENTIAL);
        JSONObject extra = new JSONObject();
        if (payload != null) extra.put(PACK_ID_EXTRA, payload.packId);
        data.put("extraData", extra);

        final Container created = manager.createContainerSync(data);
        if (created == null) throw new IllegalStateException("容器创建失败");
        if (payload != null) PackagedPayload.checkedContainerRoot(context, created.getRootDir(), created.id);

        applySettings(created, profile, gameDir);
        created.saveData();
        verifyPackagedContainer(created, payload, gameDir);
        return created;
    }

    private static void verifyPackagedContainer(Container container, PackagedPayload payload, File d)
            throws Exception {
        if (payload == null) return;
        // Container.saveData() has no result; fail instead of starting with unpersisted D: settings.
        JSONObject saved = new JSONObject(FileUtils.readString(container.getConfigFile()));
        if (!payload.packId.equals(saved.getJSONObject("extraData").getString(PACK_ID_EXTRA))
                || !saved.getString("drives").equals("D:" + d.getAbsolutePath())
                || !saved.getString("screenSize").equals(payload.screenSize)) {
            throw new IOException("无法保存 APK 载荷运行容器");
        }
    }

    private static void applySettings(Container container, GameProfile profile, File gameDir) {
        container.setName(profile.containerName);
        container.setScreenSize(profile.screenSize);
        container.setGraphicsDriver(profile.graphicsDriver);
        container.setDXWrapper(profile.dxWrapper);
        // ddraw 的实现来源（d7vk / wined3d / cnc-ddraw），格式见 DXWrappers.parseConfigs
        if (profile.ddrawWrapper != null && !profile.ddrawWrapper.isEmpty()) {
            container.setDXWrapperConfig("ddrawWrapper=" + profile.ddrawWrapper);
        }
        container.setAudioDriver(profile.audioDriver);
        container.setBox64Preset(profile.box64Preset);
        container.setEnvVars(profile.envVars);
        container.setWinComponents(profile.winComponents);
        container.setDrives("D:" + gameDir.getAbsolutePath());
        container.putExtra("forceFullscreen", profile.forceFullscreen ? "1" : null);

        seed3DAcceleration(container, profile);
    }

    /**
     * PvZ 的「3D 加速」不是查询设备能力，而是真渲染一帧加法混合再读回像素比对。
     * 我们的 GL 路径（wined3d → Gladio）让它读回结果不匹配，于是它写下：
     *
     *   [Software\\PopCap\\PlantsVsZombies\\Test3D]
     *   "FailureReason"="Additive blend not supported."
     *
     * 之后每次启动都据此关闭 3D —— 而缺少 3D 会导致游戏内大量贴图崩坏。
     * 这里把这份缓存的自检记录改成「通过」，让它真正启用 3D 渲染路径。
     */
    private static void seed3DAcceleration(Container container, GameProfile profile) {
        if (!profile.force3DAcceleration) return;
        try (WineRegistryEditor editor = new WineRegistryEditor(
                new File(container.getRootDir(), ".wine/user.reg"))) {
            final String key = "Software\\PopCap\\PlantsVsZombies\\Test3D";
            editor.setStringValue(key, "FailureReason", "");
            editor.setStringValue(key, "Warning", "");
            editor.setDwordValue(key, "Version", 2);
            editor.setDwordValue(key, "MinVidMemory", 6);
            editor.setDwordValue(key, "RecVidMemory", 14);
        }
        catch (Exception ignored) {
        }
    }
}

