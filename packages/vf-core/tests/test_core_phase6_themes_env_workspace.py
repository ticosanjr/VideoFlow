from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from pydantic import ValidationError

import vf_core
from vf_core.env import (
    mask_secret,
    resolve_workspace_env_path,
    upsert_env_key,
)
from vf_core.themes import (
    _BUILTIN_THEMES,
    BrandTheme,
    _load_theme_file,
    hex_to_ass_color,
    list_brand_themes,
    load_brand_theme,
)
from vf_core.workspace import (
    SearchCache,
    build_project_dashboard_html,
    clean_project_cache,
)

ROOT = Path(__file__).resolve().parents[1]


def test_brand_theme_presets_and_validation() -> None:
    names = {theme.name for theme in list_brand_themes()}
    assert names == {"default", "bernardes_ai", "canal_principal"}
    default = load_brand_theme()
    assert default.accent_color == "#38BDF8"
    assert default.caption_active_hex == "#FACC15"
    bernardes = load_brand_theme("bernardes_ai")
    assert bernardes.accent_color == "#38BDF8"
    assert bernardes.caption_active_hex == "#22D3EE"
    canal = load_brand_theme("canal_principal")
    assert canal.accent_color == "#F59E0B"
    assert canal.caption_active_hex == "#EC4899"
    with pytest.raises(ValueError, match="unknown_brand_theme"):
        load_brand_theme("nao_existe")
    with pytest.raises(ValidationError):
        BrandTheme(
            name="bad",
            accent_color="red",
            secondary_color="#FFFFFF",
        )


def test_hex_to_ass_color_bgr_and_invalid() -> None:
    assert hex_to_ass_color("#112233") == "&H00332211"
    assert hex_to_ass_color("#38BDF8") == "&H00F8BD38"
    with pytest.raises(ValueError, match="invalid_hex_color"):
        hex_to_ass_color("#ZZZZZZ")
    with pytest.raises(ValueError, match="invalid_hex_color"):
        hex_to_ass_color("112233")


def test_load_brand_theme_precedence(tmp_path: Path) -> None:
    custom = tmp_path / "custom.json"
    custom.write_text(
        json.dumps(
            {
                "name": "custom",
                "accent_color": "#112233",
                "secondary_color": "#445566",
                "caption_active_hex": "#AABBCC",
            }
        ),
        encoding="utf-8",
    )
    theme = load_brand_theme(theme_path=custom)
    assert theme.name == "custom"
    assert theme.accent_color == "#112233"

    local_dir = tmp_path / "project"
    local_dir.mkdir()
    (local_dir / "brand_theme.json").write_text(
        json.dumps(
            {
                "name": "local",
                "accent_color": "#000000",
                "secondary_color": "#111111",
            }
        ),
        encoding="utf-8",
    )
    local = load_brand_theme("bernardes_ai", search_from=local_dir)
    assert local.name == "local"
    # Explicit path beats the local brand_theme.json.
    explicit = load_brand_theme("bernardes_ai", theme_path=custom, search_from=local_dir)
    assert explicit.name == "custom"


def test_mask_secret_shapes() -> None:
    assert mask_secret("") == ""
    assert mask_secret("short") == "****"
    assert mask_secret("12345678") == "****"
    assert mask_secret("abcdefghij") == "abcd...ghij"


def test_upsert_env_key_preserves_comments_and_order(
    tmp_path: Path,
) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "# segredos\nKEY_ONE=old\n\nKEY_TWO=keep-me\n",
        encoding="utf-8",
    )
    upsert_env_key(env_path, "KEY_ONE", "new-value")
    text = env_path.read_text(encoding="utf-8")
    assert "# segredos" in text
    assert "KEY_ONE=new-value" in text
    assert "KEY_TWO=keep-me" in text
    assert text.index("KEY_ONE") < text.index("KEY_TWO")

    upsert_env_key(env_path, "KEY_THREE", "appended")
    text = env_path.read_text(encoding="utf-8")
    assert "KEY_THREE=appended" in text

    upsert_env_key(env_path, "KEY_TWO", "")
    text = env_path.read_text(encoding="utf-8")
    assert "KEY_TWO=\n" in text

    with pytest.raises(ValueError, match="invalid_env_value"):
        upsert_env_key(env_path, "KEY_ONE", "bad\nvalue")
    with pytest.raises(ValueError, match="invalid_env_key"):
        upsert_env_key(env_path, "BAD-KEY", "value")


def test_resolve_workspace_env_path_prefers_existing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("A=1\n", encoding="utf-8")
    assert resolve_workspace_env_path() == (tmp_path / ".env").resolve()


def test_search_cache_hit_expiry_and_corruption(
    tmp_path: Path,
) -> None:
    cache = SearchCache(tmp_path / "cache", ttl_sec=60.0)
    assert cache.get("broll", "ocean") is None
    cache.set("broll", "ocean", [{"candidate_id": "x"}])
    assert cache.get("broll", "ocean") == [{"candidate_id": "x"}]

    payload = json.loads(cache.cache_path.read_text(encoding="utf-8"))
    payload["entries"]["broll:ocean"]["saved_at"] = time.time() - 7200
    cache.cache_path.write_text(json.dumps(payload), encoding="utf-8")
    assert cache.get("broll", "ocean") is None

    cache.cache_path.write_text("not json", encoding="utf-8")
    assert cache.get("broll", "ocean") is None
    fresh = SearchCache(tmp_path / "cache", ttl_sec=60.0)
    fresh.set("broll", "city", [{"candidate_id": "y"}])
    assert fresh.get("broll", "city") == [{"candidate_id": "y"}]


def test_dashboard_html_lists_artifacts(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "video_final.kdenlive").write_text("<x/>", encoding="utf-8")
    (out / "CREDITS.md").write_text("# creditos", encoding="utf-8")
    (out / "review.html").write_text("<html/>", encoding="utf-8")
    (out / "final_validation_report.json").write_text("{}", encoding="utf-8")
    (out / "motion_apply_result.json").write_text("{}", encoding="utf-8")
    short = out / "short_01"
    short.mkdir()
    (short / "short_01.kdenlive").write_text("<x/>", encoding="utf-8")
    (short / "qa_contact_sheet.png").write_bytes(b"png")
    (out / "qa_contact_sheet.png").write_bytes(b"png")
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "source_video": "/tmp/source<script>.mp4",
                "completed_stages": ["cut", "broll"],
                "manifests": {},
            }
        ),
        encoding="utf-8",
    )

    path = build_project_dashboard_html(out, job_state_path=job_path)

    assert path == out / "dashboard.html"
    html_text = path.read_text(encoding="utf-8")
    assert "video_final.kdenlive" in html_text
    assert "CREDITS.md" in html_text
    assert "review.html" in html_text
    assert "short_01" in html_text
    assert "qa_contact_sheet.png" in html_text
    assert "<script>" not in html_text
    assert "http://" not in html_text and "https://" not in html_text


def test_clean_project_cache_dry_run_and_real(tmp_path: Path) -> None:
    out = tmp_path / "out"
    manifests = out / "manifests"
    manifests.mkdir(parents=True)
    pool = out / "broll_pool"
    pool.mkdir()
    (pool / "used.mp4").write_bytes(b"used")
    (pool / "unused.mp4").write_bytes(b"unused")
    (pool / "broll_catalog.json").write_text("{}", encoding="utf-8")
    (out / ".leftover.tmp").write_bytes(b"tmp")
    (manifests / "broll.json").write_text(
        json.dumps({"assets": [{"path": str((pool / "used.mp4").resolve())}]}),
        encoding="utf-8",
    )

    dry = clean_project_cache(out, dry_run=True)
    assert dry["dry_run"] is True
    assert (pool / "unused.mp4").is_file()
    assert "broll_pool/unused.mp4" in dry["removed"]

    clean_project_cache(out)
    assert not (pool / "unused.mp4").exists()
    assert not (out / ".leftover.tmp").exists()
    assert (pool / "used.mp4").is_file()
    assert (pool / "broll_catalog.json").is_file()

    with pytest.raises(FileNotFoundError, match="manifests_not_found"):
        clean_project_cache(tmp_path / "no manifests")


def test_cli_themes_dashboard_clean_cache(tmp_path: Path) -> None:
    out = tmp_path / "cli out"
    out.mkdir()
    themes = subprocess.run(
        ["uv", "run", "vf-core", "themes"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert themes.returncode == 0, themes.stderr
    payload = json.loads(themes.stdout)
    assert payload["ok"] is True
    assert payload["count"] == 3

    dashboard = subprocess.run(
        ["uv", "run", "vf-core", "dashboard", str(out)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert dashboard.returncode == 0, dashboard.stderr
    assert (out / "dashboard.html").is_file()

    clean = subprocess.run(
        ["uv", "run", "vf-core", "clean-cache", str(out)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert clean.returncode == 1
    clean_payload = json.loads(clean.stdout)
    assert clean_payload["ok"] is False
    assert clean_payload["error_code"] == "manifests_not_found"
    assert vf_core.__version__ == "1.20.0"


def test_clean_project_cache_normcase_varied_case(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Simulate Windows semantics on POSIX: normcase folds case.
    monkeypatch.setattr(os.path, "normcase", lambda value: str(value).lower())
    out = tmp_path / "out"
    manifests = out / "manifests"
    manifests.mkdir(parents=True)
    pool = out / "broll_pool"
    pool.mkdir()
    used = pool / "Used.MP4"
    used.write_bytes(b"used")
    (pool / "unused.mp4").write_bytes(b"unused")
    (manifests / "broll.json").write_text(
        json.dumps({"assets": [{"path": str((pool / "used.mp4").resolve())}]}),
        encoding="utf-8",
    )
    result = clean_project_cache(out)
    assert used.is_file()
    assert not (pool / "unused.mp4").exists()
    assert result["removed"] == ["broll_pool/unused.mp4"]


def test_search_cache_pruning_and_mtime_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.workspace as workspace_module

    cache_dir = tmp_path / "cache"
    cache = SearchCache(cache_dir, ttl_sec=60.0)
    cache.set("ns", "old", [{"candidate_id": "old"}])
    payload = json.loads(cache.cache_path.read_text(encoding="utf-8"))
    payload["entries"]["ns:old"]["saved_at"] -= 7200
    cache.cache_path.write_text(json.dumps(payload), encoding="utf-8")
    cache.set("ns", "fresh", [{"candidate_id": "fresh"}])
    reloaded = json.loads(cache.cache_path.read_text(encoding="utf-8"))
    assert "ns:old" not in reloaded["entries"]
    assert "ns:fresh" in reloaded["entries"]

    loads = {"count": 0}
    original_loads = json.loads

    def counting_loads(text, *args, **kwargs):
        loads["count"] += 1
        return original_loads(text, *args, **kwargs)

    monkeypatch.setattr(workspace_module.json, "loads", counting_loads)
    stat_before = cache.cache_path.stat()
    assert cache.get("ns", "fresh") == [{"candidate_id": "fresh"}]
    assert loads["count"] == 0
    # External rewrite with identical size + restored mtime: the
    # in-memory snapshot must still be served without re-reading.
    original_text = cache.cache_path.read_text(encoding="utf-8")
    mutated = original_text.replace("fresh", "XXXXX")
    assert len(mutated) == len(original_text)
    cache.cache_path.write_text(mutated, encoding="utf-8")
    os.utime(
        cache.cache_path,
        ns=(stat_before.st_atime_ns, stat_before.st_mtime_ns),
    )
    assert cache.get("ns", "fresh") == [{"candidate_id": "fresh"}]
    assert loads["count"] == 0
    # A changed mtime invalidates the snapshot and forces a reload.
    os.utime(
        cache.cache_path,
        ns=(
            stat_before.st_atime_ns,
            stat_before.st_mtime_ns + 1_000_000,
        ),
    )
    assert cache.get("ns", "fresh") is None
    assert loads["count"] >= 1


def test_theme_parity_between_builtins_and_repo_files() -> None:
    fixtures_root = Path(__file__).resolve().parent / "fixtures"
    for name in ("bernardes_ai", "canal_principal"):
        from_file = _load_theme_file(fixtures_root / "themes" / f"{name}.json")
        assert _BUILTIN_THEMES[name] == from_file
        assert load_brand_theme(name) == from_file


def test_task_progress_concurrent_updates(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from vf_core.progress import TaskProgress

    progress = TaskProgress(tmp_path, "render", 200)

    def work(worker: int) -> None:
        for step in range(25):
            progress.update(worker * 25 + step, "concurrent")

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(work, range(8)))
    payload = json.loads((tmp_path / "progress.json").read_text(encoding="utf-8"))
    assert payload["stage"] == "render"
    assert 0 <= int(payload["current"]) <= 200
    progress.done("ok")
    assert list(tmp_path.glob("*.tmp")) == []


def test_search_cache_concurrent_threads_no_corruption(
    tmp_path: Path,
) -> None:
    from concurrent.futures import ThreadPoolExecutor

    cache = SearchCache(tmp_path / "cache", ttl_sec=3600.0)

    def work(index: int) -> list[dict[str, object]] | None:
        cache.set("ns", f"key-{index}", [{"candidate_id": f"c{index}"}])
        return cache.get("ns", f"key-{index}")

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(work, range(32)))
    for index, items in enumerate(results):
        assert items == [{"candidate_id": f"c{index}"}]
    payload = json.loads(cache.cache_path.read_text(encoding="utf-8"))
    assert len(payload["entries"]) == 32
    cache.cache_path.unlink()
    assert cache.get("ns", "key-0") is None


def test_clean_project_cache_fails_closed_on_corrupt_manifest(
    tmp_path: Path,
) -> None:
    out = tmp_path / "out"
    manifests = out / "manifests"
    manifests.mkdir(parents=True)
    pool = out / "broll_pool"
    pool.mkdir()
    unused = pool / "unused.mp4"
    unused.write_bytes(b"unused")
    (manifests / "broll.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid_manifest_json"):
        clean_project_cache(out)
    assert unused.is_file()


def test_fold_text_strips_accents_and_case() -> None:
    import vf_core

    assert vf_core.fold_text("Ação Épica") == "acao epica"
    assert vf_core.fold_text("") == ""
    assert vf_core.fold_text(None) == ""  # type: ignore[arg-type]


def test_scene_map_classify_four_corner_pip() -> None:
    from vf_core.scene_map import _classify_segment

    for cx, cy in ((0.15, 0.20), (0.88, 0.20), (0.15, 0.80), (0.88, 0.80)):
        in_corner, is_screen = _classify_segment(
            cx=cx,
            cy=cy,
            bw=0.12,
            has_face=True,
            edge_density=0.0,
        )
        assert in_corner is True
        assert is_screen is True
    in_corner, is_screen = _classify_segment(
        cx=0.88,
        cy=0.50,
        bw=0.12,
        has_face=True,
        edge_density=0.0,
    )
    assert in_corner is False
    assert is_screen is False


def test_channel_profile_parity_and_precedence(
    tmp_path: Path,
) -> None:
    from vf_core.profiles import (
        ChannelProfile,
        list_channel_profiles,
        load_channel_profile,
    )

    fixtures_root = Path(__file__).resolve().parent / "fixtures"
    builtins = {p.name: p for p in list_channel_profiles()}
    for name in (
        "bernardes_ai",
        "canal_principal",
        "paula_simples",
        "paula_full",
        "dark_channel",
        "tech_demo",
        "news_rapido",
        "aula_limpa",
    ):
        from_file = load_channel_profile(
            name, profile_path=fixtures_root / "channels" / f"{name}.json"
        )
        assert from_file == builtins[name]
        assert load_channel_profile(name) == from_file

    expected_caption_profiles = {
        "default": ("media", "bottom"),
        "bernardes_ai": ("media", "bottom"),
        "canal_principal": ("media", "bottom"),
        "paula_simples": ("media", "bottom"),
        "paula_full": ("media", "bottom"),
        "tech_demo": ("media", "bottom"),
        "aula_limpa": ("media", "bottom"),
        "news_rapido": ("media", "bottom"),
        "dark_channel": ("media", "bottom"),
    }
    for profile_name, (size, position) in expected_caption_profiles.items():
        builtin = builtins[profile_name]
        assert builtin.caption_size == size
        assert builtin.caption_position == position
        loaded = load_channel_profile(profile_name)
        assert loaded.caption_size == size
        assert loaded.caption_position == position
        if profile_name != "default":
            raw = json.loads(
                (fixtures_root / "channels" / f"{profile_name}.json").read_text(encoding="utf-8")
            )
            assert raw["caption_size"] == size
            assert raw["caption_position"] == position

    custom = tmp_path / "custom.json"
    custom.write_text(
        json.dumps({"name": "custom", "theme": "canal_principal"}),
        encoding="utf-8",
    )
    loaded = load_channel_profile("bernardes_ai", profile_path=custom)
    assert loaded.theme == "canal_principal"

    local_dir = tmp_path / "proj"
    local_dir.mkdir()
    (local_dir / "channel_profile.json").write_text(
        json.dumps({"name": "local", "caption_preset": "yt_clean"}),
        encoding="utf-8",
    )
    local = load_channel_profile("bernardes_ai", search_from=local_dir)
    assert local.caption_preset == "yt_clean"

    with pytest.raises(ValueError, match="unknown_channel_profile"):
        load_channel_profile("canal_inexistente")
    with pytest.raises(ValueError, match="invalid_broll_duration_bounds"):
        ChannelProfile(
            name="bad",
            broll_min_duration_sec=6.0,
            broll_max_duration_sec=2.0,
        )


def test_build_youtube_upload_md_and_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_core.cli import main as cli_main
    from vf_core.workspace import build_youtube_upload_md

    (tmp_path / "CREDITS.md").write_text("# Créditos\n\n- Alguém\n", encoding="utf-8")
    transcript = {
        "edited_duration_sec": 600.0,
        "sentences": [
            {
                "edited_start_sec": index * 100.0,
                "edited_end_sec": index * 100.0 + 10.0,
                "text": f"Frase longa numero {index} sobre tecnologia",
            }
            for index in range(6)
        ],
    }
    transcript_path = tmp_path / "edited_transcript.json"
    transcript_path.write_text(json.dumps(transcript), encoding="utf-8")
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps({"edited_transcript_path": str(transcript_path)}),
        encoding="utf-8",
    )
    path = build_youtube_upload_md(tmp_path, job_state_path=job_path)
    document = path.read_text(encoding="utf-8")
    assert document.startswith("# Upload — YouTube")
    assert "- 00:00 Início" in document
    assert "## Créditos" in document
    assert "Alguém" in document or "Algu" in document

    dashboard = build_project_dashboard_html(tmp_path)
    assert "YOUTUBE_UPLOAD.md" in dashboard.read_text(encoding="utf-8")

    assert cli_main(["profiles"]) == 0
    profiles_payload = json.loads(capsys.readouterr().out)
    assert profiles_payload["ok"] is True
    assert profiles_payload["count"] == 9
    assert cli_main(["youtube-pack", str(tmp_path)]) == 0
    pack_payload = json.loads(capsys.readouterr().out)
    assert pack_payload["ok"] is True


def test_write_text_atomic_retries_on_permission_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os as _os

    from vf_core.workspace import write_text_atomic

    target = tmp_path / "out.txt"
    original_replace = _os.replace
    attempts = {"count": 0}

    def flaky_replace(src, dst):
        attempts["count"] += 1
        if attempts["count"] <= 2:
            raise PermissionError(5, "Access is denied")
        return original_replace(src, dst)

    monkeypatch.setattr(_os, "replace", flaky_replace)
    write_text_atomic(target, "hello")
    assert target.read_text(encoding="utf-8") == "hello"
    assert attempts["count"] == 3
    assert list(tmp_path.glob("*.tmp")) == []


def test_task_progress_survives_persistent_permission_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os as _os

    from vf_core.progress import TaskProgress

    def always_denied(_src, _dst):
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(_os, "replace", always_denied)
    progress = TaskProgress(tmp_path, "render", 10)
    progress.update(5, "halfway")  # must not raise
    assert progress._last_write_error


def test_load_workspace_env_user_fallback_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.env import load_workspace_env, user_env_path

    home = tmp_path / "home"
    user_env = home / ".vf-studio" / ".env"
    user_env.parent.mkdir(parents=True)
    user_env.write_text(
        "SHARED_KEY=from_user\nLOCAL_KEY=user_value\n",
        encoding="utf-8",
    )
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / ".env").write_text("LOCAL_KEY=workspace_value\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SHARED_KEY", raising=False)
    monkeypatch.delenv("LOCAL_KEY", raising=False)
    assert user_env_path() == user_env
    loaded = load_workspace_env(search_from=workspace)
    assert "SHARED_KEY" in loaded
    assert os.environ["SHARED_KEY"] == "from_user"
    assert os.environ["LOCAL_KEY"] == "workspace_value"


def test_search_cache_multi_instance_preserves_entries(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import SearchCache

    cache_a = SearchCache(tmp_path)
    cache_b = SearchCache(tmp_path)
    cache_a.set("broll", "q1", [{"id": 1}])
    cache_b.set("audio", "q2", [{"id": 2}])
    assert cache_b.get("broll", "q1") == [{"id": 1}]
    assert cache_a.get("audio", "q2") == [{"id": 2}]
    payload = json.loads((tmp_path / "search_cache.json").read_text(encoding="utf-8"))
    assert "broll:q1" in payload["entries"]
    assert "audio:q2" in payload["entries"]


def test_clean_project_cache_bytes_and_assets_tmp(tmp_path: Path) -> None:
    out = tmp_path / "out"
    manifests = out / "manifests"
    manifests.mkdir(parents=True)
    pool = out / "broll_pool"
    pool.mkdir()
    (pool / "used.mp4").write_bytes(b"1234")
    (pool / "unused.mp4").write_bytes(b"123456")
    assets_tmp = out / "assets" / "motion" / ".leftover.tmp"
    assets_tmp.parent.mkdir(parents=True)
    assets_tmp.write_bytes(b"xy")
    cache_tmp = out / "cache" / "junk.tmp"
    cache_tmp.parent.mkdir(parents=True, exist_ok=True)
    cache_tmp.write_bytes(b"z")
    (manifests / "broll.json").write_text(
        json.dumps({"assets": [{"path": str((pool / "used.mp4").resolve())}]}),
        encoding="utf-8",
    )
    result = clean_project_cache(out)
    assert result["freed_bytes"] == 6 + 2 + 1
    assert result["remaining_bytes"] == 4
    assert not assets_tmp.exists()
    assert not cache_tmp.exists()
    assert (pool / "used.mp4").is_file()


def test_chapter_title_word_boundary() -> None:
    from vf_core.workspace import _chapter_title

    long_text = (
        "uma frase muito longa sobre tecnologia e mercado "
        "que continua com mais detalhes importantes agora"
    )
    title = _chapter_title(long_text)
    assert len(title) <= 60
    assert long_text.startswith(title)
    assert title.split()[-1].casefold().strip(",;:") not in {
        "de",
        "da",
        "do",
        "e",
        "em",
        "para",
        "com",
        "que",
    }
    assert not title.endswith((",", ";", ":"))
    # Short titles untouched.
    assert _chapter_title("curto e direto") == "curto e direto"
    assert (
        _chapter_title("Frase limpa com ponto final.")
        == "Frase limpa com ponto final"
    )
    assert "..." not in _chapter_title("Titulo com reticencias ...")


def test_extract_chapters_rejects_fragments_and_selects_clean_adjacent(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import extract_chapters_from_job

    transcript_path = tmp_path / "edited_transcript.json"
    transcript_path.write_text(
        json.dumps(
            {
                "edited_duration_sec": 600.0,
                "sentences": [
                    {"edited_start_sec": 0.0, "text": "Abertura do vídeo"},
                    {"edited_start_sec": 140.0, "text": "Que são deixar..."},
                    {
                        "edited_start_sec": 150.0,
                        "text": "Como configurar o ambiente local",
                    },
                    {"edited_start_sec": 230.0, "text": "Deep."},
                    {
                        "edited_start_sec": 250.0,
                        "text": "Revisão completa dos resultados do projeto",
                    },
                    {"edited_start_sec": 330.0, "text": "Com..."},
                    {
                        "edited_start_sec": 345.0,
                        "text": "Exportação final e validação do release",
                    },
                    {"edited_start_sec": 430.0, "text": "Riot"},
                    {"edited_start_sec": 480.0, "text": "Sim."},
                ],
            }
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "job_id": "chapter-hygiene",
                "project_dir": str(tmp_path),
                "source_video": str(tmp_path / "source.mp4"),
                "edited_transcript_path": str(transcript_path),
            }
        ),
        encoding="utf-8",
    )
    chapters = extract_chapters_from_job(job_path)
    assert chapters[0] == ("00:00", "Início")
    titles = [title for _stamp, title in chapters]
    for bad in ("Deep.", "Com...", "Riot", "Que são deixar..."):
        assert all(bad not in title for title in titles)
    assert ("02:30", "Como configurar o ambiente local") in chapters
    assert (
        "04:10",
        "Revisão completa dos resultados do projeto",
    ) in chapters
    assert (
        "05:45",
        "Exportação final e validação do release",
    ) in chapters
    assert ("07:10", "Parte 4 — Continuação") in chapters
    for _stamp, title in chapters[1:]:
        assert "..." not in title
        assert len(title.split()) >= 3 or title.startswith("Parte ")


def test_extract_chapters_emits_part_fallback_for_only_fragments(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import extract_chapters_from_job

    transcript_path = tmp_path / "edited_transcript.json"
    transcript_path.write_text(
        json.dumps(
            {
                "edited_duration_sec": 300.0,
                "sentences": [
                    {"edited_start_sec": 0.0, "text": "Abertura"},
                    {"edited_start_sec": 120.0, "text": "Deep."},
                    {"edited_start_sec": 121.0, "text": "Sim."},
                ],
            }
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "job_id": "chapter-fallback",
                "project_dir": str(tmp_path),
                "source_video": str(tmp_path / "source.mp4"),
                "edited_transcript_path": str(transcript_path),
            }
        ),
        encoding="utf-8",
    )
    chapters = extract_chapters_from_job(job_path)
    assert chapters == [("00:00", "Início"), ("02:00", "Parte 1 — Continuação")]


def test_load_workspace_env_empty_local_filled_from_user(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.env import load_workspace_env

    home = tmp_path / "home"
    user_env = home / ".vf-studio" / ".env"
    user_env.parent.mkdir(parents=True)
    user_env.write_text(
        "SHARED_KEY=user_value\nONLY_USER=user_only\n",
        encoding="utf-8",
    )
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / ".env").write_text("SHARED_KEY=\nLOCAL_ONLY=local\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    for key in ("SHARED_KEY", "ONLY_USER", "LOCAL_ONLY"):
        monkeypatch.delenv(key, raising=False)
    load_workspace_env(search_from=workspace)
    # Empty local value must not shadow the persistent user value.
    assert os.environ["SHARED_KEY"] == "user_value"
    assert os.environ["ONLY_USER"] == "user_only"
    assert os.environ["LOCAL_ONLY"] == "local"


def test_load_channel_profile_relative_path_vs_search_from(
    tmp_path: Path,
) -> None:
    from vf_core.profiles import load_channel_profile

    profile_path = tmp_path / "meu" / "perfil.json"
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    profile_path.write_text(
        json.dumps({"name": "meu", "theme": "bernardes_ai"}),
        encoding="utf-8",
    )
    loaded = load_channel_profile(profile_path=Path("meu/perfil.json"), search_from=tmp_path)
    assert loaded.name == "meu"
    assert loaded.theme == "bernardes_ai"


def test_approved_media_resolution_and_listing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.approved_media import (
        default_approved_root,
        list_approved_media,
        resolve_approved_dir,
    )

    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("VF_STUDIO_APPROVED_DIR", raising=False)
    ws = tmp_path / "ws"
    (ws / "approved" / "sfx").mkdir(parents=True)
    (ws / "approved" / "sfx" / "whoosh.wav").write_bytes(b"audio")
    (ws / "approved" / "sfx" / "notes.txt").write_text("ignore", encoding="utf-8")
    (ws / "approved" / "sfx" / ".hidden.wav").write_bytes(b"hidden")
    (ws / "approved" / "sfx" / "empty.wav").write_bytes(b"")
    (ws / "approved" / "music").mkdir(parents=True)
    (ws / "approved" / "music" / "bed.mp3").write_bytes(b"music")
    (ws / "approved" / "broll").mkdir(parents=True)
    (ws / "approved" / "broll" / "clip.mp4").write_bytes(b"video")
    (ws / "approved" / "broll" / "img.png").write_bytes(b"image")

    assert resolve_approved_dir("sfx", explicit_dir="/tmp/explicit") == Path("/tmp/explicit")
    env_root = tmp_path / "envroot"
    monkeypatch.setenv("VF_STUDIO_APPROVED_DIR", str(env_root))
    assert resolve_approved_dir("music") == env_root / "music"
    monkeypatch.delenv("VF_STUDIO_APPROVED_DIR", raising=False)
    assert resolve_approved_dir("sfx", search_from=ws) == ws / "approved" / "sfx"
    assert (
        resolve_approved_dir("sfx", search_from=tmp_path / "nowhere")
        == default_approved_root() / "sfx"
    )

    assert [p.name for p in list_approved_media("sfx", search_from=ws)] == ["whoosh.wav"]
    assert [p.name for p in list_approved_media("broll", search_from=ws, media_filter="video")] == [
        "clip.mp4"
    ]
    assert list_approved_media("music", explicit_dir="/tmp/nao-existe") == []


def test_clean_project_cache_retention_reason(tmp_path: Path) -> None:
    from vf_core.workspace import clean_project_cache

    out = tmp_path / "out"
    manifests = out / "manifests"
    manifests.mkdir(parents=True)
    (manifests / "broll.json").write_text(json.dumps({"assets": []}), encoding="utf-8")
    result = clean_project_cache(out)
    assert result["retention_reason"] == "retained_referenced_or_processed_assets"
    assert "assets/" in result["pool_vs_assets_note"]


def _thumb_test_video(tmp_path: Path) -> Path:
    from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe

    output = tmp_path / "thumb_src.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=30:duration=4",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(output),
        ],
        timeout=60.0,
        stage="thumb_test_video",
    )
    return output


def test_extract_thumbnail_candidates(tmp_path: Path) -> None:
    from PIL import Image

    video = _thumb_test_video(tmp_path)
    result = vf_core.extract_thumbnail_candidates(video, tmp_path / "out", count=3)
    assert result["ok"] is True
    assert len(result["thumbnails"]) == 3
    sheet = Path(result["sheet_path"])
    assert sheet.is_file()
    for thumb in result["thumbnails"]:
        with Image.open(thumb) as image:
            assert image.size == (1920, 1080)


def test_extract_thumbnail_candidates_short_video(
    tmp_path: Path,
) -> None:
    from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe

    output = tmp_path / "tiny.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=320x180:r=30:d=1",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(output),
        ],
        timeout=60.0,
        stage="thumb_tiny_video",
    )
    result = vf_core.extract_thumbnail_candidates(output, tmp_path / "out", count=5)
    assert result["ok"] is True
    assert 1 <= len(result["thumbnails"]) <= 5
    assert Path(result["sheet_path"]).is_file()


def test_dashboard_links_thumbnails_and_upload_md(
    tmp_path: Path,
) -> None:
    thumbs = tmp_path / "thumbnails"
    thumbs.mkdir(parents=True)
    sheet = thumbs / "thumbnails_sheet.png"
    sheet.write_bytes(b"png")
    short_dir = tmp_path / "short_01"
    short_dir.mkdir()
    (short_dir / "SHORTS_UPLOAD.md").write_text("# titulo\n", encoding="utf-8")
    dashboard = build_project_dashboard_html(tmp_path)
    content = dashboard.read_text(encoding="utf-8")
    assert "thumbnails_sheet.png" in content
    assert "SHORTS_UPLOAD.md" in content


@pytest.mark.skipif(shutil.which("melt") is None, reason="melt binary is not installed")
def test_kdenlive_thumbnails_skip_blocked_windows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.qa_sheet as qa_module
    from vf_core.contracts import (
        AssetEntry,
        JobState,
        StageManifest,
        write_json_atomic,
    )
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveProjectSpec,
        KdenliveTrackSpec,
        compile_kdenlive_project,
    )
    from vf_core.qa_sheet import _extract_thumbnails_from_project
    from vf_core.timeline_occupancy import load_timeline_occupancy

    video = _thumb_test_video(tmp_path)
    profile = KdenliveProfile(width=640, height=360, fps_num=30, fps_den=1)
    asset = KdenliveAsset(
        asset_id="source",
        path=str(video.resolve()),
        kind="video",
        duration_frames=180,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=180,
        av_group_key="cut-1",
    )
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    project = tmp_path / "proj.kdenlive"
    compile_kdenlive_project(spec, project)
    work = tmp_path / "job"
    work.mkdir()
    manifest = StageManifest(
        stage="broll",
        base_video=str(video.resolve()),
        assets=[
            AssetEntry(
                asset_id="b1",
                stage="broll",
                kind="video",
                path=str(video.resolve()),
                start_sec=0.0,
                end_sec=4.0,
                duration_sec=4.0,
                z_hint=10,
            )
        ],
        created_at_utc="2026-12-12T00:00:00Z",
    )
    manifest_path = work / "broll.json"
    write_json_atomic(manifest_path, manifest)
    job = JobState(
        job_id="thumb-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        manifests={"broll": str(manifest_path.resolve())},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    occupancy = load_timeline_occupancy(job_path)
    assert occupancy.is_blocked(1.0, 2.0, tracks=("V2",))
    requested: list[int] = []
    real_extract = qa_module._extract_frame_png

    def recording_extract(melt, proj, frame, dest, **kwargs):
        requested.append(int(frame))
        return real_extract(melt, proj, frame, dest, **kwargs)

    monkeypatch.setattr(qa_module, "_extract_frame_png", recording_extract)
    result = _extract_thumbnails_from_project(
        project,
        tmp_path / "out",
        count=2,
        job_state_path=job_path,
    )
    assert result["ok"] is True
    assert requested
    assert all(frame / 30.0 >= 4.0 for frame in requested)


def test_collect_referenced_media_paths_recursive(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import collect_referenced_media_paths

    pool = tmp_path / "broll_pool"
    pool.mkdir(parents=True)
    shared = pool / "pixabay-video-30870.mp4"
    shared.write_bytes(b"shared")
    short_dir = tmp_path / "short_02"
    short_dir.mkdir()
    (short_dir / "short_02.kdenlive").write_text(
        '<playlist><property name="resource">'
        "../broll_pool\\pixabay-video-30870.mp4"
        "</property></playlist>",
        encoding="utf-8",
    )
    paths, names = collect_referenced_media_paths(tmp_path)
    assert str(shared.resolve()).casefold() in paths
    assert "pixabay-video-30870.mp4" in names


def test_clean_project_cache_preserves_short_referenced(
    tmp_path: Path,
) -> None:
    pool = tmp_path / "broll_pool"
    pool.mkdir(parents=True)
    (pool / "used_by_short.mp4").write_bytes(b"used")
    (pool / "orphan.mp4").write_bytes(b"orphan")
    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir()
    (manifests_dir / "broll.json").write_text(json.dumps({"assets": []}), encoding="utf-8")
    short_dir = tmp_path / "short_02"
    short_dir.mkdir()
    (short_dir / "short_02.kdenlive").write_text(
        '<property name="resource">../broll_pool/used_by_short.mp4</property>',
        encoding="utf-8",
    )
    result = clean_project_cache(tmp_path)
    assert (pool / "used_by_short.mp4").is_file()
    assert not (pool / "orphan.mp4").exists()
    assert "broll_pool/orphan.mp4" in result["removed"]
    assert result["kept_referenced_count"] == 1


def test_refresh_downstream_stages_replays_and_clears(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import ast

    from vf_core import workspace as workspace_module
    from vf_core.contracts import JobState, read_json_model, write_json_atomic
    from vf_core.workspace import refresh_downstream_stages

    monkeypatch.setattr(
        workspace_module,
        "_refresh_command",
        lambda stage, job_path: [f"vf-{stage}", "replay", str(job_path)],
    )

    work = tmp_path / "proj"
    manifests = work / "manifests"
    manifests.mkdir(parents=True)
    manifest_paths: dict[str, str] = {}
    for stage in ("audio", "captions"):
        path = manifests / f"{stage}.json"
        path.write_text(
            json.dumps(
                {
                    "stage": stage,
                    "base_video": "/tmp/source.mp4",
                    "assets": [],
                    "kdenlive_path": "",
                    "created_at_utc": "2026-01-01T00:00:00Z",
                    "meta": {"replay_spec": {"stage": stage}},
                }
            ),
            encoding="utf-8",
        )
        manifest_paths[stage] = str(path)
    job = JobState(
        job_id="refresh-job",
        project_dir=str(work),
        source_video="/tmp/source.mp4",
        stale_stages=["audio", "captions"],
        manifests=manifest_paths,
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)

    calls: list[list[str]] = []

    def fake_runner(command: list[str]) -> object:
        calls.append(list(command))
        return subprocess.CompletedProcess(command, 0)

    result = refresh_downstream_stages(job_path, runner=fake_runner)
    assert result["ok"] is True
    assert result["refreshed"] == ["audio", "captions"]
    assert result["remaining_stale"] == []
    assert len(calls) == 2
    assert "vf-audio" in calls[0] and "replay" in calls[0]
    assert "vf-captions" in calls[1] and "replay" in calls[1]
    updated = read_json_model(job_path, JobState)
    assert updated.stale_stages == []

    calls.clear()
    idle = refresh_downstream_stages(job_path, runner=fake_runner)
    assert idle == {
        "ok": True,
        "refreshed": [],
        "skipped": [],
        "remaining_stale": [],
    }
    assert calls == []

    # Missing replay_spec: skipped with reason, runner untouched.
    (manifests / "captions.json").write_text(
        json.dumps(
            {
                "stage": "captions",
                "base_video": "/tmp/source.mp4",
                "assets": [],
                "kdenlive_path": "",
                "created_at_utc": "2026-01-01T00:00:00Z",
                "meta": {},
            }
        ),
        encoding="utf-8",
    )
    job = job.model_copy(update={"stale_stages": ["captions"]})
    write_json_atomic(job_path, job)
    missing = refresh_downstream_stages(job_path, runner=fake_runner)
    assert missing["refreshed"] == []
    assert missing["skipped"] == [{"stage": "captions", "reason": "replay_spec_missing"}]
    assert missing["remaining_stale"] == ["captions"]
    assert calls == []

    # Decoupled: workspace never imports sibling packages.
    tree = ast.parse(Path(vf_core.workspace.__file__).read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            if node.module:
                imported.add(node.module.split(".", 1)[0])
    assert not imported.intersection(
        {"vf_audio", "vf_captions", "vf_broll", "vf_cut", "vf_shorts", "vf_motion"}
    )


def test_video_fingerprint_and_clone_cached_base_job(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time as _time

    from vf_core.video_cache import (
        clone_cached_base_job,
        compute_video_fingerprint,
        record_base_export,
        resolve_video_cache_dir,
    )

    monkeypatch.setenv("VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "shared"))
    video = tmp_path / "source.mp4"
    video.write_bytes(b"x" * 200_000)
    first = compute_video_fingerprint(video)
    assert len(first) == 64
    assert compute_video_fingerprint(video) == first
    with video.open("ab") as handle:
        handle.write(b"y")
    changed = compute_video_fingerprint(video)
    assert changed != first

    cache_dir = resolve_video_cache_dir(video)
    base_export = cache_dir / "base_export"
    base_export.mkdir(parents=True)
    for name in (
        "base_timeline.json",
        "edited_transcript.json",
        "source_transcript.json",
        "edited_audio_envelope.json",
        "scene_map.json",
    ):
        (base_export / name).write_text("{}", encoding="utf-8")
    (base_export / "edited_script.txt").write_text("roteiro editado", encoding="utf-8")
    record_base_export(
        cache_dir,
        video_fingerprint=changed,
        aggressiveness="tight",
        cut_mode="hard",
        verify_passed=True,
        base_export_dir=base_export,
    )
    output = tmp_path / "dark_out"
    started = _time.perf_counter()
    result = clone_cached_base_job(video, output, channel_profile="dark_channel")
    elapsed = _time.perf_counter() - started
    assert result["hit"] is True
    assert result["ok"] is True
    assert elapsed < 0.5
    job_path = output / "_dados" / "state" / "source_job_state.json"
    assert job_path.is_file()
    from vf_core.contracts import JobState as _JobState
    from vf_core.contracts import read_json_model as _read_model

    job = _read_model(job_path, _JobState)
    assert job.channel_profile == "dark_channel"
    assert job.hide_v1 is True
    assert job.layout_version == 2
    assert job.video_fingerprint == changed
    assert (output / "_dados" / "state" / "base_timeline.json").is_file()
    assert (output / "_dados" / "relatorios" / "edited_script.txt").is_file()

    miss = clone_cached_base_job(
        video,
        tmp_path / "other_out",
        channel_profile="dark_channel",
        aggressiveness="balanced",
    )
    assert miss["hit"] is False
    assert miss["reason"] == "cache_miss"


def test_tidy_project_output_and_record_stage_metric(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import (
        record_stage_metric,
        tidy_project_output,
    )

    out = tmp_path / "proj"
    out.mkdir()
    (out / "teste_final.kdenlive").write_text("<mlt/>", encoding="utf-8")
    (out / "extra.kdenlive").write_text("<mlt/>", encoding="utf-8")
    (out / "job_state.json").write_text("{}", encoding="utf-8")
    (out / "review.html").write_text("<html/>", encoding="utf-8")
    (out / "qa_contact_sheet.png").write_bytes(b"png")
    (out / "CREDITS.md").write_text("# créditos", encoding="utf-8")
    short_dir = out / "short_01"
    short_dir.mkdir()
    (short_dir / "short_01.kdenlive").write_text("<mlt/>", encoding="utf-8")
    result = tidy_project_output(out)
    assert result["ok"] is True
    root_files = {path.name for path in out.iterdir() if path.is_file()}
    assert root_files == {"teste_final.kdenlive"}
    assert (short_dir / "short_01.kdenlive").is_file()
    assert (out / "_dados" / "state" / "job_state.json").is_file()
    assert (out / "_dados" / "revisao" / "review.html").is_file()
    assert (out / "_dados" / "revisao" / "qa_contact_sheet.png").is_file()
    assert (out / "_dados" / "relatorios" / "CREDITS.md").is_file()
    assert (out / "_dados" / "intermediarios" / "extra.kdenlive").is_file()

    record_stage_metric(out, "cut", 1.5)
    metrics = record_stage_metric(out, "cut", 2.5)
    assert metrics["stages"]["cut"]["elapsed_sec"] == 4.0
    assert metrics["stages"]["cut"]["count"] == 2
    metrics_path = out / "_dados" / "state" / "run_metrics.json"
    on_disk = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert on_disk["stages"]["cut"]["count"] == 2
    dashboard = build_project_dashboard_html(out)
    dashboard_text = dashboard.read_text(encoding="utf-8")
    assert "Tempo por Estágio" in dashboard_text
    assert "cut" in dashboard_text
    assert "4.000" in dashboard_text
    assert "<td>2</td>" in dashboard_text

    metrics_path.write_text("{corrupt-json", encoding="utf-8")
    corrupt_dashboard = build_project_dashboard_html(out)
    assert corrupt_dashboard.is_file()
    assert "Tempo por Estágio" not in corrupt_dashboard.read_text(
        encoding="utf-8"
    )
    metrics_path.unlink()
    missing_dashboard = build_project_dashboard_html(out)
    assert missing_dashboard.is_file()
    assert "Tempo por Estágio" not in missing_dashboard.read_text(
        encoding="utf-8"
    )


def test_tidy_project_output_guards_dry_run_and_protected_source(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_core.cli import main as cli_main
    from vf_core.workspace import tidy_project_output

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "opencode.json").write_text("{}", encoding="utf-8")
    (workspace / "AGENTS.md").write_text("# agents", encoding="utf-8")
    (workspace / "video_final.kdenlive").write_text("<mlt/>", encoding="utf-8")
    with pytest.raises(ValueError, match="unsafe_organize_target_workspace"):
        tidy_project_output(workspace)
    assert cli_main(["organize-output", str(workspace), "--dry-run"]) == 1
    error_payload = json.loads(capsys.readouterr().out)
    assert error_payload["ok"] is False
    assert error_payload["error_code"] == "unsafe_organize_target_workspace"

    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError, match="unsafe_organize_target_not_project"):
        tidy_project_output(empty)

    out = tmp_path / "proj"
    out.mkdir()
    video = out / "source_video.mp4"
    video.write_bytes(b"source")
    (out / "proj_final.kdenlive").write_text("<mlt/>", encoding="utf-8")
    (out / "review.html").write_text("<html/>", encoding="utf-8")
    (out / "VF_CUT_GUIDE.md").write_text("# guide", encoding="utf-8")
    (out / "job_state.json").write_text(
        json.dumps({"source_video": str(video)}),
        encoding="utf-8",
    )
    dry = tidy_project_output(out, dry_run=True)
    assert dry["ok"] is True
    assert dry["dry_run"] is True
    assert "review.html" in dry["would_move"]
    assert "job_state.json" in dry["would_move"]
    assert "source_video.mp4" in dry["protected_skipped"]
    assert "VF_CUT_GUIDE.md" in dry["protected_skipped"]
    assert "proj_final.kdenlive" in dry["kept_root"]
    assert not (out / "_dados").exists()
    assert video.is_file()
    assert (out / "review.html").is_file()
    assert (out / "job_state.json").is_file()

    assert cli_main(["organize-output", str(out), "--dry-run"]) == 0
    cli_dry = json.loads(capsys.readouterr().out)
    assert cli_dry["dry_run"] is True
    assert "review.html" in cli_dry["would_move"]
    assert not (out / "_dados").exists()

    result = tidy_project_output(out)
    assert result["ok"] is True
    assert result["dry_run"] is False
    assert video.is_file()
    assert "source_video.mp4" in result["protected_skipped"]
    assert "VF_CUT_GUIDE.md" in result["protected_skipped"]
    assert not (out / "_dados" / "intermediarios" / "source_video.mp4").exists()
    assert (out / "_dados" / "state" / "job_state.json").is_file()
    assert (out / "_dados" / "revisao" / "review.html").is_file()
    assert (out / "proj_final.kdenlive").is_file()


def test_video_fingerprint_full_file_streaming(tmp_path: Path) -> None:
    import hashlib

    from vf_core.video_cache import compute_video_fingerprint

    payload = bytes(range(256)) * 1200
    video = tmp_path / "source.mp4"
    video.write_bytes(payload)
    first = compute_video_fingerprint(video)
    assert first == hashlib.sha256(payload).hexdigest()
    assert len(first) == 64

    copied = tmp_path / "elsewhere" / "renamed.mp4"
    copied.parent.mkdir()
    copied.write_bytes(payload)
    os.utime(copied, ns=(123_000_000, 456_000_000))
    assert compute_video_fingerprint(copied) == first

    mutated = bytearray(payload)
    mutated[len(mutated) // 2] ^= 1
    video.write_bytes(bytes(mutated))
    assert compute_video_fingerprint(video) != first


def test_shared_cache_disabled_blocks_clone_and_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.video_cache import (
        clone_cached_base_job,
        is_shared_cache_disabled,
        resolve_video_cache_dir,
        update_video_cache_index,
    )

    monkeypatch.setenv("VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "shared"))
    video = tmp_path / "source.mp4"
    video.write_bytes(b"x" * 4096)
    cache_dir = resolve_video_cache_dir(video)

    for value in ("1", "true", "yes", "on", "TRUE"):
        monkeypatch.setenv("VF_STUDIO_DISABLE_SHARED_CACHE", value)
        assert is_shared_cache_disabled() is True
        result = clone_cached_base_job(video, tmp_path / "out")
        assert result["hit"] is False
        assert result["reason"] == "shared_cache_disabled"
        assert not cache_dir.exists()
        assert not (tmp_path / "out").exists()
        index = update_video_cache_index(cache_dir, {"bases": []})
        assert index["reason"] == "shared_cache_disabled"
        assert not cache_dir.exists()

    monkeypatch.setenv("VF_STUDIO_DISABLE_SHARED_CACHE", "0")
    assert is_shared_cache_disabled() is False


def test_prune_video_cache_dry_run_and_eviction(tmp_path: Path) -> None:
    import time as _time

    from vf_core.video_cache import prune_video_cache

    root = tmp_path / "_vf_cache"
    root.mkdir()
    old_entry = root / "old_aaa"
    (old_entry / "base_export").mkdir(parents=True)
    (old_entry / "base_export" / "x.bin").write_bytes(b"x" * 10)
    new_entry = root / "new_bbb"
    new_entry.mkdir()
    (new_entry / "cache_index.json").write_text("{}", encoding="utf-8")
    (new_entry / "a.bin").write_bytes(b"y" * 12)
    keep_dir = root / "keepme"
    keep_dir.mkdir()
    (keep_dir / "z.txt").write_text("z", encoding="utf-8")
    (root / "loose.txt").write_text("l", encoding="utf-8")
    old_mtime = _time.time() - 40 * 86400
    os.utime(old_entry, (old_mtime, old_mtime))

    dry = prune_video_cache(root, dry_run=True)
    assert dry == {
        "ok": True,
        "removed": ["old_aaa"],
        "kept": ["new_bbb"],
        "freed_bytes": 10,
        "remaining_bytes": 14,
    }
    assert old_entry.exists()

    real = prune_video_cache(root, dry_run=False)
    assert real["removed"] == ["old_aaa"]
    assert not old_entry.exists()
    assert new_entry.exists()
    assert keep_dir.exists()
    assert (root / "loose.txt").exists()

    missing = prune_video_cache(tmp_path / "does-not-exist")
    assert missing == {
        "ok": True,
        "removed": [],
        "kept": [],
        "freed_bytes": 0,
        "remaining_bytes": 0,
    }

    oversized = prune_video_cache(root, max_total_gb=1e-9)
    assert oversized["removed"] == ["new_bbb"]
    assert not new_entry.exists()
    assert keep_dir.exists()


def test_prune_media_pool_and_cli_include_pool(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_core.cli import main as cli_main
    from vf_core.video_cache import prune_media_pool

    empty = {
        "ok": True,
        "removed": [],
        "kept": [],
        "freed_bytes": 0,
        "remaining_bytes": 0,
    }
    assert prune_media_pool(tmp_path / "does-not-exist") == empty

    pool = tmp_path / "pool"
    (pool / "broll").mkdir(parents=True)
    (pool / "audio").mkdir(parents=True)
    other_dir = pool / "other"
    other_dir.mkdir()
    old_broll = pool / "broll" / "old.mp4"
    old_broll.write_bytes(b"x" * 10)
    new_audio = pool / "audio" / "new.wav"
    new_audio.write_bytes(b"y" * 12)
    other_file = other_dir / "old.mp4"
    other_file.write_bytes(b"z" * 9)
    loose = pool / "loose.bin"
    loose.write_bytes(b"l" * 7)
    old_mtime = time.time() - 40 * 86400
    for path in (old_broll, other_file, loose):
        os.utime(path, (old_mtime, old_mtime))

    dry = prune_media_pool(pool, dry_run=True)
    assert dry == {
        "ok": True,
        "removed": ["broll/old.mp4"],
        "kept": ["audio/new.wav"],
        "freed_bytes": 10,
        "remaining_bytes": 12,
    }
    assert old_broll.exists()

    oversized = prune_media_pool(pool, max_total_gb=1e-9, dry_run=True)
    assert oversized["removed"] == ["broll/old.mp4", "audio/new.wav"]
    assert oversized["kept"] == []
    assert oversized["freed_bytes"] == 22
    assert oversized["remaining_bytes"] == 0

    real = prune_media_pool(pool, dry_run=False)
    assert real["removed"] == ["broll/old.mp4"]
    assert not old_broll.exists()
    assert new_audio.exists()
    assert other_file.exists()
    assert loose.exists()

    cli_pool = tmp_path / "cli_pool"
    (cli_pool / "broll").mkdir(parents=True)
    (cli_pool / "audio").mkdir(parents=True)
    outside = cli_pool / "outside"
    outside.mkdir()
    cli_old = cli_pool / "broll" / "old.mp4"
    cli_old.write_bytes(b"a" * 5)
    cli_new = cli_pool / "audio" / "new.wav"
    cli_new.write_bytes(b"b" * 6)
    cli_outside = outside / "keep.mp4"
    cli_outside.write_bytes(b"c" * 4)
    os.utime(cli_old, (old_mtime, old_mtime))
    os.utime(cli_outside, (old_mtime, old_mtime))
    cache_root = tmp_path / "_vf_cache"
    cache_root.mkdir()
    monkeypatch.setenv("VF_STUDIO_MEDIA_POOL_DIR", str(cli_pool))

    assert cli_main(["cache-prune", str(cache_root), "--include-pool", "--dry-run"]) == 0
    dry_payload = json.loads(capsys.readouterr().out)
    assert dry_payload["ok"] is True
    assert dry_payload["media_pool"]["removed"] == ["broll/old.mp4"]
    assert dry_payload["media_pool"]["kept"] == ["audio/new.wav"]
    assert cli_old.exists()

    assert cli_main(["cache-prune", str(cache_root), "--include-pool"]) == 0
    real_payload = json.loads(capsys.readouterr().out)
    assert real_payload["media_pool"]["removed"] == ["broll/old.mp4"]
    assert not cli_old.exists()
    assert cli_new.exists()
    assert cli_outside.exists()


def test_channel_fixtures_match_repo_channels() -> None:
    fixtures_root = Path(__file__).resolve().parent / "fixtures" / "channels"
    repo_channels = Path(__file__).resolve().parents[3] / "channels"
    fixture_files = sorted(fixtures_root.glob("*.json"))
    assert fixture_files
    for fixture_path in fixture_files:
        reference_path = repo_channels / fixture_path.name
        assert reference_path.is_file(), fixture_path.name
        assert json.loads(
            fixture_path.read_text(encoding="utf-8")
        ) == json.loads(reference_path.read_text(encoding="utf-8")), (
            fixture_path.name
        )


def test_legacy_profiles_glossary_parity() -> None:
    from vf_core.profiles import (
        _AI_TECH_GLOSSARY,
        list_channel_profiles,
        load_channel_profile,
    )

    expected = {
        "bernardes_ai": list(_AI_TECH_GLOSSARY),
        "canal_principal": ["Bernardes AI", *_AI_TECH_GLOSSARY],
    }
    builtins = {p.name: p for p in list_channel_profiles()}
    fixtures_root = Path(__file__).resolve().parent / "fixtures"
    for name, glossary in expected.items():
        assert builtins[name].default_glossary == glossary
        from_file = load_channel_profile(
            name, profile_path=fixtures_root / "channels" / f"{name}.json"
        )
        assert from_file.default_glossary == glossary
        raw = json.loads((fixtures_root / "channels" / f"{name}.json").read_text(encoding="utf-8"))
        assert raw["default_glossary"] == glossary
        assert load_channel_profile(name).default_glossary == glossary


def test_resolve_project_root_and_uses_dados_layout(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import (
        resolve_project_root,
        uses_dados_layout,
    )

    root = tmp_path / "proj"
    state_job = root / "_dados" / "state" / "job_state.json"
    legacy_job = root / "job_state.json"
    assert resolve_project_root(state_job) == root.resolve()
    assert resolve_project_root(legacy_job) == root.resolve()
    assert resolve_project_root(root / "_dados" / "legendas" / "x.ass") == root.resolve()
    assert resolve_project_root(root) == root.resolve()

    assert uses_dados_layout(root, {"layout_version": 2}) is True
    assert uses_dados_layout(root, {"layout_version": 1}) is False
    (root / "_dados").mkdir(parents=True)
    assert uses_dados_layout(root, {"layout_version": 1}) is True
    assert uses_dados_layout(root) is True


def test_resolve_or_copy_job_state_same_project_no_root_copy(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import write_json_atomic as _write
    from vf_core.workspace import (
        ensure_project_layout,
        resolve_or_copy_job_state,
    )

    root = tmp_path / "proj"
    layout = ensure_project_layout(root)
    from vf_core.contracts import JobState as _JobState

    job = _JobState(
        job_id="same-job",
        project_dir=str(root),
        source_video=str(root / "source.mp4"),
        layout_version=2,
    )
    job_path = layout.state_dir / "source_job_state.json"
    _write(job_path, job)

    resolved = resolve_or_copy_job_state(job_path, root)

    assert resolved == job_path.resolve()
    assert not (root / "source_job_state.json").exists()
    assert not (root / "job_state.json").exists()


def test_resolve_or_copy_job_state_other_project_absolute(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState as _JobState
    from vf_core.contracts import write_json_atomic as _write
    from vf_core.workspace import resolve_or_copy_job_state

    source_root = tmp_path / "source_proj"
    (source_root / "_dados" / "state").mkdir(parents=True)
    (source_root / "_dados" / "state" / "base_timeline.json").write_text("{}", encoding="utf-8")
    (source_root / "_dados" / "manifests").mkdir(parents=True)
    (source_root / "_dados" / "manifests" / "broll.json").write_text("{}", encoding="utf-8")
    job = _JobState(
        job_id="move-job",
        project_dir=str(source_root),
        source_video="source.mp4",
        base_timeline_path="_dados/state/base_timeline.json",
        edited_transcript_path="_dados/state/edited_transcript.json",
        layout_version=2,
        manifests={"broll": "_dados/manifests/broll.json"},
    )
    job_path = source_root / "_dados" / "state" / "source_job_state.json"
    _write(job_path, job)
    output = tmp_path / "target_proj"

    resolved = resolve_or_copy_job_state(job_path, output)

    assert resolved == (output / "_dados" / "state" / "source_job_state.json").resolve()
    copied = _JobState.model_validate_json(resolved.read_text(encoding="utf-8"))
    for value in (
        copied.base_timeline_path,
        copied.edited_transcript_path,
        copied.manifests["broll"],
    ):
        assert Path(value).is_absolute()
    assert copied.base_timeline_path.endswith("_dados/state/base_timeline.json")


def test_resolve_target_kdenlive_path_preserves_short_name(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState as _JobState
    from vf_core.workspace import resolve_target_kdenlive_path

    job = _JobState(
        job_id="short-job",
        project_dir=str(tmp_path),
        source_video=str(tmp_path / "source.mp4"),
        kdenlive_path="/elsewhere/short_01.kdenlive",
        layout_version=2,
    )
    final_path, stage_path = resolve_target_kdenlive_path(tmp_path / "out", job)
    assert final_path == (tmp_path / "out" / "short_01.kdenlive")
    assert stage_path == final_path

    (tmp_path / "out" / "_dados").mkdir(parents=True)
    final2, stage2 = resolve_target_kdenlive_path(tmp_path / "out", job, stage="broll")
    assert final2.name == "short_01.kdenlive"
    assert stage2 == (
        tmp_path / "out" / "_dados" / "intermediarios" / "stages" / "short_01_broll.kdenlive"
    )


def test_tidy_merges_root_job_state_without_suffix(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import ensure_project_layout, tidy_project_output

    out = tmp_path / "proj"
    layout = ensure_project_layout(out)
    (out / "video_final.kdenlive").write_text("<mlt/>", encoding="utf-8")
    state_job = layout.state_dir / "source_job_state.json"
    state_job.write_text(
        json.dumps(
            {
                "job_id": "source",
                "project_dir": str(out),
                "source_video": "/tmp/source.mp4",
                "completed_stages": ["cut"],
                "manifests": {},
            }
        ),
        encoding="utf-8",
    )
    (out / "source_job_state.json").write_text(
        json.dumps(
            {
                "job_id": "source",
                "project_dir": str(out),
                "source_video": "/tmp/source.mp4",
                "completed_stages": ["cut", "broll"],
                "manifests": {"broll": "/tmp/broll.json"},
            }
        ),
        encoding="utf-8",
    )

    tidy_project_output(out)

    assert not (layout.state_dir / "source_job_state_1.json").exists()
    assert not (out / "source_job_state.json").exists()
    merged = json.loads(state_job.read_text(encoding="utf-8"))
    assert merged["completed_stages"] == ["cut", "broll"]
    assert merged["manifests"] == {"broll": "/tmp/broll.json"}


def test_clean_project_cache_in_dados_layout(tmp_path: Path) -> None:
    from vf_core.workspace import clean_project_cache

    out = tmp_path / "proj"
    manifests_dir = out / "_dados" / "manifests"
    manifests_dir.mkdir(parents=True)
    used = out / "_dados" / "assets" / "broll" / "used.mp4"
    used.parent.mkdir(parents=True)
    used.write_bytes(b"used")
    unused = out / "_dados" / "assets" / "broll" / "unused.mp4"
    unused.write_bytes(b"unused!")
    (manifests_dir / "broll.json").write_text(
        json.dumps({"assets": [{"path": str(used), "asset_id": "used-1"}]}),
        encoding="utf-8",
    )

    result = clean_project_cache(out)

    assert result["ok"] is True
    assert used.is_file()
    assert not unused.exists()


def test_dashboard_links_dados_credits_and_qa(tmp_path: Path) -> None:
    out = tmp_path / "proj"
    reports = out / "_dados" / "relatorios"
    reports.mkdir(parents=True)
    (reports / "CREDITS.md").write_text("# credits", encoding="utf-8")
    (reports / "qa_contact_sheet.png").write_bytes(b"png")
    (out / "video_final.kdenlive").write_text("<mlt/>", encoding="utf-8")

    dashboard = vf_core.build_project_dashboard_html(out)
    text = dashboard.read_text(encoding="utf-8")

    # v1.17.1: the dashboard lives in _dados/relatorios/ and its
    # hrefs resolve relative to that directory.
    assert dashboard == reports / "dashboard.html"
    assert 'href="qa_contact_sheet.png"' in text
    assert 'href="../../video_final.kdenlive"' in text
    assert "CREDITS.md" in text
    assert (dashboard.parent / "../../video_final.kdenlive").resolve().is_file()


def test_clone_autoselect_absolute_and_inherits_meta(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.video_cache import (
        clone_cached_base_job,
        record_base_export,
        resolve_video_cache_dir,
    )

    monkeypatch.setenv("VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "shared"))
    video = tmp_path / "source.mp4"
    video.write_bytes(b"x" * 5000)
    cache_dir = resolve_video_cache_dir(video)
    base_export = cache_dir / "base_export"
    base_export.mkdir(parents=True)
    for name in (
        "base_timeline.json",
        "edited_transcript.json",
        "scene_map.json",
        "aligned_words.json",
    ):
        (base_export / name).write_text("{}", encoding="utf-8")
    (base_export / "base_meta.json").write_text(
        json.dumps(
            {
                "text_corrections": {"Semaltman": "Sam Altman"},
                "glossary": ["Sam Altman"],
            }
        ),
        encoding="utf-8",
    )
    from vf_core.video_cache import compute_video_fingerprint

    record_base_export(
        cache_dir,
        video_fingerprint=compute_video_fingerprint(video),
        aggressiveness="balanced",
        cut_mode="hard",
        verify_passed=True,
        base_export_dir=base_export,
    )

    miss = clone_cached_base_job(
        video,
        tmp_path / "miss_out",
        aggressiveness="tight",
        cut_mode="hard",
    )
    assert miss["hit"] is False
    assert miss["available_bases"] == [
        {
            "aggressiveness": "balanced",
            "cut_mode": "hard",
            "verify_passed": True,
        }
    ]

    hit = clone_cached_base_job(video, tmp_path / "hit_out")
    assert hit["hit"] is True
    from vf_core.contracts import JobState as _JobState
    from vf_core.contracts import read_json_model as _read_model

    job = _read_model(Path(hit["job_state_path"]), _JobState)
    assert job.text_corrections == {"Semaltman": "Sam Altman"}
    assert job.glossary == ["Sam Altman"]
    for value in (
        job.base_timeline_path,
        job.edited_transcript_path,
        job.scene_map_path,
        job.cut_aligned_words_path,
    ):
        assert Path(value).is_absolute()
        assert Path(value).is_file()


def test_cli_melt_path(capsys: pytest.CaptureFixture[str]) -> None:
    from vf_core.cli import main as cli_main
    from vf_core.melt import find_melt

    if find_melt() is None:
        pytest.skip("melt is required for the melt-path test")
    assert cli_main(["melt-path"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["melt_path"]


def test_tidy_preserves_kdenlive_ass_sidecar(tmp_path: Path) -> None:
    from vf_core.workspace import tidy_project_output

    out = tmp_path / "proj"
    out.mkdir()
    (out / "video_final.kdenlive").write_text("<mlt/>", encoding="utf-8")
    (out / "video_final.kdenlive.ass").write_text("[Script Info]\n", encoding="utf-8")
    (out / "video_final.srt").write_text("1\n", encoding="utf-8")
    (out / "caption_plan.json").write_text("{}", encoding="utf-8")
    (out / "velho.ass").write_text("[Script Info]\n", encoding="utf-8")

    tidy_project_output(out)

    assert (out / "video_final.kdenlive.ass").is_file()
    assert (out / "_dados" / "legendas" / "video_final.srt").is_file()
    assert (out / "_dados" / "legendas" / "caption_plan.json").is_file()
    assert (out / "_dados" / "legendas" / "velho.ass").is_file()


def test_cli_broken_pipe_returns_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys as _sys

    from vf_core.cli import main as cli_main

    class _BrokenStdout:
        def write(self, _data: str) -> int:
            raise BrokenPipeError("closed pipe")

        def flush(self) -> None:
            raise BrokenPipeError("closed pipe")

        def reconfigure(self, **_kwargs: object) -> None:
            pass

        def isatty(self) -> bool:
            return False

    monkeypatch.setattr(_sys, "stdout", _BrokenStdout())
    assert cli_main(["health"]) == 0


def test_copy_kdenlive_with_sidecar_updates_root_and_sidecar_refs(
    tmp_path: Path,
) -> None:
    import xml.etree.ElementTree as _ET

    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveProjectSpec,
        KdenliveTrackSpec,
        compile_kdenlive_project,
        validate_kdenlive_file,
    )
    from vf_core.workspace import copy_kdenlive_with_sidecar

    src_dir = tmp_path / "src"
    src_dir.mkdir()
    video = src_dir / "source.mp4"
    video.write_bytes(b"x")
    profile = KdenliveProfile(
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
    )
    asset = KdenliveAsset(
        asset_id="source",
        path=str(video.resolve()),
        kind="video",
        duration_frames=180,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=180,
        av_group_key="cut-1",
    )
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    src = src_dir / "proj_final.kdenlive"
    compile_kdenlive_project(spec, src)
    source_sidecar = src.with_name(f"{src.name}.ass")
    source_sidecar.write_text(
        "[Script Info]\nTitle: teste\n",
        encoding="utf-8",
    )
    tree = _ET.parse(src)
    root = tree.getroot()
    sequence = next(
        tractor
        for tractor in root.findall("tractor")
        if any(
            prop.get("name") == "kdenlive:uuid"
            for prop in tractor.findall("property")
        )
    )
    subtitles_prop = _ET.SubElement(
        sequence,
        "property",
        {"name": "kdenlive:sequenceproperties.subtitlesList"},
    )
    subtitles_prop.text = json.dumps(
        [{"file": source_sidecar.name, "id": 0, "name": "Subtitles"}],
        ensure_ascii=False,
    )
    subtitle_filter = _ET.SubElement(
        sequence,
        "filter",
        {"id": "filter_subtitles_test"},
    )
    _ET.SubElement(
        subtitle_filter,
        "property",
        {"name": "av.filename"},
    ).text = source_sidecar.resolve().as_posix()
    _ET.SubElement(
        subtitle_filter,
        "property",
        {"name": "mlt_service"},
    ).text = "avfilter.subtitles"
    tree.write(src, encoding="utf-8", xml_declaration=True)
    assert validate_kdenlive_file(src)["ok"] is True
    source_before = src.read_bytes()

    dst_dir = tmp_path / "dst"
    dst_dir.mkdir()
    dst = dst_dir / "snap.kdenlive"
    dst.write_text("<old/>", encoding="utf-8")
    copy_kdenlive_with_sidecar(src, dst)

    assert src.read_bytes() == source_before
    copied_root = _ET.parse(dst).getroot()
    assert copied_root.get("root") == dst.parent.resolve().as_posix()
    dst_sidecar = dst.with_name(f"{dst.name}.ass")
    assert dst_sidecar.is_file()
    assert dst_sidecar.read_bytes() == source_sidecar.read_bytes()
    copied_sequence = next(
        tractor
        for tractor in copied_root.findall("tractor")
        if any(
            prop.get("name") == "kdenlive:uuid"
            for prop in tractor.findall("property")
        )
    )
    copied_subtitles = next(
        prop
        for prop in copied_sequence.findall("property")
        if prop.get("name")
        == "kdenlive:sequenceproperties.subtitlesList"
    )
    assert json.loads(copied_subtitles.text or "[]") == [
        {"file": "snap.kdenlive.ass", "id": 0, "name": "Subtitles"}
    ]
    copied_filter = next(
        item
        for item in copied_sequence.findall("filter")
        if any(
            (prop.text or "") == "avfilter.subtitles"
            for prop in item.findall("property")
        )
    )
    copied_props = {
        prop.get("name"): prop.text
        for prop in copied_filter.findall("property")
    }
    assert copied_props["av.filename"] == dst_sidecar.resolve().as_posix()
    report = validate_kdenlive_file(dst)
    assert report["ok"] is True
    assert report["subtitle_file"] == "snap.kdenlive.ass"
    assert not list(dst_dir.glob("*.tmp"))
    assert not list(dst_dir.glob(".*.tmp"))

    # Without sidecar: update only root, never create an empty .ass file.
    plain_src = src_dir / "plain.kdenlive"
    compile_kdenlive_project(spec, plain_src)
    plain_sidecar = plain_src.with_name(f"{plain_src.name}.ass")
    assert not plain_sidecar.exists()
    plain_dst = tmp_path / "dst_plain" / "plain_copy.kdenlive"
    copy_kdenlive_with_sidecar(plain_src, plain_dst)
    assert not plain_dst.with_name(f"{plain_dst.name}.ass").exists()
    assert (
        _ET.parse(plain_dst).getroot().get("root")
        == plain_dst.parent.resolve().as_posix()
    )
    assert validate_kdenlive_file(plain_dst)["ok"] is True

    # Same file: early return leaves content untouched.
    before = plain_src.read_bytes()
    copy_kdenlive_with_sidecar(plain_src, plain_src)
    assert plain_src.read_bytes() == before


def test_catalog_search_dirs_after_tidy(tmp_path: Path) -> None:
    from vf_core.workspace import (
        catalog_search_dirs,
        ensure_project_layout,
        tidy_project_output,
    )

    out = tmp_path / "proj"
    out.mkdir()
    (out / "video_final.kdenlive").write_text("<mlt/>", encoding="utf-8")
    (out / "broll_catalog.json").write_text("{}", encoding="utf-8")
    tidy_project_output(out)

    state_catalog = out / "_dados" / "state" / "broll_catalog.json"
    assert state_catalog.is_file()
    dirs = catalog_search_dirs([out, out])
    assert any((directory / "broll_catalog.json").is_file() for directory in dirs)
    assert ensure_project_layout(out).state_dir in dirs or any(
        str(directory.resolve()) == str((out / "_dados" / "state").resolve()) for directory in dirs
    )
    resolved = [str(directory.resolve()) for directory in dirs]
    assert len(resolved) == len(set(resolved))


def test_resolve_target_explicit_project_name_preserved(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState as _JobState
    from vf_core.workspace import resolve_target_kdenlive_path

    job = _JobState(
        job_id="job-x",
        project_dir=str(tmp_path),
        source_video=str(tmp_path / "source.mp4"),
    )
    out = tmp_path / "out"
    final_path, stage_path = resolve_target_kdenlive_path(out, job, project_name="meu_proj")
    assert final_path == (out.resolve() / "meu_proj.kdenlive")
    assert stage_path is None

    final2, _stage2 = resolve_target_kdenlive_path(out, job, project_name="custom_final")
    assert final2.name == "custom_final.kdenlive"

    final3, _stage3 = resolve_target_kdenlive_path(out, job, project_name="foo.kdenlive")
    assert final3.name == "foo.kdenlive"


def test_export_portable_kdenlive_relative_bundle_and_missing_resource(
    tmp_path: Path,
) -> None:
    import xml.etree.ElementTree as _ET

    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveProjectSpec,
        KdenliveTrackSpec,
        compile_kdenlive_project,
    )
    from vf_core.workspace import export_portable_kdenlive

    source_dir = tmp_path / "source"
    clip_a = source_dir / "a" / "clip.mp4"
    clip_b = source_dir / "b" / "clip.mp4"
    clip_a.parent.mkdir(parents=True)
    clip_b.parent.mkdir(parents=True)
    clip_a.write_bytes(b"video-a")
    clip_b.write_bytes(b"video-b")
    ass_source = source_dir / "captions.ass"
    ass_source.write_text(
        "[Script Info]\nTitle: portable\n\n[Events]\n"
        "Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,Portable\n",
        encoding="utf-8",
    )
    profile = KdenliveProfile(width=640, height=360, fps_num=30, fps_den=1)
    assets = [
        KdenliveAsset(
            asset_id="clip_a",
            path=str(clip_a.resolve()),
            kind="video",
            duration_frames=60,
            width=640,
            height=360,
            fps_num=30,
            fps_den=1,
        ),
        KdenliveAsset(
            asset_id="clip_b",
            path=str(clip_b.resolve()),
            kind="video",
            duration_frames=60,
            width=640,
            height=360,
            fps_num=30,
            fps_den=1,
        ),
    ]
    clips = [
        KdenliveClipItem(
            asset_id="clip_a",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=30,
            av_group_key="clip-a",
        ),
        KdenliveClipItem(
            asset_id="clip_b",
            timeline_in_frame=30,
            source_in_frame=0,
            duration_frames=30,
            av_group_key="clip-b",
        ),
    ]
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=assets,
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
        subtitle_ass_path=str(ass_source),
    )
    project = source_dir / "portable.kdenlive"
    compile_kdenlive_project(spec, project)
    assert project.is_file()
    assert (source_dir / "portable.kdenlive.ass").is_file()

    out_dir = tmp_path / "bundle"
    result = export_portable_kdenlive(project, out_dir)
    assert result["ok"] is True
    exported = out_dir / "portable.kdenlive"
    assert Path(result["kdenlive_path"]) == exported.resolve()
    assert exported.is_file()
    exported_sidecar = out_dir / "portable.kdenlive.ass"
    assert exported_sidecar.is_file()
    media_files = sorted((out_dir / "media").iterdir())
    assert len(media_files) == 2
    assert len({path.name for path in media_files}) == 2
    assert all("_clip.mp4" in path.name for path in media_files)

    xml_text = exported.read_text(encoding="utf-8")
    assert 'root="."' in xml_text
    assert str(tmp_path) not in xml_text
    assert "/home/" not in xml_text
    assert "C:/" not in xml_text and "C:\\" not in xml_text
    root = _ET.parse(exported).getroot()
    resource_values: list[str] = []
    subtitle_list: list[dict[str, object]] = []
    av_filename = ""
    for element in root.iter():
        if element.tag != "property" or not isinstance(element.text, str):
            continue
        name = element.get("name") or ""
        if name == "resource":
            value = element.text.strip()
            if value != "black":
                resource_values.append(value)
        elif name == "kdenlive:sequenceproperties.subtitlesList":
            subtitle_list = json.loads(element.text)
        elif name == "av.filename":
            av_filename = element.text
    assert len(resource_values) >= 2
    assert all(value.startswith("media/") for value in resource_values)
    for value in resource_values:
        assert (out_dir / value).is_file()
    assert subtitle_list == [
        {"file": "portable.kdenlive.ass", "id": 0, "name": "Subtitles"}
    ]
    assert av_filename == "portable.kdenlive.ass"
    assert vf_core.validate_kdenlive_file(exported)["ok"] is True

    moved_dir = tmp_path / "moved_bundle"
    shutil.move(str(out_dir), str(moved_dir))
    moved_project = moved_dir / "portable.kdenlive"
    assert vf_core.validate_kdenlive_file(moved_project)["ok"] is True
    moved_root = _ET.parse(moved_project).getroot()
    moved_resources = [
        element.text
        for element in moved_root.iter()
        if element.tag == "property"
        and element.get("name") == "resource"
        and isinstance(element.text, str)
        and element.text.startswith("media/")
    ]
    assert moved_resources
    assert all((moved_dir / value).is_file() for value in moved_resources)

    broken_source = source_dir / "broken.kdenlive"
    broken_tree = _ET.parse(project)
    broken_root = broken_tree.getroot()
    for element in broken_root.iter():
        if (
            element.tag == "property"
            and element.get("name") == "resource"
            and isinstance(element.text, str)
            and element.text != "black"
        ):
            element.text = str(tmp_path / "missing" / "gone.mp4")
            break
    broken_tree.write(broken_source, encoding="utf-8", xml_declaration=True)
    broken_out = tmp_path / "broken_bundle"
    with pytest.raises(FileNotFoundError, match="missing_resource"):
        export_portable_kdenlive(broken_source, broken_out)
    assert not (broken_out / "broken.kdenlive").exists()


def test_dashboard_and_youtube_upload_in_dados_relatorios(
    tmp_path: Path,
) -> None:
    import re as _re

    from vf_core.workspace import (
        build_project_dashboard_html,
        build_youtube_upload_md,
        ensure_project_layout,
    )

    out = tmp_path / "proj"
    layout = ensure_project_layout(out)
    job_path = layout.state_dir / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "layout_version": 2,
                "source_video": "/tmp/source.mp4",
                "completed_stages": ["cut"],
                "manifests": {},
            }
        ),
        encoding="utf-8",
    )
    upload = build_youtube_upload_md(out, job_state_path=job_path)
    assert upload == (out / "_dados" / "relatorios" / "YOUTUBE_UPLOAD.md")
    assert upload.is_file()

    (out / "video_final.kdenlive").write_text("<mlt/>", encoding="utf-8")
    short_rel = out / "short_01" / "_dados" / "relatorios"
    short_rel.mkdir(parents=True)
    (short_rel / "qa_contact_sheet.png").write_bytes(b"png")
    (short_rel / "SHORTS_UPLOAD.md").write_text("# short\n", encoding="utf-8")
    dashboard = build_project_dashboard_html(out, job_state_path=job_path)
    assert dashboard == (out / "_dados" / "relatorios" / "dashboard.html")
    text = dashboard.read_text(encoding="utf-8")
    assert "SHORTS_UPLOAD.md" in text
    assert "qa_contact_sheet.png" in text
    hrefs = _re.findall(r'href="([^"]+)"', text)
    assert hrefs
    for href in hrefs:
        assert (dashboard.parent / href).resolve().is_file(), href

    # Legacy layout (no _dados): root-level outputs are preserved.
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    legacy_upload = build_youtube_upload_md(legacy)
    assert legacy_upload == legacy / "YOUTUBE_UPLOAD.md"
    legacy_dashboard = build_project_dashboard_html(legacy)
    assert legacy_dashboard == legacy / "dashboard.html"


def test_extract_chapters_rejects_lowercase_fragments_and_ctas_and_applies_corrections(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import extract_chapters_from_job

    transcript_path = tmp_path / "edited_transcript.json"
    transcript_path.write_text(
        json.dumps(
            {
                "edited_duration_sec": 500.0,
                "sentences": [
                    {
                        "edited_start_sec": 0.0,
                        "text": "Abertura oficial do vídeo completo",
                    },
                    {
                        "edited_start_sec": 80.0,
                        "text": "ser membro do canal agora mesmo",
                    },
                    {
                        "edited_start_sec": 90.0,
                        "text": "Aqui Maiar explica a configuração completa",
                    },
                    {
                        "edited_start_sec": 170.0,
                        "text": "em português claro sobre o processo",
                    },
                    {
                        "edited_start_sec": 175.0,
                        "text": "um produto feito para durar muito",
                    },
                    {
                        "edited_start_sec": 180.0,
                        "text": "Comenta aqui embaixo qual foi o resultado",
                    },
                    {
                        "edited_start_sec": 190.0,
                        "text": "Configuração final aprovada sem erros",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "job_id": "chapter-hygiene-v1010",
                "project_dir": str(tmp_path),
                "source_video": str(tmp_path / "source.mp4"),
                "edited_transcript_path": str(transcript_path),
                "text_corrections": {"Maiar": "uma IA"},
                "glossary": ["VideoFlow Studio"],
            }
        ),
        encoding="utf-8",
    )
    chapters = extract_chapters_from_job(job_path)
    titles = [title for _stamp, title in chapters]
    joined = " | ".join(titles)
    assert "membro do canal" not in joined
    assert "em português claro" not in joined
    assert "um produto feito" not in joined
    assert "Comenta aqui" not in joined
    assert any("Aqui uma IA explica a configuração completa" in title for title in titles)
    assert any(
        "Configuração final aprovada sem erros" in title for title in titles
    )
    for title in titles[1:]:
        assert title[:1].isupper()


def test_envelope_safe_area_guide_uses_type_4(tmp_path: Path) -> None:
    import xml.etree.ElementTree as ET

    from vf_core.contracts import JobState, write_json_atomic
    from vf_core.envelope import BaseTimeline, compile_envelope_kdenlive
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    source = tmp_path / "source.mp4"
    source.write_bytes(b"safe-area-source")
    profile = KdenliveProfile(width=1080, height=1920, fps_num=30, fps_den=1)
    asset = KdenliveAsset(
        asset_id="source",
        path=str(source),
        kind="video",
        duration_frames=30,
        width=1080,
        height=1920,
        fps_num=30,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=30,
        )
    ]
    timeline = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=1.0,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, timeline)
    job = JobState(
        job_id="safe-area-guide",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_timeline_path=str(base_path),
        aspect_preset="portrait_9_16",
        completed_stages=["cut"],
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    output = tmp_path / "safe_area.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    root = ET.parse(output).getroot()
    guides_raw = ""
    for prop in root.iter("property"):
        if prop.get("name") == "kdenlive:sequenceproperties.guides":
            guides_raw = prop.text or ""
            break
    assert guides_raw
    guides = json.loads(guides_raw)
    safe_guides = [
        guide for guide in guides if "safe_area" in str(guide.get("comment") or "")
    ]
    assert safe_guides
    assert all(int(guide.get("type", -1)) == 4 for guide in safe_guides)
    assert all(int(guide.get("type", -1)) != 0 for guide in safe_guides)


def test_extract_chapters_capitalizes_lowercase_window_instead_of_parte(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import extract_chapters_from_job

    transcript_path = tmp_path / "edited_transcript.json"
    transcript_path.write_text(
        json.dumps(
            {
                "edited_duration_sec": 420.0,
                "sentences": [
                    {"edited_start_sec": 0.0, "text": "Abertura oficial do vídeo completo"},
                    {
                        "edited_start_sec": 70.0,
                        "text": "aqui uma explicação detalhada sobre o processo completo",
                    },
                    {
                        "edited_start_sec": 75.0,
                        "text": "continua o assunto com muitos detalhes importantes",
                    },
                    {
                        "edited_start_sec": 170.0,
                        "text": "se inscreva no canal agora mesmo",
                    },
                    {
                        "edited_start_sec": 175.0,
                        "text": "configuração final aprovada sem erros graves",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "job_id": "chapter-lowercase-window",
                "project_dir": str(tmp_path),
                "source_video": str(tmp_path / "source.mp4"),
                "edited_transcript_path": str(transcript_path),
            }
        ),
        encoding="utf-8",
    )
    chapters = extract_chapters_from_job(job_path)
    titles = [title for _stamp, title in chapters]
    assert chapters[0] == ("00:00", "Início")
    assert all(not title.startswith("Parte ") for title in titles)
    assert any(
        "explicação detalhada" in title.casefold() for title in titles
    )
    assert all(title[:1].isupper() for title in titles[1:])

def test_extract_chapters_long_fallback_never_emits_two_word_parte(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import _chapter_words, extract_chapters_from_job

    transcript_path = tmp_path / "edited_transcript_long.json"
    transcript_path.write_text(
        json.dumps(
            {
                "edited_duration_sec": 620.0,
                "sentences": [
                    {
                        "edited_start_sec": 0.0,
                        "text": "Abertura oficial do vídeo completo",
                    },
                    {
                        "edited_start_sec": 120.0,
                        "text": "frase inicial minúscula sem título limpo aqui",
                    },
                    {
                        "edited_start_sec": 132.0,
                        "text": (
                            "esta é a sentença falada mais longa da janela "
                            "ampliada com muitos detalhes úteis"
                        ),
                    },
                    {
                        "edited_start_sec": 420.0,
                        "text": "sim.",
                    },
                    {
                        "edited_start_sec": 480.0,
                        "text": "não.",
                    },
                    {
                        "edited_start_sec": 580.0,
                        "text": "fim.",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_long.json"
    job_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "job_id": "chapter-long-fallback",
                "project_dir": str(tmp_path),
                "source_video": str(tmp_path / "source.mp4"),
                "edited_transcript_path": str(transcript_path),
            }
        ),
        encoding="utf-8",
    )
    chapters = extract_chapters_from_job(job_path)
    assert chapters[0] == ("00:00", "Início")
    assert any(
        "sentença falada mais longa" in title.casefold()
        for _stamp, title in chapters
    )
    for stamp, title in chapters[1:]:
        assert stamp != "00:00"
        assert "..." not in title
        assert len(_chapter_words(title)) >= 3, (stamp, title)
        assert not title.strip().casefold().startswith("parte ") or (
            "continuação" in title.casefold()
            and len(_chapter_words(title)) >= 3
        )


def test_extract_chapters_missing_speech_only_emits_inicio(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import extract_chapters_from_job

    transcript_path = tmp_path / "empty_transcript.json"
    transcript_path.write_text(
        json.dumps({"edited_duration_sec": 300.0, "sentences": []}),
        encoding="utf-8",
    )
    job_path = tmp_path / "empty_job.json"
    job_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "job_id": "chapter-empty",
                "project_dir": str(tmp_path),
                "source_video": str(tmp_path / "source.mp4"),
                "edited_transcript_path": str(transcript_path),
            }
        ),
        encoding="utf-8",
    )
    assert extract_chapters_from_job(job_path) == [("00:00", "Início")]


def test_extract_chapters_stopwords_and_last_20s_guard(tmp_path: Path) -> None:
    from vf_core.workspace import (
        _PT_TRAILING_STOPWORDS_FOLDED,
        _chapter_words,
        _fold_chapter_token,
        extract_chapters_from_job,
    )

    transcript_path = tmp_path / "edited_transcript.json"
    transcript_path.write_text(
        json.dumps(
            {
                "edited_duration_sec": 300.0,
                "sentences": [
                    {
                        "edited_start_sec": 0.0,
                        "text": "Abertura oficial do video completo",
                    },
                    {
                        "edited_start_sec": 70.0,
                        "text": "Falando isso que te",
                    },
                    {
                        "edited_start_sec": 90.0,
                        "text": "Como configurar o ambiente local",
                    },
                    {
                        "edited_start_sec": 150.0,
                        "text": "Aprender a fazer isso para ver se",
                    },
                    {
                        "edited_start_sec": 230.0,
                        "text": "Configurar sistema local em segundo",
                    },
                    {
                        "edited_start_sec": 290.0,
                        "text": "Fechamento final do video completo",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "job_id": "chapter-stopwords-last20",
                "project_dir": str(tmp_path),
                "source_video": str(tmp_path / "source.mp4"),
                "edited_transcript_path": str(transcript_path),
            }
        ),
        encoding="utf-8",
    )
    chapters = extract_chapters_from_job(job_path)
    assert chapters[0] == ("00:00", "Início")
    assert any(
        title == "Como configurar o ambiente local"
        for _stamp, title in chapters
    )
    for stamp, title in chapters[1:]:
        words = _chapter_words(title)
        assert len(words) >= 3, (stamp, title)
        assert _fold_chapter_token(words[-1]) not in _PT_TRAILING_STOPWORDS_FOLDED
        assert not title.rstrip().endswith(("...", "…"))
        minutes, seconds = (int(part) for part in stamp.split(":"))
        assert minutes * 60 + seconds <= 280

    short_transcript = tmp_path / "short_transcript.json"
    short_transcript.write_text(
        json.dumps(
            {
                "edited_duration_sec": 40.0,
                "sentences": [
                    {"edited_start_sec": 5.0, "text": "Abertura curta do video"},
                    {"edited_start_sec": 35.0, "text": "Encerramento quase final"},
                ],
            }
        ),
        encoding="utf-8",
    )
    short_job = tmp_path / "short_job.json"
    short_job.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "job_id": "short-chapter",
                "project_dir": str(tmp_path),
                "source_video": str(tmp_path / "source.mp4"),
                "edited_transcript_path": str(short_transcript),
            }
        ),
        encoding="utf-8",
    )
    assert extract_chapters_from_job(short_job) == [("00:00", "Início")]
