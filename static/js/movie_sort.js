// The host's movie list before the show: sort by rank (#), title (AZ) or sheet order, either
// way up. Remembered on this computer, and kept when the list is redrawn.
//   <div x-data="movieSort"> ... <ol x-ref="list"><li data-rank="3" data-title="up" data-pos="2">
document.addEventListener("alpine:init", () => {
  const KEY = "waww:movie-sort";
  const MODES = ["rank", "title", "sheet"];
  const saved = () => {
    try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch { return {}; }
  };
  // Unranked movies (no ratings) stay at the end either way up
  const keys = {
    rank: (li) => (li.dataset.rank ? Number(li.dataset.rank) : null),
    title: (li) => li.dataset.title,
    sheet: (li) => Number(li.dataset.pos),
  };
  Alpine.data("movieSort", () => ({
    mode: MODES.includes(saved().mode) ? saved().mode : "rank",
    up: saved().up ?? true,
    labels: { rank: "by rank", title: "A to Z", sheet: "in sheet order" },
    init() { this.apply(); },
    after() { return MODES[(MODES.indexOf(this.mode) + 1) % MODES.length]; },
    next() { this.mode = this.after(); this.apply(); },
    flip() { this.up = !this.up; this.apply(); },
    apply() {
      localStorage.setItem(KEY, JSON.stringify({ mode: this.mode, up: this.up }));
      const list = this.$refs.list;
      if (!list) return;
      const key = keys[this.mode], dir = this.up ? 1 : -1;
      const rows = [...list.children];
      rows.sort((a, b) => {
        const x = key(a), y = key(b);
        if (x === null || y === null) return (x === null) - (y === null);
        const c = typeof x === "string" ? x.localeCompare(y) : x - y;
        return c * dir || Number(a.dataset.pos) - Number(b.dataset.pos);
      });
      list.append(...rows);
    },
  }));
});
