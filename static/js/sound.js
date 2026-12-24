// Sound effects for the main screen, made with Web Audio (no files): a ratchet tick per cut of
// the cycle animation, a "ta-da" when it lands on the pick, a bright chime when a movie is voted
// IN and a soft, falling minor phrase when it's voted OUT. Loaded on the host's draw page only, so phones stay
// quiet. stage.js calls window.sfx.play("tick" | "tada" | "in" | "out").
//
// Browsers only let a page make sound after someone has clicked or pressed a key on it, so the
// audio starts on the first click anywhere. The mute button (Alpine.store("sound")) is kept in
// localStorage.
(() => {
  let ctx = null;
  let master = null;  // everything plays through this: 20% quieter, with the harsh top end rolled off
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

  // One note: an oscillator through a gain envelope (quick attack, exponential decay).
  function note(ac, { at = 0, freq, dur = 0.2, type = "sine", gain = 0.2, attack = 0.005, slideTo = null }) {
    const t = ac.currentTime + at;
    const osc = ac.createOscillator();
    const env = ac.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, t);
    if (slideTo) osc.frequency.exponentialRampToValueAtTime(slideTo, t + dur);
    env.gain.setValueAtTime(0.0001, t);
    env.gain.exponentialRampToValueAtTime(gain, t + attack);
    env.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    osc.connect(env).connect(master);
    osc.start(t);
    osc.stop(t + dur + 0.05);
    return osc;
  }

  // A bell: a sine with a quieter inharmonic partial, so it rings like a chime.
  function bell(ac, at, freq, dur, gain) {
    note(ac, { at, freq, dur, gain });
    note(ac, { at, freq: freq * 2.76, dur: dur * 0.45, gain: gain * 0.25 });
    note(ac, { at, freq: freq * 5.4, dur: dur * 0.2, gain: gain * 0.08 });
  }

  // A short burst of filtered noise: the click of a wheel's peg against the pointer.
  function click(ac, at, gain) {
    const t = ac.currentTime + at;
    const len = Math.floor(ac.sampleRate * 0.03);
    const buf = ac.createBuffer(1, len, ac.sampleRate);
    const data = buf.getChannelData(0);
    for (let i = 0; i < len; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / len) ** 3;
    const src = ac.createBufferSource();
    src.buffer = buf;
    const band = ac.createBiquadFilter();
    band.type = "bandpass";
    band.frequency.value = 2400;
    band.Q.value = 1.2;
    const env = ac.createGain();
    env.gain.value = gain;
    src.connect(band).connect(env).connect(master);
    src.start(t);
  }

  const SOUNDS = {
    tick(ac) {
      click(ac, 0, 0.9);
      note(ac, { freq: 1500, dur: 0.035, type: "triangle", gain: 0.08, slideTo: 900 });
    },
    // Ta-da: a quick pickup into a held major chord with a sparkle on top.
    tada(ac) {
      const C5 = 523.25, E5 = 659.25, G5 = 783.99, C6 = 1046.5;
      note(ac, { at: 0, freq: G5, dur: 0.12, type: "triangle", gain: 0.16 });
      note(ac, { at: 0.11, freq: C6, dur: 0.12, type: "triangle", gain: 0.16 });
      for (const f of [C5, E5, G5, C6]) note(ac, { at: 0.24, freq: f, dur: 1.3, type: "triangle", gain: 0.11, attack: 0.02 });
      for (const f of [C5, G5]) note(ac, { at: 0.24, freq: f / 2, dur: 1.1, type: "sawtooth", gain: 0.025, attack: 0.02 });
      bell(ac, 0.3, C6 * 2, 0.9, 0.05);
    },
    // Voted IN: two bright rising chimes.
    in(ac) {
      bell(ac, 0, 1318.5, 0.7, 0.22);      // E6
      bell(ac, 0.13, 1975.5, 1.1, 0.2);    // B6
    },
    // Voted OUT: a quiet "aww", three soft notes falling down a minor chord (A, F, D), the last
    // one left to ring. Sad, not a joke.
    out(ac) {
      const soft = (at, freq, dur, gain) => {
        note(ac, { at, freq, dur, gain, attack: 0.04 });
        note(ac, { at, freq: freq / 2, dur, gain: gain * 0.35, attack: 0.06 });
      };
      soft(0, 440, 0.7, 0.16);       // A4
      soft(0.32, 349.23, 0.7, 0.15); // F4
      soft(0.64, 293.66, 1.6, 0.15); // D4
    },
  };

  window.sfx = {
    play(name) {
      if (Alpine.store("sound").muted) return;
      const ac = audio();
      if (!ac || ac.state !== "running") return;  // not allowed yet: nobody has clicked
      SOUNDS[name]?.(ac);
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
