package com.pvzhe.hybrid;

import java.io.*;
import java.nio.ByteBuffer;
import java.nio.CharBuffer;
import java.nio.charset.*;
import java.nio.file.*;
import java.util.Arrays;

/** Strict, reversible text decoding. File extensions never decide the encoding. */
final class ExportText {
    static final int LIMIT = 256 * 1024;
    static final Charset UTF8 = StandardCharsets.UTF_8, GBK = Charset.forName("GBK");
    private static final String TOO_LARGE = "只支持编辑 256 KiB 以内的文本";
    private final byte[] bytes;
    final Charset encoding;
    final String body;
    private final String newline;
    private final boolean bom;

    ExportText() {
        bytes = new byte[0];
        encoding = UTF8;
        body = "";
        newline = "\r\n";
        bom = false;
    }

    private ExportText(byte[] bytes, Charset encoding) throws IOException {
        this.bytes = bytes;
        this.encoding = encoding;
        String text = encoding.newDecoder().decode(ByteBuffer.wrap(bytes)).toString();
        if (!Arrays.equals(bytes, encode(text, encoding)))
            throw new IOException("无法以 " + encoding.name() + " 无损读取");
        checkContent(text);
        bom = encoding.equals(UTF8) && text.startsWith("\uFEFF");
        newline = text.contains("\r\n") ? "\r\n" : text.contains("\n") ? "\n" : text.contains("\r") ? "\r" : "\r\n";
        body = normalize(bom ? text.substring(1) : text);
    }

    static ExportText read(Path file) throws IOException {
        if (Files.size(file) > LIMIT) throw new IOException(TOO_LARGE);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try (InputStream in = Files.newInputStream(file, LinkOption.NOFOLLOW_LINKS)) {
            ExportTree.copy(in, out, LIMIT);
        }
        byte[] data = out.toByteArray();
        try {
            return new ExportText(data, UTF8);
        } catch (CharacterCodingException invalidUtf8) {
            if (data.length >= 3 && data[0] == (byte)0xef && data[1] == (byte)0xbb && data[2] == (byte)0xbf)
                throw new IOException("文件带有 UTF-8 标记，但内容无法按 UTF-8 读取");
            try { return new ExportText(data, GBK); }
            catch (CharacterCodingException invalidGbk) { throw new IOException("无法按 UTF-8 或 GBK 读取，请导出后编辑"); }
        }
    }

    ExportText alternate() {
        if (bom) return null;
        try {
            ExportText other = new ExportText(bytes, encoding.equals(UTF8) ? GBK : UTF8);
            return body.equals(other.body) ? null : other;
        } catch (IOException invalid) { return null; }
    }

    private static String normalize(String value) {
        return value.replace("\r\n", "\n").replace('\r', '\n');
    }

    private static void checkContent(String value) throws IOException {
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (Character.isISOControl(c) && c != '\n' && c != '\r' && c != '\t')
                throw new IOException("内容包含二进制控制字符，无法作为文本编辑");
        }
    }

    private static byte[] encode(String content, Charset target) throws IOException {
        ByteBuffer buf = target.newEncoder().encode(CharBuffer.wrap(content));
        byte[] data = new byte[buf.remaining()];
        buf.get(data);
        return data;
    }

    byte[] save(String input, Charset target) throws IOException {
        if (body.equals(input) && encoding.equals(target)) return bytes;
        if (input.length() > LIMIT) throw new IOException(TOO_LARGE);
        checkContent(input);
        String value = (bom && target.equals(UTF8) ? "\uFEFF" : "") + normalize(input).replace("\n", newline);
        try {
            byte[] result = encode(value, target);
            if (result.length > LIMIT) throw new IOException(TOO_LARGE);
            if (target.newDecoder().decode(ByteBuffer.wrap(result)).toString().equals(value)) return result;
        } catch (CharacterCodingException invalid) {
            // Both unmappable input and lossy charset substitutions must stop a save.
        }
        throw new IOException(target.name() + " 无法无损保存部分字符，请检查内容或更换编码");
    }
}
