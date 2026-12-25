package com.pvzhe.hybrid;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.List;

/** Host test of the production deployment policy. Only the Linux renameat2 call is substituted. */
public final class PayloadUpdateTest {
    private static final String EXE = "D:\\PvZ\\Game.exe", CWD = "D:\\PvZ";
    private static final String ROW = "HKCU\\Software\\Game\0Volume\0REG_SZ\0high\0";

    private static void publish(File staged, File target, boolean exchange) throws IOException {
        Path temp = staged.toPath().resolveSibling("test-exchange");
        assert exchange == target.exists();
        if (exchange) Files.move(target.toPath(), temp);
        Files.move(staged.toPath(), target.toPath());
        if (exchange) Files.move(temp, staged.toPath());
    }

    public static void main(String[] args) throws Exception {
        Path root = Path.of(args[0]);
        Path drive = Files.createDirectory(root.resolve("D"));
        Path game = drive.resolve("PvZ");
        Path save = Files.writeString(root.resolve("drive_c.save"), "player");
        Path sibling = Files.writeString(drive.resolve("unrelated"), "outside");
        File config = root.resolve("pack-launch.dat").toFile();
        PayloadUpdate initial = PayloadUpdate.decide(false, false, false);
        PayloadUpdate restart = PayloadUpdate.decide(true, true, true);
        PayloadUpdate upgrade = PayloadUpdate.decide(true, false, false);
        assert initial == PayloadUpdate.INITIALIZE;
        assert restart == PayloadUpdate.RESTART;
        assert upgrade == PayloadUpdate.UPGRADE;
        assert PayloadUpdate.decide(true, true, false) == upgrade;

        String regPath = "HKCU\\Software\\Example\\Test";
        String rows = String.join("\0",
                regPath, "Enabled", "REG_DWORD", "00000001",
                regPath, "Failure", "REG_SZ", "",
                regPath, "Device", "REG_BINARY", "ab00cd",
                regPath, "Label", "REG_SZ", "a\\b\"c",
                "HKLM\\Software\\Example", "System", "REG_DWORD", "00000001",
                "HKCU\\Software\\Classes\\Test", "Handler", "REG_SZ", "a",
                regPath, "Other", "REG_SZ", "a\n[Other]",
                regPath, "Value", "REG_EXPAND_SZ", "%windir%", "");
        assert initial.initialUserSettings(rows).equals("\n[Software\\\\Example\\\\Test]\n"
                + "\"Enabled\"=dword:00000001\n\"Failure\"=\"\"\n"
                + "\"Device\"=hex:ab,00,cd\n\"Label\"=\"a\\\\b\\\"c\"\n");
        assert upgrade.initialUserSettings(rows).isEmpty();
        assert restart.initialUserSettings(rows).isEmpty();
        assert initial.initialUserSettings("").isEmpty();
        assert PayloadUpdate.decide(true, false, true) == upgrade;

        Path removed = root.resolve("deleted.save");
        Path added = root.resolve("v2-only.save");
        for (Path path : initial.overlays(List.of(save, removed))) Files.writeString(path, "seed");
        assert Files.readString(removed).equals("seed");
        Files.delete(removed);
        Files.writeString(save, "player");
        for (PayloadUpdate phase : List.of(restart, upgrade)) {
            for (Path path : phase.overlays(List.of(save, removed, added))) Files.writeString(path, "new seed");
            assert !Files.exists(removed) && !Files.exists(added);
            assert Files.readString(save).equals("player");
        }

        String command = ".\\启动.bat";
        byte[] header = (EXE + '\0' + CWD + '\0' + command + '\0').getBytes(StandardCharsets.UTF_16LE);
        assert Arrays.equals((EXE + '\0' + CWD + "\0\0").getBytes(StandardCharsets.UTF_16LE),
                upgrade.launchData(EXE, CWD, "", "", config));
        byte[] pending = initial.launchData(EXE, CWD, command, ROW, config);
        assert Arrays.equals(pending, (EXE + '\0' + CWD + '\0' + command + '\0' + ROW).getBytes(StandardCharsets.UTF_16LE));
        Files.write(config.toPath(), pending);
        assert Arrays.equals(pending, restart.launchData(EXE, CWD, command, ROW, config));
        assert Arrays.equals(header, upgrade.launchData(EXE, CWD, command, ROW, config));
        // The Wine helper consumes the tail before starting the EXE.
        Files.write(config.toPath(), header);
        assert Arrays.equals(header, restart.launchData(EXE, CWD, command, ROW, config));
        Files.delete(config.toPath());
        assert Arrays.equals(header, restart.launchData(EXE, CWD, command, ROW, config));
        assert Arrays.equals(header, upgrade.launchData(EXE, CWD, command, ROW + ROW, config));

        initial.replaceGame(root.toFile(), game.toFile(), stage -> {
            Files.writeString(stage.toPath().resolve("Game.exe"), "v1");
            Files.createDirectories(stage.toPath().resolve("old/sub"));
            Files.writeString(stage.toPath().resolve("old/sub/data"), "retired");
        }, PayloadUpdateTest::publish);
        Files.writeString(game.resolve("Game.exe"), "edited");
        Files.writeString(game.resolve("untracked"), "extra");
        restart.replaceGame(root.toFile(), game.toFile(), stage -> {
            throw new AssertionError("restart must not reinstall");
        }, PayloadUpdateTest::publish);
        assert Files.exists(game.resolve("untracked"));

        for (boolean failDuringCopy : new boolean[] {true, false}) {
            try {
                upgrade.replaceGame(root.toFile(), game.toFile(), stage -> {
                    Files.writeString(stage.toPath().resolve("Game.exe"), "partial");
                    if (failDuringCopy) throw new IOException("bad hash");
                }, (stage, target, exchange) -> { throw new IOException("exchange failed"); });
                throw new AssertionError("expected deployment failure");
            } catch (IOException expected) {
                assert Files.readString(game.resolve("Game.exe")).equals("edited");
                assert Files.exists(game.resolve("old/sub/data"));
                assert !Files.exists(root.resolve(".game-stage"));
            }
        }
        Files.createDirectories(root.resolve(".game-stage/stale"));
        try {
            Files.createSymbolicLink(game.resolve("link"), save);
        } catch (IOException | UnsupportedOperationException ignored) {
            // Some Windows hosts do not grant the symlink privilege.
        }
        upgrade.replaceGame(root.toFile(), game.toFile(), stage -> {
            assert !Files.exists(stage.toPath().resolve("stale"));
            Files.writeString(stage.toPath().resolve("Game.exe"), "v2");
            Files.writeString(stage.toPath().resolve("new"), "added");
        }, PayloadUpdateTest::publish);
        assert Files.readString(game.resolve("Game.exe")).equals("v2");
        assert Files.exists(game.resolve("new"));
        assert !Files.exists(game.resolve("untracked"));
        assert !Files.exists(game.resolve("old"));
        assert !Files.exists(root.resolve(".game-stage"));
        assert Files.readString(sibling).equals("outside");
        assert Files.readString(save).equals("player");
    }
}
