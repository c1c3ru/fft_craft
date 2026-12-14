package com.square_enix.FFT_Android;

import android.app.Activity;
import android.os.Handler;
import android.os.Looper;
import android.os.storage.OnObbStateChangeListener;
import android.os.storage.StorageManager;
import android.util.Log;
import java.io.File;

/** One main OBB mount per Activity; all transitions run on the main looper. */
public abstract class ObbMountController extends OnObbStateChangeListener implements Runnable {
    static final int MISSING_FILE = -1;
    static final int CALLBACK_TIMEOUT = -2;
    static final int PATH_UNAVAILABLE = -3;
    private static final int IDLE = 0, WAITING = 1, RESOLVING = 2, TERMINAL = 3;
    private static final int MAX_PATH_ATTEMPTS = 5;
    private static final long CALLBACK_TIMEOUT_MS = 15000;
    private static final long PATH_RETRY_MS = 250;
    private static final String TAG = "FFT_OBB";

    private final Activity activity;
    private final Handler handler;
    private StorageManager storage;
    private String rawPath;
    private int phase;
    private int attempts;

    protected ObbMountController(Activity activity) {
        this.activity = activity;
        this.handler = new Handler(Looper.getMainLooper());
    }

    protected abstract void onPathReady(String mountedPath);
    protected abstract void onMountFailed(int state);

    public final void start(String fileName) {
        if (phase != IDLE || stopIfFinishing()) return;
        boolean exists;
        try {
            exists = fileName != null && !fileName.isEmpty() && new File(fileName).isFile();
        } catch (SecurityException e) {
            fail(ERROR_PERMISSION_DENIED);
            return;
        }
        if (!exists) {
            fail(MISSING_FILE);
            return;
        }
        rawPath = fileName;

        boolean mounted;
        try {
            storage = (StorageManager) activity.getSystemService("storage");
            mounted = storage != null && storage.isObbMounted(rawPath);
        } catch (SecurityException e) {
            fail(ERROR_PERMISSION_DENIED);
            return;
        } catch (RuntimeException e) {
            Log.w(TAG, "Cannot inspect OBB: " + e.getClass().getSimpleName());
            fail(ERROR_INTERNAL);
            return;
        }
        if (storage == null) {
            fail(ERROR_INTERNAL);
            return;
        }
        if (mounted) {
            beginPathLookup();
            return;
        }

        phase = WAITING;
        boolean accepted;
        try {
            accepted = storage.mountObb(rawPath, null, this);
        } catch (SecurityException e) {
            fail(ERROR_PERMISSION_DENIED);
            return;
        } catch (RuntimeException e) {
            Log.w(TAG, "Cannot request OBB mount: " + e.getClass().getSimpleName());
            fail(ERROR_INTERNAL);
            return;
        }
        if (phase == WAITING) {
            if (!accepted) fail(ERROR_COULD_NOT_MOUNT);
            else if (!handler.postDelayed(this, CALLBACK_TIMEOUT_MS)) fail(CALLBACK_TIMEOUT);
        }
    }

    @Override
    public final void onObbStateChange(String path, int state) {
        if ((phase != WAITING && phase != RESOLVING) || stopIfFinishing()
                || !rawPath.equals(path)) return;
        if (state == MOUNTED || state == ERROR_ALREADY_MOUNTED) {
            if (phase == WAITING) beginPathLookup();
        } else {
            fail(state);
        }
    }

    private void beginPathLookup() {
        handler.removeCallbacks(this);
        phase = RESOLVING;
        run();
    }

    @Override
    public final void run() {
        if (stopIfFinishing()) return;
        if (phase == WAITING) {
            fail(CALLBACK_TIMEOUT);
            return;
        }
        if (phase != RESOLVING) return;

        ++attempts;
        String mountedPath = null;
        try {
            mountedPath = storage.getMountedObbPath(rawPath);
        } catch (SecurityException e) {
            fail(ERROR_PERMISSION_DENIED);
            return;
        } catch (RuntimeException e) {
            // Android 13 was observed throwing NullPointerException in this lookup.
            Log.w(TAG, "OBB path lookup failed (" + attempts + "): " + e.getClass().getSimpleName());
        }
        if (mountedPath != null && mountedPath.length() > 1 && mountedPath.startsWith("/")
                && mountedPath.indexOf(0) < 0) {
            cancel();
            Log.i(TAG, "OBB path ready, attempt " + attempts);
            onPathReady(mountedPath);
        } else if (attempts >= MAX_PATH_ATTEMPTS || !handler.postDelayed(this, PATH_RETRY_MS)) {
            fail(PATH_UNAVAILABLE);
        }
    }

    public final void cancel() {
        phase = TERMINAL;
        handler.removeCallbacks(this);
    }

    private boolean stopIfFinishing() {
        if (!activity.isFinishing()) return false;
        cancel();
        return true;
    }

    private void fail(int state) {
        if (phase == TERMINAL || stopIfFinishing()) return;
        cancel();
        Log.w(TAG, "OBB mount failed, state=" + state);
        onMountFailed(state);
    }
}
