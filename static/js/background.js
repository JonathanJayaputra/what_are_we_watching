// Keeps the page running on time in a background tab. Browsers save power in a tab that isn't
// showing: timers are held to about once a second (once a minute after a while), animation
// frames stop, and CSS animations wait. So the main screen's cycle, vote clock, verdict and
// sounds would stall until someone looked at the tab again. With this they carry on, and the
// tab shows wherever the night has got to when it comes back.
//   1. Timers: while the tab is hidden, setTimeout and setInterval run on a worker's clock (a
//      worker's timers aren't held back); ones already waiting move over when it hides.
//   2. CSS animations and transitions: when the tab shows again, each one is moved on by the
//      time it was hidden, so a cover that should have gone is gone (and animationend fires).
//   3. window.afterPaint(fn): two animation frames when showing (the browser has painted the
//      start of a transition), or a moment later when hidden (no frames come).
// Loaded first in base.html's head (not deferred), so every timer goes through it.
(() => {
  const nativeSet = window.setTimeout.bind(window);
  const nativeClear = window.clearTimeout.bind(window);

  let worker = null;
  try {
    const src = `const t = new Map();
onmessage = ({ data: [id, ms] }) => {
  clearTimeout(t.get(id));
  t.delete(id);
  if (ms >= 0) t.set(id, setTimeout(() => { t.delete(id); postMessage(id); }, ms));
};`;
    worker = new Worker(URL.createObjectURL(new Blob([src], { type: "text/javascript" })));
  } catch {
    worker = null;  // no workers: the browser's own timers (and its throttling) stay
  }

  if (worker) {
    // Every timer is a one-shot here; an interval sets itself again each time it fires.
    // id -> { fn, ms, repeat, due, native: the browser's id, or null while on the worker }
    const timers = new Map();
    let nextId = 1;
    const arm = (id, t, wait) => {
      t.due = performance.now() + wait;
      if (document.hidden) {
        t.native = null;
        worker.postMessage([id, wait]);
      } else {
        t.native = nativeSet(() => fire(id), wait);
      }
    };
    const fire = (id) => {
      const t = timers.get(id);
      if (!t) return;
      if (t.repeat) arm(id, t, t.ms);
      else timers.delete(id);
      try { t.fn(); } catch (e) { setTimeout(() => { throw e; }); }  // reported, without stopping the rest
    };
    worker.onmessage = ({ data: id }) => fire(id);
    const add = (fn, ms, args, repeat) => {
      const f = typeof fn === "function" ? fn : new Function(String(fn));
      const id = nextId++;
      const t = { fn: args.length ? () => f(...args) : f, ms: Math.max(0, Number(ms) || 0), repeat, native: null };
      timers.set(id, t);
      arm(id, t, t.ms);
      return id;
    };
    const drop = (id) => {
      const t = timers.get(id);
      if (!t) return;
      timers.delete(id);
      if (t.native != null) nativeClear(t.native);
      else worker.postMessage([id, -1]);
    };
    window.setTimeout = (fn, ms, ...args) => add(fn, ms, args, false);
    window.setInterval = (fn, ms, ...args) => add(fn, ms, args, true);
    window.clearTimeout = window.clearInterval = drop;

    // Hiding: what's waiting on the browser's timers moves to the worker, for the time it had left
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) return;
      const now = performance.now();
      for (const [id, t] of timers) {
        if (t.native == null) continue;
        nativeClear(t.native);
        arm(id, t, Math.max(0, t.due - now));
      }
    });
  }

  window.afterPaint = (fn) => {
    let done = false;
    const go = () => { if (!done) { done = true; fn(); } };
    requestAnimationFrame(() => requestAnimationFrame(go));
    setTimeout(go, 100);
  };

  // CSS animations: where each one was (or when it first appeared) while the tab was hidden
  const seen = new Map();
  let watching = null;
  const note = () => {
    const now = performance.now();
    for (const a of document.getAnimations()) {
      if (!seen.has(a)) seen.set(a, { time: Number(a.currentTime) || 0, at: now });
    }
  };
  const catchUp = () => {
    note();
    const now = performance.now();
    for (const [a, s] of seen) {
      if (a.playState === "finished" || a.playState === "idle" || (a.playState === "paused" && !a.pending)) continue;
      const end = a.effect?.getComputedTiming().endTime;
      if (!Number.isFinite(end)) continue;  // one that loops forever has no "where it should be"
      const want = Math.min(end, s.time + (now - s.at));
      if ((Number(a.currentTime) || 0) < want) a.currentTime = want;
    }
    seen.clear();
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      seen.clear();
      note();
      watching = setInterval(note, 200);  // catches ones that start while hidden
    } else {
      clearInterval(watching);
      catchUp();
    }
  });
})();
