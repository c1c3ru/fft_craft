"""Build and run #570 in a private temporary directory on one ARM32 Android target."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import secrets
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ELF = HERE.parents[1] / "src/lib/armeabi/libgl2jni.so"
SOURCE = HERE / "c-models/t06_android_allocator.cpp"
SHA = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(lines):
    expected = []
    for i in range(3):
        expected.extend([1 << 20, f"normal mode={i} passed"])
    for i in range(2):
        expected.extend([64 << 20, f"failure mode={i} status=0"])
    expected.append("failure mode=2 status=19712")  # child exit 77
    expected.extend(f"limit {n} status=19456" for n in (2147483647, 2147483648, 4294967295))
    expected.append("T06_ANDROID_OK")
    if len(lines) != len(expected):
        raise ValueError("Incomplete Android trace")
    for line, want in zip(lines, expected):
        if isinstance(want, int):
            match = re.fullmatch(r"heap (\d+) (\d+) (\d+)", line)
            if match:
                before, during, after = map(int, match.groups())
                if before == after and during - before >= want:
                    continue
        elif line == want:
            continue
        raise ValueError(f"Unexpected Android observation: {line}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ndk", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if digest(ELF) != SHA:
        raise ValueError("Unexpected original ELF")
    compiler = args.ndk / "toolchains/llvm/prebuilt/linux-x86_64/bin/armv7a-linux-androideabi24-clang++"

    def adb(*argv):
        return subprocess.check_output(["adb", *argv], text=True, timeout=60).strip()

    abi = adb("shell", "getprop ro.product.cpu.abilist32")
    api = int(adb("shell", "getprop ro.build.version.sdk"))
    if "armeabi-v7a" not in abi.split(",") or api < 24:
        raise RuntimeError("Requires Android API 24+ and ARM32")
    remote = "/data/local/tmp/t06-" + secrets.token_hex(8)
    with tempfile.TemporaryDirectory() as directory:
        exe = Path(directory) / "probe"
        subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror",
                        "-O2", "-nostdlib++", SOURCE, "-ldl", "-o", exe], check=True)
        adb("shell", "mkdir", "-m", "700", remote)
        try:
            adb("push", str(ELF), str(exe), remote + "/")
            for path in (ELF, exe):
                if adb("shell", "sha256sum", remote + "/" + path.name).split()[0] != digest(path):
                    raise ValueError("Device copy mismatch")
            lines = adb("shell", f"cd {remote} && ./probe").splitlines()
            verify(lines)
        finally:
            adb("shell", f"cd {remote} && rm -f probe libgl2jni.so && rmdir {remote}")
    result = dict(issue=570, original_elf_sha256=SHA, source_sha256=digest(SOURCE),
                  android_api=api, abi="armeabi-v7a", ndk=args.ndk.name, trace=lines,
                  new_semantic_certificates=0, review="pending",
                  limits=["No typed bad_alloc catch or dynamic landing-pad trace",
                          "Controlled handler installed in child BSS", "No in-game reachability claim"])
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(lines[-1])


if __name__ == "__main__":
    main()
