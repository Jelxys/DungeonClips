// Color, speed and voice for the preview. The same math as parts/fx.py, so the finished video looks like what you saw.
const FX = (() => {
  const KEYS = ['b', 'c', 's', 'w', 't', 'f', 'v'], clip = x => Math.min(1, Math.max(0, x));
  const LOOKS = {
    jelx: { n: 'Jelx purple', c: .16, s: .12, sh: [.32, .02, .62], hi: [.16, .02, .2], v: .25 },
    vivid: { n: 'Vivid', c: .22, s: .38, b: .04 },
    film: { n: 'Warm film', c: .1, s: -.08, w: .28, f: .3, sh: [0, .1, .16], hi: [.18, .1, -.05], v: .2 },
    cold: { n: 'Cold', c: .14, s: -.14, w: -.34, sh: [0, .06, .2] },
    night: { n: 'Night', b: -.24, c: .14, s: -.3, w: -.4, sh: [0, .04, .3], v: .4 },
    pop: { n: 'Teal and orange', c: .18, s: .16, sh: [-.12, .14, .3], hi: [.3, .08, -.22] },
    old: { n: 'Old tape', c: -.14, s: -.28, w: .22, f: .6, v: .35 },
    mono: { n: 'Black and white', c: .2, s: -1 },
  };
  function full(g) {
    g ||= {}; const p = LOOKS[g.look] || {}, a = g.amt ?? 1, out = {}; for (const k of KEYS) out[k] = (g[k] || 0) + a * (p[k] || 0);
    out.s = Math.max(-1, out.s); out.f = Math.min(1, out.f); out.v = Math.min(1, out.v); out.sh = (p.sh || [0, 0, 0]).map(x => a * x); out.hi = (p.hi || [0, 0, 0]).map(x => a * x); return out;
  }
  function matrix(p) { const s = 1 + p.s, y = [.2126, .7152, .0722], gain = [1 + .22 * p.w + .06 * p.t, 1 - .16 * p.t, 1 - .22 * p.w + .06 * p.t]; return gain.map((n, i) => y.map((q, j) => n * ((1 - s) * q + (i === j ? s : 0)))); }
  function bend(p, i, x) {
    let y = Math.pow(x, 2 ** (-1.1 * p.b)); y = clip((y - .5) * (1 + p.c * (p.c > 0 ? .9 : .7)) + .5); y = y * (1 - .2 * p.f) + .13 * p.f;
    return clip(y + .3 * p.sh[i] * (1 - x) ** 2 * x ** .5 + .3 * p.hi[i] * x ** 2);
  }
  const colored = g => { const p = full(g); return [...'bcswtf'].some(k => Math.abs(p[k]) > .001) || p.sh.some(Boolean) || p.hi.some(Boolean); };
  const made = new Map(); let box = null, n = 0;
  function filter(g) {   // the name of a filter for CSS or a canvas, like url(#fx3). Nothing if there's nothing to do
    if (!g || !colored(g)) return ''; const key = JSON.stringify(full(g)); if (made.has(key)) return `url(#${made.get(key).id})`;
    if (!box) { box = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); box.setAttribute('width', 0); box.setAttribute('height', 0); box.style.position = 'absolute'; document.body.append(box); }
    if (made.size > 60) { const [k, el] = made.entries().next().value; el.remove(); made.delete(k); }
    const p = full(g), m = matrix(p), f = document.createElementNS('http://www.w3.org/2000/svg', 'filter'), T = i => Array.from({ length: 65 }, (_, k) => bend(p, i, k / 64).toFixed(4)).join(' ');
    f.id = 'fx' + ++n; f.setAttribute('color-interpolation-filters', 'sRGB'); for (const [k, v] of [['x', 0], ['y', 0], ['width', 1], ['height', 1]]) f.setAttribute(k, v);
    f.innerHTML = `<feColorMatrix type="matrix" values="${m.map(r => [...r, 0, 0].map(x => x.toFixed(5)).join(' ')).join(' ')} 0 0 0 1 0"/><feComponentTransfer>${'RGB'.split('').map((c, i) => `<feFunc${c} type="table" tableValues="${T(i)}"/>`).join('')}</feComponentTransfer>`;
    box.append(f); made.set(key, f); return `url(#${f.id})`;
  }
  const edgeAt = d => { const q = clip((d - .55) / .87); return .85 * q * q * (3 - 2 * q); };
  function edges(g2, g, w, h) {   // the dark edges, on a canvas
    const v = full(g).v; if (v < .01) return; const r = g2.createRadialGradient(0, 0, 0, 0, 0, 1.45); for (let i = 0; i <= 24; i++) r.addColorStop(i / 24, `rgba(0,0,0,${(v * edgeAt(i / 24 * 1.45)).toFixed(4)})`);
    g2.save(); g2.translate(w / 2, h / 2); g2.scale(w / 2, h / 2); g2.fillStyle = r; g2.fillRect(-1, -1, 2, 2); g2.restore();
  }
  const edgesCss = g => { const v = full(g).v; if (v < .01) return ''; return `radial-gradient(ellipse 72.5% 72.5% at 50% 50%, ${Array.from({ length: 17 }, (_, i) => `rgba(0,0,0,${(v * edgeAt(i / 16 * 1.45)).toFixed(4)}) ${(i / 16 * 100).toFixed(2)}%`).join(',')})`; };
  // speed
  const rate = r => r.hold ? r.len / r.hold : r.x || 1;
  function split(segs, speeds) {   // cuts the pieces where the speed changes: [start, end, how fast, how long a frozen one stays]
    if (!speeds || !speeds.length) return segs; const out = [], all = [...speeds].sort((a, b) => a.at - b.at);
    for (let [s, e] of segs) for (const r of [...all, { at: e, len: 0 }]) { const a = Math.max(s, r.at), b = Math.min(e, r.at + r.len); if (a > s + .001) { out.push([s, Math.min(a, e)]); s = Math.min(a, e); } if (b > a + .001) { out.push([a, b, rate(r), r.hold || 0]); s = b; } if (s >= e - .001) break; }
    return out;
  }
  // music that goes quieter while you talk
  const LOW = .3, IN = .18, OUT = .5, GAP = .7;
  function talks(ws) { const out = []; for (const [a, b] of [...ws].sort((x, y) => x[0] - y[0])) { const l = out.at(-1); if (l && a - l[1] < GAP + OUT) l[1] = Math.max(l[1], b); else out.push([a, b]); } return out; }
  function duck(rows, t, low = LOW) { let n = 1; for (const [a, b] of rows) if (t > a - IN && t < b + OUT) n *= 1 - (1 - low) * clip(Math.min((t - a + IN) / IN, (b + OUT - t) / OUT)); return n; }
  const PARTS = { b: ['Brightness', -1], c: ['Contrast', -1], s: ['Color strength', -1], w: ['Cold or warm', -1], t: ['Green or pink', -1], f: ['Faded', 0], v: ['Dark edges', 0] };
  const FUN = { deep: 'Deep', high: 'Chipmunk', monster: 'Monster', robot: 'Robot', phone: 'Phone', mega: 'Megaphone', cave: 'Cave', echo: 'Echo', water: 'Under water', wobble: 'Wobbly', back: 'Backwards', bleep: 'Bleep', mute: 'Silence' }, ONLY = ['back', 'bleep', 'mute'];   // ONLY is just for a piece of a clip
  return { LOOKS, KEYS, PARTS, FUN, ONLY, full, matrix, bend, colored, filter, edges, edgesCss, edgeAt, rate, split, talks, duck };
})();
