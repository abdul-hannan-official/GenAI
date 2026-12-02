/**
 * Module Two: AI Image Generator
 * Connects to POST /api/image/generate and manages previews, downloads, regeneration, and image history.
 */

(function () {
  "use strict";

  const ASPECT_DEFAULT_DIM = {
    "1:1": "1024x1024",
    "16:9": "1280x720",
    "9:16": "720x1280",
    "4:3": "1024x768",
    "3:4": "1024x1792",
  };

  let lastPayload = null;
  let lastImages = [];
  let isGenerating = false;

  function getElements() {
    return {
      form: document.getElementById("image-generate-form"),
      prompt: document.getElementById("image-prompt"),
      charCount: document.getElementById("image-char-count"),
      aspectRatio: document.getElementById("image-aspect-ratio"),
      dimensions: document.getElementById("image-dimensions"),
      quality: document.getElementById("image-quality"),
      count: document.getElementById("image-count"),
      generateBtn: document.getElementById("image-generate-btn"),
      clearBtn: document.getElementById("image-clear-btn"),
      downloadPrimaryBtn: document.getElementById("image-download-primary-btn"),
      regenerateBtn: document.getElementById("image-regenerate-btn"),
      outputMeta: document.getElementById("image-output-meta"),
      errorBanner: document.getElementById("image-error-banner"),
      errorMessage: document.getElementById("image-error-message"),
      emptyState: document.getElementById("image-empty-state"),
      loadingState: document.getElementById("image-loading-state"),
      resultsGrid: document.getElementById("image-results-grid"),
      recentGallery: document.getElementById("image-recent-gallery"),
    };
  }

  function updateCharCount() {
    const els = getElements();
    if (!els.prompt || !els.charCount) return;
    const len = els.prompt.value.length;
    els.charCount.textContent = `${len.toLocaleString()} chars`;
  }

  function showError(message) {
    const els = getElements();
    if (!els.errorBanner || !els.errorMessage) return;
    els.errorMessage.textContent = message;
    els.errorBanner.classList.remove("hidden");
  }

  function clearError() {
    const els = getElements();
    if (els.errorBanner) els.errorBanner.classList.add("hidden");
  }

  function setLoading(loading) {
    isGenerating = loading;
    const els = getElements();
    if (els.generateBtn) {
      els.generateBtn.disabled = loading;
      els.generateBtn.textContent = loading ? "Rendering…" : "Generate";
    }
    if (els.regenerateBtn) els.regenerateBtn.disabled = loading || !lastPayload;
    if (els.downloadPrimaryBtn) els.downloadPrimaryBtn.disabled = loading || lastImages.length === 0;
    if (els.loadingState) els.loadingState.classList.toggle("hidden", !loading);
    if (loading) {
      if (els.emptyState) els.emptyState.classList.add("hidden");
      if (els.resultsGrid) els.resultsGrid.classList.add("hidden");
    }
  }

  function readPayload() {
    const els = getElements();
    return {
      prompt: (els.prompt?.value || "").trim(),
      aspect_ratio: els.aspectRatio?.value || "1:1",
      dimensions: els.dimensions?.value || "1024x1024",
      quality: els.quality?.value || "standard",
      num_images: Number(els.count?.value || 1),
    };
  }

  function renderGeneratedImages(items) {
    const els = getElements();
    if (!els.resultsGrid) return;
    const esc = window.StudioApp.escapeHtml;

    els.resultsGrid.innerHTML = items
      .map(
        (item, idx) => {
          const src = window.StudioApp.resolveImageSrc(item);
          return `
      <div class="image-result-card">
        <img
          src="${esc(src)}"
          alt="${esc(item.prompt)}"
          data-inspect-idx="${idx}"
          loading="lazy"
        />
        <div class="image-result-footer">
          <span class="card-subtitle">${esc(item.parameters?.actual_dimensions || item.parameters?.requested_dimensions || "PNG")}</span>
          <button
            class="btn btn-secondary btn-sm"
            type="button"
            data-download-idx="${idx}"
          >Download</button>
        </div>
      </div>
    `;
        }
      )
      .join("");

    els.resultsGrid.querySelectorAll("[data-inspect-idx]").forEach((img) => {
      img.addEventListener("click", () => {
        const idx = Number(img.getAttribute("data-inspect-idx"));
        if (items[idx]) window.StudioApp.openGenerationModal(items[idx]);
      });
    });

    els.resultsGrid.querySelectorAll("[data-download-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.getAttribute("data-download-idx"));
        const item = items[idx];
        if (item) {
          window.StudioApp.downloadImageItem(item);
        }
      });
    });

    els.resultsGrid.classList.remove("hidden");
    if (els.emptyState) els.emptyState.classList.add("hidden");
  }

  async function runImageGeneration(payload) {
    if (isGenerating) return;
    const els = getElements();

    if (!payload.prompt || payload.prompt.length < 3) {
      showError("Please enter a descriptive image prompt (at least 3 characters).");
      els.prompt?.focus();
      return;
    }

    clearError();
    lastPayload = { ...payload };
    setLoading(true);
    if (els.outputMeta) {
      els.outputMeta.textContent = `Requesting ${payload.num_images} image(s) (${payload.aspect_ratio}, ${payload.quality})…`;
    }

    try {
      const response = await window.StudioApp.apiRequest("/api/image/generate", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      const items = response.generations || [];
      if (!items.length) {
        throw new Error("The backend did not return any generated images.");
      }

      lastImages = items;
      renderGeneratedImages(items);

      const first = items[0];
      if (els.outputMeta) {
        const esc = window.StudioApp.escapeHtml;
        els.outputMeta.innerHTML = `
          <span class="badge badge-image">${items.length} image${items.length === 1 ? "" : "s"}</span>
          <span class="badge badge-neutral">${esc(first.model_name)}</span>
          <span>${esc(payload.aspect_ratio)} · ${esc(payload.quality.toUpperCase())} · ${esc(
          window.StudioApp.formatDate(first.created_at)
        )}</span>
        `;
      }

      window.StudioApp.showToast(`Generated ${items.length} image(s) and saved to history`);
      window.StudioApp.loadDashboard();
      loadRecentImages();
    } catch (err) {
      showError(err.message || "Image generation failed.");
      if (els.outputMeta) els.outputMeta.textContent = "Image generation unavailable";
      if (!lastImages.length && els.emptyState) {
        els.emptyState.classList.remove("hidden");
      } else if (lastImages.length && els.resultsGrid) {
        els.resultsGrid.classList.remove("hidden");
      }
    } finally {
      setLoading(false);
    }
  }

  async function loadRecentImages() {
    const els = getElements();
    if (!els.recentGallery) return;

    try {
      const data = await window.StudioApp.apiRequest("/api/history?type=image&limit=6");
      const items = data.items || [];
      if (!items.length) {
        els.recentGallery.innerHTML =
          '<p class="card-subtitle" style="grid-column: 1 / -1;">No generated images saved yet.</p>';
        return;
      }

      const esc = window.StudioApp.escapeHtml;
      els.recentGallery.innerHTML = items
        .map(
          (item) => {
            const src = window.StudioApp.resolveImageSrc(item);
            return `
        <div class="mini-gallery-item" data-image-history-id="${item.id}" role="button" tabindex="0">
          <img src="${esc(src)}" alt="${esc(item.prompt)}" loading="lazy" />
          <div class="mini-gallery-caption" title="${esc(item.prompt)}">${esc(item.prompt)}</div>
        </div>
      `;
          }
        )
        .join("");

      els.recentGallery.querySelectorAll(".mini-gallery-item").forEach((card) => {
        const open = () => {
          const id = Number(card.getAttribute("data-image-history-id"));
          if (id) window.StudioApp.openGenerationById(id);
        };
        card.addEventListener("click", open);
        card.addEventListener("keydown", (evt) => {
          if (evt.key === "Enter" || evt.key === " ") {
            evt.preventDefault();
            open();
          }
        });
      });
    } catch (_err) {
      // Ignore if backend unreachable
    }
  }

  function clearWorkspace() {
    const els = getElements();
    clearError();
    lastPayload = null;
    lastImages = [];
    if (els.prompt) els.prompt.value = "";
    updateCharCount();
    if (els.resultsGrid) {
      els.resultsGrid.innerHTML = "";
      els.resultsGrid.classList.add("hidden");
    }
    if (els.emptyState) els.emptyState.classList.remove("hidden");
    if (els.outputMeta) els.outputMeta.textContent = "Ready";
    if (els.downloadPrimaryBtn) els.downloadPrimaryBtn.disabled = true;
    if (els.regenerateBtn) els.regenerateBtn.disabled = true;
    els.prompt?.focus();
  }

  function prefill(example) {
    const els = getElements();
    if (example.aspect_ratio && els.aspectRatio) els.aspectRatio.value = example.aspect_ratio;
    if (example.dimensions && els.dimensions) els.dimensions.value = example.dimensions;
    if (example.prompt && els.prompt) {
      els.prompt.value = example.prompt;
      updateCharCount();
    }
    clearError();
  }

  function initImageModule() {
    const els = getElements();
    if (!els.form) return;

    els.aspectRatio?.addEventListener("change", () => {
      const mapped = ASPECT_DEFAULT_DIM[els.aspectRatio.value];
      if (mapped && els.dimensions) {
        els.dimensions.value = mapped;
      }
    });

    els.prompt?.addEventListener("input", updateCharCount);
    els.prompt?.addEventListener("keydown", (evt) => {
      if ((evt.ctrlKey || evt.metaKey) && evt.key === "Enter") {
        evt.preventDefault();
        runImageGeneration(readPayload());
      }
    });

    els.form.addEventListener("submit", (evt) => {
      evt.preventDefault();
      runImageGeneration(readPayload());
    });

    els.clearBtn?.addEventListener("click", clearWorkspace);

    els.downloadPrimaryBtn?.addEventListener("click", () => {
      if (lastImages.length > 0) {
        window.StudioApp.downloadImageItem(lastImages[0]);
      }
    });

    els.regenerateBtn?.addEventListener("click", () => {
      if (lastPayload) {
        runImageGeneration(lastPayload);
      }
    });

    updateCharCount();
    loadRecentImages();
  }

  window.ImageGeneratorModule = {
    prefill,
    loadRecentImages,
  };

  document.addEventListener("DOMContentLoaded", initImageModule);
})();
