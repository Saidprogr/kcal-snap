(() => {
  const B = window.AppBridge;
  if (!B) return;

  const MEAL_LABELS = {
    breakfast: "Завтрак",
    lunch: "Обед",
    dinner: "Ужин",
    snack: "Перекус",
  };

  // --- Voice & Text Food Entry inside Camera Overlay ---
  const voiceTextForm = document.getElementById("voiceTextForm");
  const voiceTextInput = document.getElementById("voiceTextInput");
  const voiceRecordBtn = document.getElementById("voiceRecordBtn");
  const voiceParseBtn = document.getElementById("voiceParseBtn");
  let recognition = null;
  let isRecording = false;

  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  voiceRecordBtn?.addEventListener("click", () => {
    if (!SpeechRec) {
      B.showToast("Голосовой ввод не поддерживается — введите текстом");
      return;
    }
    if (isRecording && recognition) {
      recognition.stop();
      return;
    }
    recognition = new SpeechRec();
    recognition.lang = "ru-RU";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    isRecording = true;
    voiceRecordBtn.textContent = "Остановить запись";

    recognition.onresult = (e) => {
      const transcript = e.results?.[0]?.[0]?.transcript || "";
      if (transcript) {
        voiceTextInput.value = voiceTextInput.value.trim()
          ? `${voiceTextInput.value.trim()}, ${transcript}`
          : transcript;
      }
    };
    recognition.onerror = () => B.showToast("Не удалось распознать голос");
    recognition.onend = () => {
      isRecording = false;
      voiceRecordBtn.textContent = "Диктовать голосом";
    };
    recognition.start();
  });

  voiceTextForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = voiceTextInput.value.trim();
    if (text.length < 2) {
      B.showBanner("Опишите, что вы съели.", "error");
      return;
    }
    B.hideBanner();
    setBtnLoading(voiceParseBtn, true, "Рассчитываем...", "Рассчитать КБЖУ");
    try {
      const res = await fetch(B.apiUrl("/api/ai/parse-text"), {
        method: "POST",
        headers: B.userHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ text }),
      });
      const data = await res.json().catch(() => null);
      if (data?.ai_usage) B.updateAiUsagePill(data.ai_usage);
      if (!res.ok) throw new Error(data?.detail || "Ошибка распознавания");
      if (!data?.items?.length) {
        B.showBanner("Не удалось выделить блюда из текста.", "error");
        return;
      }
      B.showParsedMealResult(data);
    } catch (err) {
      B.showBanner(err.message || "Ошибка запроса", "error");
    } finally {
      setBtnLoading(voiceParseBtn, false, "Рассчитываем...", "Рассчитать КБЖУ");
    }
  });

  // --- Barcode (Open Food Facts) + Nutrition Label OCR ---
  const barcodeForm = document.getElementById("barcodeForm");
  const barcodeInput = document.getElementById("barcodeInput");
  const barcodeVideo = document.getElementById("barcodeVideo");
  const vfPlaceholder = document.getElementById("vfPlaceholder");
  const barcodeResultBox = document.getElementById("barcodeResultBox");
  const labelFileInput = document.getElementById("labelFileInput");
  let mediaStream = null;
  let scanTimer = null;

  barcodeForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    lookupBarcode(barcodeInput.value.trim());
  });

  async function startBarcodeScanner() {
    if (!("BarcodeDetector" in window)) return;
    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment" },
      });
      barcodeVideo.srcObject = mediaStream;
      barcodeVideo.hidden = false;
      vfPlaceholder.hidden = true;
      const detector = new window.BarcodeDetector({ formats: ["ean_13", "ean_8", "upc_a", "upc_e", "code_128"] });
      scanTimer = setInterval(async () => {
        try {
          const codes = await detector.detect(barcodeVideo);
          if (codes.length > 0 && codes[0].rawValue) {
            const val = codes[0].rawValue;
            barcodeInput.value = val;
            stopBarcodeScanner();
            lookupBarcode(val);
          }
        } catch (_e) {}
      }, 400);
    } catch (_err) {}
  }

  function stopBarcodeScanner() {
    if (scanTimer) clearInterval(scanTimer);
    scanTimer = null;
    if (mediaStream) {
      mediaStream.getTracks().forEach((t) => t.stop());
      mediaStream = null;
    }
    if (barcodeVideo) barcodeVideo.hidden = true;
    if (vfPlaceholder && document.getElementById("previewImage")?.hidden) {
      vfPlaceholder.hidden = false;
    }
  }

  B.startBarcodeScanner = startBarcodeScanner;
  B.stopBarcodeScanner = stopBarcodeScanner;

  async function lookupBarcode(code) {
    if (!code) {
      B.showBanner("Введите штрихкод.", "error");
      return;
    }
    B.hideBanner();
    barcodeResultBox.hidden = false;
    barcodeResultBox.innerHTML = `<div class="ai-card" style="background:#1c1c1b;color:#fff;">Ищем продукт...</div>`;
    try {
      const res = await fetch(B.apiUrl(`/api/barcode/${encodeURIComponent(code)}`));
      const data = await res.json().catch(() => null);
      if (!res.ok) throw new Error(data?.detail || "Ошибка поиска");

      if (!data.found) {
        barcodeResultBox.innerHTML = `
          <div class="ai-card" style="background:#1c1c1b;color:#fff;">
            <h4>Продукт не найден в базе</h4>
            <p style="color:#a3a3a0;">Сфотографируйте этикетку — AI считает состав и КБЖУ.</p>
            <button type="button" class="btn-white-pill" style="height:44px;font-size:14px;" id="fallbackLabelBtn">Сфотографировать этикетку</button>
          </div>
        `;
        document.getElementById("fallbackLabelBtn")?.addEventListener("click", () => labelFileInput.click());
        return;
      }

      B.showParsedMealResult({
        items: [
          {
            name: data.name,
            weight_g: data.weight_g || 100,
            calories: data.calories || 0,
            protein_g: data.protein_g || 0,
            fat_g: data.fat_g || 0,
            carbs_g: data.carbs_g || 0,
            notes: data.ingredients_text ? `Open Food Facts: ${data.ingredients_text}` : "Open Food Facts (на 100 г)",
          },
        ],
      });
    } catch (err) {
      barcodeResultBox.innerHTML = "";
      B.showBanner(err.message || "Ошибка поиска", "error");
    }
  }

  async function processLabelFile(file) {
    if (!file) return;
    B.hideBanner();
    B.showToast("Gemini читает этикетку...");
    const fd = new FormData();
    fd.append("image", file);
    try {
      const res = await fetch(B.apiUrl("/api/ai/label"), {
        method: "POST",
        headers: B.userHeaders(),
        body: fd,
      });
      const data = await res.json().catch(() => null);
      if (data?.ai_usage) B.updateAiUsagePill(data.ai_usage);
      if (!res.ok) throw new Error(data?.detail || "Не удалось прочитать этикетку");
      B.showParsedMealResult({
        items: [
          {
            name: data.name || "Продукт с этикетки",
            weight_g: data.weight_g || 100,
            calories: data.calories || 0,
            protein_g: data.protein_g || 0,
            fat_g: data.fat_g || 0,
            carbs_g: data.carbs_g || 0,
            ingredients: data.ingredients || [],
            notes: data.notes || "Считано с этикетки",
          },
        ],
      });
    } catch (err) {
      B.showBanner(err.message || "Ошибка чтения этикетки", "error");
    } finally {
      labelFileInput.value = "";
    }
  }

  B.processLabelFile = processLabelFile;
  labelFileInput?.addEventListener("change", (e) => processLabelFile(e.target.files?.[0]));

  // --- Nutritionist Sub-tabs ---
  const aiSubBtns = document.querySelectorAll("[data-ai-subtab]");
  const aiSubViews = {
    chat: document.getElementById("ai-sub-chat"),
    review: document.getElementById("ai-sub-review"),
    fridge: document.getElementById("ai-sub-fridge"),
    menu: document.getElementById("ai-sub-menu"),
    plan: document.getElementById("ai-sub-plan"),
  };

  function switchAiSubtab(name) {
    aiSubBtns.forEach((b) => b.classList.toggle("is-active", b.dataset.aiSubtab === name));
    Object.entries(aiSubViews).forEach(([k, el]) => {
      if (el) el.hidden = k !== name;
    });
  }

  aiSubBtns.forEach((b) => b.addEventListener("click", () => switchAiSubtab(b.dataset.aiSubtab)));

  document.getElementById("statsAiReviewBtn")?.addEventListener("click", () => {
    B.switchTab("ai");
    switchAiSubtab("review");
  });

  // --- 1. AI Nutritionist Chat (persistent + auto meal logging) ---
  const chatMessages = document.getElementById("chatMessages");
  const chatForm = document.getElementById("chatForm");
  const chatInput = document.getElementById("chatInput");
  const chatSendBtn = document.getElementById("chatSendBtn");
  const clearChatBtn = document.getElementById("clearChatBtn");
  const chatHistory = [];

  const PROVIDER_NAMES = {
    gemini: "Gemini",
    openai: "ChatGPT",
    anthropic: "Claude",
    openrouter: "OpenRouter",
    groq: "Groq",
    nvidia: "NVIDIA NIM",
    deepseek: "DeepSeek",
  };

  async function loadChatHistory() {
    try {
      const res = await fetch(B.apiUrl("/api/ai/chat/history"), { headers: B.userHeaders() });
      if (!res.ok) return;
      const data = await res.json();
      const msgs = data.messages || [];
      if (!msgs.length) return;
      chatMessages.innerHTML = "";
      chatHistory.length = 0;
      msgs.forEach((m) => {
        appendChatBubble(m.role, m.text, m.provider || "");
        chatHistory.push({ role: m.role, text: m.text });
      });
    } catch (_e) {}
  }

  clearChatBtn?.addEventListener("click", async () => {
    await fetch(B.apiUrl("/api/ai/chat/history"), { method: "DELETE", headers: B.userHeaders() });
    chatHistory.length = 0;
    chatMessages.innerHTML = `<div class="chat-bubble is-assistant">Чат очищен. Задайте вопрос о питании или попросите добавить блюдо в дневник.</div>`;
    B.showToast("История чата очищена");
  });

  document.querySelectorAll("[data-chat-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      chatInput.value = btn.dataset.chatPreset;
      sendChatMessage();
    });
  });

  chatForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    sendChatMessage();
  });

  async function sendChatMessage() {
    const text = chatInput.value.trim();
    if (!text) return;
    chatInput.value = "";
    appendChatBubble("user", text);
    chatSendBtn.disabled = true;

    const thinking = appendChatBubble("assistant", "Думаю...");
    try {
      const res = await fetch(B.apiUrl("/api/ai/chat"), {
        method: "POST",
        headers: B.userHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          message: text,
          date: B.getSelectedDate(),
          history: chatHistory.slice(-8),
        }),
      });
      const data = await res.json().catch(() => null);
      if (data?.ai_usage) B.updateAiUsagePill(data.ai_usage);
      if (!res.ok) throw new Error(data?.detail || "Ошибка ответа");

      thinking.innerHTML = "";
      const bodyEl = document.createElement("div");
      bodyEl.textContent = data.reply;
      thinking.appendChild(bodyEl);

      if (data.added_meal) {
        const pill = document.createElement("div");
        pill.className = "chat-added-pill";
        const kcal = Math.round(data.added_meal.totals?.calories || 0);
        pill.textContent = `Добавлено в дневник · ${kcal} ккал`;
        thinking.appendChild(pill);
        B.showToast(`AI добавил в дневник (${kcal} ккал)`);
        B.reloadUserData?.();
      }

      if (data.provider_used) {
        const meta = document.createElement("div");
        meta.className = "chat-meta";
        meta.textContent = PROVIDER_NAMES[data.provider_used] || data.provider_used;
        thinking.appendChild(meta);
      }

      chatHistory.push({ role: "user", text }, { role: "assistant", text: data.reply });
    } catch (err) {
      thinking.textContent = `Ошибка: ${err.message || "не удалось получить ответ"}`;
    } finally {
      chatSendBtn.disabled = false;
      chatMessages.scrollTop = chatMessages.scrollHeight;
    }
  }

  function appendChatBubble(role, text, provider = "") {
    const div = document.createElement("div");
    div.className = `chat-bubble ${role === "user" ? "is-user" : "is-assistant"}`;
    const bodyEl = document.createElement("div");
    bodyEl.textContent = text;
    div.appendChild(bodyEl);
    if (role === "assistant" && provider) {
      const meta = document.createElement("div");
      meta.className = "chat-meta";
      meta.textContent = PROVIDER_NAMES[provider] || provider;
      div.appendChild(meta);
    }
    chatMessages.appendChild(div);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return div;
  }

  loadChatHistory();

  // --- 2. Day / Week AI Review ---
  let reviewPeriod = "day";
  const reviewPeriodBtns = document.querySelectorAll("[data-review-period]");
  const runReviewBtn = document.getElementById("runReviewBtn");
  const reviewResult = document.getElementById("reviewResult");

  reviewPeriodBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      reviewPeriod = btn.dataset.reviewPeriod;
      reviewPeriodBtns.forEach((b) => b.classList.toggle("is-active", b === btn));
    });
  });

  runReviewBtn?.addEventListener("click", async () => {
    setBtnLoading(runReviewBtn, true, "Анализируем...", "Сделать разбор от AI");
    try {
      const res = await fetch(B.apiUrl("/api/ai/review"), {
        method: "POST",
        headers: B.userHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ period: reviewPeriod, date: B.getSelectedDate() }),
      });
      const data = await res.json().catch(() => null);
      if (data?.ai_usage) B.updateAiUsagePill(data.ai_usage);
      if (!res.ok) throw new Error(data?.detail || "Не удалось сделать разбор");

      const imbalances = (data.imbalances || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("");
      const tips = (data.tips || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("");

      reviewResult.hidden = false;
      reviewResult.innerHTML = `
        <div class="ai-card">
          <h3>Оценка рациона: ${escapeHtml(String(data.score ?? "—"))} / 10</h3>
          <p>${escapeHtml(data.summary || "")}</p>
        </div>
        ${imbalances ? `<div class="ai-card"><h4>Перекосы</h4><ul>${imbalances}</ul></div>` : ""}
        ${tips ? `<div class="ai-card"><h4>3 конкретных совета</h4><ol>${tips}</ol></div>` : ""}
      `;
    } catch (err) {
      B.showToast(err.message || "Ошибка разбора");
    } finally {
      setBtnLoading(runReviewBtn, false, "Анализируем...", "Сделать разбор от AI");
    }
  });

  // --- 3. Fridge Photo -> 3 Recipes ---
  const fridgeForm = document.getElementById("fridgeForm");
  const fridgeFileInput = document.getElementById("fridgeFileInput");
  const fridgePickBtn = document.getElementById("fridgePickBtn");
  const fridgeFileName = document.getElementById("fridgeFileName");
  const fridgeCommentInput = document.getElementById("fridgeCommentInput");
  const fridgeSubmitBtn = document.getElementById("fridgeSubmitBtn");
  const fridgeResult = document.getElementById("fridgeResult");

  fridgePickBtn?.addEventListener("click", () => fridgeFileInput.click());
  fridgeFileInput?.addEventListener("change", () => {
    fridgeFileName.textContent = fridgeFileInput.files?.[0]?.name || "Фото не выбрано";
  });

  fridgeForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = fridgeFileInput.files?.[0];
    if (!file) {
      B.showToast("Выберите фото продуктов");
      return;
    }
    setBtnLoading(fridgeSubmitBtn, true, "Подбираем рецепты...", "Подобрать 3 рецепта");
    const fd = new FormData();
    fd.append("image", file);
    fd.append("comment", fridgeCommentInput.value.trim());
    fd.append("date", B.getSelectedDate());

    try {
      const res = await fetch(B.apiUrl("/api/ai/fridge"), {
        method: "POST",
        headers: B.userHeaders(),
        body: fd,
      });
      const data = await res.json().catch(() => null);
      if (data?.ai_usage) B.updateAiUsagePill(data.ai_usage);
      if (!res.ok) throw new Error(data?.detail || "Ошибка подбора рецептов");

      fridgeResult.hidden = false;
      fridgeResult.innerHTML = "";

      if (data.detected_ingredients?.length) {
        const det = document.createElement("div");
        det.className = "ai-card";
        det.innerHTML = `<h4>Найдены продукты</h4><p>${escapeHtml(data.detected_ingredients.join(", "))}</p>`;
        fridgeResult.appendChild(det);
      }

      (data.recipes || []).forEach((rec) => {
        const card = document.createElement("div");
        card.className = "ai-card";
        const steps = (rec.steps || []).map((s) => `<li>${escapeHtml(s)}</li>`).join("");
        card.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
            <h3>${escapeHtml(rec.title)}</h3>
            <button type="button" class="btn-inline-black" data-add-rec>В дневник</button>
          </div>
          <p><strong>${round1(rec.calories)} ккал</strong> · Б ${round1(rec.protein_g)} / Ж ${round1(rec.fat_g)} / У ${round1(rec.carbs_g)} г</p>
          <p style="color:#6b6b6b;">${escapeHtml(rec.description || "")}</p>
          ${steps ? `<ol>${steps}</ol>` : ""}
        `;
        card.querySelector("[data-add-rec]").addEventListener("click", () => {
          B.quickAddDishToDiary({
            name: rec.title,
            weight_g: rec.weight_g || 300,
            calories: rec.calories || 0,
            protein_g: rec.protein_g || 0,
            fat_g: rec.fat_g || 0,
            carbs_g: rec.carbs_g || 0,
            ingredients: rec.ingredients || [],
            notes: "Рецепт из холодильника",
          });
        });
        fridgeResult.appendChild(card);
      });
    } catch (err) {
      B.showToast(err.message || "Ошибка");
    } finally {
      setBtnLoading(fridgeSubmitBtn, false, "Подбираем рецепты...", "Подобрать 3 рецепта");
    }
  });

  // --- 4. Restaurant Menu Photo -> 3 Best Dishes ---
  const menuForm = document.getElementById("menuForm");
  const menuFileInput = document.getElementById("menuFileInput");
  const menuPickBtn = document.getElementById("menuPickBtn");
  const menuFileName = document.getElementById("menuFileName");
  const menuCommentInput = document.getElementById("menuCommentInput");
  const menuSubmitBtn = document.getElementById("menuSubmitBtn");
  const menuResult = document.getElementById("menuResult");

  menuPickBtn?.addEventListener("click", () => menuFileInput.click());
  menuFileInput?.addEventListener("change", () => {
    menuFileName.textContent = menuFileInput.files?.[0]?.name || "Фото не выбрано";
  });

  menuForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = menuFileInput.files?.[0];
    if (!file) {
      B.showToast("Выберите фото меню");
      return;
    }
    setBtnLoading(menuSubmitBtn, true, "Изучаем меню...", "Выбрать 3 лучших блюда");
    const fd = new FormData();
    fd.append("image", file);
    fd.append("comment", menuCommentInput.value.trim());
    fd.append("date", B.getSelectedDate());

    try {
      const res = await fetch(B.apiUrl("/api/ai/menu"), {
        method: "POST",
        headers: B.userHeaders(),
        body: fd,
      });
      const data = await res.json().catch(() => null);
      if (data?.ai_usage) B.updateAiUsagePill(data.ai_usage);
      if (!res.ok) throw new Error(data?.detail || "Ошибка анализа меню");

      menuResult.hidden = false;
      menuResult.innerHTML = "";
      (data.recommendations || []).forEach((item) => {
        const card = document.createElement("div");
        card.className = "ai-card";
        card.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
            <h3>${escapeHtml(item.dish_name)} (${item.fit_score ?? 9}/10)</h3>
            <button type="button" class="btn-inline-black" data-add-menu>В дневник</button>
          </div>
          <p style="color:#6b6b6b;">${escapeHtml(item.reason || "")}</p>
          <p><strong>${round1(item.calories)} ккал</strong> · Б ${round1(item.protein_g)} / Ж ${round1(item.fat_g)} / У ${round1(item.carbs_g)} г</p>
        `;
        card.querySelector("[data-add-menu]").addEventListener("click", () => {
          B.quickAddDishToDiary({
            name: item.dish_name,
            weight_g: item.weight_g || 300,
            calories: item.calories || 0,
            protein_g: item.protein_g || 0,
            fat_g: item.fat_g || 0,
            carbs_g: item.carbs_g || 0,
            notes: "Меню ресторана",
          });
        });
        menuResult.appendChild(card);
      });
    } catch (err) {
      B.showToast(err.message || "Ошибка");
    } finally {
      setBtnLoading(menuSubmitBtn, false, "Изучаем меню...", "Выбрать 3 лучших блюда");
    }
  });

  // --- 7. Meal Plan + Replace Dish + Shopping List ---
  const planForm = document.getElementById("planForm");
  const planPeriodSelect = document.getElementById("planPeriodSelect");
  const planPrefsInput = document.getElementById("planPrefsInput");
  const planRestrictionsInput = document.getElementById("planRestrictionsInput");
  const planSubmitBtn = document.getElementById("planSubmitBtn");
  const planResult = document.getElementById("planResult");
  let currentPlan = null;

  planForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    setBtnLoading(planSubmitBtn, true, "Составляем план...", "Составить план питания");
    try {
      const res = await fetch(B.apiUrl("/api/ai/meal-plan"), {
        method: "POST",
        headers: B.userHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          period: planPeriodSelect.value,
          preferences: planPrefsInput.value.trim(),
          restrictions: planRestrictionsInput.value.trim(),
        }),
      });
      const data = await res.json().catch(() => null);
      if (data?.ai_usage) B.updateAiUsagePill(data.ai_usage);
      if (!res.ok) throw new Error(data?.detail || "Ошибка плана питания");
      currentPlan = data;
      renderMealPlan();
    } catch (err) {
      B.showToast(err.message || "Ошибка");
    } finally {
      setBtnLoading(planSubmitBtn, false, "Составляем план...", "Составить план питания");
    }
  });

  function renderMealPlan() {
    if (!currentPlan) return;
    planResult.hidden = false;
    planResult.innerHTML = "";

    (currentPlan.days || []).forEach((day, dIdx) => {
      const card = document.createElement("div");
      card.className = "ai-card";
      const sumCal = (day.meals || []).reduce((s, m) => s + Number(m.calories || 0), 0);
      card.innerHTML = `<h3>${escapeHtml(day.day_label || `День ${dIdx + 1}`)} — ${round1(sumCal)} ккал</h3>`;

      (day.meals || []).forEach((meal, mIdx) => {
        const row = document.createElement("div");
        row.className = "plan-meal-row";
        const typeLabel = MEAL_LABELS[meal.meal_type] || meal.meal_type || "Приём";
        row.innerHTML = `
          <div>
            <div><strong>${escapeHtml(typeLabel)}</strong> · ${escapeHtml(meal.name)}</div>
            <div class="quick-meta">${round1(meal.weight_g || 250)} г · ${round1(meal.calories)} ккал (Б ${round1(meal.protein_g)} / Ж ${round1(meal.fat_g)} / У ${round1(meal.carbs_g)})</div>
          </div>
          <div style="display:flex;gap:6px;">
            <button type="button" class="btn-secondary" data-replace>Заменить</button>
            <button type="button" class="btn-inline-black" data-add>В дневник</button>
          </div>
        `;

        row.querySelector("[data-add]").addEventListener("click", () => {
          B.quickAddDishToDiary({
            name: meal.name,
            weight_g: meal.weight_g || 250,
            calories: meal.calories || 0,
            protein_g: meal.protein_g || 0,
            fat_g: meal.fat_g || 0,
            carbs_g: meal.carbs_g || 0,
            notes: "План питания",
          });
        });

        const repBtn = row.querySelector("[data-replace]");
        repBtn.addEventListener("click", async () => {
          repBtn.disabled = true;
          repBtn.textContent = "...";
          try {
            const res = await fetch(B.apiUrl("/api/ai/meal-plan/replace"), {
              method: "POST",
              headers: B.userHeaders({ "Content-Type": "application/json" }),
              body: JSON.stringify({
                meal_type: meal.meal_type || "lunch",
                current_dish: meal.name,
                target_calories: Number(meal.calories) || 400,
                preferences: planPrefsInput.value.trim(),
                restrictions: planRestrictionsInput.value.trim(),
              }),
            });
            const replacement = await res.json().catch(() => null);
            if (replacement?.ai_usage) B.updateAiUsagePill(replacement.ai_usage);
            if (!res.ok) throw new Error(replacement?.detail || "Ошибка замены");
            currentPlan.days[dIdx].meals[mIdx] = {
              ...meal,
              ...replacement,
              meal_type: meal.meal_type || replacement.meal_type,
            };
            renderMealPlan();
            B.showToast("Блюдо заменено");
          } catch (err) {
            B.showToast(err.message || "Ошибка замены");
            repBtn.disabled = false;
            repBtn.textContent = "Заменить";
          }
        });

        card.appendChild(row);
      });

      planResult.appendChild(card);
    });

    if (currentPlan.shopping_list?.length) {
      const shop = document.createElement("div");
      shop.className = "ai-card";
      const itemsHtml = currentPlan.shopping_list.map((s) => `<li>${escapeHtml(s)}</li>`).join("");
      shop.innerHTML = `<h3>Список покупок</h3><ul>${itemsHtml}</ul>`;
      planResult.appendChild(shop);
    }
  }

  function setBtnLoading(btn, loading, loadingText, idleText) {
    if (!btn) return;
    btn.disabled = loading;
    btn.classList.toggle("is-loading", loading);
    const label = btn.querySelector(".btn-label");
    if (label) label.textContent = loading ? loadingText : idleText;
  }

  function round1(v) {
    return Math.round(Number(v || 0) * 10) / 10;
  }

  function escapeHtml(str) {
    return String(str)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }
})();
