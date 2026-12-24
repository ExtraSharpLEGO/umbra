/* ============ UMBRA launcher — controller-only front-end ============ */
(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

  let DATA = null;
  let lastRev = null;
  let view = 'home';
  let sysKey = null;
  let focusEl = null;
  let noFocus = false;
  let pendingRender = false;
  let lastNoticeId = 0;
  let hostTest = '';
  let editSys = null, editRom = null;     // the game open in the metadata editor (view = 'game')
  let artState = { items: [], total: 0, loading: false, more: false, query: '', enabled: true, err: '' };
  let artSeq = 0;                        // ignores stale /api/art answers
  let pendingScroll = null;      // scroll offsets kept across a re-render
  let lastMenuSeq = 0;           // controller Home press while a game runs (from the launcher)
  let gameMenu = false;          // the in-game menu modal is open
  let NAV_BRIDGE = false;        // launcher pushes d-pad/stick directions over /api/nav
  let navStarted = false;
  let navSince = 0;
  const lastFocus = { home: null, systems: null, settings: null, games: {} };

  /* ---------------- themes ---------------- */
  const THEMES = [
    { key: 'umbra', name: 'Umbra Signature', desc: 'Default · violet glow', bg: '#07040f', accent: '#a855f7', fg: '#f2eaff' },
    { key: 'carbon', name: 'Carbon', desc: 'Modern dark · ember', bg: '#050507', accent: '#ff5a36', fg: '#f1f1f5' },
    { key: 'crt', name: 'Phosphor', desc: 'Green CRT terminal', bg: '#030904', accent: '#3bff77', fg: '#c8ffd8' },
    { key: 'synthwave', name: 'Sunset Grid', desc: 'Synthwave neon', bg: '#0b0120', accent: '#ff2fd6', fg: '#f9ecff' },
    { key: 'switch', name: 'Switch', desc: 'Flat grey · Joy-Con red', bg: '#2b2b2b', accent: '#e60012', fg: '#ffffff' },
    { key: 'wii', name: 'Wii', desc: 'Bright · sky blue', bg: '#e9f2f9', accent: '#00a0c6', fg: '#213547' },
    { key: 'xmb', name: 'Cross Media Bar', desc: 'PSP / PS3 wave', bg: '#071220', accent: '#59b6ff', fg: '#eef6ff' },
    { key: 'blades', name: 'Xbox 360', desc: 'Blades · metallic green', bg: '#1b1b1b', accent: '#9bcf3f', fg: '#f4f4f4' },
    { key: 'indigo', name: 'GameCube', desc: 'Indigo · violet glow', bg: '#14123a', accent: '#9a86ff', fg: '#eeebff' },
    { key: 'snes', name: 'SNES', desc: '16-bit cartridge chunky', bg: '#14122a', accent: '#f2c14e', fg: '#f5f2ff' },
    { key: 'win95', name: 'Windows 95', desc: 'Teal desktop · bevels', bg: '#008080', accent: '#000080', fg: '#000000' },
    { key: 'amethyst', name: 'Amethyst', desc: 'Modern gradient glass', bg: '#0d0a14', accent: '#c48bff', fg: '#f7f3ff' },
    { key: 'gameboy', name: 'Game Boy', desc: 'DMG pea-soup LCD', bg: '#8bac0f', accent: '#0f380f', fg: '#0f380f' },
    { key: 'atari', name: 'Atari', desc: 'Woodgrain · beige · LED orange', bg: '#24150a', accent: '#e08a2c', fg: '#f2e4c4' },
    { key: 'beige', name: 'Beige Box', desc: '90s beige plastic', bg: '#cdbf9f', accent: '#c1611f', fg: '#33281a' },
    { key: 'nes', name: 'NES', desc: 'Grey plastic · power red', bg: '#17181a', accent: '#d9262c', fg: '#ececec' },
    { key: 'ps1', name: 'PlayStation 1', desc: 'PS grey · 4-colour dots', bg: '#b9b9be', accent: '#2f6fd6', fg: '#1c1c22' },
    { key: 'n64', name: 'N64', desc: 'Charcoal · yellow/green', bg: '#101012', accent: '#ffd23f', fg: '#f2f2f2' },
    { key: 'ds', name: 'Nintendo DS', desc: 'Silver shell · DS blue', bg: '#e6e8ee', accent: '#2a5bd7', fg: '#1d2432' },
    { key: 'ps2', name: 'PlayStation 2', desc: 'Midnight blue · browser lines', bg: '#04060e', accent: '#2f6cff', fg: '#e8eeff' },
    { key: 'xbox', name: 'Xbox', desc: 'Black plastic · jewel green', bg: '#060904', accent: '#92d31f', fg: '#eef6e2' },
  ];
  const THEME_KEYS = THEMES.map(t => t.key);
  let theme = 'umbra';         // saved theme
  let themePreview = null;     // theme currently being previewed by focus

  function applyTheme(key) {
    const k = THEME_KEYS.includes(key) ? key : 'umbra';
    document.documentElement.setAttribute('data-theme', k);
    try { localStorage.setItem('umbra-theme', k); } catch (e) {}
  }
  function commitTheme(key) {
    theme = THEME_KEYS.includes(key) ? key : 'umbra';
    themePreview = null;
    applyTheme(theme);
    try {
      fetch('/api/theme', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ theme: theme }) });
    } catch (e) {}
    if (view === 'settings') markActiveTheme();
  }
  // flip the ACTIVE badge on the theme grid without re-rendering the whole view
  function markActiveTheme() {
    $$('.theme-card').forEach(el => {
      const on = el.dataset.theme === theme;
      el.classList.toggle('active', on);
      const tc = el.querySelector('.tcheck');
      if (on && !tc) el.insertAdjacentHTML('beforeend', '<span class="tcheck">&#10003; ACTIVE</span>');
      if (!on && tc) tc.remove();
    });
  }
  function cycleTheme(delta) {
    let i = THEME_KEYS.indexOf(theme);
    i = (i < 0 ? 0 : i) + delta;
    if (i < 0) i = THEME_KEYS.length - 1;
    if (i >= THEME_KEYS.length) i = 0;
    commitTheme(THEME_KEYS[i]);
    if (view !== 'settings') flashOverlay(THEMES[i].name, '', 'THEME');
  }

  const elOverlay = $('#overlay');
  const elModal = $('#modal');

  /* ---------------- tiny sound ---------------- */
  let audioCtx = null;
  function tone(freq, dur, gain, type) {
    try {
      if (!audioCtx) return;
      const t0 = audioCtx.currentTime;
      const o = audioCtx.createOscillator(), g = audioCtx.createGain();
      o.type = type || 'sine'; o.frequency.value = freq;
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(gain || 0.05, t0 + 0.01);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      o.connect(g); g.connect(audioCtx.destination);
      o.start(t0); o.stop(t0 + dur + 0.02);
    } catch (e) {}
  }
  function blip() { tone(1180, 0.05, 0.028, 'triangle'); }
  function confirmTone() { tone(880, 0.06, 0.04, 'triangle'); setTimeout(() => tone(1320, 0.09, 0.04, 'triangle'), 55); }
  function backTone() { tone(660, 0.07, 0.03, 'triangle'); }
  try { audioCtx = new (window.AudioContext || window.webkitAudioContext)(); } catch (e) {}

  /* ---------------- focus ---------------- */
  function focusables() {
    // while a modal is up, only its items take part in navigation
    if (typeof elModal !== 'undefined' && elModal && !elModal.classList.contains('hidden')) {
      const m = $$('#modal-items .focusable').filter(e => e.offsetParent !== null && !e.disabled);
      if (m.length) return m;
    }
    return $$('.focusable').filter(e => e.offsetParent !== null && !e.disabled);
  }
  // current rotateY angle of a spinning .console (degrees, -28 = resting pose)
  function consoleAngle(c) {
    const t = getComputedStyle(c).transform;
    if (!t || t === 'none') return -28;
    try { const m = new DOMMatrixReadOnly(t); return -Math.atan2(m.m13, m.m11) * 180 / Math.PI; } catch (e) {}
    const mm = t.match(/matrix3d\(([^)]+)\)/);
    if (mm) { const v = mm[1].split(',').map(Number); return -Math.atan2(v[2], v[0]) * 180 / Math.PI; }
    return -28;
  }

  // leaving a system card: quickly spin its console back to the resting 3/4 pose
  function spinBack(prev) {
    if (!prev || !prev.classList || !prev.classList.contains('sys-card')) return;
    const c = prev.querySelector('.console');
    if (!c) return;
    const from = consoleAngle(c);
    if (Math.abs(from + 28) < 1 || !c.animate) return;
    try {
      const a = c.animate(
        [{ transform: `rotateY(${from}deg)` }, { transform: 'rotateY(-28deg)' }],
        { duration: 460, easing: 'cubic-bezier(.25,.8,.25,1)' });
      a.onfinish = () => { try { a.cancel(); } catch (e) {} };
    } catch (e) {}
  }

  function setFocus(el) {
    if (!el) return;
    if (focusEl && focusEl !== el) {
      const prev = focusEl;
      focusEl = null;              // capture the live angle BEFORE the spin animation is removed
      if (prev.dataset && prev.dataset.model && window.Console3D) {
        try { window.Console3D.spinBack(prev); } catch (e) {}
      } else if (prev.classList.contains('sys-card')) {
        try { spinBack(prev); } catch (e) {}
      }
      prev.classList.remove('focused');
    }
    focusEl = el;
    el.classList.add('focused');
    if (el.dataset && el.dataset.model && window.Console3D) {
      try { window.Console3D.attach(el); } catch (e) {}
    }
    // theme cards preview their theme while focused; leaving restores the saved one
    const pv = el.dataset && el.dataset.previewTheme;
    if (pv) { if (themePreview !== pv) { themePreview = pv; applyTheme(pv); } }
    else if (themePreview) { themePreview = null; applyTheme(theme); }
    try { el.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'smooth' }); } catch (e) {}
    // artwork gallery: stepping onto the last row pulls the next page
    if (el.dataset && el.dataset.action === 'use-art' && artState.more && !artState.loading) {
      const idx = parseInt(el.dataset.idx || '-1', 10);
      if (idx >= 0 && idx >= artState.items.length - 3) loadArt(false);
    }
    rememberFocus(el);
  }
  function rememberFocus(el) {
    const k = el.dataset.key;
    if (!k) return;
    if (view === 'games') { lastFocus.games[sysKey] = k; }
    else if (lastFocus[view] !== undefined) lastFocus[view] = k;
  }
  function restoreFocus(preferKey) {
    const list = focusables();
    if (!list.length) { focusEl = null; return; }
    const want = preferKey || (view === 'games' ? lastFocus.games[sysKey] : lastFocus[view]);
    let target = want ? list.find(e => e.dataset.key === want) : null;
    if (!target) target = list.find(e => e.dataset.default) || list.find(e => e.dataset.action !== 'back') || list[0];
    setFocus(target);
  }
  // Group focusables into visual rows (elements that share a top edge belong together).
  // Rows make navigation predictable: up/down always move exactly one row and
  // left/right walk a row in reading order — no jumping across the page by distance.
  function focusRows(list) {
    const items = [];
    for (const el of list) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) continue;
      items.push({ el, l: r.left, t: r.top, rt: r.right, cx: r.left + r.width / 2 });
    }
    items.sort((a, b) => (a.t - b.t) || (a.l - b.l));
    const rows = [];
    for (const it of items) {
      const row = rows[rows.length - 1];
      if (row && Math.abs(it.t - row[0].t) < 22) row.push(it);
      else rows.push([it]);
    }
    for (const row of rows) row.sort((a, b) => a.l - b.l);
    return rows;
  }

  function moveFocus(dir) {
    const list = focusables();
    if (!list.length) return;
    if (!focusEl || !list.includes(focusEl)) { setFocus(list[0]); return; }
    const rows = focusRows(list);
    let ri = -1, ci = -1;
    for (let i = 0; i < rows.length && ri < 0; i++) {
      const j = rows[i].findIndex(x => x.el === focusEl);
      if (j >= 0) { ri = i; ci = j; }
    }
    if (ri < 0) { setFocus(list[0]); return; }
    const row = rows[ri], cur = row[ci];
    let next = null;

    if (dir === 'left') {
      if (row.length > 1 && ci > 0) next = row[ci - 1];
    } else if (dir === 'right') {
      if (row.length > 1 && ci < row.length - 1) next = row[ci + 1];
    } else {
      const nri = dir === 'down' ? ri + 1 : ri - 1;
      if (nri >= 0 && nri < rows.length) {
        const cand = rows[nri];
        const over = cand.filter(c => c.l < cur.rt - 4 && c.rt > cur.l + 4);   // same column-ish
        if (over.length) {
          let best = null, bestQ = Infinity;
          for (const c of over) {
            const q = Math.round(Math.abs(c.cx - cur.cx) / 24);               // quantised so ties go left
            if (q < bestQ) { bestQ = q; best = c; }
          }
          next = best;
        } else {
          next = cand[0];                                                    // nothing above/below: take the row's first
        }
      }
    }
    if (next) { setFocus(next.el); blip(); }
  }

  /* ---------------- render ---------------- */
  function monogram(title) {
    const words = String(title || '?').replace(/[^\w\s'-]/g, ' ').split(/\s+/).filter(Boolean);
    if (!words.length) return '?';
    if (words.length === 1) return words[0].slice(0, 3).toUpperCase();
    return (words[0][0] + words[1][0] + (words.length > 2 ? words[2][0] : '')).toUpperCase();
  }

  function cardHTML(g, keyPrefix) {
    const cover = g.cover
      ? `<div class="cbg" style="background-image:url('${esc(g.cover)}')"></div><img src="${esc(g.cover)}" alt="" onerror="this.parentNode.classList.add('noimg');this.remove()">`
      : '';
    return `<button class="card focusable${g.cover ? '' : ' nocover'}" data-key="${esc(keyPrefix)}-${esc(g.id)}"
        data-action="edit" data-system="${esc(g._system || '')}" data-rom="${esc(g._rom || g.id)}" data-sys="${esc(g._system || '')}">
        <div class="cover">${g.cover ? cover : `<div class="placeholder">${esc(monogram(g.title))}</div>`}</div>
        <div class="card-title">${esc(g.title)}</div>
        <div class="card-meta">${esc(g._when || g.year || (g._sysname || ''))}</div>
      </button>`;
  }

  /* ---------------- 3D console models (systems grid) ---------------------- */
  const _d = (st) => `<i class="d" style="${st}"></i>`;
  const _p = (m) => {
    const st = `--w:${m.w}rem;--h:${m.h}rem;--d:${m.d}rem;--c:${m.c};` +
      `transform: translate(-50%,-50%) translate3d(${m.x || 0}rem, ${m.y || 0}rem, ${m.z || 0}rem)` +
      `${m.rx ? ` rotateX(${m.rx}deg)` : ''}${m.rz ? ` rotateZ(${m.rz}deg)` : ''}`;
    return `<i class="part" style="${st}">
      <i class="f front">${m.front || ''}</i><i class="f back"></i>
      <i class="f left"></i><i class="f right"></i>
      <i class="f top">${m.top || ''}</i><i class="f bottom">${m.bottom || ''}</i>
    </i>`;
  };
  const CM = {
    /* NES — light grey front-loader, charcoal cartridge door, cart standing in the slot */
    nes: { w: 8.4, h: 1.5, d: 6.2, c: '#d7d7d2',
      top: _d('left:14%;top:40%;width:72%;height:54%;background:#3a3a3f;border-radius:.05rem') +
           _d('left:18%;top:47%;width:64%;height:42%;background:#212125;border-radius:.04rem') +
           _d('left:18%;top:9%;width:64%;height:6%;background:rgba(0,0,0,.12)') +
           _d('left:18%;top:18%;width:64%;height:6%;background:rgba(0,0,0,.12)') +
           _d('left:18%;top:27%;width:64%;height:6%;background:rgba(0,0,0,.12)'),
      front: _d('left:0;top:0;width:100%;height:18%;background:rgba(0,0,0,.08)') +
             _d('left:8%;top:36%;width:13%;height:40%;background:#3b3b40;border-radius:.06rem') +
             _d('left:25%;top:36%;width:13%;height:40%;background:#3b3b40;border-radius:.06rem') +
             _d('left:60%;top:36%;width:10%;height:40%;background:#17171b;border-radius:.05rem') +
             _d('left:78%;top:36%;width:10%;height:40%;background:#17171b;border-radius:.05rem') +
             _d('left:51%;top:47%;width:.26rem;height:.26rem;background:#ff3b30;border-radius:50%;box-shadow:0 0 .4rem #ff3b30'),
      parts: [_p({ w: 2.7, h: 1.7, d: 0.45, c: '#e2e2dc', y: -1.55, z: 0.9,
        front: _d('left:9%;top:12%;width:82%;height:64%;background:#2a2a30;border-radius:.05rem') +
               _d('left:15%;top:20%;width:70%;height:24%;background:#c9302c;border-radius:.03rem') +
               _d('left:15%;top:50%;width:70%;height:10%;background:#b9b9b4'),
        top: _d('left:8%;top:16%;width:84%;height:68%;background:#cfcfca;border-radius:.04rem') })] },

    /* SNES — light grey, purple power/eject sliders, wide cart */
    snes: { w: 8.2, h: 1.9, d: 6.0, c: '#d2d2d0',
      top: _d('left:26%;top:28%;width:48%;height:44%;background:#2c2c31;border-radius:.05rem') +
           _d('left:30%;top:34%;width:40%;height:32%;background:#18181c;border-radius:.03rem') +
           _d('left:6%;top:30%;width:13%;height:34%;background:#574ec4;border-radius:.05rem') +
           _d('left:81%;top:30%;width:13%;height:34%;background:#574ec4;border-radius:.05rem') +
           _d('left:12%;top:82%;width:26%;height:8%;background:rgba(0,0,0,.14)') +
           _d('left:44%;top:82%;width:26%;height:8%;background:rgba(0,0,0,.14)'),
      front: _d('left:0;top:0;width:100%;height:20%;background:rgba(0,0,0,.07)') +
             _d('left:14%;top:38%;width:24%;height:26%;background:#2b2b30;border-radius:.05rem') +
             _d('left:60%;top:38%;width:24%;height:26%;background:#2b2b30;border-radius:.05rem') +
             _d('left:20%;top:44%;width:12%;height:14%;background:#0e0e11') +
             _d('left:66%;top:44%;width:12%;height:14%;background:#0e0e11'),
      parts: [_p({ w: 3.6, h: 1.45, d: 0.55, c: '#dcdcd8', y: -1.65, z: 0.8,
        front: _d('left:8%;top:12%;width:84%;height:66%;background:#3b3b42;border-radius:.05rem') +
               _d('left:14%;top:20%;width:72%;height:44%;background:#6a5bd0;border-radius:.03rem') +
               _d('left:14%;top:70%;width:72%;height:8%;background:#c8c8c4'),
        top: _d('left:8%;top:18%;width:84%;height:64%;background:#c8c8c4;border-radius:.04rem') })] },

    /* N64 — charcoal, four controller ports, dark cart with gold label band */
    n64: { w: 7.6, h: 1.9, d: 6.6, c: '#3c3c44',
      top: _d('left:28%;top:16%;width:44%;height:52%;background:#1c1c21;border-radius:.05rem') +
           _d('left:32%;top:22%;width:36%;height:40%;background:#101014;border-radius:.03rem') +
           _d('left:80%;top:26%;width:12%;height:30%;background:#2a2a31;border-radius:.05rem') +
           _d('left:82%;top:58%;width:8%;height:8%;background:#c9a227;border-radius:.04rem'),
      front: _d('left:0;top:0;width:100%;height:20%;background:rgba(0,0,0,.16)') +
             _d('left:8%;top:38%;width:15%;height:30%;background:#16161a;border-radius:.05rem') +
             _d('left:30%;top:38%;width:15%;height:30%;background:#16161a;border-radius:.05rem') +
             _d('left:52%;top:38%;width:15%;height:30%;background:#16161a;border-radius:.05rem') +
             _d('left:74%;top:38%;width:15%;height:30%;background:#16161a;border-radius:.05rem') +
             _d('left:12%;top:42%;width:7%;height:9%;background:#0a0a0c') +
             _d('left:34%;top:42%;width:7%;height:9%;background:#0a0a0c') +
             _d('left:56%;top:42%;width:7%;height:9%;background:#0a0a0c') +
             _d('left:78%;top:42%;width:7%;height:9%;background:#0a0a0c') +
             _d('left:94%;top:12%;width:.24rem;height:.24rem;background:#ff3b30;border-radius:50%;box-shadow:0 0 .4rem #ff3b30'),
      parts: [_p({ w: 2.9, h: 2.0, d: 0.5, c: '#4a4a52', y: -1.8, z: 0.5,
        front: _d('left:10%;top:10%;width:80%;height:64%;background:#2b2b32;border-radius:.05rem') +
               _d('left:16%;top:18%;width:68%;height:28%;background:#c9a227;border-radius:.03rem') +
               _d('left:16%;top:52%;width:68%;height:12%;background:#8f8f96'),
        top: _d('left:10%;top:20%;width:80%;height:60%;background:#3a3a42;border-radius:.04rem') })] },

    /* GameCube — indigo cube, round disc lid, four front ports, carry handle */
    gamecube: { w: 6.2, h: 4.2, d: 5.8, c: '#5b4fc4',
      top: _d('left:18%;top:16%;width:64%;height:68%;background:radial-gradient(circle at 42% 36%, #dedee6 0%, #b8b8c4 55%, #8e8e9c 100%);border-radius:50%') +
           _d('left:44%;top:42%;width:12%;height:16%;background:rgba(0,0,0,.35);border-radius:50%') +
           _d('left:30%;top:70%;width:40%;height:8%;background:rgba(0,0,0,.18);border-radius:.05rem'),
      front: _d('left:4%;top:14%;width:24%;height:34%;background:rgba(0,0,0,.18);border-radius:.08rem') +
             _d('left:8%;top:20%;width:16%;height:22%;background:#d9d9e2;border-radius:.06rem') +
             _d('left:60%;top:14%;width:.26rem;height:.26rem;background:#ff9f1c;border-radius:50%;box-shadow:0 0 .4rem #ff9f1c') +
             _d('left:6%;top:62%;width:20%;height:24%;background:#1b1b22;border-radius:.05rem') +
             _d('left:28%;top:62%;width:20%;height:24%;background:#1b1b22;border-radius:.05rem') +
             _d('left:50%;top:62%;width:20%;height:24%;background:#1b1b22;border-radius:.05rem') +
             _d('left:72%;top:62%;width:20%;height:24%;background:#1b1b22;border-radius:.05rem') +
             _d('left:10%;top:68%;width:12%;height:12%;background:#2f2f38') +
             _d('left:32%;top:68%;width:12%;height:12%;background:#2f2f38') +
             _d('left:54%;top:68%;width:12%;height:12%;background:#2f2f38') +
             _d('left:76%;top:68%;width:12%;height:12%;background:#2f2f38'),
      parts: [
        _p({ w: 0.55, h: 0.55, d: 1.5, c: '#46399e', x: -1.7, y: -1.45, z: -3.4 }),   /* handle loop */
        _p({ w: 0.55, h: 0.55, d: 1.5, c: '#46399e', x: 1.7, y: -1.45, z: -3.4 }),
        _p({ w: 3.95, h: 0.55, d: 0.55, c: '#46399e', y: -1.45, z: -4.05 }) ] },

    /* Wii — white slab on a grey stand, slot + blue light */
    wii: { w: 3.2, h: 6.0, d: 1.5, c: '#f1f1ee',
      top: _d('left:10%;top:14%;width:80%;height:72%;background:#e4e4df;border-radius:.12rem'),
      front: _d('left:8%;top:8%;width:84%;height:5%;background:#3b3b42;border-radius:.05rem') +
             _d('left:10%;top:86%;width:80%;height:4%;background:#d6d6d1') +
             _d('left:14%;top:22%;width:72%;height:3%;background:rgba(0,0,0,.1)') +
             _d('left:14%;top:30%;width:72%;height:3%;background:rgba(0,0,0,.1)') +
             _d('left:14%;top:38%;width:72%;height:3%;background:rgba(0,0,0,.1)') +
             _d('left:47%;top:52%;width:.26rem;height:.26rem;background:#39a7ff;border-radius:50%;box-shadow:0 0 .55rem #39a7ff'),
      parts: [_p({ w: 3.8, h: 0.4, d: 2.6, c: '#c9c9c6', y: 3.15, z: 0 })] },

    /* Game Boy (DMG) — grey brick, olive LCD, magenta A/B, speaker slots */
    gb: { w: 4.2, h: 6.6, d: 1.4, c: '#cfcfc4',
      top: _d('left:8%;top:20%;width:84%;height:60%;background:#c2c2b8;border-radius:.06rem'),
      front: _d('left:14%;top:9%;width:72%;height:35%;background:#33332e;border-radius:.14rem') +
             _d('left:18%;top:12%;width:64%;height:29%;background:linear-gradient(160deg,#4a6b4a,#243a2b);border-radius:.12rem') +
             _d('left:22%;top:15%;width:26%;height:5%;background:rgba(255,255,255,.18)') +
             _d('left:14%;top:58%;width:24%;height:8%;background:#2a2a2c;border-radius:.14rem') +
             _d('left:22%;top:50%;width:8%;height:22%;background:#2a2a2c;border-radius:.14rem') +
             _d('left:70%;top:54%;width:.72rem;height:.72rem;background:#b0407a;border-radius:50%') +
             _d('left:82%;top:62%;width:.72rem;height:.72rem;background:#b0407a;border-radius:50%') +
             _d('left:50%;top:86%;width:14%;height:4%;background:#2a2a2c;border-radius:.1rem') +
             _d('left:66%;top:86%;width:14%;height:4%;background:#2a2a2c;border-radius:.1rem') +
             _d('left:70%;top:74%;width:22%;height:4%;background:rgba(0,0,0,.22)') +
             _d('left:70%;top:80%;width:22%;height:4%;background:rgba(0,0,0,.22)') +
             _d('left:82%;top:13%;width:.22rem;height:.22rem;background:#ff3b30;border-radius:50%;box-shadow:0 0 .35rem #ff3b30') },

    /* Game Boy Color — purple shell, smaller screen bezel, coloured A/B */
    gbc: { w: 3.6, h: 5.8, d: 1.3, c: '#6f5cc0',
      top: _d('left:8%;top:20%;width:84%;height:60%;background:#6250b0;border-radius:.06rem'),
      front: _d('left:12%;top:10%;width:76%;height:33%;background:#2f2a3f;border-radius:.14rem') +
             _d('left:16%;top:13%;width:68%;height:27%;background:linear-gradient(160deg,#3e6a4c,#22372a);border-radius:.12rem') +
             _d('left:20%;top:16%;width:24%;height:5%;background:rgba(255,255,255,.18)') +
             _d('left:13%;top:58%;width:22%;height:7%;background:#26262b;border-radius:.12rem') +
             _d('left:20%;top:50%;width:8%;height:20%;background:#26262b;border-radius:.12rem') +
             _d('left:68%;top:53%;width:.66rem;height:.66rem;background:#2a2a30;border-radius:50%') +
             _d('left:80%;top:60%;width:.66rem;height:.66rem;background:#2a2a30;border-radius:50%') +
             _d('left:48%;top:86%;width:13%;height:4%;background:#26262b;border-radius:.1rem') +
             _d('left:64%;top:86%;width:13%;height:4%;background:#26262b;border-radius:.1rem') +
             _d('left:70%;top:74%;width:20%;height:3%;background:rgba(0,0,0,.2)') +
             _d('left:70%;top:79%;width:20%;height:3%;background:rgba(0,0,0,.2)') +
             _d('left:80%;top:14%;width:.22rem;height:.22rem;background:#ff3b30;border-radius:50%;box-shadow:0 0 .35rem #ff3b30') },

    /* Game Boy Advance — indigo horizontal brick, centre screen, D-pad + A/B */
    gba: { w: 8.0, h: 3.6, d: 1.4, c: '#4b4199',
      top: _d('left:10%;top:20%;width:18%;height:60%;background:#3d3482;border-radius:.08rem') +
           _d('left:72%;top:20%;width:18%;height:60%;background:#3d3482;border-radius:.08rem'),
      front: _d('left:25%;top:16%;width:50%;height:58%;background:#2b2b35;border-radius:.14rem') +
             _d('left:29%;top:20%;width:42%;height:50%;background:linear-gradient(160deg,#3f6a4d,#22372a);border-radius:.1rem') +
             _d('left:33%;top:24%;width:14%;height:6%;background:rgba(255,255,255,.18)') +
             _d('left:5%;top:35%;width:15%;height:10%;background:#26262c;border-radius:.1rem') +
             _d('left:10%;top:22%;width:6%;height:36%;background:#26262c;border-radius:.1rem') +
             _d('left:78%;top:44%;width:.62rem;height:.62rem;background:#26262c;border-radius:50%') +
             _d('left:86%;top:32%;width:.62rem;height:.62rem;background:#26262c;border-radius:50%') +
             _d('left:36%;top:84%;width:12%;height:5%;background:#26262c;border-radius:.1rem') +
             _d('left:52%;top:84%;width:12%;height:5%;background:#26262c;border-radius:.1rem'),
      parts: [_p({ w: 1.7, h: 0.35, d: 1.2, c: '#3d3482', x: -3.2, y: -1.95, z: -0.15 }) ,
              _p({ w: 1.7, h: 0.35, d: 1.2, c: '#3d3482', x: 3.2, y: -1.95, z: -0.15 }) ] },

    /* Nintendo DS — open clamshell: base + hinged lid at ~100deg */
    ds: { w: 6.2, h: 0.8, d: 4.4, c: '#b9b9c2', dy: 1.85,
      top: _d('left:20%;top:14%;width:60%;height:50%;background:#2c2c38;border-radius:.1rem') +
           _d('left:24%;top:18%;width:52%;height:42%;background:linear-gradient(160deg,#3c5a6e,#1c2c3a);border-radius:.06rem') +
           _d('left:4%;top:72%;width:16%;height:16%;background:#26262c;border-radius:.05rem') +
           _d('left:80%;top:72%;width:16%;height:16%;background:#26262c;border-radius:.05rem'),
      front: _d('left:14%;top:26%;width:24%;height:36%;background:#2a2a31;border-radius:.06rem') +
             _d('left:64%;top:30%;width:.24rem;height:.24rem;background:#39a7ff;border-radius:50%;box-shadow:0 0 .35rem #39a7ff'),
      parts: [
        _p({ w: 6.2, h: 0.7, d: 0.55, c: '#9c9ca6', y: -0.62, z: -2.05 }),                       /* hinge */
        _p({ w: 6.2, h: 0.5, d: 4.4, c: '#c6c6cf', y: -2.44, z: -2.74, rx: 100,
          top: _d('left:22%;top:16%;width:56%;height:66%;background:rgba(0,0,0,.10);border-radius:.2rem'),
          bottom: _d('left:14%;top:12%;width:72%;height:72%;background:#2c2c38;border-radius:.12rem') +
                  _d('left:19%;top:17%;width:62%;height:62%;background:linear-gradient(160deg,#3c5a6e,#1c2c3a);border-radius:.06rem') }) ] },

    /* PlayStation 2 — black slab, grooved lid, PS-blue badge, blue LED */
    ps2: { w: 8.8, h: 1.6, d: 6.2, c: '#1b1b20',
      top: _d('left:8%;top:12%;width:84%;height:7%;background:rgba(255,255,255,.09)') +
           _d('left:8%;top:24%;width:84%;height:7%;background:rgba(255,255,255,.09)') +
           _d('left:8%;top:36%;width:84%;height:7%;background:rgba(255,255,255,.09)') +
           _d('left:8%;top:48%;width:84%;height:7%;background:rgba(255,255,255,.09)') +
           _d('left:8%;top:60%;width:84%;height:7%;background:rgba(255,255,255,.09)') +
           _d('left:8%;top:72%;width:84%;height:7%;background:rgba(255,255,255,.09)') +
           _d('left:8%;top:84%;width:84%;height:8%;background:rgba(0,0,0,.35)'),
      front: _d('left:0;top:0;width:100%;height:18%;background:rgba(255,255,255,.07)') +
             _d('left:10%;top:36%;width:44%;height:38%;background:#0a0a0d;border-radius:.05rem') +
             _d('left:10%;top:36%;width:22%;height:38%;background:#141419;border-radius:.05rem') +
             _d('left:58%;top:38%;width:12%;height:30%;background:#2f6cff;border-radius:.05rem;box-shadow:0 0 .5rem rgba(47,108,255,.7)') +
             _d('left:74%;top:38%;width:16%;height:30%;background:#101014;border-radius:.05rem') +
             _d('left:80%;top:46%;width:.26rem;height:.26rem;background:#39a7ff;border-radius:50%;box-shadow:0 0 .4rem #39a7ff') },

    /* Sega Genesis — black box, ringed cart slot, gold + red badges */
    genesis: { w: 8.4, h: 1.8, d: 6.2, c: '#1c1c22',
      top: _d('left:26%;top:14%;width:48%;height:58%;background:#0d0d10;border-radius:1.6rem') +
           _d('left:31%;top:22%;width:38%;height:42%;background:#18181d;border-radius:1.2rem') +
           _d('left:16%;top:76%;width:26%;height:14%;background:#c8a74a;border-radius:.05rem') +
           _d('left:50%;top:76%;width:18%;height:14%;background:#c9282d;border-radius:.05rem') +
           _d('left:72%;top:78%;width:12%;height:10%;background:#3a3a42;border-radius:.05rem'),
      front: _d('left:0;top:0;width:100%;height:18%;background:rgba(255,255,255,.05)') +
             _d('left:8%;top:38%;width:16%;height:30%;background:#0b0b0e;border-radius:.05rem') +
             _d('left:28%;top:38%;width:16%;height:30%;background:#0b0b0e;border-radius:.05rem') +
             _d('left:52%;top:42%;width:22%;height:24%;background:#111115;border-radius:.05rem') +
             _d('left:82%;top:44%;width:.24rem;height:.24rem;background:#ff3b30;border-radius:50%;box-shadow:0 0 .4rem #ff3b30'),
      parts: [_p({ w: 3.0, h: 1.7, d: 0.55, c: '#26262c', y: -1.4, z: 0.2,
        front: _d('left:8%;top:10%;width:84%;height:70%;background:#15151a;border-radius:.05rem') +
               _d('left:16%;top:20%;width:68%;height:22%;background:#c9282d;border-radius:.03rem') +
               _d('left:16%;top:52%;width:68%;height:14%;background:#c8a74a;border-radius:.03rem'),
        top: _d('left:6%;top:20%;width:88%;height:60%;background:#1f1f25;border-radius:.04rem') })] },

    /* PlayStation — grey, round disc lid front-centre, POWER / OPEN buttons */
    psx: { w: 7.4, h: 1.9, d: 6.0, c: '#b9b9b9',
      top: _d('left:30%;top:14%;width:40%;height:70%;background:radial-gradient(circle at 40% 35%, #e6e6e6, #9a9aa2 72%);border-radius:50%') +
           _d('left:40%;top:26%;width:20%;height:40%;background:rgba(0,0,0,.18);border-radius:50%') +
           _d('left:8%;top:18%;width:14%;height:22%;background:#8f8f95;border-radius:.05rem') +
           _d('left:8%;top:46%;width:14%;height:22%;background:#8f8f95;border-radius:.05rem') +
           _d('left:84%;top:70%;width:.26rem;height:.26rem;background:#3ddc84;border-radius:50%;box-shadow:0 0 .4rem #3ddc84'),
      front: _d('left:8%;top:30%;width:36%;height:38%;background:#2b2b2e;border-radius:.05rem') +
             _d('left:56%;top:34%;width:14%;height:30%;background:#1c1c20;border-radius:.05rem') +
             _d('left:74%;top:34%;width:14%;height:30%;background:#1c1c20;border-radius:.05rem') },

    /* Dreamcast — white with its round VMU/lid window and orange swirl light */
    dreamcast: { w: 6.4, h: 2.5, d: 5.6, c: '#e6e6e2',
      top: _d('left:26%;top:16%;width:48%;height:56%;background:radial-gradient(circle at 40% 35%, #fbfbfb, #b9b9bd 72%);border-radius:50%') +
           _d('left:8%;top:64%;width:16%;height:14%;background:#f26a1b;border-radius:.14rem'),
      front: _d('left:12%;top:30%;width:22%;height:26%;background:#2b2b2e;border-radius:.05rem') +
             _d('left:40%;top:32%;width:14%;height:22%;background:#2b2b2e;border-radius:.05rem') +
             _d('left:76%;top:30%;width:.26rem;height:.26rem;background:#f26a1b;border-radius:50%;box-shadow:0 0 .4rem #f26a1b') },

    /* Sega Saturn — dark grey with round lid and teal accent */
    saturn: { w: 8.0, h: 2.3, d: 6.2, c: '#2b2b30',
      top: _d('left:30%;top:14%;width:40%;height:66%;background:radial-gradient(circle at 40% 35%, #d8d8dc, #8b8b93 72%);border-radius:50%') +
           _d('left:8%;top:28%;width:12%;height:30%;background:#3ad1c4;border-radius:.05rem'),
      front: _d('left:14%;top:32%;width:22%;height:24%;background:#0a0a0c;border-radius:.05rem') +
             _d('left:44%;top:32%;width:22%;height:24%;background:#0a0a0c;border-radius:.05rem') },

    /* PSP — slim black slab, wide screen, d-pad + face buttons */
    psp: { w: 6.6, h: 1.0, d: 2.6, c: '#1a1a1e',
      top: _d('left:26%;top:14%;width:48%;height:72%;background:linear-gradient(160deg,#243a4d,#0f1a24);border-radius:.08rem') +
           _d('left:8%;top:34%;width:14%;height:30%;background:rgba(255,255,255,.2);border-radius:.05rem'),
      front: _d('left:5%;top:24%;width:18%;height:50%;background:rgba(0,0,0,.5);border-radius:.05rem') +
             _d('left:77%;top:24%;width:18%;height:50%;background:rgba(0,0,0,.5);border-radius:.05rem') },

    /* fallback — generic black box */
    default: { w: 7.2, h: 2.2, d: 5.6, c: '#3a3a44',
      top: _d('left:20%;top:22%;width:60%;height:22%;background:#15151a;border-radius:.06rem') +
           _d('left:20%;top:60%;width:30%;height:14%;background:rgba(255,255,255,.2);border-radius:.06rem'),
      front: _d('left:12%;top:28%;width:36%;height:18%;background:#0b0b0e;border-radius:.06rem') +
             _d('left:80%;top:30%;width:.24rem;height:.24rem;background:#3ddc84;border-radius:50%;box-shadow:0 0 .4rem #3ddc84') },
  };
  window.__CM = CM;

  // systems that have a real 3D model (three.js + /static/models3d/<key>.glb)
  const MODEL_SYS = {};   // CSS-3D models only (three.js models parked; re-add keys to enable)

  function consoleModel(key) {
    const m = CM[key] || CM.default;
    const st = `--w:${m.w}rem;--h:${m.h}rem;--d:${m.d}rem;--c:${m.c}`;
    const dy = (m.dy || 0) + 'rem';   /* per-model vertical nudge (tall models, e.g. DS) */
    const parts = (m.parts || []).join('');
    return `<i class="console-shadow"></i>
      <div class="console-tilt" style="--dy:${dy}"><div class="console" style="${st}">
        <i class="f front">${m.front || ''}</i>
        <i class="f back"></i>
        <i class="f left"></i>
        <i class="f right"></i>
        <i class="f top">${m.top || ''}</i>
        <i class="f bottom"></i>
        ${parts}
      </div></div>`;
  }

  function renderHome() {
    const systems = DATA.systems || [];
    const withGames = systems.filter(s => s.count > 0);
    const total = systems.reduce((a, s) => a + s.count, 0);
    const hostOn = DATA.host && DATA.host.online;
    const emuOnly = DATA.mode === 'emulation';

    // Recently Played: DATA.recent is newest-first (server keeps 12), resolved to the library
    // game so the card gets its cover; entries whose game/system is gone are dropped.
    const gIndex = {};
    for (const s of systems) (s.games || []).forEach(g => { gIndex[`${s.key}|${g.rom}`] = { ...g, _system: s.key, _sysname: s.short, _rom: g.rom }; });
    const ago = (ts) => {
      if (!ts) return '';
      const d = Math.max(0, Math.floor(Date.now() / 1000) - ts);
      if (d < 60) return 'just now';
      const m = Math.floor(d / 60); if (m < 60) return `${m}m ago`;
      const h = Math.floor(m / 60); if (h < 24) return `${h}h ago`;
      const dd = Math.floor(h / 24); if (dd < 7) return `${dd}d ago`;
      return new Date(ts * 1000).toLocaleDateString();
    };
    const recentList = [];
    for (const r of (DATA.recent || [])) {
      const g = gIndex[`${r.system}|${r.rom}`];
      if (!g) continue;
      recentList.push({ ...g, title: g.title || r.title || g.rom, _when: ago(r.ts) });
    }

    // ---- diagonal cover carousels: Steam library (PLAY ON PC) + systems (GAMES) ----
    const shuffle = (arr) => {
      const a = arr.slice();
      for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
      return a;
    };
    const buildDiag = (rows) => rows.map((row, i) =>
      `<div class="diag-row r${i + 1}"><div class="diag-track">${row}${row}</div></div>`).join('');

    // PLAY ON PC: a random slice of the owner's Steam library, 4 rows x 8 covers
    const steamIds = shuffle((DATA.steam && DATA.steam.apps) || []);
    const steamCover = (id) => `https://cdn.akamai.steamstatic.com/steam/apps/${id}/library_600x900.jpg`;
    let pcDiag = '';
    if (steamIds.length) {
      const rows = [0, 1, 2, 3].map(r => {
        let out = '';
        for (let k = 0; k < 8; k++) {
          const id = steamIds[(r * 7 + k) % steamIds.length];
          out += `<span class="diag-item" style="background-image:url('${steamCover(id)}')"></span>`;
        }
        return out;
      });
      pcDiag = `<div class="diag-scene pc-diag" aria-hidden="true">${buildDiag(rows)}</div>`;
    }

    // LOCAL EMULATION: the systems configured in the app (cover + monogram), 3 rows x 5
    const sysTiles = withGames.map(s => {
      const g = (s.games || []).find(x => x.cover);
      return g ? `<span class="diag-item em" style="background-image:url('${esc(g.cover)}')"><b>${esc(s.short || s.name)}</b></span>` : '';
    }).filter(Boolean);
    let emDiag = '';
    if (sysTiles.length) {
      const rows = [0, 1, 2].map(r => {
        let out = '';
        for (let k = 0; k < 5; k++) out += sysTiles[(r * 2 + k) % sysTiles.length];
        return out;
      });
      emDiag = `<div class="diag-scene em-diag" aria-hidden="true">${buildDiag(rows)}</div>`;
    }

    // Two interface modes: hybrid = Moonlight (PLAY ON PC) + emulation; emulation = emulation only.
    const sideRow = `
            <div class="side-row">
              <button class="tile tile-small focusable" data-key="settings" data-action="open-settings">SETTINGS</button>
              <button class="tile tile-small focusable" data-key="power" data-action="open-power">POWER</button>
            </div>`;
    const gamesTile = (solo) =>
          `<button class="tile tile-games${solo ? ' tile-games-solo' : ''} focusable" data-key="games"${solo ? ' data-default="1"' : ''} data-action="open-systems">
              ${emDiag}
              <div class="tile-kicker">LOCAL EMULATION</div>
              <div class="tile-title">GAMES</div>
              <div class="tile-sub">${withGames.length} systems &middot; ${total} titles</div>
            </button>`;
    const hero = emuOnly
      ? `<div class="hero hero-emu">
          ${gamesTile(true)}
          ${sideRow}
        </div>`
      : `<div class="hero">
          <button class="tile tile-pc focusable${hostOn ? '' : ' offline'}" data-key="pc" data-default="1" data-action="play-pc">
            ${pcDiag}
            <div class="tile-kicker">STREAM FROM DESKTOP</div>
            <div class="tile-title">PLAY ON PC</div>
            <div class="tile-sub">Moonlight &middot; Steam Big Picture</div>
            <div class="tile-meta"><i class="dot ${hostOn ? 'on' : 'off'}"></i><span>${hostOn ? 'DESKTOP ONLINE' : 'DESKTOP OFFLINE'}</span></div>
          </button>
          <div class="side">
            ${gamesTile(false)}
            ${sideRow}
          </div>
        </div>`;
    $('#main').innerHTML = `
      <section class="home${emuOnly ? ' home-emu' : ''}">
        ${hero}
        ${recentList.length ? `<div class="strip-head">Recently Played</div>
        <div class="strip">${recentList.map(g => cardHTML(g, 'rec-' + g._system)).join('')}</div>` : ''}
      </section>`;
    scrollRestore(pendingScroll); pendingScroll = null;
    restoreFocus();
  }

  function renderSystems() {
    const systems = (DATA.systems || []).filter(s => s.count > 0);
    const total = systems.reduce((a, s) => a + s.count, 0);
    const cards = systems.map(s => {
      const coverGame = (s.games || []).find(g => g.cover);
      const bg = coverGame ? `style="background-image:url('${esc(coverGame.cover)}')"` : '';
      const has3d = !!MODEL_SYS[s.key];
      const stage = has3d
        ? `<div class="sys-stage" aria-hidden="true"><div class="console-poster" style="background-image:url('/static/models3d/${esc(s.key)}.webp')"></div></div>`
        : `<div class="sys-stage" aria-hidden="true">${consoleModel(s.key)}</div>`;
      return `<button class="sys-card focusable" data-key="sys-${esc(s.key)}" data-action="open-games" data-system="${esc(s.key)}"${has3d ? ` data-model="${esc(s.key)}"` : ''}>
        <div class="sys-bg" ${bg}></div><div class="sys-shade"></div>
        ${stage}
        <div class="z sys-top"><div class="sys-tag">${esc(s.short || s.name)}</div></div>
        <div class="z">
          <div class="sys-name">${esc(s.name)}</div>
          <div class="sys-count">${s.count} ${s.count === 1 ? 'title' : 'titles'}</div>
        </div>
      </button>`;
    }).join('');
    $('#main').innerHTML = `
      <div class="sys-wrap">
        <div class="games-head">
          <button class="backchip focusable" data-key="back" data-action="back">&#9664; HOME</button>
          <div class="view-title">LOCAL GAMES<span class="count">${systems.length} SYSTEMS &middot; ${total} TITLES</span></div>
        </div>
        ${systems.length ? `<div class="sys-grid">${cards}</div>` : `<div class="empty">No ROMs yet. Drop files into <b>~/roms/&lt;system&gt;/</b> or add them through the downloader.</div>`}
      </div>`;
    scrollRestore(pendingScroll); pendingScroll = null;
    restoreFocus();
  }

  function renderGames() {
    const s = (DATA.systems || []).find(x => x.key === sysKey);
    if (!s) { view = 'systems'; renderSystems(); return; }
    const cards = (s.games || []).map(g => cardHTML({ ...g, _system: s.key, _rom: g.rom, _sysname: s.short }, `g-${s.key}`)).join('');
    $('#main').innerHTML = `
      <div class="games-wrap">
        <div class="games-head">
          <button class="backchip focusable" data-key="back" data-action="back">&#9664; SYSTEMS</button>
          <div class="view-title">${esc(s.name)}<span class="count">${s.count} ${s.count === 1 ? 'TITLE' : 'TITLES'}</span></div>
        </div>
        ${s.count ? `<div class="cover-grid">${cards}</div>` : `<div class="empty">Nothing here yet.</div>`}
      </div>`;
    scrollRestore(pendingScroll); pendingScroll = null;
    restoreFocus();
  }


  /* ---------------- game metadata editor (select a card) ------------------ */
  function gameByRom(sys, rom) {
    const s = (DATA.systems || []).find(x => x.key === sys);
    const g = s && (s.games || []).find(x => x.rom === rom);
    return { sys: s, g };
  }

  function openEditor(sys, rom) {
    editSys = sys; editRom = rom;
    view = 'game';
    artSeq += 1;
    artState = { items: [], total: 0, offset: 0, loading: false, more: true, query: '', enabled: true, err: '' };
    render();
  }

  function renderGame() {
    const { sys, g } = gameByRom(editSys, editRom);
    if (!sys || !g) { view = sys ? 'games' : 'systems'; render(); return; }
    const cover = g.cover ? ` style="background-image:url('${esc(g.cover)}')"` : '';
    $('#main').innerHTML = `
      <div class="games-wrap edit-wrap">
        <div class="games-head">
          <button class="backchip focusable" data-key="back" data-action="back">&#9664; ${esc(sys.short || sys.name)}</button>
          <div class="view-title">GAME<span class="count">${esc(sys.name)} &middot; ${esc(editRom)}</span></div>
        </div>
        <div class="edit-body">
          <div class="edit-side">
            <div class="edit-cover${g.cover ? '' : ' none'}" id="edit-cover"${cover}></div>
            <button class="btn btn-primary focusable" data-key="play" data-default="1" data-action="launch"
              data-system="${esc(editSys)}" data-rom="${esc(editRom)}">&#9654; Play</button>
            <button class="btn focusable" data-key="save-meta" data-action="save-meta">Save metadata</button>
            <button class="btn focusable" data-key="refetch-art" data-action="refetch-art">Re-fetch artwork</button>
          </div>
          <div class="edit-main">
            <div class="edit-fields">
              <label class="cfg-field"><span>Title</span>
                <input id="ed-title" type="text" value="${esc(g.title || '')}" spellcheck="false" autocomplete="off"></label>
              <label class="cfg-field"><span>Year</span>
                <input id="ed-year" type="text" value="${esc(g.year || '')}" placeholder="1998" spellcheck="false" autocomplete="off"></label>
            </div>
            <div class="edit-search">
              <input id="ed-artq" type="text" value="${esc(g.title || '')}" placeholder="Search SteamGridDB for artwork" spellcheck="false" autocomplete="off">
              <button class="btn focusable" data-key="search-art" data-action="search-art">Search artwork</button>
            </div>
            <div class="section-head">Artwork <span id="art-count" class="art-count"></span></div>
            <div class="art-grid" id="art-grid"></div>
          </div>
        </div>
      </div>`;
    const grid = $('#art-grid');
    if (grid) grid.addEventListener('scroll', () => {
      if (grid.scrollTop + grid.clientHeight >= grid.scrollHeight - 150) loadArt(false);
    });
    paintArt();
    scrollRestore(pendingScroll); pendingScroll = null;
    restoreFocus();
    if (!artState.items.length && !artState.loading) loadArt(true);
  }

  function paintArt() {
    const grid = $('#art-grid');
    if (!grid) return;
    const count = $('#art-count');
    if (count) count.textContent = artState.total ? `${artState.items.length} / ${artState.total}` : '';
    if (!artState.items.length) {
      let msg = 'Loading artwork…';
      if (!artState.enabled) msg = 'Add a SteamGridDB API key in Settings → Configuration to fetch artwork.';
      else if (artState.err) msg = artState.err;
      else if (!artState.loading) msg = 'No artwork found — try searching a different title.';
      grid.innerHTML = `<div class="art-empty">${esc(msg)}</div>`;
      return;
    }
    let html = artState.items.map((it, i) => `
        <button class="art-tile focusable" data-key="art-${i}" data-action="use-art" data-idx="${i}" data-url="${esc(it.url)}">
          <img src="${esc(it.thumb || it.url)}" alt="" loading="lazy" onerror="this.onerror=null;this.src='${esc(it.url)}'">
        </button>`).join('');
    if (artState.more) html += `<button class="art-more focusable" data-key="art-more" data-action="more-art">${artState.loading ? 'Loading…' : 'Load more'}</button>`;
    grid.innerHTML = html;
  }

  async function loadArt(reset) {
    if (artState.loading) return;
    if (reset) { artState.items = []; artState.offset = 0; artState.total = 0; artState.err = ''; artState.more = true; }
    if (!artState.more && !reset) return;
    artState.loading = true;
    const seq = ++artSeq;
    const qEl = $('#ed-artq'), tEl = $('#ed-title');
    const q = ((qEl && qEl.value) || (tEl && tEl.value) || '').trim();
    try {
      const r = await fetch(`/api/art?system=${encodeURIComponent(editSys)}&rom=${encodeURIComponent(editRom)}&offset=${artState.offset || 0}&limit=15&q=${encodeURIComponent(q)}`);
      const j = await r.json();
      if (seq !== artSeq) return;
      artState.enabled = j.enabled !== false;
      artState.total = j.total || 0;
      artState.more = !!j.has_more;
      if (j.items && j.items.length) { artState.items = artState.items.concat(j.items); artState.offset = artState.items.length; }
      else artState.more = false;
    } catch (e) { artState.err = 'Artwork search failed.'; artState.more = false; }
    artState.loading = false;
    if (seq === artSeq) paintArt();
  }

  function resetArt() {
    artSeq += 1;
    artState = { items: [], total: 0, offset: 0, loading: false, more: true, query: '', enabled: true, err: '' };
    paintArt();
  }

  async function searchArt() { resetArt(); await loadArt(true); }

  async function saveMeta() {
    const t = (($('#ed-title') || {}).value || '').trim();
    const y = (($('#ed-year') || {}).value || '').trim();
    try {
      await fetch('/api/meta', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ system: editSys, rom: editRom, title: t, year: y }) });
    } catch (e) {}
    await tick(true);
    render();
    flashOverlay('Metadata saved', '', 'GAME');
  }

  async function refetchArt() {
    const t = (($('#ed-title') || {}).value || '').trim();
    flashOverlay('Searching SteamGridDB…', '', 'ARTWORK');
    let j = {};
    try {
      const r = await fetch('/api/art/refetch', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ system: editSys, rom: editRom, title: t }) });
      j = await r.json();
    } catch (e) { j = { error: 'Artwork lookup failed.' }; }
    if (j.error) { flashOverlay(j.error, '', 'ARTWORK'); return; }
    resetArt();
    await tick(true);
    render();
    loadArt(true);
    flashOverlay((j.matched || 'Matched') + (j.art ? ' — artwork set' : ' — no artwork found'), '', 'STEAMGRIDDB');
  }

  async function useArt(url) {
    flashOverlay('Applying artwork…', '', 'STEAMGRIDDB');
    let j = {};
    try {
      const r = await fetch('/api/art/use', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ system: editSys, rom: editRom, url }) });
      j = await r.json();
    } catch (e) { j = { error: 'Could not apply that artwork.' }; }
    if (j.error) { flashOverlay(j.error, '', 'ARTWORK'); return; }
    const cov = $('#edit-cover');
    if (cov && j.cover) { cov.style.backgroundImage = `url('${j.cover}')`; cov.classList.remove('none'); }
    await tick(true);
    flashOverlay('Artwork applied', '', 'STEAMGRIDDB');
  }

  /* the in-game-menu shortcut, worded for the pad that is actually connected */
  function menuGuide() {
    const name = ((DATA && DATA.pad_name) || (DATA && DATA.pads && DATA.pads.name) || '').trim();
    const low = name.toLowerCase();
    let combo = 'HOME + START';
    let label = 'Home / Guide + Start';
    let home = 'Home / Guide button';
    if (/nintendo|switch|joy-?con|pro controller/.test(low)) {
      combo = 'HOME + PLUS';
      label = 'HOME button + + (Plus)';
      home = 'HOME button';
    } else if (/playstation|dualsense|dualshock|sony|ps[345]|^wireless controller$/.test(low)) {
      combo = 'PS + OPTIONS';
      label = 'PS button + Options';
      home = 'PS button';
    } else if (/xbox|x-?input|microsoft/.test(low)) {
      combo = 'GUIDE + START';
      label = 'Xbox (Guide) button + Start';
      home = 'Xbox (Guide) button';
    } else if (/8bitdo/.test(low)) {
      // 8BitDo in XInput mode: the centre "guide" button is Home
      combo = 'GUIDE + START';
      label = 'Guide (Home) button + Start';
      home = 'Guide (Home) button';
    }
    return { name: name || 'No controller detected', combo, label, home };
  }

  function controllerGuideHTML() {
    const g = menuGuide();
    return `
        <div class="section-head">Controller</div>
        <div class="cfg-list">
          <div class="cfg-row" data-key="pad-guide">
            <span class="cfg-k">In-game menu <small>${esc(g.name)} &mdash; ${esc(g.label)}</small></span>
            <span class="cfg-v on">${esc(g.combo)}</span>
          </div>
          <div class="cfg-row" data-key="pad-power">
            <span class="cfg-k">Power menu <small>hold the ${esc(g.home)} on its own for 2 seconds</small></span>
            <span class="cfg-v">HOLD 2S</span>
          </div>
        </div>
        <div class="cfg-note">In-game menu: press <strong>${esc(g.label)}</strong> while a game runs or a Moonlight stream is live
          &rarr; <em>Back to game</em> / <em>Quit game</em> (or <em>Back to stream</em> / <em>Stop streaming</em>).
          Both buttons within ~0.8 s, either order. Power menu: hold the ${esc(g.home)} alone for 2 s &mdash; Start alone
          never opens it. Disable the in-game menu with <code>input.game_menu</code>.</div>`;
  }

  function renderSettings() {
    const si = DATA.sysinfo || {};
    const si2 = DATA.settings || {};
    const rows = [
      ['Host', si.hostname || 'bazzite'],
      ['Address', si.ip || ''],
      ...(DATA.mode === 'emulation' ? [] : [
        ['Moonlight host', (DATA.moonlight && DATA.moonlight.host) || ''],
        ['Moonlight app', (DATA.moonlight && DATA.moonlight.app) || ''],
      ]),
      ['Display', si.display || ''],
      ['Storage', si.disk || ''],
      ['Uptime', si.uptime || ''],
      ['Controllers', `${(DATA.pads && DATA.pads.count) || 0} connected`],
      ['Systems', `${(DATA.systems || []).filter(s => s.count > 0).length} with games`],
      ['Library', `${(DATA.systems || []).reduce((a, s) => a + s.count, 0)} titles`],
    ];
    const themeCards = THEMES.map(t => `
      <button class="theme-card focusable${t.key === theme ? ' active' : ''}" data-key="theme-${esc(t.key)}"
        data-action="set-theme" data-theme="${esc(t.key)}" data-preview-theme="${esc(t.key)}">
        <div class="swatch" style="background:${t.bg}; color:${t.fg}">
          <span class="sw-bar" style="background:${t.accent}"></span>
          <span class="sw-dots"><i style="background:${t.accent}"></i><i style="background:${t.fg};opacity:.45"></i></span>
          <span class="sw-title">UMBRA</span>
        </div>
        <div class="tname">${esc(t.name)}</div>
        <div class="tdesc">${esc(t.desc)}</div>
        ${t.key === theme ? '<span class="tcheck">&#10003; ACTIVE</span>' : ''}
      </button>`).join('');
    $('#main').innerHTML = `
      <div class="settings-wrap">
        <div class="games-head">
          <button class="backchip focusable" data-key="back" data-default="1" data-action="back">&#9664; HOME</button>
          <div class="view-title">SETTINGS</div>
        </div>
        <div class="section-head">Theme</div>
        <div class="theme-grid">${themeCards}</div>
        ${settingsConfigHTML()}
        ${controllerGuideHTML()}
        <div class="section-head">System</div>
        <div class="kv">${rows.map(r => `<div class="k">${esc(r[0])}</div><div class="v">${esc(r[1])}</div>`).join('')}</div>
        <div class="settings-actions">
          <button class="btn focusable" data-key="open-config" data-action="open-config">Edit configuration…</button>
          <button class="btn focusable" data-key="rescan" data-action="rescan">Rescan library</button>
        </div>
      </div>`;
    scrollRestore(pendingScroll); pendingScroll = null;
    restoreFocus();
  }

  /* ---------------- configuration (settings + config editor) ---------------- */
  function settingsConfigHTML() {
    const cfg = DATA.config || {};
    const ml = cfg.moonlight || {};
    const all = DATA.systems_all || [];
    const host = ml.host || '';
    const test = hostTest || (DATA.host && DATA.host.online ? 'ONLINE' : (host ? 'OFFLINE' : 'NO HOST'));
    const hybrid = DATA.mode !== 'emulation';
    return `
        <div class="section-head">Interface</div>
        <div class="cfg-list">
          <button class="cfg-row focusable" data-key="cfg-mode" data-action="toggle-mode">
            <span class="cfg-k">Hybrid mode <small>${hybrid ? 'Moonlight streaming + emulation on the home screen' : 'emulation only — streaming is hidden'}</small></span>
            <span class="cfg-v ${hybrid ? 'on' : 'off'}">${hybrid ? 'ON' : 'OFF'}</span>
          </button>
        </div>
        <div class="section-head">Artwork</div>
        <div class="cfg-list">
          ${(() => {
            const sg = cfg.sgdb || {};
            const on = !!(sg.api_key_set && sg.enabled !== false);
            return `<div class="cfg-row" data-key="cfg-sgdb">
              <span class="cfg-k">SteamGridDB <small>${on ? 'metadata + artwork auto-fill as games are added' : 'no API key yet — add one in Edit configuration'}</small></span>
              <span class="cfg-v ${on ? 'on' : 'off'}">${on ? 'ON' : 'OFF'}</span>
            </div>`;
          })()}
        </div>
        ${hybrid ? `
        <div class="section-head">Streaming (Moonlight)</div>
        <div class="cfg-list">
          <button class="cfg-row focusable" data-key="cfg-moonlight" data-action="toggle-moonlight">
            <span class="cfg-k">Play on PC <small>${esc(host || 'no host set — edit configuration')} &middot; ${esc(ml.app || '')}</small></span>
            <span class="cfg-v ${ml.enabled ? 'on' : 'off'}">${ml.enabled ? 'ON' : 'OFF'}</span>
          </button>
          <button class="cfg-row focusable" data-key="cfg-test" data-action="test-host">
            <span class="cfg-k">Test connection <small>${esc(host || 'set a Moonlight host first')}</small></span>
            <span class="cfg-v">${esc(test)}</span>
          </button>
        </div>` : ''}
        <div class="section-head">Systems &amp; emulators</div>
        <div class="sys-toggles">
          ${all.map(x => `<button class="sys-toggle focusable${x.enabled ? ' on' : ''}" data-key="tog-${esc(x.key)}"
            data-action="toggle-system" data-system="${esc(x.key)}" title="${esc(x.name)}">${esc(x.short)}</button>`).join('')}
        </div>
        <div class="cfg-note">Tap a system to switch its emulator on or off. All other options live in <code>${esc(cfg.config_path || 'config.json')}</code>.</div>`;
  }

  async function postConfig(patch) {
    try {
      const r = await fetch('/api/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ patch }) });
      const j = await r.json().catch(() => ({}));
      if (j.config) DATA.config = j.config;
      if (j.systems_all) DATA.systems_all = j.systems_all;
    } catch (e) { flashOverlay('Could not save configuration.'); }
    await tick(true);                       // pull fresh state, but keep the view exactly where it is
    if (view === 'settings') updateSettingsDOM();
  }

  // patch the values inside the rendered Settings screen instead of rebuilding it
  // (rebuilding resets scroll and flashes the focus ring)
  function updateSettingsDOM() {
    const modeRow = document.querySelector('.cfg-row[data-key="cfg-mode"]');
    if (modeRow) {
      const hybrid = DATA.mode !== 'emulation';
      const v = modeRow.querySelector('.cfg-v');
      if (v) { v.textContent = hybrid ? 'ON' : 'OFF'; v.className = 'cfg-v ' + (hybrid ? 'on' : 'off'); }
      const sm = modeRow.querySelector('small');
      if (sm) sm.textContent = hybrid ? 'Moonlight streaming + emulation on the home screen' : 'emulation only — streaming is hidden';
    }
    const ml = (DATA.config || {}).moonlight || {};
    const row = document.querySelector('.cfg-row[data-key="cfg-moonlight"]');
    if (row) {
      const v = row.querySelector('.cfg-v');
      if (v) { v.textContent = ml.enabled ? 'ON' : 'OFF'; v.className = 'cfg-v ' + (ml.enabled ? 'on' : 'off'); }
      const sm = row.querySelector('small');
      if (sm) sm.innerHTML = `${esc(ml.host || 'no host set — edit configuration')} &middot; ${esc(ml.app || '')}`;
    }
    const trow = document.querySelector('.cfg-row[data-key="cfg-test"]');
    if (trow) {
      const host = ml.host || '';
      const test = hostTest || (DATA.host && DATA.host.online ? 'ONLINE' : (host ? 'OFFLINE' : 'NO HOST'));
      const v = trow.querySelector('.cfg-v');
      if (v) v.textContent = test;
      const sm = trow.querySelector('small');
      if (sm) sm.textContent = host || 'set a Moonlight host first';
    }
    (DATA.systems_all || []).forEach(x => {
      const chip = document.querySelector('.sys-toggle[data-key="tog-' + x.key + '"]');
      if (chip) chip.classList.toggle('on', !!x.enabled);
    });
  }

  function toggleSystem(key) {
    const cur = (DATA.systems_all || []).find(x => x.key === key);
    const next = !(cur ? cur.enabled : true);
    postConfig({ systems: { [key]: next } });
  }

  function toggleMoonlight() {
    const ml = (DATA.config || {}).moonlight || {};
    postConfig({ moonlight: { enabled: !ml.enabled } });
  }

  async function toggleMode() {
    const next = (DATA.mode === 'emulation') ? 'hybrid' : 'emulation';
    await postConfig({ mode: next });
    if (view === 'settings') render();      // the Streaming section appears/disappears with the mode
  }

  async function testHost() {
    hostTest = 'TESTING…';
    if (view === 'settings') updateSettingsDOM();
    try {
      const r = await fetch('/api/test-host', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      const j = await r.json().catch(() => ({}));
      hostTest = j.online ? 'ONLINE' : 'OFFLINE';
    } catch (e) { hostTest = 'FAILED'; }
    if (view === 'settings') updateSettingsDOM();
  }

  function renderConfig() {
    const c = DATA.config || {};
    const ml = c.moonlight || {}, st = c.steam || {}, sg = c.sgdb || {};
    const field = (id, label, val, ph, type) => `
        <label class="cfg-field"><span>${esc(label)}</span>
          <input id="${id}" type="${type || 'text'}" value="${esc(val || '')}" placeholder="${esc(ph || '')}" spellcheck="false" autocomplete="off" autofocus="false">
        </label>`;
    $('#main').innerHTML = `
      <div class="settings-wrap">
        <div class="games-head">
          <button class="backchip focusable" data-key="back" data-default="1" data-action="back">&#9664; SETTINGS</button>
          <div class="view-title">CONFIGURATION<span class="count">${esc(c.config_path || '')}</span></div>
        </div>
        <div class="cfg-form">
          ${field('cf-room', 'Room name (top-bar label)', c.room_name, 'Living Room')}
          ${field('cf-host', 'Moonlight / Sunshine host (IP or hostname)', ml.host, '192.168.1.50')}
          ${field('cf-app', 'Moonlight app', ml.app, 'Steam Big Picture')}
          ${field('cf-mac', 'Wake-on-LAN MAC (optional)', ml.mac, 'aa:bb:cc:dd:ee:ff')}
          ${field('cf-port', 'Moonlight port', ml.port, '47989')}
          ${field('cf-roms', 'ROM folder', c.rom_root, '~/roms')}
          ${field('cf-sid', 'SteamID64 (optional — hero art)', st.steam_id, '')}
          ${field('cf-skey', 'Steam Web API key (optional)', '', st.api_key_set ? '•••• already set' : 'not set', 'password')}
          ${field('cf-sgdb', 'SteamGridDB API key (metadata + artwork)', '', sg.api_key_set ? '•••• already set' : 'not set', 'password')}
        </div>
        <div class="settings-actions">
          <button class="btn btn-primary focusable" data-key="cfg-save" data-action="save-config">Save configuration</button>
          <button class="btn focusable" data-key="back" data-action="back">Cancel</button>
        </div>
        <div class="cfg-note">The same values can be set from a shell: <code>launcher.py --set moonlight.host=192.168.1.50</code>
          or over HTTP: <code>POST /api/config</code>. See the README for the full config reference.</div>
      </div>`;
    scrollRestore(pendingScroll); pendingScroll = null;
    restoreFocus();
  }

  async function saveConfig() {
    const val = (id) => ((document.getElementById(id) || {}).value || '').trim();
    const patch = {
      room_name: val('cf-room') || 'Living Room',
      rom_root: val('cf-roms') || '~/roms',
      moonlight: {
        host: val('cf-host'), app: val('cf-app') || 'Steam Big Picture', mac: val('cf-mac'),
      },
      steam: { steam_id: val('cf-sid') },
    };
    const prt = parseInt(val('cf-port'), 10);
    if (prt) patch.moonlight.port = prt;
    const sk = val('cf-skey');
    if (sk) patch.steam.api_key = sk;
    const sgk = val('cf-sgdb');
    if (sgk) patch.sgdb = { api_key: sgk };
    await postConfig(patch);
    hostTest = '';
    flashOverlay('Configuration saved', '', 'SETTINGS');
    view = 'settings'; render();
  }

  /* keep the page where the user was: a re-render must not jump back to the top */
  function scrollSnapshot() {
    const out = [];
    $$('#main *').forEach(e => { if (e.scrollTop || e.scrollLeft) out.push([String(e.className || ''), e.scrollTop, e.scrollLeft]); });
    return out;
  }
  function scrollRestore(snap) {
    if (!snap || !snap.length) return;
    for (const [cls, st, sl] of snap) {
      const name = cls.split(' ').filter(Boolean)[0];
      if (!name) continue;
      const e = document.querySelector('#main .' + name);
      if (!e) continue;
      if (st) e.scrollTop = st;
      if (sl) e.scrollLeft = sl;
    }
  }

  function render() {
    try { if (window.Console3D) window.Console3D.detach(); } catch (e) {}
    if (pendingScroll === null) pendingScroll = scrollSnapshot();
    focusEl = null;
    if (!DATA) return;
    themePreview = null;
    applyTheme(theme);
    if (view === 'systems') renderSystems();
    else if (view === 'games') renderGames();
    else if (view === 'game') renderGame();
    else if (view === 'settings') renderSettings();
    else if (view === 'config') renderConfig();
    else renderHome();
    stagger();
  }

  // per-item animation index for the staggered entrance on cards
  function stagger() {
    let i = 0;
    $$('#main .card, #main .sys-card, #main .theme-card').forEach(el => {
      el.style.setProperty('--i', Math.min(i, 14));
      i += 1;
    });
  }

  /* ---------------- modal ---------------- */
  function modalItems(items, title, kicker) {
    $('#modal-title').textContent = title || 'MENU';
    $('#modal-kicker').textContent = kicker || 'MENU';
    $('#modal-items').innerHTML = items.map((it, i) =>
      `<button class="modal-item focusable${it.danger ? ' danger' : ''}" data-key="m-${i}" ${i === 0 ? 'data-default="1"' : ''}
        data-action="${esc(it.action)}" ${it.power ? `data-power="${esc(it.power)}"` : ''}>
        <span class="mi-icon">${esc(it.icon || '')}</span><span>${esc(it.label)}</span>
        ${it.sub ? `<span class="mi-sub">${esc(it.sub)}</span>` : ''}
      </button>`).join('');
    elModal.classList.remove('hidden');
    const first = $('#modal-items .focusable');
    if (first) setFocus(first);
  }
  /* ---------------- in-game menu (controller Home button) ---------------- */
  function postGameMenu(action) {
    try {
      fetch('/api/game-menu', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action }) });
    } catch (e) {}
  }
  function openGameMenu(b) {
    gameMenu = true;
    const moon = b && b.kind === 'moonlight';
    try { fetch('/api/log', { method: 'POST', body: 'gm-open seq=' + (b && b.menu_seq) + ' ' + (b && b.kind) + ' title=' + ((b && b.title) || '') }); } catch (e) {}
    hideOverlay();
    modalItems(moon ? [
      { label: 'Back to stream', icon: '\u25B6', action: 'resume-game', sub: 'resume' },
      { label: 'Stop streaming', icon: '\u23FB', action: 'quit-game', danger: true, sub: 'disconnect' },
    ] : [
      { label: 'Back to game', icon: '\u25B6', action: 'resume-game', sub: 'resume' },
      { label: 'Quit game', icon: '\u23FB', action: 'quit-game', danger: true, sub: 'close the game' },
    ], moon ? 'STREAM MENU' : 'GAME MENU', String((b && b.title) || 'PLAYING').toUpperCase());
    // the modal is on screen now: make sure the compositor really put the launcher in front
    try { fetch('/api/window', { method: 'POST', body: JSON.stringify({ action: 'present' }) }); } catch (e) {}
  }
  function closeGameMenu(resume) {
    gameMenu = false;
    try { fetch('/api/log', { method: 'POST', body: 'gm-close resume=' + !!resume }); } catch (e) {}
    closeModal();
    if (resume) postGameMenu('resume');
  }

  function openPowerModal() {
    modalItems([
      { label: 'Shut down', icon: '⏻', action: 'power', power: 'shutdown', sub: 'power off the box' },
      { label: 'Restart', icon: '⟳', action: 'power', power: 'restart', sub: 'reboot' },
      { label: 'Exit to desktop', icon: '▣', action: 'power', power: 'desktop', sub: 'Plasma' },
      { label: 'Cancel', icon: '✕', action: 'close-modal', sub: 'back' },
    ], 'POWER', 'SYSTEM MENU');
  }
  function openConfirm(power) {
    const label = power === 'restart' ? 'Restart now' : 'Shut down now';
    modalItems([
      { label, icon: power === 'restart' ? '⟳' : '⏻', action: 'power-do', power, danger: true },
      { label: 'Cancel', icon: '✕', action: 'open-power', sub: 'back' },
    ], power === 'restart' ? 'RESTART' : 'SHUT DOWN', 'CONFIRM');
  }
  function closeModal() {
    elModal.classList.add('hidden');
    $('#modal-items').innerHTML = '';
    // restore focus to what had it
    if (view === 'home' || view === 'systems' || view === 'games' || view === 'settings' || true) {
      const list = focusables();
      if (list.length) setFocus(list.find(e => e.dataset.key === lastFocus[view]) || list[0]);
    }
  }
  function modalOpen() { return !elModal.classList.contains('hidden'); }

  /* ---------------- actions ---------------- */
  async function activate(el) {
    if (!el) return;
    const a = el.dataset.action;
    confirmTone();
    if (a === 'play-pc') { launch({ kind: 'moonlight' }); return; }
    if (a === 'open-systems') { view = 'systems'; render(); return; }
    if (a === 'open-games') { sysKey = el.dataset.system; view = 'games'; render(); return; }
    if (a === 'open-settings') { view = 'settings'; render(); return; }
    if (a === 'set-theme') { commitTheme(el.dataset.theme); return; }
    if (a === 'open-power') { openPowerModal(); return; }
    if (a === 'close-modal') { closeModal(); return; }
    if (a === 'back') { goBack(); return; }
    if (a === 'launch') { launch({ kind: 'game', system: el.dataset.system, rom: el.dataset.rom }); return; }
    if (a === 'edit') { openEditor(el.dataset.system, el.dataset.rom); return; }
    if (a === 'use-art') { useArt(el.dataset.url); return; }
    if (a === 'more-art') { loadArt(false); return; }
    if (a === 'search-art') { searchArt(); return; }
    if (a === 'save-meta') { saveMeta(); return; }
    if (a === 'refetch-art') { refetchArt(); return; }
    if (a === 'power') {
      if (el.dataset.power === 'desktop') { doPower('desktop'); }
      else openConfirm(el.dataset.power);
      return;
    }
    if (a === 'power-do') { doPower(el.dataset.power); return; }
    if (a === 'rescan') {
      try { await fetch('/api/rescan', { method: 'POST' }); } catch (e) {}
      return;
    }
    if (a === 'quit-game') { closeGameMenu(false); postGameMenu('quit'); return; }
    if (a === 'resume-game') { closeGameMenu(true); return; }
    if (a === 'open-config') { view = 'config'; render(); return; }
    if (a === 'save-config') { await saveConfig(); return; }
    if (a === 'toggle-system') { toggleSystem(el.dataset.system); return; }
    if (a === 'toggle-moonlight') { toggleMoonlight(); return; }
    if (a === 'toggle-mode') { toggleMode(); return; }
    if (a === 'test-host') { await testHost(); return; }
  }

  function goBack() {
    if (modalOpen()) { if (gameMenu) closeGameMenu(true); else closeModal(); backTone(); return; }
    backTone();
    if (view === 'config') { view = 'settings'; render(); return; }
    if (view === 'game') { view = 'games'; render(); return; }
    if (view === 'games') { view = 'systems'; render(); return; }
    if (view === 'systems' || view === 'settings') { view = 'home'; render(); return; }
  }

  function cycleSystem(delta) {
    const systems = (DATA.systems || []).filter(s => s.count > 0);
    if (!systems.length) return;
    let i = systems.findIndex(s => s.key === sysKey);
    i = (i < 0 ? 0 : i) + delta;
    if (i < 0) i = systems.length - 1;
    if (i >= systems.length) i = 0;
    sysKey = systems[i].key; view = 'games'; render();
  }

  async function launch(payload) {
    if (DATA && DATA.busy) return;
    // optimistic overlay
    showOverlay({
      kicker: payload.kind === 'moonlight' ? 'CONNECTING' : 'LAUNCHING',
      title: payload.kind === 'moonlight' ? 'PLAY ON PC' : '',
      sub: payload.kind === 'moonlight' ? 'Contacting the desktop…' : 'Starting emulator…',
      icon: payload.kind === 'moonlight' ? 'MOONLIGHT' : 'LOCAL',
    });
    try {
      const r = await fetch('/api/launch', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok || j.error) {
        flashOverlay(j.error || 'Could not launch.');
      }
    } catch (e) { flashOverlay('Launch request failed.'); }
    setTimeout(() => { tick(); }, 350);
  }

  async function doPower(action) {
    try { await fetch('/api/power', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action }) }); } catch (e) {}
    if (action === 'desktop') { flashOverlay('Switching to desktop…', '', 'ONE MOMENT'); }
  }

  /* ---------------- overlay ---------------- */
  function showOverlay(o) {
    $('#overlay-kicker').textContent = o.kicker || '';
    $('#overlay-title').textContent = o.title || '';
    $('#overlay-sub').textContent = o.sub || '';
    $('#overlay-icon').textContent = o.icon || '';
    elOverlay.classList.remove('hidden');
  }
  function hideOverlay() { elOverlay.classList.add('hidden'); }
  function flashOverlay(msg, title, kicker) {
    showOverlay({ kicker: kicker || '', title: title || '', sub: msg || '' });
    setTimeout(() => { if (!(DATA && DATA.busy)) hideOverlay(); }, 2600);
  }
  const PHASES = {
    waking: ['WAKING THE DESKTOP', 'Sending a wake packet to the desktop PC', 'MOONLIGHT'],
    connecting: ['CONNECTING', 'Contacting the desktop…', 'MOONLIGHT'],
    streaming: ['STREAMING', 'Launching Moonlight — Steam Big Picture', 'MOONLIGHT'],
    starting: ['STARTING', '', 'LOCAL GAME'],
    playing: ['', '', 'LOCAL GAME'],
    power: ['POWER', '', 'SYSTEM'],
  };
  function syncOverlay() {
    const b = DATA && DATA.busy;
    const hint = $('#overlay-hint');
    if (!b) { if (hint) hint.innerHTML = ''; if (!elOverlay.dataset.hold) hideOverlay(); return; }
    if (b.menu) { if (hint) hint.innerHTML = ''; hideOverlay(); return; }   // game menu modal is showing instead
    const p = PHASES[b.phase] || ['', '', ''];
    showOverlay({
      kicker: p[0], title: b.title || p[1], sub: b.sub || p[1], icon: p[2],
    });
    if (hint) hint.innerHTML = (b.kind === 'moonlight') ? '<kbd>B</kbd>CANCEL' : '';
  }

  async function cancelBusy() {
    flashOverlay('Cancelling…', '', 'ONE MOMENT');
    try {
      await fetch('/api/cancel', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    } catch (e) {}
    setTimeout(tick, 250);
  }

  /* ---------------- chrome ---------------- */
  function updateChrome() {
    if (!DATA) return;
    const rn = document.getElementById('roomname');
    if (rn) rn.textContent = (DATA.room_name || 'Living Room').toUpperCase();
    const on = DATA.host && DATA.host.online;
    $('#hostchip').innerHTML = `<i class="dot ${on ? 'on' : 'off'}"></i><span>${on ? 'PC ONLINE' : 'PC OFFLINE'}</span>`;
    if (DATA.clock) $('#clock').textContent = DATA.clock;
    const pads = (DATA.pads && DATA.pads.count) || 0;
    const ph = $('#padhint');
    if (ph) {
      ph.textContent = pads ? (DATA.pads.name || 'CONTROLLER READY')
        : (DATA.pad_present ? 'PRESS A BUTTON ON YOUR CONTROLLER' : 'NO CONTROLLER');
      ph.classList.toggle('pad-on', !!pads);
    }
  }

  /* ---------------- state sync ---------------- */
  async function tick(skipRender) {
    try {
      const r = await fetch('/api/state', { cache: 'no-store' });
      if (!r.ok) return;
      const s = await r.json();
      DATA = s;
      document.body.classList.toggle('kiosk', !!s.kiosk);
      document.documentElement.dataset.mode = (s.mode === 'emulation') ? 'emulation' : 'hybrid';
      if (s.theme && s.theme !== theme) {
        theme = THEME_KEYS.includes(s.theme) ? s.theme : 'umbra';
        if (!themePreview) applyTheme(theme);
      }
      const covered = !!(s.busy && !modalOpen());   // a game/stream window is in front of the page
      if (!covered) { updateChrome(); syncOverlay(); }
      const nb = !!(s.nav && s.nav.bridge);
      if (nb !== NAV_BRIDGE) NAV_BRIDGE = nb;
      if (NAV_BRIDGE && !navStarted) {
        navStarted = true;
        navSince = (s.nav && s.nav.seq) || 0;
        navLoop();
      }
      if (s.busy && (s.busy.kind === 'game' || (s.busy.kind === 'moonlight' && s.busy.phase === 'streaming'))
          && s.busy.menu && s.busy.menu_seq !== lastMenuSeq) {
        lastMenuSeq = s.busy.menu_seq;
        if (!gameMenu) openGameMenu(s.busy);
      }
      if (s.rev !== lastRev) {
        lastRev = s.rev;
        if (!skipRender) pendingRender = true;
      }
      if (pendingRender && !s.busy && !skipRender) { pendingRender = false; render(); }
      if (s.notice && s.notice.id !== lastNoticeId) {
        lastNoticeId = s.notice.id;
        if (!s.busy) flashOverlay(s.notice.text);
      }
    } catch (e) {}
  }

  /* ---------------- input: keyboard ---------------- */
  window.addEventListener('keydown', (e) => {
    const tgt = e.target;
    if (tgt && (tgt.tagName === 'INPUT' || tgt.tagName === 'TEXTAREA' || tgt.tagName === 'SELECT' || tgt.isContentEditable)) {
      if (e.key === 'Escape') tgt.blur();
      return;                                    /* typing in a config field */
    }
    const k = e.key;
    let handled = true;
    if ((k === 'Escape' || k === 'Backspace') && DATA && DATA.busy && DATA.busy.kind === 'moonlight') { cancelBusy(); e.preventDefault(); return; }
    if (k === 'ArrowLeft') moveFocus('left');
    else if (k === 'ArrowRight') moveFocus('right');
    else if (k === 'ArrowUp') moveFocus('up');
    else if (k === 'ArrowDown') moveFocus('down');
    else if (k === 'Enter' || k === ' ') {
      if (modalOpen() || !elOverlay.classList.contains('hidden')) { /* modal items are focusables */ }
      if (modalOpen()) { activate(focusEl); } else if (!DATA || !DATA.busy) activate(focusEl);
    }
    else if (k === 'Escape' || k === 'Backspace') goBack();
    else if (k === 'm' || k === 'M' || k === 'F1') { if (!DATA || !DATA.busy) openPowerModal(); }
    else if (k === '[') cycleSystem(-1);
    else if (k === ']') cycleSystem(1);
    else if (k === 't' || k === 'T') { if (!DATA || !DATA.busy) cycleTheme(k === 'T' ? -1 : 1); }
    else handled = false;
    if (handled) e.preventDefault();
  });

  /* ---------------- input: mouse ---------------- */
  document.addEventListener('click', (e) => {
    const f = e.target.closest('.focusable');
    if (!f) return;
    if (DATA && DATA.busy && !modalOpen()) return;
    setFocus(f);
    activate(f);
  });

  /* ---------------- input: gamepad ---------------- */
  const gpState = { held: {}, prev: {}, connected: false, name: '', fresh: {} };
  const ACTIONS = { 0: 'select', 1: 'back', 2: 'x', 3: 'menu', 4: 'lb', 5: 'rb', 8: 'back', 9: 'start' };
  const ACTION_NAMES = ['select', 'back', 'x', 'menu', 'lb', 'rb', 'start'];

  function gpAction(act) {
    if (DATA && DATA.busy) {
      if (!modalOpen()) {
        if (act === 'back' && DATA.busy.kind === 'moonlight' && DATA.busy.phase !== 'streaming') { cancelBusy(); return; }
        if (act === 'back' && gameMenu) closeGameMenu(true);
        return;
      }
      // a modal is up (in-game menu): fall through so it can be navigated
    }
    switch (act) {
      case 'left': moveFocus('left'); break;
      case 'right': moveFocus('right'); break;
      case 'up': moveFocus('up'); break;
      case 'down': moveFocus('down'); break;
      case 'select': if (focusables().includes(focusEl)) activate(focusEl); break;
      case 'back': goBack(); break;
      // 'menu' (Y) and 'start' do nothing here: power menu = hold Home 2 s (pushed from the launcher),
      // and Start is half of the Home+Start in-game menu combo.
      case 'lb': if (view === 'games') cycleSystem(-1); break;
      case 'rb': if (view === 'games') cycleSystem(1); break;
    }
  }
  function gpRepeat(dir, down) {
    const h = gpState.held[dir] || { down: false, next: 0 };
    const now = performance.now();
    if (down && !h.down) { h.down = true; h.next = now + 420; gpAction(dir); }
    else if (!down) { h.down = false; }
    else if (h.down && now >= h.next) { h.next = now + 150; gpAction(dir); }
    gpState.held[dir] = h;
  }

  const padDown = (b) => !!(b && (b.pressed || b.value > 0.5));

  // Directions from one pad. Controllers are all over the map here:
  //  - standard mapping (XInput / DualShock / Switch Pro / 8BitDo): d-pad is buttons 12-15
  //  - lots of third-party pads expose the d-pad as a hat on a pair of axes (often 6/7, 8/9, sometimes 4/5)
  //  - left stick (axes 0/1) always works too
  // We read all of them and OR them together so any pad, mapped or not, can drive the menus.
  function readPadDirs(pad, out) {
    // With the launcher's evdev bridge running, directions come from /api/nav: WebKitGTK can't
    // see hat-axis d-pads (8BitDo Ultimate 2, Switch Pro) and its axis mapping folds triggers
    // onto the stick axes anyway — better to let evdev be the single source of truth.
    if (NAV_BRIDGE) return out;
    const b = pad.buttons || [];
    if (padDown(b[12])) out.up = true;
    if (padDown(b[13])) out.down = true;
    if (padDown(b[14])) out.left = true;
    if (padDown(b[15])) out.right = true;
    const ax = pad.axes || [];
    // hat axes: any axis pair past the two sticks (non-standard pads park the d-pad there)
    const startPair = (pad.mapping === 'standard') ? 6 : 2;
    for (let i = startPair; i + 1 < ax.length; i += 2) {
      const hx = ax[i] || 0, hy = ax[i + 1] || 0;
      if (hx < -0.6) out.left = true; else if (hx > 0.6) out.right = true;
      if (hy < -0.6) out.up = true; else if (hy > 0.6) out.down = true;
    }
    const lx = ax[0] || 0, ly = ax[1] || 0;
    if (lx < -0.55) out.left = true; else if (lx > 0.55) out.right = true;
    if (ly < -0.55) out.up = true; else if (ly > 0.55) out.down = true;
    return out;
  }

  function pollGamepads() {
    const pads = (navigator.getGamepads ? navigator.getGamepads() : []) || [];
    const live = [];
    for (const p of pads) if (p && p.connected) live.push(p);

    const connected = live.length > 0;
    const name = connected ? live.map(p => String(p.id || '').split('(')[0].trim()).filter(Boolean).join(' + ') || 'CONTROLLER' : '';
    if (connected !== gpState.connected || name !== gpState.name) {
      gpState.connected = connected; gpState.name = name;
      gpState.fresh = {}; gpState.prev = {};
      try {
        fetch('/api/pads', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ count: live.length, name: (live[0] && live[0].id) || '' }) });
      } catch (e) {}
      if (live.length) {
        try {
          fetch('/api/log', { method: 'POST', body: JSON.stringify({
            ev: 'pad', id: live.map(p => p.id).join(' | '), mapping: live.map(p => p.mapping).join(','),
            buttons: live.map(p => (p.buttons || []).length).join(','), axes: live.map(p => (p.axes || []).length).join(','),
            index: live.map(p => p.index).join(',') }) });
        } catch (e) {}
      }
    }
    if (!connected) {
      gpRepeat('left', false); gpRepeat('right', false); gpRepeat('up', false); gpRepeat('down', false);
      gpState.prev = {};
      return;
    }

    // merge every connected pad: any controller can drive the UI
    const dirs = { up: false, down: false, left: false, right: false };
    const acts = {};
    for (const pad of live) {
      const key = String(pad.index);
      const b = pad.buttons || [];
      let any = false;
      for (let i = 0; i < b.length; i++) { if (padDown(b[i])) { any = true; break; } }
      if (!any) for (const a of (pad.axes || [])) { if (Math.abs(a || 0) > 0.55) { any = true; break; } }
      // WebKit only starts reporting a pad after its first input — swallow that press
      // so the button used to wake the pad doesn't also activate something.
      if (gpState.fresh[key] === undefined) gpState.fresh[key] = true;
      if (gpState.fresh[key]) {
        if (any) {
          for (const [i, act] of Object.entries(ACTIONS)) gpState.prev[act] = padDown(b[i]);
          gpState.fresh[key] = false;
        }
        continue;
      }
      for (const [i, act] of Object.entries(ACTIONS)) if (padDown(b[i])) acts[act] = true;
      readPadDirs(pad, dirs);
    }

    for (const d of ['left', 'right', 'up', 'down']) gpRepeat(d, dirs[d]);

    for (const act of ACTION_NAMES) {
      const now = !!acts[act];
      if (now && !gpState.prev[act]) gpAction(act);
      gpState.prev[act] = now;
    }
  }

  /* ---- d-pad / stick navigation pushed by the launcher (evdev) ---- */
  function navActive() { return !DATA || !DATA.busy || modalOpen(); }
  async function navLoop() {
    while (true) {
      try {
        const r = await fetch('/api/nav?since=' + navSince, { cache: 'no-store' });
        const j = await r.json();
        if (j && typeof j.seq === 'number' && j.seq > navSince) {
          navSince = j.seq;
          if (j.dir === 'menu') {
            if (DATA && DATA.busy && !gameMenu) openGameMenu(DATA.busy);
          } else if (j.dir === 'power') {
            if (!modalOpen()) openPowerModal();
          } else if (j.dir && navActive()) moveFocus(j.dir);
        }
      } catch (e) {
        await new Promise(res => setTimeout(res, 500));
      }
    }
  }

  (function loop() {
    try { pollGamepads(); } catch (e) {}
    requestAnimationFrame(loop);
  })();

  window.__pollGamepads = pollGamepads; // debug hook
  // one-shot capability probe (logged to the launcher log)
  (function () {
    try {
      const c = document.createElement('canvas');
      const gl = c.getContext('webgl2') || c.getContext('webgl');
      let info = 'none';
      if (gl) {
        const dbg = gl.getExtension('WEBGL_debug_renderer_info');
        info = (gl.getParameter(gl.VERSION) || '') + ' | ' + (dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER));
      }
      fetch('/api/log', { method: 'POST', body: JSON.stringify({ ev: 'webgl', info }) });
    } catch (e) {}
  })();
  window.__gpDebug = gpState;
  window.addEventListener('gamepadconnected', () => { try { fetch('/api/log', { method: 'POST', body: 'gamepadconnected' }); } catch (e) {} });

  /* ---------------- boot ---------------- */
  (async function boot() {
    try { applyTheme(localStorage.getItem('umbra-theme') || localStorage.getItem('arcade-theme') || 'umbra'); } catch (e) {}
    await tick();
    /* adaptive state poll: 300 ms while the launcher is on screen, 800 ms while a game/stream covers it
       (the menu-open and direction events arrive on /api/nav anyway, so nobody waits on this) */
    (async function follow() {
      for (;;) {
        const coveredPoll = DATA && DATA.busy && !modalOpen();
        await new Promise(res => setTimeout(res, coveredPoll ? 800 : 300));
        await tick();
      }
    })();
  })();
})();
