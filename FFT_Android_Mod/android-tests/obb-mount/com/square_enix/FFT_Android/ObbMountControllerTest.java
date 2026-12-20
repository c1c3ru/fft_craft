package com.square_enix.FFT_Android;

import android.app.Activity;
import android.os.Handler;
import android.os.storage.StorageManager;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

import static android.os.storage.OnObbStateChangeListener.*;

public final class ObbMountControllerTest {
    static final String READY = "/mnt/obb/test";
    static String image;
    static int tests;

    static void check(boolean ok, String detail) {
        if (!ok) throw new AssertionError(detail);
    }

    static final class Harness {
        final StorageManager storage = new StorageManager();
        final Activity activity = new Activity();
        int successes, failures, state;
        String path;
        final ObbMountController ctl = new ObbMountController(activity) {
            @Override protected void onPathReady(String p) { ++successes; path=p; }
            @Override protected void onMountFailed(int s) { ++failures; state=s; }
        };
        final Handler queue = Handler.latest;
        Harness() { activity.storage = storage; }
        void start() { ctl.start(image); }
        void event(int state) { ctl.onObbStateChange(image, state); }
        void pending() { check(successes == 0 && failures == 0, "early terminal state"); }
        void success(int expectedLookups) {
            check(successes == 1 && failures == 0 && READY.equals(path)
                    && queue.pending == null && storage.lookups == expectedLookups, "expected one ready");
        }
        void failure(int expected) {
            check(failures == 1 && successes == 0 && state == expected
                    && queue.pending == null, "expected one failure " + expected + ", got " + state);
        }
    }

    static void test(String name, Runnable scenario) {
        scenario.run();
        ++tests;
        System.out.println("PASS " + name);
    }

    public static void main(String[] args) throws Exception {
        Path fixture = Files.createTempFile("obb-mount", ".obb");
        image = fixture.toString();
        try {
            test("await accepted mount, ignore wrong path, publish once", () -> {
                Harness h = new Harness();
                h.storage.responses.add(READY);
                h.start();
                h.start();
                h.ctl.onObbStateChange("/foreign.obb", MOUNTED);
                h.pending();
                check(h.storage.mounts == 1 && h.storage.lookups == 0
                        && h.queue.delay == 15000 && h.storage.listener == h.ctl, "not waiting for mount");
                h.event(MOUNTED);
                h.event(MOUNTED);
                h.event(ERROR_PERMISSION_DENIED);
                h.start();
                h.success(1);
            });
            test("callback NPE, null and relative path recover within budget", () -> {
                Harness h = new Harness();
                h.storage.responses.addAll(Arrays.asList(new NullPointerException(), null, "relative", READY));
                h.start();
                h.event(MOUNTED);
                h.event(MOUNTED);
                for (int i=0; i<3; ++i) {
                    h.pending();
                    h.queue.tick(250);
                }
                h.success(4);
                check(h.storage.mounts == 1, "unexpected remount");
            });
            test("already mounted path and callback race", () -> {
                Harness h = new Harness();
                h.storage.mounted = true;
                h.storage.responses.add(READY);
                h.start();
                h.success(1);
                check(h.storage.mounts == 0, "mounted OBB remounted");
                Harness raced = new Harness();
                raced.storage.responses.add(READY);
                raced.start();
                raced.event(ERROR_ALREADY_MOUNTED);
                raced.success(1);
            });
            test("null, empty, root, invalid byte and NPE exhaust exactly five", () -> {
                Harness h = new Harness();
                h.storage.responses.addAll(Arrays.asList(null, "", "/", "/bad\0path", new NullPointerException()));
                h.start();
                h.event(MOUNTED);
                for (int i=0; i<4; ++i) h.queue.tick(250);
                h.event(MOUNTED);
                h.ctl.run();
                h.failure(ObbMountController.PATH_UNAVAILABLE);
                check(h.storage.lookups == 5 && h.storage.mounts == 1, "bad retry count");
            });
            test("cancellation while waiting or resolving ignores captured callbacks", () -> {
                for (boolean resolving : new boolean[] {false, true}) {
                    Harness h = new Harness();
                    h.start();
                    if (resolving) h.event(MOUNTED);
                    int lookups = h.storage.lookups;
                    Runnable late = h.queue.pending;
                    h.ctl.cancel();
                    h.event(MOUNTED);
                    late.run();
                    h.pending();
                    check(h.queue.pending == null && h.storage.lookups == lookups, "work after cancel");
                }
            });
            test("finishing activity never publishes or opens a dialog", () -> {
                Harness h = new Harness();
                h.start();
                h.event(MOUNTED);
                h.activity.finishing = true;
                h.queue.tick(250);
                h.event(ERROR_PERMISSION_DENIED);
                h.pending();
                check(h.queue.pending == null && h.storage.lookups == 1, "work after finish");
            });
            test("missing OBB fails before mount", () -> {
                Harness h = new Harness();
                h.ctl.start(image + "-missing");
                h.failure(ObbMountController.MISSING_FILE);
                check(h.storage.mounts == 0 && h.storage.lookups == 0, "attempted missing OBB");
            });
            test("definitive callback and denied lookup remain failures", () -> {
                Harness h = new Harness();
                h.start();
                h.event(ERROR_COULD_NOT_MOUNT);
                h.event(MOUNTED);
                h.failure(ERROR_COULD_NOT_MOUNT);
                check(h.storage.lookups == 0, "definitive error retried");
                Harness denied = new Harness();
                denied.storage.responses.add(new SecurityException());
                denied.start();
                denied.event(MOUNTED);
                denied.failure(ERROR_PERMISSION_DENIED);
                check(denied.storage.lookups == 1, "denial retried");
            });
            test("request refused, missing storage service and security failure", () -> {
                Harness refused = new Harness();
                refused.storage.accepting = false;
                refused.start();
                refused.failure(ERROR_COULD_NOT_MOUNT);
                Harness noService = new Harness();
                noService.activity.storage = null;
                noService.start();
                noService.failure(ERROR_INTERNAL);
                Harness denied = new Harness();
                denied.storage.requestError = new SecurityException();
                denied.start();
                denied.failure(ERROR_PERMISSION_DENIED);
            });
            test("missing callback times out without remount or late publication", () -> {
                Harness h = new Harness();
                h.start();
                h.queue.tick(15000);
                h.event(MOUNTED);
                h.failure(ObbMountController.CALLBACK_TIMEOUT);
                check(h.storage.mounts == 1 && h.storage.lookups == 0, "unexpected timeout recovery");
            });
            test("last permitted lookup succeeds after four temporary failures", () -> {
                Harness h = new Harness();
                h.storage.responses.addAll(Arrays.asList(null, null, null, null, READY));
                h.start();
                h.event(MOUNTED);
                for (int i=0; i<4; ++i) {
                    h.pending();
                    h.queue.tick(250);
                }
                h.success(5);
                h.ctl.run();
                h.success(5);
                check(h.storage.mounts == 1, "last retry unexpectedly remounted");
            });
            test("definitive failure during lookup cancels scheduled recovery", () -> {
                Harness h = new Harness();
                h.storage.responses.addAll(Arrays.asList(null, READY));
                h.start();
                h.event(MOUNTED);
                Runnable staleRetry = h.queue.pending;
                check(staleRetry != null, "retry was not scheduled");
                h.event(ERROR_COULD_NOT_MOUNT);
                staleRetry.run();
                h.event(MOUNTED);
                h.failure(ERROR_COULD_NOT_MOUNT);
                check(h.storage.lookups == 1 && h.storage.mounts == 1, "storage used after failure");
            });
            test("new activity recovers after old callback timeout", () -> {
                Harness previous = new Harness();
                previous.start();
                Runnable staleTimer = previous.queue.pending;
                previous.queue.tick(15000);
                previous.failure(ObbMountController.CALLBACK_TIMEOUT);

                Harness fresh = new Harness();
                fresh.activity.storage = previous.storage;
                previous.storage.mounted = true;
                previous.storage.responses.add(READY);
                fresh.start();
                previous.event(MOUNTED);
                staleTimer.run();

                previous.failure(ObbMountController.CALLBACK_TIMEOUT);
                check(fresh.successes == 1 && fresh.failures == 0 && READY.equals(fresh.path)
                        && fresh.queue.pending == null, "new activity did not publish exactly once");
                check(previous.storage.mounts == 1 && previous.storage.lookups == 1,
                        "old activity resumed work or new activity remounted");
            });
            test("handler refusing first deadline fails without leaving pending work", () -> {
                Harness h = new Harness();
                h.queue.accepting = false;
                h.start();
                h.event(MOUNTED);
                h.failure(ObbMountController.CALLBACK_TIMEOUT);
                check(h.storage.mounts == 1 && h.storage.lookups == 0, "unexpected work without deadline");
            });
            test("handler shutting down does not leave an infinite wait", () -> {
                Harness h = new Harness();
                h.start();
                h.queue.accepting = false;
                h.event(MOUNTED);
                h.failure(ObbMountController.PATH_UNAVAILABLE);
            });
        } finally {
            Files.deleteIfExists(fixture);
        }
        System.out.println("OBB_MOUNT_TESTS_PASSED=" + tests);
    }
}
