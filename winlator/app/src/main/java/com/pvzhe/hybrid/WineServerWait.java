package com.pvzhe.hybrid;

import java.io.File;
import java.io.IOException;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.file.NoSuchFileException;
import java.nio.file.StandardOpenOption;
import java.util.concurrent.TimeUnit;

/** Wait for Wine's own shutdown, including when Android recreated the app process. */
final class WineServerWait {
    private WineServerWait() {}

    static long awaitExit(File tmp, int uid, long timeoutMillis) throws IOException, InterruptedException {
        File dir = new File(tmp, ".wine-" + uid);
        File[] servers = dir.listFiles((parent, name) -> name.startsWith("server-"));
        if (servers == null) return 0;

        long start = System.nanoTime();
        boolean waited = false;
        for (File server : servers) {
            // Wine keeps the file after shutdown. Only its exclusive byte-zero
            // lock indicates a live server. Probe without creating or deleting it.
            File lock = new File(server, "lock");
            try (FileChannel channel = FileChannel.open(lock.toPath(), StandardOpenOption.READ)) {
                while (true) {
                    try (FileLock probe = channel.tryLock(0, 1, true)) {
                        if (probe != null) break;
                    }
                    long remaining = timeoutMillis - TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - start);
                    if (remaining <= 0) throw new IOException("上一次游戏仍在退出，请稍后重试");
                    waited = true;
                    Thread.sleep(Math.min(50, remaining));
                }
            } catch (NoSuchFileException ignored) {
                // Already cleaned up, or no server has used this prefix yet.
            }
        }
        return waited ? TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - start) : 0;
    }
}
