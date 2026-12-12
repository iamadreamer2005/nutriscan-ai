package com.nutriscan.ai;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.util.AttributeSet;
import android.view.View;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;

/** Dims the camera preview and draws a rounded scan window with corner accents. */
public class ScanOverlayView extends View {

    private final Paint dimPaint = new Paint();
    private final Paint framePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint cornerPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF window = new RectF();

    public ScanOverlayView(Context context) {
        this(context, null);
    }

    public ScanOverlayView(Context context, @Nullable AttributeSet attrs) {
        super(context, attrs);
        dimPaint.setColor(Color.parseColor("#B3000000"));
        framePaint.setColor(Color.parseColor("#66FFFFFF"));
        framePaint.setStyle(Paint.Style.STROKE);
        framePaint.setStrokeWidth(dp(2f));
        cornerPaint.setColor(Color.parseColor("#FF16A34A"));
        cornerPaint.setStyle(Paint.Style.STROKE);
        cornerPaint.setStrokeWidth(dp(4f));
        cornerPaint.setStrokeCap(Paint.Cap.ROUND);
    }

    private float dp(float value) {
        return value * getResources().getDisplayMetrics().density;
    }

    @Override
    protected void onDraw(@NonNull Canvas canvas) {
        super.onDraw(canvas);

        float width = getWidth();
        float height = getHeight();
        float windowWidth = width * 0.78f;
        float windowHeight = Math.min(height * 0.34f, windowWidth * 0.62f);
        float left = (width - windowWidth) / 2f;
        float top = (height - windowHeight) / 2f;
        window.set(left, top, left + windowWidth, top + windowHeight);
        float radius = dp(18f);

        // Dim everything outside the scan window.
        canvas.drawRect(0, 0, width, top, dimPaint);
        canvas.drawRect(0, window.bottom, width, height, dimPaint);
        canvas.drawRect(0, top, window.left, window.bottom, dimPaint);
        canvas.drawRect(window.right, top, width, window.bottom, dimPaint);

        canvas.drawRoundRect(window, radius, radius, framePaint);

        float armLength = dp(26f);
        float inset = dp(3f);
        // Top-left
        canvas.drawLine(window.left, window.top + inset, window.left + armLength, window.top + inset, cornerPaint);
        canvas.drawLine(window.left + inset, window.top, window.left + inset, window.top + armLength, cornerPaint);
        // Top-right
        canvas.drawLine(window.right - armLength, window.top + inset, window.right, window.top + inset, cornerPaint);
        canvas.drawLine(window.right - inset, window.top, window.right - inset, window.top + armLength, cornerPaint);
        // Bottom-left
        canvas.drawLine(window.left, window.bottom - inset, window.left + armLength, window.bottom - inset, cornerPaint);
        canvas.drawLine(window.left + inset, window.bottom - armLength, window.left + inset, window.bottom, cornerPaint);
        // Bottom-right
        canvas.drawLine(window.right - armLength, window.bottom - inset, window.right, window.bottom - inset, cornerPaint);
        canvas.drawLine(window.right - inset, window.bottom - armLength, window.right - inset, window.bottom, cornerPaint);
    }
}
