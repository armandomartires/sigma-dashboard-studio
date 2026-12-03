package com.sigmarecon.dashboarddisplay;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.Switch;
import android.widget.TextView;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.Executors;
import java.util.concurrent.FutureTask;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

public class DisplayActivity extends Activity {
    private static final int OPEN_INVITATION = 1;
    private static final int WIDTH = 480;
    private static final int HEIGHT = 320;
    private static final int INVITATION_LIMIT = 65536;
    private static final long FRAME_FRESH_MS = 5000;

    private final ScheduledExecutorService worker = Executors.newSingleThreadScheduledExecutor();
    private final AtomicInteger generation = new AtomicInteger();
    private volatile boolean foreground;
    private PyObject output;
    private long retryAfter;
    private long lastFrame;
    private boolean paired;
    private String enrollmentError;
    private SharedPreferences preferences;
    private ImageView picture;
    private Bitmap bitmap;
    private TextView status;
    private Button connection;

    @Override public void onCreate(Bundle savedState) {
        super.onCreate(savedState);
        preferences = getSharedPreferences("display", MODE_PRIVATE);
        bitmap = Bitmap.createBitmap(WIDTH, HEIGHT, Bitmap.Config.ARGB_8888);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.BLACK);
        LinearLayout controls = new LinearLayout(this);
        controls.setGravity(Gravity.CENTER_VERTICAL);
        connection = new Button(this);
        connection.setText("Pair display");
        connection.setOnClickListener(view -> {
            if (paired) confirmForget();
            else selectInvitation();
        });
        controls.addView(connection);
        Switch alwaysOn = new Switch(this);
        alwaysOn.setText("Always On");
        alwaysOn.setChecked(preferences.getBoolean("always-on", false));
        alwaysOn.setOnCheckedChangeListener((view, checked) -> {
            preferences.edit().putBoolean("always-on", checked).apply();
            updateKeepAwake();
        });
        controls.addView(alwaysOn);
        root.addView(controls);

        picture = new ImageView(this);
        picture.setScaleType(ImageView.ScaleType.FIT_CENTER);
        picture.setContentDescription("Server dashboard");
        root.addView(picture, new LinearLayout.LayoutParams(-1, 0, 1));
        status = new TextView(this);
        status.setText("Starting display…");
        status.setGravity(Gravity.CENTER);
        status.setPadding(12, 8, 12, 12);
        root.addView(status, new LinearLayout.LayoutParams(-1, -2));
        setContentView(root);

        worker.scheduleWithFixedDelay(this::poll, 0, 250, TimeUnit.MILLISECONDS);
    }

    @Override protected void onResume() {
        super.onResume();
        generation.incrementAndGet();
        foreground = true;
        updateKeepAwake();
    }

    @Override protected void onPause() {
        foreground = false;
        generation.incrementAndGet();
        clearPicture();
        updateKeepAwake();
        worker.execute(() -> {
            if (output != null) output.callAttr("disconnect");
            retryAfter = 0;
        });
        super.onPause();
    }

    @Override protected void onDestroy() {
        generation.incrementAndGet();
        worker.shutdownNow();
        super.onDestroy();
    }

    private void updateKeepAwake() {
        int flag = WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON;
        if (foreground && preferences.getBoolean("always-on", false)) getWindow().addFlags(flag);
        else getWindow().clearFlags(flag);
    }

    private PyObject output() {
        if (output == null) {
            synchronized (Python.class) {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
            }
            output = Python.getInstance().getModule("ax206_dashboard.mobile_display")
                    .callAttr("MobileDisplay", getNoBackupFilesDir().getAbsolutePath() + "/server");
        }
        return output;
    }

    private void selectInvitation() {
        Intent choose = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        choose.addCategory(Intent.CATEGORY_OPENABLE);
        choose.setType("*/*");
        startActivityForResult(choose, OPEN_INVITATION);
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == OPEN_INVITATION && result == RESULT_OK && data != null && data.getData() != null) {
            Uri invitation = data.getData();
            worker.execute(() -> {
                try {
                    output().callAttr("enroll", readInvitation(invitation));
                    enrollmentError = null;
                    retryAfter = 0;
                } catch (IOException | RuntimeException error) {
                    enrollmentError = "Pairing incomplete. Check the invitation and server in Studio.";
                }
            });
        }
    }

    private String readInvitation(Uri uri) throws IOException {
        try (InputStream input = getContentResolver().openInputStream(uri)) {
            if (input == null) throw new IOException("Invitation is unavailable.");
            ByteArrayOutputStream data = new ByteArrayOutputStream();
            byte[] chunk = new byte[4096];
            int count;
            while ((count = input.read(chunk)) != -1) {
                if (data.size() + count > INVITATION_LIMIT) throw new IOException("Invitation is too large.");
                data.write(chunk, 0, count);
            }
            return new String(data.toByteArray(), StandardCharsets.UTF_8);
        }
    }

    private void confirmForget() {
        new AlertDialog.Builder(this).setTitle("Remove server pairing?")
                .setMessage("This removes the credential from this phone. Revoke the old display in Studio before pairing it again.")
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Remove", (dialog, button) -> {
                    generation.incrementAndGet();
                    clearPicture();
                    worker.execute(() -> {
                        try {
                            output().callAttr("forget");
                            enrollmentError = null;
                            retryAfter = 0;
                        } catch (RuntimeException error) {
                            enrollmentError = "Could not remove the saved pairing.";
                        }
                    });
                }).show();
    }

    private void poll() {
        if (!foreground) return;
        int current = generation.get();
        boolean enrolled = false;
        try {
            PyObject display = output();
            enrolled = display.callAttr("paired").toBoolean();
            if (!enrolled) {
                showStatus(current, false, enrollmentError == null ? "Import a server invitation to pair this display." : enrollmentError, true);
                return;
            }
            if (SystemClock.elapsedRealtime() < retryAfter) return;
            PyObject frame = display.callAttr("receive");
            if (frame == null) {
                PyObject error = display.get("status");
                if (error != null) {
                    retryAfter = SystemClock.elapsedRealtime() + 3000;
                    showStatus(current, true, error.toString(), true);
                } else {
                    showStatus(current, true, "Waiting for the dashboard assigned in Studio…", false);
                }
                return;
            }
            boolean displayed = false;
            try {
                displayed = present(current, frame.toJava(byte[].class));
            } finally {
                if (!display.callAttr("complete", displayed).toBoolean() && displayed) {
                    showStatus(current, true, "Waiting for the current dashboard…", true);
                }
            }
        } catch (RuntimeException error) {
            retryAfter = SystemClock.elapsedRealtime() + 3000;
            showStatus(current, enrolled, "Display interrupted. Check the server and pairing.", true);
        }
    }

    private void showStatus(int current, boolean enrolled, String message, boolean clear) {
        runOnUiThread(() -> {
            if (!canShow(current)) return;
            setPaired(enrolled);
            if (clear || SystemClock.elapsedRealtime() - lastFrame >= FRAME_FRESH_MS) {
                clearPicture();
                status.setText(message);
            }
        });
    }

    private boolean present(int current, byte[] pixels) {
        int[] colors = new int[WIDTH * HEIGHT];
        for (int index = 0; index < colors.length; index++) {
            int value = ((pixels[2 * index] & 255) << 8) | (pixels[2 * index + 1] & 255);
            int red = value >> 11, green = (value >> 5) & 63, blue = value & 31;
            colors[index] = Color.rgb((red << 3) | (red >> 2), (green << 2) | (green >> 4), (blue << 3) | (blue >> 2));
        }
        FutureTask<Boolean> ui = new FutureTask<>(() -> {
            if (!canShow(current)) return false;
            bitmap.setPixels(colors, 0, WIDTH, 0, 0, WIDTH, HEIGHT);
            picture.setImageBitmap(bitmap);
            picture.invalidate();
            lastFrame = SystemClock.elapsedRealtime();
            long drawnAt = lastFrame;
            picture.postDelayed(() -> {
                if (canShow(current) && lastFrame == drawnAt) {
                    clearPicture();
                    status.setText("Waiting for a fresh dashboard frame…");
                }
            }, FRAME_FRESH_MS);
            status.setText("Live");
            setPaired(true);
            return true;
        });
        runOnUiThread(ui);
        try {
            return ui.get(1, TimeUnit.SECONDS);
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
        } catch (java.util.concurrent.ExecutionException | java.util.concurrent.TimeoutException error) {
            // The engine receives a failed write if the UI could not accept it.
        } finally {
            ui.cancel(false);
        }
        return false;
    }

    private boolean canShow(int current) {
        return foreground && generation.get() == current;
    }

    private void setPaired(boolean enrolled) {
        paired = enrolled;
        connection.setText(enrolled ? "Remove pairing" : "Pair display");
    }

    private void clearPicture() {
        picture.setImageDrawable(null);
        lastFrame = 0;
    }
}
