/**
 * Module Three: Persistent Generation History
 * Connects to GET /api/history, GET /api/history/{id}, DELETE /api/history/{id}, and DELETE /api/history.
 */

(function () {
  "use strict";

  let activeFilter = "all";
  let searchTerm = "";
  let searchDebounceTimer = null;

  function getElements() {
    return {
      list: document.getElementById("history-list"),
      searchInput: document.getElementById("history-search-input"),
      refreshBtn: document.getElementById("history-refresh-btn"),
      clearAllBtn: document.getElementById("history-clear-all-btn"),
      confirmModal: document.getElementById("confirm-modal"),
      confirmClose: document.getElementById("confirm-modal-close"),
      confirmCancel: document.getElementById("confirm-modal-cancel"),
      confirmAccept: document.getElementById("confirm-modal-confirm"),
    };
  }

  async function loadHistory() {
    const els = getElements();
    if (!els.list) return;

    const params = new URLSearchParams();
    if (activeFilter === "text" || activeFilter === "image") {
      params.set("type", activeFilter);
    }
    if (searchTerm.trim()) {
      params.set("search", searchTerm.trim());
    }
    params.set("limit", "100");

    try {
      const data = await window.StudioApp.apiRequest(`/api/history?${params.toString()}`);
      renderHistoryList(data.items || []);
    } catch (err) {
      els.list.innerHTML = `
        <div class="alert alert-error">
          <div>${window.StudioApp.escapeHtml(err.message || "Failed to load generation history.")}</div>
        </div>
      `;
    }
  }

  function renderHistoryList(items) {
    const els = getElements();
    if (!els.list) return;
    const esc = window.StudioApp.escapeHtml;

    if (!items.length) {
      els.list.innerHTML = `
        <div class="card">
          <div class="empty-state" style="min-height: 200px;">
            <h3>${searchTerm.trim() || activeFilter !== "all" ? "No matching records" : "No history yet"}</h3>
            <p>${
              searchTerm.trim() || activeFilter !== "all"
                ? "Try clearing filters or search."
                : "Generated text and images will appear here."
            }</p>
          </div>
        </div>
      `;
      return;
    }

    els.list.innerHTML = items
      .map((item) => {
        const isImage = item.generation_type === "image";
        const resolvedImg = isImage ? window.StudioApp.resolveImageSrc(item) : "";
        const thumbHtml =
          isImage && resolvedImg
            ? `<img class="history-thumb" src="${esc(resolvedImg)}" alt="${esc(item.prompt)}" data-action="open" data-id="${item.id}" loading="lazy" />`
            : "";

        const snippetHtml = isImage
          ? `<div class="history-card-snippet">${esc(
              item.parameters?.actual_dimensions
                ? `Image (${item.parameters.actual_dimensions}, ${item.parameters.aspect_ratio || "1:1"})`
                : "Generated AI Image"
            )}</div>`
          : `<div class="history-card-snippet">${esc(item.content || "")}</div>`;

        const actionPrimary = isImage
          ? `<button class="btn btn-secondary btn-sm" type="button" data-action="download" data-id="${item.id}" data-url="${esc(item.download_url || "")}">Download</button>`
          : `<button class="btn btn-secondary btn-sm" type="button" data-action="copy" data-id="${item.id}">Copy</button>`;

        return `
          <article class="history-card" data-record-id="${item.id}">
            ${thumbHtml}
            <div class="history-card-body">
              <div class="history-card-meta">
                <span class="badge ${isImage ? "badge-image" : "badge-text"}">${isImage ? "Image" : "Text"}</span>
                <span>${esc(item.provider)} · ${esc(item.model_name)}</span>
                <span>·</span>
                <span>${esc(window.StudioApp.formatDate(item.created_at))}</span>
              </div>
              <div class="history-card-prompt">${esc(item.prompt)}</div>
              ${snippetHtml}
            </div>
            <div class="history-card-actions">
              <button class="btn btn-secondary btn-sm" type="button" data-action="open" data-id="${item.id}">Open</button>
              ${actionPrimary}
              <button class="btn btn-danger btn-sm" type="button" data-action="delete" data-id="${item.id}">Delete</button>
            </div>
          </article>
        `;
      })
      .join("");

    // Map items by ID for quick copy/open
    const byId = new Map(items.map((item) => [item.id, item]));

    els.list.querySelectorAll("[data-action]").forEach((el) => {
      el.addEventListener("click", async () => {
        const action = el.getAttribute("data-action");
        const id = Number(el.getAttribute("data-id"));
        const record = byId.get(id);
        if (!record) return;

        if (action === "open") {
          window.StudioApp.openGenerationModal(record);
        } else if (action === "copy") {
          window.StudioApp.copyText(record.content || "");
        } else if (action === "download") {
          window.StudioApp.downloadImageItem(record);
        } else if (action === "delete") {
          await deleteSingleRecord(id);
        }
      });
    });
  }

  async function deleteSingleRecord(id) {
    try {
      await window.StudioApp.apiRequest(`/api/history/${id}`, { method: "DELETE" });
      window.StudioApp.showToast(`Deleted record #${id}`);
      await loadHistory();
      window.StudioApp.loadDashboard();
      if (window.ImageGeneratorModule) {
        window.ImageGeneratorModule.loadRecentImages();
      }
    } catch (err) {
      window.StudioApp.showToast(err.message || "Failed to delete record");
    }
  }

  async function clearAllHistory() {
    const els = getElements();
    try {
      const result = await window.StudioApp.apiRequest("/api/history", { method: "DELETE" });
      els.confirmModal?.classList.add("hidden");
      window.StudioApp.showToast(result.message || "All history cleared");
      await loadHistory();
      window.StudioApp.loadDashboard();
      if (window.ImageGeneratorModule) {
        window.ImageGeneratorModule.loadRecentImages();
      }
    } catch (err) {
      window.StudioApp.showToast(err.message || "Failed to clear history");
    }
  }

  function initHistoryModule() {
    const els = getElements();

    document.querySelectorAll(".filter-tab[data-history-filter]").forEach((tab) => {
      tab.addEventListener("click", () => {
        activeFilter = tab.getAttribute("data-history-filter") || "all";
        document.querySelectorAll(".filter-tab[data-history-filter]").forEach((t) => {
          t.classList.toggle("active", t === tab);
        });
        loadHistory();
      });
    });

    els.searchInput?.addEventListener("input", () => {
      searchTerm = els.searchInput.value;
      clearTimeout(searchDebounceTimer);
      searchDebounceTimer = setTimeout(loadHistory, 220);
    });

    els.refreshBtn?.addEventListener("click", async () => {
      await loadHistory();
      window.StudioApp.showToast("History refreshed");
    });

    els.clearAllBtn?.addEventListener("click", () => {
      els.confirmModal?.classList.remove("hidden");
    });

    const closeConfirm = () => els.confirmModal?.classList.add("hidden");
    els.confirmClose?.addEventListener("click", closeConfirm);
    els.confirmCancel?.addEventListener("click", closeConfirm);
    els.confirmModal?.addEventListener("click", (evt) => {
      if (evt.target === els.confirmModal) closeConfirm();
    });
    els.confirmAccept?.addEventListener("click", clearAllHistory);
  }

  window.HistoryModule = {
    loadHistory,
  };

  document.addEventListener("DOMContentLoaded", initHistoryModule);
})();
