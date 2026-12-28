package com.winlator.alsaserver;

import android.content.Context;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioTrack;
import android.os.Handler;
import android.os.Looper;

import com.winlator.contentdialog.AudioDriverConfigDialog;
import com.winlator.core.KeyValueSet;
import com.winlator.math.Mathf;
import com.winlator.sysvshm.SysVSharedMemory;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;

public class ALSAClient {
    public static final boolean USE_SHARED_MEMORY = true;
    public static final byte BUFFER_OFFSET = 4;
    public enum DataType {
        U8(1), S16LE(2), S16BE(2), FLOATLE(4), FLOATBE(4);
        public final byte byteCount;

        DataType(int byteCount) {
            this.byteCount = (byte)byteCount;
        }
    }
    private DataType dataType = DataType.U8;
    private AudioTrack audioTrack = null;
    private boolean suspended;
    private boolean resumeOnWrite;
    private byte channels = 2;
    private int sampleRate = 0;
    private int position;
    private int bufferSize;
    private byte frameBytes;
    private int previousUnderrunCount = 0;
    private int bufferCapacity;
    private int trackBufferFrames;
    private int primeFrames;
    private int queuedFrames;
    private boolean priming;
    private int primeGeneration;
    private ByteBuffer sharedBuffer;
    private ByteBuffer auxBuffer;
    private final StereoPcmBoundary boundary = new StereoPcmBoundary();
    protected final Options options;
    private static short framesPerBuffer = 256;

    public static class Options {
        public boolean primePlayback;
        public short latencyMillis = AudioDriverConfigDialog.DEFAULT_LATENCY_MILLIS;
        public byte performanceMode = AudioTrack.PERFORMANCE_MODE_LOW_LATENCY;
        public float volume = AudioDriverConfigDialog.DEFAULT_VOLUME;

        public static Options fromKeyValueSet(KeyValueSet config) {
            if (config == null || config.isEmpty()) return new Options();
            Options options = new Options();
            switch (config.get("performanceMode")) {
                case "0" :
                    options.performanceMode = AudioTrack.PERFORMANCE_MODE_NONE;
                    break;
                case "1" :
                    options.performanceMode = AudioTrack.PERFORMANCE_MODE_LOW_LATENCY;
                    break;
                case "2" :
                    options.performanceMode = AudioTrack.PERFORMANCE_MODE_POWER_SAVING;
                    break;
            }

            options.volume = config.getFloat("volume", AudioDriverConfigDialog.DEFAULT_VOLUME);
            options.latencyMillis = (short)config.getInt("latencyMillis", AudioDriverConfigDialog.DEFAULT_LATENCY_MILLIS);
            return options;
        }
    }

    public ALSAClient(Options options) {
        this.options = options;
    }

    public synchronized void release() {
        boundary.reset();
        resumeOnWrite = false;
        priming = false;
        if (sharedBuffer != null) {
            SysVSharedMemory.unmapSHMSegment(sharedBuffer, sharedBuffer.capacity());
            sharedBuffer = null;
        }

        if (audioTrack != null) {
            audioTrack.pause();
            audioTrack.flush();
            audioTrack.release();
            audioTrack = null;
        }
    }

    public static int getPCMEncoding(DataType dataType) {
        switch (dataType) {
            case U8:
                return AudioFormat.ENCODING_PCM_8BIT;
            case S16LE:
            case S16BE:
                return AudioFormat.ENCODING_PCM_16BIT;
            case FLOATLE:
            case FLOATBE:
                return AudioFormat.ENCODING_PCM_FLOAT;
            default:
                return AudioFormat.ENCODING_DEFAULT;
        }
    }

    public static int getChannelConfig(int channels) {
        return channels <= 1 ? AudioFormat.CHANNEL_OUT_MONO : AudioFormat.CHANNEL_OUT_STEREO;
    }

    public synchronized void prepare() {
        position = 0;
        previousUnderrunCount = 0;
        frameBytes = (byte)(channels * dataType.byteCount);
        release();

        if (!isValidBufferSize()) return;

        AudioFormat format = new AudioFormat.Builder()
            .setEncoding(getPCMEncoding(dataType))
            .setSampleRate(sampleRate)
            .setChannelMask(getChannelConfig(channels))
            .build();

        // The ALSA buffer also sizes the shared memory. Give Android room for
        // another transfer without changing Wine's period or its write pointer.
        int requestedFrames = options.primePlayback ? 2 * bufferSize : bufferSize;
        audioTrack = new AudioTrack.Builder()
            .setPerformanceMode(options.performanceMode)
            .setAudioFormat(format)
            .setBufferSizeInBytes(requestedFrames * frameBytes)
            .build();

        bufferCapacity = audioTrack.getBufferCapacityInFrames();
        trackBufferFrames = audioTrack.getBufferSizeInFrames();
        primeFrames = options.primePlayback
                ? Math.min(trackBufferFrames, bufferSize + framesPerBuffer) : 0;
        if (options.volume != 1.0f) audioTrack.setVolume(options.volume);
        start();
    }

    public synchronized void start() {
        if (audioTrack == null) return;
        if (suspended) {
            resumeOnWrite = true;
        }
        else if (!priming && audioTrack.getPlayState() != AudioTrack.PLAYSTATE_PLAYING) {
            if (resumeOnWrite) audioTrack.flush();
            boolean empty = resumeOnWrite || audioTrack.getPlayState() == AudioTrack.PLAYSTATE_STOPPED;
            resumeOnWrite = false;
            if (empty && primeFrames > 0) {
                priming = true;
                queuedFrames = 0;
                primeGeneration++;
            }
            else audioTrack.play();
        }
    }

    // Called under the lifecycle lock. A stopped track cannot consume a
    // blocking write. On a short write, start it and let the normal loop
    // submit the remaining bytes at the current ByteBuffer position.
    private void prime(ByteBuffer data) {
        int written = audioTrack.write(data, data.remaining(), AudioTrack.WRITE_NON_BLOCKING);
        boolean first = queuedFrames == 0;
        if (written > 0) queuedFrames += written / frameBytes;
        if (data.hasRemaining() || queuedFrames >= primeFrames) {
            finishPriming();
        }
        else if (first && queuedFrames > 0) {
            // A short, isolated sound may never supply another transfer.
            int generation = primeGeneration;
            new Handler(Looper.getMainLooper()).postDelayed(() -> {
                synchronized (ALSAClient.this) {
                    if (priming && primeGeneration == generation) finishPriming();
                }
            }, (primeFrames * 1000L + sampleRate - 1) / sampleRate);
        }
    }

    private void finishPriming() {
        priming = false;
        audioTrack.play();
    }

    synchronized void setSuspended(boolean value) {
        if (suspended == value) return;
        boundary.reset();
        suspended = value;
        if (value && audioTrack != null && (priming || audioTrack.getPlayState() == AudioTrack.PLAYSTATE_PLAYING)) {
            priming = false;
            resumeOnWrite = true;
            audioTrack.pause();
            audioTrack.flush();
        }
    }

    public synchronized void stop() {
        boundary.reset();
        resumeOnWrite = false;
        priming = false;
        if (audioTrack != null) {
            audioTrack.stop();
            audioTrack.flush();
        }
    }

    public synchronized void pause() {
        boundary.reset();
        resumeOnWrite = false;
        priming = false;
        if (audioTrack != null) audioTrack.pause();
    }

    public synchronized void drain() {
        boundary.reset();
        if (priming && queuedFrames > 0) {
            finishPriming();
            return;
        }
        if (audioTrack != null) audioTrack.flush();
    }

    public void writeDataToTrack(ByteBuffer data) {
        if (dataType == DataType.S16LE || dataType == DataType.FLOATLE) {
            data.order(ByteOrder.LITTLE_ENDIAN);
        }
        else if (dataType == DataType.S16BE || dataType == DataType.FLOATBE) {
            data.order(ByteOrder.BIG_ENDIAN);
        }

        if (audioTrack != null) {
            int bytesWritten;
            data.position(0);

            // A pause can interrupt WRITE_BLOCKING. Never hold the lifecycle
            // lock across it or play the tail of an old buffer after resume.
            synchronized (this) {
                if (suspended) {
                    position += data.limit();
                    return;
                }
                if (resumeOnWrite) start();
                if (options.primePlayback && data == auxBuffer && dataType == DataType.FLOATLE && channels == 2) {
                    boundary.smooth(data, sampleRate);
                }
                if (priming && data.hasRemaining()) prime(data);
            }
            while (data.hasRemaining()) {
                try {
                    bytesWritten = audioTrack.write(data, data.remaining(), AudioTrack.WRITE_BLOCKING);
                    if (bytesWritten > 0) increaseBufferSizeIfUnderrunOccurs();
                }
                catch (IllegalStateException e) {
                    bytesWritten = AudioTrack.ERROR_INVALID_OPERATION;
                }
                if (!data.hasRemaining()) break;
                synchronized (this) {
                    // Count discarded frames too. The ALSA producer already
                    // handed off this entire buffer before the pause.
                    if (suspended || resumeOnWrite) {
                        data.position(data.limit());
                        break;
                    }
                }
                if (bytesWritten <= 0) break;
            }

            position += data.position();
            data.rewind();
        }
    }

    private void increaseBufferSizeIfUnderrunOccurs() {
        // Once full, querying the native track after every PCM write cannot help.
        if (trackBufferFrames >= bufferCapacity) return;
        int underrunCount = audioTrack.getUnderrunCount();
        if (underrunCount > previousUnderrunCount) {
            previousUnderrunCount = underrunCount;
            int actual = audioTrack.setBufferSizeInFrames(Math.min(trackBufferFrames + framesPerBuffer, bufferCapacity));
            if (actual > 0) trackBufferFrames = actual;
        }
    }

    public int pointer() {
        return audioTrack != null ? position / frameBytes : 0;
    }

    public void setDataType(DataType dataType) {
        this.dataType = dataType;
    }

    public void setChannels(int channels) {
        this.channels = (byte)channels;
    }

    public void setSampleRate(int sampleRate) {
        this.sampleRate = sampleRate;
    }

    public void setBufferSize(int bufferSize) {
        this.bufferSize = bufferSize;
    }

    public ByteBuffer getSharedBuffer() {
        return sharedBuffer;
    }

    public void setSharedBuffer(ByteBuffer sharedBuffer) {
        if (sharedBuffer != null) {
            auxBuffer = ByteBuffer.allocateDirect(getBufferSizeInBytes()).order(ByteOrder.LITTLE_ENDIAN);
            this.sharedBuffer = sharedBuffer.order(ByteOrder.LITTLE_ENDIAN);
        }
        else {
            auxBuffer = null;
            this.sharedBuffer = null;
        }
    }

    public ByteBuffer getAuxBuffer() {
        return auxBuffer;
    }

    public DataType getDataType() {
        return dataType;
    }

    public byte getChannels() {
        return channels;
    }

    public int getSampleRate() {
        return sampleRate;
    }

    public int getBufferSize() {
        return bufferSize;
    }

    public int getBufferSizeInBytes() {
        return bufferSize * frameBytes;
    }

    public static int bufferSizeToLatencyMillis(int bufferSizeInBytes, int channels, DataType dataType, int sampleRate) {
        byte frameBytes = (byte)(channels * dataType.byteCount);
        float bufferSize = (float)bufferSizeInBytes / frameBytes;
        return (int)((bufferSize / sampleRate) * 1000);
    }

    public static int latencyMillisToBufferSize(int latencyMillis, int channels, DataType dataType, int sampleRate) {
        byte frameBytes = (byte)(channels * dataType.byteCount);
        int bufferSize = (int)Mathf.roundTo((latencyMillis * sampleRate) / 1000.0f, framesPerBuffer, false);
        return bufferSize * frameBytes;
    }

    private boolean isValidBufferSize() {
        return ((bufferSize % frameBytes) == 0) && bufferSize > 0;
    }

    public static void assignFramesPerBuffer(Context context) {
        try {
            AudioManager am = (AudioManager)context.getSystemService(Context.AUDIO_SERVICE);
            String framesPerBufferStr = am.getProperty(AudioManager.PROPERTY_OUTPUT_FRAMES_PER_BUFFER);
            framesPerBuffer = Short.parseShort(framesPerBufferStr);
            if (framesPerBuffer == 0) framesPerBuffer = 256;
        }
        catch (Exception e) {
            framesPerBuffer = 256;
        }
    }
}