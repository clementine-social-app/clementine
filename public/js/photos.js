let currentPhotoModalTargetId = null;

async function compressImageFile(file, { maxWidth = 1080, quality = 0.82 } = {}) {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, maxWidth / bitmap.width);
  const width = Math.max(1, Math.round(bitmap.width * scale));
  const height = Math.max(1, Math.round(bitmap.height * scale));
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  ctx.drawImage(bitmap, 0, 0, width, height);
  bitmap.close?.();
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
  if (!blob) throw new Error("Could not compress image");
  const buffer = await blob.arrayBuffer();
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  return { contentType: "image/jpeg", dataBase64: btoa(binary), byteLength: bytes.length };
}

async function generateBlurredThumbnail(file) {
  const bitmap = await createImageBitmap(file);
  const width = 360;
  const height = 480;
  const scale = Math.max(width / bitmap.width, height / bitmap.height);
  const sourceWidth = bitmap.width * scale;
  const sourceHeight = bitmap.height * scale;
  const x = (width - sourceWidth) / 2;
  const y = (height - sourceHeight) / 2;
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  ctx.filter = "blur(12px)";
  ctx.drawImage(bitmap, x, y, sourceWidth, sourceHeight);
  bitmap.close?.();
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.6));
  if (!blob) throw new Error("Could not generate blurred thumbnail");
  return blob;
}

function openPhotoModal(url, watermarkText, targetUserId = null) {
  currentPhotoModalTargetId = targetUserId;
  const modal = $("photo-modal");
  if (!modal) return;
  const img = $("photo-modal-img");
  if (img) img.src = url;
  const layer = $("photo-modal-watermark");
  if (layer) {
    layer.innerHTML = "";
    const text = watermarkText || state.me?.username || "clementine";
    for (let i = 0; i < 24; i++) {
      const span = document.createElement("span");
      span.textContent = `@${text}`;
      layer.appendChild(span);
    }
  }
  const blockBtn = $("photo-modal-block-btn");
  if (blockBtn) {
    const showBlock = !!targetUserId && String(targetUserId) !== String(state.me?.user_id);
    blockBtn.classList.toggle("hidden", !showBlock);
  }
  modal.classList.remove("hidden");
  modal.classList.add("flex");
}

function closePhotoModal() {
  currentPhotoModalTargetId = null;
  const modal = $("photo-modal");
  if (!modal) return;
  modal.classList.add("hidden");
  modal.classList.remove("flex");
  $("photo-modal-img")?.removeAttribute("src");
}

const PHOTO_GRID_IDS = [
  "public-photo-grid",
  "match-wall-photo-grid",
  "onboarding-personality-grid",
  "onboarding-personal-grid",
];

function emptyPhotosState() {
  return {
    public: [],
    match_wall: [],
    personality: [],
    personal: [],
    owner_user_id: state.me?.user_id || null,
  };
}

function clearPhotoUI() {
  closePhotoModal();
  state.photos = emptyPhotosState();
  PHOTO_GRID_IDS.forEach((id) => {
    const grid = $(id);
    if (!grid) return;
    grid.innerHTML = "";
    const empty = document.createElement("p");
    empty.className = "col-span-2 text-xs text-mist/40";
    empty.textContent = "No photos yet.";
    grid.appendChild(empty);
  });
}

function ownedPhotosOnly(photos, ownerId) {
  if (!ownerId) return [];
  return (photos || []).filter((p) => !p.user_id || String(p.user_id) === String(ownerId));
}

function renderPhotoGrid(containerId, photos, { locked = false, watermark = "", ownerId = null } = {}) {
  const grid = $(containerId);
  if (!grid) return;
  grid.innerHTML = "";
  const safe = ownedPhotosOnly(photos, ownerId || state.me?.user_id);
  if (!safe.length) {
    const empty = document.createElement("p");
    empty.className = "col-span-2 text-xs text-mist/40";
    empty.textContent = locked ? "Locked until mutual consent." : "No photos yet.";
    grid.appendChild(empty);
    return;
  }
  safe.forEach((photo) => {
    const slot = document.createElement("div");
    slot.className = "photo-slot";
    slot.dataset.photoId = photo.id;
    slot.dataset.ownerId = photo.user_id || ownerId || "";
    if (photo.url) {
      const img = document.createElement("img");
      img.src = photo.url;
      img.alt = photo.tier;
      if (locked) img.classList.add("locked");
      slot.appendChild(img);
      if (!locked && photo.tier === "match_wall") {
        slot.style.cursor = "pointer";
        slot.addEventListener("click", () => openPhotoModal(photo.url, watermark));
      }
    } else {
      const ph = document.createElement("div");
      ph.className = "flex h-full items-center justify-center text-xs text-mist/40";
      ph.textContent = "Locked";
      slot.appendChild(ph);
    }
    const myId = state.me?.user_id;
    const isOwner = myId && (!photo.user_id || String(photo.user_id) === String(myId));

    if (isOwner) {
      const del = document.createElement("button");
      del.type = "button";
      del.className = "absolute bottom-2 right-2 rounded-full bg-black/60 px-2 py-1 text-[10px] text-white z-10";
      del.textContent = "Delete";
      del.addEventListener("click", async (e) => {
        e.stopPropagation();
        if (String(photo.user_id || myId) !== String(myId)) {
          showAlert("That photo doesn’t belong to this account.");
          clearPhotoUI();
          await loadMyPhotos();
          return;
        }
        try {
          await api(`/api/photos/${photo.id}`, { method: "DELETE", busyLabel: "Deleting…" });
          await loadMyPhotos();
        } catch (err) {
          showAlert(err.message);
          await loadMyPhotos();
        }
      });
      slot.appendChild(del);
    }
    grid.appendChild(slot);
  });
}

function paintPhotoGrids(data) {
  const ownerId = data.owner_user_id || data.target_user_id || state.me?.user_id;
  if (state.me?.user_id && ownerId && String(ownerId) !== String(state.me.user_id)) {
    console.warn("Blocked painting photos for another user", ownerId, state.me.user_id);
    clearPhotoUI();
    return;
  }
  const personality = ownedPhotosOnly(data.personality || data.public || [], ownerId);
  const personal = ownedPhotosOnly(data.personal || data.match_wall || [], ownerId);
  state.photos = {
    ...data,
    public: personality,
    personality,
    match_wall: personal,
    personal,
    owner_user_id: ownerId,
  };
  const wm = data.watermark || state.me?.username;
  renderPhotoGrid("public-photo-grid", personality, { ownerId });
  renderPhotoGrid("match-wall-photo-grid", personal, { locked: false, watermark: wm, ownerId });
  renderPhotoGrid("onboarding-personality-grid", personality, { ownerId });
  renderPhotoGrid("onboarding-personal-grid", personal, { locked: false, watermark: wm, ownerId });
}

async function loadMyPhotos() {
  if (!state.token || !state.me?.user_id) {
    clearPhotoUI();
    return;
  }
  try {
    const data = await api("/api/photos/me", { quiet: true });
    const ownerId = data.owner_user_id || data.target_user_id;
    if (!ownerId || String(ownerId) !== String(state.me.user_id)) {
      clearPhotoUI();
      showAlert("Photo privacy check failed — refreshed empty. Please try again.");
      return;
    }
    paintPhotoGrids(data);
  } catch (err) {
    console.warn("photos load failed", err);
  }
}

function mountVisibilityGrids() {
  document.querySelectorAll(".personal-visibility-grid").forEach((el) => {
    el.innerHTML = "";
    PERSONAL_VISIBILITY.forEach(([value, label]) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "chip rounded-2xl px-3 py-3 text-sm";
      b.textContent = label;
      setChipOn(b, (state.personalVisibility || "blurred") === value);
      b.addEventListener("click", async () => {
        state.personalVisibility = value;
        document.querySelectorAll(".personal-visibility-grid").forEach((container) => {
          [...container.children].forEach((child, idx) =>
            setChipOn(child, PERSONAL_VISIBILITY[idx][0] === state.personalVisibility)
          );
        });
        const p = state.me?.profile;
        const isComplete = !!(p && p.age && p.gender && p.looking_for && p.religious_background && p.interests && p.interests.length >= 4);
        if (isComplete) {
          try {
            await api("/api/profile", {
              method: "PUT",
              quiet: true,
              body: JSON.stringify({
                ...p,
                personal_photo_visibility: state.personalVisibility,
              }),
            });
            await refreshMe();
          } catch (err) {
            showAlert(err.message);
          }
        }
      });
      el.appendChild(b);
    });
  });
}

async function svgOrImageToJpegBase64(url) {
  const res = await fetch(url);
  const blob = await res.blob();
  const bitmap = await createImageBitmap(blob);
  const canvas = document.createElement("canvas");
  const maxWidth = 1080;
  const scale = Math.min(1, maxWidth / bitmap.width);
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#12100e";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close?.();
  const out = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.82));
  const buffer = await out.arrayBuffer();
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  return btoa(binary);
}

function renderStockGrid() {
  const grid = $("stock-grid");
  if (!grid) return;
  grid.innerHTML = "";
  STOCK_PHOTOS.forEach((src, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "photo-slot border border-white/10";
    btn.innerHTML = `<img src="${src}" alt="Stock ${idx + 1}" />`;
    btn.addEventListener("click", async () => {
      clearAlert();
      try {
        btn.disabled = true;
        await withBusy("Adding stock photo…", async () => {
          const dataBase64 = await svgOrImageToJpegBase64(src);
          const position = state.photos?.personality?.length || state.photos?.public?.length || 0;
          await api("/api/photos/upload", {
            method: "POST",
            quiet: true,
            body: JSON.stringify({
              tier: "public",
              position,
              content_type: "image/jpeg",
              data_base64: dataBase64,
              visibility: "public",
              stock_id: `personality-${String(idx + 1).padStart(2, "0")}`,
            }),
          });
          const data = await api("/api/photos/me", { quiet: true });
          paintPhotoGrids(data);
        });
      } catch (err) {
        showAlert(err.message);
      } finally {
        btn.disabled = false;
      }
    });
    grid.appendChild(btn);
  });
}

async function blobToBase64(blob) {
  const buffer = await blob.arrayBuffer();
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  return btoa(binary);
}

async function handlePhotoUploads(fileList, tier, visibility = "public") {
  clearAlert();
  if (!fileList || !fileList.length) return;
  const files = Array.from(fileList);
  const maxLimit = 4;
  const currentCount = tier === "public"
    ? (state.photos?.personality?.length || state.photos?.public?.length || 0)
    : (state.photos?.personal?.length || state.photos?.match_wall?.length || 0);
  const available = maxLimit - currentCount;
  if (available <= 0) {
    return showAlert(`Max ${maxLimit} ${tier === "public" ? "profile" : "personal"} photos allowed.`);
  }
  const batch = files.slice(0, available);
  if (files.length > available) {
    showAlert(`Only uploading first ${available} photo(s) (limit ${maxLimit}).`);
  }
  try {
    await withBusy(`Uploading ${batch.length} photo(s)…`, async () => {
      for (let i = 0; i < batch.length; i++) {
        const file = batch[i];
        const position = currentCount + i;
        const compressed = await compressImageFile(file);
        if (compressed.byteLength > 2 * 1024 * 1024) {
          throw new Error("Compressed image exceeds 2 MB");
        }

        const payload = {
          tier,
          position,
          content_type: compressed.contentType,
          data_base64: compressed.dataBase64,
          visibility: tier === "public" ? "public" : (visibility || "blurred"),
        };

        if (tier === "match_wall") {
          const blurredBlob = await generateBlurredThumbnail(file);
          payload.blurred_data_base64 = await blobToBase64(blurredBlob);
        }

        await api("/api/photos/upload", {
          method: "POST",
          quiet: true,
          body: JSON.stringify(payload),
        });
      }
      await loadMyPhotos();
    });
  } catch (err) {
    showAlert(err.message);
  }
}

function initPhotoEventListeners() {
  $("photo-modal-close")?.addEventListener("click", closePhotoModal);
  $("photo-modal")?.addEventListener("click", (e) => {
    if (e.target === $("photo-modal")) closePhotoModal();
  });
  $("photo-modal-block-btn")?.addEventListener("click", async () => {
    if (!currentPhotoModalTargetId) return;
    if (!confirm("Permanently wipe match, photos, and chat history?")) return;
    try {
      await api(`/api/safety/block/${currentPhotoModalTargetId}`, {
        method: "POST",
        busyLabel: "Blocking user…",
      });
      closePhotoModal();
      closeProfileSheet();
      if (state.appTab === "matches") loadMatches();
      else if (state.appTab === "discover") loadDiscover({ force: true });
    } catch (err) {
      showAlert(err.message);
    }
  });

  document.querySelectorAll(".visibility-info-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const modal = $("visibility-info-modal");
      if (modal) {
        modal.classList.remove("hidden");
        modal.classList.add("flex");
      }
    });
  });
  $("visibility-info-close")?.addEventListener("click", () => {
    const modal = $("visibility-info-modal");
    if (modal) {
      modal.classList.add("hidden");
      modal.classList.remove("flex");
    }
  });
  $("visibility-info-ok")?.addEventListener("click", () => {
    const modal = $("visibility-info-modal");
    if (modal) {
      modal.classList.add("hidden");
      modal.classList.remove("flex");
    }
  });

  $("upload-public")?.addEventListener("change", async (e) => {
    const files = e.target.files;
    await handlePhotoUploads(files, "public", "public");
    e.target.value = "";
  });
  $("upload-match-wall")?.addEventListener("change", async (e) => {
    const files = e.target.files;
    await handlePhotoUploads(files, "match_wall", state.personalVisibility || "blurred");
    e.target.value = "";
  });
  $("upload-personal-onboarding")?.addEventListener("change", async (e) => {
    const files = e.target.files;
    await handlePhotoUploads(files, "match_wall", state.personalVisibility || "blurred");
    e.target.value = "";
  });
  $("upload-personality-onboarding")?.addEventListener("change", async (e) => {
    const files = e.target.files;
    await handlePhotoUploads(files, "public", "public");
    e.target.value = "";
  });
  $("skip-personal")?.addEventListener("click", () => setStep(6));
}
