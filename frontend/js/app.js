/**
 * Generative AI Studio — Core SPA Controller, API Client, Dashboard & Settings
 * No API keys ever exist in frontend code. All AI calls go through FastAPI.
 */

(function () {
  "use strict";

  const VIEW_TITLES = {
    dashboard: "Dashboard",
    text: "Text Studio",
    image: "Image Studio",
    history: "History",
    about: "How AI Works",
    settings: "Settings",
  };

  const QUICK_EXAMPLES = [
    {
      type: "text",
      title: "Sci-Fi Short Story",
      category: "Story Writing",
      tone: "Creative",
      prompt: "Write a short story about a robot discovering Earth centuries after humanity left.",
    },
    {
      type: "text",
      title: "University Concept Q&A",
      category: "Question Answering",
      tone: "Academic",
      prompt: "Explain how Transformer self-attention works in simple terms with an everyday analogy.",
    },
    {
      type: "text",
      title: "Professional Email",
      category: "Email Writing",
      tone: "Professional",
      prompt: "Write a concise email to a professor requesting feedback on my Generative AI course project proposal.",
    },
    {
      type: "image",
      title: "Futuristic Cityscape",
      aspect_ratio: "16:9",
      dimensions: "1280x720",
      prompt: "A futuristic city at sunset, flying vehicles, cinematic lighting, highly detailed architecture.",
    },
    {
      type: "image",
      title: "Botanical Glasshouse",
      aspect_ratio: "1:1",
      dimensions: "1024x1024",
      prompt: "A minimalist sunlit botanical glasshouse interior filled with lush tropical ferns, architectural photography, soft natural light.",
    },
    {
      type: "image",
      title: "Orbital Research Station",
      aspect_ratio: "4:3",
      dimensions: "1024x768",
      prompt: "A clean white orbital research station floating above a vivid blue Earth horizon, crisp studio sci-fi realism.",
    },
  ];

  const DEFAULT_PREFS = {
    theme: "light",
    defaultCategory: "General AI Assistant",
    defaultTone: "Professional",
    defaultAspectRatio: "1:1",
  };

  const PREFS_STORAGE_KEY = "gen_ai_studio_prefs_v1";

  const state = {
    currentView: "dashboard",
    systemStatus: null,
    prefs: loadPrefs(),
  };

  function loadPrefs() {
    try {
      const saved = JSON.parse(localStorage.getItem(PREFS_STORAGE_KEY) || "null");
      if (saved && typeof saved === "object") {
        return { ...DEFAULT_PREFS, ...saved };
      }
    } catch (_err) {
      // Ignore malformed storage
    }
    const prefersDark =
      window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    return { ...DEFAULT_PREFS, theme: prefersDark ? "dark" : "light" };
  }

  function savePrefs(nextPrefs) {
    state.prefs = { ...state.prefs, ...nextPrefs };
    try {
      localStorage.setItem(PREFS_STORAGE_KEY, JSON.stringify(state.prefs));
    } catch (_err) {
      // Ignore quota errors
    }
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatDate(isoString) {
    if (!isoString) return "";
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) return String(isoString);
    return date.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function showToast(message) {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const toast = document.createElement("div");
    toast.className = "toast";
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => {
      toast.remove();
    }, 3000);
  }

  async function copyText(text) {
    if (!text) return false;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        showToast("Copied to clipboard");
        return true;
      }
    } catch (_err) {
      // Fall through to execCommand fallback
    }
    const helper = document.createElement("textarea");
    helper.value = text;
    helper.style.position = "fixed";
    helper.style.opacity = "0";
    document.body.appendChild(helper);
    helper.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (_err) {
      ok = false;
    }
    helper.remove();
    showToast(ok ? "Copied to clipboard" : "Unable to access clipboard");
    return ok;
  }

  const IMAGE_CACHE_PREFIX = "ai_studio_img_v1_";

  function cacheImageDataUrl(id, dataUrl) {
    if (!id || !dataUrl) return;
    try {
      sessionStorage.setItem(`${IMAGE_CACHE_PREFIX}${id}`, dataUrl);
    } catch (_err) {
      // Ignore storage quota limits
    }
  }

  function resolveImageSrc(item) {
    if (!item) return "";
    if (item.image_data_url) {
      cacheImageDataUrl(item.id, item.image_data_url);
      return item.image_data_url;
    }
    try {
      const cached = sessionStorage.getItem(`${IMAGE_CACHE_PREFIX}${item.id}`);
      if (cached) return cached;
    } catch (_err) {
      // Ignore storage errors
    }
    return item.image_url || "";
  }

  function triggerDownload(url, filename) {
    const link = document.createElement("a");
    link.href = url;
    if (filename) link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  function downloadImageItem(item) {
    if (!item) return;
    const inline = resolveImageSrc(item);
    if (inline && inline.startsWith("data:")) {
      triggerDownload(inline, `ai_image_${item.id}.jpg`);
      return;
    }
    if (item.download_url) {
      triggerDownload(item.download_url, `ai_image_${item.id}.png`);
    }
  }

  async function apiRequest(path, options = {}) {
    const fetchOpts = {
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      ...options,
    };

    let response;
    try {
      response = await fetch(path, fetchOpts);
    } catch (_networkErr) {
      throw new Error(
        "Unable to reach the FastAPI backend server. Verify Uvicorn is running on your local machine."
      );
    }

    const contentType = response.headers.get("content-type") || "";
    const isJson = contentType.includes("application/json");
    const data = isJson ? await response.json() : await response.text();

    if (!response.ok) {
      let message = `Request failed (HTTP ${response.status})`;
      if (data && typeof data === "object") {
        if (typeof data.detail === "string") {
          message = data.detail;
        } else if (Array.isArray(data.detail) && data.detail.length > 0) {
          message = data.detail.map((item) => item.msg || JSON.stringify(item)).join("; ");
        }
      } else if (typeof data === "string" && data.trim()) {
        message = data.trim();
      }
      const err = new Error(message);
      err.status = response.status;
      err.code = data && typeof data === "object" ? data.error_code : undefined;
      throw err;
    }

    return data;
  }

  // -------------------------------------------------------------------------
  // Theme Handling
  // -------------------------------------------------------------------------

  function applyTheme(theme) {
    const normalized = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", normalized);
    savePrefs({ theme: normalized });

    const moon = document.getElementById("theme-icon-moon");
    const sun = document.getElementById("theme-icon-sun");
    if (moon && sun) {
      moon.classList.toggle("hidden", normalized === "dark");
      sun.classList.toggle("hidden", normalized !== "dark");
    }

    const prefTheme = document.getElementById("pref-theme");
    if (prefTheme) prefTheme.value = normalized;
  }

  // -------------------------------------------------------------------------
  // Navigation & Responsive Sidebar Drawer
  // -------------------------------------------------------------------------

  function closeMobileSidebar() {
    const sidebar = document.getElementById("sidebar");
    const backdrop = document.getElementById("sidebar-backdrop");
    if (sidebar) sidebar.classList.remove("open");
    if (backdrop) backdrop.classList.remove("visible");
  }

  function openMobileSidebar() {
    const sidebar = document.getElementById("sidebar");
    const backdrop = document.getElementById("sidebar-backdrop");
    if (sidebar) sidebar.classList.add("open");
    if (backdrop) backdrop.classList.add("visible");
  }

  function navigateTo(viewName, { updateHash = true } = {}) {
    const validView = VIEW_TITLES[viewName] ? viewName : "dashboard";
    state.currentView = validView;

    document.querySelectorAll(".view-section").forEach((sec) => {
      sec.classList.toggle("active", sec.id === `view-${validView}`);
    });

    document.querySelectorAll(".nav-item[data-nav]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-nav") === validView);
    });

    const titleEl = document.getElementById("topbar-page-title");
    if (titleEl) titleEl.textContent = VIEW_TITLES[validView];

    if (updateHash && window.location.hash !== `#${validView}`) {
      window.history.replaceState(null, "", `#${validView}`);
    }

    closeMobileSidebar();

    if (validView === "dashboard") {
      loadDashboard();
    } else if (validView === "history" && window.HistoryModule) {
      window.HistoryModule.loadHistory();
    } else if (validView === "image" && window.ImageGeneratorModule) {
      window.ImageGeneratorModule.loadRecentImages();
    } else if (validView === "settings") {
      loadSystemStatus();
    }
  }

  // -------------------------------------------------------------------------
  // System Health & Provider Status
  // -------------------------------------------------------------------------

  async function loadSystemStatus({ announceLatency = false } = {}) {
    const start = performance.now();
    const healthDot = document.getElementById("topbar-health-dot");
    const healthText = document.getElementById("topbar-health-text");
    const sidebarText = document.getElementById("sidebar-text-status");
    const sidebarImage = document.getElementById("sidebar-image-status");

    try {
      const status = await apiRequest("/api/settings/status");
      const elapsedMs = Math.round(performance.now() - start);
      state.systemStatus = status;

      if (healthDot && healthText) {
        healthDot.className = `status-dot ${status.database_connected ? "ok" : "error"}`;
        healthText.textContent = status.database_connected ? "Online" : "DB Error";
      }

      if (sidebarText) {
        const ok = status.text_provider.configured;
        sidebarText.innerHTML = `<span class="status-dot ${ok ? "ok" : "warn"}"></span> ${
          ok ? escapeHtml(status.text_provider.provider) : "Key needed"
        }`;
      }

      if (sidebarImage) {
        const ok = status.image_provider.configured;
        sidebarImage.innerHTML = `<span class="status-dot ${ok ? "ok" : "warn"}"></span> ${
          ok ? escapeHtml(status.image_provider.provider) : "Key needed"
        }`;
      }

      // Toggle configuration reminder banners on Text & Image generators
      const textBanner = document.getElementById("text-config-banner");
      const textBannerMsg = document.getElementById("text-config-banner-msg");
      if (textBanner && textBannerMsg) {
        textBanner.classList.toggle("hidden", status.text_provider.configured);
        textBannerMsg.innerHTML = `Set <code>${escapeHtml(
          status.text_provider.env_var_hint
        )}</code> in <code>.env</code> and restart.`;
      }

      const imageBanner = document.getElementById("image-config-banner");
      const imageBannerMsg = document.getElementById("image-config-banner-msg");
      if (imageBanner && imageBannerMsg) {
        imageBanner.classList.toggle("hidden", status.image_provider.configured);
        imageBannerMsg.innerHTML = `Set <code>${escapeHtml(
          status.image_provider.env_var_hint
        )}</code> in <code>.env</code> and restart.`;
      }

      // Populate Settings status panel
      const setText = (id, html) => {
        const el = document.getElementById(id);
        if (el) el.innerHTML = html;
      };

      setText(
        "cfg-db-status",
        status.database_connected
          ? '<span class="badge badge-ok">Connected</span>'
          : '<span class="badge badge-warn">Unavailable</span>'
      );
      setText("cfg-text-provider", escapeHtml(status.text_provider.provider));
      setText("cfg-text-model", escapeHtml(status.text_provider.model));
      setText(
        "cfg-text-key",
        status.text_provider.configured
          ? '<span class="badge badge-ok">Configured</span>'
          : `<span class="badge badge-warn">Missing ${escapeHtml(status.text_provider.env_var_hint)}</span>`
      );
      setText("cfg-image-provider", escapeHtml(status.image_provider.provider));
      setText("cfg-image-model", escapeHtml(status.image_provider.model));
      setText(
        "cfg-image-key",
        status.image_provider.provider === "pollinations"
          ? '<span class="badge badge-ok">Free (No Key)</span>'
          : status.image_provider.configured
          ? '<span class="badge badge-ok">Configured</span>'
          : `<span class="badge badge-warn">Missing ${escapeHtml(status.image_provider.env_var_hint)}</span>`
      );
      const providers = status.configured_providers || {};
      setText(
        "cfg-gemini-ready",
        providers.gemini
          ? `<span class="badge badge-ok">Configured</span> <span style="margin-left:6px;color:var(--text-muted);">${escapeHtml(status.gemini_text_model || "")}</span>`
          : '<span class="badge badge-warn">Missing GEMINI_API_KEY</span>'
      );
      setText(
        "cfg-openrouter-ready",
        providers.openrouter
          ? `<span class="badge badge-ok">Configured</span> <span style="margin-left:6px;color:var(--text-muted);">${escapeHtml(status.openrouter_model || "openrouter/free")}</span>`
          : '<span class="badge badge-warn">Missing OPENROUTER_API_KEY</span>'
      );
      setText("cfg-timeout", `${status.request_timeout_seconds}s`);

      if (announceLatency) {
        showToast(`Backend healthy (${elapsedMs} ms)`);
      }
    } catch (err) {
      if (healthDot && healthText) {
        healthDot.className = "status-dot error";
        healthText.textContent = "Backend Offline";
      }
      if (announceLatency) {
        showToast(err.message);
      }
    }
  }

  // -------------------------------------------------------------------------
  // Dashboard Module
  // -------------------------------------------------------------------------

  function renderQuickExamples() {
    const grid = document.getElementById("quick-examples-grid");
    if (!grid) return;

    grid.innerHTML = QUICK_EXAMPLES.map(
      (ex, idx) => `
      <button class="example-card" type="button" data-example-index="${idx}">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
          <span class="example-card-title">${escapeHtml(ex.title)}</span>
          <span class="badge ${ex.type === "text" ? "badge-text" : "badge-image"}">
            ${ex.type === "text" ? "Text" : "Image"}
          </span>
        </div>
        <div class="example-card-prompt">${escapeHtml(ex.prompt)}</div>
      </button>
    `
    ).join("");

    grid.querySelectorAll(".example-card").forEach((card) => {
      card.addEventListener("click", () => {
        const idx = Number(card.getAttribute("data-example-index"));
        const example = QUICK_EXAMPLES[idx];
        if (!example) return;
        if (example.type === "text" && window.TextGeneratorModule) {
          window.TextGeneratorModule.prefill(example);
          navigateTo("text");
        } else if (example.type === "image" && window.ImageGeneratorModule) {
          window.ImageGeneratorModule.prefill(example);
          navigateTo("image");
        }
      });
    });
  }

  async function loadDashboard() {
    try {
      const stats = await apiRequest("/api/dashboard/stats");

      const setNum = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.textContent = String(val);
      };

      setNum("stat-total", stats.total_generations);
      setNum("stat-text", stats.total_text_generations);
      setNum("stat-image", stats.total_image_generations);
      setNum("stat-text-pct", `${stats.text_percentage}%`);
      setNum("stat-image-pct", `${stats.image_percentage}%`);

      const barText = document.getElementById("split-bar-text");
      const barImage = document.getElementById("split-bar-image");
      const summaryLabel = document.getElementById("chart-summary-label");
      if (barText && barImage) {
        barText.style.width = `${stats.text_percentage}%`;
        barImage.style.width = `${stats.image_percentage}%`;
      }
      if (summaryLabel) {
        summaryLabel.textContent =
          stats.total_generations > 0
            ? `${stats.text_percentage}% text · ${stats.image_percentage}% image`
            : "No generations yet";
      }

      renderActivityChart(stats.daily_activity || []);
      renderRecentList(stats.recent_generations || []);
    } catch (_err) {
      // Keep dashboard graceful if backend temporarily offline
    }
  }

  function renderActivityChart(points) {
    const container = document.getElementById("dashboard-activity-chart");
    if (!container) return;

    const maxTotal = Math.max(1, ...points.map((p) => p.total));
    container.innerHTML = points
      .map((point) => {
        const textHeight = point.text_count > 0 ? Math.max(8, Math.round((point.text_count / maxTotal) * 100)) : 0;
        const imageHeight = point.image_count > 0 ? Math.max(8, Math.round((point.image_count / maxTotal) * 100)) : 0;
        const barsHtml =
          point.total === 0
            ? '<div class="bar-segment empty"></div>'
            : `${
                imageHeight > 0
                  ? `<div class="bar-segment image" style="height:${imageHeight}%" title="${point.image_count} image(s)"></div>`
                  : ""
              }${
                textHeight > 0
                  ? `<div class="bar-segment text" style="height:${textHeight}%" title="${point.text_count} text"></div>`
                  : ""
              }`;

        return `
          <div class="chart-col" title="${escapeHtml(point.label)}: ${point.text_count} text, ${point.image_count} image">
            <span class="chart-count">${point.total}</span>
            <div class="chart-bars">${barsHtml}</div>
            <span class="chart-day-label">${escapeHtml(point.label)}</span>
          </div>
        `;
      })
      .join("");
  }

  function renderRecentList(items) {
    const list = document.getElementById("dashboard-recent-list");
    if (!list) return;

    if (!items.length) {
      list.innerHTML = `
        <div class="empty-state compact-empty">
          <p>No recent generations</p>
        </div>
      `;
      return;
    }

    list.innerHTML = items
      .map(
        (item) => `
      <div class="recent-item" data-open-id="${item.id}" role="button" tabindex="0">
        <div class="recent-item-main">
          <div class="recent-item-prompt">${escapeHtml(item.prompt)}</div>
          <div class="recent-item-meta">
            <span>${escapeHtml(item.model_name)}</span>
            <span>·</span>
            <span>${escapeHtml(formatDate(item.created_at))}</span>
          </div>
        </div>
        <span class="badge ${item.generation_type === "text" ? "badge-text" : "badge-image"}">
          ${item.generation_type === "text" ? "Text" : "Image"}
        </span>
      </div>
    `
      )
      .join("");

    list.querySelectorAll(".recent-item").forEach((row) => {
      const open = () => {
        const id = Number(row.getAttribute("data-open-id"));
        if (id) openGenerationById(id);
      };
      row.addEventListener("click", open);
      row.addEventListener("keydown", (evt) => {
        if (evt.key === "Enter" || evt.key === " ") {
          evt.preventDefault();
          open();
        }
      });
    });
  }

  // -------------------------------------------------------------------------
  // Generation Detail Modal
  // -------------------------------------------------------------------------

  async function openGenerationById(id) {
    try {
      const item = await apiRequest(`/api/history/${id}`);
      openGenerationModal(item);
    } catch (err) {
      showToast(err.message);
    }
  }

  function openGenerationModal(item) {
    const modal = document.getElementById("detail-modal");
    const title = document.getElementById("detail-modal-title");
    const meta = document.getElementById("detail-modal-meta");
    const body = document.getElementById("detail-modal-body");
    const footer = document.getElementById("detail-modal-footer");
    if (!modal || !title || !meta || !body || !footer) return;

    const isImage = item.generation_type === "image";
    title.textContent = isImage ? `Image Generation #${item.id}` : `Text Generation #${item.id}`;
    meta.textContent = `${item.provider} · ${item.model_name} · ${formatDate(item.created_at)}`;

    const paramsEntries = Object.entries(item.parameters || {});
    const paramsHtml = paramsEntries.length
      ? `<div class="output-meta-strip">${paramsEntries
          .map(([k, v]) => `<span class="badge badge-neutral">${escapeHtml(k)}: ${escapeHtml(v)}</span>`)
          .join("")}</div>`
      : "";

    let contentHtml = "";
    const resolvedImg = isImage ? resolveImageSrc(item) : "";
    if (isImage && resolvedImg) {
      contentHtml = `
        <img class="modal-image-preview" src="${escapeHtml(resolvedImg)}" alt="${escapeHtml(item.prompt)}" />
        ${
          item.content
            ? `<div><div class="form-label" style="margin-bottom:4px;">Model Revised Prompt</div><p style="color:var(--text-secondary);font-size:13px;">${escapeHtml(item.content)}</p></div>`
            : ""
        }
      `;
    } else {
      contentHtml = `
        <div>
          <div class="form-label" style="margin-bottom:6px;">Generated Output</div>
          <div class="card" style="padding:14px;background:var(--bg-subtle);border-radius:var(--radius-md);">
            <div class="text-result-content">${escapeHtml(item.content || "")}</div>
          </div>
        </div>
      `;
    }

    body.innerHTML = `
      <div>
        <div class="form-label" style="margin-bottom:4px;">Prompt</div>
        <div style="font-weight:500;color:var(--text-primary);">${escapeHtml(item.prompt)}</div>
      </div>
      ${paramsHtml}
      ${contentHtml}
    `;

    footer.innerHTML = "";
    if (isImage && (resolvedImg || item.download_url)) {
      const dlBtn = document.createElement("button");
      dlBtn.className = "btn btn-primary";
      dlBtn.type = "button";
      dlBtn.textContent = "Download Image";
      dlBtn.addEventListener("click", () => downloadImageItem(item));
      footer.appendChild(dlBtn);
    } else if (item.content) {
      const copyBtn = document.createElement("button");
      copyBtn.className = "btn btn-primary";
      copyBtn.type = "button";
      copyBtn.textContent = "Copy Text";
      copyBtn.addEventListener("click", () => copyText(item.content));
      footer.appendChild(copyBtn);
    }

    const closeBtn = document.createElement("button");
    closeBtn.className = "btn btn-secondary";
    closeBtn.type = "button";
    closeBtn.textContent = "Close";
    closeBtn.addEventListener("click", closeDetailModal);
    footer.appendChild(closeBtn);

    modal.classList.remove("hidden");
  }

  function closeDetailModal() {
    const modal = document.getElementById("detail-modal");
    if (modal) modal.classList.add("hidden");
  }

  // -------------------------------------------------------------------------
  // Workspace Preferences Form
  // -------------------------------------------------------------------------

  function applyPrefsToForms() {
    const prefTheme = document.getElementById("pref-theme");
    const prefCat = document.getElementById("pref-default-category");
    const prefTone = document.getElementById("pref-default-tone");
    const prefAspect = document.getElementById("pref-default-aspect");

    if (prefTheme) prefTheme.value = state.prefs.theme;
    if (prefCat) prefCat.value = state.prefs.defaultCategory;
    if (prefTone) prefTone.value = state.prefs.defaultTone;
    if (prefAspect) prefAspect.value = state.prefs.defaultAspectRatio;

    const textCat = document.getElementById("text-category");
    const textTone = document.getElementById("text-tone");
    const imgAspect = document.getElementById("image-aspect-ratio");

    if (textCat) textCat.value = state.prefs.defaultCategory;
    if (textTone) textTone.value = state.prefs.defaultTone;
    if (imgAspect) imgAspect.value = state.prefs.defaultAspectRatio;
  }

  function initPreferencesForm() {
    const form = document.getElementById("workspace-prefs-form");
    const resetBtn = document.getElementById("prefs-reset-btn");
    const testBtn = document.getElementById("settings-test-connection-btn");

    if (form) {
      form.addEventListener("submit", (evt) => {
        evt.preventDefault();
        const theme = document.getElementById("pref-theme").value;
        const defaultCategory = document.getElementById("pref-default-category").value;
        const defaultTone = document.getElementById("pref-default-tone").value;
        const defaultAspectRatio = document.getElementById("pref-default-aspect").value;

        savePrefs({ theme, defaultCategory, defaultTone, defaultAspectRatio });
        applyTheme(theme);
        applyPrefsToForms();
        showToast("Workspace preferences saved");
      });
    }

    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        savePrefs(DEFAULT_PREFS);
        applyTheme(DEFAULT_PREFS.theme);
        applyPrefsToForms();
        showToast("Workspace preferences reset to defaults");
      });
    }

    if (testBtn) {
      testBtn.addEventListener("click", () => {
        loadSystemStatus({ announceLatency: true });
      });
    }
  }

  // -------------------------------------------------------------------------
  // Bootstrapping
  // -------------------------------------------------------------------------

  function initApp() {
    applyTheme(state.prefs.theme);
    applyPrefsToForms();
    renderQuickExamples();
    initPreferencesForm();

    // Navigation bindings
    document.querySelectorAll("[data-nav]").forEach((el) => {
      el.addEventListener("click", (evt) => {
        evt.preventDefault();
        const target = el.getAttribute("data-nav");
        if (target) navigateTo(target);
      });
    });

    const themeToggle = document.getElementById("theme-toggle-btn");
    if (themeToggle) {
      themeToggle.addEventListener("click", () => {
        const current = document.documentElement.getAttribute("data-theme");
        applyTheme(current === "dark" ? "light" : "dark");
      });
    }

    const topbarSettingsBtn = document.getElementById("topbar-settings-btn");
    if (topbarSettingsBtn) {
      topbarSettingsBtn.addEventListener("click", () => navigateTo("settings"));
    }

    const mobileMenuBtn = document.getElementById("mobile-menu-btn");
    const sidebarCloseBtn = document.getElementById("sidebar-close-btn");
    const backdrop = document.getElementById("sidebar-backdrop");
    if (mobileMenuBtn) mobileMenuBtn.addEventListener("click", openMobileSidebar);
    if (sidebarCloseBtn) sidebarCloseBtn.addEventListener("click", closeMobileSidebar);
    if (backdrop) backdrop.addEventListener("click", closeMobileSidebar);

    const refreshDashBtn = document.getElementById("dashboard-refresh-btn");
    if (refreshDashBtn) {
      refreshDashBtn.addEventListener("click", async () => {
        await loadDashboard();
        showToast("Dashboard refreshed");
      });
    }

    // Detail modal close bindings
    const detailClose = document.getElementById("detail-modal-close");
    const detailOverlay = document.getElementById("detail-modal");
    if (detailClose) detailClose.addEventListener("click", closeDetailModal);
    if (detailOverlay) {
      detailOverlay.addEventListener("click", (evt) => {
        if (evt.target === detailOverlay) closeDetailModal();
      });
    }

    document.addEventListener("keydown", (evt) => {
      if (evt.key === "Escape") {
        closeDetailModal();
        const confirmModal = document.getElementById("confirm-modal");
        if (confirmModal) confirmModal.classList.add("hidden");
      }
    });

    // Honor initial hash and live hash changes
    const resolveHashView = () => {
      const h = window.location.hash.replace(/^#/, "").trim();
      return VIEW_TITLES[h] ? h : "dashboard";
    };
    window.addEventListener("hashchange", () => {
      navigateTo(resolveHashView(), { updateHash: false });
    });
    navigateTo(resolveHashView(), { updateHash: false });
    loadSystemStatus();
  }

  window.StudioApp = {
    apiRequest,
    escapeHtml,
    formatDate,
    showToast,
    copyText,
    triggerDownload,
    cacheImageDataUrl,
    resolveImageSrc,
    downloadImageItem,
    navigateTo,
    loadDashboard,
    loadSystemStatus,
    openGenerationModal,
    openGenerationById,
    closeDetailModal,
  };

  document.addEventListener("DOMContentLoaded", initApp);
})();
