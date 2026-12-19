/* broll-factory UI helpers v0.7 — runtime compartilhado (DOM seguro, offline). */
(function () {
  "use strict";

  function $(id) { return document.getElementById(id); }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (typeof text === "string" && text.length > 0) { node.textContent = text; }
    return node;
  }

  function getToken() {
    try { return localStorage.getItem("broll_api_token") || ""; } catch (e) { return ""; }
  }

  function mediaUrl(kind, assetId, extraParams) {
    var base = "/" + kind + "/" + assetId;
    var params = new URLSearchParams();
    var token = getToken();
    if (token) { params.set("token", token); }
    if (extraParams && typeof extraParams === "object") {
      Object.keys(extraParams).forEach(function (key) {
        var value = extraParams[key];
        if (value !== undefined && value !== null) { params.set(key, String(value)); }
      });
    }
    var query = params.toString();
    return query ? base + "?" + query : base;
  }

  function parseTags(text) {
    return String(text || "")
      .split(/[\s,]+/)
      .map(function (part) { return part.trim(); })
      .filter(function (part) { return part.length > 0; });
  }

  var ALLOWED_TAG_PREFIXES = [
    "ent", "tipo", "tema", "uso", "sfx", "music", "mood",
    "fmt", "orient", "src", "img", "vid"
  ];
  var TAG_PATTERN = /^(ent|tipo|tema|uso|sfx|music|mood|fmt|orient|src|img|vid):[a-z0-9]+(?:-[a-z0-9]+)*$/;

  function slugifyTag(value) {
    return String(value || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "");
  }

  function coerceTag(raw, defaultPrefix) {
    var text = String(raw || "").trim();
    if (!text) { return ""; }
    var sep = text.indexOf(":");
    var prefix = "";
    var remainder = text;
    if (sep !== -1) {
      prefix = slugifyTag(text.slice(0, sep));
      remainder = text.slice(sep + 1);
    }
    if (prefix && ALLOWED_TAG_PREFIXES.indexOf(prefix) !== -1) {
      var slug = slugifyTag(remainder);
      return slug ? prefix + ":" + slug : "";
    }
    var wholeSlug = slugifyTag(text);
    if (!wholeSlug) { return ""; }
    var fallback = slugifyTag(defaultPrefix || "tema");
    if (!fallback || ALLOWED_TAG_PREFIXES.indexOf(fallback) === -1) {
      fallback = "tema";
    }
    return fallback + ":" + wholeSlug;
  }

  function validateTags(tags) {
    var valid = [];
    var invalid = [];
    (tags || []).forEach(function (tag) {
      if (TAG_PATTERN.test(String(tag))) { valid.push(String(tag)); }
      else { invalid.push(String(tag)); }
    });
    return { valid: valid, invalid: invalid };
  }

  function formatApiError(status, rawText) {
    if (status === 401) {
      return "401: API Token inválido ou ausente — configure o token na aba Diagnóstico & Sistema.";
    }
    var text = String(rawText || "").trim();
    if (!text) { return "HTTP " + status; }
    try {
      var parsed = JSON.parse(text);
      if (parsed && typeof parsed.detail === "string" && parsed.detail.trim()) {
        return parsed.detail.trim().slice(0, 300);
      }
      if (parsed && Array.isArray(parsed.detail)) {
        var parts = parsed.detail.map(function (item) {
          if (item && typeof item === "object") {
            var loc = Array.isArray(item.loc)
              ? item.loc.filter(function (p) { return p !== "body"; }).join(".")
              : "";
            var msg = item.msg ? String(item.msg) : "inválido";
            return loc ? loc + ": " + msg : msg;
          }
          return String(item);
        });
        if (parts.length) { return parts.join("; ").slice(0, 300); }
      }
    } catch (e) { /* texto puro abaixo */ }
    return text.slice(0, 300);
  }

  var toastIcons = { info: "ℹ", success: "✓", warn: "⚠", error: "✗" };
  var legacyToastTimer = null;

  function toast(message, level) {
    var safeLevel = ["info", "success", "warn", "error"].indexOf(level) !== -1 ? level : "info";
    var text = String(message);
    var stack = $("toast-stack");
    if (stack) {
      var card = el("div", "toast-card " + safeLevel);
      card.appendChild(el("span", null, (toastIcons[safeLevel] || "ℹ") + " " + text));
      var closeBtn = el("button", null, "×");
      closeBtn.type = "button";
      closeBtn.setAttribute("aria-label", "Fechar aviso");
      var removeCard = function () { card.remove(); };
      closeBtn.addEventListener("click", removeCard);
      card.appendChild(closeBtn);
      stack.appendChild(card);
      setTimeout(removeCard, 6000);
    }
    var legacy = $("toast");
    if (legacy) {
      legacy.textContent = text;
      legacy.classList.add("show");
      if (legacyToastTimer) { clearTimeout(legacyToastTimer); }
      legacyToastTimer = setTimeout(function () { legacy.classList.remove("show"); }, 4200);
    }
  }

  async function apiFetch(path, options) {
    var opts = options || {};
    var headers = Object.assign({}, opts.headers || {});
    var token = getToken();
    if (token) { headers["X-API-Key"] = token; }
    opts.headers = headers;
    var response = await fetch(path, opts);
    if (!response.ok) {
      var detail = "";
      try { detail = await response.text(); } catch (e) { detail = ""; }
      throw new Error(formatApiError(response.status, detail));
    }
    return response;
  }

  async function withLoading(button, asyncFn, loadingLabel) {
    if (!button) { return asyncFn(); }
    if (button.disabled) { return undefined; }
    var originalText = button.textContent;
    button.disabled = true;
    button.classList.add("is-loading");
    if (typeof loadingLabel === "string" && loadingLabel) { button.textContent = loadingLabel; }
    try {
      return await asyncFn();
    } finally {
      button.disabled = false;
      button.classList.remove("is-loading");
      button.textContent = originalText;
    }
  }

  var confirmResolve = null;
  var confirmKeyHandler = null;

  function closeConfirm(result) {
    var modal = $("confirm-modal");
    if (modal) { modal.hidden = true; }
    if (confirmKeyHandler) {
      document.removeEventListener("keydown", confirmKeyHandler);
      confirmKeyHandler = null;
    }
    var resolve = confirmResolve;
    confirmResolve = null;
    if (resolve) { resolve(result); }
  }

  function confirmDialog(options) {
    var opts = options || {};
    return new Promise(function (resolve) {
      if (confirmResolve) { closeConfirm(false); }
      confirmResolve = resolve;
      var modal = $("confirm-modal");
      var titleEl = $("confirm-title");
      var messageEl = $("confirm-message");
      var yesBtn = $("confirm-yes-btn");
      var noBtn = $("confirm-no-btn");
      if (!modal || !yesBtn || !noBtn) { resolve(false); return; }
      if (titleEl) { titleEl.textContent = opts.title || "Confirmar"; }
      if (messageEl) { messageEl.textContent = opts.message || ""; }
      yesBtn.textContent = opts.confirmLabel || "Confirmar";
      yesBtn.className = opts.danger ? "danger" : "";
      yesBtn.onclick = function () { closeConfirm(true); };
      noBtn.onclick = function () { closeConfirm(false); };
      modal.onclick = function (event) {
        if (event.target === modal) { closeConfirm(false); }
      };
      confirmKeyHandler = function (event) {
        if (event.key === "Escape") { closeConfirm(false); }
      };
      document.addEventListener("keydown", confirmKeyHandler);
      modal.hidden = false;
      yesBtn.focus();
    });
  }

  /* ---------------- Lightbox de preview de vídeo ---------------- */

  function closeVideoModal() {
    var modal = $("video-preview-modal");
    var player = $("video-preview-player");
    if (!modal || modal.hidden) { return false; }
    if (player) {
      player.pause();
      player.removeAttribute("src");
      if (typeof player.load === "function") { player.load(); }
    }
    modal.hidden = true;
    return true;
  }

  function bindVideoModalAction(buttonId, handler) {
    var button = $(buttonId);
    if (!button) { return; }
    button.onclick = async function () {
      if (typeof handler !== "function") { return; }
      button.disabled = true;
      try {
        var result = await handler();
        if (result !== false) { closeVideoModal(); }
      } catch (e) {
        toast(e && e.message ? e.message : String(e), "error");
      } finally {
        button.disabled = false;
      }
    };
  }

  function openVideoModal(asset, handlers) {
    if (!asset) { return; }
    var opts = handlers || {};
    var modal = $("video-preview-modal");
    var player = $("video-preview-player");
    if (!modal || !player) { return; }
    player.controls = true;
    player.autoplay = true;
    player.muted = true;
    player.loop = true;
    player.playsInline = true;
    player.setAttribute("muted", "");
    player.setAttribute("playsinline", "");
    if (asset.thumb_path) { player.poster = mediaUrl("thumbs", asset.id); }
    player.src = mediaUrl("media", asset.id, { web_preview: "1" });
    var titleEl = $("video-preview-title");
    if (titleEl) {
      titleEl.textContent =
        "#" + asset.id + " " + (asset.title || asset.source_type || "vídeo");
    }
    var metaEl = $("video-preview-meta");
    if (metaEl) {
      var bits = [];
      if (asset.title) { bits.push(String(asset.title)); }
      if (asset.duration_sec) { bits.push(Number(asset.duration_sec).toFixed(1) + "s"); }
      if (asset.width && asset.height) { bits.push(asset.width + "x" + asset.height); }
      if (asset.source_url) { bits.push(String(asset.source_url)); }
      metaEl.textContent = bits.join(" · ");
    }
    var tagsEl = $("video-preview-tags");
    if (tagsEl) {
      tagsEl.replaceChildren();
      (asset.tags || []).forEach(function (tag) {
        tagsEl.appendChild(el("span", null, tag));
      });
    }
    var closeBtn = $("video-preview-close-btn");
    if (closeBtn) { closeBtn.onclick = function () { closeVideoModal(); }; }
    var closeBtn2 = $("video-preview-close-btn2");
    if (closeBtn2) { closeBtn2.onclick = function () { closeVideoModal(); }; }
    modal.onclick = function (event) {
      if (event.target === modal) { closeVideoModal(); }
    };
    bindVideoModalAction("video-preview-approve-btn", opts.onApprove);
    bindVideoModalAction("video-preview-reject-btn", function () {
      return typeof opts.onReject === "function" ? opts.onReject(false) : undefined;
    });
    bindVideoModalAction("video-preview-delete-btn", function () {
      return typeof opts.onReject === "function" ? opts.onReject(true) : undefined;
    });
    modal.hidden = false;
    var playPromise = player.play();
    if (playPromise && playPromise.catch) { playPromise.catch(function () {}); }
  }

  /* ---------------- JobsDock ---------------- */

  var activeJobs = new Map();

  function updateJobsBadge() {
    var badge = $("badge-jobs-count");
    if (badge) { badge.textContent = String(activeJobs.size); }
  }

  function formatJobSeconds(value) {
    if (value === null || value === undefined || value === "") { return ""; }
    return Math.round(Number(value)) + "s";
  }

  function truncateMiddle(text, maxLen) {
    var value = String(text || "");
    var limit = maxLen || 64;
    if (value.length <= limit) { return value; }
    var head = Math.ceil((limit - 1) / 2);
    var tail = Math.floor((limit - 1) / 2);
    return value.slice(0, head) + "…" + value.slice(value.length - tail);
  }

  function dockCardText(job) {
    var pct = Number(job.progress_pct || 0);
    var parts = [
      String(job.status || ""),
      (job.completed || 0) + "/" + (job.total || 0) + " (" + pct + "%)",
    ];
    if (job.current_stage) { parts.push(String(job.current_stage)); }
    var elapsed = formatJobSeconds(job.elapsed_sec);
    if (elapsed) { parts.push(elapsed); }
    var eta = formatJobSeconds(job.eta_sec);
    if (eta) { parts.push("ETA " + eta); }
    parts.push(
      "C " + (job.created_ids || []).length +
      " · R " + (job.reused_ids || []).length +
      " · E " + (job.errors || []).length
    );
    return parts.join(" · ");
  }

  var JOB_TERMINAL_STATUSES = ["completed", "failed", "cancelled"];

  var JobsDock = {
    track: function (jobId, label, inlineUi, onDone, onProgress) {
      var dock = $("jobs-dock");
      var card = el("div", "jobs-dock-card");
      var titleEl = el("div", null, String(label || "Job") + " · " + String(jobId).slice(0, 8));
      titleEl.style.fontWeight = "700";
      var statusEl = el("div", "muted", "queued");
      var itemEl = el("div", "muted progress-meta", "");
      var barWrap = el("div", "progress-wrap");
      var bar = el("div", "progress-bar");
      barWrap.appendChild(bar);
      var closeBtn = el("button", "secondary", "×");
      closeBtn.type = "button";
      closeBtn.setAttribute("aria-label", "Fechar card do job");
      closeBtn.addEventListener("click", function () { card.remove(); });
      var cancelBtn = el("button", "danger secondary job-cancel-btn", "Parar");
      cancelBtn.type = "button";
      cancelBtn.setAttribute("data-tooltip", "Cancela o job em andamento (cooperativo)");
      cancelBtn.addEventListener("click", async function () {
        cancelBtn.disabled = true;
        cancelBtn.textContent = "Cancelando...";
        try {
          await apiFetch("/api/jobs/" + encodeURIComponent(jobId) + "/cancel", { method: "POST" });
          cancelBtn.textContent = "Cancelado";
        } catch (e) {
          cancelBtn.disabled = false;
          cancelBtn.textContent = "Parar";
          toast(e.message, "error");
        }
      });
      card.appendChild(titleEl);
      card.appendChild(statusEl);
      card.appendChild(itemEl);
      card.appendChild(barWrap);
      card.appendChild(cancelBtn);
      card.appendChild(closeBtn);
      if (dock) { dock.appendChild(card); }

      var entry = { card: card };
      activeJobs.set(jobId, entry);
      updateJobsBadge();

      function updateInline(job) {
        if (!inlineUi) { return; }
        if (inlineUi.wrap) { inlineUi.wrap.style.display = "block"; }
        if (inlineUi.bar) { inlineUi.bar.style.width = Number(job.progress_pct || 0) + "%"; }
        if (inlineUi.label) {
          var itemText = job.current_item ? " · " + truncateMiddle(job.current_item, 64) : "";
          inlineUi.label.textContent =
            "Job " + String(job.job_id || jobId).slice(0, 8) + " · " + dockCardText(job) + itemText;
          inlineUi.label.title = String(job.current_item || "");
        }
        if (inlineUi.meta) {
          var bits = [];
          if (job.current_stage) { bits.push(String(job.current_stage)); }
          var elapsed = formatJobSeconds(job.elapsed_sec);
          if (elapsed) { bits.push("tempo " + elapsed); }
          var eta = formatJobSeconds(job.eta_sec);
          if (eta) { bits.push("ETA " + eta); }
          bits.push(
            "Criados " + (job.created_ids || []).length +
            " · Reutilizados " + (job.reused_ids || []).length +
            " · Erros " + (job.errors || []).length
          );
          inlineUi.meta.textContent = bits.join(" · ");
        }
      }

      function updateCard(job) {
        statusEl.textContent = dockCardText(job);
        statusEl.title = String(job.current_item || "");
        itemEl.textContent = job.current_item ? truncateMiddle(job.current_item, 56) : "";
        itemEl.title = String(job.current_item || "");
        bar.style.width = Number(job.progress_pct || 0) + "%";
        if (JOB_TERMINAL_STATUSES.indexOf(String(job.status || "")) !== -1) {
          cancelBtn.style.display = "none";
        }
        updateInline(job);
      }

      updateCard({ job_id: jobId, status: "queued", completed: 0, total: 0, progress_pct: 0 });

      var lastCreatedCount = 0;
      var lastReusedCount = 0;
      var timer = setInterval(async function () {
        try {
          var response = await apiFetch("/api/jobs/" + jobId);
          var current = await response.json();
          updateCard(current);
          var createdCount = (current.created_ids || []).length;
          var reusedCount = (current.reused_ids || []).length;
          if (createdCount > lastCreatedCount || reusedCount > lastReusedCount) {
            lastCreatedCount = createdCount;
            lastReusedCount = reusedCount;
            if (typeof onProgress === "function") {
              try {
                var progressResult = onProgress(current);
                if (progressResult && typeof progressResult.catch === "function") {
                  progressResult.catch(function (e) { toast(e.message, "error"); });
                }
              } catch (e) {
                toast(e && e.message ? e.message : String(e), "error");
              }
            }
          }
          if (JOB_TERMINAL_STATUSES.indexOf(String(current.status || "")) !== -1) {
            clearInterval(timer);
            activeJobs.delete(jobId);
            updateJobsBadge();
            card.classList.add(current.status);
            if (current.status === "cancelled") {
              statusEl.textContent = "cancelled · " + (current.completed || 0) + "/" + (current.total || 0);
            }
            if (current.status === "failed") {
              var errors = current.errors || [];
              var first = errors.length ? String(errors[0]) : "erro desconhecido";
              statusEl.textContent = "failed · " + errors.length + " erro(s): " + first;
              if (inlineUi && inlineUi.label) {
                inlineUi.label.textContent =
                  "Falhou (" + errors.length + " erro(s)): " + first;
              }
            }
            if (typeof onDone === "function") {
              var doneResult = onDone(current);
              if (doneResult && typeof doneResult.catch === "function") {
                doneResult.catch(function (e) { toast(e.message, "error"); });
              }
            }
          }
        } catch (e) {
          clearInterval(timer);
          activeJobs.delete(jobId);
          updateJobsBadge();
          card.classList.add("failed");
          statusEl.textContent = "erro no polling: " + e.message;
          toast("Erro no polling do job: " + e.message, "error");
          if (inlineUi && inlineUi.label) {
            inlineUi.label.textContent = "Erro no polling: " + e.message;
          }
        }
      }, 500);
      return timer;
    }
  };

  async function refreshBadges() {
    var dot = $("api-status-dot");
    try {
      var response = await apiFetch("/api/stats");
      var stats = await response.json();
      if (dot) { dot.classList.add("online"); dot.classList.remove("offline"); }
      var inboxBadge = $("badge-inbox-count");
      if (inboxBadge) {
        var inboxCount = stats && stats.by_status ? Number(stats.by_status.inbox || 0) : 0;
        inboxBadge.textContent = String(inboxCount);
      }
    } catch (e) {
      if (dot) { dot.classList.add("offline"); dot.classList.remove("online"); }
    }
    updateJobsBadge();
  }

  /* ---------------- Labels, Tags (chips) e imagens/B-roll (v0.12) ---------------- */

  var labelLibrary = [];
  var labelLibraryLoaded = false;
  var labelLibraryPromise = null;
  var labelPickers = [];

  function getLabels() {
    return labelLibrary.slice();
  }

  function refreshRegisteredLabelPickers() {
    labelPickers = labelPickers.filter(function (entry) {
      return entry && entry.node && entry.node.isConnected;
    });
    labelPickers.forEach(function (entry) {
      try { entry.update(labelLibrary); } catch (e) { /* picker desmontado */ }
    });
  }

  function loadLabels(force) {
    if (labelLibraryLoaded && !force) {
      return Promise.resolve(labelLibrary.slice());
    }
    if (labelLibraryPromise && !force) { return labelLibraryPromise; }
    labelLibraryPromise = apiFetch("/api/labels")
      .then(function (response) { return response.json(); })
      .then(function (data) {
        labelLibrary = Array.isArray(data) ? data : [];
        labelLibraryLoaded = true;
        labelLibraryPromise = null;
        refreshRegisteredLabelPickers();
        return labelLibrary.slice();
      })
      .catch(function (error) {
        labelLibraryPromise = null;
        throw error;
      });
    return labelLibraryPromise;
  }

  var tagLibraryByMediaType = {};
  var tagLoadPromises = {};

  function invalidateTags(mediaType) {
    if (mediaType) {
      delete tagLibraryByMediaType[String(mediaType)];
      delete tagLoadPromises[String(mediaType)];
      return;
    }
    tagLibraryByMediaType = {};
    tagLoadPromises = {};
  }

  function loadTags(mediaType, force) {
    var key = mediaType ? String(mediaType) : "";
    if (tagLibraryByMediaType[key] && !force) {
      return Promise.resolve(tagLibraryByMediaType[key].slice());
    }
    if (tagLoadPromises[key] && !force) { return tagLoadPromises[key]; }
    var path = "/api/tags" + (key ? "?media_type=" + encodeURIComponent(key) : "");
    tagLoadPromises[key] = apiFetch(path)
      .then(function (response) { return response.json(); })
      .then(function (data) {
        var rows = Array.isArray(data) ? data : [];
        tagLibraryByMediaType[key] = rows;
        delete tagLoadPromises[key];
        return rows.slice();
      })
      .catch(function (error) {
        delete tagLoadPromises[key];
        throw error;
      });
    return tagLoadPromises[key];
  }

  function normalizeTagCatalog(rows) {
    var seen = {};
    var result = [];
    (rows || []).forEach(function (row) {
      var tag = "";
      var count = 0;
      var rowMediaType = "";
      if (typeof row === "string") {
        tag = row;
      } else if (row && typeof row === "object") {
        tag = String(row.tag || "");
        count = Number(row.count || 0);
        rowMediaType = String(row.media_type || "");
      }
      tag = tag.trim();
      if (!tag || seen[tag]) { return; }
      seen[tag] = true;
      result.push({ tag: tag, count: count, media_type: rowMediaType });
    });
    return result;
  }

  function createTagChipEditor(opts) {
    var options = opts || {};
    var mediaType = options.mediaType || options.media_type || "video";
    var tags = Array.isArray(options.tags) ? options.tags.map(String) : [];
    var catalog = [];
    var revision = 0;
    var editorId = options.id || ("tag-editor-" + String(Date.now()) + "-" + String(Math.floor(Math.random() * 100000)));
    var component = el("div", "tag-chip-editor");
    var chipsBox = el("div", "tag-chip-editor-chips chips");
    var inputRow = el("div", "tag-chip-input-row");
    var input = document.createElement("input");
    input.type = "text";
    input.className = "tag-chip-editor-input";
    input.placeholder = options.placeholder || "Digite uma tag e pressione Enter ou vírgula";
    input.setAttribute("aria-label", "Adicionar tag");
    var datalistId = editorId + "-suggestions";
    input.setAttribute("list", datalistId);
    var datalist = document.createElement("datalist");
    datalist.id = datalistId;
    var suggestionsBox = el("div", "tag-suggestions");
    suggestionsBox.hidden = true;
    inputRow.appendChild(input);
    inputRow.appendChild(datalist);
    component.appendChild(chipsBox);
    component.appendChild(inputRow);
    component.appendChild(suggestionsBox);

    function renderChips() {
      chipsBox.replaceChildren();
      tags.forEach(function (tag) {
        var chip = el("span", "tag-chip", tag);
        var removeBtn = el("button", "chip-remove", "×");
        removeBtn.type = "button";
        removeBtn.setAttribute("aria-label", "Remover tag " + tag);
        removeBtn.addEventListener("click", function () {
          commit(tags.filter(function (item) { return item !== tag; }));
        });
        chip.appendChild(removeBtn);
        chipsBox.appendChild(chip);
      });
    }

    function renderSuggestions(showBox) {
      var query = String(input.value || "").trim().toLowerCase();
      var available = catalog.filter(function (item) {
        return tags.indexOf(item.tag) === -1;
      });
      datalist.replaceChildren();
      available.slice(0, 120).forEach(function (item) {
        var option = document.createElement("option");
        option.value = item.tag;
        option.label = String(item.count || 0) + " uso(s)";
        datalist.appendChild(option);
      });
      suggestionsBox.replaceChildren();
      var filtered = available.filter(function (item) {
        return !query || item.tag.toLowerCase().indexOf(query) !== -1;
      });
      filtered.slice(0, 12).forEach(function (item) {
        var suggestion = el("button", "tag-suggestion", item.tag);
        suggestion.type = "button";
        suggestion.addEventListener("mousedown", function (event) { event.preventDefault(); });
        suggestion.addEventListener("click", function (event) {
          event.preventDefault();
          input.value = "";
          var next = tags.slice();
          if (next.indexOf(item.tag) === -1) { next.push(item.tag); }
          commit(next);
          renderSuggestions(document.activeElement === input);
        });
        suggestionsBox.appendChild(suggestion);
      });
      suggestionsBox.hidden = !(showBox === true && filtered.length > 0);
    }

    function commit(nextTags) {
      var previous = tags.slice();
      tags = nextTags.slice();
      renderChips();
      var currentRevision = ++revision;
      var result;
      try {
        result = typeof options.onChange === "function"
          ? options.onChange(tags.slice())
          : null;
      } catch (error) {
        tags = previous;
        renderChips();
        toast(error && error.message ? error.message : String(error), "error");
        return Promise.resolve(tags);
      }
      if (!result || typeof result.then !== "function") {
        if (Array.isArray(result)) {
          tags = result.slice();
          renderChips();
        }
        return Promise.resolve(tags);
      }
      return result.then(function (updated) {
        if (currentRevision === revision) {
          if (Array.isArray(updated)) { tags = updated.slice(); }
          renderChips();
        }
        return tags;
      }).catch(function (error) {
        if (currentRevision === revision) {
          tags = previous;
          renderChips();
          toast(error && error.message ? error.message : String(error), "error");
        }
        return tags;
      });
    }

    function addFromInput() {
      var raw = String(input.value || "").trim().replace(/,$/, "").trim();
      if (!raw) { return; }
      input.value = "";
      var tokens = raw.indexOf(",") !== -1
        ? raw.split(",").map(function (part) { return part.trim(); }).filter(Boolean)
        : [raw];
      var next = tags.slice();
      tokens.forEach(function (token) {
        var normalized = coerceTag(token);
        if (normalized && next.indexOf(normalized) === -1) { next.push(normalized); }
      });
      commit(next);
      renderSuggestions(document.activeElement === input);
    }

    function refreshCatalog() {
      if (Array.isArray(options.suggestions)) {
        catalog = normalizeTagCatalog(options.suggestions);
        renderSuggestions(document.activeElement === input);
        return Promise.resolve(catalog);
      }
      return loadTags(mediaType, false)
        .then(function (rows) {
          catalog = normalizeTagCatalog(rows);
          renderSuggestions(document.activeElement === input);
          return catalog;
        })
        .catch(function () { return catalog; });
    }

    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter" || event.key === ",") {
        event.preventDefault();
        addFromInput();
        return;
      }
      if (event.key === "Escape") { suggestionsBox.hidden = true; }
    });
    input.addEventListener("input", function () {
      if (String(input.value || "").slice(-1) === ",") { addFromInput(); }
      renderSuggestions(document.activeElement === input);
    });
    input.addEventListener("focus", function () {
      refreshCatalog();
      renderSuggestions(true);
    });

    component.setTags = function (nextTags) {
      tags = Array.isArray(nextTags) ? nextTags.map(String) : [];
      renderChips();
      renderSuggestions(document.activeElement === input);
    };
    component.getTags = function () { return tags.slice(); };
    component.tagEditor = {
      addTag: function (tag) {
        var clean = coerceTag(tag);
        if (!clean) { return Promise.resolve(tags); }
        var next = tags.slice();
        if (next.indexOf(clean) === -1) { next.push(clean); }
        return commit(next);
      },
      getTags: component.getTags,
      setTags: component.setTags,
    };

    renderChips();
    refreshCatalog();
    return component;
  }

  function createLabelPicker(opts) {
    var options = opts || {};
    var labels = Array.isArray(options.labels) ? options.labels.slice() : null;
    var selected = Array.isArray(options.selected) ? options.selected.map(String) : [];
    var revision = 0;
    var component = el("div", "label-picker");

    function render() {
      component.replaceChildren();
      var available = labels || [];
      if (!available.length) {
        component.appendChild(el("span", "muted", "Nenhuma label cadastrada."));
        return;
      }
      available.forEach(function (label) {
        var slug = String(label && label.slug ? label.slug : "");
        if (!slug) { return; }
        var color = label && /^#[0-9a-fA-F]{6}$/.test(String(label.color || ""))
          ? String(label.color)
          : "#4f8cff";
        var active = selected.indexOf(slug) !== -1;
        var pill = document.createElement("button");
        pill.type = "button";
        pill.className = "label-pill" + (active ? " active" : "");
        pill.dataset.labelSlug = slug;
        pill.style.borderColor = color;
        if (active) { pill.style.background = color; }
        pill.textContent = String(label.name || slug);
        pill.title = String(label.description || label.name || slug);
        pill.setAttribute("aria-pressed", active ? "true" : "false");
        pill.addEventListener("click", function (event) {
          event.preventDefault();
          event.stopPropagation();
          var next = selected.slice();
          var index = next.indexOf(slug);
          if (index === -1) { next.push(slug); } else { next.splice(index, 1); }
          commit(next);
        });
        component.appendChild(pill);
      });
    }

    function commit(nextSelected) {
      var previous = selected.slice();
      selected = nextSelected.slice();
      render();
      var currentRevision = ++revision;
      var result;
      try {
        result = typeof options.onChange === "function"
          ? options.onChange(selected.slice())
          : null;
      } catch (error) {
        selected = previous;
        render();
        toast(error && error.message ? error.message : String(error), "error");
        return Promise.resolve(selected);
      }
      if (!result || typeof result.then !== "function") {
        if (Array.isArray(result)) {
          selected = result.map(String);
          render();
        }
        return Promise.resolve(selected);
      }
      return result.then(function (updated) {
        if (currentRevision === revision) {
          if (Array.isArray(updated)) { selected = updated.map(String); }
          render();
        }
        return selected;
      }).catch(function (error) {
        if (currentRevision === revision) {
          selected = previous;
          render();
          toast(error && error.message ? error.message : String(error), "error");
        }
        return selected;
      });
    }

    component.setLabels = function (nextLabels) {
      labels = Array.isArray(nextLabels) ? nextLabels.slice() : [];
      render();
    };
    component.getSelected = function () { return selected.slice(); };
    component.setSelected = function (nextSelected) {
      selected = Array.isArray(nextSelected) ? nextSelected.map(String) : [];
      render();
    };
    component.labelPicker = {
      getSelected: component.getSelected,
      setSelected: component.setSelected,
      setLabels: component.setLabels,
    };

    render();
    if (labels === null) {
      loadLabels()
        .then(function (loaded) {
          labels = loaded.slice();
          render();
        })
        .catch(function () {
          labels = [];
          render();
        });
    }
    labelPickers.push({
      node: component,
      update: function (newLabels) {
        labels = Array.isArray(newLabels) ? newLabels.slice() : [];
        if (labels.length) {
          var valid = {};
          labels.forEach(function (label) {
            valid[String(label && label.slug ? label.slug : "")] = true;
          });
          selected = selected.filter(function (slug) { return valid[slug]; });
        }
        render();
      },
    });
    return component;
  }

  async function generateBrollFromAsset(asset, opts) {
    if (!asset) { throw new Error("Asset inválido para gerar B-roll"); }
    var options = opts || {};
    var response = await apiFetch("/api/assets/" + asset.id + "/generate-broll", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ auto_approve: Boolean(options.autoApprove) }),
    });
    var created = await response.json();
    toast(
      "B-roll gerado (#" + String(created && created.id != null ? created.id : "?") + ").",
      "success"
    );
    if (typeof options.onDone === "function") {
      await options.onDone(created);
    } else {
      refreshBadges().catch(function () {});
    }
    return created;
  }

  function createGenerateBrollButton(asset, opts) {
    var options = opts || {};
    var button = el("button", "secondary generate-broll-btn", "Gerar B-roll (Vídeo)");
    button.type = "button";
    button.setAttribute(
      "data-tooltip",
      "Gera um vídeo B-roll vinculado à imagem sem apagar a imagem original"
    );
    button.addEventListener("click", function (event) {
      event.stopPropagation();
      withLoading(button, async function () {
        try {
          await generateBrollFromAsset(asset, options);
        } catch (error) {
          toast(error && error.message ? error.message : String(error), "error");
        }
      });
    });
    return button;
  }

  /* ---------------- Biblioteca de wallpapers ---------------- */

  var wallpaperLibrary = { presets: [], images: [] };
  var wallpaperLibraryLoaded = false;
  var wallpaperLibraryPromise = null;

  function wallpaperUrl(name) {
    var path = "/wallpapers/" + encodeURIComponent(String(name || ""));
    var token = getToken();
    if (token) { path += "?token=" + encodeURIComponent(token); }
    return path;
  }

  function fillWallpaperSelect(select, images, selected) {
    if (!select) { return; }
    var current = selected !== undefined ? selected : select.value;
    select.replaceChildren();
    var empty = document.createElement("option");
    empty.value = "";
    empty.textContent = "(nenhuma imagem)";
    select.appendChild(empty);
    (images || []).forEach(function (item) {
      var name = typeof item === "string" ? item : String(item && item.name ? item.name : "");
      if (!name) { return; }
      var option = document.createElement("option");
      option.value = name;
      var size = null;
      if (item && typeof item === "object" && item.size_bytes != null) {
        size = Math.max(1, Math.round(Number(item.size_bytes) / 1024));
      }
      option.textContent = size != null ? name + " (" + size + " KB)" : name;
      select.appendChild(option);
    });
    var exists = (images || []).some(function (item) {
      var name = typeof item === "string" ? item : String(item && item.name ? item.name : "");
      return name === current;
    });
    select.value = current && exists ? current : "";
  }

  function refreshWallpaperSelects() {
    ["ingest-wallpaper-image", "studio-wallpaper-image", "drawer-wallpaper-image"].forEach(function (id) {
      fillWallpaperSelect(document.getElementById(id), wallpaperLibrary.images);
    });
  }

  function loadWallpapers(force) {
    if (wallpaperLibraryLoaded && !force) {
      refreshWallpaperSelects();
      return Promise.resolve(wallpaperLibrary);
    }
    if (wallpaperLibraryPromise && !force) { return wallpaperLibraryPromise; }
    wallpaperLibraryPromise = apiFetch("/api/wallpapers")
      .then(function (response) { return response.json(); })
      .then(function (data) {
        wallpaperLibrary = {
          presets: Array.isArray(data.presets) ? data.presets : [],
          images: Array.isArray(data.images) ? data.images : []
        };
        wallpaperLibraryLoaded = true;
        wallpaperLibraryPromise = null;
        refreshWallpaperSelects();
        return wallpaperLibrary;
      })
      .catch(function (error) {
        wallpaperLibraryPromise = null;
        throw error;
      });
    return wallpaperLibraryPromise;
  }

  function wallpaperColorValue(id, fallback) {
    var node = document.getElementById(id);
    var value = node && typeof node.value === "string" ? node.value : "";
    return /^#[0-9a-fA-F]{6}$/.test(value) ? value.toLowerCase() : fallback;
  }

  function wallpaperConfigFromControls(prefix) {
    function val(suffix) {
      var node = document.getElementById(prefix + "-" + suffix);
      return node ? String(node.value || "") : "";
    }
    var mode = val("wallpaper-mode") || "preset";
    var preset = val("wallpaper-preset") || "studio_dark";
    var imageName = val("wallpaper-image");
    var config = {
      mode: mode,
      preset: preset,
      color_a: wallpaperColorValue(prefix + "-wallpaper-color-a", "#0b1220"),
      color_b: wallpaperColorValue(prefix + "-wallpaper-color-b", "#1e293b"),
      angle_deg: 135.0,
      dim_opacity: 0.0,
      scale: 1.0,
      blur_px: 0.0
    };
    if (mode === "image" && imageName) { config.image_name = imageName; }
    if (mode === "transparent") { config.mode = "transparent"; }
    return config;
  }

  /* ---------------- Drawer de asset ---------------- */

  var drawerAsset = null;
  var drawerOnChanged = null;
  var drawerBound = false;

  function drawerEl(id) { return $(id); }

  function renderDrawerWallpaperSection(asset) {
    var section = drawerEl("drawer-wallpaper-section");
    if (!section) { return; }
    var show = Boolean(
      asset && asset.has_alpha === true && asset.media_type === "video"
    );
    section.hidden = !show;
    var status = drawerEl("drawer-wallpaper-status");
    if (status) { status.textContent = ""; }
    if (!show) { return; }
    loadWallpapers(false).then(function () {
      fillWallpaperSelect(
        drawerEl("drawer-wallpaper-image"),
        wallpaperLibrary.images
      );
    }).catch(function () {});
  }

  function renderDrawerMeta(asset) {
    var meta = drawerEl("drawer-meta");
    if (!meta) { return; }
    meta.replaceChildren();
    var dims = asset.width && asset.height ? String(asset.width) + "x" + String(asset.height) : "—";
    var lines = [
      "#" + asset.id + " · " + (asset.media_type || "video") + " · " + dims,
      "alpha: " + (asset.has_alpha ? "sim" : "não") + " · usos: " + Number(asset.use_count || 0),
      asset.last_used_at ? "último uso: " + String(asset.last_used_at) : "nunca usado",
    ];
    lines.forEach(function (line) {
      meta.appendChild(el("div", null, line));
    });
    if (asset.source_url && String(asset.source_url).indexOf("http") === 0) {
      var link = document.createElement("a");
      link.href = String(asset.source_url);
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = String(asset.source_url);
      meta.appendChild(link);
    }
  }

  function renderDrawerChips() {
    var box = drawerEl("drawer-tags-chips");
    if (!box || !drawerAsset) { return; }
    box.replaceChildren();
    (drawerAsset.tags || []).forEach(function (tag) {
      var chip = el("span", null, tag);
      var removeBtn = el("button", "chip-remove", "×");
      removeBtn.type = "button";
      removeBtn.setAttribute("aria-label", "Remover tag " + tag);
      removeBtn.addEventListener("click", async function () {
        try {
          var remaining = (drawerAsset.tags || []).filter(function (t) { return t !== tag; });
          var response = await apiFetch("/api/assets/" + drawerAsset.id + "/tags", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ tags: remaining }),
          });
          var updated = await response.json();
          drawerAsset.tags = updated.tags || remaining;
          renderDrawerChips();
          toast("Tag removida.", "success");
          if (drawerOnChanged) { await drawerOnChanged(); }
        } catch (e) { toast(e.message, "error"); }
      });
      chip.appendChild(removeBtn);
      box.appendChild(chip);
    });
  }

  function openAssetDrawer(asset, onChanged) {
    if (!asset) { return; }
    drawerAsset = Object.assign(
      {},
      asset,
      {
        tags: listCopy(asset.tags),
        labels: listCopy(asset.labels)
      }
    );
    drawerOnChanged = typeof onChanged === "function" ? onChanged : null;

    var mediaBox = drawerEl("drawer-media");
    if (mediaBox) {
      mediaBox.replaceChildren();
      if (drawerAsset.media_type === "video") {
        var video = document.createElement("video");
        video.src = mediaUrl("media", drawerAsset.id, { web_preview: "1" });
        video.controls = true;
        video.preload = "metadata";
        video.muted = true;
        video.playsInline = true;
        if (drawerAsset.thumb_path) { video.poster = mediaUrl("thumbs", drawerAsset.id); }
        mediaBox.appendChild(video);
      } else if (drawerAsset.media_type === "image") {
        var drawerImage = document.createElement("img");
        drawerImage.className = "drawer-image-preview";
        drawerImage.src = mediaUrl("media", drawerAsset.id);
        drawerImage.alt = drawerAsset.title || "Imagem";
        mediaBox.appendChild(drawerImage);
      } else {
        var wave = el("img", "waveform");
        wave.src = mediaUrl("thumbs", drawerAsset.id);
        wave.alt = "Waveform";
        mediaBox.appendChild(wave);
        var audio = document.createElement("audio");
        audio.controls = true;
        audio.preload = "metadata";
        audio.src = mediaUrl("media", drawerAsset.id);
        mediaBox.appendChild(audio);
      }
    }
    var brollSection = drawerEl("drawer-broll-section");
    if (brollSection) {
      brollSection.hidden = drawerAsset.media_type !== "image";
    }
    var brollStatus = drawerEl("drawer-broll-status");
    if (brollStatus) { brollStatus.textContent = ""; }
    renderDrawerMeta(drawerAsset);
    renderDrawerWallpaperSection(drawerAsset);

    var audioFields = drawerEl("drawer-audio-fields");
    var isAudio = drawerAsset.media_type === "sfx" || drawerAsset.media_type === "music";
    if (audioFields) { audioFields.style.display = isAudio ? "" : "none"; }

    setValue("drawer-title", drawerAsset.title || "");
    setValue("drawer-description", drawerAsset.description || "");
    setValue("drawer-creator", drawerAsset.creator || "");
    setValue("drawer-license", drawerAsset.license || "");
    setValue("drawer-license-version", drawerAsset.license_version || "");
    setValue("drawer-bpm", drawerAsset.bpm == null ? "" : String(drawerAsset.bpm));
    setValue("drawer-key", drawerAsset.musical_key || "");
    setValue("drawer-peak", drawerAsset.peak_offset_sec == null ? "" : String(drawerAsset.peak_offset_sec));
    var attribution = drawerEl("drawer-attribution");
    if (attribution) { attribution.checked = Boolean(drawerAsset.attribution_required); }
    var statusSelect = drawerEl("drawer-status-select");
    if (statusSelect) { statusSelect.value = drawerAsset.status || "inbox"; }
    var tagsInputEl = drawerEl("drawer-tags-input");
    if (tagsInputEl) { tagsInputEl.value = ""; }
    var tagsError = drawerEl("drawer-tags-error");
    if (tagsError) { tagsError.textContent = ""; }
    renderDrawerChips();
    renderDrawerLabels();
    loadLabels().catch(function () {});

    var drawer = drawerEl("asset-drawer");
    if (drawer) { drawer.classList.add("open"); }
  }

  function renderDrawerLabels() {
    var box = drawerEl("drawer-labels-picker");
    if (!box || !drawerAsset) { return; }
    box.replaceChildren();
    var picker = createLabelPicker({
      labels: labelLibrary.slice(),
      selected: listCopy(drawerAsset.labels),
      onChange: async function (nextLabels) {
        var response = await apiFetch("/api/assets/" + drawerAsset.id + "/labels", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ labels: nextLabels }),
        });
        var updated = await response.json();
        drawerAsset.labels = Array.isArray(updated.labels) ? updated.labels : nextLabels;
        if (drawerOnChanged) { await drawerOnChanged(); }
        return drawerAsset.labels;
      },
    });
    box.appendChild(picker);
  }

  function listCopy(value) {
    return Array.isArray(value) ? value.slice() : [];
  }

  function setValue(id, value) {
    var node = $(id);
    if (node) { node.value = value; }
  }

  function getValue(id) {
    var node = $(id);
    return node ? node.value : "";
  }

  function closeAssetDrawer() {
    var drawer = drawerEl("asset-drawer");
    if (!drawer || !drawer.classList.contains("open")) { return false; }
    drawer.classList.remove("open");
    return true;
  }

  function bindDrawerOnce() {
    if (drawerBound) { return; }
    drawerBound = true;
    var closeBtn = drawerEl("drawer-close-btn");
    if (closeBtn) { closeBtn.addEventListener("click", closeAssetDrawer); }

    var saveBtn = drawerEl("drawer-save-btn");
    if (saveBtn) {
      saveBtn.addEventListener("click", function () {
        if (!drawerAsset) { return; }
        withLoading(saveBtn, async function () {
          try {
            var body = {
              title: getValue("drawer-title"),
              description: getValue("drawer-description"),
              creator: getValue("drawer-creator"),
              license: getValue("drawer-license"),
              license_version: getValue("drawer-license-version"),
              attribution_required: Boolean(drawerEl("drawer-attribution") && drawerEl("drawer-attribution").checked),
            };
            var isAudio = drawerAsset.media_type === "sfx" || drawerAsset.media_type === "music";
            if (isAudio) {
              var bpmText = getValue("drawer-bpm").trim();
              if (bpmText !== "") { body.bpm = Number(bpmText); }
              body.musical_key = getValue("drawer-key");
              var peakText = getValue("drawer-peak").trim();
              if (peakText !== "") { body.peak_offset_sec = Number(peakText); }
            }
            var response = await apiFetch("/api/assets/" + drawerAsset.id, {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(body),
            });
            var updated = await response.json();
            Object.assign(drawerAsset, updated);
            var statusSelect = drawerEl("drawer-status-select");
            var wantedStatus = statusSelect ? statusSelect.value : drawerAsset.status;
            if (wantedStatus && wantedStatus !== drawerAsset.status) {
              var statusResponse = await apiFetch("/api/assets/" + drawerAsset.id + "/status", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ status: wantedStatus }),
              });
              var statusUpdated = await statusResponse.json();
              Object.assign(drawerAsset, statusUpdated);
            }
            renderDrawerMeta(drawerAsset);
            renderDrawerChips();
            toast("Alterações salvas.", "success");
            if (drawerOnChanged) { await drawerOnChanged(); }
          } catch (e) { toast(e.message, "error"); }
        });
      });
    }

    var deleteBtn = drawerEl("drawer-delete-btn");
    if (deleteBtn) {
      deleteBtn.addEventListener("click", async function () {
        if (!drawerAsset) { return; }
        var confirmed = await confirmDialog({
          title: "Excluir permanentemente",
          message: "Apagar o asset #" + drawerAsset.id + " e os arquivos do disco? Esta ação não pode ser desfeita.",
          confirmLabel: "Excluir",
          danger: true,
        });
        if (!confirmed) { return; }
        try {
          await withLoading(deleteBtn, async function () {
            await apiFetch("/api/assets/" + drawerAsset.id + "?delete_file=true", { method: "DELETE" });
          });
          toast("Asset excluído.", "success");
          closeAssetDrawer();
          if (drawerOnChanged) { await drawerOnChanged(); }
        } catch (e) { toast(e.message, "error"); }
      });
    }

    var copyBtn = drawerEl("drawer-copy-btn");
    if (copyBtn) {
      copyBtn.addEventListener("click", async function () {
        if (!drawerAsset) { return; }
        try {
          await navigator.clipboard.writeText(String(drawerAsset.file_path || ""));
          toast("Caminho copiado.", "success");
        } catch (e) { toast("Caminho: " + String(drawerAsset.file_path || ""), "info"); }
      });
    }

    var downloadBtn = drawerEl("drawer-download-btn");
    if (downloadBtn) {
      downloadBtn.addEventListener("click", function () {
        if (!drawerAsset) { return; }
        var anchor = document.createElement("a");
        anchor.href = mediaUrl("media", drawerAsset.id);
        anchor.download = "";
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
      });
    }

    var generateBrollBtn = drawerEl("drawer-generate-broll-btn");
    if (generateBrollBtn) {
      generateBrollBtn.addEventListener("click", function () {
        if (!drawerAsset || drawerAsset.media_type !== "image") { return; }
        withLoading(generateBrollBtn, async function () {
          var status = drawerEl("drawer-broll-status");
          if (status) { status.textContent = "Gerando B-roll..."; }
          try {
            await generateBrollFromAsset(drawerAsset, {
              autoApprove: drawerAsset.status === "approved",
              onDone: async function (created) {
                if (status) {
                  status.textContent = "B-roll #" + String(created && created.id != null ? created.id : "?") + " criado.";
                }
                if (drawerOnChanged) { await drawerOnChanged(); }
                await refreshBadges().catch(function () {});
              },
            });
          } catch (error) {
            if (status) { status.textContent = error && error.message ? error.message : String(error); }
            toast(error && error.message ? error.message : String(error), "error");
          }
        });
      });
    }

    var applyWallpaperBtn = drawerEl("drawer-apply-wallpaper-btn");
    if (applyWallpaperBtn) {
      applyWallpaperBtn.addEventListener("click", function () {
        if (!drawerAsset) { return; }
        withLoading(applyWallpaperBtn, async function () {
          var status = drawerEl("drawer-wallpaper-status");
          var wallpaper = wallpaperConfigFromControls("drawer");
          if (wallpaper.mode === "image" && !wallpaper.image_name) {
            toast("Selecione uma imagem de wallpaper ou envie uma nova.", "warn");
            return;
          }
          if (status) { status.textContent = "Gerando versão MP4 com wallpaper…"; }
          try {
            var response = await apiFetch(
              "/api/assets/" + drawerAsset.id + "/apply-wallpaper",
              {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  wallpaper: wallpaper,
                  extra_tags: [],
                  auto_approve: false
                })
              }
            );
            var created = await response.json();
            if (status) {
              status.textContent = "Novo asset #" + created.id + " criado.";
            }
            toast("Versão com wallpaper criada (#" + created.id + ").", "success");
            if (drawerOnChanged) { await drawerOnChanged(); }
          } catch (e) {
            if (status) { status.textContent = e.message; }
            toast(e.message, "error");
          }
        });
      });
    }

    var addTagBtn = drawerEl("drawer-tags-add-btn");
    var addTag = async function () {
      if (!drawerAsset) { return; }
      var input = drawerEl("drawer-tags-input");
      var errorEl = drawerEl("drawer-tags-error");
      var value = input ? input.value.trim() : "";
      if (!value) { return; }
      var normalized = coerceTag(value);
      if (!normalized) {
        if (errorEl) {
          errorEl.textContent =
            "Tag inválida: use texto livre ou prefixo:slug (ent, tipo, tema, uso, sfx, music, mood, fmt, orient, src, img, vid).";
        }
        return;
      }
      if (errorEl) { errorEl.textContent = ""; }
      try {
        var nextTags = Array.from(new Set([].concat(drawerAsset.tags || [], [normalized])));
        var response = await apiFetch("/api/assets/" + drawerAsset.id + "/tags", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ tags: nextTags }),
        });
        var updated = await response.json();
        drawerAsset.tags = updated.tags || nextTags;
        if (input) { input.value = ""; }
        renderDrawerChips();
        if (drawerOnChanged) { await drawerOnChanged(); }
      } catch (e) { toast(e.message, "error"); }
    };
    if (addTagBtn) { addTagBtn.addEventListener("click", addTag); }
    var drawerTagsInput = drawerEl("drawer-tags-input");
    if (drawerTagsInput) {
      drawerTagsInput.addEventListener("keydown", function (event) {
        if (event.key === "Enter") { event.preventDefault(); addTag(); }
      });
    }
  }

  bindDrawerOnce();

  /* ---------------- Ajuda universal, árvore de labels e painel rápido de tags (v0.13) ---------------- */

  var helpPopoverBound = false;
  var helpPopoverActiveTarget = null;
  var helpPopoverHideTimer = null;

  function ensureHelpPopover() {
    var popover = document.getElementById("help-popover");
    if (popover) { return popover; }
    popover = el("div", "help-popover");
    popover.id = "help-popover";
    popover.setAttribute("role", "tooltip");
    popover.setAttribute("aria-live", "polite");
    popover.hidden = true;
    document.body.appendChild(popover);
    return popover;
  }

  function helpTextForTarget(target) {
    if (!target) { return ""; }
    var text = target.getAttribute("data-help")
      || target.getAttribute("data-tooltip")
      || target.getAttribute("title")
      || "";
    return String(text || "").trim();
  }

  function positionHelpPopover(popover, target) {
    if (!popover || !target) { return; }
    var rect = target.getBoundingClientRect();
    var margin = 8;
    var viewportWidth = window.innerWidth || document.documentElement.clientWidth || 1024;
    var viewportHeight = window.innerHeight || document.documentElement.clientHeight || 768;
    var popRect = popover.getBoundingClientRect();
    var width = popRect.width || Math.min(380, viewportWidth - 16);
    var height = popRect.height || 80;
    var left = rect.left;
    if (left + width > viewportWidth - margin) { left = viewportWidth - width - margin; }
    if (left < margin) { left = margin; }
    var top = rect.bottom + 8;
    if (top + height > viewportHeight - margin) {
      var above = rect.top - height - 8;
      top = above >= margin ? above : Math.max(margin, viewportHeight - height - margin);
    }
    if (top < margin) { top = margin; }
    popover.style.left = Math.round(left) + "px";
    popover.style.top = Math.round(top) + "px";
  }

  function showHelpPopover(target, sticky) {
    var text = helpTextForTarget(target);
    if (!text) { return; }
    if (helpPopoverHideTimer) {
      clearTimeout(helpPopoverHideTimer);
      helpPopoverHideTimer = null;
    }
    var popover = ensureHelpPopover();
    popover.replaceChildren();
    popover.appendChild(el("div", "help-popover-title", "Ajuda"));
    popover.appendChild(el("div", "help-popover-body", text));
    popover.hidden = false;
    popover.dataset.sticky = sticky === true ? "true" : "false";
    helpPopoverActiveTarget = target;
    if (target && typeof target.setAttribute === "function") {
      target.setAttribute("aria-expanded", "true");
    }
    positionHelpPopover(popover, target);
    positionHelpPopover(popover, target);
  }

  function hideHelpPopover() {
    var popover = document.getElementById("help-popover");
    if (!popover) { return; }
    popover.hidden = true;
    popover.dataset.sticky = "false";
    if (helpPopoverActiveTarget && typeof helpPopoverActiveTarget.setAttribute === "function") {
      helpPopoverActiveTarget.setAttribute("aria-expanded", "false");
    }
    helpPopoverActiveTarget = null;
  }

  function scheduleHideHelpPopover() {
    if (helpPopoverHideTimer) { clearTimeout(helpPopoverHideTimer); }
    helpPopoverHideTimer = setTimeout(function () {
      helpPopoverHideTimer = null;
      var popover = document.getElementById("help-popover");
      if (!popover || popover.hidden) { return; }
      if (popover.dataset.sticky === "true") { return; }
      if (popover.matches && popover.matches(":hover")) { return; }
      hideHelpPopover();
    }, 120);
  }

  function bindHelpPopovers() {
    if (helpPopoverBound) { return; }
    helpPopoverBound = true;
    var triggerSelector = ".help-tip, h2[data-tooltip], h3[data-tooltip], h4[data-tooltip]";

    document.addEventListener("click", function (event) {
      var target = event.target;
      if (!target || typeof target.closest !== "function") { return; }
      var tip = target.closest(".help-tip");
      if (tip) {
        event.preventDefault();
        event.stopPropagation();
        var popover = ensureHelpPopover();
        if (!popover.hidden && helpPopoverActiveTarget === tip && popover.dataset.sticky === "true") {
          hideHelpPopover();
        } else {
          showHelpPopover(tip, true);
        }
        return;
      }
      var heading = target.closest("h2[data-tooltip], h3[data-tooltip], h4[data-tooltip]");
      if (heading) {
        showHelpPopover(heading, true);
        return;
      }
      if (!target.closest("#help-popover")) {
        hideHelpPopover();
      }
    });

    document.addEventListener("mouseover", function (event) {
      var target = event.target;
      if (!target || typeof target.closest !== "function") { return; }
      var trigger = target.closest(triggerSelector);
      if (trigger) {
        if (helpPopoverActiveTarget !== trigger || ensureHelpPopover().hidden) {
          showHelpPopover(trigger, false);
        }
        return;
      }
      if (target.closest("#help-popover") && helpPopoverHideTimer) {
        clearTimeout(helpPopoverHideTimer);
        helpPopoverHideTimer = null;
      }
    });

    document.addEventListener("mouseout", function (event) {
      var target = event.target;
      if (!target || typeof target.closest !== "function") { return; }
      var trigger = target.closest(triggerSelector);
      if (!trigger) { return; }
      var related = event.relatedTarget;
      if (related && (related === trigger || (trigger.contains && trigger.contains(related)))) { return; }
      if (related && typeof related.closest === "function"
        && (related.closest("#help-popover") || related.closest(triggerSelector))) {
        return;
      }
      scheduleHideHelpPopover();
    });

    document.addEventListener("focusin", function (event) {
      var target = event.target;
      if (!target || typeof target.closest !== "function") { return; }
      var trigger = target.closest(triggerSelector);
      if (trigger) { showHelpPopover(trigger, false); }
    });
    document.addEventListener("focusout", function (event) {
      var target = event.target;
      if (!target || typeof target.closest !== "function") { return; }
      if (target.closest(triggerSelector)) { scheduleHideHelpPopover(); }
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") { hideHelpPopover(); }
    });
    window.addEventListener("resize", function () {
      var popover = document.getElementById("help-popover");
      if (popover && !popover.hidden && helpPopoverActiveTarget) {
        positionHelpPopover(popover, helpPopoverActiveTarget);
      }
    });
    window.addEventListener("scroll", function () {
      hideHelpPopover();
    }, true);

    var existingPopover = ensureHelpPopover();
    existingPopover.addEventListener("mouseenter", function () {
      if (helpPopoverHideTimer) {
        clearTimeout(helpPopoverHideTimer);
        helpPopoverHideTimer = null;
      }
    });
    existingPopover.addEventListener("mouseleave", function () {
      scheduleHideHelpPopover();
    });
  }

  function renderLabelTree(labels, opts) {
    var options = opts || {};
    var list = Array.isArray(labels) ? labels.slice() : [];
    var selected = options.selectedSlug || options.selected || "";
    if (Array.isArray(selected)) { selected = selected[0] || ""; }
    selected = String(selected || "");
    var container = el("div", "label-tree");
    var bySlug = {};
    var order = [];
    list.forEach(function (item) {
      if (!item || !item.slug) { return; }
      var slug = String(item.slug);
      bySlug[slug] = { label: item, children: [] };
      order.push(slug);
    });
    var roots = [];
    order.forEach(function (slug) {
      var node = bySlug[slug];
      var parent = node.label.parent_slug ? String(node.label.parent_slug) : "";
      if (parent && bySlug[parent] && parent !== slug) {
        bySlug[parent].children.push(node);
      } else {
        roots.push(node);
      }
    });
    function sortNodes(nodes) {
      nodes.sort(function (a, b) {
        var aName = String(a.label.name || a.label.slug || "");
        var bName = String(b.label.name || b.label.slug || "");
        return aName.localeCompare(bName, "pt-BR", { sensitivity: "base" });
      });
      nodes.forEach(function (node) { sortNodes(node.children); });
    }
    sortNodes(roots);
    if (!order.length) {
      container.appendChild(el("div", "label-tree-empty muted", "Nenhuma label cadastrada."));
      return container;
    }
    if (!roots.length) {
      order.forEach(function (slug) { roots.push(bySlug[slug]); });
    }
    var visited = {};
    function renderNode(node, depth) {
      var label = node.label;
      var slug = String(label.slug || "");
      var wrapper = el("div", "label-tree-node");
      wrapper.dataset.labelSlug = slug;
      wrapper.dataset.depth = String(depth);
      if (visited[slug]) { return wrapper; }
      visited[slug] = true;
      var button = document.createElement("button");
      button.type = "button";
      button.className = "label-tree-item" + (slug === selected ? " active" : "");
      button.dataset.labelSlug = slug;
      button.dataset.depth = String(depth);
      if (label.full_path) { button.dataset.fullPath = String(label.full_path); }
      button.setAttribute("aria-pressed", slug === selected ? "true" : "false");
      button.setAttribute("title", String(label.description || label.name || slug));
      var color = /^#[0-9a-fA-F]{6}$/.test(String(label.color || ""))
        ? String(label.color)
        : "#4f8cff";
      button.style.borderColor = color;
      if (slug === selected) { button.style.background = color; }
      if (window.__BrollIcons && typeof window.__BrollIcons.svg === "function") {
        button.appendChild(window.__BrollIcons.svg(depth > 0 ? "sub_folder" : "folder", 14));
      }
      button.appendChild(el("span", "label-tree-name", String(label.name || slug)));
      var count = document.createElement("span");
      count.className = "label-tree-count";
      count.textContent = String(Number(label.asset_count || 0));
      button.appendChild(count);
      button.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        if (typeof options.onSelect === "function") {
          options.onSelect(slug, label);
        }
      });
      wrapper.appendChild(button);
      if (node.children.length) {
        var childBox = el("div", "label-tree-children");
        node.children.forEach(function (child) {
          if (!visited[String(child.label.slug || "")]) {
            childBox.appendChild(renderNode(child, depth + 1));
          }
        });
        if (childBox.childNodes.length) { wrapper.appendChild(childBox); }
      }
      return wrapper;
    }
    roots.forEach(function (root) {
      var slug = String(root.label.slug || "");
      if (!visited[slug]) { container.appendChild(renderNode(root, 0)); }
    });
    order.forEach(function (slug) {
      if (!visited[slug]) { container.appendChild(renderNode(bySlug[slug], 0)); }
    });
    return container;
  }

  function parseDraggedAssetEvent(event) {
    var transfer = event && event.dataTransfer;
    if (!transfer || typeof transfer.getData !== "function") { return null; }
    var raw = "";
    try {
      raw = transfer.getData("application/x-broll-asset") || transfer.getData("text/plain") || "";
    } catch (e) { raw = ""; }
    if (!raw) { return null; }
    try {
      var parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : null;
    } catch (e) { return null; }
  }

  function assignLabelToDraggedAsset(payload, slug, label) {
    var assetId = Number(
      payload && (payload.id != null ? payload.id : payload.asset_id)
    );
    if (!isFinite(assetId) || assetId <= 0) {
      toast("Asset inválido no arrasto.", "warn");
      return Promise.resolve(null);
    }
    var cleanSlug = String(slug || "").trim();
    if (!cleanSlug) { return Promise.resolve(null); }
    var labelName = label && label.name ? String(label.name) : cleanSlug;

    function save(labels) {
      var next = [];
      (Array.isArray(labels) ? labels : []).forEach(function (item) {
        var value = String(item || "").trim();
        if (value && next.indexOf(value) === -1) { next.push(value); }
      });
      if (next.indexOf(cleanSlug) === -1) { next.push(cleanSlug); }
      return apiFetch("/api/assets/" + encodeURIComponent(String(assetId)) + "/labels", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ labels: next })
      }).then(function (response) {
        return response.json();
      }).then(function (updated) {
        toast("Label " + labelName + " atribuída ao asset #" + assetId + ".", "success");
        document.dispatchEvent(new CustomEvent("broll:asset-labels-updated", {
          detail: { asset: updated, labelSlug: cleanSlug }
        }));
        return updated;
      }).catch(function (error) {
        toast(error && error.message ? error.message : String(error), "error");
        return null;
      });
    }

    if (Array.isArray(payload.labels)) { return save(payload.labels); }
    var mediaType = payload && payload.media_type ? String(payload.media_type) : "";
    var listPath = "/api/assets?limit=1000&offset=0";
    if (mediaType && mediaType !== "template" && mediaType !== "html_template") {
      listPath += "&media_type=" + encodeURIComponent(mediaType);
    }
    return apiFetch(listPath).then(function (response) {
      return response.json();
    }).then(function (rows) {
      var found = null;
      var list = Array.isArray(rows) ? rows : [];
      for (var index = 0; index < list.length; index += 1) {
        if (Number(list[index] && list[index].id) === assetId) {
          found = list[index];
          break;
        }
      }
      return save(found && Array.isArray(found.labels) ? found.labels : []);
    }).catch(function (error) {
      toast(error && error.message ? error.message : String(error), "error");
      return null;
    });
  }

  function activateSidebarLabel(container, slug, label, button) {
    var cleanSlug = String(slug || "").trim();
    if (!cleanSlug) { return; }
    var target = container && container.querySelectorAll
      ? container
      : document.getElementById("sidebar-collection-labels");
    if (target) {
      target.dataset.selectedSlug = cleanSlug;
      target.querySelectorAll(".sidebar-sublink[data-label-slug]").forEach(function (node) {
        var active = node.dataset.labelSlug === cleanSlug;
        node.classList.toggle("active", active);
        node.setAttribute("aria-pressed", active ? "true" : "false");
      });
    }
    if (button) {
      button.classList.add("active");
      button.setAttribute("aria-pressed", "true");
    }
    var galleryTab = document.querySelector('[data-tab="gallery"]');
    if (galleryTab) { galleryTab.click(); }
    document.dispatchEvent(new CustomEvent("broll:label-select", {
      detail: { slug: cleanSlug, label: label || null }
    }));
    var attempts = 0;
    function selectGalleryLabel() {
      var candidates = document.querySelectorAll(
        "#gallery-label-tree [data-label-slug]"
      );
      for (var index = 0; index < candidates.length; index += 1) {
        if (String(candidates[index].dataset.labelSlug || "") === cleanSlug) {
          candidates[index].click();
          return;
        }
      }
      attempts += 1;
      if (attempts <= 4) { setTimeout(selectGalleryLabel, 80); }
    }
    setTimeout(selectGalleryLabel, 0);
  }

  function renderSidebarLabelSublinks(container, labels, opts) {
    var options = opts || {};
    var target = typeof container === "string"
      ? document.getElementById(container)
      : container;
    if (!target) { return null; }
    target.replaceChildren();
    var list = Array.isArray(labels) ? labels.slice() : [];
    var selected = options.selectedSlug || options.selected || "";
    if (Array.isArray(selected)) { selected = selected[0] || ""; }
    selected = String(selected || "");

    if (!list.length) {
      var emptyBtn = el("button", "sidebar-sublink sidebar-sublink-empty", "+ Criar label");
      emptyBtn.type = "button";
      emptyBtn.setAttribute(
        "data-tooltip",
        "Crie uma Label ou Sublabel em Preferências & Taxonomia"
      );
      emptyBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        if (typeof options.onCreateLabel === "function") {
          options.onCreateLabel();
          return;
        }
        var prefsTab = document.querySelector('[data-tab="preferences"]');
        if (prefsTab) { prefsTab.click(); }
        var nameInput = document.getElementById("label-create-name");
        if (nameInput) {
          nameInput.focus();
          if (typeof nameInput.scrollIntoView === "function") {
            nameInput.scrollIntoView({ block: "center" });
          }
        }
      });
      target.appendChild(emptyBtn);
      return target;
    }

    var bySlug = {};
    var order = [];
    list.forEach(function (item) {
      if (!item || !item.slug) { return; }
      var slug = String(item.slug);
      if (bySlug[slug]) { return; }
      bySlug[slug] = { label: item, children: [] };
      order.push(slug);
    });
    var roots = [];
    order.forEach(function (slug) {
      var node = bySlug[slug];
      var parent = node.label.parent_slug ? String(node.label.parent_slug) : "";
      if (parent && bySlug[parent] && parent !== slug) {
        bySlug[parent].children.push(node);
      } else {
        roots.push(node);
      }
    });
    function sortNodes(nodes) {
      nodes.sort(function (left, right) {
        var leftName = String(left.label.name || left.label.slug || "");
        var rightName = String(right.label.name || right.label.slug || "");
        return leftName.localeCompare(rightName, "pt-BR", { sensitivity: "base" });
      });
      nodes.forEach(function (node) { sortNodes(node.children); });
    }
    sortNodes(roots);
    if (!roots.length) { order.forEach(function (slug) { roots.push(bySlug[slug]); }); }

    var visited = {};
    function renderNode(node, depth) {
      var label = node.label;
      var slug = String(label.slug || "");
      if (!slug || visited[slug]) { return; }
      visited[slug] = true;
      var button = document.createElement("button");
      button.type = "button";
      button.className = "sidebar-sublink" + (slug === selected ? " active" : "");
      button.dataset.labelSlug = slug;
      button.dataset.depth = String(depth);
      if (label.full_path) { button.dataset.fullPath = String(label.full_path); }
      button.style.setProperty("--label-depth", String(depth));
      var color = /^#[0-9a-fA-F]{6}$/.test(String(label.color || ""))
        ? String(label.color)
        : "#4f8cff";
      button.style.setProperty("--label-color", color);
      button.setAttribute("aria-pressed", slug === selected ? "true" : "false");
      button.setAttribute(
        "data-tooltip",
        String(label.description || label.name || slug) +
        " · clique para filtrar a Collection · arraste um card aqui para atribuir"
      );
      if (window.__BrollIcons && typeof window.__BrollIcons.svg === "function") {
        button.appendChild(
          window.__BrollIcons.svg(depth > 0 ? "sub_folder" : "folder", 14)
        );
      }
      var dot = el("span", "label-dot");
      dot.style.background = color;
      button.appendChild(dot);
      button.appendChild(el("span", "sidebar-sublink-name", String(label.name || slug)));
      button.appendChild(
        el("span", "label-tree-count", String(Number(label.asset_count || 0)))
      );
      button.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        if (typeof options.onSelect === "function") {
          options.onSelect(slug, label, button);
          return;
        }
        activateSidebarLabel(target, slug, label, button);
      });
      button.addEventListener("dragover", function (event) {
        event.preventDefault();
        if (event.dataTransfer) {
          try { event.dataTransfer.dropEffect = "copy"; } catch (e) { /* opcional */ }
        }
        button.classList.add("drop-target-active");
      });
      button.addEventListener("dragenter", function (event) {
        event.preventDefault();
        button.classList.add("drop-target-active");
      });
      button.addEventListener("dragleave", function (event) {
        if (!event.relatedTarget || !button.contains(event.relatedTarget)) {
          button.classList.remove("drop-target-active");
        }
      });
      button.addEventListener("drop", function (event) {
        event.preventDefault();
        event.stopPropagation();
        button.classList.remove("drop-target-active");
        var payload = parseDraggedAssetEvent(event);
        if (!payload) { return; }
        if (typeof options.onDropLabel === "function") {
          options.onDropLabel(payload, slug, label);
          return;
        }
        assignLabelToDraggedAsset(payload, slug, label);
      });
      target.appendChild(button);
      node.children.forEach(function (child) {
        renderNode(child, depth + 1);
      });
    }
    roots.forEach(function (root) { renderNode(root, 0); });
    order.forEach(function (slug) {
      if (!visited[slug]) { renderNode(bySlug[slug], 0); }
    });
    return target;
  }

  function initSidebarCollectionLabels() {
    var container = document.getElementById("sidebar-collection-labels");
    if (!container) { return Promise.resolve([]); }
    return loadLabels(true).then(function (labels) {
      renderSidebarLabelSublinks(container, labels, {});
      return labels;
    }).catch(function () {
      renderSidebarLabelSublinks(container, [], {});
      return [];
    });
  }

  function createQuickTagPanel(mediaType, currentTags, onToggle) {
    var mt = String(mediaType || "video");
    var tags = Array.isArray(currentTags) ? currentTags.map(String) : [];
    var activeCategory = "related";
    var allCatalog = [];
    var relatedCatalog = [];
    var revision = 0;
    var panel = el("div", "tag-quick-panel");
    var toolbar = el("div", "tag-quick-toolbar");
    var searchInput = document.createElement("input");
    searchInput.type = "search";
    searchInput.className = "tag-quick-search";
    searchInput.placeholder = "Filtrar tags...";
    searchInput.setAttribute("aria-label", "Filtrar tags");
    searchInput.setAttribute("data-tooltip", "Busca instantânea nas tags deste painel");
    var filtersBox = el("div", "tag-quick-filters");
    var optionsBox = el("div", "tag-quick-options");
    var statusEl = el("div", "muted", "Carregando tags...");
    toolbar.appendChild(searchInput);
    toolbar.appendChild(filtersBox);
    panel.appendChild(toolbar);
    panel.appendChild(optionsBox);
    panel.appendChild(statusEl);

    var FILTER_DEFS = [
      { key: "related", label: "Correlatas" },
      { key: "all", label: "Todas" },
      { key: "ent", label: "Entidades" },
      { key: "tema", label: "Temas" },
      { key: "src", label: "Origem" },
      { key: "tecnicas", label: "Técnicas" }
    ];
    var TECNICAS_PREFIXES = [
      "tipo", "uso", "fmt", "orient", "img", "vid", "sfx", "music", "mood"
    ];

    function tagPrefix(tag) {
      var text = String(tag || "");
      var index = text.indexOf(":");
      return index > 0 ? text.slice(0, index) : "outros";
    }

    function activeCatalog() {
      return activeCategory === "related" ? relatedCatalog : allCatalog;
    }

    function categoryMatches(item) {
      var prefix = tagPrefix(item && item.tag);
      if (activeCategory === "related" || activeCategory === "all") { return true; }
      if (activeCategory === "tecnicas") {
        return TECNICAS_PREFIXES.indexOf(prefix) !== -1;
      }
      return prefix === activeCategory;
    }

    function fetchRelated(force) {
      var params = new URLSearchParams();
      params.set("media_type", mt);
      params.set("limit", "40");
      tags.forEach(function (tag) {
        var value = String(tag || "").trim();
        if (value) { params.append("tags", value); }
      });
      return apiFetch("/api/tags/related?" + params.toString())
        .then(function (response) { return response.json(); })
        .then(function (rows) {
          relatedCatalog = normalizeTagCatalog(rows);
          return relatedCatalog;
        })
        .catch(function () {
          if (!force && relatedCatalog.length) { return relatedCatalog; }
          relatedCatalog = allCatalog.slice();
          return relatedCatalog;
        });
    }

    function render() {
      filtersBox.replaceChildren();
      FILTER_DEFS.forEach(function (def) {
        var filterBtn = document.createElement("button");
        filterBtn.type = "button";
        filterBtn.className = "tag-quick-filter" +
          (def.key === activeCategory ? " active" : "");
        filterBtn.textContent = def.label;
        filterBtn.dataset.category = def.key;
        filterBtn.setAttribute(
          "data-tooltip",
          "Filtro de tags: " + def.label
        );
        filterBtn.addEventListener("click", function (event) {
          event.preventDefault();
          event.stopPropagation();
          activeCategory = def.key;
          render();
        });
        filtersBox.appendChild(filterBtn);
      });
      optionsBox.replaceChildren();
      var query = String(searchInput.value || "").trim().toLowerCase();
      var visible = activeCatalog().filter(function (item) {
        if (!categoryMatches(item)) { return false; }
        if (query && String(item.tag || "").toLowerCase().indexOf(query) === -1) {
          return false;
        }
        return true;
      }).slice(0, 40);
      if (!visible.length) {
        optionsBox.appendChild(el(
          "span",
          "muted",
          activeCategory === "related"
            ? "Nenhuma tag correlata para esta classe."
            : "Nenhuma tag disponível para este filtro."
        ));
        return;
      }
      visible.forEach(function (item) {
        var isActive = tags.indexOf(item.tag) !== -1;
        var optionBtn = document.createElement("button");
        optionBtn.type = "button";
        optionBtn.className = "tag-quick-option" + (isActive ? " active" : "");
        optionBtn.dataset.tag = item.tag;
        optionBtn.setAttribute("aria-pressed", isActive ? "true" : "false");
        optionBtn.addEventListener("click", function (event) {
          event.preventDefault();
          event.stopPropagation();
          var wasActive = tags.indexOf(item.tag) !== -1;
          var next = tags.slice();
          if (wasActive) {
            next = next.filter(function (tag) { return tag !== item.tag; });
          } else {
            next.push(item.tag);
          }
          var previous = tags.slice();
          tags = next.slice();
          render();
          var currentRevision = ++revision;
          var result;
          try {
            result = typeof onToggle === "function"
              ? onToggle(item.tag, !wasActive)
              : null;
          } catch (error) {
            tags = previous;
            render();
            toast(error && error.message ? error.message : String(error), "error");
            return;
          }
          if (result && typeof result.then === "function") {
            statusEl.textContent = "Salvando tag...";
            result.then(function (updated) {
              if (currentRevision !== revision) { return; }
              if (Array.isArray(updated)) { tags = updated.map(String); }
              statusEl.textContent = "";
              render();
            }).catch(function (error) {
              if (currentRevision !== revision) { return; }
              tags = previous;
              statusEl.textContent = "";
              render();
              toast(error && error.message ? error.message : String(error), "error");
            });
          } else {
            if (Array.isArray(result)) { tags = result.map(String); }
            statusEl.textContent = "";
            render();
          }
        });
        optionBtn.appendChild(el("span", null, item.tag));
        var count = document.createElement("span");
        count.className = "tag-quick-count";
        count.textContent = String(Number(item.count || 0));
        optionBtn.appendChild(count);
        optionsBox.appendChild(optionBtn);
      });
    }

    function refresh(force) {
      statusEl.textContent = "Carregando tags...";
      var allPromise = loadTags(mt, force === true)
        .then(function (rows) { return normalizeTagCatalog(rows); })
        .catch(function () { return allCatalog.slice(); });
      var relatedPromise = fetchRelated(force === true);
      return Promise.all([allPromise, relatedPromise])
        .then(function (results) {
          allCatalog = results[0];
          relatedCatalog = results[1];
          statusEl.textContent = "";
          render();
          return activeCatalog().slice();
        })
        .catch(function () {
          statusEl.textContent = "Não foi possível carregar as tags.";
          render();
          return [];
        });
    }

    searchInput.addEventListener("input", function () { render(); });
    panel.setCurrentTags = function (nextTags) {
      tags = Array.isArray(nextTags) ? nextTags.map(String) : [];
      render();
    };
    panel.getTags = function () { return tags.slice(); };
    panel.getFilter = function () { return activeCategory; };
    panel.refresh = function (force) { return refresh(force); };
    panel.tagQuickPanel = {
      getTags: panel.getTags,
      getFilter: panel.getFilter,
      setCurrentTags: panel.setCurrentTags,
      refresh: panel.refresh
    };

    render();
    refresh(false);
    return panel;
  }

  function bootUIHelpers() {
    bindHelpPopovers();
    initSidebarCollectionLabels();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootUIHelpers);
  } else {
    bootUIHelpers();
  }

  /* Paleta de comandos (Ctrl+K) */
  var cmdPaletteCommands = null;

  function cmdActivateTab(tabName) {
    var btn = document.querySelector('[data-tab="' + tabName + '"]');
    if (btn) { btn.click(); }
  }

  function cmdActivateSubtab(subtabName) {
    var btn = document.querySelector('[data-subtab="' + subtabName + '"]');
    if (btn) { btn.click(); }
  }

  function cmdOpenStudioKind(kind) {
    cmdActivateTab("ingest");
    cmdActivateSubtab("studio");
    if (window.CardStudio && window.CardStudio.openKind) {
      window.CardStudio.openKind(kind);
    }
  }

  function cmdClickById(id) {
    var node = document.getElementById(id);
    if (node) { node.click(); }
  }

  function cmdCommands() {
    if (cmdPaletteCommands) { return cmdPaletteCommands; }
    var cardKinds = [
      ["tweet", "Tweet / X"],
      ["headline", "Manchete"],
      ["quote", "Citação"],
      ["stat", "Número / KPI"],
      ["comparison", "Comparação"],
      ["chart", "Gráfico"],
      ["code", "Código / Terminal"],
      ["list_timeline", "Lista / Timeline"],
      ["social_comment", "Comentário Social"],
      ["news_brief", "Notícia Resumida"],
      ["lower_third", "Tarja Inferior"],
      ["chapter_title", "Abertura de Capítulo"],
      ["metric_grid", "Grade de Métricas"]
    ];
    cmdPaletteCommands = [
      { label: "Ir para Inbox", keywords: "inbox curadoria fila", run: function () { cmdActivateTab("inbox"); } },
      { label: "Ir para Collection", keywords: "collection galeria assets aprovados", run: function () { cmdActivateTab("gallery"); } },
      { label: "Ir para Ingestão & Criação", keywords: "ingestao urls upload", run: function () { cmdActivateTab("ingest"); } },
      { label: "Ir para Entidades & YouTube", keywords: "entidades youtube descobrir", run: function () { cmdActivateTab("entities"); } },
      { label: "Ir para Roteiro & Sugestões (Kdenlive/MCP)", keywords: "roteiro script srt kdenlive mcp", run: function () { cmdActivateTab("script"); } },
      { label: "Ir para Diagnóstico & Sistema", keywords: "diagnostico sistema doctor manutencao", run: function () { cmdActivateTab("system"); } },
      { label: "Abrir Estúdio de Cards", keywords: "studio cards criar card manual", run: function () { cmdOpenStudioKind("stat"); } },
      { label: "Organizar links por tipo", keywords: "organizar links tipo agrupar urls", run: function () { cmdActivateTab("ingest"); cmdActivateSubtab("urls"); cmdClickById("ingest-group-btn"); } },
      { label: "Exportar Logs", keywords: "logs exportar jsonl txt zip", run: function () { cmdActivateTab("system"); cmdClickById("logs-export-jsonl"); } }
    ];
    cardKinds.forEach(function (pair) {
      var kind = pair[0];
      var label = pair[1];
      cmdPaletteCommands.push({
        label: "Criar card: " + label,
        keywords: ("criar card " + kind + " " + label).toLowerCase(),
        run: function () { cmdOpenStudioKind(kind); }
      });
    });
    return cmdPaletteCommands;
  }

  function cmdPaletteRender(filter) {
    var results = document.getElementById("cmd-palette-results");
    if (!results) { return; }
    results.replaceChildren();
    var query = String(filter || "").trim().toLowerCase();
    cmdCommands().forEach(function (cmd) {
      if (query && (cmd.label + " " + cmd.keywords).toLowerCase().indexOf(query) < 0) {
        return;
      }
      var item = el("button", "cmd-item", cmd.label);
      item.type = "button";
      item.addEventListener("click", function () {
        cmdPaletteClose();
        cmd.run();
      });
      results.appendChild(item);
    });
  }

  function cmdPaletteOpen() {
    var overlay = document.getElementById("cmd-palette");
    var input = document.getElementById("cmd-palette-input");
    if (!overlay) { return; }
    overlay.style.display = "flex";
    cmdPaletteRender(input ? input.value : "");
    if (input) { input.focus(); input.select(); }
  }

  function cmdPaletteClose() {
    var overlay = document.getElementById("cmd-palette");
    if (overlay) { overlay.style.display = "none"; }
  }

  function cmdPaletteToggle() {
    var overlay = document.getElementById("cmd-palette");
    if (!overlay) { return; }
    if (overlay.style.display === "none" || overlay.style.display === "") {
      cmdPaletteOpen();
    } else {
      cmdPaletteClose();
    }
  }

  (function bindCmdPalette() {
    var btn = document.getElementById("cmd-palette-btn");
    if (btn) { btn.addEventListener("click", cmdPaletteToggle); }
    var input = document.getElementById("cmd-palette-input");
    if (input) {
      input.addEventListener("input", function () { cmdPaletteRender(input.value); });
    }
    var overlay = document.getElementById("cmd-palette");
    if (overlay) {
      overlay.addEventListener("click", function (event) {
        if (event.target === overlay) { cmdPaletteClose(); }
      });
    }
    document.addEventListener("keydown", function (event) {
      if ((event.ctrlKey || event.metaKey) && String(event.key).toLowerCase() === "k") {
        event.preventDefault();
        cmdPaletteToggle();
        return;
      }
      if (event.key === "Escape") { cmdPaletteClose(); }
    });
  })();

  window.__BrollUI = {
    $: $,
    el: el,
    getToken: getToken,
    mediaUrl: mediaUrl,
    parseTags: parseTags,
    ALLOWED_TAG_PREFIXES: ALLOWED_TAG_PREFIXES,
    TAG_PATTERN: TAG_PATTERN,
    coerceTag: coerceTag,
    validateTags: validateTags,
    formatApiError: formatApiError,
    toast: toast,
    apiFetch: apiFetch,
    withLoading: withLoading,
    confirmDialog: confirmDialog,
    JobsDock: JobsDock,
    refreshBadges: refreshBadges,
    wallpaperUrl: wallpaperUrl,
    loadWallpapers: loadWallpapers,
    refreshWallpaperSelects: refreshWallpaperSelects,
    wallpaperConfigFromControls: wallpaperConfigFromControls,
    openAssetDrawer: openAssetDrawer,
    closeAssetDrawer: closeAssetDrawer,
    openVideoModal: openVideoModal,
    closeVideoModal: closeVideoModal,
    loadLabels: loadLabels,
    getLabels: getLabels,
    createLabelPicker: createLabelPicker,
    createTagChipEditor: createTagChipEditor,
    loadTags: loadTags,
    invalidateTags: invalidateTags,
    generateBrollFromAsset: generateBrollFromAsset,
    createGenerateBrollButton: createGenerateBrollButton,
    bindHelpPopovers: bindHelpPopovers,
    renderLabelTree: renderLabelTree,
    renderSidebarLabelSublinks: renderSidebarLabelSublinks,
    createQuickTagPanel: createQuickTagPanel,
    CmdPalette: {
      open: cmdPaletteOpen,
      close: cmdPaletteClose,
      toggle: cmdPaletteToggle,
      render: cmdPaletteRender
    },
  };
})();
