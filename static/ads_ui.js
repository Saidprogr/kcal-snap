(() => {
  const B = window.AppBridge;
  if (!B) return;

  const PROMOS = [
    {
      title: "Здоровое питание без рекламы",
      sub: "Отключите рекламу и получите 200 AI-запросов/день всего за 0,90 ₼",
      cta: "0,90 ₼",
    },
    {
      title: "Kcal Snap Pro — всего 0,90 ₼",
      sub: "Без рекламы на сайте и в Android APK + план питания на неделю",
      cta: "Убрать за 0,90 ₼",
    },
  ];

  async function initAds() {
    const slots = document.querySelectorAll(".ad-slot");
    if (!slots.length) return;

    let adsConfig = null;
    try {
      const res = await fetch(B.apiUrl("/api/auth/config"));
      if (res.ok) {
        const cfg = await res.json();
        adsConfig = cfg.ads || null;
      }
    } catch (_e) {}

    if (adsConfig?.adsense_client_id && adsConfig?.adsense_slot_id && !window.Capacitor?.isNativePlatform?.()) {
      injectAdSense(adsConfig.adsense_client_id, adsConfig.adsense_slot_id, slots);
      return;
    }

    slots.forEach((slot, idx) => {
      const promo = PROMOS[idx % PROMOS.length];
      slot.innerHTML = `
        <div class="ad-banner-card">
          <div>
            <span class="ad-badge">Реклама</span>
            <div class="ad-title">${promo.title}</div>
            <div class="ad-sub">${promo.sub}</div>
          </div>
          <button type="button" class="btn-inline-black" style="white-space:nowrap;padding:0 14px;" data-ad-upgrade>${promo.cta}</button>
        </div>
      `;
      slot.querySelector("[data-ad-upgrade]")?.addEventListener("click", () => {
        const billing = document.getElementById("billingOverlay");
        if (billing) billing.hidden = false;
      });
    });
  }

  function injectAdSense(clientId, slotId, slots) {
    if (!document.querySelector('script[src*="adsbygoogle.js"]')) {
      const s = document.createElement("script");
      s.async = true;
      s.src = `https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=${encodeURIComponent(clientId)}`;
      s.crossOrigin = "anonymous";
      document.head.appendChild(s);
    }
    slots.forEach((slot) => {
      slot.innerHTML = `
        <ins class="adsbygoogle"
             style="display:block"
             data-ad-client="${clientId}"
             data-ad-slot="${slotId}"
             data-ad-format="auto"
             data-full-width-responsive="true"></ins>
      `;
      try {
        (window.adsbygoogle = window.adsbygoogle || []).push({});
      } catch (_e) {}
    });
  }

  initAds();
})();
