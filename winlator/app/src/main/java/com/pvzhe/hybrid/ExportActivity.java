package com.pvzhe.hybrid;

import android.app.Activity;
import android.app.Dialog;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.TextUtils;
import android.text.format.Formatter;
import android.view.*;
import android.widget.*;

import com.winlator.R;
import com.winlator.xenvironment.RootFS;

import java.io.*;
import java.nio.charset.Charset;
import java.nio.file.Files;
import java.nio.file.Path;
import java.text.SimpleDateFormat;
import java.util.*;
import java.util.concurrent.*;

/** Terminal branch of a packaged launch. Never accepts a host path from an Intent. */
public final class ExportActivity extends Activity {
    private static final int FILES = 1, TREE = 2, ZIP = 3, OUT_FILE = 4, OUT_TREE = 5, OUT_ZIP = 6;
    private static final ExecutorService IO = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Set<File> selected = new LinkedHashSet<>();
    private List<File> items = Collections.emptyList();
    private final Rows rows = new Rows();
    private ListView list;
    private TextView title, status, empty, more, send, receive, notice;
    private LinearLayout selectionBar, pasteBar;
    private TextView paste;
    private ExportTransfer clipboard;
    private Operation revert;
    private ProgressBar progress;
    private int accent, text, muted;
    private String label = "文件管理";
    private String info = "";
    private int container, index = -1;
    private String[] labels = {}, paths = {};
    private boolean busy, game, gameRoot, opened;
    private PackagedPayload payload;
    private ExportDocuments documents;
    private ExportTree store;
    private File root, current, undoTarget, driveD;
    private Path work, undoStage;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        container = getIntent().getIntExtra("container_id", -1);
        if (container < 0 || !getApplicationInfo().sourceDir.equals(getIntent().getStringExtra("apk"))) {
            finishAndRemoveTask();
            return;
        }
        buildUi();
        documents = new ExportDocuments(getContentResolver());
        run("正在打开文件管理……", () -> {
            WineServerWait.awaitExit(RootFS.find(this).getTmpDir(), android.os.Process.myUid(), 12000);
            payload = PackagedPayload.load(this);
            if (state != null) payload.ensureCExports(this, container);
            labels = new String[payload.exports.length()];
            paths = new String[labels.length];
            for (int i = 0; i < labels.length; i++) {
                labels[i] = payload.exports.getJSONObject(i).getString("name");
                String path = payload.exports.getJSONObject(i).getString("path");
                paths[i] = path.charAt(0) + ":" + path.substring(1);
            }
            Path home = getFilesDir().toPath().resolve(".export-work");
            ExportTree.remove(home);
            work = Files.createDirectory(home);
            if (state != null && state.getInt("index", -1) >= 0) {
                loadDirectory(state.getInt("index"), state.getString("dir", ""));
                for (String name : state.getStringArrayList("selection")) {
                    File item = new File(current, ExportTree.valid(name));
                    store.check(item.toPath());
                    selected.add(item);
                }
            }
        }, () -> opened = true);
    }

    private void loadDirectory(int chosen, String sub) throws Exception {
        File base = payload.exportRoot(this, container, chosen);
        driveD = new File(getFilesDir().getCanonicalFile(), "packaged/" + payload.packId + "/D");
        ExportTree tree = new ExportTree(base);
        File dir = sub.isEmpty() ? base : new File(base, sub);
        List<File> children = tree.list(dir);
        root = base;
        File gameDir = payload.hostCwd(null, driveD);
        game = root.toPath().startsWith(gameDir.toPath());
        gameRoot = root.equals(gameDir);
        store = tree;
        label = labels[chosen];
        info = payload.exports.getJSONObject(chosen).optString("info", "");
        current = dir;
        items = children;
        index = chosen;
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        ArrayList<String> names = new ArrayList<>();
        if (!busy && current != null) {
            state.putInt("index", index);
            state.putString("dir", root.toPath().relativize(current.toPath()).toString());
            for (File f : selected) names.add(f.getName());
        }
        state.putStringArrayList("selection", names);
    }

    private int dp(int n) { return Math.round(n * getResources().getDisplayMetrics().density); }

    private LinearLayout row() {
        LinearLayout layout = new LinearLayout(this);
        layout.setGravity(Gravity.CENTER_VERTICAL);
        return layout;
    }

    private TextView text(String value, int size, int color) {
        TextView v = new TextView(this);
        v.setText(value);
        v.setSingleLine();
        v.setEllipsize(TextUtils.TruncateAt.END);
        v.setTextSize(size);
        v.setTextColor(color);
        v.setGravity(Gravity.CENTER_VERTICAL);
        return v;
    }

    private TextView action(LinearLayout parent, String value, View.OnClickListener listener) {
        TextView view = text(value, 14, accent);
        view.setGravity(Gravity.CENTER);
        view.setBackgroundResource(R.drawable.export_action);
        view.setPadding(dp(12), 0, dp(12), 0);
        view.setMinWidth(dp(48));
        view.setOnClickListener(listener);
        parent.addView(view, -2, dp(48));
        return view;
    }

    private void buildUi() {
        accent = getColor(R.color.game_accent);
        text = getColor(R.color.game_text);
        muted = getColor(R.color.game_muted);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setBackgroundColor(getColor(R.color.game_surface));
        page.setOnApplyWindowInsetsListener((v, insets) -> {
            v.setPadding(dp(16) + insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    dp(16) + insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets;
        });
        LinearLayout head = row();
        TextView back = action(head, "", v -> onBackPressed());
        back.setContentDescription("返回");
        back.setCompoundDrawablesWithIntrinsicBounds(R.drawable.export_back, 0, 0, 0);
        title = text("文件管理", 17, text);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setEllipsize(TextUtils.TruncateAt.START);
        head.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        receive = action(head, "导入", v -> importMenu());
        send = action(head, "导出全部", v -> exportMenu());
        more = action(head, "•••", v -> options());
        more.setContentDescription("更多操作");
        page.addView(head, -1, dp(56));
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setIndeterminate(true);
        progress.setIndeterminateTintList(ColorStateList.valueOf(accent));
        progress.setBackgroundColor(0x22FFFFFF);
        page.addView(progress, -1, dp(2));
        list = new ListView(this);
        // A list-wide ripple can keep drawing over the next directory at the same position.
        list.setSelector(android.R.color.transparent);
        list.setDivider(new ColorDrawable(0x14FFFFFF));
        list.setDividerHeight(1);
        list.setAdapter(rows);
        list.setOnItemClickListener((parent, v, i, id) -> {
            if (busy) return;
            if (index < 0) openRow(v, "正在打开" + labels[i] + "……", () -> loadDirectory(i, ""));
            else {
                File item = items.get(i);
                if (selected.isEmpty() && item.isDirectory()) browse(item, v);
                else toggle(item);
            }
        });
        list.setOnItemLongClickListener((parent, v, i, id) -> { if (!busy && index >= 0) toggle(items.get(i)); return true; });
        empty = text("此目录为空", 15, muted);
        empty.setGravity(Gravity.CENTER);
        FrameLayout body = new FrameLayout(this);
        body.addView(list);
        body.addView(empty);
        notice = text("", 13, text);
        notice.setGravity(Gravity.CENTER);
        notice.setPadding(dp(18), 0, dp(18), 0);
        notice.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        GradientDrawable pill = new GradientDrawable();
        pill.setCornerRadius(dp(20));
        pill.setColor(0xff27343a);
        pill.setStroke(dp(1), 0xff42575b);
        notice.setBackground(pill);
        notice.setElevation(dp(4));
        notice.setVisibility(View.GONE);
        FrameLayout.LayoutParams params = new FrameLayout.LayoutParams(-2, dp(38),
                Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        params.bottomMargin = dp(6);
        body.addView(notice, params);
        page.addView(body, new LinearLayout.LayoutParams(-1, 0, 1));
        LinearLayout bar = row();
        bar.setPadding(dp(12), 0, 0, 0);
        status = text("", 12, muted);
        bar.addView(status, new LinearLayout.LayoutParams(0, -2, 1));
        selectionBar = row();
        pasteBar = row();
        selectionBar.setVisibility(View.GONE);
        pasteBar.setVisibility(View.GONE);
        bar.addView(selectionBar);
        bar.addView(pasteBar);
        action(selectionBar, "复制", v -> remember(false));
        action(selectionBar, "移动", v -> remember(true));
        action(selectionBar, "压缩", v -> compress());
        action(selectionBar, "删除", v -> deleteSelection()).setTextColor(0xffffa59c);
        paste = action(pasteBar, "粘贴", v -> paste());
        action(pasteBar, "取消", v -> { clipboard = null; refresh(); });
        page.addView(bar, -1, dp(48));
        setContentView(page);
    }

    private static String date(SimpleDateFormat format, long millis) {
        return millis > 0 ? format.format(new Date(millis)) : "无法获取";
    }

    private final class Rows extends BaseAdapter {
        private final SimpleDateFormat format = new SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.ROOT);
        private List<File> visible = Collections.emptyList();
        private boolean home;
        @Override public void notifyDataSetChanged() {
            visible = items;
            home = index < 0;
            super.notifyDataSetChanged();
        }
        public int getCount() { return home ? labels.length : visible.size(); }
        public int getViewTypeCount() { return 2; }
        public int getItemViewType(int i) { return home ? 0 : 1; }
        public Object getItem(int i) { return home ? labels[i] : visible.get(i); }
        public long getItemId(int i) { return i; }
        public View getView(int i, View old, ViewGroup parent) {
            if (home) {
                LinearLayout entry = row();
                entry.setBackgroundResource(R.drawable.export_row);
                entry.setPadding(dp(14), dp(14), dp(14), dp(14));
                ImageView icon = new ImageView(ExportActivity.this);
                icon.setImageResource(R.drawable.export_folder);
                entry.addView(icon, dp(28), dp(28));
                LinearLayout info = new LinearLayout(ExportActivity.this);
                info.setOrientation(LinearLayout.VERTICAL);
                info.setPadding(dp(16), 0, dp(16), 0);
                info.addView(text(labels[i], 16, text));
                TextView path = text(paths[i], 12, muted);
                path.setPadding(0, dp(5), 0, 0);
                path.setEllipsize(TextUtils.TruncateAt.MIDDLE);
                info.addView(path);
                entry.addView(info, new LinearLayout.LayoutParams(0, -2, 1));
                entry.addView(text("›", 22, muted));
                return entry;
            }
            LinearLayout line = (LinearLayout)old;
            if (line == null) {
                line = row();
                line.setBackgroundResource(R.drawable.export_row);
                line.setPadding(dp(12), 0, dp(12), 0);
                line.setMinimumHeight(dp(54));
                line.setTag(new FileRow(line));
            }
            File file = visible.get(i);
            boolean dir = file.isDirectory(), checked = selected.contains(file);
            line.setActivated(checked);
            FileRow row = (FileRow)line.getTag();
            row.name.setText(file.getName());
            row.name.setCompoundDrawablesWithIntrinsicBounds(dir ? R.drawable.export_folder : R.drawable.export_file, 0, 0, 0);
            row.size.setText(dir ? "文件夹" : Formatter.formatShortFileSize(ExportActivity.this, file.length()));
            row.modified.setText("修改日期  " + date(format, file.lastModified()));
            row.mark.setText(checked ? "✓" : dir ? "›" : "");
            return line;
        }
    }

    private final class FileRow {
        final TextView name = text("", 15, text), size = text("", 12, muted);
        final TextView modified = text("", 12, muted), mark = text("", 19, accent);

        FileRow(LinearLayout line) {
            name.setCompoundDrawablePadding(dp(14));
            name.setEllipsize(TextUtils.TruncateAt.MIDDLE);
            mark.setGravity(Gravity.CENTER);
            LinearLayout.LayoutParams fill = new LinearLayout.LayoutParams(0, -2, 1);
            if (getResources().getConfiguration().screenWidthDp >= 600 * getResources().getConfiguration().fontScale) {
                line.addView(name, fill);
                line.addView(size, dp(86), -2);
                line.addView(modified, -2, -2);
            } else {
                LinearLayout column = new LinearLayout(ExportActivity.this);
                column.setOrientation(LinearLayout.VERTICAL);
                column.setPadding(0, dp(6), dp(6), dp(6));
                column.addView(name);
                modified.setSingleLine(false);
                column.addView(modified);
                line.addView(column, fill);
                line.addView(size, -2, -2);
            }
            line.addView(mark, dp(32), -2);
        }
    }

    private void toggle(File item) {
        if (!selected.add(item)) selected.remove(item);
        refresh();
    }

    private void refresh() {
        selectionBar.setVisibility(selected.isEmpty() ? View.GONE : View.VISIBLE);
        pasteBar.setVisibility(selected.isEmpty() && clipboard != null ? View.VISIBLE : View.GONE);
        paste.setVisibility(index < 0 ? View.GONE : View.VISIBLE);
        paste.setText(clipboard != null && clipboard.moving ? "移动到此处" : "粘贴");
        int visibility = index < 0 ? View.GONE : View.VISIBLE;
        for (View action : new View[]{receive, send, more}) action.setVisibility(visibility);
        if (index < 0) {
            title.setText("文件管理");
            status.setText(clipboard == null ? "选择要管理的目录" : "选择目标目录");
            empty.setVisibility(View.GONE);
            rows.notifyDataSetChanged();
            return;
        }
        String sub = root.toPath().relativize(current.toPath()).toString();
        title.setText(sub.isEmpty() ? label : label + "  /  " + sub.replace("/", "  /  "));
        status.setText(selected.isEmpty() ? items.size() + " 项    ·    长按多选" +
                (info.isEmpty() ? "" : "    ·    " + info) : "已选择 " + selected.size() + " 项");
        if (selected.isEmpty() && clipboard != null)
            status.setText("待" + (clipboard.moving ? "移动 " : "复制 ") + clipboard.entries.size() + " 项    ·    同名时自动编号");
        send.setText(selected.isEmpty() ? "导出全部" : "导出");
        send.setEnabled(!items.isEmpty());
        send.setAlpha(items.isEmpty() ? 0.4f : 1f);
        empty.setVisibility(items.isEmpty() ? View.VISIBLE : View.GONE);
        rows.notifyDataSetChanged();
    }

    private void openRow(View row, String message, Operation read) {
        // Keep the tapped row lit during fast reads. Back navigation has no tapped row.
        if (row != null) row.setActivated(true);
        long showAfter = row == null ? 0 : SystemClock.uptimeMillis() + 100;
        run(message, read, () -> list.setSelection(0), null, showAfter);
    }

    private void browse(File dir, View row) {
        openRow(row, "正在读取……", () -> {
            items = store.list(dir);
            current = dir;
        });
    }

    @Override public void onBackPressed() {
        if (busy) return;
        if (!selected.isEmpty()) { selected.clear(); refresh(); }
        else if (index < 0) finishAndRemoveTask();
        else if (current.equals(root)) {
            index = -1;
            current = null;
            items = Collections.emptyList();
            refresh();
            list.setSelection(0);
        }
        else browse(current.getParentFile(), null);
    }

    private AlertDialog.Builder dialog(String heading) {
        return new AlertDialog.Builder(this, R.style.ExportDialog).setTitle(heading).setNegativeButton("取消", null);
    }

    private void pick(int request, String filename) {
        Intent intent;
        if (request == TREE || request == OUT_TREE) intent = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        else {
            intent = new Intent(filename == null ? Intent.ACTION_OPEN_DOCUMENT : Intent.ACTION_CREATE_DOCUMENT);
            intent.setType(filename == null ? "*/*" : request == OUT_ZIP ? "application/zip" : "application/octet-stream");
            intent.addCategory(Intent.CATEGORY_OPENABLE);
            if (filename != null) intent.putExtra(Intent.EXTRA_TITLE, filename);
            if (request == FILES) intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        }
        try { startActivityForResult(intent, request); }
        catch (android.content.ActivityNotFoundException e) { showNotice("系统文件选择器不可用"); }
    }

    private void importMenu() {
        dialog("导入到当前目录").setItems(new String[]{"选择文件", "选择文件夹的内容", "解压 ZIP"},
                (d, i) -> pick(i + 1, null)).show();
    }

    private List<File> targets() {
        return new ArrayList<>(selected.isEmpty() ? items : selected);
    }

    private void exportMenu() {
        List<File> files = targets();
        boolean single = files.size() == 1 && files.get(0).isFile();
        String[] choices = single ? new String[]{"原始文件", "保存为 ZIP", "复制到文件夹"}
                : new String[]{"保存为 ZIP", "复制到文件夹"};
        dialog("导出 " + files.size() + " 项").setItems(choices, (d, i) -> {
            if (single && i == 0) pick(OUT_FILE, files.get(0).getName());
            else if (i == choices.length - 1) pick(OUT_TREE, null);
            else pick(OUT_ZIP, current.getName() + ".zip");
        }).show();
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (result != RESULT_OK || data == null || code < FILES || code > OUT_ZIP) return;
        if (busy) {
            // A system picker can return while Android is recreating the browser.
            IO.execute(() -> runOnUiThread(() -> {
                if (!isDestroyed() && !isFinishing() && !busy) onActivityResult(code, result, data);
            }));
            return;
        }
        Uri uri = data.getData();
        if (!opened || current == null || (uri != null && !"content".equals(uri.getScheme()))) return;
        if (code == FILES && data.getClipData() != null) {
            List<Uri> files = new ArrayList<>();
            for (int i = 0; i < data.getClipData().getItemCount(); i++) {
                Uri file = data.getClipData().getItemAt(i).getUri();
                if (file == null || !"content".equals(file.getScheme())) return;
                files.add(file);
            }
            prepareImport(code, files);
        } else if (uri != null && code <= ZIP) prepareImport(code, Collections.singletonList(uri));
        else if (uri != null) {
            List<File> files = targets();
            run("正在导出……", () -> {
                if (code == OUT_FILE) documents.exportFile(store, files.get(0), uri);
                if (code == OUT_TREE) documents.exportTree(store, files, uri, current.getName());
                if (code == OUT_ZIP) documents.exportZip(store, files, uri);
            }, () -> showNotice("导出完成"));
        }
    }

    private void prepareImport(int code, List<Uri> inputs) {
        PendingImport pending = new PendingImport();
        run("正在检查导入内容……", () -> pending.read(code, inputs), () -> pending.confirm(code));
    }

    // Read a picker URI only once. Commit the exact bytes the player reviewed.
    private final class PendingImport {
        private final Path staged = work.resolve("incoming");
        private String summary;
        private int overwrites;

        void read(int code, List<Uri> inputs) throws Exception {
            ExportTree.remove(staged);
            try {
                ExportTree.Incoming incoming = new ExportTree.Incoming(staged);
                String fileName = null;
                for (Uri uri : inputs) {
                    if (code == TREE) documents.importTree(incoming, uri);
                    else if (code == ZIP) documents.importZip(incoming, uri);
                    else fileName = documents.importFile(incoming, uri);
                }
                if (incoming.empty()) throw new IOException("没有可导入的内容");
                if (fileName != null && inputs.size() == 1) {
                    summary = "已选择「" + fileName + "」。";
                } else {
                    summary = incoming.fileCount() == 0 ? "将导入空文件夹。" : "将导入 " + incoming.fileCount() + " 个文件。";
                }
                overwrites = store.countOverwrites(current, staged);
            } catch (Exception e) {
                ExportTree.remove(staged);
                throw e;
            }
        }

        private AlertDialog.Builder prompt(String heading) {
            return dialog(heading).setNegativeButton("取消", (d, i) -> discard())
                    .setOnCancelListener(d -> discard());
        }

        private void discard() {
            IO.execute(() -> {
                try { ExportTree.remove(staged); }
                catch (IOException ignored) { /* Retried before the next import. */ }
            });
        }

        void confirm(int code) {
            String target = root.equals(current) ? label : current.getName();
            String message = summary;
            if (overwrites > 0)
                message += "\n将覆盖 " + overwrites + " 个同名文件，其他文件保留。";
            AlertDialog.Builder confirm = prompt("导入到「" + target + "」？")
                    .setMessage(message)
                    .setPositiveButton(overwrites > 0 ? "覆盖并导入" : "导入", (d, i) -> apply(false));
            if (!items.isEmpty() && code != FILES && !(gameRoot && root.equals(current))) {
                confirm.setNeutralButton("完整替换", (d, i) ->
                        prompt("完整替换当前目录？").setMessage("当前目录将只保留本次导入的内容。建议先导出备份。")
                                .setPositiveButton("替换", (v, j) -> apply(true)).show());
            }
            confirm.show();
        }

        private void apply(boolean replace) {
            change("正在导入……", stage -> {
                Files.move(staged, stage);
                if (!replace) store.retain(current, stage, Collections.emptySet());
            });
        }
    }

    private void remember(boolean move) {
        if (busy || selected.isEmpty()) return;
        clipboard = new ExportTransfer(store, selected, move);
        selected.clear();
        refresh();
    }

    private void paste() {
        ExportTransfer batch = clipboard;
        if (busy || batch == null || index < 0) return;
        modify(batch.moving ? "正在移动……" : "正在复制……", stage -> {
            List<File> targets = batch.destinations(store, current);
            if (batch.moving) {
                payload.checkMove(driveD, batch.entries);
                return relocate(batch.entries, targets);
            }
            batch.copyInto(targets, Files.createDirectory(stage));
            return relocate(staged(stage, targets), targets);
        }, () -> {}, null);
    }

    private List<File> staged(Path stage, List<File> entries) {
        List<File> result = new ArrayList<>();
        for (File item : entries) result.add(stage.resolve(item.getName()).toFile());
        return result;
    }

    private Operation relocate(List<File> from, List<File> to) throws IOException {
        ExportTransfer.Rename rename = (a, b) -> PackagedPayload.publish(a, b, false);
        ExportTransfer.move(from, to, rename);
        return () -> ExportTransfer.move(to, from, rename);
    }

    private void deleteSelection() {
        if (busy || selected.isEmpty()) return;
        List<File> files = targets();
        dialog("删除选中的 " + files.size() + " 项？").setMessage("文件夹中的内容也会被删除。")
                .setPositiveButton("删除", (d, i) -> modify("正在删除……", stage -> {
                    payload.checkMove(driveD, files);
                    for (File item : files) store.check(item.toPath());
                    return relocate(files, staged(Files.createDirectory(stage), files));
                }, () -> {}, null)).show();
    }

    private void showDetails() {
        List<File> files = targets();
        File single = files.size() == 1 ? files.get(0) : null;
        Map<String, String> fields = new LinkedHashMap<>();
        run("正在读取详细信息……", () -> {
            ExportTree.Details details = store.details(files);
            SimpleDateFormat format = new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.ROOT);
            Path target = (single == null ? current : single).toPath();
            String relative = root.toPath().relativize(target).toString();
            String path = paths[index] + (relative.isEmpty() ? "" : "/" + relative);
            if (single == null) fields.put("已选择", files.size() + " 项");
            else fields.put("类型", details.folders > 0 ? "文件夹" : "文件");
            fields.put(single == null ? "所在目录" : "路径", path);
            fields.put("大小", Formatter.formatFileSize(this, details.bytes) + "  ·  " + details.bytes + " 字节");
            if (single == null || details.folders > 0) {
                int folders = details.folders - (single == null ? 0 : 1);
                fields.put(single == null ? "合计" : "包含", details.files + " 个文件，" + folders + " 个文件夹");
            }
            fields.put(single == null ? "最近修改日期" : "修改日期", date(format, details.modified));
            if (single != null) {
                long created = PackagedPayload.creationTime(single);
                if (created > 0) fields.put("创建日期", date(format, created));
            }
        }, () -> {
            ScrollView scroll = new ScrollView(this);
            LinearLayout body = new LinearLayout(this);
            body.setOrientation(LinearLayout.VERTICAL);
            body.setPadding(dp(24), dp(12), dp(24), dp(8));
            for (Map.Entry<String, String> field : fields.entrySet()) {
                LinearLayout line = row();
                line.setGravity(Gravity.TOP);
                line.setPadding(0, dp(5), 0, dp(5));
                TextView key = text(field.getKey(), 14, muted);
                TextView value = text(field.getValue(), 14, text);
                key.setSingleLine(false);
                value.setSingleLine(false);
                line.addView(key, dp(single == null ? 100 : 74), -2);
                line.addView(value, new LinearLayout.LayoutParams(0, -2, 1));
                body.addView(line);
            }
            scroll.addView(body);
            dialog("详细信息").setView(scroll).setNegativeButton("关闭", null).show();
        });
    }

    private void compress() {
        if (busy || selected.isEmpty()) return;
        List<File> files = targets();
        String base = files.size() == 1 ? files.get(0).getName() : current.getName();
        form("压缩到当前目录", null, base + ".zip", name -> {
            String zip = name.toLowerCase(Locale.ROOT).endsWith(".zip") ? name : name + ".zip";
            ExportTree.valid(zip);
            for (File item : items)
                if (ExportTree.key(zip).equals(ExportTree.key(item.getName()))) throw new IOException("压缩包已存在");
            create("正在压缩……", zip, stage -> store.zip(files, Files.newOutputStream(stage)));
        });
    }

    private void options() {
        Map<String, Runnable> actions = new LinkedHashMap<>();
        if (revert != null && undoTarget.toPath().startsWith(root.toPath()))
            actions.put("撤销上次更改", this::undo);
        if (selected.isEmpty()) {
            actions.put("新建文本文件", () -> textDialog(null, new ExportText()));
            actions.put("新建文件夹", () -> nameDialog(null));
        } else if (selected.size() == 1) {
            File file = selected.iterator().next();
            String name = file.getName().toLowerCase(Locale.ROOT);
            if (file.isFile() && name.endsWith(".zip")) actions.put("解压 ZIP", () -> extract(file));
            if (file.isFile()) actions.put("编辑文本", () -> editText(file));
            actions.put(file.isDirectory() ? "重命名文件夹" : "重命名文件", () -> nameDialog(file));
        }
        if (!items.isEmpty()) actions.put(selected.size() == items.size() ? "取消全选" : "全选", () -> {
            if (selected.size() == items.size()) selected.clear();
            else selected.addAll(items);
            refresh();
        });
        if (!selected.isEmpty()) actions.put("查看详细信息", this::showDetails);
        if (selected.isEmpty() && gameRoot && current.equals(root))
            actions.put("恢复安装包中的游戏文件", () -> dialog("恢复原始游戏目录？")
                    .setMessage("游戏目录内的修改将丢失，C 盘中的存档会保留。")
                    .setPositiveButton("恢复", (d, i) -> change("正在恢复……", stage ->
                            payload.stageGame(getAssets(), Files.createDirectory(stage).toFile(), (m, p) -> {}))).show());
        List<String> keys = new ArrayList<>(actions.keySet());
        dialog("更多操作").setItems(keys.toArray(new String[0]), (d, i) -> actions.get(keys.get(i)).run()).show();
    }

    private interface FormAction { void save(String name) throws IOException; }

    private EditText field(String hint) {
        EditText view = new EditText(new ContextThemeWrapper(this, R.style.ExportDialog));
        view.setHint(hint);
        view.setTextColor(text);
        view.setHintTextColor(muted);
        view.setTextSize(15);
        return view;
    }

    // Validate before dismissing so a typo or name collision never loses the draft.
    private void form(String heading, File old, String initial, FormAction action) {
        LinearLayout fields = new LinearLayout(this);
        fields.setOrientation(LinearLayout.VERTICAL);
        fields.setPadding(dp(20), dp(6), dp(20), 0);
        EditText name = field("名称");
        name.setSingleLine();
        name.setText(initial);
        name.setSelectAllOnFocus(true);
        fields.addView(name, -1, -2);
        AlertDialog popup = dialog(heading).setView(fields)
                .setPositiveButton("确定", null).create();
        popup.setCanceledOnTouchOutside(false);
        popup.show();
        popup.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            try {
                action.save(validName(name, old));
                popup.dismiss();
            } catch (IOException e) { name.setError(e.getMessage()); }
        });
    }

    private String validName(EditText name, File old) throws IOException {
        String wanted = ExportTree.valid(name.getText().toString());
        for (File item : items)
            if (!item.equals(old) && ExportTree.key(wanted).equals(ExportTree.key(item.getName())))
                throw new IOException("名称已存在");
        return wanted;
    }

    private void nameDialog(File old) {
        boolean folder = old == null || old.isDirectory();
        String heading = old == null ? "新建文件夹" : folder ? "重命名文件夹" : "重命名文件（含后缀）";
        form(heading, old, old == null ? "" : old.getName(), name -> {
            if (old != null && old.getName().equals(name)) return;
            if (old == null) create("正在新建……", name, Files::createDirectory);
            else modify("正在重命名……", stage -> {
                store.check(old.toPath());
                List<File> source = Collections.singletonList(old);
                payload.checkMove(driveD, source);
                return relocate(source, Collections.singletonList(new File(current, name)));
            }, () -> {}, null);
        });
    }

    private void extract(File archive) {
        String base = archive.getName().substring(0, archive.getName().length() - 4);
        form("解压到新文件夹", null, base, name ->
                create("正在解压……", name, stage -> {
                    store.check(archive.toPath());
                    new ExportTree.Incoming(stage).unzip(archive);
                }));
    }

    private void editText(File file) {
        ExportText[] data = new ExportText[1];
        run("正在读取……", () -> {
            store.check(file.toPath());
            data[0] = ExportText.read(file.toPath());
        }, () -> textDialog(file, data[0]));
    }

    private void textDialog(File file, ExportText document) {
        Dialog editor = new Dialog(this, android.R.style.Theme_Material_NoActionBar_Fullscreen);
        LinearLayout page = new LinearLayout(this);
        page.setBackgroundColor(getColor(R.color.game_surface));
        page.setOrientation(LinearLayout.VERTICAL);
        page.setFocusableInTouchMode(true);
        LinearLayout toolbar = row();
        EditText name = field("文件名（含后缀）");
        name.setSingleLine();
        name.setImeOptions(android.view.inputmethod.EditorInfo.IME_FLAG_NO_EXTRACT_UI
                | android.view.inputmethod.EditorInfo.IME_ACTION_NEXT);
        name.setText(file == null ? "新建文本文档.txt" : file.getName());
        name.setSelectAllOnFocus(true);
        EditText content = field("输入文本");
        content.setGravity(Gravity.START | Gravity.TOP);
        content.setBackground(null);
        content.setPadding(dp(12), dp(3), dp(12), dp(3));
        content.setIncludeFontPadding(false);
        content.setTypeface(Typeface.MONOSPACE);
        content.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_FLAG_MULTI_LINE
                | android.text.InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        content.setImeOptions(android.view.inputmethod.EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        content.setText(document.body);
        content.setSelection(0);
        Runnable cancel = () -> {
            if (document.body.contentEquals(content.getText())) editor.dismiss();
            else dialog("放弃未保存的更改？").setPositiveButton("放弃", (d, i) -> editor.dismiss()).show();
        };
        action(toolbar, "取消", v -> cancel.run());
        toolbar.addView(file == null ? name : text(file.getName(), 15, text),
                new LinearLayout.LayoutParams(0, -2, 1));
        Charset[] target = {document.encoding};
        TextView encoding = action(toolbar, document.encoding.name() + " ▾", v -> {
            ExportText other = file != null && document.body.contentEquals(content.getText()) ? document.alternate() : null;
            List<String> choices = new ArrayList<>(Arrays.asList("保存为 UTF-8", "保存为 GBK"));
            if (other != null) choices.add("按 " + other.encoding.name() + " 重新读取");
            dialog("文本编码").setItems(choices.toArray(new String[0]), (d, i) -> {
                if (i == 2) {
                    editor.dismiss();
                    textDialog(file, other);
                } else {
                    target[0] = i == 0 ? ExportText.UTF8 : ExportText.GBK;
                    ((TextView)v).setText(target[0].name() + " ▾");
                }
            }).show();
        });
        encoding.setContentDescription("文本编码");
        action(toolbar, "保存", v -> {
            String wanted;
            try { wanted = validName(name, file); }
            catch (IOException invalid) { name.setError(invalid.getMessage()); return; }
            String input = content.getText().toString();
            if (file != null && document.body.equals(input) && target[0].equals(document.encoding)) {
                editor.dismiss();
                return;
            }
            byte[] bytes;
            try { bytes = document.save(input, target[0]); }
            catch (IOException invalid) {
                dialog("无法保存").setMessage(invalid.getMessage()).setNegativeButton("返回编辑", null).show();
                return;
            }
            editor.hide();
            modify("正在保存……", stage -> {
                if (file != null) store.check(file.toPath());
                Files.write(stage, bytes);
                return publish(stage.toFile(), new File(current, wanted), file != null);
            }, editor::dismiss, editor::show);
        });
        page.addView(toolbar, -1, dp(48));
        View divider = new View(this);
        divider.setBackgroundColor(0x22ffffff);
        page.addView(divider, -1, 1);
        page.addView(content, new LinearLayout.LayoutParams(-1, 0, 1));
        editor.setContentView(page);
        editor.setCancelable(false);
        editor.setOnKeyListener((d, key, event) -> {
            if (key != KeyEvent.KEYCODE_BACK) return false;
            if (event.getAction() == KeyEvent.ACTION_UP) cancel.run();
            return true;
        });
        Window window = editor.getWindow();
        window.setBackgroundDrawable(new ColorDrawable(getColor(R.color.game_surface)));
        if (android.os.Build.VERSION.SDK_INT >= 28) {
            WindowManager.LayoutParams attrs = window.getAttributes();
            attrs.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            window.setAttributes(attrs);
        }
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_NOTHING
                | WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);
        if (android.os.Build.VERSION.SDK_INT >= 30) window.setDecorFitsSystemWindows(false);
        page.setOnApplyWindowInsetsListener((v, insets) -> {
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets safe = insets.getInsets(WindowInsets.Type.displayCutout()
                        | WindowInsets.Type.navigationBars() | WindowInsets.Type.ime());
                v.setPadding(dp(16) + safe.left, safe.top, dp(16) + safe.right, safe.bottom);
            } else {
                v.setPadding(dp(16) + insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                        dp(16) + insets.getSystemWindowInsetRight(), v.getPaddingBottom());
            }
            return insets;
        });
        // Fullscreen windows ignore adjustResize on older Android. Keep the
        // editor above the keyboard even with a very tall landscape IME.
        android.graphics.Rect frame = new android.graphics.Rect();
        page.getViewTreeObserver().addOnGlobalLayoutListener(() -> {
            if (android.os.Build.VERSION.SDK_INT < 30) {
                page.getWindowVisibleDisplayFrame(frame);
                page.setPadding(page.getPaddingLeft(), page.getPaddingTop(), page.getPaddingRight(),
                        Math.max(0, page.getRootView().getHeight() - frame.bottom));
            }
            boolean compact = content.hasFocus() && page.getPaddingBottom() > dp(80)
                    && page.getHeight() - page.getPaddingBottom() < dp(200);
            toolbar.setVisibility(compact ? View.GONE : View.VISIBLE);
            divider.setVisibility(compact ? View.GONE : View.VISIBLE);
        });
        editor.show();
        page.requestFocus();
    }

    private interface Edit { void prepare(Path stage) throws Exception; }

    private interface Mutation { Operation apply(Path stage) throws Exception; }

    // A new entry moves out of the scratch slot. Replacing an existing one
    // exchanges it with the slot so undo always has the exact previous bytes.
    private Operation publish(File stage, File target, boolean replace) throws IOException {
        PackagedPayload.publish(stage, target, replace);
        return () -> PackagedPayload.publish(target, stage, replace);
    }

    private void create(String message, String name, Edit edit) {
        modify(message, stage -> {
            edit.prepare(stage);
            return publish(stage.toFile(), new File(current, name), false);
        }, () -> {}, null);
    }

    // Only whole-directory imports and restores need a complete staged directory.
    private void change(String message, Edit edit) {
        modify(message, stage -> {
            edit.prepare(stage);
            if (game) payload.checkGameFiles(driveD, current, stage.toFile());
            return publish(stage.toFile(), current, true);
        }, () -> {}, null);
    }

    private void modify(String message, Mutation mutation, Runnable committed, Runnable retry) {
        run(message, () -> {
            store.check(current.toPath());
            Path previous = undoStage;
            Path stage = work.resolve(previous != null && previous.endsWith("a") ? "b" : "a");
            ExportTree.remove(stage);
            try {
                revert = mutation.apply(stage);
            } catch (Exception e) {
                ExportTree.remove(stage);
                throw e;
            }
            undoTarget = current;
            undoStage = stage;
            items = store.list(current);
            if (previous != null) {
                try { ExportTree.remove(previous); }
                catch (IOException ignored) { /* Reclaimed when reusing this slot. */ }
            }
        }, () -> {
            committed.run();
            clipboard = null;
            selected.clear();
            showNotice("已保存，可在更多操作中撤销");
        }, retry);
    }

    private void undo() {
        File target = undoTarget;
        run("正在撤销……", () -> {
            store.check(target.toPath());
            revert.execute();
            revert = null;
            current = target;
            items = store.list(target);
            try { ExportTree.remove(undoStage); }
            catch (IOException ignored) { /* Reclaimed when reusing this slot. */ }
            undoStage = null;
        }, () -> { clipboard = null; selected.clear(); showNotice("已撤销"); });
    }

    private interface Operation { void execute() throws Exception; }

    private void run(String message, Operation task, Runnable done) {
        run(message, task, done, null);
    }

    private void run(String message, Operation task, Runnable done, Runnable retry) {
        run(message, task, done, retry, 0);
    }

    private void run(String message, Operation task, Runnable done, Runnable retry, long showAfter) {
        if (busy) return;
        if (!opened) for (View action : new View[]{receive, send, more}) action.setVisibility(View.GONE);
        notice.removeCallbacks(dismissNotice);
        dismissNotice.run();
        busy = true;
        selectionBar.setVisibility(View.GONE);
        pasteBar.setVisibility(View.GONE);
        Runnable showProgress = () -> {
            status.setText(message);
            empty.setVisibility(View.GONE);
            progress.setVisibility(View.VISIBLE);
        };
        if (showAfter == 0) showProgress.run();
        else ui.postAtTime(showProgress, showAfter + 50);
        list.setEnabled(false);
        receive.setEnabled(false);
        send.setEnabled(false);
        more.setEnabled(false);
        IO.execute(() -> {
            try {
                task.execute();
                ui.removeCallbacks(showProgress);
                ui.postAtTime(() -> complete(done, null, retry), Math.max(showAfter, SystemClock.uptimeMillis()));
            } catch (Exception e) {
                ui.removeCallbacks(showProgress);
                runOnUiThread(() -> complete(done, e, retry));
            }
        });
    }

    private void complete(Runnable done, Exception error, Runnable retry) {
        if (isDestroyed() || isFinishing()) return;
        busy = false;
        progress.setVisibility(View.INVISIBLE);
        if (error != null && !opened) {
            status.setText("打开失败");
            dialog("无法打开目录").setMessage(error.getMessage()).setOnDismissListener(d -> finishAndRemoveTask()).show();
            return;
        }
        list.setEnabled(true);
        receive.setEnabled(true);
        more.setEnabled(true);
        if (error == null) done.run();
        else {
            android.util.Log.w("PVZHE", "File operation failed", error);
            if (retry != null) retry.run();
            dialog("操作未完成").setMessage(error.getMessage()).show();
        }
        refresh();
    }

    private final Runnable dismissNotice = () -> notice.setVisibility(View.GONE);

    private void showNotice(String message) {
        notice.removeCallbacks(dismissNotice);
        notice.setText(message);
        notice.setVisibility(View.VISIBLE);
        notice.postDelayed(dismissNotice, 2300);
    }

    @Override protected void onDestroy() {
        if (notice != null) notice.removeCallbacks(dismissNotice);
        if (isFinishing()) IO.execute(() -> {
            try { if (work != null) ExportTree.remove(work); }
            catch (IOException ignored) { /* Clear the scratch area on the next visit. */ }
        });
        super.onDestroy();
    }
}
