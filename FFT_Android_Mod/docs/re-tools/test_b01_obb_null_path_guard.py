"""Static guard for #722: a MOUNTED OnObbStateChange callback with a null
getMountedObbPath() result must not reach StorageUtil.SetExt{1,2}OBBPath.
Reads only the committed smali source; no ADB, no device, no APK bytes
compared here (see scripts/build.sh / the round-trip check in the PR
description for that)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SMALI_DIR = ROOT / "src/smali/com/square_enix/FFT_Android"

# (file, mount-path register, native setter, null-path label)
CASES = [
    ("GL2JNIActivity$3.smali", "v16", "SetExt1OBBPath", ":cond_ext1_null_path"),
    ("GL2JNIActivity$4.smali", "v0", "SetExt2OBBPath", ":cond_ext2_null_path"),
]


def read(name):
    path = SMALI_DIR / name
    text = path.read_text()
    assert text, f"{path} is empty"
    return text


def after_label_definition(text, label):
    # The label also appears as a *reference* in the preceding `if-eqz`;
    # only the definition line (just the bare label, own line) marks where
    # the null-path handler body actually starts.
    marker = f"\n    {label}\n"
    index = text.index(marker)
    return text[index + len(marker):]


class ObbNullPathGuardTests(unittest.TestCase):
    def test_guard_precedes_the_native_call(self):
        for name, reg, setter, label in CASES:
            with self.subTest(file=name):
                text = read(name)
                guard = re.search(rf"if-eqz {re.escape(reg)}, {re.escape(label)}\n", text)
                call = re.search(
                    rf"invoke-static(?:/range)? \{{{re.escape(reg)}(?: \.\. {re.escape(reg)})?\}}, "
                    rf"Lcom/yox_project/silver_arrow/StorageUtil;->{setter}\(Ljava/lang/String;\)V",
                    text,
                )
                self.assertIsNotNone(guard, f"missing null guard on {reg} in {name}")
                self.assertIsNotNone(call, f"missing native {setter} call in {name}")
                self.assertLess(
                    guard.start(), call.start(),
                    f"{setter} in {name} must be reachable only after the null check",
                )

    def test_null_path_label_does_not_fall_into_the_native_call(self):
        # Between the null-path label and the method's end, there must be no
        # invoke of SetExt1/2OBBPath -- the whole point of the guard.
        for name, _reg, setter, label in CASES:
            with self.subTest(file=name):
                text = read(name)
                tail = after_label_definition(text, label)
                tail = tail.split(".end method", 1)[0]
                self.assertNotIn(setter, tail,
                                  f"{label} in {name} must not reach {setter}")

    def test_null_path_label_is_defined_and_reachable(self):
        # The label referenced by the guard must actually exist as a target
        # (baksmali round-trip after `apktool b` renamed it to a positional
        # cond_N but kept the same structure -- this only checks the source).
        for name, _reg, _setter, label in CASES:
            with self.subTest(file=name):
                text = read(name)
                self.assertIn(f"\n    {label}\n", text,
                              f"{label} is referenced but never defined in {name}")

    def test_null_path_still_logs_before_returning(self):
        for name, _reg, _setter, label in CASES:
            with self.subTest(file=name):
                text = read(name)
                tail = after_label_definition(text, label)
                tail = tail.split(".end method", 1)[0]
                self.assertIn("Lcom/yox_project/silver_arrow/LOG;->i(", tail,
                              f"{label} in {name} should log the null-path case, not fail silently")


if __name__ == "__main__":
    unittest.main()
