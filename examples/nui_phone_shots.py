# THE PHONE LAYOUT'S SHOTS (NUI_LAYOUT=phone, a 16 Pro Max's 3x pixels and safe area): each card with
# the patch that fills it, its other pages; at the top, or (1) scrolled to its foot.
# usage: nui_phone_shots.py SCRATCH OUT 0|1 [shot,shot...]  (SCRATCH holds wt_panel/nvlive)
import os, subprocess, sys
sys.path.insert(0, os.path.join(sys.argv[1], 'wt_panel', 'examples'))
import nui_tour as T
S, out, foot = sys.argv[1], sys.argv[2], sys.argv[3] == '1'
only = sys.argv[4].split(',') if len(sys.argv) > 4 else None
os.makedirs(out, exist_ok=True)
nvx = os.environ.get('NVX') or os.path.expanduser('~/nvx/live.nvx')
ps = T.picks(nvx)
sess = os.path.join(out, 'session.json'); open(sess, 'w').write(('{"language": "%s"}' % os.environ['PHONE_LANG'] if os.environ.get('PHONE_LANG') else '{}') + '\n')
cw = (804 - 32) / 5
# (the menu's cards in order: the SYNTH card is the VOICE card's panel now, with no key of its own -- its shots open VOICE)
CARDS = ['parts', 'scenes', 'library', 'stops', 'builder', 'piano', 'voice', 'play', 'seq', 'amp', 'effects', 'matrix', 'channels', 'tuning', 'control', 'files', 'setup']
def card(c): i = CARDS.index('voice' if c == 'synth' else 'play' if c in ('keys', 'drums', 'kits') else c); return 'tap %.0f %.0f' % (14 + (i % 5) * (cw + 8) + cw / 2, 114 + (i // 5) * 64 + 28)
P2, P3 = [(580, 134), (740, 134)], [(495, 134), (625, 134), (755, 134)]
STATES = [  # (shot, patch, card, taps after opening)
    ('play_piano', dict(program=0, variation=0), 'play', []),
    ('synth_lead', dict(program=84, variation=0), 'synth', [(117, 132)]),
    ('synth_lead_p2', dict(program=84, variation=0), 'synth', [(211, 132)]),
    ('synth_lead_p3', dict(program=84, variation=0), 'synth', [(305, 132)]),
    ('synth_lead_p4', dict(program=84, variation=0), 'synth', [(371, 132)]),
    ('synth_lead_p5', dict(program=84, variation=0), 'synth', [(445, 132)]),
    ('synth_bass', dict(program=38, variation=0), 'synth', []),
    ('stops_drawbar', dict(program=16, variation=0), 'stops', [(120, 132)]),
    ('stops_drawbar_p2', dict(program=16, variation=0), 'stops', [(220, 132)]),
    ('stops_church', dict(program=19, variation=0), 'stops', [(130, 132)]),
    ('stops_church_p2', dict(program=19, variation=0), 'stops', [(245, 132)]),
    ('stops_church_p3', dict(program=19, variation=0), 'stops', [(345, 132)]),
    ('stops_harmonium', dict(program=20, variation=0), 'stops', []),
    ('amp_drawbar', dict(program=16, variation=0), 'amp', [(110, 132)]),
    ('amp_drawbar_p2', dict(program=16, variation=0), 'amp', [(190, 132)]),
    ('amp_drawbar_p3', dict(program=16, variation=0), 'amp', [(274, 132)]),
    ('amp_guitar', dict(program=27, variation=0), 'amp', [(114, 132)]),
    ('amp_guitar_p2', dict(program=27, variation=0), 'amp', [(190, 132)]),
    ('amp_guitar_p3', dict(program=27, variation=0), 'amp', [(270, 132)]),
    ('piano_piano', dict(program=0, variation=0), 'piano', [(122, 132)]),
    ('voice_piano', dict(program=0, variation=0), 'voice', []), ('voice_cp80', dict(program=2, variation=0), 'voice', []),
    ('voice_rhodes', dict(program=4, variation=0), 'voice', []), ('voice_fortepiano', dict(program=0, variation=40), 'voice', []), ('voice_wurli', dict(program=5, variation=0), 'voice', []),
    ('voice_lead', dict(program=84, variation=0), 'voice', []), ('voice_lead_default', dict(program=84, variation=0), 'voice', [(81, 132)]), ('voice_guitar', dict(program=27, variation=0), 'voice', []), ('voice_harpsichord', dict(program=6, variation=0), 'voice', []),
    ('voice_strings', dict(program=48, variation=0), 'voice', []), ('voice_brass', dict(program=61, variation=0), 'voice', []), ('voice_trumpet', dict(program=56, variation=0), 'voice', []), ('voice_trombone', dict(program=57, variation=0), 'voice', []), ('voice_sax', dict(program=65, variation=0), 'voice', []),
    ('piano_piano_p2', dict(program=0, variation=0), 'piano', [(214, 132)]), ('play_kit', dict(program=0, drums=True), 'play', []),
    ('play_user', dict(program=64, drums=True), 'play', []),
    ('play_kit_vel', dict(program=0, drums=True), 'play', [(682, 132)]),
    ('play_kit_key', dict(program=0, drums=True), 'play', ['press 74 214 200', (782, 132)]),
    ('play_user_key', dict(program=64, drums=True), 'play', ['press 74 240 200', (782, 132)]),
    ('play_piano_vel', dict(program=0, variation=0), 'play', [(440, 132)]),
    ('seq_kit', dict(program=0, drums=True), 'seq', []),
    ('seq_pick', dict(program=0, drums=True), 'seq', [(74, 361)]),
    ('seq_timing', dict(program=0, drums=True), 'seq', [(752, 175)]),
    ('seq_save', dict(program=0, drums=True), 'seq', [(745, 132)]),
    ('tuning', dict(program=0, variation=0), 'tuning', ['page 0']),
    ('tuning_key', dict(program=0, variation=0), 'tuning', ['page 1']),
    ('tuning_key_v', dict(program=0, variation=0), 'tuning', ['page 1', (80, 222), 'wait 6000']),
    ('tuning_bridge', dict(program=0, variation=0), 'tuning', ['page 2']),
    ('tuning_p2', dict(program=0, variation=0), 'tuning', ['page 3']),
    ('tuning_p3', dict(program=0, variation=0), 'tuning', ['page 4']),
    ('tuning_part', dict(program=0, variation=40), 'tuning', ['page 0', (411, 222)]),
    ('matrix', dict(program=0, variation=0), 'matrix', [(156, 132)]),
    ('setup_input', dict(program=0, variation=0), 'setup', ['page 0']),
    ('setup_module', dict(program=0, variation=0), 'setup', ['page 1']),
    ('setup_sound', dict(program=0, variation=0), 'setup', ['page 2']),
    ('setup_room', dict(program=0, variation=0), 'setup', ['page 3']),
    ('setup_device', dict(program=0, variation=0), 'setup', ['page 4']),     # (borrowed time in it: TIMING merged 2026-12-03)
    ('setup_voices', dict(program=0, variation=0), 'setup', ['page 4', 'drag 480 390 480 170 500', 'wait 300',
                                                             'drag 480 390 480 170 500', 'wait 300', 'drag 480 390 480 170 500']),
    # (THE ORGAN BUILDER: the organs to open; a copy of Audsley's opened, its stops; the Grand Viol's pipe and rank)
    # THE ORGAN BUILDER, layer by layer: on 19.40 browsing (a built-in pipe's values; NEW ORGAN's name);
    # then a new organ "Test" in the user bank -- a 32' trumpet pipe from Audsley's Trumpet, a rank of it,
    # Audsley's Pedal, the stop -- its pipe, rank, divisions, a division, the stop; TYPE open
    ('builder_browse', dict(program=19, variation=40), 'builder', ['page 0']),
    ('builder_pipe_builtin', dict(program=19, variation=40), 'builder', ['page 0', (414, 316)]),
    ('builder_name', dict(program=19, variation=40), 'builder', [(89, 182)]),
    ('builder_made', dict(program=19, variation=40), 'builder', ['call {"call":"organ_new","name":"Test","row":0}',
        'call {"call":"pipe_new","type":"trumpet","length":0.25,"from":"audsley:AudsleyTrumpetProperties"}',
        'call {"call":"rank_new","pipe":"my:p1"}', 'call {"call":"organ_division","add":"audsley:div6"}',
        'call {"call":"stop_add","rank":"my:r1","division":0}', 'wait 4000', 'tap 81 78', 'wait 300', card('parts'), 'wait 300', 'tap 81 78', 'wait 300', card('builder'), 'wait 500', 'page 3']),
    ('builder_pipe_mine', dict(pick=0x10000), 'builder', ['page 0', (414, 316)]),
    ('builder_rank_mine', dict(pick=0x10000), 'builder', ['page 1', (414, 316)]),
    ('builder_rank_builtin', dict(program=19, variation=40), 'builder', ['page 1', (414, 316)]),
    ('builder_kbd', dict(pick=0x10000), 'builder', ['call {"call":"division_new","from":"audsley:div0"}', 'tap 81 78', 'wait 300', card('parts'), 'wait 300', 'tap 81 78', 'wait 300', card('builder'), 'wait 500', 'page 2', (414, 292), (172, 323), (101, 336), 'wait 1500']),
    ('builder_rank_divs', dict(pick=0x10000), 'builder', ['page 1', (414, 316), (284, 251)]),
    ('builder_pick', dict(pick=0x10000), 'builder', ['page 0', (414, 316), (757, 324)]),
    ('builder_divisions', dict(pick=0x10000), 'builder', ['page 2']),
    ('builder_division', dict(pick=0x10000), 'builder', ['page 2', (414, 264)]),
    ('builder_stop', dict(pick=0x10000), 'builder', ['page 3', (414, 304)]),
    ('builder_find', dict(pick=0x10000), 'builder', ['page 0', (151, 266)]),
    # (MOST VOICES' ANY NUMBER: its sheet, the slider dragged, SET -- Ben's brother's slider, 2026-12-03;
    #  a tap's x is the screen's less the safe area's 62)
    ('setup_voices_sheet', dict(program=0, variation=0), 'setup', ['page 4', 'drag 480 390 480 170 500', 'wait 300', 'drag 480 390 480 170 500', 'wait 300', 'drag 480 390 480 170 500', 'wait 2000', (688, 374)]),
    ('setup_voices_drag', dict(program=0, variation=0), 'setup', ['page 4', 'drag 480 390 480 170 500', 'wait 300', 'drag 480 390 480 170 500', 'wait 300', 'drag 480 390 480 170 500', 'wait 2000', (688, 374), 'drag 60 274 238 274 500']),
    ('setup_voices_set', dict(program=0, variation=0), 'setup', ['page 4', 'drag 480 390 480 170 500', 'wait 300', 'drag 480 390 480 170 500', 'wait 300', 'drag 480 390 480 170 500', 'wait 2000', (688, 374), 'drag 60 274 238 274 500', 'wait 300', (736, 347)]),
    ('effects_type', dict(program=0, variation=0), 'effects', ['call {"call":"efx_send","kind":"t","a":4,"b":0}', 'page 0']),
    ('effects_knobs', dict(program=0, variation=0), 'effects', ['call {"call":"efx_send","kind":"t","a":4,"b":0}', 'page 1']),
    ('effects_knobs2', dict(program=0, variation=0), 'effects', ['call {"call":"efx_send","kind":"t","a":4,"b":0}', 'page 1', (780, 183)]),
    ('effects_rotary', dict(program=0, variation=0), 'effects', ['call {"call":"efx_send","kind":"t","a":3,"b":0}', 'page 1']),
    ('effects_reverb', dict(program=0, variation=0), 'effects', ['page 2']),
    ('effects_chorus', dict(program=0, variation=0), 'effects', ['page 3']),
    ('effects_delay', dict(program=0, variation=0), 'effects', ['page 4']),
    ('effects_eq', dict(program=0, variation=0), 'effects', ['page 5']),
    ('control_controls', dict(program=0, variation=0), 'control', ['call {"call":"control_add","key":1,"channel":-1}', 'call {"call":"control_add","key":64,"channel":-1}', 'call {"call":"control_add","key":11,"channel":-1}', 'call {"call":"control_add","key":7,"channel":-1}', 'call {"call":"control_add","key":10,"channel":-1}', 'call {"call":"control_add","key":74,"channel":-1}', 'call {"call":"control_add","key":71,"channel":-1}', 'page 0']),
    ('control_controls2', dict(program=0, variation=0), 'control', ['page 0', (738, 367)]),
    ('control_remove', dict(program=0, variation=0), 'control', ['page 0', (696, 262)]),
    ('control_add', dict(program=0, variation=0), 'control', ['page 0', (696, 262), (696, 214)]),
    ('control_routes', dict(program=0, variation=0), 'control', [(696, 214), 'page 1']),
    ('control_routes_brass', dict(program=56, variation=0), 'control', [(696, 214), 'page 1']),
    ('control_metronome', dict(program=0, variation=0), 'control', ['page 2']),
    ('files_choose', dict(program=0, variation=0), 'files', ['page 0']),
    ('files_play', dict(program=0, variation=0), 'files', ['page 1']),
    ('scenes', dict(program=0, variation=0), 'scenes', []),
    ('matrix_p2', dict(program=0, variation=0), 'matrix', [(276, 132)]),
    ('matrix_p3', dict(program=0, variation=0), 'matrix', [(384, 132)]),
    ('channels', dict(program=0, variation=0), 'channels', []),
    ('channels_whole', dict(program=0, variation=0), 'channels', [(300, 172)]),
    ('scenes_name', dict(program=0, variation=0), 'scenes', [(213, 356)]),
]
steps, shots = ['wait 3000'], []
for name, want, c, taps in STATES:
    if only and name not in only:
        continue
    n = name + ('_foot' if foot else '')
    shots.append(n)
    steps += ['call {"call":"part_pick","row":0,"pick":%d}' % T.pick_for(ps, want), 'wait 600', 'tap 81 78', 'wait 300', card(c), 'wait 500']
    for t in taps:                    # (a tap's place, or a step as it is: "page 3", a call)
        steps += (['tap %d %d' % t] if isinstance(t, tuple) else [t]) + ['wait 400']
    steps += ['wait 300', 'shot ' + os.path.join(out, n + '.ppm')]
steps += ['quit']
sc = os.path.join(out, 'script%d.txt' % foot); open(sc, 'w').write('\n'.join(steps) + '\n')
env = dict(os.environ, NUI_LAYOUT='phone', SDL_VIDEODRIVER='offscreen', NUI_SIZE=os.environ.get('SZ', '2868x1320'),
           NUI_SAFE=os.environ.get('SAFE', '186,0,2496,1257'),
           NUI_SCRIPT=sc, NUI_TEXT_AUDIT=os.path.join(out, 'audit%d.txt' % foot))
if foot: env['NUI_CARD_SCROLL'] = '1'
if os.path.exists(env['NUI_TEXT_AUDIT']): os.remove(env['NUI_TEXT_AUDIT'])   # (the app adds to it: a run's own faults only)
subprocess.run([os.path.join(S, 'wt_panel', 'nvlive'), nvx, '--session=' + sess, '--app-windowed', '--midi=/dev/null',
                '--device=null'] + os.environ.get('ARGS', '').split(), env=env, stdout=open(os.path.join(out, 'run%d.log' % foot), 'w'), stderr=subprocess.STDOUT, timeout=1200)
from PIL import Image
for n in shots:
    p = os.path.join(out, n + '.ppm')
    if os.path.exists(p):
        Image.open(p).resize((956, 440), Image.LANCZOS).save(os.path.join(out, n + '.png')); os.remove(p)
# pairs: top over foot, two across
