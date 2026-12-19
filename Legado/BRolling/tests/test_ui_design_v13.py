"""Testes da Fase 4 v0.13.0: design system, ícones SVG, ajuda e componentes DOM."""

from __future__ import annotations

import re
from pathlib import Path
from typing import cast

import pytest
from conftest import FakeEmbedder, FakePipeline
from fastapi.testclient import TestClient

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetRepository
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine

_STATIC_DIR = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "broll_factory"
    / "api"
    / "static"
)

_REQUIRED_ICONS = [
    "curadoria",
    "collection",
    "ingest",
    "entities",
    "script",
    "preferences",
    "system",
    "video",
    "image",
    "sfx",
    "music",
    "template",
    "tag",
    "folder",
    "sub_folder",
    "approve",
    "reject",
    "copy_tags",
    "merge",
    "replace",
    "dice",
    "upload",
    "link",
    "help",
    "play",
    "download",
    "copy",
    "kdenlive",
    "chevron",
    "paste",
    "sparkles",
    "eye",
    "trash",
    "edit",
    "rotate",
    "layers",
    "frame",
    "wallpaper",
    "filter",
    "plus",
    "check",
    "x",
    "search",
    "external",
    "drag",
]


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    app = create_app(
        settings,
        repo,
        engine,
        cast(IngestPipeline, FakePipeline(repo)),
    )
    return TestClient(app)


def test_v13_static_assets_no_innerhtml_cdn_and_layout_rules(
    client: TestClient,
) -> None:
    index = client.get("/")
    assert index.status_code == 200
    html = index.text
    styles_response = client.get("/static/styles.css")
    icons_response = client.get("/static/icons.js")
    helpers_response = client.get("/static/ui_helpers.js")
    assert styles_response.status_code == 200
    assert icons_response.status_code == 200
    assert helpers_response.status_code == 200

    css = styles_response.text
    icons = icons_response.text
    helpers = helpers_response.text
    combined = (html + css + icons + helpers).lower()
    for marker in [
        "https://cdn",
        "unpkg",
        "jsdelivr",
        "fonts.googleapis",
    ]:
        assert marker not in combined
    for text in (html, icons, helpers):
        assert "innerHTML" not in text
    assert "document.createElementNS" in icons
    assert "window.__BrollIcons" in icons
    assert "/static/icons.js" in html
    assert "/static/curation_ui.js" in html

    queue_rule = re.search(r"#queue\s*\{([^}]*)\}", css)
    assert queue_rule is not None
    queue_css = queue_rule.group(1)
    assert "display: grid" in queue_css
    assert re.search(
        r"grid-template-columns:\s*repeat\(auto-fill,\s*minmax\((?:min\()?390px",
        queue_css,
    )
    assert "gap: 18px" in queue_css
    assert "align-items: start" in queue_css

    gallery_rule = re.search(r"#gallery-grid\s*\{([^}]*)\}", css)
    assert gallery_rule is not None
    gallery_css = gallery_rule.group(1)
    assert "display: grid" in gallery_css
    assert re.search(
        r"grid-template-columns:\s*repeat\(auto-fill,\s*minmax\((?:min\()?360px",
        gallery_css,
    )
    assert "gap: 18px" in gallery_css
    assert "align-items: start" in gallery_css
    assert "min-height: 210px" in css
    assert "max-height: 260px" in css
    assert "object-fit: contain" in css
    assert "background: #000" in css
    for selector in [
        ".help-tip",
        ".help-popover",
        ".card-details",
        ".tag-quick-panel",
        ".label-tree",
        ".sidebar",
        ".tab-panel",
        ".sidebar-sublinks",
        ".sidebar-sublink",
        ".drop-target-active",
        ".card.dragging",
        ".icon-toolbar",
        ".script-explainer",
        ".advanced-accordion",
    ]:
        assert selector in css
    for token in [
        "--cls-video: #4f8cff",
        "--cls-image: #a855f7",
        "--cls-sfx: #f59e0b",
        "--cls-music: #10b981",
        "--cls-html: #06b6d4",
        "border-top: 3px solid var(--cls-color",
    ]:
        assert token in css
    assert ".inbox-inspector" not in css
    assert ".inbox-split" not in css
    assert "@media (max-width: 800px)" in css


def test_v13_dom_tabs_renames_tooltips_and_preferences(client: TestClient) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    html = client.get("/").text
    assert "Inbox" not in html
    assert "FCPXML" not in html
    assert "Visualizar" not in html
    assert "inbox-inspector" not in html
    assert "inbox-split" not in html
    assert 'id="sidebar-collection-labels"' in html
    assert 'id="script-explainer"' in html
    assert "Templates &amp; Overlays HTML" in html
    assert "Como usar no Kdenlive e via MCP/API" in html
    assert "Ajustes avançados de Sites" in html
    for icon_name in ("video", "image", "sfx", "music", "template", "sparkles", "search"):
        assert f'data-icon="{icon_name}"' in html

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_content(html)
            tabs = page.eval_on_selector_all(
                "#tabs .tab-btn",
                """els => els.map(e => ({
                    tab: e.dataset.tab,
                    text: (e.textContent || "").replace(/\\s+/g, " ").trim(),
                    hasIcon: Boolean(e.querySelector("svg.ui-icon")),
                    tooltip: e.getAttribute("data-tooltip") || ""
                }))""",
            )
            assert [item["tab"] for item in tabs] == [
                "inbox",
                "gallery",
                "ingest",
                "entities",
                "script",
                "preferences",
                "system",
            ]
            expected_labels = [
                "Curadoria",
                "Collection",
                "Criação & Ingestão",
                "Entidades & YouTube",
                "Roteiro & Sugestões",
                "Preferências & Taxonomia",
                "Diagnóstico & Logs",
            ]
            for item, label in zip(tabs, expected_labels, strict=True):
                assert label in item["text"]
                assert item["hasIcon"] is True
                assert item["tooltip"]

            panels = page.eval_on_selector_all(
                ".tab-panel",
                """els => els.map(e => ({
                    id: e.id,
                    helpTips: e.querySelectorAll(".help-tip[data-help][aria-label='Ajuda']").length,
                    tooltips: e.querySelectorAll("[data-tooltip]").length
                }))""",
            )
            assert [panel["id"] for panel in panels] == [
                "tab-inbox",
                "tab-gallery",
                "tab-ingest",
                "tab-entities",
                "tab-script",
                "tab-preferences",
                "tab-system",
            ]
            for panel in panels:
                assert panel["helpTips"] >= 1
                assert panel["tooltips"] >= 5

            missing_tooltips = page.evaluate(
                """() => {
                    const nodes = document.querySelectorAll(
                        "h2, h3, h4, input, select, textarea, button"
                    );
                    const missing = [];
                    nodes.forEach(node => {
                        if (node.classList.contains("help-tip")) { return; }
                        if (!node.hasAttribute("data-tooltip")) {
                            missing.push(node.tagName + "#" + (node.id || ""));
                        }
                    });
                    return missing;
                }"""
            )
            assert missing_tooltips == []

            gallery_admin = page.evaluate(
                """() => {
                    const gallery = document.getElementById("tab-gallery");
                    const prefs = document.getElementById("tab-preferences");
                    return {
                        galleryHasAdmin: Boolean(
                            gallery.querySelector("#tags-manage-list")
                            || gallery.querySelector("#labels-manager-list")
                            || gallery.querySelector("#label-create-name")
                            || gallery.querySelector("#collection-manage-panel")
                        ),
                        galleryText: gallery.textContent || "",
                        prefsHasLabels: Boolean(prefs.querySelector("#labels-manager-list")),
                        prefsHasTags: Boolean(prefs.querySelector("#tags-manage-list")),
                        prefsHasParent: Boolean(prefs.querySelector("#label-create-parent")),
                        prefsHasWallpapers: Boolean(prefs.querySelector("#wallpaper-library-grid"))
                    };
                }"""
            )
            assert gallery_admin["galleryHasAdmin"] is False
            assert "Gerenciar Tags" not in gallery_admin["galleryText"]
            assert gallery_admin["prefsHasLabels"] is True
            assert gallery_admin["prefsHasTags"] is True
            assert gallery_admin["prefsHasParent"] is True
            assert gallery_admin["prefsHasWallpapers"] is True
            assert page.locator("#gallery-label-tree.label-tree").count() == 1
            assert page.locator("#queue").count() == 1
            assert page.locator("#gallery-grid").count() == 1
            layout = page.evaluate(
                """() => {
                    const tabs = Array.from(document.querySelectorAll(
                        '#tab-gallery .gallery-type-tab'
                    )).map(node => ({
                        type: node.dataset.galleryType,
                        text: (node.textContent || "").trim()
                    }));
                    const script = document.getElementById("tab-script");
                    return {
                        tabs,
                        scriptHasFcpxml: /fcpxml/i.test(script ? script.textContent || "" : ""),
                        scriptExplainer: Boolean(
                            document.getElementById("script-explainer")
                        ),
                        inboxInspector: Boolean(
                            document.getElementById("inbox-inspector")
                        ),
                        sidebarSublinks: Boolean(
                            document.getElementById("sidebar-collection-labels")
                        ),
                        scriptHasExport: Boolean(
                            script && script.querySelector("#script-export-btn")
                        )
                    };
                }"""
            )
            assert layout["inboxInspector"] is False
            assert layout["sidebarSublinks"] is True
            assert layout["scriptHasFcpxml"] is False
            assert layout["scriptExplainer"] is True
            assert [
                item["type"] for item in layout["tabs"]
            ] == ["", "video", "image", "sfx", "music", "template"]
            assert "Templates & Overlays HTML" in layout["tabs"][-1]["text"]
        finally:
            browser.close()


def test_v13_icons_help_popover_label_tree_and_quick_tags() -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    styles_path = str(_STATIC_DIR / "styles.css")
    icons_path = str(_STATIC_DIR / "icons.js")
    helpers_path = str(_STATIC_DIR / "ui_helpers.js")

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 640, "height": 480})
            page.set_content(
                """<!DOCTYPE html><html><body>
                <h2 id="help-heading" data-tooltip="Explicação do título da seção">Título</h2>
                <button type="button" id="edge-help" class="help-tip"
                  data-help="Explicação detalhada acessível do campo"
                  aria-label="Ajuda"
                  style="position:absolute;left:596px;top:24px">?</button>
                <div id="label-mount"></div>
                <div id="tag-mount"></div>
                </body></html>"""
            )
            page.add_style_tag(path=styles_path)
            page.add_script_tag(path=icons_path)
            page.add_script_tag(path=helpers_path)

            icon_results = page.evaluate(
                """(names) => {
                    const api = window.__BrollIcons;
                    if (!api || typeof api.svg !== "function") { return null; }
                    return names.map(name => {
                        const node = api.svg(name, 16);
                        return {
                            name,
                            tag: node.tagName.toLowerCase(),
                            children: node.childElementCount,
                            width: node.getAttribute("width"),
                            inNames: api.names.indexOf(name) !== -1
                        };
                    });
                }""",
                _REQUIRED_ICONS,
            )
            assert icon_results is not None
            for item in icon_results:
                assert item["tag"] == "svg"
                assert item["children"] >= 1
                assert item["width"] == "16"
                assert item["inNames"] is True

            page.click("#edge-help")
            popover = page.locator(".help-popover")
            assert popover.is_visible()
            assert "Explicação detalhada" in popover.inner_text()
            box = popover.bounding_box()
            assert box is not None
            assert box["x"] >= 0
            assert box["x"] + box["width"] <= 640 + 0.5
            assert box["y"] >= 0
            page.keyboard.press("Escape")
            assert not popover.is_visible()

            page.click("#edge-help")
            assert popover.is_visible()
            page.mouse.click(8, 420)
            assert not popover.is_visible()

            page.hover("#help-heading")
            assert popover.is_visible()
            assert "Explicação do título" in popover.inner_text()
            page.mouse.move(10, 440)
            page.wait_for_timeout(240)
            assert not popover.is_visible()

            tree_result = page.evaluate(
                """() => {
                    window.__treeClicked = "";
                    const tree = window.__BrollUI.renderLabelTree([
                        { slug: "canal", name: "Canal", color: "#4f8cff",
                          parent_slug: null, full_path: "canal", asset_count: 2 },
                        { slug: "ia", name: "IA", color: "#ff8800",
                          parent_slug: "canal", full_path: "canal/ia", asset_count: 1 },
                        { slug: "sub", name: "Sub", color: "#22c55e",
                          parent_slug: "ia", full_path: "canal/ia/sub", asset_count: 0 }
                    ], {
                        selectedSlug: "canal",
                        onSelect: function (slug) { window.__treeClicked = slug; }
                    });
                    document.getElementById("label-mount").appendChild(tree);
                    const child = tree.querySelector('.label-tree-children [data-label-slug="ia"]');
                    const nested = child
                        ? child.querySelector('.label-tree-children [data-label-slug="sub"]')
                        : null;
                    const button = tree.querySelector('button[data-label-slug="ia"]');
                    if (button) { button.click(); }
                    return {
                        className: tree.className,
                        hasRoot: Boolean(tree.querySelector('[data-label-slug="canal"]')),
                        hasChild: Boolean(child),
                        hasNested: Boolean(nested),
                        hasSvg: tree.querySelectorAll("svg.ui-icon").length >= 3,
                        activeSlug: tree.querySelector(".label-tree-item.active")
                            ? tree.querySelector(".label-tree-item.active").dataset.labelSlug
                            : "",
                        clicked: window.__treeClicked
                    };
                }"""
            )
            assert tree_result == {
                "className": "label-tree",
                "hasRoot": True,
                "hasChild": True,
                "hasNested": True,
                "hasSvg": True,
                "activeSlug": "canal",
                "clicked": "ia",
            }

            page.evaluate(
                """() => {
                    window.__tagToggles = [];
                    window.__fetchUrls = [];
                    window.fetch = async function (url) {
                        window.__fetchUrls.push(String(url || ""));
                        return new Response(JSON.stringify([
                            { tag: "ent:openai", count: 3, media_type: "video" },
                            { tag: "tema:ia", count: 2, media_type: "video" },
                            { tag: "src:openai", count: 1, media_type: "video" }
                        ]), { status: 200, headers: { "Content-Type": "application/json" } });
                    };
                    const panel = window.__BrollUI.createQuickTagPanel(
                        "video",
                        ["ent:openai"],
                        function (tag, active) {
                            window.__tagToggles.push([tag, active]);
                        }
                    );
                    document.getElementById("tag-mount").appendChild(panel);
                }"""
            )
            page.wait_for_selector(".tag-quick-panel .tag-quick-option")
            page.wait_for_function(
                "() => window.__fetchUrls.some(url => url.indexOf('/api/tags/related') !== -1)"
            )
            quick = page.evaluate(
                """() => {
                    const panel = document.querySelector(".tag-quick-panel");
                    return {
                        filters: Array.from(panel.querySelectorAll(".tag-quick-filter"))
                            .map(node => ({
                                category: node.dataset.category,
                                label: (node.textContent || "").trim(),
                                active: node.classList.contains("active")
                            })),
                        options: Array.from(panel.querySelectorAll(".tag-quick-option"))
                            .map(node => ({
                                tag: node.dataset.tag,
                                active: node.classList.contains("active")
                            })),
                        fetchUrls: window.__fetchUrls.slice()
                    };
                }"""
            )
            assert [item["category"] for item in quick["filters"]] == [
                "related", "all", "ent", "tema", "src", "tecnicas"
            ]
            assert [item["label"] for item in quick["filters"]] == [
                "Correlatas", "Todas", "Entidades", "Temas", "Origem", "Técnicas"
            ]
            assert quick["filters"][0]["active"] is True
            assert {
                item["tag"]: item["active"] for item in quick["options"]
            } == {"ent:openai": True, "tema:ia": False, "src:openai": False}
            assert any(
                "/api/tags/related?" in url and "media_type=video" in url
                for url in quick["fetchUrls"]
            )
            assert any(
                "/api/tags?media_type=video" in url for url in quick["fetchUrls"]
            )
            page.click('.tag-quick-option[data-tag="tema:ia"]')
            assert page.evaluate("window.__tagToggles") == [["tema:ia", True]]
            assert page.locator(
                '.tag-quick-option[data-tag="tema:ia"].active'
            ).count() == 1
            page.click('.tag-quick-filter[data-category="ent"]')
            remaining = page.eval_on_selector_all(
                ".tag-quick-option", "els => els.map(e => e.dataset.tag)"
            )
            assert remaining == ["ent:openai"]
            page.fill(".tag-quick-search", "openai")
            page.click('.tag-quick-filter[data-category="all"]')
            filtered = page.eval_on_selector_all(
                ".tag-quick-option", "els => els.map(e => e.dataset.tag)"
            )
            assert filtered == ["ent:openai", "src:openai"]
        finally:
            browser.close()


def test_v14_sidebar_sublinks_drag_drop_empty_and_help_scroll() -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    styles_path = str(_STATIC_DIR / "styles.css")
    icons_path = str(_STATIC_DIR / "icons.js")
    helpers_path = str(_STATIC_DIR / "ui_helpers.js")

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1200, "height": 800})
            page.set_content(
                """<!DOCTYPE html><html><body>
                <button type="button" data-tab="gallery">Collection</button>
                <div id="sidebar-collection-labels" class="sidebar-sublinks"></div>
                <div id="gallery-label-tree"></div>
                <div id="scrollable" style="height:1400px"></div>
                <button type="button" id="scroll-help" class="help-tip"
                  data-help="Ajuda deve fechar ao rolar a pagina" aria-label="Ajuda"
                  style="position:fixed;left:20px;top:20px">?</button>
                </body></html>"""
            )
            page.add_style_tag(path=styles_path)
            page.add_script_tag(path=icons_path)
            page.add_script_tag(path=helpers_path)
            page.evaluate(
                """() => {
                    window.__sidebarSelected = [];
                    window.__dropResult = null;
                    window.__putCalls = [];
                    window.__createdLabelClicks = 0;
                    window.fetch = async function (url, options) {
                        const opts = options || {};
                        const editPath = "/api/assets/42/labels";
                        if (opts.method === "PUT"
                            && String(url).indexOf(editPath) !== -1) {
                            const payload = JSON.parse(String(opts.body || "{}"));
                            window.__putCalls.push(payload);
                            window.__dropResult = {
                                id: 42,
                                labels: payload.labels
                            };
                            return new Response(JSON.stringify(window.__dropResult), {
                                status: 200,
                                headers: { "Content-Type": "application/json" }
                            });
                        }
                        return new Response(JSON.stringify([]), {
                            status: 200,
                            headers: { "Content-Type": "application/json" }
                        });
                    };
                }"""
            )
            result = page.evaluate(
                """() => {
                    const mount = document.getElementById("sidebar-collection-labels");
                    window.__BrollUI.renderSidebarLabelSublinks(mount, [
                        { slug: "canal", name: "Canal", color: "#4f8cff",
                          parent_slug: null, full_path: "canal", asset_count: 2 },
                        { slug: "ia", name: "IA", color: "#ff8800",
                          parent_slug: "canal", full_path: "canal/ia", asset_count: 1 },
                        { slug: "sub", name: "Sub", color: "#22c55e",
                          parent_slug: "ia", full_path: "canal/ia/sub", asset_count: 0 }
                    ], {
                        selectedSlug: "canal",
                        onSelect: function (slug) { window.__sidebarSelected.push(slug); }
                    });
                    const subset = (selector) => Array.from(mount.querySelectorAll(selector));
                    return {
                        slugs: subset(".sidebar-sublink").map(n => n.dataset.labelSlug),
                        depths: subset(".sidebar-sublink").map(n => n.dataset.depth),
                        paths: subset(".sidebar-sublink").map(n => n.dataset.fullPath),
                        icons: subset(".sidebar-sublink svg.ui-icon").length,
                        dots: subset(".sidebar-sublink .label-dot").length,
                        counts: subset(".sidebar-sublink .label-tree-count")
                            .map(n => n.textContent),
                        tooltips: subset(".sidebar-sublink")
                            .every(n => Boolean(n.getAttribute("data-tooltip"))),
                        sibling: subset('.sidebar-sublink[data-label-slug="canal"]')
                            .every(n => n.classList.contains("active")),
                        panelGap: getComputedStyle(mount).display
                    };
                }"""
            )
            assert result["slugs"] == ["canal", "ia", "sub"]
            assert result["depths"] == ["0", "1", "2"]
            assert result["paths"] == ["canal", "canal/ia", "canal/ia/sub"]
            assert result["icons"] == 3
            assert result["dots"] == 3
            assert result["counts"] == ["2", "1", "0"]
            assert result["tooltips"] is True
            assert result["sibling"] is True
            page.click('.sidebar-sublink[data-label-slug="ia"]')
            assert page.evaluate("window.__sidebarSelected") == ["ia"]

            drag_result = page.evaluate(
                """() => {
                    const button = document.querySelector(
                        '.sidebar-sublink[data-label-slug="ia"]'
                    );
                    const transfer = new DataTransfer();
                    const dragged = {
                        id: 42,
                        media_type: "video",
                        labels: ["canal"]
                    };
                    transfer.setData(
                        "application/x-broll-asset",
                        JSON.stringify(dragged)
                    );
                    const dragOpts = {
                        bubbles: true,
                        cancelable: true,
                        dataTransfer: transfer
                    };
                    button.dispatchEvent(new DragEvent("dragover", dragOpts));
                    const highlighted = button.classList.contains(
                        "drop-target-active"
                    );
                    button.dispatchEvent(new DragEvent("drop", dragOpts));
                    return {
                        highlighted,
                        afterDrop: button.classList.contains(
                            "drop-target-active"
                        )
                    };
                }"""
            )
            assert drag_result == {"highlighted": True, "afterDrop": False}
            page.wait_for_function("() => window.__putCalls.length === 1")
            assert page.evaluate("window.__putCalls[0].labels") == ["canal", "ia"]
            assert page.evaluate("window.__dropResult.labels") == ["canal", "ia"]

            empty_result = page.evaluate(
                """() => {
                    const mount = document.getElementById("sidebar-collection-labels");
                    window.__BrollUI.renderSidebarLabelSublinks(mount, [], {
                        onCreateLabel: function () { window.__createdLabelClicks += 1; }
                    });
                    const empty = mount.querySelector(".sidebar-sublink-empty");
                    const text = empty ? (empty.textContent || "").trim() : "";
                    if (empty) { empty.click(); }
                    return { text, clicks: window.__createdLabelClicks };
                }"""
            )
            assert empty_result == {"text": "+ Criar label", "clicks": 1}

            page.click("#scroll-help")
            assert page.locator(".help-popover").is_visible()
            page.evaluate("() => window.scrollTo(0, 200)")
            page.wait_for_function(
                "() => {"
                " const pop = document.querySelector('.help-popover');"
                " return !pop || pop.hidden; }"
            )
            assert not page.locator(".help-popover").is_visible()
        finally:
            browser.close()
