/* Templates HTML como assets (v0.12) — CRUD, preview "Lorem Ipsum" e render animado.
   Offline, DOM seguro (somente createElement/textContent). */
(function () {
  "use strict";

  var UI = window.__BrollUI || {};
  var $ = UI.$ || function (id) { return document.getElementById(id); };
  var el = UI.el || function (tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (typeof text === "string" && text.length > 0) { node.textContent = text; }
    return node;
  };
  var apiFetch = UI.apiFetch;
  var toast = UI.toast || function () {};
  var withLoading = UI.withLoading || function (button, asyncFn) { return asyncFn(); };

  var templates = [];
  var editingSlug = null;
  var activeSlug = null;
  var previewObjectUrl = null;
  var selectedTemplateLabels = [];
  var tagsEditor = null;
  var labelsPicker = null;
  var initialized = false;
  var templateSchemaCache = {};
  var schemaFields = {};
  var schemaSeq = 0;
  var schemaAbortController = null;
  var previewAbortController = null;
  var previewSeq = 0;
  var templateAutoPreviewTimer = null;
  var templatePreviewStatusEl = null;

  var TEMPLATE_WALLPAPER_PRESETS = [
    ["studio_dark", "Studio Dark"],
    ["midnight_mesh", "Midnight Mesh"],
    ["ocean_deep", "Ocean Deep"],
    ["sunset_warm", "Sunset Warm"],
    ["emerald_dark", "Emerald Dark"],
    ["slate_grid", "Slate Grid"],
    ["paper_clean", "Paper Clean"],
    ["cyber_purple", "Cyber Purple"],
    ["minimal_black", "Minimal Black"],
    ["minimal_white", "Minimal White"]
  ];

  function appendButtonIcon(button, iconName, size) {
    if (!button || !iconName) { return button; }
    if (
      window.__BrollIcons
      && typeof window.__BrollIcons.svg === "function"
      && !button.querySelector("svg.ui-icon")
    ) {
      var icon = window.__BrollIcons.svg(
        iconName,
        Number(size) > 0 ? Number(size) : 15
      );
      button.insertBefore(icon, button.firstChild);
    }
    return button;
  }

  function setButtonContent(button, iconName, label) {
    if (!button) { return button; }
    button.replaceChildren();
    appendButtonIcon(button, iconName, 15);
    button.appendChild(document.createTextNode(String(label || "")));
    return button;
  }

  function getValue(id) {
    var node = $(id);
    return node && typeof node.value === "string" ? node.value : "";
  }

  function setValue(id, value) {
    var node = $(id);
    if (node) { node.value = value == null ? "" : String(value); }
  }

  function setFormError(message) {
    var node = $("tpl-form-error");
    if (node) { node.textContent = message || ""; }
  }

  function setStatus(message) {
    var node = $("tpl-status");
    if (node) { node.textContent = message || ""; }
  }

  function setRenderStatus(message) {
    var node = $("tpl-render-status");
    if (node) { node.textContent = message || ""; }
  }

  function parseJsonField(id, label) {
    var text = getValue(id).trim();
    if (!text) { return null; }
    try {
      var parsed = JSON.parse(text);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error("deve ser um objeto JSON");
      }
      return parsed;
    } catch (error) {
      throw new Error(label + " inválido: " + (error && error.message ? error.message : String(error)));
    }
  }

  function revokePreviewUrl() {
    if (previewObjectUrl) {
      URL.revokeObjectURL(previewObjectUrl);
      previewObjectUrl = null;
    }
  }

  function updateSaveButtonLabel() {
    var btn = $("tpl-save-btn");
    if (btn) {
      setButtonContent(
        btn,
        editingSlug ? "check" : "plus",
        editingSlug ? "Atualizar Template" : "Criar Template"
      );
    }
  }

  function readTemplateForm(requireHtml) {
    var name = getValue("tpl-name").trim();
    var html = getValue("tpl-html");
    if (!name) { throw new Error("Informe o nome do template."); }
    if (requireHtml && !html.trim()) {
      throw new Error("Informe o HTML do template (ou carregue um arquivo .html).");
    }
    var durationText = getValue("tpl-duration").trim();
    var duration = durationText ? Number(durationText) : 5.0;
    if (!isFinite(duration) || duration <= 0) {
      throw new Error("Duração padrão inválida: informe um número maior que zero.");
    }
    var sampleData = parseJsonField("tpl-payload", "Payload JSON");
    parseJsonField("tpl-style", "Style JSON");
    var rawTags = tagsEditor && typeof tagsEditor.getTags === "function"
      ? tagsEditor.getTags()
      : [];
    var normalizedTags = [];
    rawTags.forEach(function (tag) {
      var normalized = typeof UI.coerceTag === "function" ? UI.coerceTag(tag) : "";
      if (normalized && normalizedTags.indexOf(normalized) === -1) {
        normalizedTags.push(normalized);
      }
    });
    var payload = {
      name: name,
      description: getValue("tpl-description").trim(),
      default_duration_sec: duration,
      tags: normalizedTags,
      labels: selectedTemplateLabels.slice(),
      sample_data: sampleData || {},
    };
    if (html.trim()) { payload.html_content = html; }
    return payload;
  }

  function isAbortError(error) {
    if (!error) { return false; }
    if (error.name === "AbortError") { return true; }
    return String(error.message || "").toLowerCase().indexOf("abort") !== -1;
  }

  function setTemplatePreviewStatus(message, isError) {
    if (!templatePreviewStatusEl) {
      templatePreviewStatusEl = $("tpl-preview-status");
      if (!templatePreviewStatusEl) {
        var img = $("tpl-preview-img");
        var host = img && img.parentNode ? img.parentNode : null;
        if (host) {
          templatePreviewStatusEl = el("div", "muted", "");
          templatePreviewStatusEl.id = "tpl-preview-status";
          templatePreviewStatusEl.setAttribute("aria-live", "polite");
          host.appendChild(templatePreviewStatusEl);
        }
      }
    }
    if (!templatePreviewStatusEl) { return; }
    templatePreviewStatusEl.textContent = String(message || "");
    templatePreviewStatusEl.classList.toggle("field-error", Boolean(isError));
  }

  function ensureTemplateExtraControls() {
    var previewBtn = $("tpl-preview-btn");
    var actionRow = previewBtn && previewBtn.parentNode ? previewBtn.parentNode : null;
    if (actionRow && actionRow.parentNode && !$("tpl-extra-controls")) {
      var controls = el("div", "row tpl-extra-controls");
      controls.id = "tpl-extra-controls";
      var wpLabel = document.createElement("label");
      wpLabel.className = "field-label";
      wpLabel.textContent = "Wallpaper";
      wpLabel.setAttribute("data-tooltip", "Preset de wallpaper aplicado ao preview/render do template");
      var wpSelect = document.createElement("select");
      wpSelect.id = "tpl-wallpaper-preset";
      wpSelect.setAttribute("data-tooltip", "Wallpaper preset offline para o template HTML");
      var noneOption = document.createElement("option");
      noneOption.value = "";
      noneOption.textContent = "(usar style JSON)";
      wpSelect.appendChild(noneOption);
      TEMPLATE_WALLPAPER_PRESETS.forEach(function (pair) {
        var option = document.createElement("option");
        option.value = pair[0];
        option.textContent = pair[1];
        wpSelect.appendChild(option);
      });
      wpLabel.appendChild(wpSelect);
      controls.appendChild(wpLabel);
      var kbLabel = document.createElement("label");
      kbLabel.className = "check";
      kbLabel.setAttribute("data-tooltip", "Ativa Ken Burns suave no preview/render do template");
      var kbInput = document.createElement("input");
      kbInput.type = "checkbox";
      kbInput.id = "tpl-ken-burns";
      kbLabel.appendChild(kbInput);
      kbLabel.appendChild(document.createTextNode(" Ken Burns"));
      controls.appendChild(kbLabel);
      var transpLabel = document.createElement("label");
      transpLabel.className = "check";
      transpLabel.setAttribute("data-tooltip", "Ativa transparência (alpha) no preview/render");
      var transpInput = document.createElement("input");
      transpInput.type = "checkbox";
      transpInput.id = "tpl-transparent";
      transpLabel.appendChild(transpInput);
      transpLabel.appendChild(document.createTextNode(" Transparência (alpha)"));
      controls.appendChild(transpLabel);
      actionRow.parentNode.insertBefore(controls, actionRow);
      wpSelect.addEventListener("change", function () {
        scheduleTemplateAutoPreview(300);
      });
      kbInput.addEventListener("change", function () {
        scheduleTemplateAutoPreview(300);
      });
      transpInput.addEventListener("change", function () {
        scheduleTemplateAutoPreview(300);
      });
    }
    var newBtnHost = actionRow && actionRow.parentNode ? actionRow.parentNode : null;
    if (newBtnHost && !$("tpl-new-btn")) {
      var newBtn = document.createElement("button");
      newBtn.type = "button";
      newBtn.id = "tpl-new-btn";
      newBtn.className = "secondary";
      newBtn.setAttribute("data-tooltip", "Limpa o formulário para criar um novo Template HTML");
      setButtonContent(newBtn, "template", "+ Novo Template HTML");
      newBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        clearTemplateForm();
        setStatus("Novo Template HTML: preencha os dados e salve.");
        var nameInput = $("tpl-name");
        if (nameInput) { nameInput.focus(); }
      });
      var listHeading = null;
      var headings = document.querySelectorAll("#subtab-templates h4");
      if (headings && headings.length) { listHeading = headings[0]; }
      if (listHeading && listHeading.parentNode) {
        listHeading.parentNode.insertBefore(newBtn, listHeading);
      } else {
        newBtnHost.appendChild(newBtn);
      }
    }
    if (!$("tpl-preview-status")) {
      var previewImg = $("tpl-preview-img");
      var host = previewImg && previewImg.parentNode ? previewImg.parentNode : null;
      if (host) {
        templatePreviewStatusEl = el("div", "muted", "");
        templatePreviewStatusEl.id = "tpl-preview-status";
        templatePreviewStatusEl.setAttribute("aria-live", "polite");
        host.appendChild(templatePreviewStatusEl);
      }
    }
  }

  function ensureTemplateSchemaContainer() {
    var container = $("tpl-schema-fields");
    if (container) { return container; }
    container = el("div", "tpl-schema-fields");
    container.id = "tpl-schema-fields";
    var payloadLabel = document.querySelector('label[for="tpl-payload"]');
    if (payloadLabel && payloadLabel.parentNode) {
      payloadLabel.parentNode.insertBefore(container, payloadLabel);
    } else {
      var previewStage = document.querySelector(".tpl-preview-stage");
      var host = previewStage && previewStage.parentNode ? previewStage.parentNode : null;
      if (host) { host.appendChild(container); }
    }
    return container;
  }

  function renderTemplateSchemaFields(schema) {
    var container = ensureTemplateSchemaContainer();
    if (!container) { return; }
    container.replaceChildren();
    schemaFields = {};
    var fields = schema && Array.isArray(schema.fields) ? schema.fields : [];
    if (!fields.length) {
      container.hidden = true;
      return;
    }
    container.hidden = false;
    container.appendChild(
      el("div", "field-label", "Campos do schema (preenchimento rápido)")
    );
    fields.forEach(function (field) {
      if (!field || !field.name) { return; }
      var name = String(field.name);
      var wrapper = document.createElement("label");
      wrapper.setAttribute("for", "tpl-field-" + name);
      var isBoolean = field.type === "boolean";
      var input;
      if (isBoolean) {
        wrapper.className = "check";
        input = document.createElement("input");
        input.type = "checkbox";
        input.checked = Boolean(field.default);
        wrapper.appendChild(input);
        wrapper.appendChild(
          document.createTextNode(" " + name + (field.required ? " *" : ""))
        );
      } else {
        wrapper.className = "field-label";
        wrapper.textContent = name + (field.required ? " *" : "");
        input = document.createElement("input");
        input.type = field.type === "number" ? "number" : "text";
        var defaultValue = field.default;
        if (defaultValue !== undefined && defaultValue !== null && defaultValue !== "Lorem Ipsum") {
          input.value = String(defaultValue);
        }
        input.placeholder = String(defaultValue || "Lorem Ipsum");
        if (field.type === "number") { input.step = "any"; }
        wrapper.appendChild(input);
      }
      input.id = "tpl-field-" + name;
      input.name = name;
      input.setAttribute("data-tpl-schema-field", name);
      input.setAttribute("data-slot", name);
      input.setAttribute("aria-label", name);
      schemaFields[name] = input;
      var tipBits = [name + " (" + String(field.type || "string") + ")"];
      if (field.required) { tipBits.push("obrigatório"); }
      if (Array.isArray(field.options) && field.options.length) {
        tipBits.push("opções: " + field.options.join(", "));
      }
      if (field.default !== undefined && field.default !== null) {
        tipBits.push("padrão: " + String(field.default));
      }
      var tip = tipBits.join(" · ");
      input.setAttribute("data-tooltip", tip);
      wrapper.setAttribute("data-tooltip", tip);
      input.addEventListener("input", function () {
        scheduleTemplateAutoPreview(300);
      });
      input.addEventListener("change", function () {
        scheduleTemplateAutoPreview(300);
      });
      container.appendChild(wrapper);
    });
  }

  function loadTemplateSchema(slug, seqGuard) {
    if (templateSchemaCache[slug]) {
      if (seqGuard === undefined || seqGuard === schemaSeq) {
        renderTemplateSchemaFields(templateSchemaCache[slug]);
      }
      return Promise.resolve(templateSchemaCache[slug]);
    }
    var seq = ++schemaSeq;
    if (schemaAbortController) {
      try { schemaAbortController.abort(); } catch (e) {}
    }
    var controller = typeof AbortController !== "undefined"
      ? new AbortController()
      : null;
    schemaAbortController = controller;
    return apiFetch("/api/templates/" + encodeURIComponent(slug) + "/schema", {
      signal: controller ? controller.signal : undefined
    }).then(function (response) { return response.json(); }).then(function (schema) {
      if (!schema) { return null; }
      templateSchemaCache[slug] = schema;
      if (seq === schemaSeq && (activeSlug === slug || editingSlug === slug)) {
        renderTemplateSchemaFields(schema);
      }
      return schema;
    }).catch(function (error) {
      if (isAbortError(error)) { return null; }
      setTemplatePreviewStatus(
        "Schema: " + (error && error.message ? error.message : String(error)),
        true
      );
      return null;
    });
  }

  function collectSchemaValues() {
    var values = {};
    Object.keys(schemaFields).forEach(function (name) {
      var input = schemaFields[name];
      if (!input) { return; }
      if (input.type === "checkbox") {
        values[name] = Boolean(input.checked);
        return;
      }
      var raw = String(input.value || "").trim();
      if (!raw) { return; }
      if (input.type === "number" && isFinite(Number(raw))) {
        values[name] = Number(raw);
      } else {
        values[name] = raw;
      }
    });
    return values;
  }

  function buildTemplatePreviewInputs() {
    var sampleData = parseJsonField("tpl-payload", "Payload JSON");
    var styleJson = parseJsonField("tpl-style", "Style JSON");
    var schemaValues = collectSchemaValues();
    var mergedSample = Object.assign({}, sampleData || {}, schemaValues);
    var style = styleJson && typeof styleJson === "object"
      ? Object.assign({}, styleJson)
      : {};
    var wallpaperPreset = getValue("tpl-wallpaper-preset");
    if (wallpaperPreset) {
      var existingWallpaper = style.wallpaper && typeof style.wallpaper === "object"
        ? style.wallpaper
        : {};
      style.wallpaper = Object.assign({}, existingWallpaper, {
        mode: "preset",
        preset: wallpaperPreset
      });
    }
    var kb = $("tpl-ken-burns");
    if (kb && kb.checked) {
      style.ken_burns = true;
      style.motion_effect = "ken_burns_subtle";
    }
    var transparent = $("tpl-transparent");
    if (transparent && transparent.checked) {
      style.alpha = true;
      mergedSample.alpha = true;
    }
    return { sampleData: mergedSample, style: style };
  }

  function scheduleTemplateAutoPreview(delay) {
    if (templateAutoPreviewTimer) {
      window.clearTimeout(templateAutoPreviewTimer);
      templateAutoPreviewTimer = null;
    }
    templateAutoPreviewTimer = window.setTimeout(function () {
      templateAutoPreviewTimer = null;
      requestTemplatePreview({ silent: true });
    }, delay == null ? 300 : delay);
  }

  async function requestTemplatePreview(opts) {
    var options = opts || {};
    var slug = activeSlug || editingSlug;
    if (!slug) { return null; }
    var seq = ++previewSeq;
    if (previewAbortController) {
      try { previewAbortController.abort(); } catch (abortError) {}
    }
    var controller = typeof AbortController !== "undefined"
      ? new AbortController()
      : null;
    previewAbortController = controller;
    var inputs;
    try {
      inputs = buildTemplatePreviewInputs();
    } catch (error) {
      setTemplatePreviewStatus(error.message, true);
      if (options.manual) {
        setRenderStatus("Erro no preview: " + error.message);
        toast(error.message, "error");
      }
      return null;
    }
    var body = {
      aspect_preset: getValue("tpl-aspect") || "landscape_16_9",
      sample_t: 0.5
    };
    if (Object.keys(inputs.sampleData).length) {
      body.sample_data = inputs.sampleData;
    }
    if (Object.keys(inputs.style).length) {
      body.style = inputs.style;
    }
    setTemplatePreviewStatus("Gerando preview automático...", false);
    try {
      var response = await apiFetch(
        "/api/templates/" + encodeURIComponent(slug) + "/preview",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
          signal: controller ? controller.signal : undefined
        }
      );
      var blob = await response.blob();
      if (seq !== previewSeq) { return null; }
      revokePreviewUrl();
      var nextUrl = URL.createObjectURL(blob);
      previewObjectUrl = nextUrl;
      var img = $("tpl-preview-img");
      if (img) {
        img.src = nextUrl;
        img.style.display = "block";
      }
      setTemplatePreviewStatus("Preview automático atualizado para " + slug + ".", false);
      return blob;
    } catch (error) {
      if (isAbortError(error)) { return null; }
      if (seq !== previewSeq) { return null; }
      var message = error && error.message ? error.message : String(error);
      setTemplatePreviewStatus("Preview: " + message, true);
      if (options.manual) {
        setRenderStatus("Erro no preview: " + message);
        toast(message, "error");
      }
      return null;
    }
  }

  function selectTemplate(record) {
    if (!record) { return; }
    var slug = String(record.slug || "");
    if (!slug) { return; }
    var isBuiltin = Number(record.id) < 0;
    activeSlug = slug;
    editingSlug = isBuiltin ? null : slug;
    updateSaveButtonLabel();
    renderTemplateList();
    setStatus("Template selecionado: " + slug);
    setFormError("");
    renderTemplateSchemaFields({ fields: [] });
    loadTemplateSchema(slug);
    requestTemplatePreview({ silent: true });
  }

  function renderTemplateList() {
    var box = $("tpl-list");
    if (!box) { return; }
    box.replaceChildren();
    if (!templates.length) {
      box.appendChild(el("div", "muted", "Nenhum template HTML cadastrado."));
      return;
    }
    templates.forEach(function (record) {
      var slug = String(record && record.slug ? record.slug : "");
      if (!slug) { return; }
      var isBuiltin = Number(record.id) < 0;
      var card = el(
        "div",
        "template-card" + (activeSlug === slug ? " active" : "")
      );
      card.dataset.templateSlug = slug;
      card.dataset.mediaType = "template";
      if (isBuiltin) { card.dataset.builtin = "1"; }
      card.appendChild(el("div", "template-name", String(record.name || slug)));
      card.appendChild(
        el("div", "muted", slug + (isBuiltin ? " · built-in" : " · custom"))
      );
      var updatedAt = record.updated_at ? String(record.updated_at) : "";
      var thumb = document.createElement("img");
      thumb.className = "template-card-thumb";
      thumb.loading = "lazy";
      thumb.alt = "Preview";
      thumb.src = "/api/templates/" + encodeURIComponent(slug) +
        "/thumb?v=" + encodeURIComponent(updatedAt);
      thumb.style.display = "block";
      thumb.style.width = "100%";
      thumb.style.aspectRatio = "16 / 9";
      thumb.style.objectFit = "cover";
      thumb.style.borderRadius = "10px";
      card.appendChild(thumb);
      if (record.description) {
        card.appendChild(
          el("div", "template-description", String(record.description))
        );
      }
      var tagsBox = el("div", "chips");
      (record.tags || []).forEach(function (tag) {
        tagsBox.appendChild(el("span", null, String(tag)));
      });
      (record.labels || []).forEach(function (label) {
        tagsBox.appendChild(el("span", null, "label:" + String(label)));
      });
      if (tagsBox.childNodes.length) { card.appendChild(tagsBox); }
      var actions = el("div", "template-actions");
      if (!isBuiltin) {
        var editBtn = el("button", "secondary");
        editBtn.type = "button";
        setButtonContent(editBtn, "edit", "Editar");
        editBtn.setAttribute(
          "data-tooltip",
          "Carrega o HTML e os metadados deste template no editor"
        );
        editBtn.addEventListener("click", function () {
          loadRecordIntoForm(record);
        });
        var deleteBtn = el("button", "danger secondary");
        deleteBtn.type = "button";
        setButtonContent(deleteBtn, "trash", "Excluir");
        deleteBtn.setAttribute(
          "data-tooltip",
          "Exclui permanentemente este template HTML"
        );
        deleteBtn.addEventListener("click", function () {
          deleteTemplate(record.slug, deleteBtn);
        });
        actions.appendChild(editBtn);
        actions.appendChild(deleteBtn);
      }
      var selectBtn = el("button", "secondary");
      selectBtn.type = "button";
      setButtonContent(
        selectBtn,
        activeSlug === slug ? "check" : "eye",
        activeSlug === slug ? "Selecionado" : "Selecionar"
      );
      selectBtn.setAttribute(
        "data-tooltip",
        "Seleciona este template para preview e schema dinâmico"
      );
      selectBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        selectTemplate(record);
      });
      actions.appendChild(selectBtn);
      card.appendChild(actions);
      card.addEventListener("click", function (event) {
        if (event.target && event.target.closest && event.target.closest("button")) {
          return;
        }
        selectTemplate(record);
      });
      box.appendChild(card);
    });
  }

  function loadTemplates() {
    return apiFetch("/api/templates")
      .then(function (response) { return response.json(); })
      .then(function (data) {
        templates = Array.isArray(data) ? data : [];
        renderTemplateList();
        return templates;
      })
      .catch(function (error) {
        toast(error && error.message ? error.message : String(error), "error");
        return templates;
      });
  }

  function loadRecordIntoForm(record) {
    if (!record) { return Promise.resolve(); }
    var slug = String(record.slug || "");
    editingSlug = slug;
    activeSlug = slug;
    setFormError("");
    setValue("tpl-name", record.name || "");
    setValue("tpl-description", record.description || "");
    setValue("tpl-duration", String(record.default_duration_sec || 5));
    setValue("tpl-html", "");
    if (tagsEditor && typeof tagsEditor.setTags === "function") {
      tagsEditor.setTags(record.tags || []);
    }
    selectedTemplateLabels = Array.isArray(record.labels) ? record.labels.slice() : [];
    if (labelsPicker && typeof labelsPicker.setSelected === "function") {
      labelsPicker.setSelected(selectedTemplateLabels);
    }
    updateSaveButtonLabel();
    renderTemplateList();
    setStatus("Carregando HTML de " + slug + "...");
    return apiFetch("/api/templates/" + encodeURIComponent(slug))
      .then(function (response) { return response.json(); })
      .then(function (detail) {
        if (editingSlug !== slug) { return; }
        setValue(
          "tpl-html",
          detail && typeof detail.html_content === "string" ? detail.html_content : ""
        );
        setStatus("Editando " + slug + ". Ajuste o HTML ou os metadados e salve.");
        loadTemplateSchema(slug);
        requestTemplatePreview({ silent: true });
      })
      .catch(function (error) {
        var message = error && error.message ? error.message : String(error);
        setFormError(message);
        toast(message, "error");
      });
  }

  function clearTemplateForm() {
    if (previewAbortController) {
      try { previewAbortController.abort(); } catch (e) {}
    }
    previewSeq += 1;
    if (schemaAbortController) {
      try { schemaAbortController.abort(); } catch (schemaError) {}
    }
    schemaSeq += 1;
    revokePreviewUrl();
    var previewImg = $("tpl-preview-img");
    if (previewImg) {
      previewImg.removeAttribute("src");
      previewImg.style.display = "none";
    }
    editingSlug = null;
    activeSlug = null;
    selectedTemplateLabels = [];
    setFormError("");
    setStatus("");
    setRenderStatus("");
    setTemplatePreviewStatus("", false);
    renderTemplateSchemaFields({ fields: [] });
    ["tpl-name", "tpl-description", "tpl-html", "tpl-payload", "tpl-style", "tpl-source-url"]
      .forEach(function (id) { setValue(id, ""); });
    setValue("tpl-duration", "5");
    setValue("tpl-wallpaper-preset", "");
    var kb = $("tpl-ken-burns");
    if (kb) { kb.checked = false; }
    var transp = $("tpl-transparent");
    if (transp) { transp.checked = false; }
    if (tagsEditor && typeof tagsEditor.setTags === "function") {
      tagsEditor.setTags([]);
    }
    if (labelsPicker && typeof labelsPicker.setSelected === "function") {
      labelsPicker.setSelected([]);
    }
    updateSaveButtonLabel();
    renderTemplateList();
  }

  async function deleteTemplate(slug, button) {
    var confirmed = await UI.confirmDialog({
      title: "Excluir template HTML",
      message: "Excluir o template '" + slug + "'? Esta ação não pode ser desfeita.",
      confirmLabel: "Excluir",
      danger: true,
    });
    if (!confirmed) { return; }
    try {
      await withLoading(button, async function () {
        await apiFetch("/api/templates/" + encodeURIComponent(slug), {
          method: "DELETE",
        });
      });
      toast("Template excluído.", "success");
      if (editingSlug === slug) {
        editingSlug = null;
        updateSaveButtonLabel();
      }
      if (activeSlug === slug) { activeSlug = null; }
      await loadTemplates();
    } catch (error) {
      toast(error && error.message ? error.message : String(error), "error");
    }
  }

  function createTemplateRecord(payload) {
    return apiFetch("/api/templates", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }).then(function (response) { return response.json(); });
  }

  async function ensureActiveTemplateSlug() {
    if (activeSlug) { return activeSlug; }
    if (editingSlug) { return editingSlug; }
    var payload;
    try {
      payload = readTemplateForm(true);
    } catch (error) {
      setFormError(error.message);
      toast(error.message, "error");
      return null;
    }
    var saveBtn = $("tpl-save-btn");
    var created = null;
    var run = async function () {
      try {
        var record = await createTemplateRecord(payload);
        created = record;
        editingSlug = String(record.slug || "");
        activeSlug = editingSlug;
        setStatus("Template salvo: " + editingSlug);
        toast("Template criado.", "success");
        await loadTemplates();
      } catch (error) {
        setFormError(error.message);
        toast(error.message, "error");
      }
    };
    if (saveBtn) {
      await withLoading(saveBtn, run);
    } else {
      await run();
    }
    if (created) { updateSaveButtonLabel(); }
    return created ? editingSlug : null;
  }

  function subsetKnownLabels(labels) {
    if (!UI.getLabels) { return labels.slice(); }
    var known = {};
    (UI.getLabels() || []).forEach(function (label) {
      if (label && label.slug) { known[String(label.slug)] = true; }
    });
    if (!Object.keys(known).length) { return labels.slice(); }
    return labels.filter(function (slug) { return Boolean(known[String(slug)]); });
  }

  function readHtmlFileText(file) {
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

  async function applyHtmlFile(file, opts) {
    if (!file) { return false; }
    var options = opts || {};
    var text = await readHtmlFileText(file);
    setValue("tpl-html", text);
    if (options.forceName === true || !getValue("tpl-name").trim()) {
      var baseName = String(file.name || "template")
        .replace(/\.html?$/i, "")
        .trim();
      setValue("tpl-name", baseName || "template");
    }
    toast("Arquivo HTML carregado no formulário.", "success");
    return true;
  }

  function bindTemplateForm() {
    var tagsBox = $("tpl-tags");
    if (tagsBox) {
      tagsEditor = UI.createTagChipEditor({
        id: "tpl-tags-editor",
        mediaType: "video",
        tags: [],
        placeholder: "Tag do template (ex.: tema:meu-card)",
        onChange: function (nextTags) { return nextTags.slice(); },
      });
      tagsBox.replaceChildren();
      tagsBox.appendChild(tagsEditor);
    }
    var labelsBox = $("tpl-labels");
    if (labelsBox) {
      labelsPicker = UI.createLabelPicker({
        labels: UI.getLabels ? UI.getLabels() : [],
        selected: [],
        onChange: function (nextLabels) {
          selectedTemplateLabels = nextLabels.slice();
          return selectedTemplateLabels.slice();
        },
      });
      labelsBox.replaceChildren();
      labelsBox.appendChild(labelsPicker);
      if (UI.loadLabels) { UI.loadLabels().catch(function () {}); }
    }

    var saveBtn = $("tpl-save-btn");
    if (saveBtn) {
      saveBtn.addEventListener("click", async function () {
        setFormError("");
        var wasEditing = Boolean(editingSlug);
        var payload;
        try {
          payload = readTemplateForm(!wasEditing);
        } catch (error) {
          setFormError(error.message);
          toast(error.message, "error");
          return;
        }
        var savedRecord = null;
        await withLoading(saveBtn, async function () {
          try {
            var response = wasEditing
              ? await apiFetch(
                  "/api/templates/" + encodeURIComponent(editingSlug),
                  {
                    method: "PUT",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(payload),
                  }
                )
              : await apiFetch("/api/templates", {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify(payload),
                });
            savedRecord = await response.json();
          } catch (error) {
            setFormError(error.message);
            toast(error.message, "error");
          }
        });
        if (savedRecord) {
          editingSlug = String(savedRecord.slug || editingSlug || "");
          activeSlug = editingSlug;
          updateSaveButtonLabel();
          setStatus("Template salvo: " + editingSlug);
          toast(wasEditing ? "Template atualizado." : "Template criado.", "success");
          await loadTemplates();
          if (activeSlug) {
            loadTemplateSchema(activeSlug);
            requestTemplatePreview({ silent: true });
          }
        }
      });
    }

    var clearBtn = $("tpl-clear-btn");
    if (clearBtn) {
      setButtonContent(clearBtn, "x", "Limpar formulário");
      clearBtn.addEventListener("click", function () {
        clearTemplateForm();
        setStatus("Formulário limpo.");
      });
    }

    var fileInput = $("tpl-file");
    if (fileInput) {
      fileInput.addEventListener("change", async function () {
        var file = fileInput.files && fileInput.files[0];
        if (!file) { return; }
        try {
          await applyHtmlFile(file, { forceName: false });
        } catch (error) {
          toast("Erro ao ler arquivo HTML: " + (error && error.message ? error.message : String(error)), "error");
        }
      });
    }

    var htmlArea = $("tpl-html");
    if (htmlArea) {
      var htmlDropHandler = function (event) {
        event.preventDefault();
        event.stopPropagation();
        htmlArea.classList.remove("dragover");
        var files = event.dataTransfer && event.dataTransfer.files;
        var file = files && files[0];
        if (!file) { return; }
        var name = String(file.name || "").toLowerCase();
        if (name && !name.endsWith(".html") && !name.endsWith(".htm")) {
          toast("Arraste um arquivo .html ou .htm para o editor.", "warn");
          return;
        }
        applyHtmlFile(file, { forceName: true }).catch(function (error) {
          toast(
            "Erro ao ler arquivo HTML: " +
            (error && error.message ? error.message : String(error)),
            "error"
          );
        });
      };
      htmlArea.addEventListener("dragover", function (event) {
        event.preventDefault();
        event.stopPropagation();
        htmlArea.classList.add("dragover");
      });
      htmlArea.addEventListener("dragleave", function () {
        htmlArea.classList.remove("dragover");
      });
      htmlArea.addEventListener("drop", htmlDropHandler);
    }

    var previewBtn = $("tpl-preview-btn");
    if (previewBtn) {
      setButtonContent(previewBtn, "eye", "Preview (Lorem Ipsum)");
      previewBtn.addEventListener("click", function () {
        withLoading(previewBtn, async function () {
          var slug = await ensureActiveTemplateSlug();
          if (!slug) { return; }
          var blob = await requestTemplatePreview({ manual: true });
          if (blob) {
            setRenderStatus("Preview Lorem Ipsum gerado para " + slug + ".");
          }
        });
      });
    }

    var renderBtn = $("tpl-render-btn");
    if (renderBtn) {
      setButtonContent(renderBtn, "play", "Gerar B-roll Animado");
      renderBtn.addEventListener("click", function () {
        withLoading(renderBtn, async function () {
          var slug = await ensureActiveTemplateSlug();
          if (!slug) { return; }
          var previewInputs;
          try {
            previewInputs = buildTemplatePreviewInputs();
          } catch (error) {
            setRenderStatus("Erro no render: " + error.message);
            toast(error.message, "error");
            return;
          }
          var durationText = getValue("tpl-render-duration").trim();
          var duration = durationText ? Number(durationText) : 1.0;
          if (!isFinite(duration) || duration <= 0) {
            toast("Duração do render inválida.", "error");
            return;
          }
          var fpsText = getValue("tpl-render-fps").trim();
          var fps = fpsText ? Number(fpsText) : 24;
          if (!isFinite(fps) || fps < 1) {
            toast("FPS do render inválido.", "error");
            return;
          }
          var rawTags = tagsEditor && typeof tagsEditor.getTags === "function"
            ? tagsEditor.getTags()
            : [];
          var extraTags = [];
          rawTags.forEach(function (tag) {
            var normalized = typeof UI.coerceTag === "function" ? UI.coerceTag(tag) : "";
            if (normalized && extraTags.indexOf(normalized) === -1) {
              extraTags.push(normalized);
            }
          });
          var body = {
            style: Object.keys(previewInputs.style).length
              ? previewInputs.style
              : null,
            duration_sec: duration,
            fps: Math.round(fps),
            aspect_preset: getValue("tpl-aspect") || "landscape_16_9",
            source_url: getValue("tpl-source-url").trim(),
            extra_tags: extraTags,
            labels: subsetKnownLabels(selectedTemplateLabels),
            auto_approve: false,
          };
          if (Object.keys(previewInputs.sampleData).length) {
            body.payload = previewInputs.sampleData;
          }
          setRenderStatus("Renderizando B-roll animado...");
          try {
            var response = await apiFetch(
              "/api/templates/" + encodeURIComponent(slug) + "/render",
              {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(body),
              }
            );
            var asset = await response.json();
            setRenderStatus(
              "B-roll animado criado (#" + String(asset.id) + ")" +
              (asset.source_url ? " · source_url preservada" : "") + "."
            );
            toast("B-roll do template criado (#" + String(asset.id) + ").", "success");
            if (
              window.__BrollApp &&
              typeof window.__BrollApp.loadQueue === "function"
            ) {
              window.__BrollApp.loadQueue().catch(function () {});
            }
          } catch (error) {
            setRenderStatus("Erro ao renderizar: " + (error && error.message ? error.message : String(error)));
            toast(error && error.message ? error.message : String(error), "error");
          }
        });
      });
    }
  }

  function init() {
    if (initialized) { return; }
    initialized = true;
    ensureTemplateExtraControls();
    bindTemplateForm();
    ["tpl-style", "tpl-payload", "tpl-aspect"].forEach(function (id) {
      var node = $(id);
      if (!node) { return; }
      node.addEventListener("input", function () {
        scheduleTemplateAutoPreview(300);
      });
      node.addEventListener("change", function () {
        scheduleTemplateAutoPreview(300);
      });
    });
    updateSaveButtonLabel();
    var subtabBtn = document.querySelector('[data-subtab="templates"]');
    if (subtabBtn) {
      subtabBtn.addEventListener("click", function () {
        loadTemplates();
      });
    }
    loadTemplates();
  }

  init();

  window.BrollTemplates = {
    load: loadTemplates,
    renderList: renderTemplateList,
    fillFromHtmlFile: applyHtmlFile,
    getTemplates: function () { return templates.slice(); },
  };
  window.HtmlTemplates = window.BrollTemplates;
})();
