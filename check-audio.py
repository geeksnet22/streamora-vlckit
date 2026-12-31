"""Play generated hardware/reference.py fixtures through an explicit local Mac framework."""
import argparse
from array import array
import cmath
import ctypes as c
import math
import os
from pathlib import Path
import tempfile
import time


def check_pulse(data, expected):
    # The reference track has an 83 ms pulse once per second. At least one
    # complete 40 ms block must contain the expected tone, even after seeking.
    channel = array('h', data)[::2]
    size = 1920
    blocks = [channel[n:n + size] for n in range(0, len(channel) - size + 1, size)]
    if len(channel) < 72000:
        raise RuntimeError(f'Only {len(channel)} stereo PCM frames received')
    loud = max(blocks, key=lambda b: sum(x*x for x in b))

    def level(hz):
        return 2 * abs(sum(x * cmath.exp(2j * math.pi * hz * n / 48000)
                           for n, x in enumerate(loud))) / size

    actual, other = level(expected), level(880 if expected == 440 else 440)
    print(f'frames={len(channel)} level@{expected}Hz={actual:.1f} alternate={other:.1f}', flush=True)
    if actual < 500 or actual < 5 * other:
        raise RuntimeError(f'Missing {expected} Hz pulse')


def check(framework, fixtures):
    vlc = c.CDLL(str(framework / 'VLCKit'))
    i, p, s, u, stamp = c.c_int, c.c_void_p, c.c_char_p, c.c_uint, c.c_int64

    def api(name, result, *args):
        function = getattr(vlc, 'libvlc_' + name)
        function.restype = result
        function.argtypes = args
        return function

    print('libVLC', api('get_version', s)().decode(), flush=True)
    options = [b'--intf=dummy', b'--aout=dummy', b'--vout=dummy', b'--ignore-config',
               b'--no-media-library', b'--quiet']
    instance = api('new', p, i, p)(len(options), (s * len(options))(*options))
    if not instance:
        raise RuntimeError('Cannot initialize VLC')
    block = c.CFUNCTYPE(None, p, p, u, stamp)
    now = api('media_player_get_time', stamp, p)
    stats = api('media_get_stats', i, p, p)
    selected = api('audio_get_track', i, p)

    @block
    def receive(_, samples, count, pts):
        if len(pcm) < 4 * 48000 * 4:
            pcm.extend(c.string_at(samples, count * 4))

    def observe():
        # VLC 3's public libvlc_media_stats_t starts with 8 int/float slots
        # preceding the displayed-picture counter and 10 preceding played.
        fields = (i * 32)()
        if not stats(media, fields):
            raise RuntimeError('Missing media counters')
        return fields[8], fields[7], fields[10]

    def await_time(target):
        timeout = time.monotonic() + 12
        while now(player) < target:
            if time.monotonic() > timeout:
                raise RuntimeError(f'{name} did not reach {target} ms')
            time.sleep(.05)

    try:
        for name, expected in [('baseline.mp4', 880), ('movie.mkv', 440), ('audio-probe.mkv', 440), ('uhd.mkv', 440)]:
            path = fixtures / name
            if path.is_symlink() or not path.is_file():
                raise FileNotFoundError(name)
            media = api('media_new_path', p, p, s)(instance, os.fsencode(path))
            if not media:
                raise RuntimeError('Could not open ' + name)
            player = api('media_player_new_from_media', p, p)(media)
            if not player:
                api('media_release', None, p)(media)
                raise RuntimeError('Could not create player')
            pcm = bytearray()
            try:
                api('audio_set_callbacks', None, p, block, p, p, p, p)(player, receive, None, None, None, None, None)
                api('audio_set_format', None, p, s, u, u)(player, b'S16N', 48000, 2)
                if api('media_player_play', i, p)(player):
                    raise RuntimeError('Playback failed')
                for position in [0, 40500]:
                    if position:
                        api('media_player_set_time', None, p, stamp)(player, position)
                        await_time(position + 300)
                        pcm.clear()
                    before = observe()
                    await_time(position + 3000)
                    after = observe()
                    track = selected(player)
                    print(name, position, 'track', track, 'rendered/decoded/played', before, after, flush=True)
                    if track < 0 or any(end <= start for start, end in zip(before, after)):
                        raise RuntimeError(f'{name} stalled or produced no audio')
                    check_pulse(bytes(pcm), expected)
            finally:
                api('media_player_stop', None, p)(player)
                api('media_player_release', None, p)(player)
                api('media_release', None, p)(media)
    finally:
        api('release', None, p)(instance)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('framework', type=Path)
    parser.add_argument('fixtures', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='streamora-pcm-') as home:
        os.environ.update(HOME=home, CFFIXED_USER_HOME=home)
        check(args.framework.resolve(), args.fixtures.resolve())
