/**
 * Module One: AI Text Generator
 * Connects to POST /api/text/generate and handles all controls, copy, clear, and regenerate.
 */

(function () {
  "use strict";

  let lastPayload = null;
  let lastGeneratedText = "";
  let isGenerating = false;

  function getElements() {
    return {
      form: document.getElementById("text-generate-form"),
      category: document.getElementById("text-category"),
      tone: document.getElementById("text-tone"),
      language: document.getElementById("text-language"),
      temperature: document.getElementById("text-temperature"),
      temperatureVal: document.getElementById("text-temperature-val"),
      maxTokens: document.getElementById("text-max-tokens"),
      maxTokensVal: document.getElementById("text-max-tokens-val"),
      prompt: document.getElementById("text-prompt"),
      charCount: document.getElementById("text-char-count"),
      generateBtn: document.getElementById("text-generate-btn"),
      clearBtn: document.getElementById("text-clear-btn"),
      copyBtn: document.getElementById("text-copy-btn"),
      regenerateBtn: document.getElementById("text-regenerate-btn"),
      outputMeta: document.getElementById("text-output-meta"),
      errorBanner: document.getElementById("text-error-banner"),
      errorMessage: document.getElementById("text-error-message"),
      emptyState: document.getElementById("text-empty-state"),
      loadingState: document.getElementById("text-loading-state"),
      resultContent: document.getElementById("text-result-content"),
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
      els.generateBtn.textContent = loading ? "Generating…" : "Generate";
    }
    if (els.regenerateBtn) els.regenerateBtn.disabled = loading || !lastPayload;
    if (els.copyBtn) els.copyBtn.disabled = loading || !lastGeneratedText;
    if (els.loadingState) els.loadingState.classList.toggle("hidden", !loading);
    if (loading) {
      if (els.emptyState) els.emptyState.classList.add("hidden");
      if (els.resultContent) els.resultContent.classList.add("hidden");
    }
  }

  function readPayload() {
    const els = getElements();
    return {
      prompt: (els.prompt?.value || "").trim(),
      category: els.category?.value || "General AI Assistant",
      tone: els.tone?.value || "Professional",
      language: els.language?.value || "English",
      temperature: Number(els.temperature?.value ?? 0.7),
      max_tokens: Number(els.maxTokens?.value ?? 1024),
    };
  }

  async function runGeneration(payload) {
    if (isGenerating) return;
    const els = getElements();
    if (!payload.prompt) {
      showError("Please enter a prompt before generating text.");
      els.prompt?.focus();
      return;
    }

    clearError();
    lastPayload = { ...payload };
    setLoading(true);
    if (els.outputMeta) {
      els.outputMeta.textContent = `Generating ${payload.category} (${payload.tone}, ${payload.language})…`;
    }

    try {
      const response = await window.StudioApp.apiRequest("/api/text/generate", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      const record = response.generation;
      lastGeneratedText = record.content || "";

      if (els.resultContent) {
        els.resultContent.textContent = lastGeneratedText;
        els.resultContent.classList.remove("hidden");
      }
      if (els.emptyState) els.emptyState.classList.add("hidden");
      if (els.outputMeta) {
        const esc = window.StudioApp.escapeHtml;
        els.outputMeta.innerHTML = `
          <span class="badge badge-text">${esc(payload.category)}</span>
          <span class="badge badge-neutral">${esc(record.model_name)}</span>
          <span>${esc(payload.tone)} · ${esc(payload.language)} · ${esc(
          window.StudioApp.formatDate(record.created_at)
        )}</span>
        `;
      }

      window.StudioApp.showToast("Text generated and saved to history");
      window.StudioApp.loadDashboard();
    } catch (err) {
      showError(err.message || "Text generation failed.");
      if (els.outputMeta) els.outputMeta.textContent = "Generation failed";
      if (!lastGeneratedText && els.emptyState) {
        els.emptyState.classList.remove("hidden");
      } else if (lastGeneratedText && els.resultContent) {
        els.resultContent.classList.remove("hidden");
      }
    } finally {
      setLoading(false);
    }
  }

  function clearWorkspace() {
    const els = getElements();
    clearError();
    lastPayload = null;
    lastGeneratedText = "";
    if (els.prompt) els.prompt.value = "";
    updateCharCount();
    if (els.resultContent) {
      els.resultContent.textContent = "";
      els.resultContent.classList.add("hidden");
    }
    if (els.emptyState) els.emptyState.classList.remove("hidden");
    if (els.outputMeta) els.outputMeta.textContent = "Ready";
    if (els.copyBtn) els.copyBtn.disabled = true;
    if (els.regenerateBtn) els.regenerateBtn.disabled = true;
    els.prompt?.focus();
  }

  function prefill(example) {
    const els = getElements();
    if (example.category && els.category) els.category.value = example.category;
    if (example.tone && els.tone) els.tone.value = example.tone;
    if (example.prompt && els.prompt) {
      els.prompt.value = example.prompt;
      updateCharCount();
    }
    clearError();
  }

  function initTextModule() {
    const els = getElements();
    if (!els.form) return;

    els.temperature?.addEventListener("input", () => {
      if (els.temperatureVal) els.temperatureVal.textContent = Number(els.temperature.value).toFixed(1);
    });

    els.maxTokens?.addEventListener("input", () => {
      if (els.maxTokensVal) els.maxTokensVal.textContent = els.maxTokens.value;
    });

    els.prompt?.addEventListener("input", updateCharCount);
    els.prompt?.addEventListener("keydown", (evt) => {
      if ((evt.ctrlKey || evt.metaKey) && evt.key === "Enter") {
        evt.preventDefault();
        runGeneration(readPayload());
      }
    });

    els.form.addEventListener("submit", (evt) => {
      evt.preventDefault();
      runGeneration(readPayload());
    });

    els.clearBtn?.addEventListener("click", clearWorkspace);

    els.copyBtn?.addEventListener("click", () => {
      if (lastGeneratedText) window.StudioApp.copyText(lastGeneratedText);
    });

    els.regenerateBtn?.addEventListener("click", () => {
      if (lastPayload) {
        runGeneration(lastPayload);
      }
    });

    updateCharCount();
  }

  window.TextGeneratorModule = {
    prefill,
  };

  document.addEventListener("DOMContentLoaded", initTextModule);
})();
