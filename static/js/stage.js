// The draw stage: cycle animation, vote countdown, trailer state.
//   <div x-data="stage" data-pick-id="7" data-voting="1" data-reel='[{"title", "image"}]'
//        data-volatile="<until voting opens> <until it closes> <pitch time left>" data-paused="1"?>
// When the countdown runs out the element fires "deadline", which refetches the stage (htmx),
// and the server decides the vote. Times are "seconds from now" so phone clocks don't matter.
// data-volatile is ignored when deciding whether a refetched stage changed (see room.js).
document.addEventListener("alpine:init", () => {
  // Where each pick's cycle is up to, so a stage refetched mid-cycle (a vote, someone joining)
  // carries on cutting from there and lands on time, instead of starting over or showing the pick.
  const cycles = {};
  Alpine.data("stage", () => ({
    revealed: true,
    frame: null,
    open: true,  // voting open
    left: 0,
    pitchLeft: 0,

    init() {
      const d = this.$el.dataset;
      const [revealIn, endsIn, pitchLeft = 0] = d.volatile.split(" ").map(Number);
      this.pitchLeft = Math.ceil(pitchLeft);
      const reel = JSON.parse(d.reel || "[]");
      this.open = revealIn <= 0;
      this.left = Math.ceil(endsIn);

      // Until the reveal the pick stays hidden, however often the stage is refetched.
      if (reel.length && revealIn > 0) {
        this.revealed = false;
        const c = (cycles[d.pickId] ||= { start: Date.now(), i: 0 });
        c.end = Date.now() + revealIn * 1000;
        this.cycle(reel, c);
      }
      if (!d.voting) return;
      if (d.paused) {
        // Paused: the vote clock shows where it stopped. A pitch counts down and then
        // refetches, and the server restarts the clock.
        if (pitchLeft > 0) this.countdown(pitchLeft, (s) => (this.pitchLeft = s));
        return;
      }
      const start = Date.now();
      this.timer = setInterval(() => {
        const elapsed = (Date.now() - start) / 1000;
        this.open = elapsed >= revealIn;
        this.left = Math.max(0, Math.ceil(endsIn - elapsed));
        if (elapsed >= endsIn + 0.3) {  // a little after, so the server agrees time is up
          clearInterval(this.timer);
          this.$el.dispatchEvent(new CustomEvent("deadline"));
        }
      }, 200);
    },

    clock(s) { return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; },

    countdown(total, show) {
      const start = Date.now();
      this.timer = setInterval(() => {
        const elapsed = (Date.now() - start) / 1000;
        show(Math.max(0, Math.ceil(total - elapsed)));
        if (elapsed >= total + 0.3) {
          clearInterval(this.timer);
          this.$el.dispatchEvent(new CustomEvent("deadline"));
        }
      }, 200);
    },

    destroy() {
      clearInterval(this.timer);
      clearTimeout(this.cut);
    },

    // Smash cuts: hard cuts between other movies that slow down, then land on the pick.
    cycle(frames, c) {
      const step = () => {
        const progress = (Date.now() - c.start) / (c.end - c.start);
        if (progress >= 1) {
          this.frame = null;
          this.revealed = true;
          return;
        }
        this.frame = frames[c.i++ % frames.length];
        this.cut = setTimeout(step, Math.min(70 + 380 * progress * progress, c.end - Date.now()));
      };
      step();
    },
  }));

  // The vote page's title once the cycle lands: typed in a line at a time, each line growing
  // leftwards from its right end until it sits where the title does (centered or not).
  //   <h2 x-data="typeTitle"> <span x-ref="title">Title</span> ... (inside x-data="stage")
  // Only when the cycle played on this page; otherwise (or with reduced motion) it's just there.
  const TITLE_MS = 70;  // per letter
  Alpine.data("typeTitle", () => ({
    typing: false,
    lines: [],
    init() {
      if (this.revealed || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      this.typing = true;  // keeps the real title hidden from the reveal until the typing is done
      this.$watch("revealed", (v) => v && this.$nextTick(() => this.play()));
    },
    play() {
      const span = this.$refs.title, node = span.firstChild;
      if (!node) return (this.typing = false);
      const box = span.getBoundingClientRect(), text = node.textContent;
      const lh = parseFloat(getComputedStyle(span).lineHeight) || box.height;
      const range = document.createRange(), lines = [];
      for (let i = 0; i < text.length; i++) {
        range.setStart(node, i); range.setEnd(node, i + 1);
        const r = range.getClientRects()[0];
        if (!r || r.top >= box.bottom - 1) continue;  // past line-clamp
        let line = lines[lines.length - 1];
        if (!line || r.top - line.top > lh / 2) lines.push((line = { top: r.top, left: Infinity, right: -Infinity, full: "" }));
        line.full += text[i];
        if (text[i].trim()) { line.left = Math.min(line.left, r.left); line.right = Math.max(line.right, r.right); }
      }
      this.lines = lines.map((l, n) => ({ x: l.left - box.left, y: n * lh, w: l.right - l.left + 1, full: l.full.trim(), shown: "" }));
      let n = 0, k = 0;
      const tick = () => {
        const line = this.lines[n];
        if (!line) return (this.typing = false);
        line.shown = line.full.slice(0, ++k);
        if (k >= line.full.length) { n++; k = 0; }
        this.typeTimer = setTimeout(tick, TITLE_MS);
      };
      tick();
    },
    destroy() { clearTimeout(this.typeTimer); },
  }));

  // The main screen's title block (see .tv-head in input.css): in the middle while the movies
  // cycle and once the vote is decided, at the top while the vote is on.
  //   <div x-data="tvHead" data-pick-id="7" data-decided="1"?>  (inside x-data="stage")
  // Each refetch builds a new block, so where the last one stood is remembered per pick: the new
  // one starts there and slides, instead of jumping. Once a decided pick's title is back in the
  // middle, its verdict (x-ref="verdict") types out under it, once per pick.
  const SLIDE_MS = 1080;   // .tv-head-animate
  const TYPE_MS = 95;      // per letter of "Has been voted "
  const BEAT_MS = 750;     // the pause before IN or OUT
  const LAND_MS = 420;     // .tv-impact, before the rest types on
  const headAt = {};
  const typedFor = new Set();
  Alpine.data("tvHead", () => ({
    pos: "center",
    animate: false,
    lead: "",
    word: "",
    tail: "",
    thud: false,
    typingDone: false,
    init() {
      const { pickId, decided } = this.$el.dataset;
      const want = () => (!decided && this.revealed ? "top" : "center");
      const from = headAt[pickId] || want();
      this.pos = from;
      requestAnimationFrame(() => requestAnimationFrame(() => {
        this.animate = true;
        this.pos = headAt[pickId] = want();
        this.$watch("revealed", () => (this.pos = headAt[pickId] = want()));
        if (decided) this.playVerdict(pickId, from === "top" ? SLIDE_MS : 300);
      }));
    },
    // "Has been voted " types out, a beat, then "IN" lands with a thud, then anything after it.
    playVerdict(pickId, wait) {
      const el = this.$refs.verdict;
      if (!el) return;
      const { lead, word, tail } = el.dataset;
      if (typedFor.has(pickId) || matchMedia("(prefers-reduced-motion: reduce)").matches) {
        Object.assign(this, { lead, word, tail, typingDone: true });
        return;
      }
      typedFor.add(pickId);
      const type = (text, key, then) => {
        let i = 0;
        const next = () => {
          this[key] = text.slice(0, ++i);
          this.timer = setTimeout(i < text.length ? next : then, TYPE_MS);
        };
        text ? next() : then();
      };
      this.timer = setTimeout(() => type(lead, "lead", () => {
        this.timer = setTimeout(() => {
          this.word = word;
          this.thud = true;
          this.timer = setTimeout(() => type(tail, "tail", () => (this.typingDone = true)), LAND_MS);
        }, BEAT_MS);
      }), wait);
    },
    destroy() { clearTimeout(this.timer); },
  }));

  // Text that types itself out once per key on this device (the phone's "thank you for voting").
  //   <p x-data="typeOut" data-text="thank you for voting" data-key="thanks-7"></p>
  Alpine.data("typeOut", () => ({
    shown: "",
    init() {
      const { text, key } = this.$el.dataset;
      const seen = "waww:typed:" + key;
      if (localStorage.getItem(seen) || matchMedia("(prefers-reduced-motion: reduce)").matches) {
        this.shown = text;
        return;
      }
      localStorage.setItem(seen, "1");
      let i = 0;
      const next = () => {
        this.shown = text.slice(0, ++i);
        if (i < text.length) this.timer = setTimeout(next, 80);
      };
      this.timer = setTimeout(next, 250);
    },
    destroy() { clearTimeout(this.timer); },
  }));

  // Hidden until the pick is revealed (after the cycle animation).
  Alpine.data("afterReveal", () => ({
    ready: false,
    init() {
      const revealIn = Number(this.$el.dataset.volatile || 0);
      if (revealIn <= 0) this.ready = true;
      else this.wait = setTimeout(() => (this.ready = true), revealIn * 1000);
    },
    destroy() { clearTimeout(this.wait); },
  }));
});
