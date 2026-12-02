#!/usr/bin/env python3
"""CLAVITONE FOR ANDROID: the APK, built with the SDK's own tools (no Gradle:
javac, d8, aapt2, zipalign, apksigner) -- for one ABI or several.

    python3 android/build_apk.py [arm64-v8a] [x86_64] [--install] [--no-exports]
                                 [--live=~/nvx/live.nvx] [--file=~/nvx/file.nvx]

  1. the engine and its UI as static archives (native.build_android) and SDL3
     for the ABI, shared (examples/third_party.py android)
  2. libmain.so: android/main.cpp and nvlive.cpp (its main renamed, as the
     iPad's) linked against them, SDL3, GLES 3, AAudio; libc++ static; 16 KB
     pages (Android 15)
  3. SDL's Java (its android-project) and ClavitoneActivity compiled against
     the platform's android.jar, dexed
  4. the manifest linked (aapt2), the dex and the libraries added, aligned and
     signed with a debug key (~/.android/debug.keystore, made once)

  5. THE EXPORTS in it: assets/live.nvx and assets/file.nvx (the Files card's
     best quality), stored and aligned to 16 KB pages -- the engine reads them
     where they lie in the installed APK (android/main.cpp, native/exportfile.h),
     nothing unpacked on the phone. The compact layout (2026-12-02): some 50 MB
     each, the APK under the Play Store's 200 MB. --no-exports: without them,
     the exports pushed beside the data instead (a pushed one wins over the APK's):
         adb push ~/nvx/live.nvx /sdcard/Android/data/com.clavitone.app/files/

The UI's files (fonts, help, about) and the GPU kernel's sources ride in assets/ui and
assets/kernels, unpacked on the first start.
--install: adb install -r (and push ui/ beside the data, for a test before a rebuild).
Out: android/build/clavitone.apk. ANDROID_HOME the SDK (~/Android/Sdk)."""
import glob
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, os.path.join(ROOT, "examples")]

import native as N          # noqa: E402

SDK = os.environ.get("ANDROID_HOME") or os.path.expanduser("~/Android/Sdk")
API = 35
PKG = "com.clavitone.app"
OUT = os.path.join(HERE, "build")


def tool(name):
    bt = sorted(glob.glob(os.path.join(SDK, "build-tools", "*")))[-1]
    return os.path.join(bt, name)


def libmain(abi):
    """libmain.so for ABI: its path."""
    import third_party as TP
    sdl = TP.build_sdl3_android(abi)            # (first: the UI's archive compiles against its headers)
    lib_a, nui_a = N.build_android(abi)
    x, bin_ = N._android_xform(abi)
    imgui = os.path.join(ROOT, "third_party", "imgui-1.93.0")
    inc = ["-I" + os.path.join(sdl, "include"), "-I" + imgui, "-I" + os.path.join(ROOT, "nui"),
           "-DImDrawIdx=unsigned int"]           # (as native.build_android's UI: 32-bit indices)
    objs = N._build_objects(
        [("android_main", ["clang++", "-std=c++17", "-O2", "-fPIC"] + inc, os.path.join(HERE, "main.cpp")),
         ("android_nvlive", ["clang++", "-std=c++17", "-O2", "-fPIC", "-march=native", "-Dmain=nvlive_main",
                             "-DNV_NATIVE_UI", "-ffp-contract=off", "-fno-builtin"] + inc,
          os.path.join(ROOT, "native", "nvlive.cpp"))],
        os.path.join(ROOT, ".nvbuild-android-" + abi), x)
    d = os.path.join(OUT, "lib", abi)
    os.makedirs(d, exist_ok=True)
    out = os.path.join(d, "libmain.so")
    subprocess.check_call(x(["clang++", "-shared", "-o", out] + objs + [nui_a, lib_a] +
                            ["-L" + os.path.join(sdl, "lib"), "-lSDL3", "-lGLESv3", "-lEGL", "-laaudio", "-lamidi", "-llog",
                             "-landroid", "-lz", "-ldl", "-lm", "-static-libstdc++", "-Wl,-z,max-page-size=16384",
                             "-Wl,--no-undefined"]))
    shutil.copy(os.path.join(sdl, "lib", "libSDL3.so"), d)
    # (the NDK's libc++_shared is not needed: libc++ is static in libmain, and SDL3's build links it static too)
    return out


def dex():
    """SDL's Java and the app's, compiled and dexed: classes.dex's path."""
    src = [os.path.join(HERE, "java", "com", "clavitone", "app", "ClavitoneActivity.java")]
    sdl_java = os.path.join(ROOT, "third_party", "SDL3-3.4.20", "android-project", "app", "src", "main", "java")
    src += glob.glob(os.path.join(sdl_java, "org", "libsdl", "app", "*.java"))
    cls = os.path.join(OUT, "classes")
    shutil.rmtree(cls, ignore_errors=True)
    os.makedirs(cls)
    jar = os.path.join(SDK, "platforms", "android-%d" % API, "android.jar")
    subprocess.check_call(["javac", "-source", "11", "-target", "11", "-nowarn", "-Xlint:-options",
                           "-classpath", jar, "-d", cls] + src)
    classes = glob.glob(os.path.join(cls, "**", "*.class"), recursive=True)
    subprocess.check_call([tool("d8"), "--release", "--min-api", "29", "--lib", jar, "--output", OUT] + classes)
    return os.path.join(OUT, "classes.dex")


def keystore():
    ks = os.path.expanduser("~/.android/debug.keystore")
    if not os.path.exists(ks):
        os.makedirs(os.path.dirname(ks), exist_ok=True)
        subprocess.check_call(["keytool", "-genkeypair", "-keystore", ks, "-storepass", "android", "-keypass", "android",
                               "-alias", "androiddebugkey", "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
                               "-dname", "CN=Android Debug,O=Android,C=US"], stdout=subprocess.DEVNULL)
    return ks


def apk(abis, exports):
    """the APK; exports: {asset name: path} stored in assets/"""
    os.makedirs(OUT, exist_ok=True)
    # (the last APK out of the way first: with the exports in, it and the
    #  build's two copies are 7.8 GB -- the disk filled once)
    for f in ("clavitone.apk", "unaligned.apk", "aligned.apk"):
        if os.path.exists(os.path.join(OUT, f)):
            os.remove(os.path.join(OUT, f))
    for abi in abis:
        libmain(abi)
    dx = dex()
    jar = os.path.join(SDK, "platforms", "android-%d" % API, "android.jar")
    unaligned = os.path.join(OUT, "unaligned.apk")
    subprocess.check_call([tool("aapt2"), "link", "-o", unaligned, "--manifest", os.path.join(HERE, "AndroidManifest.xml"),
                           "-I", jar, "--min-sdk-version", "29", "--target-sdk-version", str(API)])
    # the dex, the libraries and the exports in (zip -0: all stored -- libraries as
    # extractNativeLibs is not relied on, the exports to be mapped; the exports linked, not copied)
    stage = os.path.join(OUT, "stage")
    shutil.rmtree(stage, ignore_errors=True)
    os.makedirs(stage)
    shutil.copy(dx, stage)
    for abi in abis:
        shutil.copytree(os.path.join(OUT, "lib", abi), os.path.join(stage, "lib", abi))
    names = ["classes.dex", "lib", "assets"]
    # THE UI's files (fonts, help, about) and the GPU kernel's sources (gpukernel.cl,
    # voicedesc.h: OpenCL compiles them on the phone) as assets, and their list --
    # its first line a stamp of them -- unpacked by main.cpp on the first start after an update
    import hashlib
    ui = os.path.join(ROOT, "ui")
    files = {os.path.join("ui", os.path.relpath(os.path.join(dp, f), ui)): os.path.join(dp, f)
             for dp, _, fs in os.walk(ui) for f in fs}
    for k in ("gpukernel.cl", "voicedesc.h"):
        files[os.path.join("kernels", k)] = os.path.join(ROOT, k)
    h = hashlib.sha256()
    for rel in sorted(files):
        h.update(rel.encode())
        with open(files[rel], "rb") as f:
            h.update(f.read())
        dst = os.path.join(stage, "assets", rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy(files[rel], dst)
    with open(os.path.join(stage, "assets", "unpack.list"), "w") as f:
        f.write(h.hexdigest()[:16] + "\n" + "".join(r + "\n" for r in sorted(files)))
    if exports:
        for name, path in exports.items():
            os.symlink(os.path.abspath(path), os.path.join(stage, "assets", name))
    subprocess.check_call(["zip", "-q", "-r", "-0", unaligned] + names, cwd=stage)
    # (every stored entry on a 16 KB page: the libraries for Android 15's pages,
    #  the exports so their maps start on one -- exportfile.h maps any start, but
    #  a NoteClass wants its alignment)
    aligned = os.path.join(OUT, "aligned.apk")
    subprocess.check_call([tool("zipalign"), "-f", "-P", "16", "16384", unaligned, aligned])
    os.remove(unaligned)
    out = os.path.join(OUT, "clavitone.apk")
    subprocess.check_call([tool("apksigner"), "sign", "--ks", keystore(), "--ks-pass", "pass:android",
                           "--key-pass", "pass:android", "--out", out, aligned])
    os.remove(aligned)
    shutil.rmtree(stage, ignore_errors=True)
    print(out)
    return out


def install(path):
    adb = os.path.join(SDK, "platform-tools", "adb")
    subprocess.check_call([adb, "install", "-r", path])
    files = "/sdcard/Android/data/%s/files" % PKG
    subprocess.check_call([adb, "shell", "mkdir", "-p", files])
    subprocess.check_call([adb, "push", os.path.join(ROOT, "ui"), files + "/"])
    # (adb push makes the folders group-only, shell's group: the app could not read the
    # fonts -- the files themselves come out world-readable, so the export loads)
    subprocess.check_call([adb, "shell", "chmod", "-R", "a+rX", files + "/ui"])


def main(argv):
    abis = [a for a in argv[1:] if a in N.ANDROID_CPU] or ["arm64-v8a"]
    opt = dict(a[2:].split("=", 1) for a in argv[1:] if a.startswith("--") and "=" in a)
    exports = {}
    if "--no-exports" not in argv:
        for name, key in (("live.nvx", "live"), ("file.nvx", "file")):
            p = os.path.expanduser(opt.get(key, "~/nvx/" + name))
            if not os.path.exists(p):
                sys.exit("no %s at %s (--%s=PATH, or --no-exports)" % (name, p, key))
            exports[name] = p
    out = apk(abis, exports)
    if "--install" in argv:
        install(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
