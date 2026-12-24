// The host's lobby and draw pages (host.html, host_draw.html). Both load this, and each swaps the
// other in without leaving the page: "start the show" (startShow) and "reset room" (resetRoom).
// That way a sound the browser has allowed keeps playing, and nothing blanks or stutters while a
// new page loads. Everything here does nothing on a page that hasn't got its parts.
(() => {
  const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  // Post a form and read the page it lands on
  async function post(form) {
    const response = await fetch(form.action, { method: "POST", body: new FormData(form) });
    return [response, new DOMParser().parseFromString(await response.text(), "text/html")];
  }

  // Put a fetched page's body, title and address in place of this one's (its scripts are here already)
  function swapIn(response, page) {
    document.title = page.title;
    for (const { name } of [...document.body.attributes]) document.body.removeAttribute(name);
    for (const { name, value } of page.body.attributes) document.body.setAttribute(name, value);
    document.body.replaceChildren(...[...page.body.childNodes].map((n) => document.adoptNode(n)));
    htmx.process(document.body);
    history.replaceState(null, "", response.url);
  }

  // Start the show. On screen: the left bar's colour comes in from the left over the movie list
  // and settings (the room code, the people and the speaker stay on top), the draw page is swapped
  // in under it, and it exits to the right as the first draw starts cycling, while the lineup's
  // controls slide up. The draw cycles until the host presses space (night.release). The cover
  // hangs off <html>, outside what's swapped, so it isn't redrawn (and doesn't flicker).
  const REVEAL_GAP_MS = 250;  // after the swap, before the cover goes and the cycle starts
  window.startShow = async (form) => {
    if (!confirm("Start the show? The movie list and settings are locked in from here.")) return;
    window.roomStarting = true;  // room.js: our own "phase" message doesn't reload this page
    form.querySelector("button").disabled = true;
    const cover = document.createElement("div");
    cover.className = "show-cover";
    cover.style.setProperty("--from", (document.querySelector(".frame-left")?.offsetWidth || 0) + "px");
    if (!still()) document.documentElement.append(cover);
    const coveredIn = wait(still() ? 0 : 600);
    try {
      const [response, page] = await post(form);
      if (!response.ok || !page.getElementById("stage")) throw new Error("not the draw page");
      await coveredIn;
      window.cycleNotBefore = Date.now() + REVEAL_GAP_MS;  // stage.js: the held cycle starts as the cover goes
      swapIn(response, page);
      if (still()) return;
      await wait(REVEAL_GAP_MS);
      cover.classList.add("show-cover-out");
      document.getElementById("lineup-controls")?.classList.add("slide-up-in");
      cover.addEventListener("animationend", () => cover.remove(), { once: true });
    } catch {
      cover.remove();
      location.reload();
    } finally {
      window.roomStarting = false;
    }
  };

  // Reset the room from the end screen: the lobby is swapped in and its contents rise from the
  // bottom (html.rise-arrive in input.css), like "Now showing" did; the bars stay put.
  window.resetRoom = async (form, question) => {
    if (!confirm(question)) return;
    window.roomStarting = true;
    form.querySelector("button").disabled = true;
    try {
      const [response, page] = await post(form);
      if (!response.ok || !page.getElementById("movie-panel")) throw new Error("not the lobby");
      const html = document.documentElement;
      if (!still()) html.classList.add("rise-arrive");
      swapIn(response, page);
      setTimeout(() => html.classList.remove("rise-arrive"), 1600);
    } catch {
      location.reload();
    } finally {
      window.roomStarting = false;
    }
  };

  // The lobby's movie list: re-rendered on settings changes, kept scrolled where it was
  const listUrl = () => document.getElementById("movie-panel")?.dataset.listUrl;
  const refreshList = () => listUrl() && htmx.ajax("GET", listUrl(), { target: "#movie-list" });
  let movieListScroll = 0;
  document.addEventListener("htmx:beforeSwap", (e) => {
    const list = e.detail.target.id === "movie-list" && e.detail.target.querySelector("ol");
    if (list) movieListScroll = list.scrollTop;
  });
  document.addEventListener("htmx:afterSwap", (e) => {
    const list = e.detail.target.id === "movie-list" && e.detail.target.querySelector("ol");
    if (list) list.scrollTop = movieListScroll;
  });
  // New ratings from phones change the ranking; quick add / remove change the list.
  document.addEventListener("room-movies", refreshList);
  document.addEventListener("room-ratings", refreshList);
  // Who's here changes the ranking only when "Only people in the room" is on.
  document.addEventListener("room-people", () => {
    if (document.querySelector("select[name=count_whom]")?.value === "present") refreshList();
  });

  // Space on the main screen does what comes next: lands the first draw's cycle, pauses or
  // resumes the vote clock (or a pitch's timer), and draws the next movie after the verdict.
  // The button it presses is marked data-space (tv_stage.html, tv_center.html).
  addEventListener("keydown", (e) => {
    if (e.code !== "Space" || e.repeat || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return;
    if (e.target.closest?.("input, textarea, select, [contenteditable]")) return;
    if ([...document.querySelectorAll("[role=dialog]")].some((d) => d.offsetParent)) return;  // quick add is open
    const button = [...document.querySelectorAll("#stage [data-space]")].find((b) => !b.disabled);
    if (!button) return;
    e.preventDefault();
    if (document.activeElement instanceof HTMLButtonElement) document.activeElement.blur();
    button.click();
  });
})();
