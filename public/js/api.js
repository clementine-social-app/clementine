const state = {
  mode: "register",
  token: sessionStorage.getItem("clementine_token") || localStorage.getItem("clementine_token") || "",
  step: 1,
  isAlias: false,
  city: "Amman",
  gender: null,
  lookingFor: null,
  religiousBackground: null,
  sameBackgroundOnly: false,
  lookingAgeMin: 18,
  lookingAgeMax: 60,
  intents: [],
  smoker: null,
  drinker: null,
  pets: [],
  interests: [],
  personalVisibility: "blurred",
  photos: { public: [], match_wall: [], personality: [], personal: [] },
  me: null,
  matches: [],
  discover: { candidates: [], index: 0, photoIndex: 0, remaining: null, limit: 20 },
  appTab: "discover",
};

let sessionEpoch = 0;
const $ = (id) => document.getElementById(id);
const alertBox = $("alert");
let busyCount = 0;
let supabaseClient = null;
let realtimeInit = null;

function initRealtime() {
  if (!realtimeInit) {
    realtimeInit = (async () => {
      try {
        const config = await api("/api/config/public", { quiet: true });
        if (config.supabase_url && config.supabase_anon_key && window.supabase?.createClient) {
          supabaseClient = window.supabase.createClient(config.supabase_url, config.supabase_anon_key);
        }
      } catch {
        // Chat stays usable via polling if Realtime is unavailable.
      }
    })();
  }
  return realtimeInit;
}

function getSupabaseClient() {
  return supabaseClient;
}

function showAlert(msg) {
  if (alertBox) {
    alertBox.textContent = msg;
    alertBox.classList.remove("hidden");
  }
}

function clearAlert() {
  if (alertBox) {
    alertBox.classList.add("hidden");
    alertBox.textContent = "";
  }
}

function setBusy(on, label = "Working…") {
  busyCount = Math.max(0, busyCount + (on ? 1 : -1));
  const active = busyCount > 0;
  document.body.classList.toggle("is-busy", active);
  $("busy-bar")?.classList.toggle("hidden", !active);
  const pill = $("busy-pill");
  if (pill) {
    pill.classList.toggle("hidden", !active);
    if (active) pill.textContent = label;
  }
}

async function withBusy(label, fn) {
  setBusy(true, label);
  try {
    return await fn();
  } finally {
    setBusy(false);
  }
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (!(options.body instanceof FormData)) {
    headers["Content-Type"] = headers["Content-Type"] || "application/json";
  }
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  const quiet = options.quiet;
  delete options.quiet;
  if (!quiet) setBusy(true, options.busyLabel || "Working…");
  try {
    const res = await fetch(path, { ...options, headers });
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = { detail: text }; }
    if (!res.ok) {
      const detail = data?.detail;
      let msg;
      if (typeof detail === "string") msg = detail;
      else if (Array.isArray(detail)) msg = detail.map((d) => d.msg).join(", ");
      else if (detail && typeof detail === "object" && detail.message) msg = detail.message;
      else msg = `Request failed (${res.status})`;
      throw new Error(msg);
    }
    return data;
  } finally {
    if (!quiet) setBusy(false);
  }
}

async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (_) {
    /* fall through to legacy path */
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.cssText = "position:fixed;top:0;left:0;opacity:0;";
  (document.getElementById("invite-codes-modal") || document.body).appendChild(ta);
  ta.focus();
  ta.select();
  ta.setSelectionRange(0, text.length);
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch (_) {
    ok = false;
  }
  ta.remove();
  return ok;
}

function badge(text) {
  const s = document.createElement("span");
  s.className = "rounded-full bg-ink-700 px-3 py-1 text-xs";
  s.textContent = text;
  return s;
}

window.Clementine = {
  $,
  get state() { return state; },
  api,
  showAlert,
  clearAlert,
  updateMatchesNotification: (matches) => typeof updateMatchesNotification === "function" && updateMatchesNotification(matches),
  openProfileSheet: (targetUserId, mode) => typeof openProfileSheet === "function" && openProfileSheet(targetUserId, mode),
  loadMatches: () => typeof loadMatches === "function" && loadMatches(),
  initRealtime,
  getSupabaseClient: () => getSupabaseClient(),
};
