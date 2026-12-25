"""Stylus-only routes on private Old 3DS profiles."""
from tempfile import TemporaryDirectory

from azahar import PROFILE_DIR
from battle_touch import APP, CHECKS, capture
from full_art_flow import check_scripts
from story_fixture import write_story


def route(story, shots, taps):
    strokes = [':'.join(map(str, tap if len(tap) == 4 else (*tap, 28))) for tap in taps]
    folder, report = capture(APP, False, shots=shots, presses=[], taps=strokes, story=story)
    events = report['events']
    assert report['exited'] and not report['memory_faults'] and 'PGSD exit' in events
    assert not any('event blocked=' in e or 'story interrupted' in e for e in events)
    # The exit jingle and line belong to the accepted action, never to
    # a cancelled confirmation. The voice must finish before guest exit.
    lines=[e for e in events if e.startswith('PGSD menu voice=')]
    captions=[e for e in events if e.startswith('PGSD menu caption=')]
    assert len(lines)==len(captions) and lines and 'SYS_EXIT_' in lines[-1]
    assert sum('SYS_EXIT_' in e for e in lines)==1
    assert any('audio stream=35 bus=2 ' in e for e in events)
    assert report['frames'][str(shots['goodbye'])]['top']!=report['frames'][str(shots['quit'])]['top']
    lcd = {name: report['frames'][str(t)]['bottom'] for name, t in shots.items()}
    return folder / PROFILE_DIR, events, lcd


def menus():
    story = dict(challenge=True, search=False, wins=17, coins=849, hard=True, bar_drink=True)
    profile, events, lcd = route(story, dict(
        title=220, sound=405, overwrite=1030, cancelled=1140, battle=1930,
        paused=2150, volume=2240, resumed=2740, leave=2950, back=3040, quit=3350, goodbye=3700), [
        # Slide off New Game, then back without lifting. No action should fire.
        (30,160,130), (115,160,45,20), (135,34,110,20), (155,160,45,20),
        # Drag master, tap the three other channels, discard all changes.
        (250,160,136), (350,98,109,16), (366,121,109,36), (450,249,109),
        (550,121,129), (660,249,129), (780,255,194),
        # Decline overwrite, back out, reopen and continue round 18.
        (865,160,103), (960,160,144), (1070,160,180), (1200,160,196),
        (1350,160,103), (1450,160,96), (1570,160,115),
        # Pause, step down, reset, save master at 50%, resume.
        (2080,24,18), (2170,233,117), (2270,91,109), (2380,250,91),
        (2480,121,109), (2570,160,194), (2670,255,194),
        # Cancel then accept both return-to-title and exit.
        (2780,24,18), (2880,233,141), (2980,160,181), (3080,233,141),
        (3180,160,139), (3280,160,201), (3380,160,182), (3480,160,201), (3610,160,138)])
    assert lcd['overwrite'] != lcd['cancelled']
    assert len({lcd[k] for k in ('paused','volume','resumed','leave','quit')}) == 5
    assert [e for e in events if e.startswith('PGSD pause=')] == [
        'PGSD pause=1', 'PGSD pause=0', 'PGSD pause=1']
    for prefix in ('SYS_POSE_', 'SYS_SETTINGS_', 'SYS_EXIT_'):
        assert any(e.startswith('PGSD menu voice=/Game/Bacchus/Audio/Voice/' + prefix) for e in events)
    assert events.count('PGSD return title') == 1
    assert sum(e.startswith('PGSD challenge round=18 ') for e in events) == 1
    volumes = [e for e in events if e.startswith('PGSD volume')]
    assert volumes[0].startswith('PGSD volume master=0 ')
    assert volumes[-5:] == [
        'PGSD volume master=50 se=50 music=50 voice=50',
        'PGSD volume master=100 se=100 music=100 voice=100',
        'PGSD volume master=95 se=100 music=100 voice=100',
        'PGSD volume master=100 se=100 music=100 voice=100',
        'PGSD volume master=50 se=100 music=100 voice=100']
    with TemporaryDirectory(dir=CHECKS) as tmp:
        assert (profile/'challenge0.sav').read_bytes() == write_story(tmp, **story).read_bytes()
    assert not (profile/'challenge1.sav').exists()
    print('PASS: title, sliders, rollback, overwrite cancellation, pause and title exit')


def opening():
    _, events, lcd = route(dict(search=True), dict(
        title=100, movie=510, hall=2150, pause=2310, quit=2430, goodbye=2580), [
        (30,160,137), (200,160,45), (285,160,137), (640,160,137),
        (820,160,137), (1370,160,137), (1570,160,137), (1930,160,137),
        (2240,24,18), (2350,233,166), (2480,160,138)])
    check_scripts(events, 'CS_Title_NewGame', 'CS_EVENT_000_00')
    assert events.count('PGSD door start') == 1 and events.count('PGSD pause=1') == 1
    assert len(set(lcd[k] for k in ('title','movie','hall','pause','quit'))) == 5
    print('PASS: new game, opening movie, entry, pause and exit')


def dialogue():
    _, events, lcd = route(dict(search=True), dict(
        title=160, stool=990, talk=1290, choices=1620, overlay=1730, restored=1840,
        search=2230, pause=2370, quit=2480, goodbye=2870), [
        (30,160,130), (165,160,71), (285,160,115), (1090,160,196),
        (1540,160,112), (1660,24,18), (1770,255,194), (1960,160,112), (2120,160,112),
        (2280,24,18), (2410,233,166), (2520,160,181), (2630,233,166), (2770,160,138)])
    check_scripts(events, 'CS_Title_Continue', 'CS_Search_Continue', 'CS_Serach_ConfirmFinishSearch')
    assert lcd['choices'] not in (lcd['talk'], lcd['stool'], lcd['search'])
    assert lcd['choices'] == lcd['restored'] != lcd['overlay']
    assert lcd['pause'] != lcd['quit']
    assert sum(e.startswith('PGSD story search ') for e in events) == 2
    assert not any('CS_Battle_Start' in e for e in events)
    print('PASS: continue story, stool, dialogue, continue searching and pause exit')


if __name__ == '__main__':
    menus()
    opening()
    dialogue()
