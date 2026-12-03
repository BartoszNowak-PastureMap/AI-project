// Injected into every page while recording (Playwright init script). Adds a presentation layer on top of the app:
// a cursor, click ripples, highlight boxes, a key-fact banner, chapter banners and overlay panels. Nothing here
// changes the app; the layer exists only in the recording browser.
(() => {
  if (window.__demo) return;
  const ZOOM = location.pathname.startsWith('/demo/') ? 1 : 1.25;   // app pages are zoomed for legible video
  const W = 1920, H = 1080;

  const css = `
  @font-face { font-family: "Inter"; src: url("/demo/assets/InterVariable.woff2") format("woff2"); font-weight: 100 900; }
  #demo-layer { position: fixed; left: 0; top: 0; width: ${W}px; height: ${H}px; margin: 0; padding: 0; border: 0;
    background: transparent; overflow: visible; pointer-events: none; zoom: ${1 / ZOOM}; inset: auto;
    font-family: "Inter", system-ui, sans-serif; color: #111827; }
  #demo-layer * { box-sizing: border-box; }
  .dm-cursor { position: absolute; left: 0; top: 0; width: 34px; height: 34px; z-index: 50; opacity: 0;
    transition-property: transform, opacity; transition-timing-function: cubic-bezier(.45,.05,.25,1);
    filter: drop-shadow(0 2px 3px rgba(0,0,0,.35)); }
  .dm-ripple { position: absolute; width: 18px; height: 18px; margin: -9px 0 0 -9px; border-radius: 50%;
    border: 3px solid #4f46e5; animation: dmrip .55s ease-out forwards; z-index: 49; }
  @keyframes dmrip { from { transform: scale(.4); opacity: .9 } to { transform: scale(3.2); opacity: 0 } }
  .dm-hl { position: absolute; border: 3px solid #f59e0b; border-radius: 12px; background: rgba(245,158,11,.07);
    box-shadow: 0 0 0 4px rgba(245,158,11,.22), 0 10px 30px rgba(245,158,11,.18); opacity: 0;
    transition: opacity .35s ease, box-shadow .35s ease; z-index: 20; }
  .dm-hl.on { opacity: 1 }
  .dm-hl.spot { box-shadow: 0 0 0 4px rgba(245,158,11,.25), 0 0 0 4000px rgba(17,24,39,.42); }
  .dm-label { position: absolute; white-space: nowrap; background: #111827; color: #fff; font-weight: 650;
    font-size: 24px; padding: 10px 18px; border-radius: 10px; box-shadow: 0 8px 24px rgba(0,0,0,.25); }
  .dm-label.above { bottom: calc(100% + 12px); left: -3px }
  .dm-label.below { top: calc(100% + 12px); left: -3px }
  .dm-fact { position: absolute; left: 48px; bottom: 44px; max-width: 1500px; background: rgba(17,24,39,.94); color: #fff;
    border-radius: 16px; padding: 20px 30px 20px 34px; box-shadow: 0 16px 40px rgba(0,0,0,.3); z-index: 30;
    border-left: 8px solid #6366f1; transform: translateY(30px); opacity: 0; transition: all .45s cubic-bezier(.2,.8,.2,1); }
  .dm-fact.on { transform: none; opacity: 1 }
  .dm-fact.top { bottom: auto; top: 92px; transform: translateY(-30px) } .dm-fact.top.on { transform: none }
  /* Scrolling a heading to the top stops below the app's sticky top bar, not under it. */
  html { scroll-padding-top: 72px }
  /* App drawer: let a long contact line and its stale-contact pill wrap instead of running off the drawer's edge. */
  #drawer .kv dd { min-width: 0; overflow-wrap: anywhere } #drawer .kv dd .pill { white-space: normal; height: auto; padding: 3px 9px; margin-top: 4px }
  .dm-fact .t { font-size: 34px; font-weight: 700; letter-spacing: -.01em; line-height: 1.25 }
  .dm-fact .s { font-size: 22px; color: #c7d2fe; margin-top: 8px; font-weight: 500 }
  .dm-chapter { position: absolute; left: 50%; top: 120px; transform: translate(-50%, -20px); opacity: 0; z-index: 40;
    background: #111827; color: #fff; border-radius: 18px; padding: 22px 36px; text-align: center;
    box-shadow: 0 20px 50px rgba(0,0,0,.35); transition: all .5s cubic-bezier(.2,.8,.2,1); min-width: 760px; }
  .dm-chapter.on { opacity: 1; transform: translate(-50%, 0) }
  .dm-chapter .k { font-size: 20px; letter-spacing: .14em; text-transform: uppercase; color: #a5b4fc; font-weight: 700 }
  .dm-chapter .t { font-size: 40px; font-weight: 750; margin-top: 6px; letter-spacing: -.01em }
  .dm-chapter .dots { display: flex; gap: 10px; justify-content: center; margin-top: 14px }
  .dm-chapter .dots i { width: 14px; height: 14px; border-radius: 50%; background: #374151 }
  .dm-chapter .dots i.done { background: #22c55e } .dm-chapter .dots i.now { background: #f59e0b }
  .dm-backdrop { position: absolute; inset: 0; background: rgba(17,24,39,.5); opacity: 0; transition: opacity .4s; z-index: 35 }
  .dm-backdrop.on { opacity: 1 }
  .dm-panel { position: absolute; left: 50%; top: 50%; width: 1360px; transform: translate(-50%, -46%); opacity: 0; z-index: 36;
    background: #fff; border-radius: 24px; padding: 48px 56px; box-shadow: 0 30px 80px rgba(0,0,0,.35);
    transition: all .45s cubic-bezier(.2,.8,.2,1); }
  .dm-panel.on { opacity: 1; transform: translate(-50%, -50%) }
  .dm-panel [data-step] { opacity: .12; transition: opacity .45s, transform .45s; transform: translateY(8px) }
  .dm-panel [data-step].on { opacity: 1; transform: none }
  .pn-title { font-size: 42px; font-weight: 750; letter-spacing: -.015em; margin-bottom: 30px; display: flex; align-items: center; gap: 20px; flex-wrap: wrap }
  .pn-tag { font-size: 20px; font-weight: 650; background: #fff4e0; color: #8a4b00; border-radius: 999px; padding: 8px 16px; letter-spacing: 0 }
  .pn-cols { display: grid; grid-template-columns: 1fr 1fr; gap: 28px }
  .pn-col { border-radius: 18px; padding: 30px 34px; font-size: 27px; line-height: 1.45 }
  .pn-col.bad { background: #fdecec; border: 2px solid #f3b4b4 } .pn-col.warn { background: #fff7e6; border: 2px solid #f6d38f }
  .pn-col p { margin: 0 0 10px } .pn-col ul { margin: 0; padding-left: 30px } .pn-col li { margin: 6px 0 }
  .pn-h { font-size: 34px; font-weight: 800; margin-bottom: 12px; letter-spacing: .02em }
  .pn-col.bad .pn-h { color: #a51d1d } .pn-col.warn .pn-h { color: #8a4b00 }
  .pn-line { display: grid; grid-template-columns: repeat(6, 1fr); gap: 14px; position: relative }
  .pn-stop { background: #f5f6f8; border: 2px solid #e3e6eb; border-radius: 16px; padding: 22px 18px; font-size: 22px; line-height: 1.35 }
  .pn-stop b { display: block; font-size: 28px; margin-bottom: 8px; color: #4338ca }
  .pn-stop.key { background: #eef0ff; border-color: #a5b4fc } .pn-stop.key b { color: #111827 }
  .pn-note { margin: 0; font-size: 30px; line-height: 1.55; background: #f5f6f8; border-left: 8px solid #22c55e;
    border-radius: 14px; padding: 30px 36px; color: #1f2937 }
  .pn-foot { font-size: 24px; color: #4b5563; margin: 22px 0 0; font-weight: 550 }
  `;

  let layer, cursor;
  function ensure() {
    if (layer && layer.isConnected) return layer;
    const style = document.createElement('style');
    style.textContent = css;
    (document.head || document.documentElement).appendChild(style);
    layer = document.createElement('div');
    layer.id = 'demo-layer';
    layer.setAttribute('popover', 'manual');
    document.documentElement.appendChild(layer);
    cursor = document.createElement('div');
    cursor.className = 'dm-cursor';
    cursor.innerHTML = '<svg viewBox="0 0 24 24" width="34" height="34"><path d="M4 2 L4 20 L9 15.5 L12.5 22.5 L15.5 21 L12 14 L19 14 Z" fill="#111827" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    layer.appendChild(cursor);
    try { layer.showPopover(); } catch (e) {}
    return layer;
  }
  function raise() { ensure(); try { layer.hidePopover(); layer.showPopover(); } catch (e) {} }
  function el(cls, html) { const d = document.createElement('div'); d.className = cls; if (html != null) d.innerHTML = html; ensure().appendChild(d); return d; }
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  // The init script runs before <html> exists: zoom it the moment it appears, before the first paint.
  function applyZoom() { if (ZOOM !== 1 && document.documentElement) document.documentElement.style.zoom = String(ZOOM); }
  if (document.documentElement) applyZoom();
  else {
    const mo = new MutationObserver(() => { if (document.documentElement) { applyZoom(); mo.disconnect(); } });
    mo.observe(document, { childList: true });
  }
  document.addEventListener('DOMContentLoaded', () => { applyZoom(); ensure(); });

  window.__demo = {
    raise,
    cursorTo(x, y, ms) {
      ensure();
      cursor.style.transitionDuration = `${ms}ms, 200ms`;
      cursor.style.transform = `translate(${x - 4}px, ${y - 2}px)`;
      cursor.style.opacity = '1';
      return sleep(ms);
    },
    cursorHide() { ensure(); cursor.style.opacity = '0'; },
    ripple(x, y) { const r = el('dm-ripple'); r.style.left = x + 'px'; r.style.top = y + 'px'; setTimeout(() => r.remove(), 700); },
    highlight(rect, opts) {
      opts = opts || {};
      if (!opts.add) this.clear();
      const pad = opts.pad == null ? 8 : opts.pad;
      const b = el('dm-hl' + (opts.spot ? ' spot' : ''));
      b.style.left = (rect.x - pad) + 'px'; b.style.top = (rect.y - pad) + 'px';
      b.style.width = (rect.width + 2 * pad) + 'px'; b.style.height = (rect.height + 2 * pad) + 'px';
      if (opts.label) {
        const l = document.createElement('div');
        l.className = 'dm-label ' + (rect.y > 150 ? 'above' : 'below');
        l.textContent = opts.label; b.appendChild(l);
      }
      requestAnimationFrame(() => requestAnimationFrame(() => b.classList.add('on')));
    },
    clear() { ensure().querySelectorAll('.dm-hl').forEach(b => { b.classList.remove('on'); setTimeout(() => b.remove(), 400); }); },
    fact(text, sub, pos) {
      ensure().querySelectorAll('.dm-fact').forEach(f => { f.classList.remove('on'); setTimeout(() => f.remove(), 450); });
      if (!text) return;
      const f = el('dm-fact' + (pos === 'top' ? ' top' : ''), '<div class="t"></div>' + (sub ? '<div class="s"></div>' : ''));
      f.querySelector('.t').textContent = text; if (sub) f.querySelector('.s').textContent = sub;
      requestAnimationFrame(() => requestAnimationFrame(() => f.classList.add('on')));
    },
    chapter(n, text, total, ms) {
      total = total || 6; ms = ms || 2800;
      let dots = ''; for (let i = 1; i <= total; i++) dots += `<i class="${i < n ? 'done' : i === n ? 'now' : ''}"></i>`;
      const c = el('dm-chapter', `<div class="k">What you asked for · ${n} of ${total}</div><div class="t"></div><div class="dots">${dots}</div>`);
      c.querySelector('.t').textContent = text;
      requestAnimationFrame(() => requestAnimationFrame(() => c.classList.add('on')));
      setTimeout(() => { c.classList.remove('on'); setTimeout(() => c.remove(), 600); }, ms);
    },
    panel(html) {
      const old = ensure().querySelectorAll('.dm-backdrop, .dm-panel');
      old.forEach(o => { o.classList.remove('on'); setTimeout(() => o.remove(), 450); });
      if (!html) return;
      const bd = el('dm-backdrop'), p = el('dm-panel', html);
      requestAnimationFrame(() => requestAnimationFrame(() => { bd.classList.add('on'); p.classList.add('on'); }));
    },
    panelStep(n) { ensure().querySelectorAll('.dm-panel [data-step]').forEach(e => e.classList.toggle('on', +e.dataset.step <= n)); },
    scrollSettled(maxMs) {
      return new Promise(res => {
        let last = performance.now(); const t0 = last;
        const on = () => { last = performance.now(); };
        document.addEventListener('scroll', on, true);
        (function check() {
          const now = performance.now();
          if (now - last > 220 || now - t0 > (maxMs || 2500)) { document.removeEventListener('scroll', on, true); res(); }
          else setTimeout(check, 50);
        })();
      });
    },
  };
})();
