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

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>

int nvlive_main(int argc, char **argv);         // (nvlive.cpp's main, renamed)
extern "C" void nv_ui_files_dirs(const char *music, const char *tmp);

// MemAvailable, bytes (0 unread)
static long long mem_available()
{
    FILE *f = fopen("/proc/meminfo", "r");
    if (!f)
        return 0;
    char line[256];
    long long kb = 0;
    while (fgets(line, sizeof line, f))
        if (sscanf(line, "MemAvailable: %lld kB", &kb) == 1)
            break;
    fclose(f);
    return kb * 1024;
}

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
    setenv("NV_PATCH_SIZES", "1", 1);
    setenv("NV_UI_DIR", d.c_str(), 1);              // (ui/ -- fonts, help, about -- pushed beside the data)
    const std::string music = d + "/Music";
    // (open to the group and others: adb's shell copies MIDI files in, and the app's umask is 077)
    mkdir(music.c_str(), 0777);
    chmod(music.c_str(), 0777);
    const char *tmp = SDL_GetAndroidInternalStoragePath();
    nv_ui_files_dirs(music.c_str(), tmp ? tmp : d.c_str());
    setenv("HOME", d.c_str(), 1);                   // (renders into its Music/renders, where the Files card looks)
    // THE EXPORTS: live.nvx and file.nvx in the APK (stored, mapped where they
    // lie), or a newer one pushed beside the data (adb push) -- that one first
    std::string nvx = d + "/live.nvx", fx = d + "/file.nvx";
    if (access(nvx.c_str(), R_OK) != 0)
        nvx = apk_asset("live.nvx");
    if (access(fx.c_str(), R_OK) != 0)
        fx = apk_asset("file.nvx");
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
    if (budget_mb > 0)
        a.push_back("--patch-budget-mb=" + std::to_string(budget_mb));
    std::vector<char *> av;
    for (auto &s : a)
        av.push_back(&s[0]);
    av.push_back(nullptr);
    return nvlive_main((int)a.size(), av.data());
}
