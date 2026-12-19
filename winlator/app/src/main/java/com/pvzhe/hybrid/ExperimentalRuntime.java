package com.pvzhe.hybrid;

import android.content.Context;
import android.os.Process;
import android.os.UserHandle;
import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;

import com.winlator.BuildConfig;

import java.io.File;
import java.io.IOException;

/** Private rootfs alias for the opt-in, primary-user relocation test APK only. */
final class ExperimentalRuntime {
    // Fixed byte width of the pinned archives' embedded runtime prefix.
    private static final int PREFIX_WIDTH = 36;
    private static final String TARGET = "files/rootfs";

    static void prepare(Context context) throws IOException {
        if (!BuildConfig.EXPERIMENTAL_RUNTIME) return;
        String id = context.getPackageName();
        if (!BuildConfig.APPLICATION_ID.equals(id) || "com.winlator".equals(id) || !GameProfile.isPackagedBuild(context)
                || !Process.myUserHandle().equals(UserHandle.getUserHandleForUid(0))) {
            throw new IOException("实验运行时仅支持主用户下的独立测试包");
        }
        File privateDir = context.getDataDir();
        File legacyPrivateDir = new File("/data/data", id);
        int width = PREFIX_WIDTH - legacyPrivateDir.getAbsolutePath().length() - 1;
        if (width < 1 || !id.matches("[A-Za-z][A-Za-z0-9_]*(\\.[A-Za-z][A-Za-z0-9_]*)+")) {
            throw new IOException("非法的实验运行时包名");
        }
        StringBuilder aliasName = new StringBuilder("r");
        while (aliasName.length() < width) aliasName.append('_');
        try {
            // Bind mounts need not have the same canonical spelling.
            android.system.StructStat actual = Os.stat(privateDir.getAbsolutePath());
            android.system.StructStat legacy = Os.stat(legacyPrivateDir.getAbsolutePath());
            if (!OsConstants.S_ISDIR(actual.st_mode) || actual.st_uid != Process.myUid()
                    || actual.st_dev != legacy.st_dev || actual.st_ino != legacy.st_ino) {
                throw new IOException("实验运行时的应用私有路径与系统不匹配");
            }
        } catch (ErrnoException e) {
            throw new IOException("无法检查实验运行时的私有目录", e);
        }
        File alias = new File(legacyPrivateDir, aliasName.toString());
        String path = alias.getAbsolutePath();
        try {
            // Relative target stays within this APK's sandbox; never overwrite a file/link.
            try {
                Os.symlink(TARGET, path);
            } catch (ErrnoException exists) {
                if (exists.errno != OsConstants.EEXIST) throw exists;
            }
            if (!TARGET.equals(Os.readlink(path))) {
                throw new IOException("实验运行时目录别名已存在且不匹配");
            }
        } catch (ErrnoException e) {
            throw new IOException("无法创建实验运行时的私有目录别名", e);
        }
    }

    private ExperimentalRuntime() {}
}
