package com.winlator.widget;

import android.annotation.SuppressLint;
import android.content.Context;
import android.opengl.GLSurfaceView;
import android.view.ViewGroup;
import android.widget.FrameLayout;

import com.winlator.renderer.GLRenderer;
import com.winlator.renderer.ViewTransformation;
import com.winlator.xserver.XServer;

@SuppressLint("ViewConstructor")
public class XServerView extends GLSurfaceView {
    private final GLRenderer renderer;
    private float leftBarFraction, rightBarFraction, topBarFraction, bottomBarFraction;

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
    public void updateViewport(int w, int h, ViewTransformation viewport) {
        if (w <= 0 || h <= 0) return;
        // A stretched viewport fills the surface. GL measures Y from the bottom.
        float left = viewport == null ? 0 : Math.max(0, viewport.viewOffsetX) / (float)w;
        float right = viewport == null ? 0 : Math.max(0, w - viewport.viewOffsetX - viewport.viewWidth) / (float)w;
        float bottom = viewport == null ? 0 : Math.max(0, viewport.viewOffsetY) / (float)h;
        float top = viewport == null ? 0 : Math.max(0, h - viewport.viewOffsetY - viewport.viewHeight) / (float)h;
        post(() -> {
            if (left == leftBarFraction && right == rightBarFraction
                    && top == topBarFraction && bottom == bottomBarFraction) return;
            leftBarFraction = left;
            rightBarFraction = right;
            topBarFraction = top;
            bottomBarFraction = bottom;
            requestLayout();
        });
    }

    public int getLeftBarWidth() {
        return Math.round(getWidth() * leftBarFraction);
    }

    public int getRightBarWidth() {
        return Math.round(getWidth() * rightBarFraction);
    }

    public int getTopBarHeight() {
        return Math.round(getHeight() * topBarFraction);
    }

    public int getBottomBarHeight() {
        return Math.round(getHeight() * bottomBarFraction);
    }
}
