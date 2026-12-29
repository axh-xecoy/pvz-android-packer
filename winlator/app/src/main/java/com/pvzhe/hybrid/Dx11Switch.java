package com.pvzhe.hybrid;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Prepare the Vulkan provider independently from DirectDraw. */
public final class Dx11Switch {
    // Match the GPU family, including Adreno names without a numeric model.
    private static final Pattern ADRENO = Pattern.compile("(?i)\\badreno(?:\\b|[0-9])");

    public static boolean useTurnip(String renderer) {
        return renderer != null && ADRENO.matcher(renderer).find();
    }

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
}
