package com.winlator.xserver.extensions;

import android.util.Log;

import com.winlator.core.Callback;
import com.winlator.sysvshm.SysVSharedMemory;
import com.winlator.xconnector.XConnectorEpoll;
import com.winlator.xserver.Drawable;

import java.nio.ByteBuffer;

/** One DRI3 linear pixmap. The drawable and each queued present hold one reference. */
final class PanVkBuffer implements Callback<Drawable> {
    private final int fd;
    private final ByteBuffer mapping;
    private boolean logged;
    private int references = 1;

    PanVkBuffer(int fd, ByteBuffer mapping) {
        this.fd = fd;
        this.mapping = mapping;
    }

    @androidx.annotation.Keep
    private static native int syncRead(int fd, boolean start);

    private boolean sync(boolean start) {
        int error = syncRead(fd, start);
        if (error != 0 && !logged) {
            Log.w("PanVK", "DMA-BUF " + (start ? "begin" : "end") + " read failed, errno=" + error);
            logged = true;
        }
        return error == 0;
    }

    boolean beginRead() { return sync(true); }

    void endRead() { sync(false); }

    @Override
    public void call(Drawable drawable) {
        release();
    }

    synchronized void retain() {
        references++;
    }

    synchronized void release() {
        if (--references > 0) return;
        SysVSharedMemory.unmapSHMSegment(mapping, mapping.capacity());
        XConnectorEpoll.closeFd(fd);
    }
}
