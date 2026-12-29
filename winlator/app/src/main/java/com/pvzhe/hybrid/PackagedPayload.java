package com.pvzhe.hybrid;

import android.content.Context;
import android.content.res.AssetManager;
import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
import android.util.JsonReader;
import android.util.JsonToken;
import android.util.Log;

import com.winlator.xenvironment.RootFS;
import com.winlator.container.Container;
import com.winlator.core.FileUtils;
import com.winlator.core.GPUHelper;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.StringReader;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/** Validated APK inputs deployed inside the application's private Wine container. */
final class PackagedPayload {
    static final String ASSET_DIR = "packaged";
    private static final String MANIFEST = "pack.json";
    private static final String TAG = "PackagedPayload";
    private static final String STATE_NAME = "installed.json";
    private static final int MAX_MANIFEST = 16 * 1024 * 1024;
    private static final int MAX_STATE = 2 * MAX_MANIFEST;

    final String packId;
    final String appId;
    final String exe;
    private final String command;
    final String cwd;
    final String screenSize;
    final boolean presentFlipInvert;
    final boolean nativeFullscreen;
    final boolean autoPresentFlip;
    final boolean classicTuning;
    final boolean optimizedClassic, glesScene, cmpBox64, legacyD3D7;
    private final boolean dx11, panVk;
    private final String dx11Config;
    private final Entry cmpBinary;
    private final Entry[] legacyModules;
    final String controlsJson;
    final JSONArray exports;
    private final String manifestSha256;
    private final List<Entry> files;
    private final List<Entry> initialFiles = new ArrayList<>();
    private final String registry;
    private final boolean payloadLayout;

    static boolean exists(Context context) {
        try {
            String[] names = context.getAssets().list(ASSET_DIR);
            if (names != null) {
                for (String name : names) if (MANIFEST.equals(name)) return true;
            }
            return false;
        } catch (IOException e) {
            // An unreadable packaged asset directory must not silently select the PvZ mode.
            throw new IllegalStateException("无法检查 APK 载荷", e);
        }
    }

    static PackagedPayload load(Context context) throws IOException {
        try (InputStream in = context.getAssets().open(ASSET_DIR + "/" + MANIFEST)) {
            String text = readText(in, MAX_MANIFEST);
            PackagedPayload payload = new PackagedPayload(parseJson(text), hex(newDigest().digest(text.getBytes(StandardCharsets.UTF_8))));
            require(context.getPackageName().equals(payload.appId), "APK 载荷的应用 ID 与安装 ID 不符");
            return payload;
        } catch (JSONException e) {
            throw new IOException("APK 载荷清单无效: " + e.getMessage(), e);
        }
    }

    private PackagedPayload(JSONObject manifest, String manifestSha256) throws JSONException, IOException {
        this.manifestSha256 = manifestSha256;
        require(integer(manifest, "schemaVersion") == 1, "不支持的 schemaVersion");
        packId = string(manifest, "packId");
        require(packId.matches("[a-z0-9][a-z0-9._-]{0,95}"), "非法 packId");
        JSONObject app = manifest.getJSONObject("app");
        appId = string(app, "id");
        registry = registryData(manifest.has("registry") ? manifest.getJSONArray("registry") : new JSONArray());
        for (String field : new String[]{"id", "name", "icon", "versionName"}) {
            require(!string(app, field).trim().isEmpty(), "app." + field + " 为空");
        }
        long version = integer(app, "versionCode");
        require(version >= 1 && version <= 2100000000, "非法 app.versionCode");

        JSONObject runtime = manifest.has("runtime") ? manifest.getJSONObject("runtime") : new JSONObject();
        nativeFullscreen = runtime.optBoolean("nativeFullscreen", false);
        String tuning = runtime.has("tuning") ? string(runtime, "tuning") : "default";
        cmpBox64 = runtime.has("box64");
        String box64 = cmpBox64 ? string(runtime, "box64") : null;
        require(cmpBox64 == runtime.has("box64Binary") &&
                (!cmpBox64 || "cmp".equals(box64) || "scan".equals(box64)), "非法 Box64 运行库配置");
        cmpBinary = cmpBox64 ? new Entry("box64", fingerprint(runtime.getJSONObject("box64Binary"))) : null;
        glesScene = "pvz-classic-gles".equals(tuning);
        legacyD3D7 = runtime.has("legacyD3D7");
        require(!legacyD3D7 || glesScene, "旧版 D3D7 入口需要 GLES 渲染器");
        legacyModules = legacyD3D7 ? new Entry[2] : null;
        if (legacyD3D7) {
            JSONObject modules = runtime.getJSONObject("legacyD3D7");
            for (int i = 0; i < D3D7_NAMES.length; i++) {
                String name = D3D7_NAMES[i];
                legacyModules[i] = new Entry(name, fingerprint(modules.getJSONObject(name)));
            }
        }
        optimizedClassic = glesScene || "pvz-classic-optimized".equals(tuning) || "pvz-classic-renderer".equals(tuning);
        classicTuning = optimizedClassic || "pvz-classic".equals(tuning);
        require(classicTuning || "default".equals(tuning), "非法 runtime.tuning");
        controlsJson = manifest.has("controls") ? manifest.getJSONObject("controls").toString() : null;
        exports = manifest.has("exports") ? manifest.getJSONArray("exports") : new JSONArray();
        require(!runtime.has("profile") || "wined3d-gladio".equals(string(runtime, "profile")),
                "不支持的 runtime.profile");
        Object flip = runtime.opt("presentFlipInvert");
        autoPresentFlip = "auto".equals(flip);
        require(flip == null || flip instanceof Boolean || autoPresentFlip, "非法 runtime.presentFlipInvert");
        presentFlipInvert = Boolean.TRUE.equals(flip);
        screenSize = runtime.has("screenSize") ? string(runtime, "screenSize") : "1080x600";
        require(screenSize.matches("[1-9][0-9]{0,3}x[1-9][0-9]{0,3}"), "非法 runtime.screenSize");
        String[] pixels = screenSize.split("x");
        require(Integer.parseInt(pixels[0]) <= 8192 && Integer.parseInt(pixels[1]) <= 8192,
                "runtime.screenSize 超出范围");

        JSONObject launch = manifest.getJSONObject("launch");
        payloadLayout = "payload".equals(manifest.optString("layout"));
        require(launch.getJSONArray("args").length() == 0, "Phase 1 不支持 launch.args");
        exe = launchPath(string(launch, "exe"));
        command = launch.has("exec") ? string(launch, "exec") : "";
        require(command.length() < 4096 && command.indexOf('\0') < 0
                && command.indexOf('\r') < 0 && command.indexOf('\n') < 0, "启动命令无效或过长");
        require(fold(exe).endsWith(".exe"), "launch.exe 必须是 EXE 文件");
        cwd = launch.has("cwd") ? launchPath(string(launch, "cwd")) : exe.substring(0, exe.lastIndexOf('/'));
        if (payloadLayout) {
            require(cwd.startsWith("D") && exe.startsWith(cwd + "/"), "游戏目录必须位于 D 盘并包含启动文件");
        }

        files = new ArrayList<>();
        Set<String> overlays = new HashSet<>();
        if (manifest.has("overlays")) {
            JSONArray values = manifest.getJSONArray("overlays");
            for (int i = 0; i < values.length(); i++) {
                String path = values.getString(i);
                require(path.startsWith("C/") && overlays.add(path), "无效的覆盖路径: " + path);
            }
        }
        Map<String, String> spellings = new HashMap<>();
        Map<String, Boolean> isFile = new HashMap<>();
        JSONArray entries = manifest.getJSONArray("files");
        for (int i = 0; i < entries.length(); i++) {
            JSONObject item = entries.getJSONObject(i);
            String path = string(item, "path");
            require(path.startsWith("C/") || path.startsWith("D/"), "非法载荷盘符: " + path);
            if (payloadLayout) {
                require(path.startsWith(cwd + "/") || overlays.contains(path), "文件在游戏目录和覆盖范围之外");
            }
            String[] parts = path.split("/", -1);
            if ("C".equals(parts[0]) && "windows".equals(fold(parts[1]))) {
                require(overlays.contains(path) && !fold(path).matches("c/windows/pack-launch[.](exe|dat)"),
                        "受保护的启动器或系统路径: " + path);
            }
            String prefix = parts[0];
            for (int j = 0; j < parts.length; j++) {
                if (j > 0) {
                    validateComponent(parts[j]);
                    prefix += "/" + parts[j];
                }
                String key = fold(prefix);
                boolean leaf = j == parts.length - 1;
                String previous = spellings.putIfAbsent(key, prefix);
                Boolean previousType = isFile.putIfAbsent(key, leaf);
                require(previous == null || (previous.equals(prefix) && !previousType && !leaf),
                        "载荷路径重复或存在大小写/文件目录冲突: " + path);
            }
            Entry entry = new Entry(path, fingerprint(item));
            if (overlays.contains(path)) initialFiles.add(entry);
            else files.add(entry);
        }
        for (String path : overlays) {
            require(path.equals(spellings.get(fold(path))) && Boolean.TRUE.equals(isFile.get(fold(path))),
                    "清单缺少覆盖文件: " + path);
        }
        require(exe.equals(spellings.get(fold(exe))) && Boolean.TRUE.equals(isFile.get(fold(exe))),
                "launch.exe 未按准确大小写列入 files");
        require(cwd.equals(spellings.get(fold(cwd))) && Boolean.FALSE.equals(isFile.get(fold(cwd))),
                "launch.cwd 必须是载荷目录，并与载荷大小写一致");
        dx11 = runtime.has("dx11");
        JSONObject d3d = dx11 ? runtime.getJSONObject("dx11") : null;
        dx11Config = dx11 && d3d.has("config") ? string(d3d, "config") : null;
        panVk = dx11 && glesScene && dx11Config != null && d3d.optBoolean("panvk", false);
        if (dx11) {
            require(payloadLayout && !legacyD3D7 && (!classicTuning || (glesScene && dx11Config != null)),
                    "DX11 与渲染配置不兼容");
            if (dx11Config != null) {
                validateComponent(dx11Config);
                String path = cwd + "/" + dx11Config;
                require(fold(dx11Config).endsWith(".ini") && path.equals(spellings.get(fold(path)))
                        && Boolean.TRUE.equals(isFile.get(fold(path))), "无效的 DX11 配置路径");
            }
        }
    }

    // Each value is a fixed sequence of NUL-terminated UTF-16 fields for the Wine helper.
    // No shell, .reg parsing, or offline editing of user.reg while Wine may be running.
    private String registryData(JSONArray rows) throws IOException, JSONException {
        require(rows.length() <= 256, "注册表项目过多");
        StringBuilder out = new StringBuilder();
        Set<String> seen = new HashSet<>();
        for (int i = 0; i < rows.length(); i++) {
            JSONObject row = rows.getJSONObject(i);
            String key = string(row, "key"), name = string(row, "name");
            String kind = string(row, "type");
            require(key.startsWith("HKCU\\") || key.startsWith("HKLM\\"), "注册表根键无效");
            String subkey = key.substring(5);
            require(!subkey.isEmpty() && subkey.length() <= 255 && !subkey.endsWith("\\")
                    && !subkey.startsWith("\\") && !subkey.contains("\\\\") && !subkey.contains("/")
                    && name.length() <= 255 && key.indexOf(0) < 0 && name.indexOf(0) < 0, "注册表路径无效");
            String value;
            if ("REG_DWORD".equals(kind)) {
                long number = integer(row, "value");
                require(number >= 0 && number <= 0xffffffffL, "注册表 DWORD 越界");
                value = String.format(Locale.ROOT, "%08x", number);
            } else if ("REG_BINARY".equals(kind)) {
                value = string(row, "value");
                require(!value.isEmpty() && value.length() <= 4096 && value.length() % 2 == 0
                        && value.matches("[0-9a-f]+"), "非法 REG_BINARY 十六进制数据");
            } else {
                require(kind.equals("REG_SZ") || kind.equals("REG_EXPAND_SZ"), "注册表值类型无效");
                value = string(row, "value");
                require(value.length() <= 4096 && value.indexOf(0) < 0, "注册表字符串无效");
            }
            require(seen.add(fold(key) + '\0' + fold(name)), "注册表值重复");
            out.append(key).append('\0').append(name).append('\0').append(kind).append('\0').append(value).append('\0');
        }
        return out.toString();
    }

    String exeDos() { return toDos(exe); }
    String cwdDos() { return toDos(cwd); }

    private static String toDos(String path) {
        return path.charAt(0) + ":\\" + (path.length() == 1 ? "" : path.substring(2).replace('/', '\\'));
    }

    private static String launchPath(String value) throws IOException {
        require(value.startsWith("C:/") || value.startsWith("D:/"), "非法启动盘符: " + value);
        if (value.length() == 3) return value.substring(0, 1);
        String relative = value.substring(3);
        for (String component : relative.split("/", -1)) {
            validateComponent(component);
            for (int i = 0; i < component.length(); i++) {
                require("';&%!^$`()".indexOf(component.charAt(i)) < 0, "非法启动路径: " + value);
            }
        }
        return value.charAt(0) + "/" + relative;
    }

    private static void validateComponent(String value) throws IOException {
        require(!value.isEmpty() && !value.endsWith(".") && !value.endsWith(" "), "非法路径组件: " + value);
        for (int i = 0; i < value.length();) {
            int cp = value.codePointAt(i);
            int type = Character.getType(cp);
            require(type != Character.CONTROL && type != Character.FORMAT && type != Character.SURROGATE
                            && "<>:\"/\\|?*".indexOf(cp) < 0,
                    "非法路径组件: " + value);
            i += Character.charCount(cp);
        }
        String base = value.split("\\.", 2)[0].trim();
        require(!fold(base).matches("con|prn|aux|nul|conin\\$|conout\\$|(?:com|lpt)[1-9¹²³]"),
                "保留的 Windows 文件名: " + value);
    }

    private static String fold(String text) {
        return Normalizer.normalize(text, Normalizer.Form.NFC).toUpperCase(Locale.ROOT).toLowerCase(Locale.ROOT);
    }

    File preparePrivateRoot(Context context) throws IOException {
        File filesDir = context.getFilesDir().getCanonicalFile();
        Paths paths = new Paths();
        if (cmpBinary != null) {
            // Keep the stock runtime intact for upgrades that turn the option off.
            File dir = paths.directory(filesDir, GameProfile.CMP_DIRECTORY, true);
            File binary = paths.child(dir, "box64");
            int kind = type(binary);
            require(kind == 0 || kind == OsConstants.S_IFREG, "Box64 目标路径无效");
            if (kind == 0 || !cmpBinary.expected.matchesFile(binary)) {
                install(context.getAssets(), cmpBinary, binary, null, kind != 0);
            }
            require(binary.canExecute() || binary.setExecutable(true, true), "无法设置 Box64 执行权限");
        }
        File packs = paths.directory(filesDir, ASSET_DIR, true);
        File pack = paths.directory(packs, packId, true);
        return paths.directory(pack, "D", true);
    }

    static File checkedContainerRoot(Context context, File container, int id) throws IOException {
        Paths paths = new Paths();
        File filesDir = context.getFilesDir().getCanonicalFile();
        File root = paths.directory(filesDir, "rootfs", false);
        File home = paths.directory(root, "home", false);
        File actual = paths.directory(home, RootFS.USER + "-" + id, false);
        // Allow aliases in the Android data path itself, but not in the private rootfs descendants.
        require(actual.equals(container.getCanonicalFile()), "运行容器目录无效");
        require(type(paths.child(actual, ".container")) == OsConstants.S_IFREG, "运行容器配置无效");
        return actual;
    }

    /** The caller passes the actual container prefix, after the template and common DLLs are installed. */
    Dx11Switch.Backend deploy(Context context, File d, File container, int containerId, Provisioner.Progress progress)
            throws IOException, JSONException, android.content.pm.PackageManager.NameNotFoundException {
        Paths paths = new Paths();
        File wine = paths.directory(checkedContainerRoot(context, container, containerId), ".wine", false);
        File c = paths.directory(wine, "drive_c", false);
        File state = paths.child(d.getParentFile(), STATE_NAME);
        int stateType = type(state);
        require(stateType == 0 || stateType == OsConstants.S_IFREG, "载荷部署记录不是普通文件");
        String previousText = "";
        String classicDisplay = "";
        JSONObject previousFiles = new JSONObject();
        long apkUpdate = context.getPackageManager().getPackageInfo(appId, 0).lastUpdateTime;
        PayloadUpdate update = PayloadUpdate.INITIALIZE;
        if (stateType != 0) {
            try (InputStream in = new FileInputStream(state)) {
                previousText = readText(in, MAX_STATE);
            }
            JSONObject previous = parseJson(previousText);
            require(integer(previous, "schemaVersion") == 1 && packId.equals(string(previous, "packId")),
                    "载荷部署记录不匹配");
            update = PayloadUpdate.decide(integer(previous, "containerId") == containerId,
                    manifestSha256.equals(previous.optString("manifestSha256")),
                    apkUpdate == previous.optLong("apkUpdate", -1));
            if (!payloadLayout && previous.has("files")) previousFiles = previous.getJSONObject("files");
            if (update != PayloadUpdate.INITIALIZE) classicDisplay = previous.optString("classicDisplay", "");
        }

        if (payloadLayout && update != PayloadUpdate.RESTART) {
            // Resolve the parent without creating or traversing the old game itself.
            File target = paths.resolve(c, d, cwd, true, false);
            update.replaceGame(d.getParentFile(), target,
                    stage -> stageGame(context, stage, progress), PackagedPayload::publish);
            paths = new Paths(); // Never reuse directory listings across an exchange.
        }
        for (Entry entry : update.overlays(initialFiles)) {
            File target = paths.resolve(c, d, entry.path, true, true);
            int kind = type(target);
            require(kind == 0 || kind == OsConstants.S_IFREG, "覆盖目标不是普通文件: " + entry.path);
            install(context.getAssets(), entry, target, null, kind != 0);
            paths.remember(target);
        }
        // Both launch paths pass here. Recreate missing directories on every
        // launch, independently of the one-time overlay and registry defaults.
        ensureCExports(paths, c);
        JSONObject installed = payloadLayout ? null :
                deployDrives(context, paths, c, d, update, previousFiles, progress);
        File workDir = paths.resolve(c, d, cwd, false, cwd.startsWith("C/"));
        require(type(workDir) == OsConstants.S_IFDIR, "启动工作目录无效: " + cwd);
        require(type(paths.resolve(c, d, exe, true, exe.startsWith("C/"))) == OsConstants.S_IFREG,
                "启动文件不存在: " + exe);
        File windows = paths.directory(c, "windows", false);
        String defaults = update.initialUserSettings(registry);
        Dx11Switch.Backend backend = chooseBackend(context, workDir);
        boolean useDx11 = backend == Dx11Switch.Backend.TURNIP || backend == Dx11Switch.Backend.PANVK;
        boolean saveDisplay = glesScene && useDx11 && classicDisplay.isEmpty();
        boolean restoreDisplay = glesScene && backend == Dx11Switch.Backend.CLASSIC && !classicDisplay.isEmpty();
        if (!defaults.isEmpty() || saveDisplay || restoreDisplay) {
            File user = paths.child(wine, "user.reg");
            require(type(user) == OsConstants.S_IFREG, "Wine 用户注册表无效");
            String current;
            try (InputStream in = new FileInputStream(user)) {
                current = readText(in, MAX_STATE);
            }
            require(current.startsWith("WINE REGISTRY Version 2\n"), "Wine 用户注册表格式无效");
            String updated = current.endsWith(defaults) ? current : current + defaults;
            if (saveDisplay) classicDisplay = Dx11Switch.saveClassicDisplay(updated);
            if (restoreDisplay) updated = Dx11Switch.restoreClassicDisplay(updated, classicDisplay);
            if (!current.equals(updated)) {
                writeRuntimeFile(user, new java.io.ByteArrayInputStream(
                        updated.getBytes(StandardCharsets.UTF_8)));
            }
        }
        try (InputStream launcher = context.getAssets().open(ASSET_DIR + "/pack-launch.exe")) {
            writeRuntimeFile(paths.child(windows, "pack-launch.exe"), launcher);
        }
        File configFile = paths.child(windows, "pack-launch.dat");
        require(type(configFile) == 0 || type(configFile) == OsConstants.S_IFREG, "启动配置路径无效");
        String targetExe = exports.length() == 0 ? exeDos() : "?" + exeDos();
        require(targetExe.length() < 4096 && cwdDos().length() < 4096, "Windows 启动路径过长");
        byte[] launchConfig = update.launchData(targetExe, cwdDos(), command, registry, configFile);
        try (InputStream config = new java.io.ByteArrayInputStream(launchConfig)) {
            writeRuntimeFile(configFile, config);
        }

        JSONObject next = new JSONObject();
        next.put("schemaVersion", 1);
        next.put("packId", packId);
        next.put("manifestSha256", manifestSha256);
        next.put("apkUpdate", apkUpdate);
        next.put("containerId", containerId);
        if (!restoreDisplay && !classicDisplay.isEmpty()) next.put("classicDisplay", classicDisplay);
        if (installed != null) next.put("files", installed);
        String nextText = next.toString();
        if (!nextText.equals(previousText)) {
            File temporary = File.createTempFile(".pack-state-", ".tmp", state.getParentFile());
            try {
                try (FileOutputStream out = new FileOutputStream(temporary)) {
                    out.write(nextText.getBytes(StandardCharsets.UTF_8));
                    out.getFD().sync();
                }
                rename(temporary, state);
            } finally {
                cleanUp(temporary);
            }
        }
        return backend;
    }

    // The separate C/ and D/ layout supports mixed-use drives, not a dedicated game root.
    private JSONObject deployDrives(Context context, Paths paths, File c, File d, PayloadUpdate update,
                                    JSONObject previousFiles, Provisioner.Progress progress)
            throws IOException, JSONException {
        JSONObject installed = new JSONObject();
        int processed = 0;
        int lastPercent = 90;
        for (Entry entry : files) {
            File target = paths.resolve(c, d, entry.path, true, false);
            JSONObject previousEntry = previousFiles.optJSONObject(entry.path);
            Fingerprint prior = previousEntry == null ? null : fingerprint(previousEntry);
            JSONObject oldOwner = previousEntry == null ? null : previousEntry.optJSONObject("owned");
            Fingerprint owned = oldOwner != null && (entry.path.charAt(0) == 'D' || update != PayloadUpdate.INITIALIZE)
                    ? fingerprint(oldOwner) : null;

            int kind = type(target);
            require(kind == 0 || kind == OsConstants.S_IFREG, "载荷目标不是普通文件: " + entry.path);
            if (kind == 0) {
                install(context.getAssets(), entry, target, null);
                paths.remember(target);
                owned = entry.expected;
            } else if (!entry.expected.same(prior)) {
                if (owned != null && !entry.expected.same(owned) && owned.matchesFile(target)) {
                    if (install(context.getAssets(), entry, target, owned)) {
                        owned = entry.expected;
                    } else {
                        Log.w(TAG, "保留部署期间发生变化的文件: " + entry.path);
                    }
                } else {
                    // Validate the declared resource even if an existing file prevents installation.
                    verifyAsset(context.getAssets(), entry, null);
                    if (!entry.expected.matchesFile(target)) {
                        Log.w(TAG, "保留现有载荷冲突文件: " + entry.path);
                    }
                }
            }
            // An unchanged declaration never triggers an overwrite. Keep the last deployed hash so
            // a future update can tell untouched payload from user-modified files on demand.
            JSONObject record = entry.expected.toJson();
            if (owned != null) record.put("owned", owned.toJson());
            installed.put(entry.path, record);

            if (entry.path.equals(exe)) {
                require(entry.expected.matchesFile(target), "启动 EXE 与清单不符（保留现有文件）: " + exe);
            }
            int percent = 91 + (int) (8L * ++processed / files.size());
            if (percent != lastPercent) {
                progress.onProgress("正在部署 APK 载荷", percent);
                lastPercent = percent;
            }
        }
        return installed;
    }

    void stageGame(Context context, File stage, Provisioner.Progress progress) throws IOException {
        AssetManager assets = context.getAssets();
        Paths paths = new Paths();
        int count = 0, lastPercent = 90;
        for (Entry entry : files) {
            String relative = "D" + entry.path.substring(cwd.length());
            File target = paths.resolve(null, stage, relative, true, false);
            install(assets, entry, target, null);
            paths.remember(target);
            int percent = 91 + (int) (8L * ++count / files.size());
            if (percent != lastPercent) progress.onProgress("正在安装游戏文件", percent);
            lastPercent = percent;
        }
    }

    private Dx11Switch.Backend chooseBackend(Context context, File workDir) {
        if (!dx11) return Dx11Switch.Backend.CLASSIC;
        Dx11Switch.Mode mode = Dx11Switch.Mode.ON;
        if (dx11Config != null) {
            File ini = new File(workDir, dx11Config);
            try {
                if (type(ini) != OsConstants.S_IFREG || ini.length() > 65536)
                    return Dx11Switch.Backend.INVALID_CONFIG;
                mode = Dx11Switch.readMode(java.nio.file.Files.readAllBytes(ini.toPath()));
            } catch (IOException e) {
                Log.w(TAG, "Cannot read DX11 configuration", e);
                return Dx11Switch.Backend.INVALID_CONFIG;
            }
        }
        boolean adreno = mode == Dx11Switch.Mode.ON && GPUHelper.getAdrenoModelId(context) != 0;
        boolean candidate = mode == Dx11Switch.Mode.ON && !adreno && panVk && PanVkRuntime.candidate(context);
        return Dx11Switch.select(mode, adreno, candidate, () -> PanVkRuntime.prepare(context, exe));
    }

    File hostExe(File container, File d) { return hostPath(container, d, exe); }
    File hostCwd(File container, File d) { return hostPath(container, d, cwd); }

    private List<File> entryPoints(File driveD) {
        List<File> paths = new ArrayList<>();
        paths.add(hostExe(null, driveD));
        String launcher = command.replaceFirst("^\\.\\\\", "").replace("\"", "").replace('\\', '/');
        if (launcher.matches("(?i)[^:/]+[.](exe|bat|cmd)")) paths.add(new File(hostCwd(null, driveD), launcher));
        return paths;
    }

    void checkGameFiles(File driveD, File current, File staged) throws IOException {
        for (File entry : entryPoints(driveD)) {
            if (!entry.toPath().startsWith(current.toPath())) continue;
            String relative = current.toPath().relativize(entry.toPath()).toString();
            File target = new Paths().resolve(null, staged, "D/" + relative, true, true);
            require(type(target) == OsConstants.S_IFREG, "无法移除游戏主程序或启动器");
            if (entry.equals(hostExe(null, driveD))) require(target.equals(new File(staged, relative)), "无法修改主程序名称");
        }
    }

    void checkMove(File driveD, List<File> entries) throws IOException {
        for (File required : entryPoints(driveD)) {
            String path = fold(required.getPath());
            for (File item : entries) {
                String source = fold(item.getPath());
                require(!path.equals(source) && !path.startsWith(source + "/"), "无法移动游戏主程序或启动器");
            }
        }
    }

    private static File hostPath(File container, File d, String path) {
        File root = path.charAt(0) == 'C' ? new File(container, ".wine/drive_c") : d;
        return path.length() == 1 ? root : new File(root, path.substring(2));
    }

    private static boolean install(AssetManager assets, Entry entry, File target, Fingerprint replaceOnly)
            throws IOException {
        return install(assets, entry, target, replaceOnly, false);
    }

    private static boolean install(AssetManager assets, Entry entry, File target, Fingerprint replaceOnly, boolean overlay)
            throws IOException {
        File parent = target.getParentFile();
        require(parent.getUsableSpace() >= entry.expected.size, "可用空间不足: " + entry.path);
        File temporary = File.createTempFile(".pack-file-", ".tmp", parent);
        try {
            try (FileOutputStream out = new FileOutputStream(temporary)) {
                verifyAsset(assets, entry, out);
                out.getFD().sync();
            }
            if (overlay) {
                require(type(target) == OsConstants.S_IFREG, "覆盖目标在部署期间改变: " + entry.path);
                rename(temporary, target);
            } else if (replaceOnly != null) {
                // Verification/copying can take a while. Confirm the old bytes still match before replacing.
                if (type(target) != OsConstants.S_IFREG || !replaceOnly.matchesFile(target)) return false;
                rename(temporary, target);
            } else {
                // Publish without clobbering a file created after the existence check.
                publish(temporary, target, false);
            }
            return true;
        } finally {
            cleanUp(temporary);
        }
    }

    private static final String[] D3D7_NAMES = {"ddraw.dll", "d3dim700.dll"};

    // Older font modules load absolute system DLL paths. Run after Winlator's DX
    // setup, using verified APK bytes and only replacing Wine or our own copies.
    static void syncD3D7(Context context, Container container, RootFS root, boolean enable) throws IOException {
        String previous = container.getExtra("pvzD3D7");
        if (!enable && previous.isEmpty()) return;
        Entry[] pair = enable ? load(context).legacyModules : null;
        require(!enable || pair != null, "缺少旧版 D3D7 组件");
        String[] names = D3D7_NAMES;
        File[] targets = new File[2], originals = new File[2];
        File wine = new File(root.getRootDir(), root.getWinePath());
        File system = new File(root.getRootDir(), RootFS.WINEPREFIX + "/drive_c/windows/syswow64");
        String[] hashes = previous.split(",");
        for (int i = 0; i < names.length; i++) {
            File target = targets[i] = new File(system, names[i]);
            File stock = originals[i] = new File(wine, "lib/wine/i386-windows/" + names[i]);
            require(type(target) == OsConstants.S_IFREG && type(stock) == OsConstants.S_IFREG, "非法 Wine 组件路径");
            if (enable && pair[i].expected.matchesFile(target)) continue;
            if (FileUtils.contentEquals(stock, target)) continue;
            if (hashes.length == 2 && hashes[i].matches("[0-9a-f]{64}") &&
                    new Fingerprint(target.length(), hashes[i]).matchesFile(target)) continue;
            Log.w(TAG, "保留自定义 Wine 组件，跳过旧版 D3D7 适配: " + names[i]);
            return;
        }
        for (int i = 0; i < names.length; i++) {
            if (enable) {
                if (!pair[i].expected.matchesFile(targets[i]))
                    install(context.getAssets(), pair[i], targets[i], null, true);
            } else {
                try (InputStream in = new FileInputStream(originals[i])) {
                    writeRuntimeFile(targets[i], in);
                }
            }
        }
        String next = enable ? pair[0].expected.hex + "," + pair[1].expected.hex : "";
        if (!previous.equals(next)) {
            container.putExtra("pvzD3D7", next);
            container.saveData();
        }
    }

    private static void writeRuntimeFile(File target, InputStream input) throws IOException {
        int kind = type(target);
        require(kind == 0 || kind == OsConstants.S_IFREG, "运行库目标不是普通文件: " + target);
        File temp = File.createTempFile(".pack-launch-", ".tmp", target.getParentFile());
        try {
            try (FileOutputStream out = new FileOutputStream(temp)) {
                byte[] buf = new byte[8192];
                for (int n; (n = input.read(buf)) != -1;) out.write(buf, 0, n);
                out.getFD().sync();
            }
            rename(temp, target);
        } finally {
            cleanUp(temp);
        }
    }

    static { System.loadLibrary("winlator"); }

    private File exportDriveC(Context context, int containerId, Paths paths) throws IOException {
        File files = context.getFilesDir().getCanonicalFile();
        File container = new File(files, "rootfs/home/" + RootFS.USER + "-" + containerId);
        File wine = paths.directory(checkedContainerRoot(context, container, containerId), ".wine", false);
        return paths.directory(wine, "drive_c", false);
    }

    // Android may resume a task by recreating its top activity without BootActivity.
    void ensureCExports(Context context, int containerId) throws IOException, JSONException {
        Paths paths = new Paths();
        ensureCExports(paths, exportDriveC(context, containerId, paths));
    }

    private void ensureCExports(Paths paths, File c) throws IOException, JSONException {
        for (int i = 0; i < exports.length(); i++) {
            String path = string(exports.getJSONObject(i), "path");
            if (path.startsWith("C/")) ensureExportDirectory(paths, c, path);
        }
    }

    File exportRoot(Context context, int containerId, int index) throws IOException, JSONException {
        Paths paths = new Paths();
        String path = string(exports.getJSONObject(index), "path");
        File c = exportDriveC(context, containerId, paths);
        if (path.startsWith("C/")) return ensureExportDirectory(paths, c, path);
        File files = context.getFilesDir().getCanonicalFile();
        File pack = paths.directory(paths.directory(files, ASSET_DIR, false), packId, false);
        return ensureExportDirectory(paths, paths.directory(pack, "D", false), path);
    }

    private File ensureExportDirectory(Paths paths, File dir, String path) throws IOException {
        String key = fold(path);
        require(payloadLayout && ((path.startsWith("C/") && !key.equals("c/windows") && !key.startsWith("c/windows/"))
                || (path.startsWith("D/") && (key.equals(fold(cwd)) || key.startsWith(fold(cwd) + "/")))),
                "未开放此目录");
        for (String part : path.substring(2).split("/", -1)) {
            validateComponent(part);
            String match = paths.names(dir).get(fold(part));
            require(match == null || !match.isEmpty(), "目录存在重名");
            dir = paths.directory(dir, match == null ? part : match, true);
        }
        return dir;
    }

    static void publish(File source, File target, boolean exchange) throws IOException {
        int error = renameAtomic(utf8Path(source), utf8Path(target), exchange);
        if (error != 0) throw new IOException("无法安装载荷: " + target, new ErrnoException("renameat2", error));
    }

    private static native int renameAtomic(byte[] source, byte[] target, boolean exchange);

    static long creationTime(File file) {
        return birthTimeMillis(utf8Path(file));
    }

    private static native long birthTimeMillis(byte[] path);

    private static byte[] utf8Path(File path) {
        return (path.getAbsolutePath() + '\0').getBytes(StandardCharsets.UTF_8);
    }

    private static void verifyAsset(AssetManager assets, Entry entry, OutputStream out) throws IOException {
        try (InputStream in = assets.open(ASSET_DIR + "/blobs/" + entry.expected.hex, AssetManager.ACCESS_STREAMING)) {
            require(entry.expected.matches(in, out), "APK 载荷大小或 SHA-256 校验失败: " + entry.path);
        }
    }

    private static void rename(File source, File target) throws IOException {
        try {
            Os.rename(source.getAbsolutePath(), target.getAbsolutePath());
        } catch (ErrnoException e) {
            throw new IOException("无法替换载荷文件: " + target, e);
        }
    }

    private static void cleanUp(File f) {
        if (f.exists() && !f.delete()) Log.w(TAG, "无法清理载荷临时文件: " + f);
    }

    private static int type(File path) throws IOException {
        try {
            return Os.lstat(path.getAbsolutePath()).st_mode & OsConstants.S_IFMT;
        } catch (ErrnoException e) {
            if (e.errno == OsConstants.ENOENT) return 0;
            throw new IOException("无法检查路径: " + path, e);
        }
    }

    /** Refuse existing case aliases, symlink directories and file/directory mismatches. */
    private static final class Paths {
        private final Map<File, Map<String, String>> directories = new HashMap<>();

        File resolve(File c, File d, String path, boolean leafIsFile, boolean windowsCase) throws IOException {
            File current = path.charAt(0) == 'C' ? c : d;
            String[] parts = path.split("/");
            for (int i = 1; i < parts.length; i++) {
                if (windowsCase) {
                    String actual = names(current).get(fold(parts[i]));
                    require(actual == null || !actual.isEmpty(), "大小写冲突: " + path);
                    if (actual != null) parts[i] = actual;
                }
                current = leafIsFile && i == parts.length - 1
                        ? child(current, parts[i]) : directory(current, parts[i], leafIsFile);
            }
            return current;
        }

        File directory(File parent, String name, boolean create) throws IOException {
            File result = child(parent, name);
            int kind = type(result);
            if (kind == 0 && create) {
                require(result.mkdir(), "无法创建私有载荷目录: " + result);
                remember(result);
            } else {
                require(kind == OsConstants.S_IFDIR, "载荷目标目录无效或含符号链接: " + result);
            }
            return result;
        }

        File child(File parent, String name) throws IOException {
            String existing = names(parent).get(fold(name));
            require(existing == null || existing.equals(name), "现有文件与载荷路径大小写冲突: " + new File(parent, name));
            return new File(parent, name);
        }

        void remember(File file) throws IOException {
            names(file.getParentFile()).put(fold(file.getName()), file.getName());
        }

        private Map<String, String> names(File directory) throws IOException {
            Map<String, String> index = directories.get(directory);
            if (index != null) return index;
            String[] list = directory.list();
            require(list != null, "无法读取载荷目录: " + directory);
            index = new HashMap<>();
            for (String name : list) {
                // Empty value marks an ambiguous spelling; unrelated collisions are not touched.
                String key = fold(name);
                if (index.putIfAbsent(key, name) != null) index.put(key, "");
            }
            directories.put(directory, index);
            return index;
        }
    }

    private static final class Entry {
        final String path;
        final Fingerprint expected;

        Entry(String path, Fingerprint expected) {
            this.path = path;
            this.expected = expected;
        }
    }

    private static final class Fingerprint {
        final long size;
        final byte[] hash;
        final String hex;

        Fingerprint(long size, String hex) {
            this.size = size;
            this.hex = hex;
            hash = new byte[32];
            for (int i = 0; i < hash.length; i++) {
                hash[i] = (byte) Integer.parseInt(hex.substring(2 * i, 2 * i + 2), 16);
            }
        }

        boolean same(Fingerprint other) {
            return other != null && size == other.size && hex.equals(other.hex);
        }

        boolean matchesFile(File file) throws IOException {
            if (file.length() != size) return false;
            try (InputStream in = new FileInputStream(file)) {
                return matches(in, null);
            }
        }

        boolean matches(InputStream in, OutputStream out) throws IOException {
            MessageDigest digest = newDigest();
            byte[] buffer = new byte[64 * 1024];
            long remaining = size;
            int n;
            while ((n = in.read(buffer)) != -1) {
                if (n > remaining) return false;
                remaining -= n;
                digest.update(buffer, 0, n);
                if (out != null) out.write(buffer, 0, n);
            }
            return remaining == 0 && MessageDigest.isEqual(hash, digest.digest());
        }

        JSONObject toJson() throws JSONException {
            return new JSONObject().put("sha256", hex).put("size", size);
        }
    }

    private static MessageDigest newDigest() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException e) {
            throw new AssertionError("SHA-256 unavailable", e);
        }
    }

    private static String hex(byte[] bytes) {
        char[] result = new char[bytes.length * 2];
        final String digits = "0123456789abcdef";
        for (int i = 0; i < bytes.length; ++i) {
            int value = bytes[i] & 0xff;
            result[2 * i] = digits.charAt(value >>> 4);
            result[2 * i + 1] = digits.charAt(value & 15);
        }
        return new String(result);
    }

    private static Fingerprint fingerprint(JSONObject obj) throws JSONException, IOException {
        String hash = string(obj, "sha256");
        long size = integer(obj, "size");
        require(hash.matches("[0-9a-fA-F]{64}") && size >= 0, "非法载荷 SHA-256 或文件大小");
        return new Fingerprint(size, hash.toLowerCase(Locale.ROOT));
    }

    private static String string(JSONObject obj, String key) throws JSONException, IOException {
        Object v = obj.get(key);
        require(v instanceof String, key + " 必须是字符串");
        return (String) v;
    }

    private static long integer(JSONObject obj, String key) throws JSONException, IOException {
        Object v = obj.get(key);
        require(v instanceof Integer || v instanceof Long, key + " 必须是整数");
        return ((Number) v).longValue();
    }

    private static String readText(InputStream in, int limit) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buffer = new byte[16 * 1024];
        int n;
        while ((n = in.read(buffer)) != -1) {
            require(n <= limit - out.size(), "载荷清单或记录过大");
            out.write(buffer, 0, n);
        }
        return StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(out.toByteArray())).toString();
    }

    // Android JSONObject(String) accepts some non-JSON input (including bytes after the object).
    private static JSONObject parseJson(String text) throws IOException, JSONException {
        try (JsonReader reader = new JsonReader(new StringReader(text))) {
            Object value = readJsonValue(reader, 0);
            require(value instanceof JSONObject && reader.peek() == JsonToken.END_DOCUMENT, "无效的 JSON 清单或记录");
            return (JSONObject) value;
        }
    }

    private static Object readJsonValue(JsonReader reader, int depth) throws IOException, JSONException {
        require(depth <= 64, "载荷清单或记录嵌套过深");
        switch (reader.peek()) {
            case BEGIN_OBJECT:
                JSONObject object = new JSONObject();
                reader.beginObject();
                while (reader.hasNext()) {
                    String name = reader.nextName();
                    require(!object.has(name), "重复的 JSON 字段: " + name);
                    object.put(name, readJsonValue(reader, depth + 1));
                }
                reader.endObject();
                return object;
            case BEGIN_ARRAY:
                JSONArray array = new JSONArray();
                reader.beginArray();
                while (reader.hasNext()) array.put(readJsonValue(reader, depth + 1));
                reader.endArray();
                return array;
            case STRING:
                return reader.nextString();
            case NUMBER:
                String number = reader.nextString();
                try {
                    // Fractional control positions and opacity are valid. Keep
                    // integers exact so integer-only fields still reject doubles.
                    if (number.indexOf('.') < 0 && number.indexOf('e') < 0 && number.indexOf('E') < 0)
                        return Long.valueOf(number);
                    double fraction = Double.parseDouble(number);
                    require(Double.isFinite(fraction), "无效的 JSON 数值");
                    return fraction;
                } catch (NumberFormatException e) {
                    throw new IOException("无效的 JSON 数值", e);
                }
            case BOOLEAN:
                return reader.nextBoolean();
            case NULL:
                reader.nextNull();
                return JSONObject.NULL;
            default:
                throw new IOException("无效的 JSON 清单或记录");
        }
    }

    private static void require(boolean condition, String message) throws IOException {
        if (!condition) throw new IOException(message);
    }
}
