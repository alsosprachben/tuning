// ClavitoneActivity -- SDL3's Activity (SDLActivity: the window, touch, the
// thread SDL_main runs on), loading SDL3 then the app's own libmain.so
// (android/main.cpp: the engine and its UI in one library).
//
// MIDI FILES FROM THE SYSTEM: the FILES card's FILES... button opens
// Android's own picker (pickMidi, called from native code); a MIDI file
// opened with Clavitone from another app (a file manager, a message, a
// download: the manifest's VIEW and SEND filters) arrives here too. Either
// way the file is copied into the app's Music folder (the FILES card's) and
// its path handed to the UI (nativePicked) -- no storage permission needed.
//
// A FINISHED RENDER (publish, from native code) is copied into the phone's
// shared Music/Clavitone through the media store: the app's own folder is
// private (Android 11+), the shared one is where the Files app, players,
// sharing and a USB cable find it. An app needs no permission for its own
// files there; a render of the same name replaces the last one.
package com.clavitone.app;

import android.content.ClipData;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.util.Log;

import org.libsdl.app.SDLActivity;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;

public class ClavitoneActivity extends SDLActivity {
    private static final int PICK = 4101;
    private static final String[] TYPES = {
        "audio/midi", "audio/x-midi", "audio/sp-midi", "audio/mid", "application/x-midi",
        "audio/mpeg", "audio/wav", "audio/x-wav", "audio/flac", "audio/x-flac"};

    // (android/main.cpp: the file's path; outside -- it came with an intent, not the picker)
    static native void nativePicked(String path, boolean outside);

    @Override
    protected String[] getLibraries() {
        return new String[] { "SDL3", "main" };
    }

    private static ClavitoneActivity self;

    @Override
    protected void onCreate(Bundle state) {
        self = this;
        super.onCreate(state);              // (the libraries loaded: nativePicked is there)
        if (state == null)
            take(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        take(intent);
    }

    // a file another app handed over (VIEW: opened with; SEND: shared to)
    private void take(Intent in) {
        if (in == null)
            return;
        List<Uri> us = new ArrayList<>();
        if (Intent.ACTION_VIEW.equals(in.getAction()) && in.getData() != null)
            us.add(in.getData());
        else if (Intent.ACTION_SEND.equals(in.getAction())) {
            Uri u = in.getParcelableExtra(Intent.EXTRA_STREAM);
            if (u != null)
                us.add(u);
        }
        if (!us.isEmpty())
            copyIn(us, true);
    }

    // the FILES card's FILES... button (native code, any thread)
    public void pickMidi() {
        runOnUiThread(() -> {
            Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
            i.addCategory(Intent.CATEGORY_OPENABLE);
            i.setType("*/*");
            i.putExtra(Intent.EXTRA_MIME_TYPES, TYPES);
            i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
            try {
                startActivityForResult(i, PICK);
            } catch (Exception e) {
                Log.e("clavitone", "no file picker: " + e);
            }
        });
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req != PICK || res != RESULT_OK || data == null)
            return;
        List<Uri> us = new ArrayList<>();
        ClipData cd = data.getClipData();
        if (cd != null)
            for (int k = 0; k < cd.getItemCount(); k++)
                us.add(cd.getItemAt(k).getUri());
        else if (data.getData() != null)
            us.add(data.getData());
        copyIn(us, false);
    }

    // the files copied into Music (off the UI thread), the last one handed to the UI
    private void copyIn(List<Uri> us, boolean outside) {
        new Thread(() -> {
            String last = null;
            for (Uri u : us) {
                String p = copyOne(u);
                if (p != null)
                    last = p;
            }
            if (last != null)
                nativePicked(last, outside);
        }).start();
    }

    private String copyOne(Uri u) {
        String name = null;
        try (Cursor c = getContentResolver().query(u, new String[] { OpenableColumns.DISPLAY_NAME }, null, null, null)) {
            if (c != null && c.moveToFirst())
                name = c.getString(0);
        } catch (Exception e) {
            // (a file:// one: its own name)
        }
        if (name == null)
            name = u.getLastPathSegment();
        if (name == null || name.isEmpty())
            name = "file.mid";
        name = name.replace('/', '_');
        File dir = new File(getExternalFilesDir(null), "Music");
        dir.mkdirs();
        File out = new File(dir, name);
        try (InputStream is = getContentResolver().openInputStream(u); OutputStream os = new FileOutputStream(out)) {
            if (is == null)
                return null;
            byte[] b = new byte[65536];
            for (int n; (n = is.read(b)) > 0;)
                os.write(b, 0, n);
        } catch (Exception e) {
            Log.e("clavitone", "could not copy " + u + ": " + e);
            return null;
        }
        Log.i("clavitone", "copied in " + out);
        return out.getAbsolutePath();
    }

    // a render done (android/main.cpp's nv_app_publish, the render's thread): true where saved
    public static boolean publish(String path) {
        ClavitoneActivity a = self;
        if (a == null)
            return false;
        File f = new File(path);
        String name = f.getName();
        String rel = "Music/Clavitone/";
        ContentResolver cr = a.getContentResolver();
        Uri coll = MediaStore.Audio.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY);
        try {
            // (the last render of this name, ours: replaced)
            cr.delete(coll, MediaStore.MediaColumns.DISPLAY_NAME + "=? AND " + MediaStore.MediaColumns.RELATIVE_PATH + "=?",
                      new String[] { name, rel });
        } catch (Exception e) {
            // (none, or not ours: a new one beside it)
        }
        ContentValues v = new ContentValues();
        v.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
        v.put(MediaStore.MediaColumns.MIME_TYPE, name.endsWith(".wav") ? "audio/wav" : "audio/*");
        v.put(MediaStore.MediaColumns.RELATIVE_PATH, rel);
        v.put(MediaStore.MediaColumns.IS_PENDING, 1);
        Uri u = null;
        try {
            u = cr.insert(coll, v);
            if (u == null)
                return false;
            try (InputStream is = new FileInputStream(f); OutputStream os = cr.openOutputStream(u)) {
                byte[] b = new byte[1 << 16];
                for (int n; (n = is.read(b)) > 0;)
                    os.write(b, 0, n);
            }
            v.clear();
            v.put(MediaStore.MediaColumns.IS_PENDING, 0);
            cr.update(u, v, null, null);
            Log.i("clavitone", "saved " + rel + name);
            return true;
        } catch (Exception e) {
            Log.e("clavitone", "could not save " + name + ": " + e);
            if (u != null)
                cr.delete(u, null, null);
            return false;
        }
    }
}
