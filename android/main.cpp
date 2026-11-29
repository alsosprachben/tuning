// main.cpp -- CLAVITONE ON ANDROID: the app shell around the same nvlive the
// Mac, Linux and the iPad run (as ios/main.mm is the iPad's). SDL3's Android
// entry (SDLActivity loads libSDL3.so, then this libmain.so, and calls
// SDL_main on its own thread) calls this; it finds the export and the
// session in the app's external files folder (Android/data/com.clavitone.app/
// files: adb push puts live.nvx there, 1.3 GB, not in the APK), sends the
// engine's stderr to nvlive.log beside them, sets the patches' budget from
// what the system has free, and runs nvlive's own main (nvlive.cpp compiled
// with -Dmain=nvlive_main) in --app mode: the engine, AAudio out
// (native/androidio.h), the native UI drawn on OpenGL ES 3.
#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#include <android/log.h>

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
    mkdir(music.c_str(), 0755);
    const char *tmp = SDL_GetAndroidInternalStoragePath();
    nv_ui_files_dirs(music.c_str(), tmp ? tmp : d.c_str());
    const std::string nvx = d + "/live.nvx";
    if (access(nvx.c_str(), R_OK) != 0) {
        const std::string m = "No sound data yet: adb push live.nvx to " + d;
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
    if (budget_mb > 0)
        a.push_back("--patch-budget-mb=" + std::to_string(budget_mb));
    std::vector<char *> av;
    for (auto &s : a)
        av.push_back(&s[0]);
    av.push_back(nullptr);
    return nvlive_main((int)a.size(), av.data());
}
