package com.winlator.xserver.extensions;

import static com.winlator.xserver.XClientRequestHandler.RESPONSE_CODE_SUCCESS;

import com.winlator.xconnector.XInputStream;
import com.winlator.xconnector.XOutputStream;
import com.winlator.xconnector.XStreamLock;
import com.winlator.xserver.XClient;
import com.winlator.xserver.XServer;
import com.winlator.xserver.errors.BadImplementation;
import com.winlator.xserver.errors.XRequestError;

import java.io.IOException;

/** XFixes subset for Mesa's Present update masks. We always copy the entire pixmap. */
public final class PanVkRegions extends Extension {
    public PanVkRegions(XServer server, byte opcode) {
        super(server, opcode);
    }

    @Override
    public String getName() { return "XFIXES"; }

    @Override
    public void handleRequest(XClient client, XInputStream input, XOutputStream output)
            throws IOException, XRequestError {
        switch (client.getRequestData()) {
            case 0: // QueryVersion
                client.skipRequest();
                try (XStreamLock lock = output.lock()) {
                    output.writeByte(RESPONSE_CODE_SUCCESS);
                    output.writeByte((byte)0);
                    output.writeShort(client.getSequenceNumber());
                    output.writeInt(0);
                    output.writeInt(2);
                    output.writeInt(0);
                    output.writePad(16);
                }
                break;
            case 5:  // CreateRegion
            case 10: // DestroyRegion
            case 11: // SetRegion
                client.skipRequest();
                break;
            default:
                throw new BadImplementation();
        }
    }
}
