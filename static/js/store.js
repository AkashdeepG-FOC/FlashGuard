/* Storefront UI logic for VoltMart (FlashGuard Phase 1) */

(function () {
  const browserClientId =
    sessionStorage.getItem("fg_client_id") ||
    `browser-${Math.random().toString(36).slice(2, 10)}`;
  sessionStorage.setItem("fg_client_id", browserClientId);

  let currentCategory = "all";
  let selectedProduct = null;
  let flashRemainingSeconds = 899;

  const PRODUCT_SVGS = {
    laptop: `<svg width="96" height="64" viewBox="0 0 96 64" fill="none" xmlns="http://www.w3.org/2000/svg">
      <rect x="16" y="8" width="64" height="40" rx="4" fill="#1e293b" stroke="#60a5fa" stroke-width="2"/>
      <rect x="21" y="13" width="54" height="30" rx="2" fill="#0f172a"/>
      <path d="M6 52H90L84 58H12L6 52Z" fill="#334155" stroke="#94a3b8" stroke-width="1.5"/>
    </svg>`,
    phone: `<svg width="64" height="72" viewBox="0 0 64 72" fill="none" xmlns="http://www.w3.org/2000/svg">
      <rect x="16" y="6" width="32" height="60" rx="6" fill="#1e293b" stroke="#a78bfa" stroke-width="2"/>
      <rect x="20" y="12" width="24" height="48" rx="3" fill="#0f172a"/>
      <circle cx="32" cy="9" r="1.5" fill="#94a3b8"/>
    </svg>`,
    headphones: `<svg width="80" height="72" viewBox="0 0 80 72" fill="none" xmlns="http://www.w3.org/2000/svg">
      <path d="M18 40V32C18 19.85 27.85 10 40 10C52.15 10 62 19.85 62 32V40" stroke="#fb923c" stroke-width="4" stroke-linecap="round"/>
      <rect x="12" y="36" width="12" height="24" rx="5" fill="#1e293b" stroke="#fb923c" stroke-width="2"/>
      <rect x="56" y="36" width="12" height="24" rx="5" fill="#1e293b" stroke="#fb923c" stroke-width="2"/>
    </svg>`,
  };

  function apiHeaders() {
    return {
      "Content-Type": "application/json",
      "X-Client-ID": browserClientId,
      "X-Experiment-Scenario": "interactive_browser",
      "X-Traffic-Label": "normal",
    };
  }

  function showToast(message, type = "info") {
    const container = document.getElementById("toastContainer");
    const el = document.createElement("div");
    el.className = `toast toast-${type}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => el.remove(), 4200);
  }

  function formatStatusClass(status) {
    return `status-${status.replace(/\s+/g, "-")}`;
  }

  function renderProductCard(product, isFlashSection) {
    const stockClass =
      product.stock === 0 ? "stock-out" : product.stock <= 8 ? "stock-low" : "stock-ok";
    const stockLabel =
      product.stock === 0 ? "Out of Stock" : `${product.stock} in stock`;
    const hasDiscount = product.original_price > product.price;

    const card = document.createElement("article");
    card.className = `product-card ${product.is_flash_sale ? "flash-card" : ""}`;
    card.innerHTML = `
      <div class="product-art">
        <span class="product-badge">${product.badge}</span>
        <span class="category-tag">${product.category}</span>
        ${PRODUCT_SVGS[product.accent] || PRODUCT_SVGS.laptop}
      </div>
      <h3 class="product-title">${product.name}</h3>
      <p class="product-tagline">${product.tagline}</p>
      <div class="price-row">
        <span class="price-now">$${product.price.toFixed(0)}</span>
        ${hasDiscount ? `<span class="price-was">$${product.original_price.toFixed(0)}</span>` : ""}
      </div>
      <div class="stock-row">
        <span class="${stockClass}">${stockLabel}</span>
        <span>★ ${product.rating.toFixed(1)} (${product.reviews_count})</span>
      </div>
      <div class="card-actions">
        <button class="btn btn-outline details-btn" type="button">Details</button>
        <button class="btn ${isFlashSection ? "btn-flash" : "btn-primary"} buy-btn" type="button" ${product.stock <= 0 ? "disabled" : ""}>
          Buy Now
        </button>
      </div>
    `;

    card.querySelector(".product-title").addEventListener("click", () => openProductModal(product.id));
    card.querySelector(".details-btn").addEventListener("click", () => openProductModal(product.id));
    card.querySelector(".buy-btn").addEventListener("click", () => buyNow(product));
    return card;
  }

  async function loadFlashSale() {
    const grid = document.getElementById("flashSaleGrid");
    try {
      const res = await fetch("/api/flash-sale", { headers: apiHeaders() });
      const data = await res.json();
      if (!res.ok) {
        if (res.status === 503) {
          grid.innerHTML = `<div class="kpi-card" style="grid-column:1/-1; border-color:rgba(239,68,68,0.5);">
            <strong>HTTP 503 Service Unavailable</strong> — Flash sale endpoint overloaded (${data.remaining_recovery_seconds || 0}s recovery remaining).
          </div>`;
        }
        return;
      }
      grid.innerHTML = "";
      data.products.forEach((p) => grid.appendChild(renderProductCard(p, true)));
    } catch (err) {
      showToast("Unable to reach flash-sale API.", "error");
    }
  }

  async function loadProducts() {
    const grid = document.getElementById("productGrid");
    const query =
      currentCategory && currentCategory !== "all"
        ? `?category=${encodeURIComponent(currentCategory)}`
        : "";
    try {
      const res = await fetch(`/api/products${query}`, { headers: apiHeaders() });
      const data = await res.json();
      if (!res.ok) {
        if (res.status === 503) {
          grid.innerHTML = `<div class="kpi-card" style="grid-column:1/-1; border-color:rgba(239,68,68,0.5);">
            <strong>HTTP 503 Service Unavailable</strong> — Product catalog temporarily unavailable due to simulated overload.
          </div>`;
        }
        return;
      }
      grid.innerHTML = "";
      data.products.forEach((p) => grid.appendChild(renderProductCard(p, false)));
    } catch (err) {
      showToast("Unable to reach product catalog API.", "error");
    }
  }

  async function openProductModal(productId) {
    try {
      const res = await fetch(`/api/products/${productId}`, { headers: apiHeaders() });
      const data = await res.json();
      if (!res.ok) {
        showToast(
          res.status === 503
            ? `HTTP 503: Server overloaded. Retry in ${data.remaining_recovery_seconds || "?"}s.`
            : data.detail || "Failed to load product details.",
          "error"
        );
        return;
      }
      const p = data.product;
      selectedProduct = p;
      document.getElementById("modalBadge").textContent = p.badge;
      document.getElementById("modalTitle").textContent = p.name;
      document.getElementById("modalTagline").textContent = `${p.category} · ${p.tagline}`;
      document.getElementById("modalDescription").textContent = p.description;
      document.getElementById("modalPrice").textContent = `$${p.price.toFixed(0)}`;
      document.getElementById("modalOriginalPrice").textContent =
        p.original_price > p.price ? `$${p.original_price.toFixed(0)}` : "";
      document.getElementById("modalStock").textContent =
        p.stock > 0 ? `Stock available: ${p.stock} units` : "Currently out of stock";

      const specsEl = document.getElementById("modalSpecs");
      specsEl.innerHTML = "";
      (p.specs || []).forEach((spec) => {
        const li = document.createElement("li");
        li.textContent = spec;
        specsEl.appendChild(li);
      });

      const buyBtn = document.getElementById("modalBuyBtn");
      buyBtn.disabled = p.stock <= 0;
      document.getElementById("productModal").classList.add("open");
    } catch (err) {
      showToast("Network error while fetching product details.", "error");
    }
  }

  async function buyNow(product) {
    const endpoint = product.is_flash_sale ? "/api/flash-sale/buy" : "/api/buy";
    try {
      const res = await fetch(endpoint, {
        method: "POST",
        headers: apiHeaders(),
        body: JSON.stringify({ product_id: product.id, quantity: 1 }),
      });
      const data = await res.json();
      if (res.status === 503) {
        showToast(
          `HTTP 503 Service Unavailable: ${data.reason || "Server overloaded"} (Recovery: ${data.remaining_recovery_seconds}s)`,
          "error"
        );
        pollHealth();
        return;
      }
      if (!res.ok) {
        showToast(data.detail || "Purchase failed.", "error");
        return;
      }
      showToast(data.message, "success");
      await Promise.all([loadFlashSale(), loadProducts()]);
      if (selectedProduct && selectedProduct.id === product.id && data.product) {
        selectedProduct = data.product;
        document.getElementById("modalStock").textContent =
          data.product.stock > 0
            ? `Stock available: ${data.product.stock} units`
            : "Currently out of stock";
        document.getElementById("modalBuyBtn").disabled = data.product.stock <= 0;
      }
    } catch (err) {
      showToast("Checkout request failed.", "error");
    }
  }

  async function pollHealth() {
    try {
      const res = await fetch("/health");
      if (!res.ok) return;
      const data = await res.json();

      const pill = document.getElementById("serverStatusPill");
      pill.className = `status-pill ${formatStatusClass(data.status)}`;
      document.getElementById("serverStatusText").textContent = data.status;

      document.getElementById("heroHealthState").textContent = data.status;
      document.getElementById("heroWindowLoad").textContent =
        `${data.window_request_count} / ${data.request_threshold} req`;
      document.getElementById("heroRecoveryCountdown").textContent =
        `${Number(data.remaining_recovery_seconds || 0).toFixed(1)}s`;

      const pct = Math.min(
        100,
        Math.round((data.window_request_count / Math.max(1, data.request_threshold)) * 100)
      );
      document.getElementById("heroLoadBar").style.width = `${pct}%`;

      const banner = document.getElementById("overloadBanner");
      if (data.status === "OVERLOAD SIMULATED") {
        banner.classList.add("visible");
        document.getElementById("overloadBannerMsg").textContent =
          `Threshold (${data.request_threshold} req) crossed. Recovery in ${data.remaining_recovery_seconds}s.`;
      } else {
        banner.classList.remove("visible");
      }
    } catch (_) {
      // Silent retry on next interval
    }
  }

  // Event wiring
  document.getElementById("categoryTabs").addEventListener("click", (e) => {
    const btn = e.target.closest(".filter-tab");
    if (!btn) return;
    document.querySelectorAll(".filter-tab").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    currentCategory = btn.dataset.category;
    loadProducts();
  });

  document.getElementById("refreshCatalogBtn").addEventListener("click", () => {
    loadFlashSale();
    loadProducts();
    pollHealth();
  });

  document.getElementById("closeModalBtn").addEventListener("click", () => {
    document.getElementById("productModal").classList.remove("open");
  });

  document.getElementById("productModal").addEventListener("click", (e) => {
    if (e.target.id === "productModal") {
      document.getElementById("productModal").classList.remove("open");
    }
  });

  document.getElementById("modalBuyBtn").addEventListener("click", () => {
    if (selectedProduct) buyNow(selectedProduct);
  });

  // Flash sale countdown ticker
  setInterval(() => {
    flashRemainingSeconds = flashRemainingSeconds > 0 ? flashRemainingSeconds - 1 : 899;
    const mins = String(Math.floor(flashRemainingSeconds / 60)).padStart(2, "0");
    const secs = String(flashRemainingSeconds % 60).padStart(2, "0");
    document.getElementById("flashCountdown").textContent = `Ends in 00:${mins}:${secs}`;
  }, 1000);

  // Initial load + live status polling
  loadFlashSale();
  loadProducts();
  pollHealth();
  setInterval(pollHealth, 1200);
})();
