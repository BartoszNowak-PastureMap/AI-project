#!/usr/bin/env python3
"""Narration: one WAV per beat, from the storyboard, in the chosen Piper voice.

  demo/.venv/bin/python demo/tts.py            # renders only beats whose text or voice settings changed
  demo/.venv/bin/python demo/tts.py --print    # show the spoken text for every beat, render nothing

Your own recording wins: put demo/voice/<beat_id>.wav (any sample rate, mono or stereo) and it is used as is.
Writes demo/work/audio/<beat_id>.wav and demo/work/audio/durations.json (seconds per beat).
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import wave

import imageio_ffmpeg
import yaml

from speech import speak

DEMO = os.path.dirname(os.path.abspath(__file__))
AUDIO = os.path.join(DEMO, 'work', 'audio')
VOICE_DIR = os.path.join(DEMO, 'voice')
RATE = 22050   # everything is resampled to this, mono 16-bit, so beats concatenate cleanly


class Missing(dict):
    def __missing__(self, key):
        raise KeyError(f'no figure called {{{key}}} in facts.json')


def load():
    with open(os.path.join(DEMO, 'storyboard.yaml'), encoding='utf-8') as f:
        sb = yaml.safe_load(f)
    with open(os.path.join(DEMO, 'work', 'facts.json'), encoding='utf-8') as f:
        facts = Missing(json.load(f))
    return sb, facts


def fill(obj, facts):
    """Format every string in the storyboard object with the facts."""
    if isinstance(obj, str):
        return obj.format_map(facts)
    if isinstance(obj, list):
        return [fill(x, facts) for x in obj]
    if isinstance(obj, dict):
        return {k: fill(v, facts) for k, v in obj.items()}
    return obj


def beats(sb, facts):
    for scene in sb['scenes']:
        for b in scene['beats']:
            caption = fill(b['text'], facts)
            yield scene, b, caption, fill(b.get('say'), facts) or speak(caption)


def duration(path):
    with wave.open(path) as w:
        return w.getnframes() / w.getframerate()


def convert(src, dst):
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-i', src, '-ac', '1',
                    '-ar', str(RATE), '-sample_fmt', 's16', dst], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--print', action='store_true')
    a = ap.parse_args()
    sb, facts = load()
    meta = sb['meta']
    items = list(beats(sb, facts))
    if a.print:
        for _, b, cap, said in items:
            print(f'{b["id"]:7} {said}')
        return

    from piper import PiperVoice, SynthesisConfig
    os.makedirs(AUDIO, exist_ok=True)
    cache_path = os.path.join(AUDIO, 'cache.json')
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
    voice = None
    durations, rendered, own = {}, 0, 0
    for _, b, cap, said in items:
        out = os.path.join(AUDIO, f'{b["id"]}.wav')
        mine = os.path.join(VOICE_DIR, f'{b["id"]}.wav')
        if os.path.exists(mine):
            key = 'own:' + hashlib.sha1(open(mine, 'rb').read()).hexdigest()
            if cache.get(b['id']) != key or not os.path.exists(out):
                convert(mine, out)
            own += 1
        else:
            key = hashlib.sha1(json.dumps([said, meta['voice'], meta['length_scale']]).encode()).hexdigest()
            if cache.get(b['id']) != key or not os.path.exists(out):
                if voice is None:
                    voice = PiperVoice.load(os.path.join(DEMO, 'models', f'{meta["voice"]}.onnx'))
                tmp = out + '.tmp.wav'
                with wave.open(tmp, 'wb') as w:
                    voice.synthesize_wav(said, w, syn_config=SynthesisConfig(length_scale=meta['length_scale']))
                if voice.config.sample_rate != RATE:
                    convert(tmp, out)
                    os.remove(tmp)
                else:
                    shutil.move(tmp, out)
                rendered += 1
        cache[b['id']] = key
        durations[b['id']] = round(duration(out), 3)
    json.dump(cache, open(cache_path, 'w'), indent=1)
    json.dump(durations, open(os.path.join(AUDIO, 'durations.json'), 'w'), indent=1)
    total = sum(durations.values()) + meta['gap'] * len(durations)
    print(f'{len(durations)} beats ({rendered} rendered, {own} your own recordings); '
          f'narration {total // 60:.0f}:{total % 60:04.1f} including gaps')


if __name__ == '__main__':
    sys.path.insert(0, DEMO)
    main()
