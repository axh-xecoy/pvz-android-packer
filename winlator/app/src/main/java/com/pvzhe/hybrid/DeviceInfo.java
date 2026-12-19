package com.pvzhe.hybrid;

import android.content.Context;

import java.io.BufferedReader;
import java.io.InputStreamReader;

/**
 * 极简设备探测：只取对驱动选择有影响的那几个值。
 *
 * ro.hardware.egl 在 Mali 机器上是 "mali"，Adreno 机器上是 "adreno"，
 * PowerVR 是 "powervr"，这是选择 Vulkan 驱动最可靠的单一信号。
 */
public final class DeviceInfo {

    private DeviceInfo() {
    }

    public static String gpuFamily(Context context) {
        String egl = getProp("ro.hardware.egl").toLowerCase();
        if (egl.contains("adreno")) return "adreno";
        if (egl.contains("mali")) return "mali";
        if (egl.contains("powervr")) return "powervr";

        String soc = (getProp("ro.soc.manufacturer") + " " + getProp("ro.board.platform")).toLowerCase();
        if (soc.contains("qcom") || soc.contains("qualcomm")) return "adreno";
        if (soc.contains("mediatek") || soc.contains("mt")) return "mali";
        return "unknown";
    }

    public static String socModel() {
        return getProp("ro.soc.model");
    }

    /**
     * 容器虚拟桌面尺寸 = 设备真实物理分辨率。
     *
     * 这样做的理由：
     *  - 桌面 ≥ 任何游戏窗口 → 永远不会被裁
     *  - 桌面与屏幕 1:1 → 渲染层不需要任何缩放，不会出现 0.8 倍的错位
     *  - 与设备无关，不需要知道游戏分辨率，也不需要"先跑一次再学"
     * 游戏窗口会居中显示；要铺满则需在渲染层做窗口拉伸（后续 profile 项）。
     */
    public static String screenSize(Context context) {
        try {
            android.util.DisplayMetrics dm = context.getResources().getDisplayMetrics();
            int w = dm.widthPixels;
            int h = dm.heightPixels;
            if (w <= 0 || h <= 0) return "1920x1080";
            return Math.max(w, h) + "x" + Math.min(w, h);
        }
        catch (Exception e) {
            return "1920x1080";
        }
    }

    public static String androidVersion() {
        return getProp("ro.build.version.release");
    }

    private static String getProp(String key) {
        try {
            Process p = Runtime.getRuntime().exec(new String[]{"getprop", key});
            try (BufferedReader r = new BufferedReader(new InputStreamReader(p.getInputStream()))) {
                String line = r.readLine();
                return line != null ? line.trim() : "";
            } finally {
                p.destroy();
            }
        } catch (Exception e) {
            return "";
        }
    }
}
