// The movie list before the show: sort by rank (#), title (AZ), sheet order or runtime, either way up.
// Remembered on this device, and kept when the list is redrawn. Voters' lists pass the modes
// without rank (they don't see ranks): movieSort(['sheet', 'title']).
//   <div x-data="movieSort"> ... <ol x-ref="list"><li data-rank="3" data-title="up" data-pos="2">
document.addEventListener("alpine:init", () => {
  const KEY = "waww:movie-sort";
  const MODES = ["rank", "title", "sheet", "runtime"];
  const load = (key) => {
    try { return JSON.parse(localStorage.getItem(key)) || {}; } catch { return {}; }
  };
  // Unranked movies (no ratings) stay at the end either way up
  const keys = {
    rank: (li) => (li.dataset.rank ? Number(li.dataset.rank) : null),
    title: (li) => li.dataset.title,
    sheet: (li) => Number(li.dataset.pos),
    runtime: (li) => Number(li.dataset.runtime),
  };
  Alpine.data("movieSort", (modes = MODES) => ({
    key: KEY + ":" + modes.join(","),
    modes,
    mode: modes[0],
    up: true,
    labels: { rank: "by rank", title: "A to Z", sheet: "in sheet order", runtime: "by runtime" },
    init() {
      const saved = load(this.key);
      if (modes.includes(saved.mode)) this.mode = saved.mode;
      if (typeof saved.up === "boolean") this.up = saved.up;
      this.apply();
    },
    after() { return modes[(modes.indexOf(this.mode) + 1) % modes.length]; },
    next() { this.mode = this.after(); this.apply(); },
    flip() { this.up = !this.up; this.apply(); },
    apply() {
      localStorage.setItem(this.key, JSON.stringify({ mode: this.mode, up: this.up }));
      const list = this.$refs.list;
      if (!list) return;
      const key = keys[this.mode], dir = this.up ? 1 : -1;
      const rows = [...list.children];
      rows.sort((a, b) => {
        const x = key(a), y = key(b);
        if (x === null || y === null) return (x === null) - (y === null);
        const c = typeof x === "string" ? x.localeCompare(y, undefined, { numeric: true }) : x - y;  // "2" before "10"
        return c * dir || Number(a.dataset.pos) - Number(b.dataset.pos);
      });
      list.append(...rows);
    },
  }));
});
