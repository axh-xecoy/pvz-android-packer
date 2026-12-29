package com.pvzhe.hybrid;

import java.io.*;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.text.Normalizer;
import java.util.*;
import java.util.zip.*;

import static java.nio.file.LinkOption.NOFOLLOW_LINKS;

/** Filesystem operations shared by the browser, document picker and ZIP reader.
 * All inbound data is assembled outside both drives before a directory exchange. */
final class ExportTree {
    private static final long MAX_BYTES = 4L << 30;
    private static final int MAX_ITEMS = 50000, MAX_DEPTH = 64;
    private final Path root;
    private final long device;

    ExportTree(File folder) throws IOException {
        root = folder.toPath().toRealPath(NOFOLLOW_LINKS);
        device = device(root);
        check(root);
    }

    private static long device(Path p) throws IOException {
        return (Long)Files.getAttribute(p, "unix:dev", NOFOLLOW_LINKS);
    }

    static String key(String name) {
        return Normalizer.normalize(name, Normalizer.Form.NFC).toUpperCase(Locale.ROOT).toLowerCase(Locale.ROOT);
    }

    static String valid(String name) throws IOException {
        if (name == null || name.trim().isEmpty() || name.endsWith(".") || name.endsWith(" ")
                || name.length() > 255 || name.matches("(?s).*[\\p{Cc}\\p{Cf}\\p{Cs}<>:\"/\\\\|?*].*")
                || key(name.split("\\.", 2)[0].trim()).matches("con|prn|aux|nul|conin\\$|conout\\$|(?:com|lpt)[1-9¹²³]"))
            throw new IOException("文件名无效或含有路径分隔符");
        return name;
    }

    private void inspect(Path path) throws IOException {
        BasicFileAttributes attrs = Files.readAttributes(path, BasicFileAttributes.class, NOFOLLOW_LINKS);
        if ((!attrs.isDirectory() && !attrs.isRegularFile()) || device(path) != device
                || (attrs.isRegularFile() && ((Number)Files.getAttribute(path, "unix:nlink", NOFOLLOW_LINKS)).longValue() != 1))
            throw new IOException("无法访问链接、挂载点或特殊文件");
    }

    void check(Path path) throws IOException {
        if (!path.startsWith(root) || !path.equals(path.normalize()) || path.getNameCount() - root.getNameCount() > MAX_DEPTH)
            throw new IOException("目录越界或层级过深");
        inspect(root);
        if (path.equals(root)) return;
        Path cursor = root;
        for (Path component : root.relativize(path)) {
            cursor = cursor.resolve(valid(component.toString()));
            inspect(cursor);
        }
    }

    List<File> list(File dir) throws IOException {
        check(dir.toPath());
        File[] files = dir.listFiles();
        if (files == null) throw new IOException("无法读取目录");
        Set<String> names = new HashSet<>();
        for (File f : files) {
            if (!names.add(key(valid(f.getName())))) throw new IOException("目录内存在大小写冲突");
            inspect(f.toPath());
        }
        Arrays.sort(files, Comparator.comparing(File::isFile).thenComparing(File::getName, String.CASE_INSENSITIVE_ORDER));
        return Arrays.asList(files);
    }

    static final class Details {
        long bytes, modified;
        int files, folders;
    }

    Details details(List<File> entries) throws IOException {
        Details result = new Details();
        summarize(entries, result, true);
        return result;
    }

    private void summarize(List<File> entries, Details result, boolean selected) throws IOException {
        for (File file : entries) {
            check(file.toPath());
            // Show the selected folder's timestamp, independent of its descendants.
            if (selected) result.modified = Math.max(result.modified, file.lastModified());
            if (file.isDirectory()) {
                result.folders++;
                summarize(list(file), result, false);
            } else {
                result.files++;
                result.bytes += Files.size(file.toPath());
            }
        }
    }

    static void remove(Path path) throws IOException {
        if (!Files.exists(path, NOFOLLOW_LINKS)) return;
        Files.walkFileTree(path, new SimpleFileVisitor<Path>() {
            @Override public FileVisitResult visitFile(Path file, BasicFileAttributes a) throws IOException {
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

    static long copy(InputStream in, OutputStream out, long limit) throws IOException {
        if (in == null || out == null) throw new IOException("无法打开所选文件");
        long size = 0;
        byte[] buf = new byte[65536];
        for (int n; (n = in.read(buf)) != -1;) {
            if (Thread.currentThread().isInterrupted()) throw new InterruptedIOException();
            if ((size += n) > limit) throw new IOException("文件内容超过大小限制");
            out.write(buf, 0, n);
        }
        return size;
    }

    // All import sources go through this writer, including names supplied by document providers.
    static final class Incoming {
        final Path stage;
        private final Map<String, String> spellings = new HashMap<>();
        private final Set<String> entries = new HashSet<>();
        private long remaining = MAX_BYTES;
        private int files;

        Incoming(Path stage) throws IOException {
            this.stage = Files.createDirectory(stage);
        }

        void put(String relative, InputStream data) throws IOException {
            String[] parts = relative.split("/", -1);
            if (parts.length > MAX_DEPTH || !entries.add(relative) || entries.size() > MAX_ITEMS)
                throw new IOException("导入内容过多、层级过深或条目重复");
            Path path = stage;
            String prefix = "";
            for (int i = 0; i < parts.length; i++) {
                String name = valid(parts[i]);
                path = path.resolve(name);
                prefix += "/" + key(name);
                String prior = spellings.putIfAbsent(prefix, name);
                if (prior != null && !prior.equals(name)) throw new IOException("文件名大小写冲突");
                if (spellings.size() > MAX_ITEMS) throw new IOException("解压条目过多");
                if (data == null || i + 1 < parts.length) {
                    if (prior == null) Files.createDirectory(path);
                    else if (!Files.isDirectory(path, NOFOLLOW_LINKS)) throw new IOException("文件与目录同名");
                }
            }
            if (data != null) {
                try (OutputStream out = Files.newOutputStream(path, StandardOpenOption.CREATE_NEW)) {
                    remaining -= copy(data, out, remaining);
                }
                files++;
            }
        }

        void unzip(File archive) throws IOException {
            try (ZipFile zip = new ZipFile(archive)) {
                if (zip.size() == 0 || zip.size() > MAX_ITEMS) throw new IOException("压缩包为空或条目过多");
                Enumeration<? extends ZipEntry> items = zip.entries();
                while (items.hasMoreElements()) {
                    ZipEntry item = items.nextElement();
                    String name = item.getName();
                    if (item.isDirectory()) {
                        put(name.substring(0, name.length() - 1), null);
                    } else {
                        CRC32 crc = new CRC32();
                        long before = remaining;
                        try (CheckedInputStream in = new CheckedInputStream(zip.getInputStream(item), crc)) {
                            put(name, in);
                        }
                        if (crc.getValue() != item.getCrc() || before - remaining != item.getSize())
                            throw new IOException("压缩包校验失败");
                    }
                }
            }
        }

        boolean empty() { return entries.isEmpty(); }
        int fileCount() { return files; }
    }

    // Only matching files count. Shared directories can contain entirely new files.
    int countOverwrites(File current, Path stage) throws IOException {
        int count = 0;
        for (File file : list(current)) {
            Path incoming = stage.resolve(file.getName());
            if (file.isDirectory()) {
                if (Files.isDirectory(incoming, NOFOLLOW_LINKS))
                    count += countOverwrites(file, incoming);
            } else if (Files.isRegularFile(incoming, NOFOLLOW_LINKS)) {
                count++;
            }
        }
        return count;
    }

    // Merge keeps unrelated files. For a full restore the staged tree stands alone.
    void retain(File source, Path stage, Set<File> excluded) throws IOException {
        Map<String, Path> names = new HashMap<>();
        try (DirectoryStream<Path> children = Files.newDirectoryStream(stage)) {
            for (Path p : children) names.put(key(p.getFileName().toString()), p);
        }
        for (File file : list(source)) {
            if (excluded.contains(file)) continue;
            Path existing = names.get(key(file.getName()));
            Path dest = stage.resolve(file.getName());
            if (existing != null && (!existing.equals(dest) || file.isDirectory() != Files.isDirectory(dest)))
                throw new IOException("同名项目的类型或大小写不同，请先重命名");
            if (file.isDirectory()) {
                if (existing == null) Files.createDirectory(dest);
                retain(file, dest, Collections.emptySet());
            } else if (existing == null) {
                Files.copy(file.toPath(), dest, NOFOLLOW_LINKS);
                dest.toFile().setLastModified(file.lastModified());
            }
        }
    }

    void zip(List<File> files, OutputStream out) throws IOException {
        try (ZipOutputStream zip = new ZipOutputStream(new BufferedOutputStream(out))) {
            zip.setLevel(1);
            append(zip, files, "");
        }
    }

    private void append(ZipOutputStream zip, List<File> files, String base) throws IOException {
        for (File file : files) {
            check(file.toPath());
            String name = base + file.getName() + (file.isDirectory() ? "/" : "");
            ZipEntry entry = new ZipEntry(name);
            entry.setTime(file.lastModified());
            zip.putNextEntry(entry);
            if (file.isFile()) {
                try (InputStream in = Files.newInputStream(file.toPath(), NOFOLLOW_LINKS)) {
                    copy(in, zip, Long.MAX_VALUE);
                }
            }
            zip.closeEntry();
            if (file.isDirectory()) append(zip, list(file), name);
        }
    }
}
