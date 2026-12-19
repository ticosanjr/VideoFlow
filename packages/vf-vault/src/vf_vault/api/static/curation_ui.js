/* broll-factory Curation UI v0.14 — card compartilhado Curadoria/Collection.
   DOM 100% seguro via createElement/textContent (sem HTML dinâmico). */
(function () {
  "use strict";

  var UI = window.__BrollUI;
  if (!UI) { return; }
  var el = UI.el;
  var toast = UI.toast;
  var apiFetch = UI.apiFetch;
  var mediaUrl = UI.mediaUrl;
  var withLoading = UI.withLoading;

  window.__BrollTagClipboard = window.__BrollTagClipboard || null;

  function svgIcon(name, size) {
    if (
      window.__BrollIcons
      && typeof window.__BrollIcons.svg === "function"
      && name
    ) {
      return window.__BrollIcons.svg(name, Number(size) > 0 ? Number(size) : 15);
    }
    return null;
  }

  function addIcon(node, iconName, size) {
    if (!node || !iconName) { return node; }
    var icon = svgIcon(iconName, size);
    if (icon) { node.insertBefore(icon, node.firstChild); }
    return node;
  }

  function mediaTypeLabel(mediaType) {
    var value = String(mediaType || "video");
    if (value === "image") { return "Imagem"; }
    if (value === "sfx") { return "SFX"; }
    if (value === "music") { return "Música"; }
    if (value === "template" || value === "html_template") { return "Template HTML"; }
    return "Vídeo";
  }

  function mediaTypeIcon(mediaType) {
    var value = String(mediaType || "video");
    if (value === "image") { return "image"; }
    if (value === "sfx") { return "sfx"; }
    if (value === "music") { return "music"; }
    if (value === "template" || value === "html_template") { return "template"; }
    return "video";
  }

  function statusIcon(status) {
    var value = String(status || "").toLowerCase();
    if (value === "approved") { return "approve"; }
    if (value === "rejected") { return "reject"; }
    return "layers";
  }

  function iconButton(className, iconName, text, tooltip) {
    var button = document.createElement("button");
    button.type = "button";
    if (className) { button.className = className; }
    addIcon(button, iconName, 15);
    if (text) { button.appendChild(document.createTextNode(String(text))); }
    if (tooltip) { button.setAttribute("data-tooltip", String(tooltip)); }
    return button;
  }

  function iconBadge(className, iconName, text, tooltip) {
    var badge = el("span", className, String(text || ""));
    addIcon(badge, iconName, 12);
    if (tooltip) { badge.setAttribute("data-tooltip", String(tooltip)); }
    return badge;
  }

  function parseDraggedAssetPayload(event) {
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

  function copyToClipboard(text, successMessage, fallbackPrefix) {
    var value = String(text == null ? "" : text);
    var write = navigator.clipboard && navigator.clipboard.writeText
      ? navigator.clipboard.writeText(value)
      : Promise.reject(new Error("clipboard indisponível"));
    return write.then(function () {
      toast(successMessage || "Copiado.", "success");
      return true;
    }).catch(function () {
      try {
        var area = document.createElement("textarea");
        area.value = value;
        area.setAttribute("readonly", "readonly");
        area.style.position = "fixed";
        area.style.left = "-9999px";
        document.body.appendChild(area);
        area.select();
        var ok = document.execCommand && document.execCommand("copy");
        area.remove();
        if (ok) {
          toast(successMessage || "Copiado.", "success");
          return true;
        }
      } catch (e) { /* fallback textual abaixo */ }
      toast((fallbackPrefix || "Conteúdo: ") + value.slice(0, 180), "info");
      return false;
    });
  }

  function formatMetaBits(asset) {
    var bits = [];
    if (asset.width && asset.height) {
      bits.push(String(asset.width) + "x" + String(asset.height));
    }
    if (typeof asset.duration_sec === "number") {
      bits.push(Number(asset.duration_sec).toFixed(1) + "s");
    }
    if (typeof asset.bpm === "number") {
      bits.push(Number(asset.bpm).toFixed(0) + " BPM");
    }
    if (typeof asset.lufs === "number") {
      bits.push(Number(asset.lufs).toFixed(1) + " LUFS");
    }
    if (typeof asset.peak_offset_sec === "number") {
      bits.push("pico " + Number(asset.peak_offset_sec).toFixed(2) + "s");
    }
    if (asset.has_alpha) { bits.push("alpha"); }
    if (asset.use_count != null) { bits.push("usos: " + String(asset.use_count)); }
    if (asset.status) { bits.push("status: " + String(asset.status)); }
    return bits;
  }

  function attachVideoErrorFallback(card, video) {
    var errorBox = null;
    video.addEventListener("error", function () {
      if (errorBox) { return; }
      errorBox = el("div", "video-error-box");
      errorBox.appendChild(
        el("span", null, "Não foi possível carregar o preview deste vídeo.")
      );
      var retryBtn = iconButton(
        "secondary",
        "rotate",
        "Tentar novamente",
        "Recarrega o preview do vídeo"
      );
      retryBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        if (errorBox) { errorBox.remove(); errorBox = null; }
        if (typeof video.load === "function") { video.load(); }
        var promise = video.play();
        if (promise && promise.catch) { promise.catch(function () {}); }
      });
      errorBox.appendChild(retryBtn);
      if (video.parentNode) {
        video.parentNode.insertBefore(errorBox, video.nextSibling);
      } else {
        card.appendChild(errorBox);
      }
    });
  }

  function animateExit(card, kind, done) {
    if (!card) {
      if (typeof done === "function") { done(); }
      return;
    }
    if (card.dataset.exiting === "1") { return; }
    var rejectKind = kind === "reject";
    card.dataset.exiting = "1";
    card.classList.remove("active");
    card.classList.add(rejectKind ? "exiting-reject" : "exiting-approve");
    var badge = iconBadge(
      "exiting-badge",
      rejectKind ? "reject" : "approve",
      rejectKind ? "Rejeitado" : "Aprovado",
      rejectKind ? "Asset rejeitado" : "Asset aprovado"
    );
    badge.setAttribute("aria-hidden", "true");
    card.appendChild(badge);
    window.setTimeout(function () {
      if (card.parentNode) { card.remove(); }
      if (typeof done === "function") { done(); }
    }, 320);
  }

  function autoIconName(node) {
    var cl = node.classList || { contains: function () { return false; } };
    if (cl.contains("chip-remove")) { return "x"; }
    if (cl.contains("label-pill")) { return "folder"; }
    if (cl.contains("tag-quick-filter")) { return "filter"; }
    if (cl.contains("tag-quick-option")) { return "tag"; }
    if (cl.contains("tag-suggestion")) { return "plus"; }
    if (cl.contains("paste-tags-merge-btn")) { return "paste"; }
    if (cl.contains("paste-tags-replace-btn")) { return "paste"; }
    if (cl.contains("copy-tags-btn")) { return "copy_tags"; }
    var text = String(node.textContent || "").trim().toLowerCase();
    if (text.indexOf("remover") !== -1 || text === "×") { return "x"; }
    if (text.indexOf("copiar") !== -1) { return "copy"; }
    if (text.indexOf("colar") !== -1) { return "paste"; }
    if (text.indexOf("mesclar") !== -1) { return "merge"; }
    if (text.indexOf("substituir") !== -1) { return "replace"; }
    if (text.indexOf("próx") !== -1) { return "chevron"; }
    if (text.indexOf("selecion") !== -1) { return "layers"; }
    if (text.indexOf("excluir") !== -1) { return "trash"; }
    if (text.indexOf("editar") !== -1) { return "edit"; }
    if (text.indexOf("salvar") !== -1) { return "check"; }
    if (text.indexOf("baixar") !== -1) { return "download"; }
    if (text.indexOf("filtrar") !== -1) { return "filter"; }
    return "chevron";
  }

  function autoTooltipText(node) {
    var cl = node.classList || { contains: function () { return false; } };
    if (cl.contains("chip-remove")) { return "Remover tag"; }
    var label = String(node.getAttribute("aria-label") || "").trim();
    if (label) { return label; }
    var existingTitle = String(node.getAttribute("title") || "").trim();
    if (existingTitle) { return existingTitle; }
    var text = String(node.textContent || "").replace(/\s+/g, " ").trim();
    if (cl.contains("label-pill")) { return "Label: " + text; }
    if (cl.contains("tag-quick-filter")) { return "Filtro de tags: " + text; }
    if (cl.contains("tag-quick-option")) { return "Alternar tag: " + text; }
    if (cl.contains("tag-suggestion")) { return "Adicionar tag sugerida: " + text; }
    return text || "Ação";
  }

  function decorateControl(node) {
    if (
      !node
      || node.nodeType !== 1
      || node.getAttribute("data-icon-decorated") === "1"
    ) {
      return;
    }
    var isButton = node.tagName === "BUTTON" && !node.classList.contains("help-tip");
    var isBadge = node.classList.contains("badge")
      || node.classList.contains("class-badge")
      || node.classList.contains("card-id-chip");
    if (!isButton && !isBadge) { return; }
    if (!node.querySelector("svg.ui-icon")) {
      var iconName = node.getAttribute("data-auto-icon") || autoIconName(node);
      if (
        node.classList.contains("chip-remove")
        && String(node.textContent || "").trim() === "×"
      ) {
        node.replaceChildren();
      }
      addIcon(node, iconName, isBadge ? 12 : 14);
    }
    if (!node.getAttribute("data-tooltip")) {
      node.setAttribute("data-tooltip", autoTooltipText(node));
    }
    node.setAttribute("data-icon-decorated", "1");
  }

  function decorateTree(root) {
    if (!root || !root.querySelectorAll) { return; }
    if (root.matches && root.matches("button, .badge, .class-badge, .card-id-chip")) {
      decorateControl(root);
    }
    root.querySelectorAll("button, .badge, .class-badge, .card-id-chip").forEach(
      decorateControl
    );
  }

  function observeControls(card) {
    if (typeof window.MutationObserver !== "function") {
      decorateTree(card);
      return;
    }
    var observer = new window.MutationObserver(function (mutations) {
      mutations.forEach(function (mutation) {
        mutation.addedNodes.forEach(function (node) {
          if (node.nodeType === 1) { decorateTree(node); }
        });
      });
    });
    observer.observe(card, { childList: true, subtree: true });
    decorateTree(card);
  }

  function refreshTagClipboardUI() {
    document.querySelectorAll(".asset-card-v13").forEach(function (node) {
      if (typeof node.syncTagClipboard === "function") {
        node.syncTagClipboard();
      }
    });
  }

  function copyPayload(asset, mediaType) {
    return {
      sourceId: Number(asset.id),
      mediaType: String(mediaType),
      tags: (Array.isArray(asset.tags) ? asset.tags : []).slice()
    };
  }

  function clipboardAllows(clipboard, assetId, mediaType) {
    if (!clipboard || !clipboard.sourceId) { return false; }
    if (String(clipboard.mediaType || "") !== String(mediaType || "")) {
      return false;
    }
    return Number(clipboard.sourceId) !== Number(assetId);
  }

  function createAssetCard(asset, opts) {
    var options = opts || {};
    var mode = options.mode === "collection" ? "collection" : "curation";
    var mediaType = String(asset.media_type || "video");
    var rootClass = mode === "collection"
      ? "gallery-card asset-card-v13"
      : "card asset-card-v13";
    var card = document.createElement("article");
    card.className = rootClass;
    if (mode === "curation" && options.active) { card.classList.add("active"); }
    card.dataset.assetId = String(asset.id);
    card.dataset.mediaType = mediaType;
    card.dataset.mode = mode;
    card.setAttribute("draggable", "true");
    card.draggable = true;

    var topbar = el("div", "card-topbar");
    var selectBox = document.createElement("input");
    selectBox.type = "checkbox";
    selectBox.className = "batch-select";
    selectBox.value = String(asset.id);
    selectBox.setAttribute("aria-label", "Selecionar asset #" + String(asset.id));
    selectBox.setAttribute("data-tooltip", "Seleciona este card para ações em lote");
    selectBox.addEventListener("change", function () {
      if (typeof options.onSelectionChange === "function") {
        options.onSelectionChange();
      }
    });
    topbar.appendChild(
      iconBadge(
        "badge card-id-chip",
        "tag",
        "#" + String(asset.id),
        "Identificador do asset #" + String(asset.id)
      )
    );
    topbar.appendChild(
      iconBadge(
        "badge class-badge media-badge",
        mediaTypeIcon(mediaType),
        mediaTypeLabel(mediaType),
        "Classe do asset: " + mediaTypeLabel(mediaType)
      )
    );
    if (asset.status) {
      var statusClass = "badge status-badge"
        + (asset.status === "approved" ? " ok" : "");
      topbar.appendChild(
        iconBadge(
          statusClass,
          statusIcon(asset.status),
          String(asset.status),
          "Status atual: " + String(asset.status)
        )
      );
    }
    if (
      asset.has_alpha &&
      String(asset.file_path || "").toLowerCase().endsWith(".mov")
    ) {
      topbar.appendChild(
        iconBadge(
          "badge alpha-master-badge",
          "layers",
          "ALPHA (master .mov)",
          "Master com canal alpha preservado em .mov"
        )
      );
    }
    card.appendChild(topbar);

    var titleDisplay = el(
      "div",
      "card-title-display",
      String(asset.title || ("#" + asset.id))
    );
    card.appendChild(titleDisplay);

    var mediaBox = el("div", "card-media");
    if (mediaType === "video") {
      var video = document.createElement("video");
      video.controls = true;
      video.preload = "metadata";
      video.muted = true;
      video.loop = true;
      video.playsInline = true;
      video.setAttribute("muted", "");
      video.setAttribute("playsinline", "");
      video.src = mediaUrl("media", asset.id, { web_preview: "1" });
      if (asset.thumb_path) {
        video.poster = mediaUrl("thumbs", asset.id);
      }
      attachVideoErrorFallback(card, video);
      mediaBox.appendChild(video);
    } else if (mediaType === "image") {
      var imageEl = document.createElement("img");
      imageEl.className = "card-image gallery-image";
      imageEl.src = mediaUrl("media", asset.id);
      imageEl.alt = String(asset.title || "Imagem");
      imageEl.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        imageEl.classList.toggle("zoomed");
      });
      mediaBox.appendChild(imageEl);
    } else {
      var soundRow = el("div", "sound-row");
      var wave = el("img", "waveform");
      wave.src = mediaUrl("thumbs", asset.id);
      wave.alt = "Waveform";
      soundRow.appendChild(wave);
      var audio = document.createElement("audio");
      audio.controls = true;
      audio.preload = "metadata";
      audio.src = mediaUrl("media", asset.id);
      soundRow.appendChild(audio);
      mediaBox.appendChild(soundRow);
    }
    card.appendChild(mediaBox);

    var descriptionInput = document.createElement("input");
    descriptionInput.type = "text";
    descriptionInput.className = "inline-description-input";
    descriptionInput.value = String(asset.description || "");
    descriptionInput.placeholder = "Descrição curta";
    descriptionInput.setAttribute("aria-label", "Descrição");
    descriptionInput.setAttribute("data-tooltip", "Descrição curta exibida na Collection");

    var editBox = el("div", "inline-edit-box");
    var editRow = el("div", "inline-edit-row");
    var titleLabel = document.createElement("label");
    titleLabel.className = "field-label";
    titleLabel.textContent = "Título";
    var titleInput = document.createElement("input");
    titleInput.type = "text";
    titleInput.className = "inline-title-input";
    titleInput.value = String(asset.title || "");
    titleInput.placeholder = "Título do recurso";
    titleInput.setAttribute("aria-label", "Título");
    titleInput.setAttribute("data-tooltip", "Título exibido nos cards; salva com Enter ou ao sair do campo");
    titleLabel.appendChild(titleInput);
    editRow.appendChild(titleLabel);

    var saveMetaBtn = iconButton(
      "secondary inline-save-btn",
      "check",
      "Salvar",
      "Salva título e descrição do asset"
    );
    editRow.appendChild(saveMetaBtn);
    editBox.appendChild(editRow);

    var snapshotTitle = String(asset.title || "");
    var snapshotDescription = String(asset.description || "");
    var savingMeta = false;
    var pendingMeta = false;

    async function saveMetadata() {
      if (card.dataset.exiting === "1") { return null; }
      if (savingMeta) { pendingMeta = true; return null; }
      var nextTitle = String(titleInput.value || "").trim();
      var nextDescription = String(descriptionInput.value || "").trim();
      if (nextTitle === snapshotTitle && nextDescription === snapshotDescription) {
        return null;
      }
      savingMeta = true;
      try {
        var response = await apiFetch("/api/assets/" + asset.id, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title: nextTitle,
            description: nextDescription
          })
        });
        var updated = await response.json();
        asset.title = typeof updated.title === "string" ? updated.title : nextTitle;
        asset.description = typeof updated.description === "string"
          ? updated.description
          : nextDescription;
        snapshotTitle = String(asset.title || "");
        snapshotDescription = String(asset.description || "");
        titleInput.value = snapshotTitle;
        descriptionInput.value = snapshotDescription;
        titleDisplay.textContent = snapshotTitle || ("#" + asset.id);
        if (typeof options.onUpdated === "function") {
          options.onUpdated(updated);
        }
        toast("Metadados salvos.", "success");
        return updated;
      } finally {
        savingMeta = false;
        if (
          pendingMeta
          && (
            String(titleInput.value || "").trim() !== snapshotTitle
            || String(descriptionInput.value || "").trim() !== snapshotDescription
          )
        ) {
          pendingMeta = false;
          saveMetadata().catch(function (error) {
            toast(error && error.message ? error.message : String(error), "error");
          });
        } else {
          pendingMeta = false;
        }
      }
    }

    saveMetaBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      withLoading(saveMetaBtn, async function () {
        try {
          await saveMetadata();
        } catch (error) {
          toast(error && error.message ? error.message : String(error), "error");
        }
      });
    });
    titleInput.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        event.stopPropagation();
        saveMetadata().catch(function (error) {
          toast(error && error.message ? error.message : String(error), "error");
        });
      }
    });
    titleInput.addEventListener("blur", function () {
      saveMetadata().catch(function (error) {
        toast(error && error.message ? error.message : String(error), "error");
      });
    });

    var tagsWrap = el("div", "inline-tags-wrap");
    var tagsHeader = el("div", "card-field-header");
    tagsHeader.appendChild(el("div", "field-label", "Tags"));
    var suggestedBtn = iconButton(
      "secondary suggested-tags-btn",
      "sparkles",
      "Tags sugeridas",
      "Abre o painel de tags existentes e correlatas deste tipo de mídia"
    );
    suggestedBtn.setAttribute("aria-expanded", "false");
    tagsHeader.appendChild(suggestedBtn);
    tagsWrap.appendChild(tagsHeader);

    var quickPanel = null;
    var tagEditor = UI.createTagChipEditor({
      id: "card-tags-" + asset.id,
      mediaType: mediaType,
      tags: asset.tags || [],
      onChange: async function (nextTags) {
        var response = await apiFetch("/api/assets/" + asset.id + "/tags", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ tags: nextTags })
        });
        var updated = await response.json();
        asset.tags = Array.isArray(updated.tags) ? updated.tags : nextTags;
        if (quickPanel && typeof quickPanel.setCurrentTags === "function") {
          quickPanel.setCurrentTags(asset.tags);
        }
        if (typeof options.onUpdated === "function") {
          options.onUpdated(updated);
        }
        return asset.tags;
      }
    });
    tagsWrap.appendChild(tagEditor);

    if (typeof UI.createQuickTagPanel === "function") {
      quickPanel = UI.createQuickTagPanel(
        mediaType,
        asset.tags || [],
        async function (tag, makeActive) {
          var nextTags = (asset.tags || []).slice();
          var existingIndex = nextTags.indexOf(tag);
          if (makeActive && existingIndex === -1) {
            nextTags.push(tag);
          } else if (!makeActive && existingIndex !== -1) {
            nextTags.splice(existingIndex, 1);
          }
          var response = await apiFetch("/api/assets/" + asset.id + "/tags", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ tags: nextTags })
          });
          var updated = await response.json();
          asset.tags = Array.isArray(updated.tags) ? updated.tags : nextTags;
          if (tagEditor && typeof tagEditor.setTags === "function") {
            tagEditor.setTags(asset.tags);
          }
          if (typeof options.onUpdated === "function") {
            options.onUpdated(updated);
          }
          return asset.tags;
        }
      );
      quickPanel.hidden = true;
      tagsWrap.appendChild(quickPanel);
    }
    suggestedBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      if (!quickPanel) { return; }
      quickPanel.hidden = !quickPanel.hidden;
      suggestedBtn.setAttribute("aria-expanded", quickPanel.hidden ? "false" : "true");
      if (!quickPanel.hidden && typeof quickPanel.refresh === "function") {
        quickPanel.refresh(false).catch(function () {});
      }
    });
    editBox.appendChild(tagsWrap);

    var labelsWrap = el("div", "inline-labels-wrap");
    labelsWrap.appendChild(el("div", "field-label", "Labels (Pastas)"));
    var initialLabels = Array.isArray(options.labels)
      ? options.labels
      : (UI.getLabels ? UI.getLabels() : []);
    var labelPicker = UI.createLabelPicker({
      labels: initialLabels,
      selected: asset.labels || [],
      onChange: async function (nextLabels) {
        var response = await apiFetch("/api/assets/" + asset.id + "/labels", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ labels: nextLabels })
        });
        var updated = await response.json();
        asset.labels = Array.isArray(updated.labels) ? updated.labels : nextLabels;
        if (typeof options.onUpdated === "function") {
          options.onUpdated(updated);
        }
        return asset.labels;
      }
    });
    labelsWrap.appendChild(labelPicker);
    editBox.appendChild(labelsWrap);
    card.appendChild(editBox);

    var details = document.createElement("details");
    details.className = "card-details";
    var detailsSummary = el("summary", "card-details-summary");
    addIcon(detailsSummary, "chevron", 14);
    detailsSummary.appendChild(document.createTextNode("Detalhes"));
    detailsSummary.addEventListener("click", function (event) {
      event.stopPropagation();
    });
    details.appendChild(detailsSummary);
    var detailsBody = el("div", "details-body");

    var descLabel = document.createElement("label");
    descLabel.className = "field-label";
    descLabel.textContent = "Descrição";
    descLabel.appendChild(descriptionInput);
    detailsBody.appendChild(descLabel);

    if (asset.source_url) {
      var sourceLine = el("div", "source-link-line");
      sourceLine.appendChild(el("span", "muted", "Origem: "));
      var sourceValue = String(asset.source_url);
      if (/^https?:\/\//i.test(sourceValue)) {
        var sourceLink = document.createElement("a");
        sourceLink.className = "source-link";
        sourceLink.href = sourceValue;
        sourceLink.target = "_blank";
        sourceLink.rel = "noopener";
        sourceLink.textContent = sourceValue;
        sourceLine.appendChild(sourceLink);
      } else {
        sourceLine.appendChild(el("span", "source-link", sourceValue));
      }
      detailsBody.appendChild(sourceLine);
    }

    var metaBits = formatMetaBits(asset);
    if (metaBits.length) {
      detailsBody.appendChild(el("div", "muted card-meta-line", metaBits.join(" · ")));
    }

    var detailActions = el("div", "details-actions");
    var copyPathBtn = iconButton(
      "secondary copy-path-btn",
      "copy",
      "Copiar caminho (Kdenlive)",
      "Copia o caminho absoluto do arquivo para arrastar na timeline do Kdenlive"
    );
    copyPathBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      copyToClipboard(
        String(asset.file_path || ""),
        "Caminho copiado (Kdenlive).",
        "Caminho: "
      );
    });
    detailActions.appendChild(copyPathBtn);

    var downloadBtn = iconButton(
      "secondary download-master-btn",
      "download",
      "Baixar master",
      "Baixa o arquivo master original deste asset"
    );
    downloadBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      var anchor = document.createElement("a");
      anchor.href = mediaUrl("media", asset.id);
      anchor.download = "";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
    });
    detailActions.appendChild(downloadBtn);

    if (mediaType === "image") {
      var animationControls = el("div", "image-broll-controls");
      var animationLabel = document.createElement("label");
      animationLabel.className = "field-label";
      animationLabel.textContent = "Modo de animação";
      var animationSelect = document.createElement("select");
      animationSelect.className = "image-animation-mode";
      animationSelect.setAttribute("aria-label", "Modo de animação do B-roll");
      animationSelect.setAttribute(
        "data-tooltip",
        "Movimento aplicado ao gerar vídeo B-roll a partir desta imagem"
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
      animationControls.appendChild(animationLabel);

      var alphaLabel = document.createElement("label");
      alphaLabel.className = "check";
      alphaLabel.setAttribute(
        "data-tooltip",
        "Gera o vídeo B-roll com fundo transparente (alpha) quando suportado"
      );
      var alphaCheckbox = document.createElement("input");
      alphaCheckbox.type = "checkbox";
      alphaCheckbox.className = "image-animation-alpha";
      alphaLabel.appendChild(alphaCheckbox);
      alphaLabel.appendChild(document.createTextNode(" Transparente (alpha)"));
      animationControls.appendChild(alphaLabel);
      detailsBody.appendChild(animationControls);

      var brollBtn = iconButton(
        "secondary generate-broll-btn",
        "play",
        "Gerar B-roll (Vídeo)",
        "Gera um vídeo B-roll vinculado à imagem sem apagar a imagem original"
      );
      brollBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        withLoading(brollBtn, async function () {
          try {
            var response = await apiFetch(
              "/api/assets/" + asset.id + "/generate-broll",
              {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  auto_approve: asset.status === "approved",
                  animation_mode: String(animationSelect.value || "ken_burns"),
                  alpha: Boolean(alphaCheckbox.checked)
                })
              }
            );
            var created = await response.json();
            toast(
              "B-roll gerado (#" + String(created && created.id != null ? created.id : "?") + ").",
              "success"
            );
            if (typeof options.onChanged === "function") {
              await options.onChanged(created);
            }
          } catch (error) {
            toast(error && error.message ? error.message : String(error), "error");
          }
        });
      });
      detailActions.appendChild(brollBtn);
    }

    if (mediaType === "video") {
      var extractBtn = iconButton(
        "secondary extract-images-btn",
        "image",
        "Extrair Imagens",
        "Extrai frames deste vídeo como assets de imagem"
      );
      extractBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        withLoading(extractBtn, async function () {
          try {
            var response = await apiFetch(
              "/api/assets/" + asset.id + "/extract-images",
              {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  count: 4,
                  extra_tags: [],
                  labels: Array.isArray(asset.labels) ? asset.labels : [],
                  auto_approve: asset.status === "approved"
                })
              }
            );
            var created = await response.json();
            var count = Array.isArray(created) ? created.length : 0;
            toast(count + " frame(s) extraído(s) como imagem.", "success");
            if (typeof options.onChanged === "function") {
              await options.onChanged(created);
            }
          } catch (error) {
            toast(error && error.message ? error.message : String(error), "error");
          }
        });
      });
      detailActions.appendChild(extractBtn);

      if (asset.has_alpha) {
        var wallpaperBtn = iconButton(
          "secondary apply-wallpaper-btn",
          "wallpaper",
          "Aplicar Wallpaper",
          "Compõe este vídeo alpha sobre um wallpaper e cria novo MP4"
        );
        wallpaperBtn.addEventListener("click", function (event) {
          event.preventDefault();
          event.stopPropagation();
          if (typeof options.onApplyWallpaper === "function") {
            options.onApplyWallpaper(asset);
          } else if (typeof UI.openAssetDrawer === "function") {
            UI.openAssetDrawer(asset, async function () {
              if (typeof options.onChanged === "function") {
                await options.onChanged(asset);
              }
            });
          }
        });
        detailActions.appendChild(wallpaperBtn);
      }
    }
    detailsBody.appendChild(detailActions);
    details.appendChild(detailsBody);
    card.appendChild(details);

    function setCardTags(nextTags) {
      asset.tags = Array.isArray(nextTags) ? nextTags.slice() : [];
      if (tagEditor && typeof tagEditor.setTags === "function") {
        tagEditor.setTags(asset.tags);
      }
      if (quickPanel && typeof quickPanel.setCurrentTags === "function") {
        quickPanel.setCurrentTags(asset.tags);
      }
    }

    function applyOwnUpdated(updated) {
      if (updated && Array.isArray(updated.tags)) {
        setCardTags(updated.tags);
      }
      if (updated && typeof updated.title === "string") {
        asset.title = updated.title;
      }
      if (updated && typeof updated.description === "string") {
        asset.description = updated.description;
      }
    }

    async function copyTagsTo(targetIds, copyMode, explicitSourceId) {
      var sourceId = explicitSourceId != null
        ? Number(explicitSourceId)
        : Number(asset.id);
      var cleanIds = Array.from(
        new Set((targetIds || []).map(Number).filter(function (id) {
          return isFinite(id) && id > 0 && id !== sourceId;
        }))
      );
      if (!cleanIds.length) { return null; }
      var response = await apiFetch("/api/assets/copy-tags", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          source_asset_id: sourceId,
          target_asset_ids: cleanIds,
          mode: copyMode,
          include_labels: false
        })
      });
      var result = await response.json();
      toast(
        "Tags copiadas (" + copyMode + ") para " +
        String((result.updated || []).length) + " asset(s).",
        "success"
      );
      if (typeof options.onCopied === "function") {
        await options.onCopied(result, cleanIds, copyMode);
      }
      return result;
    }

    var copyTagsBtn = iconButton(
      "secondary copy-tags-btn",
      "copy_tags",
      "Copiar tags",
      "Copia as tags deste card para o clipboard interno de tags"
    );
    copyTagsBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      window.__BrollTagClipboard = copyPayload(asset, mediaType);
      refreshTagClipboardUI();
      document.dispatchEvent(new CustomEvent("broll:tag-clipboard-updated", {
        detail: window.__BrollTagClipboard
      }));
      toast("Tags copiadas para colar em cards da mesma classe.", "success");
    });

    var pasteMergeBtn = iconButton(
      "secondary paste-tags-merge-btn",
      "paste",
      "Colar: Mesclar",
      "Cola as tags copiadas mesclando com as tags atuais deste card (mesma classe)"
    );
    var pasteReplaceBtn = iconButton(
      "secondary paste-tags-replace-btn",
      "paste",
      "Colar: Substituir",
      "Cola as tags copiadas substituindo as tags atuais deste card (mesma classe)"
    );

    function syncPasteButtons() {
      var available = clipboardAllows(
        window.__BrollTagClipboard,
        asset.id,
        mediaType
      );
      pasteMergeBtn.disabled = !available;
      pasteReplaceBtn.disabled = !available;
      pasteMergeBtn.setAttribute("aria-disabled", available ? "false" : "true");
      pasteReplaceBtn.setAttribute("aria-disabled", available ? "false" : "true");
    }
    card.syncTagClipboard = syncPasteButtons;

    function pasteFromClipboard(copyMode, button) {
      var clipboard = window.__BrollTagClipboard;
      if (!clipboard) {
        toast("Copie as tags de um card primeiro.", "warn");
        return;
      }
      if (!clipboardAllows(clipboard, asset.id, mediaType)) {
        toast("Só é possível copiar tags entre assets da mesma classe.", "warn");
        return;
      }
      withLoading(button, async function () {
        try {
          var result = await copyTagsTo(
            [Number(asset.id)],
            copyMode,
            Number(clipboard.sourceId)
          );
          var updatedRows = result && Array.isArray(result.updated)
            ? result.updated
            : [];
          var own = updatedRows.find(function (row) {
            return Number(row && row.id) === Number(asset.id);
          });
          if (own) {
            applyOwnUpdated(own);
            if (typeof options.onUpdated === "function") {
              options.onUpdated(own);
            }
          }
          syncPasteButtons();
        } catch (error) {
          toast(error && error.message ? error.message : String(error), "error");
        }
      });
    }

    pasteMergeBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      pasteFromClipboard("merge", pasteMergeBtn);
    });
    pasteReplaceBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      pasteFromClipboard("replace", pasteReplaceBtn);
    });

    var propagateRow = el("div", "card-actions propagate-actions icon-toolbar");
    propagateRow.appendChild(copyTagsBtn);
    propagateRow.appendChild(pasteMergeBtn);
    propagateRow.appendChild(pasteReplaceBtn);
    if (mode === "curation") {
      var nextMergeBtn = iconButton(
        "secondary",
        "chevron",
        "→ Próx. Mesclar",
        "Aplica as tags deste card ao próximo item da fila (mesclar) sem alterar título, descrição ou origem"
      );
      nextMergeBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        var nextId = typeof options.getNextAssetId === "function"
          ? options.getNextAssetId(asset.id)
          : null;
        if (!nextId) {
          toast("Não há próximo item na fila.", "info");
          return;
        }
        withLoading(nextMergeBtn, async function () {
          try {
            await copyTagsTo([nextId], "merge");
          } catch (error) {
            toast(error && error.message ? error.message : String(error), "error");
          }
        });
      });
      propagateRow.appendChild(nextMergeBtn);

      var nextReplaceBtn = iconButton(
        "secondary",
        "replace",
        "→ Próx. Substituir",
        "Aplica as tags deste card ao próximo item da fila (substituir) sem alterar título, descrição ou origem"
      );
      nextReplaceBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        var nextId = typeof options.getNextAssetId === "function"
          ? options.getNextAssetId(asset.id)
          : null;
        if (!nextId) {
          toast("Não há próximo item na fila.", "info");
          return;
        }
        withLoading(nextReplaceBtn, async function () {
          try {
            await copyTagsTo([nextId], "replace");
          } catch (error) {
            toast(error && error.message ? error.message : String(error), "error");
          }
        });
      });
      propagateRow.appendChild(nextReplaceBtn);

      var selectedApplyBtn = iconButton(
        "secondary",
        "layers",
        "→ Selecionados",
        "Aplica as tags deste card aos cards selecionados (mesclar)"
      );
      selectedApplyBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        var selected = typeof options.getSelectedAssetIds === "function"
          ? options.getSelectedAssetIds()
          : [];
        var targetIds = (selected || []).filter(function (id) {
          return Number(id) !== Number(asset.id);
        });
        if (!targetIds.length) {
          toast("Selecione ao menos um asset de destino.", "info");
          return;
        }
        withLoading(selectedApplyBtn, async function () {
          try {
            await copyTagsTo(targetIds, "merge");
          } catch (error) {
            toast(error && error.message ? error.message : String(error), "error");
          }
        });
      });
      propagateRow.appendChild(selectedApplyBtn);
    } else {
      var copyMergeBtn = iconButton(
        "secondary",
        "merge",
        "Copiar tags para selecionados (Mesclar)",
        "Aplica as tags deste card aos selecionados da Collection (mesclar)"
      );
      copyMergeBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        var selected = typeof options.getSelectedAssetIds === "function"
          ? options.getSelectedAssetIds()
          : [];
        var targetIds = (selected || []).filter(function (id) {
          return Number(id) !== Number(asset.id);
        });
        if (!targetIds.length) {
          toast("Selecione ao menos um asset de destino.", "info");
          return;
        }
        withLoading(copyMergeBtn, async function () {
          try {
            await copyTagsTo(targetIds, "merge");
          } catch (error) {
            toast(error && error.message ? error.message : String(error), "error");
          }
        });
      });
      propagateRow.appendChild(copyMergeBtn);

      var copyReplaceBtn = iconButton(
        "secondary",
        "replace",
        "Copiar tags para selecionados (Substituir)",
        "Aplica as tags deste card aos selecionados da Collection (substituir)"
      );
      copyReplaceBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        var selected = typeof options.getSelectedAssetIds === "function"
          ? options.getSelectedAssetIds()
          : [];
        var targetIds = (selected || []).filter(function (id) {
          return Number(id) !== Number(asset.id);
        });
        if (!targetIds.length) {
          toast("Selecione ao menos um asset de destino.", "info");
          return;
        }
        withLoading(copyReplaceBtn, async function () {
          try {
            await copyTagsTo(targetIds, "replace");
          } catch (error) {
            toast(error && error.message ? error.message : String(error), "error");
          }
        });
      });
      propagateRow.appendChild(copyReplaceBtn);
    }
    card.appendChild(propagateRow);

    var mainActions = el("div", "actions card-actions card-main-actions");
    mainActions.appendChild(selectBox);
    if (mode === "curation") {
      var approveBtn = iconButton(
        null,
        "approve",
        "Aprovar (A)",
        "Aprova este asset e move para a Collection (atalho A)"
      );
      approveBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        if (typeof options.onApprove === "function") {
          Promise.resolve(options.onApprove(asset)).catch(function (error) {
            toast(error && error.message ? error.message : String(error), "error");
          });
          return;
        }
        withLoading(approveBtn, async function () {
          try {
            var response = await apiFetch("/api/assets/" + asset.id + "/approve", {
              method: "POST"
            });
            await response.json();
            animateExit(card, "approve", function () {
              if (typeof options.onChanged === "function") { options.onChanged(); }
            });
            toast("Asset aprovado.", "success");
          } catch (error) {
            toast(error && error.message ? error.message : String(error), "error");
          }
        });
      });
      mainActions.appendChild(approveBtn);

      var rejectBtn = iconButton(
        "danger",
        "reject",
        "Rejeitar (D)",
        "Rejeita este asset e apaga os arquivos (atalho D)"
      );
      rejectBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        if (typeof options.onReject === "function") {
          Promise.resolve(options.onReject(asset)).catch(function (error) {
            toast(error && error.message ? error.message : String(error), "error");
          });
          return;
        }
        withLoading(rejectBtn, async function () {
          try {
            var response = await apiFetch(
              "/api/assets/" + asset.id + "/reject?delete_file=true",
              { method: "POST" }
            );
            await response.json();
            animateExit(card, "reject", function () {
              if (typeof options.onChanged === "function") { options.onChanged(); }
            });
            toast("Asset rejeitado e apagado.", "success");
          } catch (error) {
            toast(error && error.message ? error.message : String(error), "error");
          }
        });
      });
      mainActions.appendChild(rejectBtn);
    } else {
      var detailsBtn = iconButton(
        "secondary",
        "edit",
        "Detalhes / Editar",
        "Abre o painel de detalhes e edição completa do asset"
      );
      detailsBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        if (typeof options.onOpenDetails === "function") {
          options.onOpenDetails(asset);
        } else if (typeof UI.openAssetDrawer === "function") {
          UI.openAssetDrawer(asset, async function () {
            if (typeof options.onChanged === "function") {
              await options.onChanged(asset);
            }
          });
        }
      });
      mainActions.appendChild(detailsBtn);

      var backBtn = iconButton(
        "secondary",
        "rotate",
        "Voltar para Curadoria",
        "Move este asset aprovado de volta para a fila da Curadoria"
      );
      backBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        withLoading(backBtn, async function () {
          try {
            var response = await apiFetch("/api/assets/" + asset.id + "/status", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ status: "inbox" })
            });
            var updated = await response.json();
            asset.status = "inbox";
            toast("Asset movido para Curadoria.", "success");
            if (typeof options.onVoltarCuradoria === "function") {
              await options.onVoltarCuradoria(updated);
            } else {
              animateExit(card, "reject", function () {
                if (typeof options.onChanged === "function") { options.onChanged(updated); }
              });
            }
          } catch (error) {
            toast(error && error.message ? error.message : String(error), "error");
          }
        });
      });
      mainActions.appendChild(backBtn);

      var deleteBtn = iconButton(
        "danger",
        "trash",
        "Excluir",
        "Exclui permanentemente este asset e apaga os arquivos do disco"
      );
      deleteBtn.addEventListener("click", async function (event) {
        event.preventDefault();
        event.stopPropagation();
        var confirmed = await UI.confirmDialog({
          title: "Excluir asset",
          message: "Excluir o asset #" + asset.id + " e apagar os arquivos do disco?",
          confirmLabel: "Excluir",
          danger: true
        });
        if (!confirmed) { return; }
        withLoading(deleteBtn, async function () {
          try {
            await apiFetch("/api/assets/" + asset.id + "?delete_file=true", {
              method: "DELETE"
            });
            toast("Asset excluído.", "success");
            if (typeof options.onDeleted === "function") {
              await options.onDeleted(asset);
            } else {
              animateExit(card, "reject", function () {
                if (typeof options.onChanged === "function") { options.onChanged(asset); }
              });
            }
          } catch (error) {
            toast(error && error.message ? error.message : String(error), "error");
          }
        });
      });
      mainActions.appendChild(deleteBtn);
    }
    card.appendChild(mainActions);

    card.addEventListener("dragstart", function (event) {
      var payload = JSON.stringify({
        id: Number(asset.id),
        media_type: mediaType
      });
      if (event.dataTransfer) {
        try {
          event.dataTransfer.setData("application/x-broll-asset", payload);
          event.dataTransfer.setData("text/plain", payload);
          event.dataTransfer.effectAllowed = "copy";
        } catch (error) { /* DataTransfer sintético sem permissão */ }
      }
      card.classList.add("dragging");
      card.dataset.dragging = "1";
    });
    card.addEventListener("dragend", function () {
      card.classList.remove("dragging");
      card.dataset.dragging = "";
    });

    async function mergeFromDroppedCard(payload) {
      var sourceId = Number(payload && (payload.id != null ? payload.id : payload.asset_id));
      if (!isFinite(sourceId) || sourceId <= 0) { return; }
      if (String(payload.media_type || "") !== mediaType) {
        toast("Só é possível copiar tags entre assets da mesma classe.", "warn");
        return;
      }
      if (sourceId === Number(asset.id)) { return; }
      try {
        var result = await copyTagsTo([Number(asset.id)], "merge", sourceId);
        var updatedRows = result && Array.isArray(result.updated)
          ? result.updated
          : [];
        var own = updatedRows.find(function (row) {
          return Number(row && row.id) === Number(asset.id);
        });
        if (own) {
          applyOwnUpdated(own);
          if (typeof options.onUpdated === "function") {
            options.onUpdated(own);
          }
        }
      } catch (error) {
        toast(error && error.message ? error.message : String(error), "error");
      }
    }

    card.addEventListener("dragenter", function (event) {
      event.preventDefault();
      card.classList.add("drop-target-active");
    });
    card.addEventListener("dragover", function (event) {
      event.preventDefault();
      if (event.dataTransfer) {
        try { event.dataTransfer.dropEffect = "copy"; } catch (error) { /* opcional */ }
      }
      card.classList.add("drop-target-active");
    });
    card.addEventListener("dragleave", function (event) {
      if (!event.relatedTarget || !card.contains(event.relatedTarget)) {
        card.classList.remove("drop-target-active");
      }
    });
    card.addEventListener("drop", function (event) {
      event.preventDefault();
      event.stopPropagation();
      card.classList.remove("drop-target-active");
      var payload = parseDraggedAssetPayload(event);
      if (!payload) { return; }
      mergeFromDroppedCard(payload);
    });

    syncPasteButtons();
    observeControls(card);
    card.assetData = asset;
    return card;
  }

  window.__BrollCuration = {
    createAssetCard: createAssetCard,
    copyToClipboard: copyToClipboard,
    formatMetaBits: formatMetaBits
  };
})();
