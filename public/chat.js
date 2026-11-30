(() => {
  const app = window.Clementine;
  if (!app) return;

  const { $, state, api, showAlert, updateMatchesNotification, openProfileSheet, loadMatches, initRealtime, getSupabaseClient } = app;
  const POLL_MS = 10000;
  const LIVE_RESYNC_MS = 30000;
  const LOOKBACK_MS = 5000;
  const CACHE_MAX = 100;
  let lastSync = 0;
  const chat = {
    matchId: null, partner: null, myId: null, epoch: 0, channel: null, live: false,
    pollTimer: null, sendChain: Promise.resolve(), messages: new Map(), pending: [],
    lastCreatedAt: null, cache: new Map(), syncInFlight: false,
  };

  const timestamp = (value) => {
    const result = Date.parse(value);
    return Number.isNaN(result) ? 0 : result;
  };
  const formatTime = (value) => {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? "" : date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  };
  function setFeedStatus(text) {
    const feed = $("chat-feed");
    let status = $("chat-status");
    if (!text) { status?.remove(); return; }
    if (!status) {
      status = document.createElement("p");
      status.id = "chat-status";
      status.className = "py-10 text-center text-sm text-mist/45";
      feed.prepend(status);
    }
    status.textContent = text;
  }
  function buildRow(sent, content, createdAt) {
    const row = document.createElement("div");
    row.className = `mb-3 flex ${sent ? "justify-end" : "justify-start"}`;
    const bubble = document.createElement("div");
    bubble.className = sent
      ? "max-w-[82%] rounded-2xl rounded-br-md bg-peel-500 px-3.5 py-2.5 text-sm text-ink-950"
      : "max-w-[82%] rounded-2xl rounded-bl-md bg-ink-800 px-3.5 py-2.5 text-sm text-mist";
    const body = document.createElement("p");
    body.className = "whitespace-pre-wrap break-words";
    body.textContent = content;
    const time = document.createElement("p");
    time.className = `mt-1 text-[10px] ${sent ? "text-ink-950/60" : "text-mist/45"}`;
    time.textContent = createdAt ? formatTime(createdAt) : "";
    bubble.append(body, time);
    row.appendChild(bubble);
    return { row, time };
  }
  function placeRow(row, createdAt, stickToBottom) {
    const feed = $("chat-feed");
    const nearBottom = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 140;
    if (!createdAt) {
      delete row.dataset.ts;
      feed.appendChild(row);
    } else {
      const ts = timestamp(createdAt);
      row.dataset.ts = String(ts);
      let reference = null;
      for (let element = feed.lastElementChild; element; element = element.previousElementSibling) {
        if (element.id === "chat-status") continue;
        if (!element.dataset.ts || Number(element.dataset.ts) > ts) reference = element;
        else break;
      }
      feed.insertBefore(row, reference);
    }
    if (stickToBottom || nearBottom) feed.scrollTop = feed.scrollHeight;
  }
  function cacheMessage(message) {
    if (!chat.lastCreatedAt || timestamp(message.created_at) > timestamp(chat.lastCreatedAt)) chat.lastCreatedAt = message.created_at;
    const key = String(message.match_id);
    if (!chat.cache.has(key)) chat.cache.set(key, new Map());
    const cached = chat.cache.get(key);
    cached.set(message.id, message);
    if (cached.size > CACHE_MAX) cached.delete(cached.keys().next().value);
  }
  function confirm(entry, message) {
    entry.row.classList.remove("opacity-60");
    entry.row.onclick = null;
    entry.time.textContent = formatTime(message.created_at);
    chat.messages.set(message.id, entry.row);
    cacheMessage(message);
    entry.row.remove();
    placeRow(entry.row, message.created_at, true);
  }
  function render(message) {
    if (!message?.id || String(message.match_id) !== chat.matchId || chat.messages.has(message.id)) return;
    const sent = String(message.sender_id) === chat.myId;
    if (sent) {
      const index = chat.pending.findIndex((entry) => entry.content === message.content);
      if (index !== -1) { confirm(chat.pending.splice(index, 1)[0], message); return; }
    }
    setFeedStatus("");
    const { row } = buildRow(sent, message.content, message.created_at);
    chat.messages.set(message.id, row);
    cacheMessage(message);
    placeRow(row, message.created_at, sent);
  }
  function stopTimers() {
    if (chat.pollTimer) clearInterval(chat.pollTimer);
    chat.pollTimer = null;
  }
  function close() {
    chat.epoch += 1;
    stopTimers();
    $("chat-view").classList.add("hidden");
    $("chat-view").classList.remove("flex");
    const client = getSupabaseClient();
    if (chat.channel && client) void client.removeChannel(chat.channel);
    Object.assign(chat, { matchId: null, partner: null, myId: null, channel: null, live: false, syncInFlight: false, lastCreatedAt: null, pending: [] });
    chat.messages.clear();
  }
  function handleError(error, epoch) {
    if (epoch !== chat.epoch) return;
    if (/unavailable|not a member|not found/i.test(error?.message || "")) { close(); showAlert(error.message); }
  }
  async function sync(epoch) {
    if (!chat.matchId || chat.syncInFlight) return;
    chat.syncInFlight = true;
    try {
      const params = new URLSearchParams({ limit: "50" });
      if (chat.lastCreatedAt) params.set("after", new Date(timestamp(chat.lastCreatedAt) - LOOKBACK_MS).toISOString());
      const data = await api(`/api/matches/${chat.matchId}/messages?${params}`, { quiet: true });
      if (epoch !== chat.epoch) return;
      lastSync = Date.now();
      (data.messages || []).forEach(render);
      if (!chat.messages.size && !chat.pending.length) setFeedStatus("Say hi 👋");
    } finally {
      chat.syncInFlight = false;
    }
  }
  function startRealtime(epoch) {
    const client = getSupabaseClient();
    if (!client || !chat.matchId) return;
    chat.channel = client.channel(`match-${chat.matchId}`).on("postgres_changes", {
      event: "INSERT", schema: "public", table: "messages", filter: `match_id=eq.${chat.matchId}`,
    }, (payload) => { if (epoch === chat.epoch) render(payload.new); }).subscribe((status) => {
      if (epoch !== chat.epoch) return;
      chat.live = status === "SUBSCRIBED";
      if (chat.live) sync(epoch).catch((error) => handleError(error, epoch));
    });
  }
  function startPolling(epoch) {
    stopTimers();
    chat.pollTimer = setInterval(() => {
      if (epoch !== chat.epoch || document.hidden || chat.syncInFlight) return;
      if (chat.live && Date.now() - lastSync < LIVE_RESYNC_MS) return;
      sync(epoch).catch((error) => handleError(error, epoch));
    }, POLL_MS);
  }
  function open(match) {
    close();
    const epoch = chat.epoch;
    const myId = state.me?.user_id ? String(state.me.user_id) : null;
    if (!myId) { showAlert("Session not ready — please try again."); return; }
    Object.assign(chat, { matchId: String(match.match_id), partner: match.partner, myId });
    match.is_unseen = false;
    void api(`/api/matches/${match.match_id}/seen`, { method: "POST", quiet: true });
    const found = state.matches?.find((item) => String(item.match_id) === String(match.match_id));
    if (found) found.is_unseen = false;
    updateMatchesNotification(state.matches);
    const partner = match.partner || {};
    $("chat-partner-name").textContent = partner.display_name || partner.username || "Match";
    const avatarImg = $("chat-partner-avatar");
    if (avatarImg) {
      const defaultStock = "/stock/personality-01.jpg";
      avatarImg.onerror = () => { avatarImg.src = defaultStock; };
      avatarImg.src = partner.public_photo_url || defaultStock;
    }
    $("chat-feed").innerHTML = "";
    $("chat-view").classList.remove("hidden");
    $("chat-view").classList.add("flex");
    $("chat-input").focus();
    const cached = chat.cache.get(chat.matchId);
    if (cached?.size) {
      [...cached.values()].sort((a, b) => timestamp(a.created_at) - timestamp(b.created_at)).forEach(render);
      $("chat-feed").scrollTop = $("chat-feed").scrollHeight;
    } else setFeedStatus("Loading messages…");
    sync(epoch).catch((error) => { if (epoch === chat.epoch) setFeedStatus(chat.messages.size ? "" : "Couldn’t load messages — retrying…"); handleError(error, epoch); });
    void initRealtime().then(() => { if (epoch === chat.epoch) startRealtime(epoch); });
    startPolling(epoch);
  }
  function send(entry, epoch) {
    chat.sendChain = chat.sendChain.then(async () => {
      if (epoch !== chat.epoch || !chat.pending.includes(entry)) return;
      try {
        const message = await api(`/api/matches/${entry.matchId}/messages`, { method: "POST", quiet: true, body: JSON.stringify({ content: entry.content }) });
        if (epoch !== chat.epoch) { cacheMessage(message); return; }
        const index = chat.pending.indexOf(entry);
        if (index !== -1) confirm(chat.pending.splice(index, 1)[0], message);
      } catch (error) {
        if (epoch !== chat.epoch) return;
        const index = chat.pending.indexOf(entry);
        if (index !== -1) chat.pending.splice(index, 1);
        entry.row.classList.add("opacity-60");
        entry.time.textContent = "Not sent — tap to retry";
        entry.time.classList.add("font-semibold");
        entry.row.onclick = () => {
          entry.row.onclick = null;
          entry.time.textContent = "Sending…";
          entry.time.classList.remove("font-semibold");
          chat.pending.push(entry);
          send(entry, epoch);
        };
        showAlert(error.message);
      }
    });
  }
  function submit() {
    const input = $("chat-input");
    const content = input.value.trim();
    if (!content || !chat.matchId || !chat.myId) return;
    input.value = "";
    setFeedStatus("");
    const { row, time } = buildRow(true, content);
    row.classList.add("opacity-60");
    time.textContent = "Sending…";
    const entry = { row, time, content, matchId: chat.matchId };
    chat.pending.push(entry);
    placeRow(row, null, true);
    send(entry, chat.epoch);
    input.focus();
  }
  $("chat-back-btn").addEventListener("click", close);
  $("chat-avatar-btn")?.addEventListener("click", () => { const partner = chat.partner; close(); if (partner?.user_id) openProfileSheet(partner.user_id, "match"); });
  $("chat-header-info")?.addEventListener("click", () => { const partner = chat.partner; close(); if (partner?.user_id) openProfileSheet(partner.user_id, "match"); });
  $("chat-form").addEventListener("submit", (event) => { event.preventDefault(); submit(); });
  $("chat-input").addEventListener("keydown", (event) => { if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); submit(); } });
  $("chat-send-btn").addEventListener("pointerdown", (event) => event.preventDefault());
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && chat.matchId) sync(chat.epoch).catch((error) => handleError(error, chat.epoch));
    if (!document.hidden && state.token && state.me && !state.me.is_panic_mode) {
      loadMatches().catch(() => {});
    }
  });
  window.addEventListener("online", () => { if (chat.matchId) sync(chat.epoch).catch((error) => handleError(error, chat.epoch)); });
  window.ClementineChat = { open, close, clearCache: () => chat.cache.clear() };
})();
