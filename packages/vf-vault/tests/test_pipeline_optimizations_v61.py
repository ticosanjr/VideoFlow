"""Testes da Fase 4 v0.6.1: otimizações/DRY de mídia, ingestão e render."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from conftest import FakeEmbedder
from PIL import Image

import vf_vault.media.audio as audio_module
import vf_vault.pipeline.ingest as ingest_module
from vf_vault.config import Settings
from vf_vault.db import AssetCreate, AssetRepository
from vf_vault.extractors.video import download_audio_section
from vf_vault.media.audio import normalize_sfx
from vf_vault.media.ffmpeg import normalize_video
from vf_vault.media.sfx_synth import synthesize_sfx
from vf_vault.pipeline.ingest import IngestPipeline
from vf_vault.render.renderer import (
    RenderJob,
    RenderOptions,
    TweetCardPayload,
    render_batch_parallel,
)
from vf_vault.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


def _make_video(path: Path, duration: float = 2.0) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=red:s=640x360:d={duration}:r=24",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return path


def _settings(tmp_path: Path, **kwargs: object) -> Settings:
    settings = Settings(
        data_dir=tmp_path / "data", video_encoder="libx264", **kwargs  # type: ignore[arg-type]
    )
    settings.ensure_dirs()
    return settings


# -- normalize_video single-pass ------------------------------------------------------------


def test_normalize_video_start_and_duration(tmp_path: Path) -> None:
    source = _make_video(tmp_path / "in.mp4", duration=2.0)
    output = tmp_path / "out.mp4"
    info = normalize_video(
        source,
        output,
        encoder="libx264",
        width=320,
        height=180,
        fps=24,
        fit_mode="pad",
        start_sec=0.5,
        duration_sec=1.0,
    )
    assert output.exists()
    assert (info.width, info.height) == (320, 180)
    assert info.duration_sec == pytest.approx(1.0, abs=0.35)


def test_normalize_video_invalid_start_or_duration(tmp_path: Path) -> None:
    source = _make_video(tmp_path / "in.mp4", duration=0.5)
    with pytest.raises(ValueError):
        normalize_video(
            source, tmp_path / "a.mp4", encoder="libx264", fit_mode="pad", start_sec=-1.0
        )
    with pytest.raises(ValueError):
        normalize_video(
            source,
            tmp_path / "b.mp4",
            encoder="libx264",
            fit_mode="pad",
            duration_sec=0.0,
        )


# -- download_audio_section --------------------------------------------------------------------


def test_download_audio_section_builds_command_and_returns_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}
    expected = tmp_path / "audio [abc].wav"

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        expected.write_bytes(b"audio")
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=f"{expected}\n", stderr=""
        )

    monkeypatch.setattr("vf_vault.extractors.video.subprocess.run", fake_run)
    result = download_audio_section(
        "https://example.com/track", tmp_path, start_sec=1.0, end_sec=3.0
    )
    assert result == expected
    cmd = captured["cmd"]
    assert isinstance(cmd, list)
    assert "-x" in cmd
    assert "--audio-format" in cmd
    assert "*1.0-3.0" in cmd


def test_download_audio_section_validates_range_before_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    called = {"value": False}

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        called["value"] = True
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout="x\n", stderr=""
        )

    monkeypatch.setattr("vf_vault.extractors.video.subprocess.run", fake_run)
    with pytest.raises(ValueError):
        download_audio_section(
            "https://example.com/track", tmp_path, start_sec=3.0, end_sec=3.0
        )
    assert called["value"] is False


# -- normalize_sfx sem o 4º FFmpeg --------------------------------------------------------------


def test_normalize_sfx_uses_at_most_three_ffmpeg_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = synthesize_sfx("whoosh", tmp_path / "raw.wav")
    calls = {"count": 0}
    original_run = cast(Any, audio_module).run_ffmpeg

    def counting_run_ffmpeg(
        cmd: list[str], *, cleanup: Path | None = None
    ) -> subprocess.CompletedProcess[str]:
        calls["count"] += 1
        return cast(
            subprocess.CompletedProcess[str], original_run(cmd, cleanup=cleanup)
        )

    monkeypatch.setattr("vf_vault.media.audio.run_ffmpeg", counting_run_ffmpeg)
    info = normalize_sfx(source, tmp_path / "normalized.wav")
    assert calls["count"] <= 3
    assert info.lufs is not None and -20.0 < info.lufs < -12.0
    assert info.peak_db is not None and info.peak_db <= 0.0
    assert info.peak_offset_sec >= 0.0


# -- ingest: default_alpha_format ---------------------------------------------------------------


def test_ingest_tweet_respects_default_alpha_format(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path, default_alpha_format="mov")
    repo = AssetRepository(settings)
    captured: dict[str, object] = {}

    def fake_render(
        payload: TweetCardPayload,
        output_path: Path,
        options: RenderOptions | None = None,
    ) -> None:
        captured["output"] = str(output_path)
        captured["alpha_format"] = options.alpha_format if options else None
        captured["alpha"] = options.alpha if options else None
        _make_video(Path(output_path), duration=0.5)

    tweet_data = SimpleNamespace(
        has_video=False,
        avatar_url=None,
        media_urls=[],
        author_name="Ana",
        author_handle="ana",
        text="hello alpha",
        created_at="",
        verified=True,
        likes=None,
        retweets=None,
        tweet_id="123",
    )

    class _StubProvider:
        def fetch(self, _url: str) -> Any:
            return tweet_data

    monkeypatch.setattr(
        ingest_module, "resolve_tweet_provider", lambda _settings: _StubProvider()
    )
    monkeypatch.setattr(ingest_module, "render_tweet_card", fake_render)
    monkeypatch.setattr(
        ingest_module, "download_image_as_data_uri", lambda _url: None
    )

    pipeline = IngestPipeline(settings, repo, None)
    work_dir = tmp_path / "work"
    work_dir.mkdir(parents=True, exist_ok=True)
    records = pipeline._ingest_tweet(
        "https://x.com/ana/status/123",
        work_dir,
        [],
        True,
        prefer_tweet_video=False,
        max_duplicate_sim=None,
        max_dhash_distance=None,
    )
    assert str(captured["output"]).endswith(".mov")
    assert captured["alpha_format"] == "mov"
    assert captured["alpha"] is True
    assert records[0].file_path.suffix == ".mov"


# -- _find_visual_duplicate só vídeos ------------------------------------------------------------


def test_find_visual_duplicate_ignores_sfx_and_music_embeddings(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    embedder = FakeEmbedder()
    pipeline = IngestPipeline(settings, repo, embedder)
    candidate = tmp_path / "candidate.png"
    Image.new("RGB", (32, 32), (255, 0, 0)).save(candidate, format="PNG")
    vector = embedder.embed_image(candidate)

    sfx_record = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "whoosh.wav",
            sha256=hashlib.sha256(b"dup-sfx").hexdigest(),
            source_type="sfx",
            duration_sec=1.0,
            title="whoosh dup",
            media_type="sfx",
        ),
        tags=["sfx:whoosh"],
    )
    repo.set_status(sfx_record.id, "approved")
    repo.upsert_embedding(
        sfx_record.id,
        embedder.model_id,
        vector.astype("float32").tobytes(),
        dim=int(vector.size),
    )
    assert pipeline._find_visual_duplicate(candidate) is None

    engine = SemanticSearchEngine(repo, embedder)
    media_path = tmp_path / "video.mp4"
    media_path.write_bytes(b"fake-video-dup")
    video_record = repo.create_asset(
        AssetCreate(
            file_path=media_path,
            sha256=hashlib.sha256(b"dup-video").hexdigest(),
            thumb_path=candidate,
            source_type="footage",
            duration_sec=2.0,
            width=1920,
            height=1080,
            title="video dup",
        ),
        tags=["tipo:footage"],
    )
    repo.set_status(video_record.id, "approved")
    engine.index_asset(video_record.id)
    assert pipeline._find_visual_duplicate(candidate) == video_record.id


# -- render_batch_parallel: reuso + isolamento + ordem -------------------------------------------


def _tweet_template_path() -> Path:
    from vf_vault.render_bridge import builtin_templates_via_mograph

    templates = builtin_templates_via_mograph().get("templates") or []
    for item in templates:
        if isinstance(item, dict) and item.get("slug") == "tweet":
            return Path(str(item["file_path"]))
    raise AssertionError("template tweet não encontrado no vf-mograph")


def _tweet_job(job_id: str, output: Path, text: str) -> RenderJob:
    payload = TweetCardPayload(
        author_name="Ana", author_handle="ana", text=text
    ).model_dump(mode="json")
    return RenderJob(
        job_id=job_id,
        template_path=_tweet_template_path(),
        payload=payload,
        output_path=output,
        options=RenderOptions(
            width=320, height=180, fps=10, duration_sec=0.5, encoder="libx264"
        ),
    )


def test_render_batch_parallel_three_jobs_two_workers(tmp_path: Path) -> None:
    out1 = tmp_path / "one.mp4"
    out_bad = tmp_path / "bad.mp4"
    out2 = tmp_path / "two.mp4"
    bad_job = _tweet_job("bad", out_bad, "quebra")
    bad_job = bad_job.model_copy(update={"template_path": tmp_path / "missing.html"})
    jobs = [
        _tweet_job("one", out1, "primeiro"),
        bad_job,
        _tweet_job("two", out2, "segundo"),
    ]
    results = render_batch_parallel(jobs, max_workers=2)
    assert [result.job_id for result in results] == ["one", "bad", "two"]
    assert results[0].error is None and results[0].info is not None
    assert results[1].info is None and results[1].error
    assert "FileNotFoundError" in str(results[1].error)
    assert results[2].error is None and results[2].info is not None
    assert out1.exists() and out2.exists()
