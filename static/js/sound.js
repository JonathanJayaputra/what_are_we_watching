// Sound effects for the main screen: a wheel's peg click per cut of the cycle animation, an
// "aah" when it lands on the pick, a soft, muffled typewriter key each second of the vote clock, a typewriter key for each letter of the verdict as it types
// out (and a much softer one as a movie types into the lineup), a military ta-da when a movie is
// voted IN and one taiko drum hit when it's voted OUT. The "aah" is generated; the rest are
// recordings (window.SOUND_FILES, credited in the README). Loaded on the host's draw page only,
// so phones stay quiet. stage.js calls window.sfx.play("tick" | "tada" | "clock" | "type" |
// "typeSoft" | "in" | "out"). A sound whose level is 0 is off.
//
// Browsers only let a page make sound after someone has clicked or pressed a key on it, so the
// audio starts on the first click anywhere. The mute button (Alpine.store("sound")) is kept in
// localStorage.
(() => {
  let ctx = null;
  let master = null;  // everything plays through this: a bit quiet, with the harsh top end rolled off
  let bus = null;     // the sound playing now: its own level (LEVELS), into master
  // Each sound's level, set with the sound mixer (tune them there, not by ear in the app).
  const LEVELS = { tick: 0.098, tada: 0.276, clock: 0, type: 0.072, typeSoft: 0, in: 0.197, out: 1.43 };  // clock and typeSoft off for now (both were 0.025)
  const audio = () => {
    if (!ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      ctx = new AC();
      const soften = ctx.createBiquadFilter();
      soften.type = "lowpass";
      soften.frequency.value = 4500;
      master = ctx.createGain();
      master.gain.value = 0.8;
      master.connect(soften).connect(ctx.destination);
      loadFiles(ctx);
      ctx.onstatechange = () => window.Alpine && (Alpine.store("sound").blocked = ctx.state !== "running");
      // A context the browser lets run from the start never changes state, so read it now too
      if (window.Alpine && Alpine.store("sound")) Alpine.store("sound").blocked = ctx.state !== "running";
    }
    if (ctx.state === "suspended") ctx.resume().catch(() => {});
    return ctx;
  };
  const wake = () => audio();
  addEventListener("pointerdown", wake);
  addEventListener("keydown", wake);

  // Recorded sounds, decoded once the audio starts
  const files = {};
  function loadFiles(ac) {
    for (const [name, url] of Object.entries(window.SOUND_FILES || {})) {
      fetch(url).then((r) => r.arrayBuffer()).then((b) => ac.decodeAudioData(b))
        .then((buf) => (files[name] = buf)).catch(() => {});
    }
  }
  // Play a recording into the current bus (rate: faster/higher above 1; muffle: a low-pass
  // cutoff in Hz, for a softer, duller version)
  function playFile(ac, name, gain = 1, rate = 1, muffle = 0) {
    if (!files[name]) return;
    const src = ac.createBufferSource();
    const g = ac.createGain();
    src.buffer = files[name];
    src.playbackRate.value = rate;
    g.gain.value = gain;
    let out = src;
    if (muffle) {
      const lp = ac.createBiquadFilter();
      lp.type = "lowpass";
      lp.frequency.value = muffle;
      out = src.connect(lp);
    }
    out.connect(g).connect(bus);
    src.start();
  }
  const keyStrike = () => [0.8 + 0.2 * Math.random(), 0.94 + 0.12 * Math.random()];  // gain, rate

  const SOUNDS = {
    // progress: how far through the cycle (0 to 1); the ticks fade to a quarter as it slows
    tick(ac, progress = 0) {
      playFile(ac, "tick", 1 - 0.75 * Math.min(Math.max(progress, 0), 1));
    },
    // The pick lands: an angelic "aah", a wide major chord, each voice two slightly detuned sines
    // so it shimmers, swelling in and ringing out.
    tada(ac) {
      const t = ac.currentTime;
      const pad = ac.createGain();
      pad.gain.setValueAtTime(0.0001, t);
      pad.gain.exponentialRampToValueAtTime(1, t + 0.18);
      pad.gain.setValueAtTime(1, t + 0.7);
      pad.gain.exponentialRampToValueAtTime(0.0001, t + 2.4);
      pad.connect(bus);
      for (const f of [261.63, 392, 523.25, 659.25, 783.99, 1046.5]) {  // C4 G4 C5 E5 G5 C6
        for (const cents of [-6, 6]) {
          const osc = ac.createOscillator();
          const g = ac.createGain();
          osc.frequency.value = f;
          osc.detune.value = cents;
          g.gain.value = f < 400 ? 0.022 : 0.033;
          osc.connect(g).connect(pad);
          osc.start(t);
          osc.stop(t + 2.5);
        }
      }
    },
    // One letter typed: a typewriter key, each strike a little different in pitch and weight so
    // a run of them doesn't sound like a machine gun.
    type(ac) { playFile(ac, "type", ...keyStrike()); },
    // A movie typing into the lineup: the same key, much quieter and muffled, so it sits behind
    typeSoft(ac) { playFile(ac, "type", ...keyStrike(), 1800); },
    // One second of the vote clock: the same soft, muffled key (its own level)
    clock(ac) { SOUNDS.typeSoft(ac); },
    in(ac) { playFile(ac, "in"); },
    out(ac) { playFile(ac, "out"); },
  };

  window.sfx = {
    play(name, arg) {
      if (!SOUNDS[name] || LEVELS[name] === 0 || (window.Alpine && Alpine.store("sound")?.muted)) return;
      const ac = audio();
      if (!ac) return;
      const go = () => {
        bus = ac.createGain();
        bus.gain.value = LEVELS[name] ?? 1;
        bus.connect(master);
        SOUNDS[name](ac, arg);
      };
      if (ac.state === "running") return go();
      // A first click starts the audio a moment later: play once it has, if that's quick
      // (otherwise the browser isn't allowing sound yet, and it's skipped)
      const asked = performance.now();
      ac.resume().then(() => performance.now() - asked < 300 && go()).catch(() => {});
    },
  };

  document.addEventListener("alpine:init", () => {
    Alpine.store("sound", {
      muted: localStorage.getItem("waww:muted") === "1",
      blocked: true,  // until the browser lets the page play sound
      toggle() {
        this.muted = !this.muted;
        localStorage.setItem("waww:muted", this.muted ? "1" : "");
        if (!this.muted) audio();
      },
    });
    audio();  // some browsers allow sound straight away (the host just clicked "start the show")
  });
})();
