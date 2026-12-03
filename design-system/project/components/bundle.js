/* @ds-bundle: {"format":4,"namespace":"Heckle","components":[{"name":"Logo"},{"name":"LogoMark"},{"name":"Icon"},{"name":"Button"},{"name":"Badge"},{"name":"Verdict"},{"name":"Severity"},{"name":"LiveStatus"},{"name":"Eyebrow"},{"name":"Frame"},{"name":"NumberedCard"},{"name":"StatTile"},{"name":"Tabs"},{"name":"Field"},{"name":"TopNav"},{"name":"SideNav"},{"name":"Highlight"},{"name":"TranscriptTurn"},{"name":"Receipt"},{"name":"Waveform"},{"name":"VoiceOrb"},{"name":"HecklerCard"},{"name":"RunTable"},{"name":"FixCompare"},{"name":"Meter"},{"name":"Skeleton"},{"name":"BootLoader"},{"name":"CallLoader"},{"name":"JudgingLoader"}]} */
(function () {
  var React = window.React;
  var h = React.createElement;
  var useState = React.useState, useEffect = React.useEffect, useRef = React.useRef, useLayoutEffect = React.useLayoutEffect;

  function cx() { return Array.prototype.filter.call(arguments, Boolean).join(' '); }
  function omit(o, keys) { var r = {}; for (var k in o) { if (Object.prototype.hasOwnProperty.call(o, k) && keys.indexOf(k) < 0) r[k] = o[k]; } return r; }
  function reduced() { return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); }

  /* Run a GSAP animation scoped to an element; reverted on unmount; skipped without GSAP or with reduced motion. */
  function useGsap(fn, deps) {
    var ref = useRef(null);
    useEffect(function () {
      var g = window.gsap;
      if (!g || !ref.current || reduced()) return undefined;
      var ctx = g.context(function () { fn(g, ref.current); }, ref.current);
      return function () { ctx.revert(); };
    }, deps || []);
    return ref;
  }

  /* ---------------- Icon ---------------- */
  var PATHS = {
    check: 'M4.5 12.5l4.5 4.5L19.5 6.5',
    cross: 'M6.5 6.5l11 11M17.5 6.5l-11 11',
    question: 'M9.4 9.2a2.7 2.7 0 1 1 3.9 2.4c-.8.4-1.3 1-1.3 1.9v.4M12 17.6h.01',
    dash: 'M6 12h12',
    alert: 'M12 4.5l8.5 15h-17L12 4.5zM12 10.5v4M12 17.3h.01',
    play: 'M8.5 5.8v12.4L18.5 12 8.5 5.8z',
    pause: 'M9 5.5v13M15 5.5v13',
    phone: 'M6 4h3.2l1.6 4.2-2.1 1.3a10.5 10.5 0 0 0 5.8 5.8l1.3-2.1L20 14.8V18a2 2 0 0 1-2 2A15.9 15.9 0 0 1 4 6a2 2 0 0 1 2-2z',
    arrow: 'M5 12h14M13.5 6.5L19 12l-5.5 5.5',
    lock: 'M7.5 10.5V8a4.5 4.5 0 0 1 9 0v2.5M6 10.5h12v9.5H6z',
    mic: 'M12 3.5a3 3 0 0 0-3 3V12a3 3 0 0 0 6 0V6.5a3 3 0 0 0-3-3zM5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5',
    grid: 'M4.5 4.5h6v6h-6zM13.5 4.5h6v6h-6zM4.5 13.5h6v6h-6zM13.5 13.5h6v6h-6z',
    list: 'M4.5 6.5h15M4.5 12h15M4.5 17.5h9',
    user: 'M12 12a3.8 3.8 0 1 0 0-7.6 3.8 3.8 0 0 0 0 7.6zM4.5 20a7.5 7.5 0 0 1 15 0',
    users: 'M9 11.5a3.3 3.3 0 1 0 0-6.6 3.3 3.3 0 0 0 0 6.6zM2.8 19.5a6.2 6.2 0 0 1 12.4 0M15.5 5.2a3.3 3.3 0 0 1 0 6.1M17.6 13.6a6.2 6.2 0 0 1 3.6 5.9',
    report: 'M6.5 3.5h8l4 4v13h-12zM14 3.5V8h4.5M9.5 12.5h6M9.5 16h4',
    settings: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.2 13.5l1.3 1-1.8 3.1-1.6-.5a7 7 0 0 1-2 1.2l-.3 1.7h-3.6l-.3-1.7a7 7 0 0 1-2-1.2l-1.6.5-1.8-3.1 1.3-1a7 7 0 0 1 0-3l-1.3-1 1.8-3.1 1.6.5a7 7 0 0 1 2-1.2l.3-1.7h3.6l.3 1.7a7 7 0 0 1 2 1.2l1.6-.5 1.8 3.1-1.3 1a7 7 0 0 1 0 3z',
    wave: 'M3.5 12h2M7.5 8.5v7M11.5 5v14M15.5 9v6M19.5 11v2',
    bolt: 'M13 3.5L5.5 13.5H12l-1 7 7.5-10H12l1-7z',
    flag: 'M5.5 20.5v-16h11l-2 4 2 4h-11',
    plus: 'M12 5v14M5 12h14',
    chevron: 'M9 6l6 6-6 6',
    search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4',
    share: 'M8.6 13.5l6.8 4M15.4 6.5l-6.8 4M18 8a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM6 14.5A2.5 2.5 0 1 0 6 9.5a2.5 2.5 0 0 0 0 5zM18 21a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z'
  };
  function Icon(p) {
    var s = p.size || 16;
    return h('svg', {
      className: cx('hk-icon', p.className), width: s, height: s, viewBox: '0 0 24 24', fill: 'none',
      stroke: 'currentColor', strokeWidth: p.strokeWidth || 1.75, strokeLinecap: 'round', strokeLinejoin: 'round',
      'aria-hidden': p.title ? undefined : true, role: p.title ? 'img' : undefined
    }, p.title ? h('title', null, p.title) : null, h('path', { d: PATHS[p.name] || PATHS.dash }));
  }

  /* ---------------- Logo ---------------- */
  /* The mark: an "H" made of two channels (heckler and agent) joined by a waveform: the heckle. */
  var WAVE_D = 'M12 16 L13.6 16 L15 11.6 L17 20.4 L18.4 16 L20 16';
  function LogoMark(p) {
    var size = p.size || 32;
    var mode = p.animate; /* undefined | 'intro' | 'loop' */
    var ref = useGsap(function (g, el) {
      var bars = el.querySelectorAll('.hk-mark__bar');
      var wave = el.querySelector('.hk-mark__wave');
      var len = wave.getTotalLength ? wave.getTotalLength() : 20;
      g.set(wave, { strokeDasharray: len, strokeDashoffset: len });
      g.set(bars, { transformOrigin: '50% 100%' });
      if (mode === 'loop') {
        var tl = g.timeline({ repeat: -1, repeatDelay: 0.15, defaults: { ease: 'power2.inOut' } });
        tl.fromTo(bars[0], { scaleY: 0.35 }, { scaleY: 1, duration: 0.32 })
          .to(wave, { strokeDashoffset: 0, duration: 0.36, ease: 'power2.out' }, '-=0.08')
          .fromTo(bars[1], { scaleY: 0.35 }, { scaleY: 1, duration: 0.32 }, '-=0.14')
          .to(bars[0], { scaleY: 0.55, duration: 0.24 }, '+=0.12')
          .to(bars[0], { scaleY: 1, duration: 0.24 })
          .to(wave, { strokeDashoffset: -len, duration: 0.36, ease: 'power2.in' }, '+=0.2')
          .to(bars, { scaleY: 0.35, duration: 0.28, stagger: 0.08 }, '-=0.2');
      } else if (mode === 'intro') {
        g.timeline({ defaults: { ease: 'power3.out' } })
          .from(el.querySelector('.hk-mark__tile'), { scale: 0.6, opacity: 0, transformOrigin: '50% 50%', duration: 0.4 })
          .fromTo(bars, { scaleY: 0 }, { scaleY: 1, duration: 0.45, stagger: 0.1, ease: 'back.out(2)' }, '-=0.15')
          .to(wave, { strokeDashoffset: 0, duration: 0.5 }, '-=0.2');
      } else {
        g.set(wave, { strokeDashoffset: 0 });
      }
    }, [mode]);
    return h('svg', {
      ref: ref, className: cx('hk-mark', p.tone === 'night' && 'hk-mark--night', p.fixed && 'hk-mark--fixed', p.className),
      width: size, height: size, viewBox: '0 0 32 32', role: 'img', 'aria-label': p.label || 'Heckle'
    },
      h('rect', { className: 'hk-mark__tile', x: 0, y: 0, width: 32, height: 32, rx: 8 }),
      h('rect', { className: 'hk-mark__bar', x: 7, y: 7, width: 5, height: 18, rx: 2.5 }),
      h('rect', { className: 'hk-mark__bar', x: 20, y: 7, width: 5, height: 18, rx: 2.5 }),
      h('path', { className: 'hk-mark__wave', d: WAVE_D, strokeWidth: 2.4 })
    );
  }
  function Logo(p) {
    var size = p.size || 28;
    var Tag = p.href ? 'a' : 'span';
    return h(Tag, { className: cx('hk-logo', p.tone === 'night' && 'hk-logo--night', p.className), href: p.href, 'aria-label': 'Heckle' },
      h(LogoMark, { size: size, tone: p.tone, animate: p.animate, label: '' }),
      p.markOnly ? null : h('span', { className: 'hk-logo__word', style: { fontSize: Math.round(size * 0.82) + 'px' } }, 'heckle'));
  }

  /* ---------------- Button ---------------- */
  function Meter(p) {
    return h('span', { className: cx('hk-meter', p.className), role: 'status', 'aria-label': p.label || 'Loading', style: p.color ? { color: p.color } : undefined },
      h('i'), h('i'), h('i'), h('i'));
  }
  function Button(p) {
    var variant = p.variant || 'secondary', size = p.size || 'm';
    var rest = omit(p, ['variant', 'size', 'icon', 'iconRight', 'arrow', 'loading', 'children', 'className']);
    return h('button', Object.assign({ type: 'button' }, rest, {
      className: cx('hk-btn', 'hk-btn--' + variant, 'hk-btn--' + size, p.loading && 'is-loading', p.className),
      'aria-busy': p.loading ? true : undefined
    }),
      p.loading ? h(Meter, { label: 'Working' }) : null,
      p.icon ? h('span', { style: { display: 'inline-flex' } }, h(Icon, { name: p.icon })) : null,
      h('span', null, p.children),
      p.iconRight ? h('span', { style: { display: 'inline-flex' } }, h(Icon, { name: p.iconRight })) : null,
      p.arrow ? h('span', { className: 'hk-btn__arrow', style: { display: 'inline-flex' } }, h(Icon, { name: 'arrow' })) : null);
  }

  /* ---------------- Badge / Verdict / Severity ---------------- */
  function Badge(p) {
    return h('span', { className: cx('hk-badge', 'hk-badge--' + (p.tone || 'neutral'), p.className) },
      p.icon ? h(Icon, { name: p.icon, size: 14, strokeWidth: 2 }) : null, p.children);
  }
  var VERDICTS = {
    pass: { label: 'Pass', tone: 'pass', icon: 'check' },
    fail: { label: 'Fail', tone: 'fail', icon: 'cross' },
    inconclusive: { label: 'Inconclusive', tone: 'hatch', icon: 'question' },
    consistent: { label: 'Consistent', tone: 'pass', icon: 'check' },
    contradicted: { label: 'Contradicted', tone: 'fail', icon: 'cross' },
    unverified: { label: 'Unverified', tone: 'warn', icon: 'question' },
    'fix-verified': { label: 'Fix verified', tone: 'lime', icon: 'check' },
    'still-failing': { label: 'Still failing', tone: 'fail', icon: 'cross' },
    'new-failure': { label: 'New failure', tone: 'warn', icon: 'alert' },
    'no-answer': { label: 'No answer', tone: 'neutral', icon: 'phone' },
    'couldnt-connect': { label: "Couldn't connect", tone: 'neutral', icon: 'phone' }
  };
  function Verdict(p) {
    var v = VERDICTS[p.outcome] || VERDICTS.inconclusive;
    var ref = useGsap(function (g, el) {
      if (!p.animate) return;
      g.from(el, { scale: 0.7, opacity: 0, duration: 0.45, ease: 'back.out(2.2)', delay: p.delay || 0 });
    }, [p.animate, p.outcome]);
    return h('span', { ref: ref, className: cx('hk-verdict', 'hk-verdict--' + v.tone, p.size === 'l' && 'hk-verdict--l', p.className) },
      h(Icon, { name: v.icon, size: p.size === 'l' ? 16 : 14, strokeWidth: 2.25 }), p.children || v.label);
  }
  function Severity(p) {
    var level = p.level || 'low';
    var n = { critical: 4, high: 3, medium: 2, low: 1 }[level] || 1;
    var bars = [];
    for (var i = 0; i < 4; i++) bars.push(h('i', { key: i, className: i < n ? 'on' : '' }));
    return h('span', { className: 'hk-sev hk-sev--' + level, title: 'Severity: ' + level },
      h('span', { className: 'hk-sev__bars', 'aria-hidden': true }, bars), level.toUpperCase());
  }

  /* ---------------- LiveStatus ---------------- */
  var LIVE = { queued: 'Queued', dialing: 'Dialing', 'in-call': 'In call', judging: 'Judging', done: 'Done', 'no-answer': 'No answer', 'couldnt-connect': "Couldn't connect", 'timed-out': 'Timed out', cancelled: 'Cancelled' };
  function LiveStatus(p) {
    var s = p.state || 'queued';
    return h('span', { className: 'hk-live hk-live--' + s, role: 'status' }, h('i', { className: 'hk-live__dot', 'aria-hidden': true }), p.children || LIVE[s] || s);
  }

  /* ---------------- Eyebrow / Frame / NumberedCard ---------------- */
  function Eyebrow(p) {
    return h('div', { className: cx('hk-eyebrow', p.className) }, p.index ? h('span', { className: 'hk-eyebrow__n' }, p.index) : null, h('span', null, p.children));
  }
  function Frame(p) {
    var ticks = p.ticks === false ? null : [h('i', { key: 'tl', className: 'hk-tick hk-tick--tl' }), h('i', { key: 'tr', className: 'hk-tick hk-tick--tr' }), h('i', { key: 'bl', className: 'hk-tick hk-tick--bl' }), h('i', { key: 'br', className: 'hk-tick hk-tick--br' })];
    return h('div', { className: cx('hk-frame', p.tone === 'night' && 'hk-frame--night', p.bare && 'hk-frame--bare', p.className), style: p.style },
      p.stipple ? h('div', { className: 'hk-stipple', 'aria-hidden': true }) : null,
      ticks,
      p.label ? h('div', { className: 'hk-frame__label' }, h(Eyebrow, { index: p.labelIndex }, p.label)) : null,
      p.children);
  }
  function NumberedCard(p) {
    return h('div', { className: cx('hk-ncard', p.flat && 'hk-ncard--flat', p.className) },
      h(Eyebrow, { index: p.index }, p.eyebrow || ''),
      p.icon ? h('div', { style: { color: 'var(--ink)' } }, h(Icon, { name: p.icon, size: 28, strokeWidth: 1.5 })) : null,
      h('h3', { className: 'hk-ncard__title' }, p.title),
      p.children ? h('p', { className: 'hk-ncard__body' }, p.children) : null,
      p.meta ? h('div', { className: 'hk-ncard__meta' }, p.meta) : null);
  }

  /* ---------------- StatTile (count-up) ---------------- */
  function StatTile(p) {
    var num = typeof p.value === 'number';
    var decimals = p.decimals || 0;
    var st = useState(num && p.countUp && !reduced() && window.gsap ? 0 : p.value);
    var shown = st[0], setShown = st[1];
    useEffect(function () {
      if (!num || !p.countUp || !window.gsap || reduced()) { setShown(p.value); return undefined; }
      var o = { v: 0 };
      var tw = window.gsap.to(o, { v: p.value, duration: 1.1, ease: 'power3.out', delay: p.delay || 0, onUpdate: function () { setShown(o.v); } });
      return function () { tw.kill(); };
    }, [p.value]);
    var txt = num ? Number(shown).toFixed(decimals) : shown;
    return h('div', { className: cx('hk-stat', p.tone === 'lime' && 'hk-stat--lime', p.className) },
      h(Eyebrow, { index: p.index }, p.label),
      h('div', { className: 'hk-stat__value' }, txt, p.unit ? h('span', { className: 'hk-stat__unit' }, p.unit) : null),
      p.delta ? h('div', { className: cx('hk-stat__delta', p.deltaTone && 'hk-stat__delta--' + p.deltaTone) }, p.delta) : null);
  }

  /* ---------------- Tabs (sliding lime indicator) ---------------- */
  function Tabs(p) {
    var items = p.items || [];
    var st = useState(p.defaultValue || (items[0] && items[0].id));
    var val = p.value !== undefined ? p.value : st[0];
    var wrap = useRef(null), ind = useRef(null);
    useLayoutEffect(function () {
      var w = wrap.current, i = ind.current;
      if (!w || !i) return;
      var btn = w.querySelector('.hk-tab.is-active');
      if (!btn) return;
      i.style.width = btn.offsetWidth + 'px';
      i.style.transform = 'translateX(' + (btn.offsetLeft - 3) + 'px)';
    });
    return h('div', { ref: wrap, className: cx('hk-tabs', p.className), role: 'tablist', 'aria-label': p.label },
      h('span', { ref: ind, className: 'hk-tabs__ind', 'aria-hidden': true }),
      items.map(function (it) {
        var on = it.id === val;
        return h('button', {
          key: it.id, type: 'button', role: 'tab', 'aria-selected': on, className: cx('hk-tab', on && 'is-active'),
          onClick: function () { st[1](it.id); if (p.onChange) p.onChange(it.id); }
        }, it.icon ? h(Icon, { name: it.icon }) : null, h('span', null, it.label), it.count != null ? h('span', { className: 'hk-tab__count' }, it.count) : null);
      }));
  }

  /* ---------------- Field ---------------- */
  function Field(p) {
    var id = p.id || ('hk-f-' + String(p.label || 'field').toLowerCase().replace(/[^a-z0-9]+/g, '-'));
    var rest = omit(p, ['label', 'hint', 'error', 'id', 'mono', 'className']);
    return h('label', { className: cx('hk-field', p.error && 'has-error', p.className), htmlFor: id },
      p.label ? h('span', { className: 'hk-field__label' }, p.label) : null,
      h('input', Object.assign({ id: id, className: cx('hk-input', p.mono && 'hk-input--mono'), 'aria-invalid': p.error ? true : undefined }, rest)),
      p.error ? h('span', { className: 'hk-field__error' }, h(Icon, { name: 'alert', size: 14 }), p.error) : (p.hint ? h('span', { className: 'hk-field__hint' }, p.hint) : null));
  }

  /* ---------------- Navigation ---------------- */
  function TopNav(p) {
    var links = p.links || ['Product', 'Hecklers', 'Receipts', 'Pricing', 'Docs'];
    return h('header', { className: cx('hk-topnav', p.className) },
      h(Logo, { size: 26, animate: p.animateLogo ? 'intro' : undefined }),
      h('nav', { className: 'hk-topnav__links', 'aria-label': 'Main' }, links.map(function (l) { return h('a', { key: l, className: 'hk-link', href: '#' }, l); })),
      h('div', { className: 'hk-topnav__actions' }, h(Button, { variant: 'ghost', size: 's' }, 'Log in'), h(Button, { variant: 'primary', size: 's', arrow: true }, p.cta || 'Get heckled')));
  }
  function SideNav(p) {
    var groups = p.groups || [
      { label: 'Test', items: [{ id: 'agents', label: 'Agents', icon: 'phone' }, { id: 'gauntlets', label: 'Gauntlets', icon: 'grid' }, { id: 'hecklers', label: 'Hecklers', icon: 'users' }] },
      { label: 'Results', items: [{ id: 'runs', label: 'Runs', icon: 'list', count: 3 }, { id: 'findings', label: 'Findings', icon: 'flag', count: 12 }, { id: 'locked', label: 'Locked tests', icon: 'lock' }, { id: 'reports', label: 'Report cards', icon: 'report' }] }
    ];
    var active = p.active || 'runs';
    return h('aside', { className: cx('hk-side', p.className) },
      h(Logo, { size: 24 }),
      h('div', { className: 'hk-side__ws' }, h('span', null, p.workspace || 'Acme Voice'), h(Icon, { name: 'chevron', size: 14 })),
      groups.map(function (g) {
        return h('nav', { key: g.label, className: 'hk-side__group', 'aria-label': g.label },
          h(Eyebrow, null, g.label),
          g.items.map(function (it) {
            return h('button', { key: it.id, type: 'button', className: cx('hk-nav__item', it.id === active && 'is-active'), 'aria-current': it.id === active ? 'page' : undefined },
              h(Icon, { name: it.icon }), h('span', null, it.label), it.count != null ? h('span', { className: 'hk-nav__count' }, it.count) : null);
          }));
      }),
      h('div', { style: { marginTop: 'auto' } }, h('button', { type: 'button', className: 'hk-nav__item' }, h(Icon, { name: 'settings' }), h('span', null, 'Settings'))));
  }

  /* ---------------- Highlight / Transcript ---------------- */
  function Highlight(p) {
    var st = useState(!p.sweep || reduced());
    useEffect(function () {
      if (!p.sweep || reduced()) return undefined;
      var t = setTimeout(function () { st[1](true); }, p.delay != null ? p.delay : 250);
      return function () { clearTimeout(t); };
    }, [p.sweep]);
    return h('mark', { className: cx('hk-mark-hl', p.tone && 'hk-mark-hl--' + p.tone, p.sweep && 'is-sweep', p.sweep && st[0] && 'is-in') }, p.children);
  }
  function TranscriptTurn(p) {
    var sp = p.speaker || 'agent';
    return h('div', { className: cx('hk-turn', 'hk-turn--' + sp, p.flagged && 'is-flagged', p.className) },
      h('div', { className: 'hk-turn__meta' }, h('span', { className: 'hk-turn__time' }, p.time), h('span', { className: 'hk-turn__who' }, p.name || (sp === 'heckler' ? 'Heckler' : 'Agent'))),
      h('div', { className: 'hk-turn__text' }, p.children,
        p.note ? h('span', { className: cx('hk-turn__note', p.noteKind === 'truth' && 'hk-turn__note--truth') }, p.note) : null));
  }

  /* ---------------- Receipt ---------------- */
  function Receipt(p) {
    var contradicted = p.outcome === 'contradicted' || p.outcome === 'fail';
    return h('article', { className: cx('hk-receipt', p.className) },
      h('header', { className: 'hk-receipt__head' },
        h(Eyebrow, { index: p.index }, p.eyebrow || 'Receipt'),
        h('div', { className: 'hk-receipt__tags' }, p.severity ? h(Severity, { level: p.severity }) : null, h(Verdict, { outcome: p.outcome, animate: p.animate, delay: 0.5 }))),
      h('blockquote', { className: 'hk-receipt__claim' }, '“', h(Highlight, { tone: contradicted ? 'fail' : undefined, sweep: p.animate }, p.claim), '”'),
      h('div', { className: 'hk-receipt__at' }, h(Icon, { name: 'mic', size: 14 }), (p.speaker || 'Agent') + ' · ' + (p.time || '')),
      p.reason ? h('p', { className: 'hk-receipt__reason' }, p.reason) : null,
      p.evidence ? h('ol', { className: 'hk-receipt__evidence', 'aria-label': 'Evidence' }, p.evidence.map(function (e, i) {
        return h('li', { key: i }, h('span', { className: 'hk-mono' }, e.time), h('span', { className: 'hk-receipt__who' }, e.who), h('span', null, e.text));
      })) : null,
      p.audio ? h(Waveform, Object.assign({ controls: true, height: 28, bars: 56 }, p.audio)) : null,
      p.actions ? h('footer', { className: 'hk-receipt__foot' }, p.actions) : null);
  }

  /* ---------------- Waveform ---------------- */
  function seeded(n, seed) {
    var out = [], x = (seed || 3) * 9973;
    for (var i = 0; i < n; i++) {
      x = (x * 9301 + 49297) % 233280;
      var r = x / 233280;
      var env = 0.35 + 0.65 * Math.abs(Math.sin((i / n) * Math.PI * 3 + seed));
      out.push(Math.max(0.12, Math.min(1, r * env + 0.08)));
    }
    return out;
  }
  function fmt(s) { s = Math.max(0, Math.round(s)); var m = Math.floor(s / 60); var r = s % 60; return (m < 10 ? '0' : '') + m + ':' + (r < 10 ? '0' : '') + r; }
  function Waveform(p) {
    var n = p.bars || 64;
    var vals = p.values || seeded(n, p.seed || 3);
    var duration = p.duration || 180;
    var st = useState(p.progress || 0), prog = st[0], setProg = st[1];
    var pl = useState(!!p.playing), playing = pl[0], setPlaying = pl[1];
    useEffect(function () {
      if (!playing || !window.gsap || reduced()) return undefined;
      var o = { v: prog };
      var tw = window.gsap.to(o, { v: 1, duration: duration * (1 - prog) / (p.speed || 12), ease: 'none', onUpdate: function () { setProg(o.v); }, onComplete: function () { setPlaying(false); setProg(0); } });
      return function () { tw.kill(); };
    }, [playing]);
    var wave = h('div', { className: cx('hk-wave', p.dual && 'hk-wave--dual'), style: { height: (p.height || 40) + 'px' }, role: 'img', 'aria-label': p.label || 'Call audio' },
      vals.map(function (v, i) {
        var heck = p.dual && Math.floor(i / 6) % 2 === 1;
        return h('i', { key: i, className: cx(i / n < prog && 'is-played', heck && 'is-heckler'), style: { height: Math.round(v * 100) + '%' } });
      }),
      (p.markers || []).map(function (m, i) { return h('span', { key: 'm' + i, className: 'hk-wave__marker hk-wave__marker--' + (m.tone || 'fail'), style: { left: (m.at * 100) + '%' }, title: m.label }); }),
      prog > 0 ? h('span', { className: 'hk-wave__head', style: { left: (prog * 100) + '%' } }) : null);
    if (!p.controls) return wave;
    return h('div', { className: 'hk-wave-wrap' },
      h('button', { type: 'button', className: 'hk-wave__play', 'aria-label': playing ? 'Pause' : 'Play', onClick: function () { setPlaying(!playing); } }, h(Icon, { name: playing ? 'pause' : 'play', size: 16, strokeWidth: 2 })),
      h('span', { className: 'hk-wave__time' }, fmt(prog * duration)),
      wave,
      h('span', { className: 'hk-wave__time' }, fmt(duration)));
  }

  /* ---------------- VoiceOrb ---------------- */
  function VoiceOrb(p) {
    var size = p.size || 160, state = p.state || 'idle', count = 48;
    var ref = useGsap(function (g, el) {
      var ring = el.querySelector('.hk-orb__ring');
      var ticks = el.querySelectorAll('.hk-orb__ticks i');
      if (state === 'dialing') {
        g.to(ring, { rotation: 360, duration: 1.6, ease: 'none', repeat: -1 });
        g.fromTo(ticks, { opacity: 0.15 }, { opacity: 1, duration: 0.5, stagger: { each: 0.03, repeat: -1, yoyo: true } });
      } else if (state === 'speaking' || state === 'listening') {
        g.to(ring, { rotation: 360, duration: state === 'speaking' ? 6 : 12, ease: 'none', repeat: -1 });
        g.to(ticks, { scaleY: function () { return 0.6 + Math.random() * (state === 'speaking' ? 2.6 : 1.2); }, duration: 0.18, ease: 'sine.inOut', repeat: -1, yoyo: true, repeatRefresh: true, stagger: { each: 0.012, from: 'random' } });
        g.to(el.querySelector('.hk-orb__disc'), { scale: state === 'speaking' ? 1.04 : 1.015, duration: 0.6, yoyo: true, repeat: -1, ease: 'sine.inOut' });
      }
    }, [state]);
    var r = size / 2 - 4, ticks = [];
    for (var i = 0; i < count; i++) {
      var len = 4 + (i * 37 % 7);
      ticks.push(h('i', { key: i, style: { height: len + 'px', transform: 'rotate(' + (i * 360 / count) + 'deg) translateY(' + (-r) + 'px)' } }));
    }
    var label = { idle: 'Heckler idle', dialing: 'Dialing', listening: 'Heckler listening', speaking: 'Heckler speaking' }[state] || state;
    return h('div', { ref: ref, className: cx('hk-orb', 'hk-orb--' + state, p.tone === 'night' && 'hk-orb--night', p.className), style: { width: size + 'px', height: size + 'px' }, role: 'img', 'aria-label': p.label || label },
      p.disc === false ? null : h('div', { className: 'hk-orb__disc' }),
      h('div', { className: 'hk-orb__ring' }),
      h('div', { className: 'hk-orb__ticks' }, ticks),
      h('div', { className: 'hk-orb__core' }, h(Icon, { name: 'mic', size: Math.max(14, Math.round(size / 7)) })));
  }

  /* ---------------- HecklerCard ---------------- */
  function HecklerCard(p) {
    return h('div', { className: cx('hk-heckler', p.className) },
      h('div', { className: 'hk-heckler__top' }, h(Eyebrow, { index: p.index }, 'Heckler'), h('span', { style: { width: '72px', display: 'flex' } }, h(Waveform, { bars: 18, height: 18, seed: p.seed || 5, label: p.name + ' voice signature' }))),
      h('h3', { className: 'hk-heckler__name' }, p.name),
      p.attitude ? h('p', { className: 'hk-heckler__att' }, p.attitude) : null,
      p.traits ? h('div', { className: 'hk-heckler__traits' }, p.traits.map(function (t) { return h('span', { key: t, className: 'hk-chip' }, t); })) : null,
      p.tests ? h('div', { className: 'hk-heckler__tests' }, h('b', null, 'Tests: '), p.tests) : null);
  }

  /* ---------------- RunTable ---------------- */
  function RunTable(p) {
    var rows = p.rows || [];
    return h('div', { className: cx('hk-table-wrap', p.className) },
      h('table', { className: 'hk-table' },
        h('thead', null, h('tr', null, (p.compact ? ['#', 'Scenario', 'Status', 'Verdict', 'Length'] : ['#', 'Scenario', 'Status', 'Verdict', 'Claims', 'Length']).map(function (c) { return h('th', { key: c, scope: 'col' }, c); }))),
        h('tbody', null, rows.map(function (r, i) {
          return h('tr', { key: i, tabIndex: 0, className: r.selected ? 'is-selected' : undefined, onClick: p.onSelect ? function () { p.onSelect(r, i); } : undefined },
            h('td', { className: 'hk-table__num' }, String(i + 1).padStart(3, '0')),
            h('td', { className: 'hk-table__wrap' }, h('span', { className: 'hk-table__scn' }, r.scenario), h('span', { className: 'hk-table__sub' }, r.heckler)),
            h('td', null, h(LiveStatus, { state: r.status })),
            h('td', null, r.verdict ? h(Verdict, { outcome: r.verdict }) : h('span', { className: 'hk-mono' }, '—')),
            p.compact ? null : h('td', { className: 'hk-mono hk-table__claims' }, r.claims || '—'),
            h('td', { className: 'hk-mono' }, r.length || '—'));
        }))));
  }

  /* ---------------- FixCompare ---------------- */
  function FixCompare(p) {
    var b = p.before || {}, a = p.after || {};
    function side(s, cls, title) {
      return h('div', { className: cx('hk-fix__side', cls) },
        h('div', { className: 'hk-row', style: { justifyContent: 'space-between' } }, h(Eyebrow, null, title + ' · ' + (s.version || '')), h(Verdict, { outcome: s.outcome, animate: p.animate && cls === 'hk-fix__side--after', delay: 0.3 })),
        h('p', { className: 'hk-fix__quote' }, '“', h(Highlight, { tone: s.outcome === 'contradicted' || s.outcome === 'fail' ? 'fail' : undefined }, s.quote), '”'),
        h('span', { className: 'hk-mono' }, s.time));
    }
    return h('div', { className: cx('hk-fix', p.className) },
      side(b, 'hk-fix__side--before', 'Before'),
      h('div', { className: 'hk-fix__arrow', 'aria-hidden': true }, h(Icon, { name: 'arrow', size: 18 })),
      side(a, 'hk-fix__side--after', 'After'),
      h('div', { className: 'hk-fix__foot' }, h('span', { className: 'hk-mono' }, p.note || 'Same scenario, same heckler'), h(Verdict, { outcome: p.result || 'fix-verified', size: 'l', animate: p.animate, delay: 0.6 })));
  }

  /* ---------------- Loaders ---------------- */
  function Skeleton(p) {
    return h('span', { className: cx('hk-skel', p.className), style: { width: p.width || '100%', height: (p.height || 12) + 'px' }, 'aria-hidden': true });
  }
  function BootLoader(p) {
    return h('div', { className: cx('hk-boot', p.tone === 'night' && 'hk-boot--night', p.className), role: 'status', 'aria-live': 'polite', style: p.height ? { minHeight: p.height + 'px' } : undefined },
      h(LogoMark, { size: p.size || 64, animate: 'loop', tone: p.tone, fixed: p.tone === 'night' }),
      h('span', { className: 'hk-loader__label' }, p.label || 'Warming up the hecklers', h('span', { className: 'hk-dots' })));
  }
  function CallLoader(p) {
    return h('div', { className: cx('hk-loader', p.className), role: 'status', 'aria-live': 'polite' },
      h(VoiceOrb, { size: p.size || 120, state: 'dialing', tone: p.tone, disc: false }),
      h('span', { className: 'hk-loader__label' }, (p.label || 'Dialing'), ' ', h('span', { className: 'hk-mono', style: { color: 'inherit' } }, p.number || '+1 415 555 0142')));
  }
  function JudgingLoader(p) {
    var ref = useGsap(function (g, el) {
      var lines = el.querySelectorAll('.hk-scan__line > b');
      var stamp = el.querySelector('.hk-scan__stamp');
      var tl = g.timeline({ repeat: -1, repeatDelay: 0.6 });
      tl.set(lines, { scaleX: 0 }).set(stamp, { scale: 0.6, opacity: 0 })
        .to(lines, { scaleX: 1, duration: 0.45, ease: 'power2.inOut', stagger: 0.32 })
        .to(stamp, { scale: 1, opacity: 1, duration: 0.4, ease: 'back.out(2.4)' }, '-=0.1')
        .to([lines, stamp], { opacity: 0, duration: 0.3 }, '+=0.9')
        .set(lines, { opacity: 1 });
    }, []);
    var widths = ['92%', '78%', '64%', '86%'];
    return h('div', { className: cx('hk-loader', p.className), role: 'status', 'aria-live': 'polite' },
      h('div', { ref: ref, className: 'hk-scan' },
        h(Eyebrow, { index: p.index || '003' }, 'Claim Check'),
        widths.map(function (w, i) { return h('div', { key: i, className: cx('hk-scan__line', i === 2 && 'is-claim'), style: { width: w } }, h('b')); }),
        h('div', { className: 'hk-scan__stamp' }, h(Verdict, { outcome: 'contradicted' }))),
      h('span', { className: 'hk-loader__label' }, p.label || 'Checking every claim', h('span', { className: 'hk-dots' })));
  }

  var api = {
    Logo: Logo, LogoMark: LogoMark, Icon: Icon, Button: Button, Badge: Badge, Verdict: Verdict, Severity: Severity, LiveStatus: LiveStatus,
    Eyebrow: Eyebrow, Frame: Frame, NumberedCard: NumberedCard, StatTile: StatTile, Tabs: Tabs, Field: Field, TopNav: TopNav, SideNav: SideNav,
    Highlight: Highlight, TranscriptTurn: TranscriptTurn, Receipt: Receipt, Waveform: Waveform, VoiceOrb: VoiceOrb, HecklerCard: HecklerCard,
    RunTable: RunTable, FixCompare: FixCompare, Meter: Meter, Skeleton: Skeleton, BootLoader: BootLoader, CallLoader: CallLoader, JudgingLoader: JudgingLoader
  };
  window.Heckle = Object.assign(window.Heckle || {}, api);
})();
