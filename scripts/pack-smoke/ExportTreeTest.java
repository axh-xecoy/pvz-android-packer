package com.pvzhe.hybrid;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class ExportTreeTest {
    private interface Step { void run() throws IOException; }

    private static void reject(Step step) throws IOException {
        try { step.run(); } catch (IOException e) { return; }
        throw new AssertionError("unexpected success");
    }

    private static ByteArrayInputStream content() {
        return new ByteArrayInputStream(new byte[]{1, 2, 3});
    }

    public static void main(String[] args) throws IOException {
        Path root = Paths.get(args[0]);
        checkText(root.resolve("config.abc"));
        Path stage = root.resolve("unpack");
        ExportTree.Incoming data = new ExportTree.Incoming(stage);
        for (String bad : new String[]{"a/../escape", "/etc/passwd", "C:/evil", "a\\b", "x/COM1.txt",
                ".", "bad./a", "game//b", "x/a ", "a:stream", "foo/\0bad"})
            reject(() -> data.put(bad, content()));
        data.put("3.15/game1_514.dat", content());
        data.put("3.15", null);
        data.put("Empty", null);
        data.put("Café", null);
        assert data.fileCount() == 1;
        reject(() -> data.put("Cafe\u0301/test", content()));
        reject(() -> data.put("empty/file", content()));
        reject(() -> data.put("3.15/game1_514.dat", content()));
        reject(() -> data.put("3.15/Game1_514.dat", content()));
        assert Files.size(stage.resolve("3.15/game1_514.dat")) == 3;
        assert !Files.exists(root.resolve("escape"));
        List<File> from = Arrays.asList(root.resolve("one").toFile(), root.resolve("two").toFile());
        List<File> to = Arrays.asList(root.resolve("three").toFile(), root.resolve("four").toFile());
        ExportTransfer.Rename rename = (a, b) -> Files.move(a.toPath(), b.toPath());
        for (File file : from) Files.createFile(file.toPath());
        Files.createFile(to.get(1).toPath());
        reject(() -> ExportTransfer.move(from, to, rename));
        assert from.get(0).exists() && from.get(1).exists() && !to.get(0).exists();
        Files.delete(to.get(1).toPath());
        ExportTransfer.move(from, to, rename);
        assert !from.get(0).exists() && !from.get(1).exists();
        ExportTransfer.move(to, from, rename);
        assert from.get(0).exists() && from.get(1).exists();
        reject(() -> ExportTree.copy(content(), new ByteArrayOutputStream(), 2));

        Path archive = root.resolve("test.zip");
        for (String name : new String[]{"3.15/game.dat", "../outside", "C:\\windows\\file", "CON"}) {
            try (ZipOutputStream zip = new ZipOutputStream(Files.newOutputStream(archive))) {
                zip.putNextEntry(new ZipEntry(name));
                zip.write(7);
                zip.closeEntry();
            }
            if (!name.equals("3.15/game.dat")) reject(() -> data.unzip(archive.toFile()));
            else {
                data.unzip(archive.toFile());
                assert data.fileCount() == 2;
                assert Files.size(stage.resolve(name)) == 1;
            }
        }
        Files.write(archive, new byte[]{'P', 'K', 3, 4});
        reject(() -> data.unzip(archive.toFile()));
        if (FileSystems.getDefault().supportedFileAttributeViews().contains("unix")) {
            ExportTree tree = new ExportTree(stage.toFile());
            ExportTree.Incoming preview = new ExportTree.Incoming(root.resolve("preview"));
            preview.put("3.15/new.dat", content());
            preview.put("other/game.dat", content());
            assert tree.countOverwrites(stage.toFile(), preview.stage) == 0;
            preview.put("3.15/game.dat", content());
            assert tree.countOverwrites(stage.toFile(), preview.stage) == 1;
            preview.put("3.15/game1_514.dat", content());
            assert tree.countOverwrites(stage.toFile(), preview.stage) == 2;
            assert tree.countOverwrites(stage.resolve("Empty").toFile(), preview.stage) == 0;
            assert Files.size(stage.resolve("3.15/game.dat")) == 1;
            List<File> selection = Collections.singletonList(stage.resolve("3.15").toFile());
            File folder = selection.get(0);
            File child = stage.resolve("3.15/game1_514.dat").toFile();
            File empty = stage.resolve("Empty").toFile();
            assert folder.setLastModified(1600000000000L);
            assert empty.setLastModified(1610000000000L);
            assert child.setLastModified(1620000000000L);
            ExportTree.Details fileInfo = tree.details(Collections.singletonList(child));
            assert fileInfo.files == 1 && fileInfo.folders == 0 && fileInfo.bytes == 3;
            assert fileInfo.modified == child.lastModified();
            ExportTree.Details folderInfo = tree.details(selection);
            assert folderInfo.files == 2 && folderInfo.folders == 1 && folderInfo.bytes == 4;
            assert folderInfo.modified == folder.lastModified();
            ExportTree.Details combined = tree.details(Arrays.asList(folder, empty));
            assert combined.files == 2 && combined.folders == 2 && combined.bytes == 4;
            assert combined.modified == empty.lastModified();
            ExportTransfer clip = new ExportTransfer(tree, selection, false);
            reject(() -> clip.destinations(tree, selection.get(0)));
            reject(() -> new ExportTransfer(tree, selection, true).destinations(tree, stage.toFile()));
            List<File> result = clip.destinations(tree, stage.toFile());
            assert result.get(0).getName().equals("3.15 (2)");
            Path copies = Files.createDirectory(root.resolve("copy"));
            clip.copyInto(result, copies);
            assert Files.size(copies.resolve("3.15 (2)/game.dat")) == 1;
            Path next = Files.createDirectory(root.resolve("next"));
            tree.retain(stage.toFile(), next, Collections.singleton(stage.resolve("Empty").toFile()));
            assert !Files.exists(next.resolve("Empty"));
            assert Files.size(next.resolve("3.15/game.dat")) == 1;
            tree.zip(tree.list(stage.toFile()), Files.newOutputStream(archive));
            new ExportTree.Incoming(root.resolve("clone")).unzip(archive.toFile());
            assert Files.size(root.resolve("clone/3.15/game.dat")) == 1;
            Files.createSymbolicLink(stage.resolve("link"), root);
            reject(() -> tree.list(stage.toFile()));
            reject(() -> tree.details(Collections.singletonList(stage.resolve("link").toFile())));
            reject(() -> tree.check(root));
        }
        ExportTree.remove(stage);
        assert Files.isRegularFile(archive);
    }

    private static void checkText(Path path) throws IOException {
        ExportText blank = new ExportText();
        assert blank.save("", ExportText.GBK).length == 0;
        byte[] gbk = "中文\r\n测试".getBytes(ExportText.GBK);
        assert Arrays.equals(gbk, blank.save("中文\n测试", ExportText.GBK));
        Files.write(path, gbk);
        ExportText original = ExportText.read(path);
        assert original.encoding.equals(ExportText.GBK) && original.body.equals("中文\n测试");
        assert Arrays.equals(gbk, original.save(original.body, ExportText.GBK));
        reject(() -> original.save("🧩", ExportText.GBK));
        reject(() -> original.save("\uD800", ExportText.UTF8));
        String bom = "\uFEFF配置\r\n第一行";
        Files.write(path, bom.getBytes(ExportText.UTF8));
        ExportText marked = ExportText.read(path);
        assert marked.body.equals("配置\n第一行") && marked.alternate() == null;
        assert new String(marked.save(marked.body + "\n二", ExportText.UTF8), ExportText.UTF8).equals(bom + "\r\n二");
        assert new String(marked.save(marked.body, ExportText.GBK), ExportText.GBK).equals(bom.substring(1));
        Files.write(path, "中文".getBytes(ExportText.UTF8));
        ExportText both = ExportText.read(path);
        assert both.encoding.equals(ExportText.UTF8) && both.alternate().encoding.equals(ExportText.GBK);
        Files.write(path, new byte[]{0, 7});
        reject(() -> ExportText.read(path));
        // A lone GBK lead byte is incomplete on both Android and desktop JDKs.
        // Some Android GBK decoders accept 0xff as a single-byte character.
        Files.write(path, new byte[]{(byte)0x81});
        reject(() -> ExportText.read(path));
        Files.write(path, new byte[ExportText.LIMIT + 1]);
        reject(() -> ExportText.read(path));
        reject(() -> blank.save(new String(new char[ExportText.LIMIT + 1]), ExportText.UTF8));
    }
}
