"""Export the bound transform and ShuffleBrightness tracks in LS_GlassShuffle."""
import json
import sys
from pathlib import Path


def generate(root):
    folder = root / 'properties'
    index = json.loads((folder / 'index.json').read_bytes())
    entry, = [v for k, v in index.items() if k.endswith('/LS_GlassShuffle.uasset')]
    exports = json.loads((folder / entry['file']).read_bytes())

    def resolve(ref):
        return exports[int(ref['ObjectPath'].rsplit('.', 1)[1])]

    scene, = [o['Properties'] for o in exports if o['Type'] == 'MovieScene']
    rate = scene['TickResolution']
    span = scene['PlaybackRange']['Value']
    ticks = span['UpperBound']['Value']['Value']
    assert rate.get('Denominator', 1) == 1 and rate['Numerator'] % 1000 == 0
    assert span['LowerBound']['Value']['Value'] == 0
    per_ms = rate['Numerator'] // 1000
    ids = {o['Name']: o['Guid'] for o in scene['Possessables']}
    bindings = {o['ObjectGuid']: [resolve(t) for t in o['Tracks']] for o in scene['ObjectBindings']}

    def section(actor, kind):
        track, = [t for t in bindings[ids[actor]] if t['Type'] == kind]
        props = track['Properties']
        if kind == 'MovieSceneDoubleTrack':
            assert props['PropertyBinding']['PropertyName'] == 'ShuffleBrightness'
        ref, = props['ConstraintSections' if kind == 'MovieScene3DAttachTrack' else 'Sections']
        return resolve(ref)['Properties']

    keys, curves = [], []

    def channel(curve, origin=0.0, scale=1.0):
        first = len(keys)
        assert len(curve['Times']) == len(curve['Values']) > 0
        for time, key in zip(curve['Times'], curve['Values']):
            tangent = key['Tangent']
            assert key['InterpMode'] == 2 and tangent['TangentWeightMode'] == 0
            assert first == len(keys) or keys[-1][0] < time['Value']
            keys.append((time['Value'], (key['Value'] - origin) * scale,
                         tangent['ArriveTangent'] * scale, tangent['LeaveTangent'] * scale))
        curves.append((first, len(keys) - first))

    # Parent Actor0 and the three exported sprite roots share the same origin.
    # Store deltas from the resting sockets, UE XYZ cm -> renderer XZY metres.
    brightness = None
    for actor in ('BP_Glass_L', 'BP_Glass_C', 'BP_Glass_R'):
        motion = section(actor, 'MovieScene3DTransformTrack')
        assert section(actor, 'MovieScene3DAttachTrack')['ConstraintBindingID']['Guid'] == ids['Actor0']
        x = motion['Translation']
        assert x['Values'][0]['Value'] == x['Values'][-1]['Value']
        channel(x, x['Values'][0]['Value'], .01)
        channel(motion['Translation[2]'], scale=.01)
        channel(motion['Translation[1]'], scale=.01)
        fade = section(actor, 'MovieSceneDoubleTrack')['DoubleCurve']
        assert brightness is None or brightness == fade
        brightness = fade
    channel(brightness)
    lines = [
        f'enum {{ SHUFFLE_TICKS={ticks}, SHUFFLE_PER_MS={per_ms} }};',
        'static const struct { unsigned first,count; } shuffle_tracks[]={',
        *(f'    {{{first},{count}}},' for first, count in curves),
        '};',
        'static const ShuffleKey shuffle_keys[]={',
        *(f'    {{{t},{v:.9e}f,{a:.9e}f,{b:.9e}f}},' for t, v, a, b in keys),
        '};'
    ]
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    Path(sys.argv[2]).write_text(generate(Path(sys.argv[1])), encoding='ascii')
