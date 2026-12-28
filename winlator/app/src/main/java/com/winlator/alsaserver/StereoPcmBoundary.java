package com.winlator.alsaserver;

import java.nio.ByteBuffer;

/** Per-track history for little-endian float stereo transfers. */
final class StereoPcmBoundary {
    private static final int FRAME_BYTES = 8;
    private float left, right;

    void reset() {
        left = right = 0;
    }

    // The native DirectSound stream can restart at digital zero in the
    // middle of a sustained sound. Blend only that abrupt restart. Work
    // on the private ALSA copy, without queuing or inserting any frames.
    void smooth(ByteBuffer pcm, int sampleRate) {
        int end = pcm.limit();
        int frames = sampleRate / 1000;
        if (frames < 2 || end < frames * FRAME_BYTES || end % FRAME_BYTES != 0 || pcm.isReadOnly()) {
            reset();
            return;
        }

        float peak = peak(left, right);
        if (peak >= 0.01f && peak <= 1f && pcm.getFloat(0) == 0f && pcm.getFloat(4) == 0f) {
            float next = peak(pcm.getFloat(8), pcm.getFloat(12));
            // Preserve intentional silence and ordinary zero crossings.
            if (next > 0f && next < peak * 0.25f) {
                for (int i = 0; i < frames; i++) {
                    float t = (i + 1f) / frames;
                    float weight = t * t * (3f - 2f * t);
                    int offset = i * FRAME_BYTES;
                    pcm.putFloat(offset, left * (1f - weight) + pcm.getFloat(offset) * weight);
                    pcm.putFloat(offset + 4, right * (1f - weight) + pcm.getFloat(offset + 4) * weight);
                }
            }
        }

        left = pcm.getFloat(end - FRAME_BYTES);
        right = pcm.getFloat(end - 4);
    }

    private static float peak(float l, float r) {
        return Math.max(Math.abs(l), Math.abs(r));
    }
}
