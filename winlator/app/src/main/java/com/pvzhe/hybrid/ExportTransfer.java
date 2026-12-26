package com.pvzhe.hybrid;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;

import static java.nio.file.LinkOption.NOFOLLOW_LINKS;

/** Private clipboard. Holds only selections from one validated browser directory. */
final class ExportTransfer {
    interface Rename { void move(File from, File to) throws IOException; }

    final List<File> entries;
    final boolean moving;
    private final ExportTree source;

    ExportTransfer(ExportTree source, Collection<File> entries, boolean moving) {
        this.source = source;
        this.entries = new ArrayList<>(entries);
        this.moving = moving;
    }

    List<File> destinations(ExportTree target, File dir) throws IOException {
        source.sizeOf(entries); // validate descendants, including when an entire directory is moved
        Set<String> taken = new HashSet<>();
        for (File child : target.list(dir)) taken.add(ExportTree.key(child.getName()));
        List<File> paths = new ArrayList<>();
        for (File item : entries) {
            source.check(item.toPath());
            if (dir.toPath().startsWith(item.toPath())) throw new IOException("不能将文件夹放入自身或其子目录");
            if (moving && item.getParentFile().equals(dir)) throw new IOException("已在当前目录");
            String name = item.getName();
            int dot = item.isFile() ? name.lastIndexOf('.') : -1;
            String base = dot > 0 ? name.substring(0, dot) : name;
            String ext = dot > 0 ? name.substring(dot) : "";
            for (int i = 2; !taken.add(ExportTree.key(name)); i++)
                name = base + " (" + i + ")" + ext;
            paths.add(new File(dir, ExportTree.valid(name)));
        }
        return paths;
    }

    void copyInto(List<File> targets, Path stage) throws IOException {
        for (int i = 0; i < entries.size(); i++) {
            File item = entries.get(i);
            Path dest = stage.resolve(targets.get(i).getName());
            source.check(item.toPath());
            if (item.isDirectory()) source.retain(item, Files.createDirectory(dest), Collections.emptySet());
            else Files.copy(item.toPath(), dest, NOFOLLOW_LINKS);
        }
    }

    // RENAME_NOREPLACE within the application's private filesystem. Each item
    // always has one complete copy, even if Android kills the process mid-batch.
    static void move(List<File> from, List<File> to, Rename rename) throws IOException {
        int done = 0;
        try {
            for (; done < from.size(); done++) rename.move(from.get(done), to.get(done));
        } catch (IOException failure) {
            while (done > 0) {
                done--;
                try { rename.move(to.get(done), from.get(done)); }
                catch (IOException rollback) { failure.addSuppressed(rollback); }
            }
            throw failure;
        }
    }
}
