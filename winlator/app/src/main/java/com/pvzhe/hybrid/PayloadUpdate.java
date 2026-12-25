package com.pvzhe.hybrid;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.FileVisitResult;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.SimpleFileVisitor;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/** Deployment decisions depend on the container and APK, never on individual save files. */
enum PayloadUpdate {
    INITIALIZE, UPGRADE, RESTART;

    static PayloadUpdate decide(boolean initialized, boolean sameManifest, boolean sameApk) {
        if (!initialized) return INITIALIZE;
        return sameManifest && sameApk ? RESTART : UPGRADE;
    }

    <T> List<T> overlays(List<T> declared) {
        return this == INITIALIZE ? declared : Collections.emptyList();
    }

    // Wine 10.10 can lose in-memory registry writes if Android stops the first
    // session before wineserver saves. Seed ordinary HKCU application settings
    // in the offline prefix too. Leave redirected keys and complex values to
    // the normal Win32 import, which still receives the entire validated list.
    String initialUserSettings(String registry) {
        if (this != INITIALIZE || registry.isEmpty()) return "";
        String[] fields = registry.split("\0", -1);
        StringBuilder out = new StringBuilder();
        String previous = null;
        for (int i = 0; i + 4 < fields.length; i += 4) {
            String key = fields[i], name = fields[i + 1], kind = fields[i + 2], value = fields[i + 3];
            if (!key.matches("(?i)HKCU\\\\Software\\\\(?!Classes(?:\\\\|$))[A-Z0-9_. \\\\-]+")
                    || !name.matches("[A-Za-z0-9_. -]+")) continue;
            String data;
            if (kind.equals("REG_DWORD") && value.matches("[0-9a-f]{8}")) {
                data = "dword:" + value;
            } else if (kind.equals("REG_BINARY") && value.matches("[0-9a-f]{2,128}") && value.length() % 2 == 0) {
                data = "hex:" + value.replaceAll("(..)(?=.)", "$1,");
            } else if (kind.equals("REG_SZ") && value.matches("[ -~]{0,255}")) {
                data = "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\"";
            } else continue;
            if (!key.equals(previous)) {
                out.append("\n[").append(key.substring(5).replace("\\", "\\\\")).append("]\n");
                previous = key;
            }
            out.append('"').append(name).append("\"=").append(data).append('\n');
        }
        return out.toString();
    }

    // The Wine helper truncates the initialization tail after importing it. A failed
    // first launch may retry an intact pending request, never recreate a missing one.
    byte[] launchData(String exe, String cwd, String command, String registry, File config) throws IOException {
        String header = exe + '\0' + cwd + '\0' + command + '\0';
        if (!registry.isEmpty() && this != UPGRADE) {
            byte[] initial = (header + registry).getBytes(StandardCharsets.UTF_16LE);
            if (this == INITIALIZE || (config.length() == initial.length &&
                    Arrays.equals(initial, Files.readAllBytes(config.toPath())))) return initial;
        }
        return header.getBytes(StandardCharsets.UTF_16LE);
    }

    interface DirectoryWriter {
        void write(File stage) throws IOException;
    }

    interface Publisher {
        void publish(File stage, File target, boolean exchange) throws IOException;
    }

    void replaceGame(File packDir, File target, DirectoryWriter writer, Publisher publisher) throws IOException {
        if (this == RESTART) return;
        File stage = new File(packDir, ".game-stage");
        boolean exchange = Files.exists(target.toPath(), LinkOption.NOFOLLOW_LINKS);
        if (exchange && !Files.isDirectory(target.toPath(), LinkOption.NOFOLLOW_LINKS)) {
            throw new IOException("游戏目录不是普通目录: " + target);
        }
        // The staging name is fixed outside both drives. After an interrupted
        // exchange it contains either incomplete input or the obsolete game.
        discardStage(stage.toPath());
        Files.createDirectory(stage.toPath());
        try {
            writer.write(stage);
            publisher.publish(stage, target, exchange);
        } finally {
            discardStage(stage.toPath());
        }
    }

    private static void discardStage(Path stage) throws IOException {
        if (!Files.exists(stage, LinkOption.NOFOLLOW_LINKS)) return;
        // walkFileTree does not follow symbolic links, including links to drive_c.
        Files.walkFileTree(stage, new SimpleFileVisitor<Path>() {
            @Override public FileVisitResult visitFile(Path file, BasicFileAttributes attrs) throws IOException {
                Files.delete(file);
                return FileVisitResult.CONTINUE;
            }

            @Override public FileVisitResult postVisitDirectory(Path dir, IOException error) throws IOException {
                if (error != null) throw error;
                Files.delete(dir);
                return FileVisitResult.CONTINUE;
            }
        });
    }
}
