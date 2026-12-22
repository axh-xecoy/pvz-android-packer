package com.winlator.xenvironment.components;

import com.winlator.alsaserver.ALSAClient;
import com.winlator.alsaserver.ALSAClientConnectionHandler;
import com.winlator.alsaserver.ALSARequestHandler;
import com.winlator.xconnector.UnixSocketConfig;
import com.winlator.xconnector.XConnectorEpoll;
import com.winlator.xenvironment.EnvironmentComponent;

public class ALSAServerComponent extends EnvironmentComponent {
    private XConnectorEpoll connector;
    private final UnixSocketConfig socketConfig;
    private final ALSAClientConnectionHandler connections;
    private final boolean pauseWithGame;

    public ALSAServerComponent(UnixSocketConfig socketConfig, ALSAClient.Options options, boolean pauseWithGame) {
        this.socketConfig = socketConfig;
        this.pauseWithGame = pauseWithGame;
        connections = new ALSAClientConnectionHandler(options);
    }

    @Override
    public void onPause() {
        if (pauseWithGame) connections.setSuspended(true);
    }

    @Override
    public void onResume() {
        if (pauseWithGame) connections.setSuspended(false);
    }

    @Override
    public void start() {
        if (connector != null) return;
        ALSAClient.assignFramesPerBuffer(environment.getContext());
        connector = new XConnectorEpoll(socketConfig, connections, new ALSARequestHandler());
        connector.setMultithreadedClients(true);
        connector.start();
    }

    @Override
    public void stop() {
        if (connector != null) {
            connector.destroy();
            connector = null;
        }
    }
}
