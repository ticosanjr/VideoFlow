"""Deterministic characterization baseline for vf-mograph pre-hardening.

These tests intentionally avoid browser, FFmpeg, network and rembg. They
freeze reference outputs for the hot paths and public contracts touched by
the hardening/performance phases.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

from vf_mograph import cache, subject_matte, templates
from vf_mograph.cards_engine import cards, templates_manager, wallpapers

_TEMPLATE_HASHES: dict[str, tuple[str, str]] = {
    "kpi_counter": (
        "48ff416fc192fe5ab5b2ae025f512bda61cb1ed4ccc58a8eeb0729eb7edacff9",
        "96be96b0e0635b65b26ddb56cedca18e487d4a2be844962f51a5f664ebad95f9",
    ),
    "bar_chart": (
        "90df1bd012c8efc5ed1251da0143436381ac89af6e561fa33b4287756447f7cf",
        "ec553ff1532a71fccbf2b5d36f557e846b0e30ca3ba4976f5f196fbeda810846",
    ),
    "lower_third": (
        "dde29be7b0f53eb6999e1cf292d963406aa06ac482aa500d6f934b9a7b508eea",
        "48f333d3c5b910eb2897e50c851b107d0f3ecbc55b0fed795613ea98f9fc2933",
    ),
    "news_card": (
        "fbfd9e7cbaeb6c2b76eab32d30f5e0b1bf1e8710d1f690ba6247a74fcfcc831b",
        "0132e0221977e1fcaf113e817a66705358c4dd5b218f3a30368f1622c2c787b1",
    ),
    "kinetic_title": (
        "72cb1d6db133091f52239bc30578f3d96edb7fd0395e4f79859c1c80afceb317",
        "5ffab5933ec6415fa037bcace13f4858c19b7b757c88eec8f7340c005218eace",
    ),
    "callout_box": (
        "967027117d39dfc9513271a29adfeae505b6bf8b8ba0fb9d39830be07adbefa4",
        "87fb4bd4ef468e810894a2959c34e72f58f28dfa1f47d0e7c231169c99551491",
    ),
    "line_chart": (
        "79953ff21514eedae262824fee41b1bccd56b6f5b8282ac0156356dc067eceb7",
        "7f2b94af1edbc8b0fce256079c1797d950a9ef92535955015f052fc04afb447a",
    ),
    "donut_chart": (
        "e272b7a5ec304731c3fe309e7d32f1d3976c73d7fec5445f155fb70998c829d9",
        "874a7198a385df014fd3014127abd464378096ca8cfb1803384ab7c19809844c",
    ),
    "comparison_table": (
        "3ef59eb42c65d6f4392a27616e20f658a91003fabe535328c7d3a78a5921bbe0",
        "1e1fb37d46ce8407aceef558d3a75dc72b4fc30ebbe6dc734a91f5f4edbf78b6",
    ),
    "timeline_steps": (
        "eb3d6fb4ec5763768b8280aa0d33e1a49f9c6f73d4a3a722bbc29a9fc7515775",
        "075f7269118b523df94d4336c739d7bba3d984af5d8f9ada607edf4de46e2d2d",
    ),
    "quote_card": (
        "9339c679b1c0ff6adb39544d0a8e00db53c2a9708e16c1a70dc6c4e7061f8c6c",
        "6eaf8c813b433ab7b09513e4e9fe3a79b526df3f6a363edf6500dff65441d2ef",
    ),
    "bullet_checklist": (
        "9745c2a9c0b132f13a83733ee536cf01adb857ea67a5dcf709548c1708211cf5",
        "dc9f4fd14acf1493c7287a20b79220a639ddc0d04474075e6222fca20e166d91",
    ),
    "code_block": (
        "d9acfb04c4a058b033047a4288518d1d8a794a116fe2554b519f2143780d87c8",
        "0b37cb555f7e6ba911d7f6f3db118483118a05349af8999d2c7cd99162b2e85c",
    ),
    "terminal_command": (
        "15a07f24e2085a52b6362c52297b0afbe7c5e61331eb1d1ed02b1efcec97add0",
        "db2366fb49df94c51a72f92df6444bb5b87096181ddbe5daf5ee8eee04bdeece",
    ),
    "architecture_flow": (
        "9d46f55dd45c49ce8e0a948ecbf6b82d2440f1e37ed65e8805660405f397352c",
        "321ae73d4b63fe3e9b77c46049c8fd08985a53013801d15befb2ca66765a632e",
    ),
    "prompt_card": (
        "7454eec5b35189f167b99ae53e15a0080f122aa673f2403e2058802af070f921",
        "052befa876b2acc4cadf4662067cdc56275ac2335537006503d725deaa48bd54",
    ),
}

_CARD_SCHEMA_HASHES: dict[str, str] = {
    "tweet": "11038d4ce56c8e29eacca6bb3e038df81506d7e510c20287f45d9de2e5adbc3d",
    "headline": "724e23d0081cbfde0d9c562703bb9d21f698828592aa9c6eb233f8ae1cce05bf",
    "quote": "baee449e51b611972f4ef4b842a28fe6d6ac6f2ac71e2b4dded7a9b40249eb8d",
    "stat": "2c0becf11ed9bfc89552eba277952bc6fa30dfa1140c911f4614ab0ba4b2760a",
    "comparison": "ddf7c06d9755fec29ce49886ff85b138394d87408c8d3a8afc659467c98e403e",
    "chart": "d04bf406dda9b6ae709c36c80a08207827f8fe6da327738d16ab6f0c004377c3",
    "code": "b08245a566249a9b235d97d9462d9ebb7e5b816bc217c68b4c19deca191314b1",
    "list_timeline": "bec6cf5987e311eddb16eccf6061f784464debe8fc64b6615cece8317b65c2e7",
    "social_comment": "8e548b9d9df08e1b35e5ea16b59bd6707f1d56d20d220fc61be82e8191aad82d",
    "news_brief": "13317c23055b67a929d7a08b023435114fd6e91ccb133a79965253ecbb72dd58",
    "lower_third": "20c5cd64d5eb74c116cd0407e5639e0c186ecf1c82020f500baccb77e77c6bbf",
    "chapter_title": "b09ec27b3119148f2fd5295788f019e30b4231b7ddcda16aaf8bc7fc7ddd6cc3",
    "metric_grid": "d6968639bcbe516e2e583609b18706c8b91c25e938983e8fe8c204c730ffe030",
}

_SAFE_CSS = {
    (1920, 1080): (
        "--safe-top:54px;--safe-bottom:54px;"
        "--safe-left:96px;--safe-right:96px;"
    ),
    (1080, 1920): (
        "--safe-top:180px;--safe-bottom:480px;"
        "--safe-left:60px;--safe-right:160px;"
    ),
}


def _sha_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_hash(payload: object) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return _sha_text(text)


def _assert_rgb_close(
    actual: np.ndarray,
    expected: tuple[int, int, int],
    *,
    tolerance: int = 1,
) -> None:
    assert actual.shape == (3,)
    diff = np.abs(actual.astype(np.int16) - np.asarray(expected, dtype=np.int16))
    assert int(diff.max()) <= tolerance, (actual.tolist(), expected)


def test_render_template_baseline_all_templates_landscape_and_portrait() -> None:
    entries = templates.list_templates()
    assert len(entries) == 16
    assert {entry["name"] for entry in entries} == set(_TEMPLATE_HASHES)
    for entry in entries:
        name = entry["name"]
        params = entry["example_params"]
        assert entry["required"]
        for width, height in ((1920, 1080), (1080, 1920)):
            html_content = templates.render_template(
                name,
                params,
                width=width,
                height=height,
                duration_sec=2.0,
            )
            assert _sha_text(html_content) == _TEMPLATE_HASHES[name][
                0 if (width, height) == (1920, 1080) else 1
            ]
            assert html_content.startswith("<!doctype html>")
            assert "</html>" in html_content
            assert "window.__vfSetTime" in html_content
            assert "background: transparent" in html_content
            assert "http://" not in html_content
            assert "https://" not in html_content
            assert "requestAnimationFrame" not in html_content
            assert "--vf-accent:#38BDF8" in html_content
            assert "--vf-accent-2:#22D3EE" in html_content
            assert "--vf-bg:rgba(15, 23, 42, 0.94)" in html_content
            assert "--vf-text:#F8FAFC" in html_content
            assert "--vf-muted:#94A3B8" in html_content
            assert _SAFE_CSS[(width, height)] in html_content
            if height > width:
                assert "stage portrait" in html_content
                assert ".stage.portrait" in html_content
            else:
                assert "stage portrait" not in html_content
                assert '<div class="stage">' in html_content
            assert "<script>" in html_content
            assert "</script>" in html_content


def test_cache_baseline_key_store_and_lookup(tmp_path: Path) -> None:
    assert cache.CACHE_SCHEMA_VERSION == "1"
    key = cache.compute_cache_key(
        template="card:stat",
        version="1",
        params={"label": "A", "value": 10},
        style={"theme": "dark"},
        aspect_preset="portrait_9_16",
        fps=30,
        duration_sec=2.0,
        alpha=True,
    )
    assert key == (
        "ebf946037b3192165b56782afe86dc0d0f99cd0a68aa16d9f0bf34885a9f8c13"
    )
    cache_dir = tmp_path / "cache"
    source = tmp_path / "rendered.webm"
    source.write_bytes(b"video-data")
    expected_path = cache_dir / f"{key}.webm"
    assert cache.cache_file_path(cache_dir, key, suffix=".webm") == expected_path
    stored = cache.cache_store(cache_dir, key, source, suffix=".webm")
    assert stored == expected_path
    assert stored.read_bytes() == b"video-data"
    assert _sha_bytes(stored.read_bytes()) == (
        "3e66ede228ae2f3f6cf3c95cb1fba47226b630fa25b4da48f3438fcb7c9d6376"
    )
    assert cache.cache_lookup(cache_dir, key) == stored
    assert cache.cache_lookup(cache_dir, "missing") is None
    assert sorted(path.name for path in cache_dir.iterdir()) == [f"{key}.webm"]


def test_cards_catalog_and_schema_baseline() -> None:
    catalog = cards.get_card_catalog()
    assert sorted(catalog) == [
        "aspects",
        "cards",
        "easings",
        "entry_effects",
        "exit_effects",
        "highlight_styles",
        "ken_burns_motions",
        "look_effects",
        "motion_effects",
        "style_presets",
        "themes",
        "transition_effects",
        "viewport_modes",
        "wallpaper_presets",
    ]
    assert [entry["kind"] for entry in catalog["cards"]] == list(
        _CARD_SCHEMA_HASHES
    )
    assert _json_hash(catalog) == (
        "3651234fa5842892a7095ec5a3c54281a3552b646aec147f3905c263dbaad0d3"
    )
    for kind, expected_hash in _CARD_SCHEMA_HASHES.items():
        schema = cards.get_card_schema(kind)  # type: ignore[arg-type]
        assert schema["id"] == kind
        assert isinstance(schema["fields"], list)
        assert schema["example"]
        assert _json_hash(schema) == expected_hash
        dispatched = templates_manager.inspect_any_template_schema(kind)
        assert _json_hash(dispatched) == expected_hash
    site_3d = templates_manager.inspect_any_template_schema("site_3d")
    assert site_3d["id"] == "site_3d"
    assert site_3d["slug"] == "site_3d"
    assert site_3d["category"] == "html_template"
    assert _json_hash(site_3d) == (
        "d09e12cc413d01805d0b71e01635dd5dc778777951b2287952878c8db0fa9b7f"
    )
    stat_card = templates_manager.inspect_any_template_schema("stat_card")
    assert stat_card["slug"] == "stat_card"
    assert _json_hash(stat_card) == (
        "daddad76e00c4226578f188af1753c4bd03cb4ff3bf433c08b01b774f1640e3a"
    )


def test_wallpapers_png_and_storage_baseline(tmp_path: Path) -> None:
    configurations = {
        "preset": wallpapers.WallpaperConfig(
            mode="preset",
            preset="studio_dark",
        ),
        "solid": wallpapers.WallpaperConfig(
            mode="solid",
            color_a="#112233",
        ),
        "gradient": wallpapers.WallpaperConfig(
            mode="gradient",
            color_a="#0b1220",
            color_b="#1e293b",
            angle_deg=135.0,
        ),
        "dim": wallpapers.WallpaperConfig(
            mode="gradient",
            color_a="#0b1220",
            color_b="#1e293b",
            angle_deg=135.0,
            dim_opacity=0.35,
        ),
    }
    rendered: dict[str, np.ndarray] = {}
    for label, config in configurations.items():
        output = tmp_path / f"{label}.png"
        returned = wallpapers.render_wallpaper_png(
            config,
            output,
            width=64,
            height=48,
        )
        assert returned == output
        assert output.is_file() and output.stat().st_size > 0
        with Image.open(output) as image:
            assert image.size == (64, 48)
            assert image.mode == "RGB"
            rendered[label] = np.asarray(image.convert("RGBA"))
    gradient = rendered["gradient"]
    assert gradient.shape == (48, 64, 4)
    assert np.all(gradient[..., 3] == 255)
    direct_gradient = np.asarray(
        wallpapers._render_linear_gradient(
            64,
            48,
            "#0b1220",
            "#1e293b",
            135.0,
        ).convert("RGBA")
    )
    assert direct_gradient.shape == gradient.shape
    assert np.abs(
        direct_gradient.astype(np.int16) - gradient.astype(np.int16)
    ).max() <= 1
    expected_gradient_pixels = {
        (0, 0): (11, 18, 32),
        (0, 63): (20, 29, 45),
        (47, 0): (20, 29, 45),
        (47, 63): (30, 41, 59),
        (24, 32): (20, 29, 45),
        (12, 47): (20, 29, 45),
    }
    for (y, x), pixel in expected_gradient_pixels.items():
        _assert_rgb_close(gradient[y, x, :3], pixel)
        _assert_rgb_close(rendered["preset"][y, x, :3], pixel)
    assert np.abs(gradient.astype(np.int16) - rendered["preset"].astype(np.int16)).max() <= 1
    solid = rendered["solid"]
    assert np.all(solid[..., :3] == np.asarray((17, 34, 51), dtype=np.uint8))
    assert np.all(solid[..., 3] == 255)
    dim = rendered["dim"]
    expected_dim_pixels = {
        (0, 0): (7, 11, 20),
        (0, 63): (13, 18, 29),
        (47, 0): (13, 18, 29),
        (47, 63): (19, 26, 38),
        (24, 32): (13, 18, 29),
    }
    for (y, x), pixel in expected_dim_pixels.items():
        _assert_rgb_close(dim[y, x, :3], pixel)
    assert np.abs(
        dim[..., :3].astype(np.float64)
        - gradient[..., :3].astype(np.float64) * 0.65
    ).max() <= 1.0

    wallpapers_dir = tmp_path / "wallpapers"
    png_bytes = (tmp_path / "solid.png").read_bytes()
    saved = wallpapers.save_wallpaper_image(
        wallpapers_dir,
        "Meu Fundo.png",
        png_bytes,
    )
    assert saved == wallpapers_dir / "Meu-Fundo.png"
    assert saved.read_bytes() == png_bytes
    assert [path.name for path in wallpapers.list_saved_wallpapers(wallpapers_dir)] == [
        "Meu-Fundo.png"
    ]
    assert wallpapers.delete_wallpaper_image(wallpapers_dir, "Meu-Fundo.png") is True
    assert wallpapers.list_saved_wallpapers(wallpapers_dir) == []
    assert wallpapers.delete_wallpaper_image(wallpapers_dir, "Meu-Fundo.png") is False


def test_matte_pure_functions_baseline() -> None:
    rgba = np.zeros((8, 10, 4), dtype=np.uint8)
    rgba[..., 0] = np.arange(80, dtype=np.uint8).reshape(8, 10)
    rgba[..., 3] = np.arange(80, dtype=np.uint8).reshape(8, 10) * 3
    normalized_rgba = subject_matte._normalize_alpha(rgba, (8, 10))
    assert normalized_rgba.shape == (8, 10)
    assert normalized_rgba.dtype == np.uint8
    assert _sha_bytes(normalized_rgba.tobytes()) == (
        "e87f467288e2f0b311873fc2fe38125717801788996aca4756862abaf26a81eb"
    )
    mask = np.arange(80, dtype=np.uint8).reshape(8, 10) * 3
    normalized_mask = subject_matte._normalize_alpha(mask, (16, 20))
    assert normalized_mask.shape == (16, 20)
    assert normalized_mask.dtype == np.uint8
    assert int(normalized_mask.min()) == 0
    assert int(normalized_mask.max()) == 237
    assert _sha_bytes(normalized_mask.tobytes()) == (
        "a3f0d6c74f12247bf7582bd21c9a5d61d16cff4d65cb317d96ef50dcc04195a5"
    )

    rgb = np.arange(64 * 36 * 3, dtype=np.uint8).reshape(36, 64, 3)
    downscaled = subject_matte._downscale_rgb(rgb, 32)
    assert downscaled.shape == (18, 32, 3)
    assert downscaled.dtype == np.uint8
    assert _sha_bytes(downscaled.tobytes()) == (
        "1fa3e14219a191a620b0bbff8b81782a54db8dc5a55bf2e587626f30a7aaa57c"
    )
    same_size = subject_matte._downscale_rgb(rgb, 64)
    assert same_size.shape == (36, 64, 3)
    assert np.array_equal(same_size, rgb)
    assert _sha_bytes(same_size.tobytes()) == (
        "4e93f23547d49975acaa723795005b28cde33d1abe957ca53e3d03c5b0c379b7"
    )

    compose_rgb = np.zeros((24, 32, 3), dtype=np.uint8)
    compose_rgb[..., 0] = np.arange(24, dtype=np.uint8)[:, None] * 5
    compose_rgb[..., 1] = np.arange(32, dtype=np.uint8)[None, :] * 7
    compose_rgb[..., 2] = 100
    alpha = np.zeros((24, 32), dtype=np.uint8)
    alpha[4:20, 6:26] = 200
    alpha[10:14, 12:20] = 255
    for feather_px, expected_hash in (
        (0.0, "41dd88be5dc4e47c590ed1c71c62b44040c5ab8b447c6ddde50c745487a4becd"),
        (1.5, "30269dc333648f0d21825e0490c7cbc0edb179a4a189907e155e6ced23d484df"),
    ):
        composed = subject_matte._compose_rgba(
            compose_rgb,
            alpha,
            feather_px=feather_px,
        )
        assert composed.shape == (24, 32, 4)
        assert composed.dtype == np.uint8
        assert _sha_bytes(composed.tobytes()) == expected_hash
        if feather_px == 0.0:
            assert np.array_equal(composed[..., :3], compose_rgb)
            assert np.array_equal(composed[..., 3], alpha)
