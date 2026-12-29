package com.pvzhe.hybrid;

import android.content.ContentResolver;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import android.provider.OpenableColumns;

import java.io.*;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.util.List;

/** Only use the document or tree the player picked. No filesystem paths from URIs. */
final class ExportDocuments {
    private final ContentResolver resolver;
    ExportDocuments(ContentResolver resolver) { this.resolver = resolver; }

    private InputStream read(Uri uri) throws IOException {
        InputStream in = resolver.openInputStream(uri);
        if (in == null) throw new IOException("无法打开文件");
        return in;
    }

    private OutputStream write(Uri uri) throws IOException {
        OutputStream out = resolver.openOutputStream(uri, "wt");
        if (out == null) throw new IOException("无法写入文件");
        return out;
    }

    String importFile(ExportTree.Incoming data, Uri uri) throws IOException {
        try (Cursor row = resolver.query(uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null);
             InputStream in = read(uri)) {
            if (row == null || !row.moveToFirst()) throw new IOException("无法读取文件名");
            String name = ExportTree.valid(row.getString(0));
            data.put(name, in);
            return name;
        }
    }

    void importZip(ExportTree.Incoming data, Uri uri) throws IOException {
        File archive = File.createTempFile("archive-", ".zip", data.stage.getParent().toFile());
        try {
            try (InputStream in = read(uri); OutputStream out = new FileOutputStream(archive)) {
                ExportTree.copy(in, out, 4L << 30);
            }
            data.unzip(archive);
        } finally {
            archive.delete();
        }
    }

    void importTree(ExportTree.Incoming data, Uri tree) throws IOException {
        importChildren(data, tree, DocumentsContract.getTreeDocumentId(tree), "");
    }

    private void importChildren(ExportTree.Incoming data, Uri tree, String id, String prefix) throws IOException {
        Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, id);
        String[] columns = {Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE};
        try (Cursor rows = resolver.query(children, columns, null, null, null)) {
            if (rows == null || rows.getExtras().getBoolean(DocumentsContract.EXTRA_LOADING))
                throw new IOException("目录尚未加载完成，请稍后重试");
            while (rows.moveToNext()) {
                String child = rows.getString(0);
                String name = prefix + ExportTree.valid(rows.getString(1));
                if (Document.MIME_TYPE_DIR.equals(rows.getString(2))) {
                    data.put(name, null);
                    importChildren(data, tree, child, name + "/");
                } else {
                    try (InputStream in = read(DocumentsContract.buildDocumentUriUsingTree(tree, child))) {
                        data.put(name, in);
                    }
                }
            }
        }
    }

    void exportFile(ExportTree store, File file, Uri dest) throws IOException {
        store.check(file.toPath());
        try (InputStream in = Files.newInputStream(file.toPath(), LinkOption.NOFOLLOW_LINKS);
             OutputStream out = write(dest)) {
            ExportTree.copy(in, out, Long.MAX_VALUE);
        }
    }

    void exportZip(ExportTree store, List<File> files, Uri dest) throws IOException {
        try (OutputStream out = write(dest)) { store.zip(files, out); }
    }

    void exportTree(ExportTree store, List<File> files, Uri tree, String name) throws IOException {
        Uri parent = DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree));
        copyChildren(store, files, create(parent, name, true));
    }

    private Uri create(Uri parent, String name, boolean folder) throws IOException {
        Uri dest = DocumentsContract.createDocument(resolver, parent,
                folder ? Document.MIME_TYPE_DIR : "application/octet-stream", name);
        if (dest == null) throw new IOException("无法创建 " + name);
        return dest;
    }

    private void copyChildren(ExportTree store, List<File> files, Uri parent) throws IOException {
        for (File file : files) {
            store.check(file.toPath());
            Uri dest = create(parent, file.getName(), file.isDirectory());
            if (file.isDirectory()) copyChildren(store, store.list(file), dest);
            else exportFile(store, file, dest);
        }
    }
}
