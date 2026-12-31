"""Generate four private, short local decoder fixtures for check-audio.py."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

DURATION = 48  # Allows the 40.5 s seek and a complete observation afterwards.
CASES = {
    'baseline.mp4': ('h264', 1920, 'yuv420p', ['aac']),
    'movie.mkv': ('h264', 1920, 'yuv420p', ['ac3']),
    'audio-probe.mkv': ('h264', 1920, 'yuv420p', ['truehd']),
    'uhd.mkv': ('hevc', 3840, 'yuv420p10le', ['eac3', 'aac']),
}


def pulse(hz):
    # Match the hardware reference signal. The alternate track has a distinct
    # frequency so silently selecting AAC instead of E-AC-3 fails the PCM test.
    source = rf'aevalsrc=0.09*sin(2*PI*{hz}*t)*lt(mod(t\,1)\,0.083333):s=48000:d={DURATION}'
    return ['-f', 'lavfi', '-i', source]


def verify(folder):
    for name, (codec, width, pixels, tracks) in CASES.items():
        result = json.loads(subprocess.check_output(
            ['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', name], cwd=folder))
        video, *audio = result['streams']
        if (video['codec_name'], video['width'], video['height'], video['pix_fmt']) != (
                codec, width, width * 9 // 16, pixels):
            raise ValueError(f'Unexpected video for {name}')
        if [(t['codec_name'], t['channels'], t['sample_rate']) for t in audio] != [
                (track, 2, '48000') for track in tracks]:
            raise ValueError(f'Unexpected audio for {name}')
        if abs(float(result['format']['duration']) - DURATION) > .2:
            raise ValueError(f'Unexpected duration for {name}')
        print(name, codec, width, pixels, *tracks)


def generate(folder):
    def encode(*args):
        subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-n', '-filter_threads', '1',
                        *args], cwd=folder, check=True)

    # Low frame rate and upscaled bars keep encode time small. This checks the
    # video dimensions, decoder and seek path, not sustained 4K frame rate.
    bars = ['-f', 'lavfi', '-i', f'testsrc2=s=320x180:r=6:d={DURATION}']
    limits = ['-threads:v', '2', '-g', '12', '-preset', 'ultrafast', '-crf', '32', '-ac', '2']
    encode(*bars, *pulse(880), '-vf', 'scale=1920:1080:flags=neighbor',
           '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-sc_threshold', '0', *limits,
           '-c:a', 'aac', '-movflags', '+faststart', 'baseline.mp4')
    for name in ('movie.mkv', 'audio-probe.mkv'):
        encode('-i', 'baseline.mp4', *pulse(440), '-map', '0:v', '-map', '1:a',
               '-c:v', 'copy', '-c:a', CASES[name][3][0], '-ac', '2', '-strict', '-2', name)
    encode(*bars, *pulse(440), *pulse(880), '-map', '0:v', '-map', '1:a', '-map', '2:a',
           '-vf', 'scale=3840:2160:flags=neighbor', '-pix_fmt', 'yuv420p10le', '-c:v', 'libx265',
           '-x265-params', 'log-level=error:pools=1:frame-threads=1:scenecut=0:open-gop=0',
           *limits, '-c:a:0', 'eac3', '-c:a:1', 'aac', '-disposition:a:0', 'default',
           '-disposition:a:1', '0', 'uhd.mkv')
    verify(folder)


def create(target):
    # Publish only complete sets and never replace an existing fixture folder.
    if os.path.lexists(target):
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=target.parent) as stage:
        generate(stage)
        target.mkdir(mode=0o700)
        for name in CASES:
            (Path(stage) / name).rename(target / name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', type=Path, help='New directory outside the checkout')
    create(parser.parse_args().target)
