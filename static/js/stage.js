// The draw stage: cycle animation, vote countdown, trailer state.
//   <div x-data="stage({pickId, revealIn, endsIn, voting, reel: [{title, image}]})">
// When the countdown runs out the element fires "deadline", which refetches the stage (htmx),
// and the server decides the vote. Times are "seconds from now" so phone clocks don't matter.
document.addEventListener("alpine:init", () => {
  Alpine.data("stage", (cfg) => ({
    revealed: true,
    frame: null,
    open: cfg.revealIn <= 0,  // voting open
    left: Math.ceil(cfg.endsIn),

    init() {
      const seenKey = "waww:seen-pick";
      const seen = localStorage.getItem(seenKey) === String(cfg.pickId);
      localStorage.setItem(seenKey, String(cfg.pickId));
      // The animation plays once per pick per device: refetching the stage doesn't replay it.
      if (cfg.reel.length && cfg.revealIn > 0 && !seen) {
        this.revealed = false;
        this.cycle(cfg.revealIn * 1000);
      }
      if (!cfg.voting) return;
      const start = Date.now();
      this.timer = setInterval(() => {
        const elapsed = (Date.now() - start) / 1000;
        this.open = elapsed >= cfg.revealIn;
        this.left = Math.max(0, Math.ceil(cfg.endsIn - elapsed));
        if (elapsed >= cfg.endsIn + 0.3) {  // a little after, so the server agrees time is up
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
    cycle(ms) {
      const frames = cfg.reel;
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
  Alpine.data("trailer", () => ({
    shown: localStorage.getItem("waww:trailer") === "open",
    init() {
      this.$watch("shown", (v) => localStorage.setItem("waww:trailer", v ? "open" : "closed"));
    },
  }));
});
