/* broll-factory UI icons v0.13 — biblioteca SVG inline 100% offline.
   Todos os nós são criados via createElementNS (nenhum HTML dinâmico). */
(function () {
  "use strict";

  var SVG_NS = "http://www.w3.org/2000/svg";

  var ICONS = {
    curadoria: [
      ["path", { d: "M4 7h16" }],
      ["path", { d: "M6 7v12a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1V7" }],
      ["path", { d: "M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" }],
      ["path", { d: "M9 12l2 2 4-4" }]
    ],
    collection: [
      ["rect", { x: 3, y: 4, width: 7, height: 7, rx: 1 }],
      ["rect", { x: 14, y: 4, width: 7, height: 7, rx: 1 }],
      ["rect", { x: 3, y: 14, width: 7, height: 7, rx: 1 }],
      ["rect", { x: 14, y: 14, width: 7, height: 7, rx: 1 }]
    ],
    ingest: [
      ["path", { d: "M12 3v12" }],
      ["path", { d: "M7 10l5 5 5-5" }],
      ["path", { d: "M4 20h16" }]
    ],
    entities: [
      ["circle", { cx: 12, cy: 12, r: 9 }],
      ["path", { d: "M10 8.5l6 3.5-6 3.5z" }]
    ],
    script: [
      ["path", { d: "M6 3h9l3 3v15H6z" }],
      ["path", { d: "M9 9h6" }],
      ["path", { d: "M9 13h6" }],
      ["path", { d: "M9 17h4" }]
    ],
    preferences: [
      ["circle", { cx: 12, cy: 12, r: 3 }],
      ["path", { d: "M12 2v3" }],
      ["path", { d: "M12 19v3" }],
      ["path", { d: "M4.9 4.9l2.1 2.1" }],
      ["path", { d: "M17 17l2.1 2.1" }],
      ["path", { d: "M2 12h3" }],
      ["path", { d: "M19 12h3" }],
      ["path", { d: "M4.9 19.1L7 17" }],
      ["path", { d: "M17 7l2.1-2.1" }]
    ],
    system: [
      ["path", { d: "M4 12h4l2.5 6 3-12 2.5 6h4" }]
    ],
    video: [
      ["rect", { x: 3, y: 5, width: 18, height: 14, rx: 2 }],
      ["path", { d: "M10 9l5 3-5 3z", fill: "currentColor", stroke: "none" }]
    ],
    image: [
      ["rect", { x: 3, y: 4, width: 18, height: 16, rx: 2 }],
      ["circle", { cx: 8.5, cy: 9.5, r: 1.5 }],
      ["path", { d: "M4 18l5-5 3 3 2-2 6 5" }]
    ],
    sfx: [
      ["path", { d: "M4 9h4l5-4v14l-5-4H4z" }],
      ["path", { d: "M16 9a4 4 0 0 1 0 6" }],
      ["path", { d: "M18.5 6.5a8 8 0 0 1 0 11" }]
    ],
    music: [
      ["path", { d: "M9 18V6l10-2v12" }],
      ["circle", { cx: 6.5, cy: 18, r: 2.5 }],
      ["circle", { cx: 16.5, cy: 16, r: 2.5 }]
    ],
    template: [
      ["rect", { x: 3, y: 4, width: 18, height: 16, rx: 2 }],
      ["path", { d: "M3 9h18" }],
      ["path", { d: "M9 9v11" }]
    ],
    tag: [
      ["path", { d: "M3 12V4h8l10 10-8 8z" }],
      ["circle", { cx: 7.5, cy: 8.5, r: 1.5 }]
    ],
    folder: [
      ["path", { d: "M3 7a1 1 0 0 1 1-1h5l2 2h8a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z" }]
    ],
    sub_folder: [
      ["path", { d: "M3 7a1 1 0 0 1 1-1h4l2 2h5a1 1 0 0 1 1 1v2" }],
      ["path", { d: "M7 12a1 1 0 0 1 1-1h11a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1z" }],
      ["path", { d: "M10 16h6" }]
    ],
    approve: [
      ["circle", { cx: 12, cy: 12, r: 9 }],
      ["path", { d: "M8 12.5l2.5 2.5L16 9.5" }]
    ],
    reject: [
      ["circle", { cx: 12, cy: 12, r: 9 }],
      ["path", { d: "M8.5 8.5l7 7" }],
      ["path", { d: "M15.5 8.5l-7 7" }]
    ],
    copy_tags: [
      ["rect", { x: 8, y: 8, width: 12, height: 12, rx: 2 }],
      ["path", { d: "M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" }],
      ["path", { d: "M12 14h4" }]
    ],
    merge: [
      ["path", { d: "M5 5l6 7-6 7" }],
      ["path", { d: "M19 5l-6 7 6 7" }],
      ["path", { d: "M11 12h2" }]
    ],
    replace: [
      ["path", { d: "M4 8h14" }],
      ["path", { d: "M15 5l3 3-3 3" }],
      ["path", { d: "M20 16H6" }],
      ["path", { d: "M9 13l-3 3 3 3" }]
    ],
    dice: [
      ["rect", { x: 4, y: 4, width: 16, height: 16, rx: 3 }],
      ["circle", { cx: 8.5, cy: 8.5, r: 1 }],
      ["circle", { cx: 15.5, cy: 15.5, r: 1 }],
      ["circle", { cx: 12, cy: 12, r: 1 }],
      ["circle", { cx: 15.5, cy: 8.5, r: 1 }],
      ["circle", { cx: 8.5, cy: 15.5, r: 1 }]
    ],
    upload: [
      ["path", { d: "M12 16V4" }],
      ["path", { d: "M7 9l5-5 5 5" }],
      ["path", { d: "M4 20h16" }]
    ],
    link: [
      ["path", { d: "M10 13a5 5 0 0 0 7.1 0l2-2a5 5 0 0 0-7.1-7.1l-1.1 1.1" }],
      ["path", { d: "M14 11a5 5 0 0 0-7.1 0l-2 2a5 5 0 0 0 7.1 7.1l1.1-1.1" }]
    ],
    help: [
      ["circle", { cx: 12, cy: 12, r: 9 }],
      ["path", { d: "M9.5 9a2.5 2.5 0 1 1 4 2c-.9.6-1.5 1.1-1.5 2.2" }],
      ["circle", { cx: 12, cy: 17, r: 0.8, fill: "currentColor", stroke: "none" }]
    ],
    play: [
      ["path", { d: "M8 5l11 7-11 7z", fill: "currentColor", stroke: "none" }]
    ],
    download: [
      ["path", { d: "M12 4v12" }],
      ["path", { d: "M7 11l5 5 5-5" }],
      ["path", { d: "M4 20h16" }]
    ],
    copy: [
      ["rect", { x: 8, y: 8, width: 12, height: 12, rx: 2 }],
      ["path", { d: "M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" }]
    ],
    kdenlive: [
      ["rect", { x: 3, y: 5, width: 18, height: 14, rx: 2 }],
      ["path", { d: "M3 9h18" }],
      ["path", { d: "M8 5v4" }],
      ["path", { d: "M13 5v4" }],
      ["path", { d: "M17 5v4" }],
      ["path", { d: "M10 12.5l5 2.5-5 2.5z", fill: "currentColor", stroke: "none" }]
    ],
    chevron: [
      ["path", { d: "M9 6l6 6-6 6" }]
    ],
    paste: [
      ["path", { d: "M9 4h6a1 1 0 0 1 1 1v2H8V5a1 1 0 0 1 1-1z" }],
      ["rect", { x: 5, y: 7, width: 14, height: 14, rx: 2 }],
      ["path", { d: "M9 12h6" }],
      ["path", { d: "M9 16h4" }]
    ],
    sparkles: [
      ["path", { d: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z" }],
      ["path", { d: "M18.5 15.5l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7z" }],
      ["path", { d: "M5 16l.5 1.5L7 18l-1.5.5L5 20l-.5-1.5L3 18l1.5-.5z" }]
    ],
    eye: [
      ["path", { d: "M2.5 12s3.4-6 9.5-6 9.5 6 9.5 6-3.4 6-9.5 6-9.5-6-9.5-6z" }],
      ["circle", { cx: 12, cy: 12, r: 2.7 }]
    ],
    trash: [
      ["path", { d: "M4 7h16" }],
      ["path", { d: "M9 7V4h6v3" }],
      ["path", { d: "M6 7l1 13h10l1-13" }],
      ["path", { d: "M10 11v6" }],
      ["path", { d: "M14 11v6" }]
    ],
    edit: [
      ["path", { d: "M4 20h4l11-11-4-4L4 16z" }],
      ["path", { d: "M13.5 6.5l4 4" }]
    ],
    rotate: [
      ["path", { d: "M4 12a8 8 0 0 1 13.7-5.6L20 8" }],
      ["path", { d: "M20 4v4h-4" }],
      ["path", { d: "M20 12a8 8 0 0 1-13.7 5.6L4 16" }],
      ["path", { d: "M4 20v-4h4" }]
    ],
    layers: [
      ["path", { d: "M12 3l9 5-9 5-9-5z" }],
      ["path", { d: "M3 12l9 5 9-5" }],
      ["path", { d: "M3 16l9 5 9-5" }]
    ],
    frame: [
      ["rect", { x: 3, y: 4, width: 18, height: 16, rx: 2 }],
      ["path", { d: "M7 8h4v4H7z" }],
      ["path", { d: "M13 12h4v4h-4z" }],
      ["path", { d: "M7 16h3" }]
    ],
    wallpaper: [
      ["rect", { x: 3, y: 4, width: 18, height: 16, rx: 2 }],
      ["circle", { cx: 8, cy: 9, r: 1.4 }],
      ["path", { d: "M4 17l5-4 3 2.4 2.5-2 5.5 4.6" }],
      ["path", { d: "M4 8v8" }]
    ],
    filter: [
      ["path", { d: "M4 5h16l-6 7v6l-4 2v-8z" }]
    ],
    plus: [
      ["path", { d: "M12 5v14" }],
      ["path", { d: "M5 12h14" }]
    ],
    check: [
      ["path", { d: "M5 12.5l4.5 4.5L19 7.5" }]
    ],
    x: [
      ["path", { d: "M6 6l12 12" }],
      ["path", { d: "M18 6L6 18" }]
    ],
    search: [
      ["circle", { cx: 11, cy: 11, r: 7 }],
      ["path", { d: "M20 20l-4.2-4.2" }]
    ],
    external: [
      ["path", { d: "M14 4h6v6" }],
      ["path", { d: "M20 4l-9 9" }],
      ["path", { d: "M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5" }]
    ],
    drag: [
      ["circle", { cx: 8, cy: 6, r: 1 }],
      ["circle", { cx: 16, cy: 6, r: 1 }],
      ["circle", { cx: 8, cy: 12, r: 1 }],
      ["circle", { cx: 16, cy: 12, r: 1 }],
      ["circle", { cx: 8, cy: 18, r: 1 }],
      ["circle", { cx: 16, cy: 18, r: 1 }]
    ]
  };

  function svg(name, size) {
    var key = String(name || "").trim();
    var shapes = ICONS[key] || ICONS.help;
    var dimension = Number(size);
    if (!isFinite(dimension) || dimension <= 0) { dimension = 18; }
    var node = document.createElementNS(SVG_NS, "svg");
    node.setAttribute("viewBox", "0 0 24 24");
    node.setAttribute("width", String(dimension));
    node.setAttribute("height", String(dimension));
    node.setAttribute("fill", "none");
    node.setAttribute("stroke", "currentColor");
    node.setAttribute("stroke-width", "1.8");
    node.setAttribute("stroke-linecap", "round");
    node.setAttribute("stroke-linejoin", "round");
    node.setAttribute("class", "ui-icon");
    node.setAttribute("aria-hidden", "true");
    node.setAttribute("focusable", "false");
    node.setAttribute("data-icon-name", key || "help");
    shapes.forEach(function (spec) {
      var tag = spec[0];
      var attrs = spec[1] || {};
      var child = document.createElementNS(SVG_NS, tag);
      Object.keys(attrs).forEach(function (attrName) {
        child.setAttribute(attrName, String(attrs[attrName]));
      });
      node.appendChild(child);
    });
    return node;
  }

  function hydrate(root) {
    var scope = root && typeof root.querySelectorAll === "function" ? root : document;
    if (!scope || typeof scope.querySelectorAll !== "function") { return 0; }
    var targets = scope.querySelectorAll("[data-icon]");
    var count = 0;
    targets.forEach(function (target) {
      var name = String(target.getAttribute("data-icon") || "").trim();
      if (!name) { return; }
      var requestedSize = Number(target.getAttribute("data-icon-size"));
      var iconNode = svg(name, requestedSize > 0 ? requestedSize : undefined);
      target.replaceChildren(iconNode);
      count += 1;
    });
    return count;
  }

  window.__BrollIcons = {
    svg: svg,
    hydrate: hydrate,
    names: Object.keys(ICONS)
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { hydrate(document); });
  } else {
    hydrate(document);
  }
})();
