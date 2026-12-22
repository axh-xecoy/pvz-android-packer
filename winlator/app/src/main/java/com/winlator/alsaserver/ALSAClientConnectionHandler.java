package com.winlator.alsaserver;

import com.winlator.xconnector.ConnectedClient;
import com.winlator.xconnector.ConnectionHandler;

import java.util.HashSet;

public class ALSAClientConnectionHandler implements ConnectionHandler {
    private final ALSAClient.Options options;
    private final HashSet<ALSAClient> streams = new HashSet<>();
    private boolean suspended;

    public synchronized void setSuspended(boolean value) {
        suspended = value;
        for (ALSAClient stream : streams) stream.setSuspended(value);
    }

    public ALSAClientConnectionHandler(ALSAClient.Options options) {
        this.options = options;
    }

    @Override
    public synchronized void handleNewConnection(ConnectedClient client) {
        ALSAClient stream = new ALSAClient(options);
        stream.setSuspended(suspended);
        streams.add(stream);
        client.setTag(stream);
    }

    @Override
    public void handleConnectionShutdown(ConnectedClient client) {
        ALSAClient stream = (ALSAClient)client.getTag();
        if (stream == null) return;
        synchronized (this) {
            streams.remove(stream);
        }
        stream.release();
    }
}
