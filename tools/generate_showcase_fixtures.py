"""Gera fixtures determinísticas do Teste Completo Dual do VideoFlow Studio.

Produz mídia sintética via FFmpeg (A-roll com fala flite, B-roll auxiliar,
foto, screenshot de site e Short vertical), semeia o Vault local com packs
procedurais + ativos aprovados, escreve ``golden_reference.json`` e um
``showcase_edit_plan_seed.json`` validado fail-closed contra a ``RecipeSpec``
e o ``VaultEnumCatalog``.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import uuid
import wave
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from vf_core import (
    EditPlan,
    GoldenReferenceSpec,
    RecipeSpec,
    VaultEnumCatalog,
    load_recipe_spec,
    normalize_words,
    validate_edit_plan,
)

ROOT = Path(__file__).resolve().parent.parent
RECIPE_SLUG = "teste_completo"
SAMPLE_RATE = 48000
PHRASES: tuple[str, ...] = (
    "Ola pessoal bem vindos ao VideoFlow Studio.",
    "Tudo bem com voce?",
    "No final vamos comparar os resultados.",
    "Todos os efeitos foram aplicados no VideoFlow Studio.",
)


class FixtureError(RuntimeError):
    """Erro fail-closed na geração de fixtures/showcase."""


def _write_json_atomic(path: Path, payload: Any) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def _run(
    command: Sequence[str],
    *,
    cwd: Path | None = None,
    timeout: float = 300.0,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        completed = subprocess.run(
            list(command),
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            check=False,
        )
    except OSError as exc:
        raise FixtureError(f"command_failed: {command[0]}: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise FixtureError(f"command_timeout: {command[0]}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise FixtureError(
            f"command_failed: {' '.join(command[:4])} (exit "
            f"{completed.returncode}): {detail[-800:]}"
        )
    return completed


def _require_tool(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        raise FixtureError(f"tool_not_found: {name}")
    return found


def _extract_json(text: str) -> Any:
    stripped = text.strip()
    if not stripped:
        raise FixtureError("empty_json_output")
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    starts = [
        index
        for index, character in enumerate(stripped)
        if character in "[{"
    ]
    for start in starts:
        try:
            payload, _end = decoder.raw_decode(stripped[start:])
            return payload
        except json.JSONDecodeError:
            continue
    raise FixtureError(f"invalid_json_output: {stripped[:200]}")


def _write_wave(path: Path, frames: bytes) -> Path:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(frames)
    return path


def _silence_frames(seconds: float) -> bytes:
    count = max(1, int(round(float(seconds) * SAMPLE_RATE)))
    return b"\x00\x00\x00\x00" * count


def _read_wave_frames(path: Path) -> bytes:
    with wave.open(str(path), "rb") as handle:
        if handle.getframerate() != SAMPLE_RATE:
            raise FixtureError(f"wave_sample_rate_mismatch: {path}")
        if handle.getnchannels() != 2 or handle.getsampwidth() != 2:
            raise FixtureError(f"wave_format_mismatch: {path}")
        return handle.readframes(handle.getnframes())


def _wave_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        return handle.getnframes() / float(handle.getframerate() or SAMPLE_RATE)


def _generate_speech_wav(ffmpeg: str, dest: Path, work_dir: Path) -> Path:
    frames = bytearray()
    frames.extend(_silence_frames(0.25))
    for index, phrase in enumerate(PHRASES):
        segment = work_dir / f"phrase_{index:02d}.wav"
        _run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"flite=text='{phrase}':voice=slt",
                "-ar",
                str(SAMPLE_RATE),
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(segment),
            ]
        )
        frames.extend(_read_wave_frames(segment))
        if index < len(PHRASES) - 1:
            frames.extend(_silence_frames(1.0))
    frames.extend(_silence_frames(0.30))
    return _write_wave(dest, bytes(frames))


def _ffmpeg_media(
    ffmpeg: str,
    *,
    fixtures_dir: Path,
    work_dir: Path,
) -> dict[str, Any]:
    fixtures_dir.mkdir(parents=True, exist_ok=True)
    speech_wav = _generate_speech_wav(
        ffmpeg,
        work_dir / "speech.wav",
        work_dir,
    )
    duration = _wave_duration(speech_wav)
    a_roll = fixtures_dir / "showcase_video.mp4"
    _run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size=640x360:rate=30:duration={duration:.3f}",
            "-i",
            str(speech_wav),
            "-t",
            f"{duration:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            str(a_roll),
        ]
    )
    b_roll_source = fixtures_dir / "b_roll_source.mp4"
    _run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=30:duration=3.0",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=330:sample_rate=48000:duration=3.0",
            "-t",
            "3.0",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            str(b_roll_source),
        ]
    )
    vault_clip = fixtures_dir / "vault_clip.mp4"
    _run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "smptebars=size=640x360:rate=30:duration=3.0",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=520:sample_rate=48000:duration=3.0",
            "-t",
            "3.0",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            str(vault_clip),
        ]
    )
    broll_photo = fixtures_dir / "broll_photo.png"
    _run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=1",
            "-frames:v",
            "1",
            "-pix_fmt",
            "rgb24",
            str(broll_photo),
        ]
    )
    site_screenshot = fixtures_dir / "site_screenshot.png"
    _run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=800x600:rate=1",
            "-frames:v",
            "1",
            "-pix_fmt",
            "rgb24",
            str(site_screenshot),
        ]
    )
    short_vertical = fixtures_dir / "short_vertical.mp4"
    _run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=360x640:rate=30:duration=3.0",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=3.0",
            "-t",
            "3.0",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            str(short_vertical),
        ]
    )
    short_transcript = fixtures_dir / "short_transcript.json"
    words = [
        "Short",
        "vertical",
        "de",
        "demonstracao",
        "VideoFlow",
        "Studio",
    ]
    step = 3.0 / len(words)
    edited_words = [
        {
            "word": word,
            "edited_start_sec": round(index * step, 4),
            "edited_end_sec": round((index + 1) * step, 4),
            "source_start_sec": round(index * step, 4),
            "source_end_sec": round((index + 1) * step, 4),
            "clip_id": "short_clip_0",
        }
        for index, word in enumerate(words)
    ]
    _write_json_atomic(
        short_transcript,
        {
            "schema_version": 1,
            "origin": "vf_cut",
            "language": "pt",
            "source_video": str(short_vertical.resolve()),
            "fps_num": 30,
            "fps_den": 1,
            "width": 360,
            "height": 640,
            "edited_duration_sec": 3.0,
            "sentences": [
                {
                    "id": 0,
                    "clip_id": "short_clip_0",
                    "edited_start_sec": 0.0,
                    "edited_end_sec": 3.0,
                    "source_start_sec": 0.0,
                    "source_end_sec": 3.0,
                    "text": " ".join(words),
                    "words": edited_words,
                }
            ],
        },
    )
    return {
        "a_roll": a_roll,
        "b_roll_source": b_roll_source,
        "vault_clip": vault_clip,
        "broll_photo": broll_photo,
        "site_screenshot": site_screenshot,
        "short_vertical": short_vertical,
        "short_transcript": short_transcript,
        "speech_wav_duration": duration,
    }


def _worker_command(
    workspace_root: Path,
    package: str,
    binary: str,
    *args: str,
) -> list[str]:
    return [
        "uv",
        "run",
        "--project",
        str(workspace_root / "packages" / package),
        binary,
        *args,
    ]


def _vault_call(
    workspace_root: Path,
    data_dir: Path,
    *args: str,
) -> Any:
    command = _worker_command(
        workspace_root,
        "vf-vault",
        "vf-vault",
        *args,
        "--data-dir",
        str(data_dir),
    )
    completed = _run(command, cwd=workspace_root, timeout=180.0)
    return _extract_json(completed.stdout)


def _seed_vault(
    *,
    workspace_root: Path,
    vault_data_dir: Path,
    media: dict[str, Any],
    force: bool = False,
) -> dict[str, Any]:
    db_path = vault_data_dir / "broll.db"
    if force and vault_data_dir.exists():
        shutil.rmtree(vault_data_dir)
    vault_data_dir.mkdir(parents=True, exist_ok=True)
    if not db_path.is_file():
        sfx_records = _vault_call(
            workspace_root,
            vault_data_dir,
            "seed-sfx",
            "--no-embed",
            "--json",
        )
        if not isinstance(sfx_records, list) or not sfx_records:
            raise FixtureError("vault_seed_sfx_failed")
        music_records = _vault_call(
            workspace_root,
            vault_data_dir,
            "seed-music",
            "--no-embed",
            "--json",
        )
        if not isinstance(music_records, list) or not music_records:
            raise FixtureError("vault_seed_music_failed")
        ingest_payload = [
            {
                "file_path": str(Path(media["vault_clip"]).resolve()),
                "media_type": "video",
                "source_type": "video",
                "status": "approved",
                "title": "Vault Showcase Clip",
                "duration_sec": 3.0,
                "width": 640,
                "height": 360,
                "creator": "VideoFlow Studio",
                "license": "local_curated",
                "tags": ["tema:tech", "tipo:video", "orient:landscape"],
            },
            {
                "file_path": str(Path(media["broll_photo"]).resolve()),
                "media_type": "image",
                "source_type": "image",
                "status": "approved",
                "title": "Vault Showcase Photo",
                "duration_sec": 5.0,
                "width": 640,
                "height": 360,
                "creator": "VideoFlow Studio",
                "license": "local_curated",
                "tags": ["tema:tech", "tipo:image", "orient:landscape"],
            },
        ]
        request_path = vault_data_dir / "showcase_ingest.json"
        _write_json_atomic(request_path, {"assets": ingest_payload})
        ingested = _vault_call(
            workspace_root,
            vault_data_dir,
            "ingest-json",
            "--request-json",
            str(request_path),
        )
        if not isinstance(ingested, dict) or ingested.get("ok") is not True:
            raise FixtureError("vault_ingest_showcase_assets_failed")
        records = ingested.get("ingested")
        if not isinstance(records, list) or len(records) < 2:
            raise FixtureError("vault_ingest_showcase_assets_missing")
        video_id = int(records[0]["id"])
        image_id = int(records[1]["id"])
        video_tags = list(records[0].get("tags") or [])
        image_tags = list(records[1].get("tags") or [])
    else:
        # Reuse existing seeded vault DB through catalog + query listings.
        catalog_payload = _vault_call(
            workspace_root,
            vault_data_dir,
            "catalog-enum",
        )
        sfx_ids = [
            int(str(entry).split(":", 1)[0])
            for entry in (
                (catalog_payload.get("audio_ids") or {}).get("sfx", [])
                if isinstance(catalog_payload, dict)
                else []
            )
            if str(entry).split(":", 1)[0].isdigit()
        ]
        music_ids = [
            int(str(entry).split(":", 1)[0])
            for entry in (
                (catalog_payload.get("audio_ids") or {}).get("music", [])
                if isinstance(catalog_payload, dict)
                else []
            )
            if str(entry).split(":", 1)[0].isdigit()
        ]
        if not sfx_ids or not music_ids:
            return _seed_vault(
                workspace_root=workspace_root,
                vault_data_dir=vault_data_dir,
                media=media,
                force=True,
            )
        request_dir = Path(tempfile.mkdtemp(prefix="vf_showcase_vault_"))
        audio_records: dict[str, list[dict[str, Any]]] = {
            "sfx": [],
            "music": [],
        }
        try:
            for kind in ("video", "image", "sfx", "music"):
                request_path = request_dir / f"q_{kind}.json"
                _write_json_atomic(
                    request_path,
                    {"media_type": kind, "limit": 100, "no_embed": True},
                )
                result = _vault_call(
                    workspace_root,
                    vault_data_dir,
                    "query-json",
                    "--request-json",
                    str(request_path),
                    "--no-embed",
                )
                results = (
                    result.get("results") or []
                    if isinstance(result, dict)
                    else []
                )
                if kind in {"sfx", "music"}:
                    audio_records[kind] = [
                        {
                            "id": int(item.get("asset_id") or 0),
                            "title": str(item.get("title") or ""),
                            "tags": list(item.get("tags") or []),
                        }
                        for item in results
                        if isinstance(item, dict)
                        and int(item.get("asset_id") or 0) > 0
                    ]
                    continue
                match = next(
                    (
                        item
                        for item in results
                        if isinstance(item, dict)
                        and str(item.get("title") or "")
                        in {"Vault Showcase Clip", "Vault Showcase Photo"}
                    ),
                    None,
                )
                if match is None:
                    return _seed_vault(
                        workspace_root=workspace_root,
                        vault_data_dir=vault_data_dir,
                        media=media,
                        force=True,
                    )
                if kind == "video":
                    video_id = int(match["asset_id"])
                    video_tags = list(match.get("tags") or [])
                else:
                    image_id = int(match["asset_id"])
                    image_tags = list(match.get("tags") or [])
        finally:
            shutil.rmtree(request_dir, ignore_errors=True)
        return _finalize_vault_info(
            workspace_root=workspace_root,
            vault_data_dir=vault_data_dir,
            video_id=video_id,
            image_id=image_id,
            video_tags=video_tags,
            image_tags=image_tags,
            sfx_ids=sfx_ids,
            music_ids=music_ids,
            sfx_records=audio_records["sfx"],
            music_records=audio_records["music"],
        )
    assert isinstance(sfx_records, list) and isinstance(music_records, list)
    return _finalize_vault_info(
        workspace_root=workspace_root,
        vault_data_dir=vault_data_dir,
        video_id=video_id,
        image_id=image_id,
        video_tags=video_tags,
        image_tags=image_tags,
        sfx_ids=[int(item["id"]) for item in sfx_records],
        music_ids=[int(item["id"]) for item in music_records],
        sfx_records=sfx_records,
        music_records=music_records,
    )


def _finalize_vault_info(
    *,
    workspace_root: Path,
    vault_data_dir: Path,
    video_id: int,
    image_id: int,
    video_tags: list[str],
    image_tags: list[str],
    sfx_ids: list[int],
    music_ids: list[int],
    sfx_records: list[dict[str, Any]] | None = None,
    music_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    catalog_payload = _vault_call(
        workspace_root,
        vault_data_dir,
        "catalog-enum",
    )
    catalog = VaultEnumCatalog.model_validate(catalog_payload)

    def _record_for(
        records: list[dict[str, Any]] | None,
        asset_id: int,
    ) -> dict[str, Any]:
        if records:
            match = next(
                (item for item in records if int(item.get("id", 0)) == asset_id),
                None,
            )
            if isinstance(match, dict):
                return {
                    "id": asset_id,
                    "title": str(match.get("title") or ""),
                    "tags": list(match.get("tags") or []),
                }
        title = ""
        # Catalog audio ids are ``id:title`` strings.
        for kind in ("sfx", "music"):
            for entry in catalog.audio_ids.get(kind, []):
                raw_id, _, raw_title = str(entry).partition(":")
                if raw_id.isdigit() and int(raw_id) == asset_id:
                    title = raw_title
                    break
            if title:
                break
        tags: list[str] = []
        for kind in ("sfx", "music"):
            if kind == "sfx" and asset_id not in sfx_ids:
                continue
            if kind == "music" and asset_id not in music_ids:
                continue
            tags = list(catalog.tags_by_type.get(kind, []))
            break
        return {
            "id": asset_id,
            "title": title,
            "tags": tags,
        }

    sfx_info = [_record_for(sfx_records, item) for item in sfx_ids]
    music_info = [_record_for(music_records, item) for item in music_ids]

    def _pick_by_tag(records: list[dict[str, Any]], tag: str) -> dict[str, Any]:
        match = next((item for item in records if tag in item["tags"]), None)
        if match is None:
            raise FixtureError(f"vault_missing_required_tag: {tag}")
        return match

    def _pick_first(records: list[dict[str, Any]], tags: Sequence[str]) -> dict[str, Any]:
        for tag in tags:
            match = next((item for item in records if tag in item["tags"]), None)
            if match is not None:
                return match
        return records[0]

    whoosh = _pick_by_tag(sfx_info, "sfx:whoosh")
    pop = _pick_by_tag(sfx_info, "sfx:pop")
    impact = _pick_by_tag(sfx_info, "sfx:impact")
    music = _pick_first(music_info, ("music:tech", "music:ambient"))
    # Choose a tag guaranteed to be present in the catalog for that asset.
    sfx_catalog_tags = set(catalog.tags_by_type.get("sfx", []))
    music_catalog_tags = set(catalog.tags_by_type.get("music", []))

    def _valid_tag(record: dict[str, Any], allowed: set[str], fallback: str) -> str:
        for tag in record["tags"]:
            if tag in allowed:
                return tag
        return fallback

    return {
        "data_dir": str(vault_data_dir.resolve()),
        "catalog": catalog.model_dump(mode="json"),
        "video": {
            "id": video_id,
            "tags": video_tags,
            "required_tag": _valid_tag(
                {"tags": video_tags},
                set(catalog.tags_by_type.get("video", [])),
                "tema:tech",
            ),
        },
        "image": {
            "id": image_id,
            "tags": image_tags,
            "required_tag": _valid_tag(
                {"tags": image_tags},
                set(catalog.tags_by_type.get("image", [])),
                "tema:tech",
            ),
        },
        "sfx": {
            "whoosh": {
                **whoosh,
                "required_tag": _valid_tag(
                    whoosh, sfx_catalog_tags, "sfx:whoosh"
                ),
            },
            "pop": {
                **pop,
                "required_tag": _valid_tag(pop, sfx_catalog_tags, "sfx:pop"),
            },
            "impact": {
                **impact,
                "required_tag": _valid_tag(impact, sfx_catalog_tags, "sfx:impact"),
            },
        },
        "music": {
            **music,
            "required_tag": _valid_tag(music, music_catalog_tags, "music:tech"),
        },
    }


def build_showcase_edit_plan(
    *,
    edited_duration_sec: float,
    recipe: RecipeSpec,
    vault_enum: VaultEnumCatalog,
    vault_info: dict[str, Any],
    recipe_slug: str = RECIPE_SLUG,
    screenshot_path: str = "",
) -> EditPlan:
    """Build and fail-closed validate the deterministic offline EditPlan."""
    duration = float(edited_duration_sec)
    if duration < 5.30:
        raise FixtureError(
            f"edited_duration_too_short_for_showcase: {duration:.3f}s"
        )
    video = vault_info["video"]
    image = vault_info["image"]
    sfx = vault_info["sfx"]
    music = vault_info["music"]
    screenshot = str(screenshot_path or "")

    mographs: list[dict[str, Any]] = [
        {
            "slot_id": "m1",
            "start_sec": 0.05,
            "end_sec": 2.55,
            "template": "lower_third",
            "params": {
                "name": "VideoFlow",
                "role": "Showcase",
                "title": "VideoFlow",
                "subtitle": "Showcase",
                "kicker": "Studio",
            },
            "dock": "bottom",
            "alpha": True,
            "sync_sfx_tag": "sfx:whoosh",
            "reason": "identificacao inicial",
        },
        {
            "slot_id": "m2",
            "start_sec": 2.60,
            "end_sec": 5.10,
            "template": "site_3d",
            "params": {
                "screenshot_path": screenshot,
                "title": "VideoFlow",
                "url_label": "vf",
                "alpha": True,
            },
            "reason": "demonstracao de site 3D offline",
        },
    ]
    brolls: list[dict[str, Any]] = [
        {
            "slot_id": "b1",
            "start_sec": 0.10,
            "end_sec": 2.60,
            "source": "vault_id",
            "vault_asset_id": int(video["id"]),
            "required_tags": [str(video["required_tag"])],
            "query": "vault showcase clip",
            "motion": "zoom_in",
            "pip_narrator": True,
            "pip_corner": "top_right",
            "reason": "video de apoio do Vault",
        },
        {
            "slot_id": "b2",
            "start_sec": 2.65,
            "end_sec": 5.15,
            "source": "vault_id",
            "vault_asset_id": int(image["id"]),
            "required_tags": [str(image["required_tag"])],
            "query": "vault showcase photo",
            "motion": "pan_left",
            "pip_narrator": True,
            "pip_corner": "bottom_right",
            "reason": "foto com Ken Burns",
        },
    ]
    camera_fx = [
        {
            "slot_id": "fx1",
            "start_sec": 0.20,
            "end_sec": 2.30,
            "effect": "zoom_in",
            "intensity": 1.08,
            "reason": "enfase de abertura",
        },
        {
            "slot_id": "fx2",
            "start_sec": 2.85,
            "end_sec": 4.90,
            "effect": "zoom_out",
            "intensity": 1.04,
            "reason": "respiro visual",
        },
    ]
    sfx_items: list[dict[str, Any]] = [
        {
            "slot_id": "s1",
            "at_sec": 0.50,
            "vault_asset_id": int(sfx["whoosh"]["id"]),
            "required_tags": [str(sfx["whoosh"]["required_tag"])],
            "linked_slot_id": "m1",
            "gain_db": -16.0,
            "reason": "entrada do lower third",
        },
        {
            "slot_id": "s2",
            "at_sec": 3.50,
            "vault_asset_id": int(sfx["pop"]["id"]),
            "required_tags": [str(sfx["pop"]["required_tag"])],
            "linked_slot_id": "m2",
            "gain_db": -17.0,
            "reason": "entrada do card site 3D",
        },
    ]
    music_items = [
        {
            "slot_id": "a1",
            "start_sec": 0.0,
            "end_sec": max(0.5, duration - 0.05),
            "vault_asset_id": int(music["id"]),
            "required_tags": [str(music["required_tag"])],
            "base_gain_db": -18.0,
            "duck_gain_db": -28.0,
            "loop": True,
        }
    ]
    plan_payload: dict[str, Any] = {
        "schema_version": 1,
        "recipe_slug": recipe_slug,
        "aspect_preset": recipe.aspect_preset,
        "edited_duration_sec": round(duration, 6),
        "brolls": brolls,
        "mographs": mographs,
        "camera_fx": camera_fx,
        "sfx": sfx_items,
        "music": music_items,
        "captions": {
            "enabled": recipe.captions_mode != "off",
            "mode": recipe.captions_mode,
            "safe_area_enforced": True,
        },
    }
    plan = EditPlan.model_validate(plan_payload)
    violations = validate_edit_plan(plan, recipe, vault_enum, duration)
    if violations:
        detail = "; ".join(
            f"{item.code}@{item.field_path}: {item.message}"
            for item in violations[:8]
        )
        raise FixtureError(f"showcase_edit_plan_invalid: {detail}")
    return plan


def build_golden_reference(video_name: str) -> GoldenReferenceSpec:
    """Golden determinístico alinhado às frases faladas do A-roll sintético."""
    return GoldenReferenceSpec(
        schema_version=1,
        video_name=video_name,
        expected_words=normalize_words(" ".join(PHRASES)),
        retake_phrases=[],
        silence_threshold_db=-42.0,
        max_residual_silence_ms=600,
        max_words_lost_conservative=0,
        max_words_lost_aggressive=2,
    )


def generate_showcase_media(
    target_dir: Path | str,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Generate/reuse deterministic synthetic media (no Vault interaction)."""
    target = Path(target_dir).expanduser().resolve()
    fixtures_dir = target / "showcase_fixtures"
    fixtures_dir.mkdir(parents=True, exist_ok=True)
    required = {
        "a_roll": fixtures_dir / "showcase_video.mp4",
        "b_roll_source": fixtures_dir / "b_roll_source.mp4",
        "vault_clip": fixtures_dir / "vault_clip.mp4",
        "broll_photo": fixtures_dir / "broll_photo.png",
        "site_screenshot": fixtures_dir / "site_screenshot.png",
        "short_vertical": fixtures_dir / "short_vertical.mp4",
        "short_transcript": fixtures_dir / "short_transcript.json",
    }
    media_manifest = fixtures_dir / "fixture_media.json"
    if (
        not force
        and all(path.is_file() for path in required.values())
        and media_manifest.is_file()
    ):
        try:
            stored = json.loads(media_manifest.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            stored = {}
        if isinstance(stored, dict) and stored.get("phrases") == list(PHRASES):
            return {
                key: str(path.resolve())
                for key, path in required.items()
            }
    ffmpeg = _require_tool("ffmpeg")
    work_dir = Path(tempfile.mkdtemp(prefix="vf_showcase_media_"))
    try:
        generated = _ffmpeg_media(
            ffmpeg,
            fixtures_dir=fixtures_dir,
            work_dir=work_dir,
        )
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
    paths = {
        key: str(Path(value).resolve())
        for key, value in generated.items()
        if key != "speech_wav_duration"
    }
    paths["speech_duration_sec"] = round(
        float(generated["speech_wav_duration"]),
        3,
    )
    stored_media = {**paths, "phrases": list(PHRASES)}
    _write_json_atomic(fixtures_dir / "fixture_media.json", stored_media)
    return paths


def generate_fixtures(
    target_dir: Path | str,
    *,
    synthetic: bool = True,
    force: bool = False,
    seed_vault: bool = True,
    vault_data_dir: Path | str | None = None,
    workspace_root: Path | str | None = None,
    recipe_slug: str = RECIPE_SLUG,
    duration_hint: float | None = None,
    screenshot_path: str | None = None,
) -> dict[str, Any]:
    """Generate full showcase fixtures and return a JSON-serializable manifest."""
    target = Path(target_dir).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    workspace = (
        Path(workspace_root).expanduser().resolve()
        if workspace_root is not None
        else ROOT
    )
    media = generate_showcase_media(target, force=force)
    manifest_path = target / "showcase_fixture_manifest.json"
    previous: dict[str, Any] = {}
    if manifest_path.is_file():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                previous = loaded
        except (OSError, ValueError):
            previous = {}
    vault_dir = (
        Path(vault_data_dir).expanduser().resolve()
        if vault_data_dir is not None
        else (target / "showcase_vault").resolve()
    )
    vault_info: dict[str, Any]
    if seed_vault:
        vault_info = _seed_vault(
            workspace_root=workspace,
            vault_data_dir=vault_dir,
            media=media,
            force=force or not (
                vault_dir / "broll.db"
            ).is_file(),
        )
    else:
        vault_info = dict(previous.get("vault") or {})
        vault_info.setdefault("data_dir", str(vault_dir))
        catalog_payload = previous.get("vault_catalog")
        if isinstance(catalog_payload, dict):
            vault_info.setdefault("catalog", catalog_payload)
    recipe_path = workspace / "recipes" / f"{recipe_slug}.md"
    recipe = load_recipe_spec(recipe_path)
    golden_path = target / "golden_reference.json"
    seed_plan_path = target / "showcase_edit_plan_seed.json"
    golden_info: dict[str, Any] = {"path": "", "mode": "auto_baseline"}
    if synthetic:
        golden = build_golden_reference(Path(media["a_roll"]).name)
        _write_json_atomic(golden_path, golden.model_dump(mode="json"))
        golden_info = {
            "path": str(golden_path.resolve()),
            "mode": "explicit_golden",
        }
    elif golden_path.is_file():
        golden_info = {
            "path": str(golden_path.resolve()),
            "mode": "explicit_golden",
        }
    seed_plan_info: dict[str, Any] = {"path": "", "edited_duration_sec": 0.0}
    if vault_info.get("catalog") and synthetic:
        vault_enum = VaultEnumCatalog.model_validate(vault_info["catalog"])
        audio_duration = float(media.get("speech_duration_sec") or 12.0)
        resolved_hint = float(
            duration_hint
            if duration_hint is not None
            else max(8.5, audio_duration * 0.70)
        )
        site_shot = screenshot_path or str(
            Path(media["site_screenshot"]).resolve()
        )
        plan = build_showcase_edit_plan(
            edited_duration_sec=resolved_hint,
            recipe=recipe,
            vault_enum=vault_enum,
            vault_info=vault_info,
            recipe_slug=recipe_slug,
            screenshot_path=site_shot,
        )
        _write_json_atomic(seed_plan_path, plan.model_dump(mode="json"))
        seed_plan_info = {
            "path": str(seed_plan_path.resolve()),
            "edited_duration_sec": float(plan.edited_duration_sec),
        }
    result = {
        "schema_version": 1,
        "target_dir": str(target),
        "synthetic": bool(synthetic),
        "media": media,
        "vault": vault_info,
        "vault_catalog": vault_info.get("catalog"),
        "vault_data_dir": str(vault_dir),
        "golden_reference": golden_info,
        "golden_reference_path": golden_info.get("path", ""),
        "seed_plan": seed_plan_info,
        "showcase_edit_plan_seed_path": seed_plan_info.get("path", ""),
        "manifest_path": str(manifest_path.resolve()),
    }
    _write_json_atomic(manifest_path, result)
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default="TesteRapido", help="pasta alvo")
    parser.add_argument("--synthetic", action="store_true", default=True)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--no-vault", action="store_true")
    parser.add_argument("--recipe", default=RECIPE_SLUG)
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        result = generate_fixtures(
            args.dir,
            synthetic=True,
            force=bool(args.force),
            seed_vault=not bool(args.no_vault),
            recipe_slug=args.recipe,
        )
    except (FixtureError, OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, **result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
