// The room's live connection. Pages opt in with
//   <body data-room-socket="/ws/room/ABCD/" data-room-leave="/join/ABCD/">
// "phase" (lobby -> drawing -> done) reloads the page. Every other server event becomes a
// DOM event on <body> ("room-people", "room-movies", "room-draw"...), which
// htmx elements listen for with hx-trigger="room-people from:body" and refetch themselves.
(() => {
  const body = document.body;
  const path = body.dataset.roomSocket;
  if (!path) return;
  const status = () => document.getElementById("connection-status");
  let socket = null, timer = null, delay = 1000, everConnected = false, done = false;

  function fire(name) { body.dispatchEvent(new CustomEvent(name)); }

  function connect() {
    clearTimeout(timer);
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    socket = new WebSocket(`${scheme}://${location.host}${path}`);
    socket.onopen = () => {
      delay = 1000;
      status()?.classList.add("hidden");
      // Back after a drop: anything (even the phase) may have changed while away, so start fresh.
      if (everConnected) { done = true; location.reload(); return; }
      everConnected = true;
    };
    socket.onmessage = (e) => {
      let event;
      try { event = JSON.parse(e.data).event; } catch { return; }
      if (event === "phase") { done = true; location.reload(); return; }  // the page itself changes
      fire("room-" + event);
    };
    socket.onclose = (e) => {
      if (e.code === 4403) { done = true; location.href = body.dataset.roomLeave; return; }
      if (done) return;
      status()?.classList.remove("hidden");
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
