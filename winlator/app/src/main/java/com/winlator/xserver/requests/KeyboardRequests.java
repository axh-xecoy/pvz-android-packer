package com.winlator.xserver.requests;

import static com.winlator.xserver.Keyboard.KEYSYMS_PER_KEYCODE;
import static com.winlator.xserver.XClientRequestHandler.RESPONSE_CODE_SUCCESS;

import com.winlator.xconnector.XInputStream;
import com.winlator.xconnector.XOutputStream;
import com.winlator.xconnector.XStreamLock;
import com.winlator.xserver.Keyboard;
import com.winlator.xserver.XClient;
import com.winlator.xserver.XKeycode;
import com.winlator.xserver.errors.XRequestError;

import java.io.IOException;

public abstract class KeyboardRequests {
    public static void getKeyboardMapping(XClient client, XInputStream inputStream, XOutputStream outputStream) throws IOException, XRequestError {
        int firstKeycode = inputStream.readUnsignedByte();
        int count = inputStream.readUnsignedByte();
        inputStream.skip(2);

        try (XStreamLock lock = outputStream.lock()) {
            outputStream.writeByte(RESPONSE_CODE_SUCCESS);
            outputStream.writeByte(KEYSYMS_PER_KEYCODE);
            outputStream.writeShort(client.getSequenceNumber());
            // X11 协议：length = keysyms_per_keycode * count（回复里的 CARD32 个数），
            // 原来这里只写了 count，且每个 keycode 只回 1 个 keysym，
            // 导致客户端拿到的整张键盘映射是错位的——文字输入因此一直是乱码。
            outputStream.writeInt(count * KEYSYMS_PER_KEYCODE);
            outputStream.writePad(24);

            int i = (firstKeycode - Keyboard.MIN_KEYCODE) * KEYSYMS_PER_KEYCODE;
            while (count != 0) {
                for (int k = 0; k < KEYSYMS_PER_KEYCODE; k++) {
                    // 客户端常会一次性索取 8..255 全范围；超出我们表的部分按 0 回
                    int keysym = (i >= 0 && i < client.xServer.keyboard.keysyms.length)
                            ? client.xServer.keyboard.keysyms[i] : 0;
                    outputStream.writeInt(keysym);
                    i++;
                }
                count--;
            }
        }
    }

    public static void getModifierMapping(XClient client, XInputStream inputStream, XOutputStream outputStream) throws IOException, XRequestError {
        try (XStreamLock lock = outputStream.lock()) {
            outputStream.writeByte(RESPONSE_CODE_SUCCESS);
            outputStream.writeByte((byte)2);
            outputStream.writeShort(client.getSequenceNumber());
            outputStream.writeInt(4);
            outputStream.writePad(24);
            // Two keycodes per Shift, Lock, Control, Mod1..Mod5 slot.
            outputStream.write(new byte[] {
                    XKeycode.KEY_SHIFT_L.id, XKeycode.KEY_SHIFT_R.id,
                    XKeycode.KEY_CAPS_LOCK.id, 0,
                    XKeycode.KEY_CTRL_L.id, XKeycode.KEY_CTRL_R.id,
                    XKeycode.KEY_ALT_L.id, XKeycode.KEY_ALT_R.id,
                    XKeycode.KEY_NUM_LOCK.id, 0, 0, 0,
                    XKeycode.KEY_WIN_L.id, XKeycode.KEY_WIN_R.id,
                    XKeycode.KEY_SCROLL_LOCK.id, 0
            });
        }
    }
}
