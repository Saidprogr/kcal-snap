(() => {
  const B = window.AppBridge;
  if (!B) return;

  const openSettingsBtn = document.getElementById("openSettingsBtn");
  const settingsOverlay = document.getElementById("settingsOverlay");
  const settingsBackBtn = document.getElementById("settingsBackBtn");

  const themeBtns = document.querySelectorAll("[data-set-theme]");
  const calModeBtns = document.querySelectorAll("[data-set-calmode]");
  const showWaterCheck = document.getElementById("setShowWater");
  const waterCardSection = document.getElementById("waterCardSection");
  const waterStepBtns = document.querySelectorAll("[data-set-waterstep]");
  const waterBtnSmall = document.getElementById("waterBtnSmall");
  const waterBtnLarge = document.getElementById("waterBtnLarge");
  const waterBtnMinus = document.getElementById("waterBtnMinus");
  const remindersCheck = document.getElementById("setReminders");
  const exportCsvBtn = document.getElementById("exportCsvBtn");
  const setApiUrlInput = document.getElementById("setApiUrlInput");
  const saveApiUrlBtn = document.getElementById("saveApiUrlBtn");

  function initSettings() {
    applyTheme(localStorage.getItem("tarelka_theme") || "light");
    applyCalMode(localStorage.getItem("tarelka_cal_mode") || "remaining", false);
    applyShowWater(localStorage.getItem("tarelka_show_water") !== "false");
    applyWaterStep(parseInt(localStorage.getItem("tarelka_water_step") || "250", 10));

    if (remindersCheck) {
      remindersCheck.checked = localStorage.getItem("tarelka_reminders") === "true";
    }
    if (setApiUrlInput) {
      setApiUrlInput.value = localStorage.getItem("tarelka_api_url") || "";
    }

    bindSettingsEvents();
  }

  function bindSettingsEvents() {
    openSettingsBtn?.addEventListener("click", () => {
      settingsOverlay.hidden = false;
    });
    settingsBackBtn?.addEventListener("click", () => {
      settingsOverlay.hidden = true;
    });

    themeBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        applyTheme(btn.dataset.setTheme);
        B.showToast(btn.dataset.setTheme === "dark" ? "Тёмная тема" : "Светлая тема");
      });
    });

    calModeBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        applyCalMode(btn.dataset.setCalmode, true);
      });
    });

    showWaterCheck?.addEventListener("change", () => {
      applyShowWater(showWaterCheck.checked);
      B.showToast(showWaterCheck.checked ? "Трекер воды включён" : "Трекер воды скрыт");
    });

    waterStepBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const step = parseInt(btn.dataset.setWaterstep, 10);
        applyWaterStep(step);
        B.showToast(`Шаг воды: ${step} / ${step * 2} мл`);
      });
    });

    remindersCheck?.addEventListener("change", async () => {
      const enabled = remindersCheck.checked;
      if (enabled && "Notification" in window && Notification.permission === "default") {
        const perm = await Notification.requestPermission();
        if (perm !== "granted") {
          remindersCheck.checked = false;
          B.showToast("Разрешите уведомления в браузере");
          return;
        }
      }
      localStorage.setItem("tarelka_reminders", String(enabled));
      B.showToast(enabled ? "Напоминания включены" : "Напоминания отключены");
    });

    exportCsvBtn?.addEventListener("click", exportHistoryCsv);

    saveApiUrlBtn?.addEventListener("click", () => {
      const val = (setApiUrlInput.value || "").trim().replace(/\/+$/, "");
      if (val) localStorage.setItem("tarelka_api_url", val);
      else localStorage.removeItem("tarelka_api_url");
      B.showToast("Адрес сохранён — перезагрузите страницу");
    });
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("tarelka_theme", theme);
    themeBtns.forEach((b) => b.classList.toggle("is-active", b.dataset.setTheme === theme));
  }

  function applyCalMode(mode, refresh) {
    localStorage.setItem("tarelka_cal_mode", mode);
    calModeBtns.forEach((b) => b.classList.toggle("is-active", b.dataset.setCalmode === mode));
    if (refresh) B.reloadUserData?.();
  }

  function applyShowWater(visible) {
    localStorage.setItem("tarelka_show_water", String(visible));
    if (showWaterCheck) showWaterCheck.checked = visible;
    if (waterCardSection) waterCardSection.hidden = !visible;
  }

  function applyWaterStep(step) {
    const valid = [200, 250, 300].includes(step) ? step : 250;
    localStorage.setItem("tarelka_water_step", String(valid));
    waterStepBtns.forEach((b) => b.classList.toggle("is-active", parseInt(b.dataset.setWaterstep, 10) === valid));
    if (waterBtnSmall) {
      waterBtnSmall.dataset.waterAdd = String(valid);
      waterBtnSmall.textContent = `+${valid} мл`;
    }
    if (waterBtnLarge) {
      waterBtnLarge.dataset.waterAdd = String(valid * 2);
      waterBtnLarge.textContent = `+${valid * 2} мл`;
    }
    if (waterBtnMinus) {
      waterBtnMinus.dataset.waterAdd = String(-valid);
      waterBtnMinus.textContent = `−${valid}`;
    }
  }

  async function exportHistoryCsv() {
    try {
      const res = await fetch(B.apiUrl("/api/history?days=30"), { headers: B.userHeaders() });
      if (!res.ok) throw new Error();
      const data = await res.json();
      const rows = [["Дата", "Калории", "Белки (г)", "Жиры (г)", "Углеводы (г)", "Приёмов пищи"]];
      (data.series || []).forEach((d) => {
        rows.push([d.date, d.calories, d.protein_g, d.fat_g, d.carbs_g, d.meals_count]);
      });
      const csv = "\uFEFF" + rows.map((r) => r.join(";")).join("\n");
      const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `diary_30days_${new Date().toISOString().slice(0, 10)}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      B.showToast("Файл CSV скачан");
    } catch (_e) {
      B.showToast("Не удалось экспортировать дневник");
    }
  }

  initSettings();
})();
