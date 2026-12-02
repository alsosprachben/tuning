#!/usr/bin/env python3
"""IS THE ENGINE THE SAME ENGINE? A change that must not move a sample (a
struct's layout, the export's format) checked against the engine before it:
each side's output hashed, the hashes compared.

    python3 examples/engine_ident.py files EXPORT.nvx OUT.txt [--tree=TREE] [--against=REF.txt] [--stream] [MIDI ...]
    python3 examples/engine_ident.py live  EXPORT.nvx OUT.txt [--tree=TREE] [--against=REF.txt]
                                           [--programs=0,1,..|all] [--knobs] [--stops] [--rooms]
                                           [--register] [--tuner=NAME] [--gpu]

files: TREE's nvrender (this tree's by default) renders each MIDI file
(tests/live/midi's, by default) from the file export; the WAV's and the room
sidecar's hashes, or the word it refused with; --stream: nvrender's streaming
render (the apps' best quality), not its whole table's.
live: TREE's host library, in step (no device, --dry, --cpu, the register in
step, no governor): for each program a host of its own, a phrase (three keys
at three velocities, the pedal, the wheels), its samples' hash and peak; a
drum set (program 128 + its number); --knobs: then each of the part's VOICE
knobs moved a third of its travel, the sound built again, the phrase again;
--stops: each of an organ's first twelve stops pushed in (or drawn) alone,
the phrase each time; --rooms: the room switched (church, booth, dry,
grand_hall, hall), the phrase in each once it is the engine's room.
--register: with the free strings (the register, in step: a piano's
sympathetic strings), not without; --tuner=NAME: the rig at that tuner (the
free strings built again at it: the export's LREG structs). A run's items
are named for both, so one OUT.txt can hold several. --gpu: the GPU's
renderer (the apps' default) for every block (--gpu-min=1), not the CPU's --
where it repeats.
A QUIET MACHINE: a rebuild is given four seconds of blocks, and a loaded
machine overruns them -- the blocks' count, so the hash, then differs. Run
the two sides back to back and build nothing meanwhile. Some programs (the
tonewheels' rotary, the amplified guitars and basses) do not repeat run to
run in one engine: the reference is what two passes agree on.
OUT.txt: a line an item, as they come (a run killed is resumed: the items it
holds are not run again). --against: the items both hold compared; exit 1
if any differs or was not made.
A reference is the engine before the change: the same command in its tree
(--tree), from its own export."""
import ctypes
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# (each item under a memory cap of its own, where the machine has systemd's)
CAP = ['systemd-run', '--user', '--scope', '-q', '-p', 'MemoryMax=3G'] if shutil.which('systemd-run') else []


def load(path):
    out = {}
    if path and os.path.exists(path):
        for ln in open(path):
            if '\t' in ln:
                k, v = ln.rstrip('\n').split('\t', 1)
                out[k] = v
    return out


def compare(got, ref_path):
    ref = load(ref_path)
    both = sorted(set(got) & set(ref))
    diff = [k for k in both if got[k] != ref[k]]
    lack = sorted(set(ref) - set(got))
    for k in diff[:40]:
        print('  DIFFERS %s\n     here %s\n     ref  %s' % (k, got[k], ref[k]))
    for k in lack[:10]:
        print('  NOT MADE %s' % k)
    print('%d the same, %d differ, %d not made (of the reference\'s %d)' % (len(both) - len(diff), len(diff),
                                                                            len(lack), len(ref)))
    return 1 if diff or lack else 0


def sha(path):
    h = hashlib.sha1()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def files(nvx, out, tree, mids, tmp, more=()):
    done = load(out)
    exe = os.path.join(tree, 'nvrender')
    with open(out, 'a') as log:
        for m in mids:
            key = os.path.basename(m)
            if key in done:
                continue
            wav = os.path.join(tmp, 'ident.%d.wav' % os.getpid())     # (this run's own: two runs beside each other)
            for p in (wav, wav[:-4] + '.room.json'):
                if os.path.exists(p):
                    os.remove(p)
            r = subprocess.run(CAP + [exe, nvx, m, wav] + list(more),
                               capture_output=True, text=True, cwd=tmp)
            if r.returncode == 0 and os.path.exists(wav):
                rj = wav[:-4] + '.room.json'
                word = 'wav %s room %s' % (sha(wav), sha(rj) if os.path.exists(rj) else '-')
            else:
                last = (r.stderr.strip().splitlines() or [''])[-1][:120]
                word = 'exit %d %s' % (r.returncode, last)
            for p in glob.glob(wav[:-4] + '.*'):         # (the render, its sidecars)
                os.remove(p)
            done[key] = word
            log.write('%s\t%s\n' % (key, word))
            log.flush()
            print(key, word[:70], flush=True)
    return done


PHRASE = [(0.00, bytes([0x90, 48, 60])), (0.10, bytes([0x90, 60, 100])), (0.20, bytes([0xB0, 64, 127])),
          (0.30, bytes([0x90, 72, 120])), (0.40, bytes([0x80, 48, 0])), (0.45, bytes([0xB0, 1, 80])),
          (0.55, bytes([0xE0, 0, 80])), (0.65, bytes([0x80, 60, 0])), (0.70, bytes([0xE0, 0, 64])),
          (0.75, bytes([0xB0, 1, 0])), (0.80, bytes([0x80, 72, 0])), (0.90, bytes([0xB0, 64, 0])),
          (1.30, None)]
DRUM_PHRASE = [(0.05 * i, bytes([0x99, k, 70 + 10 * (i % 5)])) for i, k in enumerate(range(35, 60))] + [(1.6, None)]


def live_one(nvx, tree, prog, knobs, stops=False, rooms=False, register=False, tuner=''):
    """the item lines of one program, made in a process of its own (this one)"""
    import numpy as np
    sys.path.insert(0, tree)
    import native as N
    d = N.lib()
    vp, cp, ci = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    d.nv_host_open_args.restype = vp
    d.nv_host_open_args.argtypes = [ci, ctypes.POINTER(cp), cp, ci]
    for f, a in (("nv_host_start", [vp]), ("nv_host_block", [vp]), ("nv_host_rate", [vp]),
                 ("nv_host_render", [vp, vp, vp, ci]), ("nv_host_midi", [vp, ctypes.c_char_p, ci]),
                 ("nv_host_close", [vp])):
        getattr(d, f).argtypes = a
    d.nv_ui_watch_new.restype = vp
    d.nv_ui_call.restype = vp
    d.nv_ui_call.argtypes = [vp, vp, cp]
    d.nv_ui_free.argtypes = [vp]
    d.nv_host_set_room.argtypes = [vp, cp]
    d.nv_host_room.restype = cp
    d.nv_host_room.argtypes = [vp]
    drums = prog >= 128
    gpu = os.environ.get('IDENT_GPU') == '1'            # (--gpu: the GPU's renderer, not the CPU's)
    av = [b"nvlive", nvx.encode()] + ([b"--gpu-min=1"] if gpu else [b"--cpu"]) + [b"--no-pipeline"] + (
        [] if register else [b"--no-register"]) + [
        b"--reg-sync", b"--no-governor", b"--dry"] + ([b"--tuner=" + tuner.encode()] if tuner else [])
    tag = ('g' if gpu else '') + ('r' if register else '') + ('t' + tuner if tuner else '')
    tag = '.' + tag if tag else ''         # (an item's name: p000, p000.r, p000.rtgm2 ...)
    av += [b"--program=%d" % (prog - 128), b"--drums"] if drums else [b"--program=%d" % prog, b"--no-drums"]
    h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
    if not h:
        return [('p%03d%s' % (prog, tag), 'refused')]
    d.nv_host_start(h)
    w = d.nv_ui_watch_new()
    blk, sr = d.nv_host_block(h), d.nv_host_rate(h)
    L = np.zeros(blk, np.float32)
    R = np.zeros(blk, np.float32)

    def call(o):
        p = d.nv_ui_call(h, w, json.dumps(o).encode())
        r = json.loads(ctypes.string_at(p).decode())
        d.nv_ui_free(p)
        return r

    def blocks(n):
        out = []
        for _ in range(n):
            d.nv_host_render(h, L.ctypes.data, R.ctypes.data, blk)
            out.append(L.tobytes() + R.tobytes())
        return b''.join(out)

    def phrase():
        ev = DRUM_PHRASE if drums else PHRASE
        out, at = [], 0
        for t, msg in ev:
            n = int(round(t * sr / blk))
            if n > at:
                out.append(blocks(n - at))
                at = n
            if msg:
                d.nv_host_midi(h, msg, 3)
        b = b''.join(out)
        a = np.frombuffer(b, np.float32)
        return '%s peak %.6g' % (hashlib.sha1(b).hexdigest(), float(np.abs(a).max()) if len(a) else 0.0)

    WAIT = int(4.0 * sr / blk)          # (blocks a rebuild is given: the same count every run)

    def built():
        """the sound built again, blocks rendered meanwhile (the swap is made between two): then on
        to a whole number of WAITs, so the blocks' count is the same however long the build took"""
        n, t0 = 0, time.time()
        while time.time() - t0 < 180:
            blocks(1)
            n += 1
            if n >= 8 and not call({"call": "voicing", "row": 0})["voicing"]["building"]:
                break
            if n > 64:
                time.sleep(0.002)
        else:
            return False
        blocks(-n % WAIT)
        return True

    blocks(int(0.5 * sr / blk))
    items = [('p%03d%s' % (prog, tag), phrase())]
    if stops and not drums:
        blocks(int(1.0 * sr / blk))
        st = call({"call": "stops", "row": 0})["stops"]
        names, drawn = st.get("names") or [], [int(x) for x in st.get("drawn") or []]
        for j, nm in enumerate(names[:12]):
            d2 = list(drawn)
            d2[j] = 0 if d2[j] else 1
            call({"call": "stops_set", "row": 0, "drawn": d2})
            blocks(int(0.5 * sr / blk))
            items.append(('p%03d%s.stop.%s' % (prog, tag, nm), phrase()))
            blocks(int(1.0 * sr / blk))
            call({"call": "stops_set", "row": 0, "drawn": drawn})
            blocks(int(0.5 * sr / blk))
    if rooms:
        for room in (b"church", b"booth", b"dry", b"grand_hall", b"hall"):
            blocks(int(1.0 * sr / blk))
            d.nv_host_set_room(h, room)
            n, t0 = 0, time.time()
            while time.time() - t0 < 180:   # (until it is the engine's room: its patches built again, swapped in)
                blocks(1)
                n += 1
                if n >= 64 and d.nv_host_room(h) == room:
                    break
                if n % 4 == 0:
                    time.sleep(0.004)
            blocks(-n % (2 * WAIT))         # (...then on to the same count of blocks however long it took)
            blocks(int(1.0 * sr / blk))
            items.append(('p%03d%s.room.%s' % (prog, tag, room.decode()), phrase()))
    if knobs:
        blocks(int(1.0 * sr / blk))
        v = call({"call": "voicing", "row": 0})["voicing"]
        for k in v.get("knobs") or []:
            lo, hi, v0 = k["lo"], k["hi"], k["v"]
            if k.get("switch"):
                nv = 0.0 if v0 >= 0.5 else 1.0
            else:
                nv = v0 + (hi - lo) / 3.0 if v0 + (hi - lo) / 3.0 <= hi else v0 - (hi - lo) / 3.0
            call({"call": "voicing_set", "row": 0, "k": k["k"], "v": nv})
            ok = built()
            items.append(('p%03d%s.%s' % (prog, tag, k["name"]), phrase() if ok else 'never built'))
            blocks(int(1.0 * sr / blk))
            call({"call": "voicing_forget", "row": 0, "k": k["k"]})
            built()
    d.nv_host_close(h)
    return items


def live(nvx, out, tree, progs, knobs, stops=False, rooms=False, register=False, tuner=''):
    done = load(out)
    with open(out, 'a') as log:
        for p in progs:
            tag = ('g' if os.environ.get('IDENT_GPU') == '1' else '') + ('r' if register else '') + (
                't' + tuner if tuner else '')
            if 'p%03d%s' % (p, '.' + tag if tag else '') in done:
                continue
            r = subprocess.run(CAP + [sys.executable,
                                os.path.abspath(__file__), 'live-one', nvx, tree, str(p), '1' if knobs else '0',
                                      '1' if stops else '0', '1' if rooms else '0', '1' if register else '0', tuner],
                               capture_output=True, text=True)
            got = [ln[5:].split('\t', 1) for ln in r.stdout.splitlines() if ln.startswith('ITEM ')]
            if not got:
                got = [['p%03d%s' % (p, '.' + tag if tag else ''), 'died %d %s' % (r.returncode, (r.stderr.strip().splitlines() or [''])[-1][:100])]]
            for k, v in got:
                done[k] = v
                log.write('%s\t%s\n' % (k, v))
                print(k, v[:70], flush=True)
            log.flush()
    return done


def main(argv):
    opt = {a[2:].split('=', 1)[0]: (a.split('=', 1)[1] if '=' in a else True) for a in argv if a.startswith('--')}
    args = [a for a in argv if not a.startswith('--')]
    mode = args[0]
    if mode == 'live-one':
        for k, v in live_one(args[1], args[2], int(args[3]), args[4] == '1', len(args) > 5 and args[5] == '1',
                             len(args) > 6 and args[6] == '1', len(args) > 7 and args[7] == '1',
                             args[8] if len(args) > 8 else ''):
            print('ITEM %s\t%s' % (k, v), flush=True)
        return 0
    nvx, out = os.path.abspath(args[1]), os.path.abspath(args[2])
    tree = os.path.abspath(opt.get('tree', HERE))
    if opt.get('gpu'):
        os.environ['IDENT_GPU'] = '1'
    if mode == 'files':
        mids = [os.path.abspath(m) for m in args[3:]]
        if not mids:
            md = os.path.join(HERE, 'tests', 'live', 'midi')
            mids = sorted(os.path.join(md, f) for f in os.listdir(md) if f.endswith('.mid'))
        tmp = os.path.dirname(out)
        got = files(nvx, out, tree, mids, tmp, ['--stream'] if opt.get('stream') else [])
    else:
        ps = opt.get('programs', 'all')
        progs = list(range(128)) + [128, 128 + 8, 128 + 16, 128 + 24, 128 + 25, 128 + 32, 128 + 40, 128 + 48, 128 + 56] \
            if ps == 'all' else [int(x) for x in ps.split(',')]
        got = live(nvx, out, tree, progs, bool(opt.get('knobs')), bool(opt.get('stops')), bool(opt.get('rooms')),
                   bool(opt.get('register')), opt.get('tuner') or '')
    if opt.get('against'):
        return compare(got, opt['against'])
    print('%d item(s) in %s' % (len(got), out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
