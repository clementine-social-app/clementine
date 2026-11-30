let drag = { active: false, startX: 0, dx: 0 };
let swipeInFlight = false;
let discoverInFlight = false;
let topUpInFlight = false;
let matchesPollTimer = null;
let currentSheetTargetId = null;

function showView(name) {
  ["landing", "auth", "onboarding", "profile"].forEach((v) => {
    $(`view-${v}`)?.classList.toggle("hidden", v !== name);
  });
  const appHeader = $("app-header");
  if (appHeader) appHeader.classList.toggle("hidden", name === "landing");
  const bottomNav = $("bottom-nav");
  if (bottomNav) bottomNav.classList.toggle("hidden", name !== "profile");
  setDiscoverViewportLock(name === "profile" && state.appTab === "discover");
  updatePanicUI();
  if (name !== "profile") {
    stopMatchesPolling();
    closeProfileSheet();
    closeChat();
    closePhotoModal();
    const matchModal = $("its-a-match-modal");
    if (matchModal) {
      matchModal.classList.add("hidden");
      matchModal.classList.remove("flex");
    }
  } else {
    startMatchesPolling();
  }
}

function setDiscoverViewportLock(locked) {
  const main = $("app-main");
  document.body.classList.toggle("h-[100dvh]", locked);
  document.body.classList.toggle("overflow-hidden", locked);
  main?.classList.toggle("h-[100dvh]", locked);
  main?.classList.toggle("overflow-hidden", locked);
}

function setAppTab(tab) {
  state.appTab = tab;
  document.querySelectorAll("#bottom-nav .app-tab").forEach((btn) => {
    const active = btn.dataset.appTab === tab;
    btn.classList.toggle("text-peel-400", active);
    btn.classList.toggle("font-semibold", active);
    btn.classList.toggle("text-mist/60", !active);
    btn.classList.toggle("font-medium", !active);
    btn.classList.toggle("after:opacity-0", !active);
  });
  ["discover", "matches", "me"].forEach((name) => {
    $(`tab-${name}`)?.classList.toggle("hidden", name !== tab);
  });
  if (tab === "discover") loadDiscover();
  if (tab === "matches") loadMatches();
  if (tab === "me") loadMyPhotos();
  setDiscoverViewportLock(tab === "discover" && !$("view-profile")?.classList.contains("hidden"));
}

function updatePanicUI() {
  const isPanic = !!state.me?.is_panic_mode;
  const isLogged = !!state.token && !!state.me;
  const isProfileView = !$("view-profile")?.classList.contains("hidden");
  const p = state.me?.profile || {};
  const isFullyOnboarded = isLogged && !!p.religious_background && !!p.age && !!p.gender && !!p.looking_for;
  const shouldShowBtn = isLogged && isProfileView && isFullyOnboarded;

  const btn = $("panic-toggle-btn");
  if (btn) {
    btn.classList.toggle("hidden", !shouldShowBtn);
    btn.textContent = isPanic ? "🕶️ Ghost Active" : "🕶️ Ghost Mode";
    btn.classList.toggle("bg-red-500/30", isPanic);
    btn.classList.toggle("border-red-500", isPanic);
  }
  const banner = $("panic-banner");
  if (banner) {
    banner.classList.toggle("hidden", !shouldShowBtn || !isPanic);
  }
}

async function togglePanicMode(targetState) {
  clearAlert();
  try {
    const enabled = targetState != null ? targetState : !state.me?.is_panic_mode;
    const data = await api("/api/safety/panic", {
      method: "POST",
      body: JSON.stringify({ enabled }),
      busyLabel: enabled ? "Activating Ghost Mode…" : "Restoring visibility…",
    });
    if (state.me) state.me.is_panic_mode = data.is_panic_mode;
    updatePanicUI();
    if (data.is_panic_mode) {
      $("discover-stage")?.classList.add("hidden");
      $("discover-empty")?.classList.remove("hidden");
      $("swipe-actions")?.classList.add("hidden");
      if ($("discover-empty")) {
        $("discover-empty").textContent = "Ghost Mode Active — Your profile is hidden and discovery is paused.";
      }
      if ($("matches-list")) $("matches-list").innerHTML = "";
      updateMatchesNotification();
      $("matches-empty")?.classList.remove("hidden");
      if ($("matches-empty")) {
        $("matches-empty").textContent = "Ghost Mode Active — Matches are paused while hidden.";
      }
      closeProfileSheet();
    } else {
      if ($("discover-empty")) {
        $("discover-empty").textContent = "No more profiles right now. Check back later.";
      }
      if ($("matches-empty")) {
        $("matches-empty").textContent = "No matches yet — keep discovering.";
      }
      if (state.appTab === "discover") loadDiscover({ force: true });
      else if (state.appTab === "matches") loadMatches();
    }
  } catch (err) {
    showAlert(err.message);
  }
}

function resetDiscoverState() {
  sessionEpoch += 1;
  state.discover = { candidates: [], index: 0, photoIndex: 0, remaining: null, limit: 20 };
  swipeInFlight = false;
  discoverInFlight = false;
  topUpInFlight = false;
  if ($("matches-list")) $("matches-list").innerHTML = "";
  updateMatchesNotification();
  $("swipe-photo-img")?.removeAttribute("src");
  $("swipe-next-img")?.removeAttribute("src");
  $("swipe-up-next")?.classList.add("hidden");
  $("discover-stage")?.classList.add("hidden");
  $("discover-empty")?.classList.add("hidden");
  $("swipe-actions")?.classList.add("hidden");
  const matchModal = $("its-a-match-modal");
  if (matchModal) {
    matchModal.classList.add("hidden");
    matchModal.classList.remove("flex");
  }
  closeProfileSheet();
}

function currentCandidate() {
  return state.discover.candidates[state.discover.index] || null;
}

function nextCandidate() {
  return state.discover.candidates[state.discover.index + 1] || null;
}

function updateSwipeHint() {
  const next = nextCandidate();
  const hint = $("swipe-up-next");
  if (!hint) return;
  if (!next || !currentCandidate()) {
    hint.classList.add("hidden");
    return;
  }
  hint.classList.remove("hidden");
  const photo = next.public_photos?.[0];
  if (photo?.url) {
    const nextImg = $("swipe-next-img");
    if (nextImg) nextImg.src = photo.url;
  }
  const nextName = $("swipe-next-name");
  if (nextName) nextName.textContent = next.display_name || next.username || "Next person";
}

function setSwipeControlsBusy(on) {
  const el = $("swipe-actions");
  if (el) el.classList.toggle("swipe-actions-busy", on);
}

function setPhotosLoading(on) {
  const cardEl = $("swipe-card");
  if (cardEl) cardEl.classList.toggle("photos-loading", on);
}

function renderSwipeCard() {
  const c = currentCandidate();
  const stage = $("discover-stage");
  const empty = $("discover-empty");
  const actions = $("swipe-actions");
  setSwipeControlsBusy(false);
  if (!c) {
    stage?.classList.add("hidden");
    empty?.classList.remove("hidden");
    actions?.classList.add("hidden");
    updateSwipeHint();
    return;
  }
  stage?.classList.remove("hidden");
  empty?.classList.add("hidden");
  actions?.classList.remove("hidden");
  updateSwipeHint();
  const nextPhoto = nextCandidate()?.public_photos?.[0];
  if (nextPhoto?.url) {
    const preload = new Image();
    preload.src = nextPhoto.url;
  }
  const photos = c.public_photos || [];
  state.discover.photoIndex = Math.min(state.discover.photoIndex, Math.max(0, photos.length - 1));
  const photo = photos[state.discover.photoIndex];
  const img = $("swipe-photo-img");
  const lockBadge = $("swipe-photo-lock-badge");
  const url = photo?.url || "";
  const isLocked = !!(photo && (photo.is_blurred || photo.locked));

  if (url && img) {
    img.classList.remove("hidden");
    img.style.filter = "";
    img.style.transform = "";
    if (lockBadge) lockBadge.classList.toggle("hidden", !isLocked);

    if (img.getAttribute("src") === url) {
      img.style.opacity = "1";
    } else {
      setPhotosLoading(true);
      img.onload = () => {
        setPhotosLoading(false);
        img.style.opacity = "1";
      };
      img.onerror = () => {
        setPhotosLoading(false);
        img.style.opacity = "1";
      };
      img.src = url;
    }
  } else if (img) {
    img.removeAttribute("src");
    img.classList.add("hidden");
    img.style.filter = "";
    img.style.transform = "";
    if (lockBadge) lockBadge.classList.add("hidden");
    setPhotosLoading(false);
  }
  const prevBtn = $("swipe-photo-prev");
  const nextBtn = $("swipe-photo-next");
  if (prevBtn) prevBtn.classList.toggle("hidden", state.discover.photoIndex <= 0);
  if (nextBtn) nextBtn.classList.toggle("hidden", state.discover.photoIndex >= photos.length - 1);
  if ($("swipe-name")) $("swipe-name").textContent = c.display_name || c.username || "Someone";
  if ($("swipe-age")) $("swipe-age").textContent = c.age != null ? String(c.age) : "";
  if ($("swipe-alias-badge")) $("swipe-alias-badge").textContent = c.is_alias === false ? "[Real Name]" : "[Alias]";
  if ($("swipe-likes-you")) $("swipe-likes-you").classList.toggle("hidden", !c.likes_you);

  const intentsEl = $("swipe-intents");
  if (intentsEl) {
    intentsEl.innerHTML = "";
    (c.intent_tags || []).slice(0, 3).forEach((t) => {
      const s = document.createElement("span");
      s.className = "rounded-full bg-ink-700 px-2.5 py-1 text-xs";
      s.textContent = t;
      intentsEl.appendChild(s);
    });
  }

  const interestsEl = $("swipe-interests");
  if (interestsEl) {
    const shared = new Set(c.shared_interests || []);
    interestsEl.innerHTML = "";
    (c.interests || []).slice(0, 3).forEach((interest) => {
      const s = document.createElement("span");
      const on = shared.has(interest);
      s.className = on
        ? "rounded-full bg-peel-500 px-2.5 py-1 text-xs font-medium text-ink-950"
        : "rounded-full bg-ink-700 px-2.5 py-1 text-xs";
      s.textContent = interest;
      interestsEl.appendChild(s);
    });
  }
  resetCardTransform();
}

function resetCardTransform() {
  const cardEl = $("swipe-card");
  if (!cardEl) return;
  cardEl.classList.remove("fly-like", "fly-pass", "dragging");
  cardEl.style.transform = "";
  if ($("stamp-like")) $("stamp-like").style.opacity = "0";
  if ($("stamp-pass")) $("stamp-pass").style.opacity = "0";
  drag.dx = 0;
}

async function loadDiscover({ force = false } = {}) {
  if (state.me?.is_panic_mode) {
    $("discover-stage")?.classList.add("hidden");
    $("discover-empty")?.classList.remove("hidden");
    $("swipe-actions")?.classList.add("hidden");
    if ($("discover-empty")) {
      $("discover-empty").textContent = "Ghost Mode Active — Your profile is hidden and discovery is paused.";
    }
    return;
  }
  if (discoverInFlight) return;
  if (!force && currentCandidate()) {
    return;
  }
  discoverInFlight = true;
  const epoch = sessionEpoch;
  try {
    const data = await api("/api/discover?limit=20", { busyLabel: "Finding people…" });
    if (epoch !== sessionEpoch) return;
    state.discover.candidates = data.candidates || [];
    state.discover.index = 0;
    state.discover.photoIndex = 0;
    renderSwipeCard();
  } catch (err) {
    showAlert(err.message);
  } finally {
    discoverInFlight = false;
  }
}

async function backgroundTopUp() {
  if (topUpInFlight || discoverInFlight) return;
  if (state.discover.candidates.length - state.discover.index >= 5) return;
  topUpInFlight = true;
  const epoch = sessionEpoch;
  try {
    const data = await api("/api/discover?limit=20", { quiet: true });
    if (epoch !== sessionEpoch) return;
    const incoming = data.candidates || [];
    if (!incoming.length) return;
    const seen = new Set(state.discover.candidates.map((c) => c.user_id));
    for (const c of incoming) {
      if (!seen.has(c.user_id)) {
        state.discover.candidates.push(c);
        seen.add(c.user_id);
      }
    }
    updateSwipeHint();
  } catch {
  } finally {
    topUpInFlight = false;
  }
}

function showMatchModal(c) {
  if ($("match-modal-text")) {
    $("match-modal-text").textContent = `You and ${c.display_name || c.username || "someone"} liked each other.`;
  }
  const modal = $("its-a-match-modal");
  if (modal) {
    modal.classList.remove("hidden");
    modal.classList.add("flex");
  }
}

function sendSwipe(direction) {
  if (swipeInFlight) return;
  const c = currentCandidate();
  if (!c) return;
  swipeInFlight = true;
  const cardEl = $("swipe-card");
  if (cardEl) {
    cardEl.classList.remove("dragging");
    cardEl.classList.add(direction === "like" ? "fly-like" : "fly-pass");
  }
  const stamp = direction === "like" ? $("stamp-like") : $("stamp-pass");
  if (stamp) stamp.style.opacity = "1";

  api("/api/swipe", {
    method: "POST",
    quiet: true,
    body: JSON.stringify({ target_id: c.user_id, direction }),
  })
    .then((res) => {
      if (res.matched) {
        showMatchModal(c);
        void loadMatches();
      }
    })
    .catch((err) => {
      showAlert(err.message || "Swipe failed");
    });

  setTimeout(() => {
    state.discover.index += 1;
    state.discover.photoIndex = 0;
    if (cardEl) cardEl.style.transition = "none";
    renderSwipeCard();
    if (cardEl) {
      void cardEl.offsetWidth;
      cardEl.style.transition = "";
    }
    swipeInFlight = false;
    backgroundTopUp();
  }, 170);
}

function onDragStart(clientX) {
  if (!currentCandidate()) return;
  drag.active = true;
  drag.startX = clientX;
  drag.dx = 0;
  $("swipe-card")?.classList.add("dragging");
}

function onDragMove(clientX) {
  if (!drag.active) return;
  drag.dx = clientX - drag.startX;
  const rot = drag.dx / 28;
  const cardEl = $("swipe-card");
  if (cardEl) cardEl.style.transform = `translateX(${drag.dx}px) rotate(${rot}deg)`;
  if ($("stamp-like")) $("stamp-like").style.opacity = String(Math.min(1, Math.max(0, drag.dx / 80)));
  if ($("stamp-pass")) $("stamp-pass").style.opacity = String(Math.min(1, Math.max(0, -drag.dx / 80)));
}

async function onDragEnd() {
  if (!drag.active) return;
  drag.active = false;
  $("swipe-card")?.classList.remove("dragging");
  if (drag.dx > 80) {
    await sendSwipe("like");
  } else if (drag.dx < -80) {
    await sendSwipe("pass");
  } else {
    resetCardTransform();
  }
}

function updateMatchesNotification(matches = []) {
  const notif = $("matches-notification");
  if (notif) {
    notif.classList.toggle(
      "hidden",
      !matches.some((match) => match.is_unseen),
    );
  }
}

let matchesInFlight = false;

function stopMatchesPolling() {
  if (matchesPollTimer) {
    clearInterval(matchesPollTimer);
    matchesPollTimer = null;
  }
}

function startMatchesPolling() {
  stopMatchesPolling();
  if (!state.token || !state.me) return;
  const isProfileView = !$("view-profile")?.classList.contains("hidden");
  if (!isProfileView) return;

  matchesPollTimer = setInterval(() => {
    if (!state.token || !state.me || matchesInFlight) return;
    if (document.hidden) return;
    const isProfileView = !$("view-profile")?.classList.contains("hidden");
    if (!isProfileView) {
      stopMatchesPolling();
      return;
    }
    const isChatOpen = !$("chat-view")?.classList.contains("hidden");
    if (state.appTab === "discover" || state.appTab === "matches" || isChatOpen) {
      loadMatches().catch(() => {});
    }
  }, 12000);
}

async function loadMatches() {
  if (!state.token || !state.me || matchesInFlight) return;
  matchesInFlight = true;
  try {
    const isProfileView = !$("view-profile")?.classList.contains("hidden");
    if (!isProfileView) return;
    const p = state.me?.profile || {};
    const isFullyOnboarded = !!p.religious_background && !!p.age && !!p.gender && !!p.looking_for;
    if (!isFullyOnboarded) return;

    const isChatOpen = !$("chat-view")?.classList.contains("hidden");
    if (state.appTab !== "discover" && state.appTab !== "matches" && !isChatOpen) return;

    if (state.me?.is_panic_mode) {
      if ($("matches-list")) $("matches-list").innerHTML = "";
      updateMatchesNotification();
      $("matches-empty")?.classList.remove("hidden");
      if ($("matches-empty")) {
        $("matches-empty").textContent = "Ghost Mode Active — Matches are paused while hidden.";
      }
      return;
    }
    const epoch = sessionEpoch;
    const data = await api("/api/matches", { quiet: true });
    if (epoch !== sessionEpoch) return;
    const matches = data.matches || [];
    state.matches = matches;
    updateMatchesNotification(matches);
    if (state.appTab === "matches") {
      const list = $("matches-list");
      if (!list) return;
      list.innerHTML = "";
      $("matches-empty")?.classList.toggle("hidden", matches.length > 0);
      matches.forEach((m) => {
        const li = document.createElement("li");
        li.className = `cursor-pointer rounded-2xl border bg-ink-800 p-4 transition hover:border-peel-500/40 shadow-sm ${m.is_unseen ? "border-peel-500/45 bg-peel-500/5" : "border-white/10"}`;
        const partner = m.partner || {};

        let statusText = "🔒 Photo access locked";
        let statusColor = "text-mist/50";
        if (m.match_wall_unlocked) {
          statusText = "✨ Match-Wall unlocked";
          statusColor = "text-peel-400 font-medium";
        } else if (m.partner_photo_consent) {
          statusText = "🔑 Granted you photo access";
          statusColor = "text-emerald-400 font-medium";
        } else if (m.my_photo_consent) {
          statusText = "⏳ You granted photo access";
          statusColor = "text-amber-300/80";
        }

        li.innerHTML = `
          <div class="flex items-center gap-3">
            <button type="button" class="match-profile-btn h-14 w-14 shrink-0 overflow-hidden rounded-xl bg-ink-700" aria-label="Open ${partner.display_name || partner.username || "match"}'s profile">
              ${partner.public_photo_url ? `<img src="${partner.public_photo_url}" class="h-full w-full object-cover" alt="" />` : `<div class="flex h-full items-center justify-center text-[10px] text-mist/40">No photo</div>`}
            </button>
            <div class="min-w-0 flex-1">
              <div class="flex items-center justify-between gap-2">
                <p class="font-medium text-white truncate">${partner.display_name || partner.username || "Match"} ${partner.age != null ? `· ${partner.age}` : ""}</p>
                <span class="shrink-0 rounded-full bg-peel-500/15 px-2 py-0.5 text-[10px] font-medium text-peel-400">${partner.is_alias === false ? "[Real Name]" : "[Alias]"}</span>
              </div>
              <p class="text-xs text-mist/50 mt-0.5">${partner.city || ""}</p>
              <p class="text-xs mt-1 ${statusColor}">${statusText}</p>
            </div>
          </div>`;

        li.addEventListener("click", () => openChat(m));
        li.querySelector(".match-profile-btn")?.addEventListener("click", (event) => {
          event.stopPropagation();
          openProfileSheet(partner.user_id, "match");
        });
        const messageBtn = document.createElement("button");
        messageBtn.type = "button";
        messageBtn.className = "mt-3 w-full rounded-xl border border-peel-500/40 px-3 py-2 text-xs font-medium text-peel-400 hover:bg-peel-500/10";
        messageBtn.textContent = "Message";
        messageBtn.addEventListener("click", (event) => {
          event.stopPropagation();
          openChat(m);
        });
        li.appendChild(messageBtn);
        list.appendChild(li);
      });
    }
  } catch (err) {
    showAlert(err.message);
  } finally {
    matchesInFlight = false;
  }
}

async function openProfileSheet(targetUserId, mode = "discover") {
  clearAlert();
  currentSheetTargetId = targetUserId;
  try {
    const data = await api(`/api/users/${targetUserId}/profile`, { busyLabel: "Loading profile…" });
    renderProfileSheet(data, mode);
    $("profile-detail-sheet")?.classList.remove("hidden");
    if (mode === "match") void loadMatches();
  } catch (err) {
    showAlert(err.message);
  }
}

function closeProfileSheet() {
  $("profile-detail-sheet")?.classList.add("hidden");
  currentSheetTargetId = null;
}

function renderProfileSheet(data, mode) {
  if ($("sheet-name")) $("sheet-name").textContent = data.display_name || data.username || "Profile";
  if ($("sheet-username")) $("sheet-username").textContent = data.username ? `@${data.username}` : "";
  if ($("sheet-alias-badge")) $("sheet-alias-badge").textContent = data.is_alias === false ? "[Real Name]" : "[Alias]";

  // Badges
  const badges = $("sheet-badges");
  if (badges) {
    badges.innerHTML = "";
    if (data.city) badges.appendChild(badge(data.city));
    if (data.age) badges.appendChild(badge(`${data.age} yrs`));
    if (data.gender) badges.appendChild(badge(data.gender));
    if (data.orientation || data.looking_for) badges.appendChild(badge(`looking: ${data.orientation || data.looking_for}`));
  }

  // Public Photos
  const pubGrid = $("sheet-public-photos");
  if (pubGrid) {
    pubGrid.innerHTML = "";
    const publicPhotos = (data.personality || data.public_photos || data.public || []).filter((p) => p && p.url);
    if (!publicPhotos.length) {
      pubGrid.innerHTML = `<p class="col-span-2 text-xs text-mist/40">No public photos.</p>`;
    } else {
      publicPhotos.forEach((p) => {
        const slot = document.createElement("div");
        slot.className = "photo-slot cursor-pointer";
        slot.innerHTML = `<img src="${p.url}" class="h-full w-full object-cover" alt="" />`;
        slot.addEventListener("click", () => openPhotoModal(p.url, data.watermark || state.me?.username, data.user_id));
        pubGrid.appendChild(slot);
      });
    }
  }

  // Match-Wall Photos
  const isMatch = mode === "match" || !!data.has_match || !!data.match_id;
  const mwGrid = $("sheet-match-wall-photos");
  if (mwGrid) {
    mwGrid.innerHTML = "";
    if (data.match_wall_unlocked) {
      const mwPhotos = (data.match_wall || []).filter((p) => p && p.url);
      if (mwPhotos.length) {
        mwPhotos.forEach((p) => {
          const slot = document.createElement("div");
          slot.className = "photo-slot cursor-pointer relative overflow-hidden";
          slot.innerHTML = `
            <img src="${p.url}" class="h-full w-full object-cover" alt="" />
            <div class="watermark-layer" aria-hidden="true"><span>@${data.watermark || state.me?.username || "clementine"}</span></div>
          `;
          slot.addEventListener("click", () => openPhotoModal(p.url, data.watermark || state.me?.username, data.user_id));
          mwGrid.appendChild(slot);
        });
      } else {
        const partnerName = data.display_name || data.username || "Partner";
        if (isMatch && (data.partner_photo_consent || (data.match_wall_count === 0 && (data.personal_photo_visibility === "matches_only" || data.personal_photo_visibility === "public")))) {
          mwGrid.innerHTML = `<div class="col-span-2 rounded-2xl border border-dashed border-peel-500/30 bg-peel-500/10 p-4 text-center text-xs text-peel-300">
            ℹ️ <strong>${partnerName}</strong> unlocked photo access for you, but has 0 private photos uploaded.
          </div>`;
        } else {
          mwGrid.innerHTML = `<p class="col-span-2 text-xs text-mist/40">No private photos uploaded.</p>`;
        }
      }
    } else {
      const allPublic = data.public_photos || [];
      const blurredPersonal = allPublic.filter((p) => p && (p.is_blurred || p.locked) && (p.tier === "match_wall" || p.tier === "personal"));
      const count = data.match_wall_count || blurredPersonal.length || 0;
      if (count === 0) {
        mwGrid.innerHTML = `<p class="col-span-2 text-xs text-mist/40">No private photos uploaded.</p>`;
      } else {
        for (let i = 0; i < count; i++) {
          const photo = blurredPersonal[i];
          const url = photo?.url;
          const slot = document.createElement("div");
          slot.className = "photo-slot relative overflow-hidden bg-ink-800";
          if (url) {
            slot.innerHTML = `
              <img src="${url}" class="h-full w-full object-cover" alt="" />
              <div class="absolute top-3 right-3 z-10 flex h-7 w-7 items-center justify-center rounded-full bg-black/60 text-xs shadow-md">🔒</div>
            `;
          } else {
            slot.innerHTML = `
              <div class="flex h-full w-full items-center justify-center bg-ink-800">
                <div class="absolute top-3 right-3 z-10 flex h-7 w-7 items-center justify-center rounded-full bg-black/60 text-xs shadow-md">🔒</div>
              </div>
            `;
          }
          mwGrid.appendChild(slot);
        }
      }
    }
  }

  // Lifestyle
  const lifeWrapper = $("sheet-lifestyle-wrapper");
  const life = $("sheet-lifestyle");
  if (lifeWrapper && life) {
    life.innerHTML = "";
    const lifeItems = [];
    if (data.smoking || data.smoker) lifeItems.push(`Smoking: ${data.smoking || data.smoker}`);
    if (data.drinking || data.drinker) lifeItems.push(`Drinking: ${data.drinking || data.drinker}`);
    if ((data.pets || []).length) lifeItems.push(`Pets: ${(data.pets || []).join(", ")}`);
    if (!lifeItems.length) {
      lifeWrapper.classList.add("hidden");
    } else {
      lifeWrapper.classList.remove("hidden");
      lifeItems.forEach((x) => {
        const s = document.createElement("span");
        s.className = "rounded-full bg-ink-700 px-3 py-1 text-xs";
        s.textContent = x;
        life.appendChild(s);
      });
    }
  }

  // Songs
  const songsWrapper = $("sheet-songs-wrapper");
  const songsEl = $("sheet-songs");
  if (songsWrapper && songsEl) {
    const songs = data.favorite_songs || [];
    if (songs.length) {
      songsWrapper.classList.remove("hidden");
      songsEl.innerHTML = songs.map((s, idx) => `<div>${idx + 1}. ${s}</div>`).join("");
    } else {
      songsWrapper.classList.add("hidden");
    }
  }

  // Interests (with shared highlighted)
  const interestsEl = $("sheet-interests");
  if (interestsEl) {
    interestsEl.innerHTML = "";
    const shared = new Set(data.shared_interests || []);
    (data.interests || []).forEach((interest) => {
      const s = document.createElement("span");
      const on = shared.has(interest);
      s.className = on
        ? "rounded-full bg-peel-500 px-3 py-1 text-xs font-semibold text-ink-950"
        : "rounded-full bg-ink-700 px-3 py-1 text-xs text-mist/80";
      s.textContent = interest;
      interestsEl.appendChild(s);
    });
  }

  // Bio
  if ($("sheet-bio")) $("sheet-bio").textContent = data.bio || "No bio written yet.";

  // Mode Actions & Banner
  const discoverActions = $("sheet-discover-actions");
  const matchActions = $("sheet-match-actions");
  const banner = $("sheet-match-banner");

  if (mode === "match" || isMatch) {
    discoverActions?.classList.add("hidden");
    matchActions?.classList.remove("hidden");

    const partnerName = data.display_name || data.username || "Partner";
    const targetMode = (data.personal_photo_visibility || "blurred").toLowerCase();
    const targetHasLockedPhotos = (targetMode === "blurred" || targetMode === "hidden") && (data.match_wall_count > 0) && !data.partner_photo_consent;

    if (banner) {
      if (data.partner_photo_consent) {
        banner.classList.remove("hidden");
        banner.innerHTML = `✨ <strong>${partnerName}</strong> unlocked their private photos for you.`;
      } else if (targetMode === "matches_only" || targetMode === "matches" || targetMode === "public") {
        banner.classList.remove("hidden");
        banner.innerHTML = `✨ <strong>${partnerName}</strong>'s private photos are visible to matches.`;
      } else if (data.my_photo_consent) {
        banner.classList.remove("hidden");
        banner.innerHTML = `⏳ You unlocked your private photos for <strong>${partnerName}</strong>.`;
      } else if (targetHasLockedPhotos) {
        banner.classList.remove("hidden");
        banner.innerHTML = `🔒 <strong>${partnerName}</strong> has not unlocked their private photos for you yet.`;
      } else {
        banner.classList.add("hidden");
      }
    }

    const myMode = (state.me?.profile?.personal_photo_visibility || "blurred").toLowerCase();
    const showConsentBtn = myMode !== "public" && myMode !== "matches_only" && myMode !== "matches";

    const consentBtn = $("sheet-consent-btn");
    if (consentBtn) {
      consentBtn.classList.toggle("hidden", !showConsentBtn);
      if (showConsentBtn) {
        consentBtn.textContent = data.my_photo_consent ? "Revoke My Photo Access" : "Grant My Photo Access";
        consentBtn.onclick = async () => {
          if (!data.match_id) return;
          try {
            consentBtn.disabled = true;
            const next = !data.my_photo_consent;
            await api(`/api/matches/${data.match_id}/photo-consent`, {
              method: "POST",
              busyLabel: next ? "Granting access…" : "Revoking access…",
              body: JSON.stringify({ grant: next }),
            });
            const updated = await api(`/api/users/${data.user_id}/profile`, { quiet: true });
            renderProfileSheet(updated, "match");
            loadMatches();
          } catch (err) {
            showAlert(err.message);
          } finally {
            consentBtn.disabled = false;
          }
        };
      }
    }

    if ($("sheet-message-btn")) {
      $("sheet-message-btn").onclick = () => {
        if (!data.match_id) return;
        closeProfileSheet();
        openChat({
          match_id: data.match_id,
          partner: {
            user_id: data.user_id,
            display_name: data.display_name,
            username: data.username,
            is_alias: data.is_alias,
            public_photo_url: data.public_photos?.[0]?.url || data.public?.[0]?.url || null,
          },
        });
      };
    }

    const nukeBtn = $("sheet-nuke-btn");
    if (nukeBtn) {
      nukeBtn.onclick = async () => {
        if (!confirm("Permanently wipe match, photos, and chat history?")) return;
        try {
          nukeBtn.disabled = true;
          await api(`/api/safety/block/${data.user_id}`, {
            method: "POST",
            busyLabel: "Blocking user…",
          });
          closeProfileSheet();
          loadMatches();
        } catch (err) {
          showAlert(err.message);
        } finally {
          nukeBtn.disabled = false;
        }
      };
    }
  } else {
    discoverActions?.classList.remove("hidden");
    matchActions?.classList.add("hidden");
    banner?.classList.add("hidden");

    if ($("sheet-pass-btn")) {
      $("sheet-pass-btn").onclick = () => {
        closeProfileSheet();
        sendSwipe("pass");
      };
    }
    if ($("sheet-like-btn")) {
      $("sheet-like-btn").onclick = () => {
        closeProfileSheet();
        sendSwipe("like");
      };
    }
  }
}

function openChat(match) {
  window.ClementineChat?.open(match);
}

function closeChat() {
  window.ClementineChat?.close();
}

function initDiscoverMatchesEventListeners() {
  document.querySelectorAll(".app-tab").forEach((btn) => {
    btn.addEventListener("click", () => setAppTab(btn.dataset.appTab));
  });

  $("btn-like")?.addEventListener("click", () => sendSwipe("like"));
  $("btn-pass")?.addEventListener("click", () => sendSwipe("pass"));
  $("swipe-photo-prev")?.addEventListener("click", (e) => {
    e.stopPropagation();
    const c = currentCandidate();
    if (!c?.public_photos?.length) return;
    if (state.discover.photoIndex > 0) {
      state.discover.photoIndex -= 1;
      renderSwipeCard();
    }
  });
  $("swipe-photo-next")?.addEventListener("click", (e) => {
    e.stopPropagation();
    const c = currentCandidate();
    if (!c?.public_photos?.length) return;
    if (state.discover.photoIndex < c.public_photos.length - 1) {
      state.discover.photoIndex += 1;
      renderSwipeCard();
    }
  });
  $("match-modal-close")?.addEventListener("click", () => {
    const modal = $("its-a-match-modal");
    if (modal) {
      modal.classList.add("hidden");
      modal.classList.remove("flex");
    }
  });

  $("swipe-card")?.addEventListener("click", (e) => {
    if (e.target.closest("#swipe-photo-prev") || e.target.closest("#swipe-photo-next")) return;
    if (Math.abs(drag.dx) > 8) return;
    const c = currentCandidate();
    if (c) openProfileSheet(c.user_id, "discover");
  });

  const cardEl = $("swipe-card");
  if (cardEl) {
    cardEl.addEventListener("touchstart", (e) => onDragStart(e.touches[0].clientX), { passive: true });
    cardEl.addEventListener("touchmove", (e) => onDragMove(e.touches[0].clientX), { passive: true });
    cardEl.addEventListener("touchend", () => onDragEnd());
    cardEl.addEventListener("mousedown", (e) => onDragStart(e.clientX));
  }
  window.addEventListener("mousemove", (e) => onDragMove(e.clientX));
  window.addEventListener("mouseup", () => onDragEnd());

  $("sheet-close-btn")?.addEventListener("click", closeProfileSheet);
  $("panic-toggle-btn")?.addEventListener("click", () => togglePanicMode());
  $("restore-visibility-btn")?.addEventListener("click", () => togglePanicMode(false));
}
