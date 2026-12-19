/* Estúdio Visual de Cards (v0.11) — 13 tipos, estilo/curvas/wallpaper customizáveis,
   preview com scrubber, extração de notícia por URL e geração via API unificada.
   Offline, DOM seguro. */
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

  function ensureButtonIcon(button, iconName, size) {
    if (!button || !iconName) { return button; }
    if (
      window.__BrollIcons
      && typeof window.__BrollIcons.svg === "function"
      && !button.querySelector("svg.ui-icon")
    ) {
      button.insertBefore(
        window.__BrollIcons.svg(iconName, Number(size) > 0 ? Number(size) : 15),
        button.firstChild
      );
    }
    return button;
  }

  function setButtonContent(button, iconName, label, tooltip) {
    if (!button) { return button; }
    button.replaceChildren();
    ensureButtonIcon(button, iconName, 15);
    button.appendChild(document.createTextNode(String(label || "")));
    if (tooltip) { button.setAttribute("data-tooltip", String(tooltip)); }
    return button;
  }

  var KIND_ICONS = {
    tweet: "edit",
    headline: "frame",
    quote: "edit",
    stat: "layers",
    comparison: "merge",
    chart: "layers",
    code: "edit",
    list_timeline: "filter",
    social_comment: "sparkles",
    news_brief: "template",
    lower_third: "frame",
    chapter_title: "frame",
    metric_grid: "layers"
  };

  var catalog = null;
  var activeKind = "stat";
  var initPromise = null;
  var fieldEls = {};
  var previewObjectUrl = null;
  var schemaCache = {};
  var schemaSeq = 0;
  var previewAbortController = null;
  var previewSeq = 0;
  var autoPreviewTimer = null;
  var exampleBadgeEl = null;
  var previewStatusEl = null;

  var RANDOM_STYLE_CHOICES = {
    theme: ["dark", "light", "midnight", "slate", "paper", "neon", "glass"],
    accent_color: ["#1d9bf0", "#a855f7", "#22d3ee", "#f59e0b", "#ef4444", "#22c55e", "#e7e9ea"],
    background_style: ["radial", "mesh", "grid", "dots", "solid", "transparent"],
    font_family: ["sans", "serif", "mono", "editorial"],
    entry_effect: ["pop_back", "slide_up", "slide_left", "slide_right", "fade_scale", "flip_in", "blur_reveal", "typewriter", "none"],
    motion_effect: ["gentle_float", "zoom_in", "zoom_out", "pan_left", "pan_right", "tilt_3d", "breathe", "ken_burns_subtle", "static", "center"],
    entry_easing: ["ease_out_back", "ease_out_cubic", "ease_out_expo", "spring_soft", "ease_in_out_cubic"],
    motion_easing: ["ease_in_out_sine", "ease_in_out_cubic", "ease_in_out_quint", "slow_fast_slow", "linear"],
    wallpaper_preset: ["studio_dark", "midnight_mesh", "ocean_deep", "sunset_warm", "emerald_dark", "slate_grid", "paper_clean", "cyber_purple", "minimal_black", "minimal_white"]
  };

  var FALLBACK_KINDS = [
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

  /* spec: [chave, rótulo, tipo, opções?, padrão?] */
  var FIELD_SPECS = {
    tweet: [
      ["author_name", "Autor", "text"],
      ["author_handle", "Handle", "text"],
      ["text", "Texto", "textarea"],
      ["created_at", "Data", "text"],
      ["verified", "Verificado", "checkbox", null, true],
      ["highlight_phrase", "Trecho em destaque", "text"],
      ["likes", "Curtidas", "number"],
      ["retweets", "Reposts", "number"]
    ],
    headline: [
      ["source_name", "Fonte", "text"],
      ["headline", "Manchete", "text"],
      ["subtitle", "Subtítulo", "text"],
      ["published_at", "Publicado em", "text"],
      ["highlight_phrase", "Trecho em destaque", "text"]
    ],
    quote: [
      ["quote", "Citação", "textarea"],
      ["author", "Autor", "text"],
      ["context", "Contexto", "text"],
      ["source_label", "Fonte", "text"],
      ["highlight_phrase", "Trecho em destaque", "text"]
    ],
    stat: [
      ["label", "Rótulo", "text"],
      ["value", "Valor", "number"],
      ["prefix", "Prefixo", "text"],
      ["suffix", "Sufixo", "text"],
      ["decimals", "Casas decimais", "number", null, 0],
      ["delta_text", "Texto do delta", "text"],
      ["delta_direction", "Direção do delta", "select", ["up", "down", "neutral"]],
      ["subtitle", "Subtítulo", "text"],
      ["source_label", "Fonte", "text"],
      ["progress_pct", "Progresso (%)", "number"],
      ["animate_counter", "Animar contador", "checkbox", null, true]
    ],
    comparison: [
      ["title", "Título", "text"],
      ["left_title", "Título esquerdo", "text"],
      ["right_title", "Título direito", "text"],
      ["subtitle", "Subtítulo", "text"],
      ["source_label", "Fonte", "text"],
      ["highlight_side", "Coluna destacada", "select", ["none", "left", "right"]]
    ],
    chart: [
      ["title", "Título", "text"],
      ["subtitle", "Subtítulo", "text"],
      ["source_label", "Fonte", "text"],
      ["unit", "Unidade", "text"],
      ["chart_orientation", "Orientação", "select", ["horizontal", "vertical"]]
    ],
    code: [
      ["title", "Título da janela", "text"],
      ["language", "Linguagem", "select", ["python", "javascript", "bash", "json", "prompt", "text"]],
      ["code", "Código", "textarea"],
      ["output_text", "Saída", "textarea"],
      ["highlight_lines", "Linhas destacadas (1,3)", "text"],
      ["typewriter", "Efeito máquina de escrever", "checkbox", null, true],
      ["show_line_numbers", "Números de linha", "checkbox", null, true]
    ],
    list_timeline: [
      ["title", "Título", "text"],
      ["subtitle", "Subtítulo", "text"],
      ["source_label", "Fonte", "text"],
      ["layout", "Layout", "select", ["checklist", "numbered", "timeline"]],
      ["stagger_reveal", "Revelação sequencial", "checkbox", null, true]
    ],
    social_comment: [
      ["platform", "Plataforma", "select", ["youtube", "reddit", "linkedin", "github", "callout", "definition"]],
      ["author_name", "Autor", "text"],
      ["author_meta", "Handle/meta", "text"],
      ["text", "Texto", "textarea"],
      ["highlight_phrase", "Trecho em destaque", "text"],
      ["likes", "Curtidas", "number"],
      ["replies_count", "Respostas", "number"],
      ["reply_author", "Autor da resposta", "text"],
      ["reply_text", "Resposta", "textarea"],
      ["created_at", "Data", "text"]
    ],
    news_brief: [
      ["source_name", "Veículo", "text"],
      ["headline", "Manchete", "text"],
      ["category", "Categoria", "text"],
      ["published_at", "Publicado em", "text"],
      ["summary", "Resumo", "textarea"],
      ["key_points", "Pontos-chave (um por linha)", "textarea"],
      ["source_domain", "Domínio/fonte", "text"],
      ["image_data_uri", "Imagem (URL/data URI)", "text"],
      ["highlight_phrase", "Trecho em destaque", "text"]
    ],
    lower_third: [
      ["title", "Título", "text"],
      ["subtitle", "Subtítulo", "text"],
      ["kicker", "Kicker", "text"],
      ["position", "Posição", "select", ["bottom_left", "bottom_center", "bottom_right", "top_left"]]
    ],
    chapter_title: [
      ["chapter_number", "Número do capítulo", "text"],
      ["title", "Título", "text"],
      ["subtitle", "Subtítulo", "text"],
      ["align", "Alinhamento", "select", ["center", "left"]]
    ],
    metric_grid: [
      ["title", "Título", "text"],
      ["subtitle", "Subtítulo", "text"],
      ["columns", "Colunas (2 ou 3)", "number", null, 2],
      ["source_label", "Fonte", "text"],
      ["stagger_reveal", "Revelação em cascata", "checkbox", null, true]
    ]
  };

  var ROW_SPECS = {
    comparison: [
      ["label", "Rótulo", "text"],
      ["left_value", "Esquerda", "text"],
      ["right_value", "Direita", "text"],
      ["winner", "Vencedor", "select", ["none", "left", "right"]]
    ],
    chart: [
      ["label", "Rótulo", "text"],
      ["value", "Valor", "number"],
      ["display_value", "Exibição", "text"],
      ["color", "Cor (#RRGGBB)", "text"],
      ["highlighted", "Destacada", "checkbox"]
    ],
    list_timeline: [
      ["title", "Título", "text"],
      ["detail", "Detalhe", "text"],
      ["marker", "Marcador", "text"],
      ["done", "Concluído", "checkbox"]
    ],
    metric_grid: [
      ["label", "Rótulo", "text"],
      ["value", "Valor", "text"],
      ["detail", "Detalhe", "text"],
      ["highlighted", "Destacado", "checkbox"]
    ]
  };

  var SWATCH_COLORS = [
    "#1d9bf0", "#a855f7", "#22d3ee", "#f59e0b",
    "#ef4444", "#22c55e", "#e7e9ea", "#111827"
  ];

  var ASPECT_RADII = {
    landscape_16_9: "16 / 9",
    portrait_9_16: "9 / 16",
    square_1_1: "1 / 1"
  };

  function makeField(spec, value) {
    var key = spec[0], label = spec[1], type = spec[2], options = spec[3], def = spec[4];
    var wrapper = el("label", "field-label", label);
    var input;
    if (type === "textarea") {
      input = el("textarea", null);
    } else if (type === "select") {
      input = el("select", null);
      (options || []).forEach(function (opt) {
        var option = document.createElement("option");
        option.value = opt;
        option.textContent = opt;
        input.appendChild(option);
      });
      var selected = value === undefined
        ? (def !== undefined
          ? String(def)
          : (options && options.length ? String(options[0]) : ""))
        : String(value);
      input.value = selected;
      wrapper.appendChild(input);
      return { wrapper: wrapper, input: input };
    } else if (type === "checkbox") {
      input = el("input", null);
      input.type = "checkbox";
      wrapper = el("label", "check");
      wrapper.appendChild(input);
      wrapper.appendChild(document.createTextNode(" " + label));
      input.checked = value !== undefined ? Boolean(value) : def === true;
      return { wrapper: wrapper, input: input };
    } else {
      input = el("input", null);
      input.type = type === "number" ? "number" : "text";
      if (type === "number") { input.step = "any"; }
    }
    input.value = value === undefined ? (def !== undefined ? String(def) : "") : String(value);
    wrapper.appendChild(input);
    return { wrapper: wrapper, input: input };
  }

  function buildScalarFields(container, kind, values) {
    fieldEls = {};
    (FIELD_SPECS[kind] || []).forEach(function (spec) {
      var initial = values ? values[spec[0]] : undefined;
      if (Array.isArray(initial)) { initial = initial.join("\n"); }
      var built = makeField(spec, initial);
      built.input.setAttribute("data-studio-field", spec[0]);
      var baseTip = String(spec[1] || spec[0]) + " (" + String(spec[2] || "text") + ")";
      built.input.setAttribute("data-tooltip", baseTip);
      built.wrapper.setAttribute("data-tooltip", baseTip);
      fieldEls[spec[0]] = built.input;
      container.appendChild(built.wrapper);
    });
  }

  function makeRow(kind, item) {
    var row = el("div", "studio-row");
    (ROW_SPECS[kind] || []).forEach(function (spec) {
      var built = makeField(spec, item ? item[spec[0]] : undefined);
      built.input.setAttribute("data-row-field", spec[0]);
      var tip = String(spec[1] || spec[0]) + " (" + String(spec[2] || "text") + ")";
      built.input.setAttribute("data-tooltip", tip);
      built.wrapper.setAttribute("data-tooltip", tip);
      row.appendChild(built.wrapper);
    });
    var removeBtn = el("button", "secondary");
    removeBtn.type = "button";
    setButtonContent(removeBtn, "trash", "Remover", "Remove esta linha do card");
    removeBtn.addEventListener("click", function () { row.remove(); });
    row.appendChild(removeBtn);
    return row;
  }

  function buildRowEditor(container, kind, items) {
    var rowsBox = el("div", "studio-rows");
    rowsBox.id = "studio-rows-box";
    container.appendChild(rowsBox);
    var initial = Array.isArray(items) && items.length
      ? items
      : (kind === "metric_grid" ? [{}, {}] : [{}]);
    initial.forEach(function (item) { rowsBox.appendChild(makeRow(kind, item)); });
    var addBtn = el("button", "secondary");
    addBtn.type = "button";
    setButtonContent(
      addBtn,
      "plus",
      "+ Adicionar linha",
      "Adiciona uma nova linha de dados ao card"
    );
    addBtn.addEventListener("click", function () {
      rowsBox.appendChild(makeRow(kind, {}));
    });
    container.appendChild(addBtn);
  }

  function readField(input, spec) {
    var type = spec[2];
    if (type === "checkbox") { return input.checked; }
    if (type === "number") {
      if (input.value === "") { return undefined; }
      return Number(input.value);
    }
    return input.value;
  }

  function collectPayload() {
    var payload = {};
    (FIELD_SPECS[activeKind] || []).forEach(function (spec) {
      var input = fieldEls[spec[0]];
      if (!input) { return; }
      var value = readField(input, spec);
      if (value !== undefined) { payload[spec[0]] = value; }
    });
    if (activeKind === "code") {
      var linesRaw = String(payload.highlight_lines || "");
      payload.highlight_lines = linesRaw.split(/[,\s]+/)
        .map(function (part) { return parseInt(part, 10); })
        .filter(function (n) { return Number.isFinite(n) && n > 0; });
    }
    if (activeKind === "news_brief" && typeof payload.key_points === "string") {
      payload.key_points = payload.key_points
        .split(/[\r\n;]+/)
        .map(function (part) { return part.trim(); })
        .filter(function (part) { return part.length > 0; })
        .slice(0, 4);
    }
    var rowsBox = $("studio-rows-box");
    if (rowsBox && ROW_SPECS[activeKind]) {
      payload.items = Array.prototype.map.call(rowsBox.children, function (row) {
        var item = {};
        Array.prototype.forEach.call(row.querySelectorAll("[data-row-field]"), function (input) {
          var key = input.getAttribute("data-row-field");
          var spec = ROW_SPECS[activeKind].filter(function (s) { return s[0] === key; })[0];
          var value = spec ? readField(input, spec) : input.value;
          if (value !== undefined) { item[key] = value; }
        });
        return item;
      });
    }
    payload.alpha = Boolean(
      ($("studio-gen-alpha") && $("studio-gen-alpha").checked) ||
      ($("studio-transparent") && $("studio-transparent").checked)
    );
    payload.style = collectStyle();
    return payload;
  }

  function collectStudioWallpaper() {
    if (UI.wallpaperConfigFromControls) {
      return UI.wallpaperConfigFromControls("studio");
    }
    function val(id) { var n = $(id); return n ? String(n.value || "") : ""; }
    var mode = val("studio-wallpaper-mode") || "preset";
    var wallpaper = {
      mode: mode,
      preset: val("studio-wallpaper-preset") || "studio_dark",
      color_a: val("studio-wallpaper-color-a") || "#0b1220",
      color_b: val("studio-wallpaper-color-b") || "#1e293b",
      angle_deg: 135.0,
      dim_opacity: 0.0,
      scale: 1.0,
      blur_px: 0.0
    };
    var imageName = val("studio-wallpaper-image");
    if (mode === "image" && imageName) { wallpaper.image_name = imageName; }
    return wallpaper;
  }

  function collectStyle() {
    function val(id) { var n = $(id); return n ? n.value : ""; }
    function checked(id) { var n = $(id); return Boolean(n && n.checked); }
    var intensity = Number(val("studio-motion-intensity"));
    if (!Number.isFinite(intensity)) { intensity = 1.0; }
    intensity = Math.max(0, Math.min(2, intensity));
    var kenBurns = checked("studio-ken-burns");
    var motionEffect = val("studio-motion-effect") || "gentle_float";
    if (kenBurns) { motionEffect = "ken_burns_subtle"; }
    return {
      theme: val("studio-style-theme") || "dark",
      accent_color: (val("studio-accent-color") || "#1d9bf0").toLowerCase(),
      background_style: val("studio-bg-style") || "radial",
      font_family: val("studio-font-family") || "sans",
      corner_radius: val("studio-corner-radius") || "rounded",
      shadow_intensity: val("studio-shadow-intensity") || "deep",
      entry_effect: val("studio-entry-effect") || "pop_back",
      exit_effect: val("studio-exit-effect") || "none",
      motion_effect: motionEffect,
      ken_burns: kenBurns,
      highlight_style: val("studio-highlight-style") || "marker",
      border_glow: checked("studio-border-glow"),
      badge_label: val("studio-badge-label") || "",
      watermark_text: val("studio-watermark-text") || "",
      entry_easing: val("studio-entry-easing") || "ease_out_back",
      motion_easing: val("studio-motion-easing") || "ease_in_out_sine",
      exit_easing: val("studio-exit-easing") || "ease_in_cubic",
      motion_intensity: intensity,
      wallpaper: collectStudioWallpaper(),
      alpha: checked("studio-gen-alpha") || checked("studio-transparent")
    };
  }

  function applyStyleToControls(style) {
    if (!style) { return; }
    function setVal(id, value) {
      var n = $(id);
      if (n && value !== undefined && value !== null) { n.value = String(value); }
    }
    function setChecked(id, value) {
      var n = $(id);
      if (n) { n.checked = Boolean(value); }
    }
    setVal("studio-style-theme", style.theme);
    setVal("studio-accent-color", style.accent_color);
    setVal("studio-bg-style", style.background_style);
    setVal("studio-font-family", style.font_family);
    setVal("studio-corner-radius", style.corner_radius);
    setVal("studio-shadow-intensity", style.shadow_intensity);
    setVal("studio-entry-effect", style.entry_effect);
    setVal("studio-exit-effect", style.exit_effect);
    setVal("studio-motion-effect", style.motion_effect);
    setVal("studio-highlight-style", style.highlight_style);
    setVal("studio-badge-label", style.badge_label);
    setVal("studio-watermark-text", style.watermark_text);
    setChecked("studio-border-glow", style.border_glow);
    setChecked("studio-gen-alpha", style.alpha);
    setChecked("studio-transparent", style.alpha);
    setChecked(
      "studio-ken-burns",
      style.ken_burns === true || style.motion_effect === "ken_burns_subtle"
    );
    setVal("studio-entry-easing", style.entry_easing);
    setVal("studio-motion-easing", style.motion_easing);
    setVal("studio-exit-easing", style.exit_easing);
    setVal("studio-motion-intensity", style.motion_intensity);
    var wallpaper = style.wallpaper;
    if (wallpaper && typeof wallpaper === "object") {
      setVal("studio-wallpaper-mode", wallpaper.mode || "preset");
      setVal("studio-wallpaper-preset", wallpaper.preset || "studio_dark");
      setVal("studio-wallpaper-color-a", wallpaper.color_a || "#0b1220");
      setVal("studio-wallpaper-color-b", wallpaper.color_b || "#1e293b");
      if (wallpaper.image_name) {
        setVal("studio-wallpaper-image", wallpaper.image_name);
      }
    }
    updatePreviewFrame();
  }

  function buildFields(kind, values) {
    var container = $("studio-dynamic-fields");
    if (!container) { return; }
    container.replaceChildren();
    buildScalarFields(container, kind, values);
    if (ROW_SPECS[kind]) {
      buildRowEditor(container, kind, values ? values.items : null);
    }
  }

  function getCardExample(kind) {
    var cards = catalog && Array.isArray(catalog.cards) ? catalog.cards : [];
    for (var i = 0; i < cards.length; i += 1) {
      if (cards[i] && cards[i].kind === kind) {
        return cards[i].example || null;
      }
    }
    return null;
  }

  function hasAnyFieldValue() {
    var keys = Object.keys(fieldEls || {});
    for (var i = 0; i < keys.length; i += 1) {
      var input = fieldEls[keys[i]];
      if (!input) { continue; }
      if (input.type === "checkbox") {
        if (input.checked) { return true; }
      } else if (String(input.value || "").trim() !== "") {
        return true;
      }
    }
    return false;
  }

  function setPreviewBadge(show) {
    if (!exampleBadgeEl) {
      exampleBadgeEl = $("studio-preview-example-badge");
    }
    if (!exampleBadgeEl) { return; }
    exampleBadgeEl.hidden = !show;
    exampleBadgeEl.style.display = show ? "inline-block" : "none";
  }

  function setPreviewStatus(message, isError) {
    if (!previewStatusEl) {
      previewStatusEl = $("studio-preview-status");
    }
    if (!previewStatusEl) { return; }
    previewStatusEl.textContent = String(message || "");
    previewStatusEl.classList.toggle("field-error", Boolean(isError));
  }

  function ensureExtraStudioControls() {
    var dynamic = $("studio-dynamic-fields");
    var host = dynamic && dynamic.parentNode ? dynamic.parentNode : null;
    if (host && !$("studio-extra-controls")) {
      var controls = el("div", "row studio-extra-controls");
      controls.id = "studio-extra-controls";
      var kbLabel = document.createElement("label");
      kbLabel.className = "check";
      var kbTip = "Ativa movimento Ken Burns suave no preview e no render";
      kbLabel.setAttribute("data-tooltip", kbTip);
      var kbInput = document.createElement("input");
      kbInput.type = "checkbox";
      kbInput.id = "studio-ken-burns";
      kbInput.setAttribute("data-tooltip", kbTip);
      kbLabel.appendChild(kbInput);
      kbLabel.appendChild(document.createTextNode(" Ken Burns"));
      controls.appendChild(kbLabel);
      var transpLabel = document.createElement("label");
      transpLabel.className = "check";
      var transpTip = "Ativa fundo transparente (alpha) no preview/render";
      transpLabel.setAttribute("data-tooltip", transpTip);
      var transpInput = document.createElement("input");
      transpInput.type = "checkbox";
      transpInput.id = "studio-transparent";
      transpInput.setAttribute("data-tooltip", transpTip);
      transpLabel.appendChild(transpInput);
      transpLabel.appendChild(document.createTextNode(" Transparência (alpha)"));
      controls.appendChild(transpLabel);
      host.insertBefore(controls, dynamic);
    }

    var previewBtn = $("studio-preview-btn");
    if (previewBtn && previewBtn.parentNode && !$("studio-random-style-btn")) {
      var randomBtn = document.createElement("button");
      randomBtn.type = "button";
      randomBtn.id = "studio-random-style-btn";
      randomBtn.className = "secondary";
      randomBtn.setAttribute(
        "data-tooltip",
        "Escolhe uma combinação aleatória de tema, cor, efeitos, easing e wallpaper"
      );
      ensureButtonIcon(randomBtn, "dice", 16);
      randomBtn.appendChild(document.createTextNode(" Estilo Aleatório"));
      randomBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        randomizeStyleControls();
      });
      if (previewBtn.parentNode) {
        previewBtn.parentNode.insertBefore(randomBtn, previewBtn.nextSibling);
      }
    }

    var generateBtn = $("studio-generate-btn");
    if (generateBtn && generateBtn.parentNode && !$("studio-generate-variants-btn")) {
      var variantsBtn = document.createElement("button");
      variantsBtn.type = "button";
      variantsBtn.id = "studio-generate-variants-btn";
      variantsBtn.className = "secondary";
      variantsBtn.setAttribute(
        "data-tooltip",
        "Gera 3 variações de estilo do card atual via /api/cards/generate-variants (count=3, randomize=true)"
      );
      setButtonContent(variantsBtn, "dice", "Gerar 3 Variações");
      variantsBtn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        generateCardVariants(variantsBtn);
      });
      generateBtn.parentNode.insertBefore(variantsBtn, generateBtn.nextSibling);
    }

    var actionIcons = [
      ["studio-load-example-btn", "sparkles"],
      ["studio-generate-btn", "play"],
      ["studio-preview-btn", "eye"],
      ["studio-save-preset-btn", "check"],
      ["studio-delete-preset-btn", "trash"],
      ["studio-extract-news-btn", "search"],
      ["studio-wallpaper-upload-btn", "upload"]
    ];
    actionIcons.forEach(function (pair) {
      var actionBtn = $(pair[0]);
      if (actionBtn) {
        ensureButtonIcon(actionBtn, pair[1], 15);
        if (!actionBtn.getAttribute("data-tooltip")) {
          actionBtn.setAttribute("data-tooltip", String(pair[1]));
        }
      }
    });

    var stage = $("studio-preview-stage");
    if (stage && stage.parentNode && !$("studio-preview-example-badge")) {
      var badge = el("span", "badge preview-example-badge", "Preview com dados de exemplo");
      badge.id = "studio-preview-example-badge";
      badge.hidden = true;
      badge.style.display = "none";
      badge.style.marginTop = "8px";
      exampleBadgeEl = badge;
      stage.parentNode.insertBefore(badge, stage.nextSibling);
      var status = el("div", "muted preview-status", "");
      status.id = "studio-preview-status";
      status.setAttribute("aria-live", "polite");
      previewStatusEl = status;
      stage.parentNode.insertBefore(status, badge.nextSibling);
    }
  }

  function applySchemaTooltips(schema) {
    var fields = schema && Array.isArray(schema.fields) ? schema.fields : [];
    fields.forEach(function (field) {
      if (!field || !field.name) { return; }
      var input = fieldEls[field.name];
      if (!input) { return; }
      var bits = [
        String(field.name) + " (" + String(field.type || "string") + ")"
      ];
      if (field.required) { bits.push("obrigatório"); }
      if (Array.isArray(field.options) && field.options.length) {
        bits.push("opções: " + field.options.join(", "));
      }
      if (field.default !== undefined && field.default !== null) {
        bits.push("padrão: " + String(field.default));
      }
      var tip = bits.join(" · ");
      input.setAttribute("data-tooltip", tip);
      var label = input.closest ? input.closest("label") : null;
      if (label) { label.setAttribute("data-tooltip", tip); }
    });
  }

  function loadCardSchema(kind) {
    if (schemaCache[kind]) {
      applySchemaTooltips(schemaCache[kind]);
      return;
    }
    var seq = ++schemaSeq;
    apiFetch("/api/cards/" + encodeURIComponent(kind) + "/schema")
      .then(function (response) { return response.json(); })
      .then(function (schema) {
        if (!schema) { return; }
        schemaCache[kind] = schema;
        if (seq === schemaSeq && kind === activeKind) {
          applySchemaTooltips(schema);
        }
      })
      .catch(function () {});
  }

  function buildExamplePayload(kind) {
    var example = getCardExample(kind);
    var payload = example ? JSON.parse(JSON.stringify(example)) : {};
    payload.style = collectStyle();
    payload.alpha = Boolean(
      ($("studio-gen-alpha") && $("studio-gen-alpha").checked) ||
      ($("studio-transparent") && $("studio-transparent").checked)
    );
    return payload;
  }

  function isAbortError(error) {
    if (!error) { return false; }
    if (error.name === "AbortError") { return true; }
    return String(error.message || "").toLowerCase().indexOf("abort") !== -1;
  }

  function missingRequiredFields(payload) {
    var schema = schemaCache[activeKind];
    var fields = schema && Array.isArray(schema.fields) ? schema.fields : [];
    var missing = [];
    fields.forEach(function (field) {
      if (!field || !field.required || !field.name) { return; }
      var value = payload ? payload[field.name] : undefined;
      if (value === undefined || value === null || String(value).trim() === "") {
        missing.push(String(field.name));
      }
    });
    return missing;
  }

  async function requestPreview(opts) {
    var options = opts || {};
    var seq = ++previewSeq;
    if (previewAbortController) {
      try { previewAbortController.abort(); } catch (abortError) {}
    }
    var controller = typeof AbortController !== "undefined"
      ? new AbortController()
      : null;
    previewAbortController = controller;
    var useExample = Boolean(options.useExample);
    var payload;
    try {
      payload = useExample
        ? buildExamplePayload(activeKind)
        : collectPayload();
    } catch (payloadError) {
      setPreviewStatus(
        "Preview: " + (payloadError && payloadError.message ? payloadError.message : String(payloadError)),
        true
      );
      return null;
    }
    if (!useExample) {
      var missing = missingRequiredFields(payload);
      if (missing.length) {
        setPreviewBadge(false);
        var missingMessage = "Preview: preencha os campos obrigatórios: " + missing.join(", ");
        setPreviewStatus(missingMessage, true);
        if (options.manual) { toast(missingMessage, "error"); }
        return null;
      }
    }
    var slider = $("studio-sample-t");
    var aspectSelect = $("studio-aspect");
    var alphaCheck = $("studio-gen-alpha");
    var transparentCheck = $("studio-transparent");
    var body = {
      kind: activeKind,
      payload: payload,
      sample_t: Number(slider ? slider.value : 50) / 100,
      aspect_preset: aspectSelect ? aspectSelect.value : "landscape_16_9",
      alpha: Boolean(
        (alphaCheck && alphaCheck.checked) ||
        (transparentCheck && transparentCheck.checked)
      )
    };
    try {
      var response = await apiFetch("/api/cards/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: controller ? controller.signal : undefined
      });
      var blob = await response.blob();
      if (seq !== previewSeq) { return null; }
      var img = $("studio-preview-img");
      if (img) {
        if (previewObjectUrl) { URL.revokeObjectURL(previewObjectUrl); }
        previewObjectUrl = URL.createObjectURL(blob);
        img.src = previewObjectUrl;
        img.style.display = "block";
      }
      setPreviewBadge(useExample);
      setPreviewStatus(
        useExample
          ? "Preview automático com dados de exemplo."
          : "Preview automático atualizado.",
        false
      );
      updatePreviewFrame();
      return blob;
    } catch (error) {
      if (isAbortError(error)) { return null; }
      if (seq !== previewSeq) { return null; }
      var message = error && error.message ? error.message : String(error);
      setPreviewStatus("Preview: " + message, true);
      if (options.manual) { toast(message, "error"); }
      return null;
    }
  }

  function scheduleAutoPreview(delay, useExample) {
    if (autoPreviewTimer) {
      window.clearTimeout(autoPreviewTimer);
      autoPreviewTimer = null;
    }
    autoPreviewTimer = window.setTimeout(function () {
      autoPreviewTimer = null;
      requestPreview({ useExample: Boolean(useExample), silent: true });
    }, delay == null ? 300 : delay);
  }

  function pickDifferentValue(selectId, choices) {
    var select = $(selectId);
    if (!select) { return null; }
    var current = String(select.value || "");
    var candidates = (choices || []).filter(function (value) {
      return String(value) !== current;
    });
    if (!candidates.length) { candidates = (choices || []).slice(); }
    if (!candidates.length) { return null; }
    var chosen = candidates[Math.floor(Math.random() * candidates.length)];
    select.value = String(chosen);
    return chosen;
  }

  function randomizeStyleControls() {
    pickDifferentValue("studio-style-theme", RANDOM_STYLE_CHOICES.theme);
    var accent = $("studio-accent-color");
    if (accent) {
      var currentAccent = String(accent.value || "").toLowerCase();
      var accents = RANDOM_STYLE_CHOICES.accent_color.filter(function (value) {
        return value.toLowerCase() !== currentAccent;
      });
      var chosenAccent = accents[Math.floor(Math.random() * accents.length)] || "#1d9bf0";
      accent.value = chosenAccent;
    }
    pickDifferentValue("studio-bg-style", RANDOM_STYLE_CHOICES.background_style);
    pickDifferentValue("studio-font-family", RANDOM_STYLE_CHOICES.font_family);
    pickDifferentValue("studio-entry-effect", RANDOM_STYLE_CHOICES.entry_effect);
    pickDifferentValue("studio-motion-effect", RANDOM_STYLE_CHOICES.motion_effect);
    pickDifferentValue("studio-entry-easing", RANDOM_STYLE_CHOICES.entry_easing);
    pickDifferentValue("studio-motion-easing", RANDOM_STYLE_CHOICES.motion_easing);
    pickDifferentValue("studio-wallpaper-preset", RANDOM_STYLE_CHOICES.wallpaper_preset);
    var wallpaperMode = $("studio-wallpaper-mode");
    if (wallpaperMode && wallpaperMode.value !== "image" && wallpaperMode.value !== "transparent") {
      wallpaperMode.value = "preset";
    }
    var kb = $("studio-ken-burns");
    if (kb) {
      kb.checked = String(($("studio-motion-effect") || {}).value || "") === "ken_burns_subtle";
    }
    setPreviewBadge(false);
    setPreviewStatus("Estilo aleatório aplicado.", false);
    updatePreviewFrame();
    scheduleAutoPreview(300, false);
    toast("Estilo aleatório aplicado.", "info");
  }

  function isVisualStudioControl(target) {
    if (target.hasAttribute && (
      target.hasAttribute("data-studio-field") ||
      target.hasAttribute("data-row-field")
    )) {
      return true;
    }
    var id = String(target.id || "");
    if (id === "studio-transparent" || id === "studio-gen-alpha" ||
        id === "studio-ken-burns" || id === "studio-sample-t" ||
        id === "studio-aspect") {
      return true;
    }
    var prefixes = [
      "studio-style-", "studio-accent-", "studio-bg-", "studio-font-",
      "studio-corner-", "studio-shadow-", "studio-entry-", "studio-exit-",
      "studio-motion-", "studio-highlight-", "studio-border-",
      "studio-badge-", "studio-watermark-", "studio-wallpaper-"
    ];
    for (var i = 0; i < prefixes.length; i += 1) {
      if (id.indexOf(prefixes[i]) === 0) { return true; }
    }
    return false;
  }

  function handleStudioControlEvent(event) {
    var target = event && event.target ? event.target : null;
    if (!target) { return; }
    if (target.type === "file") { return; }
    if (!isVisualStudioControl(target)) { return; }
    if (target.id === "studio-transparent") {
      var alpha = $("studio-gen-alpha");
      if (alpha) { alpha.checked = Boolean(target.checked); }
    } else if (target.id === "studio-gen-alpha") {
      var transparent = $("studio-transparent");
      if (transparent) { transparent.checked = Boolean(target.checked); }
    } else if (target.id === "studio-ken-burns") {
      if (target.checked) {
        var motion = $("studio-motion-effect");
        if (motion) { motion.value = "ken_burns_subtle"; }
      }
    } else if (target.id === "studio-motion-effect") {
      var kb = $("studio-ken-burns");
      if (kb) { kb.checked = target.value === "ken_burns_subtle"; }
    }
    if (target.id === "studio-gen-tags") { return; }
    if (target.id === "studio-sample-t" || target.id === "studio-aspect") {
      updatePreviewFrame();
    }
    setPreviewBadge(false);
    scheduleAutoPreview(300, false);
  }

  function setActiveKind(kind) {
    activeKind = kind;
    document.querySelectorAll("[data-card-kind]").forEach(function (btn) {
      btn.classList.toggle("active", btn.getAttribute("data-card-kind") === kind);
    });
    var newsBox = $("studio-news-fetch");
    if (newsBox) {
      newsBox.style.display = kind === "news_brief" ? "" : "none";
    }
    ensureExtraStudioControls();
    var example = getCardExample(kind);
    buildFields(kind, example || null);
    loadCardSchema(kind);
    if (example) {
      setPreviewBadge(true);
      setPreviewStatus("Carregando preview com dados de exemplo...", false);
      requestPreview({ useExample: true, silent: true });
    } else {
      setPreviewBadge(false);
      setPreviewStatus("", false);
      if (catalog) {
        requestPreview({ useExample: false, silent: true });
      }
    }
  }

  function buildTypeGrid() {
    var grid = $("studio-card-types");
    if (!grid) { return; }
    grid.replaceChildren();
    var cards = catalog && catalog.cards ? catalog.cards : FALLBACK_KINDS.map(function (p) {
      return { kind: p[0], label: p[1], description: "" };
    });
    cards.forEach(function (card) {
      var btn = el("button", "card-type-btn");
      btn.type = "button";
      btn.setAttribute("data-card-kind", card.kind);
      var tooltip = card.description || ("Cria card do tipo " + String(card.label || card.kind));
      btn.setAttribute("data-tooltip", tooltip);
      ensureButtonIcon(btn, KIND_ICONS[card.kind] || "template", 15);
      btn.appendChild(document.createTextNode(String(card.label || card.kind)));
      btn.addEventListener("click", function () { setActiveKind(card.kind); });
      grid.appendChild(btn);
    });
  }

  function fillPresetSelect(selected) {
    var select = $("studio-preset");
    if (!select) { return; }
    select.replaceChildren();
    var empty = document.createElement("option");
    empty.value = "";
    empty.textContent = "(nenhum preset)";
    select.appendChild(empty);
    var presets = catalog && catalog.style_presets ? catalog.style_presets : {};
    Object.keys(presets).sort().forEach(function (name) {
      var option = document.createElement("option");
      option.value = name;
      option.textContent = name;
      select.appendChild(option);
    });
    if (selected) { select.value = selected; }
  }

  function buildSwatches() {
    var box = $("studio-accent-swatches");
    if (!box) { return; }
    box.replaceChildren();
    SWATCH_COLORS.forEach(function (color) {
      var btn = el("button", "color-swatch");
      btn.type = "button";
      btn.style.background = color;
      btn.setAttribute("data-tooltip", color);
      btn.setAttribute("aria-label", "Cor " + color);
      btn.addEventListener("click", function () {
        var input = $("studio-accent-color");
        if (input) { input.value = color; }
      });
      box.appendChild(btn);
    });
  }

  function updatePreviewFrame() {
    var stage = $("studio-preview-stage");
    var aspect = $("studio-aspect");
    var alpha = $("studio-gen-alpha");
    if (stage && aspect) {
      stage.style.aspectRatio = ASPECT_RADII[aspect.value] || "16 / 9";
      stage.classList.toggle("checker", Boolean(alpha && alpha.checked));
    }
    var slider = $("studio-sample-t");
    var label = $("studio-sample-t-label");
    if (slider && label) {
      label.textContent = "Quadro do preview: " + slider.value + "%";
    }
  }

  function fillFromExample(kind) {
    var card = catalog && catalog.cards
      ? catalog.cards.filter(function (c) { return c.kind === kind; })[0]
      : null;
    var example = card ? card.example : null;
    if (!example) {
      toast("Sem exemplo disponível para este card.", "warn");
      return;
    }
    buildFields(kind, example);
    if (example.style) { applyStyleToControls(example.style); }
    loadCardSchema(kind);
    setPreviewBadge(false);
    setPreviewStatus("Preview com os dados do exemplo carregados.", false);
    requestPreview({ useExample: false, silent: true });
  }

  async function refreshCatalog() {
    var response = await apiFetch("/api/cards/catalog");
    catalog = await response.json();
    fillPresetSelect($("studio-preset") ? $("studio-preset").value : "");
  }

  async function init() {
    if (initPromise) { return initPromise; }
    initPromise = (async function () {
      buildSwatches();
      buildTypeGrid();
      buildFields(activeKind, null);
      updatePreviewFrame();
      setActiveKind(activeKind);
      try {
        await refreshCatalog();
        buildTypeGrid();
        var activeBtn = document.querySelector('[data-card-kind="' + activeKind + '"]');
        if (activeBtn) { activeBtn.classList.add("active"); }
        if (!hasAnyFieldValue()) { setActiveKind(activeKind); }
        if (UI.loadWallpapers) {
          try { await UI.loadWallpapers(); } catch (wallpaperError) {}
        }
      } catch (e) {
        toast("Falha ao carregar o catálogo de cards: " + e.message, "error");
      }
    })();
    return initPromise;
  }

  function parseExtraTags(text) {
    var raw = String(text || "").trim();
    if (!raw) { return []; }
    var pieces;
    if (raw.indexOf(",") !== -1) {
      pieces = raw.split(",");
    } else if (UI.parseTags) {
      var tokens = UI.parseTags(raw);
      var allPrefixed = tokens.length > 0 && tokens.every(function (token) {
        return token.indexOf(":") !== -1;
      });
      pieces = allPrefixed ? tokens : [raw];
    } else {
      pieces = raw.split(/[\s,]+/);
    }
    var normalizedTags = [];
    pieces.forEach(function (piece) {
      var value = String(piece || "").trim();
      if (!value) { return; }
      var normalized = typeof UI.coerceTag === "function" ? UI.coerceTag(value) : value;
      if (normalized && normalizedTags.indexOf(normalized) === -1) {
        normalizedTags.push(normalized);
      }
    });
    return normalizedTags;
  }

  function generateCardVariants(button) {
    withLoading(button, async function () {
      var report = $("studio-report");
      try {
        var tags = parseExtraTags(
          $("studio-gen-tags") ? $("studio-gen-tags").value : ""
        );
        var aspectSelect = $("studio-aspect");
        var response = await apiFetch("/api/cards/generate-variants", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            kind: activeKind,
            payload: collectPayload(),
            count: 3,
            randomize: true,
            style_presets: [],
            extra_tags: tags,
            duration_sec: Number(
              $("studio-gen-duration") ? $("studio-gen-duration").value || 5 : 5
            ),
            fps: Number($("studio-gen-fps") ? $("studio-gen-fps").value || 30 : 30),
            aspect_preset: aspectSelect
              ? aspectSelect.value
              : "landscape_16_9",
            auto_approve: Boolean(
              $("studio-auto-approve") && $("studio-auto-approve").checked
            )
          })
        });
        var records = await response.json();
        var list = Array.isArray(records) ? records : [];
        var ids = list.map(function (record) {
          return "#" + String(record && record.id != null ? record.id : "?");
        });
        if (report) {
          report.textContent =
            "Variações geradas (" + list.length + "): " + ids.join(", ");
        }
        toast(list.length + " variação(ões) de card geradas.", "success");
        if (UI.refreshBadges) { await UI.refreshBadges(); }
        if (
          window.__BrollApp
          && typeof window.__BrollApp.loadQueue === "function"
        ) {
          await window.__BrollApp.loadQueue().catch(function () {});
        }
      } catch (error) {
        var message = error && error.message ? error.message : String(error);
        if (report) { report.textContent = "Erro ao gerar variações: " + message; }
        toast(message, "error");
      }
    });
  }

  function bindStudio() {
    ensureExtraStudioControls();
    var studioPanel = $("subtab-studio");
    if (studioPanel) {
      studioPanel.addEventListener("input", handleStudioControlEvent);
      studioPanel.addEventListener("change", handleStudioControlEvent);
    }
    var presetSelect = $("studio-preset");
    if (presetSelect) {
      presetSelect.addEventListener("change", function () {
        var style = catalog && catalog.style_presets
          ? catalog.style_presets[presetSelect.value]
          : null;
        if (style) { applyStyleToControls(style); }
      });
    }
    var saveBtn = $("studio-save-preset-btn");
    if (saveBtn) {
      saveBtn.addEventListener("click", function () {
        UI.withLoading(saveBtn, async function () {
          var nameInput = $("studio-preset-name");
          var name = nameInput ? nameInput.value.trim() : "";
          if (!name) {
            toast("Informe um nome para o preset (ex.: meu-estilo).", "warn");
            return;
          }
          var response = await apiFetch("/api/cards/presets", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name: name, style: collectStyle() })
          });
          var record = await response.json();
          await refreshCatalog();
          fillPresetSelect(record.name);
          toast("Preset salvo: " + record.name, "success");
        }).catch(function (e) { toast(e.message, "error"); });
      });
    }
    var deleteBtn = $("studio-delete-preset-btn");
    if (deleteBtn) {
      deleteBtn.addEventListener("click", function () {
        UI.withLoading(deleteBtn, async function () {
          var name = presetSelect ? presetSelect.value : "";
          if (!name) {
            toast("Selecione um preset salvo para excluir.", "warn");
            return;
          }
          await apiFetch("/api/cards/presets/" + encodeURIComponent(name), { method: "DELETE" });
          await refreshCatalog();
          fillPresetSelect("");
          toast("Preset excluído: " + name, "success");
        }).catch(function (e) { toast(e.message, "error"); });
      });
    }
    var loadBtn = $("studio-load-example-btn");
    if (loadBtn) {
      loadBtn.addEventListener("click", function () { fillFromExample(activeKind); });
    }
    var aspectSelect = $("studio-aspect");
    if (aspectSelect) {
      aspectSelect.addEventListener("change", updatePreviewFrame);
    }
    var alphaCheck = $("studio-gen-alpha");
    if (alphaCheck) {
      alphaCheck.addEventListener("change", updatePreviewFrame);
    }
    var slider = $("studio-sample-t");
    if (slider) {
      slider.addEventListener("input", updatePreviewFrame);
    }
    var previewBtn = $("studio-preview-btn");
    if (previewBtn) {
      previewBtn.addEventListener("click", function () {
        UI.withLoading(previewBtn, async function () {
          var useExample = !hasAnyFieldValue() && Boolean(getCardExample(activeKind));
          if (useExample) { setPreviewBadge(true); }
          await requestPreview({ manual: true, useExample: useExample });
        });
      });
    }
    var generateBtn = $("studio-generate-btn");
    if (generateBtn) {
      generateBtn.addEventListener("click", function () {
        UI.withLoading(generateBtn, async function () {
          var tags = parseExtraTags($("studio-gen-tags") ? $("studio-gen-tags").value : "");
          var response = await apiFetch("/api/cards/generate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              kind: activeKind,
              payload: collectPayload(),
              extra_tags: tags,
              duration_sec: Number($("studio-gen-duration").value || 5),
              fps: Number($("studio-gen-fps").value || 30),
              aspect_preset: aspectSelect ? aspectSelect.value : "landscape_16_9",
              auto_approve: Boolean($("studio-auto-approve") && $("studio-auto-approve").checked)
            })
          });
          var record = await response.json();
          var report = $("studio-report");
          if (report) {
            report.textContent = "B-roll criado: " + (record.title || record.file_path || "");
          }
          toast("B-roll gerado para o Inbox/Collection.", "success");
          if (UI.refreshBadges) { await UI.refreshBadges(); }
          if (
            window.__BrollApp &&
            typeof window.__BrollApp.loadQueue === "function"
          ) {
            await window.__BrollApp.loadQueue();
          }
        }).catch(function (e) { toast(e.message, "error"); });
      });
    }
    var extractNewsBtn = $("studio-extract-news-btn");
    if (extractNewsBtn) {
      extractNewsBtn.addEventListener("click", function () {
        var urlInput = $("studio-news-url");
        var url = urlInput ? urlInput.value.trim() : "";
        var statusEl = $("studio-news-status");
        if (!url) {
          toast("Informe a URL da notícia.", "warn");
          return;
        }
        UI.withLoading(extractNewsBtn, async function () {
          try {
            var response = await apiFetch("/api/cards/extract-news-meta", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ url: url })
            });
            var meta = await response.json();
            var filled = {
              source_name: meta.source_name || meta.domain || "",
              headline: meta.headline || "",
              category: meta.category || "",
              published_at: meta.published_at || "",
              summary: meta.summary || "",
              key_points: Array.isArray(meta.key_points) ? meta.key_points : [],
              source_domain: meta.domain || "",
              image_data_uri: meta.image_url || "",
              highlight_phrase: ""
            };
            buildFields("news_brief", filled);
            if (statusEl) {
              statusEl.textContent =
                "Dados carregados de " + (meta.domain || meta.source_name || url) + ".";
            }
            toast("Metadados da notícia carregados.", "success");
          } catch (e) {
            if (statusEl) { statusEl.textContent = e.message; }
            toast(e.message, "error");
          }
        });
      });
    }

    var wallpaperUploadBtn = $("studio-wallpaper-upload-btn");
    if (wallpaperUploadBtn) {
      wallpaperUploadBtn.addEventListener("click", function () {
        var fileInput = $("studio-wallpaper-file");
        var file = fileInput && fileInput.files && fileInput.files[0];
        if (!file) {
          toast("Selecione uma imagem de wallpaper.", "warn");
          return;
        }
        UI.withLoading(wallpaperUploadBtn, async function () {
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
            var modeSelect = $("studio-wallpaper-mode");
            if (modeSelect) { modeSelect.value = "image"; }
            var imageSelect = $("studio-wallpaper-image");
            if (imageSelect) { imageSelect.value = saved.name; }
            toast("Wallpaper salvo: " + saved.name, "success");
          } catch (e) {
            toast(e.message, "error");
          }
        });
      });
    }

    var studioBtn = document.querySelector('[data-subtab="studio"]');
    if (studioBtn) {
      studioBtn.addEventListener("click", function () { init(); });
    }
  }

  bindStudio();

  window.CardStudio = {
    activate: init,
    openKind: function (kind) {
      init().then(function () { setActiveKind(kind); });
    },
    setActiveKind: setActiveKind,
    collectPayload: collectPayload,
    collectStyle: collectStyle,
    requestPreview: requestPreview,
    randomizeStyle: randomizeStyleControls
  };
})();
