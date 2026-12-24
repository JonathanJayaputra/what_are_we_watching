// The screen wash between pages: links and forms marked data-wipe (creating, entering and
// joining a room) first sweep the left bar's colour in from the left, then go. The next page
// starts covered and pulls the cover back to the right (html.wipe-arrive, set in base.html's head
// from sessionStorage before the page paints; see input.css).
(() => {
  const KEY = "waww:wipe";
  const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const sweep = (go) => {
    if (still()) return go();
    const cover = document.createElement("div");
    cover.className = "wipe-cover";
    document.body.append(cover);
    cover.addEventListener("animationend", () => {
      sessionStorage.setItem(KEY, "1");
      go();
    }, { once: true });
  };
  document.addEventListener("click", (e) => {
    const link = e.target.closest("a[data-wipe]");
    if (!link || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    sweep(() => (location.href = link.href));
  });
  document.addEventListener("submit", (e) => {
    const form = e.target.closest("form[data-wipe]");
    if (!form || e.defaultPrevented) return;
    e.preventDefault();
    sweep(() => HTMLFormElement.prototype.submit.call(form));
  });
  // Back to a page the browser kept: take the cover off again
  addEventListener("pageshow", (e) => e.persisted && document.querySelectorAll(".wipe-cover").forEach((c) => c.remove()));
})();
