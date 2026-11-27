(() => {
  const isNative = Boolean(
    window.Capacitor &&
      typeof window.Capacitor.isNativePlatform === "function" &&
      window.Capacitor.isNativePlatform()
  );

  const savedApiOverride = (localStorage.getItem("tarelka_api_url") || "").trim().replace(/\/+$/, "");
  const API_BASE_URL = savedApiOverride
    ? savedApiOverride
    : isNative
      ? String(window.APP_CONFIG?.API_BASE_URL || "").replace(/\/+$/, "")
      : "";

  function apiUrl(path) {
    return `${API_BASE_URL}${path}`;
  }

  function getOrCreateUserId() {
    let uid = localStorage.getItem("tarelka_user_id");
    if (!uid) {
      uid = `u_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`;
      localStorage.setItem("tarelka_user_id", uid);
    }
    return uid;
  }

  const USER_ID = getOrCreateUserId();
  function getAuthToken() {
    return localStorage.getItem("tarelka_auth_token") || "";
  }
  function setAuthToken(tok) {
    if (tok) localStorage.setItem("tarelka_auth_token", tok);
    else localStorage.removeItem("tarelka_auth_token");
  }
  function userHeaders(extra = {}) {
    const h = { "X-User-Id": USER_ID, ...extra };
    const tok = getAuthToken();
    if (tok) h["Authorization"] = `Bearer ${tok}`;
    return h;
  }

  const MEAL_TYPE_LABELS = {
    breakfast: "Завтрак",
    lunch: "Обед",
    dinner: "Ужин",
    snack: "Перекус",
  };

  const GOAL_LABELS = {
    lose: "Похудение",
    maintain: "Поддержание",
    gain: "Набор",
  };

  const WEEKDAYS_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
  const WEEKDAYS_FULL = ["Воскресенье", "Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота"];
  const MONTHS_GEN = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
  ];

  const todayISO = getLocalISODate(new Date());

  const state = {
    file: null,
    previewUrl: null,
    lastResult: null,
    selectedDate: todayISO,
    dailyGoal: 2000,
    isAnalyzing: false,
    historyDays: 7,
    editingMealId: null,
    camMode: "food",
    voiceMode: false,
  };

  // Bottom nav & desktop sidebar nav
  const bnavBtns = document.querySelectorAll(".bnav-btn");
  const snavBtns = document.querySelectorAll(".snav-btn");
  const openCameraNavBtn = document.getElementById("openCameraNavBtn");
  const desktopCameraBtn = document.getElementById("desktopCameraBtn");
  const desktopSettingsBtn = document.getElementById("desktopSettingsBtn");
  const tabViews = {
    today: document.getElementById("tab-today"),
    diary: document.getElementById("tab-diary"),
    ai: document.getElementById("tab-ai"),
    profile: document.getElementById("tab-profile"),
  };

  // Today screen
  const themeToggleBtn = document.getElementById("themeToggleBtn");
  const streakBadgeBtn = document.getElementById("streakBadgeBtn");
  const weekStrip = document.getElementById("weekStrip");
  const heroCalorieNumber = document.getElementById("heroCalorieNumber");
  const heroCalorieSub = document.getElementById("heroCalorieSub");
  const calorieRingProgress = document.getElementById("calorieRingProgress");
  const dayProtein = document.getElementById("dayProtein");
  const dayFat = document.getElementById("dayFat");
  const dayCarbs = document.getElementById("dayCarbs");
  const dayProteinGoal = document.getElementById("dayProteinGoal");
  const dayFatGoal = document.getElementById("dayFatGoal");
  const dayCarbsGoal = document.getElementById("dayCarbsGoal");
  const waterAmount = document.getElementById("waterAmount");
  const waterGoal = document.getElementById("waterGoal");
  const waterProgressFill = document.getElementById("waterProgressFill");
  const waterBtns = document.querySelectorAll("[data-water-add]");
  const diaryList = document.getElementById("diaryList");
  const quickMealTypeSelect = document.getElementById("quickMealTypeSelect");
  const quickTabBtns = document.querySelectorAll("[data-quick-tab]");
  const favoritesList = document.getElementById("favoritesList");
  const frequentList = document.getElementById("frequentList");

  // Diary/History screen
  const historyRangeLabel = document.getElementById("historyRangeLabel");
  const historyDayBtns = document.querySelectorAll("[data-history-days]");
  const avgCalories = document.getElementById("avgCalories");
  const caloriesBarChart = document.getElementById("caloriesBarChart");
  const macrosDonutChart = document.getElementById("macrosDonutChart");
  const macrosDonutLegend = document.getElementById("macrosDonutLegend");
  const previousDaysList = document.getElementById("previousDaysList");

  // Camera overlay
  const cameraOverlay = document.getElementById("cameraOverlay");
  const closeCameraBtn = document.getElementById("closeCameraBtn");
  const toggleVoiceModeBtn = document.getElementById("toggleVoiceModeBtn");
  const camPhotoSection = document.getElementById("camPhotoSection");
  const voiceTextForm = document.getElementById("voiceTextForm");
  const cameraShutterBar = document.getElementById("cameraShutterBar");
  const cameraInput = document.getElementById("cameraInput");
  const galleryInput = document.getElementById("galleryInput");
  const labelFileInput = document.getElementById("labelFileInput");
  const cameraViewfinder = document.getElementById("cameraViewfinder");
  const liveCameraVideo = document.getElementById("liveCameraVideo");
  const vfPlaceholder = document.getElementById("vfPlaceholder");
  const previewImage = document.getElementById("previewImage");
  let liveCameraStream = null;
  const camModeBtns = document.querySelectorAll("[data-cam-mode]");
  const camFoodExtra = document.getElementById("camFoodExtra");
  const camBarcodeExtra = document.getElementById("camBarcodeExtra");
  const commentInput = document.getElementById("commentInput");
  const analyzeBtn = document.getElementById("analyzeBtn");
  const takePhotoBtn = document.getElementById("takePhotoBtn");
  const chooseGalleryBtn = document.getElementById("chooseGalleryBtn");
  const clearPhotoBtn = document.getElementById("clearPhotoBtn");
  const statusBanner = document.getElementById("statusBanner");

  // Result overlay
  const resultOverlay = document.getElementById("resultOverlay");
  const resultBackBtn = document.getElementById("resultBackBtn");
  const mealTypeSelect = document.getElementById("mealTypeSelect");
  const resultPreviewImg = document.getElementById("resultPreviewImg");
  const resultPhotoPlaceholder = document.getElementById("resultPhotoPlaceholder");
  const resMainTitle = document.getElementById("resMainTitle");
  const resMainMeta = document.getElementById("resMainMeta");
  const resTotalCalories = document.getElementById("resTotalCalories");
  const resKcalRange = document.getElementById("resKcalRange");
  const goalScoreBox = document.getElementById("goalScoreBox");
  const goalScoreValue = document.getElementById("goalScoreValue");
  const goalScoreComment = document.getElementById("goalScoreComment");
  const resTotalProtein = document.getElementById("resTotalProtein");
  const resTotalFat = document.getElementById("resTotalFat");
  const resTotalCarbs = document.getElementById("resTotalCarbs");
  const questionsContainer = document.getElementById("questionsContainer");
  const warningsContainer = document.getElementById("warningsContainer");
  const itemsContainer = document.getElementById("itemsContainer");
  const saveMealBtn = document.getElementById("saveMealBtn");

  // Profile screen
  const aiUsagePill = document.getElementById("aiUsagePill");
  const weightLatestVal = document.getElementById("weightLatestVal");
  const weightDeltaVal = document.getElementById("weightDeltaVal");
  const weightLineChart = document.getElementById("weightLineChart");
  const weightForm = document.getElementById("weightForm");
  const weightDateInput = document.getElementById("weightDateInput");
  const weightKgInput = document.getElementById("weightKgInput");
  const profSummaryGoal = document.getElementById("profSummaryGoal");
  const normCalories = document.getElementById("normCalories");
  const normProtein = document.getElementById("normProtein");
  const normFatCarbs = document.getElementById("normFatCarbs");
  const normWater = document.getElementById("normWater");
  const statStreakSummary = document.getElementById("statStreakSummary");
  const profileForm = document.getElementById("profileForm");
  const profGender = document.getElementById("profGender");
  const profAge = document.getElementById("profAge");
  const profHeight = document.getElementById("profHeight");
  const profWeight = document.getElementById("profWeight");
  const profActivity = document.getElementById("profActivity");
  const profGoal = document.getElementById("profGoal");
  const achievementsGrid = document.getElementById("achievementsGrid");

  const toastEl = document.getElementById("toast");
  let toastTimer = null;

  function initTheme() {
    const saved = localStorage.getItem("tarelka_theme") || "light";
    document.documentElement.setAttribute("data-theme", saved);
    if (themeToggleBtn) themeToggleBtn.textContent = saved === "dark" ? "Светлая" : "Тёмная";
  }

  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme") || "light";
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("tarelka_theme", next);
    if (themeToggleBtn) themeToggleBtn.textContent = next === "dark" ? "Светлая" : "Тёмная";
  }

  function init() {
    if (isNative) {
      document.body.classList.add("is-apk");
    }
    initTheme();
    const defaultMeal = guessMealTypeByTime();
    mealTypeSelect.value = defaultMeal;
    quickMealTypeSelect.value = defaultMeal;
    weightDateInput.value = todayISO;

    renderWeekStrip();
    bindEvents();
    loadDiary(state.selectedDate);
    loadFavorites();
    loadGamification();
    loadProfile();
    loadAiUsage();
  }

  function guessMealTypeByTime() {
    const h = new Date().getHours();
    if (h >= 5 && h < 11) return "breakfast";
    if (h >= 11 && h < 16) return "lunch";
    if (h >= 16 && h < 22) return "dinner";
    return "snack";
  }

  function switchTab(tabName) {
    bnavBtns.forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.tab === tabName);
    });
    snavBtns.forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.tab === tabName);
    });
    Object.entries(tabViews).forEach(([k, el]) => {
      if (el) el.hidden = k !== tabName;
    });
    if (tabName === "diary") {
      loadHistory(state.historyDays);
    } else if (tabName === "profile") {
      loadProfile();
      loadWeightHistory();
      loadGamification();
    } else if (tabName === "today") {
      renderWeekStrip();
      loadDiary(state.selectedDate);
    }
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  function renderWeekStrip() {
    const base = parseISO(state.selectedDate);
    const dayOfWeek = (base.getDay() + 6) % 7; // Mon=0 .. Sun=6
    const monday = new Date(base.getFullYear(), base.getMonth(), base.getDate() - dayOfWeek);

    weekStrip.innerHTML = "";
    for (let i = 0; i < 7; i += 1) {
      const dt = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + i);
      const iso = getLocalISODate(dt);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "day-pill";
      if (iso === state.selectedDate) btn.classList.add("is-selected");
      if (iso === todayISO) btn.classList.add("is-today");
      btn.innerHTML = `
        <span class="day-pill-name">${WEEKDAYS_SHORT[i]}</span>
        <span class="day-pill-num">${dt.getDate()}</span>
      `;
      btn.addEventListener("click", () => {
        state.selectedDate = iso;
        state.editingMealId = null;
        renderWeekStrip();
        loadDiary(iso);
      });
      weekStrip.appendChild(btn);
    }
  }

  function openCameraOverlay() {
    cameraOverlay.hidden = false;
    hideBanner();
    if (!state.file && !state.voiceMode && state.camMode !== "barcode") {
      startLiveCamera();
    }
  }

  function closeCameraOverlay() {
    cameraOverlay.hidden = true;
    stopLiveCamera();
    window.AppBridge?.stopBarcodeScanner?.();
  }

  async function startLiveCamera() {
    if (isNative || !navigator.mediaDevices?.getUserMedia || state.file) return;
    stopLiveCamera();
    try {
      liveCameraStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment" },
        audio: false,
      });
      liveCameraVideo.srcObject = liveCameraStream;
      liveCameraVideo.hidden = false;
      vfPlaceholder.hidden = true;
      previewImage.hidden = true;
    } catch (_err) {
      // No webcam or permission denied: keep clean tap/drag-and-drop placeholder
      liveCameraVideo.hidden = true;
      if (!state.file) vfPlaceholder.hidden = false;
    }
  }

  function stopLiveCamera() {
    if (liveCameraStream) {
      liveCameraStream.getTracks().forEach((t) => t.stop());
      liveCameraStream = null;
    }
    if (liveCameraVideo) {
      liveCameraVideo.srcObject = null;
      liveCameraVideo.hidden = true;
    }
  }

  function captureFromLiveVideo() {
    if (!liveCameraStream || liveCameraVideo.hidden || !liveCameraVideo.videoWidth) return false;
    const canvas = document.createElement("canvas");
    canvas.width = liveCameraVideo.videoWidth;
    canvas.height = liveCameraVideo.videoHeight;
    canvas.getContext("2d").drawImage(liveCameraVideo, 0, 0);
    canvas.toBlob((blob) => {
      if (!blob) return;
      const file = new File([blob], `camera_${Date.now()}.jpg`, { type: "image/jpeg" });
      stopLiveCamera();
      if (state.camMode === "label") {
        window.AppBridge?.processLabelFile?.(file);
      } else {
        handleFileSelect(file);
      }
    }, "image/jpeg", 0.9);
    return true;
  }

  function setCameraMode(mode) {
    state.camMode = mode;
    state.voiceMode = false;
    toggleVoiceModeBtn.textContent = "Текст / Голос";
    camPhotoSection.hidden = false;
    voiceTextForm.hidden = true;
    cameraShutterBar.hidden = mode === "barcode";

    camModeBtns.forEach((b) => b.classList.toggle("is-active", b.dataset.camMode === mode));
    camFoodExtra.hidden = mode !== "food";
    camBarcodeExtra.hidden = mode !== "barcode";

    if (mode === "barcode") {
      stopLiveCamera();
      window.AppBridge?.startBarcodeScanner?.();
    } else {
      window.AppBridge?.stopBarcodeScanner?.();
      if (!state.file) startLiveCamera();
    }
    hideBanner();
  }

  function bindEvents() {
    bnavBtns.forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));
    snavBtns.forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));
    streakBadgeBtn.addEventListener("click", () => switchTab("profile"));
    openCameraNavBtn.addEventListener("click", openCameraOverlay);
    desktopCameraBtn?.addEventListener("click", openCameraOverlay);
    desktopSettingsBtn?.addEventListener("click", () => {
      const ov = document.getElementById("settingsOverlay");
      if (ov) ov.hidden = false;
    });
    closeCameraBtn.addEventListener("click", closeCameraOverlay);

    toggleVoiceModeBtn.addEventListener("click", () => {
      state.voiceMode = !state.voiceMode;
      camPhotoSection.hidden = state.voiceMode;
      cameraShutterBar.hidden = state.voiceMode || state.camMode === "barcode";
      voiceTextForm.hidden = !state.voiceMode;
      toggleVoiceModeBtn.textContent = state.voiceMode ? "Камера" : "Текст / Голос";
      if (state.voiceMode) window.AppBridge?.stopBarcodeScanner?.();
      hideBanner();
    });

    camModeBtns.forEach((btn) => btn.addEventListener("click", () => setCameraMode(btn.dataset.camMode)));

    takePhotoBtn.addEventListener("click", () => {
      if (captureFromLiveVideo()) return;
      if (state.camMode === "label") {
        labelFileInput.click();
      } else {
        pickPhoto("CAMERA");
      }
    });

    cameraViewfinder?.addEventListener("click", () => {
      if (state.camMode === "barcode") return;
      if (captureFromLiveVideo()) return;
      if (state.camMode === "label") labelFileInput.click();
      else galleryInput.click();
    });

    cameraViewfinder?.addEventListener("dragover", (e) => {
      e.preventDefault();
      cameraViewfinder.classList.add("is-dragover");
    });
    cameraViewfinder?.addEventListener("dragleave", () => {
      cameraViewfinder.classList.remove("is-dragover");
    });
    cameraViewfinder?.addEventListener("drop", (e) => {
      e.preventDefault();
      cameraViewfinder.classList.remove("is-dragover");
      const file = e.dataTransfer?.files?.[0];
      if (!file) return;
      stopLiveCamera();
      if (state.camMode === "label") window.AppBridge?.processLabelFile?.(file);
      else handleFileSelect(file);
    });

    chooseGalleryBtn.addEventListener("click", () => {
      if (state.camMode === "label") {
        labelFileInput.click();
      } else {
        pickPhoto("PHOTOS");
      }
    });

    clearPhotoBtn.addEventListener("click", clearPhoto);
    cameraInput.addEventListener("change", (e) => handleFileSelect(e.target.files?.[0]));
    galleryInput.addEventListener("change", (e) => handleFileSelect(e.target.files?.[0]));
    analyzeBtn.addEventListener("click", runAnalysis);

    resultBackBtn.addEventListener("click", () => {
      resultOverlay.hidden = true;
    });
    saveMealBtn.addEventListener("click", saveCurrentMeal);

    // Quick add tabs
    quickTabBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.quickTab;
        quickTabBtns.forEach((b) => b.classList.toggle("is-active", b === btn));
        favoritesList.hidden = target !== "favorites";
        frequentList.hidden = target !== "frequent";
      });
    });

    // Water buttons
    waterBtns.forEach((btn) => {
      btn.addEventListener("click", () => addWaterAmount(parseInt(btn.dataset.waterAdd, 10)));
    });

    // History period buttons
    historyDayBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        state.historyDays = parseInt(btn.dataset.historyDays, 10);
        historyDayBtns.forEach((b) => b.classList.toggle("is-active", b === btn));
        loadHistory(state.historyDays);
      });
    });

    // Weight & Profile forms
    weightForm.addEventListener("submit", saveWeightEntry);
    profileForm.addEventListener("submit", saveProfileForm);
  }

  async function pickPhoto(source) {
    const cameraPlugin = window.Capacitor?.Plugins?.Camera;
    if (isNative && cameraPlugin && typeof cameraPlugin.getPhoto === "function") {
      try {
        const photo = await cameraPlugin.getPhoto({
          quality: 88,
          allowEditing: false,
          resultType: "dataUrl",
          source,
          promptLabelHeader: "Фото еды",
          promptLabelPhoto: "Галерея",
          promptLabelPicture: "Сфотографировать",
        });
        if (!photo || !photo.dataUrl) return;
        const file = dataUrlToFile(photo.dataUrl, `meal_${Date.now()}.jpg`);
        handleFileSelect(file);
      } catch (err) {
        const msg = String(err?.message || err || "");
        if (!/cancel/i.test(msg)) {
          showBanner("Не удалось получить фото. Проверьте разрешения камеры.", "error");
        }
      }
      return;
    }
    if (source === "CAMERA") cameraInput.click();
    else galleryInput.click();
  }

  function dataUrlToFile(dataUrl, filename) {
    const [meta, base64] = dataUrl.split(",");
    const mimeMatch = meta.match(/:(.*?);/);
    const mime = mimeMatch ? mimeMatch[1] : "image/jpeg";
    const binary = atob(base64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
    return new File([bytes], filename, { type: mime });
  }

  function handleFileSelect(file) {
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      showBanner("Выберите изображение (JPG, PNG, WEBP).", "error");
      return;
    }
    stopLiveCamera();
    if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
    state.file = file;
    state.previewUrl = URL.createObjectURL(file);
    previewImage.src = state.previewUrl;
    previewImage.hidden = false;
    vfPlaceholder.hidden = true;
    analyzeBtn.hidden = false;
    clearPhotoBtn.hidden = false;
    hideBanner();
  }

  function clearPhoto() {
    if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
    state.file = null;
    state.previewUrl = null;
    cameraInput.value = "";
    galleryInput.value = "";
    previewImage.src = "";
    previewImage.hidden = true;
    vfPlaceholder.hidden = false;
    analyzeBtn.hidden = true;
    clearPhotoBtn.hidden = true;
    hideBanner();
    if (!cameraOverlay.hidden && !state.voiceMode && state.camMode !== "barcode") {
      startLiveCamera();
    }
  }

  async function runAnalysis() {
    if (state.isAnalyzing || !state.file) return;
    hideBanner();
    setAnalyzingState(true);

    const formData = new FormData();
    formData.append("image", state.file);
    formData.append("comment", commentInput.value.trim());

    try {
      const response = await fetch(apiUrl("/api/analyze"), {
        method: "POST",
        headers: userHeaders(),
        body: formData,
      });
      const data = await response.json().catch(() => null);
      if (data?.ai_usage) updateAiUsagePill(data.ai_usage);

      if (!response.ok) {
        showBanner(data?.detail || `Ошибка сервера (${response.status}).`, "error");
        return;
      }
      if (!data || data.is_food === false || !Array.isArray(data.items) || data.items.length === 0) {
        showBanner("Еда не найдена. Сделайте фото блюда крупнее и при хорошем освещении.", "error");
        return;
      }

      state.lastResult = data;
      closeCameraOverlay();
      renderAnalysisResult(data);
    } catch (_err) {
      showBanner("Не удалось связаться с сервером.", "error");
    } finally {
      setAnalyzingState(false);
    }
  }

  function setAnalyzingState(active) {
    state.isAnalyzing = active;
    analyzeBtn.disabled = active;
    analyzeBtn.classList.toggle("is-loading", active);
    analyzeBtn.querySelector(".btn-label").textContent = active ? "Анализируем..." : "Анализировать";
  }

  function renderAnalysisResult(data) {
    const items = data.items || [];
    const totals = data.totals || { calories: 0, protein_g: 0, fat_g: 0, carbs_g: 0 };

    if (state.previewUrl) {
      resultPreviewImg.src = state.previewUrl;
      resultPreviewImg.hidden = false;
      resultPhotoPlaceholder.hidden = true;
    } else {
      resultPreviewImg.hidden = true;
      resultPhotoPlaceholder.hidden = false;
    }

    const primary = items[0] || { name: "Приём пищи", weight_g: 0, confidence: 0.8 };
    const totalWeight = items.reduce((s, i) => s + Number(i.weight_g || 0), 0);
    const minCal = items.reduce((s, i) => s + Number(i.calories_min ?? i.calories ?? 0), 0);
    const maxCal = items.reduce((s, i) => s + Number(i.calories_max ?? i.calories ?? 0), 0);

    resMainTitle.textContent = items.length === 1 ? primary.name : items.map((i) => i.name).join(" + ");
    resMainMeta.textContent = `около ${formatNum(totalWeight)} г · уверенность ${Math.round((primary.confidence || 0.8) * 100)}%`;

    resTotalCalories.textContent = formatNum(Math.round(totals.calories));
    resKcalRange.textContent = minCal !== maxCal ? `диапазон ${formatNum(Math.round(minCal))}–${formatNum(Math.round(maxCal))}` : "";

    resTotalProtein.textContent = formatNum(totals.protein_g);
    resTotalFat.textContent = formatNum(totals.fat_g);
    resTotalCarbs.textContent = formatNum(totals.carbs_g);

    if (data.goal_score) {
      goalScoreValue.textContent = String(data.goal_score);
      goalScoreComment.textContent = data.goal_comment || "";
      goalScoreBox.hidden = false;
    } else {
      goalScoreBox.hidden = true;
    }

    // Clarifying questions (segmented pill style matching Mockup 5)
    if (Array.isArray(data.questions) && data.questions.length > 0) {
      questionsContainer.innerHTML = "";
      data.questions.forEach((q) => {
        const block = document.createElement("div");
        block.style.display = "flex";
        block.style.flexDirection = "column";
        block.style.gap = "10px";

        const label = document.createElement("div");
        label.style.fontWeight = "700";
        label.style.fontSize = "15px";
        label.textContent = q.text;
        block.appendChild(label);

        const seg = document.createElement("div");
        seg.className = "segmented";
        (q.options || []).forEach((opt, idx) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = `seg-btn ${idx === 1 ? "is-active" : ""}`;
          btn.textContent = opt;
          btn.addEventListener("click", () => handleQuestionAnswer(q.text, opt));
          seg.appendChild(btn);
        });
        block.appendChild(seg);
        questionsContainer.appendChild(block);
      });
      questionsContainer.hidden = false;
    } else {
      questionsContainer.hidden = true;
    }

    if (Array.isArray(data.warnings) && data.warnings.length > 0) {
      warningsContainer.textContent = data.warnings.join(" ");
      warningsContainer.hidden = false;
    } else {
      warningsContainer.hidden = true;
    }

    // Individual dish breakdown + favorite action
    itemsContainer.innerHTML = "";
    items.forEach((item) => {
      const card = document.createElement("div");
      card.className = "ai-card";
      card.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <h4>${escapeHtml(item.name)}</h4>
          <button type="button" class="btn-ghost" style="min-height:36px;padding:0 10px;" data-fav-btn>В избранное</button>
        </div>
        <p style="color:#6b6b6b;">${formatNum(item.weight_g)} г · ${formatNum(item.calories)} ккал · Б ${formatNum(item.protein_g)} / Ж ${formatNum(item.fat_g)} / У ${formatNum(item.carbs_g)} г</p>
        ${item.notes ? `<p style="color:#6b6b6b;font-size:13px;">${escapeHtml(item.notes)}</p>` : ""}
      `;
      card.querySelector("[data-fav-btn]").addEventListener("click", () => addDishToFavorites(item));
      itemsContainer.appendChild(card);
    });

    saveMealBtn.disabled = false;
    saveMealBtn.textContent = "Сохранить в дневник";
    resultOverlay.hidden = false;
  }

  function handleQuestionAnswer(questionText, answerOption) {
    if (state.isAnalyzing || !state.file) return;
    const addition = `${questionText} ${answerOption}`;
    const existing = commentInput.value.trim();
    commentInput.value = existing ? `${existing}; ${addition}` : addition;
    resultOverlay.hidden = true;
    openCameraOverlay();
    showToast("Пересчитываем с уточнением...");
    runAnalysis();
  }

  async function saveCurrentMeal() {
    if (!state.lastResult || !state.lastResult.items?.length) return;
    saveMealBtn.disabled = true;
    saveMealBtn.textContent = "Сохраняем...";

    try {
      const response = await fetch(apiUrl("/api/diary"), {
        method: "POST",
        headers: userHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          date: state.selectedDate,
          meal_type: mealTypeSelect.value,
          comment: commentInput.value.trim(),
          items: state.lastResult.items,
          totals: state.lastResult.totals,
          warnings: state.lastResult.warnings || [],
        }),
      });
      if (!response.ok) throw new Error();
      resultOverlay.hidden = true;
      clearPhoto();
      commentInput.value = "";
      showToast("Сохранено в дневник");
      switchTab("today");
      await Promise.all([loadDiary(state.selectedDate), loadFavorites(), loadGamification()]);
    } catch (_err) {
      saveMealBtn.disabled = false;
      saveMealBtn.textContent = "Сохранить в дневник";
      showToast("Не удалось сохранить");
    }
  }

  // --- Today Diary, Ring, Water & Inline Editing ---
  async function loadDiary(dateStr) {
    const cacheKey = `diary_cache_${dateStr}`;
    try {
      const response = await fetch(apiUrl(`/api/diary?date=${encodeURIComponent(dateStr)}`), {
        headers: userHeaders(),
      });
      if (!response.ok) throw new Error();
      const data = await response.json();
      state.dailyGoal = data.daily_goal || 2000;
      try { localStorage.setItem(cacheKey, JSON.stringify(data)); } catch (_e) {}
      renderDiary(data);
    } catch (_err) {
      const cached = localStorage.getItem(cacheKey);
      if (cached) {
        try {
          const data = JSON.parse(cached);
          state.dailyGoal = data.daily_goal || 2000;
          renderDiary(data);
          return;
        } catch (_e) {}
      }
      diaryList.innerHTML = `<div class="empty-state">Нет связи с сервером.</div>`;
    }
  }

  function renderDiary(data) {
    const totals = data.totals || { calories: 0, protein_g: 0, fat_g: 0, carbs_g: 0 };
    const goal = data.daily_goal || 2000;
    const eaten = Math.round(totals.calories);
    const remaining = goal - eaten;

    const calMode = localStorage.getItem("tarelka_cal_mode") || "remaining";
    if (calMode === "eaten") {
      heroCalorieNumber.textContent = formatNum(eaten);
      heroCalorieSub.textContent = `ккал съедено из ${formatNum(goal)}`;
    } else if (remaining >= 0) {
      heroCalorieNumber.textContent = formatNum(remaining);
      heroCalorieSub.textContent = `ккал осталось из ${formatNum(goal)}`;
    } else {
      heroCalorieNumber.textContent = formatNum(Math.abs(remaining));
      heroCalorieSub.textContent = `ккал сверх нормы ${formatNum(goal)}`;
    }

    // Ring SVG circumference = 2 * pi * 40 = 251.33
    const circ = 251.33;
    const pct = Math.min(1, Math.max(0, eaten / goal));
    calorieRingProgress.setAttribute("stroke-dashoffset", String((circ * (1 - pct)).toFixed(2)));

    dayProtein.textContent = formatNum(Math.round(totals.protein_g));
    dayFat.textContent = formatNum(Math.round(totals.fat_g));
    dayCarbs.textContent = formatNum(Math.round(totals.carbs_g));

    if (data.macro_goals) {
      dayProteinGoal.textContent = `г из ${formatNum(data.macro_goals.protein_g)}`;
      dayFatGoal.textContent = `г из ${formatNum(data.macro_goals.fat_g)}`;
      dayCarbsGoal.textContent = `г из ${formatNum(data.macro_goals.carbs_g)}`;
    }

    if (data.water) renderWater(data.water);

    const meals = data.meals || [];
    if (!meals.length) {
      diaryList.innerHTML = `<div class="empty-state">За этот день записей нет. Нажмите на кнопку камеры внизу.</div>`;
      return;
    }

    diaryList.innerHTML = "";
    meals.forEach((meal) => {
      const wrap = document.createElement("div");
      wrap.className = "meal-row-wrap";
      const isEditing = state.editingMealId === meal.id;
      const typeLabel = MEAL_TYPE_LABELS[meal.meal_type] || "Приём пищи";
      const dishNames = meal.items.map((i) => i.name).join(", ");

      const row = document.createElement("div");
      row.className = "meal-row";
      row.innerHTML = `
        <div class="meal-thumb"><span class="meal-thumb-dot"></span></div>
        <div class="meal-info">
          <p class="meal-title">${escapeHtml(typeLabel)}</p>
          <p class="meal-sub">${escapeHtml(dishNames)}</p>
        </div>
        <div class="meal-kcal">${formatNum(Math.round(meal.totals.calories))} ккал</div>
      `;
      row.addEventListener("click", () => {
        state.editingMealId = isEditing ? null : meal.id;
        renderDiary(data);
      });
      wrap.appendChild(row);

      if (isEditing) {
        wrap.appendChild(buildMealEditor(meal));
      }
      diaryList.appendChild(wrap);
    });
  }

  function buildMealEditor(meal) {
    const draftItems = meal.items.map((item) => ({
      ...item,
      _baseWeight: Number(item.weight_g) || 0,
      _baseCalories: Number(item.calories) || 0,
      _baseProtein: Number(item.protein_g) || 0,
      _baseFat: Number(item.fat_g) || 0,
      _baseCarbs: Number(item.carbs_g) || 0,
    }));

    const wrap = document.createElement("div");
    wrap.className = "meal-editor";

    const typeSelect = document.createElement("select");
    typeSelect.className = "select-pill";
    Object.entries(MEAL_TYPE_LABELS).forEach(([val, label]) => {
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = label;
      if (val === (meal.meal_type || "lunch")) opt.selected = true;
      typeSelect.appendChild(opt);
    });

    const itemsBox = document.createElement("div");
    itemsBox.style.display = "flex";
    itemsBox.style.flexDirection = "column";
    itemsBox.style.gap = "8px";

    function renderDraftRows() {
      itemsBox.innerHTML = "";
      if (!draftItems.length) {
        itemsBox.innerHTML = `<div class="empty-state">Все блюда удалены. Нажмите «Сохранить».</div>`;
        return;
      }
      draftItems.forEach((item, idx) => {
        const row = document.createElement("div");
        row.className = "editor-item-row";
        row.innerHTML = `
          <div class="editor-item-top">
            <span>${escapeHtml(item.name)}</span>
            <div>
              <button type="button" class="btn-ghost" style="min-height:36px;padding:0 8px;" data-ed-fav>В избранное</button>
              <button type="button" class="btn-ghost btn-accent-text" style="min-height:36px;padding:0 8px;" data-ed-del>Удалить</button>
            </div>
          </div>
          <div class="editor-inputs">
            <label>Вес (г)<input type="number" min="0" step="5" value="${round1(item.weight_g)}" data-ed-weight></label>
            <label>Калории (ккал)<input type="number" min="0" step="1" value="${round1(item.calories)}" data-ed-cal></label>
          </div>
          <div style="font-size:12px;color:#6b6b6b;" data-ed-macros>
            Б ${formatNum(item.protein_g)} г · Ж ${formatNum(item.fat_g)} г · У ${formatNum(item.carbs_g)} г
          </div>
        `;
        const wIn = row.querySelector("[data-ed-weight]");
        const cIn = row.querySelector("[data-ed-cal]");
        const mPrev = row.querySelector("[data-ed-macros]");

        wIn.addEventListener("input", () => {
          const newW = Math.max(0, parseFloat(wIn.value) || 0);
          item.weight_g = newW;
          if (item._baseWeight > 0) {
            const ratio = newW / item._baseWeight;
            item.calories = round1(item._baseCalories * ratio);
            item.protein_g = round1(item._baseProtein * ratio);
            item.fat_g = round1(item._baseFat * ratio);
            item.carbs_g = round1(item._baseCarbs * ratio);
            cIn.value = item.calories;
            mPrev.textContent = `Б ${formatNum(item.protein_g)} г · Ж ${formatNum(item.fat_g)} г · У ${formatNum(item.carbs_g)} г`;
          }
        });

        cIn.addEventListener("input", () => {
          item.calories = Math.max(0, parseFloat(cIn.value) || 0);
        });

        row.querySelector("[data-ed-fav]").addEventListener("click", () => addDishToFavorites(item));
        row.querySelector("[data-ed-del]").addEventListener("click", () => {
          draftItems.splice(idx, 1);
          renderDraftRows();
        });
        itemsBox.appendChild(row);
      });
    }

    renderDraftRows();

    const footer = document.createElement("div");
    footer.className = "editor-footer";

    const delMealBtn = document.createElement("button");
    delMealBtn.type = "button";
    delMealBtn.className = "btn-ghost btn-accent-text";
    delMealBtn.textContent = "Удалить приём";
    delMealBtn.addEventListener("click", () => deleteMeal(meal.id));

    const saveBtn = document.createElement("button");
    saveBtn.type = "button";
    saveBtn.className = "btn-inline-black";
    saveBtn.textContent = "Сохранить";
    saveBtn.addEventListener("click", async () => {
      const cleaned = draftItems.map(({ _baseWeight, _baseCalories, _baseProtein, _baseFat, _baseCarbs, ...rest }) => ({
        ...rest,
        calories_min: rest.calories,
        calories_max: rest.calories,
      }));
      const res = await fetch(apiUrl(`/api/diary/${meal.id}`), {
        method: "PUT",
        headers: userHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ meal_type: typeSelect.value, items: cleaned }),
      });
      if (res.ok) {
        state.editingMealId = null;
        showToast("Сохранено");
        await Promise.all([loadDiary(state.selectedDate), loadFavorites(), loadGamification()]);
      }
    });

    footer.appendChild(delMealBtn);
    footer.appendChild(saveBtn);

    wrap.appendChild(typeSelect);
    wrap.appendChild(itemsBox);
    wrap.appendChild(footer);
    return wrap;
  }

  function renderWater(water) {
    const amount = water.amount_ml || 0;
    const goal = water.goal_ml || 2100;
    waterAmount.textContent = formatNum(amount);
    waterGoal.textContent = formatNum(goal);
    waterProgressFill.style.width = `${Math.min(100, Math.round((amount / goal) * 100))}%`;
  }

  async function addWaterAmount(deltaMl) {
    try {
      const res = await fetch(apiUrl("/api/water"), {
        method: "POST",
        headers: userHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ date: state.selectedDate, amount_ml: deltaMl }),
      });
      if (!res.ok) throw new Error();
      renderWater(await res.json());
      showToast(deltaMl > 0 ? `+${deltaMl} мл воды` : `${deltaMl} мл воды`);
      loadGamification();
    } catch (_err) {
      showToast("Ошибка обновления воды");
    }
  }

  async function deleteMeal(mealId) {
    const res = await fetch(apiUrl(`/api/diary/${mealId}`), { method: "DELETE", headers: userHeaders() });
    if (res.ok) {
      state.editingMealId = null;
      showToast("Удалено");
      await Promise.all([loadDiary(state.selectedDate), loadFavorites(), loadGamification()]);
    }
  }

  // --- Favorites & Frequent ---
  async function loadFavorites() {
    try {
      const res = await fetch(apiUrl("/api/favorites"), { headers: userHeaders() });
      if (!res.ok) return;
      const data = await res.json();
      renderQuickList(favoritesList, data.favorites || [], true);
      renderQuickList(frequentList, data.frequent || [], false);
    } catch (_err) {}
  }

  function renderQuickList(container, items, isFav) {
    if (!items.length) {
      container.innerHTML = `<div class="empty-state">${isFav ? "Нет избранных блюд." : "Частые блюда появятся после записей."}</div>`;
      return;
    }
    container.innerHTML = "";
    items.forEach((item) => {
      const row = document.createElement("div");
      row.className = "quick-row";
      row.innerHTML = `
        <div class="quick-info">
          <div class="quick-name">${escapeHtml(item.name)}</div>
          <div class="quick-meta">${formatNum(item.weight_g)} г · ${formatNum(Math.round(item.calories))} ккал</div>
        </div>
        <div style="display:flex;gap:4px;align-items:center;">
          <button type="button" class="btn-inline-black" style="padding:0 14px;" data-add>Добавить</button>
          ${isFav ? `<button type="button" class="btn-ghost" data-del>Убрать</button>` : ""}
        </div>
      `;
      row.querySelector("[data-add]").addEventListener("click", () => quickAddDishToDiary(item));
      if (isFav) {
        row.querySelector("[data-del]").addEventListener("click", async () => {
          await fetch(apiUrl(`/api/favorites/${item.id}`), { method: "DELETE", headers: userHeaders() });
          loadFavorites();
        });
      }
      container.appendChild(row);
    });
  }

  async function addDishToFavorites(item) {
    const res = await fetch(apiUrl("/api/favorites"), {
      method: "POST",
      headers: userHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({
        name: item.name,
        weight_g: item.weight_g || 0,
        calories: item.calories || 0,
        protein_g: item.protein_g || 0,
        fat_g: item.fat_g || 0,
        carbs_g: item.carbs_g || 0,
        ingredients: item.ingredients || [],
        notes: item.notes || "",
      }),
    });
    if (res.ok) {
      showToast("Добавлено в избранное");
      await Promise.all([loadFavorites(), loadGamification()]);
    }
  }

  async function quickAddDishToDiary(item) {
    const mealType = quickMealTypeSelect.value;
    const res = await fetch(apiUrl("/api/diary"), {
      method: "POST",
      headers: userHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({
        date: state.selectedDate,
        meal_type: mealType,
        comment: "Быстрое добавление",
        items: [
          {
            name: item.name,
            weight_g: item.weight_g || 100,
            calories: item.calories || 0,
            calories_min: item.calories || 0,
            calories_max: item.calories || 0,
            protein_g: item.protein_g || 0,
            fat_g: item.fat_g || 0,
            carbs_g: item.carbs_g || 0,
            ingredients: item.ingredients || [],
            notes: item.notes || "",
            confidence: 1.0,
          },
        ],
        warnings: [],
      }),
    });
    if (res.ok) {
      showToast(`Добавлено: ${item.name}`);
      await Promise.all([loadDiary(state.selectedDate), loadFavorites(), loadGamification()]);
    }
  }

  // --- Diary / History Screen (Mockup 1) ---
  async function loadHistory(days) {
    try {
      const res = await fetch(apiUrl(`/api/history?days=${days}`), { headers: userHeaders() });
      if (!res.ok) return;
      const data = await res.json();
      const series = data.series || [];

      if (series.length >= 2) {
        const d1 = parseISO(series[0].date);
        const d2 = parseISO(series[series.length - 1].date);
        historyRangeLabel.textContent = `${d1.getDate()}–${d2.getDate()} ${MONTHS_GEN[d2.getMonth()]}`;
      }

      avgCalories.textContent = formatNum(Math.round(data.averages.calories || 0));
      renderCaloriesBarChart(series, data.daily_goal || 2000);
      renderMacrosDonutChart(data.totals || { protein_g: 0, fat_g: 0, carbs_g: 0 });
      renderPreviousDays(series);
    } catch (_err) {}
  }

  function renderCaloriesBarChart(series, goal) {
    const width = 400;
    const height = 156;
    const plotH = 114;
    const maxVal = Math.max(goal, ...series.map((s) => s.calories), 500);
    const step = width / series.length;
    const barW = series.length <= 7 ? 38 : Math.max(5, step * 0.65);
    const rx = series.length <= 7 ? 10 : 3;

    const bars = series
      .map((s, idx) => {
        const cx = idx * step + step / 2;
        const x = cx - barW / 2;
        const isToday = s.date === todayISO;
        let h = s.calories > 0 ? Math.max(14, (s.calories / maxVal) * plotH) : 10;
        const y = plotH + 10 - h;
        const fill = s.calories <= 0 ? "var(--border)" : isToday ? "var(--accent)" : "var(--black)";
        const dt = parseISO(s.date);
        const wd = WEEKDAYS_SHORT[(dt.getDay() + 6) % 7];
        const showLabel = series.length <= 7 || idx % 5 === 0 || idx === series.length - 1;
        const lbl = showLabel
          ? `<text x="${cx.toFixed(1)}" y="${height - 6}" text-anchor="middle" font-size="12" font-weight="500" fill="var(--text-muted)">${series.length <= 7 ? wd : dt.getDate()}</text>`
          : "";
        return `
          <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="${rx}" fill="${fill}">
            <title>${s.date}: ${formatNum(Math.round(s.calories))} ккал</title>
          </rect>
          ${lbl}
        `;
      })
      .join("");

    caloriesBarChart.innerHTML = `<svg viewBox="0 0 ${width} ${height}">${bars}</svg>`;
  }

  function renderPreviousDays(series) {
    const past = [...series].reverse().filter((s) => s.calories > 0);
    if (!past.length) {
      previousDaysList.innerHTML = `<div class="empty-state">За этот период записей пока нет.</div>`;
      return;
    }
    previousDaysList.innerHTML = "";
    past.slice(0, 14).forEach((entry) => {
      const dt = parseISO(entry.date);
      const label = `${WEEKDAYS_FULL[dt.getDay()]}, ${dt.getDate()} ${MONTHS_GEN[dt.getMonth()]}`;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "kv-row kv-row-btn";
      btn.innerHTML = `<span>${label}</span><span class="kv-val">${formatNum(Math.round(entry.calories))}</span>`;
      btn.addEventListener("click", () => {
        state.selectedDate = entry.date;
        switchTab("today");
      });
      previousDaysList.appendChild(btn);
    });
  }

  function renderMacrosDonutChart(totals) {
    const pKcal = (totals.protein_g || 0) * 4;
    const fKcal = (totals.fat_g || 0) * 9;
    const cKcal = (totals.carbs_g || 0) * 4;
    const sum = pKcal + fKcal + cKcal;

    if (sum <= 0) {
      macrosDonutChart.innerHTML = `<svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="38" fill="none" stroke="#E4E4E1" stroke-width="12"/></svg>`;
      macrosDonutLegend.innerHTML = `<span style="color:#6b6b6b;">Нет данных за период</span>`;
      return;
    }

    const r = 38;
    const circ = 2 * Math.PI * r;
    const pLen = circ * (pKcal / sum);
    const fLen = circ * (fKcal / sum);
    const cLen = circ * (cKcal / sum);

    macrosDonutChart.innerHTML = `
      <svg viewBox="0 0 100 100">
        <g transform="rotate(-90 50 50)">
          <circle cx="50" cy="50" r="${r}" fill="none" stroke="#FF5A1F" stroke-width="12" stroke-dasharray="${pLen.toFixed(2)} ${circ.toFixed(2)}" stroke-dashoffset="0"/>
          <circle cx="50" cy="50" r="${r}" fill="none" stroke="#0A0A0A" stroke-width="12" stroke-dasharray="${fLen.toFixed(2)} ${circ.toFixed(2)}" stroke-dashoffset="${(-pLen).toFixed(2)}"/>
          <circle cx="50" cy="50" r="${r}" fill="none" stroke="#9A9A95" stroke-width="12" stroke-dasharray="${cLen.toFixed(2)} ${circ.toFixed(2)}" stroke-dashoffset="${(-(pLen + fLen)).toFixed(2)}"/>
        </g>
      </svg>
    `;

    macrosDonutLegend.innerHTML = `
      <div class="legend-row"><span class="macro-label"><span class="dot dot-orange"></span>Белки</span><strong>${Math.round((pKcal / sum) * 100)}%</strong></div>
      <div class="legend-row"><span class="macro-label"><span class="dot dot-black"></span>Жиры</span><strong>${Math.round((fKcal / sum) * 100)}%</strong></div>
      <div class="legend-row"><span class="macro-label"><span class="dot dot-grey"></span>Углеводы</span><strong>${Math.round((cKcal / sum) * 100)}%</strong></div>
    `;
  }

  // --- Profile, Weight Line Chart & Achievements (Mockup 4) ---
  async function loadWeightHistory() {
    try {
      const res = await fetch(apiUrl("/api/weight?days=90"), { headers: userHeaders() });
      if (!res.ok) return;
      const data = await res.json();
      const entries = data.entries || [];
      weightLatestVal.textContent = data.latest_kg ? `${formatNum(data.latest_kg)} кг` : "—";
      const d = Number(data.delta_kg || 0);
      weightDeltaVal.textContent = d === 0 ? "0 кг" : `${d > 0 ? "+" : "−"}${formatNum(Math.abs(d))} кг`;
      renderWeightLineChart(entries);
    } catch (_err) {}
  }

  function renderWeightLineChart(entries) {
    if (!entries.length) {
      weightLineChart.innerHTML = `<p style="margin:8px 0 0;font-size:13px;color:#6b6b6b;">Запишите вес, чтобы увидеть динамику.</p>`;
      return;
    }
    const width = 380;
    const height = 96;
    const padX = 14;
    const padY = 14;
    const plotW = width - padX * 2;
    const plotH = height - padY * 2;

    const vals = entries.map((e) => e.weight_kg);
    const minW = Math.min(...vals) - 0.5;
    const maxW = Math.max(...vals) + 0.5;
    const span = Math.max(1, maxW - minW);

    const pts = entries.map((e, idx) => {
      const x = entries.length === 1 ? width / 2 : padX + (idx / (entries.length - 1)) * plotW;
      const y = padY + plotH - ((e.weight_kg - minW) / span) * plotH;
      return { x, y };
    });

    const last = pts[pts.length - 1];
    const poly = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");

    weightLineChart.innerHTML = `
      <svg viewBox="0 0 ${width} ${height}">
        ${pts.length > 1 ? `<polyline fill="none" stroke="var(--accent)" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round" points="${poly}" />` : ""}
        <circle cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="6" fill="var(--black)" />
      </svg>
    `;
  }

  async function saveWeightEntry(e) {
    e.preventDefault();
    const w = parseFloat(weightKgInput.value);
    if (Number.isNaN(w) || w < 30 || w > 300) {
      showToast("Укажите вес от 30 до 300 кг");
      return;
    }
    const res = await fetch(apiUrl("/api/weight"), {
      method: "POST",
      headers: userHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ date: todayISO, weight_kg: w }),
    });
    if (res.ok) {
      weightKgInput.value = "";
      showToast(`Вес ${formatNum(w)} кг записан`);
      await Promise.all([loadWeightHistory(), loadGamification()]);
    }
  }

  async function loadProfile() {
    try {
      const res = await fetch(apiUrl("/api/profile"), { headers: userHeaders() });
      if (!res.ok) return;
      const p = await res.json();
      profGender.value = p.gender;
      profAge.value = p.age;
      profHeight.value = p.height_cm;
      profWeight.value = p.weight_kg;
      profActivity.value = p.activity;
      profGoal.value = p.goal;

      profSummaryGoal.textContent = GOAL_LABELS[p.goal] || "Поддержание";
      normCalories.textContent = `${formatNum(p.daily_goal)} ккал`;
      normProtein.textContent = `${formatNum(p.protein_goal)} г`;
      normFatCarbs.textContent = `${formatNum(p.fat_goal)} / ${formatNum(p.carbs_goal)} г`;
      normWater.textContent = `${formatNum(round1(p.water_goal_ml / 1000))} л`;
    } catch (_err) {}
  }

  async function saveProfileForm(e) {
    e.preventDefault();
    const res = await fetch(apiUrl("/api/profile"), {
      method: "PUT",
      headers: userHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({
        gender: profGender.value,
        age: parseInt(profAge.value, 10),
        height_cm: parseFloat(profHeight.value),
        weight_kg: parseFloat(profWeight.value),
        activity: profActivity.value,
        goal: profGoal.value,
      }),
    });
    if (res.ok) {
      const updated = await res.json();
      showToast(`Норма обновлена: ${formatNum(updated.daily_goal)} ккал`);
      await Promise.all([loadProfile(), loadDiary(state.selectedDate)]);
    } else {
      showToast("Проверьте параметры профиля");
    }
  }

  async function loadGamification() {
    try {
      const res = await fetch(apiUrl("/api/gamification"), { headers: userHeaders() });
      if (!res.ok) return;
      const g = await res.json();
      streakBadgeBtn.textContent = `${g.current_streak} ${pluralDays(g.current_streak)} подряд`;
      statStreakSummary.textContent = `${g.current_streak} / ${g.best_streak} дн.`;

      achievementsGrid.innerHTML = "";
      (g.achievements || []).forEach((ach) => {
        const row = document.createElement("div");
        row.className = `ach-row ${ach.unlocked ? "is-unlocked" : ""}`;
        row.innerHTML = `
          <div>
            <div class="ach-title">${escapeHtml(ach.title)}</div>
            <div class="ach-desc">${escapeHtml(ach.description)}</div>
          </div>
          <span class="ach-prog">${escapeHtml(ach.progress)}</span>
        `;
        achievementsGrid.appendChild(row);
      });
    } catch (_err) {}
  }

  function updateAiUsagePill(usage) {
    if (!aiUsagePill || !usage) return;
    aiUsagePill.textContent = `AI ${usage.used}/${usage.limit}`;
  }

  async function loadAiUsage() {
    try {
      const res = await fetch(apiUrl("/api/ai/usage"), { headers: userHeaders() });
      if (res.ok) updateAiUsagePill(await res.json());
    } catch (_e) {}
  }

  function showBanner(msg, type = "error") {
    statusBanner.textContent = msg;
    statusBanner.className = `banner ${type === "error" ? "is-error" : ""}`;
    statusBanner.hidden = false;
  }

  function hideBanner() {
    statusBanner.hidden = true;
  }

  function showToast(msg) {
    toastEl.textContent = msg;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastEl.hidden = true; }, 2600);
  }

  function pluralDays(n) {
    const mod10 = n % 10;
    const mod100 = n % 100;
    if (mod10 === 1 && mod100 !== 11) return "день";
    if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return "дня";
    return "дней";
  }

  function round1(v) {
    return Math.round(Number(v || 0) * 10) / 10;
  }

  function formatNum(v) {
    return round1(v).toLocaleString("ru-RU");
  }

  function parseISO(iso) {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(y, m - 1, d);
  }

  function getLocalISODate(dt) {
    const y = dt.getFullYear();
    const m = String(dt.getMonth() + 1).padStart(2, "0");
    const d = String(dt.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }

  function escapeHtml(str) {
    return String(str)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  window.AppBridge = {
    apiUrl,
    userHeaders,
    setAuthToken,
    getSelectedDate: () => state.selectedDate,
    showToast,
    showBanner,
    hideBanner,
    switchTab,
    closeCameraOverlay,
    updateAiUsagePill,
    loadAiUsage,
    reloadUserData: () => Promise.all([loadDiary(state.selectedDate), loadFavorites(), loadGamification(), loadProfile(), loadWeightHistory(), loadAiUsage()]),
    quickAddDishToDiary,
    showParsedMealResult: (parsed) => {
      const items = (parsed.items || []).map((i) => ({
        ...i,
        calories_min: i.calories_min ?? i.calories,
        calories_max: i.calories_max ?? i.calories,
        confidence: i.confidence ?? 0.9,
      }));
      const totals = parsed.totals || {
        calories: items.reduce((s, i) => s + Number(i.calories || 0), 0),
        protein_g: items.reduce((s, i) => s + Number(i.protein_g || 0), 0),
        fat_g: items.reduce((s, i) => s + Number(i.fat_g || 0), 0),
        carbs_g: items.reduce((s, i) => s + Number(i.carbs_g || 0), 0),
      };
      state.lastResult = { is_food: true, items, totals, questions: [], warnings: [] };
      closeCameraOverlay();
      renderAnalysisResult(state.lastResult);
    },
  };

  init();
})();
