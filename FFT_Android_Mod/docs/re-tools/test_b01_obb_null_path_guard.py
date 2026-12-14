"""Static guard for #722: a MOUNTED OnObbStateChange callback with a
null/empty/malformed getMountedObbPath() result must not reach
StorageUtil.SetExt{1,2}OBBPath. Reads only the committed smali source; no
ADB, no device, no APK bytes compared here (see scripts/build.sh / the
round-trip check in the PR description for that).

GL2JNIActivity$3 (Ext1) was later rebuilt on the shared ObbMountController
(ObbMountController.java/.smali): it no longer carries its own inline
guard -- the null/empty/malformed-path check now lives once, in
ObbMountController.run(), which is the only caller of the abstract
onPathReady(String) that GL2JNIActivity$3 overrides. GL2JNIActivity$4
(Ext2) was not rebuilt and still carries its original #722 inline guard,
so it is checked the old way.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SMALI_DIR = ROOT / "src/smali/com/square_enix/FFT_Android"


def read(name):
    path = SMALI_DIR / name
    text = path.read_text()
    assert text, f"{path} is empty"
    return text


def method_body(text, signature):
    start = text.index(f".method {signature}")
    end = text.index(".end method", start)
    return text[start:end]


def after_label_definition(text, label):
    # The label also appears as a *reference* in the preceding `if-eqz`;
    # only the definition line (just the bare label, own line) marks where
    # the rejected-path handler body actually starts.
    marker = f"\n    {label}\n"
    index = text.index(marker)
    return text[index + len(marker):]


ONPATHREADY_CALL = re.compile(
    r"invoke-virtual \{p0, v1\}, "
    r"Lcom/square_enix/FFT_Android/ObbMountController;->onPathReady\(Ljava/lang/String;\)V"
)


def path_validation_window(run_body):
    # ":goto_4d" is where control rejoins after the getMountedObbPath()
    # lookup (success or caught-exception fallback); everything from there
    # to the onPathReady call is the null/empty/malformed-path validation
    # this test is guarding. Anchoring here (instead of matching the first
    # "if-eqz v1" in the whole method) avoids the unrelated early-return
    # checks earlier in run() that also happen to test v1/other registers.
    start = run_body.index(":goto_4d")
    call = ONPATHREADY_CALL.search(run_body)
    assert call, "missing onPathReady call in ObbMountController.run()"
    return run_body[start:call.start()], call


class SharedControllerNullPathGuardTests(unittest.TestCase):
    """GL2JNIActivity$3 / Ext1: guard now lives in ObbMountController.run()."""

    def test_path_is_validated_before_onPathReady(self):
        run = method_body(read("ObbMountController.smali"), "public final run()V")
        window, call = path_validation_window(run)
        guard = re.search(r"if-eqz v1, (:cond_\w+)\n", window)
        self.assertIsNotNone(guard, "missing null guard on the looked-up path in ObbMountController.run()")
        self.assertIsNotNone(call, "missing onPathReady call in ObbMountController.run()")

    def test_rejected_path_never_reaches_onPathReady(self):
        run = method_body(read("ObbMountController.smali"), "public final run()V")
        window, _call = path_validation_window(run)
        guard = re.search(r"if-eqz v1, (:cond_\w+)\n", window)
        label = guard.group(1)
        tail = after_label_definition(run, label)
        self.assertNotIn("onPathReady(", tail,
                          f"{label} (the rejected-path branch) must not reach onPathReady")

    def test_rejection_label_is_defined_and_reachable(self):
        run = method_body(read("ObbMountController.smali"), "public final run()V")
        window, _call = path_validation_window(run)
        guard = re.search(r"if-eqz v1, (:cond_\w+)\n", window)
        label = guard.group(1)
        self.assertIn(f"\n    {label}\n", run,
                      f"{label} is referenced but never defined in ObbMountController.run()")

    def test_rejected_path_eventually_logs_via_fail(self):
        # cond_7f retries up to MAX_PATH_ATTEMPTS, then calls fail(PATH_UNAVAILABLE);
        # fail() is the one place on that branch that logs and invokes onMountFailed.
        controller = read("ObbMountController.smali")
        run = method_body(controller, "public final run()V")
        self.assertIn("fail(I)V", run,
                      "the rejected-path branch in run() must eventually call fail(I)")
        fail_body = method_body(controller, "private fail(I)V")
        self.assertIn("Landroid/util/Log;->w(", fail_body,
                      "fail(I) should log the failure, not fail silently")

    def test_onPathReady_has_exactly_one_caller(self):
        # The safety property only holds while nothing else can call
        # onPathReady with an unvalidated path.
        controller = read("ObbMountController.smali")
        callers = re.findall(r"->onPathReady\(Ljava/lang/String;\)V", controller)
        self.assertEqual(len(callers), 1,
                         "onPathReady must only be called from the validated branch in run()")


class LegacyInlineNullPathGuardTests(unittest.TestCase):
    """GL2JNIActivity$4 / Ext2: still the original inline #722 guard."""

    FILE = "GL2JNIActivity$4.smali"
    REG = "v0"
    SETTER = "SetExt2OBBPath"
    LABEL = ":cond_ext2_null_path"

    def test_guard_precedes_the_native_call(self):
        text = read(self.FILE)
        guard = re.search(rf"if-eqz {re.escape(self.REG)}, {re.escape(self.LABEL)}\n", text)
        call = re.search(
            rf"invoke-static(?:/range)? \{{{re.escape(self.REG)}(?: \.\. {re.escape(self.REG)})?\}}, "
            rf"Lcom/yox_project/silver_arrow/StorageUtil;->{self.SETTER}\(Ljava/lang/String;\)V",
            text,
        )
        self.assertIsNotNone(guard, f"missing null guard on {self.REG} in {self.FILE}")
        self.assertIsNotNone(call, f"missing native {self.SETTER} call in {self.FILE}")
        self.assertLess(
            guard.start(), call.start(),
            f"{self.SETTER} in {self.FILE} must be reachable only after the null check",
        )

    def test_null_path_label_does_not_fall_into_the_native_call(self):
        text = read(self.FILE)
        tail = after_label_definition(text, self.LABEL)
        tail = tail.split(".end method", 1)[0]
        self.assertNotIn(self.SETTER, tail,
                         f"{self.LABEL} in {self.FILE} must not reach {self.SETTER}")

    def test_null_path_label_is_defined_and_reachable(self):
        text = read(self.FILE)
        self.assertIn(f"\n    {self.LABEL}\n", text,
                      f"{self.LABEL} is referenced but never defined in {self.FILE}")

    def test_null_path_still_logs_before_returning(self):
        text = read(self.FILE)
        tail = after_label_definition(text, self.LABEL)
        tail = tail.split(".end method", 1)[0]
        self.assertIn("Lcom/yox_project/silver_arrow/LOG;->i(", tail,
                      f"{self.LABEL} in {self.FILE} should log the null-path case, not fail silently")


if __name__ == "__main__":
    unittest.main()
