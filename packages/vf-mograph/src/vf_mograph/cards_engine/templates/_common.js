/* Runtime compartilhado dos templates de vídeo do broll-factory.
   100% offline: sem CDN, sem fontes externas, sem innerHTML com input. */
(function () {
  "use strict";

  function clamp01(value) {
    if (!isFinite(value)) { return 0; }
    return Math.min(1, Math.max(0, value));
  }

  function easeOutBack(x) {
    x = clamp01(x);
    var c1 = 1.70158;
    var c3 = c1 + 1;
    var shifted = x - 1;
    return 1 + c3 * shifted * shifted * shifted + c1 * shifted * shifted;
  }

  function easeInOut(x) {
    x = clamp01(x);
    return x < 0.5 ? 2 * x * x : 1 - Math.pow(-2 * x + 2, 2) / 2;
  }

  function applyEasing(name, x) {
    x = clamp01(Number(x));
    var curve = typeof name === "string" ? name : "linear";
    if (curve === "slow_fast_slow") {
      return x < 0.5 ? 8 * Math.pow(x, 4) : 1 - Math.pow(-2 * x + 2, 4) / 2;
    }
    if (curve === "ease_in_out_cubic") {
      return x < 0.5 ? 4 * Math.pow(x, 3) : 1 - Math.pow(-2 * x + 2, 3) / 2;
    }
    if (curve === "ease_in_out_quint") {
      return x < 0.5 ? 16 * Math.pow(x, 5) : 1 - Math.pow(-2 * x + 2, 5) / 2;
    }
    if (curve === "ease_in_out_sine") {
      return -(Math.cos(Math.PI * x) - 1) / 2;
    }
    if (curve === "ease_in_cubic") {
      return Math.pow(x, 3);
    }
    if (curve === "ease_out_cubic") {
      return 1 - Math.pow(1 - x, 3);
    }
    if (curve === "ease_out_expo") {
      return x === 1 ? 1 : 1 - Math.pow(2, -10 * x);
    }
    if (curve === "ease_out_back") {
      return easeOutBack(x);
    }
    if (curve === "spring_soft") {
      return (x === 0 || x === 1)
        ? x
        : 1 - Math.exp(-6 * x) * Math.cos(Math.PI * 2.5 * x);
    }
    return x;
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (typeof text === "string" && text.length > 0) { node.textContent = text; }
    return node;
  }

  function waitForImages(root) {
    var images = Array.prototype.slice.call(root.querySelectorAll("img"));
    return Promise.all(images.map(function (img) {
      if (img.complete && img.naturalWidth > 0) { return Promise.resolve(); }
      return new Promise(function (resolve) {
        img.addEventListener("load", resolve, { once: true });
        img.addEventListener("error", resolve, { once: true });
      });
    }));
  }

  function appendHighlighted(container, text, phrase) {
    var safeText = typeof text === "string" ? text : "";
    var safePhrase = typeof phrase === "string" ? phrase : "";
    var index = safePhrase ? safeText.indexOf(safePhrase) : -1;
    if (index < 0) {
      container.appendChild(document.createTextNode(safeText));
      return null;
    }
    if (index > 0) {
      container.appendChild(document.createTextNode(safeText.slice(0, index)));
    }
    var mark = el("mark", "highlight", safePhrase);
    container.appendChild(mark);
    var rest = safeText.slice(index + safePhrase.length);
    if (rest.length > 0) {
      container.appendChild(document.createTextNode(rest));
    }
    return mark;
  }

  function resolveCameraPreset(value, allowed, fallback) {
    return allowed.indexOf(value) >= 0 ? value : fallback;
  }

  function applyCardMotion(cardEl, markEl, cameraPreset, frameIndex, totalFrames) {
    if (!cardEl) { return true; }
    var t = clamp01(Number(frameIndex) / Math.max(1, Number(totalFrames) - 1));
    var entry = easeOutBack(t / 0.15);
    var zoomProgress = easeInOut(clamp01((t - 0.15) / 0.85));
    var presetScale = 1.0;
    var presetX = 0;
    if (cameraPreset === "zoom_in") {
      presetScale = 1.0 + 0.04 * zoomProgress;
    } else if (cameraPreset === "zoom_out") {
      presetScale = 1.06 - 0.06 * zoomProgress;
    } else if (cameraPreset === "pan_left") {
      presetScale = 1.04;
      presetX = (0.5 - zoomProgress) * 96;
    } else if (cameraPreset === "pan_right") {
      presetScale = 1.04;
      presetX = (zoomProgress - 0.5) * 96;
    }
    var scale = entry * presetScale;
    var translateY = (1 - clamp01(entry)) * 26;
    cardEl.style.opacity = String(clamp01(t / 0.1) * (t === 0 ? 0.25 : 1));
    cardEl.style.transform =
      "translate(" + presetX.toFixed(3) + "px, " + translateY.toFixed(3) + "px)" +
      " scale(" + scale.toFixed(5) + ")";
    if (markEl) {
      var highlightProgress = clamp01((t - 0.25) / 0.5);
      markEl.style.backgroundSize = (highlightProgress * 100).toFixed(2) + "% 100%";
    }
    return true;
  }

  var CARD_THEMES = {
    dark: { bg: "#15202b", fg: "#e7e9ea", muted: "#8b98a5", border: "rgba(255,255,255,0.12)" },
    light: { bg: "#ffffff", fg: "#0f1419", muted: "#536471", border: "rgba(15,23,42,0.14)" },
    midnight: { bg: "#0b1220", fg: "#e6edf3", muted: "#7d8590", border: "rgba(56,189,248,0.35)" },
    slate: { bg: "#1e293b", fg: "#f1f5f9", muted: "#94a3b8", border: "rgba(148,163,184,0.30)" },
    paper: { bg: "#faf7f0", fg: "#1c1917", muted: "#78716c", border: "rgba(28,25,23,0.15)" },
    neon: { bg: "#0a0618", fg: "#f5f3ff", muted: "#a78bfa", border: "rgba(168,85,247,0.50)" },
    glass: { bg: "rgba(255,255,255,0.08)", fg: "#ffffff", muted: "rgba(255,255,255,0.65)", border: "rgba(255,255,255,0.25)" }
  };

  var CARD_FONTS = {
    sans: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
    serif: 'Georgia, "Times New Roman", Times, serif',
    mono: 'ui-monospace, "Cascadia Code", Consolas, monospace',
    editorial: 'Georgia, "Times New Roman", Times, serif'
  };

  var CARD_RADII = { sharp: "6px", rounded: "24px", pill: "999px" };

  var CARD_BG_STYLES = ["radial", "mesh", "grid", "dots", "solid", "transparent"];

  var WALLPAPER_PRESET_CSS = {
    studio_dark: "linear-gradient(135deg, #0b1220 0%, #1e293b 100%)",
    midnight_mesh: "radial-gradient(circle at 25% 20%, #312e81 0%, #0f172a 60%, #05080f 100%)",
    ocean_deep: "linear-gradient(135deg, #0c4a6e 0%, #082f49 100%)",
    sunset_warm: "linear-gradient(135deg, #7c2d12 0%, #f59e0b 100%)",
    emerald_dark: "linear-gradient(135deg, #064e3b 0%, #022c22 100%)",
    slate_grid: "linear-gradient(135deg, #1e293b 0%, #0f172a 100%)",
    paper_clean: "linear-gradient(135deg, #f8fafc 0%, #e2e8f0 100%)",
    cyber_purple: "linear-gradient(135deg, #312e81 0%, #7e22ce 100%)",
    minimal_black: "linear-gradient(135deg, #000000 0%, #111111 100%)",
    minimal_white: "linear-gradient(135deg, #ffffff 0%, #f1f5f9 100%)"
  };

  function applyWallpaper(stageEl, wallpaperObj) {
    if (!stageEl || !wallpaperObj || typeof wallpaperObj !== "object") {
      return stageEl;
    }
    var mode = typeof wallpaperObj.mode === "string" ? wallpaperObj.mode : "preset";
    if (mode === "transparent") {
      stageEl.style.background = "transparent";
      stageEl.style.backgroundImage = "";
      return stageEl;
    }
    var dim = Number(wallpaperObj.dim_opacity);
    if (!isFinite(dim)) { dim = 0; }
    dim = Math.max(0, Math.min(0.85, dim));
    var dimLayer = dim > 0
      ? "linear-gradient(rgba(0,0,0," + dim + "), rgba(0,0,0," + dim + ")), "
      : "";
    if (mode === "solid") {
      stageEl.style.background = dimLayer + validHexColor(wallpaperObj.color_a);
      return stageEl;
    }
    if (mode === "gradient") {
      var angle = Number(wallpaperObj.angle_deg);
      if (!isFinite(angle)) { angle = 135; }
      stageEl.style.background = dimLayer + "linear-gradient(" + angle + "deg, " +
        validHexColor(wallpaperObj.color_a) + ", " +
        validHexColor(wallpaperObj.color_b) + ")";
      return stageEl;
    }
    if (mode === "image") {
      var uri = typeof wallpaperObj.image_data_uri === "string"
        ? wallpaperObj.image_data_uri
        : "";
      if (uri) {
        var scale = Number(wallpaperObj.scale);
        if (!isFinite(scale) || scale < 1) { scale = 1; }
        stageEl.style.background = "";
        stageEl.style.backgroundImage = dimLayer + 'url("' +
          uri.replace(/"/g, '\\"') + '")';
        stageEl.style.backgroundSize = scale > 1
          ? (scale * 100).toFixed(1) + "% auto"
          : "cover";
        stageEl.style.backgroundPosition = "center";
        stageEl.style.backgroundRepeat = "no-repeat";
      } else {
        stageEl.style.background = dimLayer + "#0b1220";
      }
      return stageEl;
    }
    var presetKey = typeof wallpaperObj.preset === "string"
      ? wallpaperObj.preset
      : "studio_dark";
    var css = WALLPAPER_PRESET_CSS[presetKey] || WALLPAPER_PRESET_CSS.studio_dark;
    stageEl.style.background = dimLayer + css;
    return stageEl;
  }

  function validHexColor(value) {
    return typeof value === "string" && /^#[0-9a-fA-F]{6}$/.test(value)
      ? value.toLowerCase()
      : "#1d9bf0";
  }

  function hexToRgba(hex, alpha) {
    var valid = validHexColor(hex);
    var r = parseInt(valid.slice(1, 3), 16);
    var g = parseInt(valid.slice(3, 5), 16);
    var b = parseInt(valid.slice(5, 7), 16);
    return "rgba(" + r + "," + g + "," + b + "," + alpha + ")";
  }

  function cardShadowFor(styleObj, accent) {
    var intensity = styleObj ? styleObj.shadow_intensity : null;
    if (intensity === "none") { return "none"; }
    if (intensity === "soft") { return "0 10px 30px rgba(0,0,0,0.25)"; }
    if (intensity === "glow") {
      return "0 0 42px " + hexToRgba(accent, 0.55) + ", 0 18px 50px rgba(0,0,0,0.45)";
    }
    return "0 30px 80px rgba(0,0,0,0.55), 0 4px 18px rgba(0,0,0,0.35)";
  }

  function ensureCardStyleSheet() {
    if (document.getElementById("broll-card-style")) { return; }
    var css = [
      ".broll-kicker{display:inline-block;background:var(--accent,#1d9bf0);color:#fff;",
      "font-size:15px;font-weight:700;letter-spacing:.16em;text-transform:uppercase;",
      "padding:7px 14px;border-radius:999px;margin-bottom:22px}",
      ".broll-watermark{position:absolute;right:20px;bottom:16px;font-size:15px;",
      "letter-spacing:.18em;text-transform:uppercase;color:var(--card-muted,#8b98a5);",
      "opacity:.6;pointer-events:none}",
      "body.bg-mesh{background-image:radial-gradient(600px 400px at 20% 15%, rgba(255,255,255,0.14), transparent 60%),radial-gradient(700px 500px at 85% 80%, rgba(255,255,255,0.08), transparent 60%)}",
      "body.bg-grid{background-image:linear-gradient(rgba(255,255,255,0.07) 1px, transparent 1px),linear-gradient(90deg, rgba(255,255,255,0.07) 1px, transparent 1px);background-size:44px 44px}",
      "body.bg-dots{background-image:radial-gradient(rgba(255,255,255,0.16) 2px, transparent 2.5px);background-size:26px 26px}",
      "body.bg-solid{background-image:none}",
      "body.bg-radial{background-image:none}"
    ].join("\n");
    var styleEl = el("style", null, css);
    styleEl.id = "broll-card-style";
    document.head.appendChild(styleEl);
  }

  function appendBadgeAndWatermark(cardEl, styleObj) {
    if (!cardEl || !styleObj) { return; }
    var badge = typeof styleObj.badge_label === "string" ? styleObj.badge_label.trim() : "";
    if (badge && !cardEl.querySelector(".broll-kicker")) {
      var pill = el("div", "broll-kicker", badge);
      cardEl.insertBefore(pill, cardEl.firstChild);
    }
    var watermark = typeof styleObj.watermark_text === "string"
      ? styleObj.watermark_text.trim()
      : "";
    if (watermark) {
      var stage = document.getElementById("stage") || cardEl.parentElement;
      if (stage) {
        stage.style.position = stage.style.position || "relative";
        if (!stage.querySelector(".broll-watermark")) {
          stage.appendChild(el("div", "broll-watermark", watermark));
        }
      }
    }
  }

  function applyCardStyle(cardEl, styleObj, payload) {
    if (!cardEl) { return cardEl; }
    ensureCardStyleSheet();
    var style = (styleObj && typeof styleObj === "object") ? styleObj : {};
    var legacyTheme = payload && payload.theme === "light" ? "light" : "dark";
    var themeName = CARD_THEMES[style.theme] ? style.theme : legacyTheme;
    var theme = CARD_THEMES[themeName];
    var accent = validHexColor(style.accent_color);
    var bgStyle = CARD_BG_STYLES.indexOf(style.background_style) >= 0
      ? style.background_style
      : "radial";
    var font = CARD_FONTS[style.font_family] || CARD_FONTS.sans;
    var radius = CARD_RADII[style.corner_radius] || CARD_RADII.rounded;
    var shadow = cardShadowFor(style, accent);
    var bg = bgStyle === "transparent" ? "transparent" : theme.bg;
    var border = style.border_glow === true ? accent : theme.border;
    var variables = {
      "--accent": accent,
      "--card-bg": bg,
      "--card-fg": theme.fg,
      "--card-muted": theme.muted,
      "--card-border": border,
      "--card-radius": radius,
      "--card-shadow": shadow,
      "--card-font": font
    };
    var root = document.documentElement;
    Object.keys(variables).forEach(function (key) {
      root.style.setProperty(key, variables[key]);
      cardEl.style.setProperty(key, variables[key]);
    });
    cardEl.style.background = bg;
    cardEl.style.color = theme.fg;
    cardEl.style.borderRadius = radius;
    cardEl.style.boxShadow = shadow;
    cardEl.style.fontFamily = font;
    if (border) { cardEl.style.border = "1px solid " + border; }
    cardEl.classList.add("bg-" + bgStyle);
    if (style.alpha === true || (payload && payload.alpha === true)) {
      cardEl.classList.add("alpha");
    }
    document.body.classList.add("bg-" + bgStyle);
    appendBadgeAndWatermark(cardEl, style);
    return cardEl;
  }

  function cameraPresetToMotion(preset) {
    var mapping = {
      zoom_in: "zoom_in",
      zoom_out: "zoom_out",
      pan_left: "pan_left",
      pan_right: "pan_right",
      center: "center"
    };
    return mapping[preset] || "zoom_in";
  }

  function applyCardMotionV2(cardEl, markEl, styleObj, frameIndex, totalFrames) {
    if (!cardEl) { return true; }
    var style = (styleObj && typeof styleObj === "object") ? styleObj : {};
    var t = clamp01(Number(frameIndex) / Math.max(1, Number(totalFrames) - 1));
    var accent = validHexColor(style.accent_color);
    var entryEasing = typeof style.entry_easing === "string"
      ? style.entry_easing
      : "ease_out_back";
    var motionEasing = typeof style.motion_easing === "string"
      ? style.motion_easing
      : "ease_in_out_sine";
    var exitEasing = typeof style.exit_easing === "string"
      ? style.exit_easing
      : "ease_in_cubic";
    var intensity = Number(style.motion_intensity);
    if (!isFinite(intensity)) { intensity = 1; }
    intensity = Math.max(0, Math.min(2, intensity));

    // Entrada (0.00 → 0.16)
    var entryName = typeof style.entry_effect === "string" ? style.entry_effect : "pop_back";
    var ep = clamp01(t / 0.16);
    var ee = applyEasing(entryEasing, ep);
    var scale = 1;
    var tx = 0;
    var ty = 0;
    var rotateX = 0;
    var rotateY = 0;
    var opacity = clamp01(ep);
    var blur = 0;
    var clipX = null;
    if (entryName === "pop_back") {
      scale = applyEasing(entryEasing, ep);
    } else if (entryName === "slide_up") {
      ty = (1 - ee) * 56;
    } else if (entryName === "slide_left") {
      tx = (1 - ee) * 64;
    } else if (entryName === "slide_right") {
      tx = -(1 - ee) * 64;
    } else if (entryName === "fade_scale") {
      scale = 0.92 + 0.08 * ee;
    } else if (entryName === "flip_in") {
      rotateX = (1 - ee) * 70;
    } else if (entryName === "blur_reveal") {
      blur = Math.max(0, 1 - ee) * 14;
      scale = 0.98 + 0.02 * ee;
    } else if (entryName === "typewriter") {
      clipX = Math.max(0, 1 - ee) * 100;
    } else if (entryName === "none") {
      opacity = 1;
    }

    // Movimento (0.16 → 0.88)
    var motionName = typeof style.motion_effect === "string"
      ? style.motion_effect
      : "gentle_float";
    var mp = clamp01((t - 0.16) / 0.72);
    var me = applyEasing(motionEasing, mp);
    if (motionName === "gentle_float") {
      ty += Math.sin(mp * Math.PI * 2) * 8 * intensity;
    } else if (motionName === "zoom_in") {
      scale *= 1.0 + 0.05 * me * intensity;
    } else if (motionName === "zoom_out") {
      scale *= 1.0 + 0.06 * (1 - me) * intensity;
    } else if (motionName === "pan_left") {
      scale *= 1.0 + 0.04 * intensity;
      tx += (0.5 - me) * 96 * intensity;
    } else if (motionName === "pan_right") {
      scale *= 1.0 + 0.04 * intensity;
      tx += (me - 0.5) * 96 * intensity;
    } else if (motionName === "tilt_3d") {
      rotateX += (4 - 8 * me) * intensity;
      rotateY += (-6 + 12 * me) * intensity;
    } else if (motionName === "breathe") {
      scale *= 1.0 + 0.02 * Math.sin(mp * Math.PI * 2) * intensity;
    } else if (motionName === "ken_burns_subtle") {
      scale *= 1.0 + 0.03 * me * intensity;
      ty += -10 * me * intensity;
    }

    // Saída (0.88 → 1.00)
    var exitName = typeof style.exit_effect === "string" ? style.exit_effect : "none";
    var xp = clamp01((t - 0.88) / 0.12);
    var xe = applyEasing(exitEasing, xp);
    if (exitName === "fade_out") {
      opacity *= 1 - xe;
    } else if (exitName === "slide_down") {
      ty += xe * 56 * intensity;
      opacity *= 1 - xe * 0.5;
    } else if (exitName === "zoom_out") {
      scale *= 1 - 0.08 * xe * intensity;
      opacity *= 1 - xe;
    }

    var transformParts = [];
    if (rotateX !== 0 || rotateY !== 0) {
      transformParts.push("perspective(900px)");
    }
    transformParts.push(
      "translate(" + tx.toFixed(3) + "px, " + ty.toFixed(3) + "px)"
    );
    if (rotateX !== 0) { transformParts.push("rotateX(" + rotateX.toFixed(3) + "deg)"); }
    if (rotateY !== 0) { transformParts.push("rotateY(" + rotateY.toFixed(3) + "deg)"); }
    transformParts.push("scale(" + scale.toFixed(5) + ")");
    cardEl.style.transform = transformParts.join(" ");
    cardEl.style.opacity = String(clamp01(opacity));
    cardEl.style.filter = blur > 0.05 ? "blur(" + blur.toFixed(2) + "px)" : "";
    cardEl.style.clipPath = clipX !== null
      ? "inset(0 " + clipX.toFixed(2) + "% 0 0)"
      : "";

    if (markEl) {
      var hp = clamp01((t - 0.25) / 0.5);
      var highlight = typeof style.highlight_style === "string"
        ? style.highlight_style
        : "marker";
      if (highlight === "underline") {
        markEl.style.backgroundImage =
          "linear-gradient(90deg, " + accent + ", " + accent + ")";
        markEl.style.backgroundPosition = "0 100%";
        markEl.style.backgroundRepeat = "no-repeat";
        markEl.style.backgroundSize = (hp * 100).toFixed(2) + "% 3px";
        markEl.style.boxShadow = "";
      } else if (highlight === "box") {
        markEl.style.backgroundImage =
          "linear-gradient(90deg, " + hexToRgba(accent, 0.35) + ", " + hexToRgba(accent, 0.35) + ")";
        markEl.style.backgroundRepeat = "no-repeat";
        markEl.style.backgroundSize = (hp * 100).toFixed(2) + "% 100%";
        markEl.style.boxShadow = "";
      } else if (highlight === "glow") {
        markEl.style.backgroundSize = (hp * 100).toFixed(2) + "% 100%";
        markEl.style.boxShadow = hp > 0 ? "0 0 18px " + hexToRgba(accent, 0.8) : "";
      } else {
        markEl.style.backgroundSize = (hp * 100).toFixed(2) + "% 100%";
        markEl.style.boxShadow = "";
      }
    }
    return true;
  }

  window.__BrollCommon = {
    clamp01: clamp01,
    easeOutBack: easeOutBack,
    easeInOut: easeInOut,
    applyEasing: applyEasing,
    applyWallpaper: applyWallpaper,
    el: el,
    waitForImages: waitForImages,
    appendHighlighted: appendHighlighted,
    resolveCameraPreset: resolveCameraPreset,
    applyCardMotion: applyCardMotion,
    applyCardStyle: applyCardStyle,
    applyCardMotionV2: applyCardMotionV2,
    appendBadgeAndWatermark: appendBadgeAndWatermark,
    cameraPresetToMotion: cameraPresetToMotion
  };
})();
