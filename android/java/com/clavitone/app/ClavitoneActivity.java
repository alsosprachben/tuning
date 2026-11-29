// ClavitoneActivity -- SDL3's Activity (SDLActivity: the window, touch, the
// thread SDL_main runs on), loading SDL3 then the app's own libmain.so
// (android/main.cpp: the engine and its UI in one library).
package com.clavitone.app;

import org.libsdl.app.SDLActivity;

public class ClavitoneActivity extends SDLActivity {
    @Override
    protected String[] getLibraries() {
        return new String[] { "SDL3", "main" };
    }
}
