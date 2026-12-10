// main.cpp -- CLAVITONE ON ANDROID: the app shell around the same nvlive the
// Mac, Linux and the iPad run (as ios/main.mm is the iPad's). SDL3's Android
// entry (SDLActivity loads libSDL3.so, then this libmain.so, and calls
// SDL_main on its own thread) calls this; it finds the export and the
// session in the app's external files folder (Android/data/com.clavitone.app/
// files), the exports in the APK itself (assets/, stored: mapped there), sends the
// engine's stderr to nvlive.log beside them, sets the patches' budget from
// what the system has free, and runs nvlive's own main (nvlive.cpp compiled
// with -Dmain=nvlive_main) in --app mode: the engine, AAudio out
// (native/androidio.h), the native UI drawn on OpenGL ES 3.
#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#include <android/asset_manager.h>
#include <android/asset_manager_jni.h>
#include <android/log.h>
#include <jni.h>

#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <string>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>

#include "../native/nvz.h"                       // (the sound data: the APK's sound.nvz, unpacked once)
#include "../native/androidio.h"                // (its MIDI devices: the Java side's, served to the engine)

int nvlive_main(int argc, char **argv);         // (nvlive.cpp's main, renamed)
extern "C" void nv_ui_files_dirs(const char *music, const char *tmp);

// THE SYSTEM's FILE PICKER and "open with" (ClavitoneActivity.java): the
// nui hooks iOS's shell defines too -- a file copied into Music by the Java
// side, its path taken by the FILES card; one that came from another app
// shows the FILES card first (nui_pick_wants_files)
static std::mutex g_pick_mu;
static std::string g_picked;
static std::atomic<int> g_outside{0};
extern "C" JNIEXPORT void JNICALL Java_com_clavitone_app_ClavitoneActivity_nativePicked(JNIEnv *env, jclass, jstring jp,
                                                                                        jboolean outside)
{
    const char *p = env->GetStringUTFChars(jp, nullptr);
    {
        std::lock_guard<std::mutex> lk(g_pick_mu);
        g_picked = p;
    }
    fprintf(stderr, "clavitone: %s %s\n", outside ? "opened with" : "picked", p);
    env->ReleaseStringUTFChars(jp, p);
    if (outside)
        g_outside = 1;
    SDL_Event ev{};
    ev.type = SDL_EVENT_USER;                   // (the UI waits on events: woken to take it)
    SDL_PushEvent(&ev);
}
extern "C" int nui_pick_available(void) { return 1; }
extern "C" void nui_pick_midi(void)
{
    JNIEnv *env = (JNIEnv *)SDL_GetAndroidJNIEnv();
    jobject act = (jobject)SDL_GetAndroidActivity();
    if (!env || !act)
        return;
    jclass cls = env->GetObjectClass(act);
    if (jmethodID m = env->GetMethodID(cls, "pickMidi", "()V"))
        env->CallVoidMethod(act, m);
    env->DeleteLocalRef(cls);
    env->DeleteLocalRef(act);
}
extern "C" int nui_pick_take(char *path, int cap)
{
    std::lock_guard<std::mutex> lk(g_pick_mu);
    if (g_picked.empty() || cap <= 0)
        return 0;
    snprintf(path, (size_t)cap, "%s", g_picked.c_str());
    g_picked.clear();
    return 1;
}
extern "C" int nui_pick_wants_files(void) { return g_outside.exchange(0); }

// MIDI DEVICES (ClavitoneActivity.java's MidiManager): each one opened there
// -- USB as plugged in, Bluetooth as paired -- handed over as AMidi's own
// handle, its output ports the engine's raw devices (androidio.h)
extern "C" JNIEXPORT void JNICALL Java_com_clavitone_app_ClavitoneActivity_nativeMidiDevice(
    JNIEnv *env, jclass, jobject dev, jint id, jstring jname, jint nout, jint nin)
{
    AMidiDevice *amd = nullptr;
    if (AMidiDevice_fromJava(env, dev, &amd) != AMEDIA_OK || !amd)
        return;
    const char *n = env->GetStringUTFChars(jname, nullptr);
    const std::string name = n ? n : "MIDI";
    env->ReleaseStringUTFChars(jname, n);
    androidio::midi_added((int)id, amd, name, (int)nout, (int)nin);
    fprintf(stderr, "clavitone: MIDI device %d \"%s\": %d out, %d in\n", (int)id, name.c_str(), (int)nout, (int)nin);
}
extern "C" JNIEXPORT void JNICALL Java_com_clavitone_app_ClavitoneActivity_nativeMidiRemoved(JNIEnv *, jclass, jint id)
{
    androidio::midi_removed((int)id);
    fprintf(stderr, "clavitone: MIDI device %d gone\n", (int)id);
}
// ...THE SYSTEM's BATTERY SAVER (the Setup card's THIS DEVICE says when it is on: Android holds
// the processor back then, and lets go on the charger -- ClavitoneActivity.powerSave). Asked
// of Java once a second at most: the card asks every frame
extern "C" int nui_power_save(void)
{
    static Uint64 last = 0;
    static int val = -1;
    const Uint64 now = SDL_GetTicks();
    if (val >= 0 && now - last < 1000)
        return val;
    JNIEnv *env = (JNIEnv *)SDL_GetAndroidJNIEnv();
    jobject act = (jobject)SDL_GetAndroidActivity();
    if (!env || !act)
        return val;
    jclass cls = env->GetObjectClass(act);
    if (jmethodID m = env->GetMethodID(cls, "powerSave", "()Z"))
        val = env->CallBooleanMethod(act, m) ? 1 : 0;
    if (env->ExceptionCheck())
        env->ExceptionClear();
    env->DeleteLocalRef(cls);
    env->DeleteLocalRef(act);
    last = now;
    return val;
}
// ...and THE SETUP CARD's BLUETOOTH MIDI: the Java side's scan and pairing
extern "C" int nui_bt_midi_available(void) { return 1; }
extern "C" void nui_bt_midi_pair(void)
{
    JNIEnv *env = (JNIEnv *)SDL_GetAndroidJNIEnv();
    jobject act = (jobject)SDL_GetAndroidActivity();
    if (!env || !act)
        return;
    jclass cls = env->GetObjectClass(act);
    if (jmethodID m = env->GetMethodID(cls, "bluetoothMidi", "()V"))
        env->CallVoidMethod(act, m);
    env->DeleteLocalRef(cls);
    env->DeleteLocalRef(act);
}

// A FINISHED RENDER (fileplay.h): into the phone's shared Music/Clavitone
// (ClavitoneActivity.publish, the media store) -- the app's own folder is
// private; there the Files app, players and a USB cable find it
extern "C" void nv_app_publish(const char *path)
{
    JNIEnv *env = (JNIEnv *)SDL_GetAndroidJNIEnv();     // (the render's thread attached to Java)
    if (!env)
        return;
    jclass cls = env->FindClass("com/clavitone/app/ClavitoneActivity");
    if (!cls) {                                 // (a native thread's class loader: the activity's own)
        env->ExceptionClear();
        jobject act = (jobject)SDL_GetAndroidActivity();
        if (!act)
            return;
        cls = env->GetObjectClass(act);
        env->DeleteLocalRef(act);
    }
    jmethodID m = env->GetStaticMethodID(cls, "publish", "(Ljava/lang/String;)Z");
    jstring jp = env->NewStringUTF(path);
    const bool ok = m && env->CallStaticBooleanMethod(cls, m, jp);
    if (env->ExceptionCheck())
        env->ExceptionClear();
    fprintf(stderr, "clavitone: %s %s\n", ok ? "saved to Music/Clavitone:" : "could not save to Music/Clavitone:", path);
    env->DeleteLocalRef(jp);
    env->DeleteLocalRef(cls);
}

// a line of /proc/meminfo, bytes (0 unread): "MemAvailable", "MemTotal"
static long long mem_line(const char *what)
{
    FILE *f = fopen("/proc/meminfo", "r");
    if (!f)
        return 0;
    char line[256], fmt[64];
    snprintf(fmt, sizeof fmt, "%s: %%lld kB", what);
    long long kb = 0;
    while (fgets(line, sizeof line, f))
        if (sscanf(line, fmt, &kb) == 1)
            break;
    fclose(f);
    return kb * 1024;
}
static long long mem_available() { return mem_line("MemAvailable"); }

// AN EXPORT IN THE APK: assets/NAME, stored (uncompressed) -- the APK's
// descriptor and the asset's place in it, as exportfile.h reads them
// ("fd:N:START:LEN"); "" where the APK has none
static std::string apk_asset(const char *name)
{
    JNIEnv *env = (JNIEnv *)SDL_GetAndroidJNIEnv();
    jobject act = (jobject)SDL_GetAndroidActivity();
    if (!env || !act)
        return "";
    jclass cls = env->GetObjectClass(act);
    jmethodID ga = env->GetMethodID(cls, "getAssets", "()Landroid/content/res/AssetManager;");
    jobject jam = env->CallObjectMethod(act, ga);
    // (the Java AssetManager kept: the native one lives as long as it)
    static jobject keep = nullptr;
    if (!keep && jam)
        keep = env->NewGlobalRef(jam);
    AAssetManager *am = keep ? AAssetManager_fromJava(env, keep) : nullptr;
    env->DeleteLocalRef(jam);
    env->DeleteLocalRef(cls);
    env->DeleteLocalRef(act);
    if (!am)
        return "";
    AAsset *a = AAssetManager_open(am, name, AASSET_MODE_RANDOM);
    if (!a)
        return "";
    off64_t start = 0, len = 0;
    const int fd = AAsset_openFileDescriptor64(a, &start, &len);      // (-1 where it is compressed)
    AAsset_close(a);
    if (fd < 0)
        return "";
    return "fd:" + std::to_string(fd) + ":" + std::to_string((long long)start) + ":" + std::to_string((long long)len);
}

// THE UNPACKED FILES out of the APK into DIR: the UI's (fonts, help, about:
// ui/) and the GPU kernel's sources (kernels/) -- assets/unpack.list names
// them (a stamp first, the build's); copied when the stamp differs
static void unpack_ui(const std::string &dir)
{
    JNIEnv *env = (JNIEnv *)SDL_GetAndroidJNIEnv();
    jobject act = (jobject)SDL_GetAndroidActivity();
    if (!env || !act)
        return;
    jclass cls = env->GetObjectClass(act);
    jobject jam = env->CallObjectMethod(act, env->GetMethodID(cls, "getAssets", "()Landroid/content/res/AssetManager;"));
    AAssetManager *am = jam ? AAssetManager_fromJava(env, jam) : nullptr;
    auto read_asset = [&](const std::string &name, std::string &out) {
        AAsset *a = am ? AAssetManager_open(am, name.c_str(), AASSET_MODE_STREAMING) : nullptr;
        if (!a)
            return false;
        out.assign((const char *)AAsset_getBuffer(a), (size_t)AAsset_getLength(a));
        AAsset_close(a);
        return true;
    };
    std::string list;
    if (read_asset("unpack.list", list)) {
        const std::string stamp = list.substr(0, list.find('\n'));
        std::string have;
        if (FILE *f = fopen((dir + "/.unpacked").c_str(), "r")) {
            char b[256] = {0};
            have = fgets(b, sizeof b, f) ? b : "";
            fclose(f);
            while (!have.empty() && have.back() == '\n')
                have.pop_back();
        }
        if (have != stamp) {
            size_t at = list.find('\n') + 1, n = 0;
            while (at < list.size()) {
                const size_t e = list.find('\n', at);
                const std::string rel = list.substr(at, e == std::string::npos ? std::string::npos : e - at);
                at = e == std::string::npos ? list.size() : e + 1;
                if (rel.empty())
                    continue;
                std::string body;
                if (!read_asset(rel, body))
                    continue;
                const std::string out = dir + "/" + rel;
                for (size_t k = dir.size() + 1; (k = out.find('/', k + 1)) != std::string::npos;)
                    mkdir(out.substr(0, k).c_str(), 0755);
                if (FILE *f = fopen(out.c_str(), "wb")) {
                    fwrite(body.data(), 1, body.size(), f);
                    fclose(f);
                    n++;
                }
            }
            if (FILE *f = fopen((dir + "/.unpacked").c_str(), "w")) {
                fprintf(f, "%s\n", stamp.c_str());
                fclose(f);
            }
            fprintf(stderr, "clavitone: %zu files unpacked (the UI, the GPU kernel: %s)\n", n, stamp.c_str());
        }
    }
    if (jam)
        env->DeleteLocalRef(jam);
    env->DeleteLocalRef(cls);
    env->DeleteLocalRef(act);
}

// the log's last line (what stopped it), for the message box
static std::string last_line(const std::string &path)
{
    std::string last, l;
    if (FILE *f = fopen(path.c_str(), "r")) {
        char b[1024];
        while (fgets(b, sizeof b, f)) {
            l = b;
            while (!l.empty() && l.back() == '\n')
                l.pop_back();
            if (!l.empty())
                last = l;
        }
        fclose(f);
    }
    return last;
}

int main(int argc, char *argv[])
{
    (void)argc;
    (void)argv;
    SDL_SetHint(SDL_HINT_ORIENTATIONS, "LandscapeLeft LandscapeRight");
    const char *ext = SDL_GetAndroidExternalStoragePath();
    if (!ext) {
        __android_log_print(ANDROID_LOG_ERROR, "clavitone", "no external files folder: %s", SDL_GetError());
        return 1;
    }
    const std::string d = ext;
    // THE LOG: the engine's stderr into nvlive.log (the last run's beside it),
    // read back with adb pull
    {
        const std::string lg = d + "/nvlive.log";
        rename(lg.c_str(), (d + "/nvlive.prev.log").c_str());
        if (FILE *f = freopen(lg.c_str(), "w", stderr))
            setvbuf(f, nullptr, _IOLBF, 0);
    }
    unpack_ui(d);
    setenv("NV_KERNEL_DIR", (d + "/kernels").c_str(), 1);    // (OpenCL compiles them here)
    setenv("NV_PATCH_SIZES", "1", 1);
    setenv("NV_UI_DIR", d.c_str(), 1);              // (ui/ -- fonts, help, about -- pushed beside the data)
    const std::string music = d + "/Music";
    // (open to the group and others: adb's shell copies MIDI files in, and the app's umask is 077)
    mkdir(music.c_str(), 0777);
    chmod(music.c_str(), 0777);
    const char *tmp = SDL_GetAndroidInternalStoragePath();
    nv_ui_files_dirs(music.c_str(), tmp ? tmp : d.c_str());
    setenv("HOME", d.c_str(), 1);                   // (renders into its Music/renders, where the Files card looks)
    // THE EXPORTS: a newer one pushed beside the data (adb push) first; else
    // the APK's own live.nvx and file.nvx, stored and read where they lie (the
    // compact layout, 2026-12-02: some 50 MB each, their tables mapped in the
    // APK, nothing unpacked); else an APK that carries a sound.nvz instead
    // (examples/nvx_pack.py: a download's form), unpacked once into the app's
    // files (native/nvz.h)
    std::string nvx = d + "/live.nvx", fx = d + "/file.nvx";
    if (access(nvx.c_str(), R_OK) != 0)
        nvx = apk_asset("live.nvx");
    if (access(fx.c_str(), R_OK) != 0)
        fx = apk_asset("file.nvx");
    if (!nvx.empty() && !fx.empty()) {
        nvz::tidy(d + "/sound", "");                // (an earlier build's unpacked data: not needed now)
    } else {
        const std::string pk = apk_asset("sound.nvz");
        if (!pk.empty()) {
            const nvz::Result R = nvz::unpack(pk, d + "/sound");
            fprintf(stderr, "clavitone: %s\n", nvz::say(R).c_str());
            if (R.ok && nvx.empty() && R.paths.count("live.nvx"))
                nvx = R.paths.at("live.nvx");
            if (R.ok && fx.empty() && R.paths.count("file.nvx"))
                fx = R.paths.at("file.nvx");
        }
    }
    fprintf(stderr, "clavitone: live export %s, file export %s\n", nvx.empty() ? "none" : nvx.c_str(),
            fx.empty() ? "none" : fx.c_str());
    setenv("NV_ROUTES_FILE", (d + "/live.nvx.routes").c_str(), 1);
    if (nvx.empty()) {
        const std::string m = "No sound data: this APK has no live.nvx, and none was pushed to " + d;
        fprintf(stderr, "clavitone: %s\n", m.c_str());
        SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Clavitone", m.c_str(), nullptr);
        return 1;
    }
    // THE PATCHES' BUDGET: half of what the system has free at the start (the
    // export mapped beside it, a render's room), as the iPad's
    const long long left = mem_available();
    const long budget_mb = left > 0 ? (long)(left / 2 / 1048576) : 0;
    fprintf(stderr, "clavitone: %.0f MB available: the patches' budget %ld MB\n", left / 1048576.0, budget_mb);
    std::vector<std::string> a = {"nvlive", nvx, "--app", "--session=" + d + "/session.json"};
    if (!fx.empty())
        a.push_back("--file-export=" + fx);
    // (...what the Setup card's THIS DEVICE calls AUTO -- --auto-..., under a choice of the
    //  player's kept in device.json. Android tells an app no limit of its own: this is half of
    //  what the whole phone had free, a guess, which is why the card lets it be chosen. The
    //  most a player may choose: half the phone's memory)
    if (budget_mb > 0)
        a.push_back("--auto-patch-budget-mb=" + std::to_string(budget_mb));
    // (KEPT BUSY half the time while notes sound, where Android gave the render thread its
    //  priority: on battery a phone lets a core's speed fall the moment the thread looks idle --
    //  "much better when plugged in" (Ben's brother's). The card's to change)
    a.push_back("--auto-cpu-hold=50");
    // (THE GPU: AUTO is AS THE iPhone's -- from the first voice, FAST maths, 4 samples a
    //  work-item, the processor's partials on one thread (Ben, 2026-12-09: "make the default
    //  the iPhone settings"). It was OFF here: a phone's GPU, a round trip every 2.7 ms block,
    //  managed 80 voices where its cores managed 1000 (Ben's brother's, 2026-12-02) -- before
    //  FAST and the samples at once. The card's to change, and to turn off)
    a.push_back("--auto-gpu-min=1");
    a.push_back("--auto-gpu-math=fast");
    a.push_back("--auto-gpu-spl=4");
    a.push_back("--auto-cpu-threads=1");
    // (MOST VOICES: AUTO is 4000 here, not "no limit" -- a phone on the GPU from the first voice crashed
    //  the app on a dense piano file with none, and played it at 4000 (Ben's tester's, 2026-12-09; the
    //  laptop and the emulator play it either way: the phone's own fault not seen). The card's to change)
    a.push_back("--auto-voice-max=4000");
    {
        const int ps = nui_power_save();
        fprintf(stderr, "clavitone: battery saver %s\n", ps > 0 ? "ON: Android holds the processor back" : ps == 0 ? "off" : "not told");
    }
    {
        const long long total = mem_line("MemTotal");
        if (total > 0)
            a.push_back("--device-mem-max-mb=" + std::to_string((long)(total / 2 / 1048576)));
    }
    std::vector<char *> av;
    for (auto &s : a)
        av.push_back(&s[0]);
    av.push_back(nullptr);
    const int r = nvlive_main((int)a.size(), av.data());
    if (r != 0) {                               // (a start that failed says why, not just a closed window)
        fflush(stderr);
        const std::string m = "Clavitone stopped (" + std::to_string(r) + "): " + last_line(d + "/nvlive.log");
        SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Clavitone", m.c_str(), nullptr);
    }
    return r;
}
