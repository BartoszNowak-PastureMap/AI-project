#!/usr/bin/env python3
"""Join the recorded scenes into the finished video, with captions and a review sheet.

  demo/.venv/bin/python demo/build.py           # demo/out/radar_demo.mp4 + radar_demo.srt + review sheets
  demo/.venv/bin/python demo/build.py --qa-only # only the review sheets (one frame per beat), for checking a scene

Inputs: demo/work/scenes/<id>/{video.mp4, audio.wav, timeline.json} from capture.py, in storyboard order.
Output: 1920x1080 H.264 (CRF 18) + AAC 192k, loudness -16 LUFS, captions as a separate .srt (upload it to Drive as
the caption track), and demo/out/qa/sheet_NN.png with every beat's frame and caption for review.
"""
import argparse
import array
import json
import os
import shutil
import subprocess
import sys
import wave

import imageio_ffmpeg
import yaml

DEMO = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(DEMO, 'work')
SCENES = os.path.join(WORK, 'scenes')
OUT = os.path.join(DEMO, 'out')
QA = os.path.join(OUT, 'qa')
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def run(*args, cwd=None):
    subprocess.run([FFMPEG, '-y', '-loglevel', 'error', *args], check=True, cwd=cwd)


def scenes_in_order(only_recorded=False):
    with open(os.path.join(DEMO, 'storyboard.yaml'), encoding='utf-8') as f:
        ids = [s['id'] for s in yaml.safe_load(f)['scenes']]
    found = [i for i in ids if os.path.exists(os.path.join(SCENES, i, 'timeline.json'))]
    missing = [i for i in ids if i not in found]
    if missing and not only_recorded:
        sys.exit(f'Not recorded yet: {missing}. Run capture.py first.')
    out = []
    for i in found:
        with open(os.path.join(SCENES, i, 'timeline.json'), encoding='utf-8') as f:
            out.append(json.load(f))
    return out


def ts(t):
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f'{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s - int(s)) * 1000)) % 1000:03d}'


def captions(scenes):
    """One cue per beat, at its start in the joined video. Long beats are split at a comma or full stop."""
    cues, offset = [], 0.0
    for sc in scenes:
        for b in sc['beats']:
            text, start, dur = b['text'], offset + b['start'], b['dur']
            parts = [text]
            if len(text) > 110:   # split on sentence or clause boundaries into chunks of about 80 characters
                parts, cur = [], ''
                for w in text.split(' '):
                    cur = f'{cur} {w}'.strip()
                    if len(cur) > 70 and w[-1:] in ',.:;' or len(cur) > 95:
                        parts.append(cur)
                        cur = ''
                if cur:
                    parts.append(cur)
            total = sum(len(p) for p in parts)
            t = start
            for p in parts:
                d = dur * len(p) / total
                cues.append((t, t + d, p))
                t += d
        offset += sc['duration']
    return cues


def qa_sheets(scenes, video):
    if os.path.exists(QA):
        shutil.rmtree(QA)
    os.makedirs(QA)
    shots, offset, n = [], 0.0, 0
    for sc in scenes:
        src = video or os.path.join(SCENES, sc['id'], 'video.mp4')
        base = offset if video else 0.0
        for b in sc['beats']:
            t = base + b['start'] + min(b['dur'] * 0.75, b['dur'] - 0.2)
            n += 1
            label = os.path.join(QA, f'beat_{n:03d}.txt')
            with open(label, 'w', encoding='utf-8') as f:
                f.write(f"{b['id']}  {b['text'][:150]}")
            run('-ss', f'{t:.2f}', '-i', src, '-frames:v', '1', '-vf',
                f"scale=960:540,pad=960:600:0:0:color=white,drawtext=textfile={label}:expansion=none"
                f":x=10:y=548:fontsize=15:fontcolor=black", os.path.join(QA, f'beat_{n:03d}.png'))
            shots.append(b['id'])
        offset += sc['duration']
    run('-framerate', '1', '-i', 'beat_%03d.png', '-vf', 'tile=2x3:padding=8:color=gray', 'sheet_%02d.png', cwd=QA)
    for f in os.listdir(QA):
        if f.startswith('beat_'):
            os.remove(os.path.join(QA, f))
    return len(shots)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--qa-only', action='store_true')
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    scenes = scenes_in_order(only_recorded=a.qa_only)
    if a.qa_only:
        n = qa_sheets(scenes, None)
        print(f'{n} review frames in {QA}')
        return

    with open(os.path.join(WORK, 'concat.txt'), 'w') as f:
        for sc in scenes:
            f.write(f"file '{os.path.join(SCENES, sc['id'], 'video.mp4')}'\n")
    # Scene clips are 4:4:4 straight from the JPEG frames; the finished file is re-encoded as standard 4:2:0 High
    # profile, the only H.264 flavour Drive's player, QuickTime and browsers all play.
    run('-f', 'concat', '-safe', '0', '-i', os.path.join(WORK, 'concat.txt'),
        '-vf', 'scale=in_range=full:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'slow', '-crf', '18',
        '-profile:v', 'high', '-level', '4.1', '-color_range', 'tv', '-r', '30', os.path.join(WORK, 'video_all.mp4'))

    joined = array.array('h')
    rate = None
    for sc in scenes:
        with wave.open(os.path.join(SCENES, sc['id'], 'audio.wav')) as w:
            rate = w.getframerate()
            a_ = array.array('h', w.readframes(w.getnframes()))
        want = int(round(sc['duration'] * rate))   # keep audio exactly as long as its scene's video
        a_ = a_[:want] + array.array('h', bytes(2 * max(0, want - len(a_))))
        joined.extend(a_)
    with wave.open(os.path.join(WORK, 'audio_all.wav'), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(joined.tobytes())

    # Loudness in two passes: measure, then apply one linear gain to reach -16 LUFS (speech with pauses comes out
    # quieter than the target in a single pass).
    probe = subprocess.run([FFMPEG, '-hide_banner', '-i', os.path.join(WORK, 'audio_all.wav'), '-af',
                            'loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json', '-f', 'null', '-'],
                           capture_output=True, text=True, check=True).stderr
    m = json.loads(probe[probe.rindex('{'):probe.rindex('}') + 1])
    norm = (f"loudnorm=I=-16:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}"
            f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    final = os.path.join(OUT, 'radar_demo.mp4')
    run('-i', os.path.join(WORK, 'video_all.mp4'), '-i', os.path.join(WORK, 'audio_all.wav'),
        '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-af', f'{norm},aresample=48000',
        '-c:a', 'aac', '-b:a', '192k', '-ac', '2', '-movflags', '+faststart', '-shortest', final)

    cues = captions(scenes)
    with open(os.path.join(OUT, 'radar_demo.srt'), 'w', encoding='utf-8') as f:
        for i, (s, e, text) in enumerate(cues, 1):
            f.write(f'{i}\n{ts(s)} --> {ts(e)}\n{text}\n\n')
    n = qa_sheets(scenes, final)
    total = sum(sc['duration'] for sc in scenes)
    print(f'{final}\n  {int(total // 60)}:{total % 60:04.1f} · {len(scenes)} scenes · {len(cues)} caption cues · '
          f'{n} review frames in {QA}')
    over = [o for sc in scenes for o in sc.get('overruns', [])]
    if over:
        print('  beats whose actions ran past their narration (a short pause follows): ' + ', '.join(over))


if __name__ == '__main__':
    main()
