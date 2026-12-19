package com.winlator.xserver.extensions;

/**
 * 画面上下镜像的临时开关。
 *
 * 现象：在 Vortek（Mali 等非 Adreno 设备）路径下，native 传给 GLX 的 flipY
 * 与 GL 路径相反，游戏画面表现为「上下翻转」。
 *
 * 这里按图形驱动决定是否取反，后续应改为由 profile 下发。
 */
public final class VortekFlipHack {

    private static Boolean invert = null;

    private VortekFlipHack() {
    }

    public static void setInvert(boolean value) {
        invert = value;
    }

    public static boolean invertFlipY() {
        return invert != null && invert;
    }

}
