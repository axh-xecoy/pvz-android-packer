package com.winlator.widget;

import android.annotation.SuppressLint;
import android.content.Context;
import android.opengl.GLSurfaceView;
import android.view.ViewGroup;
import android.widget.FrameLayout;

import com.winlator.renderer.GLRenderer;
import com.winlator.xserver.XServer;

@SuppressLint("ViewConstructor")
public class XServerView extends GLSurfaceView {
    private final GLRenderer renderer;
    private float leftBarFraction, rightBarFraction;

    public XServerView(Context context, XServer xServer) {
        super(context);
        setLayoutParams(new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setEGLContextClientVersion(3);
        setEGLConfigChooser(8, 8, 8, 8, 0, 0);
        setPreserveEGLContextOnPause(true);
        renderer = new GLRenderer(this, xServer);
        setRenderer(renderer);
        setRenderMode(RENDERMODE_WHEN_DIRTY);
    }

    public GLRenderer getRenderer() {
        return renderer;
    }

    // Snapshot the actual viewport on the GL thread. Surface pixels need not
    // match Android layout pixels, so convert to view coordinates at layout time.
    public void updateViewport(int surfaceWidth, int offsetX, int contentWidth) {
        if (surfaceWidth <= 0 || contentWidth <= 0) return;
        float left = Math.max(0, offsetX) / (float)surfaceWidth;
        float right = Math.max(0, surfaceWidth - offsetX - contentWidth) / (float)surfaceWidth;
        post(() -> {
            if (left == leftBarFraction && right == rightBarFraction) return;
            leftBarFraction = left;
            rightBarFraction = right;
            requestLayout();
        });
    }

    public int getLeftBarWidth() {
        return Math.round(getWidth() * leftBarFraction);
    }

    public int getRightBarWidth() {
        return Math.round(getWidth() * rightBarFraction);
    }
}
