package com.winlator.xserver;

/**
 * X 请求直方图。
 *
 * 目的：回答「每帧的 CPU 到底花在哪类请求上」——是调用次数太多（协议往返成本），
 * 还是单次数据量太大（带宽成本）。前者要改协议/批处理，后者要改传输方式（共享内存）。
 * 这两种结论导向完全不同的架构方案，不能靠猜。
 *
 * 开销：两次 int 自增，可以忽略。计数允许轻微竞争，统计用途够了。
 */
public final class XRequestStats {

    /** 核心协议的 major opcode 计数（0..127） */
    private static final int[] coreCount = new int[256];
    private static final long[] coreBytes = new long[256];
    /** 扩展请求计数（按扩展序号 0..63） */
    private static final int[] extCount = new int[64];
    /** 最近一次被调用的扩展的 minor opcode，供扩展自己再细分 */
    private static final int[] glxCount = new int[256];
    private static volatile byte lastExtensionIndex = -1;

    private XRequestStats() {
    }

    public static void countCore(byte opcode, int byteLength) {
        int i = opcode & 0xFF;
        coreCount[i]++;
        coreBytes[i] += byteLength;
    }

    public static void countExtension(byte extensionOpcode) {
        // 扩展的 major opcode 是负数：START_MAJOR_OPCODE - index
        int index = com.winlator.xserver.extensions.Extension.START_MAJOR_OPCODE - extensionOpcode;
        if (index >= 0 && index < extCount.length) extCount[index]++;
        lastExtensionIndex = (byte)index;
    }

    public static void countExtensionMinor(int minor) {
        int i = minor & 0xFF;
        glxCount[i]++;
    }

    public static int getExtensionIndex() {
        return lastExtensionIndex;
    }

    /** 生成可读摘要并清零（按区间统计） */
    public static String summaryAndReset() {
        StringBuilder sb = new StringBuilder(2048);
        sb.append("  -- X 请求直方图（自上次转储起） --\n");

        long totalCore = 0, totalBytes = 0;
        for (int i = 0; i < coreCount.length; i++) {
            totalCore += coreCount[i];
            totalBytes += coreBytes[i];
        }
        int totalExt = 0;
        for (int c : extCount) totalExt += c;
        int totalGlx = 0;
        for (int c : glxCount) totalGlx += c;

        sb.append("  核心请求=").append(totalCore)
          .append(" 扩展请求=").append(totalExt)
          .append(" GLX=").append(totalGlx)
          .append(" 请求字节=").append(totalBytes / 1024).append("KB\n");

        appendTop(sb, "核心 top", coreCount, coreBytes);
        appendTopExt(sb, "扩展 top", extCount);
        appendTop(sb, "GLX minor top", glxCount, null);

        java.util.Arrays.fill(coreCount, 0);
        java.util.Arrays.fill(coreBytes, 0);
        java.util.Arrays.fill(extCount, 0);
        java.util.Arrays.fill(glxCount, 0);
        return sb.toString();
    }

    private static void appendTop(StringBuilder sb, String title, int[] counts, long[] bytes) {
        Integer[] order = new Integer[counts.length];
        for (int i = 0; i < order.length; i++) order[i] = i;
        java.util.Arrays.sort(order, (a, b) -> Integer.compare(counts[b], counts[a]));
        sb.append("  ").append(title).append(':');
        int shown = 0;
        for (int idx : order) {
            if (counts[idx] == 0 || shown >= 8) break;
            sb.append(' ').append(nameOf(idx)).append('=').append(counts[idx]);
            if (bytes != null && bytes[idx] > 0) sb.append("(").append(bytes[idx] / 1024).append("KB)");
            shown++;
        }
        sb.append('\n');
    }

    private static void appendTopExt(StringBuilder sb, String title, int[] counts) {
        String[] names = {"BigReq", "MITSHM", "DRI3", "Present", "Sync", "Composite", "GLX", "GenericEvent", "XInput"};
        Integer[] order = new Integer[counts.length];
        for (int i = 0; i < order.length; i++) order[i] = i;
        java.util.Arrays.sort(order, (a, b) -> Integer.compare(counts[b], counts[a]));
        sb.append("  ").append(title).append(':');
        int shown = 0;
        for (int idx : order) {
            if (counts[idx] == 0 || shown >= 8) break;
            String name = idx < names.length ? names[idx] : ("ext" + idx);
            sb.append(' ').append(name).append('=').append(counts[idx]);
            shown++;
        }
        sb.append('\n');
    }

    private static String nameOf(int opcode) {
        switch (opcode) {
            case 1: return "CreateWindow";
            case 2: return "ChangeWindowAttributes";
            case 3: return "GetWindowAttributes";
            case 4: return "DestroyWindow";
            case 12: return "ConfigureWindow";
            case 14: return "GetGeometry";
            case 16: return "InternAtom";
            case 17: return "GetAtomName";
            case 18: return "ChangeProperty";
            case 19: return "DeleteProperty";
            case 20: return "GetProperty";
            case 23: return "GetSelectionOwner";
            case 24: return "ConvertSelection";
            case 25: return "SendEvent";
            case 26: return "GrabPointer";
            case 27: return "UngrabPointer";
            case 28: return "GrabButton";
            case 31: return "GrabKeyboard";
            case 32: return "UngrabKeyboard";
            case 38: return "QueryPointer";
            case 39: return "GetMotionEvents";
            case 40: return "TranslateCoords";
            case 41: return "WarpPointer";
            case 42: return "SetInputFocus";
            case 43: return "GetInputFocus";
            case 44: return "QueryKeymap";
            case 45: return "OpenFont";
            case 46: return "CloseFont";
            case 47: return "QueryFont";
            case 48: return "QueryTextExtents";
            case 49: return "ListFonts";
            case 50: return "ListFontsWithInfo";
            case 51: return "SetFontPath";
            case 52: return "GetFontPath";
            case 53: return "CreatePixmap";
            case 54: return "FreePixmap";
            case 55: return "CreateGC";
            case 56: return "ChangeGC";
            case 57: return "CopyGC";
            case 58: return "SetDashes";
            case 59: return "SetClipRectangles";
            case 60: return "FreeGC";
            case 61: return "ClearArea";
            case 62: return "CopyArea";
            case 63: return "CopyPlane";
            case 64: return "PolyPoint";
            case 65: return "PolyLine";
            case 66: return "PolySegment";
            case 67: return "PolyRectangle";
            case 68: return "PolyArc";
            case 69: return "FillPoly";
            case 70: return "PolyFillRectangle";
            case 71: return "PolyFillArc";
            case 72: return "PutImage";
            case 73: return "GetImage";
            case 74: return "PolyText8";
            case 75: return "PolyText16";
            case 76: return "ImageText8";
            case 77: return "ImageText16";
            case 78: return "CreateColormap";
            case 79: return "FreeColormap";
            case 84: return "AllocColor";
            case 85: return "AllocNamedColor";
            case 86: return "AllocColorCells";
            case 87: return "AllocColorPlanes";
            case 88: return "FreeColors";
            case 89: return "StoreColors";
            case 90: return "StoreNamedColor";
            case 91: return "QueryColors";
            case 92: return "LookupColor";
            case 93: return "CreateCursor";
            case 94: return "CreateGlyphCursor";
            case 95: return "FreeCursor";
            case 96: return "RecolorCursor";
            case 97: return "QueryExtension";
            case 98: return "ListExtensions";
            case 99: return "ChangeKeyboardMapping";
            case 100: return "GetKeyboardMapping";
            case 101: return "ChangeKeyboardControl";
            case 102: return "GetKeyboardControl";
            case 103: return "Bell";
            case 104: return "ChangePointerControl";
            case 105: return "GetPointerControl";
            case 106: return "SetScreenSaver";
            case 107: return "GetScreenSaver";
            case 108: return "ChangeHosts";
            case 109: return "ListHosts";
            case 110: return "SetAccessControl";
            case 111: return "SetCloseDownMode";
            case 112: return "KillClient";
            case 113: return "RotateProperties";
            case 114: return "ForceScreenSaver";
            case 115: return "SetPointerMapping";
            case 116: return "GetPointerMapping";
            case 117: return "SetModifierMapping";
            case 118: return "GetModifierMapping";
            case 127: return "NoOperation";
            default: return "op" + opcode;
        }
    }
}
