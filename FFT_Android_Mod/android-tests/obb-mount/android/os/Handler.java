package android.os;

public final class Handler {
    public static Handler latest;
    public Runnable pending;
    public long delay;
    public boolean accepting = true;

    public Handler(Looper looper) {
        if (looper != Looper.getMainLooper()) throw new AssertionError("wrong looper");
        latest = this;
    }

    public boolean postDelayed(Runnable task, long delayMillis) {
        if (!accepting) return false;
        if (pending != null) throw new AssertionError("duplicate retry");
        pending = task;
        delay = delayMillis;
        return true;
    }

    public void removeCallbacks(Runnable task) {
        if (pending == task) pending = null;
    }

    public void tick(long expectedDelay) {
        if (pending == null || delay != expectedDelay)
            throw new AssertionError("no callback at " + expectedDelay);
        Runnable task = pending;
        pending = null;
        task.run();
    }
}
