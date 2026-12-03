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
//
// MIDI DEVICES: Android's MidiManager opens every device that can play us --
// those there at the start, each USB one as it is plugged in -- and hands it
// to native code (nativeMidiDevice: AMidi's handle; androidio.h serves its
// ports to the engine as "amidi:ID:PORT", the Setup card's MIDI IN). A
// BLUETOOTH one is found by the Setup card's BLUETOOTH MIDI (bluetoothMidi,
// from native code): the permissions asked, a scan for the Bluetooth MIDI
// service, the one tapped opened (openBluetoothDevice) and handed over the
// same way; kept open for as long as the app runs.
package com.clavitone.app;

import android.Manifest;
import android.app.AlertDialog;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothManager;
import android.bluetooth.le.BluetoothLeScanner;
import android.bluetooth.le.ScanCallback;
import android.bluetooth.le.ScanFilter;
import android.bluetooth.le.ScanResult;
import android.bluetooth.le.ScanSettings;
import android.content.ClipData;
import android.content.pm.PackageManager;
import android.media.midi.MidiDevice;
import android.media.midi.MidiDeviceInfo;
import android.media.midi.MidiManager;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.ParcelUuid;
import android.widget.ArrayAdapter;
import android.widget.Toast;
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
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.UUID;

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
        startMidi();
    }

    // ---- MIDI: every device that can play us, handed to native code ----

    // (android/main.cpp: AMidi's handle taken from dev; its output ports the engine's inputs)
    static native void nativeMidiDevice(MidiDevice dev, int id, String name, int nout, int nin);
    static native void nativeMidiRemoved(int id);

    private static final int BT_PERMS = 4102;
    // the Bluetooth MIDI service (the BLE-MIDI specification's)
    private static final UUID BLE_MIDI = UUID.fromString("03B80E5A-EDE8-4B33-A751-6CE34EC4C700");
    private MidiManager midi;
    private Handler ui;
    private final List<MidiDevice> kept = new ArrayList<>();       // (open for as long as the app runs)
    private final Set<Integer> handed = Collections.synchronizedSet(new HashSet<>());

    private void startMidi() {
        if (!getPackageManager().hasSystemFeature(PackageManager.FEATURE_MIDI))
            return;
        midi = (MidiManager) getSystemService(MIDI_SERVICE);
        if (midi == null)
            return;
        ui = new Handler(Looper.getMainLooper());
        MidiManager.DeviceCallback cb = new MidiManager.DeviceCallback() {
            @Override
            public void onDeviceAdded(MidiDeviceInfo info) {
                open(info);
            }

            @Override
            public void onDeviceRemoved(MidiDeviceInfo info) {
                int id = info.getId();
                synchronized (kept) {
                    for (int i = kept.size() - 1; i >= 0; i--)
                        if (kept.get(i).getInfo().getId() == id) {
                            try {
                                kept.get(i).close();
                            } catch (Exception e) {
                                Log.w("Clavitone", "MIDI close", e);
                            }
                            kept.remove(i);
                        }
                }
                if (handed.remove(id))
                    nativeMidiRemoved(id);
            }
        };
        if (Build.VERSION.SDK_INT >= 33) {
            for (MidiDeviceInfo info : midi.getDevicesForTransport(MidiManager.TRANSPORT_MIDI_BYTE_STREAM))
                open(info);
            midi.registerDeviceCallback(MidiManager.TRANSPORT_MIDI_BYTE_STREAM, getMainExecutor(), cb);
        } else {
            for (MidiDeviceInfo info : midi.getDevices())
                open(info);
            midi.registerDeviceCallback(cb, ui);
        }
    }

    private static String nameOf(MidiDeviceInfo info) {
        Bundle p = info.getProperties();
        String n = p.getString(MidiDeviceInfo.PROPERTY_NAME);
        if (n == null || n.isEmpty())
            n = p.getString(MidiDeviceInfo.PROPERTY_PRODUCT);
        if (n == null || n.isEmpty())
            n = "MIDI " + info.getId();
        return n;
    }

    // a device opened and handed over, once (a Bluetooth one we opened is
    // reported to the callback too)
    private void hand(MidiDevice dev) {
        synchronized (kept) {
            kept.add(dev);
        }
        MidiDeviceInfo info = dev.getInfo();
        if (handed.add(info.getId()))
            nativeMidiDevice(dev, info.getId(), nameOf(info), info.getOutputPortCount(), info.getInputPortCount());
    }

    private void open(MidiDeviceInfo info) {
        if (info.getOutputPortCount() == 0 || handed.contains(info.getId()))
            return;                     // (nothing it sends could play us; or ours already)
        midi.openDevice(info, dev -> {
            if (dev != null)
                hand(dev);
        }, ui);
    }

    // ---- THE BATTERY SAVER (the Setup card's THIS DEVICE, android/main.cpp's nui_power_save):
    // while it is on Android holds the processor back -- and it lets go on the charger ----

    public boolean powerSave() {
        android.os.PowerManager pm = (android.os.PowerManager) getSystemService(POWER_SERVICE);
        return pm != null && pm.isPowerSaveMode();
    }

    // ---- BLUETOOTH MIDI: the Setup card's button (android/main.cpp) ----

    public void bluetoothMidi() {
        runOnUiThread(this::btStart);
    }

    private void say(String t) {
        Toast.makeText(this, t, Toast.LENGTH_LONG).show();
    }

    private void btStart() {
        if (midi == null) {
            say("This device has no MIDI support.");
            return;
        }
        String[] need = Build.VERSION.SDK_INT >= 31
            ? new String[] {Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT}
            : new String[] {Manifest.permission.ACCESS_FINE_LOCATION};
        List<String> ask = new ArrayList<>();
        for (String q : need)
            if (checkSelfPermission(q) != PackageManager.PERMISSION_GRANTED)
                ask.add(q);
        if (!ask.isEmpty())
            requestPermissions(ask.toArray(new String[0]), BT_PERMS);
        else
            btScan();
    }

    @Override
    public void onRequestPermissionsResult(int req, String[] perms, int[] results) {
        super.onRequestPermissionsResult(req, perms, results);
        if (req != BT_PERMS)
            return;
        boolean all = results.length > 0;
        for (int r : results)
            all = all && r == PackageManager.PERMISSION_GRANTED;
        if (all)
            btScan();
        else
            say("Bluetooth MIDI needs the Bluetooth permission.");
    }

    private void btScan() {
        BluetoothManager bm = (BluetoothManager) getSystemService(BLUETOOTH_SERVICE);
        BluetoothAdapter ad = bm != null ? bm.getAdapter() : null;
        if (ad == null) {
            say("This device has no Bluetooth.");
            return;
        }
        if (!ad.isEnabled()) {
            say("Turn Bluetooth on first.");
            return;
        }
        BluetoothLeScanner sc = ad.getBluetoothLeScanner();
        if (sc == null) {
            say("Bluetooth scanning is not available.");
            return;
        }
        List<BluetoothDevice> found = new ArrayList<>();
        ArrayAdapter<String> names = new ArrayAdapter<>(this, android.R.layout.simple_list_item_1, new ArrayList<>());
        ScanCallback cb = new ScanCallback() {
            @Override
            public void onScanResult(int type, ScanResult r) {
                BluetoothDevice d = r.getDevice();
                if (found.contains(d))
                    return;
                found.add(d);
                String n = null;
                try {
                    n = d.getName();
                } catch (SecurityException e) {
                    n = null;
                }
                names.add(n != null && !n.isEmpty() ? n : d.getAddress());
                names.notifyDataSetChanged();
            }
        };
        final boolean[] scanning = {true};
        Runnable stop = () -> {
            if (!scanning[0])
                return;
            scanning[0] = false;
            try {
                sc.stopScan(cb);
            } catch (Exception e) {
                Log.w("Clavitone", "BLE stopScan", e);
            }
        };
        AlertDialog dlg = new AlertDialog.Builder(this)
            .setTitle("Bluetooth MIDI: searching\u2026")
            .setAdapter(names, (di, which) -> {
                stop.run();
                pair(found.get(which));
            })
            .setNegativeButton("Cancel", null)
            .create();
        dlg.setOnDismissListener(di -> stop.run());
        dlg.show();
        ScanFilter f = new ScanFilter.Builder().setServiceUuid(new ParcelUuid(BLE_MIDI)).build();
        ScanSettings st = new ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build();
        try {
            sc.startScan(Collections.singletonList(f), st, cb);
        } catch (SecurityException e) {
            say("Bluetooth MIDI needs the Bluetooth permission.");
            dlg.dismiss();
            return;
        }
        ui.postDelayed(() -> {                  // (a scan's battery: twenty seconds of it)
            stop.run();
            if (dlg.isShowing())
                dlg.setTitle(found.isEmpty() ? "Bluetooth MIDI: none found" : "Bluetooth MIDI");
        }, 20000);
    }

    private void pair(BluetoothDevice d) {
        midi.openBluetoothDevice(d, dev -> {
            if (dev == null) {
                say("Could not connect to it.");
                return;
            }
            hand(dev);
            say(nameOf(dev.getInfo()) + " connected: switch it on under MIDI IN.");
        }, ui);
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
