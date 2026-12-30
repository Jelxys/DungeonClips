// The picture of the Video editor. It draws every moment of a project on a canvas, with the same math as film.py, so the finished video looks like what you saw.
const Film = (() => {
  const clip = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), ss = (a, b, x) => { const q = clip((x - a) / (b - a)); return q * q * (3 - 2 * q); };
  const T = { fade: 'Fade', black: 'Through black', white: 'Through white', wipel: 'Wipe left', wiper: 'Wipe right', wipeu: 'Wipe up', wiped: 'Wipe down', soft: 'Soft wipe', pushl: 'Push left', pushr: 'Push right', pushu: 'Push up', pushd: 'Push down', coverl: 'Slide over', coveru: 'Slide up', circle: 'Circle', zoom: 'Zoom in', pixel: 'Pixels', whip: 'Whip', glitch: 'Glitch', shake: 'Shake' };
  const GOES = ['pushl', 'pushr', 'pushu', 'pushd', 'coverl', 'coveru', 'zoom', 'pixel', 'whip', 'glitch', 'shake'];   // these move the picture, so on a higher track they only get that track
  const MOVES = ['px', 'py', 'size', 'turn', 'see'], EASES = { '': 'Straight', on: 'Smooth', in: 'Starts slow', out: 'Ends slow', over: 'Goes past and back' };
  const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h)); return c; };
  const eased = (p, how) => how === 'in' ? p * p : how === 'out' ? 1 - (1 - p) * (1 - p) : how === 'over' ? 1 + 2.70158 * (p - 1) ** 3 + 1.70158 * (p - 1) ** 2 : how ? p * p * (3 - 2 * p) : p;
  function value(i, k, t) {   // where something is at this moment, counted from its own start
    const ks = i.keys; if (!ks?.length) return i[k] ?? { px: .5, py: .5, size: 1, turn: 0, see: 1 }[k]; if (t <= ks[0].t) return ks[0][k];
    for (let n = 0; n + 1 < ks.length; n++) { const a = ks[n], b = ks[n + 1]; if (t < b.t) return a[k] + (b[k] - a[k]) * eased((t - a.t) / Math.max(.001, b.t - a.t), i.ease || ''); }
    return ks.at(-1)[k];
  }
  const long = p => p.items.reduce((n, i) => Math.max(n, i.at + i.len), 0);

  // ---------- which things are there at a moment ----------
  function lanes(p) {   // the same as Shot in film.py, in seconds
    const out = {}; for (const t of p.tracks) {
      if (t.id[0] !== 'v' || t.off) continue; const row = p.items.filter(i => i.tr === t.id).sort((a, b) => a.at - b.at).map(i => ({ i, a: i.at, b: i.at + i.len, to: i.at + i.len }));
      row.forEach((r, n) => {
        const e = .5 / p.fps, prev = n && row[n - 1].b >= r.a - e ? row[n - 1] : null, next = row[n + 1] && row[n + 1].a <= r.b + e ? row[n + 1] : null;
        if (r.i.tin) { r.tin = Math.min(r.i.tin.len, r.b - r.a); if (prev) prev.to = r.a + r.tin; }
        if (r.i.tout && !next) r.tout = Math.max(0, Math.min(r.i.tout.len, r.b - r.a - (r.tin || 0)));
      }); out[t.id] = row;
    } return out;
  }
  function heard(p) {   // every sound, the same as in film.py
    const out = []; for (const t of p.tracks) {
      if (t.off) continue; const row = p.items.filter(i => i.tr === t.id).sort((a, b) => a.at - b.at);
      row.forEach((i, n) => {
        if (i.kind !== 'video' && i.kind !== 'sound' || i.mute || i.hold || !(i.vol ?? 100) || !p.media[i.m]?.sound) return; let fin = i.fin || 0, fout = i.fout || 0, more = 0; const prev = row[n - 1], next = row[n + 1];
        if (i.tin && prev && prev.at + prev.len >= i.at - .001) fin = Math.max(fin, Math.min(i.tin.len, i.len));
        if (next?.tin && i.at + i.len >= next.at - .001) { more = Math.min(next.tin.len, next.len); fout = Math.max(fout, more); }
        out.push({ i, at: i.at, len: i.len + more, fin, fout, vol: (i.vol ?? 100) / 100, duck: !!i.duck });
      });
    } return out;
  }
  function talking(rows, waves) {
    const out = []; for (const r of rows) {
      const a = waves[r.i.m]; if (r.duck || !a?.length) continue; const s = Math.floor(r.i.from * 50), e = Math.floor((r.i.from + r.len * r.i.x) * 50); a.top ??= [...a].sort((x, y) => x - y)[Math.floor((a.length - 1) * .95)]; const most = Math.max(12, a.top * .35); let on = -1;
      for (let k = s; k <= e; k++) { const y = k < e && a[k] >= most; if (y && on < 0) on = k; if (!y && on >= 0) { out.push([r.at + (on - s) / 50 / r.i.x, r.at + (k - s) / 50 / r.i.x]); on = -1; } }
    } return FX.talks(out);
  }
  const loud = (r, t, talk) => { const u = t - r.at; if (u < 0 || u > r.len) return 0; return r.vol * clip(u / Math.max(.004, r.fin)) * clip((r.len - u) / Math.max(.004, r.fout)) * (r.duck ? FX.duck(talk, t) : 1); };

  // ---------- letters ----------
  const pics = new Map();
  function letters(i, W, H, now = -1, k = 1) {   // a picture of a text. now is the time in the text, for the word that's being said
    const l = i.look, hot = l.hot && i.words ? i.words.findLastIndex(w => now >= w[0]) : -1, key = JSON.stringify([i.text, l, W, H, hot, k, i.words?.length]); if (pics.has(key)) return pics.get(key);
    const px = l.px * H * k, line = (l.line || 0) * px * .22, pad = Math.ceil(line + (l.shadow ? px * .16 : 0) + (l.back ? px * .34 : px * .12)) + 2, g0 = canvas(4, 4).getContext('2d'), font = `${l.italic ? 'italic ' : ''}${l.bold ? 'bold ' : ''}${px}px "${l.font.replace(/"/g, '')}","Segoe UI",sans-serif`;
    g0.font = font; const up = s => l.caps ? s.toUpperCase() : s, gap = g0.measureText(' ').width, rows = []; let n = 0; const max = Math.max(px, l.wide * W * k);
    for (const part of (hot >= 0 || l.hot && i.words ? [i.words.map(w => w[2]).join(' ')] : i.text.split('\n'))) {
      let row = { w: 0, words: [] }; for (const s of part.split(/ +/)) { const w = g0.measureText(up(s)).width; if (row.words.length && row.w + gap + w > max) { rows.push(row); row = { w: 0, words: [] }; } if (row.words.length) row.w += gap; row.words.push([up(s), row.w, n++]); row.w += w; } rows.push(row);
    }
    const m = g0.measureText('Hg'), high = px * 1.18, up_ = m.fontBoundingBoxAscent || px, down = m.fontBoundingBoxDescent || px * .25, w = Math.ceil(Math.max(4, ...rows.map(r => r.w)) + pad * 2), h = Math.ceil(rows.length * high + pad * 2), c = canvas(Math.min(w, 8000), Math.min(h, 8000)), g = c.getContext('2d');
    if (l.back) { g.fillStyle = l.back; g.beginPath(); g.roundRect(1, 1, w - 2, h - 2, px * .22); g.fill(); }
    g.font = font; g.lineJoin = 'round'; g.textBaseline = 'alphabetic';
    for (const pass of [0, 1]) rows.forEach((r, y) => {
      const x0 = l.align === 'left' ? pad : l.align === 'right' ? w - pad - r.w : (w - r.w) / 2, y0 = pad + y * high + (high - up_ - down) / 2 + up_;
      for (const [s, x, q] of r.words) {
        if (!pass) { if (l.shadow) { g.shadowColor = '#000b'; g.shadowBlur = px * .12; g.shadowOffsetY = px * .05; } if (line) { g.strokeStyle = l.edge; g.lineWidth = line * 2; g.strokeText(s, x0 + x, y0); } else if (l.shadow) { g.fillStyle = l.color; g.fillText(s, x0 + x, y0); } g.shadowColor = 'transparent'; g.shadowBlur = g.shadowOffsetY = 0; }
        else { g.fillStyle = q === hot ? l.hot : l.color; g.fillText(s, x0 + x, y0); }
      }
    });
    if (pics.size > 400) pics.delete(pics.keys().next().value); pics.set(key, c); return c;
  }

  // ---------- one thing ----------
  function box(i, t, w, h, W, H) {   // where it is: the middle, how big, and how far it's turned
    const c = i.crop || [0, 0, 0, 0], cw = w * (1 - c[0] - c[2]), ch = h * (1 - c[1] - c[3]), base = i.kind === 'text' ? 1 : i.fit === 'fill' ? Math.max(W / cw, H / ch) : Math.min(W / cw, H / ch), z = value(i, 'size', t);
    return { x: value(i, 'px', t) * W, y: value(i, 'py', t) * H, w: cw * base * z, h: ch * base * z, turn: value(i, 'turn', t) * Math.PI / 180, see: clip(value(i, 'see', t)), src: [w * c[0], h * c[1], cw, ch] };
  }
  const spare = {}; const extra = (name, w, h) => { let c = spare[name]; if (!c) c = spare[name] = canvas(w, h); if (c.width !== Math.round(w) || c.height !== Math.round(h)) { c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h)); } else { const g = c.getContext('2d'); g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.globalCompositeOperation = 'source-over'; g.filter = 'none'; g.clearRect(0, 0, c.width, c.height); } return c; };
  function thing(g, i, t, pic, w, h, W, H) {   // pic is a video, a picture or a canvas that is w by h big
    if (!pic || !w || !h) return; const b = box(i, t, w, h, W, H); if (b.see <= 0 || b.w < .5 || b.h < .5) return; const k = pic.width && pic.naturalWidth === undefined && pic.videoWidth === undefined ? pic.width / w : (pic.videoWidth || pic.naturalWidth || w) / w, [sx, sy, sw, sh] = b.src.map(v => v * k);
    const tint = i.kind === 'text' ? '' : FX.filter(i.grade), v = i.kind !== 'text' && i.grade && FX.full(i.grade).v >= .01;
    if (i.fit === 'blur' && i.kind !== 'text' && !i.round && (i.see ?? 1) >= 1 && !i.keys?.length) {   // the same thing, big and blurry behind itself
      const q = extra('back', W / 8, H / 8), q2 = q.getContext('2d'), z = Math.max(q.width / b.src[2], q.height / b.src[3]); q2.filter = `${tint} blur(${4.5 * H / 1080}px) brightness(.75)`.trim(); const bw = b.src[2] * z * 1.06, bh = b.src[3] * z * 1.06; q2.drawImage(pic, sx, sy, sw, sh, (q.width - bw) / 2, (q.height - bh) / 2, bw, bh); g.imageSmoothingQuality = 'high'; g.drawImage(q, 0, 0, W, H);
    }
    const draw = (c, x, y) => { c.save(); if (i.flip) { c.translate(2 * x + b.w, 0); c.scale(-1, 1); } const f = [tint, i.blur ? `blur(${(i.blur ** 2 * 60 * H / 1080).toFixed(2)}px)` : ''].filter(Boolean).join(' '); if (f) c.filter = f; c.imageSmoothingQuality = 'high'; c.drawImage(pic, sx, sy, sw, sh, x, y, b.w, b.h); c.restore(); if (v) { c.save(); c.beginPath(); c.rect(x, y, b.w, b.h); c.clip(); c.translate(x, y); FX.edges(c, i.grade, b.w, b.h); c.restore(); } };
    g.save(); g.globalAlpha = b.see; g.translate(b.x, b.y); if (b.turn) g.rotate(b.turn);
    if (i.round || i.blur) { g.beginPath(); g.roundRect(-b.w / 2, -b.h / 2, b.w, b.h, (i.round || 0) * Math.min(b.w, b.h) / 2); g.clip(); }
    if (b.see < 1 && v) { const q = extra('one', Math.min(b.w, 2 * W), Math.min(b.h, 2 * H)); const c = q.getContext('2d'); c.scale(q.width / b.w, q.height / b.h); draw(c, 0, 0); g.drawImage(q, -b.w / 2, -b.h / 2, b.w, b.h); } else draw(g, -b.w / 2, -b.h / 2);
    g.restore();
  }

  // ---------- transitions ----------
  function mask(name, B, W, H, paint) { const c = extra(name, W, H), g = c.getContext('2d'); g.drawImage(B, 0, 0); g.globalCompositeOperation = 'destination-in'; g.fillStyle = paint(g); g.fillRect(0, 0, W, H); g.globalCompositeOperation = 'source-over'; return c; }
  const stops = (r, f) => { for (let n = 0; n <= 32; n++) r.addColorStop(n / 32, `rgba(0,0,0,${clip(f(n / 32)).toFixed(4)})`); return r; };
  function mix(g, kind, A, B, p, W, H) {   // p goes from 0 to 1. A is before and B is after
    const P = 1 - p; g.save(); g.clearRect(0, 0, W, H); const two = (a, b, bg) => { g.fillStyle = bg; g.fillRect(0, 0, W, H); if (bg !== '#000') { const q = Math.round(255 * (1 - a - b)); g.fillStyle = `rgb(${q},${q},${q})`; g.fillRect(0, 0, W, H); } g.globalCompositeOperation = 'lighter'; g.globalAlpha = a; g.drawImage(A, 0, 0); g.globalAlpha = b; g.drawImage(B, 0, 0); };
    const cut = (x, y, w, h) => { g.drawImage(A, 0, 0); g.beginPath(); g.rect(x, y, w, h); g.clip(); g.drawImage(B, 0, 0); };
    if (kind === 'black' || kind === 'white') two(ss(.8, 1, P) * P, (1 - ss(.2, 1, P)) * p, kind === 'black' ? '#000' : '#fff');
    else if (kind === 'wipel') cut(W * P, 0, W, H); else if (kind === 'wiper') cut(0, 0, W * p, H); else if (kind === 'wipeu') cut(0, H * P, W, H); else if (kind === 'wiped') cut(0, 0, W, H * p);
    else if (kind === 'soft') { g.drawImage(A, 0, 0); g.drawImage(mask('m', B, W, H, c => stops(c.createLinearGradient(0, 0, W, 0), x => ss(0, 1, 1 + x - 2 * P))), 0, 0); }
    else if (kind === 'pushl' || kind === 'whip') {
      const x = P * W, n = kind === 'whip' && p > .12 && p < .88 ? 12 : 1, wide = 120 * W / 1920; for (let k = 0; k < n; k++) { if (mix.over) { g.globalCompositeOperation = 'lighter'; g.globalAlpha = 1 / n; } else g.globalAlpha = 1 / (k + 1); const o = n > 1 ? (k / (n - 1) - .5) * wide : 0; g.drawImage(A, x - W + o, 0); g.drawImage(B, x + o, 0); if (o > 0) g.drawImage(A, 0, 0, 1, H, 0, 0, Math.max(0, x - W + o), H); if (o < 0 && x + o < 0) g.drawImage(B, W - 1, 0, 1, H, x + o + W, 0, -(x + o), H); }
    }
    else if (kind === 'pushr') { g.drawImage(A, p * W, 0); g.drawImage(B, -P * W, 0); } else if (kind === 'pushu') { g.drawImage(A, 0, P * H - H); g.drawImage(B, 0, P * H); } else if (kind === 'pushd') { g.drawImage(A, 0, p * H); g.drawImage(B, 0, -P * H); }
    else if (kind === 'coverl') { g.drawImage(A, 0, 0); g.clearRect(P * W, 0, W, H); g.drawImage(B, P * W, 0); } else if (kind === 'coveru') { g.drawImage(A, 0, 0); g.clearRect(0, P * H, W, H); g.drawImage(B, 0, P * H); }
    else if (kind === 'circle') { const R = Math.hypot(W / 2, H / 2); g.drawImage(A, 0, 0); g.drawImage(mask('m', B, W, H, c => stops(c.createRadialGradient(W / 2, H / 2, 0, W / 2, H / 2, R), x => 1 - ss(0, 1, x + (P - .5) * 3))), 0, 0); }
    else if (kind === 'zoom') { const z = ss(.5, 1, P), a = ss(0, .5, P); g.globalCompositeOperation = 'lighter'; g.globalAlpha = 1 - a; g.drawImage(B, 0, 0); g.globalAlpha = a; g.imageSmoothingEnabled = false; if (z > .002) { g.drawImage(A, W / 2 * (1 - z), H / 2 * (1 - z), W * z, H * z, 0, 0, W, H); } else { g.drawImage(A, W / 2, H / 2, 1, 1, 0, 0, W, H); } }
    else if (kind === 'pixel') { const d = Math.ceil(Math.min(P, p) * 50) / 50, s = 2 * d * Math.min(W, H) / 20; if (s < 1) { g.globalCompositeOperation = 'lighter'; g.globalAlpha = P; g.drawImage(A, 0, 0); g.globalAlpha = p; g.drawImage(B, 0, 0); } else { const c = extra('m', Math.ceil(W / s), Math.ceil(H / s)), q = c.getContext('2d'); q.globalCompositeOperation = 'lighter'; q.globalAlpha = P; q.drawImage(A, 0, 0, W / s, H / s); q.globalAlpha = p; q.drawImage(B, 0, 0, W / s, H / s); g.imageSmoothingEnabled = false; g.drawImage(c, 0, 0, c.width * s, c.height * s); } }
    else if (kind === 'glitch') {
      const X = p < .5 ? A : B, v = Math.round([14, -22, 30, -12, 24, -34, 10, -18][Math.min(7, Math.floor(p * 8))] * W / 1080); if (!mix.over) { g.fillStyle = '#000'; g.fillRect(0, 0, W, H); } g.globalCompositeOperation = 'lighter';
      for (const [color, dx] of [['#f00', v], ['#0f0', 0], ['#00f', -v]]) { const c = extra('m', W, H), q = c.getContext('2d'); q.drawImage(X, 0, 0); q.globalCompositeOperation = 'multiply'; q.fillStyle = color; q.fillRect(0, 0, W, H); if (mix.over) { q.globalCompositeOperation = 'destination-in'; q.drawImage(X, 0, 0); } g.drawImage(c, dx, 0); if (dx > 0) g.drawImage(c, 0, 0, 1, H, 0, 0, dx, H); if (dx < 0) g.drawImage(c, W - 1, 0, 1, H, W + dx, 0, -dx, H); }
      if (mix.over) { g.globalCompositeOperation = 'destination-in'; g.drawImage(X, 0, 0); }
    }
    else if (kind === 'shake') { const u = p * (mix.len || .5), q = 1 - p, z = .03 * q, dx = .024 * q * Math.sin(u * 61), dy = .017 * q * Math.sin(u * 47 + 1), k = 1 / (1 - 2 * z); g.drawImage(B, -(z + dx) * W * k, -(z + dy) * H * k, W * k, H * k); }
    else { g.drawImage(A, 0, 0); g.globalAlpha = p; g.drawImage(B, 0, 0); }
    g.restore();
  }

  // ---------- one moment ----------
  function draw(cv, p, rows, t, get) {   // get gives back [picture, width, height] for something that has a file
    const W = cv.width, H = cv.height, g = cv.getContext('2d'); g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.fillStyle = p.bg; g.fillRect(0, 0, W, H); const e = .02 / p.fps;
    const put = (c, r) => { const u = Math.max(0, t - r.a); if (r.i.kind === 'text') { const q = letters(r.i, W, H, u); thing(c, r.i, u, q, q.width, q.height, W, H); } else { const q = get(r.i, u); if (q) thing(c, r.i, u, q[0], q[1], q[2], W, H); } };
    const bottom = p.tracks.find(t => t.id[0] === 'v' && !t.off);
    for (const tr of p.tracks) {
      const row = rows[tr.id]?.filter(r => r.a <= t + e && r.to > t + e); if (!row?.length) continue; const now = row.find(r => r.tin && t < r.a + r.tin - e) || row.find(r => r.tout && t >= r.b - r.tout - e);
      if (!now) { row.forEach(r => put(g, r)); continue; }
      const into = now.tin && t < now.a + now.tin - e, how = into ? now.i.tin : now.i.tout, low = tr === bottom, kind = !low && (how.t === 'black' || how.t === 'white') ? 'fade' : how.t, own = !low && GOES.includes(kind), A = extra('A' + tr.id, W, H), B = extra('B' + tr.id, W, H), a = A.getContext('2d'), b = B.getContext('2d'); if (!own) { a.drawImage(cv, 0, 0); b.drawImage(cv, 0, 0); }
      if (into) { row.filter(r => r !== now).forEach(r => put(a, r)); put(b, now); } else row.forEach(r => put(a, r)); const n = into ? now.tin : now.tout; mix.len = n; mix.over = own; const L = own ? extra('L', W, H) : null; mix(own ? L.getContext('2d') : g, kind, A, B, clip((t - (into ? now.a : now.b - n)) / n), W, H); mix.over = false; if (own) g.drawImage(L, 0, 0);
    }
  }
  return { T, MOVES, EASES, clip, canvas, eased, value, long, lanes, heard, talking, loud, letters, box, thing, mix, draw };
})();
if (typeof module !== 'undefined') module.exports = Film;
