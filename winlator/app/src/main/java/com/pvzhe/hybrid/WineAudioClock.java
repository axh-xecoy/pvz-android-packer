package com.pvzhe.hybrid;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Arrays;

/** Workaround for Wine 10.10's alsa_timer_loop until the runtime is updated. */
final class WineAudioClock {
    private static final byte[] ORIGINAL = hex("11b0c5cc03dfbbad0370b08264dd480b9927a1ef87e3d642c38046d098579b61");
    private static final byte[] FIXED = hex("97521820f2d380799bee0a37f5cabb2b13d3ba73d6856d11869f52a67ffec2f1");

    // Assembled from scripts/native/winealsa-clock.asm. Use the full QPC delta
    // and reset the deadline after a long suspension instead of chasing it.
    private static final byte[] TIMER = hex(
            "4c89f0482b4330483d806967ff7d054929c631c04889ca48d1fa4839d07f80" +
            "48f7da4839d0480f4cc2e974ffffff90");

    static void install(File root) throws IOException {
        File driver = new File(root, "opt/wine/lib/wine/x86_64-unix/winealsa.so");
        if (driver.length() != 85072 || Files.isSymbolicLink(driver.toPath())) return;
        MessageDigest sha;
        try {
            sha = MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException e) {
            throw new AssertionError(e);
        }
        byte[] image = Files.readAllBytes(driver.toPath());
        if (!Arrays.equals(sha.digest(image), ORIGINAL)) return;
        System.arraycopy(TIMER, 0, image, 0x6501, TIMER.length);
        if (!Arrays.equals(sha.digest(image), FIXED)) throw new IOException("Unexpected Wine audio driver");

        // Install once for both new and existing private prefixes. Never edit
        // the shared asset or a mapped file in place.
        Path tmp = Files.createTempFile(driver.getParentFile().toPath(), ".winealsa-", ".tmp");
        try {
            Files.write(tmp, image);
            if (!tmp.toFile().setExecutable(true, true)) throw new IOException("Cannot set driver mode");
            Files.move(tmp, driver.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    private static byte[] hex(String s) {
        byte[] bytes = new byte[s.length() / 2];
        for (int i = 0; i < bytes.length; i++)
            bytes[i] = (byte)Integer.parseInt(s.substring(2 * i, 2 * i + 2), 16);
        return bytes;
    }
}
