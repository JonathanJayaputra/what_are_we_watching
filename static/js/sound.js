// Sound effects for the main screen, made with Web Audio: a ratchet tick per cut of
// the cycle animation, an "aah" when it lands on the pick, a bright chime when a movie is voted
// IN and one taiko drum hit when it's voted OUT. The taiko is a recording (window.SOUND_FILES.out,
// see the credit in the README); the rest are generated, no files. Loaded on the host's draw page only, so phones stay
// quiet. stage.js calls window.sfx.play("tick" | "tada" | "in" | "out").
//
// Browsers only let a page make sound after someone has clicked or pressed a key on it, so the
// audio starts on the first click anywhere. The mute button (Alpine.store("sound")) is kept in
// localStorage.
(() => {
  let ctx = null;
  let master = null;  // everything plays through this: 20% quieter, with the harsh top end rolled off
  let bus = null;     // the sound playing now: its own level (LEVELS), into master
  const LEVELS = { tick: 0.42, tada: 0.34, in: 0.42, out: 1 };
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
    osc.connect(env).connect(bus);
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
    src.connect(band).connect(env).connect(bus);
    src.start(t);
  }

  // Taiko levels, set by measurement so the hit peaks just under full scale (about 0.92)
  // Recorded sounds, decoded once the audio starts. FILE_GAIN sets each one's level: the taiko
  // plays 30% louder than the IN chime +5% on a small speaker, peaking just under full scale.
  const files = {};
  const FILE_GAIN = { out: 1.43 };
  function loadFiles(ac) {
    for (const [name, url] of Object.entries(window.SOUND_FILES || {})) {
      fetch(url).then((r) => r.arrayBuffer()).then((b) => ac.decodeAudioData(b))
        .then((buf) => (files[name] = buf)).catch(() => {});
    }
  }
  function playFile(ac, name) {
    const src = ac.createBufferSource();
    const g = ac.createGain();
    src.buffer = files[name];
    g.gain.value = FILE_GAIN[name] ?? 1;
    src.connect(g).connect(bus);
    src.start();
  }
  const TAIKO = { boom: 0.33, body: 0.78, attack: 0.25, wet: 0.35 };
  const SOUNDS = {
    // progress: how far through the cycle (0 to 1); the ticks fade to a quarter as it slows
    tick(ac, progress = 0) {
      const level = 1 - 0.75 * Math.min(Math.max(progress, 0), 1);
      click(ac, 0, 0.72 * level);
      note(ac, { freq: 1500, dur: 0.035, type: "triangle", gain: 0.064 * level, slideTo: 900 });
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
    // Voted IN: two bright rising chimes.
    in(ac) {
      bell(ac, 0, 1318.5, 0.7, 0.22);      // E6
      bell(ac, 0.13, 1975.5, 1.1, 0.2);    // B6
    },
    // Voted OUT: a recorded taiko hit (files.out). The fallback, generated: a deep "don" whose
    // pitch sinks as it booms out, the drum's body an octave and a fifth above it (what laptop
    // and phone speakers can play), a soft muffled attack and a short hall around it.
    out(ac) {
      if (files.out) return playFile(ac, "out");
      // Until the recording has loaded (or if it can't), the generated one below
      const t = ac.currentTime;
      const hall = ac.createConvolver();
      const n = Math.floor(ac.sampleRate * 1.6);
      const ir = ac.createBuffer(2, n, ac.sampleRate);
      for (let ch = 0; ch < 2; ch++) {
        const d = ir.getChannelData(ch);
        for (let i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / n) ** 3;
      }
      hall.buffer = ir;
      const wet = ac.createGain();
      wet.gain.value = TAIKO.wet;
      hall.connect(wet).connect(bus);
      const hit = ac.createGain();
      hit.connect(bus);
      hit.connect(hall);
      const tone = (freq, to, dur, gain, type = "sine") => {
        const osc = ac.createOscillator();
        const env = ac.createGain();
        osc.type = type;
        osc.frequency.setValueAtTime(freq, t);
        osc.frequency.exponentialRampToValueAtTime(to, t + dur);
        env.gain.setValueAtTime(0.0001, t);
        env.gain.exponentialRampToValueAtTime(gain, t + 0.004);
        env.gain.exponentialRampToValueAtTime(0.0001, t + dur);
        osc.connect(env).connect(hit);
        osc.start(t);
        osc.stop(t + dur + 0.05);
      };
      tone(92, 58, 1.6, TAIKO.boom);                   // the deep "don"
      tone(184, 120, 0.9, TAIKO.body);                 // body, an octave up
      tone(276, 180, 0.45, TAIKO.body * 0.45, "triangle");  // and a fifth above that
      const len = Math.floor(ac.sampleRate * 0.05);
      const buf = ac.createBuffer(1, len, ac.sampleRate);
      const data = buf.getChannelData(0);
      for (let i = 0; i < len; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / len) ** 3;
      const src = ac.createBufferSource();
      src.buffer = buf;
      const soft = ac.createBiquadFilter();
      soft.type = "lowpass";
      soft.frequency.value = 700;
      const env = ac.createGain();
      env.gain.setValueAtTime(0.0001, t);
      env.gain.exponentialRampToValueAtTime(TAIKO.attack, t + 0.004);
      src.connect(soft).connect(env).connect(hit);
      src.start(t);
    },
  };

  window.sfx = {
    play(name, arg) {
      if (Alpine.store("sound").muted) return;
      const ac = audio();
      if (!ac || ac.state !== "running") return;  // not allowed yet: nobody has clicked
      if (!SOUNDS[name]) return;
      bus = ac.createGain();
      bus.gain.value = LEVELS[name] ?? 1;
      bus.connect(master);
      SOUNDS[name](ac, arg);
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
