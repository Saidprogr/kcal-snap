(() => {
  const B = window.AppBridge;
  if (!B) return;

  const accountAvatar = document.getElementById("accountAvatar");
  const accountName = document.getElementById("accountName");
  const accountEmail = document.getElementById("accountEmail");
  const accountPlanBadge = document.getElementById("accountPlanBadge");
  const openAuthBtn = document.getElementById("openAuthBtn");
  const logoutBtn = document.getElementById("logoutBtn");
  const proCardTitle = document.getElementById("proCardTitle");
  const proCardDesc = document.getElementById("proCardDesc");
  const openBillingBtn = document.getElementById("openBillingBtn");

  // Auth modal
  const authOverlay = document.getElementById("authOverlay");
  const authBackBtn = document.getElementById("authBackBtn");
  const googleSignInBtnWrap = document.getElementById("googleSignInBtnWrap");
  const googleFallbackBtn = document.getElementById("googleFallbackBtn");
  const googleSetupHint = document.getElementById("googleSetupHint");
  const emailAuthForm = document.getElementById("emailAuthForm");
  const authNameInput = document.getElementById("authNameInput");
  const authEmailInput = document.getElementById("authEmailInput");
  const authPasswordInput = document.getElementById("authPasswordInput");
  const authErrorBox = document.getElementById("authErrorBox");

  // Billing modal
  const billingOverlay = document.getElementById("billingOverlay");
  const billingBackBtn = document.getElementById("billingBackBtn");
  const billingCurrentPlanLabel = document.getElementById("billingCurrentPlanLabel");
  const planBtns = document.querySelectorAll("[data-plan-code]");
  const payMethodBtns = document.querySelectorAll("[data-provider]");
  const statusYookassa = document.getElementById("statusYookassa");
  const statusStripe = document.getElementById("statusStripe");
  const statusCrypto = document.getElementById("statusCrypto");
  const checkoutSubmitBtn = document.getElementById("checkoutSubmitBtn");
  const billingPaymentsHistory = document.getElementById("billingPaymentsHistory");
  const paymentsList = document.getElementById("paymentsList");
  const aiProviderSelect = document.getElementById("aiProviderSelect");
  const aiProvidersList = document.getElementById("aiProvidersList");

  let selectedPlan = "pro_monthly";
  let selectedProvider = "demo";
  let publicConfig = null;
  let googleButtonRendered = false;

  async function initAuthBilling() {
    bindEvents();
    await loadPublicConfig();
    await Promise.all([loadAccountMe(), loadAiProviders()]);
    checkPaymentReturnUrl();
  }

  function checkPaymentReturnUrl() {
    const params = new URLSearchParams(window.location.search);
    const authToken = params.get("auth_token");
    if (authToken) {
      B.setAuthToken(authToken);
      window.history.replaceState({}, "", window.location.pathname);
      B.showToast("Вход через Google выполнен");
      Promise.all([loadAccountMe(), B.reloadUserData()]);
      return;
    }
    if (params.get("payment") === "success") {
      B.showToast("Оплата получена — проверяем статус Pro");
      window.history.replaceState({}, "", window.location.pathname);
    } else if (params.get("payment") === "cancel") {
      B.showToast("Оплата отменена");
      window.history.replaceState({}, "", window.location.pathname);
    }

    // Listen for Android deep link kcalsnap://auth?token=...
    const capApp = window.Capacitor?.Plugins?.App;
    if (capApp && typeof capApp.addListener === "function") {
      capApp.addListener("appUrlOpen", (event) => {
        try {
          const url = new URL(event.url);
          const tok = url.searchParams.get("token");
          if (tok) {
            B.setAuthToken(tok);
            authOverlay.hidden = true;
            B.showToast("Вход через Google выполнен");
            Promise.all([loadAccountMe(), B.reloadUserData()]);
          }
        } catch (_e) {}
      });
    }
  }

  function bindEvents() {
    openAuthBtn?.addEventListener("click", () => {
      authErrorBox.hidden = true;
      authOverlay.hidden = false;
      renderGoogleSignInButton();
    });
    authBackBtn?.addEventListener("click", () => {
      authOverlay.hidden = true;
    });

    googleFallbackBtn?.addEventListener("click", () => {
      if (publicConfig?.google_enabled) {
        const isNativeApp = Boolean(window.Capacitor?.isNativePlatform?.());
        const platform = isNativeApp ? "android" : "web";
        const rawUid = localStorage.getItem("tarelka_user_id") || "";
        const guestId = rawUid ? `guest_${rawUid}` : "";
        const startUrl = B.apiUrl(
          `/api/auth/google/start?platform=${platform}&guest_id=${encodeURIComponent(guestId)}`
        );
        window.open(startUrl, isNativeApp ? "_system" : "_self");
        return;
      }
      googleSetupHint.hidden = false;
      B.showToast("Добавьте GOOGLE_CLIENT_ID в .env для входа через Google");
    });

    emailAuthForm?.addEventListener("submit", async (e) => {
      e.preventDefault();
      authErrorBox.hidden = true;
      try {
        const res = await fetch(B.apiUrl("/api/auth/email"), {
          method: "POST",
          headers: B.userHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({
            name: authNameInput.value.trim(),
            email: authEmailInput.value.trim(),
            password: authPasswordInput.value,
          }),
        });
        const data = await res.json().catch(() => null);
        if (!res.ok) throw new Error(data?.detail || "Ошибка входа");
        B.setAuthToken(data.token);
        authOverlay.hidden = true;
        authPasswordInput.value = "";
        B.showToast(`Добро пожаловать, ${data.user.name}`);
        await Promise.all([loadAccountMe(), B.reloadUserData()]);
      } catch (err) {
        authErrorBox.textContent = err.message || "Не удалось войти";
        authErrorBox.hidden = false;
      }
    });

    logoutBtn?.addEventListener("click", async () => {
      await fetch(B.apiUrl("/api/auth/logout"), { method: "POST", headers: B.userHeaders() });
      B.setAuthToken("");
      B.showToast("Вы вышли из аккаунта");
      await Promise.all([loadAccountMe(), B.reloadUserData()]);
    });

    // Billing
    openBillingBtn?.addEventListener("click", () => {
      billingOverlay.hidden = false;
      loadAccountMe();
    });
    billingBackBtn?.addEventListener("click", () => {
      billingOverlay.hidden = true;
    });

    planBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedPlan = btn.dataset.planCode;
        planBtns.forEach((b) => b.classList.toggle("is-active", b === btn));
      });
    });

    payMethodBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedProvider = btn.dataset.provider;
        payMethodBtns.forEach((b) => b.classList.toggle("is-selected", b === btn));
      });
    });

    checkoutSubmitBtn?.addEventListener("click", runCheckout);

    aiProviderSelect?.addEventListener("change", () => {
      setSelectedAiProvider(aiProviderSelect.value);
    });
  }

  async function loadAiProviders() {
    try {
      const res = await fetch(B.apiUrl("/api/ai/providers"), { headers: B.userHeaders() });
      if (!res.ok) return;
      const data = await res.json();
      renderAiProviders(data.selected || "auto", data.providers || []);
    } catch (_e) {}
  }

  function renderAiProviders(selected, providers) {
    if (aiProviderSelect) aiProviderSelect.value = selected;
    if (!aiProvidersList) return;

    aiProvidersList.innerHTML = "";
    const autoBtn = document.createElement("button");
    autoBtn.type = "button";
    autoBtn.className = `pay-method-btn ${selected === "auto" ? "is-selected" : ""}`;
    autoBtn.innerHTML = `
      <span><strong>Автовыбор (рекомендуется)</strong><br><small>Автоматически переключается между подключёнными AI</small></span>
      <span class="pay-status-tag is-ready">Активно</span>
    `;
    autoBtn.addEventListener("click", () => setSelectedAiProvider("auto"));
    aiProvidersList.appendChild(autoBtn);

    providers.forEach((p) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `pay-method-btn ${selected === p.id ? "is-selected" : ""}`;
      const visionNote = p.supports_vision ? "фото + чат" : "только чат/текст";
      btn.innerHTML = `
        <span><strong>${p.name}</strong> (${p.vendor})<br><small>${p.model} · ${visionNote}</small></span>
        <span class="pay-status-tag ${p.configured ? "is-ready" : ""}">${p.configured ? "Подключён" : p.env_key}</span>
      `;
      btn.addEventListener("click", () => {
        if (!p.configured) {
          B.showToast(`Добавьте ${p.env_key} в .env на сервере`);
          return;
        }
        setSelectedAiProvider(p.id);
      });
      aiProvidersList.appendChild(btn);
    });
  }

  async function setSelectedAiProvider(provider) {
    try {
      const res = await fetch(B.apiUrl("/api/ai/provider"), {
        method: "PUT",
        headers: B.userHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ provider }),
      });
      if (!res.ok) throw new Error();
      const data = await res.json();
      renderAiProviders(data.selected, data.providers || []);
      B.showToast(`AI-модель: ${provider === "auto" ? "Авто" : provider}`);
    } catch (_e) {
      B.showToast("Не удалось сменить AI-провайдер");
    }
  }

  async function loadPublicConfig() {
    try {
      const res = await fetch(B.apiUrl("/api/auth/config"));
      if (!res.ok) return;
      publicConfig = await res.json();

      if (publicConfig.providers?.yookassa && statusYookassa) {
        statusYookassa.textContent = "Доступно";
        statusYookassa.classList.add("is-ready");
      }
      if (publicConfig.providers?.stripe && statusStripe) {
        statusStripe.textContent = "Доступно";
        statusStripe.classList.add("is-ready");
      }
      if (publicConfig.providers?.crypto && statusCrypto) {
        statusCrypto.textContent = "Доступно";
        statusCrypto.classList.add("is-ready");
      }
    } catch (_e) {}
  }

  function renderGoogleSignInButton() {
    if (!publicConfig?.google_enabled || !publicConfig.google_client_id) {
      googleFallbackBtn.hidden = false;
      googleSetupHint.hidden = false;
      return;
    }
    googleSetupHint.hidden = true;
    const isNativeApp = Boolean(window.Capacitor?.isNativePlatform?.());
    if (isNativeApp) {
      // In Android APK, open system browser OAuth flow with kcalsnap://auth deep link return
      googleFallbackBtn.hidden = false;
      return;
    }
    googleFallbackBtn.hidden = true;
    if (googleButtonRendered) return;

    if (window.google?.accounts?.id) {
      window.google.accounts.id.initialize({
        client_id: publicConfig.google_client_id,
        callback: handleGoogleCredential,
      });
      window.google.accounts.id.renderButton(googleSignInBtnWrap, {
        theme: "outline",
        size: "large",
        shape: "pill",
        width: 320,
        text: "continue_with",
        locale: "ru",
      });
      googleButtonRendered = true;
    } else {
      googleFallbackBtn.hidden = false;
    }
  }

  async function handleGoogleCredential(response) {
    if (!response?.credential) return;
    authErrorBox.hidden = true;
    try {
      const res = await fetch(B.apiUrl("/api/auth/google"), {
        method: "POST",
        headers: B.userHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ credential: response.credential }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) throw new Error(data?.detail || "Ошибка входа через Google");
      B.setAuthToken(data.token);
      authOverlay.hidden = true;
      B.showToast(`Вход через Google: ${data.user.name}`);
      await Promise.all([loadAccountMe(), B.reloadUserData()]);
    } catch (err) {
      authErrorBox.textContent = err.message || "Ошибка Google Sign-In";
      authErrorBox.hidden = false;
    }
  }

  async function loadAccountMe() {
    try {
      const res = await fetch(B.apiUrl("/api/auth/me"), { headers: B.userHeaders() });
      if (!res.ok) return;
      const data = await res.json();
      const user = data.user || {};
      const isPro = user.plan === "pro";

      accountName.textContent = user.name || "Гость";
      accountEmail.textContent = user.is_guest
        ? "Войдите через Google или email для синхронизации"
        : user.email || "Аккаунт активен";

      if (user.picture) {
        accountAvatar.innerHTML = `<img src="${user.picture}" alt="">`;
      } else {
        accountAvatar.textContent = (user.name || "Г").slice(0, 1).toUpperCase();
      }

      accountPlanBadge.textContent = isPro ? "Pro" : "Free";
      accountPlanBadge.classList.toggle("is-pro", isPro);
      document.body.classList.toggle("is-pro", isPro);

      openAuthBtn.hidden = !user.is_guest;
      logoutBtn.hidden = Boolean(user.is_guest);

      proCardTitle.textContent = isPro ? "Тариф Pro активен" : "Тариф Free";
      proCardDesc.textContent = isPro
        ? `${user.ai_daily_limit} AI-запросов в день`
        : `${user.ai_daily_limit} AI-запросов в день. Перейдите на Pro для 200/день.`;
      openBillingBtn.textContent = isPro ? "Управление" : "Перейти на Pro";
      billingCurrentPlanLabel.textContent = isPro ? "Тариф Pro" : "Тариф Free";

      if (data.ai_usage) B.updateAiUsagePill(data.ai_usage);

      // Payments history
      const payments = data.payments || [];
      if (payments.length > 0) {
        billingPaymentsHistory.hidden = false;
        paymentsList.innerHTML = payments
          .map((p) => {
            const dt = (p.created_at || "").slice(0, 10);
            return `<div class="kv-row"><span>${dt} · ${p.provider}</span><span class="kv-val">${p.amount} ${p.currency}</span></div>`;
          })
          .join("");
      } else {
        billingPaymentsHistory.hidden = true;
      }
    } catch (_e) {}
  }

  async function runCheckout() {
    checkoutSubmitBtn.disabled = true;
    checkoutSubmitBtn.classList.add("is-loading");
    try {
      const res = await fetch(B.apiUrl("/api/billing/checkout"), {
        method: "POST",
        headers: B.userHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ plan_code: selectedPlan, provider: selectedProvider }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) throw new Error(data?.detail || "Не удалось оформить оплату");

      if (data.mode === "redirect" && data.checkout_url) {
        window.location.href = data.checkout_url;
        return;
      }

      // Instant demo activation
      billingOverlay.hidden = true;
      B.showToast("Подписка Pro активирована (200 AI-запросов/день)");
      await Promise.all([loadAccountMe(), B.loadAiUsage()]);
    } catch (err) {
      B.showToast(err.message || "Ошибка оплаты");
    } finally {
      checkoutSubmitBtn.disabled = false;
      checkoutSubmitBtn.classList.remove("is-loading");
    }
  }

  initAuthBilling();
})();
