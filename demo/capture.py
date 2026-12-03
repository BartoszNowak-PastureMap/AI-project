#!/usr/bin/env python3
"""Record the demo, scene by scene, from the real app (demo copy) in headless Chromium.

  demo/.venv/bin/python demo/capture.py              # every scene
  demo/.venv/bin/python demo/capture.py s3 s4        # only these scenes (the rest keep their last recording)

Needs: demo/prepare.py run, the three demo servers up (serve_demo.py, --real-date, --example), facts.py and tts.py
run. For each scene it writes demo/work/scenes/<id>/: video.mp4 (1920x1080, 30 fps, no sound), audio.wav (the
beats placed where they were spoken) and timeline.json (beat start times, for captions).

How sync works: the narration exists before recording, so each beat's length is known. A beat starts, its actions
run (cursor, clicks, highlights...), and the next beat starts only when this beat's narration has finished. Audio is
then placed at the recorded beat start times, so picture and voice cannot drift.
"""
import argparse
import array
import asyncio
import base64
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import wave

import imageio_ffmpeg
from playwright.async_api import async_playwright

DEMO = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, DEMO)
from tts import AUDIO, RATE, fill, load  # noqa: E402

WORK = os.path.join(DEMO, 'work')
SCENES = os.path.join(WORK, 'scenes')
CARDS_OUT = os.path.join(WORK, 'cards')
OVERLAY = os.path.join(DEMO, 'overlay.js')
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
MAIN, STALE, EXAMPLE = 8060, 8061, 8062
VIEW = {'width': 1920, 'height': 1080}


def url(path, port=MAIN):
    return f'http://127.0.0.1:{port}{path}'


def render_cards(facts):
    with open(os.path.join(DEMO, 'cards', 'cards.html'), encoding='utf-8') as f:
        html = f.read()
    missing = sorted(set(re.findall(r'\[\[(\w+)\]\]', html)) - set(facts))
    if missing:
        sys.exit(f'cards.html uses figures that facts.json lacks: {missing}')
    html = re.sub(r'\[\[(\w+)\]\]', lambda m: facts[m.group(1)], html)
    os.makedirs(CARDS_OUT, exist_ok=True)
    with open(os.path.join(CARDS_OUT, 'cards.html'), 'w', encoding='utf-8') as f:
        f.write(html)


class Failed(Exception):
    pass


class Recorder:
    def __init__(self, page, cdp, sb, facts, durations, outdir):
        self.page, self.cdp, self.sb, self.facts, self.durations = page, cdp, sb, facts, durations
        self.meta, self.panels = sb['meta'], sb.get('panels', {})
        self.outdir = outdir
        self.frames = []
        self.cursor = (1480, 780)
        self.fact = None
        self.recording = False
        os.makedirs(os.path.join(outdir, 'frames'), exist_ok=True)

    # ------------------------------------------------------------------ frames
    def on_frame(self, ev):
        if self.recording:
            name = f'f{len(self.frames):06d}.jpg'
            with open(os.path.join(self.outdir, 'frames', name), 'wb') as f:
                f.write(base64.b64decode(ev['data']))
            self.frames.append((time.monotonic(), name))
        asyncio.ensure_future(self.cdp.send('Page.screencastFrameAck', {'sessionId': ev['sessionId']}))

    async def start_screencast(self):
        try:
            await self.cdp.send('Page.startScreencast', {'format': 'jpeg', 'quality': 92, 'maxWidth': 1920,
                                                         'maxHeight': 1080, 'everyNthFrame': 1})
        except Exception as e:   # still running after a same-process navigation: nothing to do
            if 'already active' not in str(e):
                raise

    # ------------------------------------------------------------------ page helpers
    def on_cards(self):
        return '/demo/cards.html' in self.page.url

    async def after_nav(self):
        await self.page.evaluate('document.fonts.ready.then(() => true)')
        if self.on_cards():
            await self.page.evaluate('__demo.cursorHide()')
        else:
            await self.page.evaluate('([x, y]) => __demo.cursorTo(x, y, 0)', list(self.cursor))
            if self.fact:
                await self.page.evaluate('([t, s, p]) => __demo.fact(t, s, p)',
                                         [self.fact.get('text'), self.fact.get('sub'), self.fact.get('pos')])
        if self.recording:
            await self.start_screencast()   # survives most navigations; restarting is harmless

    async def goto(self, path, port=MAIN):
        await self.page.goto(url(path, port), wait_until='networkidle')
        await self.after_nav()

    async def glide(self, x, y):
        d = math.hypot(x - self.cursor[0], y - self.cursor[1])
        ms = int(min(900, max(320, 260 + d * 0.42)))
        await self.page.evaluate('([x, y, ms]) => __demo.cursorTo(x, y, ms)', [x, y, ms])
        self.cursor = (x, y)

    async def rect(self, sel):
        loc = self.page.locator(sel)
        n = await loc.count()
        boxes = [b for i in range(min(n, 60)) if (b := await loc.nth(i).bounding_box())]
        if not boxes:
            raise Failed(f'"{sel}" matches nothing visible')
        x0 = max(min(b['x'] for b in boxes), 4)
        y0 = max(min(b['y'] for b in boxes), 4)
        x1 = min(max(b['x'] + b['width'] for b in boxes), VIEW['width'] - 4)
        y1 = min(max(b['y'] + b['height'] for b in boxes), VIEW['height'] - 4)
        return {'x': x0, 'y': y0, 'width': x1 - x0, 'height': y1 - y0}

    async def center(self, sel):
        loc = self.page.locator(sel).first
        if await loc.count() == 0:
            raise Failed(f'"{sel}" matches nothing')
        await loc.scroll_into_view_if_needed()
        b = await loc.bounding_box()
        return loc, b['x'] + b['width'] / 2, b['y'] + b['height'] / 2

    async def click(self, sel):
        loc, x, y = await self.center(sel)
        await self.glide(x, y)
        await self.page.evaluate('([x, y]) => __demo.ripple(x, y)', [x, y])
        await asyncio.sleep(0.12)
        if await loc.evaluate('e => e.tagName') == 'A':
            async with self.page.expect_navigation(wait_until='networkidle'):
                await loc.click()
            await self.after_nav()
        else:
            await loc.click()
            await asyncio.sleep(0.15)
            await self.page.evaluate('__demo.raise()')

    async def type_into(self, sel, text, enter=False):
        loc, x, y = await self.center(sel)
        await self.glide(x, y)
        await self.page.evaluate('([x, y]) => __demo.ripple(x, y)', [x, y])
        await loc.click()
        await loc.press_sequentially(text, delay=60)
        if enter:
            await asyncio.sleep(0.25)
            async with self.page.expect_navigation(wait_until='networkidle'):
                await loc.press('Enter')
            await self.after_nav()

    # ------------------------------------------------------------------ actions
    async def act(self, k, v, start, dur):
        p = self.page
        if k == 'at':
            await asyncio.sleep(max(0.0, start + v * dur - time.monotonic()))
        elif k == 'wait':
            await asyncio.sleep(v)
        elif k == 'go':
            v = v if isinstance(v, dict) else {'path': v}
            await self.goto(v['path'], v.get('port', MAIN))
        elif k == 'card':
            if self.on_cards():
                await p.evaluate('id => show(id)', v)
            else:
                await self.goto(f'/demo/cards.html#{v}')
        elif k == 'step':
            await p.evaluate('n => cardStep(n)', v)
        elif k == 'click':
            await self.click(v)
        elif k == 'move':
            _, x, y = await self.center(v)
            await self.glide(x, y)
        elif k in ('hl', 'hl_add'):
            v = v if isinstance(v, dict) else {'sel': v}
            r = await self.rect(v['sel'])
            await p.evaluate('([r, o]) => __demo.highlight(r, o)',
                             [r, {'label': v.get('label'), 'spot': v.get('spot', False), 'add': k == 'hl_add'}])
        elif k == 'unhl':
            await p.evaluate('__demo.clear()')
        elif k == 'scroll':
            v = v if isinstance(v, dict) else {'sel': v}
            loc = p.locator(v['sel']).first
            if await loc.count() == 0:
                raise Failed(f'"{v["sel"]}" matches nothing')
            await p.evaluate('__demo.clear()')
            await loc.evaluate('(e, b) => e.scrollIntoView({behavior: "smooth", block: b})', v.get('block', 'center'))
            await asyncio.sleep(0.1)
            await p.evaluate('__demo.scrollSettled(2500)')
        elif k == 'fact':
            self.fact = None if v is None else (v if isinstance(v, dict) else {'text': v})
            f = self.fact or {}
            await p.evaluate('([t, s, q]) => __demo.fact(t, s, q)', [f.get('text'), f.get('sub'), f.get('pos')])
        elif k == 'chapter':
            await p.evaluate('([n, t]) => __demo.chapter(n, t)', v)
        elif k == 'panel':
            html = None if v is None else self.panels[v]
            await p.evaluate('h => __demo.panel(h)', html)
            if html:
                await p.evaluate('__demo.panelStep(0)')
        elif k == 'panel_step':
            await p.evaluate('n => __demo.panelStep(n)', v)
        elif k == 'filter':
            await self.type_into('#wl-filter', v)
        elif k == 'search':
            await self.type_into('#global-search', v, enter=True)
        elif k == 'close':
            await p.evaluate('__demo.clear()')
            await p.keyboard.press('Escape')
            await asyncio.sleep(0.3)
        elif k == 'profile':
            shutil.copyfile(os.path.join(WORK, f'profile_{v}.json'), os.path.join(WORK, 'profile.json'))
        else:
            raise Failed(f'unknown action {k}')

    # ------------------------------------------------------------------ scene
    async def record(self, scene):
        meta = self.meta
        beats = scene['beats']
        first = list(beats[0].get('do', []))
        # Open the scene's first page before recording, so the scene starts on a rendered page.
        pre = []
        while first and next(iter(first[0])) in ('go', 'card', 'profile'):
            pre.append(first.pop(0))
        for a in pre:
            (k, v), = a.items()
            await self.act(k, v, time.monotonic(), 0)

        t0 = time.monotonic()
        shot = await self.page.screenshot(type='jpeg', quality=92)
        with open(os.path.join(self.outdir, 'frames', 'f000000.jpg'), 'wb') as f:
            f.write(shot)
        self.frames.append((t0, 'f000000.jpg'))
        self.recording = True
        await self.start_screencast()
        await asyncio.sleep(meta['lead_in'])

        timeline, overruns = [], []
        for i, b in enumerate(beats):
            start = time.monotonic()
            dur = self.durations[b['id']]
            timeline.append({'id': b['id'], 'start': round(start - t0, 3), 'dur': dur,
                             'text': fill(b['text'], self.facts)})
            for a in (first if i == 0 else b.get('do', [])):
                (k, v), = a.items()
                try:
                    await self.act(k, v, start, dur)
                except Failed as e:
                    raise Failed(f'{b["id"]}: {k}: {e}') from None
            target = start + dur + meta['gap'] + b.get('hold', 0)
            late = time.monotonic() - target
            if late > 0.05:
                overruns.append(f'{b["id"]} +{late:.1f}s')
            await asyncio.sleep(max(0.0, target - time.monotonic()))
        await asyncio.sleep(meta['tail'])
        t_end = time.monotonic()
        self.recording = False
        await self.cdp.send('Page.stopScreencast')
        return t0, t_end, timeline, overruns


def encode_video(outdir, frames, t0, t_end, fade_in, fade_out='white'):
    total = t_end - t0
    lines = ['ffconcat version 1.0']
    for i, (t, name) in enumerate(frames):
        nxt = frames[i + 1][0] if i + 1 < len(frames) else t_end
        lines += [f'file frames/{name}', f'duration {max(nxt - t, 0.0005):.4f}']
    lines.append(f'file frames/{frames[-1][1]}')
    with open(os.path.join(outdir, 'frames.txt'), 'w') as f:
        f.write('\n'.join(lines) + '\n')
    fade = (f'fade=t=in:st=0:d=0.4:color={fade_in},'
            f'fade=t=out:st={total - (1.2 if fade_out == "black" else 0.4):.3f}:d={1.2 if fade_out == "black" else 0.4}:color={fade_out}')
    subprocess.run([FFMPEG, '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', 'frames.txt',
                    '-vf', f'fps=30,scale=1920:1080:flags=lanczos,format=yuv420p,{fade}', '-t', f'{total:.3f}',
                    '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-r', '30', 'video.mp4'],
                   check=True, cwd=outdir)
    return total


def build_audio(outdir, timeline, total):
    buf = array.array('h', bytes(2 * int(math.ceil(total * RATE))))
    for b in timeline:
        with wave.open(os.path.join(AUDIO, f'{b["id"]}.wav')) as w:
            a = array.array('h', w.readframes(w.getnframes()))
        off = int(b['start'] * RATE)
        end = min(off + len(a), len(buf))
        buf[off:end] = a[:end - off]
    with wave.open(os.path.join(outdir, 'audio.wav'), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(buf.tobytes())


async def capture(scene_ids, keep_frames):
    sb, facts = load()
    sb['panels'] = fill(sb.get('panels', {}), facts)
    for s in sb['scenes']:   # on-screen strings in actions (fact banners, labels, chapters) carry figures too
        for b in s['beats']:
            if 'do' in b:
                b['do'] = fill(b['do'], facts)
    with open(os.path.join(AUDIO, 'durations.json')) as f:
        durations = json.load(f)
    missing = [b['id'] for s in sb['scenes'] for b in s['beats'] if b['id'] not in durations]
    if missing:
        sys.exit(f'No narration for {missing}: run tts.py first.')
    render_cards(facts)
    scenes = [s for s in sb['scenes'] if not scene_ids or s['id'] in scene_ids]
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        # Background for the title card: the real worklist, blurred by the card's CSS.
        ctx = await browser.new_context(viewport=VIEW, color_scheme='light')
        await ctx.add_init_script(path=OVERLAY)
        page = await ctx.new_page()
        shutil.copyfile(os.path.join(WORK, 'profile_priya.json'), os.path.join(WORK, 'profile.json'))
        await page.goto(url('/collections'), wait_until='networkidle')
        await page.evaluate('document.fonts.ready.then(() => true)')
        await page.screenshot(path=os.path.join(CARDS_OUT, 'bg_collections.png'))
        await ctx.close()

        for scene in scenes:
            outdir = os.path.join(SCENES, scene['id'])
            if os.path.exists(outdir):
                shutil.rmtree(outdir)
            os.makedirs(outdir)
            shutil.copyfile(os.path.join(WORK, 'profile_priya.json'), os.path.join(WORK, 'profile.json'))
            ctx = await browser.new_context(viewport=VIEW, color_scheme='light')
            await ctx.add_init_script(path=OVERLAY)
            page = await ctx.new_page()
            for port in (MAIN, STALE, EXAMPLE):   # warm each origin's cache (font, CSS) so nothing flashes
                await page.goto(url('/demo/cards.html#parked', port), wait_until='networkidle')
            cdp = await ctx.new_cdp_session(page)
            rec = Recorder(page, cdp, sb, facts, durations, outdir)
            cdp.on('Page.screencastFrame', rec.on_frame)
            t = time.monotonic()
            try:
                t0, t_end, timeline, overruns = await rec.record(scene)
            except Failed as e:
                await ctx.close()
                sys.exit(f'Scene {scene["id"]} stopped: {e}')
            await ctx.close()
            total = encode_video(outdir, rec.frames, t0, t_end, scene.get('fade_in', 'white'), scene.get('fade_out', 'white'))
            build_audio(outdir, timeline, total)
            with open(os.path.join(outdir, 'timeline.json'), 'w') as f:
                json.dump({'id': scene['id'], 'title': scene['title'], 'duration': round(total, 3),
                           'beats': timeline, 'overruns': overruns}, f, indent=1)
            if not keep_frames:
                shutil.rmtree(os.path.join(outdir, 'frames'))
            print(f'{scene["id"]:3} {total:6.1f}s  {len(rec.frames):5} frames  '
                  f'(recorded in {time.monotonic() - t:.0f}s){"  overruns: " + ", ".join(overruns) if overruns else ""}',
                  flush=True)
        await browser.close()
    shutil.copyfile(os.path.join(WORK, 'profile_priya.json'), os.path.join(WORK, 'profile.json'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('scenes', nargs='*')
    ap.add_argument('--keep-frames', action='store_true')
    a = ap.parse_args()
    asyncio.run(capture(a.scenes, a.keep_frames))


if __name__ == '__main__':
    main()
