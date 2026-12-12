package com.nutriscan.ai;

import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.Image;
import android.os.Bundle;
import android.util.Log;
import android.view.View;
import android.widget.Button;
import android.widget.TextView;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.appcompat.app.AppCompatActivity;
import androidx.camera.core.Camera;
import androidx.camera.core.CameraSelector;
import androidx.camera.core.ImageAnalysis;
import androidx.camera.core.ImageProxy;
import androidx.camera.core.Preview;
import androidx.camera.lifecycle.ProcessCameraProvider;
import androidx.camera.view.PreviewView;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;

import com.google.common.util.concurrent.ListenableFuture;
import com.google.mlkit.vision.barcode.BarcodeScanner;
import com.google.mlkit.vision.barcode.BarcodeScannerOptions;
import com.google.mlkit.vision.barcode.BarcodeScanning;
import com.google.mlkit.vision.barcode.common.Barcode;
import com.google.mlkit.vision.common.InputImage;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Live camera barcode scanner backed by CameraX and ML Kit's bundled model.
 * Supported formats: EAN-13, EAN-8, UPC-A, UPC-E and CODE-128.
 */
public class BarcodeScannerActivity extends AppCompatActivity {

    private static final String TAG = "BarcodeScanner";
    private static final int REQUEST_CAMERA = 2001;

    private PreviewView previewView;
    private TextView statusText;
    private Button torchButton;

    private ExecutorService analysisExecutor;
    private BarcodeScanner scanner;
    private ProcessCameraProvider cameraProvider;
    private Camera camera;
    private boolean torchOn = false;
    private volatile boolean handled = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_barcode);

        previewView = findViewById(R.id.previewView);
        statusText = findViewById(R.id.statusText);
        torchButton = findViewById(R.id.torchButton);

        analysisExecutor = Executors.newSingleThreadExecutor();
        BarcodeScannerOptions options = new BarcodeScannerOptions.Builder()
                .setBarcodeFormats(
                        Barcode.FORMAT_EAN_13,
                        Barcode.FORMAT_EAN_8,
                        Barcode.FORMAT_UPC_A,
                        Barcode.FORMAT_UPC_E,
                        Barcode.FORMAT_CODE_128,
                        Barcode.FORMAT_QR_CODE)
                .build();
        scanner = BarcodeScanning.getClient(options);

        findViewById(R.id.closeButton).setOnClickListener(v -> {
            setResult(RESULT_CANCELED);
            finish();
        });
        torchButton.setOnClickListener(v -> toggleTorch());

        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA)
                == PackageManager.PERMISSION_GRANTED) {
            startCamera();
        } else {
            ActivityCompat.requestPermissions(
                    this, new String[]{Manifest.permission.CAMERA}, REQUEST_CAMERA);
        }
    }

    private void toggleTorch() {
        if (camera == null || camera.getCameraInfo().hasFlashUnit() == false) {
            Toast.makeText(this, R.string.torch_unavailable, Toast.LENGTH_SHORT).show();
            return;
        }
        torchOn = !torchOn;
        camera.getCameraControl().enableTorch(torchOn);
        torchButton.setText(torchOn ? R.string.torch_off : R.string.torch_on);
    }

    private void startCamera() {
        statusText.setText(R.string.scanner_hint);
        ListenableFuture<ProcessCameraProvider> future =
                ProcessCameraProvider.getInstance(this);
        future.addListener(() -> {
            try {
                cameraProvider = future.get();
                bindUseCases();
            } catch (Exception exc) {
                Log.e(TAG, "Camera provider failed", exc);
                Toast.makeText(this, R.string.camera_unavailable, Toast.LENGTH_LONG).show();
                finish();
            }
        }, ContextCompat.getMainExecutor(this));
    }

    private void bindUseCases() {
        if (cameraProvider == null) {
            return;
        }
        Preview preview = new Preview.Builder().build();
        preview.setSurfaceProvider(previewView.getSurfaceProvider());

        ImageAnalysis analysis = new ImageAnalysis.Builder()
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .build();
        analysis.setAnalyzer(analysisExecutor, this::analyzeImage);

        try {
            cameraProvider.unbindAll();
            camera = cameraProvider.bindToLifecycle(
                    this, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis);
        } catch (Exception exc) {
            Log.e(TAG, "Camera binding failed", exc);
            Toast.makeText(this, R.string.camera_unavailable, Toast.LENGTH_LONG).show();
            finish();
        }
    }

    @androidx.annotation.OptIn(markerClass = androidx.camera.core.ExperimentalGetImage.class)
    private void analyzeImage(@NonNull ImageProxy imageProxy) {
        Image mediaImage = imageProxy.getImage();
        if (mediaImage == null || handled) {
            imageProxy.close();
            return;
        }
        InputImage image = InputImage.fromMediaImage(
                mediaImage, imageProxy.getImageInfo().getRotationDegrees());

        scanner.process(image)
                .addOnSuccessListener(barcodes -> {
                    for (Barcode barcode : barcodes) {
                        String value = barcode.getRawValue();
                        Integer type = barcode.getFormat();
                        if (value != null && !value.trim().isEmpty() && isSupported(type)) {
                            onBarcodeDetected(value.trim());
                            return;
                        }
                    }
                })
                .addOnFailureListener(exc -> {
                    Log.w(TAG, "Barcode analysis failed", exc);
                    onAnalysisFailure();
                })
                .addOnCompleteListener(task -> imageProxy.close());
    }

    /**
     * ML Kit failed to analyse a frame. Return an error to MainActivity so it
     * can call the web page's window.onBarcodeScanError(message) callback
     * (guarded so a burst of failing frames only reports once).
     */
    private void onAnalysisFailure() {
        if (handled) {
            return;
        }
        handled = true;
        runOnUiThread(() -> {
            Intent result = new Intent();
            result.putExtra(MainActivity.EXTRA_SCAN_ERROR,
                    getString(R.string.barcode_scan_failed));
            setResult(RESULT_OK, result);
            finish();
        });
    }

    private boolean isSupported(Integer format) {
        if (format == null) {
            return false;
        }
        return format == Barcode.FORMAT_EAN_13
                || format == Barcode.FORMAT_EAN_8
                || format == Barcode.FORMAT_UPC_A
                || format == Barcode.FORMAT_UPC_E
                || format == Barcode.FORMAT_CODE_128
                || format == Barcode.FORMAT_QR_CODE;
    }

    private void onBarcodeDetected(String value) {
        if (handled) {
            return;
        }
        handled = true;
        runOnUiThread(() -> statusText.setText(getString(R.string.barcode_found, value)));
        if (cameraProvider != null) {
            cameraProvider.unbindAll();
        }
        Intent result = new Intent();
        result.putExtra(MainActivity.EXTRA_BARCODE, value);
        setResult(RESULT_OK, result);
        finish();
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, @NonNull String[] permissions,
                                           @NonNull int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQUEST_CAMERA) {
            if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                startCamera();
            } else {
                Toast.makeText(this, R.string.camera_permission_denied, Toast.LENGTH_LONG).show();
                setResult(RESULT_CANCELED);
                finish();
            }
        }
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        handled = true;
        if (cameraProvider != null) {
            cameraProvider.unbindAll();
        }
        if (scanner != null) {
            scanner.close();
        }
        if (analysisExecutor != null) {
            analysisExecutor.shutdown();
        }
    }
}
