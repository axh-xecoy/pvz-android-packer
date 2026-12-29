package com.pvzhe.hybrid;

import java.nio.charset.StandardCharsets;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Once DX11 is selected, a driver failure must never change the game's API. */
final class Dx11Switch {
    enum Backend {
        CLASSIC(null), TURNIP(null), PANVK(null),
        INVALID_CONFIG("无法读取 DX11 开关，请检查游戏配置中的 [DX11] Enabled"),
        UNSUPPORTED("当前设备暂无适配的 DX11 驱动"),
        PROBE_FAILED("DX11 驱动未通过启动检测");

        final String error;
        Backend(String error) { this.error = error; }
    }

    enum Mode { ON, OFF, INVALID }

    static Backend select(Mode mode, boolean adreno, boolean panVkCandidate,
                          java.util.function.BooleanSupplier preparePanVk) {
        if (mode == Mode.INVALID) return Backend.INVALID_CONFIG;
        if (mode == Mode.OFF) return Backend.CLASSIC;
        if (adreno) return Backend.TURNIP;
        if (!panVkCandidate) return Backend.UNSUPPORTED;
        return preparePanVk.getAsBoolean() ? Backend.PANVK : Backend.PROBE_FAILED;
    }

    static boolean supportsPanVk(String renderer, long pageSize) {
        return pageSize == 4096 && renderer != null && renderer.matches("(?i).*\\bMali-G925\\b.*");
    }

    private static final Pattern LINE = Pattern.compile(
            "(?im)^[ \\t]*(?:\\[([^]\\r\\n]+)]|enabled[ \\t]*=[ \\t]*([^;\\r\\n]*))");

    // Some dual-renderer clients also run the old DirectDraw probe under
    // DXVK. Its result is specific to that adapter, not the classic one.
    private static final String GAME = "Software\\\\PopCap\\\\PlantsVsZombies";
    private static final String TEST = GAME + "\\\\Test3D";
    private static final String GUID = "(?:[0-9a-fA-F]{2},){15}[0-9a-fA-F]{2}";
    private static final Pattern DISPLAY = Pattern.compile("(?m)^\"DisplayGUID\"=hex:(" + GUID + ")$");
    private static final Pattern CHOICE = Pattern.compile("(?m)^\"Is3D\"=dword:0000000([01])$");
    private static final Pattern BLEND_FAILURE = Pattern.compile(
            "(?m)^\"FailureReason\"=\"(?:Additive blend not supported\\.|Alpha blend Not Supported)\"$");
    private static final String PASSED = "\"FailureReason\"=\"\"";

    private static String section(String registry, String key) {
        int start = registry.lastIndexOf("\n[" + key + "]");
        if (start < 0) return "";
        int end = registry.indexOf("\n[", start + 1);
        return registry.substring(start, end < 0 ? registry.length() : end);
    }

    static String saveClassicDisplay(String registry) {
        String test = section(registry, TEST);
        Matcher display = DISPLAY.matcher(test);
        if (!display.find() || !test.contains("\n" + PASSED + "\n")) return "";
        Matcher choice = CHOICE.matcher(section(registry, GAME));
        return display.group(1) + ":" + (choice.find() ? choice.group(1) : "");
    }

    static String restoreClassicDisplay(String registry, String saved) {
        if (!saved.matches(GUID + ":[01]?")) return registry;
        String test = section(registry, TEST);
        Matcher display = DISPLAY.matcher(test);
        String guid = saved.substring(0, saved.indexOf(':'));
        if (!display.find() || guid.equalsIgnoreCase(display.group(1))
                || !BLEND_FAILURE.matcher(test).find()) return registry;
        String fixed = BLEND_FAILURE.matcher(display.replaceFirst("\"DisplayGUID\"=hex:" + guid))
                .replaceFirst(PASSED);
        registry = registry.replace(test, fixed);
        String game = section(registry, GAME);
        // The failed probe can delete Is3D. Never overwrite an explicit choice.
        if (!game.isEmpty() && !saved.endsWith(":") && !game.contains("\n\"Is3D\"=")) {
            String setting = "\"Is3D\"=dword:0000000" + saved.charAt(saved.length() - 1);
            registry = registry.replace(game, game + (game.endsWith("\n") ? "" : "\n") + setting + "\n");
        }
        return registry;
    }

    static Mode readMode(byte[] bytes) {
        // Read ASCII keys without having to decode GBK comments.
        String text = new String(bytes, StandardCharsets.ISO_8859_1);
        int bom = text.startsWith("\u00ef\u00bb\u00bf") ? 3 : 0;
        Matcher lines = LINE.matcher(text).region(bom, text.length());
        boolean section = false, seen = false;
        Mode mode = Mode.INVALID;
        while (lines.find()) {
            if (lines.group(1) != null) {
                section = "DX11".equalsIgnoreCase(lines.group(1));
                if (section && seen) return Mode.INVALID;
                seen |= section;
            } else if (section) {
                if (mode != Mode.INVALID) return Mode.INVALID;
                switch (lines.group(2).trim()) {
                    case "1": mode = Mode.ON; break;
                    case "0": mode = Mode.OFF; break;
                    default: return Mode.INVALID;
                }
            }
        }
        return mode;
    }
}
