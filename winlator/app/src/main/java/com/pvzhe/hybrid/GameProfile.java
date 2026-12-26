package com.pvzhe.hybrid;

import android.content.Context;
import android.os.Environment;

import com.winlator.container.Container;
import com.winlator.core.FileUtils;
import com.winlator.core.KeyValueSet;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/**
 * 游戏配置档。
 *
 * 设计要点：Winlator 在不同芯片/分辨率上稳定性差异极大，所以容器参数一律不写死，
 * 而是走「默认档 + 设备覆盖 + 降级阶梯」三层：
 *
 *   1. assets/pvzhe/config.json        出厂默认
 *   2. /sdcard/PvZHE/config.json       用户/远程可覆盖（不用重装 APK）
 *   3. deviceOverrides[]               按 GPU 家族自动选驱动
 *   4. fallbackLadder[]                启动失败时逐级降档
 */
public class GameProfile {
    public static final String CMP_DIRECTORY = "box64-cmp";

    public static final String EXTERNAL_DIR_NAME = "PvZHE";

    public final File externalDir;
    public final String exeName;
    public final String assetPayloadPath;
    final PackagedPayload packagedPayload;

    public String containerName = "pvzhe";
    /** 静态游戏资源位置：external（默认）或 private；不迁移 Wine 前缀/存档。 */
    public String gameStorage = "private";
    public String screenSize = "1080x600";
    public String graphicsDriver = "vortek,gladio";
    /** D3D8/D3D7 → wined3d。d7vk/dxvk 路线在 Mali 上不可用（缺 robustBufferAccess2），已放弃。 */
    public String dxWrapper = "wined3d";
    /**
     * DirectDraw 的实现来源：
     *  - "wined3d"   Wine 内置 ddraw（实测可用，3D 加速生效，浓雾关卡渲染正确）
     *  - "d7vk"      跑在 Vulkan 上，本机 Mali 驱动不满足要求，会 DirectDrawCreateEx 失败
     *  - "cnc-ddraw" 纯 2D 软件渲染
     */
    public String ddrawWrapper = "wined3d";
    /** 让 PvZ 走 3D 渲染路径（跳过它的加法混合自检缓存，否则贴图会崩坏） */
    public boolean force3DAcceleration = true;
    /** GLX 呈现的垂直方向修正。 */
    public boolean presentFlipInvert = false;
    public boolean autoPresentFlip = false;
    /** 最近一次加载的配置档，供渲染层读取（同一个进程内） */
    public static GameProfile last;
    public String audioDriver = "alsa";
    public String box64Preset = "PERFORMANCE";
    public String envVars = "WINEESYNC=1 WINE_D3D_CONFIG=csmt=0 BOX64_DYNAREC_DIRTY=2"
            + " PVZHE_RING_WAIT=hint PVZHE_RING_SPIN=65536 PVZHE_ASYNC_FLUSH=1";
    public String winComponents =
            "direct3d=1,directsound=1,directmusic=0,directshow=0,directplay=0,xaudio=1,vcrun2005=0,vcrun2010=1,wmdecoder=0";
    /** 不强制铺满虚拟桌面：1080x600 窗口由合成器按场景矩形铺放，避免底部黑边/裁切 */
    public boolean forceFullscreen = false;

    private final JSONObject defaults = new JSONObject();
    private final JSONObject deviceOverride = new JSONObject();
    private final List<JSONObject> ladder = new ArrayList<>();

    private GameProfile(PackagedPayload payload) {
        packagedPayload = payload;
        if (payload == null) {
            externalDir = new File(Environment.getExternalStorageDirectory(), EXTERNAL_DIR_NAME);
            exeName = "PlantsVsZombies.exe";
            assetPayloadPath = "pvzhe/game";
        } else {
            externalDir = null; // Legacy external staging is never entered for a packaged payload.
            exeName = payload.exe.substring(payload.exe.lastIndexOf('/') + 1);
            assetPayloadPath = PackagedPayload.ASSET_DIR;
            containerName = "packaged-" + payload.packId;
            screenSize = payload.screenSize;
            presentFlipInvert = payload.presentFlipInvert;
            autoPresentFlip = payload.autoPresentFlip;
            // Packaged games own their registry defaults. Only opt-in titles inherit
            // the measured WineD3D, Box64 and Gladio environment above.
            force3DAcceleration = false;
            if (!payload.classicTuning) envVars = "WINEESYNC=1";
            if (payload.optimizedClassic) envVars += " WINEDLLOVERRIDES=ddraw=n,b";
            if (payload.nativeFullscreen) envVars += " PVZ_NATIVE_FULLSCREEN=1";
            // Let Wine mix music and effects before ALSA. The component switch also
            // restores the built-in DLL on upgrades from native DirectSound.
            winComponents = new KeyValueSet(Container.DEFAULT_WINCOMPONENTS)
                    .put("directsound", 0).toString();
        }
    }

    /** Check presence, not validity: an invalid manifest is still a packaged build and fails at load. */
    public static boolean isPackagedBuild(Context context) {
        return PackagedPayload.exists(context);
    }

    public boolean isPackaged() {
        return packagedPayload != null;
    }

    public static GameProfile load(Context context, int attempt) throws IOException {
        GameProfile p = new GameProfile(isPackagedBuild(context) ? PackagedPayload.load(context) : null);
        if (!p.isPackaged()) {
            p.readJson(context, "pvzhe/config.json", p.defaults);
            p.applyExternalOverride(p.defaults);
            p.applyDeviceOverride(context);
            p.applyAttempt(attempt);
        }
        last = p;
        return p;
    }

    public int ladderSize() {
        return ladder.size();
    }

    public File getExeFile() {
        if (isPackaged()) throw new IllegalStateException("Packaged EXE requires a provisioned container");
        return new File(externalDir, exeName);
    }

    // ---------------------------------------------------------------- 读取

    private void readJson(Context context, String assetPath, JSONObject out) {
        try {
            String text = FileUtils.readString(context, assetPath);
            if (text == null || text.isEmpty()) return;
            mergeInto(out, new JSONObject(text));
        } catch (Exception ignored) {
        }
    }

    /** 外部配置：/sdcard/PvZHE/config.json，存在则覆盖出厂默认 */
    private void applyExternalOverride(JSONObject target) {
        try {
            File external = new File(externalDir, "config.json");
            if (!external.isFile()) return;
            JSONObject json = new JSONObject(FileUtils.readString(external));
            mergeInto(target, json);
        } catch (Exception ignored) {
        }
    }

    private void applyDeviceOverride(Context context) {
        try {
            // 顺序很重要：先铺出厂默认，再叠加设备补丁（后者覆盖前者）
            JSONObject base = defaults.optJSONObject("container");
            if (base != null) mergeInto(deviceOverride, base);

            String gpu = DeviceInfo.gpuFamily(context);
            JSONArray overrides = defaults.optJSONArray("deviceOverrides");

            if (overrides != null) {
                for (int i = 0; i < overrides.length(); i++) {
                    JSONObject item = overrides.getJSONObject(i);
                    JSONObject match = item.optJSONObject("match");
                    if (match == null) continue;
                    String wantGpu = match.optString("gpu", "");
                    if (!wantGpu.isEmpty() && wantGpu.equalsIgnoreCase(gpu)) {
                        JSONObject patch = item.optJSONObject("container");
                        if (patch != null) mergeInto(deviceOverride, patch);
                    }
                }
            }

            applyValues(deviceOverride);

            // screenSize=auto：按设备真实分辨率推导，避免窗口被桌面裁掉
            if ("auto".equalsIgnoreCase(screenSize)) {
                screenSize = DeviceInfo.screenSize(context);
            }
        } catch (Exception ignored) {
        }
    }

    private void applyAttempt(int attempt) {
        JSONArray arr = defaults.optJSONArray("fallbackLadder");
        if (arr == null) return;
        for (int i = 0; i < arr.length(); i++) {
            try {
                ladder.add(arr.getJSONObject(i));
            } catch (Exception ignored) {
            }
        }
        if (attempt > 0 && attempt <= ladder.size()) {
            JSONObject patch = ladder.get(attempt - 1);
            JSONObject merged = new JSONObject();
            mergeInto(merged, deviceOverride);
            mergeInto(merged, patch);
            applyValues(merged);
        }
    }

    // ---------------------------------------------------------------- 工具

    private void applyValues(JSONObject src) {
        if (src == null) return;
        containerName = src.optString("containerName", containerName);
        gameStorage = src.optString("gameStorage", gameStorage);
        screenSize = src.optString("screenSize", screenSize);
        graphicsDriver = src.optString("graphicsDriver", graphicsDriver);
        dxWrapper = src.optString("dxWrapper", dxWrapper);
        ddrawWrapper = src.optString("ddrawWrapper", ddrawWrapper);
        if (src.has("force3DAcceleration")) force3DAcceleration = src.optBoolean("force3DAcceleration", force3DAcceleration);
        if (src.has("presentFlipInvert")) presentFlipInvert = src.optBoolean("presentFlipInvert", presentFlipInvert);
        audioDriver = src.optString("audioDriver", audioDriver);
        box64Preset = src.optString("box64Preset", box64Preset);
        envVars = src.optString("envVars", envVars);
        winComponents = src.optString("winComponents", winComponents);
        if (src.has("forceFullscreen")) forceFullscreen = src.optBoolean("forceFullscreen", forceFullscreen);
    }

    /** 浅合并：后者的标量覆盖前者 */
    static void mergeInto(JSONObject target, JSONObject src) {
        if (src == null) return;
        java.util.Iterator<String> it = src.keys();
        while (it.hasNext()) {
            String key = it.next();
            Object value = src.opt(key);
            if (value instanceof JSONObject) {
                JSONObject sub = target.optJSONObject(key);
                if (sub == null) sub = new JSONObject();
                mergeInto(sub, (JSONObject) value);
                try {
                    target.put(key, sub);
                } catch (Exception ignored) {
                }
            } else {
                try {
                    target.put(key, value);
                } catch (Exception ignored) {
                }
            }
        }
    }
}

