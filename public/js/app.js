let sessionPreloadPromise = null;

async function preloadSession() {
  if (!state.token) return null;
  try {
    await refreshMe();
    return state.me;
  } catch {
    sessionStorage.removeItem("clementine_token");
    localStorage.removeItem("clementine_token");
    state.token = "";
    state.me = null;
    clearPhotoUI();
    return null;
  }
}

async function handleEnterApp() {
  clearAlert();
  if (!state.token) {
    showView("auth");
    return;
  }

  try {
    await withBusy("Entering app…", async () => {
      if (sessionPreloadPromise) {
        await sessionPreloadPromise;
      } else if (state.token && !state.me) {
        await preloadSession();
      }
    });

    if (state.token && state.me) {
      clearPhotoUI();
      const p = state.me?.profile || {};
      const needsOnboarding = !p.age || !p.gender || !p.looking_for;
      if (!needsOnboarding) {
        renderProfile();
        showView("profile");
      } else {
        showView("onboarding");
        setStep(1);
      }
    } else {
      showView("auth");
    }
  } catch {
    sessionStorage.removeItem("clementine_token");
    localStorage.removeItem("clementine_token");
    state.token = "";
    state.me = null;
    clearPhotoUI();
    showView("auth");
  }
}

window.Clementine.handleEnterApp = handleEnterApp;

(async function boot() {
  initAuthOnboardingEventListeners();
  initPhotoEventListeners();
  initDiscoverMatchesEventListeners();
  renderStockGrid();

  setAuthTab("register");
  setIdentity(false);
  clearPhotoUI();

  // On initial page load, render the landing entry view right away without blocking
  showView("landing");

  // If a stored auth token exists, kick off background session/profile loading
  if (state.token) {
    sessionPreloadPromise = preloadSession();
  }
})();
