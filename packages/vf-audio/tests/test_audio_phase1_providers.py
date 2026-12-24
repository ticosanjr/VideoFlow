from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError
from vf_core.audio import measure_loudness
from vf_core.ffmpeg import find_ffmpeg, probe_media, run_ffmpeg_safe

import vf_audio
from vf_audio.models import (
    AudioCandidate,
    AudioCueSuggestion,
    MusicPlacement,
    SfxPlacement,
)
from vf_audio.providers import (
    cleanup_unused_audio_pool,
    prepare_audio_wav,
    providers_status,
    search_audio,
)

ROOT = Path(__file__).resolve().parents[1]
_ALLOWED_THIRD_PARTY = {"fastmcp", "httpx", "numpy", "pydantic", "vf_core"}


def _make_tone(
    path: Path,
    *,
    seconds: float,
    freq: int = 440,
    sample_rate: int = 22050,
    channels: int = 1,
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            (f"sine=frequency={freq}:sample_rate={sample_rate}:duration={seconds}"),
            "-ac",
            str(channels),
            "-ar",
            str(sample_rate),
            "-c:a",
            "libmp3lame" if path.suffix == ".mp3" else "pcm_s16le",
            str(path),
        ],
        timeout=120.0,
        stage="audio_test_tone",
    )
    return path


def _tone_bytes(
    tmp_path: Path,
    name: str,
    *,
    seconds: float,
    freq: int = 440,
) -> bytes:
    return _make_tone(
        tmp_path / name,
        seconds=seconds,
        freq=freq,
    ).read_bytes()


def _clear_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FREESOUND_API_KEY", raising=False)
    monkeypatch.delenv("JAMENDO_CLIENT_ID", raising=False)


def test_audio_isolated_and_no_procedural_synthesis() -> None:
    source_dir = Path(vf_audio.__file__).parent
    combined = ""
    for path in sorted(source_dir.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        combined += text + "\n"
        tree = ast.parse(text)
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                modules = [node.module]
            for module in modules:
                top = module.split(".", 1)[0]
                assert top not in {"vf_cut", "vf_captions", "vf_broll"}
                assert top in sys.stdlib_module_names or top in _ALLOWED_THIRD_PARTY, (
                    f"{path}:{module}"
                )
    folded = combined.casefold()
    for token in (
        "sine=",
        "lavfi",
        "aevalsrc",
        "anoisesrc",
        "sawtooth",
        "numpy.random",
    ):
        assert token not in folded
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'vf-audio = "vf_audio.cli:main"' in pyproject
    assert 'vf-audio-mcp = "vf_audio.mcp_server:main"' in pyproject


def test_audio_models_validation() -> None:
    music = MusicPlacement(
        asset_id="music_1",
        local_path="/tmp/music.wav",
    )
    assert music.base_gain_db == -18.0
    assert music.duck_gain_db == -30.0
    assert music.end_sec == 0.0
    with pytest.raises(ValidationError, match="duck_gain_db"):
        MusicPlacement(
            asset_id="music_1",
            local_path="/tmp/music.wav",
            base_gain_db=-24.0,
            duck_gain_db=-18.0,
        )
    with pytest.raises(ValidationError, match="placement_invalid_bounds"):
        MusicPlacement(
            asset_id="music_1",
            local_path="/tmp/music.wav",
            start_sec=5.0,
            end_sec=5.0,
        )
    sfx = SfxPlacement(
        asset_id="sfx_1",
        local_path="/tmp/sfx.wav",
        at_sec=1.5,
    )
    assert sfx.max_duration_sec == 2.5
    assert sfx.gain_db == -18.0
    with pytest.raises(ValidationError):
        SfxPlacement(
            asset_id="sfx_1",
            local_path="/tmp/sfx.wav",
            at_sec=1.5,
            max_duration_sec=20.0,
        )
    with pytest.raises(ValidationError):
        AudioCandidate(
            candidate_id="x",
            kind="music",
            provider="local",
        )
    cue = AudioCueSuggestion(
        start_sec=0.0,
        end_sec=3.0,
        kind="sfx",
        suggested_queries=["whoosh soft"],
    )
    assert cue.kind == "sfx"
    with pytest.raises(ValidationError, match="cue_invalid_bounds"):
        AudioCueSuggestion(
            start_sec=3.0,
            end_sec=3.0,
            kind="sfx",
            suggested_queries=["whoosh soft"],
        )


def test_providers_status_keyless(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_keys(monkeypatch)
    status = providers_status()
    assert status["freesound"] == {
        "configured": False,
        "requires_key": True,
    }
    assert status["jamendo"]["configured"] is False
    assert status["openverse"] == {
        "configured": True,
        "requires_key": False,
    }
    assert status["wikimedia"]["requires_key"] is False
    assert status["local"]["requires_key"] is False
    assert status["archive"] == {
        "configured": True,
        "requires_key": False,
    }
    monkeypatch.setenv("FREESOUND_API_KEY", "secret")
    monkeypatch.setenv("JAMENDO_CLIENT_ID", "secret")
    configured = providers_status()
    assert configured["freesound"]["configured"] is True
    assert configured["jamendo"]["configured"] is True


def test_keyless_openverse_then_wikimedia_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    short_bytes = _tone_bytes(tmp_path, "short.mp3", seconds=2.0)

    def openverse_ok(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov1",
                            "title": "whoosh",
                            "duration": 2,
                            "license": "cc0",
                            "url": "https://cdn.test/short.mp3",
                            "foreign_landing_url": "https://ov.test/1",
                        },
                        {
                            "id": "ov2",
                            "title": "nc whoosh",
                            "duration": 2,
                            "license": "by-nc",
                            "url": "https://cdn.test/short.mp3",
                            "foreign_landing_url": "https://ov.test/2",
                        },
                    ]
                },
            )
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        transport=httpx.MockTransport(openverse_ok),
        source_mode="online_only",
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].provider == "openverse"
    assert candidates[0].license == "CC0"
    assert candidates[0].license_safe is True
    assert candidates[0].local_path.endswith(".wav")
    probe = probe_media(candidates[0].local_path)
    assert probe.sample_rate == 48000
    assert probe.channels == 2

    def failing_then_wikimedia(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(500, json={"error": "boom"})
        if "commons.wikimedia.org" in url:
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "7": {
                                "pageid": 7,
                                "title": "File:Whoosh.ogg",
                                "imageinfo": [
                                    {
                                        "url": "https://cdn.test/short.mp3",
                                        "mime": "audio/mpeg",
                                        "duration": 2.0,
                                        "descriptionurl": ("https://commons.test/7"),
                                        "extmetadata": {"LicenseShortName": {"value": "CC0"}},
                                    }
                                ],
                            }
                        }
                    }
                },
            )
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out2",
        kind="sfx",
        limit=1,
        providers=["openverse", "wikimedia"],
        transport=httpx.MockTransport(failing_then_wikimedia),
        source_mode="online_only",
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "wikimedia"
    assert any("openverse" in item and "500" in item for item in warnings)


def test_freesound_preview_hq_and_nc_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FREESOUND_API_KEY", "token")
    monkeypatch.delenv("JAMENDO_CLIENT_ID", raising=False)
    short_bytes = _tone_bytes(tmp_path, "fs.mp3", seconds=2.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "freesound.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 11,
                            "name": "nc sound",
                            "duration": 2.0,
                            "license": "Attribution Noncommercial",
                            "url": "https://fs.test/11",
                            "previews": {"preview-hq-mp3": ("https://cdn.test/nc.mp3")},
                        },
                        {
                            "id": 12,
                            "name": "free whoosh",
                            "duration": 2.0,
                            "license": "Creative Commons 0",
                            "url": "https://fs.test/12",
                            "previews": {
                                "preview": "https://cdn.test/preview.mp3",
                                "preview-hq-mp3": ("https://cdn.test/preview-hq.mp3"),
                            },
                        },
                    ]
                },
            )
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=5,
        providers=["freesound"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].candidate_id == "freesound-12"
    assert candidates[0].download_url.endswith("preview-hq.mp3")
    assert candidates[0].license == "CC0"


def test_freesound_429_falls_back_to_openverse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FREESOUND_API_KEY", "token")
    monkeypatch.delenv("JAMENDO_CLIENT_ID", raising=False)
    short_bytes = _tone_bytes(tmp_path, "fb.mp3", seconds=2.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "freesound.org" in url:
            return httpx.Response(429, json={"detail": "slow down"})
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov9",
                            "title": "whoosh",
                            "duration": 2,
                            "license": "cc0",
                            "url": "https://cdn.test/short.mp3",
                            "foreign_landing_url": "https://ov.test/9",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["freesound", "openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "openverse"
    assert any("freesound" in item and "429" in item for item in warnings)


def test_jamendo_attribution_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FREESOUND_API_KEY", raising=False)
    monkeypatch.setenv("JAMENDO_CLIENT_ID", "client")
    long_bytes = _tone_bytes(tmp_path, "long.mp3", seconds=11.0, freq=220)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.jamendo.com" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 99,
                            "name": "corporate bed",
                            "duration": 180,
                            "license_ccurl": ("https://creativecommons.org/licenses/by/3.0/"),
                            "shareurl": "https://jamendo.test/99",
                            "audiodownload_allowed": False,
                            "audiodownload": "",
                            "audio": "https://cdn.test/long.mp3",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=long_bytes)

    denied, _denied_warnings = search_audio(
        "corporate",
        tmp_path / "denied",
        kind="music",
        limit=1,
        providers=["jamendo"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert denied == []

    allowed, warnings = search_audio(
        "corporate",
        tmp_path / "allowed",
        min_duration_sec=0,
        kind="music",
        limit=1,
        providers=["jamendo"],
        allow_attribution=True,
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert warnings == []
    assert len(allowed) == 1
    assert allowed[0].provider == "jamendo"
    assert allowed[0].license == "CC-BY"
    assert allowed[0].attribution_required is True
    assert allowed[0].source_url == "https://jamendo.test/99"
    assert allowed[0].local_path.endswith(".wav")


def test_local_audio_dir_kind_and_duration(
    tmp_path: Path,
) -> None:
    media = tmp_path / "media"
    music = _make_tone(
        media / "music" / "corporate ambient.wav",
        seconds=11.0,
        freq=220,
    )
    _make_tone(
        media / "music" / "short bed.wav",
        seconds=2.0,
        freq=330,
    )
    sfx = _make_tone(
        media / "sfx" / "whoosh soft.mp3",
        seconds=1.0,
        freq=880,
    )
    music_candidates, music_warnings = search_audio(
        "corporate",
        tmp_path / "music-out",
        kind="music",
        limit=5,
        local_audio_dir=media,
        providers=["local"],
        min_duration_sec=0,
        source_mode="online_only",
    )
    assert music_warnings == []
    assert [item.local_path for item in music_candidates] == [str(music.resolve())]
    assert music_candidates[0].license == "local_curated"
    assert music_candidates[0].license_safe is True
    assert music_candidates[0].duration_sec >= 10.0

    sfx_candidates, sfx_warnings = search_audio(
        "whoosh",
        tmp_path / "sfx-out",
        kind="sfx",
        limit=5,
        local_audio_dir=media,
        providers=["local"],
        source_mode="online_only",
    )
    assert sfx_warnings == []
    assert [item.local_path for item in sfx_candidates] == [str(sfx.resolve())]
    assert sfx_candidates[0].kind == "sfx"


def test_corrupt_download_discarded_without_leftovers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "bad1",
                            "title": "corrupt",
                            "duration": 2,
                            "license": "cc0",
                            "url": "https://cdn.test/bad.mp3",
                            "foreign_landing_url": "https://ov.test/bad",
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            content=b"<html>not audio</html>",
            headers={"content-type": "text/html"},
        )

    output = tmp_path / "out"
    candidates, warnings = search_audio(
        "corrupt",
        output,
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert candidates == []
    assert any("openverse" in item for item in warnings)
    leftovers = [path for path in output.rglob("*") if path.is_file()]
    assert leftovers == []


def test_prepare_audio_wav_converts_and_rejects_corrupt(
    tmp_path: Path,
) -> None:
    source = _make_tone(
        tmp_path / "source.mp3",
        seconds=2.0,
        freq=440,
        sample_rate=22050,
        channels=1,
    )
    dest = tmp_path / "prepared.wav"
    prepared, probe = prepare_audio_wav(source, dest)
    assert prepared == dest.resolve()
    assert probe.sample_rate == 48000
    assert probe.channels == 2
    assert probe.has_audio is True
    assert 1.8 <= probe.duration_sec <= 2.2

    normalized_dest = tmp_path / "normalized.wav"
    _path, normalized_probe = prepare_audio_wav(
        source,
        normalized_dest,
        target_lufs=-16.0,
    )
    assert normalized_probe.sample_rate == 48000
    assert normalized_probe.channels == 2
    measured_lufs, _tp = measure_loudness(normalized_dest)
    assert abs(measured_lufs - (-16.0)) <= 2.5

    corrupt = tmp_path / "corrupt.mp3"
    corrupt.write_bytes(b"not an mp3 at all")
    bad_dest = tmp_path / "bad.wav"
    with pytest.raises(ValueError, match="invalid_audio_asset"):
        prepare_audio_wav(corrupt, bad_dest)
    assert not bad_dest.exists()
    assert not list(tmp_path.glob("*.tmp.*"))

    with pytest.raises(FileNotFoundError, match="audio_asset_missing"):
        prepare_audio_wav(tmp_path / "missing.mp3", tmp_path / "x.wav")


def test_prepare_audio_wav_cache_hit_and_disable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_audio import providers as audio_providers

    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    monkeypatch.delenv("VF_STUDIO_CACHE_DIR", raising=False)
    pool = tmp_path / "pool"
    monkeypatch.setenv("VF_STUDIO_MEDIA_POOL_DIR", str(pool))
    source = _make_tone(
        tmp_path / "prepared_source.mp3",
        seconds=2.0,
        freq=440,
        sample_rate=22050,
        channels=1,
    )
    commands: list[list[str]] = []
    real_run = audio_providers.run_ffmpeg_safe

    def counting_run(command, **kwargs):
        commands.append([str(part) for part in command])
        return real_run(command, **kwargs)

    monkeypatch.setattr(audio_providers, "run_ffmpeg_safe", counting_run)
    dest_one = tmp_path / "out_one" / "prepared.wav"
    dest_two = tmp_path / "out_two" / "prepared.wav"
    first_path, first_probe = prepare_audio_wav(
        source,
        dest_one,
        kind="sfx",
    )
    assert first_path == dest_one.resolve()
    assert first_probe.sample_rate == 48000
    first_count = len(commands)
    assert first_count > 0
    second_path, second_probe = prepare_audio_wav(
        source,
        dest_two,
        kind="sfx",
    )
    assert second_path == dest_two.resolve()
    assert second_probe.sample_rate == 48000
    assert len(commands) == first_count
    sidecars = list((pool / "audio" / "prepared_audio").glob("*.json"))
    assert len(sidecars) == 1
    sidecar_payload = json.loads(sidecars[0].read_text(encoding="utf-8"))
    assert "leading_silence_sec" in sidecar_payload
    assert "peak_offset_sec" in sidecar_payload

    disabled_pool = tmp_path / "pool_disabled"
    monkeypatch.setenv("VF_STUDIO_MEDIA_POOL_DIR", str(disabled_pool))
    monkeypatch.setenv("VF_STUDIO_DISABLE_SHARED_CACHE", "1")
    disabled_one = tmp_path / "disabled_one" / "prepared.wav"
    disabled_two = tmp_path / "disabled_two" / "prepared.wav"
    before = len(commands)
    prepare_audio_wav(source, disabled_one, kind="sfx")
    after_first = len(commands)
    assert after_first > before
    prepare_audio_wav(source, disabled_two, kind="sfx")
    assert len(commands) > after_first
    assert not disabled_pool.exists()


def test_wikimedia_user_agent_headers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    short_bytes = _tone_bytes(tmp_path, "ua.mp3", seconds=2.0)
    seen_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        url = str(request.url)
        if "commons.wikimedia.org" in url:
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "3": {
                                "pageid": 3,
                                "title": "File:Whoosh.ogg",
                                "imageinfo": [
                                    {
                                        "url": "https://cdn.test/ua.mp3",
                                        "mime": "audio/mpeg",
                                        "duration": 2.0,
                                        "descriptionurl": ("https://commons.test/3"),
                                        "extmetadata": {"LicenseShortName": {"value": "CC0"}},
                                    }
                                ],
                            }
                        }
                    }
                },
            )
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["wikimedia"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert warnings == []
    assert len(candidates) == 1
    assert seen_headers
    for headers in seen_headers:
        user_agent = headers.get("user-agent", "")
        assert user_agent.startswith("VFStudio/2.0 (")
        assert "github.com/ticosanjr/vf-studio" in user_agent
        assert headers.get("api-user-agent") == user_agent


def test_archive_keyless_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    short_bytes = _tone_bytes(tmp_path, "ia.mp3", seconds=2.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "archive.org/advancedsearch.php" in url:
            return httpx.Response(
                200,
                json={
                    "response": {
                        "docs": [
                            {
                                "identifier": "whoosh_item",
                                "title": "Soft Whoosh",
                                "duration": "0:02",
                            }
                        ]
                    },
                },
            )
        if "archive.org/metadata/" in url:
            return httpx.Response(
                200,
                json={
                    "metadata": {
                        "title": "Soft Whoosh",
                        "license": "publicdomain",
                        "duration": "0:02",
                    },
                    "files": [
                        {
                            "name": "whoosh_item.ogg",
                            "size": "2048",
                        },
                        {
                            "name": "whoosh_item.mp3",
                            "size": "4096",
                        },
                    ],
                },
            )
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["archive"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].provider == "archive"
    assert candidates[0].license in {"CC0", "Public Domain"}
    assert candidates[0].download_url.endswith("whoosh_item.mp3")
    assert Path(candidates[0].local_path).is_file()


def test_sfx_short_token_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    short_bytes = _tone_bytes(tmp_path, "fb.mp3", seconds=2.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            query = request.url.params.get("q", "")
            if "cinematic" in query:
                return httpx.Response(200, json={"results": []})
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ovfb",
                            "title": "whoosh",
                            "duration": 2,
                            "license": "cc0",
                            "url": "https://cdn.test/fb.mp3",
                            "foreign_landing_url": "https://ov.test/fb",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh cinematic",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].query == "whoosh cinematic"


def test_openverse_504_retries_then_succeeds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    music_bytes = _tone_bytes(tmp_path, "music.mp3", seconds=12.0)
    calls = {"openverse": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            calls["openverse"] += 1
            if calls["openverse"] < 3:
                return httpx.Response(504, json={"error": "gateway timeout"})
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-retry",
                            "title": "calm piano loop",
                            "creator": None,
                            "duration": 30,
                            "license": "by",
                            "license_version": "4.0",
                            "url": "https://cdn.test/music.mp3",
                            "foreign_landing_url": "https://ov.test/retry",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=music_bytes)

    candidates, warnings = search_audio(
        "calm piano",
        tmp_path / "out",
        kind="music",
        limit=1,
        allow_attribution=True,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )

    assert calls["openverse"] == 3
    assert len(candidates) == 1
    assert candidates[0].creator == "Unknown"
    assert candidates[0].license_version == "4.0"
    assert candidates[0].query == "calm piano"


def test_anti_vocal_rejects_vocal_music_by_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    music_bytes = _tone_bytes(tmp_path, "bed.mp3", seconds=12.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-vocal",
                            "title": "Electro Vocal Mix",
                            "duration": 30,
                            "license": "cc0",
                            "url": "https://cdn.test/vocal.mp3",
                            "foreign_landing_url": "https://ov.test/vocal",
                        },
                        {
                            "id": "ov-calm",
                            "title": "Calm Instrumental Bed",
                            "duration": 30,
                            "license": "cc0",
                            "url": "https://cdn.test/calm.mp3",
                            "foreign_landing_url": "https://ov.test/calm",
                        },
                    ]
                },
            )
        return httpx.Response(200, content=music_bytes)

    candidates, _warnings = search_audio(
        "electronic",
        tmp_path / "out",
        kind="music",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert [candidate.title for candidate in candidates] == ["Calm Instrumental Bed"]

    candidates_allowed, _warnings_allowed = search_audio(
        "electronic",
        tmp_path / "out2",
        kind="music",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        allow_vocals=True,
        source_mode="online_only",
    )
    assert {candidate.title for candidate in candidates_allowed} == {
        "Electro Vocal Mix",
        "Calm Instrumental Bed",
    }


def test_sfx_long_burst_trim_and_duration_limits(
    tmp_path: Path,
) -> None:
    import wave as wav_module

    from vf_audio import providers as audio_providers

    assert audio_providers._duration_acceptable("sfx", 22.0) is True
    assert audio_providers._duration_acceptable("sfx", 50.0) is False

    def write_wav(path: Path, bursts: list[tuple[int, int]]) -> Path:
        sample_rate = 48000
        total = 22 * sample_rate
        samples = bytearray(total * 2)
        for start_sec, end_sec in bursts:
            for index in range(start_sec * sample_rate, end_sec * sample_rate):
                value = int(16000 * (1 if index % 2 == 0 else -1))
                samples[index * 2 : index * 2 + 2] = value.to_bytes(2, "little", signed=True)
        with wav_module.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(sample_rate)
            handle.writeframes(bytes(samples))
        return path

    burst_source = write_wav(tmp_path / "burst.wav", [(10, 12)])
    dest = tmp_path / "trimmed.wav"
    prepared, probe = prepare_audio_wav(
        burst_source,
        dest,
        kind="sfx",
    )
    assert prepared == dest.resolve()
    assert 2.4 <= probe.duration_sec <= 2.6

    silence_source = write_wav(tmp_path / "silence.wav", [])
    with pytest.raises(ValueError, match="sfx_pure_silence"):
        prepare_audio_wav(
            silence_source,
            tmp_path / "silence_out.wav",
            kind="sfx",
        )


def test_sfx_speech_blocklist_and_catalog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone_bytes = _tone_bytes(tmp_path, "whoosh.mp3", seconds=1.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ll1",
                            "title": ("LL-Q1860 (eng)-Vealhurl-whoosh.wav"),
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": ("https://ov.test/ll1"),
                            "creator": "Vealhurl",
                        },
                        {
                            "id": "pron1",
                            "title": "Pronunciation of whoosh",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": ("https://ov.test/pron1"),
                            "creator": "Someone",
                        },
                        {
                            "id": "clean1",
                            "title": "Whoosh transition",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": ("https://ov.test/clean1"),
                            "creator": "Ada Lovelace",
                        },
                    ]
                },
            )
        return httpx.Response(200, content=tone_bytes)

    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=5,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )

    assert [c.candidate_id for c in candidates] == ["openverse-clean1"]
    catalog = json.loads((tmp_path / "out" / "audio_catalog.json").read_text(encoding="utf-8"))
    assert set(catalog) == {"openverse-clean1"}
    entry = catalog["openverse-clean1"]
    assert entry["creator"] == "Ada Lovelace"
    assert entry["provider"] == "openverse"
    assert Path(entry["local_path"]).is_file()


def test_placement_requires_local_path_or_candidate() -> None:
    with pytest.raises(ValidationError, match="missing_audio_path"):
        MusicPlacement(asset_id="music_1")
    with pytest.raises(ValidationError, match="missing_audio_path"):
        SfxPlacement(asset_id="sfx_1", at_sec=1.0)
    by_candidate = SfxPlacement(
        asset_id="sfx_1",
        candidate_id="openverse-clean1",
        at_sec=1.0,
    )
    assert by_candidate.local_path == ""
    assert by_candidate.candidate_id == "openverse-clean1"


def test_search_downloads_into_audio_pool_and_zero_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tone_bytes = _tone_bytes(tmp_path, "whoosh.mp3", seconds=1.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "pool1",
                            "title": "Whoosh transition",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": ("https://ov.test/pool1"),
                            "creator": "Ada Lovelace",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=tone_bytes)

    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert len(candidates) == 1
    assert Path(candidates[0].local_path).parent.name == "audio_pool"
    assert not list((tmp_path / "out").glob("*.wav"))

    empty_dir = tmp_path / "empty media"
    empty_dir.mkdir()
    none_candidates, none_warnings = search_audio(
        "whoosh",
        tmp_path / "out2",
        kind="sfx",
        limit=1,
        local_audio_dir=empty_dir,
        providers=["local"],
        source_mode="online_only",
    )
    assert none_candidates == []
    assert any("audio_search_no_results" in warning for warning in none_warnings)


def test_whoosh_weather_titles_blocked(tmp_path: Path) -> None:
    tone_bytes = _tone_bytes(tmp_path, "whoosh.mp3", seconds=1.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "snow1",
                            "title": "snow wind whoosh loop",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": ("https://ov.test/snow1"),
                            "creator": "Snow Person",
                        },
                        {
                            "id": "clean1",
                            "title": "Whoosh transition",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": ("https://ov.test/clean1"),
                            "creator": "Ada Lovelace",
                        },
                    ]
                },
            )
        return httpx.Response(200, content=tone_bytes)

    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "weather out",
        kind="sfx",
        limit=5,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert [c.candidate_id for c in candidates] == ["openverse-clean1"]


def test_cleanup_unused_audio_pool(tmp_path: Path) -> None:
    output = tmp_path / "cleanup out"
    pool = output / "audio_pool"
    pool.mkdir(parents=True)
    (pool / "used.wav").write_bytes(b"used")
    (pool / "unused.wav").write_bytes(b"unused")
    (pool / "audio_catalog.json").write_text("{}", encoding="utf-8")
    manifests_dir = output / "manifests"
    manifests_dir.mkdir()
    (manifests_dir / "audio.json").write_text(
        json.dumps(
            {
                "stage": "audio",
                "assets": [
                    {
                        "asset_id": "used",
                        "path": str((pool / "used.wav").resolve()),
                    }
                ],
                "meta": {},
            }
        ),
        encoding="utf-8",
    )

    result = cleanup_unused_audio_pool(output)

    assert result["removed"] == ["unused.wav"]
    assert (pool / "used.wav").is_file()
    assert (pool / "audio_catalog.json").is_file()

    with pytest.raises(FileNotFoundError, match="audio_manifest_missing"):
        cleanup_unused_audio_pool(tmp_path / "missing manifest out")


def test_cleanup_unused_audio_pool_preserves_non_audio_files(
    tmp_path: Path,
) -> None:
    output = tmp_path / "cleanup protected out"
    pool = output / "audio_pool"
    pool.mkdir(parents=True)
    (pool / "used.wav").write_bytes(b"used")
    (pool / "orphan.wav").write_bytes(b"orphan")
    (pool / "orphan_upper.MP3").write_bytes(b"orphan-mp3")
    (pool / "progress.json").write_text("{}", encoding="utf-8")
    (pool / "progress_audio.json").write_text("{}", encoding="utf-8")
    (pool / "audio_catalog.json").write_text("{}", encoding="utf-8")
    (pool / "review_audio.html").write_text("<html></html>", encoding="utf-8")
    (pool / "notes.txt").write_text("keep", encoding="utf-8")
    manifests_dir = output / "manifests"
    manifests_dir.mkdir()
    (manifests_dir / "audio.json").write_text(
        json.dumps(
            {
                "stage": "audio",
                "assets": [
                    {
                        "asset_id": "used",
                        "path": str((pool / "used.wav").resolve()),
                    }
                ],
                "meta": {},
            }
        ),
        encoding="utf-8",
    )

    result = cleanup_unused_audio_pool(output)

    assert sorted(result["removed"]) == ["orphan.wav", "orphan_upper.MP3"]
    assert (pool / "used.wav").is_file()
    for preserved in (
        "progress.json",
        "progress_audio.json",
        "audio_catalog.json",
        "review_audio.html",
        "notes.txt",
    ):
        assert (pool / preserved).is_file(), preserved


def _coverr_handler(music_bytes: bytes, calls: dict[str, int]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "coverr.co/api/music" in url:
            calls["api"] += 1
            return httpx.Response(
                200,
                json={
                    "tracks": [
                        {
                            "id": 1,
                            "title": "Happy song with vocals",
                            "tags": ["vocals", "pop"],
                            "description": "Upbeat vocal track",
                            "duration": 30,
                            "license": "CC0",
                            "download_url": ("https://cdn.test/vocal.mp3"),
                        },
                        {
                            "id": 2,
                            "title": ("Corporate uplifting instrumental"),
                            "tags": ["corporate", "bright"],
                            "description": "Instrumental bed",
                            "duration": 32,
                            "license": "CC0",
                            "download_url": ("https://cdn.test/bed.mp3"),
                        },
                    ]
                },
            )
        return httpx.Response(200, content=music_bytes)

    return httpx.MockTransport(handler)


def test_coverr_music_filters_vocals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COVERR_API_KEY", "test-key")
    music_bytes = _tone_bytes(tmp_path, "bed.mp3", seconds=11.0, freq=330)
    calls = {"api": 0}
    transport = _coverr_handler(music_bytes, calls)

    candidates, _warnings = search_audio(
        "corporate",
        tmp_path / "coverr out",
        kind="music",
        limit=5,
        providers=["coverr"],
        transport=transport,
        source_mode="online_only",
    )
    assert [c.candidate_id for c in candidates] == ["coverr-2"]
    assert candidates[0].provider == "coverr"
    assert candidates[0].license == "Coverr"
    assert candidates[0].attribution_required is True
    assert Path(candidates[0].local_path).parent.name == "audio_pool"

    with_vocals, _w = search_audio(
        "corporate",
        tmp_path / "coverr vocals out",
        kind="music",
        limit=5,
        providers=["coverr"],
        allow_vocals=True,
        transport=transport,
        source_mode="online_only",
    )
    assert {c.candidate_id for c in with_vocals} == {
        "coverr-1",
        "coverr-2",
    }


def test_coverr_sfx_only_warning(tmp_path: Path) -> None:
    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "sfx coverr out",
        kind="sfx",
        limit=1,
        providers=["coverr"],
        source_mode="online_only",
    )
    assert candidates == []
    assert "coverr_supports_music_only" in warnings


def test_search_cache_hit_skips_second_http_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone_bytes = _tone_bytes(tmp_path, "whoosh.mp3", seconds=1.0)
    calls = {"api": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            calls["api"] += 1
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-cache",
                            "title": "Whoosh transition",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": ("https://ov.test/cache"),
                            "creator": "Ada Lovelace",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=tone_bytes)

    transport = httpx.MockTransport(handler)
    first, _w1 = search_audio(
        "whoosh",
        tmp_path / "cache out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=transport,
        source_mode="online_only",
    )
    assert calls["api"] == 1
    second, _w2 = search_audio(
        "whoosh",
        tmp_path / "cache out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=transport,
        source_mode="online_only",
    )
    assert second[0].candidate_id == first[0].candidate_id
    assert calls["api"] == 1


def test_sfx_taxonomy_fallback_multiword_query(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone_bytes = _tone_bytes(tmp_path, "riser.mp3", seconds=2.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            query = request.url.params.get("q", "")
            if query == "riser":
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "id": "riser-1",
                                "title": "riser swell",
                                "duration": 2,
                                "license": "cc0",
                                "url": "https://cdn.test/riser.mp3",
                                "foreign_landing_url": ("https://ov.test/riser"),
                            }
                        ]
                    },
                )
            return httpx.Response(200, json={"results": []})
        return httpx.Response(200, content=tone_bytes)

    candidates, _warnings = search_audio(
        "cinematic riser",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "openverse"
    assert candidates[0].query == "cinematic riser"


def test_search_music_min_duration_preference_and_fallback(
    tmp_path: Path,
) -> None:
    media = tmp_path / "media"
    long_tone = _make_tone(media / "music" / "long bed.wav", seconds=65.0, freq=220)
    _make_tone(media / "music" / "short.wav", seconds=11.0, freq=330)
    candidates, warnings = search_audio(
        "bed",
        tmp_path / "out",
        kind="music",
        limit=5,
        local_audio_dir=media,
        providers=["local"],
        min_duration_sec=60.0,
        use_cache=False,
        source_mode="online_only",
    )
    assert [c.local_path for c in candidates] == [str(long_tone.resolve())]
    assert "music_short_track_fallback" not in warnings

    short_only = tmp_path / "short_only"
    short = _make_tone(short_only / "music" / "tiny.wav", seconds=11.0, freq=440)
    candidates2, warnings2 = search_audio(
        "tiny",
        tmp_path / "out2",
        kind="music",
        limit=5,
        local_audio_dir=short_only,
        providers=["local"],
        min_duration_sec=60.0,
        use_cache=False,
        source_mode="online_only",
    )
    assert [c.local_path for c in candidates2] == [str(short.resolve())]
    assert "music_short_track_fallback" in warnings2


def _sfx_openverse_handler(
    tmp_path: Path,
    *,
    duration: float,
    title: str,
):
    tone = _tone_bytes(tmp_path, "sfx_dl.mp3", seconds=duration)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-sfx-1",
                            "title": title,
                            "duration": duration,
                            "license": "cc0",
                            "url": "https://cdn.test/sfx.mp3",
                            "foreign_landing_url": "https://ov.test/sfx",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=tone)

    return handler


def test_search_sfx_short_accepted_without_min_duration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(
            _sfx_openverse_handler(tmp_path, duration=0.8, title="whoosh soft")
        ),
        source_mode="online_only",
    )
    assert len(candidates) == 1
    assert candidates[0].duration_sec <= 3.5
    catalog = json.loads((tmp_path / "out" / "audio_catalog.json").read_text(encoding="utf-8"))
    entry = catalog[candidates[0].candidate_id]
    assert entry["candidate_id"] == candidates[0].candidate_id


def test_search_sfx_long_source_rejected_unless_max_raised(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    handler = _sfx_openverse_handler(tmp_path, duration=7.0, title="whoosh soft")
    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    # v1.10 rescue: 7 s clean whoosh is accepted as trim fallback
    # (<= 12 s) instead of being discarded.
    assert len(candidates) == 1
    assert candidates[0].duration_sec > 3.5
    assert "sfx_long_candidate_will_trim_to_peak" in warnings

    accepted, _w = search_audio(
        "whoosh",
        tmp_path / "out2",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        max_duration_sec=10.0,
        use_cache=False,
        source_mode="online_only",
    )
    assert len(accepted) == 1
    assert accepted[0].duration_sec > 3.5


def test_search_sfx_reject_terms(tmp_path: Path) -> None:
    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(
            _sfx_openverse_handler(tmp_path, duration=0.8, title="laser compilation whoosh")
        ),
        source_mode="online_only",
    )
    assert candidates == []


def test_search_music_default_min_duration_is_60(tmp_path: Path) -> None:
    media = tmp_path / "media"
    short = _make_tone(media / "music" / "tiny.wav", seconds=11.0, freq=440)
    candidates, warnings = search_audio(
        "tiny",
        tmp_path / "out",
        kind="music",
        limit=5,
        local_audio_dir=media,
        providers=["local"],
        use_cache=False,
        source_mode="online_only",
    )
    # Default resolves to 60 s: no long track -> fallback warning,
    # but the short track is still returned (existing fallback rule).
    assert [c.local_path for c in candidates] == [str(short.resolve())]
    assert "music_short_track_fallback" in warnings


def test_search_sfx_shared_downloads_cache_single_http(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone = _tone_bytes(tmp_path, "dl.mp3", seconds=0.8)
    calls = {"cdn": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-dl-1",
                            "title": "whoosh soft",
                            "duration": 0.8,
                            "license": "cc0",
                            "url": "https://cdn.test/dl.mp3",
                            "foreign_landing_url": "https://ov.test/dl",
                        }
                    ]
                },
            )
        calls["cdn"] += 1
        return httpx.Response(200, content=tone)

    transport = httpx.MockTransport(handler)
    shared = tmp_path / "shared"
    first, _w1 = search_audio(
        "whoosh",
        tmp_path / "out1",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=transport,
        use_cache=False,
        shared_cache_dir=str(shared),
        source_mode="online_only",
    )
    assert len(first) == 1
    assert calls["cdn"] == 1
    cached_files = list((shared / "downloads").glob("*.wav"))
    assert len(cached_files) == 1
    assert cached_files[0].stat().st_size > 0

    second, _w2 = search_audio(
        "whoosh",
        tmp_path / "out2",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=transport,
        use_cache=False,
        shared_cache_dir=str(shared),
        source_mode="online_only",
    )
    assert len(second) == 1
    # Served from the shared downloads cache: no second HTTP fetch.
    assert calls["cdn"] == 1
    assert second[0].local_path.startswith(str((tmp_path / "out2").resolve()))
    assert Path(second[0].local_path).is_file()


def test_search_sfx_corrupt_shared_download_redownloads(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    shared = tmp_path / "shared"
    downloads = shared / "downloads"
    downloads.mkdir(parents=True)
    (downloads / "openverse-ov-dl-1.wav").write_bytes(b"")  # corrupt/empty
    tone = _tone_bytes(tmp_path, "dl2.mp3", seconds=0.8)
    calls = {"cdn": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-dl-1",
                            "title": "whoosh soft",
                            "duration": 0.8,
                            "license": "cc0",
                            "url": "https://cdn.test/dl.mp3",
                            "foreign_landing_url": "https://ov.test/dl",
                        }
                    ]
                },
            )
        calls["cdn"] += 1
        return httpx.Response(200, content=tone)

    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        shared_cache_dir=str(shared),
        source_mode="online_only",
    )
    assert len(candidates) == 1
    assert calls["cdn"] == 1
    assert (downloads / "openverse-ov-dl-1.wav").stat().st_size > 0


def test_search_sfx_approved_auto_strict_no_http(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    approved = tmp_path / "approved" / "sfx"
    approved.mkdir(parents=True)
    _make_tone(approved / "whoosh_clean.wav", seconds=0.8, freq=660)
    _make_tone(approved / "click_soft.wav", seconds=0.5, freq=880)
    calls = {"total": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["total"] += 1
        return httpx.Response(404)

    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        approved_dir=str(approved),
        source_mode="auto",
    )
    assert calls["total"] == 0
    assert [c.title for c in candidates] == [
        "whoosh_clean",
        "click_soft",
    ]
    assert all(c.provider == "approved" for c in candidates)


def test_search_sfx_approved_empty_falls_back_online(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    empty = tmp_path / "approved_empty"
    empty.mkdir()
    tone = _tone_bytes(tmp_path, "fb.mp3", seconds=0.8)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-fb",
                            "title": "whoosh soft",
                            "duration": 0.8,
                            "license": "cc0",
                            "url": "https://cdn.test/fb.mp3",
                            "foreign_landing_url": ("https://ov.test/fb"),
                        }
                    ]
                },
            )
        return httpx.Response(200, content=tone)

    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        approved_dir=str(empty),
        source_mode="auto",
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "openverse"


def test_search_music_approved_auto_strict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    approved = tmp_path / "approved" / "music"
    approved.mkdir(parents=True)
    _make_tone(approved / "bed.mp3", seconds=12.0, freq=220)
    calls = {"total": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["total"] += 1
        return httpx.Response(404)

    candidates, _warnings = search_audio(
        "ambient",
        tmp_path / "out",
        kind="music",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        approved_dir=str(approved),
        source_mode="auto",
    )
    assert calls["total"] == 0
    assert [c.title for c in candidates] == ["bed"]
    assert candidates[0].provider == "approved"


def test_search_sfx_long_whoosh_rescued_with_trim_flag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone = _tone_bytes(tmp_path, "longwhoosh.mp3", seconds=6.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-long6",
                            "title": "whoosh soft long",
                            "duration": 6.0,
                            "license": "cc0",
                            "url": "https://cdn.test/long6.mp3",
                            "foreign_landing_url": ("https://ov.test/long6"),
                        }
                    ]
                },
            )
        return httpx.Response(200, content=tone)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert len(candidates) == 1
    assert candidates[0].duration_sec > 3.5
    assert "sfx_long_candidate_will_trim_to_peak" in warnings
    catalog = json.loads((tmp_path / "out" / "audio_catalog.json").read_text(encoding="utf-8"))
    entry = catalog[candidates[0].candidate_id]
    assert entry["needs_peak_trim"] is True


def test_search_music_rejects_vocal_titles(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone = _tone_bytes(tmp_path, "bed12.mp3", seconds=12.0, freq=220)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-vocal",
                            "title": "ambient vocals feat. singer",
                            "duration": 120,
                            "license": "cc0",
                            "url": "https://cdn.test/vocal.mp3",
                            "foreign_landing_url": ("https://ov.test/vocal"),
                        },
                        {
                            "id": "ov-clean",
                            "title": "ambient instrumental",
                            "duration": 120,
                            "license": "cc0",
                            "url": "https://cdn.test/clean.mp3",
                            "foreign_landing_url": ("https://ov.test/clean"),
                        },
                    ]
                },
            )
        return httpx.Response(200, content=tone)

    candidates, _warnings = search_audio(
        "ambient instrumental",
        tmp_path / "out",
        kind="music",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        allow_vocals=False,
        source_mode="online_only",
    )
    assert [c.title for c in candidates] == ["ambient instrumental"]


def test_coverr_music_404_breaker_skips_second_search(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_audio.providers as providers_module

    monkeypatch.setattr(providers_module, "_COVERR_MUSIC_UNAVAILABLE", False)
    monkeypatch.setenv("COVERR_API_KEY", "test-key")
    hits = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if "coverr.co/api/music" in str(request.url):
            hits["count"] += 1
            return httpx.Response(404)
        return httpx.Response(404)

    from vf_audio.providers import search_audio

    _c1, w1 = search_audio(
        "ambient",
        tmp_path / "out1",
        kind="music",
        limit=1,
        providers=["coverr"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert "coverr_music_endpoint_unavailable" in w1
    _c2, w2 = search_audio(
        "ambient",
        tmp_path / "out2",
        kind="music",
        limit=1,
        providers=["coverr"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert hits["count"] == 1
    assert providers_module._COVERR_MUSIC_UNAVAILABLE is True


def test_search_audio_reuses_global_pool_without_download(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    monkeypatch.setenv("VF_STUDIO_MEDIA_POOL_DIR", str(tmp_path / "pool"))
    monkeypatch.delenv("VF_STUDIO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    short_bytes = _tone_bytes(tmp_path, "pool_short.mp3", seconds=2.0)

    def make_handler(downloads: list[str]):
        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "api.openverse.org" in url:
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "id": "ov-pool",
                                "title": "whoosh",
                                "duration": 2,
                                "license": "cc0",
                                "url": "https://cdn.test/pool.mp3",
                                "foreign_landing_url": ("https://ov.test/pool"),
                            }
                        ]
                    },
                )
            downloads.append(url)
            return httpx.Response(200, content=short_bytes)

        return handler

    downloads1: list[str] = []
    first, _w1 = search_audio(
        "whoosh",
        tmp_path / "proj1",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(make_handler(downloads1)),
        use_cache=False,
        source_mode="online_only",
    )
    assert len(first) == 1
    assert downloads1 == ["https://cdn.test/pool.mp3"]
    assert (tmp_path / "pool" / "audio").is_dir()

    downloads2: list[str] = []
    second, _w2 = search_audio(
        "whoosh",
        tmp_path / "proj2",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(make_handler(downloads2)),
        use_cache=False,
        source_mode="online_only",
    )
    assert len(second) == 1
    assert downloads2 == []
    assert Path(second[0].local_path).is_file()


def test_search_audio_cache_hit_persists_catalog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone_bytes = _tone_bytes(tmp_path, "whoosh.mp3", seconds=1.0)
    calls = {"api": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            calls["api"] += 1
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-cache-cat",
                            "title": "Whoosh transition",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": ("https://ov.test/cache"),
                            "creator": "Ada Lovelace",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=tone_bytes)

    transport = httpx.MockTransport(handler)
    shared = tmp_path / "shared"
    first, _w1 = search_audio(
        "whoosh",
        tmp_path / "out1",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
        source_mode="online_only",
    )
    assert len(first) == 1
    calls_after_first = calls["api"]
    second, _w2 = search_audio(
        "whoosh",
        tmp_path / "out2",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
        source_mode="online_only",
    )
    assert calls["api"] == calls_after_first
    assert second[0].candidate_id == first[0].candidate_id
    catalog_path = tmp_path / "out2" / "audio_catalog.json"
    assert catalog_path.is_file()
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    assert first[0].candidate_id in catalog


def test_cleanup_audio_pool_case_insensitive_refs(
    tmp_path: Path,
) -> None:
    output = tmp_path / "cleanup case out"
    pool = output / "audio_pool"
    pool.mkdir(parents=True)
    (pool / "audio_file.wav").write_bytes(b"used")
    (pool / "dialogue_a1_norm.wav").write_bytes(b"dialogue")
    (pool / "unused.wav").write_bytes(b"unused")
    manifests_dir = output / "manifests"
    manifests_dir.mkdir()
    (manifests_dir / "audio.json").write_text(
        json.dumps(
            {
                "stage": "audio",
                "assets": [
                    {
                        "asset_id": "used",
                        "path": str((pool / "AUDIO_FILE.WAV").resolve()),
                    }
                ],
                "meta": {"dialogue_wav_path": str((pool / "DIALOGUE_A1_NORM.WAV").resolve())},
            }
        ),
        encoding="utf-8",
    )

    result = cleanup_unused_audio_pool(output)

    assert result["removed"] == ["unused.wav"]
    assert (pool / "audio_file.wav").is_file()
    assert (pool / "dialogue_a1_norm.wav").is_file()


def test_load_audio_catalogs_finds_dados_state(
    tmp_path: Path,
) -> None:
    from vf_audio.pipeline import _load_audio_catalogs

    out = tmp_path / "proj"
    state = out / "_dados" / "state"
    state.mkdir(parents=True)
    (state / "audio_catalog.json").write_text(
        json.dumps(
            {
                "cand-1": {
                    "local_path": "/tmp/media.wav",
                    "creator": "Ada",
                    "license": "CC0",
                }
            }
        ),
        encoding="utf-8",
    )
    merged = _load_audio_catalogs([out])
    assert merged["cand-1"]["creator"] == "Ada"


def test_search_audio_batch_runs_music_and_sfx_in_parallel(
    tmp_path: Path,
) -> None:
    from vf_audio.providers import search_audio_batch

    music_bytes = _tone_bytes(tmp_path, "batch_music.mp3", seconds=12.0, freq=220)
    whoosh_bytes = _tone_bytes(tmp_path, "batch_whoosh.mp3", seconds=0.8, freq=440)
    click_bytes = _tone_bytes(tmp_path, "batch_click.mp3", seconds=0.6, freq=660)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            query = request.url.params.get("q", "").casefold()
            if "ambient" in query:
                item = {
                    "id": "batch-music",
                    "title": "Ambient instrumental bed",
                    "duration": 120,
                    "license": "cc0",
                    "url": "https://cdn.test/batch_music.mp3",
                    "foreign_landing_url": "https://ov.test/music",
                }
            elif "whoosh" in query:
                item = {
                    "id": "batch-whoosh",
                    "title": "whoosh soft transition",
                    "duration": 1,
                    "license": "cc0",
                    "url": "https://cdn.test/batch_whoosh.mp3",
                    "foreign_landing_url": "https://ov.test/whoosh",
                }
            else:
                item = {
                    "id": "batch-click",
                    "title": "click interface",
                    "duration": 1,
                    "license": "cc0",
                    "url": "https://cdn.test/batch_click.mp3",
                    "foreign_landing_url": "https://ov.test/click",
                }
            return httpx.Response(200, json={"results": [item]})
        if url.endswith("batch_music.mp3"):
            return httpx.Response(200, content=music_bytes)
        if url.endswith("batch_whoosh.mp3"):
            return httpx.Response(200, content=whoosh_bytes)
        if url.endswith("batch_click.mp3"):
            return httpx.Response(200, content=click_bytes)
        return httpx.Response(404)

    output = tmp_path / "batch out"
    results, _warnings = search_audio_batch(
        [
            {"query": "ambient", "kind": "music", "limit": 1},
            {"query": "whoosh", "kind": "sfx", "limit": 1},
            {"query": "click", "kind": "sfx", "limit": 1},
        ],
        output,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
        min_duration_sec=10.0,
        max_workers=3,
    )
    assert len(results) == 3
    assert [entry["kind"] for entry in results] == [
        "music",
        "sfx",
        "sfx",
    ]
    assert [entry["items"][0].title for entry in results] == [
        "Ambient instrumental bed",
        "whoosh soft transition",
        "click interface",
    ]
    assert [entry["candidates"][0] for entry in results] == [entry["items"][0] for entry in results]
    catalog = json.loads((output / "audio_catalog.json").read_text(encoding="utf-8"))
    expected_ids = {entry["items"][0].candidate_id for entry in results}
    assert set(catalog) == expected_ids
    for entry in results:
        assert Path(entry["items"][0].local_path).is_file()


def test_coverr_404_falls_back_to_keyless_wikimedia(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_audio.providers as providers_module

    monkeypatch.setattr(providers_module, "_COVERR_MUSIC_UNAVAILABLE", False)
    monkeypatch.setenv("COVERR_API_KEY", "test-key")
    monkeypatch.delenv("FREESOUND_API_KEY", raising=False)
    monkeypatch.delenv("JAMENDO_CLIENT_ID", raising=False)
    keyless_bytes = _tone_bytes(tmp_path, "keyless_music.mp3", seconds=12.0, freq=220)
    hits = {"coverr": 0, "wikimedia": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "coverr.co/api/music" in url:
            hits["coverr"] += 1
            return httpx.Response(404)
        if "commons.wikimedia.org" in url:
            hits["wikimedia"] += 1
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "71": {
                                "pageid": 71,
                                "title": ("File:Ambient instrumental bed.ogg"),
                                "imageinfo": [
                                    {
                                        "url": ("https://cdn.test/keyless.mp3"),
                                        "mime": "audio/mpeg",
                                        "duration": 30.0,
                                        "descriptionurl": ("https://commons.test/71"),
                                        "extmetadata": {"LicenseShortName": {"value": "CC0"}},
                                    }
                                ],
                            }
                        }
                    }
                },
            )
        if url.endswith("keyless.mp3"):
            return httpx.Response(200, content=keyless_bytes)
        return httpx.Response(404)

    output = tmp_path / "coverr fallback out"
    first, first_warnings = search_audio(
        "ambient",
        output,
        kind="music",
        limit=1,
        providers=["freesound", "jamendo", "coverr"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
        min_duration_sec=10.0,
    )
    assert first
    assert first[0].provider == "wikimedia"
    assert "coverr_music_endpoint_unavailable" in first_warnings
    assert hits["coverr"] == 1
    assert hits["wikimedia"] >= 1

    second, _second_warnings = search_audio(
        "ambient",
        tmp_path / "coverr fallback out 2",
        kind="music",
        limit=1,
        providers=["freesound", "jamendo", "coverr"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
        min_duration_sec=10.0,
    )
    assert second
    assert second[0].provider == "wikimedia"
    assert hits["coverr"] == 1
    assert providers_module._COVERR_MUSIC_UNAVAILABLE is True

def test_keyless_429_and_timeout_open_circuit_breaker_and_cap_timeout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_audio.providers as providers_module

    _clear_keys(monkeypatch)
    providers_module._clear_keyless_circuits()
    calls = {"openverse": 0, "wikimedia": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            calls["openverse"] += 1
            return httpx.Response(429, json={"error": "slow down"})
        if "commons.wikimedia.org" in url:
            calls["wikimedia"] += 1
            return httpx.Response(429, json={"error": "slow down"})
        return httpx.Response(404)

    try:
        candidates, warnings = search_audio(
            "whoosh",
            tmp_path / "out_429",
            kind="sfx",
            limit=1,
            providers=["openverse", "wikimedia"],
            transport=httpx.MockTransport(handler),
            use_cache=False,
            source_mode="online_only",
        )
        assert candidates == []
        assert calls == {"openverse": 1, "wikimedia": 1}
        assert any("openverse" in item for item in warnings)
        second_candidates, second_warnings = search_audio(
            "whoosh",
            tmp_path / "out_429_b",
            kind="sfx",
            limit=1,
            providers=["openverse", "wikimedia"],
            transport=httpx.MockTransport(handler),
            use_cache=False,
            source_mode="online_only",
        )
        assert second_candidates == []
        assert calls == {"openverse": 1, "wikimedia": 1}
        assert any("circuit_open" in item for item in second_warnings)
    finally:
        providers_module._clear_keyless_circuits()

    timeout_calls = {"openverse": 0, "wikimedia": 0}

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            timeout_calls["openverse"] += 1
            raise httpx.ReadTimeout("slow", request=request)
        if "commons.wikimedia.org" in url:
            timeout_calls["wikimedia"] += 1
            raise httpx.ConnectTimeout("slow", request=request)
        return httpx.Response(404)

    try:
        candidates, warnings = search_audio(
            "ambient",
            tmp_path / "out_timeout",
            kind="music",
            limit=1,
            providers=["openverse", "wikimedia"],
            transport=httpx.MockTransport(timeout_handler),
            use_cache=False,
            source_mode="online_only",
        )
        assert candidates == []
        assert timeout_calls == {"openverse": 1, "wikimedia": 1}
        assert any(
            "openverse" in item or "wikimedia" in item
            for item in warnings
        )
    finally:
        providers_module._clear_keyless_circuits()

    assert providers_module.HTTP_TIMEOUT_SEC <= 10.0
    client = providers_module._build_client()
    try:
        assert client.timeout.connect <= 5.0 + 1e-9
        assert client.timeout.read <= 10.0 + 1e-9
        assert client.timeout.write <= 10.0 + 1e-9
        assert providers_module._http_timeout(120.0).read <= 10.0
    finally:
        client.close()



def _long_sfx_handler() -> httpx.MockTransport:
    tone_meta = {
        "results": [
            {
                "id": "ov-long-client",
                "title": "whoosh soft long",
                "duration": 6.0,
                "license": "cc0",
                "url": "https://cdn.test/long_client.mp3",
                "foreign_landing_url": "https://ov.test/long_client",
            }
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if "api.openverse.org" in str(request.url):
            return httpx.Response(200, json=tone_meta)
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_deferred_sfx_reuses_shared_client_without_new_clients(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_audio.providers as providers_module

    _clear_keys(monkeypatch)
    built_clients: list[httpx.Client] = []
    real_build = providers_module._build_client

    def tracking_build(*args, **kwargs) -> httpx.Client:
        client = real_build(*args, **kwargs)
        built_clients.append(client)
        return client

    seen_clients: list[httpx.Client] = []

    def fake_download(candidate, output_dir, client, **kwargs):
        _ = output_dir, kwargs
        seen_clients.append(client)
        return candidate.model_copy(
            update={"local_path": str(tmp_path / "fake.wav")}
        )

    monkeypatch.setattr(providers_module, "_build_client", tracking_build)
    monkeypatch.setattr(providers_module, "_download_prepared", fake_download)
    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=_long_sfx_handler(),
        use_cache=False,
        source_mode="online_only",
    )

    assert len(candidates) == 1
    assert "sfx_long_candidate_will_trim_to_peak" in warnings
    assert len(built_clients) == 1
    assert seen_clients
    assert all(client is built_clients[0] for client in seen_clients)


def test_deferred_sfx_reuses_injected_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_audio.providers as providers_module

    _clear_keys(monkeypatch)
    built_calls = {"count": 0}

    def failing_build(*args, **kwargs):
        _ = args, kwargs
        built_calls["count"] += 1
        raise AssertionError("_build_client must not be called")

    seen_clients: list[httpx.Client] = []

    def fake_download(candidate, output_dir, client, **kwargs):
        _ = output_dir, kwargs
        seen_clients.append(client)
        return candidate.model_copy(
            update={"local_path": str(tmp_path / "fake.wav")}
        )

    monkeypatch.setattr(providers_module, "_build_client", failing_build)
    monkeypatch.setattr(providers_module, "_download_prepared", fake_download)
    injected = httpx.Client(transport=_long_sfx_handler())
    try:
        candidates, warnings = search_audio(
            "whoosh",
            tmp_path / "out",
            kind="sfx",
            limit=1,
            providers=["openverse"],
            client=injected,
            use_cache=False,
            source_mode="online_only",
        )
    finally:
        injected.close()

    assert len(candidates) == 1
    assert "sfx_long_candidate_will_trim_to_peak" in warnings
    assert built_calls["count"] == 0
    assert seen_clients
    assert all(client is injected for client in seen_clients)


def test_download_prepared_tolerates_cached_equal_dest(tmp_path: Path) -> None:
    import vf_audio.providers as providers_module

    pool = tmp_path / "audio_pool"
    pool.mkdir(parents=True)
    wav = _make_tone(
        pool / "same.wav",
        seconds=0.8,
        sample_rate=48000,
        channels=2,
    )
    candidate = AudioCandidate(
        candidate_id="same",
        kind="sfx",
        provider="local",
        license="cc0",
        license_safe=True,
        duration_sec=0.8,
        download_url="https://cdn.test/same.mp3",
    )
    http_calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        http_calls["count"] += 1
        return httpx.Response(500)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        result = providers_module._download_prepared(
            candidate,
            tmp_path,
            client,
            downloads_dir=pool,
        )
    finally:
        client.close()

    assert http_calls["count"] == 0
    assert Path(result.local_path) == wav.resolve()
    assert result.duration_sec == pytest.approx(0.8, abs=0.05)
    assert wav.is_file()
