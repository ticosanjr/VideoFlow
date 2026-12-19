from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent


def test_installer_is_a_wrapper_for_unified_workspace_installer() -> None:
    text = (ROOT / "instalar_vf_cut.bat").read_text(encoding="utf-8")
    lowered = text.lower()

    assert "v5.5.0" in text
    assert "instalar_vf_studio.bat" in lowered
    assert "call" in lowered
    assert "%*" in text
    assert "uv sync" not in lowered
    assert "set /p" not in lowered
    for forbidden in ("aligner", "qwen-asr", "setup_local"):
        assert forbidden not in lowered


def test_prepare_folder_is_a_wrapper_for_unified_preparer() -> None:
    text = (ROOT / "preparar_pasta_vf_cut.bat").read_text(encoding="utf-8")
    lowered = text.lower()

    assert "v5.5.0" in text
    assert "preparar_pasta_vf_studio.bat" in lowered
    assert "call" in lowered
    assert "%*" in text
    assert "set /p" not in lowered


def test_legacy_docs_acceptance_and_release_notes_are_gone() -> None:
    removed_in_package = (
        ROOT / "src" / "vf_cut" / "acceptance.py",
        ROOT / "aceitacao_vf_cut.bat",
        ROOT / "ACEITACAO.md",
        ROOT / "TESTE_RAPIDO.md",
        ROOT / "RELEASE_NOTES.md",
        ROOT / "docs",
    )
    for path in removed_in_package:
        assert not path.exists(), path

    assert not list(ROOT.glob("RELEASE_NOTES_v*.md"))
    assert not (ROOT / "tests" / "manual" / "recut_path_spike.py").exists()
    for name in (
        "test_phase6_acceptance.py",
        "test_v12_acceptance_30s.py",
        "test_v13_acceptance_30s.py",
    ):
        assert not (ROOT / "tests" / name).exists()

    old_specs = list(REPO_ROOT.glob("especificacao-vf-cut-v*.md"))
    old_plans = list(REPO_ROOT.glob("plano-implementacao-vf-cut-v*.md"))
    assert old_specs == []
    assert old_plans == []


def test_pyproject_has_no_aligner_extra_or_qwen() -> None:
    payload = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    raw = (ROOT / "pyproject.toml").read_text(encoding="utf-8").lower()

    assert payload["project"]["version"] == "5.5.0"
    optional = payload["project"].get("optional-dependencies", {})
    assert "align" in optional
    assert "aligner" not in optional
    assert "crisper" in optional
    assert "qwen-asr" not in raw
    assert "aligner" not in raw


def test_source_has_no_dead_qwen_references() -> None:
    for path in (ROOT / "src").rglob("*.py"):
        text = path.read_text(encoding="utf-8").lower()
        assert "qwen-asr" not in text, path


def test_readme_documents_v33_and_both_installers() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")

    assert "v5.5.0" in text
    assert "instalar_vf_cut.bat" in text
    assert "preparar_pasta_vf_cut.bat" in text
    assert "sample_only" in text
    assert "active_visual_broll" in text
    assert "verify_audio" in text
    assert "verify_script.md" in text
    assert "excise_ranges" in text
    assert "verify_passed" in text
    assert "require_verify" in text
    assert "isolate_clips" in text
    assert "confirm_verify_clip_ids" in text
    assert "python -m vf_cut.benchmark" in text
