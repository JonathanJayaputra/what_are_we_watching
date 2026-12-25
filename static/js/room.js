// The room's live connection. Pages opt in with
//   <body data-room-socket="/ws/room/ABCD/" data-room-leave="/join/ABCD/"
//         data-room-phase="lobby" data-room-phase-url="/phase/ABCD/">
// "phase" (lobby -> drawing -> done) reloads the page. Every other server event becomes a
// DOM event on <body> ("room-people", "room-movies", "room-draw"...), which htmx elements
// listen for with hx-trigger="room-people from:body" and refetch themselves.
(() => {
  const body = document.body;
  const path = body.dataset.roomSocket;
  if (!path) return;
  const REFRESH = ["room-people", "room-movies", "room-draw", "room-ratings", "room-settings"];
  const BANNER_AFTER_MS = 2000;  // brief drops don't flash the "Reconnecting…" bar
  let socket = null, timer = null, bannerTimer = null, delay = 1000, everConnected = false, done = false;

  const fire = (name) => body.dispatchEvent(new CustomEvent(name));
  const banner = (show) => document.getElementById("connection-status")?.classList.toggle("hidden", !show);

  function reload() {
    done = true;
    // Leaving the end of the night (the host reset the room): the lobby slides up (base.html)
    if (body.dataset.roomPhase === "done" || document.getElementById("stage")?.dataset.phase === "done") {
      sessionStorage.setItem("waww:rise", "1");
    }
    location.reload();
  }

  // The night moved on (lobby -> drawing -> done). A page that already shows the new phase (the
  // main screen that started the show or ended the night swaps it in place, so its sound keeps
  // playing and the end animates) stays; any other reloads. Its own answer can land just after
  // the message, so look a moment later.
  const PHASE_SETTLE_MS = 800;
  async function phaseChanged() {
    await new Promise((r) => setTimeout(r, PHASE_SETTLE_MS));
    if (window.roomStarting) return;  // the host's own start: the draw page is on its way (host.html)
    try {
      const response = await fetch(body.dataset.roomPhaseUrl, { headers: { Accept: "application/json" } });
      const { phase } = await response.json();
      const shown = document.getElementById("stage")?.dataset.phase || body.dataset.roomPhase;
      if (phase === shown) {
        body.dataset.roomPhase = phase;
        return;
      }
    } catch {}
    reload();
  }

  // Back after a drop: reload only if the night moved on (lobby -> drawing -> done) while we
  // were away; otherwise quietly refetch what's on screen (unchanged parts aren't touched).
  async function catchUp() {
    try {
      const response = await fetch(body.dataset.roomPhaseUrl, { headers: { Accept: "application/json" } });
      if (!response.ok) return reload();
      const { phase } = await response.json();
      if (phase !== (document.getElementById("stage")?.dataset.phase || body.dataset.roomPhase)) return reload();
    } catch {
      return;  // offline again: the next reconnect tries again
    }
    REFRESH.forEach(fire);
  }

  function connect() {
    clearTimeout(timer);
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    socket = new WebSocket(`${scheme}://${location.host}${path}`);
    socket.onopen = () => {
      delay = 1000;
      clearTimeout(bannerTimer);
      banner(false);
      if (everConnected) catchUp();
      everConnected = true;
    };
    socket.onmessage = (e) => {
      let event;
      try { event = JSON.parse(e.data).event; } catch { return; }
      if (event === "phase") return phaseChanged();  // the page itself changes
      fire("room-" + event);
    };
    socket.onclose = (e) => {
      if (e.code === 4403) { done = true; location.href = body.dataset.roomLeave; return; }
      if (done) return;
      clearTimeout(bannerTimer);
      bannerTimer = setTimeout(() => banner(true), BANNER_AFTER_MS);
      timer = setTimeout(connect, delay);
      delay = Math.min(delay * 2, 10000);
    };
  }

  // Phones drop sockets when they sleep: reconnect straight away when the page is back.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && !done && socket?.readyState === WebSocket.CLOSED) {
      delay = 1000;
      connect();
    }
  });
  window.addEventListener("pagehide", () => { done = true; socket?.close(); });
  connect();
})();

// Refetches that come back unchanged don't touch the page, so nothing flickers or loses its
// place. Parts marked data-volatile (countdown seconds) are ignored in the comparison.
// A refetch triggered by a countdown ending always swaps, so the stage can't get stuck.
(() => {
  const last = new Map();  // target id -> last HTML swapped in
  const normalize = (html) => html.replace(/data-volatile="[^"]*"/g, "");
  document.addEventListener("htmx:beforeSwap", (e) => {
    const { target, requestConfig, serverResponse } = e.detail;
    if (!target.id || requestConfig?.verb !== "get" || typeof serverResponse !== "string") return;
    const html = normalize(serverResponse);
    const forced = requestConfig.triggeringEvent?.type === "deadline";
    if (!forced && last.get(target.id) === html) e.detail.shouldSwap = false;
    last.set(target.id, html);
  });
  // Anything inside a swap (a stage redraw holds the people list), or swapped in by a post, may
  // differ from what was last fetched for it: forget it, so its next refetch always lands.
  document.addEventListener("htmx:afterSwap", (e) => {
    const { target, requestConfig } = e.detail;
    if (requestConfig?.verb !== "get") last.delete(target.id);
    target.querySelectorAll?.("[id]").forEach((el) => last.delete(el.id));
  });
})();
