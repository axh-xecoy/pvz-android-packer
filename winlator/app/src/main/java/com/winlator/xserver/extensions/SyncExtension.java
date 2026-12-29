package com.winlator.xserver.extensions;

import android.util.SparseBooleanArray;
import android.util.SparseArray;

import com.winlator.sysvshm.SysVSharedMemory;
import com.winlator.xserver.errors.BadAlloc;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.HashSet;

import com.winlator.xconnector.XInputStream;
import com.winlator.xconnector.XOutputStream;
import com.winlator.xserver.XClient;
import com.winlator.xserver.XServer;
import com.winlator.xserver.errors.BadFence;
import com.winlator.xserver.errors.BadIdChoice;
import com.winlator.xserver.errors.BadImplementation;
import com.winlator.xserver.errors.BadMatch;
import com.winlator.xserver.errors.XRequestError;

import java.io.IOException;
import java.util.concurrent.TimeUnit;

public class SyncExtension extends Extension {
    private final SparseBooleanArray fences = new SparseBooleanArray();

    private static abstract class ClientOpcodes {
        private static final byte CREATE_FENCE = 14;
        private static final byte TRIGGER_FENCE = 15;
        private static final byte RESET_FENCE = 16;
        private static final byte DESTROY_FENCE = 17;
        private static final byte AWAIT_FENCE = 19;
    }

    public SyncExtension(XServer xServer, byte majorOpcode) {
        super(xServer, majorOpcode);
    }

    @Override
    public String getName() {
        return "SYNC";
    }

    @Override
    public byte getErrorCount() {
        return 1;
    }

    private final SparseArray<ByteBuffer> shared = new SparseArray<>();
    private final SparseArray<XClient> owners = new SparseArray<>();
    private final HashSet<XClient> watched = new HashSet<>();

    @androidx.annotation.Keep
    private static native void signalShared(ByteBuffer memory);

    void importFence(XClient client, int id, int fd, boolean triggered) throws XRequestError {
        synchronized (fences) {
            if (fences.indexOfKey(id) >= 0) throw new BadIdChoice(id);
            try (android.os.ParcelFileDescriptor file = android.os.ParcelFileDescriptor.fromFd(fd)) {
                if (file.getStatSize() < 4) throw new BadMatch();
            } catch (IOException e) {
                throw new BadAlloc();
            }
            ByteBuffer memory = SysVSharedMemory.mapSHMSegment(fd, 4, 0, false);
            if (memory == null) throw new BadAlloc();
            shared.put(id, memory.order(ByteOrder.nativeOrder()));
            owners.put(id, client);
            fences.put(id, triggered);
            if (triggered) signalShared(memory);
            if (watched.add(client)) client.addOnDestroyListener(this::releaseClient);
        }
    }

    private void releaseClient(XClient client) {
        synchronized (fences) {
            watched.remove(client);
            for (int i = owners.size() - 1; i >= 0; i--) {
                if (owners.valueAt(i) == client) releaseFence(owners.keyAt(i));
            }
        }
    }

    private void releaseFence(int id) {
        ByteBuffer memory = shared.get(id);
        if (memory != null) {
            shared.remove(id);
            owners.remove(id);
            SysVSharedMemory.unmapSHMSegment(memory, 4);
        }
        fences.delete(id);
    }

    private boolean triggered(int id) {
        ByteBuffer memory = shared.get(id);
        return memory == null ? fences.get(id) : memory.getInt(0) == 1;
    }

    public void setTriggered(int id) {
        synchronized (fences) {
            if (fences.indexOfKey(id) < 0) return;
            ByteBuffer memory = shared.get(id);
            if (memory != null) signalShared(memory);
            fences.put(id, true);
        }
    }

    private boolean isAnyTriggered(int[] ids) throws XRequestError {
        synchronized (fences) {
            for (int id : ids) {
                if (fences.indexOfKey(id) < 0) throw new BadFence(id);
                if (triggered(id)) return true;
            }
            return false;
        }
    }

    private void createFence(XClient client, XInputStream inputStream, XOutputStream outputStream) throws IOException, XRequestError {
        synchronized (fences) {
            inputStream.skip(4);
            int id = inputStream.readInt();

            if (fences.indexOfKey(id) >= 0) throw new BadIdChoice(id);

            boolean initiallyTriggered = inputStream.readByte() == 1;
            inputStream.skip(3);

            fences.put(id, initiallyTriggered);
        }
    }

    private void triggerFence(XClient client, XInputStream inputStream, XOutputStream outputStream) throws IOException, XRequestError {
        synchronized (fences) {
            int id = inputStream.readInt();
            if (fences.indexOfKey(id) < 0) throw new BadFence(id);
            setTriggered(id);
        }
    }

    private void resetFence(XClient client, XInputStream inputStream, XOutputStream outputStream) throws IOException, XRequestError {
        synchronized (fences) {
            int id = inputStream.readInt();
            if (fences.indexOfKey(id) < 0) throw new BadFence(id);

            if (!triggered(id)) throw new BadMatch();
            ByteBuffer memory = shared.get(id);
            if (memory != null) memory.putInt(0, 0);

            fences.put(id, false);
        }
    }

    private void destroyFence(XClient client, XInputStream inputStream, XOutputStream outputStream) throws IOException, XRequestError {
        synchronized (fences) {
            int id = inputStream.readInt();
            if (fences.indexOfKey(id) < 0) throw new BadFence(id);
            releaseFence(id);
        }
    }

    private void awaitFence(XClient client, XInputStream inputStream, XOutputStream outputStream) throws IOException, XRequestError {
        int length = client.getRemainingRequestLength();
        int[] ids = new int[length / 4];
        int i = 0;

        while (length != 0) {
            ids[i++] = inputStream.readInt();
            length -= 4;
        }

        int busyWaitIter = 0;
        while (!isAnyTriggered(ids)) {
            try {
                if (busyWaitIter++ < 500) {
                    Thread.yield();
                }
                else TimeUnit.MICROSECONDS.sleep(100);
            }
            catch (InterruptedException e) {
                break;
            }
        }
    }

    @Override
    public void handleRequest(XClient client, XInputStream inputStream, XOutputStream outputStream) throws IOException, XRequestError {
        int opcode = client.getRequestData();
        switch (opcode) {
            case ClientOpcodes.CREATE_FENCE :
                createFence(client, inputStream, outputStream);
                break;
            case ClientOpcodes.TRIGGER_FENCE:
                triggerFence(client, inputStream, outputStream);
                break;
            case ClientOpcodes.RESET_FENCE:
                resetFence(client, inputStream, outputStream);
                break;
            case ClientOpcodes.DESTROY_FENCE:
                destroyFence(client, inputStream, outputStream);
                break;
            case ClientOpcodes.AWAIT_FENCE:
                awaitFence(client, inputStream, outputStream);
                break;
            default:
                throw new BadImplementation();
        }
    }
}
