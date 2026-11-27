// The page contract of `ffkit graphics`: include this file first and the page can be rendered
// frame by frame. Chrome calls window.__seek(t) for every frame and then takes a screenshot.
//
//   window.__params    the JSON of --params, set by ffkit before the page loads
//   window.__duration  seconds the page lasts (set by the page; params.duration is the default)
//   window.__ready     optional promise the page sets when fonts or images are loaded
//   window.render(t)   optional function the page defines to draw a canvas for time t
(function () {
  'use strict';
  const params = window.__params || {};

  // A seeded Math.random, so that two renders of a page draw the same grain.
  let state = (params.seed >>> 0) || 0x9e3779b9;
  Math.random = function () {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };

  // Date and performance.now stand still between seeks and move with the frame time.
  const BASE = Date.UTC(2026, 0, 1);
  let clock = BASE;
  const RealDate = Date;
  class FrozenDate extends RealDate {
    constructor(...args) {
      if (args.length) super(...args); else super(clock);
    }
    static now() { return clock; }
  }
  window.Date = FrozenDate;
  performance.now = () => clock - BASE;

  if (params.duration > 0) window.__duration = params.duration;

  // Uses the font file the render mounted (params.font_url) or the family named in
  // params.font_family; resolves when the font can be drawn.
  async function loadFont() {
    if (params.font_url) {
      const face = new FontFace('ffkit-user', 'url(' + JSON.stringify(params.font_url) + ')');
      document.fonts.add(await face.load());
      return 'ffkit-user';
    }
    return params.font_family || 'sans-serif';
  }

  window.__seek = function (t) {
    clock = BASE + t * 1000;
    for (const animation of document.getAnimations()) {
      animation.pause();
      animation.currentTime = t * 1000;
    }
    for (const svg of document.querySelectorAll('svg')) {
      if (svg.pauseAnimations) {
        svg.pauseAnimations();
        svg.setCurrentTime(t);
      }
    }
    if (typeof window.render === 'function') window.render(t);
    return new Promise((resolve) => {
      requestAnimationFrame(() => requestAnimationFrame(() => resolve(true)));
    });
  };

  window.ffkit = { params, loadFont };
})();
