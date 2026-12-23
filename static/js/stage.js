// The draw stage: cycle animation, vote countdown, trailer state.
//   <div x-data="stage" data-pick-id="7" data-voting="1" data-reel='[{"title", "image"}]'
//        data-volatile="<seconds until voting opens> <seconds until it closes>" data-paused="1"?>
// When the countdown runs out the element fires "deadline", which refetches the stage (htmx),
// and the server decides the vote. Times are "seconds from now" so phone clocks don't matter.
// data-volatile is ignored when deciding whether a refetched stage changed (see room.js).
document.addEventListener("alpine:init", () => {
  Alpine.data("stage", () => ({
    revealed: true,
    frame: null,
    open: true,  // voting open
    left: 0,

    init() {
      const d = this.$el.dataset;
      const [revealIn, endsIn] = d.volatile.split(" ").map(Number);
      const reel = JSON.parse(d.reel || "[]");
      this.open = revealIn <= 0;
      this.left = Math.ceil(endsIn);

      const seenKey = "waww:seen-pick";
      const seen = localStorage.getItem(seenKey) === d.pickId;
      localStorage.setItem(seenKey, d.pickId);
      // The animation plays once per pick per device: refetching the stage doesn't replay it.
      if (reel.length && revealIn > 0 && !seen) {
        this.revealed = false;
        this.cycle(reel, revealIn * 1000);
      }
      if (!d.voting || d.paused) return;  // paused: the clock shows where it stopped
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

    destroy() {
      clearInterval(this.timer);
      clearTimeout(this.cut);
    },

    // Smash cuts: hard cuts between other movies that slow down, then land on the pick.
    cycle(frames, ms) {
      const t0 = Date.now();
      let i = 0;
      const step = () => {
        const progress = (Date.now() - t0) / ms;
        if (progress >= 1) {
          this.frame = null;
          this.revealed = true;
          return;
        }
        this.frame = frames[i++ % frames.length];
        this.cut = setTimeout(step, 70 + 380 * progress * progress);
      };
      step();
    },
  }));

  // A trailer that starts minimized; open/closed is remembered on this device between picks.
  // It loads only once the pick is revealed, and is kept (hx-preserve) when the stage
  // refreshes, so votes coming in don't restart it.
  Alpine.data("trailer", () => ({
    shown: localStorage.getItem("waww:trailer") === "open",
    ready: false,
    init() {
      const revealIn = Number(this.$el.dataset.volatile || 0);
      if (revealIn <= 0) this.ready = true;
      else this.wait = setTimeout(() => (this.ready = true), revealIn * 1000);
      this.$watch("shown", (v) => localStorage.setItem("waww:trailer", v ? "open" : "closed"));
    },
    destroy() { clearTimeout(this.wait); },
  }));
});
