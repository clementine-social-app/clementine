function setChipOn(el, on) {
  if (el) el.classList.toggle("is-on", !!on);
}

function mountSingle(containerId, items, getSelected, setSelected, colsClass = "") {
  const el = $(containerId);
  if (!el) return;
  el.className = colsClass || el.className;
  items.forEach(([value, label]) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip rounded-2xl px-3 py-3 text-sm";
    b.textContent = label;
    b.addEventListener("click", () => {
      setSelected(getSelected() === value ? null : value);
      [...el.children].forEach((child, idx) => setChipOn(child, items[idx][0] === getSelected()));
    });
    el.appendChild(b);
  });
}

function mountMulti(containerId, items, getSelected, setSelected, { exclusiveNone = false } = {}) {
  const el = $(containerId);
  if (!el) return;
  items.forEach(([value, label]) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip rounded-full px-3 py-1.5 text-sm";
    b.textContent = label;
    b.addEventListener("click", () => {
      let next = [...getSelected()];
      if (next.includes(value)) {
        next = next.filter((v) => v !== value);
      } else if (exclusiveNone && value === "none") {
        next = ["none"];
      } else {
        next = next.filter((v) => v !== "none");
        next.push(value);
      }
      setSelected(next);
      [...el.children].forEach((child, idx) => setChipOn(child, getSelected().includes(items[idx][0])));
    });
    el.appendChild(b);
  });
}

function setAuthTab(mode) {
  state.mode = mode;
  document.querySelectorAll(".auth-tab").forEach((btn) => {
    const tab = btn.dataset.authTab || btn.getAttribute("data-auth-tab");
    setChipOn(btn, tab === mode);
  });
  const inviteField = $("invite-field");
  if (inviteField) inviteField.classList.toggle("hidden", mode !== "register");
  const authSubmit = $("auth-submit");
  if (authSubmit) authSubmit.textContent = mode === "register" ? "Create account" : "Log in";
}
window.setAuthTab = setAuthTab;

function validateRealName(name) {
  const cleaned = (name || "").trim();
  if (!cleaned) throw new Error("Enter your real name (at least 3 letters).");
  if (cleaned.includes("_")) throw new Error("Real names can’t include underscores.");
  if (/\d/.test(cleaned)) throw new Error("Real names can’t include numbers.");
  if (!/^[A-Za-z\u0600-\u06FF]+(?:[ -][A-Za-z\u0600-\u06FF]+)*$/.test(cleaned)) {
    throw new Error("Real names may only use letters, spaces, and dashes.");
  }
  const letterCount = [...cleaned].filter((ch) => /\p{L}/u.test(ch)).length;
  if (letterCount < 3) throw new Error("Real names need at least 3 letters.");
  return cleaned;
}

async function ensureDisplayName() {
  let name = $("display_name")?.value.trim();
  if (name) {
    if (!state.isAlias) {
      name = validateRealName(name);
      if ($("display_name")) $("display_name").value = name;
    }
    return name;
  }
  if (!state.isAlias) {
    throw new Error("Enter your real name (3+ letters, dashes OK — no numbers or underscores), or switch to Alias.");
  }
  const seed = $("username")?.value.trim() || "clementine";
  const data = await api(`/api/utils/suggest-aliases?name=${encodeURIComponent(seed)}`, {
    busyLabel: "Picking an alias…",
  });
  const picks = data.suggestions || [];
  if (!picks.length) {
    throw new Error("Enter a real name, type an alias, or tap Suggest aliases and pick one.");
  }
  name = picks[Math.floor(Math.random() * picks.length)];
  if ($("display_name")) $("display_name").value = name;
  setIdentity(true);
  showAlert(`No name entered — assigned alias “${name}”. Or type a real name / pick another suggestion.`);
  return name;
}

function setIdentity(isAlias) {
  state.isAlias = isAlias;
  document.querySelectorAll(".identity-btn").forEach((btn) => {
    const active = (btn.dataset.identity === "alias") === isAlias;
    btn.classList.toggle("border-peel-500", active);
    btn.classList.toggle("bg-peel-500/15", active);
    btn.classList.toggle("text-peel-400", active);
    btn.classList.toggle("border-white/10", !active);
    btn.classList.toggle("bg-ink-800", !active);
    btn.classList.toggle("text-mist/70", !active);
  });
  if ($("real-name-hint")) $("real-name-hint").classList.toggle("hidden", isAlias);
  if ($("display_name")) $("display_name").placeholder = isAlias ? "Alias (or suggest one)" : "Real name (3+ letters)";
}

function syncSameBackgroundOnlyControl() {
  const disabled = state.religiousBackground === "prefer_not_to_say";
  const wrap = $("same-background-only-wrap");
  const checkbox = $("same-background-only");
  if (wrap) wrap.classList.toggle("hidden", disabled);
  if (checkbox) {
    checkbox.disabled = disabled;
    if (disabled) state.sameBackgroundOnly = false;
    checkbox.checked = state.sameBackgroundOnly;
  }
}

function syncLookingAgeSliders(from) {
  const minEl = $("looking-age-min");
  const maxEl = $("looking-age-max");
  const fillEl = $("looking-age-fill");
  const labelEl = $("looking-age-label");
  if (!minEl || !maxEl) return;

  let min = Number(minEl.value);
  let max = Number(maxEl.value);

  const RANGE_MIN = 18;
  const RANGE_MAX = 60;

  if (from === "min" && min > max) {
    max = min;
    maxEl.value = String(max);
  }
  if (from === "max" && max < min) {
    min = max;
    minEl.value = String(min);
  }

  state.lookingAgeMin = min;
  state.lookingAgeMax = max;

  const leftPct = ((min - RANGE_MIN) / (RANGE_MAX - RANGE_MIN)) * 100;
  const rightPct = 100 - (((max - RANGE_MIN) / (RANGE_MAX - RANGE_MIN)) * 100);

  if (fillEl) {
    fillEl.style.left = `${leftPct}%`;
    fillEl.style.right = `${rightPct}%`;
  }

  if (min === max) {
    if (from === "min") {
      minEl.style.zIndex = "25";
      maxEl.style.zIndex = "20";
    } else {
      maxEl.style.zIndex = "25";
      minEl.style.zIndex = "20";
    }
  } else {
    minEl.style.zIndex = "20";
    maxEl.style.zIndex = "20";
  }

  if (labelEl) {
    labelEl.textContent = `Age: ${min} – ${max}`;
  }
}

function updateInterestsCount() {
  const n = state.interests.length;
  const el = $("interests-count");
  if (el) {
    el.textContent = INTERESTS_MIN > 0 ? `${n} selected · need ${INTERESTS_MIN}–${INTERESTS_MAX}` : `${n} selected · max ${INTERESTS_MAX}`;
    el.classList.toggle("text-peel-400", n >= INTERESTS_MIN && n <= INTERESTS_MAX);
    el.classList.toggle("text-mist/50", n < INTERESTS_MIN || n > INTERESTS_MAX);
  }
}

function toggleInterest(value, button) {
  const selected = state.interests.includes(value);
  if (selected) {
    state.interests = state.interests.filter((x) => x !== value);
    setChipOn(button, false);
  } else {
    if (state.interests.length >= INTERESTS_MAX) {
      showAlert(`You can pick at most ${INTERESTS_MAX} interests.`);
      return;
    }
    state.interests.push(value);
    setChipOn(button, true);
  }
  updateInterestsCount();
}

function renderInterests(filter = "") {
  const q = filter.trim().toLowerCase();
  const grid = $("interests-grid");
  if (!grid) return;
  grid.innerHTML = "";
  const matches = INTEREST_ITEMS.filter((item) => !q || item.label.toLowerCase().includes(q) || item.emoji.includes(q));
  if (!matches.length) {
    const empty = document.createElement("p");
    empty.className = "text-sm text-mist/50";
    empty.textContent = "No interests match that search.";
    grid.appendChild(empty);
    return;
  }
  matches.forEach((item) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip rounded-full px-3 py-1.5 text-sm";
    b.textContent = item.value;
    b.dataset.value = item.value;
    setChipOn(b, state.interests.includes(item.value));
    b.addEventListener("click", () => toggleInterest(item.value, b));
    grid.appendChild(b);
  });
}

function setStep(n) {
  state.step = n;
  if ($("step-label")) $("step-label").textContent = `${STEP_TITLES[n - 1]} · ${n}/${TOTAL_STEPS}`;
  for (let i = 1; i <= TOTAL_STEPS; i++) {
    $(`step-${i}`)?.classList.toggle("hidden", i !== n);
    const dot = document.querySelector(`[data-step-dot="${i}"]`);
    if (dot) {
      dot.classList.toggle("bg-peel-500", i <= n);
      dot.classList.toggle("bg-ink-700", i > n);
    }
  }
  const cancelBtn = $("cancel-btn");
  if (cancelBtn) cancelBtn.classList.toggle("hidden", n !== 1);
  if ($("back-btn")) $("back-btn").classList.toggle("hidden", n === 1);
  if ($("next-btn")) $("next-btn").textContent = n === TOTAL_STEPS ? "Save profile" : "Continue";
  if (n === 5 || n === 6) {
    loadMyPhotos();
  }
}

function renderProfile() {
  const me = state.me;
  const p = me?.profile || {};
  if ($("card-name")) $("card-name").textContent = p.display_name || me.username;
  if ($("card-username")) $("card-username").textContent = `@${me.username}`;
  if ($("card-alias-badge")) $("card-alias-badge").textContent = p.is_alias === false ? "[Real Name]" : "[Alias]";
  if ($("card-bio")) $("card-bio").textContent = p.bio || "";

  const badges = $("card-badges");
  if (badges) {
    badges.innerHTML = "";
    if (p.city) badges.appendChild(badge(p.city));
    if (p.age) badges.appendChild(badge(`${p.age}`));
    if (p.gender) badges.appendChild(badge(p.gender));
    if (p.looking_for) {
      const ageBit = (p.looking_age_min != null && p.looking_age_max != null)
        ? ` · ${p.looking_age_min}–${p.looking_age_max}`
        : "";
      badges.appendChild(badge(`looking: ${p.looking_for}${ageBit}`));
    }
    (p.interests || []).slice(0, 4).forEach((i) => badges.appendChild(badge(i)));
  }

  const list = $("invite-list");
  if (list) {
    list.innerHTML = "";
    (me.invite_codes || []).forEach((code) => {
      const li = document.createElement("li");
      li.className = "flex items-center justify-between rounded-2xl border border-white/10 bg-ink-800 px-4 py-3 font-mono text-sm";
      const span = document.createElement("span");
      span.textContent = code;
      const copy = document.createElement("button");
      copy.type = "button";
      copy.className = "rounded-full px-3 py-1.5 text-xs font-sans text-peel-400 hover:bg-white/5 active:bg-white/10";
      copy.textContent = "Copy";
      copy.addEventListener("click", async () => {
        const ok = await copyText(code);
        copy.textContent = ok ? "Copied" : "Failed";
        setTimeout(() => (copy.textContent = "Copy"), 1200);
      });
      li.appendChild(span);
      li.appendChild(copy);
      list.appendChild(li);
    });
    if (!(me.invite_codes || []).length) {
      list.innerHTML = `<li class="text-sm text-mist/50">No unused invite codes left.</li>`;
    }
  }

  setAppTab("discover");
  void loadMatches();
  void initRealtime();
}

async function refreshMe() {
  state.me = await api("/api/auth/me");
  const p = state.me?.profile || {};
  state.religiousBackground = p.religious_background || null;
  state.sameBackgroundOnly = !!p.same_background_only;
  state.personalVisibility = p.personal_photo_visibility || "blurred";
  syncSameBackgroundOnlyControl();
  if ($("religious-grid")) {
    [...$("religious-grid").children].forEach((child, idx) =>
      setChipOn(child, HERITAGE_OPTIONS[idx][0] === state.religiousBackground)
    );
  }
  if (p.looking_age_min != null && $("looking-age-min")) $("looking-age-min").value = String(p.looking_age_min);
  if (p.looking_age_max != null && $("looking-age-max")) $("looking-age-max").value = String(p.looking_age_max);
  syncLookingAgeSliders("min");
  mountVisibilityGrids();
  updatePanicUI();
}

function openAboutAppModal() {
  const modal = $("about-app-modal");
  if (!modal) return;
  modal.classList.remove("hidden");
  modal.classList.add("flex");
}

function closeAboutAppModal() {
  const modal = $("about-app-modal");
  if (!modal) return;
  modal.classList.add("hidden");
  modal.classList.remove("flex");
}

function closeDeleteAccountModal() {
  const modal = $("delete-account-modal");
  if (!modal) return;
  modal.classList.add("hidden");
  modal.classList.remove("flex");
  const pass = $("delete-account-password");
  if (pass) pass.value = "";
  const errBox = $("delete-account-error");
  if (errBox) {
    errBox.textContent = "";
    errBox.classList.add("hidden");
  }
}

function openDeleteAccountModal() {
  closeDeleteAccountModal();
  const modal = $("delete-account-modal");
  if (!modal) return;
  modal.classList.remove("hidden");
  modal.classList.add("flex");
  $("delete-account-password")?.focus();
}

let editState = {
  isAlias: true,
  interests: [],
};

function setEditIdentity(isAlias) {
  editState.isAlias = isAlias;
  document.querySelectorAll(".edit-identity-btn").forEach((btn) => {
    const active = (btn.dataset.editIdentity === "alias") === isAlias;
    btn.classList.toggle("border-peel-500", active);
    btn.classList.toggle("bg-peel-500/15", active);
    btn.classList.toggle("text-peel-400", active);
    btn.classList.toggle("border-white/10", !active);
    btn.classList.toggle("bg-ink-800", !active);
    btn.classList.toggle("text-mist/70", !active);
  });
}

function updateEditInterestsCount() {
  const n = editState.interests.length;
  const el = $("edit_interests_count");
  if (el) {
    el.textContent = `${n} selected · max ${INTERESTS_MAX}`;
    el.classList.toggle("text-peel-400", n <= INTERESTS_MAX);
    el.classList.toggle("text-mist/50", n > INTERESTS_MAX);
  }
}

function toggleEditInterest(value, button) {
  const selected = editState.interests.includes(value);
  if (selected) {
    editState.interests = editState.interests.filter((x) => x !== value);
    setChipOn(button, false);
  } else {
    if (editState.interests.length >= INTERESTS_MAX) {
      showAlert(`You can pick at most ${INTERESTS_MAX} interests.`);
      return;
    }
    editState.interests.push(value);
    setChipOn(button, true);
  }
  updateEditInterestsCount();
}

function renderEditInterests(filter = "") {
  const q = filter.trim().toLowerCase();
  const grid = $("edit_interests_grid");
  if (!grid) return;
  grid.innerHTML = "";
  const matches = INTEREST_ITEMS.filter((item) => !q || item.label.toLowerCase().includes(q) || item.emoji.includes(q));
  if (!matches.length) {
    const empty = document.createElement("p");
    empty.className = "text-xs text-mist/50";
    empty.textContent = "No interests match.";
    grid.appendChild(empty);
    return;
  }
  matches.forEach((item) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip rounded-full px-2.5 py-1 text-xs";
    b.textContent = item.value;
    setChipOn(b, editState.interests.includes(item.value));
    b.addEventListener("click", () => toggleEditInterest(item.value, b));
    grid.appendChild(b);
  });
}

function closeEditProfileModal() {
  const modal = $("edit-profile-modal");
  if (!modal) return;
  modal.classList.add("hidden");
  modal.classList.remove("flex");
  const errBox = $("edit-profile-error");
  if (errBox) {
    errBox.textContent = "";
    errBox.classList.add("hidden");
  }
}

function openEditProfileModal() {
  closeEditProfileModal();
  const modal = $("edit-profile-modal");
  if (!modal) return;
  const p = state.me?.profile || {};

  setEditIdentity(p.is_alias !== false);
  if ($("edit_display_name")) $("edit_display_name").value = p.display_name || "";
  if ($("edit_city")) $("edit_city").value = p.city || "Amman";
  if ($("edit_age")) $("edit_age").value = p.age != null ? String(p.age) : "20";
  if ($("edit_gender")) $("edit_gender").value = p.gender || "male";
  if ($("edit_looking_for")) $("edit_looking_for").value = p.looking_for || "both";
  if ($("edit_religious_background")) $("edit_religious_background").value = p.religious_background || "muslim_heritage";
  if ($("edit_same_background_only")) $("edit_same_background_only").checked = !!p.same_background_only;
  if ($("edit_bio")) $("edit_bio").value = p.bio || "";

  const songs = p.favorite_songs || [];
  if ($("edit_song_1")) $("edit_song_1").value = songs[0] || "";
  if ($("edit_song_2")) $("edit_song_2").value = songs[1] || "";
  if ($("edit_song_3")) $("edit_song_3").value = songs[2] || "";

  if ($("edit_smoker")) $("edit_smoker").value = p.smoker || "";
  if ($("edit_drinker")) $("edit_drinker").value = p.drinker || "";

  editState.interests = [...(p.interests || [])];
  if ($("edit_interests_search")) $("edit_interests_search").value = "";
  renderEditInterests();
  updateEditInterestsCount();

  modal.classList.remove("hidden");
  modal.classList.add("flex");
}

function initAuthOnboardingEventListeners() {
  document.querySelectorAll(".auth-tab").forEach((btn) => {
    btn.addEventListener("click", () => setAuthTab(btn.dataset.authTab || btn.getAttribute("data-auth-tab")));
  });

  $("auth-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAlert();
    const username = $("username")?.value.trim() || "";
    const password = $("password")?.value || "";
    const invite_code = $("invite_code")?.value.trim() || null;
    try {
      if ($("auth-submit")) $("auth-submit").disabled = true;
      const path = state.mode === "register" ? "/api/auth/register" : "/api/auth/login";
      const body = state.mode === "register" ? { username, password, invite_code } : { username, password };
      clearPhotoUI();
      resetDiscoverState();
      const data = await api(path, {
        method: "POST",
        body: JSON.stringify(body),
        busyLabel: state.mode === "register" ? "Creating account…" : "Logging in…",
      });
      state.token = data.access_token;
      sessionStorage.setItem("clementine_token", state.token);
      localStorage.setItem("clementine_token", state.token);
      window.ClementineChat?.clearCache();
      await refreshMe();
      clearPhotoUI();
      const p = state.me?.profile || {};
      const needsOnboarding = !p.age || !p.gender || !p.looking_for;
      if (needsOnboarding) {
        showView("onboarding");
        setStep(1);
      } else {
        renderProfile();
        showView("profile");
      }
    } catch (err) {
      showAlert(err.message);
    } finally {
      if ($("auth-submit")) $("auth-submit").disabled = false;
    }
  });

  document.querySelectorAll(".identity-btn").forEach((btn) => {
    btn.addEventListener("click", () => setIdentity(btn.dataset.identity === "alias"));
  });

  $("suggest-aliases")?.addEventListener("click", async () => {
    clearAlert();
    const name = $("display_name")?.value.trim() || $("username")?.value.trim() || "";
    try {
      const data = await api(`/api/utils/suggest-aliases?name=${encodeURIComponent(name)}`, {
        busyLabel: "Suggesting aliases…",
      });
      const box = $("alias-suggestions");
      if (!box) return;
      box.innerHTML = "";
      data.suggestions.forEach((s) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "chip rounded-full px-3 py-1.5 text-sm";
        b.textContent = s;
        b.addEventListener("click", () => {
          if ($("display_name")) $("display_name").value = s;
          setIdentity(true);
          clearAlert();
          [...box.children].forEach((c) => setChipOn(c, c.textContent === s));
        });
        box.appendChild(b);
      });
    } catch (err) {
      showAlert(err.message);
    }
  });

  const cityGrid = $("city-grid");
  if (cityGrid) {
    cityGrid.innerHTML = "";
    CITIES.forEach((city) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "chip city-btn rounded-2xl px-3 py-3 text-sm";
      b.textContent = city;
      b.dataset.city = city;
      b.addEventListener("click", () => {
        state.city = city;
        document.querySelectorAll(".city-btn").forEach((el) => setChipOn(el, el.dataset.city === city));
      });
      cityGrid.appendChild(b);
    });
    document.querySelector('.city-btn[data-city="Amman"]')?.click();
  }

  mountSingle("gender-grid", [["male", "Male"], ["female", "Female"]],
    () => state.gender, (v) => { state.gender = v; });

  mountSingle("religious-grid", HERITAGE_OPTIONS,
    () => state.religiousBackground, (v) => {
      state.religiousBackground = v;
      syncSameBackgroundOnlyControl();
    });

  $("same-background-only")?.addEventListener("change", (e) => {
    state.sameBackgroundOnly = e.target.checked;
  });

  mountSingle("looking-grid", [["male", "Men"], ["female", "Women"], ["both", "Both"]],
    () => state.lookingFor, (v) => { state.lookingFor = v; });

  $("looking-age-min")?.addEventListener("input", () => syncLookingAgeSliders("min"));
  $("looking-age-max")?.addEventListener("input", () => syncLookingAgeSliders("max"));
  syncLookingAgeSliders("min");

  mountMulti("intent-grid", INTENTS, () => state.intents, (v) => { state.intents = v; });
  mountSingle("smoker-grid", SMOKER, () => state.smoker, (v) => { state.smoker = v; });
  mountSingle("drinker-grid", DRINKER, () => state.drinker, (v) => { state.drinker = v; });
  mountMulti("pets-grid", PETS, () => state.pets, (v) => { state.pets = v; }, { exclusiveNone: true });

  if ($("interests-range-label")) {
    $("interests-range-label").textContent = INTERESTS_MIN > 0 ? `${INTERESTS_MIN}–${INTERESTS_MAX}` : `up to ${INTERESTS_MAX}`;
  }
  $("interests-search")?.addEventListener("input", (e) => renderInterests(e.target.value));
  renderInterests();
  updateInterestsCount();

  $("cancel-btn")?.addEventListener("click", () => {
    clearAlert();
    state.token = "";
    state.me = null;
    sessionStorage.removeItem("clementine_token");
    localStorage.removeItem("clementine_token");
    clearPhotoUI();
    resetDiscoverState();
    showView("landing");
  });
  $("back-btn")?.addEventListener("click", () => setStep(Math.max(1, state.step - 1)));
  $("next-btn")?.addEventListener("click", async () => {
    clearAlert();
    try {
      if (state.step === 1) {
        await ensureDisplayName();
      }
      if (state.step === 2) {
        const age = Number($("age")?.value);
        if (!state.city) return showAlert("Pick a city.");
        if (!Number.isInteger(age) || age < 18 || age > 50) return showAlert("Enter a valid age (18–50).");
        if (!state.gender) return showAlert("Select your gender.");
        if (!state.lookingFor) return showAlert("Select who you’re looking for.");
        if (!state.religiousBackground) return showAlert("Select your religious background.");
      }
      if (state.step === 4) {
        const n = state.interests.length;
        if (n < INTERESTS_MIN || n > INTERESTS_MAX) {
          const msg = INTERESTS_MIN > 0 ? `Pick between ${INTERESTS_MIN} and ${INTERESTS_MAX} interests (you have ${n}).` : `Pick at most ${INTERESTS_MAX} interests (you have ${n}).`;
          return showAlert(msg);
        }
      }
      if (state.step === TOTAL_STEPS) {
        const profilePhotoCount = (state.photos?.personality || state.photos?.public || []).length;
        const personalPhotoCount = (state.photos?.personal || state.photos?.match_wall || []).length;
        const vis = state.personalVisibility || state.me?.profile?.personal_photo_visibility || "blurred";
        const isPersonalPublic = vis === "public";
        const hasPublicPersonalPhoto = isPersonalPublic && personalPhotoCount >= 1;
        if (!hasPublicPersonalPhoto && profilePhotoCount < 1) {
          return showAlert("Add at least one profile photo (upload or pick a stock vibe).");
        }
      }
      if (state.step < TOTAL_STEPS) return setStep(state.step + 1);

      if ($("next-btn")) $("next-btn").disabled = true;
      const songs = [$("song-1")?.value, $("song-2")?.value, $("song-3")?.value]
        .map((s) => (s || "").trim())
        .filter(Boolean)
        .slice(0, 3);
      await api("/api/profile", {
        method: "PUT",
        busyLabel: "Saving profile…",
        body: JSON.stringify({
          display_name: $("display_name")?.value.trim() || null,
          is_alias: state.isAlias,
          city: state.city,
          age: Number($("age")?.value),
          gender: state.gender,
          looking_for: state.lookingFor,
          religious_background: state.religiousBackground,
          same_background_only: state.sameBackgroundOnly,
          looking_age_min: state.lookingAgeMin,
          looking_age_max: state.lookingAgeMax,
          personal_photo_visibility: state.personalVisibility || "blurred",
          intent_tags: state.intents,
          smoker: state.smoker,
          drinker: state.drinker,
          pets: state.pets,
          favorite_songs: songs,
          interests: state.interests,
          bio: $("bio")?.value.trim() || null,
        }),
      });
      await refreshMe();
      renderProfile();
      showView("profile");
    } catch (err) {
      showAlert(err.message);
    } finally {
      if ($("next-btn")) $("next-btn").disabled = false;
    }
  });

  $("invite-codes-btn")?.addEventListener("click", () => {
    const modal = $("invite-codes-modal");
    if (!modal) return;
    modal.classList.remove("hidden");
    modal.classList.add("flex");
  });
  $("invite-codes-close")?.addEventListener("click", () => {
    const modal = $("invite-codes-modal");
    if (!modal) return;
    modal.classList.add("hidden");
    modal.classList.remove("flex");
  });
  $("invite-codes-modal")?.addEventListener("click", (event) => {
    if (event.target === $("invite-codes-modal")) {
      const modal = $("invite-codes-modal");
      modal.classList.add("hidden");
      modal.classList.remove("flex");
    }
  });

  $("open-delete-account-btn")?.addEventListener("click", openDeleteAccountModal);
  $("delete-account-close")?.addEventListener("click", closeDeleteAccountModal);
  $("delete-account-cancel")?.addEventListener("click", closeDeleteAccountModal);
  $("delete-account-modal")?.addEventListener("click", (e) => {
    if (e.target === $("delete-account-modal")) closeDeleteAccountModal();
  });

  $("delete-account-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errBox = $("delete-account-error");
    if (errBox) {
      errBox.textContent = "";
      errBox.classList.add("hidden");
    }
    const password = $("delete-account-password")?.value || "";
    if (!password) {
      if (errBox) {
        errBox.textContent = "Please enter your password.";
        errBox.classList.remove("hidden");
      }
      return;
    }
    try {
      const confirmBtn = $("delete-account-confirm-btn");
      if (confirmBtn) confirmBtn.disabled = true;
      await api("/api/profile/me", {
        method: "DELETE",
        body: JSON.stringify({ password }),
        busyLabel: "Deleting account…",
      });
      closeDeleteAccountModal();
      closeChat();
      closeProfileSheet();
      closePhotoModal();
      state.token = "";
      state.me = null;
      sessionStorage.removeItem("clementine_token");
      localStorage.removeItem("clementine_token");
      window.ClementineChat?.clearCache();
      clearPhotoUI();
      resetDiscoverState();
      clearAlert();
      updatePanicUI();
      showView("landing");
      showAlert("Your account has been permanently deleted.");
    } catch (err) {
      if (errBox) {
        errBox.textContent = err.message || "Deletion failed. Check your password.";
        errBox.classList.remove("hidden");
      } else {
        showAlert(err.message);
      }
    } finally {
      const confirmBtn = $("delete-account-confirm-btn");
      if (confirmBtn) confirmBtn.disabled = false;
    }
  });

  $("landing-enter-btn")?.addEventListener("click", () => {
    if (window.Clementine?.handleEnterApp) {
      window.Clementine.handleEnterApp();
    } else {
      showView("auth");
    }
  });

  document.querySelectorAll(".edit-identity-btn").forEach((btn) => {
    btn.addEventListener("click", () => setEditIdentity(btn.dataset.editIdentity === "alias"));
  });

  $("open-edit-profile-btn")?.addEventListener("click", openEditProfileModal);
  $("edit-profile-close")?.addEventListener("click", closeEditProfileModal);
  $("edit-profile-cancel")?.addEventListener("click", closeEditProfileModal);
  $("edit-profile-modal")?.addEventListener("click", (e) => {
    if (e.target === $("edit-profile-modal")) closeEditProfileModal();
  });

  $("edit_interests_search")?.addEventListener("input", (e) => renderEditInterests(e.target.value));

  $("edit-profile-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errBox = $("edit-profile-error");
    if (errBox) {
      errBox.textContent = "";
      errBox.classList.add("hidden");
    }
    try {
      let displayName = $("edit_display_name")?.value.trim() || null;
      if (displayName && !editState.isAlias) {
        displayName = validateRealName(displayName);
      } else if (!displayName && !editState.isAlias) {
        throw new Error("Enter your real name (3+ letters), or switch to Alias.");
      }

      const age = Number($("edit_age")?.value);
      if (!Number.isInteger(age) || age < 18 || age > 50) {
        throw new Error("Enter a valid age (18–50).");
      }

      if (editState.interests.length > INTERESTS_MAX) {
        throw new Error(`Pick at most ${INTERESTS_MAX} interests.`);
      }

      const songs = [
        $("edit_song_1")?.value,
        $("edit_song_2")?.value,
        $("edit_song_3")?.value,
      ].map((s) => (s || "").trim()).filter(Boolean).slice(0, 3);

      const payload = {
        display_name: displayName,
        is_alias: editState.isAlias,
        city: $("edit_city")?.value || "Amman",
        age: age,
        gender: $("edit_gender")?.value || "male",
        looking_for: $("edit_looking_for")?.value || "both",
        religious_background: $("edit_religious_background")?.value || "muslim_heritage",
        same_background_only: !!$("edit_same_background_only")?.checked,
        looking_age_min: state.me?.profile?.looking_age_min || 18,
        looking_age_max: state.me?.profile?.looking_age_max || 60,
        personal_photo_visibility: state.personalVisibility || state.me?.profile?.personal_photo_visibility || "blurred",
        intent_tags: state.me?.profile?.intent_tags || [],
        smoker: $("edit_smoker")?.value || null,
        drinker: $("edit_drinker")?.value || null,
        pets: state.me?.profile?.pets || [],
        favorite_songs: songs,
        interests: editState.interests,
        bio: $("edit_bio")?.value.trim() || null,
      };

      if ($("edit-profile-submit")) $("edit-profile-submit").disabled = true;

      await api("/api/profile", {
        method: "PUT",
        busyLabel: "Saving profile…",
        body: JSON.stringify(payload),
      });

      await refreshMe();
      renderProfile();
      closeEditProfileModal();
      showAlert("Profile updated successfully!");
    } catch (err) {
      if (errBox) {
        errBox.textContent = err.message || "Failed to save profile.";
        errBox.classList.remove("hidden");
      } else {
        showAlert(err.message);
      }
    } finally {
      if ($("edit-profile-submit")) $("edit-profile-submit").disabled = false;
    }
  });
  $("landing-about-btn")?.addEventListener("click", openAboutAppModal);
  $("auth-back-to-landing")?.addEventListener("click", () => showView("landing"));
  $("auth-about-btn")?.addEventListener("click", openAboutAppModal);
  $("about-app-close")?.addEventListener("click", closeAboutAppModal);
  $("about-app-ok")?.addEventListener("click", closeAboutAppModal);
  $("about-app-modal")?.addEventListener("click", (e) => {
    if (e.target === $("about-app-modal")) closeAboutAppModal();
  });

  $("logout-btn")?.addEventListener("click", () => {
    closeChat();
    stopMatchesPolling();
    state.token = "";
    state.me = null;
    sessionStorage.removeItem("clementine_token");
    localStorage.removeItem("clementine_token");
    window.ClementineChat?.clearCache();
    clearPhotoUI();
    resetDiscoverState();
    clearAlert();
    updatePanicUI();
    showView("landing");
  });
}
