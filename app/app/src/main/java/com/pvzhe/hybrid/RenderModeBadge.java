package com.pvzhe.hybrid;

import android.app.Activity;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.os.Handler;
import android.os.Looper;
import android.util.TypedValue;
import android.view.Gravity;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.winlator.xserver.extensions.GLXExtension;

/**
 * 左上角帧率角标。
 *
 * 数字来源是 gladio 服务端的“累计上屏次数”（SwapDisplayBuffers），也就是
 * 游戏真正把一帧交出来的次数 —— 不是合成线程的刷新率，也不是估算值。
 * 每秒取一次差值显示，低于 20 变黄、低于 10 变红，便于一眼看出卡顿档位。
 *
 * 顺带保留一个 3D 标记：判据是「服务端见过外部带深度附件的 FBO」。
 * 注意实测 PvZ 杂交版即使开了 3D 加速也可能把深度挂在默认帧缓冲上，
 * 所以这个标记只能作为参考（用户已用浓雾关卡确认 3D 效果确实生效）。
 */
public class RenderModeBadge {
    private static volatile boolean running;
    private static TextView badge;

    public static void start(Activity activity, FrameLayout rootView) {
        if (running || rootView == null) return;
        running = true;

        Handler handler = new Handler(Looper.getMainLooper());
        handler.post(() -> {
            badge = new TextView(activity);
            badge.setText("-- fps");
            badge.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
            badge.setTextColor(Color.WHITE);
            badge.setGravity(Gravity.CENTER);
            GradientDrawable bg = new GradientDrawable();
            bg.setColor(Color.parseColor("#80000000"));
            bg.setCornerRadius(dp(activity, 4));
            badge.setBackground(bg);
            badge.setAlpha(0.9f);
            badge.setPadding(dp(activity, 7), dp(activity, 2), dp(activity, 7), dp(activity, 2));

            FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(
                    FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT);
            lp.gravity = Gravity.TOP | Gravity.START;
            lp.leftMargin = dp(activity, 6);
            lp.topMargin = dp(activity, 6);
            rootView.addView(badge, lp);
        });

        Thread t = new Thread(() -> {
            long lastCount = -1;
            long lastNanos = System.nanoTime();
            while (running) {
                try {
                    Thread.sleep(1000);
                }
                catch (InterruptedException e) {
                    break;
                }
                GLXExtension glx = GLXExtension.instance;
                if (glx == null) continue;
                long count;
                try {
                    count = glx.glSwapCount();
                }
                catch (Throwable th) {
                    continue;
                }
                long now = System.nanoTime();
                double dt = (now - lastNanos) / 1e9;
                if (lastCount < 0 || dt <= 0) {
                    lastCount = count;
                    lastNanos = now;
                    continue;
                }
                final double fps = (count - lastCount) / dt;
                lastCount = count;
                lastNanos = now;

                final String text = String.format(java.util.Locale.US, "%.0f fps", fps);
                final int color = fps >= 20 ? Color.WHITE : (fps >= 10 ? Color.parseColor("#FFFFC400") : Color.parseColor("#FFFF5252"));
                handler.post(() -> {
                    TextView b = badge;
                    if (b == null) return;
                    b.setText(text);
                    b.setTextColor(color);
                });
            }
        }, "pvzhe-fps");
        t.setPriority(Thread.MIN_PRIORITY);
        t.start();
    }

    public static void stop() {
        running = false;
    }

    private static int dp(android.content.Context ctx, int value) {
        return Math.round(value * ctx.getResources().getDisplayMetrics().density);
    }
}
