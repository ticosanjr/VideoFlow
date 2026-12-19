/* broll-factory UI modular (vanilla JS, offline, DOM seguro via textContent). */
(function () {
  "use strict";

  var state = {
    mediaType: "video",
    assets: [],
    activeIndex: 0,
    labels: [],
    galleryLabels: [],
    galleryPage: 0,
    galleryLimit: 20,
    galleryTotal: 0,
    ingestRecipes: [],
    ingestDefaultRecipe: "",
    ingestLabels: [],
    styleVariants: [],
    linkRecipes: {},
    lastPlan: null,
    lastSuggestionReport: null,
    systemLoaded: false
  };
  var ingestLabelsPickerInstance = null;

  var UI = window.__BrollUI;
  var $ = UI.$;
  var el = UI.el;
  var toast = UI.toast;
  var getToken = UI.getToken;
  var apiFetch = UI.apiFetch;
  var mediaUrl = UI.mediaUrl;
  var parseTags = UI.parseTags;

  function addSvgIcon(node, iconName, size) {
    if (!node || !iconName) { return node; }
    if (window.__BrollIcons && typeof window.__BrollIcons.svg === "function") {
      var icon = window.__BrollIcons.svg(iconName, Number(size) > 0 ? Number(size) : 15);
      node.insertBefore(icon, node.firstChild);
    }
    return node;
  }

  function iconButton(className, iconName, text, tooltip) {
    var button = document.createElement("button");
    button.type = "button";
    if (className) { button.className = className; }
    addSvgIcon(button, iconName, 15);
    if (text) { button.appendChild(document.createTextNode(String(text))); }
    if (tooltip) { button.setAttribute("data-tooltip", String(tooltip)); }
    return button;
  }

  function setButtonLabel(button, iconName, text, tooltip) {
    if (!button) { return button; }
    button.replaceChildren();
    addSvgIcon(button, iconName, 15);
    button.appendChild(document.createTextNode(String(text || "")));
    if (tooltip) { button.setAttribute("data-tooltip", String(tooltip)); }
    return button;
  }

  function iconBadge(className, iconName, text, tooltip) {
    var badge = el("span", className, String(text || ""));
    addSvgIcon(badge, iconName, 12);
    if (tooltip) { badge.setAttribute("data-tooltip", String(tooltip)); }
    return badge;
  }

  /* ---------------- abas ---------------- */

  function showTabPanel(name) {
    document.querySelectorAll(".tab-btn").forEach(function (btn) {
      btn.classList.toggle("active", btn.getAttribute("data-tab") === name);
    });
    document.querySelectorAll(".tab-panel").forEach(function (panel) {
      panel.classList.toggle("active", panel.id === "tab-" + name);
    });
  }

  function activateTab(name) {
    showTabPanel(name);
    if (name === "inbox") { loadQueue().catch(function (e) { toast(e.message); }); }
    if (name === "gallery") {
      renderGalleryLabelsBar();
      UI.loadLabels().then(function (labels) {
        state.labels = Array.isArray(labels) ? labels : [];
        renderGalleryLabelsBar();
        renderLabelParentSelect();
        renderLabelsManager();
        renderSidebarCollectionLabels();
      }).catch(function () {});
      loadGalleryTagSuggestions();
      loadGallery(0).catch(function (e) { toast(e.message); });
    }
    if (name === "preferences") {
      UI.loadLabels().then(function (labels) {
        state.labels = Array.isArray(labels) ? labels : [];
        renderGalleryLabelsBar();
        renderLabelParentSelect();
        renderLabelsManager();
        renderSidebarCollectionLabels();
      }).catch(function () {});
      loadTagsManager(true);
      loadPreferencesWallpapers(false).catch(function () {});
    }
    if (name === "ingest") { loadIngestRecipes(); }
    if (name === "system") {
      if (!state.systemLoaded) {
        state.systemLoaded = true;
        loadSystem().catch(function (e) { toast(e.message); });
      } else {
        loadLogs().catch(function (e) { toast(e.message); });
      }
    }
  }

  document.querySelectorAll(".tab-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      activateTab(btn.getAttribute("data-tab") || "inbox");
    });
  });

  /* ---------------- sub-abas (ingestão e roteiro) ---------------- */

  document.querySelectorAll('#tab-ingest .subtab-btn').forEach(function (btn) {
    btn.addEventListener("click", function () {
      var name = btn.getAttribute("data-subtab") || "urls";
      document.querySelectorAll('#tab-ingest .subtab-btn').forEach(function (b) {
        b.classList.toggle("active", b === btn);
      });
      document.querySelectorAll('#tab-ingest .subtab-panel').forEach(function (panel) {
        panel.classList.toggle("active", panel.id === "subtab-" + name);
      });
    });
  });

  function switchScriptTab(name) {
    document.querySelectorAll(".script-subtab-btn").forEach(function (b) {
      b.classList.toggle("active", b.getAttribute("data-script-tab") === name);
    });
    ["matched", "gaps", "sfx", "music"].forEach(function (tabName) {
      var panel = $("script-panel-" + tabName);
      if (!panel) { return; }
      if (tabName === "matched") {
        panel.style.display = name === "matched" ? "" : "none";
      } else {
        panel.classList.toggle("active", tabName === name);
      }
    });
  }

  document.querySelectorAll(".script-subtab-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      switchScriptTab(btn.getAttribute("data-script-tab") || "matched");
    });
  });

  /* ---------------- inbox ---------------- */

  var queueEl = $("queue");

  function visibleInboxCards() {
    return Array.prototype.slice.call(queueEl.querySelectorAll(".card")).filter(
      function (node) { return node.dataset.exiting !== "1"; }
    );
  }

  function activeAsset() {
    var asset = state.assets[state.activeIndex] || null;
    if (!asset) { return null; }
    var cardNode = queueEl.querySelector('.card[data-asset-id="' + asset.id + '"]');
    if (!cardNode || cardNode.dataset.exiting !== "1") { return asset; }
    for (var i = 0; i < state.assets.length; i += 1) {
      var candidate = state.assets[i];
      var candidateNode = queueEl.querySelector(
        '.card[data-asset-id="' + candidate.id + '"]'
      );
      if (candidateNode && candidateNode.dataset.exiting === "1") { continue; }
      state.activeIndex = i;
      return candidate;
    }
    return null;
  }

  function setActive(index) {
    state.activeIndex = Math.max(0, Math.min(index, Math.max(0, state.assets.length - 1)));
    var cards = visibleInboxCards();
    cards.forEach(function (node, i) {
      node.classList.toggle("active", i === state.activeIndex);
    });
  }

  function refreshInboxSelectedCount() {
    var label = $("inbox-selected-count");
    if (!label) { return; }
    var count = queueEl.querySelectorAll(".batch-select:checked").length;
    label.textContent = count + " selecionado(s)";
  }

  function moveActive(delta) {
    var next = Math.max(
      0,
      Math.min(state.activeIndex + delta, Math.max(0, state.assets.length - 1))
    );
    setActive(next);
    var node = visibleInboxCards()[next];
    if (node && node.scrollIntoView) { node.scrollIntoView({ block: "nearest" }); }
  }

  async function act(assetId, action, query, method) {
    var url = "/api/assets/" + assetId + "/" + action + (query || "");
    var response = await apiFetch(url, { method: method || "POST" });
    return response.json();
  }

  async function approve(asset) {
    if (!asset || asset._removing || asset._exiting) { return; }
    var cardNode = queueEl.querySelector('.card[data-asset-id="' + asset.id + '"]');
    if (cardNode && cardNode.dataset.exiting === "1") { return; }
    asset._removing = true;
    try {
      await act(asset.id, "approve");
    } catch (error) {
      asset._removing = false;
      throw error;
    }
    removeActive(asset, "approve");
    toast("Asset aprovado.", "success");
    UI.refreshBadges();
  }

  async function reject(asset, deleteFile) {
    if (!asset || asset._removing || asset._exiting) { return; }
    var cardNode = queueEl.querySelector('.card[data-asset-id="' + asset.id + '"]');
    if (cardNode && cardNode.dataset.exiting === "1") { return; }
    var shouldDelete = deleteFile !== false;
    asset._removing = true;
    try {
      await act(asset.id, "reject", shouldDelete ? "?delete_file=true" : "");
    } catch (error) {
      asset._removing = false;
      throw error;
    }
    removeActive(asset, "reject");
    toast(shouldDelete ? "Asset rejeitado e apagado." : "Asset rejeitado.", "success");
    UI.refreshBadges();
  }

  function animateRemoveCard(cardEl, kind) {
    return new Promise(function (resolve) {
      if (!cardEl) { resolve(); return; }
      if (cardEl.dataset.exiting === "1") { resolve(); return; }
      var rejectKind = kind === "reject";
      var startHeight = Math.max(0, cardEl.scrollHeight || 0);
      cardEl.style.overflow = "hidden";
      cardEl.style.transition =
        "opacity 320ms ease, transform 320ms ease, max-height 320ms ease, " +
        "margin 320ms ease, padding 320ms ease";
      cardEl.style.maxHeight = startHeight + "px";
      cardEl.dataset.exiting = "1";
      cardEl.classList.remove("active");
      cardEl.classList.add(rejectKind ? "exiting-reject" : "exiting-approve");
      var badge = iconBadge(
        "exiting-badge",
        rejectKind ? "reject" : "approve",
        rejectKind ? "Rejeitado" : "Aprovado",
        rejectKind ? "Asset rejeitado" : "Asset aprovado"
      );
      badge.setAttribute("aria-hidden", "true");
      cardEl.appendChild(badge);
      var finish = function () {
        cardEl.style.opacity = "0";
        cardEl.style.transform = rejectKind ? "translateX(-24px)" : "translateX(24px)";
        cardEl.style.maxHeight = "0px";
        cardEl.style.marginTop = "0px";
        cardEl.style.marginBottom = "0px";
        cardEl.style.paddingTop = "0px";
        cardEl.style.paddingBottom = "0px";
      };
      if (typeof window.requestAnimationFrame === "function") {
        window.requestAnimationFrame(finish);
      } else {
        finish();
      }
      window.setTimeout(function () {
        cardEl.remove();
        resolve();
      }, 320);
    });
  }

  function removeActive(asset, kind) {
    var targetAsset = asset || activeAsset();
    if (!targetAsset) { return; }
    var index = -1;
    for (var i = 0; i < state.assets.length; i += 1) {
      if (String(state.assets[i].id) === String(targetAsset.id)) {
        index = i;
        break;
      }
    }
    if (index === -1) { return; }
    targetAsset._exiting = true;
    state.assets.splice(index, 1);
    if (state.activeIndex > index) { state.activeIndex -= 1; }
    state.activeIndex = Math.max(
      0,
      Math.min(state.activeIndex, Math.max(0, state.assets.length - 1))
    );
    var cardEl = queueEl.querySelector('.card[data-asset-id="' + targetAsset.id + '"]');
    if (cardEl) {
      cardEl.classList.remove("active");
      animateRemoveCard(cardEl, kind || "approve").then(function () {
        if (!state.assets.length) { renderQueue(); }
      });
    } else if (!state.assets.length) {
      renderQueue();
    }
    setActive(state.activeIndex);
    refreshInboxSelectedCount();
  }

  function openAssetPreview(asset) {
    if (!asset || typeof UI.openVideoModal !== "function") { return; }
    UI.openVideoModal(asset, {
      onApprove: function () { return approve(asset); },
      onReject: async function (deleteFile) {
        if (deleteFile) {
          var confirmed = await UI.confirmDialog({
            title: "Rejeitar e apagar",
            message: "Rejeitar o asset #" + asset.id + " e apagar os arquivos do disco?",
            confirmLabel: "Apagar",
            danger: true,
          });
          if (!confirmed) { return false; }
        }
        await reject(asset, Boolean(deleteFile));
        return true;
      },
    });
  }

  function queueSelectedIds() {
    if (!queueEl) { return []; }
    return Array.from(queueEl.querySelectorAll(".batch-select:checked")).map(
      function (input) { return Number(input.value); }
    );
  }

  function queueNextAssetId(assetId) {
    for (var i = 0; i < state.assets.length; i += 1) {
      if (String(state.assets[i].id) === String(assetId)) {
        var next = state.assets[i + 1];
        return next ? next.id : null;
      }
    }
    return null;
  }

  function applyCopiedRecordsToState(result) {
    var updated = result && Array.isArray(result.updated) ? result.updated : [];
    updated.forEach(function (record) {
      var target = null;
      state.assets.forEach(function (item) {
        if (String(item.id) === String(record.id)) { target = item; }
      });
      if (!target) { return; }
      if (Array.isArray(record.tags)) { target.tags = record.tags; }
      if (Array.isArray(record.labels)) { target.labels = record.labels; }
      if (typeof record.title === "string") { target.title = record.title; }
      if (typeof record.description === "string") {
        target.description = record.description;
      }
      if (record.source_url !== undefined) { target.source_url = record.source_url; }
    });
  }

  function cardFor(asset, index) {
    var Curation = window.__BrollCuration;
    if (!Curation || typeof Curation.createAssetCard !== "function") {
      var fallback = el("article", "card", "#" + asset.id + " " + (asset.title || ""));
      fallback.dataset.assetId = String(asset.id);
      return fallback;
    }
    var card = Curation.createAssetCard(asset, {
      mode: "curation",
      active: index === state.activeIndex,
      labels: state.labels || [],
      getNextAssetId: queueNextAssetId,
      getSelectedAssetIds: queueSelectedIds,
      onSelectionChange: refreshInboxSelectedCount,
      onApprove: function (target) { return approve(target); },
      onReject: function (target) { return reject(target, true); },
      onCopied: function (result) {
        applyCopiedRecordsToState(result);
        renderQueue();
      },
      onChanged: function () {
        return loadQueuePreservingSelection().catch(function () {});
      }
    });
    card.addEventListener("mouseenter", function () { setActive(index); });
    card.addEventListener("click", function () { setActive(index); });
    return card;
  }

  function renderQueue() {
    queueEl.replaceChildren();
    if (!state.assets.length) {
      var emptyBox = el("div", "empty");
      var emptyMessage = el("div", null, "Curadoria vazia. Ingira URLs na aba Criação & Ingestão.");
      emptyBox.appendChild(emptyMessage);
      var gotoIngestBtn = iconButton(
        null,
        "upload",
        "Ir para Criação & Ingestão",
        "Abre a aba de Criação & Ingestão para alimentar a biblioteca"
      );
      gotoIngestBtn.addEventListener("click", function () { activateTab("ingest"); });
      emptyBox.appendChild(gotoIngestBtn);
      queueEl.appendChild(emptyBox);
      refreshInboxSelectedCount();
      return;
    }
    state.assets.forEach(function (asset, index) {
      queueEl.appendChild(cardFor(asset, index));
    });
    refreshInboxSelectedCount();
  }

  function queueLabelFor(mediaType) {
    if (mediaType === "image") { return "Fila de imagens (inbox)"; }
    if (mediaType === "video") { return "Fila do inbox"; }
    return "Fila de áudio (inbox)";
  }

  async function loadQueue() {
    if (UI.loadLabels) {
      try { state.labels = await UI.loadLabels(); } catch (e) { state.labels = state.labels || []; }
    }
    var response = await apiFetch(
      "/api/assets?status=inbox&media_type=" + state.mediaType + "&limit=100"
    );
    state.assets = await response.json();
    state.activeIndex = 0;
    var queueLabel = $("queue-label");
    if (queueLabel) { queueLabel.textContent = queueLabelFor(state.mediaType); }
    renderQueue();
    UI.refreshBadges();
  }

  async function loadQueuePreservingSelection() {
    if (UI.getLabels) { state.labels = UI.getLabels(); }
    var selectedIds = {};
    queueEl.querySelectorAll(".batch-select:checked").forEach(function (input) {
      selectedIds[String(input.value)] = true;
    });
    var previousActive = activeAsset();
    var activeId = previousActive ? String(previousActive.id) : null;
    var response = await apiFetch(
      "/api/assets?status=inbox&media_type=" + state.mediaType + "&limit=100"
    );
    var fetched = await response.json();
    var existingCards = Array.prototype.slice.call(
      queueEl.querySelectorAll(".card")
    );
    if (!existingCards.length) {
      state.assets = fetched;
      var foundIndex = 0;
      if (activeId) {
        for (var idx = 0; idx < fetched.length; idx += 1) {
          if (String(fetched[idx].id) === activeId) { foundIndex = idx; break; }
        }
      }
      state.activeIndex = foundIndex;
      renderQueue();
    } else {
      var existingById = {};
      existingCards.forEach(function (node) {
        existingById[String(node.dataset.assetId)] = node;
      });
      var fetchedIds = {};
      fetched.forEach(function (item) { fetchedIds[String(item.id)] = true; });
      existingCards.forEach(function (node) {
        if (!fetchedIds[String(node.dataset.assetId)]) { node.remove(); }
      });
      var newAssets = fetched.filter(function (item) {
        return !existingById[String(item.id)];
      });
      for (var newIndex = newAssets.length - 1; newIndex >= 0; newIndex -= 1) {
        var newAsset = newAssets[newIndex];
        queueEl.insertBefore(cardFor(newAsset, 0), queueEl.firstChild);
      }
      state.assets = fetched;
      var nextActiveIndex = 0;
      if (activeId) {
        for (var scan = 0; scan < fetched.length; scan += 1) {
          if (String(fetched[scan].id) === activeId) {
            nextActiveIndex = scan;
            break;
          }
        }
      }
      state.activeIndex = nextActiveIndex;
      var currentCards = Array.prototype.slice.call(
        queueEl.querySelectorAll(".card")
      );
      if (!currentCards.length) {
        renderQueue();
      } else {
        currentCards.forEach(function (node, cardIndex) {
          node.classList.toggle("active", cardIndex === state.activeIndex);
        });
      }
    }
    queueEl.querySelectorAll(".batch-select").forEach(function (input) {
      input.checked = Boolean(selectedIds[String(input.value)]);
    });
    var selectAllBox = $("select-all-assets");
    if (selectAllBox) {
      var boxes = queueEl.querySelectorAll(".batch-select");
      selectAllBox.checked = boxes.length > 0 && Array.prototype.every.call(
        boxes,
        function (box) { return box.checked; }
      );
    }
    refreshInboxSelectedCount();
    await UI.refreshBadges();
  }

  document.querySelectorAll(".mode-btn").forEach(function (button) {
    button.addEventListener("click", async function () {
      state.mediaType = button.getAttribute("data-media-type") || "video";
      document.querySelectorAll(".mode-btn").forEach(function (b) {
        b.classList.toggle("secondary", b !== button);
      });
      var queueLabel = $("queue-label");
      if (queueLabel) { queueLabel.textContent = queueLabelFor(state.mediaType); }
      try { await loadQueue(); } catch (e) { toast(e.message); }
    });
  });

  var selectAll = $("select-all-assets");
  if (selectAll) {
    selectAll.addEventListener("change", function () {
      queueEl.querySelectorAll(".batch-select").forEach(function (box) {
        box.checked = selectAll.checked;
      });
      refreshInboxSelectedCount();
    });
  }

  async function batchStatus(status, deleteFiles) {
    var ids = Array.from(queueEl.querySelectorAll(".batch-select:checked")).map(function (input) {
      return Number(input.value);
    });
    if (!ids.length) { throw new Error("Nenhum item selecionado"); }
    var response = await apiFetch("/api/assets/batch-status", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ asset_ids: ids, status: status, delete_files: deleteFiles })
    });
    var result = await response.json();
    toast("Atualizados: " + result.updated.length + " · Ausentes: " + result.missing.length);
    await loadQueue();
  }

  var batchApproveBtn = $("batch-approve-btn");
  if (batchApproveBtn) {
    batchApproveBtn.addEventListener("click", function () {
      batchStatus("approved", false).catch(function (e) { toast(e.message); });
    });
  }
  var batchRejectBtn = $("batch-reject-btn");
  if (batchRejectBtn) {
    batchRejectBtn.addEventListener("click", function () {
      batchStatus("rejected", false).catch(function (e) { toast(e.message, "error"); });
    });
  }
  var batchDeleteBtn = $("batch-delete-btn");
  if (batchDeleteBtn) {
    batchDeleteBtn.addEventListener("click", async function () {
      var selectedCount = queueEl.querySelectorAll(".batch-select:checked").length;
      if (!selectedCount) { toast("Nenhum item selecionado", "warn"); return; }
      var confirmed = await UI.confirmDialog({
        title: "Rejeitar e apagar selecionados",
        message:
          "Rejeitar " + selectedCount + " item(ns) e apagar os arquivos do disco?",
        confirmLabel: "Apagar",
        danger: true,
      });
      if (!confirmed) { return; }
      batchStatus("rejected", true).catch(function (e) { toast(e.message, "error"); });
    });
  }

  /* ---------------- jobs (polling compartilhado) ---------------- */

  function pollJob(jobId, ui, onDone, onProgress) {
    return UI.JobsDock.track(jobId, "Job", ui, onDone, onProgress);
  }

  function handleJobProgress() {
    return loadQueuePreservingSelection()
      .then(function () { return UI.refreshBadges(); })
      .catch(function () {});
  }

  function parseIngestUrls() {
    var box = $("ingest-urls");
    return box ? box.value.split(/\s+/).filter(Boolean) : [];
  }

  function loadIngestRecipes() {
    return apiFetch("/api/recipes")
      .then(function (response) { return response.json(); })
      .then(function (data) {
        state.ingestRecipes = Array.isArray(data) ? data : [];
        renderRecipePills();
        return state.ingestRecipes;
      })
      .catch(function () { return state.ingestRecipes; });
  }

  function renderRecipePills() {
    var bar = $("ingest-recipe-bar");
    if (!bar) { return; }
    bar.replaceChildren();
    var recipes = state.ingestRecipes || [];
    if (!recipes.length) {
      bar.appendChild(el("span", "muted", "Nenhuma receita disponível."));
      return;
    }
    recipes.forEach(function (recipe) {
      var slug = String(recipe && recipe.slug ? recipe.slug : "");
      if (!slug) { return; }
      var tooltip = String(recipe.description || recipe.name || slug);
      var pill = document.createElement("button");
      pill.type = "button";
      pill.className =
        "recipe-pill" + (state.ingestDefaultRecipe === slug ? " active" : "");
      pill.dataset.recipeSlug = slug;
      pill.textContent = String(recipe.name || slug);
      pill.title = tooltip;
      pill.setAttribute("data-tooltip", tooltip);
      pill.addEventListener("click", function () {
        state.ingestDefaultRecipe = slug;
        renderRecipePills();
        applyRecipeToIngestControls(recipe.config || {});
        toast("Receita aplicada: " + String(recipe.name || slug), "success");
      });
      bar.appendChild(pill);
    });
    renderIngestStyleVariantControls();
  }

  function setupIngestMultiStyleControls() {
    var bar = $("ingest-recipe-bar");
    if (!bar || !bar.parentNode || $("ingest-multi-style-row")) { return; }
    var row = el("div", "row ingest-multi-style-row");
    row.id = "ingest-multi-style-row";
    row.appendChild(
      el("span", "muted", "Estilos múltiplos por URL (style_variants):")
    );
    var select = document.createElement("select");
    select.id = "ingest-style-variants";
    select.multiple = true;
    select.size = 4;
    select.setAttribute(
      "data-tooltip",
      "Selecione 2 ou mais estilos/receitas para gerar variações de cada URL"
    );
    select.addEventListener("change", function () {
      state.styleVariants = Array.from(select.selectedOptions || []).map(
        function (option) { return option.value; }
      );
      syncIngestStyleVariantControls();
    });
    row.appendChild(select);
    var checksBox = el("div", "ingest-style-variant-checks");
    checksBox.id = "ingest-style-variant-checks";
    row.appendChild(checksBox);
    var randomLabel = document.createElement("label");
    randomLabel.className = "check";
    randomLabel.setAttribute(
      "data-tooltip",
      "Aplica randomize_site_config por URL com seed determinística"
    );
    var randomCheck = document.createElement("input");
    randomCheck.type = "checkbox";
    randomCheck.id = "ingest-randomize-styles";
    randomLabel.appendChild(randomCheck);
    randomLabel.appendChild(
      document.createTextNode(" Aleatorizar estilos por recurso")
    );
    row.appendChild(randomLabel);
    var randomBtn = document.createElement("button");
    randomBtn.type = "button";
    randomBtn.id = "ingest-randomize-btn";
    randomBtn.className = "secondary";
    randomBtn.setAttribute("aria-pressed", "false");
    randomBtn.setAttribute(
      "data-tooltip",
      "Ativa/desativa a aleatorização de estilos por recurso no lote"
    );
    if (window.__BrollIcons && typeof window.__BrollIcons.svg === "function") {
      randomBtn.appendChild(window.__BrollIcons.svg("dice", 15));
    }
    randomBtn.appendChild(document.createTextNode(" Estilo Aleatório"));
    function syncRandomUi() {
      randomBtn.setAttribute(
        "aria-pressed",
        randomCheck.checked ? "true" : "false"
      );
      randomBtn.classList.toggle("active", randomCheck.checked);
      randomBtn.classList.toggle("secondary", !randomCheck.checked);
    }
    randomCheck.addEventListener("change", syncRandomUi);
    randomBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      randomCheck.checked = !randomCheck.checked;
      syncRandomUi();
      toast(
        randomCheck.checked
          ? "Aleatorização de estilos ativada por recurso."
          : "Aleatorização de estilos desativada.",
        "info"
      );
    });
    row.appendChild(randomBtn);
    bar.parentNode.insertBefore(row, bar.nextSibling);
    renderIngestStyleVariantControls();
  }

  function syncIngestStyleVariantControls() {
    var select = $("ingest-style-variants");
    if (select) {
      Array.prototype.forEach.call(select.options, function (option) {
        option.selected = state.styleVariants.indexOf(option.value) !== -1;
      });
    }
    var checks = document.querySelectorAll(
      "#ingest-style-variant-checks .style-variant-checkbox"
    );
    Array.prototype.forEach.call(checks, function (checkbox) {
      checkbox.checked = state.styleVariants.indexOf(String(checkbox.value)) !== -1;
    });
    var row = $("ingest-multi-style-row");
    if (row) {
      var hasVariants = (state.styleVariants || []).length > 0;
      row.classList.toggle("has-selection", hasVariants);
      row.classList.toggle("active", hasVariants);
    }
  }

  function renderIngestStyleVariantControls() {
    var select = $("ingest-style-variants");
    var checksBox = $("ingest-style-variant-checks");
    if (!select || !checksBox) { return; }
    var recipes = state.ingestRecipes || [];
    var validSlugs = {};
    select.replaceChildren();
    checksBox.replaceChildren();
    recipes.forEach(function (recipe) {
      var slug = String(recipe && recipe.slug ? recipe.slug : "");
      if (!slug) { return; }
      validSlugs[slug] = true;
      var name = String(recipe.name || slug);
      var option = document.createElement("option");
      option.value = slug;
      option.textContent = name;
      option.selected = state.styleVariants.indexOf(slug) !== -1;
      select.appendChild(option);
      var label = document.createElement("label");
      label.className = "check style-variant-item";
      label.setAttribute("data-tooltip", String(recipe.description || name));
      var checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.id = "ingest-style-variant-" + slug;
      checkbox.className = "style-variant-checkbox";
      checkbox.value = slug;
      checkbox.setAttribute("data-recipe-slug", slug);
      checkbox.setAttribute("data-style-variant", slug);
      checkbox.setAttribute("aria-label", "Estilo " + name);
      checkbox.checked = state.styleVariants.indexOf(slug) !== -1;
      checkbox.addEventListener("change", function () {
        var current = (state.styleVariants || []).slice();
        var index = current.indexOf(slug);
        if (checkbox.checked && index === -1) {
          current.push(slug);
        } else if (!checkbox.checked && index !== -1) {
          current.splice(index, 1);
        }
        state.styleVariants = current;
        syncIngestStyleVariantControls();
      });
      label.appendChild(checkbox);
      label.appendChild(document.createTextNode(" " + name));
      checksBox.appendChild(label);
    });
    state.styleVariants = (state.styleVariants || []).filter(function (slug) {
      return Boolean(validSlugs[slug]);
    });
    syncIngestStyleVariantControls();
  }

  function setIngestControlValue(id, value) {
    var node = $(id);
    if (!node || value === undefined || value === null) { return; }
    if (node.type === "checkbox") {
      node.checked = Boolean(value);
      return;
    }
    node.value = String(value);
  }

  function applyRecipeToIngestControls(config) {
    var cfg = config && typeof config === "object" ? config : {};
    var aliases = {
      duration_sec: "ingest-site-duration",
      camera_preset: "ingest-site-camera",
      scroll_mode: "ingest-site-scroll",
      window_fit: "ingest-site-window-fit",
      dedup_mode: "ingest-site-dedup-mode",
      scroll_easing: "ingest-scroll-easing",
      camera_easing: "ingest-camera-easing",
      zoom_easing: "ingest-zoom-easing",
      zoom_start: "ingest-zoom-start",
      zoom_end: "ingest-zoom-end",
      viewport_mode: "ingest-viewport-mode",
      aspect_preset: "ingest-site-aspect",
      show_chrome: "ingest-show-chrome",
      animated: "ingest-site-animated",
      enable_3d: "ingest-site-3d",
      enable_highlight: "ingest-site-highlight",
      page_zoom: "ingest-page-zoom",
      window_distance: "ingest-window-distance",
    };
    Object.keys(aliases).forEach(function (key) {
      if (Object.prototype.hasOwnProperty.call(cfg, key)) {
        setIngestControlValue(aliases[key], cfg[key]);
      }
    });
    if (Object.prototype.hasOwnProperty.call(cfg, "alpha")) {
      setIngestControlValue("ingest-alpha", cfg.alpha);
    }
    if (cfg.wallpaper && typeof cfg.wallpaper === "object") {
      setIngestControlValue("ingest-wallpaper-mode", cfg.wallpaper.mode);
      setIngestControlValue("ingest-wallpaper-preset", cfg.wallpaper.preset);
      setIngestControlValue("ingest-wallpaper-color-a", cfg.wallpaper.color_a);
      setIngestControlValue("ingest-wallpaper-color-b", cfg.wallpaper.color_b);
      if (cfg.wallpaper.mode === "transparent") {
        setIngestControlValue("ingest-alpha", true);
      }
    }
    if (
      Array.isArray(cfg.labels)
      && ingestLabelsPickerInstance
      && typeof ingestLabelsPickerInstance.setSelected === "function"
    ) {
      ingestLabelsPickerInstance.setSelected(cfg.labels);
      state.ingestLabels = cfg.labels.slice();
    }
  }

  function setupIngestLabelsPicker() {
    var box = $("ingest-labels-picker");
    if (!box) { return; }
    box.replaceChildren();
    ingestLabelsPickerInstance = UI.createLabelPicker({
      labels: UI.getLabels ? UI.getLabels() : [],
      selected: state.ingestLabels.slice(),
      onChange: function (nextLabels) {
        state.ingestLabels = nextLabels.slice();
        return state.ingestLabels.slice();
      },
    });
    box.appendChild(ingestLabelsPickerInstance);
  }

  function buildSiteConfigFromUi() {
    var durationInput = $("ingest-site-duration");
    var zoomStartInput = $("ingest-zoom-start");
    var zoomEndInput = $("ingest-zoom-end");
    var chromeInput = $("ingest-show-chrome");
    var pageZoomInput = $("ingest-page-zoom");
    var windowDistanceSelect = $("ingest-window-distance");
    var pageZoomValue = Number(
      pageZoomInput && pageZoomInput.value ? pageZoomInput.value : 1.08
    );
    if (!isFinite(pageZoomValue)) { pageZoomValue = 1.08; }
    var wallpaper = UI.wallpaperConfigFromControls
      ? UI.wallpaperConfigFromControls("ingest")
      : {
          mode: ($("ingest-wallpaper-mode") || {}).value || "preset",
          preset: ($("ingest-wallpaper-preset") || {}).value || "studio_dark",
          color_a: ($("ingest-wallpaper-color-a") || {}).value || "#0b1220",
          color_b: ($("ingest-wallpaper-color-b") || {}).value || "#1e293b",
          angle_deg: 135.0,
          image_name: ($("ingest-wallpaper-image") || {}).value || null
        };
    return {
      duration_sec: Number(durationInput && durationInput.value ? durationInput.value : 8),
      camera_preset: ($("ingest-site-camera") || {}).value || "gentle_orbit",
      scroll_mode: ($("ingest-site-scroll") || {}).value || "down",
      window_fit: ($("ingest-site-window-fit") || {}).value || "fill",
      window_distance: (windowDistanceSelect && windowDistanceSelect.value) || "close",
      page_zoom: pageZoomValue,
      dedup_mode: ($("ingest-site-dedup-mode") || {}).value || "per_anchor",
      animated: Boolean($("ingest-site-animated") && $("ingest-site-animated").checked),
      enable_3d: Boolean($("ingest-site-3d") && $("ingest-site-3d").checked),
      enable_scroll: true,
      enable_highlight: Boolean(
        $("ingest-site-highlight") && $("ingest-site-highlight").checked
      ),
      scroll_easing: ($("ingest-scroll-easing") || {}).value || "slow_fast_slow",
      camera_easing: ($("ingest-camera-easing") || {}).value || "ease_in_out_cubic",
      zoom_easing: ($("ingest-zoom-easing") || {}).value || "ease_in_out_sine",
      zoom_start: Number(zoomStartInput && zoomStartInput.value ? zoomStartInput.value : 1.0),
      zoom_end: Number(zoomEndInput && zoomEndInput.value ? zoomEndInput.value : 1.06),
      viewport_mode: ($("ingest-viewport-mode") || {}).value || "desktop",
      aspect_preset: ($("ingest-site-aspect") || {}).value || "landscape_16_9",
      show_chrome: chromeInput ? Boolean(chromeInput.checked) : true,
      wallpaper: wallpaper,
    };
  }

  var ingestSaveRecipeBtn = $("ingest-save-recipe-btn");
  if (ingestSaveRecipeBtn) {
    ingestSaveRecipeBtn.addEventListener("click", function () {
      var nameInput = $("ingest-recipe-name");
      var slugInput = $("ingest-recipe-slug");
      var nameValue = nameInput ? String(nameInput.value || "").trim() : "";
      var slugValue = slugInput ? String(slugInput.value || "").trim() : "";
      if (!nameValue || !slugValue) {
        toast("Informe nome e slug para salvar a receita.", "error");
        return;
      }
      var recipeConfig = buildSiteConfigFromUi();
      recipeConfig.alpha = Boolean($("ingest-alpha") && $("ingest-alpha").checked);
      UI.withLoading(ingestSaveRecipeBtn, async function () {
        try {
          var response = await apiFetch("/api/recipes", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              slug: slugValue,
              name: nameValue,
              description: "Receita salva pela WebUI",
              target_kind: "website",
              config: recipeConfig,
            }),
          });
          await response.json();
          if (nameInput) { nameInput.value = ""; }
          if (slugInput) { slugInput.value = ""; }
          toast("Receita salva.", "success");
          await loadIngestRecipes();
        } catch (e) {
          toast(e.message, "error");
        }
      });
    });
  }

  function uploadIngestWallpaper() {
    var fileInput = $("ingest-wallpaper-file");
    var uploadBtn = $("ingest-wallpaper-upload-btn");
    var file = fileInput && fileInput.files && fileInput.files[0];
    if (!file) {
      toast("Selecione uma imagem de wallpaper.", "warn");
      return;
    }
    var run = async function () {
      try {
        var form = new FormData();
        form.append("file", file, file.name || "wallpaper.png");
        var response = await apiFetch("/api/wallpapers", {
          method: "POST",
          body: form
        });
        var saved = await response.json();
        if (fileInput) { fileInput.value = ""; }
        if (UI.loadWallpapers) { await UI.loadWallpapers(true); }
        await loadPreferencesWallpapers(false);
        var modeSelect = $("ingest-wallpaper-mode");
        if (modeSelect) { modeSelect.value = "image"; }
        var imageSelect = $("ingest-wallpaper-image");
        if (imageSelect) { imageSelect.value = saved.name; }
        toast("Wallpaper salvo: " + saved.name, "success");
      } catch (e) {
        toast(e.message, "error");
      }
    };
    if (uploadBtn) { UI.withLoading(uploadBtn, run); } else { run(); }
  }

  var ingestWallpaperUploadBtn = $("ingest-wallpaper-upload-btn");
  if (ingestWallpaperUploadBtn) {
    ingestWallpaperUploadBtn.addEventListener("click", uploadIngestWallpaper);
  }
  var ingestWallpaperRemoveBtn = $("ingest-wallpaper-remove-btn");
  if (ingestWallpaperRemoveBtn) {
    ingestWallpaperRemoveBtn.addEventListener("click", function () {
      var imageSelect = $("ingest-wallpaper-image");
      var name = imageSelect ? imageSelect.value : "";
      if (!name) {
        toast("Selecione uma imagem de wallpaper para remover.", "warn");
        return;
      }
      UI.withLoading(ingestWallpaperRemoveBtn, async function () {
        try {
          await apiFetch("/api/wallpapers/" + encodeURIComponent(name), {
            method: "DELETE"
          });
          if (UI.loadWallpapers) { await UI.loadWallpapers(true); }
          toast("Wallpaper removido: " + name, "success");
        } catch (e) {
          toast(e.message, "error");
        }
      });
    });
  }

  /* ---------------- ingestão & criação ---------------- */

  function renderIngestReport(reportEl, summaryText, errors) {
    if (!reportEl) { return; }
    reportEl.replaceChildren();
    reportEl.appendChild(el("div", null, summaryText));
    if (!errors || !errors.length) { return; }
    var details = el("div", "ingest-details");
    errors.forEach(function (error) {
      var parts = [];
      if (Array.isArray(error)) {
        error.forEach(function (part) { parts.push(String(part)); });
      } else {
        parts.push(String(error));
      }
      details.appendChild(
        el("div", "ingest-detail-line", parts.join(" · "))
      );
    });
    reportEl.appendChild(details);
  }

  var ingestBtn = $("ingest-btn");
  if (ingestBtn) {
    ingestBtn.addEventListener("click", function () {
      var reportEl = $("ingest-report");
      var urls = $("ingest-urls").value.split(/\s+/).filter(Boolean);
      if (!urls.length) {
        reportEl.textContent = "Cole ao menos uma URL.";
        toast("Cole ao menos uma URL para ingerir.", "warn");
        return;
      }
      var tagCheck = UI.validateTags(parseTags($("ingest-tags").value));
      if (tagCheck.invalid.length) {
        reportEl.textContent = "Tags inválidas: " + tagCheck.invalid.join(", ");
        toast("Corrija as tags inválidas antes de ingerir.", "error");
        return;
      }
      var fitSelect = $("ingest-fit-mode");
      var kenBurnsInput = $("ingest-ken-burns");
      var clipsInput = $("ingest-clips-per-video");
      var siteConfig = buildSiteConfigFromUi();
      var urlRecipes = {};
      var recipeSelects = document.querySelectorAll("#ingest-groups .link-recipe-select");
      Array.prototype.forEach.call(recipeSelects, function (selectEl) {
        if (selectEl.disabled) { return; }
        var targetUrl = selectEl.getAttribute("data-url") || "";
        var slug = String(selectEl.value || "").trim();
        if (targetUrl && slug) { urlRecipes[targetUrl] = slug; }
      });
      var selectedLabels = (state.ingestLabels || []).slice();
      if (
        !selectedLabels.length
        && ingestLabelsPickerInstance
        && typeof ingestLabelsPickerInstance.getSelected === "function"
      ) {
        selectedLabels = ingestLabelsPickerInstance.getSelected();
      }
      var styleVariants = (state.styleVariants || []).slice();
      var randomizeStyles = Boolean(
        $("ingest-randomize-styles") && $("ingest-randomize-styles").checked
      );
      UI.withLoading(ingestBtn, async function () {
        try {
          var response = await apiFetch("/api/jobs/ingest", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              urls: urls,
              extra_tags: tagCheck.valid,
              alpha: Boolean($("ingest-alpha") && $("ingest-alpha").checked),
              include_ken_burns: Boolean(kenBurnsInput && kenBurnsInput.checked),
              fit_mode: fitSelect && fitSelect.value ? fitSelect.value : "auto",
              site_config: siteConfig,
              slice_long_videos: Boolean(
                $("ingest-slice-long") && $("ingest-slice-long").checked
              ),
              clips_per_video: Number(clipsInput && clipsInput.value ? clipsInput.value : 5),
              look_effect: ($("ingest-look-effect") && $("ingest-look-effect").value) || "none",
              transition_effect: ($("ingest-transition-effect") && $("ingest-transition-effect").value) || "none",
              default_recipe: state.ingestDefaultRecipe || null,
              url_recipes: urlRecipes,
              labels: selectedLabels,
              style_variants: styleVariants,
              randomize_styles: randomizeStyles,
            })
          });
          var job = await response.json();
          var cancelBtn = $("job-cancel-btn");
          if (cancelBtn) {
            cancelBtn.style.display = "";
            cancelBtn.disabled = false;
            cancelBtn.textContent = "Parar";
            cancelBtn.onclick = async function () {
              cancelBtn.disabled = true;
              cancelBtn.textContent = "Cancelando...";
              try {
                await apiFetch("/api/jobs/" + encodeURIComponent(job.job_id) + "/cancel", { method: "POST" });
                cancelBtn.textContent = "Cancelado";
                toast("Cancelamento solicitado.", "warn");
              } catch (e) {
                cancelBtn.disabled = false;
                cancelBtn.textContent = "Parar";
                toast(e.message, "error");
              }
            };
          }
          pollJob(job.job_id, { wrap: $("job-progress-wrap"), bar: $("job-progress-bar"), label: $("job-progress-label"), meta: $("job-progress-meta") }, async function (current) {
            var cancelBtnDone = $("job-cancel-btn");
            if (cancelBtnDone) { cancelBtnDone.style.display = "none"; }
            var errors = current.errors || [];
            var text =
              "Criados: " + (current.created_ids || []).length +
              " · Reutilizados: " + (current.reused_ids || []).length +
              " · Erros: " + errors.length;
            if (current.status === "cancelled") {
              text = "Cancelado · " + text;
              toast("Ingestão cancelada.", "warn");
            } else if (errors.length) {
              text += " · Primeiro erro: " + String(errors[0]);
              toast("Ingestão concluída com erros: " + String(errors[0]), "warn");
            } else {
              toast("Ingestão concluída.", "success");
            }
            renderIngestReport(reportEl, text, errors);
            await loadQueue();
            await UI.refreshBadges();
          }, handleJobProgress);
        } catch (e) {
          reportEl.textContent = "Erro ao enfileirar ingestão: " + e.message;
          toast(e.message, "error");
        }
      });
    });
  }

  var groupBtn = $("ingest-group-btn");
  if (groupBtn) {
    groupBtn.addEventListener("click", function () {
      var box = $("ingest-groups");
      if (!box) { return; }
      var urls = parseIngestUrls();
      if (!urls.length) {
        box.replaceChildren();
        box.appendChild(el("div", "muted", "Cole ao menos uma URL para organizar por tipo."));
        toast("Cole ao menos uma URL para organizar.", "warn");
        return;
      }
      UI.withLoading(groupBtn, async function () {
        try {
          var response = await apiFetch("/api/ingest/preview-urls", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ urls: urls, site_config: buildSiteConfigFromUi() }),
          });
          var plan = await response.json();
          if (
            Array.isArray(plan.recipes)
            && plan.recipes.length
            && !state.ingestRecipes.length
          ) {
            state.ingestRecipes = plan.recipes;
            renderRecipePills();
          }
          var recipesForSelect = state.ingestRecipes.length
            ? state.ingestRecipes
            : (plan.recipes || []);
          box.replaceChildren();
          box.appendChild(el("div", "muted",
            "Total " + (plan.total_urls || 0) +
            " · Criar " + (plan.to_create || 0) +
            " · Já existe (reúso) " + (plan.to_reuse_db || 0) +
            " · Duplicado no lote " + (plan.dedup_in_batch || 0) +
            " · Inválidos " + (plan.invalid_count || 0)
          ));
          var statusLabels = {
            create: "Criar",
            reuse_db: "Já existe",
            dedup_batch: "Duplicado",
            invalid: "Inválido"
          };
          (plan.groups || []).forEach(function (bucket) {
            if (!bucket.total) { return; }
            var card = el("div", "url-group");
            card.appendChild(el("h5", null, String(bucket.label || bucket.kind || "")));
            card.appendChild(el("div", "url-group-counts",
              bucket.total + " links · Criar " + (bucket.to_create || 0) +
              " · Já existe (reúso) " + (bucket.to_reuse || 0) +
              " · Duplicado no lote " + (bucket.dedup_in_batch || 0)
            ));
            var list = el("div", "url-group-items");
            (bucket.items || []).forEach(function (item) {
              var rawUrl = String(item.raw_url || "");
              var row = el("div", "link-preview-row");
              row.dataset.url = rawUrl;
              row.dataset.kind = String(item.kind || bucket.kind || "");
              row.dataset.action = String(item.action || "");
              row.appendChild(el("span", "badge", String(item.kind || bucket.kind || "link")));
              var sourceText = (item.host ? String(item.host) + " · " : "") + rawUrl;
              var displaySource = sourceText.length > 64
                ? sourceText.slice(0, 34) + "…" + sourceText.slice(-24)
                : sourceText;
              var urlSpan = el("span", "link-url", displaySource);
              urlSpan.title = rawUrl;
              urlSpan.setAttribute("data-tooltip", rawUrl);
              row.appendChild(urlSpan);
              if (item.highlight_text) {
                var highlightText = String(item.highlight_text);
                var highlightDisplay = highlightText.length > 32
                  ? highlightText.slice(0, 30) + "…"
                  : highlightText;
                var highlightSpan = el(
                  "span",
                  "link-highlight",
                  "#:~:text=" + highlightDisplay
                );
                highlightSpan.title = "#:~:text=" + highlightText;
                row.appendChild(highlightSpan);
              }
              var actionKey = String(item.action || "");
              row.appendChild(
                el("span", "badge", statusLabels[actionKey] || actionKey)
              );
              var select = document.createElement("select");
              select.className = "link-recipe-select";
              select.setAttribute("data-url", rawUrl);
              select.dataset.url = rawUrl;
              select.setAttribute(
                "aria-label",
                "Receita individual para " + rawUrl
              );
              var defaultOption = document.createElement("option");
              defaultOption.value = "";
              defaultOption.textContent = "(usar receita padrão)";
              select.appendChild(defaultOption);
              var seenSlugs = {};
              (recipesForSelect || []).forEach(function (recipe) {
                var slug = String(recipe && recipe.slug ? recipe.slug : "");
                if (!slug || seenSlugs[slug]) { return; }
                seenSlugs[slug] = true;
                var option = document.createElement("option");
                option.value = slug;
                option.textContent = String(recipe.name || slug);
                select.appendChild(option);
              });
              var preferredRecipe =
                state.linkRecipes[rawUrl] ||
                String(item.suggested_recipe || "") ||
                state.ingestDefaultRecipe ||
                "";
              if (preferredRecipe && !seenSlugs[preferredRecipe]) {
                seenSlugs[preferredRecipe] = true;
                var extraOption = document.createElement("option");
                extraOption.value = preferredRecipe;
                extraOption.textContent = preferredRecipe;
                select.appendChild(extraOption);
              }
              select.value = preferredRecipe;
              if (actionKey === "invalid") { select.disabled = true; }
              select.addEventListener("change", function () {
                state.linkRecipes[rawUrl] = select.value;
              });
              row.appendChild(select);
              list.appendChild(row);
            });
            card.appendChild(list);
            box.appendChild(card);
          });
        } catch (e) {
          toast(e.message, "error");
        }
      });
    });
  }

  var AUDIO_EXTS = [".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac"];
  var VIDEO_UPLOAD_EXTS = [".mp4", ".mov", ".mkv", ".webm"];
  var IMAGE_UPLOAD_EXTS = [".png", ".jpg", ".jpeg", ".webp"];
  var HTML_UPLOAD_EXTS = [".html", ".htm"];

  function hasExtension(name, extensions) {
    for (var i = 0; i < extensions.length; i += 1) {
      if (name.endsWith(extensions[i])) { return true; }
    }
    return false;
  }

  function uploadFileFamily(file) {
    var name = String(file && file.name ? file.name : "").toLowerCase();
    if (hasExtension(name, IMAGE_UPLOAD_EXTS)) { return "image"; }
    if (hasExtension(name, VIDEO_UPLOAD_EXTS)) { return "video"; }
    if (hasExtension(name, AUDIO_EXTS)) { return "audio"; }
    if (hasExtension(name, HTML_UPLOAD_EXTS)) { return "html"; }
    return "unknown";
  }

  function detectUploadKind(file) {
    var family = uploadFileFamily(file);
    if (family === "image") { return "imagem"; }
    if (family === "video") { return "vídeo"; }
    if (family === "audio") { return "áudio"; }
    if (family === "html") { return "template HTML"; }
    return "tipo não detectado";
  }

  function formatFileSize(bytes) {
    var value = Number(bytes || 0);
    if (value < 1024) { return value + " B"; }
    if (value < 1024 * 1024) { return (value / 1024).toFixed(1) + " KB"; }
    return (value / (1024 * 1024)).toFixed(1) + " MB";
  }

  function selectedUploadFiles() {
    var fileInput = $("upload-file");
    return fileInput && fileInput.files ? Array.from(fileInput.files) : [];
  }

  function updateUploadFileInfo() {
    var info = $("upload-file-info");
    if (!info) { return; }
    var files = selectedUploadFiles();
    if (!files.length) { info.textContent = ""; return; }
    if (files.length === 1) {
      var only = files[0];
      info.textContent =
        only.name + " · " + formatFileSize(only.size) + " · " + detectUploadKind(only);
      return;
    }
    var total = files.reduce(function (sum, file) {
      return sum + Number(file.size || 0);
    }, 0);
    var kinds = Array.from(new Set(files.map(detectUploadKind))).join(", ");
    info.textContent =
      files.length + " arquivos · " + formatFileSize(total) + " · " + kinds;
  }

  function ensureSmartDropzoneUi() {
    var dropzone = $("upload-dropzone");
    if (!dropzone || $("smart-dropzone-panel")) { return; }
    var panel = el("div", "smart-dropzone-panel");
    panel.id = "smart-dropzone-panel";
    var hint = el(
      "div",
      "muted smart-dropzone-hint",
      "Smart Dropzone: arraste vídeo, imagem, SFX, música ou arquivo .html"
    );
    hint.id = "smart-dropzone-hint";
    hint.setAttribute(
      "data-tooltip",
      "Detecta automaticamente o tipo do arquivo arrastado e destaca a ação correta"
    );
    panel.appendChild(hint);
    var imageOptions = el("div", "row smart-image-options");
    imageOptions.id = "smart-image-options";
    imageOptions.hidden = true;
    imageOptions.style.display = "none";
    var animationLabel = document.createElement("label");
    animationLabel.className = "field-label";
    animationLabel.setAttribute("for", "smart-image-animation-mode");
    animationLabel.textContent = "Animação do B-roll (imagem)";
    var animationSelect = document.createElement("select");
    animationSelect.id = "smart-image-animation-mode";
    animationSelect.setAttribute(
      "data-tooltip",
      "Modo de animação aplicado ao gerar o B-roll da imagem"
    );
    [
      ["ken_burns", "Ken Burns"],
      ["3d_orbit", "3D Orbit"],
      ["3d_tilt", "3D Tilt"],
      ["3d_zoom", "3D Zoom"]
    ].forEach(function (pair) {
      var option = document.createElement("option");
      option.value = pair[0];
      option.textContent = pair[1];
      animationSelect.appendChild(option);
    });
    animationLabel.appendChild(animationSelect);
    imageOptions.appendChild(animationLabel);
    panel.appendChild(imageOptions);
    var anchor = $("upload-file-info") || dropzone;
    if (anchor && anchor.parentNode) {
      anchor.parentNode.insertBefore(panel, anchor.nextSibling);
    } else if (dropzone.parentNode) {
      dropzone.parentNode.insertBefore(panel, dropzone.nextSibling);
    }

    var imageBroll = $("upload-image-generate-broll");
    if (imageBroll) {
      var imageLabel = imageBroll.closest ? imageBroll.closest("label") : null;
      if (imageLabel) {
        Array.prototype.forEach.call(imageLabel.childNodes, function (node) {
          if (
            node.nodeType === 3
            && /Gerar B-roll/i.test(String(node.nodeValue || ""))
          ) {
            node.nodeValue = " Gerar B-roll animado";
          }
        });
      }
      imageBroll.setAttribute(
        "data-tooltip",
        "Gera também um B-roll animado vinculado à imagem (com modo Ken Burns/3D)"
      );
    }
  }

  function resetSmartUploadButtons() {
    [
      "upload-media-btn",
      "upload-image-btn",
      "upload-sfx-btn",
      "upload-music-btn"
    ].forEach(function (id) {
      var btn = $(id);
      if (!btn) { return; }
      if (btn.dataset.smartDefaultClass == null) {
        btn.dataset.smartDefaultClass = btn.className;
      }
      btn.className = btn.dataset.smartDefaultClass;
      btn.classList.remove(
        "smart-primary", "smart-choice", "active", "recommended", "primary"
      );
      btn.removeAttribute("data-smart-primary");
      btn.removeAttribute("data-smart-route");
      btn.removeAttribute("aria-pressed");
    });
  }

  function highlightSmartUploadButton(id, route) {
    var btn = $(id);
    if (!btn) { return; }
    btn.classList.remove("secondary");
    btn.classList.add("smart-primary", "primary", "active", "recommended");
    btn.setAttribute("data-smart-primary", "true");
    btn.setAttribute("data-smart-route", route);
    btn.setAttribute("aria-pressed", "true");
  }

  function highlightSmartAudioChoices() {
    ["upload-sfx-btn", "upload-music-btn"].forEach(function (id) {
      var btn = $(id);
      if (!btn) { return; }
      btn.classList.remove("secondary");
      btn.classList.add("smart-choice", "active");
      btn.setAttribute("aria-pressed", "true");
    });
  }

  function updateSmartDropzoneForFiles(files) {
    var list = Array.isArray(files) ? files : Array.from(files || []);
    var dropzone = $("upload-dropzone");
    var hint = $("smart-dropzone-hint");
    var imageOptions = $("smart-image-options");
    resetSmartUploadButtons();
    if (!list.length) {
      if (dropzone) { dropzone.dataset.smartKind = ""; }
      if (imageOptions) {
        imageOptions.hidden = true;
        imageOptions.style.display = "none";
      }
      if (hint) {
        hint.textContent =
          "Smart Dropzone: arraste vídeo, imagem, SFX, música ou arquivo .html";
      }
      return;
    }
    var families = Array.from(new Set(list.map(uploadFileFamily)));
    var family = families.length === 1 ? families[0] : "mixed";
    if (dropzone) { dropzone.dataset.smartKind = family; }
    var showImageOptions = families.indexOf("image") !== -1;
    if (imageOptions) {
      imageOptions.hidden = !showImageOptions;
      imageOptions.style.display = showImageOptions ? "" : "none";
    }
    if (family === "image") {
      highlightSmartUploadButton("upload-image-btn", "/api/upload/image");
      if (hint) {
        hint.textContent =
          "Imagem detectada: use Upload de Imagem (/api/upload/image) " +
          "com Gerar B-roll animado e modo Ken Burns/3D.";
      }
    } else if (family === "video") {
      highlightSmartUploadButton("upload-media-btn", "/api/upload/media");
      if (hint) {
        hint.textContent =
          "Vídeo detectado: use Enviar vídeo/imagem (/api/upload/media).";
      }
    } else if (family === "audio") {
      highlightSmartAudioChoices();
      if (hint) {
        hint.textContent =
          "Áudio detectado: escolha Enviar como SFX ou Enviar como Música (BGM).";
      }
    } else if (family === "html") {
      if (hint) {
        hint.textContent =
          "Arquivo HTML detectado: abrindo Templates & Overlays HTML...";
      }
    } else if (family === "mixed") {
      if (families.indexOf("image") !== -1) {
        highlightSmartUploadButton("upload-image-btn", "/api/upload/image");
      }
      if (families.indexOf("video") !== -1) {
        highlightSmartUploadButton("upload-media-btn", "/api/upload/media");
      }
      if (families.indexOf("audio") !== -1) {
        highlightSmartAudioChoices();
      }
      if (hint) {
        hint.textContent =
          "Tipos detectados: " + families.map(function (item) {
            if (item === "image") { return "imagem"; }
            if (item === "video") { return "vídeo"; }
            if (item === "audio") { return "áudio"; }
            if (item === "html") { return "HTML"; }
            return "desconhecido";
          }).join(", ") + ".";
      }
    } else if (hint) {
      hint.textContent = "Tipo de arquivo não detectado pela Smart Dropzone.";
    }
  }

  function readSmartFileText(file) {
    if (file && typeof file.text === "function") {
      return file.text();
    }
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(String(reader.result || "")); };
      reader.onerror = function () {
        reject(reader.error || new Error("falha ao ler arquivo"));
      };
      reader.readAsText(file);
    });
  }

  async function handleSmartHtmlFile(file) {
    if (!file) { return false; }
    var subtabBtn = document.querySelector(
      '#tab-ingest .subtab-btn[data-subtab="templates"]'
    );
    if (subtabBtn) { subtabBtn.click(); }
    if (
      window.BrollTemplates
      && typeof window.BrollTemplates.fillFromHtmlFile === "function"
    ) {
      return window.BrollTemplates.fillFromHtmlFile(file, { forceName: true });
    }
    var text = await readSmartFileText(file);
    var htmlArea = $("tpl-html");
    if (htmlArea) { htmlArea.value = text; }
    var nameInput = $("tpl-name");
    if (nameInput) {
      nameInput.value = String(file.name || "template")
        .replace(/\.html?$/i, "")
        .trim() || "template";
    }
    toast("Arquivo HTML carregado no formulário.", "success");
    return true;
  }

  function fileCompatibleWithEndpoint(file, endpoint) {
    var family = uploadFileFamily(file);
    if (endpoint === "/api/upload/image") { return family === "image"; }
    if (endpoint === "/api/upload/media") {
      return family === "image" || family === "video";
    }
    if (endpoint === "/api/upload/sfx" || endpoint === "/api/upload/music") {
      return family === "audio";
    }
    return true;
  }

  async function uploadSingleFile(endpoint, file) {
    var form = new FormData();
    form.append("file", file);
    form.append("tags", $("upload-tags").value);
    var autoApprove = $("upload-auto-approve");
    if (autoApprove && autoApprove.checked) { form.append("auto_approve", "true"); }
    if (endpoint === "/api/upload/media") {
      form.append("ken_burns", "true");
      var fitSelect = $("upload-fit-mode");
      if (fitSelect && fitSelect.value) { form.append("fit_mode", fitSelect.value); }
      var motionSelect = $("upload-motion");
      if (motionSelect && motionSelect.value) { form.append("motion", motionSelect.value); }
      var lookSelect = $("upload-look-effect");
      if (lookSelect && lookSelect.value) { form.append("look_effect", lookSelect.value); }
      var transitionSelect = $("upload-transition-effect");
      if (transitionSelect && transitionSelect.value) { form.append("transition_effect", transitionSelect.value); }
    }
    if (endpoint === "/api/upload/image") {
      var imageLabelsInput = $("upload-image-labels");
      if (imageLabelsInput && imageLabelsInput.value) {
        form.append("labels", imageLabelsInput.value);
      }
      var imageSourceInput = $("upload-image-source-url");
      if (imageSourceInput && imageSourceInput.value) {
        form.append("source_url", imageSourceInput.value);
      }
      var imageBrollInput = $("upload-image-generate-broll");
      if (imageBrollInput && imageBrollInput.checked) {
        form.append("generate_broll", "true");
      }
      var animationModeSelect = $("smart-image-animation-mode");
      if (animationModeSelect && animationModeSelect.value) {
        form.append("animation_mode", animationModeSelect.value);
      }
    }
    if (endpoint === "/api/upload/music") {
      var bpmVal = $("upload-music-bpm").value || "";
      if (bpmVal.trim() !== "") { form.append("bpm", bpmVal); }
    }
    var response = await apiFetch(endpoint, { method: "POST", body: form });
    return response.json();
  }

  async function uploadSelectedFiles(endpoint) {
    var reportEl = $("upload-report");
    var allFiles = selectedUploadFiles();
    if (!allFiles.length) {
      if (reportEl) { reportEl.textContent = "Selecione um arquivo."; }
      toast("Selecione um arquivo para enviar.", "warn");
      return;
    }
    var files = allFiles.filter(function (file) {
      return fileCompatibleWithEndpoint(file, endpoint);
    });
    if (!files.length) {
      if (reportEl) {
        reportEl.textContent = "Nenhum arquivo compatível com este destino.";
      }
      toast("Nenhum arquivo compatível com este destino.", "warn");
      return;
    }
    for (var i = 0; i < files.length; i++) {
      if (reportEl) {
        reportEl.textContent = "Enviando " + (i + 1) + "/" + files.length + "...";
      }
      await uploadSingleFile(endpoint, files[i]);
    }
    if (reportEl) { reportEl.textContent = "Upload criado no inbox."; }
    toast("Upload concluído.", "success");
    await loadQueue();
    await UI.refreshBadges();
  }

  async function uploadFileTo(endpoint) {
    var reportEl = $("upload-report");
    try {
      await uploadSelectedFiles(endpoint);
    } catch (e) {
      if (reportEl) { reportEl.textContent = "Erro no upload: " + e.message; }
      toast(e.message, "error");
    }
  }

  ensureSmartDropzoneUi();
  var uploadDropzone = $("upload-dropzone");
  var uploadFileInput = $("upload-file");
  if (uploadDropzone && uploadFileInput) {
    uploadDropzone.addEventListener("click", function () { uploadFileInput.click(); });
    uploadDropzone.addEventListener("dragenter", function (event) {
      event.preventDefault();
      uploadDropzone.classList.add("dragover");
    });
    uploadDropzone.addEventListener("dragover", function (event) {
      event.preventDefault();
      uploadDropzone.classList.add("dragover");
    });
    uploadDropzone.addEventListener("dragleave", function () {
      uploadDropzone.classList.remove("dragover");
    });
    uploadDropzone.addEventListener("drop", function (event) {
      event.preventDefault();
      event.stopPropagation();
      uploadDropzone.classList.remove("dragover");
      var transfer = event.dataTransfer;
      if (!transfer || !transfer.files || !transfer.files.length) { return; }
      var files = Array.from(transfer.files);
      var htmlFile = files.find(function (file) {
        return uploadFileFamily(file) === "html";
      });
      if (htmlFile) {
        updateSmartDropzoneForFiles([htmlFile]);
        handleSmartHtmlFile(htmlFile).catch(function (error) {
          toast(
            "Erro ao ler arquivo HTML: " +
            (error && error.message ? error.message : String(error)),
            "error"
          );
        });
        return;
      }
      uploadFileInput.files = transfer.files;
      updateUploadFileInfo();
      updateSmartDropzoneForFiles(files);
    });
  }
  if (uploadFileInput) {
    uploadFileInput.addEventListener("change", function () {
      var files = selectedUploadFiles();
      var htmlFile = files.find(function (file) {
        return uploadFileFamily(file) === "html";
      });
      if (htmlFile) {
        updateUploadFileInfo();
        updateSmartDropzoneForFiles([htmlFile]);
        handleSmartHtmlFile(htmlFile).catch(function (error) {
          toast(
            "Erro ao ler arquivo HTML: " +
            (error && error.message ? error.message : String(error)),
            "error"
          );
        });
        return;
      }
      updateUploadFileInfo();
      updateSmartDropzoneForFiles(files);
    });
  }

  ["upload-media-btn", "upload-image-btn", "upload-sfx-btn", "upload-music-btn"].forEach(function (id) {
    var btn = $(id);
    if (btn) {
      btn.addEventListener("click", function () {
        var endpoint = btn.getAttribute("data-endpoint") || "/api/upload/media";
        UI.withLoading(btn, async function () { await uploadFileTo(endpoint); });
      });
    }
  });

  var audioFolderBtn = $("audio-folder-btn");
  if (audioFolderBtn) {
    audioFolderBtn.addEventListener("click", function () {
      var kindSelect = $("audio-import-kind");
      var kind = kindSelect && kindSelect.value ? kindSelect.value : "sfx";
      var folderPath = $("audio-folder-path") ? $("audio-folder-path").value.trim() : "";
      var reportEl = $("audio-import-report");
      if (!folderPath) {
        if (reportEl) { reportEl.textContent = "Informe a pasta local."; }
        toast("Informe a pasta local de áudio.", "warn");
        return;
      }
      var endpoint = kind === "music" ? "/api/music/ingest-folder" : "/api/sfx/ingest-folder";
      var autoApproveInput = $("upload-auto-approve");
      UI.withLoading(audioFolderBtn, async function () {
        try {
          var response = await apiFetch(endpoint, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              folder_path: folderPath,
              extra_tags: parseTags($("upload-tags").value),
              auto_approve: Boolean(autoApproveInput && autoApproveInput.checked),
              recursive: true,
            }),
          });
          var report = await response.json();
          var createdCount = (report.created || []).length;
          var errorCount = (report.errors || []).length;
          if (reportEl) {
            reportEl.textContent =
              "Criados: " + createdCount + " · Erros: " + errorCount;
          }
          toast(
            "Pasta importada: " + createdCount + " criado(s).",
            errorCount ? "warn" : "success"
          );
          await loadQueue();
          await UI.refreshBadges();
        } catch (e) {
          if (reportEl) { reportEl.textContent = "Erro ao importar pasta: " + e.message; }
          toast(e.message, "error");
        }
      });
    });
  }

  var audioUrlBtn = $("audio-url-btn");
  if (audioUrlBtn) {
    audioUrlBtn.addEventListener("click", function () {
      var kindSelect = $("audio-import-kind");
      var kind = kindSelect && kindSelect.value ? kindSelect.value : "sfx";
      var url = $("audio-url-input") ? $("audio-url-input").value.trim() : "";
      var reportEl = $("audio-import-report");
      if (!url) {
        if (reportEl) { reportEl.textContent = "Informe a URL do áudio."; }
        toast("Informe a URL do áudio.", "warn");
        return;
      }
      var endpoint = kind === "music" ? "/api/music/ingest-url" : "/api/sfx/ingest-url";
      var autoApproveInput = $("upload-auto-approve");
      UI.withLoading(audioUrlBtn, async function () {
        try {
          await apiFetch(endpoint, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              url: url,
              extra_tags: parseTags($("upload-tags").value),
              auto_approve: Boolean(autoApproveInput && autoApproveInput.checked),
            }),
          });
          if (reportEl) { reportEl.textContent = "Áudio importado da URL."; }
          toast("Áudio importado da URL.", "success");
          await loadQueue();
          await UI.refreshBadges();
        } catch (e) {
          if (reportEl) { reportEl.textContent = "Erro ao importar URL: " + e.message; }
          toast(e.message, "error");
        }
      });
    });
  }

  var seedSfxBtn = $("seed-sfx-btn");
  if (seedSfxBtn) {
    seedSfxBtn.addEventListener("click", function () {
      UI.withLoading(seedSfxBtn, async function () {
        try {
          await apiFetch("/api/sfx/seed?auto_approve=true", { method: "POST" });
          toast("Pack SFX inicial gerado (8 efeitos).", "success");
          await loadQueue();
          await UI.refreshBadges();
        } catch (e) { toast(e.message, "error"); }
      });
    });
  }
  var seedMusicBtn = $("seed-music-btn");
  if (seedMusicBtn) {
    seedMusicBtn.addEventListener("click", function () {
      UI.withLoading(seedMusicBtn, async function () {
        try {
          await apiFetch("/api/music/seed?auto_approve=true", { method: "POST" });
          toast("Pack de músicas inicial gerado (4 beds).", "success");
          await loadQueue();
          await UI.refreshBadges();
        } catch (e) { toast(e.message, "error"); }
      });
    });
  }

  var lastPreviewObjectUrl = null;

  function studioFieldValue(id, fallback) {
    var node = $(id);
    return node && node.value ? node.value : fallback;
  }

  function studioMode() {
    var select = $("studio-mode");
    return select && select.value ? select.value : "tweet";
  }

  function studioDuration() {
    var node = $("studio-duration");
    var value = node ? Number(node.value) : 5.0;
    return value > 0 ? value : 5.0;
  }

  function applyStudioMode() {
    var mode = studioMode();
    var groups = {
      tweet: $("studio-fields-tweet"),
      headline: $("studio-fields-headline"),
      quote: $("studio-fields-quote"),
    };
    Object.keys(groups).forEach(function (name) {
      if (groups[name]) { groups[name].style.display = name === mode ? "" : "none"; }
    });
  }

  var studioModeSelect = $("studio-mode");
  if (studioModeSelect) {
    studioModeSelect.addEventListener("change", applyStudioMode);
    applyStudioMode();
  }

  function manualTweetPayload() {
    return {
      author_name: $("manual-author").value,
      author_handle: $("manual-handle").value.replace(/^@/, ""),
      text: $("manual-text").value,
      highlight_phrase: $("manual-highlight").value || null,
      verified: $("manual-verified").checked,
      theme: studioFieldValue("studio-theme", "dark"),
      camera_preset: studioFieldValue("studio-camera", "zoom_in"),
      alpha: $("manual-alpha").checked
    };
  }

  function manualHeadlinePayload() {
    return {
      source_name: $("headline-source").value,
      headline: $("headline-title").value,
      subtitle: $("headline-subtitle").value,
      highlight_phrase: $("manual-highlight").value || null,
      theme: studioFieldValue("studio-theme", "dark"),
      camera_preset: studioFieldValue("studio-camera", "zoom_in"),
      alpha: $("manual-alpha").checked
    };
  }

  function manualQuotePayload() {
    return {
      quote: $("quote-text") ? $("quote-text").value : "",
      author: $("quote-author") ? $("quote-author").value : "",
      context: $("quote-context") ? $("quote-context").value : "",
      source_label: $("quote-source") ? $("quote-source").value : "",
      highlight_phrase: $("manual-highlight").value || null,
      theme: studioFieldValue("studio-theme", "dark"),
      camera_preset: studioFieldValue("studio-camera", "zoom_in"),
      alpha: $("manual-alpha").checked
    };
  }

  function studioPreviewRequest() {
    var mode = studioMode();
    if (mode === "headline") {
      return { endpoint: "/api/preview/headline", payload: manualHeadlinePayload() };
    }
    if (mode === "quote") {
      return { endpoint: "/api/preview/quote", payload: manualQuotePayload() };
    }
    return { endpoint: "/api/preview/tweet", payload: manualTweetPayload() };
  }

  function validatedStudioTags() {
    var parsed = parseTags($("manual-tags").value);
    var check = UI.validateTags(parsed);
    if (check.invalid.length) {
      toast(
        "Tags inválidas: " + check.invalid.join(", ") +
        " — use prefixo:slug (ent, tipo, tema, uso, sfx, music, mood).",
        "error"
      );
      return null;
    }
    return check.valid;
  }

  var manualPreviewBtn = $("manual-preview-btn");
  if (manualPreviewBtn) {
    manualPreviewBtn.addEventListener("click", function () {
      var reportEl = $("manual-report");
      UI.withLoading(manualPreviewBtn, async function () {
        try {
          var request = studioPreviewRequest();
          var response = await apiFetch(request.endpoint, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(request.payload)
          });
          var blob = await response.blob();
          var img = $("manual-preview-img");
          if (lastPreviewObjectUrl) { URL.revokeObjectURL(lastPreviewObjectUrl); }
          lastPreviewObjectUrl = URL.createObjectURL(blob);
          img.src = lastPreviewObjectUrl;
          img.style.display = "block";
          reportEl.textContent = "Preview gerado.";
        } catch (e) {
          reportEl.textContent = "Erro no preview: " + e.message;
          toast(e.message, "error");
        }
      });
    });
  }

  var manualGenerateBtn = $("manual-generate-btn");
  if (manualGenerateBtn) {
    manualGenerateBtn.addEventListener("click", function () {
      var reportEl = $("manual-report");
      var tags = validatedStudioTags();
      if (tags === null) { return; }
      UI.withLoading(manualGenerateBtn, async function () {
        try {
          var response = await apiFetch("/api/ingest/manual-tweet", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              payload: manualTweetPayload(),
              extra_tags: tags,
              duration_sec: studioDuration()
            })
          });
          await response.json();
          reportEl.textContent = "Tweet criado no inbox.";
          toast("Tweet criado no inbox.", "success");
          await loadQueue();
          await UI.refreshBadges();
        } catch (e) {
          reportEl.textContent = "Erro ao gerar tweet: " + e.message;
          toast(e.message, "error");
        }
      });
    });
  }

  var headlineGenerateBtn = $("headline-generate-btn");
  if (headlineGenerateBtn) {
    headlineGenerateBtn.addEventListener("click", function () {
      var reportEl = $("manual-report");
      var tags = validatedStudioTags();
      if (tags === null) { return; }
      UI.withLoading(headlineGenerateBtn, async function () {
        try {
          var response = await apiFetch("/api/ingest/headline", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              payload: manualHeadlinePayload(),
              extra_tags: tags,
              duration_sec: studioDuration()
            })
          });
          await response.json();
          reportEl.textContent = "Headline criada no inbox.";
          toast("Headline criada no inbox.", "success");
          await loadQueue();
          await UI.refreshBadges();
        } catch (e) {
          reportEl.textContent = "Erro ao gerar headline: " + e.message;
          toast(e.message, "error");
        }
      });
    });
  }

  var quoteGenerateBtn = $("quote-generate-btn");
  if (quoteGenerateBtn) {
    quoteGenerateBtn.addEventListener("click", function () {
      var reportEl = $("manual-report");
      var quotePayload = manualQuotePayload();
      if (!quotePayload.quote.trim() || !quotePayload.author.trim()) {
        reportEl.textContent = "Preencha a citação e o autor.";
        toast("Preencha a citação e o autor.", "warn");
        return;
      }
      var tags = validatedStudioTags();
      if (tags === null) { return; }
      UI.withLoading(quoteGenerateBtn, async function () {
        try {
          var response = await apiFetch("/api/ingest/quote", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              payload: quotePayload,
              extra_tags: tags,
              duration_sec: studioDuration()
            })
          });
          await response.json();
          reportEl.textContent = "Citação criada no inbox.";
          toast("Citação criada no inbox.", "success");
          await loadQueue();
          await UI.refreshBadges();
        } catch (e) {
          reportEl.textContent = "Erro ao gerar citação: " + e.message;
          toast(e.message, "error");
        }
      });
    });
  }

  /* ---------------- Collection / galeria ---------------- */

  var galleryGrid = $("gallery-grid");

  function refreshGallerySelectedCount() {
    var label = $("gallery-selected-count");
    if (!label || !galleryGrid) { return; }
    var count = galleryGrid.querySelectorAll(".batch-select:checked").length;
    label.textContent = count + " selecionado(s)";
  }

  var galleryTagSuggestionsSeq = 0;

  function galleryTypeValue() {
    var selectEl = $("gallery-media-type");
    return selectEl ? String(selectEl.value || "") : "";
  }

  function loadGalleryTagSuggestions() {
    var datalist = $("gallery-tag-suggestions");
    if (!datalist) { return Promise.resolve([]); }
    var mediaType = galleryTypeValue();
    if (mediaType === "template") {
      datalist.replaceChildren();
      return Promise.resolve([]);
    }
    var seq = ++galleryTagSuggestionsSeq;
    return UI.loadTags(mediaType, true).then(function (rows) {
      if (seq !== galleryTagSuggestionsSeq) { return []; }
      datalist.replaceChildren();
      (rows || []).forEach(function (row) {
        var option = document.createElement("option");
        option.value = String(row && row.tag ? row.tag : row || "");
        if (row && row.count != null) { option.label = String(row.count) + " uso(s)"; }
        datalist.appendChild(option);
      });
      return rows || [];
    }).catch(function () { return []; });
  }

  function setGalleryType(mediaType) {
    var clean = String(mediaType || "");
    var selectEl = $("gallery-media-type");
    if (selectEl) { selectEl.value = clean; }
    document.querySelectorAll(".gallery-type-tab").forEach(function (btn) {
      btn.classList.toggle(
        "active",
        (btn.getAttribute("data-gallery-type") || "") === clean
      );
    });
    var manageSelect = $("tags-manage-media-type");
    if (
      manageSelect &&
      ["video", "image", "sfx", "music"].indexOf(clean) !== -1
    ) {
      manageSelect.value = clean;
      loadTagsManager(true);
    }
    loadGalleryTagSuggestions();
  }

  function parseDraggedAsset(event) {
    var transfer = event && event.dataTransfer;
    if (!transfer || typeof transfer.getData !== "function") { return null; }
    var raw = "";
    try {
      raw = transfer.getData("application/x-broll-asset")
        || transfer.getData("text/plain")
        || "";
    } catch (error) { raw = ""; }
    if (!raw) { return null; }
    try {
      var parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : null;
    } catch (error) { return null; }
  }

  async function assignLabelToDroppedAsset(payload, slug, label) {
    var assetId = Number(payload && (payload.id != null ? payload.id : payload.asset_id));
    if (!isFinite(assetId) || assetId <= 0) {
      toast("Asset inválido no arrasto.", "warn");
      return null;
    }
    var cleanSlug = String(slug || "").trim();
    if (!cleanSlug) { return null; }
    try {
      var existingLabels = Array.isArray(payload.labels) ? payload.labels.slice() : null;
      if (!existingLabels) {
        var listParams = new URLSearchParams();
        listParams.set("limit", "1000");
        listParams.set("offset", "0");
        if (payload.media_type) {
          listParams.set("media_type", String(payload.media_type));
        }
        var listResponse = await apiFetch("/api/assets?" + listParams.toString());
        var rows = await listResponse.json();
        var found = (Array.isArray(rows) ? rows : []).find(function (row) {
          return Number(row && row.id) === assetId;
        });
        existingLabels = found && Array.isArray(found.labels) ? found.labels : [];
      }
      var nextLabels = [];
      existingLabels.forEach(function (value) {
        var clean = String(value || "").trim();
        if (clean && nextLabels.indexOf(clean) === -1) { nextLabels.push(clean); }
      });
      if (nextLabels.indexOf(cleanSlug) === -1) { nextLabels.push(cleanSlug); }
      var response = await apiFetch("/api/assets/" + assetId + "/labels", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ labels: nextLabels })
      });
      var updated = await response.json();
      var labelName = label && label.name ? String(label.name) : cleanSlug;
      toast("Label " + labelName + " atribuída ao asset #" + assetId + ".", "success");
      document.dispatchEvent(new CustomEvent("broll:asset-labels-updated", {
        detail: { asset: updated, labelSlug: cleanSlug }
      }));
      return updated;
    } catch (error) {
      toast(error && error.message ? error.message : String(error), "error");
      return null;
    }
  }

  function attachLabelDropTarget(node, slug, label) {
    if (!node) { return; }
    node.addEventListener("dragenter", function (event) {
      event.preventDefault();
      node.classList.add("drop-target-active");
    });
    node.addEventListener("dragover", function (event) {
      event.preventDefault();
      if (event.dataTransfer) {
        try { event.dataTransfer.dropEffect = "copy"; } catch (error) { /* opcional */ }
      }
      node.classList.add("drop-target-active");
    });
    node.addEventListener("dragleave", function (event) {
      if (!event.relatedTarget || !node.contains(event.relatedTarget)) {
        node.classList.remove("drop-target-active");
      }
    });
    node.addEventListener("drop", function (event) {
      event.preventDefault();
      event.stopPropagation();
      node.classList.remove("drop-target-active");
      var payload = parseDraggedAsset(event);
      if (!payload) { return; }
      assignLabelToDroppedAsset(payload, slug, label);
    });
  }

  function renderSidebarCollectionLabels() {
    var mount = $("sidebar-collection-labels");
    if (!mount || typeof UI.renderSidebarLabelSublinks !== "function") { return; }
    UI.renderSidebarLabelSublinks(mount, state.labels || [], {
      selectedSlug: (state.galleryLabels || [])[0] || "",
      onSelect: function (slug, label, button) {
        showTabPanel("gallery");
        var current = state.galleryLabels || [];
        if (current.length === 1 && current[0] === slug) {
          state.galleryLabels = [];
        } else {
          state.galleryLabels = [slug];
        }
        renderGalleryLabelsBar();
        loadGallery(0).catch(function (e) { toast(e.message, "error"); });
      }
    });
  }

  function refreshLabelsState(force) {
    return UI.loadLabels(force).then(function (labels) {
      state.labels = Array.isArray(labels) ? labels : [];
      var valid = {};
      state.labels.forEach(function (label) {
        valid[String(label && label.slug ? label.slug : "")] = true;
      });
      state.galleryLabels = (state.galleryLabels || []).filter(function (slug) {
        return valid[slug];
      });
      renderGalleryLabelsBar();
      renderSidebarCollectionLabels();
      renderLabelParentSelect();
      renderLabelsManager();
      return state.labels;
    });
  }

  function renderGalleryLabelTree() {
    var treeBox = $("gallery-label-tree");
    if (!treeBox) { return; }
    treeBox.replaceChildren();
    var labels = state.labels || [];
    if (!labels.length) {
      treeBox.appendChild(
        el("div", "label-tree-empty muted", "Nenhuma label cadastrada.")
      );
      return;
    }
    if (typeof UI.renderLabelTree !== "function") { return; }
    var selectedSlug = (state.galleryLabels || [])[0] || "";
    var tree = UI.renderLabelTree(labels, {
      selectedSlug: selectedSlug,
      onSelect: function (slug) {
        var current = state.galleryLabels || [];
        if (current.length === 1 && current[0] === slug) {
          state.galleryLabels = [];
        } else {
          state.galleryLabels = [slug];
        }
        renderGalleryLabelsBar();
        loadGallery(0).catch(function (e) { toast(e.message, "error"); });
      }
    });
    treeBox.appendChild(tree);
    labels.forEach(function (label) {
      var slug = String(label && label.slug ? label.slug : "");
      if (!slug) { return; }
      var node = tree.querySelector(
        '.label-tree-item[data-label-slug="' + slug.replace(/"/g, '\\"') + '"]'
      );
      attachLabelDropTarget(node, slug, label);
    });
  }

  function renderLabelParentSelect() {
    var select = $("label-create-parent");
    if (!select) { return; }
    var current = String(select.value || "");
    select.replaceChildren();
    var rootOption = document.createElement("option");
    rootOption.value = "";
    rootOption.textContent = "Nenhuma (Label raiz)";
    select.appendChild(rootOption);
    (state.labels || []).forEach(function (label) {
      var slug = String(label && label.slug ? label.slug : "");
      if (!slug) { return; }
      var option = document.createElement("option");
      option.value = slug;
      var path = String(label.full_path || slug);
      option.textContent = path + " — " + String(label.name || slug);
      select.appendChild(option);
    });
    var exists = (state.labels || []).some(function (label) {
      return String(label.slug || "") === current;
    });
    select.value = exists ? current : "";
  }

  function renderGalleryLabelsBar() {
    var bar = $("gallery-labels-bar");
    if (!bar) {
      renderGalleryLabelTree();
      return;
    }
    bar.replaceChildren();
    var labels = state.labels || [];
    if (!labels.length) {
      bar.appendChild(el("span", "muted", "Nenhuma label ainda."));
      renderGalleryLabelTree();
      return;
    }
    labels.forEach(function (label) {
      var slug = String(label && label.slug ? label.slug : "");
      if (!slug) { return; }
      var color = /^#[0-9a-fA-F]{6}$/.test(String(label.color || ""))
        ? String(label.color)
        : "#4f8cff";
      var active = (state.galleryLabels || []).indexOf(slug) !== -1;
      var pill = document.createElement("button");
      pill.type = "button";
      pill.className = "label-pill" + (active ? " active" : "");
      pill.dataset.labelSlug = slug;
      pill.style.borderColor = color;
      if (active) { pill.style.background = color; }
      pill.title = String(label.description || label.name || slug);
      pill.appendChild(el("span", null, String(label.name || slug)));
      pill.appendChild(
        el("span", "label-count", "(" + Number(label.asset_count || 0) + ")")
      );
      pill.addEventListener("click", function () {
        var current = state.galleryLabels || [];
        var index = current.indexOf(slug);
        if (index === -1) { current.push(slug); } else { current.splice(index, 1); }
        state.galleryLabels = current;
        renderGalleryLabelsBar();
        loadGallery(0).catch(function (e) { toast(e.message, "error"); });
      });
      attachLabelDropTarget(pill, slug, label);
      bar.appendChild(pill);
    });
    renderGalleryLabelTree();
    renderSidebarCollectionLabels();
  }

  function renderLabelsManager() {
    var box = $("labels-manager-list");
    if (!box) { return; }
    box.replaceChildren();
    var labels = state.labels || [];
    if (!labels.length) {
      box.appendChild(el("div", "muted", "Nenhuma label cadastrada."));
      return;
    }
    labels.forEach(function (label) {
      var slug = String(label.slug || "");
      if (!slug) { return; }
      var row = el("div", "label-manage-row");
      var nameInput = document.createElement("input");
      nameInput.type = "text";
      nameInput.className = "label-manage-name";
      nameInput.value = String(label.name || slug);
      nameInput.setAttribute("aria-label", "Nome da label " + slug);
      var colorInput = document.createElement("input");
      colorInput.type = "color";
      colorInput.className = "label-manage-color";
      colorInput.value = /^#[0-9a-fA-F]{6}$/.test(String(label.color || ""))
        ? String(label.color)
        : "#4f8cff";
      var parentSelect = document.createElement("select");
      parentSelect.className = "label-manage-parent";
      parentSelect.setAttribute("aria-label", "Label pai de " + slug);
      var rootParentOption = document.createElement("option");
      rootParentOption.value = "";
      rootParentOption.textContent = "(raiz)";
      parentSelect.appendChild(rootParentOption);
      labels.forEach(function (other) {
        var otherSlug = String(other.slug || "");
        if (!otherSlug || otherSlug === slug) { return; }
        var option = document.createElement("option");
        option.value = otherSlug;
        option.textContent = String(other.full_path || otherSlug);
        parentSelect.appendChild(option);
      });
      parentSelect.value = label.parent_slug ? String(label.parent_slug) : "";
      var saveBtn = el("button", "secondary", "Salvar");
      saveBtn.type = "button";
      saveBtn.addEventListener("click", async function () {
        try {
          await UI.withLoading(saveBtn, async function () {
            await apiFetch("/api/labels/" + encodeURIComponent(slug), {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                name: String(nameInput.value || "").trim(),
                color: colorInput.value,
                parent_slug: parentSelect.value ? parentSelect.value : null,
              }),
            });
          });
          toast("Label atualizada.", "success");
          await refreshLabelsState(true);
        } catch (e) { toast(e.message, "error"); }
      });
      var deleteBtn = el("button", "danger secondary", "Excluir");
      deleteBtn.type = "button";
      deleteBtn.addEventListener("click", async function () {
        try {
          await UI.withLoading(deleteBtn, async function () {
            await apiFetch("/api/labels/" + encodeURIComponent(slug), {
              method: "DELETE",
            });
          });
          toast("Label excluída.", "success");
          await refreshLabelsState(true);
          loadGallery(0).catch(function () {});
          await loadQueue().catch(function () {});
        } catch (e) { toast(e.message, "error"); }
      });
      row.appendChild(nameInput);
      row.appendChild(colorInput);
      row.appendChild(parentSelect);
      row.appendChild(
        el(
          "span",
          "muted",
          String(label.full_path || slug) + " · " +
          Number(label.asset_count || 0) + " uso(s)"
        )
      );
      row.appendChild(saveBtn);
      row.appendChild(deleteBtn);
      box.appendChild(row);
    });
  }

  var tagsManagerSeq = 0;

  function loadTagsManager(force) {
    var box = $("tags-manage-list");
    var selectEl = $("tags-manage-media-type");
    if (!box || !selectEl) { return Promise.resolve([]); }
    var mediaType = String(selectEl.value || "video");
    var seq = ++tagsManagerSeq;
    return UI.loadTags(mediaType, force !== false).then(function (rows) {
      if (seq !== tagsManagerSeq) { return []; }
      box.replaceChildren();
      if (!rows || !rows.length) {
        box.appendChild(el("div", "muted", "Nenhuma tag para este tipo."));
        return [];
      }
      rows.forEach(function (row) {
        var tagName = String(row && row.tag ? row.tag : "");
        if (!tagName) { return; }
        var line = el("div", "tag-manage-row");
        line.appendChild(el("span", "badge", tagName));
        line.appendChild(el("span", "muted", Number(row.count || 0) + " uso(s)"));
        var renameInput = document.createElement("input");
        renameInput.type = "text";
        renameInput.className = "tag-manage-new-input";
        renameInput.value = tagName;
        renameInput.setAttribute("aria-label", "Novo nome da tag " + tagName);
        var renameBtn = el("button", "secondary", "Renomear");
        renameBtn.type = "button";
        renameBtn.addEventListener("click", async function () {
          var newTag = String(renameInput.value || "").trim();
          if (!newTag || newTag === tagName) { return; }
          try {
            await UI.withLoading(renameBtn, async function () {
              await apiFetch("/api/tags/rename", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  old_tag: tagName,
                  new_tag: newTag,
                  media_type: mediaType || null,
                }),
              });
            });
            toast("Tag renomeada.", "success");
            UI.invalidateTags(mediaType);
            await loadTagsManager(true);
            await loadGalleryTagSuggestions();
            await loadQueue().catch(function () {});
          } catch (e) { toast(e.message, "error"); }
        });
        var deleteBtn = el("button", "danger secondary", "Excluir");
        deleteBtn.type = "button";
        deleteBtn.addEventListener("click", async function () {
          try {
            await UI.withLoading(deleteBtn, async function () {
              var params = new URLSearchParams();
              params.set("tag", tagName);
              if (mediaType) { params.set("media_type", mediaType); }
              await apiFetch("/api/tags?" + params.toString(), { method: "DELETE" });
            });
            toast("Tag removida.", "success");
            UI.invalidateTags(mediaType);
            await loadTagsManager(true);
            await loadGalleryTagSuggestions();
            await loadQueue().catch(function () {});
          } catch (e) { toast(e.message, "error"); }
        });
        line.appendChild(renameInput);
        line.appendChild(renameBtn);
        line.appendChild(deleteBtn);
        box.appendChild(line);
      });
      return rows;
    }).catch(function (e) {
      if (e && e.message) { toast(e.message, "error"); }
      return [];
    });
  }

  function galleryCard(asset) {
    var Curation = window.__BrollCuration;
    if (!Curation || typeof Curation.createAssetCard !== "function") {
      var fallback = el("div", "gallery-card", "#" + asset.id + " " + (asset.title || ""));
      fallback.dataset.assetId = String(asset.id);
      return fallback;
    }
    return Curation.createAssetCard(asset, {
      mode: "collection",
      labels: state.labels || [],
      getSelectedAssetIds: function () { return gallerySelectedIds(); },
      onSelectionChange: refreshGallerySelectedCount,
      onUpdated: function () {
        if (state.galleryLabels && state.galleryLabels.length) {
          refreshLabelsState(true).catch(function () {});
        }
      },
      onOpenDetails: function (target) {
        UI.openAssetDrawer(target, async function () {
          await loadGallery(state.galleryPage);
          UI.refreshBadges();
        });
      },
      onCopied: function () {
        refreshGallerySelectedCount();
        return loadGallery(state.galleryPage).catch(function () {});
      },
      onChanged: function () {
        return loadGallery(state.galleryPage)
          .then(function () { return UI.refreshBadges(); })
          .catch(function () {});
      },
      onVoltarCuradoria: function () {
        return loadGallery(state.galleryPage)
          .then(function () { return loadQueue(); })
          .then(function () { return UI.refreshBadges(); })
          .catch(function () {});
      },
      onDeleted: function () {
        return loadGallery(state.galleryPage)
          .then(function () { return UI.refreshBadges(); })
          .catch(function () {});
      }
    });
  }

  function templateThumbUrl(record) {
    var slug = String(record && record.slug ? record.slug : "");
    var updated = String(record && record.updated_at ? record.updated_at : "");
    return "/api/templates/" + encodeURIComponent(slug) + "/thumb?v=" +
      encodeURIComponent(updated);
  }

  function templateBadge(text, iconName, tooltip) {
    return iconBadge("badge class-badge", iconName, text, tooltip);
  }

  async function copyTemplateSchema(slug, button) {
    UI.withLoading(button, async function () {
      try {
        var response = await apiFetch(
          "/api/templates/" + encodeURIComponent(slug) + "/schema"
        );
        var schema = await response.json();
        await copyScriptText(
          JSON.stringify(schema, null, 2),
          "Schema do template copiado (MCP).",
          "Schema: "
        );
      } catch (error) {
        toast(error && error.message ? error.message : String(error), "error");
      }
    });
  }

  function openTemplateEditor(slug) {
    activateTab("ingest");
    var subtabBtn = document.querySelector('[data-subtab="templates"]');
    if (subtabBtn) { subtabBtn.click(); }
    function selectInEditor() {
      var card = document.querySelector(
        '#tpl-list .template-card[data-template-slug="' + String(slug).replace(/"/g, '\\"') + '"]'
      );
      if (!card) { return false; }
      var editBtn = Array.from(card.querySelectorAll("button")).find(function (btn) {
        return /editar/i.test(String(btn.textContent || ""));
      });
      if (editBtn) { editBtn.click(); } else { card.click(); }
      if (typeof card.scrollIntoView === "function") {
        card.scrollIntoView({ block: "nearest" });
      }
      return true;
    }
    function trySelect(attempt) {
      if (selectInEditor()) { return; }
      if (attempt >= 12) { return; }
      if (window.BrollTemplates && typeof window.BrollTemplates.load === "function") {
        Promise.resolve(window.BrollTemplates.load()).then(function () {
          if (!selectInEditor()) {
            window.setTimeout(function () { trySelect(attempt + 1); }, 120);
          }
        }).catch(function () {});
        return;
      }
      window.setTimeout(function () { trySelect(attempt + 1); }, 120);
    }
    window.setTimeout(function () { trySelect(0); }, 0);
  }

  function templateCard(record) {
    var slug = String(record && record.slug ? record.slug : "");
    var card = el("article", "gallery-card template-collection-card");
    card.dataset.mediaType = "template";
    card.dataset.templateSlug = slug;
    var topbar = el("div", "card-topbar");
    topbar.appendChild(templateBadge("Template HTML", "template", "Template ou overlay HTML"));
    topbar.appendChild(
      iconBadge("badge card-id-chip", "tag", slug, "Slug do template: " + slug)
    );
    card.appendChild(topbar);
    var title = el("div", "card-title-display", String(record.name || slug));
    title.setAttribute("data-tooltip", "Nome do template HTML");
    card.appendChild(title);
    var thumb = document.createElement("img");
    thumb.className = "template-card-thumb collection-template-thumb";
    thumb.src = templateThumbUrl(record);
    thumb.alt = "Preview do template " + String(record.name || slug);
    thumb.loading = "lazy";
    card.appendChild(thumb);
    if (record.description) {
      var desc = el("p", "template-description muted", String(record.description));
      card.appendChild(desc);
    }
    var tags = Array.isArray(record.tags) ? record.tags : [];
    var labels = Array.isArray(record.labels) ? record.labels : [];
    if (tags.length || labels.length) {
      var chips = el("div", "chips template-meta-chips");
      tags.forEach(function (tag) {
        chips.appendChild(
          iconBadge("badge tag-chip-badge", "tag", String(tag), "Tag: " + String(tag))
        );
      });
      labels.forEach(function (labelSlug) {
        chips.appendChild(
          iconBadge("badge label-chip", "folder", String(labelSlug), "Label: " + String(labelSlug))
        );
      });
      card.appendChild(chips);
    }
    var actions = el("div", "card-actions template-actions");
    var openBtn = iconButton(
      "secondary open-template-editor-btn",
      "edit",
      "Abrir no Editor de Templates",
      "Abre este template no editor de Templates & Overlays HTML"
    );
    openBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      openTemplateEditor(slug);
    });
    actions.appendChild(openBtn);
    var schemaBtn = iconButton(
      "secondary copy-template-schema-btn",
      "copy",
      "Copiar Schema (MCP)",
      "Copia o JSON do schema dinâmico deste template para MCP/API"
    );
    schemaBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      copyTemplateSchema(slug, schemaBtn);
    });
    actions.appendChild(schemaBtn);
    card.appendChild(actions);
    return card;
  }

  function templateMatchesFilters(record) {
    var qInput = $("gallery-q");
    var query = qInput ? String(qInput.value || "").trim().toLowerCase() : "";
    if (query) {
      var haystack = [
        String(record.name || ""),
        String(record.slug || ""),
        String(record.description || ""),
        (Array.isArray(record.tags) ? record.tags : []).join(" ")
      ].join(" ").toLowerCase();
      if (haystack.indexOf(query) === -1) { return false; }
    }
    var tagEl = $("gallery-tag");
    var tagText = tagEl ? String(tagEl.value || "").trim() : "";
    if (tagText) {
      var requiredTags = parseTags(tagText);
      var ownTags = Array.isArray(record.tags) ? record.tags : [];
      if (!requiredTags.every(function (tag) { return ownTags.indexOf(tag) !== -1; })) {
        return false;
      }
    }
    var activeLabels = state.galleryLabels || [];
    if (activeLabels.length) {
      var ownLabels = Array.isArray(record.labels) ? record.labels : [];
      if (!activeLabels.every(function (slug) { return ownLabels.indexOf(slug) !== -1; })) {
        return false;
      }
    }
    return true;
  }

  async function loadGalleryTemplates() {
    var response = await apiFetch("/api/templates");
    var templates = await response.json();
    var filtered = (Array.isArray(templates) ? templates : []).filter(
      templateMatchesFilters
    );
    state.galleryPage = 0;
    state.galleryTotal = filtered.length;
    galleryGrid.replaceChildren();
    if (!filtered.length) {
      galleryGrid.appendChild(
        el("div", "empty", "Nenhum template HTML encontrado neste filtro.")
      );
    }
    filtered.forEach(function (record) {
      galleryGrid.appendChild(templateCard(record));
    });
    var selectPageInput = $("gallery-select-page");
    if (selectPageInput) { selectPageInput.checked = false; }
    refreshGallerySelectedCount();
    var pageInfo = $("gallery-page-info");
    if (pageInfo) {
      pageInfo.textContent = "Página 1 · " + filtered.length + " template(s)";
    }
    var prevBtn = $("gallery-prev");
    if (prevBtn) { prevBtn.disabled = true; }
    var nextBtn = $("gallery-next");
    if (nextBtn) { nextBtn.disabled = true; }
  }

  var gallerySearchTimer = null;

  async function loadGallery(page) {
    state.galleryPage = Math.max(0, page || 0);
    var mediaType = galleryTypeValue();
    if (mediaType === "template") {
      await loadGalleryTemplates();
      return;
    }
    var params = new URLSearchParams();
    params.set("status", "approved");
    if (mediaType) { params.set("media_type", mediaType); }
    var tagEl = $("gallery-tag");
    var tagText = tagEl ? String(tagEl.value || "").trim() : "";
    if (tagText) {
      parseTags(tagText).forEach(function (tag) { params.append("tags", tag); });
    }
    var orientationInput = $("gallery-orientation");
    if (orientationInput && orientationInput.value && orientationInput.value !== "any") {
      params.set("orientation", orientationInput.value);
    }
    var qInput = $("gallery-q");
    var q = qInput ? String(qInput.value || "").trim() : "";
    if (q) { params.set("q", q); }
    (state.galleryLabels || []).forEach(function (labelSlug) {
      params.append("labels", labelSlug);
    });
    var sortEl = $("gallery-sort");
    params.set("sort_by", sortEl ? sortEl.value : "newest");
    params.set("limit", String(state.galleryLimit));
    params.set("offset", String(state.galleryPage * state.galleryLimit));
    var response = await apiFetch("/api/assets?" + params.toString());
    var total = Number(response.headers.get("x-total-count") || 0);
    state.galleryTotal = total;
    var assets = await response.json();
    galleryGrid.replaceChildren();
    if (!assets.length) {
      galleryGrid.appendChild(el("div", "empty", "Nenhum asset aprovado neste filtro."));
    }
    assets.forEach(function (asset) { galleryGrid.appendChild(galleryCard(asset)); });
    var selectPageInput = $("gallery-select-page");
    if (selectPageInput) { selectPageInput.checked = false; }
    refreshGallerySelectedCount();
    var pageInfo = $("gallery-page-info");
    if (pageInfo) {
      pageInfo.textContent =
        "Página " + (state.galleryPage + 1) + " · " + total + " itens";
    }
    var prevBtn = $("gallery-prev");
    if (prevBtn) { prevBtn.disabled = state.galleryPage <= 0; }
    var nextBtn = $("gallery-next");
    if (nextBtn) {
      nextBtn.disabled = (state.galleryPage + 1) * state.galleryLimit >= total;
    }
  }

  var galleryPrev = $("gallery-prev");
  if (galleryPrev) {
    galleryPrev.addEventListener("click", function () {
      loadGallery(state.galleryPage - 1).catch(function (e) { toast(e.message); });
    });
  }
  var galleryNext = $("gallery-next");
  if (galleryNext) {
    galleryNext.addEventListener("click", function () {
      loadGallery(state.galleryPage + 1).catch(function (e) { toast(e.message); });
    });
  }
  var galleryFilterBtn = $("gallery-filter-btn");
  if (galleryFilterBtn) {
    galleryFilterBtn.addEventListener("click", function () {
      loadGallery(0).catch(function (e) { toast(e.message); });
    });
  }
  var galleryQInput = $("gallery-q");
  if (galleryQInput) {
    galleryQInput.addEventListener("input", function () {
      if (gallerySearchTimer) { window.clearTimeout(gallerySearchTimer); }
      gallerySearchTimer = window.setTimeout(function () {
        gallerySearchTimer = null;
        loadGallery(0).catch(function (e) { toast(e.message, "error"); });
      }, 220);
    });
    galleryQInput.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        if (gallerySearchTimer) { window.clearTimeout(gallerySearchTimer); gallerySearchTimer = null; }
        loadGallery(0).catch(function (e) { toast(e.message, "error"); });
      }
    });
  }
  var galleryTagInput = $("gallery-tag");
  if (galleryTagInput) {
    galleryTagInput.addEventListener("change", function () {
      loadGallery(0).catch(function (e) { toast(e.message, "error"); });
    });
  }
  var galleryOrientationInput = $("gallery-orientation");
  if (galleryOrientationInput) {
    galleryOrientationInput.addEventListener("change", function () {
      loadGallery(0).catch(function (e) { toast(e.message, "error"); });
    });
  }
  var gallerySortSelect = $("gallery-sort");
  if (gallerySortSelect) {
    gallerySortSelect.addEventListener("change", function () {
      loadGallery(0).catch(function (e) { toast(e.message, "error"); });
    });
  }
  document.querySelectorAll(".gallery-type-tab").forEach(function (btn) {
    btn.addEventListener("click", function () {
      setGalleryType(btn.getAttribute("data-gallery-type") || "");
      loadGallery(0).catch(function (e) { toast(e.message, "error"); });
    });
  });
  var galleryMediaSelect = $("gallery-media-type");
  if (galleryMediaSelect) {
    galleryMediaSelect.addEventListener("change", function () {
      setGalleryType(galleryMediaSelect.value || "");
      loadGallery(0).catch(function (e) { toast(e.message, "error"); });
    });
  }
  function renderPreferencesWallpapers(library) {
    var grid = $("wallpaper-library-grid");
    if (!grid) { return; }
    grid.replaceChildren();
    var presets = library && Array.isArray(library.presets) ? library.presets : [];
    var images = library && Array.isArray(library.images) ? library.images : [];
    presets.forEach(function (preset) {
      var id = String(preset && preset.id ? preset.id : "");
      if (!id) { return; }
      var card = el("div", "wallpaper-thumb");
      card.dataset.wallpaperPreset = id;
      card.style.background = String(preset.preview_css || "");
      card.textContent = String(preset.label || id);
      card.setAttribute("data-tooltip", "Wallpaper preset: " + id);
      grid.appendChild(card);
    });
    images.forEach(function (image) {
      var name = typeof image === "string"
        ? image
        : String(image && image.name ? image.name : "");
      if (!name) { return; }
      var card = el("div", "wallpaper-thumb");
      card.dataset.wallpaperImage = name;
      card.style.backgroundImage = "url(" + UI.wallpaperUrl(name) + ")";
      card.style.backgroundSize = "cover";
      card.style.backgroundPosition = "center";
      card.textContent = name;
      var removeBtn = el("button", "danger secondary", "Remover");
      removeBtn.type = "button";
      removeBtn.addEventListener("click", async function (event) {
        event.preventDefault();
        event.stopPropagation();
        try {
          await apiFetch("/api/wallpapers/" + encodeURIComponent(name), {
            method: "DELETE"
          });
          toast("Wallpaper removido: " + name, "success");
          await loadPreferencesWallpapers(true);
        } catch (e) { toast(e.message, "error"); }
      });
      card.appendChild(removeBtn);
      grid.appendChild(card);
    });
    if (!grid.childNodes.length) {
      grid.appendChild(el("div", "muted", "Nenhum wallpaper disponível."));
    }
  }

  function loadPreferencesWallpapers(force) {
    if (!UI.loadWallpapers) { return Promise.resolve({ presets: [], images: [] }); }
    return UI.loadWallpapers(force === true).then(function (library) {
      renderPreferencesWallpapers(library);
      return library;
    }).catch(function () { return { presets: [], images: [] }; });
  }

  var preferencesWallpaperUploadBtn = $("preferences-wallpaper-upload-btn");
  if (preferencesWallpaperUploadBtn) {
    preferencesWallpaperUploadBtn.addEventListener("click", function () {
      var fileInput = $("preferences-wallpaper-file");
      var file = fileInput && fileInput.files && fileInput.files[0];
      if (!file) {
        toast("Selecione uma imagem de wallpaper.", "warn");
        return;
      }
      UI.withLoading(preferencesWallpaperUploadBtn, async function () {
        try {
          var form = new FormData();
          form.append("file", file, file.name || "wallpaper.png");
          var response = await apiFetch("/api/wallpapers", {
            method: "POST",
            body: form
          });
          var saved = await response.json();
          if (fileInput) { fileInput.value = ""; }
          toast("Wallpaper salvo: " + saved.name, "success");
          await loadPreferencesWallpapers(true);
        } catch (e) { toast(e.message, "error"); }
      });
    });
  }

  var galleryNewLabelBtn = $("gallery-new-label-btn");
  if (galleryNewLabelBtn) {
    galleryNewLabelBtn.addEventListener("click", function () {
      activateTab("preferences");
      var panel = $("collection-manage-panel");
      if (panel && "open" in panel) { panel.open = true; }
      if (panel && panel.scrollIntoView) { panel.scrollIntoView({ block: "nearest" }); }
      var nameInput = $("label-create-name");
      if (nameInput) { nameInput.focus(); }
    });
  }
  var labelCreateSaveBtn = $("label-create-save");
  if (labelCreateSaveBtn) {
    labelCreateSaveBtn.addEventListener("click", function () {
      var nameInput = $("label-create-name");
      var colorInput = $("label-create-color");
      var slugInput = $("label-create-slug");
      var descInput = $("label-create-description");
      var parentSelect = $("label-create-parent");
      var nameValue = nameInput ? String(nameInput.value || "").trim() : "";
      if (!nameValue) { toast("Informe o nome da Label.", "warn"); return; }
      var payload = {
        name: nameValue,
        color: colorInput ? String(colorInput.value || "#4f8cff") : "#4f8cff",
        description: descInput ? String(descInput.value || "") : "",
        parent_slug: parentSelect && parentSelect.value ? String(parentSelect.value) : null,
      };
      var slugText = slugInput ? String(slugInput.value || "").trim() : "";
      if (slugText) { payload.slug = slugText; }
      UI.withLoading(labelCreateSaveBtn, async function () {
        try {
          await apiFetch("/api/labels", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          if (nameInput) { nameInput.value = ""; }
          if (slugInput) { slugInput.value = ""; }
          if (descInput) { descInput.value = ""; }
          if (parentSelect) { parentSelect.value = ""; }
          toast("Label criada.", "success");
          await refreshLabelsState(true);
          await loadGallery(0).catch(function () {});
        } catch (e) { toast(e.message, "error"); }
      });
    });
  }
  var tagsManageSelect = $("tags-manage-media-type");
  if (tagsManageSelect) {
    tagsManageSelect.addEventListener("change", function () {
      loadTagsManager(true);
    });
  }
  function gallerySelectedIds() {
    return Array.from(galleryGrid.querySelectorAll(".batch-select:checked")).map(
      function (input) { return Number(input.value); }
    );
  }

  async function galleryBatchTags(mode) {
    var ids = gallerySelectedIds();
    if (!ids.length) { throw new Error("Nenhum item selecionado na galeria"); }
    var parsed = parseTags($("gallery-batch-tags").value);
    var check = UI.validateTags(parsed);
    if (check.invalid.length) {
      throw new Error(
        "Tags inválidas: " + check.invalid.join(", ") +
        " — use prefixo:slug (ent, tipo, tema, uso, sfx, music, mood)."
      );
    }
    await apiFetch("/api/assets/batch-tags", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        asset_ids: ids,
        add_tags: mode === "add" ? check.valid : [],
        remove_tags: mode === "remove" ? check.valid : [],
      }),
    });
    toast(mode === "add" ? "Tags adicionadas." : "Tags removidas.", "success");
    await loadGallery(state.galleryPage);
  }

  async function galleryBatchStatus(status) {
    var ids = gallerySelectedIds();
    if (!ids.length) { throw new Error("Nenhum item selecionado na galeria"); }
    var response = await apiFetch("/api/assets/batch-status", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ asset_ids: ids, status: status, delete_files: false }),
    });
    var result = await response.json();
    toast(
      "Atualizados: " + result.updated.length + " · Ausentes: " + result.missing.length,
      "success"
    );
    await loadGallery(state.galleryPage);
    UI.refreshBadges();
  }

  var galleryClearBtn = $("gallery-clear-btn");
  if (galleryClearBtn) {
    galleryClearBtn.addEventListener("click", async function () {
      var orientationEl = $("gallery-orientation");
      var tagEl = $("gallery-tag");
      var qEl = $("gallery-q");
      var sortEl = $("gallery-sort");
      state.galleryLabels = [];
      setGalleryType("");
      if (orientationEl) { orientationEl.value = "any"; }
      if (tagEl) { tagEl.value = ""; }
      if (qEl) { qEl.value = ""; }
      if (sortEl) { sortEl.value = "newest"; }
      renderGalleryLabelsBar();
      var resultsEl = $("gallery-results");
      if (resultsEl) { resultsEl.replaceChildren(); }
      loadGallery(0).catch(function (e) { toast(e.message, "error"); });
    });
  }

  var gallerySelectPage = $("gallery-select-page");
  if (gallerySelectPage && galleryGrid) {
    gallerySelectPage.addEventListener("change", function () {
      galleryGrid.querySelectorAll(".batch-select").forEach(function (box) {
        box.checked = gallerySelectPage.checked;
      });
      refreshGallerySelectedCount();
    });
  }

  var galleryBatchApproveBtn = $("gallery-batch-approve-btn");
  if (galleryBatchApproveBtn) {
    galleryBatchApproveBtn.addEventListener("click", function () {
      galleryBatchStatus("approved").catch(function (e) { toast(e.message, "error"); });
    });
  }
  var galleryBatchRejectBtn = $("gallery-batch-reject-btn");
  if (galleryBatchRejectBtn) {
    galleryBatchRejectBtn.addEventListener("click", function () {
      galleryBatchStatus("rejected").catch(function (e) { toast(e.message, "error"); });
    });
  }

  var galleryApplyTagsBtn = $("gallery-apply-tags-btn");
  if (galleryApplyTagsBtn) {
    galleryApplyTagsBtn.addEventListener("click", function () {
      galleryBatchTags("add").catch(function (e) { toast(e.message, "error"); });
    });
  }
  var galleryRemoveTagsBtn = $("gallery-remove-tags-btn");
  if (galleryRemoveTagsBtn) {
    galleryRemoveTagsBtn.addEventListener("click", function () {
      galleryBatchTags("remove").catch(function (e) { toast(e.message, "error"); });
    });
  }
  var gallerySemanticBtn = $("gallery-semantic-btn");
  if (gallerySemanticBtn) {
    gallerySemanticBtn.addEventListener("click", async function () {
      var resultsEl = $("gallery-results");
      resultsEl.replaceChildren();
      var mediaType = $("gallery-media-type").value;
      var endpoint = mediaType === "music" ? "/api/music/search" : mediaType === "sfx" ? "/api/sfx/search" : "/api/search";
      try {
        var response = await apiFetch(endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query: $("gallery-q").value, limit: 10 })
        });
        var hits = await response.json();
        if (!hits.length) { resultsEl.appendChild(el("div", "empty", "Nenhum resultado semântico.")); return; }
        hits.forEach(function (hit) {
          var box = el("div", "result-line");
          var assetId = hit.asset_id || hit.id;
          var img = el("img", null);
          img.src = mediaUrl("thumbs", assetId);
          img.alt = "";
          box.appendChild(img);
          var score = typeof hit.score === "number" ? hit.score : 0;
          box.appendChild(el("div", null, "#" + assetId + " · score " + score.toFixed(3)));
          var hitPath = (hit.asset && hit.asset.file_path) || hit.file_path || "";
          var copyHitBtn = iconButton(
            "secondary",
            "copy",
            "Copiar caminho",
            "Copia o caminho do asset encontrado na busca semântica"
          );
          copyHitBtn.addEventListener("click", async function () {
            try {
              await navigator.clipboard.writeText(String(hitPath));
              toast("Caminho copiado.");
            } catch (e) { toast("Caminho: " + hitPath); }
          });
          var downloadHitBtn = iconButton(
            "secondary",
            "download",
            "Baixar",
            "Baixa o arquivo do asset encontrado na busca semântica"
          );
          downloadHitBtn.addEventListener("click", function () {
            var anchor = document.createElement("a");
            anchor.href = mediaUrl("media", assetId);
            anchor.download = "";
            document.body.appendChild(anchor);
            anchor.click();
            anchor.remove();
          });
          box.appendChild(copyHitBtn);
          box.appendChild(downloadHitBtn);
          resultsEl.appendChild(box);
        });
      } catch (e) { toast(e.message); }
    });
  }

  /* ---------------- entidades & YouTube ---------------- */

  function formatDurationMmSs(seconds) {
    if (seconds == null) { return "?"; }
    var total = Math.max(0, Math.round(Number(seconds)));
    var minutes = Math.floor(total / 60);
    var remainder = total % 60;
    return minutes + ":" + String(remainder).padStart(2, "0");
  }

  function closeDiscoverEmbeds(root) {
    if (!root) { return; }
    root.querySelectorAll(".discover-item").forEach(function (item) {
      if (!item.querySelector(".yt-embed-wrap")) { return; }
      if (typeof item.__restoreDiscoverEmbed === "function") {
        item.__restoreDiscoverEmbed();
      }
    });
  }

  function createDiscoverCard(video) {
    var item = el("div", "discover-item surface");
    item.dataset.videoId = String(video.video_id || "");
    var thumbUrl = String(video.thumbnail_url || "");
    var mediaBox = el("div", "yt-media");
    mediaBox.style.position = "relative";
    var thumb;
    if (thumbUrl) {
      thumb = document.createElement("img");
      thumb.className = "yt-thumb";
      thumb.src = thumbUrl;
      thumb.alt = String(video.title || "Thumbnail do YouTube");
      thumb.loading = "lazy";
      thumb.style.display = "block";
      thumb.style.width = "100%";
      thumb.style.aspectRatio = "16 / 9";
      thumb.style.objectFit = "cover";
      thumb.style.borderRadius = "12px";
    } else {
      thumb = el("div", "yt-thumb yt-thumb-placeholder", "Sem thumbnail");
    }
    var previewBtn = iconButton(
      "secondary yt-preview-btn",
      "play",
      "Assistir",
      "Abre o preview embed do YouTube dentro deste card"
    );
    previewBtn.style.position = "absolute";
    previewBtn.style.left = "50%";
    previewBtn.style.top = "50%";
    previewBtn.style.transform = "translate(-50%, -50%)";
    mediaBox.appendChild(thumb);
    mediaBox.appendChild(previewBtn);
    item.appendChild(mediaBox);

    var duration = formatDurationMmSs(video.duration_sec);
    item.appendChild(
      el("div", "yt-title", String(video.title || "Vídeo do YouTube"))
    );
    item.appendChild(
      el(
        "div",
        "yt-meta muted",
        duration + " · " + String(video.channel || "")
      )
    );

    var actions = el("div", "card-actions discover-actions");
    var sliceBtn = iconButton(
      "secondary yt-slice-btn",
      "layers",
      "Fatiar para Entidade",
      "Preenche a URL no formulário de fatiamento de entidade"
    );
    sliceBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      $("slice-url").value = video.url;
      $("slice-entity").focus();
      toast("URL preenchida no formulário de fatiamento.", "success");
    });
    actions.appendChild(sliceBtn);
    item.appendChild(actions);

    function restoreDiscoverEmbed() {
      mediaBox.replaceChildren(thumb, previewBtn);
      thumb.hidden = false;
      previewBtn.hidden = false;
      item.classList.remove("embed-active");
    }
    item.__restoreDiscoverEmbed = restoreDiscoverEmbed;

    previewBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      var wasOpen = Boolean(item.querySelector(".yt-embed-wrap"));
      closeDiscoverEmbeds(item.parentNode);
      if (wasOpen) { return; }
      var embedUrl = String(video.embed_url || "");
      if (!embedUrl) {
        toast("Preview embed indisponível para este vídeo.", "warn");
        return;
      }
      var wrap = el("div", "yt-embed-wrap");
      var iframe = document.createElement("iframe");
      iframe.className = "yt-embed";
      iframe.src = embedUrl;
      iframe.setAttribute("allow", "autoplay; encrypted-media");
      iframe.setAttribute("allowfullscreen", "");
      iframe.setAttribute("title", String(video.title || "Preview do YouTube"));
      iframe.style.display = "block";
      iframe.style.width = "100%";
      iframe.style.aspectRatio = "16 / 9";
      iframe.style.border = "0";
      iframe.style.borderRadius = "12px";
      wrap.appendChild(iframe);
      thumb.hidden = true;
      previewBtn.hidden = true;
      mediaBox.replaceChildren(wrap);
      item.classList.add("embed-active");
    });
    return item;
  }

  var discoverBtn = $("discover-btn");
  if (discoverBtn) {
    discoverBtn.addEventListener("click", function () {
      var resultsEl = $("discover-results");
      resultsEl.replaceChildren();
      var query = $("discover-query").value.trim();
      if (!query) {
        toast("Digite um termo para buscar no YouTube.", "warn");
        return;
      }
      UI.withLoading(discoverBtn, async function () {
        try {
          var maxResultsInput = $("discover-max-results");
          var minSecInput = $("discover-min-sec");
          var maxSecInput = $("discover-max-sec");
          var params = new URLSearchParams({
            query: query,
            max_results: maxResultsInput && maxResultsInput.value ? maxResultsInput.value : "5",
            min_sec: minSecInput && minSecInput.value ? minSecInput.value : "120",
            max_sec: maxSecInput && maxSecInput.value ? maxSecInput.value : "7200",
          });
          var response = await apiFetch("/api/discover?" + params.toString());
          var videos = await response.json();
          if (!videos.length) {
            resultsEl.appendChild(el("div", "empty", "Nenhum vídeo encontrado."));
            return;
          }
          videos.forEach(function (video) {
            resultsEl.appendChild(createDiscoverCard(video));
          });
        } catch (e) { toast(e.message, "error"); }
      });
    });
  }

  var sliceEntityInput = $("slice-entity");
  if (sliceEntityInput) {
    sliceEntityInput.addEventListener("input", function () {
      var preview = $("slice-entity-preview");
      if (preview) {
        var slug = sliceEntityInput.value.trim().toLowerCase()
          .replace(/[\s_]+/g, "-")
          .replace(/[^a-z0-9-]/g, "")
          .replace(/-+/g, "-")
          .replace(/^-|-$/g, "");
        preview.textContent = slug ? "ent:" + slug : "ent:…";
      }
    });
  }

  var SLUG_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
  var sliceBtn = $("slice-submit-btn");
  if (sliceBtn) {
    sliceBtn.addEventListener("click", function () {
      var urlValue = $("slice-url").value.trim();
      var slugValue = $("slice-entity").value.trim();
      var labelEl = $("slice-progress-label");
      if (!urlValue) {
        if (labelEl) { labelEl.textContent = "Informe a URL ou caminho do vídeo."; }
        toast("Informe a URL ou caminho do vídeo.", "warn");
        return;
      }
      if (!SLUG_PATTERN.test(slugValue)) {
        var suggestion = slugValue.toLowerCase()
          .replace(/[\s_]+/g, "-")
          .replace(/[^a-z0-9-]/g, "")
          .replace(/-+/g, "-")
          .replace(/^-|-$/g, "");
        var warning =
          "Slug inválido: use minúsculas, números e hífens" +
          (suggestion ? " (ex.: \"" + suggestion + "\")." : ".");
        if (labelEl) { labelEl.textContent = warning; }
        toast(warning, "warn");
        return;
      }
      var fitSelect = $("slice-fit-mode");
      UI.withLoading(sliceBtn, async function () {
        try {
          var response = await apiFetch("/api/jobs/slice-entity", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              url_or_path: urlValue,
              entity_slug: slugValue,
              max_clips: Number($("slice-max-clips").value || 30),
              auto_approve: $("slice-approve").checked,
              fit_mode: fitSelect && fitSelect.value ? fitSelect.value : "auto"
            })
          });
          var job = await response.json();
          pollJob(job.job_id, { wrap: $("slice-progress-wrap"), bar: $("slice-progress-bar"), label: $("slice-progress-label") }, async function (current) {
            var jobErrors = current.errors || [];
            if (current.status === "failed" || jobErrors.length > 0) {
              var firstError = jobErrors.length ? String(jobErrors[0]) : "erro desconhecido";
              var message = "Fatiamento falhou (" + jobErrors.length + " erro(s)): " + firstError;
              toast(message, "error");
              var label = $("slice-progress-label");
              if (label) { label.textContent = message; }
              await loadQueue();
              return;
            }
            toast("Fatiamento concluído: " + (current.created_ids || []).length + " clipes.", "success");
            await loadQueue();
            await UI.refreshBadges();
          }, handleJobProgress);
        } catch (e) { toast(e.message, "error"); }
      });
    });
  }

  /* ---------------- roteiro & sugestões (Kdenlive + MCP/API) ---------------- */

  var scriptFile = $("script-file");
  if (scriptFile) {
    scriptFile.addEventListener("change", async function () {
      var file = scriptFile.files && scriptFile.files[0];
      if (!file) { return; }
      $("script-srt").value = await file.text();
    });
  }
  var scriptSrtBox = $("script-srt");
  if (scriptSrtBox) {
    scriptSrtBox.addEventListener("dragover", function (event) { event.preventDefault(); });
    scriptSrtBox.addEventListener("drop", async function (event) {
      event.preventDefault();
      var dropped = event.dataTransfer && event.dataTransfer.files
        ? event.dataTransfer.files[0]
        : null;
      if (dropped) { scriptSrtBox.value = await dropped.text(); }
    });
  }

  function copyScriptText(text, successMessage, fallbackPrefix) {
    if (
      window.__BrollCuration
      && typeof window.__BrollCuration.copyToClipboard === "function"
    ) {
      return window.__BrollCuration.copyToClipboard(
        text, successMessage, fallbackPrefix
      );
    }
    var value = String(text == null ? "" : text);
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(value).then(function () {
        toast(successMessage || "Copiado.", "success");
        return true;
      }).catch(function () {
        toast((fallbackPrefix || "Conteúdo: ") + value.slice(0, 180), "info");
        return false;
      });
    }
    toast((fallbackPrefix || "Conteúdo: ") + value.slice(0, 180), "info");
    return Promise.resolve(false);
  }

  var SCRIPT_CLASS_CONFIGS = [
    { container: "script-matched-list", key: "videos", label: "Vídeos" },
    { container: "script-gaps-list", key: "images", label: "Imagens" },
    { container: "script-sfx-list", key: "sfx", label: "SFX" },
    { container: "script-music-list", key: "music", label: "Músicas" }
  ];

  function createSuggestionPreview(suggestion) {
    var item = el("div", "script-suggestion");
    item.dataset.assetId = String(suggestion.asset_id);
    item.dataset.mediaType = String(suggestion.media_type || "video");
    var mediaType = String(suggestion.media_type || "video");
    if (mediaType === "video") {
      var video = document.createElement("video");
      video.controls = true;
      video.preload = "metadata";
      video.muted = true;
      video.loop = true;
      video.playsInline = true;
      video.setAttribute("muted", "");
      video.setAttribute("playsinline", "");
      video.src = mediaUrl("media", suggestion.asset_id, { web_preview: "1" });
      video.poster = mediaUrl("thumbs", suggestion.asset_id);
      item.appendChild(video);
    } else if (mediaType === "image") {
      var image = document.createElement("img");
      image.className = "script-suggestion-image";
      image.src = mediaUrl("media", suggestion.asset_id);
      image.alt = String(suggestion.title || "Imagem sugerida");
      item.appendChild(image);
    } else {
      var wave = el("img", "waveform");
      wave.src = mediaUrl("thumbs", suggestion.asset_id);
      wave.alt = "Waveform";
      item.appendChild(wave);
      var audio = document.createElement("audio");
      audio.controls = true;
      audio.preload = "metadata";
      audio.src = mediaUrl("media", suggestion.asset_id);
      item.appendChild(audio);
    }
    var meta = el(
      "div",
      "script-suggestion-meta",
      "#" + String(suggestion.asset_id) + " · " +
      String(suggestion.title || "") + " · score " +
      Number(suggestion.score || 0).toFixed(2) +
      (suggestion.reason ? " · " + String(suggestion.reason) : "")
    );
    item.appendChild(meta);
    var suggestionTags = Array.isArray(suggestion.tags) ? suggestion.tags : [];
    var suggestionLabels = Array.isArray(suggestion.labels) ? suggestion.labels : [];
    if (suggestionTags.length || suggestionLabels.length) {
      var chips = el("div", "chips script-suggestion-chips");
      suggestionTags.forEach(function (tag) {
        chips.appendChild(
          iconBadge("badge tag-chip-badge", "tag", String(tag), "Tag: " + String(tag))
        );
      });
      suggestionLabels.forEach(function (labelSlug) {
        chips.appendChild(
          iconBadge("badge label-chip", "folder", String(labelSlug), "Label: " + String(labelSlug))
        );
      });
      item.appendChild(chips);
    }
    var actions = el("div", "card-actions script-suggestion-actions");
    var copyPathBtn = iconButton(
      "secondary",
      "kdenlive",
      "Copiar caminho (Kdenlive)",
      "Copia o caminho do arquivo para usar na timeline do Kdenlive"
    );
    copyPathBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      copyScriptText(
        String(suggestion.file_path || ""),
        "Caminho copiado (Kdenlive).",
        "Caminho: "
      );
    });
    actions.appendChild(copyPathBtn);
    var copyJsonBtn = iconButton(
      "secondary",
      "copy",
      "Copiar JSON (MCP/API)",
      "Copia o JSON desta sugestão para integrar via MCP/API"
    );
    copyJsonBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      copyScriptText(
        JSON.stringify(suggestion, null, 2),
        "JSON do asset copiado (MCP/API).",
        "JSON: "
      );
    });
    actions.appendChild(copyJsonBtn);
    item.appendChild(actions);
    return item;
  }

  function renderScriptSuggestions(report) {
    var cues = report && Array.isArray(report.cues) ? report.cues : [];
    var totals = { videos: 0, images: 0, sfx: 0, music: 0 };
    var coveredCues = 0;
    cues.forEach(function (cue) {
      var cueHasAny = false;
      SCRIPT_CLASS_CONFIGS.forEach(function (config) {
        var items = Array.isArray(cue[config.key]) ? cue[config.key] : [];
        if (items.length) { totals[config.key] += items.length; cueHasAny = true; }
      });
      if (cueHasAny) { coveredCues += 1; }
    });
    SCRIPT_CLASS_CONFIGS.forEach(function (config) {
      var box = $(config.container);
      if (!box) { return; }
      box.replaceChildren();
      var rendered = 0;
      cues.forEach(function (cue) {
        var items = Array.isArray(cue[config.key]) ? cue[config.key] : [];
        if (!items.length) { return; }
        rendered += 1;
        var group = el("div", "script-cue-group");
        group.dataset.cueIndex = String(cue.cue_index);
        var cueTitle =
          "Trecho #" + String(cue.cue_index) +
          " · " + Number(cue.start_sec || 0).toFixed(1) + "s–" +
          Number(cue.end_sec || 0).toFixed(1) + "s · " +
          String(cue.query || "");
        group.appendChild(el("div", "script-cue-title", cueTitle));
        items.forEach(function (suggestion) {
          var payload = Object.assign({}, suggestion, {
            cue_index: cue.cue_index,
            cue_start_sec: cue.start_sec,
            cue_end_sec: cue.end_sec,
            cue_query: cue.query
          });
          var card = createSuggestionPreview(payload);
          group.appendChild(card);
        });
        box.appendChild(group);
      });
      if (!rendered) {
        box.appendChild(
          el("div", "muted", "Nenhuma sugestão de " + config.label + " para este roteiro.")
        );
      }
    });
    var totalCues = Number(report && report.total_cues ? report.total_cues : cues.length);
    var summary = $("script-summary");
    if (summary) {
      summary.textContent =
        "Trechos: " + totalCues +
        " · Vídeos: " + totals.videos +
        " · Imagens: " + totals.images +
        " · SFX: " + totals.sfx +
        " · Músicas: " + totals.music;
    }
    var coveragePct = totalCues > 0 ? Math.round((coveredCues / totalCues) * 100) : 0;
    var coverageFill = $("script-coverage-fill");
    if (coverageFill) { coverageFill.style.width = coveragePct + "%"; }
    var coverageLabel = $("script-coverage-label");
    if (coverageLabel) {
      coverageLabel.textContent =
        coveragePct + "% dos trechos com sugestões (" + coveredCues + "/" + totalCues + ")";
    }
    switchScriptTab("matched");
  }

  var scriptMatchBtn = $("script-match-btn");
  if (scriptMatchBtn) {
    scriptMatchBtn.addEventListener("click", function () {
      var scriptText = String(($("script-srt") || {}).value || "").trim();
      if (!scriptText) {
        toast("Cole um roteiro em texto livre ou SRT para gerar sugestões.", "warn");
        return;
      }
      UI.withLoading(scriptMatchBtn, async function () {
        try {
          var minScoreInput = $("script-min-score");
          var response = await apiFetch("/api/script/suggest-assets", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              script_content: scriptText,
              max_per_class: 3,
              min_score: Number(minScoreInput && minScoreInput.value ? minScoreInput.value : 0.15),
              labels: []
            })
          });
          var report = await response.json();
          state.lastSuggestionReport = report;
          renderScriptSuggestions(report);
          toast(
            "Sugestões geradas para " + String(report.total_cues || 0) + " trecho(s).",
            "success"
          );
        } catch (e) { toast(e.message, "error"); }
      });
    });
  }

  function buildScriptExportPayload() {
    var projectInput = $("script-project-name");
    var fpsInput = $("script-fps");
    return {
      project_name: projectInput && projectInput.value.trim()
        ? projectInput.value.trim()
        : "broll_plan",
      fps: Number(fpsInput && fpsInput.value ? fpsInput.value : 30),
      report: state.lastSuggestionReport
    };
  }

  function downloadScriptJson() {
    if (!state.lastSuggestionReport) {
      toast("Gere as sugestões antes de baixar o JSON.", "warn");
      return;
    }
    var blob = new Blob(
      [JSON.stringify(buildScriptExportPayload(), null, 2)],
      { type: "application/json" }
    );
    var objectUrl = URL.createObjectURL(blob);
    var anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = "broll-script-plan.json";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(objectUrl);
    toast("JSON do roteiro baixado.", "success");
  }

  var scriptExportBtn = $("script-export-btn");
  if (scriptExportBtn) {
    setButtonLabel(
      scriptExportBtn,
      "copy",
      "Copiar JSON (MCP/API)",
      "Copia o plano atual em JSON para MCP/API e Kdenlive"
    );
    scriptExportBtn.addEventListener("click", function () {
      if (!state.lastSuggestionReport) {
        toast("Gere as sugestões antes de copiar o JSON.", "warn");
        return;
      }
      copyScriptText(
        JSON.stringify(buildScriptExportPayload(), null, 2),
        "JSON completo copiado (MCP/API/Kdenlive).",
        "JSON: "
      );
    });
    if (!$("script-download-btn")) {
      var scriptDownloadBtn = iconButton(
        "secondary",
        "download",
        "Baixar JSON",
        "Baixa o plano atual em JSON para usar com MCP/API ou Kdenlive"
      );
      scriptDownloadBtn.id = "script-download-btn";
      scriptDownloadBtn.addEventListener("click", downloadScriptJson);
      if (scriptExportBtn.parentNode) {
        scriptExportBtn.parentNode.insertBefore(
          scriptDownloadBtn,
          scriptExportBtn.nextSibling
        );
      }
    }
  }

  /* ---------------- diagnóstico & sistema ---------------- */

  function renderDiskUsage(stats) {
    var box = $("disk-usage");
    if (!box) { return; }
    box.replaceChildren();
    var usage = stats.disk_usage_mb || {};
    var entries = [
      ["media", usage.media || 0],
      ["sfx", usage.sfx || 0],
      ["music", usage.music || 0],
      ["thumbs", usage.thumbs || 0],
      ["db", usage.db || 0],
    ];
    var maxValue = entries.reduce(function (max, entry) {
      return Math.max(max, Number(entry[1] || 0));
    }, 0);
    entries.forEach(function (entry) {
      var label = entry[0] + " · " + Number(entry[1]).toFixed(1) + " MB";
      box.appendChild(el("div", "muted", label));
      var bar = el("div", "disk-bar");
      var fill = document.createElement("div");
      fill.style.width = maxValue > 0 ? (Number(entry[1]) / maxValue) * 100 + "%" : "0%";
      bar.appendChild(fill);
      box.appendChild(bar);
    });
    if (usage.total != null) {
      box.appendChild(el("div", "muted", "Total: " + Number(usage.total).toFixed(1) + " MB"));
    }
  }

  function showMaintenanceOutput(payload) {
    var out = $("maintenance-output");
    if (out) { out.textContent = JSON.stringify(payload, null, 2); }
  }

  async function refreshWebSessionBadge() {
    var badges = document.querySelectorAll(".web-session-badge");
    if (!badges.length) { return; }
    try {
      var response = await apiFetch("/api/web/session-status");
      var status = await response.json();
      var label = "sessão web: sem sessão salva";
      if (status.cdp_configured) { label = "sessão web: CDP conectado"; }
      else if (status.user_data_dir_exists) { label = "sessão web: perfil salvo"; }
      else if (status.storage_state_exists) { label = "sessão web: sessão salva"; }
      badges.forEach(function (badge) { badge.textContent = label; });
    } catch (e) {
      badges.forEach(function (badge) {
        badge.textContent = "sessão web: indisponível";
      });
    }
  }

  function setupLogsLoggerFilter() {
    if ($("logs-logger-filter")) { return; }
    var levelEl = $("logs-level");
    if (!levelEl) { return; }
    var levelLabel = levelEl.closest ? levelEl.closest("label") : null;
    var row = levelLabel && levelLabel.parentNode
      ? levelLabel.parentNode
      : null;
    var label = document.createElement("label");
    label.className = "field-label";
    label.setAttribute("for", "logs-logger-filter");
    label.textContent = "Categoria";
    var select = document.createElement("select");
    select.id = "logs-logger-filter";
    select.setAttribute(
      "data-tooltip",
      "Filtra os logs pela categoria/logger de origem"
    );
    [
      ["", "Todos"],
      ["curation", "Curadoria"],
      ["ingest", "Ingestão"],
      ["jobs", "Jobs"],
      ["renderer", "Render"],
      ["web", "Web"]
    ].forEach(function (pair) {
      var option = document.createElement("option");
      option.value = pair[0];
      option.textContent = pair[1];
      select.appendChild(option);
    });
    select.addEventListener("change", function () {
      loadLogs().catch(function (e) { toast(e.message, "error"); });
    });
    label.appendChild(select);
    if (row && levelLabel) {
      row.insertBefore(label, levelLabel.nextSibling);
    } else if (row) {
      row.appendChild(label);
    }
  }

  function ensureLogsSummary() {
    var viewer = $("logs-viewer");
    if (!viewer) { return null; }
    var summary = $("logs-summary");
    if (!summary) {
      summary = el("div", "logs-summary muted");
      summary.id = "logs-summary";
      summary.setAttribute(
        "data-tooltip",
        "Resumo de contadores de logs por nível e categoria"
      );
      if (viewer.parentNode) {
        viewer.parentNode.insertBefore(summary, viewer);
      }
    }
    return summary;
  }

  var LOG_CATEGORY_LABELS = {
    curation: "Curadoria",
    ingest: "Ingestão",
    jobs: "Jobs",
    renderer: "Render",
    web: "Web",
    templates: "Templates",
    cards: "Cards"
  };

  function renderLogsSummary(entries) {
    var summary = ensureLogsSummary();
    if (!summary) { return; }
    var levelCounts = { INFO: 0, WARNING: 0, ERROR: 0, DEBUG: 0 };
    var categoryCounts = {};
    entries.forEach(function (entry) {
      var level = String(entry && entry.level ? entry.level : "INFO").toUpperCase();
      levelCounts[level] = (levelCounts[level] || 0) + 1;
      var logger = String(entry && entry.logger ? entry.logger : "outros");
      categoryCounts[logger] = (categoryCounts[logger] || 0) + 1;
    });
    var categoryParts = Object.keys(categoryCounts).sort().map(function (logger) {
      return (LOG_CATEGORY_LABELS[logger] || logger) + " " + String(categoryCounts[logger]);
    });
    summary.dataset.total = String(entries.length);
    summary.dataset.info = String(levelCounts.INFO || 0);
    summary.dataset.warning = String(levelCounts.WARNING || 0);
    summary.dataset.error = String(levelCounts.ERROR || 0);
    summary.textContent =
      "Total: " + String(entries.length) +
      " · INFO: " + String(levelCounts.INFO || 0) +
      " · WARNING: " + String(levelCounts.WARNING || 0) +
      " · ERROR: " + String(levelCounts.ERROR || 0) +
      (categoryParts.length ? " · Categorias: " + categoryParts.join(", ") : "");
  }

  async function loadLogs() {
    var viewer = $("logs-viewer");
    if (!viewer) { return; }
    ensureLogsSummary();
    var params = new URLSearchParams();
    var levelEl = $("logs-level");
    if (levelEl && levelEl.value) { params.set("level", levelEl.value); }
    var jobEl = $("logs-job-id");
    if (jobEl && jobEl.value.trim()) { params.set("job_id", jobEl.value.trim()); }
    var qEl = $("logs-q");
    if (qEl && qEl.value.trim()) { params.set("q", qEl.value.trim()); }
    params.set("limit", "500");
    try {
      var response = await apiFetch("/api/logs?" + params.toString());
      var entries = await response.json();
      var loggerFilter = $("logs-logger-filter");
      var loggerValue = loggerFilter ? String(loggerFilter.value || "") : "";
      if (loggerValue) {
        entries = entries.filter(function (entry) {
          return String(entry.logger || "") === loggerValue;
        });
      }
      viewer.replaceChildren();
      renderLogsSummary(entries);
      if (!entries.length) {
        viewer.appendChild(el("div", "muted", "Nenhum log encontrado."));
        return;
      }
      entries.forEach(function (entry) {
        var level = String(entry.level || "INFO");
        var line = document.createElement("details");
        line.className = "log-line log-entry lvl-" + level;
        var summary = document.createElement("summary");
        summary.className = "log-summary";
        summary.appendChild(el("span", "lvl-badge lvl-" + level, level));
        var text =
          String(entry.timestamp_utc || "") + " " +
          String(entry.logger || "") + " " +
          String(entry.event || "") + " — " + String(entry.message || "");
        if (entry.job_id) { text += " · job " + entry.job_id; }
        if (entry.stage) { text += " · " + entry.stage; }
        var span = el("span", null, text);
        span.title = entry.url ? String(entry.url) : "";
        summary.appendChild(span);
        line.appendChild(summary);
        var fullDetails = {
          logger: entry.logger,
          event: entry.event,
          message: entry.message,
          job_id: entry.job_id || null,
          url: entry.url || null,
          canonical_url: entry.canonical_url || null,
          stage: entry.stage || null,
          details: entry.details || {}
        };
        var pre = el("pre", "log-details-json", JSON.stringify(fullDetails, null, 2));
        line.appendChild(pre);
        viewer.appendChild(line);
      });
    } catch (e) {
      toast(e.message, "error");
    }
  }

  async function exportLogs(fmt) {
    var params = new URLSearchParams();
    params.set("format", fmt);
    params.set("include_doctor", "true");
    var levelEl = $("logs-level");
    if (levelEl && levelEl.value) { params.set("level", levelEl.value); }
    var jobEl = $("logs-job-id");
    if (jobEl && jobEl.value.trim()) { params.set("job_id", jobEl.value.trim()); }
    var response = await apiFetch("/api/logs/export?" + params.toString());
    var blob = await response.blob();
    var filename = fmt === "jsonl"
      ? "broll-factory.jsonl"
      : fmt === "txt"
        ? "broll-factory.txt"
        : "broll-factory-debug.zip";
    var objectUrl = URL.createObjectURL(blob);
    var link = el("a");
    link.href = objectUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(objectUrl);
  }

  async function loadSystem() {
    var statsBox = $("stats-cards");
    var doctorBox = $("doctor-list");
    statsBox.replaceChildren();
    doctorBox.replaceChildren();
    var statsPromise = (async function () {
      var statsResponse = await apiFetch("/api/stats");
      var stats = await statsResponse.json();
      var cards = [
        ["Total de assets", String(stats.total_assets)],
        ["Vídeos", String((stats.by_media_type || {}).video || 0)],
        ["SFX", String((stats.by_media_type || {}).sfx || 0)],
        ["Músicas", String((stats.by_media_type || {}).music || 0)],
        ["Disco total (MB)", String(stats.disk_usage_mb.total || 0)]
      ];
      cards.forEach(function (pair) {
        var card = el("div", "stat-card");
        card.appendChild(el("div", "stat-value", pair[1]));
        card.appendChild(el("div", "stat-label", pair[0]));
        statsBox.appendChild(card);
      });
      var topLine = el("div", "muted", "Top entidades: " + (stats.top_entities || []).map(function (x) { return x[0] + " (" + x[1] + ")"; }).join(", "));
      statsBox.appendChild(topLine);
      var topMoods = el("div", "muted", "Top moods: " + (stats.top_moods || []).map(function (x) { return x[0] + " (" + x[1] + ")"; }).join(", "));
      statsBox.appendChild(topMoods);
      var topSfx = el("div", "muted", "Top SFX: " + (stats.top_sfx_tags || []).map(function (x) { return x[0] + " (" + x[1] + ")"; }).join(", "));
      statsBox.appendChild(topSfx);
      renderDiskUsage(stats);
      var inboxBadge = $("badge-inbox-count");
      if (inboxBadge) {
        inboxBadge.textContent = String((stats.by_status || {}).inbox || 0);
      }
    })();
    var doctorPromise = (async function () {
      var doctorResponse = await apiFetch("/api/doctor");
      var report = await doctorResponse.json();
      (report.checks || []).forEach(function (check) {
        var line = el("div", "plan-line");
        var badgeClass = check.status === "ok" ? "ok" : check.status === "warn" ? "warn" : "fail";
        line.appendChild(el("span", "badge " + badgeClass, String(check.status || "").toUpperCase()));
        line.appendChild(el("span", null, " " + check.name + ": " + check.detail));
        if (check.fix_hint) { line.appendChild(el("div", "muted", "Fix: " + check.fix_hint)); }
        doctorBox.appendChild(line);
      });
    })();
    var mcpPromise = (async function () {
      var mcpResponse = await apiFetch("/api/mcp-config");
      var mcpConfig = await mcpResponse.json();
      var codeEl = $("mcp-config-code");
      if (codeEl) { codeEl.textContent = JSON.stringify(mcpConfig, null, 2); }
    })();
    var settled = await Promise.allSettled([statsPromise, doctorPromise, mcpPromise]);
    settled.forEach(function (result) {
      if (result.status === "rejected") {
        var reason = result.reason;
        toast(reason && reason.message ? reason.message : String(reason), "error");
      }
    });
    UI.refreshBadges();
    await refreshWebSessionBadge();
    await loadLogs();
  }

  var logsRefreshBtn = $("logs-refresh");
  if (logsRefreshBtn) {
    logsRefreshBtn.addEventListener("click", function () {
      loadLogs().catch(function (e) { toast(e.message, "error"); });
    });
  }
  [["logs-export-jsonl", "jsonl"], ["logs-export-txt", "txt"], ["logs-export-zip", "zip"]].forEach(function (pair) {
    var exportBtn = $(pair[0]);
    if (exportBtn) {
      exportBtn.addEventListener("click", function () {
        exportLogs(pair[1]).catch(function (e) { toast(e.message, "error"); });
      });
    }
  });
  var logsClearBtn = $("logs-clear");
  if (logsClearBtn) {
    logsClearBtn.addEventListener("click", async function () {
      var confirmed = await UI.confirmDialog({
        title: "Limpar logs",
        message: "Apaga todos os logs estruturados registrados?",
        confirmLabel: "Limpar",
        danger: true,
      });
      if (!confirmed) { return; }
      try {
        var response = await apiFetch("/api/logs", { method: "DELETE" });
        var data = await response.json();
        toast("Logs limpos: " + (data.cleared || 0) + " entradas removidas.", "success");
        await loadLogs();
      } catch (e) {
        toast(e.message, "error");
      }
    });
  }

  var systemRefresh = $("system-refresh");
  if (systemRefresh) {
    systemRefresh.addEventListener("click", function () {
      loadSystem().catch(function (e) { toast(e.message, "error"); });
    });
  }

  var maintenanceReindexBtn = $("maintenance-reindex-btn");
  if (maintenanceReindexBtn) {
    maintenanceReindexBtn.addEventListener("click", function () {
      UI.withLoading(maintenanceReindexBtn, async function () {
        try {
          var response = await apiFetch("/api/maintenance/reindex", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ force: false }),
          });
          var payload = await response.json();
          showMaintenanceOutput(payload);
          toast("Reindexação concluída.", "success");
          await loadSystem();
          await loadQueue();
        } catch (e) {
          showMaintenanceOutput({ error: e.message });
          toast(e.message, "error");
        }
      });
    });
  }

  var maintenanceGcDryBtn = $("maintenance-gc-dry-btn");
  if (maintenanceGcDryBtn) {
    maintenanceGcDryBtn.addEventListener("click", function () {
      UI.withLoading(maintenanceGcDryBtn, async function () {
        try {
          var response = await apiFetch("/api/maintenance/gc", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dry_run: true }),
          });
          var payload = await response.json();
          showMaintenanceOutput(payload);
          toast("Auditoria de órfãos concluída (dry-run).", "success");
        } catch (e) {
          showMaintenanceOutput({ error: e.message });
          toast(e.message, "error");
        }
      });
    });
  }

  var maintenanceGcApplyBtn = $("maintenance-gc-apply-btn");
  if (maintenanceGcApplyBtn) {
    maintenanceGcApplyBtn.addEventListener("click", async function () {
      var confirmed = await UI.confirmDialog({
        title: "Limpar órfãos",
        message: "Apagar arquivos órfãos e registros sem arquivo do banco?",
        confirmLabel: "Limpar",
        danger: true,
      });
      if (!confirmed) { return; }
      UI.withLoading(maintenanceGcApplyBtn, async function () {
        try {
          var response = await apiFetch("/api/maintenance/gc", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dry_run: false }),
          });
          var payload = await response.json();
          showMaintenanceOutput(payload);
          toast("Limpeza de órfãos concluída.", "success");
          await loadSystem();
          await loadQueue();
        } catch (e) {
          showMaintenanceOutput({ error: e.message });
          toast(e.message, "error");
        }
      });
    });
  }

  var maintenanceBackupBtn = $("maintenance-backup-btn");
  if (maintenanceBackupBtn) {
    maintenanceBackupBtn.addEventListener("click", function () {
      UI.withLoading(maintenanceBackupBtn, async function () {
        try {
          var response = await apiFetch("/api/maintenance/backup", { method: "POST" });
          var payload = await response.json();
          showMaintenanceOutput(payload);
          toast("Backup criado.", "success");
        } catch (e) {
          showMaintenanceOutput({ error: e.message });
          toast(e.message, "error");
        }
      });
    });
  }

  var mcpCopyBtn = $("mcp-config-copy-btn");
  if (mcpCopyBtn) {
    mcpCopyBtn.addEventListener("click", async function () {
      var codeEl = $("mcp-config-code");
      var text = codeEl ? codeEl.textContent : "";
      try {
        await navigator.clipboard.writeText(text);
        toast("JSON MCP copiado.", "success");
      } catch (e) {
        toast("Copie o JSON manualmente do bloco acima.", "info");
      }
    });
  }

  var tokenInput = $("api-token-input");
  if (tokenInput) {
    tokenInput.value = getToken();
    var tokenSave = $("api-token-save");
    if (tokenSave) {
      tokenSave.addEventListener("click", async function () {
        try { localStorage.setItem("broll_api_token", tokenInput.value.trim()); } catch (e) {}
        toast("Token salvo localmente.", "success");
        await loadSystem().catch(function () {});
        await loadQueue().catch(function () {});
        UI.refreshBadges();
      });
    }
  }

  /* ---------------- teclado ---------------- */

  document.addEventListener("keydown", async function (event) {
    if (event.key === "Escape") {
      if (UI.closeVideoModal && UI.closeVideoModal()) { event.preventDefault(); return; }
      if (UI.closeAssetDrawer()) { event.preventDefault(); return; }
      var confirmModal = $("confirm-modal");
      if (confirmModal && !confirmModal.hidden) { return; }
      return;
    }
    var target = event.target;
    var tagName = target && target.tagName ? target.tagName : "";
    if (tagName === "INPUT" || tagName === "TEXTAREA" || tagName === "SELECT" || (target && target.isContentEditable)) {
      return;
    }
    if (event.key === "?") {
      event.preventDefault();
      var help = $("help-box");
      if (help) { help.hidden = !help.hidden; }
      return;
    }
    var inboxPanel = $("tab-inbox");
    if (!inboxPanel || !inboxPanel.classList.contains("active")) { return; }
    var asset = activeAsset();
    if (!asset) { return; }
    if (event.key === "ArrowDown" || event.key === "j" || event.key === "J") {
      event.preventDefault();
      moveActive(1);
      return;
    }
    if (event.key === "ArrowUp" || event.key === "k" || event.key === "K") {
      event.preventDefault();
      moveActive(-1);
      return;
    }
    if (event.code === "Space") {
      event.preventDefault();
      var cardNode = queueEl.querySelector('[data-asset-id="' + asset.id + '"]');
      var mediaEl = cardNode
        ? cardNode.querySelector("audio, video")
        : null;
      if (mediaEl) {
        if (mediaEl.paused) {
          var p = mediaEl.play();
          if (p && p.catch) { p.catch(function () {}); }
        } else { mediaEl.pause(); }
      }
      return;
    }
    if (event.key === "a" || event.key === "A") {
      event.preventDefault();
      approve(asset).catch(function (e) { toast(e.message); });
    } else if (event.key === "d" || event.key === "D") {
      event.preventDefault();
      reject(asset, true).catch(function (e) { toast(e.message); });
    } else if (event.key === "t" || event.key === "T") {
      event.preventDefault();
      var activeCard = queueEl.querySelector(
        '.card[data-asset-id="' + asset.id + '"]'
      );
      var tagInput = activeCard
        ? activeCard.querySelector(".tag-chip-editor-input")
        : null;
      if (tagInput) {
        tagInput.focus();
        if (typeof tagInput.select === "function") { tagInput.select(); }
      }
    } else if (event.key === "p" || event.key === "P") {
      event.preventDefault();
      if (asset.media_type === "video") { openAssetPreview(asset); }
    }
  });

  window.__BrollApp = {
    loadQueue: loadQueue,
    loadGallery: loadGallery,
    activateTab: activateTab,
    animateRemoveCard: animateRemoveCard,
    state: state,
  };

  document.addEventListener("broll:label-select", function (event) {
    var detail = event && event.detail ? event.detail : {};
    var slug = String(detail.slug || "").trim();
    if (!slug) { return; }
    showTabPanel("gallery");
    state.galleryLabels = [slug];
    renderGalleryLabelsBar();
    loadGallery(0).catch(function (e) { toast(e.message, "error"); });
  });
  document.addEventListener("broll:asset-labels-updated", function () {
    refreshLabelsState(true).catch(function () {});
    var galleryPanel = $("tab-gallery");
    if (galleryPanel && galleryPanel.classList.contains("active")) {
      loadGallery(state.galleryPage).catch(function () {});
    }
    var inboxPanel = $("tab-inbox");
    if (inboxPanel && inboxPanel.classList.contains("active")) {
      loadQueuePreservingSelection().catch(function () {});
    }
  });
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      renderSidebarCollectionLabels();
    });
  }
  loadQueue().catch(function (e) { toast(e.message); });
  refreshWebSessionBadge();
  if (UI.loadWallpapers) {
    UI.loadWallpapers().then(function (library) {
      renderPreferencesWallpapers(library);
    }).catch(function () {});
  }
  setupIngestMultiStyleControls();
  setupIngestLabelsPicker();
  loadIngestRecipes();
  setupLogsLoggerFilter();
  refreshLabelsState(false).catch(function () {});
  loadGalleryTagSuggestions();
  loadTagsManager(false);
})();
