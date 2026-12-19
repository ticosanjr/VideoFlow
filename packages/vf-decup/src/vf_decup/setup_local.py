"""Register vf_decup in a local OpenCode workspace, never in the global config.

The ``align`` extra installs ``torch``, ``torchaudio`` (MMS-300M) and
``transformers``; ``_mcp_command`` launches the server with that extra.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from vf_core.setup_local import SetupError as _CoreSetupError
from vf_core.setup_local import default_global_config_dirs, register_mcp_package
from vf_core.workspace import write_text_atomic

from . import __version__
from .mcp_server import run_self_check

ALIGN_EXTRA = "align"

_TESTAR_VFDECUP_DESCRIPTION = (
    "Teste completo do vf_decup 0.5.0 (Word-Atomic) na pasta atual"
)
_TESTAR_VFDECUP_BODY = """# /testarVFDecup — teste completo do vf_decup 0.5.0

Execute um teste ponta a ponta do motor `vf_decup` 0.5.0 usando o MCP
`vf_decup` registrado nesta pasta. Trabalhe dentro da pasta atual e
mostre um relatório PASS/FAIL claro ao final.

O protocolo v2 (`decup_run`, `decup_review`, `decup_apply`) está disponível
com compatibilidade total com as tools `cut_*`, CLI e artefatos `vf_core`
para integração no `vf_studio`; o fluxo abaixo valida o protocolo clássico.

1. **Mídia de teste**: procure um vídeo/áudio na pasta atual ou em
   subpastas (`*.mp4`, `*.mkv`, `*.mov`, `*.webm`, `*.wav`, `*.mp3`,
   `*.m4a`). Se não houver, gere um MP4 sintético curto com FFmpeg
   (`testsrc2` + `sine`, 4 s) dentro de `.vf_decup_test/` e informe o
   caminho usado.
2. **Health**: rode `cut_health(work_dir=".vf_decup_test/work")` e
   confirme `ok`, `vad_ok`, `aligner.ok`, `aligner.probe.ok`,
   `aligner.probe.device_used` e `forward_ok`. Se falhar, pare e
   mostre `error_code` e `fix_hint`.
3. **Análise**: rode `cut_analyze(video_path=..., work_dir=".vf_decup_test/work",
   language="pt", glossary=[...], topic="...")`. Se precisar de glossário,
   rode antes `sample_only=True`, extraia 15–35 termos de `sample_text`
   e repita com `glossary=[...]`. Confirme `reused_from_shared_cache`,
   `clip_count`, `speech_clip_count`, `non_speech_clip_count` e
   `editorial_counts`.
4. **Transcript**: rode `cut_transcript(work_dir, compact=True)` e leia 100%
   dos blocos até `next_offset == null` e `read_progress.complete == true`
   (ou use `cut_transcript(offset=0, limit=40, overlap=5)`). Resuma as
   flags encontradas; cada clipe traz `w0`/`w1` e clipes flagrados trazem
   `word_ids_text`.
5. **Locate phrase**: rode `cut_locate_phrase` com uma palavra/frase do
   transcript e confirme `count >= 1` (ou reporte ausência sem falhar o
   teste se a mídia não tiver fala).
6. **Plano + micro-verify**: rode `cut_plan` com `dry_run=True` e depois
   `dry_run=False`, `verify_audio=True`, usando `word_gap_ms=35`,
   `sentence_gap_ms=95`, `min_cut_silence_ms=160`, `edge_guard_ms=15`
   (ou os parâmetros simples que o usuário pedir) e
   `auto_apply_safe_actions=True` se houver repetições residuais.
   Confira `profile_used`, `residual_repetitions`,
   `destructive_drop_warnings`, `broken_continuity_warnings`,
   `long_silent_gaps`, `risky_cuts_count`, `verify_passed` e
   `verify_summary`. Se houver pendências, tente corrigir com
   `update_mode="merge"`/`trim_clips`/`discard_ranges`; não exporte com
   `repetition_gate_passed == false` ou `verify_passed != true`.
7. **Export**: rode `cut_export(work_dir, output_dir=".vf_decup_test/output",
   targets=["kdenlive"], require_verify=True)`. Confirme `ok`, o
   `.kdenlive` final, a cópia de estágio e os artefatos em
   `_dados/state/` e `_relatorios/` (`job_state`, `base_timeline`,
   `edited_transcript`, `source_transcript`, `audio_envelope`,
   roteiro editado).
8. **Cache/status**: rode `cut_reuse_or_status` para a mídia testada e
   informe `hit`, `cache_dir` e `available_bases`.
9. **Relatório final**: mostre uma tabela PASS/FAIL por etapa, o
   `profile_used`, `verify_summary`, avisos, caminhos de saída e o
   comando para repetir. Não apague `.vf_decup_test/` sem pedido.
"""


class SetupError(RuntimeError):
    """Raised when local workspace registration cannot proceed safely."""


def _project_root() -> Path | None:
    """Return the source checkout root when vf_decup runs from a project."""
    for parent in Path(__file__).resolve().parents:
        pyproject = parent / "pyproject.toml"
        if not pyproject.is_file():
            continue
        try:
            text = pyproject.read_text(encoding="utf-8")
        except OSError:
            continue
        if re.search(r'^name\s*=\s*"vf_decup"', text, re.MULTILINE):
            return parent
    return None


def _uv_available() -> bool:
    return shutil.which("uv") is not None


def _cuda_tag_from_version(version: str) -> str:
    match = re.search(r"\+cu(\d+)", version)
    return match.group(1) if match else ""


def _expected_torch_cuda_tag(torch_module: Any) -> str:
    version_tag = _cuda_tag_from_version(str(getattr(torch_module, "__version__", "")))
    if version_tag:
        return version_tag
    version_info = getattr(torch_module, "version", None)
    cuda_version = str(getattr(version_info, "cuda", "") or "")
    return re.sub(r"[^0-9]", "", cuda_version)


def verify_align_runtime() -> dict[str, Any]:
    """Fail closed when torch/torchaudio CUDA builds diverge or MMS_FA is missing.

    A CUDA-enabled ``torch`` must be paired with a ``torchaudio`` wheel from the
    same PyTorch index; silently accepting a CPU-only wheel is forbidden.
    """
    try:
        import torch
    except Exception as exc:
        raise SetupError(
            "Extra align incompleto: torch nao instalado "
            f"({exc}). Rode uv sync --extra align."
        ) from exc
    try:
        import torchaudio
    except Exception as exc:
        raise SetupError(
            "Extra align incompleto: torchaudio nao instalado "
            f"({exc}). Rode uv sync --extra align."
        ) from exc

    try:
        cuda_available = bool(torch.cuda.is_available())
    except Exception as exc:
        raise SetupError(f"Falha ao consultar CUDA do torch: {exc}") from exc

    torch_version = str(getattr(torch, "__version__", ""))
    torchaudio_version = str(getattr(torchaudio, "__version__", ""))
    expected_tag = _expected_torch_cuda_tag(torch)
    torchaudio_tag = _cuda_tag_from_version(torchaudio_version)

    if cuda_available and (
        not torchaudio_tag or (expected_tag and torchaudio_tag != expected_tag)
    ):
        raise SetupError(
            "Mismatch de indice PyTorch/torchaudio: torch "
            f"{torch_version or 'desconhecido'} e torchaudio "
            f"{torchaudio_version or 'desconhecido'} com CUDA ativo. "
            "Instale o wheel torchaudio do mesmo indice CUDA (pytorch-cu128) "
            "com uv sync --extra align; wheel CPU nao e aceito com GPU NVIDIA."
        )
    if expected_tag and torchaudio_tag and expected_tag != torchaudio_tag:
        raise SetupError(
            "Mismatch de indice PyTorch/torchaudio: torch "
            f"{torch_version or 'desconhecido'} (cu{expected_tag}) e torchaudio "
            f"{torchaudio_version or 'desconhecido'} (cu{torchaudio_tag}). "
            "Rode uv sync --extra align com o mesmo indice."
        )

    pipelines = getattr(torchaudio, "pipelines", None)
    if getattr(pipelines, "MMS_FA", None) is None:
        raise SetupError(
            "torchaudio instalado sem torchaudio.pipelines.MMS_FA. "
            "Rode uv sync --extra align e confira o indice CUDA do PyTorch."
        )

    return {
        "ok": True,
        "torch": torch_version,
        "torchaudio": torchaudio_version,
        "cuda_available": cuda_available,
        "cuda_tag": expected_tag or torchaudio_tag,
        "mms_fa": True,
    }


def _mcp_command() -> list[str]:
    project_root = _project_root()
    if project_root is not None and _uv_available():
        return [
            "uv",
            "run",
            "--extra",
            ALIGN_EXTRA,
            "--project",
            str(project_root),
            "vf_decup-mcp",
        ]
    return [
        str(Path(sys.executable).resolve()),
        "-m",
        "vf_decup.mcp_server",
    ]


def _guide_source() -> Path:
    repository_guide = Path(__file__).resolve().parents[2] / "AGENTS.md"
    if repository_guide.is_file():
        return repository_guide
    packaged_guide = Path(__file__).resolve().parent / "AGENTS.md"
    if packaged_guide.is_file():
        return packaged_guide
    raise SetupError("AGENTS.md not found; reinstall vf_decup with its package data")


def _install_testar_command(target: Path) -> list[Path]:
    """Install the ``/testarVFDecup`` OpenCode command in the workspace."""
    text = (
        "---\n"
        f"description: {_TESTAR_VFDECUP_DESCRIPTION}\n"
        "---\n\n"
        f"{_TESTAR_VFDECUP_BODY}"
    )
    written: list[Path] = []
    for directory_name in ("commands", "command"):
        directory = target / ".opencode" / directory_name
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / "testarVFDecup.md"
        write_text_atomic(destination, text, encoding="utf-8")
        written.append(destination.resolve())
    return written


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf_decup MCP server in ``target_dir/opencode.json``.

    Delegates the shared registration mechanics to
    ``vf_core.setup_local.register_mcp_package`` (global-config
    refusal, backup, BOM preservation, guide handling), keeping
    the vf_decup public contract (``vf_decup_guide`` key, command and
    self-check) intact.
    """
    target = Path(target_dir).expanduser().resolve()
    if not create and not target.exists():
        raise SetupError(
            f"target directory does not exist: {target}; "
            "create it first or pass --create"
        )
    if self_check:
        verify_align_runtime()
    try:
        summary = register_mcp_package(
            target_dir,
            create=create,
            self_check=self_check,
            server_name="vf_decup",
            version=__version__,
            global_config_dirs_fn=default_global_config_dirs,
            mcp_command_fn=_mcp_command,
            guide_source_fn=_guide_source,
            run_self_check_fn=run_self_check,
            guide_filename="VF_DECUP_GUIDE.md",
            preserve_bom=False,
        )
        command_paths = _install_testar_command(target)
        summary["test_command"] = str(command_paths[0])
        summary["test_commands"] = [str(path) for path in command_paths]
        return summary
    except _CoreSetupError as exc:
        raise SetupError(str(exc)) from exc

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf_decup-setup-local")
    parser.add_argument("target_dir", nargs="?", help="local OpenCode project directory")
    parser.add_argument(
        "--create",
        action="store_true",
        help="create the target directory if it does not exist",
    )
    parser.add_argument(
        "--no-self-check",
        action="store_true",
        help="skip FFmpeg/CUDA/NVENC self-check",
    )
    parser.add_argument(
        "--check-align",
        action="store_true",
        help="only verify torch/torchaudio CUDA alignment and MMS_FA availability",
    )
    args = parser.parse_args(argv)

    if args.check_align:
        if args.target_dir is not None:
            parser.error("--check-align does not accept target_dir")
        try:
            result = verify_align_runtime()
        except SetupError as exc:
            print(f"vf_decup setup failed: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.target_dir is None:
        parser.error("target_dir is required unless --check-align is used")

    try:
        summary = run(
            args.target_dir,
            create=args.create,
            self_check=not args.no_self_check,
        )
    except Exception as exc:
        print(f"vf_decup setup failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for warning in summary["warnings"]:
        print(f"WARNING: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
