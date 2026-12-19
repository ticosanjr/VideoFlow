This file is a merged representation of a subset of the codebase, containing files not matching ignore patterns, combined into a single document by Repomix.
The content has been processed where content has been compressed (code blocks are separated by ⋮---- delimiter).

# File Summary

## Purpose
This file contains a packed representation of a subset of the repository's contents that is considered the most important context.
It is designed to be easily consumable by AI systems for analysis, code review,
or other automated processes.

## File Format
The content is organized as follows:
1. This summary section
2. Repository information
3. Directory structure
4. Repository files (if enabled)
5. Multiple file entries, each consisting of:
  a. A header with the file path (## File: path/to/file)
  b. The full contents of the file in a code block

## Usage Guidelines
- This file should be treated as read-only. Any changes should be made to the
  original repository files, not this packed version.
- When processing this file, use the file path to distinguish
  between different files in the repository.
- Be aware that this file may contain sensitive information. Handle it with
  the same level of security as you would the original repository.
- Pay special attention to the Repository Description. These contain important context and guidelines specific to this project.

## Notes
- Some files may have been excluded based on .gitignore rules and Repomix's configuration
- Binary files are not included in this packed representation. Please refer to the Repository Structure section for a complete list of file paths, including binary files
- Files matching these patterns are excluded: releases/**, TesteRapido/**, .venv/**, vf-cut/tests/test_v1*.py, vf-cut/tests/test_v2*.py, vf-cut/tests/test_v3*.py
- Files matching patterns in .gitignore are excluded
- Files matching default ignore patterns are excluded
- Content has been compressed - code blocks are separated by ⋮---- delimiter
- Files are sorted by Git change count (files with more changes are at the bottom)

# User Provided Header
# vf-studio — repomix consolidado (sem truncamento de src/)

# Directory Structure
````
channels/
  aula_limpa.json
  bernardes_ai.json
  canal_principal.json
  dark_channel.json
  news_rapido.json
  paula_full.json
  paula_simples.json
  tech_demo.json
docs/
  APIS_E_CHAVES.md
  CHANNELS.md
  MIDIA_APROVADA.md
  THEMES.md
recipes/
  aula_limpa.md
  dark_channel.md
  decupar.md
  news_rapido.md
  paula_full.md
  paula_simples.md
  short_dark.md
  short_demo.md
  short_split_broll.md
  short_viral.md
  shorts.md
  tech_demo.md
  teste_completo.md
  youtube.md
themes/
  bernardes_ai.json
  canal_principal.json
tools/
  __init__.py
  configure_apis.py
  fetch_assets.py
  vf_studio_setup.py
vf-audio/
  src/
    vf_audio/
      __init__.py
      cli.py
      cues.py
      dialogue.py
      ducking.py
      mcp_server.py
      models.py
      pipeline.py
      providers.py
      setup_local.py
  tests/
    conftest.py
    test_audio_phase1_providers.py
    test_audio_phase2_ducking_and_cues.py
    test_audio_phase3_kdenlive_e2e.py
    test_audio_phase4_mcp_cli_setup.py
  AGENTS.md
  instalar_vf_audio.bat
  preparar_pasta_vf_audio.bat
  pyproject.toml
  README.md
vf-broll/
  src/
    vf_broll/
      __init__.py
      cli.py
      mcp_server.py
      models.py
      motion.py
      pipeline.py
      providers.py
      setup_local.py
      slot_selector.py
  tests/
    conftest.py
    test_broll_phase1_providers_and_motion.py
    test_broll_phase2_kdenlive_e2e.py
    test_broll_phase3_mcp_cli_setup.py
  AGENTS.md
  instalar_vf_broll.bat
  preparar_pasta_vf_broll.bat
  pyproject.toml
  README.md
vf-captions/
  src/
    vf_captions/
      __init__.py
      aligner.py
      ass_writer.py
      chunker.py
      cli.py
      mcp_server.py
      models.py
      pipeline.py
      presets.py
      setup_local.py
      smart_selector.py
  tests/
    test_captions_phase1_ass.py
    test_captions_phase2_kdenlive_e2e.py
    test_captions_phase3_mcp_cli_setup.py
    test_captions_styles_and_smart.py
    test_captions_sync_fix.py
    test_captions_v11_e2e_melt.py
  AGENTS.md
  instalar_vf_captions.bat
  preparar_pasta_vf_captions.bat
  pyproject.toml
  README.md
vf-core/
  src/
    vf_core/
      __init__.py
      approved_media.py
      audio.py
      browser.py
      cli.py
      contracts.py
      env.py
      envelope.py
      ffmpeg.py
      fonts.py
      kdenlive.py
      mcp_common.py
      melt.py
      nvenc.py
      profiles.py
      progress.py
      qa_sheet.py
      review.py
      scene_map.py
      setup_local.py
      themes.py
      timeline_occupancy.py
      transcript.py
      validator.py
      video_cache.py
      workspace.py
  tests/
    test_configure_apis.py
    test_core_phase1_media.py
    test_core_phase2_kdenlive_and_melt.py
    test_core_phase3_transcript_review_cli.py
    test_core_phase4_envelope.py
    test_core_phase5_validator_and_mapping.py
    test_core_phase6_themes_env_workspace.py
    test_fetch_assets.py
    test_setup_local.py
    test_studio_setup.py
  instalar_vf_core.bat
  preparar_pasta_vf_core.bat
  pyproject.toml
  README.md
vf-cut/
  src/
    vf_cut/
      __init__.py
      acoustic.py
      aligner.py
      asr.py
      benchmark.py
      cli.py
      clips.py
      mcp_server.py
      media.py
      models.py
      nle.py
      planner_build.py
      planner_gates.py
      planner_reports.py
      planner_trims.py
      planner.py
      setup_local.py
      verify.py
  tests/
    conftest.py
    test_phase1_asr_media.py
    test_phase4_nle_and_mcp.py
    test_phase5_setup_local.py
    test_smoke.py
    test_v40_aligner_and_clean_cuts.py
    test_v40_clean_gate_and_verify.py
    test_v41_aligner_gpu_and_inviolable_guards.py
    test_v42_windows_ctc_and_editorial_fixes.py
    test_v43_refactor_and_polish.py
    test_v44_bridge_and_kdenlive26.py
    test_v44_concurrency_and_verify_safety.py
    test_v44_editorial_regression_guards.py
    test_v44_restart_verify_and_valleys.py
    test_v45_cli_parity_health_and_gates.py
  AGENTS.md
  instalar_vf_cut.bat
  preparar_pasta_vf_cut.bat
  pyproject.toml
  README.md
vf-motion/
  src/
    vf_motion/
      __init__.py
      camera_fx.py
      cli.py
      mcp_server.py
      models.py
      pipeline.py
      renderer.py
      setup_local.py
      subject_matte.py
      templates.py
  tests/
    test_motion_phase1_templates_and_render.py
    test_motion_phase2_kdenlive_and_mcp.py
  AGENTS.md
  instalar_vf_motion.bat
  preparar_pasta_vf_motion.bat
  pyproject.toml
  README.md
vf-shorts/
  src/
    vf_shorts/
      __init__.py
      cli.py
      face_tracker.py
      hook_selector.py
      mcp_server.py
      models.py
      pipeline.py
      setup_local.py
  tests/
    test_shorts_phase1_hooks_and_tracker.py
    test_shorts_phase2_kdenlive_e2e.py
    test_shorts_phase3_mcp_cli_setup.py
  AGENTS.md
  instalar_vf_shorts.bat
  preparar_pasta_vf_shorts.bat
  pyproject.toml
  README.md
.env.example
.gitignore
baixar_assets.bat
configurar_apis.bat
instalar_vf_studio.bat
mcp_registry.json
MIGRATION.md
preparar_pasta_vf_studio.bat
README.md
repomix.config.json
repomix.src-core-cut.config.json
repomix.src-media.config.json
repomix.src.config.json
````

# Files

## File: docs/THEMES.md
````markdown
# Temas de marca (`BrandTheme`)

Os temas são a identidade visual compartilhada do VF Studio,
consumida pelo `vf-motion` (templates HTML) e pelo `vf-captions`
(cor ativa e fonte das legendas). O modelo vive em
`vf_core.themes.BrandTheme` e é imutável (`frozen=True`).

## Presets built-in

| Tema | Acento principal | Cor ativa da legenda | Uso |
| --- | --- | --- | --- |
| `default` | `#38BDF8` | `#FACC15` | Padrão neutro do VF Studio |
| `bernardes_ai` | `#38BDF8` | `#22D3EE` | Técnico escuro (Bernardes AI) |
| `canal_principal` | `#F59E0B` | `#EC4899` | Editorial vibrante do canal |

Listar via CLI/tool: `vf-core themes`.

## Campos do `BrandTheme`

| Campo | Default | Significado |
| --- | --- | --- |
| `name` | — | Identificador do tema |
| `description` | `""` | Texto livre |
| `accent_color` | — (`#RRGGBB`) | Cor principal (gráficos, destaques) |
| `secondary_color` | — (`#RRGGBB`) | Segunda cor de apoio (séries, fatias) |
| `bg_rgba` | `rgba(15, 23, 42, 0.90)` | Fundo translúcido dos cards |
| `border_rgba` | `rgba(148, 163, 184, 0.25)` | Borda translúcida |
| `text_color` | `#F8FAFC` | Texto principal |
| `muted_color` | `#94A3B8` | Texto secundário/kickers |
| `font_family` | `Segoe UI, Arial, sans-serif` | Fonte dos templates HTML |
| `caption_font` | `Montserrat` | Fonte preferencial das legendas |
| `caption_active_hex` | `#FACC15` (`#RRGGBB`) | Cor da palavra ativa na legenda |

## Como um tema é resolvido

`load_brand_theme(name, theme_path=None, search_from=None)` aplica
esta precedência:

1. `theme_path` explícito (arquivo JSON);
2. `<search_from>/brand_theme.json` (tema local do projeto);
3. `<raiz do repositório>/themes/<name>.json`;
4. preset built-in com esse nome.

Nome desconhecido levanta `ValueError("unknown_brand_theme")`;
JSON inválido levanta `ValueError("invalid_brand_theme: …")`.

## Perfis prontos

- `themes/bernardes_ai.json` — perfil `bernardes_ai` completo.
- `themes/canal_principal.json` — perfil `canal_principal` completo.

Copie um deles para a pasta do projeto como `brand_theme.json` para
torná-lo o tema local, ou passe o caminho direto
(`theme_path=".../meu-tema.json"`).

## Uso nas ferramentas

- **Motion**: `motion_apply`/`motion_render_graphic` aceitam
  `theme`/`theme_path`; as variáveis CSS `--vf-accent`,
  `--vf-accent-2`, `--vf-bg`, `--vf-border`, `--vf-text`,
  `--vf-muted` e `--vf-font` são injetadas nos templates. Um
  `accent_color` explícito em `params` tem prioridade sobre o tema.
- **Captions**: `captions_generate` aceita `theme`/`theme_path`;
  a cor ativa vira `hex_to_ass_color(theme.caption_active_hex)`
  (ordem BGR do ASS, ex.: `#38BDF8` → `&H00F8BD38`) e
  `theme.caption_font` lidera a lista de fontes do preset, só
  quando um tema é informado (sem tema, comportamento inalterado).

## Exemplo de tema customizado

```json
{
  "name": "meu_canal",
  "description": "Tema do meu canal",
  "accent_color": "#F59E0B",
  "secondary_color": "#EC4899",
  "caption_active_hex": "#FACC15"
}
```

Campos omitidos usam os defaults do modelo.
````

## File: themes/bernardes_ai.json
````json
{
  "name": "bernardes_ai",
  "description": "Técnico escuro (Bernardes AI)",
  "accent_color": "#38BDF8",
  "secondary_color": "#FACC15",
  "bg_rgba": "rgba(15, 23, 42, 0.90)",
  "border_rgba": "rgba(148, 163, 184, 0.25)",
  "text_color": "#F8FAFC",
  "muted_color": "#94A3B8",
  "font_family": "Segoe UI, Arial, sans-serif",
  "caption_font": "Montserrat",
  "caption_active_hex": "#22D3EE"
}
````

## File: themes/canal_principal.json
````json
{
  "name": "canal_principal",
  "description": "Editorial vibrante do canal principal",
  "accent_color": "#F59E0B",
  "secondary_color": "#38BDF8",
  "bg_rgba": "rgba(15, 23, 42, 0.90)",
  "border_rgba": "rgba(148, 163, 184, 0.25)",
  "text_color": "#F8FAFC",
  "muted_color": "#94A3B8",
  "font_family": "Segoe UI, Arial, sans-serif",
  "caption_font": "Montserrat",
  "caption_active_hex": "#EC4899"
}
````

## File: tools/__init__.py
````python
"""Workspace-level tooling for vf-studio."""
````

## File: vf-audio/tests/conftest.py
````python

````

## File: vf-broll/tests/conftest.py
````python

````

## File: vf-core/src/vf_core/approved_media.py
````python
"""Approved-media libraries (``~/.vf-studio/approved/{sfx,music,broll}``)."""
⋮----
ApprovedSourceMode = Literal["auto", "approved_only", "online_only"]
ApprovedKind = Literal["sfx", "music", "broll"]
MediaFilter = Literal["all", "video", "image", "audio"]
⋮----
_AUDIO_EXTENSIONS = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".opus"}
_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov"}
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_EXTENSIONS_BY_FILTER: dict[str, set[str]] = {
⋮----
def default_approved_root() -> Path
⋮----
"""Persistent per-user approved-media root."""
⋮----
"""Resolve the approved dir for ``kind`` by precedence.

    explicit_dir -> ``$VF_STUDIO_APPROVED_DIR/<kind>`` ->
    ``<search_from>/approved/<kind>`` (when it exists) ->
    ``~/.vf-studio/approved/<kind>``.
    """
⋮----
env_root = os.environ.get("VF_STUDIO_APPROVED_DIR", "").strip()
⋮----
base = Path(search_from).expanduser()
⋮----
base = base.parent
local = base / "approved" / kind
⋮----
"""Deterministic valid media files in the approved dir.

    Hidden files, ``.tmp`` leftovers and zero-byte files are
    ignored. Missing directories return ``[]``.
    """
directory = resolve_approved_dir(
⋮----
extensions = _EXTENSIONS_BY_FILTER[media_filter]
found: list[Path] = []
````

## File: vf-core/src/vf_core/browser.py
````python
"""Browser discovery for local HTML review pages."""
⋮----
def find_windows_browser() -> Path | None
⋮----
candidates: list[Path] = []
⋮----
roots = [
relative = (
⋮----
found = shutil.which(name)
````

## File: vf-core/src/vf_core/mcp_common.py
````python
"""Optional DRY helpers shared by the sibling MCP servers."""
⋮----
F = TypeVar("F", bound=Callable[..., Any])
⋮----
def _coerce_job(source: JobState | Path | str | None) -> JobState | None
⋮----
path = Path(source).expanduser()
⋮----
except Exception:  # noqa: BLE001 - optional bus lookup
⋮----
"""Resolve the channel profile for a job (bus-first precedence).

    Explicit argument wins, then ``JobState.channel_profile``, then
    the package default. Unknown names fall back to ``default``
    instead of raising, keeping MCP tools resilient.
    """
wanted = str(explicit or "").strip()
⋮----
job = _coerce_job(source)
⋮----
wanted = str(job.channel_profile or "").strip()
⋮----
wanted = str(default or "default").strip() or "default"
⋮----
"""Load the edited transcript referenced by a job, if present."""
⋮----
target = Path(job.edited_transcript_path).expanduser()
⋮----
target = Path(job.project_dir).expanduser() / target
⋮----
"""Wrap an MCP tool so exceptions become structured payloads.

    Success results pass through untouched (signatures and payload
    shapes are preserved). Failures return
    ``{"ok": False, "error_code": ..., "error": ...}`` where the
    code comes from ``CoreMediaError.code``, a substring match in
    ``error_codes`` or ``"error"``.
    """
mapping = dict(error_codes or {})
⋮----
def _code_for(exc: Exception) -> str
⋮----
message = str(exc)
⋮----
def decorator(func: F) -> F
⋮----
@wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any
⋮----
except Exception as exc:  # noqa: BLE001 - MCP guard boundary
⋮----
return wrapper  # type: ignore[return-value]
````

## File: vf-core/src/vf_core/themes.py
````python
"""Global brand themes shared by vf-motion and vf-captions."""
⋮----
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
⋮----
class BrandTheme(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid", frozen=True)
⋮----
name: str
description: str = ""
accent_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
secondary_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
bg_rgba: str = "rgba(15, 23, 42, 0.90)"
border_rgba: str = "rgba(148, 163, 184, 0.25)"
text_color: str = "#F8FAFC"
muted_color: str = "#94A3B8"
font_family: str = "Segoe UI, Arial, sans-serif"
caption_font: str = "Montserrat"
caption_active_hex: str = Field(
⋮----
_BUILTIN_THEMES: dict[str, BrandTheme] = {
⋮----
def list_brand_themes() -> list[BrandTheme]
⋮----
"""Return the built-in brand theme presets."""
⋮----
def hex_to_ass_color(hex_color: str) -> str
⋮----
"""Convert ``#RRGGBB`` to ASS ``&H00BBGGRR`` (BGR order)."""
value = str(hex_color or "").strip()
⋮----
def _repo_root() -> Path
⋮----
def _load_theme_file(path: Path) -> BrandTheme
⋮----
payload = json.loads(path.read_text(encoding="utf-8-sig"))
⋮----
"""Load a theme by precedence: explicit path, local, repo, builtin."""
candidate_name = str(name or "default").strip() or "default"
⋮----
explicit = Path(theme_path).expanduser()
⋮----
base = Path(search_from).expanduser()
⋮----
base = base.parent
explicit = base / explicit
⋮----
local_path = base / "brand_theme.json"
⋮----
repo_path = _repo_root() / "themes" / f"{candidate_name}.json"
⋮----
theme = _BUILTIN_THEMES.get(candidate_name)
````

## File: vf-cut/src/vf_cut/acoustic.py
````python
"""Acoustic primitives: noise floor, valleys and boundary snap."""
⋮----
BIN_SECONDS = 0.01
BIN_SAMPLES = SAMPLE_RATE // 100
⋮----
@dataclass(frozen=True, slots=True)
class ValleyMidpoint
⋮----
split_sec: float
valley_db: float
contrast_db: float
duration_ms: float
safe_to_cut: bool
⋮----
def _finite_values(rms_db_10ms: np.ndarray) -> np.ndarray
⋮----
values = np.asarray(rms_db_10ms, dtype=np.float64)
⋮----
def estimate_noise_floor_db(rms_db_10ms: np.ndarray) -> float
⋮----
"""Return a calibrated noise floor in ``[-65.0, -45.0]`` dBFS.

    Digital silence (a zeroed float buffer) clamps to ``-80 dBFS`` at the
    RMS stage. Ignoring values at or below ``-75 dBFS`` prevents that floor
    from becoming the reference for ``risky_cuts`` and masking real speech.
    """
finite = _finite_values(rms_db_10ms)
valid = finite[finite > -75.0]
⋮----
percentile = float(np.percentile(valid, 8))
⋮----
"""Measure fricative-band energy per 10 ms frame at 16 kHz.

    The band covers ``/s, z, f, ʃ/`` while excluding room rumble below
    ``1 kHz``. A Hann-windowed 160-sample frame gives 100 Hz bins; Parseval
    is applied with the one-sided factor of two for the interior bins.
    """
audio = np.asarray(audio_16k, dtype=np.float64)
⋮----
frame_samples = 160
⋮----
usable = (audio.size // frame_samples) * frame_samples
frames = audio[:usable].reshape(-1, frame_samples)
window = np.hanning(frame_samples)
bin_hz = 16000.0 / frame_samples
chunk_frames = 20_000
db_chunks: list[np.ndarray] = []
⋮----
chunk = frames[offset : offset + chunk_frames] * window
spectrum = np.fft.rfft(chunk, axis=1)
low_bin = max(0, int(np.ceil(low_hz / bin_hz)))
high_bin = min(
⋮----
band = spectrum[:, low_bin : high_bin + 1]
band_power = 2.0 * np.sum(np.abs(band) ** 2, axis=1)
denominator = frame_samples * float(np.sum(window * window))
mean_square = band_power / denominator
db = 10.0 * np.log10(np.maximum(mean_square, 1e-16))
⋮----
def estimate_hf_noise_floor_db(hf_rms_db_10ms: np.ndarray) -> float
⋮----
"""Estimate the room floor in the fricative band.

    Digital silence is ignored and the result is clamped to
    ``[-75.0, -52.0]`` dBFS so a quiet room cannot make every ``/s/``
    look like speech.
    """
values = np.asarray(hf_rms_db_10ms, dtype=np.float64)
⋮----
finite = values[np.isfinite(values)]
⋮----
percentile = float(np.percentile(valid, 10))
⋮----
def _fallback_valley(start_sec: float, end_sec: float) -> ValleyMidpoint
⋮----
"""Find the center of the longest low plateau inside a search window."""
⋮----
start_index = max(0, int(round(start_sec * 100)))
end_index = min(values.size, int(round(end_sec * 100)))
⋮----
window = values[start_index:end_index]
finite = window[np.isfinite(window)]
⋮----
window = np.where(np.isfinite(window), window, float(np.min(finite)))
⋮----
min_db = float(np.min(window))
plateau_threshold = min_db + 2.0
low = window <= plateau_threshold
⋮----
runs: list[tuple[int, int]] = []
run_start: int | None = None
⋮----
run_start = index
⋮----
run_start = None
⋮----
min_positions = set(np.where(window == min_db)[0].tolist())
candidates = [
⋮----
candidates = runs
⋮----
split_index = start_index + (run_start + run_end) // 2
split_sec = split_index * BIN_SECONDS
duration_ms = (run_end - run_start + 1) * BIN_SECONDS * 1000
⋮----
left = window[:run_start]
right = window[run_end + 1 :]
peaks: list[float] = []
⋮----
contrast_db = max(
safe_to_cut = contrast_db >= 6.0 and duration_ms >= 50.0
⋮----
"""Expand external boundaries while either band is above its threshold.

    Broadband RMS protects voiced attacks and tails. The fricative band
    (2.5–7.5 kHz) protects quiet ``/s, z, f, ʃ/`` sounds that sit 20–30 dB
    below the vowel and would otherwise be cut by a broadband-only gate.
    """
⋮----
hf_values: np.ndarray | None = None
⋮----
candidate = np.asarray(hf_rms_db_10ms, dtype=np.float64)
⋮----
hf_values = candidate
⋮----
close_threshold = float(noise_floor_db) + close_margin_db
hf_threshold: float | None = None
⋮----
hf_floor = (
hf_threshold = hf_floor + 9.0
⋮----
start_sample = max(0, min(int(start_sample), media_samples))
end_sample = max(start_sample, min(int(end_sample), media_samples))
⋮----
def active(index: int) -> bool
⋮----
value = values[index]
⋮----
hf_value = hf_values[index]
⋮----
left_limit = max(0, max_expand_left_ms // 10)
right_limit = max(0, max_expand_right_ms // 10)
new_start = start_sample
new_end = end_sample
⋮----
start_bin = start_sample // BIN_SAMPLES
⋮----
left_bins = 1
index = start_bin - 1
⋮----
new_start = max(0, start_sample - left_bins * BIN_SAMPLES)
⋮----
end_bin = max(0, (end_sample - 1) // BIN_SAMPLES)
⋮----
right_bins = 1
index = end_bin + 1
⋮----
new_end = min(media_samples, end_sample + right_bins * BIN_SAMPLES)
⋮----
protected_left = new_start < start_sample
protected_right = new_end > end_sample
````

## File: vf-cut/src/vf_cut/benchmark.py
````python
"""Golden benchmark for objective cut-quality metrics."""
⋮----
Aggressiveness = Literal["relaxed", "balanced", "tight"]
⋮----
class GoldenFixture(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
kept_intervals_sec: list[tuple[float, float]] = Field(default_factory=list)
protected_words: list[dict[str, Any]] = Field(default_factory=list)
forbidden_repetitions: list[dict[str, Any]] = Field(default_factory=list)
⋮----
class GoldenBenchmarkMetrics(BaseModel)
⋮----
mutilated_words_pct: float
boundary_mae_ms: float
leaked_repetitions_pct: float
residual_dead_air_sec_per_min: float
passed: bool
⋮----
def _kept_intervals(plan: CutPlan) -> list[tuple[float, float]]
⋮----
intervals: list[tuple[float, float]] = []
⋮----
start = frame_to_sample(
end = frame_to_sample(
⋮----
mutilated = 0
⋮----
start = float(item.get("start_sec", 0.0))
end = float(item.get("end_sec", 0.0))
duration = end - start
⋮----
overlaps = [
⋮----
covered = sum(right - left for left, right in overlaps)
⋮----
first_start = min(left for left, _ in overlaps)
last_end = max(right for _, right in overlaps)
⋮----
plan_bounds = sorted(
golden_bounds = sorted(
⋮----
remaining = list(plan_bounds)
errors: list[float] = []
⋮----
nearest = min(remaining, key=lambda item: abs(item - boundary))
⋮----
leaked = 0
⋮----
overlap = sum(
⋮----
values = getattr(rms_db_10ms, "size", 0)
⋮----
threshold = estimate_noise_floor_db(rms_db_10ms) + 4.5
dead_frames = 0
⋮----
start_index = max(0, int(start * 100))
end_index = min(len(rms_db_10ms), int(end * 100))
run = 0
⋮----
value = float(rms_db_10ms[index])
⋮----
dead_seconds = dead_frames * 0.01
⋮----
intervals = _kept_intervals(plan)
mutilated = _mutilated_words_pct(
boundary = _boundary_mae_ms(intervals, golden.kept_intervals_sec)
leaked = _leaked_repetitions_pct(
dead_air = _dead_air_sec_per_min(plan, intervals, rms_db_10ms)
passed = (
⋮----
def _load_golden(path: Path) -> GoldenFixture
⋮----
def _load_plan(path: Path) -> CutPlan
⋮----
asr_backend=backend,  # type: ignore[arg-type]
⋮----
plan = _load_plan(work / "cut_plan.json")
rms = np.load(work / "rms_10ms.npy", allow_pickle=False)
metrics = evaluate_plan_against_golden(
⋮----
payload = {
⋮----
lines = ["# Golden Benchmark", ""]
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-cut-benchmark")
⋮----
args = parser.parse_args(argv)
⋮----
video = Path(args.video).expanduser().resolve()
golden = Path(args.golden).expanduser().resolve()
root = (
⋮----
runs = [
⋮----
runs = runs[:1]
results: dict[str, GoldenBenchmarkMetrics] = {}
⋮----
work = root / label
⋮----
aggressiveness=args.aggressiveness,  # type: ignore[arg-type]
````

## File: vf-cut/src/vf_cut/clips.py
````python
"""Atomic-clip detection: Recut-style silence gate with fricative protection."""
⋮----
RMS_BIN_SECONDS = 0.01
RMS_BIN_SAMPLES_16K = 160
MIN_BREATH_SUBBLOCK_SEC = 0.400
DISCARD_LOW_VAD_SEC = 0.800
RMS_CLOSE_MARGIN_DB = 4.5
HF_FLOOR_MARGIN_DB = 6.0
HF_ACTIVE_MARGIN_DB = 9.0
LOW_VAD_PROB = 0.25
HARD_LOW_VAD_PROB = 0.18
GLITCH_BRIDGE_MAX_BINS = 2
GLITCH_BRIDGE_RMS_MARGIN_DB = 12.0
GLITCH_BRIDGE_HF_MARGIN_DB = 12.0
GLITCH_BRIDGE_MAX_VAD_PROB = 0.25
⋮----
@dataclass(frozen=True, slots=True)
class _SnappedBlock
⋮----
start: int
end: int
protected_left: bool
protected_right: bool
⋮----
def _rms_bin_to_16k(index: int) -> int
⋮----
def _rms_bin_to_48k(index: int) -> int
⋮----
def _samples_16k_to_48k(sample: int) -> int
⋮----
def _probability_bins(values: Any, n_bins: int) -> np.ndarray
⋮----
probs = np.asarray(values, dtype=np.float64).reshape(-1)
⋮----
probs = np.nan_to_num(probs, nan=0.0, posinf=1.0, neginf=0.0)
probs = np.clip(probs, 0.0, 1.0)
⋮----
indices = np.minimum(
⋮----
segments = _call_vad(vad_fn, audio, None)
probs = np.zeros(n_bins, dtype=np.float64)
⋮----
start = int(segment["start"])
end = int(segment["end"])
⋮----
start_bin = max(0, min(n_bins, start // RMS_BIN_SAMPLES_16K))
end_bin = max(
⋮----
def _silero_probabilities(audio: np.ndarray) -> np.ndarray
⋮----
except Exception as exc:  # pragma: no cover - depends on installation
⋮----
model = get_vad_model()
padded = audio.astype(np.float32, copy=False)
remainder = (-padded.size) % 512
⋮----
padded = np.pad(padded, (0, remainder))
⋮----
def _align_hf(hf_rms_db_10ms: np.ndarray, n_bins: int) -> np.ndarray
⋮----
values = np.asarray(hf_rms_db_10ms, dtype=np.float64)
⋮----
intervals: list[tuple[int, int]] = []
cursor = 0
index = 0
total = silent.size
⋮----
run_start = index
⋮----
cursor = index
⋮----
bridged = np.asarray(silent, dtype=bool).copy()
total = bridged.size
⋮----
run_end = index
⋮----
values = rms[run_start:run_end]
hf_values = hf[run_start:run_end]
prob_values = probs[run_start:run_end]
⋮----
min_breath_bins = max(1, int(round(min_breath_ms / 10.0)))
min_sub_bins = max(
hf_limit = hf_floor + HF_FLOOR_MARGIN_DB
runs: list[tuple[int, int]] = []
run_start: int | None = None
⋮----
is_breath = bool(
⋮----
run_start = None
⋮----
cuts: list[int] = []
⋮----
midpoint = (run_start + run_end) // 2
⋮----
pieces: list[tuple[int, int]] = []
cursor = start
⋮----
cursor = cut
⋮----
value = rms[index]
⋮----
hf_value = hf[index]
⋮----
blocks: list[_SnappedBlock] = []
bin_48k = SAMPLE_RATE // 100
⋮----
original_start = _rms_bin_to_48k(start_bin)
original_end = _rms_bin_to_48k(end_bin)
⋮----
left_bin = original_start // bin_48k - 1
⋮----
start = original_start
protected_left = False
right_bin = (original_end - 1) // bin_48k + 1
⋮----
end = original_end
protected_right = False
⋮----
ordered = sorted(blocks, key=lambda item: (item.start, item.end))
result: list[_SnappedBlock] = []
⋮----
previous = result[-1]
midpoint = (previous.end + block.start) // 2
previous_end = max(previous.start, midpoint)
block_start = max(block.start, midpoint)
⋮----
"""Detect speech and loud non-speech clips before transcription.

    The returned clips are in 48 kHz samples, ordered and non-overlapping.
    The gate combines broadband RMS with a 2.5–7.5 kHz fricative band, so a
    quiet final ``/s/`` keeps the block open. ``vad_threshold`` remains only
    for API compatibility during the v3.1 transition.
    """
⋮----
audio = np.asarray(audio_16k, dtype=np.float32)
⋮----
rms = np.asarray(rms_db_10ms, dtype=np.float64)
⋮----
noise_floor = estimate_noise_floor_db(rms)
hf = _align_hf(compute_hf_rms_db_10ms(audio), rms.size)
hf_floor = estimate_hf_noise_floor_db(hf)
threshold = (
hf_threshold = hf_floor + HF_ACTIVE_MARGIN_DB
rms_silent = ~np.isfinite(rms) | (rms <= threshold)
hf_silent = ~np.isfinite(hf) | (hf <= hf_threshold)
silent = rms_silent & hf_silent
probs = _vad_probabilities(
silent = _bridge_isolated_glitches(
⋮----
intervals = _audible_intervals(
⋮----
split: list[tuple[int, int]] = []
⋮----
audio_size_48k = _samples_16k_to_48k(audio.size)
blocks = _resolve_overlaps(
⋮----
clips: list[AtomicClip] = []
⋮----
offset_sec = max(-0.5, min(float(av_start_offset_sec), 0.5))
offset_samples = int(round(offset_sec * SAMPLE_RATE))
last_end = 0
⋮----
start_bin = max(0, min(rms.size - 1, block.start // bin_48k))
⋮----
values = rms[start_bin:end_bin]
finite = values[np.isfinite(values)]
peak = float(np.max(finite)) if finite.size else -80.0
clip_start = max(
clip_end = max(
⋮----
last_end = clip_end
duration = (clip_end - clip_start) / SAMPLE_RATE
block_probs = probs[start_bin:end_bin]
vad_prob = (
⋮----
kind = "non_speech_audio"
flags = ["NON_SPEECH_AUDIO"]
⋮----
kind = "speech"
flags = []
⋮----
kind=kind,  # type: ignore[arg-type]
⋮----
flags=flags,  # type: ignore[arg-type]
````

## File: vf-cut/tests/conftest.py
````python
@pytest.fixture(scope="session")
def ffmpeg() -> str
⋮----
path = shutil.which("ffmpeg")
⋮----
@pytest.fixture(scope="session")
def ffprobe() -> str
⋮----
path = shutil.which("ffprobe")
⋮----
@pytest.fixture
def make_mp4(tmp_path: Path, ffmpeg: str) -> Callable[..., Path]
⋮----
output = tmp_path / name
⋮----
video_src = f"testsrc2=size={size}:rate={fps}:duration={seconds}"
command = [
⋮----
@pytest.fixture
def make_cut_plan(tmp_path: Path) -> Callable[..., models.CutPlan]
⋮----
"""Build a valid hard-cut plan with 4 kept and 5 removed ranges."""
⋮----
source = tmp_path / source_name
⋮----
ranges = list(
⋮----
removed: list[tuple[int, int]] = []
cursor = 0
⋮----
cursor = max(cursor, end)
⋮----
segments: list[models.CutSegment] = []
timeline_cursor = 0
⋮----
duration = source_out - source_in
timeline_in = timeline_cursor
timeline_out = timeline_in + duration
source_in_sample = models.frame_to_sample(
source_out_sample = models.frame_to_sample(
⋮----
timeline_cursor = timeline_out
⋮----
removed_segments = [
total_samples = models.frame_to_sample(
media = models.MediaInfo(
````

## File: vf-cut/tests/test_phase1_asr_media.py
````python
def _media() -> models.MediaInfo
⋮----
duration_samples = models.frame_to_sample(tl_out, 30, 1) - models.frame_to_sample(
⋮----
total = models.frame_to_sample(segments[-1].timeline_out_frame, 30, 1)
⋮----
def test_profiles_match_spec_table() -> None
⋮----
expected = {
⋮----
def test_resolve_profile_overrides_and_pad_floor() -> None
⋮----
profile = models.resolve_profile(
⋮----
def test_frame_to_sample_2997_is_exact_and_monotonic() -> None
⋮----
previous = -1
⋮----
sample = models.frame_to_sample(frame, 30000, 1001)
⋮----
previous = sample
⋮----
def test_cut_segment_forbids_extra_fields() -> None
⋮----
def test_cut_plan_accepts_contiguous_hard_cut() -> None
⋮----
plan = _plan(
⋮----
def test_cut_plan_rejects_lipsync_drift() -> None
⋮----
def test_cut_plan_rejects_video_gap_between_segments() -> None
⋮----
def test_cut_plan_rejects_offset_flag_with_hard_mode() -> None
⋮----
pcm = np.clip(samples, -32768, 32767).astype("<i2")
⋮----
def test_probe_media_reads_real_mp4(make_mp4) -> None
⋮----
path = make_mp4(seconds=2.0, size="320x180", fps=30, audio="sine")
info = media.probe_media(path)
⋮----
def test_probe_media_without_audio(make_mp4) -> None
⋮----
path = make_mp4(seconds=1.0, audio="none")
⋮----
def test_extract_analysis_wav_is_16k_mono_s16(make_mp4, tmp_path: Path) -> None
⋮----
video = make_mp4(seconds=1.0)
output = tmp_path / "analysis_16k.wav"
result = media.extract_analysis_wav(video, output)
⋮----
def test_compute_rms_db_10ms_tone_and_silence(tmp_path: Path) -> None
⋮----
sample_rate = 16000
t = np.arange(sample_rate, dtype=np.float64) / sample_rate
samples = np.zeros(sample_rate, dtype=np.float64)
tone = 0.5 * 32767.0 * np.sin(2.0 * np.pi * 1000.0 * t[sample_rate // 2 :])
⋮----
wav = _write_wav(tmp_path / "tone.wav", samples, sample_rate=sample_rate)
⋮----
rms = media.compute_rms_db_10ms(wav)
⋮----
def test_compute_rms_db_10ms_truncates_partial_window(tmp_path: Path) -> None
⋮----
samples = np.zeros(16000 + 37, dtype=np.float64)
wav = _write_wav(tmp_path / "partial.wav", samples)
⋮----
def test_probe_nvenc_contract() -> None
⋮----
probe = media.probe_nvenc()
⋮----
args = media.nvenc_args(probe, quality="preview")
⋮----
def test_source_avoids_forbidden_ffmpeg_flags() -> None
⋮----
source = Path(__file__).resolve().parents[1] / "src"
text = "\n".join(path.read_text(encoding="utf-8") for path in source.rglob("*.py"))
⋮----
def test_normalize_loudness_2pass_hits_target(tmp_path: Path, ffprobe: str) -> None
⋮----
t = np.arange(sample_rate * 5, dtype=np.float64) / sample_rate
samples = 0.1 * 32767.0 * np.sin(2.0 * np.pi * 440.0 * t)
source = _write_wav(tmp_path / "quiet.wav", samples, sample_rate=sample_rate)
output = tmp_path / "normalized.wav"
⋮----
measured = media.normalize_loudness_2pass(source, output, target_lufs=-16.0)
⋮----
completed = subprocess.run(
stream = json.loads(completed.stdout)["streams"][0]
⋮----
def test_detect_cuda_returns_bool() -> None
````

## File: vf-cut/tests/test_v40_aligner_and_clean_cuts.py
````python
def _vocab() -> dict[str, int]
⋮----
characters = "abcdefghijklmnopqrstuvwxyz"
⋮----
class _Tokenizer
⋮----
def __init__(self, vocab: dict[str, int]) -> None
⋮----
def get_vocab(self) -> dict[str, int]
⋮----
class _Processor
⋮----
def __call__(self, audio: np.ndarray, **kwargs: object)
⋮----
class _Model
⋮----
def __init__(self, logits: np.ndarray) -> None
⋮----
def __call__(self, **kwargs: object)
⋮----
logits = np.full((frames, vocab_size), -10.0, dtype=np.float32)
path = [blank_id]
⋮----
token = path[frame] if frame < len(path) else blank_id
⋮----
def _tokens_for(text: str, vocab: dict[str, int]) -> list[int]
⋮----
normalized = aligner._normalize_word_for_ctc(text)
⋮----
def load(model_id: str, device: str)
⋮----
def test_viterbi_align_tokens_finds_exact_frames() -> None
⋮----
vocab = _vocab()
token_ids = [vocab["a"], vocab["b"]]
logits = _logits_from_path(token_ids, 7, len(vocab))
log_probs = logits - np.logaddexp.reduce(
⋮----
spans = aligner._viterbi_align_tokens(
⋮----
def test_align_clip_words_corrects_120ms_shift() -> None
⋮----
token_ids = _tokens_for("teste", vocab)
logits = _logits_from_path(token_ids, 21, len(vocab))
processor = _Processor(vocab)
model = _Model(logits)
expected_start = int(round(1 * (16000 / 21) * 3))
expected_end = int(round(10 * (16000 / 21) * 3))
shift = models.seconds_to_samples(0.12)
word = models.Word(
clip = models.AtomicClip(
⋮----
aligned = aligner.align_clip_words(
⋮----
def test_align_clip_words_preserves_numbers_and_symbols() -> None
⋮----
texts = ["2.1", "N8N", "100%"]
token_ids: list[int] = []
⋮----
logits = _logits_from_path(
⋮----
words = [
⋮----
def test_align_clips_for_trims_only_selected_and_cache_hit(tmp_path) -> None
⋮----
calls = {"count": 0}
⋮----
def loader(model_id: str, device: str)
⋮----
first = models.AtomicClip(
second = models.AtomicClip(
audio = np.zeros(2 * 16000, dtype=np.float32)
⋮----
def fail_loader(model_id: str, device: str)
⋮----
def test_align_clips_for_trims_empty_ids_is_noop(tmp_path) -> None
⋮----
def test_align_clip_words_edge_cases() -> None
⋮----
empty = models.AtomicClip(
⋮----
short_audio = models.AtomicClip(
````

## File: vf-cut/tests/test_v43_refactor_and_polish.py
````python
tokens = text.split()
words = [
⋮----
end = start + max(1.0, len(words) * 0.2 + 0.6)
⋮----
def _gate(clips: list[models.AtomicClip])
⋮----
def _tail_clip() -> models.AtomicClip
⋮----
rms = np.full(int(length_sec * 100), -20.0, dtype=np.float64)
start = int(round(valley_sec * 100))
⋮----
def test_v43_aligned_pause_uses_deep_valley() -> None
⋮----
clip = _tail_clip()
lower = models.seconds_to_samples(0.8)
upper = models.seconds_to_samples(1.12)
rms = _pause_rms(valley_sec=0.98)
⋮----
result = planner._tail_protected_cut(
⋮----
def test_v43_aligned_short_pause_uses_deep_valley() -> None
⋮----
upper = models.seconds_to_samples(0.9)
rms = _pause_rms(valley_sec=0.86)
⋮----
def test_v43_aligned_glued_speech_keeps_floor() -> None
⋮----
upper = models.seconds_to_samples(0.81)
⋮----
def test_v43_trim_end_clears_aborted_when_clean() -> None
⋮----
clip = models.AtomicClip(
⋮----
def test_v43_trim_end_keeps_aborted_on_trailing_preposition() -> None
⋮----
def test_v43_trim_end_keeps_aborted_on_ellipsis() -> None
⋮----
def test_v43_planner_trims_has_no_planner_import() -> None
⋮----
source = Path(planner_trims.__file__).read_text(encoding="utf-8")
⋮----
def test_v43_planner_reports_and_build_have_no_planner_import() -> None
⋮----
source = Path(module.__file__).read_text(encoding="utf-8")
⋮----
def test_v43_planner_is_compact_orchestrator() -> None
⋮----
source = Path(planner.__file__).read_text(encoding="utf-8")
⋮----
def test_v43_planner_reexports_report_and_build_symbols() -> None
⋮----
def test_v43_planner_reexports_trim_symbols() -> None
⋮----
def test_v43_discourse_echo_trim_start_is_exempt() -> None
⋮----
previous = _words_clip(40, "Técnico", start=0.0)
clip = _words_clip(41, "Técnico, tá? Esses testes", start=2.0)
⋮----
warnings = planner._destructive_drop_warnings(
⋮----
def test_v43_aborted_vad_split_does_not_trigger() -> None
⋮----
left = _words_clip(
right = _words_clip(
⋮----
residuals = _gate([left, right])
⋮----
def test_v43_aborted_trailing_preposition_still_triggers() -> None
⋮----
item = next(
⋮----
def test_v43_two_token_boundary_far_from_edge_does_not_block() -> None
⋮----
left = _words_clip(12, "coisas ruins agora", start=0.0)
⋮----
residuals = planner._boundary_residuals([left, right], set())
⋮----
def test_v43_c18_zero_coverage_blocks() -> None
⋮----
clip = _words_clip(
⋮----
confirmed = planner._destructive_drop_warnings(
⋮----
def test_v43_local_coverage_does_not_join_scattered_words() -> None
⋮----
dropped = _words_clip(92, "alfa bravo charlie", start=0.0)
content = planner._clip_content_tokens(
kept = [
⋮----
local = planner._local_window_coverage(
union = planner._union_window_coverage(
⋮----
def test_v43_long_ellipsis_prefers_trim_tail() -> None
⋮----
residuals = planner._aborted_clip_residuals([clip], set())
````

## File: vf-cut/tests/test_v44_editorial_regression_guards.py
````python
tokens = text.split()
words = [
⋮----
def _gate(clips: list[models.AtomicClip])
⋮----
def test_c56_containment_any_position_blocks() -> None
⋮----
left = _clip(56, "O que faz?")
right = _clip(
⋮----
residuals = _gate([left, right])
⋮----
def test_c88_short_alphanumeric_article_echo_blocks() -> None
⋮----
left = _clip(88, "você pode instalar o N8N")
right = _clip(90, "um N8N e criar agentes", start=2.0)
⋮----
echo = next(
⋮----
def test_c90_ellipsis_restart_trims_left_tail() -> None
⋮----
left = _clip(90, "24 horas por dia, até quando...")
right = _clip(91, "até enquanto você dorme...", start=2.0)
⋮----
aborted = next(
⋮----
def test_c98_boundary_overlap_with_number_blocks() -> None
⋮----
left = _clip(
⋮----
def test_c61_ellipsis_conjunction_trims_left_tail() -> None
⋮----
left = _clip(61, "sem encostar num teclado nenhum e...")
⋮----
def test_c89_unique_content_drop_blocks() -> None
⋮----
left = _clip(88, "contexto anterior", start=0.0)
dropped = _clip(
right = _clip(90, "contexto posterior", start=4.0)
⋮----
warnings = planner._destructive_drop_warnings(
⋮----
def test_c34_unique_content_drop_blocks() -> None
⋮----
left = _clip(33, "contexto anterior", start=0.0)
⋮----
right = _clip(35, "contexto posterior", start=4.0)
⋮----
def test_c69_aborted_trim_blocks_even_when_confirmed() -> None
⋮----
source = _clip(
trim = models.ClipTrim(
⋮----
def test_c10_aborted_zero_coverage_blocks() -> None
⋮----
clip = _clip(
⋮----
def test_c58_aborted_date_retake_is_exempt() -> None
⋮----
dropped = _clip(58, "O fim de novembro e...")
kept = _clip(
⋮----
def test_c120_lowercase_continuity_blocks_without_terminal() -> None
⋮----
previous = _clip(120, "Aquele chatbot numa tela branca ou preta")
dropped = [
current = _clip(124, "etapa dessa evolução,", start=4.0)
⋮----
warnings = planner._broken_continuity_warnings(
⋮----
def test_aborted_residual_without_words_does_not_raise() -> None
⋮----
clip = models.AtomicClip(
⋮----
residuals = planner._aborted_clip_residuals([clip], set())
````

## File: configurar_apis.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
uv run --project "%ROOT%\vf-core" python "%ROOT%\tools\configure_apis.py" %*
exit /b %errorlevel%
````

## File: docs/APIS_E_CHAVES.md
````markdown
# APIs e chaves — VF Studio

Guia prático para configurar as chaves gratuitas dos provedores de
mídia. O jeito mais rápido é rodar o assistente:

```bat
configurar_apis.bat
```

Ele mostra as 6 APIs com status mascarado (`[OK abcd...wxyz]` ou
`[VAZIA]`), abre a página de cada API se você quiser, salva a chave
em **`~/.vf-studio/.env`** (persistente entre atualizações e novas
pastas de versão do `vf-studio`; espelha no `.env` local do workspace
se ele já existir) e pode testar a autenticação na hora — **nunca**
imprime o valor completo de nenhuma chave. Pela linha de comando:

```bash
uv run --project <raiz>/vf-core python tools/configure_apis.py --status
uv run --project <raiz>/vf-core python tools/configure_apis.py --set PIXABAY_API_KEY=sua-chave
uv run --project <raiz>/vf-core python tools/configure_apis.py --test pixabay
uv run --project <raiz>/vf-core python tools/configure_apis.py --unset PIXABAY_API_KEY
```

Sem nenhuma chave configurada, tudo continua funcionando com os
provedores keyless (Openverse, Wikimedia, Archive, NASA) e pastas
locais curadas.

## Onde as chaves ficam (`~/.vf-studio/.env`)

- `configurar_apis.bat` (sem `--env-file`) **grava em
  `~/.vf-studio/.env`** e lê workspace + esse arquivo; as chaves
  sobrevivem a novas pastas/versões do bundle.
- Precedência de leitura: variável já definida no ambiente >
  `.env` local do workspace/projeto > `~/.vf-studio/.env` (o local
  vence; chaves ausentes são preenchidas do persistente).
- Com `--env-file <caminho>` explícito, o assistente usa
  **estritamente** esse arquivo (isolado, para testes/scripts),
  sem ler nem gravar o persistente.
- Nunca commite valores reais; o `.env` real está no `.gitignore`.

## Tabela das 6 APIs

| API | Variável | Uso | Licença | Limite grátis | Onde obter |
| --- | --- | --- | --- | --- | --- |
| Pixabay | `PIXABAY_API_KEY` | Fotos + vídeos | Pixabay Content License (sem atribuição) | 100 req/min | https://pixabay.com/api/docs/ |
| Coverr | `COVERR_API_KEY` | Vídeos + música | Coverr (atribuição recomendada) | 50 req/h | https://coverr.co/developers |
| Unsplash | `UNSPLASH_ACCESS_KEY` | Fotos | Unsplash (atribuir ao fotógrafo) | 50 req/h Demo (1.000/h Prod) | https://unsplash.com/developers |
| Pexels | `PEXELS_API_KEY` | Fotos + vídeos | Pexels License (sem atribuição) | 200 req/h | https://www.pexels.com/api/ |
| Freesound | `FREESOUND_API_KEY` | SFX + música | CC0/CC-BY conforme a faixa | Tier gratuito com chave | https://freesound.org/apiv2/apply/ |
| Jamendo | `JAMENDO_CLIENT_ID` | Música instrumental | Jamendo (atribuição quando CC-BY) | Tier gratuito com client_id | https://devportal.jamendo.com/ |

## Passo a passo por API

### Pixabay (`PIXABAY_API_KEY`)

1. Crie a conta em https://pixabay.com
2. Abra https://pixabay.com/api/docs/ e copie sua chave de API
3. Cole no assistente ou no `.env` como `PIXABAY_API_KEY=...`

### Coverr (`COVERR_API_KEY`)

1. Crie a conta em https://coverr.co
2. Abra https://coverr.co/developers e gere sua chave
3. Cole no assistente ou no `.env` como `COVERR_API_KEY=...`

No `vf-broll`, vídeos do Coverr com `is_ai=True` são descartados por
padrão (`allow_ai_generated=False`); na música do `vf-audio`, faixas
vocais são filtradas com `allow_vocals=False` (padrão).

### Unsplash (`UNSPLASH_ACCESS_KEY`)

1. Crie um app em https://unsplash.com/developers
2. Copie a **Access Key** na seção *Keys* do app
3. Cole no assistente ou no `.env` como `UNSPLASH_ACCESS_KEY=...`

O cadastro usa apenas o tier Demo (50 req/h); o download dispara o
tracking oficial `download_location` do Unsplash.

### Pexels (`PEXELS_API_KEY`)

1. A emissão de novas chaves pode estar pausada — se você já possui
   uma chave, ela continua valendo
2. Copie a chave gerada no painel em https://www.pexels.com/api/
3. Cole no assistente ou no `.env` como `PEXELS_API_KEY=...`

### Freesound (`FREESOUND_API_KEY`)

1. Crie a conta em https://freesound.org
2. Solicite a chave da API v2 em https://freesound.org/apiv2/apply/
3. Cole no assistente ou no `.env` como `FREESOUND_API_KEY=...`

Confira a licença de cada som na página de origem: CC0 não exige
crédito; CC-BY exige atribuição (o `CREDITS.md` do
`vf-core validate-project` monta a tabela para você).

### Jamendo (`JAMENDO_CLIENT_ID`)

1. Crie a conta em https://devportal.jamendo.com
2. Registre um aplicativo e copie o **Client Id**
3. Cole no assistente ou no `.env` como `JAMENDO_CLIENT_ID=...`

## Licenças e crédito no YouTube monetizado

- **CC0 / Public Domain / PDM**: uso livre, sem atribuição obrigatória.
- **CC-BY (e BY-SA)**: atribuição obrigatória — por isso as buscas só
  as aceitam com `allow_attribution=True`, e o `CREDITS.md` gerado na
  validação final lista criador, licença/versão e fonte de cada asset.
  Cole essa tabela na descrição do vídeo.
- **NC/ND**: rejeitadas automaticamente pelos provedores.
- **Unsplash**: atribuir ao fotógrafo (`user.name` + link da foto) é a
  prática recomendada pela licença; o bot do `vf-broll` já preenche
  criador e fonte no catálogo.
- **Coverr**: vídeos/músicas podem pedir atribuição conforme a página
  do item; o catálogo guarda criador e URL de origem para o crédito.
- Em caso de dúvida sobre um item específico, siga a licença da
  **página de origem** do asset (guardada em `source_url`).

## Exemplo pronto de `.env`

Copie `.env.example` para `.env` na raiz do workspace (ou rode o
`configurar_apis.bat`, que grava no persistente
`~/.vf-studio/.env`) e preencha só o que tiver:

```ini
# Pixabay — fotos e vídeos (100 req/min grátis)
PIXABAY_API_KEY=

# Coverr — vídeos e música (50 req/h grátis)
COVERR_API_KEY=

# Unsplash — fotos (50 req/h Demo)
UNSPLASH_ACCESS_KEY=

# Pexels — fotos e vídeos (se já possuir chave)
PEXELS_API_KEY=

# Freesound — SFX e música CC0/CC-BY
FREESOUND_API_KEY=

# Jamendo — música instrumental (client_id)
JAMENDO_CLIENT_ID=
```

O `.env` real está no `.gitignore` — nunca commite valores reais.
````

## File: tools/fetch_assets.py
````python
"""Opt-in asset fetcher: matte weights and approved-media folders.

100% opt-in: ``--status`` and ``--init-approved`` never download
anything. ``--fetch-matte`` downloads ``u2net_human_seg.onnx`` into
the rembg cache (``$U2NET_HOME`` or ``~/.u2net``) only when called
explicitly, writing through a UUID temp file + atomic replace.
"""
⋮----
MATTE_FILENAME = "u2net_human_seg.onnx"
MATTE_URL = (
_APPROVED_KINDS = ("sfx", "music", "broll")
⋮----
def matte_cache_path() -> Path
⋮----
"""Path of the cached rembg human-segmentation weights."""
env_home = os.environ.get("U2NET_HOME", "").strip()
⋮----
def _approved_root() -> Path
⋮----
env_root = os.environ.get("VF_STUDIO_APPROVED_DIR", "").strip()
⋮----
def _default_http_get(url: str, dest: Path) -> None
⋮----
request = urllib.request.Request(
⋮----
def init_approved(root: Path | None = None) -> dict[str, Any]
⋮----
"""Create the three approved-media folders (idempotent)."""
base = Path(root).expanduser() if root else _approved_root()
created: list[str] = []
⋮----
folder = base / kind
⋮----
readme = folder / "LEIA-ME.txt"
⋮----
"""Download the matte weights explicitly (atomic, validated)."""
dest = matte_cache_path()
expected_sha = os.environ.get(
⋮----
temporary = dest.with_name(
getter = http_get_fn or _default_http_get
⋮----
size = temporary.stat().st_size if temporary.is_file() else 0
⋮----
digest = hashlib.sha256(
⋮----
def assets_status(root: Path | None = None) -> dict[str, Any]
⋮----
"""Report approved-media counts and matte cache state."""
⋮----
counts: dict[str, int] = {}
⋮----
matte = matte_cache_path()
⋮----
def _default_open_dir(path: Path) -> None
⋮----
"""Open a folder in the OS file manager (best-effort)."""
⋮----
os.startfile(path)  # noqa: S606 - opt-in local folder open
⋮----
parser = argparse.ArgumentParser(prog="fetch_assets")
⋮----
args = parser.parse_args(argv)
root = (
explicit = bool(
should_open = (
⋮----
payload = init_approved(root)
⋮----
payload = fetch_matte(force=bool(args.force))
⋮----
payload = assets_status(root)
⋮----
# No flags: create the three approved roots, show status.
init_payload = init_approved(root)
⋮----
target = (
````

## File: vf-broll/src/vf_broll/motion.py
````python
"""Deterministic Ken Burns keyframes for the MLT qtblend filter."""
⋮----
"""Return qtblend ``rect`` keyframes covering the whole canvas."""
⋮----
scaled_width = int(round(canvas_width * zoom_factor))
scaled_height = int(round(canvas_height * zoom_factor))
dx = scaled_width - canvas_width
dy = scaled_height - canvas_height
end_offset = max(1, duration_frames - 1)
center_x = -dx // 2
center_y = -dy // 2
⋮----
tilt_scale = max(float(zoom_factor), 1.12)
tilt_w = int(round(canvas_width * tilt_scale))
tilt_h = int(round(canvas_height * tilt_scale))
tilt_dx = tilt_w - canvas_width
tilt_dy = tilt_h - canvas_height
tilt_x = -tilt_dx // 2
⋮----
start_scale = 1.04
end_scale = min(float(zoom_factor) + 0.04, 1.18)
start_w = int(round(canvas_width * start_scale))
start_h = int(round(canvas_height * start_scale))
end_w = int(round(canvas_width * end_scale))
end_h = int(round(canvas_height * end_scale))
⋮----
safe_fps = max(1, int(fps))
frame_enter = min(
⋮----
start = keyframe(
⋮----
entered = keyframe(
frames = [start, entered]
````

## File: vf-core/src/vf_core/fonts.py
````python
"""Isolated OS font discovery and copying."""
⋮----
_DEFAULT_FONT_NAMES = (
⋮----
def _font_dirs() -> list[Path]
⋮----
home = Path.home()
⋮----
roots = [
⋮----
@lru_cache(maxsize=1)
def _discover_font_files() -> dict[str, Path]
⋮----
"""Map casefolded .ttf filenames to paths (scanned once)."""
available: dict[str, Path] = {}
⋮----
stack = [root]
⋮----
current = stack.pop()
⋮----
entries = sorted(
⋮----
target_dir = Path(work_dir) / "fonts"
⋮----
available = _discover_font_files()
copied = 0
seen: set[str] = set()
⋮----
key = name.casefold()
⋮----
source = available.get(key)
⋮----
destination = target_dir / source.name
````

## File: vf-core/src/vf_core/nvenc.py
````python
"""NVENC capability probing and encoder argument builders."""
⋮----
@dataclass(frozen=True)
class NvencProbe
⋮----
available: bool
encoder: str
aq: bool
reason: str
⋮----
def _short_reason(error: BaseException, limit: int = 300) -> str
⋮----
text = " ".join(str(error).split())
⋮----
@lru_cache(maxsize=1)
def probe_nvenc() -> NvencProbe
⋮----
ffmpeg = find_ffmpeg()
base = [
⋮----
effective_cq = (
args = [
⋮----
crf = (
````

## File: vf-core/tests/test_fetch_assets.py
````python
"""Opt-in asset fetcher: approved folders + matte weights."""
⋮----
_REPO_ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
⋮----
fetch_assets = importlib.util.module_from_spec(_SPEC)
⋮----
def test_init_approved_and_status(tmp_path: Path) -> None
⋮----
root = tmp_path / "approved"
payload = fetch_assets.init_approved(root)
⋮----
status = fetch_assets.assets_status(root)
⋮----
home = tmp_path / "u2net"
⋮----
def fake_get(url: str, dest: Path) -> None
⋮----
payload = fetch_assets.fetch_matte(http_get_fn=fake_get)
⋮----
cached = home / fetch_assets.MATTE_FILENAME
⋮----
again = fetch_assets.fetch_matte(http_get_fn=fake_get)
⋮----
home = tmp_path / "u2net_small"
⋮----
def fake_get(_url: str, dest: Path) -> None
⋮----
status = fetch_assets.assets_status(tmp_path / "approved")
⋮----
calls: list[Path] = []
rc = fetch_assets.main(
⋮----
open_fn = lambda path: calls.append(path)  # noqa: E731
````

## File: vf-cut/tests/test_phase5_setup_local.py
````python
SOURCE_AGENTS = Path(__file__).resolve().parents[1] / "AGENTS.md"
⋮----
target = tmp_path / "projeto com espaços"
⋮----
summary = setup_local.run(target, create=True, self_check=False)
⋮----
config_path = target / "opencode.json"
raw = config_path.read_bytes()
⋮----
config = json.loads(raw.decode("utf-8"))
⋮----
vf_cut = config["mcp"]["vf-cut"]
⋮----
target = tmp_path / "projeto"
⋮----
config = json.loads(config_path.read_text(encoding="utf-8"))
⋮----
repo = tmp_path / "repo"
⋮----
config = json.loads(
⋮----
def test_preserve_bom_other_mcp_and_existing_agents(tmp_path: Path) -> None
⋮----
original = {
original_bytes = b"\xef\xbb\xbf" + json.dumps(
⋮----
summary = setup_local.run(target, self_check=False)
⋮----
updated = json.loads((target / "opencode.json").read_text(encoding="utf-8"))
⋮----
guide = target / "VF_CUT_GUIDE.md"
⋮----
def test_missing_target_requires_create(tmp_path: Path) -> None
⋮----
target = tmp_path / "nao-existe"
⋮----
def test_refuses_global_config_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None
⋮----
home = tmp_path / "home"
⋮----
global_dir = home / ".config" / "opencode"
⋮----
sentinel = global_dir / "sentinel.txt"
⋮----
before = sorted(path.name for path in global_dir.iterdir())
⋮----
after = sorted(path.name for path in global_dir.iterdir())
⋮----
def test_invalid_existing_json_fails_closed(tmp_path: Path) -> None
⋮----
def test_module_cli_registers_local_workspace(tmp_path: Path) -> None
⋮----
target = tmp_path / "cli"
completed = subprocess.run(
payload = json.loads(completed.stdout)
⋮----
def test_unified_installer_bat_contains_required_steps() -> None
⋮----
bat = (
lowered = bat.lower()
````

## File: vf-cut/tests/test_v40_clean_gate_and_verify.py
````python
def _words(text: str, start: float = 0.0) -> list[models.Word]
⋮----
words = _words(text, start)
⋮----
def _media(duration: float = 4.0) -> models.MediaInfo
⋮----
def test_internal_restart_ignores_stopword_only_and_contrast() -> None
⋮----
stopword_only = (
contrast = "Um agente não, um agente ele trabalha"
⋮----
def test_terminal_single_word_echo_blocks() -> None
⋮----
residuals = _gate(
⋮----
def test_terminal_two_token_phrase_echo_is_allowed() -> None
⋮----
def test_terminal_two_word_echo_still_blocks() -> None
⋮----
left = _clip(
right = _clip(
⋮----
residuals = _gate([left, right])
⋮----
def test_phonetic_stumble_still_trims_left_not_right() -> None
⋮----
left = _clip(40, "Pode esquecer o nome tecto.")
right = _clip(41, "Técnico, tá? Esses testes", start=3.0)
rms = np.full(400, -60.0, dtype=np.float64)
⋮----
residuals = _gate([left, right], rms_db_10ms=rms)
echo = next(
⋮----
def test_start_protected_boundary_keeps_attack_cushion() -> None
⋮----
dropped = models.Word(
kept = models.Word(
clip = models.AtomicClip(
rms = np.full(120, -20.0, dtype=np.float64)
hf = np.full(120, -75.0, dtype=np.float64)
⋮----
candidate = planner._start_protected_boundary(
⋮----
def test_forced_fade_is_six_ms_on_tight() -> None
⋮----
clip = _clip(1, "um dois tres", start=1.0)
plan = planner.build_plan(
⋮----
def test_containment_catches_c85_c86() -> None
⋮----
def test_confirm_drop_threshold_is_five_words() -> None
⋮----
cta = _clip(
warnings = planner._destructive_drop_warnings(
⋮----
def test_confirm_drop_sponsor_is_released() -> None
⋮----
sponsor = _clip(
⋮----
work = root / "work"
⋮----
media = _media(duration_sec)
⋮----
payload = {"clips": [clip.model_dump(mode="json") for clip in clips]}
⋮----
clip = _clip(1, "um dois tres", start=0.2)
work = _write_work(tmp_path, [clip])
⋮----
plan = planner.build_cut_plan(
⋮----
response = mcp_server._plan_impl(
⋮----
def _heard(text: str, start: float = 0.0) -> list[dict[str, object]]
⋮----
def _mapping(clip_id: int, duration: float) -> list[dict[str, object]]
⋮----
def test_heard_repetitions_accepts_four_words_with_one_content() -> None
⋮----
heard = [
⋮----
repetitions = verify._heard_repetitions(
⋮----
def test_heard_repetitions_ignores_generic_three_gram() -> None
⋮----
def test_heard_repetitions_flags_autocorrection_c63() -> None
⋮----
heard = _heard(
⋮----
item = next(
⋮----
def test_heard_repetitions_ignores_ia_acronym_verb_pair() -> None
⋮----
acronym_verb = verify._heard_repetitions(
⋮----
repeated_verb = verify._heard_repetitions(
⋮----
def test_heard_repetitions_ignores_grammatical_autocorrection_c107() -> None
⋮----
def test_heard_repetitions_keeps_real_content_word_autocorrection() -> None
⋮----
def test_autocorrection_cannot_be_confirmed() -> None
⋮----
item = {
plan = SimpleNamespace(
⋮----
pending = mcp_server._unconfirmed_verify_repetitions(plan)
⋮----
def test_genuine_anaphora_can_be_confirmed() -> None
⋮----
def test_junction_text_detects_c4_c5_echo() -> None
⋮----
items = verify._junction_text_repetitions(
⋮----
def test_junction_text_detects_c85_c86_retake() -> None
⋮----
def test_health_impl_exposes_aligner() -> None
⋮----
payload = mcp_server._health_impl()
⋮----
def test_heard_repetitions_ignores_broken_decimal_versions() -> None
⋮----
heard = _heard("DeepSWE 1 .1", 0.0)
⋮----
repeated = verify._heard_repetitions(
⋮----
def test_short_boundary_echo_ignores_question_phonetic_false_positive() -> None
⋮----
left = _clip(117, "Começo?")
right = _clip(118, "Como funciona isso", start=2.0)
````

## File: vf-cut/tests/test_v44_concurrency_and_verify_safety.py
````python
tokens = text.split()
step = (end_sec - start_sec) / max(1, len(tokens))
words = [
⋮----
def _media(tmp_path: Path, duration: float = 4.0) -> models.MediaInfo
⋮----
source = tmp_path / "source.mp4"
⋮----
def _clips() -> list[models.AtomicClip]
⋮----
def _write_wav(path: Path) -> None
⋮----
samples = (
⋮----
payload = {
⋮----
def _write_plan(work: Path, plan: models.CutPlan) -> None
⋮----
info = _media(tmp_path)
clips = _clips()
plan = planner.build_plan(
⋮----
work = tmp_path / "work"
⋮----
def _patch_aligner(monkeypatch, clips: list[models.AtomicClip]) -> None
⋮----
def _patch_verify(monkeypatch, clips: list[models.AtomicClip]) -> None
⋮----
def _plan_for_source(source: Path) -> models.CutPlan
⋮----
info = media.probe_media(source)
clip = _word_clip(1, "teste de exportacao", 0.1, info.duration_sec - 0.1)
⋮----
source_a = make_mp4("a.mp4", seconds=1.0)
source_b = make_mp4("b.mp4", seconds=1.6)
shared_out = tmp_path / "shared_out"
plans: list[models.CutPlan] = []
works: list[Path] = []
⋮----
plan = _plan_for_source(source)
work = tmp_path / f"work_{source.stem}"
⋮----
def export(work: Path) -> dict[str, object]
⋮----
results = list(executor.map(export, works))
⋮----
output_paths = [
⋮----
Path(result["outputs"][0]["path"])  # type: ignore[index]
⋮----
source = make_mp4("same.mp4", seconds=1.2)
⋮----
work = tmp_path / "render_work"
⋮----
out_dirs = [tmp_path / "one", tmp_path / "two"]
⋮----
def export_one(output_dir: Path) -> dict[str, object]
⋮----
results = list(executor.map(export_one, out_dirs))
⋮----
rendered = [
⋮----
Path(str(result["outputs"][0]["path"]))  # type: ignore[index]
⋮----
info = media.probe_media(path)
⋮----
plan = planner.build_cut_plan(work, verify_audio=True)
⋮----
plan = planner.build_cut_plan(
````

## File: .env.example
````
# Chaves de API gratuitas dos provedores do VF Studio.
# Copie para .env na raiz do workspace (ou da pasta do projeto) e preencha.
# Nunca commite valores reais; o loader ignora comentários e aspas externas.
# Guia completo: docs/APIS_E_CHAVES.md — assistente: configurar_apis.bat

# Pixabay — fotos e vídeos B-roll (100 req/min grátis)
# Obter: https://pixabay.com/api/docs/
PIXABAY_API_KEY=

# Coverr — vídeos B-roll e música instrumental (50 req/h grátis)
# Obter: https://coverr.co/developers
COVERR_API_KEY=

# Unsplash — fotos B-roll com download_location tracking (50 req/h Demo)
# Obter: https://unsplash.com/developers
UNSPLASH_ACCESS_KEY=

# Pexels — fotos e vídeos (emissão de novas chaves pode estar pausada;
# útil se você já possuir uma chave)
# Obter: https://www.pexels.com/api/
PEXELS_API_KEY=

# Freesound — SFX e música CC0/CC-BY
# Obter: https://freesound.org/apiv2/apply/
FREESOUND_API_KEY=

# Jamendo — música instrumental de fundo (client_id do app)
# Obter: https://devportal.jamendo.com/
JAMENDO_CLIENT_ID=
````

## File: MIGRATION.md
````markdown
# Migração vf-cut → vf-studio

## Origem

| Item | Valor |
| --- | --- |
| Repositório de origem | [`ticosanjr/vf-cut`](https://github.com/ticosanjr/vf-cut) |
| Commit | [`f02a7e0`](https://github.com/ticosanjr/vf-cut/commit/f02a7e0) |
| Mensagem | `docs: clarify v4.4.1 core extraction layout` |
| Data do commit | 2026-12-08 22:40:47 +0100 |
| Tag de origem | `v4.4.1` |
| Versões | vf-cut **4.4.1** + vf-core **1.0.0** |

## Estratégia

- Repositório Git novo, branch `main`, com **um único commit inicial**.
- Snapshot dos diretórios `vf-core/` e `vf-cut/` no estado de `f02a7e0`,
  sem histórico, tags ou releases anteriores.
- Release inicial do `vf-studio` como `v1.0.0`, reutilizando as notas,
  checksums e assets já validados do vf-cut v4.4.1.
- Nenhuma tag ou release antiga do `vf-cut` (`v1.0.0`…`v4.4.0`) foi
  transportada.

## O que veio

- `vf-core/` completo (código, testes, instaladores, `pyproject.toml`,
  `uv.lock` e README).
- `vf-cut/` completo (código, testes, instaladores, `AGENTS.md`,
  `pyproject.toml`, `uv.lock` e README).
- `.gitignore` do workspace.
- `releases/` com apenas o release atual: notas, `SHA256SUMS-v4.4.1.txt` e
  os seis assets (wheels, source distributions e zips Windows).

## O que não veio

- Histórico Git, tags e releases antigos do `vf-cut`.
- `repomix-vf-cut-*.md` das versões anteriores.
- Artefatos locais ignorados: `.venv/`, `dist/`, `__pycache__/`,
  `.pytest_cache/`, `.ruff_cache/` e saídas de runtime.

## Mapa de versões

| vf-studio | vf-cut | vf-core |
| --- | --- | --- |
| `v1.0.0` | `4.4.1` | `1.0.0` |

Os pacotes mantêm seus próprios nomes e versões (`vf_cut` 4.4.1 e
`vf_core` 1.0.0); `v1.0.0` identifica o snapshot do workspace.

## Verificação

- A árvore de `vf-core/` e `vf-cut/` é idêntica ao commit `f02a7e0` do
  `vf-cut`, desconsiderando artefatos ignorados.
- Os checksums dos assets foram validados com
  `sha256sum -c SHA256SUMS-v4.4.1.txt` antes da publicação.

## Pós-migração

- `releases/repomix-vf-studio-v1.0.0.md` — pacote de contexto Repomix do
  workspace completo (README, MIGRATION, vf-core e vf-cut), gerado após a
  criação do repositório.
````

## File: channels/aula_limpa.json
````json
{
  "name": "aula_limpa",
  "description": "Aula Limpa — aulas diretas só com voz, sem distração visual",
  "theme": "bernardes_ai",
  "caption_preset": "editorial_gold",
  "caption_size": "media",
  "caption_position": "bottom",
  "caption_mode": "smart",
  "voice_polish": "broadcast",
  "ducking_mode": "tight_adaptive",
  "music_min_duration_sec": 60.0,
  "broll_min_duration_sec": 2.5,
  "broll_max_duration_sec": 5.5,
  "speaker_x_hint": null,
  "local_music_dir": "",
  "local_sfx_dir": "",
  "local_broll_dir": "",
  "default_glossary": [
    "IA",
    "OpenAI",
    "Anthropic",
    "Claude",
    "ChatGPT",
    "Gemini",
    "DeepSeek",
    "n8n",
    "MCP",
    "GitHub",
    "API",
    "LLM"
  ],
  "smart_captions_per_min": 1.5,
  "smart_captions_window_sec": 60.0,
  "captions_allow_over_broll": false,
  "camera_fx_enabled": true,
  "camera_fx_mode": "semantic",
  "camera_fx_styles": [],
  "broll_coverage_mode": "off",
  "broll_slots_per_45s": 2,
  "motion_graphics_enabled": true,
  "music_enabled": false,
  "sfx_enabled": false,
  "hide_v1": false
}
````

## File: channels/paula_full.json
````json
{
  "name": "paula_full",
  "description": "Paula Full — vídeos completos com B-roll denso, música e legendas frequentes",
  "theme": "canal_principal",
  "caption_preset": "opus_punch",
  "caption_size": "media",
  "caption_position": "bottom",
  "caption_mode": "smart",
  "voice_polish": "clean",
  "ducking_mode": "tight_adaptive",
  "music_min_duration_sec": 60.0,
  "broll_min_duration_sec": 4.0,
  "broll_max_duration_sec": 8.0,
  "speaker_x_hint": null,
  "local_music_dir": "",
  "local_sfx_dir": "",
  "local_broll_dir": "",
  "default_glossary": [
    "IA",
    "OpenAI",
    "Anthropic",
    "Claude",
    "ChatGPT",
    "Gemini",
    "DeepSeek",
    "n8n",
    "MCP",
    "GitHub",
    "API",
    "LLM"
  ],
  "smart_captions_per_min": 4.0,
  "smart_captions_window_sec": 60.0,
  "captions_allow_over_broll": true,
  "camera_fx_enabled": true,
  "camera_fx_mode": "hybrid",
  "camera_fx_styles": [
    "zoom_in",
    "zoom_out",
    "drop_in",
    "drop_out",
    "drop_in_slow_zoom_out",
    "slow_zoom_in_drop_out"
  ],
  "broll_coverage_mode": "dense",
  "broll_slots_per_45s": 3,
  "motion_graphics_enabled": false,
  "music_enabled": true,
  "sfx_enabled": true,
  "hide_v1": false
}
````

## File: channels/paula_simples.json
````json
{
  "name": "paula_simples",
  "description": "Paula Simples — vídeos limpos só com voz e legendas contidas",
  "theme": "canal_principal",
  "caption_preset": "opus_punch",
  "caption_size": "media",
  "caption_position": "bottom",
  "caption_mode": "smart",
  "voice_polish": "clean",
  "ducking_mode": "tight_adaptive",
  "music_min_duration_sec": 60.0,
  "broll_min_duration_sec": 2.5,
  "broll_max_duration_sec": 5.5,
  "speaker_x_hint": null,
  "local_music_dir": "",
  "local_sfx_dir": "",
  "local_broll_dir": "",
  "default_glossary": [
    "IA",
    "OpenAI",
    "Anthropic",
    "Claude",
    "ChatGPT",
    "Gemini",
    "DeepSeek",
    "n8n",
    "MCP",
    "GitHub",
    "API",
    "LLM"
  ],
  "smart_captions_per_min": 2.5,
  "smart_captions_window_sec": 60.0,
  "captions_allow_over_broll": false,
  "camera_fx_enabled": true,
  "camera_fx_mode": "hybrid",
  "camera_fx_styles": [
    "zoom_in",
    "zoom_out",
    "drop_in",
    "drop_out",
    "drop_in_slow_zoom_out",
    "slow_zoom_in_drop_out"
  ],
  "broll_coverage_mode": "off",
  "broll_slots_per_45s": 2,
  "motion_graphics_enabled": false,
  "music_enabled": false,
  "sfx_enabled": false,
  "hide_v1": false
}
````

## File: channels/tech_demo.json
````json
{
  "name": "tech_demo",
  "description": "Tech Demo — demonstrações técnicas com gráficos de tela",
  "theme": "bernardes_ai",
  "caption_preset": "editorial_gold",
  "caption_size": "media",
  "caption_position": "bottom",
  "caption_mode": "smart",
  "voice_polish": "broadcast",
  "ducking_mode": "tight_adaptive",
  "music_min_duration_sec": 60.0,
  "broll_min_duration_sec": 2.5,
  "broll_max_duration_sec": 5.5,
  "speaker_x_hint": null,
  "local_music_dir": "",
  "local_sfx_dir": "",
  "local_broll_dir": "",
  "default_glossary": [
    "IA",
    "OpenAI",
    "Anthropic",
    "Claude",
    "ChatGPT",
    "Gemini",
    "DeepSeek",
    "n8n",
    "MCP",
    "GitHub",
    "API",
    "LLM"
  ],
  "smart_captions_per_min": 2.5,
  "smart_captions_window_sec": 60.0,
  "captions_allow_over_broll": false,
  "camera_fx_enabled": true,
  "camera_fx_mode": "semantic",
  "camera_fx_styles": [],
  "broll_coverage_mode": "sparse",
  "broll_slots_per_45s": 2,
  "motion_graphics_enabled": true,
  "music_enabled": true,
  "sfx_enabled": true,
  "hide_v1": false
}
````

## File: docs/MIDIA_APROVADA.md
````markdown
# Mídia aprovada local (`~/.vf-studio/approved/`)

Bibliotecas locais curadas pelo editor: mídia já revisada que os
`vf-broll` e `vf-audio` preferem (ou usam exclusivamente) em vez de
baixar da internet a cada projeto.

## Estrutura e resolução

```text
~/.vf-studio/approved/
├── sfx/      # efeitos curtos (.wav/.mp3/.ogg/.flac/.m4a/.opus)
├── music/    # trilhas (.wav/.mp3/.ogg/.flac/.m4a/.opus)
└── broll/    # vídeos (.mp4/.mkv/.webm/.mov) e imagens (.png/.jpg/.jpeg/.webp)
```

A pasta de cada kind é resolvida nesta precedência
(`vf_core.approved_media.resolve_approved_dir`):

1. `approved_dir` explícito (parâmetro das buscas/MCPs);
2. `$VF_STUDIO_APPROVED_DIR/<kind>` (variável de ambiente);
3. `<pasta do projeto>/approved/<kind>` (se existir);
4. `~/.vf-studio/approved/<kind>` (default persistente por usuário).

No `vf-broll`, o perfil do canal pode apontar uma pasta própria via
`ChannelProfile.local_broll_dir` (alta precedência sobre o default).

A listagem é determinística (ordenada) e ignora arquivos ocultos,
restos `.tmp` e arquivos de 0 byte.

## `source_mode` e regras default

Toda busca aceita `source_mode`:

- `"auto"` (default): usa os aprovados e só vai à rede quando
  necessário — com regras diferentes por pacote (abaixo);
- `"approved_only"`: somente a pasta local, zero HTTP (pasta vazia
  devolve `[]` + warning `approved_*_dir_empty`);
- `"online_only"`: ignora a pasta local por completo.

### `vf-audio` (SFX e música) — estrito

Pasta de aprovados **não-vazia ⇒ somente aprovados** (zero HTTP,
inclusive sem leitura do cache de busca online), ranqueados por
match de nome/subpasta com a query, `provider="approved"`,
`license="local_curated"`. Vazia ⇒ busca online normal. SFX online
de 3,5–12 s entram como candidatos adiados (`needs_peak_trim`): só
são baixados se faltarem candidatos curtos e são cortados na janela
do pico ao aplicar.

### `vf-broll` — aprovados primeiro, completa online

Todos os aprovados da pasta entram como candidatos (completando o
lote); no modo `auto`, o que faltar para atingir o `limit` é
completado online. Cada candidato carrega `provider`/`query` que
sobrevivem até os guias Kdenlive (`B-roll [provider] "query"`).

## Operação

- Coloque arquivos já revisados nas pastas acima (subpastas são
  bem-vindas e contam no match por nome).
- Nada é baixado implicitamente para essas pastas: downloads novos
  continuam indo para os pools compartilhados de cada pacote.
- Estruture as pastas e baixe o modelo do matte (opt-in, nunca
  automático) com `baixar_assets.bat` na raiz do bundle ou
  `uv run --project vf-core python tools/fetch_assets.py`:
  `--init-approved` cria as três pastas com `LEIA-ME.txt`,
  `--status` mostra contagens + cache do `u2net_human_seg.onnx` e
  `--fetch-matte` baixa o modelo explicitamente. Sem argumentos,
  o `baixar_assets.bat` cria as pastas e já abre a pasta de
  aprovados no Explorer (`--no-open` suprime a abertura).
````

## File: vf-audio/src/vf_audio/setup_local.py
````python
"""Register vf-audio in a local OpenCode workspace, never globally."""
⋮----
__all__ = [
⋮----
_SERVER_NAME = "vf-audio"
_GUIDE_FILENAME = "VF_AUDIO_GUIDE.md"
⋮----
def _global_config_dirs() -> list[Path]
⋮----
def _project_root() -> Path | None
⋮----
def _mcp_command() -> list[str]
⋮----
def _guide_source() -> Path
⋮----
"""Register the vf-audio MCP server in ``target_dir/opencode.json``."""
⋮----
def main(argv: list[str] | None = None) -> int
````

## File: vf-broll/src/vf_broll/setup_local.py
````python
"""Register vf-broll in a local OpenCode workspace, never globally."""
⋮----
__all__ = [
⋮----
_SERVER_NAME = "vf-broll"
_GUIDE_FILENAME = "VF_BROLL_GUIDE.md"
⋮----
def _global_config_dirs() -> list[Path]
⋮----
def _project_root() -> Path | None
⋮----
def _mcp_command() -> list[str]
⋮----
def _guide_source() -> Path
⋮----
"""Register the vf-broll MCP server in ``target_dir/opencode.json``."""
⋮----
def main(argv: list[str] | None = None) -> int
````

## File: vf-captions/src/vf_captions/setup_local.py
````python
"""Register vf-captions in a local OpenCode workspace, never globally."""
⋮----
__all__ = [
⋮----
_SERVER_NAME = "vf-captions"
_GUIDE_FILENAME = "VF_CAPTIONS_GUIDE.md"
⋮----
def _global_config_dirs() -> list[Path]
⋮----
def _project_root() -> Path | None
⋮----
def _mcp_command() -> list[str]
⋮----
def _guide_source() -> Path
⋮----
"""Register the vf-captions MCP server in ``target_dir/opencode.json``."""
⋮----
def main(argv: list[str] | None = None) -> int
````

## File: vf-captions/tests/test_captions_v11_e2e_melt.py
````python
WIDTH = 640
HEIGHT = 360
FPS = 30
⋮----
def _make_video(path: Path, *, seconds: float) -> Path
⋮----
ffmpeg = find_ffmpeg()
⋮----
share = duration / len(words)
edited_words = [
⋮----
frames = int(round(transcript.edited_duration_sec * FPS))
profile = KdenliveProfile(
asset = KdenliveAsset(
clips = [
base = BaseTimeline(
base_path = tmp_path / "base_timeline.json"
⋮----
transcript_path = tmp_path / "edited_transcript.json"
⋮----
job = JobState(
job_path = tmp_path / "job_state.json"
⋮----
raw = tmp_path / f"frame-{seconds:.2f}.rgb"
⋮----
data = np.frombuffer(raw.read_bytes(), dtype=np.uint8)
⋮----
diff = np.abs(
⋮----
def _dialogue_rows(ass_text: str) -> list[list[str]]
⋮----
def _ass_seconds(value: str) -> float
⋮----
def _render(project: Path, output: Path) -> Path
⋮----
video = _make_video(tmp_path / "last_word.mp4", seconds=3.0)
sentence = _sentence(
sentence = sentence.model_copy(
⋮----
transcript = _transcript(
job_path = _job(tmp_path, video, transcript)
output = tmp_path / "out"
result = generate_captions_project(
ass_text = Path(result.ass_path).read_text(encoding="utf-8")
rows = _dialogue_rows(ass_text)
⋮----
last_end = _ass_seconds(rows[-1][2])
⋮----
baseline = compile_envelope_kdenlive(
baseline_mp4 = _render(baseline, tmp_path / "baseline.mp4")
captions_mp4 = _render(
baseline_end = _extract_rgb(
captions_end = _extract_rgb(
⋮----
video = _make_video(tmp_path / "modes.mp4", seconds=40.0)
starts = (0.0, 8.0, 16.0, 24.0, 32.0)
sentences = [
transcript = _transcript(video, sentences, duration=40.0)
⋮----
first = generate_captions_project(
⋮----
smart = generate_captions_project(
⋮----
smart_ass = Path(smart.ass_path).read_text(encoding="utf-8")
⋮----
first_mp4 = _render(
smart_mp4 = _render(
⋮----
def changed(rendered: Path, seconds: float) -> float
⋮----
# 17.5 is a chunk boundary: \\fad(50,30) makes the exact first
# frame transparent, so sample inside the event instead.
````

## File: vf-core/src/vf_core/audio.py
````python
"""Loudness measurement, two-pass normalization and WAV reading."""
⋮----
def _extract_last_json(text: str) -> dict[str, object]
⋮----
start = text.rfind("{")
end = text.rfind("}")
⋮----
payload = json.loads(text[start : end + 1])
⋮----
def _pre_filter_prefix(pre_filter: str) -> str
⋮----
cleaned = str(pre_filter or "").strip()
⋮----
ffmpeg = find_ffmpeg()
completed = run_ffmpeg_safe(
⋮----
def measure_loudness(path: Path) -> tuple[float, float]
⋮----
payload = _measure_payload(
⋮----
source = Path(source_path)
output = Path(output_path)
⋮----
first = _measure_payload(
required = {
missing = required.difference(first)
⋮----
temporary = output.with_name(
cleaned: list[Path] = [temporary]
⋮----
graph = (
⋮----
applied_gain = 0.0
correction = target_lufs - measured
⋮----
corrected = output.with_name(
⋮----
temporary = corrected
applied_gain = correction
⋮----
channels = handle.getnchannels()
sample_width = handle.getsampwidth()
frame_rate = handle.getframerate()
raw = handle.readframes(handle.getnframes())
⋮----
values = np.frombuffer(raw, dtype="<i2").astype(np.float32)
⋮----
usable = len(raw) - (len(raw) % 3)
octets = np.frombuffer(
values = (
values = np.where(
⋮----
values = np.frombuffer(raw, dtype="<i4").astype(np.float32)
⋮----
values = values.reshape(-1, channels).mean(axis=1)
````

## File: vf-core/src/vf_core/setup_local.py
````python
"""Prepare a local vf-core workspace without touching global config."""
⋮----
class SetupError(RuntimeError)
⋮----
"""Raised when the local vf-core workspace cannot be prepared."""
⋮----
def _global_config_dir() -> Path
⋮----
def _guide_text() -> str
⋮----
def _default_global_config_dirs() -> list[Path]
⋮----
roots = [(Path.home() / ".config" / "opencode").resolve()]
appdata = os.environ.get("APPDATA")
⋮----
def default_global_config_dirs() -> list[Path]
⋮----
"""Global OpenCode config dirs that must never be written to."""
⋮----
"""Walk up from ``module_file`` to the dir owning ``package_name``.

    Matches the first ancestor (closest first) whose
    ``pyproject.toml`` declares ``name = "<package_name>"``.
    """
name_re = re.compile(
⋮----
pyproject = parent / "pyproject.toml"
⋮----
text = pyproject.read_text(encoding="utf-8")
⋮----
"""Build the MCP launch command (uv project or module fallback).

    ``entry_point`` is the console script (e.g. ``vf-motion-mcp``);
    the fallback derives the ``<pkg>.mcp_server`` module from it.
    """
⋮----
command = ["uv", "run", "--project", str(project_root)]
⋮----
entry = str(entry_point)
⋮----
module = entry
⋮----
base = entry[: -len("-mcp")] if entry.endswith("-mcp") else entry
module = base.replace("-", "_") + ".mcp_server"
⋮----
def find_package_guide(module_file: str | Path) -> Path
⋮----
"""Locate a package ``AGENTS.md`` guide from its module file."""
start = Path(module_file).expanduser().resolve()
⋮----
repository_guide = start.parents[2] / "AGENTS.md"
⋮----
packaged_guide = start.parent / "AGENTS.md"
⋮----
def _read_mcp_config(path: Path) -> tuple[dict[str, Any], bool]
⋮----
"""Read opencode.json preserving whether a UTF-8 BOM was present."""
⋮----
raw = path.read_bytes()
⋮----
had_bom = raw.startswith(codecs.BOM_UTF8)
⋮----
payload = json.loads(raw.decode("utf-8-sig"))
⋮----
"""Register one MCP server in a local OpenCode workspace (DRY core).

    Mirrors the per-package ``setup_local.run`` contract: refuses
    global config dirs, backs up ``opencode.json`` before writing,
    preserves other servers/environment, injects UTF-8 env vars,
    preserves BOM when present, and never overwrites an existing
    ``AGENTS.md`` (writes the package guide instead).
    """
target = Path(target_dir).expanduser().resolve()
global_dirs = (
⋮----
resolved_global = Path(global_dir).resolve()
⋮----
config_path = target / "opencode.json"
backup_path = target / "opencode.json.bak"
warnings: list[str] = []
backup: str | None = None
had_bom = False
⋮----
mcp_config = payload.get("mcp")
⋮----
mcp_config = {}
⋮----
backup = str(backup_path.resolve())
⋮----
payload = {"$schema": "https://opencode.ai/config.json", "mcp": {}}
mcp_config = payload["mcp"]
⋮----
existing = mcp_config.get(server_name)
entry: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
environment = entry.get("environment")
environment = dict(environment) if isinstance(environment, dict) else {}
⋮----
guide_source = guide_source_fn()
upper_name = server_name.replace("-", "_").upper()
short_name = (
guide_name = guide_filename or f"VF_{short_name}_GUIDE.md"
agents_path = target / "AGENTS.md"
guide_path = target / guide_name
agents_created: str | None = None
guide_created: str | None = None
⋮----
agents_created = str(agents_path.resolve())
⋮----
guide_created = str(guide_path.resolve())
⋮----
check = (
guide_key = f"{server_name.replace('-', '_')}_guide"
⋮----
"""Shared argparse CLI for per-package setup_local wrappers."""
parser = argparse.ArgumentParser(prog=prog)
⋮----
args = parser.parse_args(argv)
display = prog.removesuffix("-setup-local")
⋮----
summary = register_fn(
except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
⋮----
def run(target_dir: str | Path, *, create: bool = False) -> dict[str, Any]
⋮----
global_dir = _global_config_dir()
⋮----
work_dir = target / "work"
output_dir = target / "output"
⋮----
config_path = target / "vf_core.json"
payload = {
⋮----
guide_path = target / "VF_CORE_GUIDE.md"
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-core-setup-local")
⋮----
summary = run(args.target_dir, create=args.create)
````

## File: vf-core/src/vf_core/timeline_occupancy.py
````python
"""Single source of truth for occupied timeline windows."""
⋮----
OccupancyTrack = Literal[
⋮----
class OccupancyInterval(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
track: OccupancyTrack
start_sec: float = Field(ge=0.0)
end_sec: float = Field(ge=0.0)
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> OccupancyInterval
⋮----
def _band_for_z(z_hint: int) -> OccupancyTrack
⋮----
"""Merge overlapping/touching ``(start, end)`` windows, sorted."""
ordered = sorted(
merged: list[tuple[float, float]] = []
⋮----
"""Return the parts of ``windows`` not covered by ``blockers``."""
blocking = merge_windows(blockers)
remaining: list[tuple[float, float]] = []
⋮----
segments = [(float(start), float(end))]
⋮----
pieces: list[tuple[float, float]] = []
⋮----
segments = pieces
⋮----
class TimelineOccupancy(BaseModel)
⋮----
"""Occupied windows per logical track, built from a job state."""
⋮----
windows: list[OccupancyInterval] = Field(default_factory=list)
⋮----
wanted = set(tracks) if tracks else None
⋮----
free = subtract_windows(
⋮----
def _job_path_for_job(job: JobState) -> Path
⋮----
root = Path(job.project_dir).expanduser()
⋮----
state_dir = root / "_dados" / "state"
⋮----
candidates = sorted(state_dir.glob("*_job_state.json"))
⋮----
path = Path(raw).expanduser()
⋮----
bases = [project_dir, job_path.parent] if project_dir else [
candidates = [base / path for base in bases if base is not None]
⋮----
"""Build occupancy from a job's manifests and scene map.

    Accepts a ``JobState`` instance or a path to its JSON file.
    Missing manifests/scene map simply contribute no windows.
    """
⋮----
job = source
job_path = _job_path_for_job(job)
⋮----
job_path = Path(source).expanduser()
job = read_json_model(job_path, JobState)
project_dir = Path(job.project_dir).expanduser()
windows: list[OccupancyInterval] = []
⋮----
manifest_path = _resolve_from_job(
⋮----
manifest = read_json_model(manifest_path, StageManifest)
⋮----
camera_fx = (manifest.meta or {}).get("v1_camera_fx")
⋮----
fx_start = float(item.get("start_sec") or 0.0)
fx_end = float(item.get("end_sec") or 0.0)
⋮----
scene_path = _resolve_from_job(
⋮----
payload = json.loads(
⋮----
payload = None
````

## File: vf-cut/src/vf_cut/aligner.py
````python
"""On-demand phonetic CTC alignment for trimmed clips."""
⋮----
ALIGNER_SAMPLE_RATE = 16000
ALIGNER_PAD_SEC = 0.15
ALIGNER_CACHE_VERSION = "4.2"
ALIGNER_MODELS: dict[str, str] = {
⋮----
_ALIGNER_CACHE: dict[tuple[str, str], tuple[Any, Any]] = {}
⋮----
class AlignerError(RuntimeError)
⋮----
"""Raised when CTC alignment cannot complete."""
⋮----
_PT_DIGITS = (
_PT_TENS = {
⋮----
def aligner_status() -> dict[str, object]
⋮----
"""Return optional CTC aligner availability without loading a model."""
torch_ok = importlib.util.find_spec("torch") is not None
transformers_ok = (
cuda = False
⋮----
cuda = bool(torch.cuda.is_available())
⋮----
torch_ok = False
⋮----
ok = torch_ok and transformers_ok
result: dict[str, object] = {
⋮----
def unload_aligner_models() -> None
⋮----
"""Drop cached CTC models and release CUDA memory when available."""
⋮----
def _fold_text(text: str) -> str
⋮----
normalized = unicodedata.normalize("NFKD", text.casefold())
⋮----
def _number_to_pt(value: int) -> str
⋮----
prefix = _PT_TENS[tens]
⋮----
def _normalize_word_for_ctc(text: str) -> str
⋮----
"""Keep letters and accents, spelling digits in Portuguese."""
parts: list[str] = []
⋮----
chunk = match.group()
⋮----
candidates = (
seen: set[str] = set()
⋮----
token_id = vocab.get(candidate)
⋮----
token_ids: list[int] = []
word_specs: list[tuple[int, int]] = []
delimiter_raw = vocab.get("|")
delimiter_id = (
⋮----
normalized = _normalize_word_for_ctc(word.text)
word_ids: list[int] = []
⋮----
token_id = _ctc_char_id(character, vocab, blank_id)
⋮----
"""Return one (start, end_exclusive) frame span per CTC token."""
probs = np.asarray(log_probs, dtype=np.float64)
tokens = list(token_ids)
⋮----
states = [blank_id]
⋮----
state_count = len(states)
⋮----
score = np.full((frames, state_count), -np.inf, dtype=np.float64)
back = np.full((frames, state_count), -1, dtype=np.int16)
⋮----
states_arr = np.asarray(states, dtype=np.int64)
state_indices = np.arange(state_count, dtype=np.int64)
skip_mask = np.zeros(state_count, dtype=bool)
⋮----
valid_states = (states_arr >= 0) & (states_arr < vocab_size)
clipped_states = np.clip(states_arr, 0, vocab_size - 1)
⋮----
previous_scores = score[frame - 1]
stay = previous_scores
step1 = np.full(state_count, -np.inf, dtype=np.float64)
⋮----
step2 = np.full(state_count, -np.inf, dtype=np.float64)
⋮----
candidates = np.stack((stay, step1, step2), axis=0)
best_index = np.argmax(candidates, axis=0)
best = np.take_along_axis(
previous = state_indices - best_index
valid = np.isfinite(best) & valid_states
⋮----
end_candidates = [state_count - 1]
⋮----
end_state = max(
⋮----
path = [0] * frames
⋮----
previous = int(back[frame, path[frame]])
⋮----
path_arr = np.asarray(path, dtype=np.int64)
spans: list[tuple[int, int]] = []
⋮----
token_state = 2 * token_index + 1
token_frames = np.flatnonzero(path_arr == token_state)
⋮----
def _inference_context()
⋮----
def _resolve_device(device: str) -> str
⋮----
def _model_device(model: Any) -> Any
⋮----
parameters = getattr(model, "parameters", None)
⋮----
first = next(iter(parameters()), None)
⋮----
def _move_inputs_to_device(inputs: Any, device: Any) -> Any
⋮----
move = getattr(inputs, "to", None)
⋮----
target = _resolve_device(device)
cached = _ALIGNER_CACHE.get((model_id, target))
⋮----
feature_extractor = Wav2Vec2FeatureExtractor.from_pretrained(model_id)
tokenizer = Wav2Vec2CTCTokenizer.from_pretrained(model_id)
processor = Wav2Vec2Processor(
model = AutoModelForCTC.from_pretrained(model_id)
effective = target
⋮----
model = model.to(target)
⋮----
effective = "cpu"
model = model.to("cpu")
⋮----
actual = _model_device(model)
actual_key = str(actual) if actual is not None else effective
value = (model, processor)
⋮----
sample_16k = slice_start + frame * frame_samples
⋮----
start = max(clip.start_sample, min(start_sample, clip.end_sample - 1))
end = max(start + 1, min(end_sample, clip.end_sample))
⋮----
"""Align clip.words to audio with a wav2vec2 CTC model."""
⋮----
audio = np.asarray(audio_16k, dtype=np.float32)
⋮----
start_16k = max(
end_16k = min(
⋮----
pad = int(round(ALIGNER_PAD_SEC * ALIGNER_SAMPLE_RATE))
slice_start = max(0, start_16k - pad)
slice_end = min(audio.size, end_16k + pad)
segment = audio[slice_start:slice_end]
⋮----
model_id = ALIGNER_MODELS.get(
⋮----
tokenizer = getattr(processor, "tokenizer", None)
⋮----
vocab = tokenizer.get_vocab()
⋮----
blank_id = getattr(tokenizer, "pad_token_id", 0)
⋮----
blank_id = 0
⋮----
inputs = processor(
inputs = _move_inputs_to_device(inputs, _model_device(model))
⋮----
outputs = model(**inputs)
logits = getattr(outputs, "logits", outputs)
⋮----
logits = logits.detach().cpu().float().numpy()
logits = np.asarray(logits, dtype=np.float64)
⋮----
logits = logits[0]
⋮----
log_probs = logits - np.logaddexp.reduce(
⋮----
spans = _viterbi_align_tokens(
⋮----
frame_samples = segment.size / log_probs.shape[0]
aligned: list[Word | None] = [None] * len(clip.words)
⋮----
start_frame = spans[start_token][0]
end_frame = spans[start_token + token_count - 1][1]
⋮----
previous_end = clip.start_sample
⋮----
previous_end = aligned[previous].end_sample
⋮----
next_start = clip.end_sample
⋮----
next_start = aligned[following].start_sample
⋮----
next_start = min(clip.end_sample, previous_end + 1)
midpoint = (previous_end + next_start) // 2
start = max(clip.start_sample, min(previous_end, midpoint))
end = max(start + 1, min(next_start, clip.end_sample))
⋮----
result: list[Word] = []
⋮----
candidate = aligned[word_index]
⋮----
start = max(previous_end, candidate.start_sample)
end = max(start + 1, candidate.end_sample)
⋮----
start = max(clip.start_sample, clip.end_sample - 1)
end = clip.end_sample
⋮----
end = min(clip.end_sample, start + 1)
⋮----
previous_end = end
⋮----
def _cache_key(clip: AtomicClip, model_id: str) -> str
⋮----
digest = hashlib.sha256(
⋮----
def _read_cache(path: Path) -> dict[str, list[dict[str, object]]]
⋮----
payload = json.loads(path.read_text(encoding="utf-8"))
⋮----
entries = payload.get("entries")
⋮----
result: dict[str, list[dict[str, object]]] = {}
⋮----
"""Align only clips that will receive trims; preserve all other clips."""
⋮----
result = [clip.model_copy(deep=True) for clip in clips]
selected = {
# Tokenless clips ("." / "...") can never produce CTC tokens:
# skip only those, keeping every valid clip aligned.
_tokenless = {
⋮----
cache_path = (
entries = _read_cache(cache_path) if cache_path is not None else {}
aligned_ids: list[int] = []
missing: list[int] = []
⋮----
clip = result[index]
key = _cache_key(clip, model_id)
cached = entries.get(key)
⋮----
words = [Word.model_validate(item) for item in cached]
⋮----
words = []
⋮----
available = (
⋮----
def load(dev: str) -> tuple[Any, Any]
⋮----
local_result = [clip.model_copy(deep=True) for clip in result]
local_entries = dict(entries)
local_aligned = list(aligned_ids)
⋮----
def loader(_mid: str, _dev: str) -> tuple[Any, Any]
⋮----
clip = local_result[index]
⋮----
words = align_clip_words(
⋮----
first_error = f"{type(exc).__name__}: {exc}"
⋮----
"""Run one real CTC forward pass to prove the aligner path works."""
status = aligner_status()
⋮----
started = time.perf_counter()
⋮----
audio = np.zeros(
⋮----
model_device = _model_device(model)
inputs = _move_inputs_to_device(inputs, model_device)
⋮----
shape = getattr(logits, "shape", None)
````

## File: vf-cut/src/vf_cut/models.py
````python
"""Pydantic models and exact rational helpers for vf-cut."""
⋮----
SAMPLE_RATE = 48000
⋮----
Aggressiveness = Literal["relaxed", "balanced", "tight"]
CutMode = Literal["hard", "j_cut", "l_cut"]
AsrBackend = Literal["faster_whisper", "crisper_whisper"]
RemovalReason = Literal["silence", "discard", "word", "trim", "retake", "range"]
ClipKind = Literal["speech", "non_speech_audio"]
ClipFlag = Literal[
ReviewFlagKind = Literal[
ResidualKind = Literal[
MIN_SEGMENT_MS = 150
⋮----
def _round_fraction(value: Fraction) -> int
⋮----
"""Round a positive Fraction half up."""
⋮----
"""Convert an integral frame boundary to an integral audio sample boundary."""
⋮----
"""Convert an audio sample boundary back to the nearest frame boundary."""
⋮----
def seconds_to_samples(seconds: float, sample_rate: int = SAMPLE_RATE) -> int
⋮----
"""Convert seconds to the nearest sample boundary."""
⋮----
def samples_to_seconds(sample: int, sample_rate: int = SAMPLE_RATE) -> float
⋮----
"""Convert a sample boundary to seconds."""
⋮----
class AggressivenessProfile(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid", frozen=True)
⋮----
min_silence_ms: int = Field(ge=0)
max_pause_ms: int = Field(ge=0)
pad_before_ms: int = Field(ge=30)
pad_after_ms: int = Field(ge=50)
crossfade_ms: int = Field(ge=0)
⋮----
AGGRESSIVENESS_PROFILES: dict[Aggressiveness, AggressivenessProfile] = {
⋮----
"""Resolve a profile with optional overrides, failing closed on pad floors."""
⋮----
base = AGGRESSIVENESS_PROFILES[aggressiveness]
⋮----
values = base.model_dump()
overrides = {
⋮----
class MediaInfo(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
path: str = Field(min_length=1)
duration_sec: float = Field(gt=0)
width: int = Field(gt=0)
height: int = Field(gt=0)
fps_num: int = Field(gt=0)
fps_den: int = Field(gt=0)
sample_rate: int = Field(default=SAMPLE_RATE, gt=0)
channels: int = Field(default=0, ge=0)
total_frames: int = Field(ge=0)
has_audio: bool = False
bit_rate: int = Field(default=0, ge=0)
audio_duration_samples: int = Field(default=0, ge=0)
audio_nb_frames: int = Field(default=0, ge=0)
video_stream_index: int = Field(default=0, ge=0)
audio_stream_index: int = Field(default=1, ge=0)
video_start_time_sec: float = 0.0
audio_start_time_sec: float = 0.0
applied_gain_db: float = 0.0
⋮----
@property
    def fps(self) -> Fraction
⋮----
@property
    def duration_samples(self) -> int
⋮----
class Word(BaseModel)
⋮----
index: int = Field(ge=0)
text: str
start_sample: int = Field(ge=0)
end_sample: int = Field(gt=0)
probability: float | None = Field(default=None, ge=0.0, le=1.0)
low_confidence: bool = False
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> Word
⋮----
class AtomicClip(BaseModel)
⋮----
clip_id: int = Field(ge=0)
kind: ClipKind = "speech"
⋮----
peak_db: float = -20.0
text: str = ""
flags: list[ClipFlag] = Field(default_factory=list)
words: list[Word] = Field(default_factory=list)
retake_group: int | None = Field(default=None, ge=0)
no_speech_prob: float = Field(default=0.0, ge=0.0, le=1.0)
vad_speech_prob: float = Field(default=1.0, ge=0.0, le=1.0)
protected_left: bool = False
protected_right: bool = False
trimmed_left: bool = False
trimmed_right: bool = False
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> AtomicClip
⋮----
class ReviewFlag(BaseModel)
⋮----
kind: ReviewFlagKind
clip_ids: list[int] = Field(default_factory=list)
edit_sec: float | None = Field(default=None, ge=0.0)
source_start_sec: float = Field(ge=0.0)
source_end_sec: float = Field(gt=0.0)
snippet: str = ""
note: str = ""
⋮----
class ResidualRepetition(BaseModel)
⋮----
kind: ResidualKind
sentence_ids: list[int] = Field(default_factory=list)
word_refs: list[dict[str, int]] = Field(default_factory=list)
snippet: str
similarity: float = Field(default=1.0, ge=0.0, le=1.0)
suggested_action: dict[str, object] | None = None
⋮----
class ClipExcision(BaseModel)
⋮----
start_word_index: int = Field(ge=0)
end_before_word_index: int = Field(gt=0)
expected_start_word: str | None = None
expected_end_before_word: str | None = None
force: bool = True
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> ClipExcision
⋮----
class ClipTrim(BaseModel)
⋮----
trim_start_at_word_index: int | None = Field(default=None, ge=0)
trim_end_before_word_index: int | None = Field(default=None, ge=0)
excise_ranges: list[ClipExcision] = Field(default_factory=list)
⋮----
force: bool = False
⋮----
@model_validator(mode="after")
    def _check_boundary(self) -> ClipTrim
⋮----
has_start = self.trim_start_at_word_index is not None
has_end = self.trim_end_before_word_index is not None
⋮----
class LongSilentGap(BaseModel)
⋮----
duration_sec: float = Field(gt=0.0)
edit_sec: float = Field(ge=0.0)
reason: str = "silence"
visual_motion_score: float | None = Field(default=None, ge=0.0)
visual_kind: Literal[
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> LongSilentGap
⋮----
class DestructiveDropWarning(BaseModel)
⋮----
unique_content_words: int = Field(ge=1)
coverage_ratio: float = Field(ge=0.0, le=1.0)
⋮----
note: str
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> DestructiveDropWarning
⋮----
class BrokenContinuityWarning(BaseModel)
⋮----
previous_kept_clip_id: int | None = None
dropped_between_ids: list[int] = Field(default_factory=list)
starts_with: str
⋮----
class DiscardRange(BaseModel)
⋮----
start_sec: float | None = Field(default=None, ge=0.0)
end_sec: float | None = Field(default=None, ge=0.0)
start_sample: int | None = Field(default=None, ge=0)
end_sample: int | None = Field(default=None, ge=0)
reason: str = "manual_range"
⋮----
@model_validator(mode="after")
    def _check_range(self) -> DiscardRange
⋮----
has_seconds = self.start_sec is not None and self.end_sec is not None
has_samples = (
⋮----
def to_samples(self, sample_rate: int = SAMPLE_RATE) -> tuple[int, int]
⋮----
class RemovedSegment(BaseModel)
⋮----
source_in_sample: int = Field(ge=0)
source_out_sample: int = Field(gt=0)
reason: RemovalReason = "trim"
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> RemovedSegment
⋮----
class CutSegment(BaseModel)
⋮----
clip_id: str = Field(min_length=1)
⋮----
# Video (frame boundaries exact)
source_in_frame: int = Field(ge=0)
source_out_frame: int = Field(gt=0)
timeline_in_frame: int = Field(ge=0)
timeline_out_frame: int = Field(gt=0)
⋮----
# Audio (samples at 48000 Hz; shifted at joins for J/L-cut)
audio_source_in_sample: int = Field(ge=0)
audio_source_out_sample: int = Field(gt=0)
audio_timeline_in_sample: int = Field(ge=0)
audio_timeline_out_sample: int = Field(gt=0)
fade_in_samples: int = Field(ge=0)
fade_out_samples: int = Field(ge=0)
first_word_start_sample: int = Field(ge=0)
last_word_end_sample: int = Field(ge=0)
applied_join_in: CutMode = "hard"
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> CutSegment
⋮----
class RiskyCut(BaseModel)
⋮----
clip_id: str
edge: Literal["start", "end"]
⋮----
source_sec: float = Field(ge=0.0)
edge_db: float
margin_above_floor_db: float
nearby_word: str = ""
severity: Literal["advisory", "high"] = "advisory"
⋮----
class CutStats(BaseModel)
⋮----
segment_count: int = Field(default=0, ge=0)
removed_count: int = Field(default=0, ge=0)
applied_offsets_count: int = Field(default=0, ge=0)
skipped_offsets_count: int = Field(default=0, ge=0)
clamped_offsets_count: int = Field(default=0, ge=0)
rms_protected_edges: int = Field(default=0, ge=0)
auto_dropped_hallucinations: int = Field(default=0, ge=0)
auto_dropped_retakes: int = Field(default=0, ge=0)
⋮----
class VerifySummary(BaseModel)
⋮----
dead_silences_count: int = Field(default=0, ge=0)
dead_silences: list[dict[str, object]] = Field(default_factory=list)
heard_repetitions_count: int = Field(default=0, ge=0)
heard_repetitions: list[dict[str, object]] = Field(default_factory=list)
elapsed_sec: float = Field(default=0.0, ge=0.0)
verify_script_path: str = ""
verify_report_path: str = ""
plan_signature: str = ""
incremental_chunks_reused: int = Field(default=0, ge=0)
incremental_chunks_transcribed: int = Field(default=0, ge=0)
⋮----
class CutPlan(BaseModel)
⋮----
version: str = "4.0"
source_path: str = Field(min_length=1)
media: MediaInfo
aggressiveness: Aggressiveness
profile: AggressivenessProfile
cut_mode: CutMode
cut_offset_ms: int = Field(default=120, ge=0, le=500)
handle_check: bool = True
segments: list[CutSegment] = Field(default_factory=list)
removed_segments: list[RemovedSegment] = Field(default_factory=list)
total_timeline_samples: int = Field(ge=0)
edited_duration_sec: float = Field(ge=0)
stats: CutStats = Field(default_factory=CutStats)
repetition_gate_passed: bool = True
residual_repetitions: list[ResidualRepetition] = Field(default_factory=list)
aligned_clip_ids: list[int] = Field(default_factory=list)
skipped_tokenless_clip_ids: list[int] = Field(
auto_applied_actions: list[dict[str, object]] = Field(
verify_cached: bool = False
aligner_error: str | None = None
dropped_clip_ids: list[int] = Field(default_factory=list)
confirmed_keep_clip_ids: list[int] = Field(default_factory=list)
confirm_verify_clip_ids: list[int] = Field(default_factory=list)
review_flags: list[ReviewFlag] = Field(default_factory=list)
confirm_drop_clip_ids: list[int] = Field(default_factory=list)
destructive_drop_warnings: list[DestructiveDropWarning] = Field(
broken_continuity_warnings: list[BrokenContinuityWarning] = Field(
applied_trims: list[ClipTrim] = Field(default_factory=list)
reverted_trims: list[dict[str, object]] = Field(default_factory=list)
long_silent_gaps: list[LongSilentGap] = Field(default_factory=list)
offset_status: str = ""
risky_cuts: list[RiskyCut] = Field(default_factory=list)
verify_summary: VerifySummary | None = None
⋮----
@model_validator(mode="after")
    def _check_plan(self) -> CutPlan
⋮----
fps_num = self.media.fps_num
fps_den = self.media.fps_den
first = self.segments[0]
⋮----
video_shift = frame_to_sample(
audio_shift = (
⋮----
last = self.segments[-1]
expected_total = frame_to_sample(last.timeline_out_frame, fps_num, fps_den)
````

## File: vf-cut/tests/test_v44_restart_verify_and_valleys.py
````python
tokens = text.split()
words = [
⋮----
end = start + max(1.0, len(words) * 0.2 + 0.6)
⋮----
def _heard(text: str) -> list[dict[str, object]]
⋮----
def _mapping() -> list[dict[str, object]]
⋮----
def test_asr_finds_fuzzy_restart_without_punctuation() -> None
⋮----
text = (
⋮----
span = asr._find_unpunctuated_repeat_span(
⋮----
def test_asr_rejects_unrelated_and_contrast_restarts() -> None
⋮----
def test_verify_fuzzy_restart_keeps_second_take() -> None
⋮----
clip = _clip(81, text)
⋮----
repetitions = verify._heard_repetitions(
⋮----
fuzzy = next(
suggestion = fuzzy["discard_range_suggestion"]
⋮----
def test_verify_junction_blocks_short_prefix_subsequence() -> None
⋮----
left = _clip(56, "O que faz?")
right = _clip(57, "O que faz tudo isso funcionar...", start=2.0)
⋮----
items = verify._junction_text_repetitions(
⋮----
def test_verify_junction_blocks_article_echo() -> None
⋮----
left = _clip(88, "você pode instalar o N8N")
right = _clip(90, "um N8N e criar agentes", start=2.0)
⋮----
def test_verify_junction_blocks_content_overlap_with_number() -> None
⋮----
left = _clip(
right = _clip(
⋮----
def test_verify_junction_tail_echo_long_clip_suggests_trim() -> None
⋮----
action = items[0]["suggested_action"]
⋮----
def test_verify_junction_tail_echo_short_clip_keeps_drop() -> None
⋮----
left = _clip(61, "gato preto dorme")
⋮----
def test_verify_junction_tail_echo_five_word_clip_suggests_trim() -> None
⋮----
left = _clip(70, "alpha bravo charlie delta echo")
⋮----
def test_verify_heard_boundary_long_clip_suggests_trim() -> None
⋮----
mapping = [
heard = _heard(
⋮----
items = verify._heard_repetitions(heard, mapping, [left, right])
⋮----
repeated = next(
action = repeated["suggested_action"]
⋮----
def test_aligned_tail_uses_shallow_valley_and_stops_before_peak() -> None
⋮----
clip = _clip(80, "palpiteiro novo", end=1.5)
lower = models.seconds_to_samples(0.8)
upper = models.seconds_to_samples(0.9)
rms = np.full(200, -20.0, dtype=np.float64)
⋮----
result = planner._tail_protected_cut(
⋮----
def test_internal_restart_chain_tail_uses_single_trim_end() -> None
⋮----
clip = _clip(114, text).model_copy(
⋮----
residuals = planner_gates._internal_restart_residuals([clip], set())
⋮----
action = residuals[0].suggested_action or {}
````

## File: vf-motion/src/vf_motion/setup_local.py
````python
"""Register vf-motion in a local OpenCode workspace, never globally."""
⋮----
__all__ = [
⋮----
_SERVER_NAME = "vf-motion"
_GUIDE_FILENAME = "VF_MOTION_GUIDE.md"
⋮----
def _global_config_dirs() -> list[Path]
⋮----
def _project_root() -> Path | None
⋮----
def _mcp_command() -> list[str]
⋮----
def _guide_source() -> Path
⋮----
"""Register the vf-motion MCP server in ``target_dir/opencode.json``."""
⋮----
def main(argv: list[str] | None = None) -> int
````

## File: vf-shorts/src/vf_shorts/setup_local.py
````python
"""Register vf-shorts in a local OpenCode workspace, never globally."""
⋮----
__all__ = [
⋮----
_SERVER_NAME = "vf-shorts"
_GUIDE_FILENAME = "VF_SHORTS_GUIDE.md"
⋮----
def _global_config_dirs() -> list[Path]
⋮----
def _project_root() -> Path | None
⋮----
def _mcp_command() -> list[str]
⋮----
def _guide_source() -> Path
⋮----
"""Register the vf-shorts MCP server in ``target_dir/opencode.json``."""
⋮----
def main(argv: list[str] | None = None) -> int
````

## File: .gitignore
````
# Python
__pycache__/
*.py[cod]
.venv/
*.egg-info/
dist/
build/
.pytest_cache/
.ruff_cache/
.mypy_cache/
.coverage
htmlcov/

# vf-cut runtime artifacts
vf-cut/work/
vf-cut/out/
vf-cut/render/
vf-cut/exports/

# generated by instalar_vf_studio.bat
TesteRapido/

# secrets (nunca commitar chaves reais)
.env
!.env.example

# OS / editors
.DS_Store
Thumbs.db
.idea/
.vscode/
````

## File: channels/dark_channel.json
````json
{
  "name": "dark_channel",
  "description": "Dark Channel — narração sem apresentador, B-roll em tela cheia",
  "theme": "bernardes_ai",
  "caption_preset": "editorial_gold",
  "caption_size": "media",
  "caption_position": "bottom",
  "caption_mode": "smart",
  "voice_polish": "broadcast",
  "ducking_mode": "tight_adaptive",
  "music_min_duration_sec": 60.0,
  "broll_min_duration_sec": 4.0,
  "broll_max_duration_sec": 8.0,
  "speaker_x_hint": null,
  "local_music_dir": "",
  "local_sfx_dir": "",
  "local_broll_dir": "",
  "default_glossary": [
    "IA",
    "OpenAI",
    "Anthropic",
    "Claude",
    "ChatGPT",
    "Gemini",
    "DeepSeek",
    "n8n",
    "MCP",
    "GitHub",
    "API",
    "LLM"
  ],
  "smart_captions_per_min": 4.0,
  "smart_captions_window_sec": 45.0,
  "captions_allow_over_broll": true,
  "camera_fx_enabled": false,
  "camera_fx_mode": "semantic",
  "camera_fx_styles": [],
  "broll_coverage_mode": "full_cover",
  "broll_slots_per_45s": 2,
  "motion_graphics_enabled": false,
  "music_enabled": true,
  "sfx_enabled": true,
  "hide_v1": true
}
````

## File: channels/news_rapido.json
````json
{
  "name": "news_rapido",
  "description": "News Rápido — notícias curtas em ritmo acelerado",
  "theme": "canal_principal",
  "caption_preset": "opus_punch",
  "caption_size": "media",
  "caption_position": "bottom",
  "caption_mode": "smart",
  "voice_polish": "clean",
  "ducking_mode": "tight_adaptive",
  "music_min_duration_sec": 60.0,
  "broll_min_duration_sec": 2.5,
  "broll_max_duration_sec": 5.5,
  "speaker_x_hint": null,
  "local_music_dir": "",
  "local_sfx_dir": "",
  "local_broll_dir": "",
  "default_glossary": [
    "IA",
    "OpenAI",
    "Anthropic",
    "Claude",
    "ChatGPT",
    "Gemini",
    "DeepSeek",
    "n8n",
    "MCP",
    "GitHub",
    "API",
    "LLM"
  ],
  "smart_captions_per_min": 3.5,
  "smart_captions_window_sec": 60.0,
  "captions_allow_over_broll": true,
  "camera_fx_enabled": true,
  "camera_fx_mode": "hybrid",
  "camera_fx_styles": [
    "zoom_in",
    "zoom_out",
    "drop_in",
    "drop_out",
    "drop_in_slow_zoom_out",
    "slow_zoom_in_drop_out"
  ],
  "broll_coverage_mode": "sparse",
  "broll_slots_per_45s": 2,
  "motion_graphics_enabled": true,
  "music_enabled": true,
  "sfx_enabled": true,
  "hide_v1": false
}
````

## File: tools/configure_apis.py
````python
"""Configure and test free API keys for the VF Studio providers.

Interactive menu (default) and CLI modes (``--status``, ``--set``,
``--unset``, ``--test``, ``--open``). Keys are read/written through
``vf_core.env`` helpers and are **never** printed in full — only
masked forms (``abcd...wxyz``) ever reach stdout/stderr.
"""
⋮----
HttpGetFn = Callable[..., Any]
⋮----
API_SPECS: tuple[dict[str, Any], ...] = (
⋮----
_SPEC_BY_ID = {str(spec["id"]): spec for spec in API_SPECS}
_SPEC_BY_ENV_KEY = {str(spec["env_key"]): spec for spec in API_SPECS}
⋮----
def _spec_by_id(provider_id: str) -> dict[str, Any]
⋮----
spec = _SPEC_BY_ID.get(str(provider_id or "").strip().casefold())
⋮----
def _normalise_key(value: str) -> str
⋮----
text = str(value or "").strip()
⋮----
text = text[1:-1].strip()
⋮----
# Runtime precedence: workspace .env > ~/.vf-studio/.env.
# Here env_path is the persistent/explicit file and
# fallback_path is the local workspace .env, so the local
# values merge last (empty values never shadow real ones).
values: dict[str, str] = {}
⋮----
def _merge(path: Path) -> None
⋮----
env_key = str(spec["env_key"])
⋮----
def _status_label(spec: dict[str, Any], values: dict[str, str]) -> str
⋮----
value = str(values.get(str(spec["env_key"])) or "")
⋮----
request = urllib.request.Request(
⋮----
class _Response
⋮----
def __init__(self, status_code: int) -> None
⋮----
http_error: urllib.error.HTTPError | None = None
⋮----
http_error = exc
⋮----
close_fn = getattr(http_error, "close", None)
⋮----
"""Test one API key; never echoes the key back."""
spec = _spec_by_id(provider_id)
provider = str(spec["id"])
secret = _normalise_key(str(key or ""))
quoted = urllib.parse.quote(secret, safe="")
url = str(spec["test_url"]).format(key=quoted)
headers: dict[str, str] = {}
kind = str(spec["header_kind"])
⋮----
fetch = http_get_fn or _default_http_get
⋮----
result = fetch(url, headers=headers, timeout=float(timeout_sec))
except Exception as exc:  # noqa: BLE001 - mapped to erro_rede
code = getattr(exc, "code", None)
⋮----
status = int(result[0]) if result else 0
⋮----
status = int(getattr(result, "status_code", 0) or 0)
⋮----
def _verdict(provider: str, status_code: int) -> dict[str, Any]
⋮----
message = "chave_invalida"
⋮----
message = "rate_limit"
⋮----
message = "erro_rede"
⋮----
message = f"http_{status_code}"
⋮----
values = _configured_values(env_path, fallback_path)
⋮----
"""Clear a key in the primary file and mirrored local .env.

    The mirror is only written when it actually contains the key,
    so an unset never creates stray ``KEY=`` lines locally.
    """
⋮----
"""Numbered interactive menu; returns 0 on exit."""
opener = open_fn or webbrowser.open
⋮----
values = _configured_values(env_path, mirror_path)
⋮----
choice = str(input_fn("Escolha: ") or "").strip().casefold()
⋮----
tested = 0
⋮----
result = test_provider_key(
⋮----
guide = (
⋮----
spec = API_SPECS[int(choice) - 1]
⋮----
answer = str(
⋮----
current = str(values.get(str(spec["env_key"])) or "")
⋮----
raw = str(
⋮----
normalised = _normalise_key(raw)
⋮----
parser = argparse.ArgumentParser(
⋮----
args = parser.parse_args(argv)
⋮----
mirror_path: Path | None = None
fallback_path: Path | None = None
⋮----
env_path = Path(args.env_file).expanduser()
⋮----
env_path = user_env_path()
local_env = resolve_workspace_env_path()
⋮----
mirror_path = local_env
fallback_path = local_env
⋮----
spec = _SPEC_BY_ENV_KEY.get(key.strip())
⋮----
normalised = _normalise_key(value)
⋮----
spec = _SPEC_BY_ENV_KEY.get(str(args.unset_key).strip())
⋮----
spec = _spec_by_id(str(args.open_provider))
⋮----
selected = list(API_SPECS)
explicit = False
⋮----
selected = [_spec_by_id(str(args.test))]
⋮----
explicit = True
⋮----
tested_ok = True
tested_any = False
⋮----
tested_any = True
⋮----
tested_ok = False
````

## File: vf-core/src/vf_core/melt.py
````python
"""Locate and run the Kdenlive ``melt`` renderer."""
⋮----
class MeltRenderResult(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
project_path: str = Field(min_length=1)
output_path: str = Field(min_length=1)
mode: Literal["preview", "final"]
codec: str = Field(min_length=1)
duration_sec: float = Field(ge=0.0)
total_frames: int = Field(ge=0)
nvenc: bool = False
warning: str | None = None
⋮----
def find_melt() -> Path | None
⋮----
"""Find melt in the override, PATH or usual Kdenlive locations."""
override = os.environ.get("VF_MELT_PATH")
⋮----
candidate = Path(override).expanduser()
⋮----
found = shutil.which(name)
⋮----
roots = [
⋮----
preview = _command_preview(argv)
stderr_file = tempfile.NamedTemporaryFile(
stderr_path = Path(stderr_file.name)
popen_kwargs: dict[str, object] = {
⋮----
process: subprocess.Popen[bytes] | None = None
timed_out = False
⋮----
process = subprocess.Popen(
⋮----
**popen_kwargs,  # type: ignore[arg-type]
⋮----
deadline = time.monotonic() + timeout
⋮----
remaining = deadline - time.monotonic()
⋮----
timed_out = True
⋮----
# stderr_file was closed in the finally above (Windows-safe
# unlink/read); close again defensively before touching the path.
⋮----
except Exception:  # noqa: BLE001 - already closed in finally
⋮----
stderr_text = ""
⋮----
stderr_text = stderr_path.read_text(
⋮----
def _fps_from_root(root: Any) -> tuple[int, int]
⋮----
profile = root.find("profile")
⋮----
fps_num = int(profile.get("frame_rate_num", "25"))
fps_den = int(profile.get("frame_rate_den", "1"))
⋮----
def _profile_fps(project_path: Path) -> tuple[int, int]
⋮----
root = ET.parse(project_path).getroot()
⋮----
probe = probe_nvenc()
⋮----
"""Render a validated Kdenlive project to MP4 through melt."""
project = Path(project_path).resolve()
⋮----
parsed_root = ET.parse(project).getroot()
⋮----
validation = validate_kdenlive_file(
⋮----
melt = find_melt()
⋮----
output = Path(output_path)
⋮----
total_frames = int(validation["total_frames"])
expected_duration = (
⋮----
temporary = output.parent / f".tmp.{uuid4().hex}.mp4"
command = [
environment = os.environ.copy()
⋮----
probe = probe_media(temporary)
tolerance = max(2.0 * fps_den / fps_num, 0.20)
````

## File: vf-core/src/vf_core/scene_map.py
````python
"""Per-segment face/screen analysis of the edited timeline."""
⋮----
class SceneSegment(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
start_sec: float = Field(ge=0.0)
end_sec: float = Field(ge=0.0)
source_start_sec: float = Field(default=0.0, ge=0.0)
source_end_sec: float = Field(default=0.0, ge=0.0)
cx: float = 0.5
cy: float = 0.5
bw: float = 0.0
bh: float = 0.0
has_face: bool = False
in_corner: bool = False
is_screen_recording: bool = False
edge_density: float = 0.0
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> SceneSegment
⋮----
class SceneMap(BaseModel)
⋮----
schema_version: Literal[1] = 1
source_video: str = ""
segments: list[SceneSegment] = Field(default_factory=list)
⋮----
"""Return ``(in_corner, is_screen_recording)`` for one segment."""
in_corner = bool(
dense_ui = edge_density >= 0.06 and (not has_face or bw < 0.16)
⋮----
def _import_cv2() -> Any
⋮----
def _load_cascade_file(filename: str) -> Any | None
⋮----
cv2 = _import_cv2()
cascade_path = Path(cv2.data.haarcascades) / filename
cascade = cv2.CascadeClassifier(str(cascade_path))
⋮----
@lru_cache(maxsize=1)
def _load_face_cascade_alt2() -> Any | None
⋮----
"""Alt2 Haar face cascade loaded once (None when unavailable)."""
⋮----
@lru_cache(maxsize=1)
def _load_face_cascade() -> Any | None
⋮----
"""Default Haar face cascade loaded once (None when unavailable)."""
⋮----
faces = cascade.detectMultiScale(
⋮----
"""Scan the four corner quadrants (36% x 42%, upscaled 1.5x)."""
quadrant_w = max(1, int(round(width * 0.36)))
quadrant_h = max(1, int(round(height * 0.42)))
upscale = 1.5
upscale_w = max(1, int(round(quadrant_w * upscale)))
upscale_h = max(1, int(round(quadrant_h * upscale)))
interpolation = getattr(cv2, "INTER_LINEAR", 1)
best: tuple[float, float, float, float] | None = None
best_area = 0.0
corners = (
⋮----
crop = gray[
⋮----
upscaled = cv2.resize(
⋮----
mapped_x = offset_x + fx / upscale
mapped_y = offset_y + fy / upscale
mapped_w = fw / upscale
mapped_h = fh / upscale
area = mapped_w * mapped_h
⋮----
best_area = area
best = (mapped_x, mapped_y, mapped_w, mapped_h)
⋮----
gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
clahe_factory = getattr(cv2, "createCLAHE", None)
⋮----
clahe = clahe_factory(clipLimit=2.0, tileGridSize=(8, 8))
gray = clahe.apply(gray)
cascades = (_load_face_cascade_alt2(), _load_face_cascade())
faces = _detect_faces(gray, cascades)
⋮----
corner = _detect_corner_face(
⋮----
def _edge_density(cv2: Any, frame: Any) -> float
⋮----
edges = cv2.Canny(gray, 50, 150)
⋮----
"""Analyze each edited ``V1`` segment with one light OpenCV pass.

    Samples the source frame at each segment midpoint, detects the
    largest face (Haar cascade) and edge density, and classifies
    screen-recording segments. The capture handle is always
    released. Raises ``CoreMediaError("opencv_unavailable")`` when
    OpenCV is not installed.
    """
⋮----
profile = base_timeline.profile
fps = profile.fps_num / max(1, profile.fps_den)
video_track = next(
⋮----
scene_map = SceneMap(source_video=str(base_timeline.source_video))
⋮----
capture = cv2.VideoCapture(str(base_timeline.source_video))
segments: list[SceneSegment] = []
⋮----
ordered = sorted(
⋮----
edited_start = clip.timeline_in_frame / fps
source_start = clip.source_in_frame / fps
duration_sec = clip.duration_frames / fps
⋮----
sample_offsets = [max(0, clip.duration_frames // 2)]
⋮----
sample_offsets = []
rel_sec = 2.25
⋮----
samples: list[dict[str, float]] = []
⋮----
density_i = 0.0
⋮----
density_i = _edge_density(cv2, frame)
⋮----
# Group consecutive samples by screen-recording flag;
# group bounds sit at midpoints between sample instants.
groups: list[list[dict[str, float]]] = []
⋮----
boundaries = [0.0]
⋮----
rel_start = boundaries[group_index]
rel_end = boundaries[group_index + 1]
face_samples = [
⋮----
cx_g = statistics.median(
cy_g = statistics.median(
bw_g = statistics.median(
bh_g = statistics.median(
⋮----
scene_map = SceneMap(
⋮----
"""Load a scene map from a job or direct path; ``None`` if absent."""
⋮----
target = Path(source.scene_map_path).expanduser()
⋮----
target = Path(source.project_dir).expanduser() / target
⋮----
path = Path(source).expanduser()
⋮----
payload = _json.loads(path.read_text(encoding="utf-8-sig"))
⋮----
job = JobState.model_validate(payload)
except Exception:  # noqa: BLE001 - sniffing only
````

## File: vf-core/src/vf_core/video_cache.py
````python
"""Shared per-video cache (``_vf_cache/``) reused across projects.

One Whisper/decupagem/scene-map/dialogue analysis per source
video, keyed by a deterministic fingerprint of the file bytes, so
every format/project derived from the same video reuses the same
verified base instead of re-running the expensive stages.
"""
⋮----
_FINGERPRINT_CHUNK = 1_048_576
⋮----
_SHARED_CACHE_DISABLED_VALUES = {"1", "true", "yes", "on"}
⋮----
_PRUNE_MARKER_DIRS = ("cut_work", "base_export", "audio_cache")
⋮----
def is_shared_cache_disabled() -> bool
⋮----
"""True when ``VF_STUDIO_DISABLE_SHARED_CACHE`` opts out of ``_vf_cache/``."""
value = os.environ.get(
⋮----
def compute_video_fingerprint(video_path: Path) -> str
⋮----
"""SHA-256 streaming of the whole ``video_path`` file (1 MiB blocks).

    Independent of ``mtime_ns``, path or file name: the same bytes
    copied elsewhere hash identically, and flipping a single byte
    anywhere in the file changes the fingerprint.
    """
path = Path(video_path).expanduser()
⋮----
digest = hashlib.sha256()
⋮----
def video_cache_dir_name(video_path: Path, fingerprint: str) -> str
⋮----
stem = Path(video_path).stem or "video"
⋮----
def resolve_video_cache_dir(video_path: Path) -> Path
⋮----
"""``$VF_STUDIO_VIDEO_CACHE_DIR/<stem>_<fp12>`` or beside the video."""
video = Path(video_path).expanduser()
fingerprint = compute_video_fingerprint(video)
name = video_cache_dir_name(video, fingerprint)
env_value = os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR", "").strip()
⋮----
def video_cache_index_path(cache_dir: Path) -> Path
⋮----
def read_video_cache_index(cache_dir: Path) -> dict[str, Any]
⋮----
path = video_cache_index_path(Path(cache_dir))
⋮----
payload = json.loads(path.read_text(encoding="utf-8-sig"))
⋮----
"""Merge ``updates`` into ``cache_index.json`` atomically.

    When the shared cache is disabled, nothing is read from or
    written to ``_vf_cache/``; the proposed updates are echoed back
    with ``reason="shared_cache_disabled"`` so callers keep working.
    """
⋮----
cache = Path(cache_dir)
⋮----
index = read_video_cache_index(cache)
⋮----
def _cache_dir_size(path: Path) -> int
⋮----
total = 0
⋮----
def _is_cache_child(path: Path) -> bool
⋮----
"""Evict stale/oversized per-video cache entries under ``cache_root``.

    Fail-closed: only direct child directories that look like cache
    entries (``cache_index.json`` or a ``cut_work``/``base_export``/
    ``audio_cache`` marker) are ever considered; loose files and
    unrelated folders are left untouched. Entries older than
    ``max_age_days`` (by directory mtime) go first, then the oldest
    remaining entries until the total fits ``max_total_gb``.
    ``dry_run`` computes the same payload without deleting.
    """
root = Path(cache_root).expanduser()
empty: dict[str, Any] = {
⋮----
now = time.time()
max_age_sec = float(max_age_days) * 86400.0
max_total_bytes = int(float(max_total_gb) * (1024**3))
entries: list[tuple[Path, int, float]] = []
⋮----
mtime = child.stat().st_mtime
⋮----
removed: list[str] = []
kept: list[str] = []
freed_bytes = 0
remaining_bytes = 0
survivors: list[tuple[Path, int, float]] = []
⋮----
total_survivors = sum(size for _child, size, _mtime in survivors)
⋮----
"""Append/replace the verified base entry for a decupagem key."""
⋮----
bases = [
⋮----
def audio_cache_path(video_path: Path, cache_key: str) -> Path
⋮----
"""Deterministic WAV cache slot for a dialogue fingerprint key."""
safe_key = re.sub(r"[^A-Za-z0-9_-]", "-", str(cache_key)).strip("-_")
⋮----
safe_key = hashlib.sha256(
⋮----
def _media_pool_root() -> Path
⋮----
env_value = os.environ.get(
⋮----
"""Global shared media pool dir (``$VF_STUDIO_MEDIA_POOL_DIR/<kind>``
    or ``~/.vf-studio/pool/<kind>``), created on demand."""
⋮----
pool = _media_pool_root() / kind
⋮----
"""Evict stale/oversized files from the shared global media pool.

    Only files directly inside ``<pool_root>/broll`` and
    ``<pool_root>/audio`` are considered; loose files and any other
    directory are never touched. Expired files go first, then the
    oldest remaining files until the total fits ``max_total_gb``.
    ``pool_root=None`` resolves ``$VF_STUDIO_MEDIA_POOL_DIR`` or the
    default ``~/.vf-studio/pool``. ``dry_run`` reports the same
    eviction plan without deleting anything.
    """
root = (
⋮----
entries: list[tuple[Path, str, int, float]] = []
⋮----
kind_dir = root / kind
⋮----
stat = candidate.stat()
⋮----
removed_paths: list[Path] = []
⋮----
survivors: list[tuple[Path, str, int, float]] = []
⋮----
total_survivors = sum(size for _p, _l, size, _m in survivors)
⋮----
"""Mirror ``scene_map_path`` into ``<cache>/base_export/``."""
cache_dir = resolve_video_cache_dir(Path(video_path).expanduser())
dest = cache_dir / "base_export" / "scene_map.json"
source = Path(scene_map_path).expanduser()
⋮----
index = read_video_cache_index(cache_dir)
available: list[dict[str, Any]] = []
⋮----
bases = index.get("bases", [])
⋮----
base_export = Path(str(entry.get("base_export") or ""))
⋮----
base_export = cache_dir / base_export
⋮----
"""Clone a verified cached decupagem into ``output_dir/_dados/``.

    Returns a cache-miss payload (never raises for a miss) when no
    verified base exists for the current video fingerprint; an
    edited source file changes the fingerprint and therefore
    misses instead of reusing a stale transcript.
    """
⋮----
video = Path(video_path).expanduser().resolve()
⋮----
cache_dir = resolve_video_cache_dir(video)
⋮----
base_export = _find_verified_base(
⋮----
output = Path(output_dir).expanduser().resolve()
layout = ensure_project_layout(output)
copied: dict[str, Path] = {}
⋮----
source = base_export / name
⋮----
target = layout.state_dir / name
⋮----
script_source = base_export / "edited_script.txt"
⋮----
profile_name = channel_profile or "default"
⋮----
profile = load_channel_profile(profile_name)
resolved_hide_v1 = (
⋮----
profile_name = "default"
resolved_hide_v1 = False if hide_v1 is None else bool(hide_v1)
base_meta: dict[str, Any] = {}
meta_source = base_export / "base_meta.json"
⋮----
parsed_meta = json.loads(
⋮----
base_meta = parsed_meta
⋮----
base_meta = {}
raw_corrections = base_meta.get("text_corrections")
text_corrections = (
raw_glossary = base_meta.get("glossary")
glossary = (
⋮----
def _copied_path(name: str) -> str
⋮----
target = copied.get(name)
⋮----
stem = video.stem or "video"
job = JobState(
job_path = layout.state_dir / f"{stem}_job_state.json"
````

## File: vf-core/tests/test_configure_apis.py
````python
ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
_SPEC = importlib.util.spec_from_file_location(
⋮----
configure_apis = importlib.util.module_from_spec(_SPEC)
⋮----
def _seed_env(path: Path) -> Path
⋮----
def test_status_masks_secrets(tmp_path: Path, capsys) -> None
⋮----
env_path = _seed_env(tmp_path / ".env")
rc = configure_apis.main(
out = capsys.readouterr().out
⋮----
text = env_path.read_text(encoding="utf-8")
⋮----
def test_set_unknown_key_fails(tmp_path: Path) -> None
⋮----
env_path = tmp_path / ".env"
⋮----
def _fake(status: int)
⋮----
def fetch(url, headers=None, timeout=None)
⋮----
def test_provider_key_status_mapping() -> None
⋮----
ok = configure_apis.test_provider_key(
⋮----
invalid = configure_apis.test_provider_key(
⋮----
limited = configure_apis.test_provider_key(
⋮----
def boom(url, headers=None, timeout=None)
⋮----
rede = configure_apis.test_provider_key(
⋮----
answers = iter(
printed: list[str] = []
⋮----
def fake_input(_prompt: str = "") -> str
⋮----
rc = configure_apis.interactive_menu(
output = "\n".join(printed)
⋮----
answers = iter(["1", "n", "", "0"])
⋮----
answers = iter(["1", "n", "LIMPAR", "0"])
⋮----
def test_repo_artifacts_exist() -> None
⋮----
bat = (REPO_ROOT / "configurar_apis.bat").read_text(
⋮----
guide = (REPO_ROOT / "docs" / "APIS_E_CHAVES.md").read_text(
⋮----
themes_doc = (REPO_ROOT / "docs" / "THEMES.md").read_text(
⋮----
theme_path = REPO_ROOT / "themes" / f"{name}.json"
⋮----
gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
⋮----
example = (REPO_ROOT / ".env.example").read_text(
⋮----
calls: list[str] = []
error = urllib.error.HTTPError(
error.close = lambda: calls.append("closed")  # type: ignore[method-assign]
⋮----
def raising_urlopen(*_args, **_kwargs)
⋮----
response = configure_apis._default_http_get("https://api.test/x")
⋮----
home = tmp_path / "home"
⋮----
workspace = tmp_path / "ws"
⋮----
user_env = home / ".vf-studio" / ".env"
⋮----
def test_configured_values_local_wins_over_user(tmp_path: Path) -> None
⋮----
user_env = tmp_path / "user.env"
local_env = tmp_path / "local.env"
⋮----
values = configure_apis._configured_values(user_env, local_env)
# Runtime precedence: workspace .env > persistent user .env.
⋮----
rc = configure_apis.main(["--set", "PIXABAY_API_KEY=abcd1234secret"])
⋮----
rc = configure_apis.main(["--unset", "PIXABAY_API_KEY"])
⋮----
local_text = (workspace / ".env").read_text(encoding="utf-8")
⋮----
# Unset when the mirror does not contain the key must not
# create a stray KEY= line locally.
workspace2 = tmp_path / "ws2"
````

## File: vf-cut/src/vf_cut/planner_trims.py
````python
"""Acoustic trim helpers and shared planner text/restart utilities."""
⋮----
# Preserve the planner's v4.2 stopword behavior: "gente"/"acho" are
# content words for editorial gates even though ASR treats them as fillers.
_STOPWORDS = frozenset(_ASR_STOPWORDS - {"acho", "gente"})
⋮----
TAIL_ACTIVE_RMS_MARGIN_DB = 6.0
⋮----
TAIL_ACTIVE_HF_MARGIN_DB = 9.0
⋮----
TAIL_MAX_EXPAND_MS = 80
⋮----
TAIL_BREATH_MS = 35
⋮----
TAIL_NEXT_WORD_GUARD_MS = 15
⋮----
START_ATTACK_CUSHION_MS = 15
⋮----
FORCED_EDGE_FADE_MS = 6
⋮----
PEAK_PRE_GUARD_MS = 30
⋮----
PEAK_POST_GUARD_MS = 20
⋮----
PEAK_MAX_SHIFT_MS = 90
⋮----
VERIFY_DISCARD_SNAP_MS = 40
⋮----
class PlannerError(RuntimeError)
⋮----
"""Raised when a cut plan cannot be built from the available inputs."""
⋮----
def _normalize_tokens(text: str) -> list[str]
⋮----
folded = unicodedata.normalize("NFKD", text.casefold())
folded = "".join(
⋮----
def _merge_clip_trim(existing: ClipTrim, incoming: ClipTrim) -> ClipTrim
⋮----
"""Merge ``incoming`` into ``existing`` field by field (additive)."""
⋮----
start_index = incoming.trim_start_at_word_index
expected_start = incoming.expected_start_word
⋮----
expected_start = existing.expected_start_word
⋮----
start_index = existing.trim_start_at_word_index
⋮----
end_index = incoming.trim_end_before_word_index
expected_end = incoming.expected_end_before_word
⋮----
expected_end = existing.expected_end_before_word
⋮----
end_index = existing.trim_end_before_word_index
⋮----
merged_ranges = list(existing.excise_ranges)
⋮----
order: list[int] = []
by_id: dict[int, ClipTrim] = {}
⋮----
def _clip_text_tokens(text: str) -> list[str]
⋮----
candidate = max(lower, min(candidate, upper))
⋮----
threshold = hf_floor_db + 9.0
bin_samples = SAMPLE_RATE // 100
start_bin = max(0, lower // bin_samples)
end_bin = min(
last_high: int | None = None
⋮----
value = hf_rms_db[index]
⋮----
last_high = index
⋮----
protected = (last_high + 1) * bin_samples
⋮----
fallback = max(
⋮----
fifteen_ms = int(round(0.015 * SAMPLE_RATE))
fifty_ms = int(round(0.050 * SAMPLE_RATE))
⋮----
start = lower
end = upper
⋮----
start = max(clip.start_sample + 1, lower - fifteen_ms)
end = min(clip.end_sample - 1, upper + fifty_ms)
⋮----
start = max(clip.start_sample + 1, lower - fifty_ms)
end = min(clip.end_sample - 1, upper + fifteen_ms)
⋮----
start_bin = max(0, start // bin_samples)
end_bin = min(rms.size, end // bin_samples + 1)
⋮----
window = rms[start_bin:end_bin]
finite = np.isfinite(window)
⋮----
index = int(np.nanargmin(np.where(finite, window, np.inf)))
candidate = (start_bin + index) * bin_samples + bin_samples // 2
⋮----
step = bin_samples
breath = int(round(TAIL_BREATH_MS / 1000.0 * SAMPLE_RATE))
guard = int(
max_expand = int(
clip_start = clip.start_sample + 1
clip_end = clip.end_sample - 1
⋮----
index = sample // bin_samples
⋮----
value = float(values[index])
⋮----
rms_threshold = (
quiet_threshold = (
zero_pause_threshold = (
hf_threshold = (
⋮----
def rising_safe_position(start: int, end: int) -> int
⋮----
current = start
current_rms = value_at(rms, current)
⋮----
next_position = current + step
next_rms = value_at(rms, next_position)
⋮----
current = next_position
current_rms = next_rms
⋮----
def finish(position: int) -> int
⋮----
position = max(position, lower)
⋮----
search_end = min(
⋮----
valley = find_valley_midpoint(
lower_rms = value_at(rms, lower)
⋮----
position = int(
position = max(
⋮----
position = _hf_protected_cut(
⋮----
position = rising_safe_position(
dropped_mid = (
cap = min(
⋮----
current = position
⋮----
position = max(position, current)
⋮----
position = max(candidate, lower) if upper > lower else candidate
⋮----
hard_cap = upper - guard
⋮----
hard_cap = min(clip_end, position + 4 * step)
hard_cap = max(clip_start, hard_cap)
expand_limit = min(hard_cap, lower + max_expand)
⋮----
upper_value = value_at(rms, upper)
candidate_value = value_at(rms, candidate)
no_pause = (
⋮----
prev_start_bin = max(
prev_end_bin = min(
prev_slice = rms[
⋮----
prev_peak_bin = prev_start_bin + int(
drop_start_bin = max(
drop_end_bin = min(
drop_search_start = max(
drop_search_end = min(
⋮----
drop_slice = rms[
⋮----
drop_peak_bin = drop_search_start + int(
prev_peak_db = float(rms[prev_peak_bin])
drop_peak_db = float(rms[drop_peak_bin])
⋮----
previous_peak_sample = (
dropped_peak_sample = (
search_start = max(
⋮----
candidate = int(
candidate = _hf_protected_cut(
fade_limit = min(
target = min(
⋮----
next_position = min(
next_rms = value_at(
⋮----
candidate = next_position
⋮----
upper_rms = value_at(rms, upper)
⋮----
syllable_cap = min(
⋮----
candidate = _min_rms_cut(
⋮----
base_rms = value_at(rms, position)
candidate_quiet = (
⋮----
rms_active = active(
hf_active = active(
⋮----
position = min(position, hard_cap)
⋮----
can_breathe = (
⋮----
breath_cap = hard_cap
⋮----
breath_cap = min(breath_cap, upper - guard)
target = min(position + breath, breath_cap)
⋮----
next_position = min(position + step, target)
⋮----
position = next_position
⋮----
left = clip.words[left_index]
right = clip.words[right_index]
⋮----
dropped = clip.words[left_index]
kept = clip.words[right_index]
lower = dropped.end_sample
upper = kept.start_sample
position = candidate
⋮----
position = int(round(valley.split_sec * SAMPLE_RATE))
⋮----
cushion = int(
⋮----
position = max(position, lower + cushion)
⋮----
position = min(position, upper)
⋮----
actual = clip.words[index].text
preview = " ".join(
⋮----
def _expected_word_matches(actual: str, expected: str) -> bool
⋮----
_RESTART_SPLIT_RE = re.compile(r"(?:\.{3,}|…|[,;])\s*")
⋮----
left_tail = list(left_tokens[-8:])
right_head = list(right_tokens[:6])
right_content = [
⋮----
base = len(left_tokens) - len(left_tail)
⋮----
left_content = [
⋮----
matched = 0
limit = min(len(left_content), len(right_content))
⋮----
left_start = max(0, len(left_tokens) - 8)
⋮----
max_length = min(
⋮----
has_content = any(
⋮----
def _has_internal_restart(text: str) -> bool
⋮----
parts = [
⋮----
left_tokens = _clip_text_tokens(left)
right_tokens = _clip_text_tokens(right)
⋮----
previous = clip.words[left_index]
following = clip.words[right_index]
lower = previous.end_sample
upper = following.start_sample
contrast = 0.0
duration_ms = 0.0
⋮----
candidate = (lower + upper) // 2
⋮----
start_sec = lower / SAMPLE_RATE
end_sec = upper / SAMPLE_RATE
⋮----
candidate = int(round(valley.split_sec * SAMPLE_RATE))
contrast = valley.contrast_db
duration_ms = valley.duration_ms
⋮----
hf_lower = lower if upper > lower else clip.start_sample + 1
hf_upper = upper if upper > lower else clip.end_sample - 1
⋮----
candidate = max(
⋮----
working = [clip.model_copy(deep=True) for clip in clips]
by_id = {clip.clip_id: clip for clip in working}
rms = (
hf = (
hf_floor = estimate_hf_noise_floor_db(hf) if hf is not None else None
noise_floor = estimate_noise_floor_db(rms) if rms is not None else None
applied: list[ClipTrim] = []
reverted: list[dict[str, object]] = []
excised_ranges: list[DiscardRange] = []
used_excision = False
seen: set[int] = set()
aligned_ids = set(aligned_clip_ids or ())
⋮----
clip = by_id.get(trim.clip_id)
⋮----
original = clip.model_copy(deep=True)
aligned = clip.clip_id in aligned_ids
start_index = 0
end_index = len(clip.words)
⋮----
index = trim.trim_end_before_word_index
⋮----
candidate = _tail_protected_boundary(
⋮----
last_tokens = _clip_text_tokens(clip.text)
⋮----
end_index = index
⋮----
index = trim.trim_start_at_word_index
⋮----
candidate = _start_protected_boundary(
⋮----
start_index = index
⋮----
word_count = len(clip.words)
ranges: list[tuple[int, int]] = []
⋮----
original_start = excision.start_word_index
original_end = excision.end_before_word_index
⋮----
current_start = original_start - start_index
current_end = original_end - start_index
⋮----
check_index = (
⋮----
cut_end = _start_protected_boundary(
cut_start = _tail_protected_boundary(
⋮----
used_excision = True
⋮----
radius = int(
snapped_ranges: list[DiscardRange] = []
forced: set[int] = set()
⋮----
def snap(sample: int) -> int
⋮----
start_sec = max(0.0, (sample - radius) / SAMPLE_RATE)
end_sec = (sample + radius) / SAMPLE_RATE
⋮----
new_start = snap(start)
new_end = snap(end)
⋮----
_DANGLING_ARTICLES = frozenset(
⋮----
_TRAILING_PREPOSITIONS = frozenset(
⋮----
start_index = action.get("trim_start_at_word_index")
end_index = action.get("trim_end_before_word_index")
⋮----
lower = clip.words[start_index - 1].end_sample
upper = clip.words[start_index].start_sample
⋮----
lower = clip.words[end_index - 1].end_sample
upper = clip.words[end_index].start_sample
````

## File: vf-cut/src/vf_cut/setup_local.py
````python
"""Register vf-cut in a local OpenCode workspace, never in the global config."""
⋮----
class SetupError(RuntimeError)
⋮----
"""Raised when local workspace registration cannot proceed safely."""
⋮----
def _project_root() -> Path | None
⋮----
"""Return the source checkout root when vf-cut runs from a project."""
⋮----
pyproject = parent / "pyproject.toml"
⋮----
text = pyproject.read_text(encoding="utf-8")
⋮----
def _uv_available() -> bool
⋮----
def _mcp_command() -> list[str]
⋮----
project_root = _project_root()
⋮----
def _guide_source() -> Path
⋮----
repository_guide = Path(__file__).resolve().parents[2] / "AGENTS.md"
⋮----
packaged_guide = Path(__file__).resolve().parent / "AGENTS.md"
⋮----
"""Register the vf-cut MCP server in ``target_dir/opencode.json``.

    Delegates the shared registration mechanics to
    ``vf_core.setup_local.register_mcp_package`` (global-config
    refusal, backup, BOM preservation, guide handling), keeping
    the vf-cut public contract (``vf_cut_guide`` key, command and
    self-check) intact.
    """
target = Path(target_dir).expanduser().resolve()
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-cut-setup-local")
⋮----
args = parser.parse_args(argv)
⋮----
summary = run(
````

## File: channels/bernardes_ai.json
````json
{
  "name": "bernardes_ai",
  "description": "Bernardes AI — tecnologia e manutenção com acabamento de canal",
  "theme": "bernardes_ai",
  "caption_preset": "editorial_gold",
  "caption_mode": "smart",
  "voice_polish": "broadcast",
  "ducking_mode": "tight_adaptive",
  "music_min_duration_sec": 60.0,
  "broll_min_duration_sec": 2.5,
  "broll_max_duration_sec": 5.5,
  "speaker_x_hint": null,
  "local_music_dir": "",
  "local_sfx_dir": "",
  "local_broll_dir": "",
  "default_glossary": [
    "IA",
    "OpenAI",
    "Anthropic",
    "Claude",
    "ChatGPT",
    "Gemini",
    "DeepSeek",
    "n8n",
    "MCP",
    "GitHub",
    "API",
    "LLM"
  ],
  "caption_size": "media",
  "caption_position": "bottom"
}
````

## File: channels/canal_principal.json
````json
{
  "name": "canal_principal",
  "description": "Canal principal — vídeos longos de YouTube",
  "theme": "canal_principal",
  "caption_preset": "opus_punch",
  "caption_mode": "smart",
  "voice_polish": "clean",
  "ducking_mode": "tight_adaptive",
  "music_min_duration_sec": 60.0,
  "broll_min_duration_sec": 2.5,
  "broll_max_duration_sec": 5.5,
  "speaker_x_hint": null,
  "local_music_dir": "",
  "local_sfx_dir": "",
  "local_broll_dir": "",
  "default_glossary": [
    "Bernardes AI",
    "IA",
    "OpenAI",
    "Anthropic",
    "Claude",
    "ChatGPT",
    "Gemini",
    "DeepSeek",
    "n8n",
    "MCP",
    "GitHub",
    "API",
    "LLM"
  ],
  "caption_size": "media",
  "caption_position": "bottom"
}
````

## File: vf-core/src/vf_core/progress.py
````python
"""Proportional task timeouts and atomic heartbeat progress files."""
⋮----
"""Deadline scaled by work size: ``min(max, base + units * per_unit)``."""
⋮----
class TaskProgress
⋮----
"""Heartbeat writer for long tasks (atomic ``progress.json``)."""
⋮----
def _write(self, current: int, message: str) -> None
⋮----
# Serialized so concurrent ThreadPoolExecutor workers cannot
# interleave temp files or corrupt the heartbeat JSON.
⋮----
def _write_locked(self, current: int, message: str) -> None
⋮----
current = max(0, int(current))
percent = (
payload = {
payload_text = (
targets = [self.work_dir / self.filename]
⋮----
safe_stage = (
stage_target = (
⋮----
# Heartbeat is best-effort: a transiently locked file
# (antivirus/indexer) must not abort long renders.
⋮----
def update(self, current: int, message: str = "") -> None
⋮----
def done(self, message: str = "ok") -> None
````

## File: vf-cut/src/vf_cut/media.py
````python
"""FFmpeg/ffprobe helpers, RMS analysis and loudness normalization."""
⋮----
FFMPEG_INSTALL_HINT = (
NORM_VERSION = "linear_16lufs"
⋮----
class MediaError(RuntimeError)
⋮----
"""Raised when a media tool or media file cannot be used."""
⋮----
@dataclass(frozen=True)
class NvencProbe
⋮----
available: bool
encoder: str
aq: bool
reason: str
⋮----
@dataclass(frozen=True)
class AnalysisAssets
⋮----
media: MediaInfo
wav_path: Path
rms_path: Path
analysis_json: Path
cached: bool
input_lufs: float = 0.0
applied_gain_db: float = 0.0
output_lufs: float = 0.0
norm_version: str = NORM_VERSION
⋮----
@dataclass(frozen=True, slots=True)
class RmsValleySplit
⋮----
split_sec: float
valley_db: float
contrast_db: float
safe_to_cut: bool
duration_ms: float = 0.0
⋮----
_DLL_DIRECTORY_HANDLES: list[object] = []
_REGISTERED_DLL_DIRS: set[str] = set()
⋮----
"""Map a ``vf_core`` media error onto the vf-cut public type."""
code = getattr(exc, "code", "media_error")
⋮----
code = "media_error"
exit_match = re.search(r"\(exit (\d+)\)", str(exc))
⋮----
def find_ffmpeg() -> str
⋮----
def find_ffprobe() -> str
⋮----
def _command_preview(argv: list[str], limit: int = 500) -> str
⋮----
text = " ".join(argv)
⋮----
def _stderr_tail(text: str, lines: int = 15) -> str
⋮----
def _with_stdin_guards(argv: list[str]) -> list[str]
⋮----
def _kill_process_tree(process: subprocess.Popen[str]) -> None
⋮----
"""Run FFmpeg/ffprobe via ``vf_core`` without inheriting MCP stdin."""
⋮----
def _ffmpeg_timeout(duration_sec: float | None) -> int
⋮----
raw = os.environ.get("VF_CUT_FFMPEG_TIMEOUT", "")
⋮----
configured = int(raw)
⋮----
configured = 0
⋮----
def _write_json_atomic(path: Path, payload: object) -> None
⋮----
stat = source.stat()
⋮----
payload = json.loads(analysis_path.read_text(encoding="utf-8-sig"))
⋮----
source = Path(video_path).resolve()
work = Path(work_dir).resolve()
⋮----
wav_path = work / "analysis_16k.wav"
rms_path = work / "rms_10ms.npy"
media_path = work / "media.json"
analysis_path = work / "analysis.json"
cache_path = work / "analysis_cache.json"
⋮----
media_info = MediaInfo.model_validate_json(
⋮----
cached_payload = json.loads(
⋮----
cached_payload = {}
⋮----
media_info = probe_media(source)
⋮----
raw_wav = work / f".analysis_16k.{uuid4().hex}.raw.wav"
⋮----
metrics = normalize_analysis_wav_linear(raw_wav, wav_path)
⋮----
source_gain_db = metrics["applied_gain_db"]
⋮----
source_gain_db = max(-12.0, min(20.0, -16.0 - source_lufs))
⋮----
media_info = media_info.model_copy(
⋮----
rms = compute_rms_db_10ms(wav_path)
⋮----
payload = _analysis_cache_payload(
⋮----
def load_wav_16k_float32(wav_path: str | Path) -> np.ndarray
⋮----
source = Path(wav_path)
⋮----
channels = handle.getnchannels()
sample_width = handle.getsampwidth()
rate = handle.getframerate()
⋮----
def register_windows_cuda_dlls() -> list[str]
⋮----
directories: list[str] = []
⋮----
spec = importlib.util.find_spec(package_name)
⋮----
bin_dir = Path(location) / "bin"
⋮----
resolved = str(bin_dir.resolve())
⋮----
def _as_float(value: object, default: float = 0.0) -> float
⋮----
return float(value)  # type: ignore[arg-type]
⋮----
def _as_int(value: object, default: int = 0) -> int
⋮----
return int(value)  # type: ignore[arg-type]
⋮----
duration_ts = _as_int(audio.get("duration_ts"))
⋮----
duration = _as_float(audio.get("duration"))
⋮----
nb_frames = _as_int(audio.get("nb_frames"))
⋮----
"""Classify a long gap as static pause or active visual B-roll.

    Five 160x90 gray frames are extracted at 15%..85% of the gap. The mean
    absolute difference between consecutive frames is measured on 0..255.
    """
source = Path(video_path)
⋮----
sample_count = max(2, int(samples))
frames: list[np.ndarray] = []
⋮----
ffmpeg = find_ffmpeg()
⋮----
sample_sec = start_sec + (end_sec - start_sec) * float(
frame_path = Path(temp) / f"frame_{index:02d}.gray"
⋮----
data = frame_path.read_bytes()
⋮----
stacked = np.stack(frames).astype(np.float64)
score = float(np.mean(np.abs(np.diff(stacked, axis=0))))
kind: Literal["static_pause", "active_visual_broll"]
⋮----
kind = "static_pause"
⋮----
kind = "active_visual_broll"
⋮----
"""Re-read ffprobe streams for fields ``MediaProbe`` does not carry.

    Preserves ``video_start_time_sec``/``audio_start_time_sec`` and the
    audio duration/nb_frames metadata that ``MediaInfo`` requires,
    while the main probe itself is delegated to ``vf_core``.
    """
ffprobe = find_ffprobe()
completed = _run(
payload = json.loads(completed.stdout)
streams = payload.get("streams", []) if isinstance(payload, dict) else []
⋮----
streams = []
⋮----
def _pick(kind: str, index: int) -> dict[str, object] | None
⋮----
by_index = {
⋮----
video = _pick(
audio = _pick(
⋮----
def probe_media(path: str | Path) -> MediaInfo
⋮----
source = Path(path).resolve()
⋮----
core_probe = _core_probe_media(source)
⋮----
sample_rate = core_probe.sample_rate or 48000
audio_samples = _audio_duration_samples(audio, sample_rate)
⋮----
output = Path(output_path).resolve()
⋮----
duration_sec = probe_media(source).duration_sec
temporary = output.with_name(f".{output.stem}.{uuid4().hex}.tmp{output.suffix}")
⋮----
raw = handle.readframes(handle.getnframes())
⋮----
bytes_per_frame = 2 * channels
raw = raw[: len(raw) - (len(raw) % bytes_per_frame)]
samples = np.frombuffer(raw, dtype="<i2")
⋮----
samples = samples.reshape(-1, channels).mean(axis=1)
samples = samples.astype(np.float64)
⋮----
window = max(1, int(round(rate * window_ms / 1000.0)))
usable = (len(samples) // window) * window
⋮----
blocks = samples[:usable].reshape(-1, window)
rms = np.sqrt(np.mean(blocks * blocks, axis=1))
db = 20.0 * np.log10(np.maximum(rms, 1e-9) / 32768.0)
⋮----
"""Delegate valley detection to the acoustic plateau-midpoint helper."""
valley = find_valley_midpoint(
⋮----
def _short_reason(error: BaseException, limit: int = 300) -> str
⋮----
text = " ".join(str(error).split())
⋮----
def probe_nvenc() -> NvencProbe
⋮----
core_probe = _core_probe_nvenc()
⋮----
core_probe = _CoreNvencProbe(
⋮----
def _extract_last_json(text: str) -> dict[str, object]
⋮----
payload = _measure_loudness_payload(
⋮----
"""Apply a constant linear gain (no pumping) to the analysis WAV."""
source = Path(raw_wav)
output = Path(out_wav)
⋮----
gain_db = max(-12.0, min(20.0, target_lufs - input_lufs))
⋮----
source = Path(source_path)
output = Path(output_path)
⋮----
corrected_path: Path | None = None
⋮----
measured = measure_loudness(
correction = target_lufs - measured
⋮----
corrected = output.with_name(f".{output.stem}.{uuid4().hex}.corrected{output.suffix}")
corrected_path = corrected
⋮----
temporary = corrected
⋮----
result = _core_normalize_loudness_2pass(
measured = float(result["output_lufs"])
````

## File: vf-cut/src/vf_cut/nle.py
````python
"""Kdenlive writer for vf-cut plans (the only supported NLE target)."""
⋮----
NleKind = Literal["kdenlive"]
⋮----
class NleError(RuntimeError)
⋮----
"""Raised when an NLE file cannot be written or validated."""
⋮----
@dataclass(frozen=True)
class NleValidation
⋮----
kind: NleKind
path: str
video_clips: int
audio_clips: int
quarantine_clips: int
audio_offset_detected: bool
ok: bool = True
⋮----
def _samples_to_frames(sample: int, plan: CutPlan) -> int
⋮----
def _kdenlive_audio_clips(plan: CutPlan) -> list[KdenliveClipItem]
⋮----
clips: list[KdenliveClipItem] = []
previous_end = -1
⋮----
source_in = _samples_to_frames(
source_out = _samples_to_frames(
duration = max(1, source_out - source_in)
timeline_in = _samples_to_frames(
⋮----
timeline_in = max(timeline_in, previous_end)
previous_end = timeline_in + duration
⋮----
def _kdenlive_video_clips(plan: CutPlan) -> list[KdenliveClipItem]
⋮----
def build_kdenlive_spec(plan: CutPlan) -> KdenliveProjectSpec
⋮----
"""Build the canonical A1/V1 Kdenlive project spec for a plan."""
⋮----
def build_base_timeline(plan: CutPlan) -> BaseTimeline
⋮----
"""Derive a reusable base timeline from the Kdenlive project spec."""
spec = build_kdenlive_spec(plan)
⋮----
def write_kdenlive(plan: CutPlan, output_path: str | Path) -> Path
⋮----
def _mlt_timecode_ms(value: str) -> float
⋮----
parts = value.split(":")
⋮----
hours = int(parts[0])
minutes = int(parts[1])
seconds = float(parts[2])
⋮----
playlists = {
entries: list[ET.Element] = []
⋮----
is_audio = (
⋮----
playlist = playlists.get(track.get("producer", ""))
⋮----
report = validate_kdenlive_file(file_path)
⋮----
profile = root.find("profile")
⋮----
fps_num = int(profile.get("frame_rate_num", "25"))
fps_den = int(profile.get("frame_rate_den", "1"))
⋮----
tolerance_ms = (
audio_entries = _kdenlive_track_entries(root, audio=True)
video_entries = _kdenlive_track_entries(root, audio=False)
detected = any(
⋮----
"""Validate a Kdenlive file written by :func:`write_kdenlive`."""
⋮----
file_path = Path(path)
⋮----
root = ET.parse(file_path).getroot()
````

## File: vf-cut/src/vf_cut/planner_reports.py
````python
"""Markdown/CSV report rendering and artifact writers for cut planning."""
⋮----
RISKY_CUT_MARGIN_DB = 20.0
RISKY_CUT_ABSOLUTE_FLOOR_DB = -28.0
RISKY_CUT_MARGIN_CAP_DB = 65.0
⋮----
@dataclass(frozen=True)
class JoinDecision
⋮----
index: int
boundary_sample: int
requested: CutMode
applied: CutMode
delta_samples: int
reason: str
⋮----
@dataclass
class PlanBuild
⋮----
plan: CutPlan
decisions: list[JoinDecision]
clips: list[AtomicClip] = field(default_factory=list)
auto_retake_ids: list[int] = field(default_factory=list)
⋮----
def _clamp_seconds(value: float, upper: float) -> float
⋮----
aligned_ids = (
dropped = set(plan.dropped_clip_ids)
kept = [
duration = plan.edited_duration_sec
sentences: list[EditedSentence] = []
last_word_end = 0.0
last_sentence_end = 0.0
sentence_id = 0
⋮----
segment_source_in = segment.audio_source_in_sample
segment_source_out = segment.audio_source_out_sample
offset_samples = (
⋮----
clipped_clip_start = max(
clipped_clip_end = min(
⋮----
words: list[EditedWord] = []
⋮----
clipped_start = max(
clipped_end = min(
⋮----
edited_start = _clamp_seconds(
edited_end = _clamp_seconds(
edited_end = max(edited_start, edited_end)
⋮----
edited_start = last_word_end
⋮----
last_word_end = edited_end
⋮----
sentence_start = _clamp_seconds(
sentence_end = _clamp_seconds(
sentence_end = max(sentence_start, sentence_end)
⋮----
sentence_start = last_sentence_end
⋮----
text = (
⋮----
last_sentence_end = sentence_end
transcript = EditedTranscript(
⋮----
"""Pre-decupagem transcript: every speech clip in source time."""
⋮----
words = [
⋮----
"""Map 10 ms RMS bins exactly over the kept plan segments."""
rms = np.asarray(rms_db_10ms, dtype=np.float64).ravel()
samples_per_bin = max(1, SAMPLE_RATE // 100)
bins: list[float] = []
⋮----
start_bin = int(segment.audio_source_in_sample) // samples_per_bin
end_bin = int(
start_bin = max(0, min(start_bin, len(rms)))
end_bin = max(start_bin, min(end_bin, len(rms)))
⋮----
noise_floor = (
⋮----
transcript = build_edited_transcript(
⋮----
def _clip_edge_word(clip: AtomicClip, edge: str) -> str
⋮----
tokens = _clip_text_tokens(clip.text)
⋮----
"""List cut edges whose source energy is above the noise floor margin.

    This is a read-only audit: it never mutates segments, removed segments or
    the edited duration.
    """
⋮----
rms = np.asarray(rms_db_10ms, dtype=np.float64)
⋮----
floor = (
threshold = max(floor + margin_db, RISKY_CUT_ABSOLUTE_FLOOR_DB)
fps_num = plan.media.fps_num
fps_den = plan.media.fps_den
sample_rate = plan.media.sample_rate
bin_samples = max(1, sample_rate // 100)
total_frames = plan.media.total_frames
⋮----
risky: list[RiskyCut] = []
⋮----
edges = (
⋮----
source_sample = frame_to_sample(
index = source_sample // bin_samples
⋮----
edge_db = float(rms[index])
⋮----
edit_sample = frame_to_sample(
matched = _nearest_clip(clips, source_sample) if clips else None
⋮----
clip_id = f"C{matched.clip_id}"
nearby_word = _clip_edge_word(matched, edge)
⋮----
clip_id = segment.clip_id
nearby_word = ""
⋮----
def _format_seconds(sample: int) -> str
⋮----
def _render_audit(build: PlanBuild) -> str
⋮----
plan = build.plan
stats = plan.stats
lines = [
⋮----
gaps = sorted(
⋮----
duration = (
⋮----
def _mmss_d(seconds: float) -> str
⋮----
tenths = max(0, int(round(seconds * 10.0)))
⋮----
def _manifest_glossary(work_dir: Path) -> list[str]
⋮----
manifest_path = Path(work_dir) / "manifest.json"
⋮----
payload = _json.loads(
⋮----
raw = payload.get("glossary") if isinstance(payload, dict) else None
⋮----
plan_path = work_dir / "cut_plan.json"
audit_path = work_dir / "cut_audit.md"
⋮----
kept = {
⋮----
visual = gap.visual_kind
⋮----
visual = f"{visual} ({gap.visual_motion_score:.3f})"
⋮----
source_in = frame_to_sample(
source_out = frame_to_sample(
timeline_in = frame_to_sample(
timeline_out = frame_to_sample(
members = [
⋮----
text = _clip_text_in_range(clip, source_in, source_out)
⋮----
non_speech = [
⋮----
stutters = [
⋮----
empty_asr = [
⋮----
restarts = [
⋮----
word = risky.nearby_word or "[sem palavra próxima]"
⋮----
ordered = sorted(clips, key=lambda item: item.start_sample)
next_by_id: dict[int, AtomicClip | None] = {}
⋮----
diff_lines = [
⋮----
next_clip = next_by_id.get(clip.clip_id)
next_text = (
labels: list[str] = []
⋮----
reason = " + ".join(labels) if labels else "descartado manualmente"
⋮----
def _write_clip_csv(work_dir: Path, plan: CutPlan) -> None
⋮----
writer = csv.DictWriter(
````

## File: repomix.src-core-cut.config.json
````json
{
  "$schema": "https://repomix.com/schema/repomix-config.json",
  "input": {
    "maxFileSize": 1048576
  },
  "output": {
    "filePath": "releases/repomix-vf-studio-v3.7.0-src-core-cut.md",
    "style": "markdown",
    "compress": false,
    "headerText": "# vf-studio — repomix src core+cut (codigo-fonte completo, sem testes)"
  },
  "include": [
    "vf-core/src/**/*.py",
    "vf-cut/src/**/*.py",
    "tools/*.py",
    "mcp_registry.json",
    "vf-cut/AGENTS.md"
  ],
  "ignore": {
    "useDefaultPatterns": true,
    "useGitignore": true,
    "customPatterns": [
      "**/tests/**",
      "releases/**",
      "TesteRapido/**",
      ".venv/**"
    ]
  },
  "security": {
    "enableSecurityCheck": true
  }
}
````

## File: repomix.src-media.config.json
````json
{
  "$schema": "https://repomix.com/schema/repomix-config.json",
  "input": {
    "maxFileSize": 1048576
  },
  "output": {
    "filePath": "releases/repomix-vf-studio-v3.7.0-src-media.md",
    "style": "markdown",
    "compress": false,
    "headerText": "# vf-studio — repomix src media (codigo-fonte completo, sem testes)"
  },
  "include": [
    "vf-captions/src/**/*.py",
    "vf-broll/src/**/*.py",
    "vf-audio/src/**/*.py",
    "vf-shorts/src/**/*.py",
    "vf-motion/src/**/*.py",
    "recipes/*.md",
    "channels/*.json",
    "themes/*.json",
    "docs/*.md",
    "vf-captions/AGENTS.md",
    "vf-broll/AGENTS.md",
    "vf-audio/AGENTS.md",
    "vf-shorts/AGENTS.md",
    "vf-motion/AGENTS.md"
  ],
  "ignore": {
    "useDefaultPatterns": true,
    "useGitignore": true,
    "customPatterns": [
      "**/tests/**",
      "releases/**",
      "TesteRapido/**",
      ".venv/**"
    ]
  },
  "security": {
    "enableSecurityCheck": true
  }
}
````

## File: recipes/aula_limpa.md
````markdown
# Aula Limpa — `/aula-limpa`

Aula direta sobre a filmagem: cortes suaves, voz broadcast,
legendas esparsas e capítulos prontos para publicar.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/aula-limpa` ou peça *"monta a aula limpa a partir do
vídeo na pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: `channel_profile="aula_limpa"`,
   `aggressiveness="relaxed"`, `align_scope="all_kept"`;
   `vf-core script` para o roteiro limpo.
2. **Áudio (`vf-audio`)**: somente voz `broadcast` normalizada a
   `-16 LUFS` — o perfil desliga música e SFX
   (`music_enabled=False`, `sfx_enabled=False`); não busque cama
   nem efeitos.
3. **Motion (`vf-motion`)**: `camera_fx` semântico na V1 (`motion_apply(..., background=True)` + polling `motion_status`; só
   ênfases reais) + `lower_third`/`bullet_checklist` nos tópicos,
   ancorados por frase.
4. **Legendas (`vf-captions`)**: `smart` a 1–2/min, zero piscar,
   `caption_size="media"`, `caption_position="bottom"`.
5. **Validação (`vf-core`)**: `validate-project --summary`,
   `qa-sheet`, `youtube-pack` (capítulos no `YOUTUBE_UPLOAD.md`)
   e `dashboard`.

## Entrega

Mostre o `.kdenlive` final e o `YOUTUBE_UPLOAD.md` com capítulos;
render só sob pedido explícito.

## Organização final

Rode `vf-core organize-output <pasta-do-projeto>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `qa_contact_sheet.png` (confirme
enquadramento, B-roll, gráficos e legibilidade das legendas) antes do relatório.

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: recipes/paula_full.md
````markdown
# Paula Full — `/paula-full`

Vídeo longo completo com presença, B-roll denso, câmera híbrida,
música/SFX sutis e legendas frequentes, em um único `.kdenlive`,
sem MP4 automático.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/paula-full` ou peça *"monta o vídeo completo no formato
Paula Full a partir do vídeo na pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: `channel_profile="paula_full"` uma
   única vez; `align_scope="all_kept"` no plano final,
   `cut_locate_phrase` para trims e `vf-core script` para o
   roteiro limpo. Após o export, rode
   `vf-core scene-map <job_state>` uma vez.
2. **B-roll (`vf-broll`)**: modo `dense` do perfil — 2–3 slots de
   4–8 s a cada 45 s, misto vídeo+imagem, `source_mode="auto"`,
   queries visuais de 2–4 palavras em inglês sem termos genéricos
   (confira o `_dados/revisao/broll_candidates.html`); posicione por frase com
   `anchor_phrase` quando ajudar.
3. **Motion (`vf-motion`)**: somente os 6 `camera_fx` na `V1` em
   `mode="hybrid"` (gatilhos semânticos + cadência nos trechos
   livres); zero cards HTML.
4. **Áudio (`vf-audio`)**: voz `clean` normalizada, cama ducked
   (`tight_adaptive`) e SFX sutis nas mudanças de tela.
5. **Legendas (`vf-captions`)**: `smart` a 4/min, com
   `allow_over_broll=True` do perfil e zero piscar;
   `caption_size="media"`, `caption_position="bottom"`.
6. **Validação (`vf-core`)**: `validate-project --summary`,
   `qa-sheet`, `extract-thumbnails` (antes do dashboard) e
   `dashboard`.

## Entrega

Mostre o `.kdenlive` final, `final_validation_report.json`,
`CREDITS.md` e as thumbnails; pergunte pelo render opt-in só no fim.

## Organização final

Rode `vf-core organize-output <pasta-do-projeto>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `qa_contact_sheet.png` (confirme
enquadramento, B-roll, gráficos e legibilidade das legendas) antes do relatório.

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: recipes/paula_simples.md
````markdown
# Paula Simples — `/paula-simples`

Vídeo longo limpo, só voz e presença: decupagem enxuta, câmera com
movimento híbrido e legendas smart contidas, em um único
`.kdenlive`, sem MP4 automático.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/paula-simples` ou peça *"monta o vídeo no formato Paula
Simples a partir do vídeo na pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: `channel_profile="paula_simples"` no
   `cut_analyze`/`cut_export`, `aggressiveness="tight"` e
   `align_scope="all_kept"` no `cut_plan` final; use
   `cut_locate_phrase` para trims cirúrgicos e
   `vf-core script <job_state>` para ler o roteiro limpo sem
   despejar o transcript inteiro no contexto.
2. **Áudio (`vf-audio`)**: só voz tratada — `audio_apply` com
   `normalize_dialogue=True` (`-16 LUFS`, polimento `clean`);
   o perfil desliga música e SFX (`music_enabled=False`,
   `sfx_enabled=False`), então não busque cama nem efeitos.
3. **Motion (`vf-motion`)**: somente `camera_fx` na `V1` em modo
   `hybrid` com os 6 estilos do perfil (`zoom_in`, `zoom_out`,
   `drop_in`, `drop_out`, `drop_in_slow_zoom_out`,
   `slow_zoom_in_drop_out`) via `motion_suggest_camera_fx` +
   `motion_apply`; zero cards HTML (`motion_graphics_enabled=False`).
4. **Legendas (`vf-captions`)**: `caption_mode="smart"` com a
   densidade do perfil (2,5/min), `preset="opus_punch"`, zero
   piscar (transições contínuas sem fade) e sem legenda sobre
   B-roll (`captions_allow_over_broll=False`); `caption_size="media"`
   e `caption_position="bottom"` (default do perfil).
5. **Validação (`vf-core`)**: `validate-project --summary`
   (confira `ok`, `attributions_complete` e `editorial_checks`),
   `qa-sheet`, `dashboard` e `clean-cache`.

## Entrega

Mostre o `.kdenlive` final único, os caminhos de
`final_validation_report.json`/`CREDITS.md` e só então pergunte se
quer o render opt-in via `motion_render`.

## Organização final

Rode `vf-core organize-output <pasta-do-projeto>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `qa_contact_sheet.png` (confirme
enquadramento, B-roll, gráficos e legibilidade das legendas) antes do relatório.

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: recipes/tech_demo.md
````markdown
# Tech Demo — `/tech-demo`

Vídeo técnico com gráficos de código/terminal e câmera semântica:
denso em informação visual, sem tapar gravações de tela.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/tech-demo` ou peça *"monta a demo técnica a partir do
vídeo na pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: `channel_profile="tech_demo"`,
   `align_scope="all_kept"`; `vf-core script` para o roteiro e
   `cut_locate_phrase` para cortes exatos. Depois do export,
   `vf-core scene-map <job_state>` uma vez.
2. **B-roll (`vf-broll`)**: modo `sparse` com
   `avoid_screen_recording=True` (nunca cobre a tela do demo),
   `source_mode="auto"` e queries visuais específicas.
3. **Motion (`vf-motion`)**: 4–6 gráficos técnicos
   (`code_block`, `terminal_command`, `architecture_flow`,
   `prompt_card`) ancorados por frase (`anchor_text` via
   `motion_locate_phrase`) + `camera_fx` semântico na V1; `motion_apply(..., background=True)` + polling `motion_status`.
4. **Áudio (`vf-audio`)**: voz `broadcast`, cama ducked e SFX
   sutis nos gráficos.
5. **Legendas (`vf-captions`)**: `smart` a 2–3/min, zero piscar,
   `caption_size="media"`, `caption_position="bottom"`.
6. **Validação (`vf-core`)**: `validate-project --summary`,
   `qa-sheet`, `extract-thumbnails` e `dashboard`.

## Entrega

Mostre o `.kdenlive` final, as thumbnails e o relatório de
validação; render só se o usuário pedir.

## Organização final

Rode `vf-core organize-output <pasta-do-projeto>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `qa_contact_sheet.png` (confirme
enquadramento, B-roll, gráficos e legibilidade das legendas) antes do relatório.

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: tools/vf_studio_setup.py
````python
"""Shared package/MCP installer for the vf-studio Windows workspace."""
⋮----
Runner = Callable[..., subprocess.CompletedProcess[str]]
⋮----
class SetupError(RuntimeError)
⋮----
"""Raised when the workspace install/registration cannot proceed."""
⋮----
def workspace_root() -> Path
⋮----
def load_registry(root: Path | None = None) -> dict[str, Any]
⋮----
base = root or workspace_root()
path = base / "mcp_registry.json"
⋮----
payload = json.loads(path.read_text(encoding="utf-8"))
⋮----
def _version_key(suffix: str) -> tuple[int, ...]
⋮----
parts: list[int] = []
⋮----
digits = "".join(character for character in chunk if character.isdigit())
⋮----
def _resolve_package_dir(root: Path, declared_path: str) -> Path
⋮----
"""Resolve a registry package dir, accepting versioned folder names.

    Prefers the exact declared path (``vf-cut``); otherwise accepts the
    highest-version sibling ``vf-cut-*`` containing a ``pyproject.toml``
    (release bundles ship ``vf-cut-4.4.1``). Raises fail-closed.
    """
base = Path(root)
declared = str(declared_path)
exact = base / declared
⋮----
candidates: list[tuple[tuple[int, ...], Path]] = []
⋮----
suffix = candidate.name[len(declared) + 1 :]
⋮----
declared = str(mcp["project"])
guide = Path(str(mcp["guide"]))
⋮----
def _extras_args(extras: Sequence[str]) -> list[str]
⋮----
result: list[str] = []
⋮----
def _uv() -> str
⋮----
found = shutil.which("uv")
⋮----
registry = load_registry(base)
uv = _uv()
commands: list[list[str]] = []
⋮----
project = _resolve_package_dir(base, str(package["path"]))
command = [
⋮----
entry = package.get("health_entry")
⋮----
def _global_config_dirs() -> list[Path]
⋮----
roots = [(Path.home() / ".config" / "opencode").resolve()]
appdata = os.environ.get("APPDATA")
⋮----
def _is_global(target: Path) -> bool
⋮----
def _read_config(path: Path) -> dict[str, Any]
⋮----
text = path.read_text(encoding="utf-8-sig")
⋮----
payload = json.loads(text)
⋮----
def _write_config(path: Path, payload: dict[str, Any]) -> None
⋮----
had_bom = False
⋮----
had_bom = (
⋮----
temporary = path.with_name(
⋮----
delays = (0.02, 0.05, 0.10, 0.20)
⋮----
project = project_dir or _resolve_package_dir(
⋮----
lines = [
⋮----
name = str(recipe.get("name") or "")
⋮----
target = Path(target_dir).expanduser().resolve()
⋮----
resolved_profile = profile or "all"
⋮----
selected_names: list[str] | None = list(mcp_names)
⋮----
profiles = registry.get("profiles") or {}
⋮----
selected_names = [str(name) for name in profiles[profile]]
⋮----
selected_names = None
selected = [
⋮----
available: list[dict[str, Any]] = []
project_dirs: dict[str, Path] = {}
⋮----
project_dir = _resolve_package_dir(
⋮----
expected_names = [str(mcp["name"]) for mcp in selected]
⋮----
guide_source = _guide_source_path(
⋮----
config_path = target / "opencode.json"
backup_path = target / "opencode.json.bak"
backup: str | None = None
⋮----
payload = _read_config(config_path)
⋮----
backup = str(backup_path.resolve())
⋮----
payload = {
mcp_config = payload.get("mcp")
⋮----
mcp_config = {}
⋮----
existing = mcp_config.get(mcp["name"])
entry: dict[str, Any] = (
environment = entry.get("environment")
⋮----
environment = dict(environment)
⋮----
environment = {}
⋮----
written = _read_config(config_path)
written_mcp = written.get("mcp")
⋮----
guides_dir = target / "MCP_GUIDES"
guides: list[str] = []
⋮----
guide = _guide_source_path(
⋮----
destination = guides_dir / f"{mcp['name']}-AGENTS.md"
⋮----
installed_recipes: list[dict[str, Any]] = []
raw_recipes = registry.get("recipes") or []
⋮----
name = str(recipe.get("name") or "").strip()
source_rel = str(recipe.get("source") or "").strip()
description = str(recipe.get("description") or "")
⋮----
source = base / source_rel
⋮----
guide_dest = guides_dir / f"{name}.md"
⋮----
commands_dir = target / ".opencode" / "commands"
⋮----
command_dest = commands_dir / f"{name}.md"
body = source.read_text(encoding="utf-8")
⋮----
agents_path = target / "AGENTS.md"
agents_created: str | None = None
⋮----
agents_created = str(agents_path.resolve())
⋮----
target = base / "TesteRapido"
summary = register_mcps(target, root=base, create=True)
readme = target / "LEIA-ME.txt"
⋮----
synced = sync_packages(base, runner=runner)
checked = health_packages(base, runner=runner)
summary: dict[str, Any] = {
⋮----
synced = sync_packages(base, runner=runner) if sync else []
summary = register_mcps(
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-studio-setup")
subparsers = parser.add_subparsers(dest="command", required=True)
⋮----
install_parser = subparsers.add_parser("install")
⋮----
prepare_parser = subparsers.add_parser("prepare")
⋮----
args = parser.parse_args(argv)
⋮----
summary = install_all(
⋮----
summary = prepare_folder(
⋮----
summary = create_quick_test()
````

## File: vf-captions/tests/test_captions_phase2_kdenlive_e2e.py
````python
ffmpeg = find_ffmpeg()
⋮----
sentence = EditedSentence(
⋮----
duration = 60
profile = KdenliveProfile(
asset = KdenliveAsset(
clips = [
⋮----
video = _make_video(
work = tmp_path / "work 2b"
⋮----
base = _base_timeline(video)
base_path = work / "base_timeline.json"
⋮----
words = [
transcript = _transcript(
transcript_path = work / "edited_transcript.json"
⋮----
job = JobState(
job_path = work / "job_state.json"
⋮----
raw = tmp_path / f"frame-{seconds:.2f}.rgb"
⋮----
data = np.frombuffer(raw.read_bytes(), dtype=np.uint8)
⋮----
diff = np.abs(
⋮----
result = generate_captions_project(
⋮----
report = validate_kdenlive_file(Path(result.kdenlive_path))
⋮----
plan = read_json_model(
⋮----
selected = {
⋮----
job = read_json_model(Path(result.job_state_path), JobState)
⋮----
original = read_json_model(work / "job_state.json", JobState)
⋮----
generated_job = read_json_model(
baseline_job = JobState(
baseline_job_path = tmp_path / "baseline_job.json"
⋮----
baseline_project = compile_envelope_kdenlive(
baseline_mp4 = tmp_path / "baseline.mp4"
caption_mp4 = tmp_path / "captions_render.mp4"
⋮----
baseline_duration = probe_media(baseline_mp4).duration_sec
⋮----
outside = (0.4, 3.6)
inside = (1.5, 2.5)
⋮----
baseline_frame = _extract_rgb(
caption_frame = _extract_rgb(
⋮----
word_one = _extract_rgb(
word_two = _extract_rgb(
⋮----
transcript_path = tmp_path / "vertical_transcript.json"
⋮----
output = tmp_path / "vertical out"
⋮----
# Portrait default (v1.18): grande + lower_third suffixes style.
⋮----
ass_text = Path(result.ass_path).read_text(encoding="utf-8")
⋮----
rendered = render_captions_kdenlive(
⋮----
job = read_json_model(job_path, JobState).model_copy(
⋮----
kdenlive_path = Path(result.kdenlive_path)
sidecar = kdenlive_path.with_name(f"{kdenlive_path.name}.ass")
⋮----
report = validate_kdenlive_file(kdenlive_path)
⋮----
# The stage snapshot (stages/ here, since the layout is
# ensured after the target resolution) carries its own
# valid .kdenlive.ass sidecar too.
stage_files = sorted(work.rglob("*_captions.kdenlive"))
⋮----
stage_sidecar = stage_files[0].with_name(
⋮----
frame = _extract_rgb(
# Solid blue background would be uniform; legend pixels break it.
````

## File: vf-core/src/vf_core/env.py
````python
"""Workspace ``.env`` loading without leaking secret values."""
⋮----
_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
⋮----
_THIRD_PARTY_WARNING_MODULE = r"^(?!vf_).*"
⋮----
def configure_clean_cli() -> None
⋮----
"""Keep CLI stderr clean: UTF-8/replace streams, no third-party noise.

    Suppresses ``DeprecationWarning`` raised outside ``vf_*`` packages and
    reconfigures stdout/stderr to UTF-8 with ``errors="replace"`` so
    PT-BR output never crashes on legacy consoles. Streams without a
    ``reconfigure`` method (captured/replaced streams) are left alone.
    """
⋮----
# authlib.deprecate registers simplefilter("always") for its
# DeprecationWarning subclass at import time; importing it
# first lets the ignore filter below (inserted at the front)
# win over that later "always" during FastMCP/authlib imports.
import authlib.deprecate  # noqa: F401
⋮----
reconfigure = getattr(stream, "reconfigure", None)
⋮----
def _start_dir(search_from: Path | None) -> Path
⋮----
candidate = Path(search_from).expanduser()
⋮----
def _candidate_dirs(search_from: Path | None) -> list[Path]
⋮----
dirs: list[Path] = []
⋮----
def add(path: Path) -> None
⋮----
resolved = path.resolve()
⋮----
current = _start_dir(search_from)
⋮----
parent = current.parent
⋮----
current = parent
⋮----
def _parse_env_file(path: Path) -> dict[str, str]
⋮----
values: dict[str, str] = {}
⋮----
line = raw_line.strip()
⋮----
line = line[len("export ") :].lstrip()
⋮----
key = key.strip()
⋮----
value = value.strip()
⋮----
value = value[1:-1]
⋮----
def mask_secret(value: str) -> str
⋮----
"""Mask a secret for display: empty, ``****`` or ``abcd...wxyz``."""
text = str(value or "")
⋮----
"""First existing ``.env`` in the workspace search dirs (or cwd target)."""
dirs = _candidate_dirs(search_from)
⋮----
candidate = directory / ".env"
⋮----
def upsert_env_key(env_path: Path, key: str, value: str) -> Path
⋮----
"""Atomically set ``key=value`` in an env file, preserving other lines.

    Comments and the order of unrelated lines are preserved. An empty
    value writes a bare ``KEY=`` line (removal semantics).
    """
⋮----
name = str(key or "").strip()
⋮----
text_value = str(value or "")
⋮----
target = Path(env_path).expanduser()
⋮----
lines = (
key_line_re = re.compile(
replaced = False
output_lines: list[str] = []
⋮----
replaced = True
⋮----
content = "\n".join(output_lines) + "\n"
⋮----
def user_env_path() -> Path
⋮----
"""Persistent per-user .env that survives studio updates."""
⋮----
def load_workspace_env(search_from: Path | None = None) -> list[str]
⋮----
"""Load the first ``.env`` found, filling only absent/empty values.

    Returns the names of the keys that were actually set (never values).
    """
⋮----
env_path = directory / ".env"
⋮----
loaded: list[str] = []
⋮----
loaded = _fill_from_user_env([])
⋮----
def _fill_from_user_env(loaded: list[str]) -> list[str]
⋮----
user_path = user_env_path()
⋮----
# Fill absent *and empty* values (an empty local KEY= must
# not shadow a real user value); never overwrite non-empty.
````

## File: vf-core/src/vf_core/review.py
````python
"""Static HTML review and transcript-sync check pages."""
⋮----
def _format_clock(seconds: float) -> str
⋮----
total = max(0, int(round(seconds)))
⋮----
def _asset_uri(path: Path, base_dir: Path) -> str
⋮----
resolved = path.resolve()
base = base_dir.resolve()
⋮----
relative = os.path.relpath(resolved, base)
⋮----
validated: list[tuple[ReviewItem, Path]] = []
⋮----
item = ReviewItem.model_validate(raw)
local = Path(item.local_path)
⋮----
local = project_dir / local
⋮----
uri = html.escape(_asset_uri(local_path, uri_base), quote=True)
⋮----
def _find_span(text: str, needle: str) -> tuple[int, int] | None
⋮----
"""Locate ``needle`` in ``text`` (exact, then case-insensitive)."""
⋮----
start = text.find(needle)
⋮----
lowered = text.casefold().find(needle.casefold())
⋮----
def _mark_highlight(text: str, needle: str) -> tuple[str, bool]
⋮----
span = _find_span(text, needle)
⋮----
def _context_markup(item: ReviewItem) -> str
⋮----
"""Spoken context with covered span and anchor word highlighted."""
base_text = item.spoken_context or item.covered_text
anchor = item.anchor_word
highlighted = False
inner = ""
⋮----
covered = item.covered_text
⋮----
start = base_text.index(covered)
before = base_text[:start]
after = base_text[start + len(covered):]
⋮----
covered_html = html.escape(covered)
inner = (
⋮----
inner = html.escape(base_text)
extras = ""
⋮----
options = '<option value="" selected>Original</option>'
usable = 0
⋮----
raw_path = str(
candidate_id = str(
⋮----
label = str(
uri = ""
⋮----
alt_path = Path(raw_path)
⋮----
alt_path = project_dir / alt_path
uri = _asset_uri(alt_path, uri_base)
⋮----
base = Path(project_dir).resolve()
output = base / output_name
uri_base = output.parent
validated = _validated_items(base, items)
cards: list[str] = []
⋮----
clock = (
context = _context_markup(item)
license_label = " ".join(
metadata = " · ".join(
source_link = ""
⋮----
source_href = html.escape(item.source_url, quote=True)
source_link = (
asset_id = html.escape(item.asset_id, quote=True)
slot_index = (
timecode = (
motion_badge = (
motion_options = ""
⋮----
selected = (
⋮----
motion_select = (
candidate_id = html.escape(item.candidate_id, quote=True)
local_path_attr = html.escape(item.local_path, quote=True)
alternatives = _alternatives_markup(
⋮----
document = f"""<!doctype html>
⋮----
video = Path(video_path)
⋮----
transcript = read_json_model(
output = Path(output_html)
⋮----
video_uri = html.escape(
rows: list[str] = []
⋮----
clock = _format_clock(sentence.edited_start_sec)
words = " ".join(
````

## File: vf-cut/src/vf_cut/planner.py
````python
"""Deterministic cut planning: spans, RMS guard, quantization and J/L cuts."""
⋮----
aligner,  # noqa: F401  (re-exported: tests patch planner.aligner)
⋮----
# v4.3.0 compatibility re-exports
TAIL_ACTIVE_RMS_MARGIN_DB = planner_trims.TAIL_ACTIVE_RMS_MARGIN_DB
TAIL_ACTIVE_HF_MARGIN_DB = planner_trims.TAIL_ACTIVE_HF_MARGIN_DB
TAIL_MAX_EXPAND_MS = planner_trims.TAIL_MAX_EXPAND_MS
TAIL_BREATH_MS = planner_trims.TAIL_BREATH_MS
TAIL_NEXT_WORD_GUARD_MS = planner_trims.TAIL_NEXT_WORD_GUARD_MS
START_ATTACK_CUSHION_MS = planner_trims.START_ATTACK_CUSHION_MS
FORCED_EDGE_FADE_MS = planner_trims.FORCED_EDGE_FADE_MS
PEAK_PRE_GUARD_MS = planner_trims.PEAK_PRE_GUARD_MS
PEAK_POST_GUARD_MS = planner_trims.PEAK_POST_GUARD_MS
PEAK_MAX_SHIFT_MS = planner_trims.PEAK_MAX_SHIFT_MS
VERIFY_DISCARD_SNAP_MS = planner_trims.VERIFY_DISCARD_SNAP_MS
_STOPWORDS = planner_trims._STOPWORDS
_CONTRAST_NEGATORS = planner_trims._CONTRAST_NEGATORS
PlannerError = planner_trims.PlannerError
_normalize_tokens = planner_trims._normalize_tokens
_upsert_clip_trims = planner_trims._upsert_clip_trims
_clip_text_tokens = planner_trims._clip_text_tokens
_hf_protected_cut = planner_trims._hf_protected_cut
_min_rms_cut = planner_trims._min_rms_cut
_tail_protected_cut = planner_trims._tail_protected_cut
_tail_protected_boundary = planner_trims._tail_protected_boundary
_start_protected_boundary = planner_trims._start_protected_boundary
_restore_trimmed_clip = planner_trims._restore_trimmed_clip
_trim_word_mismatch = planner_trims._trim_word_mismatch
_expected_word_matches = planner_trims._expected_word_matches
_RESTART_SPLIT_RE = planner_trims._RESTART_SPLIT_RE
_restart_token_matches = planner_trims._restart_token_matches
_fuzzy_restart_match = planner_trims._fuzzy_restart_match
_find_internal_restart_span = planner_trims._find_internal_restart_span
_has_internal_restart = planner_trims._has_internal_restart
_boundary_cut = planner_trims._boundary_cut
_apply_clip_trims_ex = planner_trims._apply_clip_trims_ex
_apply_clip_trims = planner_trims._apply_clip_trims
_snap_verify_discard_ranges = planner_trims._snap_verify_discard_ranges
_DANGLING_ARTICLES = planner_trims._DANGLING_ARTICLES
_TRAILING_PREPOSITIONS = planner_trims._TRAILING_PREPOSITIONS
_ensure_trim_force = planner_trims._ensure_trim_force
⋮----
# v4.3.0 gate re-exports
DROP_COVERAGE_WINDOW_SEC = planner_gates.DROP_COVERAGE_WINDOW_SEC
_ORDINALS = planner_gates._ORDINALS
_PT_NUMBER_WORDS = planner_gates._PT_NUMBER_WORDS
_PT_MONTHS = planner_gates._PT_MONTHS
_clip_numbers_match = planner_gates._clip_numbers_match
_clip_number_tokens = planner_gates._clip_number_tokens
_canonical_number_token = planner_gates._canonical_number_token
_clip_numbers_subset = planner_gates._clip_numbers_subset
_clip_ordinals_match = planner_gates._clip_ordinals_match
_is_content_token = planner_gates._is_content_token
_tokens_match = planner_gates._tokens_match
_clip_content_tokens = planner_gates._clip_content_tokens
_ordered_match_count = planner_gates._ordered_match_count
_containment_ratio = planner_gates._containment_ratio
_longest_common_run = planner_gates._longest_common_run
_word_index_for_token_index = planner_gates._word_index_for_token_index
_containment_residuals = planner_gates._containment_residuals
_fragmented_residuals = planner_gates._fragmented_residuals
_content_tail_head_match = planner_gates._content_tail_head_match
_boundary_residuals = planner_gates._boundary_residuals
_ISOLATED_TRAILING_TOKENS = planner_gates._ISOLATED_TRAILING_TOKENS
_CONTINUATION_STARTS = planner_gates._CONTINUATION_STARTS
_FINAL_PARTICLES = planner_gates._FINAL_PARTICLES
_LEADING_ARTICLES = planner_gates._LEADING_ARTICLES
_ANAPHORIC_STARTS = planner_gates._ANAPHORIC_STARTS
_DISCOURSE_ECHO_TAGS = planner_gates._DISCOURSE_ECHO_TAGS
_DANGLING_CONNECTORS = planner_gates._DANGLING_CONNECTORS
_DANGLING_BLOCKERS = planner_gates._DANGLING_BLOCKERS
_VALID_PT_TRAILING_SHORT = planner_gates._VALID_PT_TRAILING_SHORT
_SPONSOR_KEYWORDS = planner_gates._SPONSOR_KEYWORDS
_accent_token = planner_gates._accent_token
_phonetic_stumble = planner_gates._phonetic_stumble
_aborted_clip_residuals = planner_gates._aborted_clip_residuals
_ends_with_isolated_token = planner_gates._ends_with_isolated_token
_short_boundary_match = planner_gates._short_boundary_match
_content_prefix_match = planner_gates._content_prefix_match
_match_has_internal_punctuation = planner_gates._match_has_internal_punctuation
_boundary_contrast_db = planner_gates._boundary_contrast_db
_right_start_trim_action = planner_gates._right_start_trim_action
_max_single_clip_coverage = planner_gates._max_single_clip_coverage
_union_window_coverage = planner_gates._union_window_coverage
_local_window_coverage = planner_gates._local_window_coverage
_is_sponsor_text = planner_gates._is_sponsor_text
_trim_start_inversions = planner_gates._trim_start_inversions
_destructive_drop_warnings = planner_gates._destructive_drop_warnings
_broken_continuity_warnings = planner_gates._broken_continuity_warnings
_internal_restart_residuals = planner_gates._internal_restart_residuals
_clip_gate = planner_gates._clip_gate
_short_boundary_echo_residuals = planner_gates._short_boundary_echo_residuals
_clip_review_flags = planner_gates._clip_review_flags
⋮----
# v4.3.0 report re-exports
RISKY_CUT_MARGIN_DB = planner_reports.RISKY_CUT_MARGIN_DB
RISKY_CUT_ABSOLUTE_FLOOR_DB = planner_reports.RISKY_CUT_ABSOLUTE_FLOOR_DB
RISKY_CUT_MARGIN_CAP_DB = planner_reports.RISKY_CUT_MARGIN_CAP_DB
JoinDecision = planner_reports.JoinDecision
PlanBuild = planner_reports.PlanBuild
_nearest_clip = planner_reports._nearest_clip
_clip_edge_word = planner_reports._clip_edge_word
audit_risky_cuts = planner_reports.audit_risky_cuts
_format_seconds = planner_reports._format_seconds
_render_audit = planner_reports._render_audit
_mmss_d = planner_reports._mmss_d
_write_outputs = planner_reports._write_outputs
_clip_text_in_range = planner_reports._clip_text_in_range
_write_clip_review_artifacts = planner_reports._write_clip_review_artifacts
_write_clip_csv = planner_reports._write_clip_csv
⋮----
# v4.3.0 build re-exports
WORD_MARGIN_SAMPLES = planner_build.WORD_MARGIN_SAMPLES
MIN_SEGMENT_FRAMES = planner_build.MIN_SEGMENT_FRAMES
_HardCut = planner_build._HardCut
_FrameSpan = planner_build._FrameSpan
_Draft = planner_build._Draft
_clip = planner_build._clip
_subtract_interval = planner_build._subtract_interval
_floor_frame = planner_build._floor_frame
_min_segment_frames = planner_build._min_segment_frames
_ceil_frame = planner_build._ceil_frame
_initial_drafts = planner_build._initial_drafts
_apply_join = planner_build._apply_join
_apply_offsets = planner_build._apply_offsets
_removed_segments = planner_build._removed_segments
_long_silent_gaps = planner_build._long_silent_gaps
_load_atomic_clips = planner_build._load_atomic_clips
_safe_retake_drop = planner_build._safe_retake_drop
_clip_ids = planner_build._clip_ids
_clip_groups = planner_build._clip_groups
_clip_padded_intervals = planner_build._clip_padded_intervals
_subtract_clip_ranges = planner_build._subtract_clip_ranges
_build_clip_plan = planner_build._build_clip_plan
⋮----
"""Build a cut plan exclusively from atomic clips."""
⋮----
trims = [
trims = _upsert_clip_trims(trims, add_trim_clips)
⋮----
cache_path = Path(work_dir) / "gap_visual_cache.json"
source = Path(plan.source_path)
⋮----
stat = source.stat()
source_size = stat.st_size
source_mtime_ns = stat.st_mtime_ns
⋮----
source_size = 0
source_mtime_ns = 0
cached_gaps: dict[str, list[object]] = {}
⋮----
payload = json.loads(
⋮----
cached_gaps = payload["gaps"]
⋮----
cached_gaps = {}
⋮----
gaps: list[LongSilentGap] = []
updated_cache = dict(cached_gaps)
⋮----
key = (
cached = cached_gaps.get(key)
reprobe_unchecked = (
⋮----
result = plan.model_copy(update={"long_silent_gaps": gaps})
⋮----
payload = {
⋮----
"""Load a work directory, build the plan and write JSON + audit files."""
work = Path(work_dir)
⋮----
media_path = work / "media.json"
transcript_path = work / "transcript.json"
rms_path = work / "rms_10ms.npy"
⋮----
media = MediaInfo.model_validate_json(
raw_transcript = json.loads(
verify_language = raw_transcript.get("language") or "pt"
verify_model_size = raw_transcript.get("model_size") or "large-v3"
verify_asr_backend = (
verify_hotwords = raw_transcript.get("hotwords_used")
rms = np.load(rms_path, allow_pickle=False)
loaded_clips = (
⋮----
explicit_replace_args = any(
plan_path = work / "cut_plan.json"
effective_update_mode: Literal["replace", "merge"] = update_mode
⋮----
effective_update_mode = "merge"
⋮----
previous: CutPlan | None = None
previous_drop: list[int] = []
previous_keep: list[int] = []
previous_trims: list[ClipTrim] = []
previous_confirm_drop: list[int] = []
previous_confirm_verify: list[int] = []
⋮----
previous = CutPlan.model_validate_json(
⋮----
previous_drop = list(previous.dropped_clip_ids)
previous_keep = list(previous.confirmed_keep_clip_ids)
previous_trims = list(previous.applied_trims)
previous_confirm_drop = list(previous.confirm_drop_clip_ids)
previous_confirm_verify = list(previous.confirm_verify_clip_ids)
base_drop = list(
base_keep = list(
base_confirm_drop = list(
base_confirm_verify = list(
base_trims = (
⋮----
removed_trims = set(remove_trim_clip_ids)
base_trims = [
base_trims = _upsert_clip_trims(base_trims, add_trim_clips)
incoming_ranges = list(discard_ranges or ())
previous_ranges: list[DiscardRange] = []
⋮----
previous_ranges = [
resolved_discard_ranges = incoming_ranges
⋮----
seen_ranges: set[tuple[int, int]] = set()
merged_ranges: list[DiscardRange] = []
⋮----
key = item.to_samples()
⋮----
resolved_discard_ranges = merged_ranges
hf_rms: np.ndarray | None = None
planning_clips = loaded_clips
aligned_clip_ids: list[int] = []
aligner_error: str | None = None
_exclude_align = set(base_drop) | set(add_discard_clip_ids)
⋮----
_build_kwargs: dict[str, Any] = {
build = _build_clip_plan(**_build_kwargs)
⋮----
build = planner_build._auto_apply_and_realign(
planning_clips = build.clips or planning_clips
⋮----
wav_path = work / "analysis_16k.wav"
⋮----
build = planner_build._verify_plan_cached(
````

## File: vf-cut/tests/test_phase4_nle_and_mcp.py
````python
def _media() -> models.MediaInfo
⋮----
def _plan(cut_mode: models.CutMode = "j_cut") -> models.CutPlan
⋮----
media = _media()
clips = [
⋮----
def test_nle_writers_emit_expected_clips_and_offsets(tmp_path: Path) -> None
⋮----
plan = _plan("j_cut")
kdenlive = nle.write_kdenlive(plan, tmp_path / "kdenlive.kdenlive")
⋮----
kdenlive_validation = nle.validate_nle_file(
⋮----
kdenlive_root = ET.parse(kdenlive).getroot()
main_bin = kdenlive_root.find(".//playlist[@id='main_bin']")
⋮----
version = main_bin.find(
⋮----
sequence = next(
⋮----
project_tractor = next(
⋮----
audio_tractor = kdenlive_root.find("tractor[@id='tractor1']")
video_tractor = kdenlive_root.find("tractor[@id='tractor2']")
⋮----
audio_entries = kdenlive_root.findall(
video_entries = kdenlive_root.findall(
⋮----
services = {
⋮----
def test_nle_hard_cut_has_no_audio_offset(tmp_path: Path) -> None
⋮----
plan = _plan("hard")
⋮----
validation = nle.validate_nle_file(
⋮----
path,  # type: ignore[arg-type]
kind,  # type: ignore[arg-type]
⋮----
def test_nle_validator_rejects_wrong_clip_count(tmp_path: Path) -> None
⋮----
def test_tools_are_registered() -> None
⋮----
tools = asyncio.run(mcp_server.mcp.get_tools())
⋮----
def test_check_flag_prints_json_and_exits_zero() -> None
⋮----
completed = subprocess.run(
⋮----
payload = json.loads(completed.stdout)
⋮----
def test_agents_md_is_compact_and_covers_flow() -> None
⋮----
path = Path(__file__).resolve().parents[1] / "AGENTS.md"
text = path.read_text(encoding="utf-8")
⋮----
def test_tool_guard_returns_error_json(tmp_path: Path) -> None
⋮----
async def _call() -> dict
⋮----
result = await client.call_tool(
⋮----
data = asyncio.run(_call())
⋮----
def _make_speech_video(ffmpeg: str, path: Path) -> None
⋮----
audio_sources = [
command = [
filter_parts = []
labels = []
⋮----
@pytest.mark.integration
def test_e2e_four_tools_j_cut(tmp_path: Path, ffmpeg: str) -> None
⋮----
video = tmp_path / "entrada com espaços.mp4"
⋮----
work = tmp_path / "work"
exports = tmp_path / "exports"
⋮----
async def _run() -> tuple[dict, dict, dict, dict, dict, dict]
⋮----
analyze = await client.call_tool(
cached = await client.call_tool(
page = await client.call_tool(
transcript = await client.call_tool(
plan = await client.call_tool(
export = await client.call_tool(
⋮----
progress = json.loads((work / "progress.json").read_text(encoding="utf-8"))
⋮----
stem = "entrada com espaços"
````

## File: mcp_registry.json
````json
{
  "schema_version": 1,
  "packages": [
    {
      "name": "vf-core",
      "path": "vf-core",
      "extras": [
        "asr",
        "vision"
      ],
      "health_entry": "vf-core"
    },
    {
      "name": "vf-cut",
      "path": "vf-cut",
      "extras": [
        "align"
      ],
      "health_entry": "vf-cut"
    },
    {
      "name": "vf-captions",
      "path": "vf-captions",
      "extras": [
        "asr",
        "align"
      ],
      "health_entry": "vf-captions"
    },
    {
      "name": "vf-broll",
      "path": "vf-broll",
      "extras": [],
      "health_entry": "vf-broll"
    },
    {
      "name": "vf-audio",
      "path": "vf-audio",
      "extras": [],
      "health_entry": "vf-audio"
    },
    {
      "name": "vf-shorts",
      "path": "vf-shorts",
      "extras": [],
      "health_entry": "vf-shorts"
    },
    {
      "name": "vf-motion",
      "path": "vf-motion",
      "extras": [
        "matte"
      ],
      "health_entry": "vf-motion"
    }
  ],
  "mcps": [
    {
      "name": "vf-cut",
      "project": "vf-cut",
      "extras": [
        "align"
      ],
      "entry": "vf-cut-mcp",
      "guide": "vf-cut/AGENTS.md"
    },
    {
      "name": "vf-captions",
      "project": "vf-captions",
      "extras": [
        "asr",
        "align"
      ],
      "entry": "vf-captions-mcp",
      "guide": "vf-captions/AGENTS.md"
    },
    {
      "name": "vf-broll",
      "project": "vf-broll",
      "extras": [],
      "entry": "vf-broll-mcp",
      "guide": "vf-broll/AGENTS.md"
    },
    {
      "name": "vf-audio",
      "project": "vf-audio",
      "extras": [],
      "entry": "vf-audio-mcp",
      "guide": "vf-audio/AGENTS.md"
    },
    {
      "name": "vf-shorts",
      "project": "vf-shorts",
      "extras": [],
      "entry": "vf-shorts-mcp",
      "guide": "vf-shorts/AGENTS.md"
    },
    {
      "name": "vf-motion",
      "project": "vf-motion",
      "extras": [
        "matte"
      ],
      "entry": "vf-motion-mcp",
      "guide": "vf-motion/AGENTS.md"
    }
  ],
  "profiles": {
    "all": [
      "vf-cut",
      "vf-captions",
      "vf-broll",
      "vf-audio",
      "vf-shorts",
      "vf-motion"
    ],
    "youtube": [
      "vf-cut",
      "vf-captions",
      "vf-broll",
      "vf-audio",
      "vf-motion"
    ],
    "shorts": [
      "vf-cut",
      "vf-captions",
      "vf-broll",
      "vf-audio",
      "vf-shorts"
    ],
    "minimal": [
      "vf-cut",
      "vf-captions"
    ]
  },
  "recipes": [
    {
      "name": "teste-completo",
      "source": "recipes/teste_completo.md",
      "description": "Executa teste completo de todos os MCPs instalados sobre o video na pasta raiz"
    },
    {
      "name": "decupar",
      "source": "recipes/decupar.md",
      "description": "Decupa o video da pasta raiz em modo 2b sem gerar MP4"
    },
    {
      "name": "youtube",
      "source": "recipes/youtube.md",
      "description": "Monta o video longo completo em um unico kdenlive cumulativo"
    },
    {
      "name": "shorts",
      "source": "recipes/shorts.md",
      "description": "Cria 3 Shorts 9:16 distintos a partir do video longo"
    },
    {
      "name": "paula-simples",
      "source": "recipes/paula_simples.md",
      "description": "Video longo limpo so com voz, camera hibrida e legendas smart contidas"
    },
    {
      "name": "paula-full",
      "source": "recipes/paula_full.md",
      "description": "Video longo completo com B-roll denso, camera hibrida e legendas frequentes"
    },
    {
      "name": "dark-channel",
      "source": "recipes/dark_channel.md",
      "description": "Video faceless com B-roll cobrindo 100% e hide_v1, aceita audio puro"
    },
    {
      "name": "tech-demo",
      "source": "recipes/tech_demo.md",
      "description": "Demo tecnica com graficos de codigo e camera semantica"
    },
    {
      "name": "news-rapido",
      "source": "recipes/news_rapido.md",
      "description": "Video de noticias agil com camera hibrida e legendas frequentes"
    },
    {
      "name": "aula-limpa",
      "source": "recipes/aula_limpa.md",
      "description": "Aula direta so com voz tratada e capitulos para publicar"
    },
    {
      "name": "short-viral",
      "source": "recipes/short_viral.md",
      "description": "Short viral de apresentador com camera ativa e B-rolls rapidos"
    },
    {
      "name": "short-demo",
      "source": "recipes/short_demo.md",
      "description": "Short tecnico com tela embaixo e cards de codigo"
    },
    {
      "name": "short-split-broll",
      "source": "recipes/short_split_broll.md",
      "description": "Short dividido com B-roll rotativo na metade inferior"
    },
    {
      "name": "short-dark",
      "source": "recipes/short_dark.md",
      "description": "Short faceless com B-roll cobrindo 100% do video"
    }
  ]
}
````

## File: repomix.src.config.json
````json
{
  "$schema": "https://repomix.com/schema/repomix-config.json",
  "input": {
    "maxFileSize": 1048576
  },
  "output": {
    "filePath": "releases/repomix-vf-studio-v3.7.0-src.md",
    "style": "markdown",
    "compress": true,
    "headerText": "# vf-studio — repomix src-only (codigo-fonte completo, sem testes)"
  },
  "include": [
    "*/src/**/*.py",
    "tools/*.py",
    "recipes/*.md",
    "channels/*.json",
    "themes/*.json",
    "docs/*.md",
    "mcp_registry.json",
    "*/AGENTS.md"
  ],
  "ignore": {
    "useDefaultPatterns": true,
    "useGitignore": true,
    "customPatterns": [
      "**/tests/**",
      "releases/**",
      "TesteRapido/**",
      ".venv/**"
    ]
  },
  "security": {
    "enableSecurityCheck": true
  }
}
````

## File: recipes/dark_channel.md
````markdown
# DarkChannel — `/dark-channel`

Formato faceless: a filmagem principal nunca aparece (`hide_v1`) e
B-roll cobre 100% da timeline. Aceita `.mp4` **ou áudio puro**
(`.wav`, `.mp3`, `.m4a`, `.flac`, `.ogg`) na pasta raiz — áudio puro
vira canvas preto no `vf-cut`, sem gerar MP4.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/dark-channel` ou peça *"monta o vídeo DarkChannel a
partir do arquivo na pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: `channel_profile="dark_channel"`
   (`hide_v1=True` gravado no `JobState`), `align_scope="all_kept"`;
   `cut_locate_phrase` para trims e `vf-core script` para leitura.
2. **B-roll (`vf-broll`)**: modo `full_cover` — blocos contínuos de
   4–8 s de `0.0` até o fim (gap 0, `transition="cut"` entre
   blocos, sem flash preto), misto vídeo+imagem trocando a cada
   bloco, `source_mode="auto"`, queries visuais de 2–4 palavras;
   confira o `_dados/revisao/broll_candidates.html` e exija
   `dark_channel_black_gaps == 0` e
   `dark_channel_coverage_pct >= 99.0` na validação.
3. **Áudio (`vf-audio`)**: voz `broadcast` normalizada, música
   ducked contínua e SFX sutis nas trocas de B-roll.
4. **Legendas (`vf-captions`)**: `smart` a 3 por 45 s
   (`smart_captions_per_min=4.0`, janela 45 s), `editorial_gold`,
   `allow_over_broll=True` e zero piscar; `caption_size="media"`,
   `caption_position="bottom"`.
5. **Validação (`vf-core`)**: `validate-project --summary`,
   `qa-sheet` e `dashboard` (a V1 fica vazia de propósito: fundo
   preto sob o B-roll, com a A1 decupada intacta).

## Entrega

Mostre o `.kdenlive` final único e confirme que nenhuma filmagem
principal aparece; pergunte pelo render opt-in só no fim.

## Organização final

Rode `vf-core organize-output <pasta-do-projeto>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `qa_contact_sheet.png` (confirme
zero frames pretos e B-roll 100% preenchido) antes do relatório.
 Validação bloqueante: `vf-core validate-project --summary` retorna `ok=false` se `dark_channel_black_gaps > 0` ou a cobertura ficar abaixo de 99% — corrija os gaps antes de entregar. No modo `smart`, `smart_captions_per_min=4.0` do perfil persegue o alvo de ~3 momentos por 45 s (densidade real, não teto).

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: recipes/news_rapido.md
````markdown
# News Rápido — `/news-rapido`

Vídeo de notícias ágil: cortes secos, câmera híbrida constante,
identidade de notícia e legendas frequentes.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/news-rapido` ou peça *"monta o vídeo de notícias rápido
a partir do vídeo na pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: `channel_profile="news_rapido"`,
   `align_scope="all_kept"`; `vf-core script` para o roteiro e
   `cut_locate_phrase` para cortes exatos. Depois do export,
   `vf-core scene-map <job_state>` uma vez.
2. **B-roll (`vf-broll`)**: modo `sparse`, 1–2 slots a cada 45 s
   nas viradas de tema, `source_mode="auto"`, queries visuais de
   2–4 palavras (confira o `_dados/revisao/broll_candidates.html`).
3. **Motion (`vf-motion`)**: os 6 `camera_fx` em modo `hybrid` (`motion_apply(..., background=True)` + polling `motion_status`)
   (`zoom_in`, `zoom_out`, `drop_in`, `drop_out`,
   `drop_in_slow_zoom_out`, `slow_zoom_in_drop_out`) + cards de
   identidade (`lower_third`, `quote_card`, `kpi_counter`).
4. **Áudio (`vf-audio`)**: voz normalizada, cama curta ducked e
   SFX de transição nas viradas.
5. **Legendas (`vf-captions`)**: `smart` a 3–4/min,
   `allow_over_broll=True`, zero piscar; `caption_size="media"`,
   `caption_position="bottom"`.
6. **Validação (`vf-core`)**: `validate-project --summary`,
   `qa-sheet` e `dashboard`.

## Entrega

Mostre o `.kdenlive` final único e o relatório de validação;
render opt-in só se pedirem.

## Organização final

Rode `vf-core organize-output <pasta-do-projeto>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `qa_contact_sheet.png` (confirme
enquadramento, B-roll, gráficos e legibilidade das legendas) antes do relatório.

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: recipes/short_dark.md
````markdown
# Short Dark — `/short-dark`

Short faceless: nenhuma filmagem principal em tela — B-roll
vertical cobre 100% do Short sobre a narração decupada.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/short-dark` ou peça *"corta um short dark faceless do
vídeo ou do job DarkChannel"*.

## Fluxo

1. **Ganchos**: `shorts_suggest_hooks(max_hooks=5)` sobre o job
   (aceita job DarkChannel com `hide_v1=True`).
2. **B-roll (`vf-broll`)**: selecione mídias de 3–5 s para
   cobrir 100% do Short (queries visuais de 2–4 palavras;
   confira o `_dados/revisao/broll_candidates.html`).
3. **Short (`vf-shorts`)**:
   `shorts_create(layout="faceless_broll",
   bottom_media_paths=[...])` — V1 sem clips, V2 1080×1920 em
   `cover` trocando a cada 3–5 s, A1 preservada.
   Em `screen_speaker_split`, a V1 faz close-up no rosto do apresentador
   via `qtblend` puro e a V2 usa tela em zoom 1080×960 pré-cortada longe
   da facecam, sem vazamento.
4. **Áudio (`vf-audio`)**: música ducked contínua + SFX nas
   trocas de B-roll.
5. **Legendas (`vf-captions`)**: `mode="full"` em `lower_third`,
   zero piscar, reuso CTC propagado pelo Short;
   `caption_size="grande"`, `caption_position="lower_third"`, com
   vários B-rolls distintos (sem loop excessivo).

6. **QA pós-legenda**: rode `vf-core qa-sheet
   <pasta-do-short>/short_XX.kdenlive --output-dir
   <pasta-do-short> --job-state <job_state_path>` (grid multi-frame
   9:16 com legendas e enquadramento em
   `_dados/relatorios/qa_contact_sheet.png`) e inspecione
   visualmente antes do relatório.

## Entrega

Mostre o `short_XX.kdenlive` (V1 vazia de propósito), a contact
sheet e o `SHORTS_UPLOAD.md`.

## Organização final

Rode `vf-core organize-output <pasta-do-projeto>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png` (confirme B-roll 100% preenchido e zero frames pretos).

`audio_apply`, `broll_apply`, `motion_apply` e `captions_generate` herdam automaticamente o `short_XX.kdenlive` do `JobState` do Short (sem exigir `project_name`).

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: recipes/short_demo.md
````markdown
# Short Demo — `/short-demo`

Short técnico com apresentador em cima e tela embaixo, cards de
código/prompt e legendas na faixa segura.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/short-demo` ou peça *"corta um short de demo técnica do
vídeo na pasta raiz"*.

## Fluxo

1. **Ganchos**: `shorts_suggest_hooks(max_hooks=5)`; escolha um
   trecho que mostre tela/código.
2. **Short (`vf-shorts`)**:
   `shorts_create(layout="screen_speaker_split")` com
   `generate_qa_sheet=True` (V1 em close-up fechado no rosto do
   apresentador via `qtblend` puro, sem `avfilter.crop`; V2 com a tela
   em zoom em clipes `.mkv` 1080×960 pré-cortados longe da facecam —
   zero vazamento do apresentador).
3. **Motion (`vf-motion`)**: 1–2 cards técnicos (`prompt_card` ou
   `terminal_command`) ancorados por frase via
   `motion_locate_phrase`.
4. **Áudio (`vf-audio`)**: voz `broadcast` + música baixa ducked.
5. **Legendas (`vf-captions`)**: `mode="full"` em `lower_third` (faixa segura), zero piscar, reuso CTC do Short;
   `caption_size="grande"`, `caption_position="lower_third"`.

6. **QA pós-legenda**: rode `vf-core qa-sheet
   <pasta-do-short>/short_XX.kdenlive --output-dir
   <pasta-do-short> --job-state <job_state_path>` (grid multi-frame
   9:16 com legendas e enquadramento em
   `_dados/relatorios/qa_contact_sheet.png`) e inspecione
   visualmente antes do relatório.

## Entrega

Mostre o `short_XX.kdenlive`, a contact sheet e o
`SHORTS_UPLOAD.md`; render só sob pedido.

## Organização final

Rode `vf-core organize-output <pasta-do-projeto>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png` (confirme apresentador centralizado sem duplo-crop).

`audio_apply`, `broll_apply`, `motion_apply` e `captions_generate` herdam automaticamente o `short_XX.kdenlive` do `JobState` do Short (sem exigir `project_name`).

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: recipes/short_split_broll.md
````markdown
# Short Split B-roll — `/short-split-broll`

Short dividido: apresentador em cima e B-roll rotativo embaixo,
trocando a cada 4–6 segundos durante todo o Short.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/short-split-broll` ou peça *"corta um short split com
B-rolls do vídeo na pasta raiz"*.

## Fluxo

1. **Ganchos**: `shorts_suggest_hooks(max_hooks=5)`.
2. **B-roll (`vf-broll`)**: selecione 4–8 mídias verticais (ou
   cortáveis em `cover`) coerentes com o tema e confira o
   `_dados/revisao/broll_candidates.html`; queries visuais de 2–4 palavras.
3. **Short (`vf-shorts`)**:
   `shorts_create(layout="split_screen")` **sem** `bottom_media_paths`
   carrega automaticamente os B-rolls aprovados do `broll.json` do
   `job_state` pai (sem montar caminhos manuais; `bottom_media_paths`
   explícito continua respeitado) — a metade inferior roda as mídias
   em sequência a cada 4–6 s cobrindo o Short inteiro.
   Em `screen_speaker_split`, a V1 faz close-up no rosto do apresentador
   via `qtblend` puro e a V2 usa tela em zoom 1080×960 pré-cortada longe
   da facecam, sem vazamento.
4. **Áudio (`vf-audio`)**: música ducked + SFX sutis nas trocas
   de B-roll.
5. **Legendas (`vf-captions`)**: `mode="full"` respeitando a
   divisória (split), zero piscar; `caption_size="grande"`,
   `caption_position="lower_third"`, com vários B-rolls distintos
   em `bottom_media_paths` (sem loop excessivo).

6. **QA pós-legenda**: rode `vf-core qa-sheet
   <pasta-do-short>/short_XX.kdenlive --output-dir
   <pasta-do-short> --job-state <job_state_path>` (grid multi-frame
   9:16 com legendas e enquadramento em
   `_dados/relatorios/qa_contact_sheet.png`) e inspecione
   visualmente antes do relatório.

## Entrega

Mostre o `short_XX.kdenlive`, a contact sheet e o
`SHORTS_UPLOAD.md`; pergunte pelo render opt-in no fim.

## Organização final

Antes de organizar, rode `vf-core organize-output <pasta-de-saida> --dry-run`
para conferir `would_move`/`kept_root`/`protected_skipped`; **nunca** rode
`organize-output` na pasta raiz do workspace. Depois rode
`vf-core organize-output <pasta-de-saida>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png` (confirme apresentador centralizado sem duplo-crop).

`audio_apply`, `broll_apply`, `motion_apply` e `captions_generate` herdam automaticamente o `short_XX.kdenlive` do `JobState` do Short (sem exigir `project_name`). A rotação de `bottom_media_paths` é proporcional automática (janela de 4–6 s; cada mídia é preparada uma vez e reutilizada nos loops; mídia não exibida gera o warning `short_bottom_media_unused`).

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: vf-captions/src/vf_captions/presets.py
````python
"""Caption style presets for 16:9 and 9:16 Kdenlive projects."""
⋮----
ASS_COLOR_PATTERN = r"^&H[0-9A-Fa-f]{8}$"
⋮----
class CaptionStylePreset(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid", frozen=True)
⋮----
name: str = Field(min_length=1)
orientation: Literal["16:9", "9:16"]
width: int = Field(gt=0)
height: int = Field(gt=0)
font_name: str = Field(min_length=1)
font_size: int = Field(gt=0)
bold: bool = False
uppercase: bool = False
primary_ass_color: str = Field(pattern=ASS_COLOR_PATTERN)
active_ass_color: str = Field(pattern=ASS_COLOR_PATTERN)
outline_ass_color: str = Field(
back_ass_color: str = Field(
active_scale_pct: int = Field(default=108, ge=100, le=120)
animate_pop: bool = True
description: str = ""
font_fallbacks: tuple[str, ...] = ()
border_style: int = Field(default=1, ge=1, le=3)
outline: float = Field(default=2.0, ge=0.0)
shadow: float = Field(default=1.0, ge=0.0)
alignment: int = Field(default=2, ge=1, le=9)
margin_v: int = Field(default=76, ge=0)
margin_l: int = Field(default=140, ge=0)
margin_r: int = Field(default=140, ge=0)
max_words_per_line: int = Field(default=6, gt=0)
max_lines: int = Field(default=2, gt=0)
max_chars_per_line: int = Field(default=42, gt=0)
⋮----
PRESETS: dict[str, CaptionStylePreset] = {
⋮----
portrait = orientation == "9:16"
⋮----
max_lines = 1
outline = min(float(outline), 6.0)
active_scale = 100
⋮----
active_scale = min(int(active_scale), 106)
⋮----
ELEGANT_PRESETS: dict[
⋮----
CAPTION_SIZE_SCALES: dict[CaptionSize, float] = {
⋮----
"""Scale a preset for a caption size and vertical position.

    ``pequena``/``bottom`` returns the preset untouched (name
    included, 100% compatible); other combinations scale font,
    outline and line budgets proportionally and suffix the ASS
    style name deterministically as ``{name}_{size}_{position}``.
    """
⋮----
portrait = preset.orientation == "9:16"
update: dict[str, object] = {
⋮----
"""Recolor the active word and prefer the theme caption font."""
fallbacks = [theme.caption_font] + [
⋮----
orientation: Literal["16:9", "9:16"] = (
⋮----
preset_name = (
elegant = ELEGANT_PRESETS.get(preset_name)
⋮----
presets: list[CaptionStylePreset] = []
⋮----
_FONT_ALIASES = {
⋮----
def _font_roots() -> list[Path]
⋮----
home = Path.home()
⋮----
@lru_cache(maxsize=1)
def _installed_font_keys() -> frozenset[str]
⋮----
keys: set[str] = set()
⋮----
def _font_available(name: str, installed: Collection[str]) -> bool
⋮----
key = name.casefold().replace(" ", "").replace("-", "")
aliases = _FONT_ALIASES.get(key, (key,))
⋮----
installed = _installed_font_keys()
⋮----
def preset_fonts_status() -> dict[str, bool]
⋮----
names = {
````

## File: vf-core/src/vf_core/ffmpeg.py
````python
"""Safe FFmpeg/ffprobe primitives and media probing."""
⋮----
FFMPEG_INSTALL_HINT = (
⋮----
class CoreMediaError(RuntimeError)
⋮----
"""Raised when a media tool or media file cannot be used."""
⋮----
class MediaProbe(BaseModel)
⋮----
"""Metadata extracted from a media file by ffprobe."""
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
path: str = Field(min_length=1)
duration_sec: float = Field(ge=0.0)
width: int = Field(default=0, ge=0)
height: int = Field(default=0, ge=0)
fps_num: int = Field(default=0, ge=0)
fps_den: int = Field(default=1, gt=0)
total_frames: int = Field(default=0, ge=0)
has_video: bool = False
has_audio: bool = False
sample_rate: int = Field(default=0, ge=0)
channels: int = Field(default=0, ge=0)
bit_rate: int = Field(default=0, ge=0)
audio_bit_rate: int = Field(default=0, ge=0)
rotation: int = 0
display_width: int = Field(default=0, ge=0)
display_height: int = Field(default=0, ge=0)
video_stream_index: int = -1
audio_stream_index: int = -1
video_codec: str = ""
audio_codec: str = ""
pix_fmt: str = ""
file_size: int = Field(default=0, ge=0)
⋮----
def find_ffmpeg() -> str
⋮----
path = shutil.which("ffmpeg")
⋮----
def find_ffprobe() -> str
⋮----
path = shutil.which("ffprobe")
⋮----
def _command_preview(argv: list[str], limit: int = 500) -> str
⋮----
text = " ".join(argv)
⋮----
def _stderr_tail(text: str, lines: int = 15) -> str
⋮----
def _with_stdin_guards(argv: list[str]) -> list[str]
⋮----
command = list(argv)
executable = Path(command[0]).name.lower()
guards = ["-nostdin", "-hide_banner", "-nostats"]
⋮----
guards = ["-hide_banner"]
missing = [guard for guard in guards if guard not in command]
⋮----
def kill_process_tree(process: subprocess.Popen[Any] | None) -> None
⋮----
"""Kill a process tree; safe for ``None`` or finished processes."""
⋮----
except Exception:  # noqa: BLE001 - best-effort cleanup
⋮----
_kill_process_tree = kill_process_tree
⋮----
command = _with_stdin_guards(argv)
preview = _command_preview(command)
popen_kwargs: dict[str, object] = {
⋮----
process = subprocess.Popen(
⋮----
**popen_kwargs,  # type: ignore[arg-type]
⋮----
deadline = time.monotonic() + timeout
stdout = ""
stderr = ""
⋮----
remaining = deadline - time.monotonic()
⋮----
completed = subprocess.CompletedProcess(
⋮----
tail = _stderr_tail(completed.stderr or "")
⋮----
@lru_cache(maxsize=1)
def _supports_filter_complex_file() -> bool
⋮----
ffmpeg = find_ffmpeg()
⋮----
completed = run_ffmpeg_safe(
⋮----
directory = Path(work_dir)
⋮----
script_path = directory / name
temporary = script_path.with_name(
⋮----
source = Path(tmp_path)
target = Path(target_path)
⋮----
candidates = [target]
⋮----
delays = (0.02, 0.05, 0.10, 0.20, 0.40)
⋮----
# The real target gets a Windows-lock retry before falling
# back to suffixed names; suffixed candidates try once.
max_attempts = len(delays) + 1 if candidate_index == 0 else 1
⋮----
def _as_float(value: object, default: float = 0.0) -> float
⋮----
parsed = float(value)  # type: ignore[arg-type]
⋮----
def _as_int(value: object, default: int = 0) -> int
⋮----
return int(value)  # type: ignore[arg-type]
⋮----
def _parse_rate(value: object) -> tuple[int, int]
⋮----
text = str(value or "").strip()
⋮----
numerator = _as_int(numerator_text)
denominator = _as_int(denominator_text, 1)
⋮----
numerator = _as_int(text)
⋮----
def probe_webm_has_alpha(path: str | Path) -> bool
⋮----
"""True only for VP9a-style WebM with a real transparent frame.

    Requires the ``alpha_mode=1`` stream tag (or an alpha pixel
    format) from ffprobe *and* one frame decoded with ``libvpx-vp9``
    (the native VP9 decoder drops alpha) whose alpha channel is not
    fully opaque. Missing/corrupt files return ``False``.
    """
⋮----
source = Path(path).expanduser().resolve()
⋮----
ffprobe = find_ffprobe()
⋮----
payload = json.loads(completed.stdout)
streams = payload.get("streams") if isinstance(payload, dict) else None
⋮----
video_stream = next(
⋮----
width = _as_int(video_stream.get("width"))
height = _as_int(video_stream.get("height"))
⋮----
tags = video_stream.get("tags")
tag_ok = (
pix_fmt = str(video_stream.get("pix_fmt") or "")
⋮----
tag_ok = pix_fmt.startswith(
⋮----
decode_kwargs: dict[str, Any] = {
⋮----
decoded = subprocess.run(
⋮----
expected = width * height * 4
⋮----
alpha = np.frombuffer(
⋮----
def probe_media(path: str | Path) -> MediaProbe
⋮----
source = Path(path).resolve()
⋮----
streams = payload.get("streams", [])
format_info = payload.get("format", {})
⋮----
streams = []
⋮----
format_info = {}
video = next(
audio = next(
⋮----
duration = _as_float(format_info.get("duration"))
⋮----
duration = _as_float(video.get("duration"))
⋮----
duration = _as_float(audio.get("duration"))
⋮----
width = 0
height = 0
fps_num = 0
fps_den = 1
total_frames = 0
video_stream_index = -1
video_codec = ""
pix_fmt = ""
⋮----
width = _as_int(video.get("width"))
height = _as_int(video.get("height"))
⋮----
total_frames = _as_int(video.get("nb_frames"))
⋮----
total_frames = int(round(duration * fps_num / fps_den))
video_stream_index = _as_int(video.get("index"), -1)
video_codec = str(video.get("codec_name") or "")
pix_fmt = str(video.get("pix_fmt") or "")
⋮----
sample_rate = _as_int(audio.get("sample_rate"), 0) if audio else 48000
⋮----
sample_rate = 48000
channels = _as_int(audio.get("channels"), 0) if audio else 0
audio_stream_index = _as_int(audio.get("index"), -1) if audio else -1
audio_codec = str(audio.get("codec_name") or "") if audio else ""
audio_bit_rate = _as_int(audio.get("bit_rate"), 0) if audio else 0
⋮----
file_size = _as_int(format_info.get("size"), 0)
⋮----
file_size = source.stat().st_size
bit_rate = _as_int(format_info.get("bit_rate"), 0)
⋮----
bit_rate = _as_int(video.get("bit_rate"), 0)
⋮----
bit_rate = int(round(file_size * 8 / duration))
⋮----
rotation = 0
⋮----
_raw_rotation: Any = None
_tags = video.get("tags")
⋮----
_raw_rotation = _tags.get("rotate")
⋮----
_raw_rotation = _side.get("rotation")
⋮----
_degrees = int(round(float(_raw_rotation))) % 360
⋮----
_degrees = 0
rotation = (int(round(_degrees / 90.0)) % 4) * 90
⋮----
"""Wrap pure audio into a black-video ``.mkv`` (never ``.mp4``).

    Deterministic canvas for audio-only inputs: silent black video
    at the requested geometry plus the source audio (re-encoded to
    AAC), stopped at the audio end via ``-shortest``. Written to a
    UUID temp file and atomically replaced; the temp is always
    cleaned up in ``finally``.
    """
dest = Path(output_mkv).expanduser()
⋮----
source = Path(audio_path).expanduser()
⋮----
temporary = dest.with_name(
````

## File: vf-cut/src/vf_cut/__init__.py
````python
"""vf-cut: standalone AI rough-cut engine."""
⋮----
__version__ = "5.5.0"
````

## File: vf-cut/src/vf_cut/cli.py
````python
"""Thin command-line entrypoint for vf-cut."""
⋮----
# Suppress third-party import-time warnings (FastMCP/authlib below)
# before they can reach stderr; main() re-applies the same setup.
⋮----
from . import __version__  # noqa: E402
from .mcp_server import (  # noqa: E402
⋮----
def _json(value: object) -> str
⋮----
def _parse_json(value: str, label: str) -> Any
⋮----
text = value
⋮----
path = Path(value[1:])
⋮----
text = path.read_text(encoding="utf-8-sig")
⋮----
def _parse_json_items(value: str, label: str) -> list[Any]
⋮----
parsed = _parse_json(value, label)
⋮----
def _parse_output_names(values: list[str]) -> dict[str, str]
⋮----
names: dict[str, str] = {}
⋮----
def _build_parser() -> argparse.ArgumentParser
⋮----
parser = argparse.ArgumentParser(prog="vf-cut")
⋮----
subparsers = parser.add_subparsers(dest="command", required=True)
⋮----
health = subparsers.add_parser("health")
⋮----
transcript = subparsers.add_parser("transcript")
⋮----
analyze = subparsers.add_parser("analyze")
⋮----
plan = subparsers.add_parser("plan")
⋮----
export = subparsers.add_parser("export")
⋮----
reuse = subparsers.add_parser("reuse-or-status")
⋮----
locate = subparsers.add_parser("locate-phrase")
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
args = _build_parser().parse_args(argv)
⋮----
payload = _health_impl(
⋮----
payload = _transcript_impl(
⋮----
payload = _analyze_impl(
⋮----
payload = _reuse_or_status_impl(
⋮----
payload = _locate_phrase_impl(
⋮----
payload = _plan_impl(
⋮----
targets: list[ExportTarget] | None = (
payload = _export_impl(
⋮----
error_code = (
⋮----
error_code = "cli_error"
````

## File: vf-cut/src/vf_cut/planner_build.py
````python
"""Cut-plan construction: groups, padding, quantization and J/L cuts."""
⋮----
WORD_MARGIN_SAMPLES = int(0.04 * SAMPLE_RATE)
MIN_SEGMENT_FRAMES = 2
_STUB_MAX_DURATION_SEC = 0.65
_SUSPENDED_STUB_TOKENS = frozenset(
⋮----
@dataclass
class _HardCut
⋮----
start: int
end: int
reason: Literal["word", "discard", "range"]
⋮----
@dataclass
class _FrameSpan
⋮----
src_in: int
src_out: int
words: list[Word] = field(default_factory=list)
first_word: int = 0
last_word: int = 0
⋮----
@dataclass
class _Draft
⋮----
clip_id: str
src_in_frame: int
src_out_frame: int
tl_in_frame: int
tl_out_frame: int
audio_src_in: int
audio_src_out: int
audio_tl_in: int
audio_tl_out: int
first_word: int
last_word: int
applied_join_in: CutMode = "hard"
⋮----
def _clip(value: int, lower: int, upper: int) -> int
⋮----
pieces: list[tuple[int, int]] = []
⋮----
def _floor_frame(sample: int, fps_num: int, fps_den: int) -> int
⋮----
def _min_segment_frames(media: MediaInfo) -> int
⋮----
fps = media.fps_num / media.fps_den
required = math.ceil((MIN_SEGMENT_MS / 1000.0) * fps)
⋮----
def _ceil_frame(sample: int, fps_num: int, fps_den: int) -> int
⋮----
denominator = SAMPLE_RATE * fps_den
⋮----
drafts: list[_Draft] = []
timeline_cursor = 0
fps_num = media.fps_num
fps_den = media.fps_den
⋮----
duration_frames = frame_span.src_out - frame_span.src_in
timeline_in = timeline_cursor
timeline_out = timeline_cursor + duration_frames
audio_source_in = frame_to_sample(frame_span.src_in, fps_num, fps_den)
audio_timeline_in = frame_to_sample(timeline_in, fps_num, fps_den)
audio_timeline_out = frame_to_sample(timeline_out, fps_num, fps_den)
audio_source_out = audio_source_in + (audio_timeline_out - audio_timeline_in)
first_word = max(
last_word = max(
⋮----
timeline_cursor = timeline_out
⋮----
total = frame_to_sample(timeline_cursor, fps_num, fps_den)
⋮----
decisions: list[JoinDecision] = []
applied_count = 0
skipped_count = 0
clamped_count = 0
delta_base = cut_offset_ms * 48
crossfade = crossfade_ms * 48
media_samples = frame_to_sample(
⋮----
left = drafts[index]
right = drafts[index + 1]
boundary = left.audio_tl_out
⋮----
video_source_out = frame_to_sample(
video_source_in_next = frame_to_sample(
⋮----
delta = delta_base
reason = "ok"
⋮----
new_source_out = left.audio_src_out - delta
new_source_in_next = right.audio_src_in - delta
new_timeline_out = left.audio_tl_out - delta
⋮----
reason = "gap before next clip is smaller than offset"
⋮----
reason = "last word is too close to the cut"
⋮----
reason = "clip would be shorter than two fades"
⋮----
new_source_out = left.audio_src_out + delta
new_source_in_next = right.audio_src_in + delta
new_timeline_in_next = right.audio_tl_in + delta
⋮----
reason = "no source after clip"
⋮----
reason = "first word is too close to the cut"
⋮----
max_delta = min(
⋮----
delta = max(0, max_delta)
⋮----
kept = sorted(
gaps: list[tuple[int, int]] = []
cursor = 0
⋮----
cursor = max(cursor, end)
⋮----
removed: list[RemovedSegment] = []
⋮----
start_sample = frame_to_sample(start_frame, media.fps_num, media.fps_den)
end_sample = frame_to_sample(end_frame, media.fps_num, media.fps_den)
⋮----
reason = "trim"
⋮----
reason = cut.reason
⋮----
reason=reason,  # type: ignore[arg-type]
⋮----
gaps: list[LongSilentGap] = []
⋮----
duration = (
⋮----
edit_samples = 0
⋮----
source_out = frame_to_sample(
⋮----
timeline_in = frame_to_sample(
timeline_out = frame_to_sample(
⋮----
clips_path = work / "clips.json"
payload: object | None = None
⋮----
payload = json.loads(clips_path.read_text(encoding="utf-8-sig"))
⋮----
payload = raw_transcript.get("clips")
⋮----
raw_clips = payload.get("clips") if isinstance(payload, dict) else payload
⋮----
candidate_tokens = _clip_text_tokens(candidate.text)
keeper_tokens = _clip_text_tokens(keeper.text)
⋮----
similarity = SequenceMatcher(
⋮----
known = {clip.clip_id for clip in clips}
dropped = {
⋮----
confirmed = {
⋮----
auto_retakes = 0
auto_retake_ids: set[int] = set()
⋮----
groups: dict[int, list[AtomicClip]] = {}
⋮----
ordered = sorted(members, key=lambda item: item.start_sample)
keeper = ordered[-1]
⋮----
auto_hallucinations = sum(
⋮----
ordered = sorted(clips, key=lambda item: (item.start_sample, item.clip_id))
groups: list[list[object]] = []
last_kept_index: int | None = None
⋮----
previous_group = groups[-1]
previous_clip = previous_group[2][-1]  # type: ignore[index]
between_dropped = any(
gap = clip.start_sample - previous_clip.end_sample
⋮----
previous_group[2].append(clip)  # type: ignore[union-attr]
last_kept_index = index
⋮----
intervals: list[tuple[int, int, list[AtomicClip]]] = []
pad_before = pad_before_ms * SAMPLE_RATE // 1000
pad_after = pad_after_ms * SAMPLE_RATE // 1000
pad_total = pad_before + pad_after
pause_budget = max_pause_ms * SAMPLE_RATE // 1000
ordered = list(all_clips_ordered or ())
dropped = set(dropped_ids or ())
positions = {
⋮----
start = int(group[0])
end = int(group[1])
members = list(group[2])  # type: ignore[arg-type]
previous_neighbor: AtomicClip | None = None
next_neighbor: AtomicClip | None = None
⋮----
first_pos = positions.get(members[0].clip_id)
last_pos = positions.get(members[-1].clip_id)
⋮----
previous_neighbor = ordered[first_pos - 1]
⋮----
next_neighbor = ordered[last_pos + 1]
⋮----
previous_end = previous_neighbor.end_sample
⋮----
previous_end = 0
⋮----
previous_end = int(groups[index - 1][1]) if index > 0 else 0
⋮----
next_start = next_neighbor.start_sample
⋮----
next_start = media_samples
⋮----
next_start = (
left_gap = max(0, start - previous_end)
right_gap = max(0, next_start - end)
⋮----
left = 0
⋮----
left = min(pad_before, start)
⋮----
left = min(pad_before, left_gap // 2)
⋮----
right = 0
⋮----
right = min(pad_after, media_samples - end)
⋮----
right = min(pad_after, right_gap // 2)
neighbor_dropped = bool(
⋮----
extra = pause_budget - pad_total
⋮----
left_room = max(0, start - left)
⋮----
left_room = max(0, left_gap // 2 - left)
left_extra = min(extra // 2, left_room)
⋮----
right_room = max(0, media_samples - end - right)
⋮----
right_room = max(0, right_gap // 2 - right)
⋮----
sample_ranges = [item.to_samples() for item in ranges]
result: list[tuple[int, int, list[AtomicClip]]] = []
⋮----
fragments = [(start, end)]
⋮----
next_fragments: list[tuple[int, int]] = []
⋮----
fragments = next_fragments
⋮----
"""Align trim (or all kept) clips; dry-run reads cache only."""
planning_clips = list(loaded_clips)
aligned_clip_ids: list[int] = []
aligner_error: str | None = None
hf_rms = None
skipped_tokenless: list[int] = []
align_ids = {
⋮----
_skip_kwargs: dict[str, Any] = {}
⋮----
_params = _inspect.signature(
⋮----
_skip_kwargs = {"skipped_out": skipped_tokenless}
⋮----
_skip_kwargs = {}
⋮----
wav_path = work / "analysis_16k.wav"
⋮----
audio_16k = load_wav_16k_float32(wav_path)
hf_rms = compute_hf_rms_db_10ms(audio_16k)
⋮----
aligner_error = (
⋮----
cache_entries = aligner._read_cache(
⋮----
model_id = aligner.ALIGNER_MODELS.get(
aligned_clip_ids = [
⋮----
def _load_verify_cache(work: Path, plan: CutPlan) -> Any | None
⋮----
"""Reuse a cached verify summary when the plan signature matches."""
report_path = Path(work) / "verify_report.json"
⋮----
payload = json.loads(
summary = VerifySummary.model_validate(payload)
except Exception:  # noqa: BLE001 - corrupt cache: full verify
⋮----
"""Parse one deterministic suggested action into drops + trim."""
drops = [
trim = None
clip_id = action.get("clip_id")
⋮----
excisions = [
trim = ClipTrim(
⋮----
def _remaining_clip_duration_sec(clip: AtomicClip) -> float
⋮----
duration = (clip.end_sample - clip.start_sample) / float(SAMPLE_RATE)
⋮----
word_span = (
duration = min(duration, max(0.0, word_span))
⋮----
def _is_trim_stub(clip: AtomicClip) -> bool
⋮----
words = clip.words
⋮----
tokens = [
⋮----
tokens = _clip_text_tokens(clip.text)
⋮----
def _trial_stub_clip_id(trial: Any, trim: Any) -> int | None
⋮----
clip_id = getattr(trim, "clip_id", None)
⋮----
"""Apply deterministic suggested actions with rollback (<=3 passes).

    Each pass first tries the whole batch in a single rebuild;
    only when the batch would introduce destructive warnings or a
    take-order inversion does it fall back to per-action trials
    with individual rollback.
    """
applied: list[dict[str, Any]] = []
cur_drop = list(base_drop)
cur_trims = list(base_trims)
⋮----
def _trial(drop: list[int], trims: list[Any]) -> Any | None
⋮----
trial = _build_clip_plan(
⋮----
parsed = [
⋮----
batch_drop = list(
batch_trims = [
batch_trial = _trial(batch_drop, batch_trims)
batch_has_stub = batch_trial is not None and any(
⋮----
build = batch_trial
cur_drop = batch_drop
cur_trims = batch_trims
⋮----
progressed = False
⋮----
trial_drop = list(dict.fromkeys([*cur_drop, *drops]))
trial_trims = [*cur_trims]
⋮----
trial = _trial(trial_drop, trial_trims)
⋮----
dropped_drop = list(
dropped_trims = [
dropped_trial = _trial(dropped_drop, dropped_trims)
⋮----
build = dropped_trial
cur_drop = dropped_drop
cur_trims = dropped_trims
⋮----
progressed = True
⋮----
build = trial
cur_drop = trial_drop
cur_trims = trial_trims
⋮----
"""Auto-apply safe actions, then CTC-align newly trimmed clips."""
build = _auto_apply_safe_actions(
⋮----
missing = sorted(
wav_path = Path(work) / "analysis_16k.wav"
⋮----
skipped_extra: list[int] = []
⋮----
rebuilt = _build_clip_plan(
⋮----
"""Run verify or reuse the signature-matched cache."""
⋮----
cached = (
⋮----
profile = resolve_profile(
⋮----
kept_ids = {
⋮----
confirm_drop_ids = {
known_ids = {clip.clip_id for clip in clips}
confirm_verify_ids = sorted(
manual_drop_ids = {
⋮----
working_by_id = {
forced_cut_samples: set[int] = set()
⋮----
clip = working_by_id.get(trim.clip_id)
⋮----
groups = _clip_groups(
⋮----
intervals = _clip_padded_intervals(
intervals = _subtract_clip_ranges(
⋮----
min_frames = _min_segment_frames(media)
frame_spans: list[_FrameSpan] = []
⋮----
src_in = _clip(
src_out = _clip(
⋮----
src_in_sample = frame_to_sample(
src_out_sample = frame_to_sample(
first_content = (
last_content = (
first_content = max(
last_content = max(
⋮----
base_crossfade_ms = profile.crossfade_ms
forced_fade_ms = max(base_crossfade_ms, FORCED_EDGE_FADE_MS)
forced_window = int(round(0.040 * SAMPLE_RATE))
segments: list[CutSegment] = []
⋮----
duration = draft.audio_tl_out - draft.audio_tl_in
fade_in_ms = base_crossfade_ms
fade_out_ms = base_crossfade_ms
⋮----
fade_in_ms = forced_fade_ms
⋮----
fade_out_ms = forced_fade_ms
fade_in = min(
fade_out = min(
⋮----
hard_cuts = [
⋮----
removed_segments = _removed_segments(media, drafts, hard_cuts)
long_silent_gaps = _long_silent_gaps(
⋮----
review_flags = _clip_review_flags(working_clips, kept_ids)
⋮----
destructive_drop_warnings = _destructive_drop_warnings(
broken_continuity_warnings = _broken_continuity_warnings(
protected_edges = sum(
offset_status = (
plan = CutPlan(
risky_cuts = audit_risky_cuts(
⋮----
plan = plan.model_copy(update={"risky_cuts": risky_cuts})
````

## File: vf-cut/tests/test_smoke.py
````python
def test_version() -> None
⋮----
def test_ffmpeg_is_available(ffmpeg: str) -> None
⋮----
def test_make_mp4_fixture(make_mp4: Callable[..., Path]) -> None
⋮----
media = make_mp4(seconds=1.0)
````

## File: vf-cut/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-cut"
version = "5.5.0"
description = "Standalone AI rough-cut engine with MCP tools"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "av>=11,<19",
    "fastmcp>=2.12,<3",
    "faster-whisper>=1.1",
    "numpy>=1.26",
    "nvidia-cublas-cu12>=12.4,<12.9.3; sys_platform == 'win32'",
    "nvidia-cudnn-cu12>=9.1; sys_platform == 'win32'",
    "pydantic>=2.8",
    "vf-core",
]

[project.optional-dependencies]
cuda = [
    "nvidia-cublas-cu12>=12.4,<12.9.3",
    "nvidia-cudnn-cu12>=9.1",
]
crisper = [
    "torch>=2.5",
    "transformers>=4.48",
]
align = [
    "torch>=2.5",
    "transformers>=4.48",
]

[project.scripts]
vf-cut = "vf_cut.cli:main"
vf-cut-mcp = "vf_cut.mcp_server:main"
vf-cut-benchmark = "vf_cut.benchmark:main"

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[[tool.uv.index]]
name = "pytorch-cu128"
url = "https://download.pytorch.org/whl/cu128"
explicit = true

[tool.uv.sources]
torch = { index = "pytorch-cu128" }
vf-core = { path = "../vf-core", editable = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_cut"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_cut/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that download models or run long FFmpeg jobs",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_cut"]
````

## File: repomix.config.json
````json
{
  "$schema": "https://repomix.com/schema/repomix-config.json",
  "input": {
    "maxFileSize": 1048576
  },
  "output": {
    "filePath": "releases/repomix-vf-studio-v3.7.0.md",
    "style": "markdown",
    "compress": true,
    "headerText": "# vf-studio — repomix consolidado (sem truncamento de src/)",
    "instructionFilePath": ""
  },
  "ignore": {
    "useDefaultPatterns": true,
    "useGitignore": true,
    "customPatterns": [
      "releases/**",
      "TesteRapido/**",
      ".venv/**",
      "vf-cut/tests/test_v1*.py",
      "vf-cut/tests/test_v2*.py",
      "vf-cut/tests/test_v3*.py"
    ]
  },
  "security": {
    "enableSecurityCheck": true
  }
}
````

## File: docs/CHANNELS.md
````markdown
# Perfis de canal (`ChannelProfile`)

Um `ChannelProfile` reúne os defaults editoriais de um canal:
tema visual, preset/modo de legendas, polimento de voz, ducking,
durações mínimas de música/B-roll, hint de posição do apresentador,
pastas locais de mídia e glossário padrão.

## Uso

```python
from vf_core import load_channel_profile

profile = load_channel_profile("bernardes_ai")
# profile.theme -> "bernardes_ai"
# profile.caption_preset -> "editorial_gold"
# profile.voice_polish -> "broadcast"
```

```bash
uv run vf-core profiles   # lista os perfis embutidos
```

## Precedência de carregamento

`load_channel_profile(name, profile_path=None, search_from=None)`:

1. `profile_path` explícito;
2. `<search_from>/channel_profile.json` (perfil do projeto);
3. `<raiz>/channels/<name>.json` (desta pasta);
4. preset embutido (`default`, `bernardes_ai`, `canal_principal`,
   `paula_simples`, `paula_full`, `dark_channel`, `tech_demo`,
   `news_rapido`, `aula_limpa`).

Nome desconhecido levanta `ValueError("unknown_channel_profile")`.
`broll_min_duration_sec > broll_max_duration_sec` levanta
`ValueError("invalid_broll_duration_bounds")`.

## Campos

| Campo | Default | Significado |
| --- | --- | --- |
| `theme` | `"default"` | `BrandTheme` do canal |
| `caption_preset` | `"yt_bold_karaoke"` | preset base de legendas |
| `caption_mode` | `"smart"` | modo de legendas |
| `caption_size` | `"media"` | tamanho da legenda (`pequena`/`media`/`grande`); Shorts 9:16 usam `grande` por padrão |
| `caption_position` | `"bottom"` | posição vertical (`bottom`/`lower_third`/`center`); Shorts 9:16 usam `lower_third` por padrão |
| `voice_polish` | `"clean"` | `"off"`, `"clean"` ou `"broadcast"` |
| `ducking_mode` | `"tight_adaptive"` | `"standard"` ou `"tight_adaptive"` |
| `music_min_duration_sec` | `60.0` | duração mínima preferida da cama |
| `broll_min/max_duration_sec` | `2.5` / `5.5` | pacing do B-roll |
| `speaker_x_hint` | `None` | posição inicial do apresentador (Shorts) |
| `local_music_dir` / `local_sfx_dir` | `""` | pastas locais curadas |
| `local_broll_dir` | `""` | pasta local de B-roll aprovado do canal |
| `smart_captions_per_min` / `_window_sec` | `None` / `60.0` | densidade smart de legendas |
| `captions_allow_over_broll` | `False` | legendas podem ficar sobre o B-roll |
| `camera_fx_enabled` / `_mode` / `_styles` | `True` / `"semantic"` / `[]` | câmera V1 do canal |
| `broll_coverage_mode` / `broll_slots_per_45s` | `"sparse"` / `2` | cobertura e ritmo do B-roll |
| `motion_graphics_enabled` | `True` | cards HTML de motion |
| `music_enabled` / `sfx_enabled` | `True` | cama musical e SFX |
| `hide_v1` | `False` | oculta a filmagem principal (DarkChannel) |
| `default_glossary` | `[]` | glossário padrão do `vf-cut` |

Padrão definitivo v3.5.0: vídeos longos 16:9 usam `caption_size="media"` e
`caption_position="bottom"` (default de todos os perfis); vídeos curtos
9:16 usam `caption_size="grande"` e `caption_position="lower_third"`
(portrait vence o perfil herdado), respeitando overrides explícitos.

## Perfis prontos

- `channels/bernardes_ai.json` — tema `bernardes_ai`, preset
  `editorial_gold`, voz `broadcast`.
- `channels/canal_principal.json` — tema `canal_principal`,
  preset `opus_punch`, voz `clean`, glossário inicial.
- `channels/paula_simples.json` — voz limpa, sem música/SFX,
  câmera híbrida e legendas contidas.
- `channels/paula_full.json` — B-roll denso, câmera híbrida,
  música/SFX e legendas frequentes sobre B-roll.
- `channels/dark_channel.json` — `hide_v1`, B-roll `full_cover`,
  sem câmera/gráficos, legendas a cada 45 s.
- `channels/tech_demo.json` — gráficos técnicos e câmera semântica.
- `channels/news_rapido.json` — ritmo rápido, câmera híbrida e
  cards de identidade.
- `channels/aula_limpa.json` — só voz `broadcast`, sem música/SFX.

Os JSONs são espelhos dos presets embutidos em
`vf_core.profiles` (paridade verificada por teste) e podem ser
copiados para `channel_profile.json` na pasta do projeto.

## Herança via `JobState` (barramento)

Passe `channel_profile` uma única vez (`cut_analyze`/`cut_export`);
ele é gravado em `JobState.channel_profile` e herdado pelos MCPs
seguintes sem repetição: `vf-broll` (durações de slot e
`local_broll_dir`), `vf-audio` (`voice_polish`/`ducking_mode`),
`vf-motion` (tema), `vf-captions` (preset/tema e
`caption_size`/`caption_position` quando não informados) e
`vf-shorts` (`speaker_x_hint`). Valor
explícito na chamada sempre vence o perfil; job antigo sem o
campo mantém os defaults. Após revisão de B-roll,
`broll_apply_review(..., refresh_downstream=True)` recalcula
áudio/legendas via `vf_core.refresh_downstream_stages`
(`vf-core refresh-downstream <job_state>`), sem imports entre
pacotes irmãos.
````

## File: recipes/short_viral.md
````markdown
# Short Viral — `/short-viral`

Short 9:16 de apresentador em tela cheia, com câmera ativa,
B-rolls rápidos e legendas cheias sem piscar.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/short-viral` ou peça *"corta um short viral do vídeo na
pasta raiz"*.

## Fluxo

1. **Ganchos**: `shorts_suggest_hooks(max_hooks=5)` e escolha o
   melhor gancho completo (sem terminar em conector suspenso).
2. **Short (`vf-shorts`)**: `shorts_create(layout="full_face")`;
   o tracking reutiliza o `scene_map.json` quando o job o trouxer.
   Em `screen_speaker_split`, a V1 faz close-up no rosto do apresentador
   via `qtblend` puro e a V2 usa tela em zoom 1080×960 pré-cortada longe
   da facecam, sem vazamento.
3. **B-roll (`vf-broll`)**: 2–3 inserções rápidas de 2–3 s
   posicionadas por `anchor_phrase`, como cutaway tela cheia de 2–3 s
   (antes do Motion, para o envelope filtrar `camera_fx` sob B-roll).
4. **Motion (`vf-motion`)**: `camera_fx` a cada 6–8 s nos
   trechos de ênfase do Short (confirme as frases com
   `motion_locate_phrase`).
5. **Áudio (`vf-audio`)**: música ducked + SFX sutis nas trocas.
6. **Legendas (`vf-captions`)**: `mode="full"`, preset
   `opus_punch`, zero piscar, reaproveitando o CTC embutido;
   `caption_size="grande"`, `caption_position="lower_third"`.
7. **QA pós-legenda**: rode `vf-core qa-sheet
   <pasta-do-short>/short_XX.kdenlive --output-dir
   <pasta-do-short> --job-state <job_state_path>` (grid multi-frame
   9:16 com legendas e enquadramento em
   `_dados/relatorios/qa_contact_sheet.png`) e inspecione
   visualmente antes do relatório.

## Entrega

Mostre o `short_XX.kdenlive`, o `qa_contact_sheet.png` e o
`SHORTS_UPLOAD.md`; render opt-in via `shorts_render` só se pedirem.

## Organização final

Rode `vf-core organize-output <pasta-do-projeto>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png` (apresentador
centralizado nos Shorts) antes do relatório.

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: vf-audio/src/vf_audio/cues.py
````python
"""Deterministic music-bed and SFX cue suggestion from timeline signals."""
⋮----
_NUMBER_RE = re.compile(r"\d")
_EDITORIAL_TERMS = {
⋮----
BASIC_SFX_CATEGORIES: tuple[SfxCategory, ...] = (
⋮----
SFX_TAXONOMY: dict[SfxCategory, dict[str, Any]] = {
⋮----
"""SFX anchors on real screen changes from the motion manifest."""
⋮----
anchors: list[tuple[float, float, SfxCategory, str, list[str]]] = []
last_end: float | None = None
⋮----
meta = asset.meta or {}
start = float(asset.start_sec)
template = str(meta.get("template") or "")
⋮----
category: SfxCategory = "whoosh" if basic_only else "shutter"
reason = "motion_perspective"
⋮----
category = "hit"
reason = "motion_kpi"
⋮----
category = "pop"
reason = "motion_graphic"
⋮----
category = "click"
⋮----
end_sec = float(asset.end_sec)
last_end = end_sec if last_end is None else max(last_end, end_sec)
fx_items = (motion_manifest.meta or {}).get("v1_camera_fx")
⋮----
effect = str(item.get("effect") or "")
⋮----
def _sentence_text(sentence: EditedSentence) -> str
⋮----
payload = json.loads(
⋮----
moments = payload.get("selected_moments")
⋮----
start = float(moment.get("start_sec", -1.0))
⋮----
chunks = payload.get("chunks")
⋮----
first = chunks[0]
⋮----
start = float(first.get("start_sec", -1.0))
⋮----
start = -1.0
⋮----
"""Approved V3 (z 15..25) windows that suppress B-roll."""
⋮----
windows: list[tuple[float, float]] = []
⋮----
"""Start of the largest free segment >= 2.0 s, or None."""
segments: list[tuple[float, float]] = [(start, end)]
⋮----
remaining: list[tuple[float, float]] = []
⋮----
segments = remaining
⋮----
kept = [seg for seg in segments if seg[1] - seg[0] >= 2.0]
⋮----
"""Suggest one music bed plus spaced SFX cues from timeline signals.

    With ``basic_only=True`` (default) SFX use only whoosh/click/pop/
    hit. When B-roll/motion manifests contain approved events, cues
    land exclusively on real visual-change anchors (never invented
    midpoints) and events before 0.5 s are ignored unless a V2/V3
    overlay actually starts there.
    """
⋮----
duration = float(transcript.edited_duration_sec)
⋮----
music = AudioCueSuggestion(
effective_max_sfx = max_sfx
last_broll_end: float | None = None
⋮----
proportional = max(4, min(16, int(duration // 45)))
effective_max_sfx = (
⋮----
ends = [
last_broll_end = max(ends) if ends else None
⋮----
sentences = sorted(
⋮----
text = _sentence_text(sentence)
start = float(sentence.edited_start_sec)
⋮----
tokens = {
⋮----
v3_windows = occupancy.intervals(tracks=("V3",))
⋮----
allowed_windows = [
⋮----
v3_windows = subtract_windows(v3_windows, allowed_windows)
⋮----
v3_windows = _v3_suppression_windows(motion_manifest)
⋮----
anchor_start = _free_segment_start(
⋮----
video_track = next(
⋮----
fps_num = base_timeline.profile.fps_num
fps_den = base_timeline.profile.fps_den
⋮----
moment = clip.timeline_in_frame * fps_den / fps_num
⋮----
# Uniform distribution: one cue per equal bucket across the whole
# timeline, so late buckets are never starved by dense early anchors.
# With visual manifests present, buckets without a real anchor
# stay empty: SFX only where the screen actually changes.
visual_starts: set[float] = set()
has_visual_events = False
⋮----
has_visual_events = True
⋮----
_visual_reasons = {
valid_anchors = [
accepted: list[tuple[float, float, SfxCategory, str, list[str]]] = []
fallback_categories: tuple[SfxCategory, ...] = (
⋮----
bucket_start = duration * bucket / effective_max_sfx
bucket_end = duration * (bucket + 1) / effective_max_sfx
in_bucket = [
def _bucket_rank(item: tuple) -> int
⋮----
reason = str(item[3])
⋮----
chosen: tuple[float, float, SfxCategory, str, list[str]] | None = None
⋮----
chosen = anchor
⋮----
midpoint = (bucket_start + bucket_end) / 2.0
⋮----
midpoint = max(
⋮----
chosen = (
⋮----
sfx_cues = [
````

## File: vf-audio/src/vf_audio/dialogue.py
````python
"""Dialogue loudness measurement for mode 2b without rendering video."""
⋮----
def _skipped_result() -> dict[str, Any]
⋮----
list_path = work_dir / "concat.txt"
lines = [
⋮----
"""Extract up to 16 A1 clips (with internal silences) in one spawn."""
inputs: list[str] = [ffmpeg, "-y", "-i", str(source)]
segments: list[tuple[int, float | None, float]] = []
cursor_frame = batch[0].timeline_in_frame
gap_input = 1
⋮----
gap_frames = clip.timeline_in_frame - cursor_frame
⋮----
gap_sec = gap_frames * fps_den / fps_num
silence_path = work_dir / f"batchgap{gap_position}.wav"
⋮----
start_sec = clip.source_in_frame * fps_den / fps_num
end_sec = start_sec + clip.duration_frames * fps_den / fps_num
⋮----
cursor_frame = clip.timeline_in_frame + clip.duration_frames
graph_parts: list[str] = []
⋮----
command = [
⋮----
"""Extract up to 16 (start, duration) slices in one ffmpeg spawn."""
⋮----
"""Measure A1 dialogue loudness and return a safe clamped gain."""
audio_track = next(
⋮----
source = Path(base_timeline.source_video).expanduser()
⋮----
source = (Path.cwd() / source).resolve()
⋮----
probe = probe_media(source)
⋮----
profile = base_timeline.profile
segments: list[tuple[float, float]] = []
remaining = float(max_sample_sec)
⋮----
take_frames = min(
take_sec = take_frames * profile.fps_den / profile.fps_num
start_sec = (
⋮----
ffmpeg = find_ffmpeg()
⋮----
work_dir = Path(raw_dir)
parts: list[Path] = []
⋮----
group = segments[group_start : group_start + 16]
part = work_dir / f"group{group_start // 16}.wav"
⋮----
combined = _concat_segments(
⋮----
raw_gain = target_lufs - measured_lufs
peak_headroom = true_peak_cap_dbtp - true_peak_dbtp
applied_gain_db = round(
⋮----
def _write_silence(dest: Path, *, duration_sec: float) -> None
⋮----
total_samples = max(0, int(round(duration_sec * 48000)))
chunk_seconds = 1.0
chunk = b"\x00\x00" * int(48000 * chunk_seconds * 2)
⋮----
remaining = total_samples
⋮----
take = min(remaining, 48000)
frames_to_write = chunk if take == 48000 else b"\x00\x00" * take * 2
⋮----
"""Stitch the full A1 audio in frame sync and normalize it.

    Every A1 clip is extracted (audio only, stereo 48 kHz) at its exact
    source position, gaps become exact silence, the parts are
    concatenated and normalized with the two-pass loudnorm to
    ``target_lufs`` / ``true_peak_dbtp`` written atomically to dest.
    """
⋮----
source_probe = probe_media(source)
⋮----
clips = sorted(
expected_frames = max(
expected_duration = (
dest = Path(dest_wav_path).expanduser()
⋮----
dest = dest.with_suffix(".wav")
⋮----
_cache_path: Path | None = None
⋮----
_fingerprint = compute_video_fingerprint(source)
_timeline_key = hashlib.sha256(
_cache_path = audio_cache_path(
except Exception:  # noqa: BLE001 - cache is best-effort
_cache_path = None
⋮----
_cached_probe = probe_media(_cache_path)
⋮----
_cached_probe = None
⋮----
_sidecar = _cache_path.with_suffix(".json")
_measured: float | None = None
_measured_tp: float | None = None
⋮----
_meta = json.loads(
_measured = _meta.get("measured_lufs")
_measured_tp = _meta.get("true_peak_dbtp")
⋮----
_measured = None
⋮----
_final_probe = probe_media(dest)
⋮----
total_timeout = (
deadline = time.monotonic() + total_timeout
progress = TaskProgress(
⋮----
def _remaining() -> float
⋮----
remaining = deadline - time.monotonic()
⋮----
temporary = dest.with_name(
⋮----
cursor_frame = 0
batch_start = 0
⋮----
batch = clips[batch_start : batch_start + 16]
gap_frames = batch[0].timeline_in_frame - cursor_frame
⋮----
silence = work_dir / f"silence{batch_start}.wav"
⋮----
clip = batch[0]
part = work_dir / f"part{batch_start}.wav"
⋮----
part = _extract_batch(
⋮----
cursor_frame = (
⋮----
stitched = _concat_segments(
⋮----
polish_graphs = {
polish_graph = ""
⋮----
polish_graph = polish_graphs[voice_polish]
# Fused polish+loudnorm via the shared core implementation:
# the polish graph runs inside both loudnorm passes as
# pre_filter (no intermediate polished.wav round-trip and
# no manual loudnorm stderr JSON parsing here).
⋮----
probe = probe_media(temporary)
⋮----
final_probe = probe_media(dest)
````

## File: vf-core/src/vf_core/profiles.py
````python
"""Channel profiles: per-channel editorial defaults for the studio."""
⋮----
class ChannelProfile(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid", frozen=True)
⋮----
name: str
description: str = ""
theme: str = "default"
caption_preset: str = "yt_bold_karaoke"
caption_size: CaptionSize = "media"
caption_position: CaptionPosition = "bottom"
caption_mode: Literal[
voice_polish: Literal["off", "clean", "broadcast"] = "clean"
ducking_mode: Literal["standard", "tight_adaptive"] = (
music_min_duration_sec: float = 60.0
broll_min_duration_sec: float = 2.5
broll_max_duration_sec: float = 5.5
speaker_x_hint: float | None = None
local_music_dir: str = ""
local_sfx_dir: str = ""
local_broll_dir: str = ""
default_glossary: list[str] = Field(default_factory=list)
smart_captions_per_min: float | None = None
smart_captions_window_sec: float = 60.0
captions_allow_over_broll: bool = False
camera_fx_enabled: bool = True
camera_fx_mode: Literal["semantic", "hybrid", "cadence"] = (
camera_fx_styles: list[str] = Field(default_factory=list)
broll_coverage_mode: Literal[
broll_slots_per_45s: int = 2
motion_graphics_enabled: bool = True
music_enabled: bool = True
sfx_enabled: bool = True
hide_v1: bool = False
⋮----
@model_validator(mode="after")
    def _check_broll_bounds(self) -> ChannelProfile
⋮----
_AI_TECH_GLOSSARY = [
⋮----
_BUILTIN_PROFILES: dict[str, ChannelProfile] = {
⋮----
def list_channel_profiles() -> list[ChannelProfile]
⋮----
"""Return the built-in channel profiles (default first)."""
⋮----
def _load_profile_file(path: Path) -> ChannelProfile
⋮----
payload = json.loads(path.read_text(encoding="utf-8-sig"))
⋮----
data: dict[str, Any] = dict(payload)
⋮----
def _repo_root() -> Path
⋮----
"""Load a channel profile by precedence.

    ``profile_path`` -> ``<search_from>/channel_profile.json`` ->
    ``<repo_root>/channels/<name>.json`` -> built-in preset.
    Unknown names raise ``ValueError("unknown_channel_profile")``.
    """
wanted = str(name or "default").strip() or "default"
⋮----
explicit = Path(profile_path).expanduser()
⋮----
base = Path(search_from).expanduser()
⋮----
base = base.parent
explicit = base / explicit
⋮----
local = (
⋮----
candidate = parent / "channels" / f"{wanted}.json"
⋮----
repo_file = _repo_root() / "channels" / f"{wanted}.json"
⋮----
builtin = _BUILTIN_PROFILES.get(wanted)
````

## File: vf-core/src/vf_core/transcript.py
````python
"""Transcript discovery and dual 2C resolution."""
⋮----
path = Path(explicit_path)
⋮----
video = Path(video_path)
_stems = [video.stem]
_stripped = video.stem
⋮----
_stripped = _stripped[: -len(_suffix)]
⋮----
candidates = (
⋮----
def _clamp(value: float, lower: float, upper: float) -> float
⋮----
duration = float(probe.duration_sec)
sentences: list[EditedSentence] = []
last_end = 0.0
⋮----
start = _clamp(
start = max(start, last_end)
end = _clamp(
words: list[EditedWord] = []
last_word_end = start
⋮----
word_start = _clamp(
word_start = max(word_start, last_word_end)
word_end = _clamp(
probability = getattr(word, "probability", 1.0)
⋮----
last_word_end = word_end
⋮----
last_end = end
⋮----
def fold_text(text: str) -> str
⋮----
"""NFKD-fold text for accent/case-insensitive comparisons."""
normalized = unicodedata.normalize(
⋮----
found = discover_transcript_path(video, transcript_path)
⋮----
probe = probe_media(video)
⋮----
model = model_factory()
⋮----
model = WhisperModel(
⋮----
wav_path = Path(handle.name)
⋮----
ffmpeg = find_ffmpeg()
⋮----
prompt = ", ".join(glossary) if glossary else None
result = model.transcribe(
segments = result[0] if isinstance(result, tuple) else result
transcript = _build_transcript(
⋮----
output = (
⋮----
class PhraseMatch(BaseModel)
⋮----
"""Deterministic phrase location inside an edited transcript."""
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
query: str
matched_text: str
start_sec: float = Field(ge=0.0)
end_sec: float = Field(ge=0.0)
source_start_sec: float = Field(ge=0.0)
source_end_sec: float = Field(ge=0.0)
sentence_id: int = Field(ge=0)
word_start_index: int = Field(ge=0)
word_end_index: int = Field(ge=0)
timing_source: str = "whisper"
score: float = Field(default=1.0, ge=0.0, le=1.0)
⋮----
_DECIMAL_SPACE_RE = re.compile(r"(\d)\s*\.\s*(\d)")
_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?|[^\W_]+", flags=re.UNICODE)
_TEXT_TOKEN_RE = re.compile(
⋮----
def _normalize_decimal_spaces(text: str) -> str
⋮----
def _match_tokens(text: str) -> list[str]
⋮----
folded = _normalize_decimal_spaces(fold_text(str(text or "")))
⋮----
"""Resolve a transcript from an instance, job state or path.

    ``which="source"`` reads ``source_transcript_path`` and
    returns ``None`` when it is unset/missing (no exception);
    ``which="edited"`` keeps the historical fail-closed lookup.
    """
⋮----
job = source
raw_path = (
⋮----
target = Path(raw_path).expanduser()
⋮----
target = Path(job.project_dir).expanduser() / target
⋮----
path = Path(source).expanduser()
⋮----
raw = _json.loads(path.read_text(encoding="utf-8-sig"))
⋮----
job = JobState.model_validate(raw)
⋮----
"""Locate a word/phrase in the transcript without guessing times.

    Exact folded matching runs first; fuzzy sliding windows
    (``SequenceMatcher``) fill the rest above ``min_score``. Word
    indices are global across the transcript. Returns ``[]`` when
    nothing clears ``min_score`` (never hallucinates timestamps).
    """
query_tokens = _match_tokens(query)
⋮----
data = _load_transcript_source(transcript, which=which)
⋮----
stream: list[tuple[str, int, EditedSentence, EditedWord]] = []
global_index = 0
⋮----
width = len(query_tokens)
⋮----
def _build(start_pos: int, score: float) -> PhraseMatch
⋮----
last = stream[start_pos + width - 1][3]
matched_words: list[str] = []
seen: set[int] = set()
⋮----
word_index = stream[pos][1]
⋮----
joined_query = " ".join(query_tokens)
scored: list[tuple[int, PhraseMatch]] = []
⋮----
window = [
⋮----
ratio = SequenceMatcher(
⋮----
# Greedy non-overlap selection: best scores claim their token
# spans first so fuzzy neighbours of an exact hit do not echo.
⋮----
claimed: list[tuple[int, int]] = []
matches: list[PhraseMatch] = []
⋮----
span = (start_pos, start_pos + width)
⋮----
def _rank(m: PhraseMatch) -> tuple[int, float, float]
⋮----
outside = 0
⋮----
outside = 1
⋮----
"""Compact readable script: one line per sentence, no word times."""
lines: list[str] = []
⋮----
text = " ".join(
⋮----
text = " ".join(str(sentence.text or "").split())
⋮----
total = int(float(sentence.edited_start_sec))
stamp = f"[{total // 60:02d}:{total % 60:02d}]"
⋮----
_PUNCT_ONLY = {",", ".", ";", ":", "!", "?", "%"}
_DECIMAL_JOIN = re.compile(r"^([.,])(\d.*)$")
⋮----
"""Glue broken decimals/punctuation; timestamps preserved."""
cleaned: list[EditedWord] = []
⋮----
word = original.model_copy(deep=True)
⋮----
folded_key = " ".join(_match_tokens(word.word))
⋮----
prev = cleaned[-1]
decimal = _DECIMAL_JOIN.match(word.word)
⋮----
"""Rewrite folded matches to canonical glossary spellings."""
folded_words = [
⋮----
folded_term = _match_tokens(" ".join(canonical))
width = len(folded_term)
⋮----
matched = False
⋮----
words = [w for w in words if w.word]
matched = True
⋮----
best_index: int | None = None
best_ratio = 0.0
second_ratio = 0.0
⋮----
ratio = SequenceMatcher(None, term_folded, folded).ratio()
⋮----
second_ratio = best_ratio
best_ratio = ratio
best_index = index
⋮----
second_ratio = ratio
⋮----
"""Apply multi-word replacements to word spans preserving timestamps."""
result = words
⋮----
width = len(key_tokens)
⋮----
index = 0
⋮----
folded_span = tuple(
⋮----
replacement = str(value).strip()
pieces = replacement.split()
⋮----
first = result[index]
last = result[index + width - 1]
⋮----
"""Accent/case-insensitive phrase replacement preserving separators."""
⋮----
matches = list(_TEXT_TOKEN_RE.finditer(text))
⋮----
folded = [
pieces: list[str] = []
cursor = 0
⋮----
replaced = False
⋮----
start = matches[index].start()
end = matches[index + width - 1].end()
⋮----
cursor = end
⋮----
replaced = True
⋮----
"""Fix broken decimals/punctuation and glossary spellings.

    Timestamps and sentence structure are preserved; only word and
    sentence texts change. Glossary matching is folded (accent/case
    insensitive) with a conservative fuzzy fallback for single
    tokens, rewriting matched words to the glossary spelling.
    """
result = transcript.model_copy(deep=True)
canonical_terms: list[list[str]] = []
⋮----
parts = str(term).split()
⋮----
folded_replacements: dict[str, str] = {}
⋮----
tokens = _match_tokens(str(key))
⋮----
single_replacements = {
multi_replacements = sorted(
all_replacements = sorted(
⋮----
text = re.sub(r" +([,.;:!?%])", r"\1", text)
text = _replace_folded_phrases(text, all_replacements)
⋮----
text = _replace_folded_phrase(
⋮----
pattern = r"\b" + r"\s+".join(
````

## File: vf-core/tests/test_core_phase1_media.py
````python
def _transcript() -> EditedTranscript
⋮----
word = EditedWord(
sentence = EditedSentence(
⋮----
def test_vf_core_does_not_import_vf_cut() -> None
⋮----
source_dir = Path(vf_core.__file__).parent
⋮----
tree = ast.parse(path.read_text(encoding="utf-8"))
⋮----
modules: list[str] = []
⋮----
modules = [alias.name for alias in node.names]
⋮----
modules = [node.module]
⋮----
def test_contracts_are_strict_and_roundtrip(tmp_path: Path) -> None
⋮----
transcript = _transcript()
⋮----
target = tmp_path / "nested" / "edited_transcript.json"
⋮----
bom_path = target.parent / "bom.json"
⋮----
manifest = StageManifest(
⋮----
loaded_manifest = read_json_model(
⋮----
job = JobState(
⋮----
loaded_job = read_json_model(tmp_path / "job_state.json", JobState)
⋮----
def _make_mp4(tmp_path: Path) -> Path
⋮----
ffmpeg = find_ffmpeg()
output = tmp_path / "sample.mp4"
⋮----
def test_probe_media_reports_full_metadata(tmp_path: Path) -> None
⋮----
source = _make_mp4(tmp_path)
probe = probe_media(source)
⋮----
short_args = build_filter_complex_args(
⋮----
long_graph = "null," * 1300
long_args = build_filter_complex_args(
⋮----
temporary = tmp_path / "temporary.mp4"
target = tmp_path / "target.mp4"
⋮----
original_replace = os.replace
⋮----
def locked_replace(source_path: object, target_path: object) -> None
⋮----
temporary = tmp_path / "temporary_2.mp4"
⋮----
temporary = tmp_path / "temporary_3.mp4"
⋮----
def test_run_ffmpeg_safe_timeout() -> None
⋮----
def test_nvenc_probe_and_args() -> None
⋮----
probe = probe_nvenc()
⋮----
preview = nvenc_args(probe, quality="preview", preset="p1", cq=28)
final = nvenc_args(probe, quality="final", preset="p4", cq=19)
⋮----
def test_source_avoids_forbidden_flags_and_procedural_audio() -> None
⋮----
text = "\n".join(
⋮----
time = np.arange(int(seconds * sample_rate), dtype=np.float64)
signal = amplitude * np.sin(2.0 * np.pi * frequency * time / sample_rate)
⋮----
raw = (signal * 32767.0).astype("<i2").tobytes()
⋮----
values = np.clip(
raw = b"".join(
⋮----
def test_loudness_and_wav_readers(tmp_path: Path) -> None
⋮----
source = tmp_path / "source.wav"
normalized = tmp_path / "normalized.wav"
⋮----
result = normalize_loudness_2pass(
⋮----
wav24 = tmp_path / "source24.wav"
⋮----
same_path = tmp_path / "same.wav"
⋮----
def test_fonts_and_browser(tmp_path: Path) -> None
⋮----
fonts_dir = prepare_isolated_fonts_dir(tmp_path / "work")
fonts = list(fonts_dir.glob("*.ttf"))
⋮----
browser = find_windows_browser()
⋮----
def test_read_wav_zero_frames_returns_empty(tmp_path: Path) -> None
⋮----
target = tmp_path / "empty.wav"
⋮----
source = tmp_path / "render.tmp.mp4"
⋮----
target = tmp_path / "final.mp4"
original_replace = _os.replace
attempts = {"count": 0}
⋮----
def flaky_replace(src, dst)
⋮----
legacy = {
job = _JobState.model_validate(legacy)
⋮----
envelope = _AudioEnvelope(
env_path = tmp_path / "edited_audio_envelope.json"
⋮----
job_path = tmp_path / "job_state.json"
⋮----
empty = JobState(
⋮----
missing = JobState(
⋮----
def test_wrap_audio_to_black_mkv_real(tmp_path: Path) -> None
⋮----
wav = tmp_path / "voice.wav"
⋮----
dest = tmp_path / "canvas.mkv"
result = wrap_audio_to_black_mkv(wav, dest)
⋮----
probe = _probe(dest)
⋮----
def test_job_state_hide_v1_default(tmp_path: Path) -> None
⋮----
source = tmp_path / "prefilter_source.wav"
normalized = tmp_path / "prefilter_normalized.wav"
⋮----
source = tmp_path / "rotated.mp4"
⋮----
# ffmpeg 6.1 ignores rotate=90 metadata on encode; patch the
# first tkhd display matrix to a 90-degree rotation instead
# (what real phones/Pixabay files carry).
payload = bytearray(source.read_bytes())
tkhd_at = payload.find(b"tkhd")
⋮----
version = payload[tkhd_at + 4]
matrix_at = (tkhd_at - 4) + (56 if version == 1 else 48)
⋮----
probe = _probe_media(source)
````

## File: vf-cut/tests/test_v41_aligner_gpu_and_inviolable_guards.py
````python
def _vocab() -> dict[str, int]
⋮----
characters = "abcdefghijklmnopqrstuvwxyz"
⋮----
def _accent_vocab() -> dict[str, int]
⋮----
class _Tokenizer
⋮----
def __init__(self, vocab: dict[str, int]) -> None
⋮----
def get_vocab(self) -> dict[str, int]
⋮----
class _Processor
⋮----
def __call__(self, audio: np.ndarray, **kwargs: object)
⋮----
class _Model
⋮----
def __init__(self, logits: np.ndarray) -> None
⋮----
def __call__(self, **kwargs: object)
⋮----
class _MoveTensor
⋮----
def __init__(self, value: np.ndarray) -> None
⋮----
def to(self, device: object)
⋮----
class _DeviceProcessor
⋮----
tensor = _MoveTensor(
⋮----
class _DeviceModel
⋮----
def parameters(self)
⋮----
def __call__(self, **inputs: object)
⋮----
class _FailingModel
⋮----
logits = np.full((frames, vocab_size), -10.0, dtype=np.float32)
path = [blank_id]
⋮----
token = path[frame] if frame < len(path) else blank_id
⋮----
probs = np.asarray(log_probs, dtype=np.float64)
tokens = list(token_ids)
⋮----
states = [blank_id]
⋮----
state_count = len(states)
⋮----
score = np.full((frames, state_count), -np.inf, dtype=np.float64)
back = np.full((frames, state_count), -1, dtype=np.int16)
⋮----
best = score[frame - 1, state]
previous = state
⋮----
best = score[frame - 1, state - 1]
previous = state - 1
⋮----
best = score[frame - 1, state - 2]
previous = state - 2
token = states[state]
⋮----
end_candidates = [state_count - 1]
⋮----
end_state = max(
⋮----
path = [0] * frames
⋮----
previous = int(back[frame, path[frame]])
⋮----
spans: list[tuple[int, int]] = []
⋮----
token_state = 2 * token_index + 1
token_frames = [
⋮----
def _tokens_for(text: str, vocab: dict[str, int]) -> list[int]
⋮----
normalized = aligner._normalize_word_for_ctc(text)
⋮----
tokens = text.split()
words = [
⋮----
def _audio(seconds: float = 1.0) -> np.ndarray
⋮----
def test_v41_package_version() -> None
⋮----
def test_v41_cut_plan_keeps_version_4_and_adds_aligner_error() -> None
⋮----
fields = models.CutPlan.model_fields
⋮----
def test_v41_project_root_finds_source_checkout() -> None
⋮----
root = setup_local._project_root()
⋮----
def test_v41_isolated_low_confidence_clip_becomes_hallucination() -> None
⋮----
clips = [
⋮----
def test_v41_isolated_clip_without_low_confidence_stays_clean() -> None
⋮----
def test_v41_low_confidence_clip_without_gap_stays_clean() -> None
⋮----
def test_v41_take_order_inversion_survives_confirmation() -> None
⋮----
cases = [
⋮----
earlier = _clip(earlier_id, earlier_text, start=0.0)
later = _clip(later_id, later_text, start=5.0)
⋮----
warnings = planner._destructive_drop_warnings(
⋮----
def test_v41_trim_start_inversion_is_detected() -> None
⋮----
trim = models.ClipTrim(
⋮----
def test_v41_trim_start_stopword_echo_is_ignored() -> None
⋮----
earlier = _clip(31, "vai a público e", start=0.0)
later = _clip(32, "e fala", start=5.0)
⋮----
def test_v41_confirmed_unique_content_blocks_at_five_words() -> None
⋮----
clip = _clip(clip_id, text)
⋮----
def test_v41_confirmed_unique_content_four_words_is_released() -> None
⋮----
clip = _clip(91, "alfa bravo charlie delta")
⋮----
def test_v41_single_word_terminal_echo_c3_blocks() -> None
⋮----
def test_v41_aligner_moves_inputs_to_model_device() -> None
⋮----
vocab = _vocab()
logits = _logits_from_path(
processor = _DeviceProcessor(vocab)
model = _DeviceModel(logits)
⋮----
aligned = aligner.align_clip_words(
⋮----
def test_v41_aligner_accepts_model_without_parameters() -> None
⋮----
def test_v41_ctc_tokens_use_delimiter_and_native_accents() -> None
⋮----
vocab = _accent_vocab()
⋮----
def test_v41_ctc_tokens_fold_accents_when_native_missing() -> None
⋮----
vocab = {
⋮----
def test_v41_align_clip_words_uses_accented_ctc_and_delimiter() -> None
⋮----
clip = _clip(text="ação público")
⋮----
processor = _Processor(vocab)
model = _Model(logits)
⋮----
def test_v41_vectorized_viterbi_matches_reference() -> None
⋮----
rng = np.random.default_rng(20261205)
token_ids = [1, 1, 2, 2, 3]
⋮----
logits = rng.normal(size=(16, 8))
log_probs = logits - np.logaddexp.reduce(
⋮----
def test_v41_probe_aligner_runs_forward_on_model_device() -> None
⋮----
probe = aligner.probe_aligner(
⋮----
probe = aligner.probe_aligner()
⋮----
def test_v41_aligner_falls_back_to_cpu_once() -> None
⋮----
calls: list[str] = []
⋮----
def loader(model_id: str, device: str)
⋮----
def test_v41_aligner_fail_closed_rolls_back_and_reports_error() -> None
⋮----
clip = _clip()
⋮----
def test_v41_aligner_empty_trims_is_noop() -> None
⋮----
def fail_loader(model_id: str, device: str)
⋮----
def test_v41_unload_aligner_models_clears_cache() -> None
⋮----
def test_align_clips_skips_tokenless_clip() -> None
⋮----
logits = _logits_from_path(_tokens_for("teste", vocab), 21, len(vocab))
⋮----
skipped: list[int] = []
````

## File: vf-cut/tests/test_v42_windows_ctc_and_editorial_fixes.py
````python
ROOT = Path(__file__).resolve().parents[1]
⋮----
def test_v42_version_and_cache_version() -> None
⋮----
def test_v42_aligner_source_has_no_autoprocessor_or_kenlm() -> None
⋮----
source = Path(aligner.__file__).read_text(encoding="utf-8")
⋮----
def test_v42_pyproject_has_no_pyctcdecode_or_kenlm() -> None
⋮----
raw = (ROOT / "pyproject.toml").read_text(encoding="utf-8").lower()
⋮----
calls: dict[str, object] = {}
⋮----
class FakeFeatureExtractor
⋮----
@classmethod
        def from_pretrained(cls, model_id: str) -> str
⋮----
class FakeTokenizer
⋮----
class FakeProcessor
⋮----
class FakeModel
⋮----
def __init__(self) -> None
⋮----
def to(self, device: str)
⋮----
def eval(self)
⋮----
class FakeAutoModel
⋮----
@classmethod
        def from_pretrained(cls, model_id: str) -> FakeModel
⋮----
class FakeAutoProcessor
⋮----
@classmethod
        def from_pretrained(cls, model_id: str) -> object
⋮----
fake_transformers = types.ModuleType("transformers")
⋮----
target = tmp_path / "projeto"
⋮----
config = json.loads(
⋮----
config_path = target / "opencode.json"
⋮----
config = json.loads(config_path.read_text(encoding="utf-8"))
vf_cut = config["mcp"]["vf-cut"]
⋮----
def test_v42_unified_installer_sets_utf8_and_kills_mcps() -> None
⋮----
text = (
lowered = text.lower()
⋮----
def test_v42_installers_show_version_441() -> None
⋮----
text = (ROOT / name).read_text(encoding="utf-8")
⋮----
tokens = text.split()
words = [
⋮----
def _gate(clips, rms_db_10ms=None)
⋮----
clip = models.AtomicClip(
rms = np.full(200, -60.0, dtype=np.float64)
⋮----
def test_v42_aligned_tail_never_recuts_inside_kept_word() -> None
⋮----
legacy = planner._tail_protected_cut(
fixed = planner._tail_protected_cut(
⋮----
def test_v42_aligned_tail_floor_without_audio() -> None
⋮----
def test_v42_apply_clip_trims_respects_aligned_floor() -> None
⋮----
def test_v42_group_coverage_uses_kept_union_within_90s() -> None
⋮----
group = [
kept = [
dropped_ids = {clip.clip_id for clip in group}
⋮----
warnings = planner._destructive_drop_warnings(
⋮----
def test_v42_coverage_window_default_is_90s() -> None
⋮----
near = _drop_clip(1, "palavra", start=80.0)
far = _drop_clip(2, "palavra", start=100.0)
⋮----
def test_v42_long_aborted_clip_is_inviolable() -> None
⋮----
clip = _drop_clip(76, text, flags=["ABORTED"])
⋮----
manual = planner._destructive_drop_warnings(
confirmed = planner._destructive_drop_warnings(
⋮----
def test_v42_anaphoric_subject_guard_blocks_c77() -> None
⋮----
dropped = _drop_clip(77, "As empresas de IA,", start=0.0)
kept = _drop_clip(78, "Elas chegaram no limite", start=2.0)
⋮----
def test_v42_anaphoric_subject_guard_ignores_known_subject() -> None
⋮----
previous = _drop_clip(
dropped = _drop_clip(77, "As empresas de IA,", start=2.0)
kept = _drop_clip(78, "Elas chegaram no limite", start=4.0)
⋮----
def test_v42_anaphoric_subject_guard_ignores_non_anaphoric_start() -> None
⋮----
kept = _drop_clip(78, "O mercado chegou no limite", start=2.0)
⋮----
def test_v42_anaphoric_subject_guard_ignores_repeated_content() -> None
⋮----
dropped = _drop_clip(99, "ele entende o treino", start=0.0)
kept = _drop_clip(
⋮----
def test_v42_discourse_tag_echo_blocks_c40() -> None
⋮----
left = _drop_clip(
right = _drop_clip(
⋮----
residuals = _gate([left, right])
echo = next(
⋮----
def test_v42_discourse_tag_echo_ignores_c72_c73() -> None
⋮----
def test_v42_single_word_c3_still_drops_left() -> None
⋮----
left = _drop_clip(3, "Absurdo.", start=0.0)
right = _drop_clip(4, "Absurdo, né gente?", start=2.0)
⋮----
def test_v42_short_exact_prefix_blocks_c56() -> None
⋮----
left = _drop_clip(56, "O que faz?", start=0.0)
⋮----
def test_v42_short_exact_prefix_blocks_que_e() -> None
⋮----
left = _drop_clip(41, "que é", start=0.0)
right = _drop_clip(42, "que é isso", start=2.0)
⋮----
def test_v42_verify_short_prefix_blocks() -> None
⋮----
items = verify._junction_text_repetitions(
⋮----
def test_v42_verify_short_boundary_echo_blocks() -> None
⋮----
left = _drop_clip(41, "vai que é", start=0.0)
⋮----
def test_v42_content_overlap_14_24_blocks_c98_c101() -> None
⋮----
def test_v42_verify_content_overlap_14_24_blocks() -> None
⋮----
def test_v42_trailing_preposition_trims_last_word() -> None
⋮----
clip = _drop_clip(
following = _drop_clip(32, "próximo passo", start=2.2)
rms = np.full(600, -20.0, dtype=np.float64)
⋮----
residuals = _gate([clip, following], rms_db_10ms=rms)
item = next(
⋮----
def test_v42_force_only_without_safe_valley() -> None
⋮----
action = {
safe_rms = np.full(100, -20.0, dtype=np.float64)
⋮----
flat_rms = np.full(100, -20.0, dtype=np.float64)
⋮----
safe = planner._ensure_trim_force(
flat = planner._ensure_trim_force(
````

## File: vf-cut/AGENTS.md
````markdown
# vf-cut v5.5.0 — Kdenlive-first, cache compartilhado e gate blindado
Você opera o motor `vf-cut` via MCP. Trabalhe dentro da pasta do vídeo.
## Pergunta única no início (NUNCA pergunte depois)
Padrão do usuário: `aggressiveness="tight"`, `cut_mode="hard"`; Retakes: remover takes repetidos mantendo o último (padrão); patrocínio e `[FILLER]` mantidos; silêncios e B-roll mudo cortados; `targets=["kdenlive"]` (preview/final são opt-in; para tela de código/terminal use `preview_height=720`).
1. Confirme em **um único bloco curto** apenas o que faltar: vídeo(s) + tema/glossário e se mantém o padrão acima. Sem glossário, rode `cut_analyze(..., sample_only=True)` (~4 s), extraia 15–35 termos de `sample_text` e repita com `glossary=[...]`.
2. Se o usuário já passou o vídeo e pediu o padrão, **execute direto**.
## Fluxo obrigatório (autônomo após o início)
0. `cut_health(work_dir)`: confira FFmpeg, CUDA, NVENC, disco, `vad_ok`, `code_mtime`, `vad`, `aligner.ok`, `aligner.probe.ok`, `aligner.probe.device_used` e `forward_ok`; se `ok: false` ou `aligner.probe.ok: false`, pare e mostre `error_code`/`aligner.probe.error`.
1. `cut_analyze(video_path, work_dir, language, model_size="large-v3", asr_backend="faster_whisper", min_silence_ms=220, silence_threshold_db=None, glossary=[...], topic="...")`.
   A transcrição usa `isolate_clips=True` (1 clipe por chamada). `work_dir=""` resolve para o `_vf_cache/` do vídeo: se `reused_from_shared_cache=true`, o Whisper já rodou 1x para este vídeo — não repita. `force=True` só se o vídeo mudar. Leia `clip_count`, `speech_clip_count`, `non_speech_clip_count`, `editorial_counts`.
2. `cut_transcript(work_dir, offset=0, limit=40, overlap=5, include_words=False)`.
   Leia 100% (`start_sec`/`end_sec`) até `next_offset == null` e `read_progress.complete == true`. Flags: `HALLUCINATION`, `EMPTY_ASR_CHECK`, `INTERNAL_RESTART`, `FILLER`, `ABORTED`, `RETAKE_CANDIDATE`, `INTERNAL_STUTTER`, `NON_SPEECH_AUDIO`.
   Clipes flagados trazem `numbered_words` (`0:palavra 1:palavra`) e `internal_restart`.
3. Regra 2B: em todo `INTERNAL_RESTART`, copie o `suggested_action` com `excise_ranges`; use `numbered_words` + `trim_clips` (`expected_start_word`/`expected_end_before_word`) se faltar.
4. `cut_plan(..., dry_run=True)` primeiro. Confira `profile_used`, `residual_repetitions`, `internal_restart`, `destructive_drop_warnings`, `broken_continuity_warnings`, `long_silent_gaps`, `risky_cuts_count`, `retake_issues_count`, `aligned_clip_ids` e `aligner_error`. Se `aligner_error` não for nulo, **pare** e reporte o texto exato; não continue sem alinhamento. `short_boundary_echo`/`boundary_overlap` são bloqueantes. Use `auto_apply_safe_actions=True` (lote seguro com rollback; clipes recém-aparados são realinhados) e `align_scope="all_kept"` no plano final; `update_mode="merge"` com `add_discard_clip_ids`, `confirm_keep_clip_ids`, `add_trim_clips` e `excise_ranges`.
   Se `destructive_drop_warnings` apontar conteúdo único/data, **aparar ou restaurar**; só use `confirm_drop_clip_ids` para retake 100% coberto. `confirm_drop_clip_ids` **não** libera inversão de take, inversão via `trim_start` nem conteúdo único `>= 5`; eco de 1 palavra após `.!?` é bloqueante. Gaps `long_silent_gaps`/`active_visual_broll`: cortar automaticamente. Repita até `repetition_gate_passed == true` e sem avisos pendentes. Rode `auto_apply_safe_actions=True` primeiro sem listas manuais e depois refine com `update_mode="merge"` + `add_discard_clip_ids`/`add_trim_clips`.
5. Leia `dropped_clips_diff.md`, `review_flags` e `review_script.md` (`[EDIT` | SRC], `C{id}`): `## Cortes Arriscados` e demais seções.
6. Segunda passada: rode `cut_plan(..., update_mode="merge", verify_audio=True, dry_run=False)`. Leia 100% de `verify_script.md` (`## Problemas Ouvidos`, `## Emendas para Conferência`). Para cada `pending_heard_repetitions`, use `numbered_words` + `trim_clips`/`excise_ranges`/`discard_clip_ids`; se o trecho não estiver em `clip.words`, aplique `discard_range_suggestion` em `discard_ranges`. **Proibido** usar `confirm_verify_clip_ids` em autocorreção/troca de palavra (`autocorrection: true`); só em ênfase retórica idêntica, e liste no relatório final. Repita até `verify_passed == true` (verify incremental por *source* ±3,0 s reutiliza chunks inalterados entre passadas).
7. `cut_export(work_dir, output_dir, targets=["kdenlive"], preview_height=480, preview_fps=30, output_names=None, filename_prefix="", text_corrections=None)` (estado/relatórios em `_dados/state` + `_dados/relatorios`; a base verificada é publicada no `_vf_cache/` para reuso). `text_corrections` (dict `grafia -> correção`) aplica correções pontuais em transcript+roteiro sem 3ª passada de ASR.
   A tool usa `require_verify=True` e bloqueia se `verify_passed != true`, `repetition_gate_passed == false` ou houver aviso destrutivo. Arquivos finais usam `<video_stem>_final.kdenlive` (default) e `<video_stem>_preview.mp4`/`_final.mp4` só no opt-in, renderizados do `.kdenlive` via melt (sem melt: `error_code="melt_missing"`); targets legados são rejeitados com `unsupported_export_target`. `cleanup_temp=False` preserva blocos.
## Regras
- Não faça perguntas depois do bloco inicial; execute até o export.
- Nunca exporte com `repetition_gate_passed == false` ou `verify_passed != true`.
- `cut_plan.json` é a fonte da verdade; use caminhos absolutos. Áudio puro vira canvas `.mkv` preto; `text_corrections` no `cut_export` corrige transcript+roteiro sem re-rodar ASR.
- Não faça perguntas depois do início; use `confirm_drop_clip_ids` só para retake 100% coberto (nunca para inversão/conteúdo único) e `confirm_verify_clip_ids` só para ênfase retórica idêntica, sempre listando no relatório final.
- Em grupos de retake, se o último take é completo, descarte os takes anteriores fragmentados em vez de aparar o início do último take.
- `dry_run=True` não persiste estado; envie a lista completa ou use `dry_run=False` com `update_mode="merge"`. Em trims de fala colada, use `force=True`.
- Nunca descarte clipe único para contornar aviso de `trim_start`; apara a cauda do clipe anterior. Renders concorrentes no `cut_export` são isolados por `work_dir`.
- Também são bloqueantes: sujeito apagado antes de pronome anafórico, eco com `, tá?`/`, né?`, prefixo curto `2..4` e overlap `14/24`.
- Se `ok: false`, leia `error_code` e `fix_hint`; não apague arquivos.
- Ao terminar, mostre `profile_used`, flags, gate, `applied_trims`, `long_silent_gaps`, `verify_summary`, avisos e saídas.
- No verify, eco de cauda em clipe anterior longo (`>= 5` palavras) sugere `trim_end_before_word_index` (não descarte; clipes `<= 4` mantêm drop); `cut_plan` com `update_mode="replace"` avisa `replace_dropped_previous_trims` com `fix_hint` apontando `update_mode="merge"` + `add_trim_clips`. Erros de trim retornam `error_code` semântico com `fix_hint` (`trim_bounds_conflict`, `trim_word_mismatch`, `trim_index_out_of_range`, `overlapping_excisions`). Merge realinha automaticamente clipes restaurados via `remove_discard_clip_ids`; `4`↔`quatro` são equivalentes no gate numérico e o glossário ignora ruído coloquial.
````

## File: vf-cut/instalar_vf_cut.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-cut v5.5.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-cut/preparar_pasta_vf_cut.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-cut v5.5.0 - wrapper do preparador unificado vf-studio
if not exist "%ROOT%\preparar_pasta_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\preparar_pasta_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-shorts/src/vf_shorts/cli.py
````python
"""Command line interface for vf-shorts."""
⋮----
from .mcp_server import (  # noqa: E402
⋮----
def _print(payload: dict[str, Any]) -> int
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-shorts")
subparsers = parser.add_subparsers(dest="command", required=True)
⋮----
hooks_parser = subparsers.add_parser("suggest-hooks")
⋮----
create_parser = subparsers.add_parser("create")
⋮----
locate_parser = subparsers.add_parser("locate-phrase")
⋮----
render_parser = subparsers.add_parser("render")
⋮----
args = parser.parse_args(argv)
````

## File: vf-shorts/src/vf_shorts/models.py
````python
"""Pydantic contracts for vf-shorts."""
⋮----
ShortLayout = Literal[
⋮----
class ShortHookCandidate(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
start_sec: float = Field(ge=0.0)
end_sec: float = Field(gt=0.0)
duration_sec: float = Field(gt=0.0)
score: float = 0.0
text: str = ""
recommended_layout: ShortLayout = "full_face"
signals: list[str] = Field(default_factory=list)
has_face_ratio: float | None = Field(
pip_corner_ratio: float | None = Field(
screen_recording_ratio: float | None = Field(
framing_warning: str = ""
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> ShortHookCandidate
⋮----
class FaceTrackPoint(BaseModel)
⋮----
time_sec: float = Field(ge=0.0)
cx: float = Field(ge=0.0, le=1.0)
cy: float = Field(ge=0.0, le=1.0)
bw: float = Field(default=0.0, ge=0.0, le=1.0)
bh: float = Field(default=0.0, ge=0.0, le=1.0)
in_corner: bool = False
detected: bool = True
⋮----
class ShortCreateResult(BaseModel)
⋮----
short_name: str = ""
output_dir: str = ""
kdenlive_path: str = ""
job_state_path: str = ""
base_timeline_path: str = ""
edited_transcript_path: str = ""
layout: ShortLayout = "full_face"
start_sec: float = Field(default=0.0, ge=0.0)
end_sec: float = Field(default=0.0, ge=0.0)
duration_sec: float = Field(default=0.0, ge=0.0)
width: int = Field(default=1080, gt=0)
height: int = Field(default=1920, gt=0)
face_points: int = Field(default=0, ge=0)
subtitle_ass_path: str = ""
tracking_method: str = ""
speaker_cx_median: float = Field(default=0.5, ge=0.0, le=1.0)
qa_sheet_path: str = ""
upload_md_path: str = ""
segment_tracking: list[dict[str, Any]] = Field(
recommended_caption_size: str = "grande"
recommended_caption_position: str = "lower_third"
bottom_media_repeat_factor: float = Field(default=0.0, ge=0.0)
adapted_non_screen_segments_count: int = Field(default=0, ge=0)
pip_segments_count: int = Field(default=0, ge=0)
warnings: list[str] = Field(default_factory=list)
````

## File: recipes/decupar.md
````markdown
# Decupar — `/decupar`

Receita enxuta de decupagem (somente `vf-cut`), em modo `2b` Kdenlive-first
e sem MP4 automático.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

Depois do export, gere o roteiro com `vf-core script <job_state>`.

## Ativação

Digite `/decupar` ou peça *"decupa o vídeo na pasta raiz"*.

## Fluxo

1. Localize o vídeo na pasta raiz (se houver mais de um, pergunte qual —
   única pergunta desta receita) e crie `decupar_out/`.
2. `cut_health` → `cut_analyze` (auto-glossário `sample_only=True` se o
   usuário não passou glossário — já devolve `post_glossary_candidates`;
   **no máximo 2 passadas de ASR**) → `cut_transcript` (ler 100%) →
   `cut_plan(..., auto_apply_safe_actions=True)` (resolver gates +
   `verify_audio=True` até
   `verify_passed == true`; rode `auto_apply_safe_actions=True` primeiro
   sem lista manual e depois refine com `update_mode="merge"` + `add_*`;
   com `align_scope="all_kept"` no plano final; `update_mode="replace"`
   para lista completa, `"merge"` apenas com `add_*` / `verify_audio=True`) →
   `cut_export(targets=["kdenlive"], output_dir="decupar_out")`.
   Passe `channel_profile` 1 vez no analyze/export (herdado via
   `JobState`) e use `cut_locate_phrase` para trims cirúrgicos. Para
   grafias residuais pontuais do ASR, passe `text_corrections={...}` no
   `cut_export` (ex.: `{"team minis": "Gemini"}`) — corrige `text` e
   `words` sem 3ª passada de Whisper.
3. Confira `*_job_state.json`, `*_base_timeline.json`,
   `*_edited_transcript.json` e `0` `.mp4` gerados. Opcionalmente,
   rode `vf-core scene-map <job_state>` 1 vez para alimentar as
   etapas seguintes com o mapa de cena. Nas etapas seguintes, a
   sincronia B-roll deve entrar `0.5 s` antes da palavra-alvo (ideal;
   máximo `1.0 s` antes), nunca antes do início da sentença.

## Entrega

Mostre o `job_state_path`, os caminhos dos arquivos da Etapa 2 e pergunte
somente no final se o usuário quer render opt-in via `cut_export`/render
do MCP. As etapas seguintes (`/youtube`, `/shorts`, `/teste-completo`)
continuam a partir deste job.

## Organização final

Antes de organizar, rode `vf-core organize-output <pasta-de-saida> --dry-run`
para conferir `would_move`/`kept_root`/`protected_skipped`; **nunca** rode
`organize-output` na pasta raiz do workspace. Depois rode
`vf-core organize-output <pasta-de-saida>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png`
antes do relatório. Para o cache compartilhado, `vf-cut reuse-or-status <video>`
e `vf-core cache-status <video>` mostram o reuso sem rodar Whisper de novo;
rode `vf-core cache-prune <dir-do-cache>` para expirar entradas
antigas/excedentes do `_vf_cache/`.

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: vf-audio/src/vf_audio/models.py
````python
"""Pydantic contracts for vf-audio."""
⋮----
AudioKind = Literal["music", "sfx"]
VoicePolishPreset = Literal["off", "clean", "broadcast"]
DuckingMode = Literal["standard", "tight_adaptive"]
SfxCategory = Literal[
AudioProvider = Literal[
DialogueNormMode = Literal["auto", "track_gain", "normalized_wav"]
⋮----
class AudioCandidate(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
candidate_id: str = Field(min_length=1)
kind: AudioKind
provider: AudioProvider
title: str = ""
creator: str = ""
license: str = "unknown"
license_version: str = ""
license_safe: bool
attribution_required: bool = False
source_url: str = ""
download_url: str = ""
local_path: str = ""
duration_sec: float = Field(default=0.0, ge=0.0)
sample_rate: int = Field(default=0, ge=0)
channels: int = Field(default=0, ge=0)
query: str = ""
⋮----
class MusicPlacement(BaseModel)
⋮----
asset_id: str = Field(
candidate_id: str = ""
⋮----
start_sec: float = Field(default=0.0, ge=0.0)
end_sec: float = Field(default=0.0, ge=0.0)
loop: bool = True
base_gain_db: float = Field(default=-18.0, ge=-48.0, le=0.0)
duck_gain_db: float = Field(default=-30.0, ge=-54.0, le=-6.0)
fade_in_sec: float = Field(default=1.0, ge=0.0, le=5.0)
fade_out_sec: float = Field(default=1.5, ge=0.0, le=8.0)
approved: bool = True
⋮----
provider: str = "local"
⋮----
license: str = "local_curated"
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> MusicPlacement
⋮----
class SfxPlacement(BaseModel)
⋮----
asset_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
⋮----
at_sec: float = Field(ge=0.0)
⋮----
@model_validator(mode="before")
@classmethod
    def _apply_aliases(cls, data: Any) -> Any
⋮----
merged = dict(data)
⋮----
@model_validator(mode="after")
    def _check_path(self) -> SfxPlacement
max_duration_sec: float = Field(default=2.5, gt=0.05, le=15.0)
category: SfxCategory = "whoosh"
align_peak: bool = True
gain_db: float = Field(default=-18.0, ge=-48.0, le=6.0)
fade_in_sec: float = Field(default=0.01, ge=0.0, le=0.5)
fade_out_sec: float = Field(default=0.08, ge=0.0, le=1.0)
⋮----
reason: str = ""
⋮----
class AudioCueSuggestion(BaseModel)
⋮----
start_sec: float = Field(ge=0.0)
end_sec: float = Field(gt=0.0)
⋮----
suggested_queries: list[str] = Field(
⋮----
score: float = 0.0
signals: list[str] = Field(default_factory=list)
⋮----
gain_db: float = -18.0
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> AudioCueSuggestion
⋮----
class AudioApplyResult(BaseModel)
⋮----
output_dir: str = ""
kdenlive_path: str = ""
manifest_path: str = ""
review_html_path: str = ""
job_state_path: str = ""
music_count: int = Field(default=0, ge=0)
sfx_count: int = Field(default=0, ge=0)
approved_count: int = Field(default=0, ge=0)
dialogue_gain_db: float | None = None
measured_lufs: float | None = None
true_peak_dbtp: float | None = None
effective_lufs: float | None = None
target_reached: bool = True
dialogue_mode_used: str = ""
dialogue_wav_path: str = ""
warnings: list[str] = Field(default_factory=list)
voice_polish: VoicePolishPreset = "clean"
ducking_mode: DuckingMode = "tight_adaptive"
````

## File: vf-captions/src/vf_captions/smart_selector.py
````python
"""Deterministic first-seconds and smart caption range selection."""
⋮----
_EDITORIAL_TERMS = {
_TECH_TERMS = {
_NUMBER_RE = re.compile(r"\d")
_UPPER_RE = re.compile(r"\b[A-Z]{2,}\b")
⋮----
_DANGLING_END_TOKENS = frozenset(
⋮----
_DANGLING_EXTENSION_SEC = 3.5
⋮----
_CONTINUATION_TOKENS = frozenset(
_DEFAULT_EXCLUDE_TERMS = ("porra", "caralho")
⋮----
def _fold_token(token: str) -> str
⋮----
def _ends_with_dangling_token(text: str) -> bool
⋮----
tokens = text.split()
⋮----
def _ends_with_blocked_token(text: str) -> bool
⋮----
last = tokens[-1].rstrip()
⋮----
def _ends_complete_sentence(text: str) -> bool
⋮----
"""True when ``text`` ends a complete sentence.

    Requires terminal punctuation (``.``/``!``/``?``/``…``, optionally
    followed by a closing quote/bracket) and rejects dangling final
    tokens, so truncated fragments like ``"vai a público"`` (no
    punctuation) are never considered complete.
    """
stripped = text.strip()
⋮----
stripped = stripped.rstrip("\"'\u201d\u2019)]\u00bb")
⋮----
"""Extend (\u22643.5 s) or retreat one sentence past a blocked ending."""
⋮----
original_end = group[-1].edited_end_sec
extended = list(group)
⋮----
retreated = list(group[:-1])
⋮----
def _sentence_text(sentence: EditedSentence) -> str
⋮----
"""True when sentence ``index`` continues the previous fragment."""
⋮----
previous_text = _sentence_text(sentences[index - 1]).rstrip()
⋮----
text = _sentence_text(sentences[index]).lstrip()
⋮----
# A bare lowercase start is unreliable in ASR segmentation (many
# legitimate sentences start lowercase); a leading continuation
# connector after an unterminated sentence is the reliable signal.
first_token = _fold_token(text.split()[0])
⋮----
score = 0.0
signals: list[str] = []
⋮----
tokens = {
⋮----
selected = [
⋮----
last_end = max(sentence.edited_end_sec for sentence in selected)
duration = transcript.edited_duration_sec
⋮----
end = min(last_end, duration)
⋮----
end = min(first_seconds, duration)
⋮----
sentences = transcript.sentences
candidates: list[SmartCaptionMoment] = []
seen: set[tuple[float, float]] = set()
⋮----
group: list[EditedSentence] = []
⋮----
candidate_duration = (
⋮----
# Retreat one sentence so the moment starts complete.
# If that sentence is itself a continuation start, skip
# this start index entirely (advance to the next
# complete phrase); overflow likewise skips.
⋮----
group = [sentences[start_index - 1], *group]
⋮----
duration = (
⋮----
fixed_group = _fix_dangling_group(
⋮----
fixed_duration = (
⋮----
start = fixed_group[0].edited_start_sec
end = fixed_group[-1].edited_end_sec
key = (start, end)
⋮----
text = " ".join(_sentence_text(item) for item in fixed_group)
folded_text = _fold_token(text)
⋮----
is_hook = start < hook_window_sec
⋮----
def _distance(first: SmartCaptionMoment, second: SmartCaptionMoment) -> float
⋮----
blocked_windows = tuple(blocked_windows) + tuple(
⋮----
tuple(window)  # type: ignore[arg-type]
⋮----
auto_mode = max_moments <= 0
rotation = [str(name) for name in style_rotation if str(name).strip()]
⋮----
known_presets = (
⋮----
effective_max_moments = max(
⋮----
effective_max_moments = max_moments
target_moments: int | None = None
effective_min_gap_sec = float(min_gap_sec)
effective_coverage_ratio = float(max_coverage_ratio)
⋮----
# Density target from the channel profile: a real target
# the selection strives for (e.g. 4.0/min ~ 3 per 45 s),
# not a hard cap -- auto budgets grow to reach it and the
# gap relaxes so the cadence is physically reachable.
target_moments = max(
⋮----
effective_min_gap_sec = min(
⋮----
effective_coverage_ratio = max(
resolved_exclude_terms: tuple[str, ...] = (
all_candidates = _candidate_windows(
coverage_cap = float(max_coverage_ratio)
⋮----
coverage_cap = min(coverage_cap, 0.22)
⋮----
rigid_free = [
⋮----
candidates = [
⋮----
candidates = rigid_free
complete_pool = [
selected: list[SmartCaptionMoment] = []
⋮----
hook_candidates = [
complete_hook_pool = [
# Completeness veto for hooks: an incomplete hook is rejected
# only when a complete-sentence candidate overlaps the same
# coverage window; distant incomplete hooks stay eligible
# (and punctuation-free transcripts keep working).
hooks = sorted(
hook_cap = min(2, effective_max_moments)
⋮----
already_covers = any(
⋮----
body_complete_pool = [
body = sorted(
⋮----
body_index = 0
⋮----
# A complete-sentence candidate exists in this coverage
# window: never fall back to the truncated fragment.
⋮----
projected = (
⋮----
selected_preset = (
⋮----
fill_pool = body_complete_pool or [
fill_sorted = sorted(
selected_starts = {
⋮----
total_duration = float(transcript.edited_duration_sec)
⋮----
min_coverage = min(0.12, coverage_cap)
target_coverage = min(0.16, coverage_cap)
avoid_windows = [*blocked_windows, *soft_windows]
free_pool = [
selected_keys = {
⋮----
def _coverage() -> float
⋮----
fill_pool = sorted(
gap_floor = min(6.0, effective_min_gap_sec)
gap_steps: list[float] = []
current_gap = effective_min_gap_sec
⋮----
current_gap = max(
⋮----
key = (candidate.start_sec, candidate.end_sec)
⋮----
projected = _coverage() + (
⋮----
"""Compatibility alias accepting explicit ``avoid_windows``."""
blocked = tuple(kwargs.pop("blocked_windows", ()))
````

## File: vf-captions/tests/test_captions_phase1_ass.py
````python
edited_words = [
sentence = EditedSentence(
⋮----
def test_caption_models_and_range_validation() -> None
⋮----
plan = CaptionPlan(width=1920, height=1080)
⋮----
valid = CaptionRange(start_sec=1.0, end_sec=2.0)
⋮----
def test_presets_exact_values_and_auto() -> None
⋮----
bold = PRESETS["yt_bold_karaoke"]
⋮----
short = PRESETS["short_opus_yellow"]
⋮----
box = PRESETS["yt_minimal_box"]
⋮----
status = preset_fonts_status()
⋮----
def test_captions_do_not_import_vf_cut() -> None
⋮----
source_dir = Path(vf_captions.__file__).parent
⋮----
tree = ast.parse(path.read_text(encoding="utf-8"))
⋮----
modules: list[str] = []
⋮----
modules = [alias.name for alias in node.names]
⋮----
modules = [node.module]
⋮----
def test_range_selectivity_and_preset_override() -> None
⋮----
transcript = _transcript(
chunks = build_caption_chunks(
words = [
⋮----
overridden = build_caption_chunks(
preset_names = {
⋮----
overridden_words = {
⋮----
def _dialogue_rows(ass_text: str) -> list[list[str]]
⋮----
def _ass_seconds(value: str) -> float
⋮----
def test_active_word_events_are_sequential_and_kdenlive_ready() -> None
⋮----
ass_text = render_ass(chunks, "active_word")
rows = _dialogue_rows(ass_text)
⋮----
def test_karaoke_fill_preserves_accents_and_srt() -> None
⋮----
transcript = _transcript(words)
⋮----
ass_text = render_ass(chunks, "karaoke_fill")
⋮----
srt_text = render_srt(chunks)
⋮----
def test_escape_and_empty_events(tmp_path: Path) -> None
⋮----
transcript = _transcript([("{chaves}", 1.0, 1.5)])
chunks = build_caption_chunks(transcript, preset="yt_clean")
ass_text = render_ass(chunks)
⋮----
outside = build_caption_chunks(
⋮----
ass_path = tmp_path / "empty.ass"
srt_path = tmp_path / "empty.srt"
⋮----
def test_long_timestamps_and_write_validation(tmp_path: Path) -> None
⋮----
transcript = _transcript([("ok", 0.0, 0.5)])
⋮----
ass_path = tmp_path / "captions.ass"
srt_path = tmp_path / "captions.srt"
⋮----
raw = ass_path.read_bytes()
⋮----
invalid = tmp_path / "invalid.ass"
⋮----
def test_minimum_word_duration_and_fallback_distribution() -> None
⋮----
transcript = _transcript([("curta", 1.0, 1.0)])
⋮----
word = chunks[0].words[0]
⋮----
fallback_sentence = EditedSentence(
fallback = EditedTranscript(
fallback_chunks = build_caption_chunks(
fallback_words = [
⋮----
fonts_dir = tmp_path / "fonts"
⋮----
scans = {"count": 0}
⋮----
def counting_roots() -> list[Path]
⋮----
first = presets_module._installed_font_keys()
⋮----
second = presets_module._installed_font_keys()
⋮----
third = presets_module._installed_font_keys()
⋮----
def test_ass_events_centisecond_monotonic() -> None
⋮----
preset = resolve_preset("editorial_gold", 1920, 1080)
chunk = CaptionChunk(
rows = [
⋮----
def _cs(value: str) -> int
⋮----
spans = [(_cs(row[1]), _cs(row[2])) for row in rows]
⋮----
def test_ass_avoid_bottom_overlap_emits_an8_with_highlight() -> None
⋮----
document = render_ass([chunk])
⋮----
def test_chunker_splits_on_long_pause() -> None
⋮----
def _w(word: str, start: float, end: float) -> EditedWord
⋮----
transcript = EditedTranscript(
⋮----
def test_border_style3_no_scale_zoom() -> None
⋮----
preset = PRESETS["yt_minimal_box"]
⋮----
scales = _re.findall(r"\\fsc[xy](\d+)", document)
⋮----
def test_apply_size_and_position_scales_and_positions() -> None
⋮----
base = resolve_preset("editorial_gold", 1920, 1080)
⋮----
media = apply_size_and_position(base, size="media")
⋮----
portrait = resolve_preset("editorial_gold", 1080, 1920)
grande = apply_size_and_position(portrait, size="grande")
⋮----
lower = apply_size_and_position(
⋮----
center = apply_size_and_position(base, position="center")
⋮----
apply_size_and_position(base, size="enorme")  # type: ignore[arg-type]
⋮----
def test_render_ass_emits_distinct_styles_per_size() -> None
⋮----
chunks = []
⋮----
preset = apply_size_and_position(base, size=size)  # type: ignore[arg-type]
⋮----
caption_size=size,  # type: ignore[arg-type]
⋮----
document = render_ass(chunks)
style_lines = [
⋮----
names = {
⋮----
dialogue_styles = {
⋮----
def test_ass_written_utf8_without_bom(tmp_path: Path) -> None
⋮----
transcript = _transcript([("olá", 0.0, 0.5), ("mundo", 0.6, 1.0)])
⋮----
ass_path = tmp_path / "sem_bom.ass"
srt_path = tmp_path / "sem_bom.srt"
⋮----
text = raw.decode("utf-8")
⋮----
def test_merge_hyphen_tokens_joins_dash_prefixed_word() -> None
⋮----
merged = _merge_hyphen_tokens(
⋮----
def test_merge_hyphen_tokens_keeps_negative_numbers_apart() -> None
````

## File: vf-core/tests/test_core_phase2_kdenlive_and_melt.py
````python
def _property(element: ET.Element, name: str) -> str
⋮----
prop = element.find(f"property[@name='{name}']")
⋮----
def _write_bytes(path: Path, size: int = 32) -> Path
⋮----
def _ass_file(path: Path, *, start: str = "0:00:03.20") -> Path
⋮----
def _profile(width: int, height: int, fps: int) -> KdenliveProfile
⋮----
def test_frames_to_mlt_timecode_exact() -> None
⋮----
cases = [
⋮----
def test_compute_kdenlive_file_hash_rules(tmp_path: Path) -> None
⋮----
small = tmp_path / "small.bin"
⋮----
big = tmp_path / "big.bin"
⋮----
expected = hashlib.md5(
⋮----
missing = tmp_path / "missing.bin"
⋮----
def _rich_spec(tmp_path: Path) -> tuple[KdenliveProjectSpec, Path]
⋮----
source = _write_bytes(tmp_path / "source.mp4")
image = _write_bytes(tmp_path / "overlay.png")
ass = _ass_file(tmp_path / "subtitles.ass")
profile = _profile(1920, 1080, 60)
spec = KdenliveProjectSpec(
⋮----
def test_compile_kdenlive_v11_schema_and_rules(tmp_path: Path) -> None
⋮----
output = tmp_path / "project.kdenlive"
⋮----
root = ET.parse(output).getroot()
⋮----
profile = root.find("profile")
⋮----
main_bin = root.find("playlist[@id='main_bin']")
⋮----
sequence = next(
sequence_uuid = _property(sequence, "kdenlive:uuid")
⋮----
project_tractor = next(
⋮----
sequence_tracks = sequence.findall("track")
⋮----
audio_tractor = root.find("tractor[@id='tractor1']")
video_tractor = root.find("tractor[@id='tractor2']")
⋮----
playlist0 = root.find("playlist[@id='playlist0']")
⋮----
audio_entry = playlist0.find("entry")
⋮----
audio_filter_ids = [
⋮----
playlist2 = root.find("playlist[@id='playlist2']")
⋮----
blank = playlist2.find("blank")
⋮----
video_entry = playlist2.find("entry")
⋮----
video_filter_ids = [
⋮----
transform = next(
rect = _property(transform, "rect")
⋮----
groups_raw = _property(
groups = json.loads(groups_raw)
⋮----
sidecar = output.with_name(f"{output.name}.ass")
⋮----
subtitle_file = sidecar.name
⋮----
subtitle_filter = next(
⋮----
report = validate_kdenlive_file(output)
⋮----
source = _write_bytes(tmp_path / "vertical.mp4")
⋮----
output = tmp_path / "vertical.kdenlive"
⋮----
chain = root.find("chain[@id='chain0']")
⋮----
def _minimal_spec(tmp_path: Path) -> KdenliveProjectSpec
⋮----
def test_track_overlap_and_invalid_subtitles(tmp_path: Path) -> None
⋮----
overlap = KdenliveProjectSpec(
⋮----
missing_ass = _minimal_spec(tmp_path)
⋮----
invalid_ass = tmp_path / "invalid.ass"
⋮----
invalid_spec = _minimal_spec(tmp_path)
⋮----
def test_validation_fails_closed(tmp_path: Path) -> None
⋮----
output = tmp_path / "valid.kdenlive"
⋮----
version = main_bin.find(
⋮----
broken = tmp_path / "broken.kdenlive"
⋮----
def _make_real_mp4(path: Path) -> Path
⋮----
ffmpeg = find_ffmpeg()
⋮----
def _make_png(path: Path) -> Path
⋮----
def _extract_rgb(path: Path, seconds: float, tmp_path: Path) -> np.ndarray
⋮----
raw = tmp_path / f"frame-{seconds:.2f}.rgb"
⋮----
data = np.frombuffer(raw.read_bytes(), dtype=np.uint8)
⋮----
base = _make_real_mp4(tmp_path / "base.mp4")
image = _make_png(tmp_path / "red.png")
ass = _ass_file(tmp_path / "e2e.ass")
⋮----
project = tmp_path / "e2e.kdenlive"
⋮----
output = tmp_path / "e2e.mp4"
result = render_kdenlive_mp4(
⋮----
blue_frame = _extract_rgb(output, 1.5, tmp_path)
red_frame = _extract_rgb(output, 2.5, tmp_path)
subtitle_frame = _extract_rgb(output, 3.5, tmp_path)
red_mask = (
⋮----
changed = (
⋮----
audio_track = spec.tracks[1]
clip = audio_track.clips[0]
update: dict[str, object] = {"gain_db": clip_gain_db}
⋮----
new_clip = clip.model_copy(update=update)
new_track = audio_track.model_copy(update={"clips": [new_clip]})
tracks = list(spec.tracks)
⋮----
output = tmp_path / "clip_gain_keyframes.kdenlive"
⋮----
entry = playlist0.find("entry")
⋮----
volume_filters = [
⋮----
tractor1 = root.find("tractor[@id='tractor1']")
⋮----
tractor_volume = [
⋮----
output = tmp_path / "clip_gain_constant.kdenlive"
⋮----
volume_filter = volume_filters[0]
⋮----
def test_gain_db_bounds_are_validated() -> None
⋮----
base = _make_real_mp4(tmp_path / "gain_base.mp4")
⋮----
loud_project = tmp_path / "gain_0db.kdenlive"
⋮----
loud_root = ET.parse(loud_project).getroot()
loud_tractor = loud_root.find("tractor[@id='tractor1']")
⋮----
quiet_project = tmp_path / "gain_m12db.kdenlive"
⋮----
quiet_root = ET.parse(quiet_project).getroot()
quiet_tractor = quiet_root.find("tractor[@id='tractor1']")
⋮----
gain_filters = [
⋮----
loud_render = render_kdenlive_mp4(
quiet_render = render_kdenlive_mp4(
⋮----
delta_db = quiet_lufs - loud_lufs
⋮----
def _filter_map(element: ET.Element) -> dict[str, str]
⋮----
def test_no_internal_added_on_user_filters(tmp_path: Path) -> None
⋮----
gained_track = audio_track.model_copy(update={"gain_db": -12.0})
⋮----
spec = spec.model_copy(update={"tracks": tracks})
output = tmp_path / "native.kdenlive"
⋮----
internal = [
⋮----
by_id = {
fadein = _filter_map(by_id["fadein"])
⋮----
fadeout = _filter_map(by_id["fadeout"])
⋮----
volume = _filter_map(by_id["volume"])
⋮----
transform_props = _filter_map(transform)
⋮----
video_clip = spec.tracks[0].clips[0]
new_clip = video_clip.model_copy(
new_track = spec.tracks[0].model_copy(update={"clips": [new_clip]})
⋮----
output = tmp_path / "crop_corners.kdenlive"
⋮----
entry = playlist2.find("entry")
⋮----
services = [
⋮----
crop_filter = next(
crop_props = _filter_map(crop_filter)
⋮----
corners_filter = next(
corners_props = _filter_map(corners_filter)
⋮----
elsewhere = tmp_path / "elsewhere"
⋮----
root = tmp_path / "workspace"
deep = root / "a" / "b" / "c"
⋮----
loaded = load_workspace_env(deep)
⋮----
empty_dir = tmp_path / "empty"
⋮----
raw = tmp_path / f"frame-{width}x{height}-{seconds:.2f}.rgb"
⋮----
def _make_split_video(path: Path) -> Path
⋮----
def test_crop_melt_split_screen_no_leak(tmp_path: Path) -> None
⋮----
video = _make_split_video(tmp_path / "split.mp4")
⋮----
project = tmp_path / "crop.kdenlive"
⋮----
rendered = render_kdenlive_mp4(
frame = _extract_frame(
# MLT crop keeps the remaining half at natural size inside the
# qtblend rect: the red left half must be fully gone (no leak)
# and the green right half is visible in the center.
⋮----
center_pixel = frame[640, 360].astype(int)
⋮----
def test_corners_melt_25d(tmp_path: Path) -> None
⋮----
melt = find_melt()
⋮----
query = subprocess.run(
⋮----
blue = _make_real_mp4(tmp_path / "corners_blue.mp4")
⋮----
green = tmp_path / "corners_green.mp4"
⋮----
project = tmp_path / "corners.kdenlive"
⋮----
frame = _extract_rgb(Path(rendered.output_path), 1.0, tmp_path)
center = frame[360, 640].astype(int)
corner = frame[10, 10].astype(int)
⋮----
def test_clip_exceeds_asset_duration_fails_closed(tmp_path: Path) -> None
⋮----
def test_qa_sheet_real_melt_frames(tmp_path: Path) -> None
⋮----
project = tmp_path / "qa.kdenlive"
⋮----
result = generate_qa_contact_sheet(
⋮----
source = _write_bytes(tmp_path / "rich.mp4")
⋮----
message = str(exc_info.value)
⋮----
source = _write_bytes(tmp_path / "guides.mp4")
⋮----
project = tmp_path / "guides.kdenlive"
⋮----
root = ET.parse(project).getroot()
guide_prop = root.find(
⋮----
guides = _json.loads(guide_prop.text or "[]")
⋮----
report = validate_kdenlive_file(project)
⋮----
def test_fade_to_black_real_melt_last_frame(tmp_path: Path) -> None
⋮----
blue = _make_real_mp4(tmp_path / "blue.mp4")
green = tmp_path / "green.mp4"
⋮----
profile = _profile(1280, 720, 30)
⋮----
project = tmp_path / "fade.kdenlive"
⋮----
output = tmp_path / "fade.mp4"
⋮----
solid = _extract_rgb(output, 1.2, tmp_path)
last = _extract_rgb(output, 2.97, tmp_path)
solid_center = solid[360, 640].astype(int)
last_center = last[360, 640].astype(int)
# Solid top clip dominates mid-window (green >> blue)...
⋮----
# ...and by the last faded frame V1 (blue) is back.
⋮----
def test_directed_samples_motion_stable_point(tmp_path: Path) -> None
⋮----
manifest = _Manifest(
manifest_path = tmp_path / "motion.json"
⋮----
job_path = tmp_path / "job_state.json"
⋮----
samples = _directed_samples(
⋮----
labels = [label for _frame, label in samples]
⋮----
def test_qa_sheet_portrait_full_span_complement(tmp_path: Path) -> None
⋮----
video = tmp_path / "long_portrait.mp4"
⋮----
clip = KdenliveClipItem(
⋮----
project = tmp_path / "long_qa.kdenlive"
⋮----
ass_path = tmp_path / "cap.ass"
⋮----
manifest_path = tmp_path / "captions.json"
````

## File: vf-cut/tests/test_v44_bridge_and_kdenlive26.py
````python
tokens = text.split()
step = (end_sec - start_sec) / max(1, len(tokens))
words = [
⋮----
def _fake_media(tmp_path: Path) -> models.MediaInfo
⋮----
source = tmp_path / "source.mp4"
⋮----
payload = {
⋮----
info = media.probe_media(source)
clips = [
work = tmp_path / f"work_{source.stem}"
⋮----
plan = planner.build_cut_plan(
⋮----
info = _fake_media(tmp_path)
⋮----
plan = planner.build_plan(
transcript = planner_reports.build_edited_transcript(plan, clips)
⋮----
clip_sentences = [
⋮----
source = make_mp4("dry.mp4", seconds=1.0)
⋮----
work = tmp_path / "work_dry"
⋮----
source = tmp_path / f"plan_{cut_mode}.mp4"
⋮----
info = models.MediaInfo(
⋮----
plan = _plan_60(tmp_path, cut_mode=cut_mode)
project = nle.write_kdenlive(
report = validate_kdenlive_file(project)
⋮----
root = ET.parse(project).getroot()
profile = root.find("profile")
⋮----
main_bin = root.find("playlist[@id='main_bin']")
⋮----
version = main_bin.find(
⋮----
sequence = next(
⋮----
project_tractor = next(
⋮----
groups = json.loads(
⋮----
children = group["children"]
⋮----
audio_filter_ids = {
⋮----
validation = nle.validate_nle_file(
⋮----
source = make_mp4(
⋮----
project = nle.write_kdenlive(plan, tmp_path / "render.kdenlive")
output = tmp_path / "render.mp4"
result = render_kdenlive_mp4(
rendered = Path(result.output_path)
⋮----
probe = media.probe_media(rendered)
⋮----
source = make_mp4("kdenlive_only.mp4", seconds=1.0)
⋮----
output = tmp_path / "kdenlive_only"
payload = mcp_server._export_impl(
⋮----
job_path = Path(str(payload["job_state_path"]))
transcript_path = Path(
base_path = Path(str(payload["base_timeline_path"]))
⋮----
job = read_json_model(job_path, JobState)
⋮----
base = read_json_model(base_path, BaseTimeline)
⋮----
transcript = read_json_model(
⋮----
job = read_json_model(
⋮----
base = read_json_model(
⋮----
source = make_mp4("dry_export.mp4", seconds=1.0)
⋮----
output = tmp_path / "dry_export"
⋮----
source = make_mp4("envelope2b.mp4", seconds=2.0)
⋮----
output = tmp_path / "envelope2b"
⋮----
project = compile_envelope_kdenlive(
⋮----
source_a = make_mp4("a.mp4", seconds=1.2)
source_b = make_mp4("b.mp4", seconds=1.0)
⋮----
shared_output = tmp_path / "shared"
⋮----
payloads = list(
⋮----
transcript_paths = {
base_paths = {
job_paths = {
⋮----
preview_job = read_json_model(
kdenlive_job = read_json_model(
⋮----
preview_mp4 = Path(preview_job.base_video)
_clean_stem = preview_mp4.stem.removesuffix("_preview")
⋮----
preview_transcript = read_json_model(
kdenlive_transcript = read_json_model(
⋮----
html_path = tmp_path / "transcript_check.html"
result = build_transcript_check_html(
text = result.read_text(encoding="utf-8")
⋮----
def test_export_publishes_bus_artifacts(tmp_path: Path, make_mp4) -> None
⋮----
source = make_mp4("bus_pub.mp4", seconds=1.0)
⋮----
output = tmp_path / "bus_out"
⋮----
envelope = read_json_model(
expected_bins = int(round(plan.edited_duration_sec * 100))
⋮----
source_transcript = read_json_model(
⋮----
plan = plan.model_copy(update={"aligned_clip_ids": [1]})
edited = planner_reports.build_edited_transcript(
by_clip = {}
⋮----
texts1 = [word.word for word in by_clip["1"]]
⋮----
source = planner_reports.build_source_transcript(plan, clips)
⋮----
edited = planner_reports.build_edited_transcript(plan, clips)
⋮----
work = tmp_path / "work_locate"
⋮----
result = mcp_server._locate_phrase_impl(
⋮----
match = result["matches"][0]
⋮----
missing = mcp_server._locate_phrase_impl(
⋮----
def test_export_writes_edited_script_txt(tmp_path: Path, make_mp4) -> None
⋮----
source = make_mp4("bus_script.mp4", seconds=1.0)
⋮----
output = tmp_path / "bus_script_out"
⋮----
script_path = Path(str(payload["edited_script_path"]))
⋮----
content = script_path.read_text(encoding="utf-8")
⋮----
dry = mcp_server._export_impl(
⋮----
wav_path = tmp_path / "voice.wav"
⋮----
work = tmp_path / "work_audio"
⋮----
def fake_transcribe(clips_in, _audio, **_kwargs)
⋮----
clips_out = []
⋮----
result = mcp_server._analyze_impl(
⋮----
canvas = work / ".voice_canvas.mkv"
⋮----
output = tmp_path / "audio_out"
⋮----
def test_export_applies_text_corrections(tmp_path: Path, make_mp4) -> None
⋮----
source = make_mp4("corr.mp4", seconds=1.0)
⋮----
output = tmp_path / "corr_out"
⋮----
script = Path(str(payload["edited_script_path"])).read_text(
⋮----
source = make_mp4("layout.mp4", seconds=1.0)
⋮----
output = tmp_path / "layout_out"
⋮----
root_files = {
⋮----
assert payload["shared_cache"]["published"] is True  # type: ignore[index]
⋮----
status = mcp_server._reuse_or_status_impl(
⋮----
cloned_job = read_json_model(
⋮----
def test_export_preview_via_melt_real(tmp_path: Path, make_mp4) -> None
⋮----
source = make_mp4("preview_melt.mp4", seconds=1.5)
⋮----
output = tmp_path / "preview_melt_out"
⋮----
preview = payload["outputs"][0]
⋮----
probe = media.probe_media(Path(str(preview["path"])))
⋮----
source = make_mp4("shared_project.mp4", seconds=1.5)
⋮----
output = tmp_path / "shared_project_out"
⋮----
by_target = {item["target"]: item for item in payload["outputs"]}
⋮----
source = make_mp4("publish_meta.mp4", seconds=1.5)
⋮----
output = tmp_path / "publish_out"
⋮----
base_export = Path(
⋮----
str(payload["shared_cache"]["base_export"])  # type: ignore[index]
⋮----
meta = json.loads(
⋮----
job = read_json_model(Path(str(payload["job_state_path"])), JobState)
⋮----
source = make_mp4("reuse_auto.mp4", seconds=1.5)
⋮----
output = tmp_path / "reuse_auto_out"
exported = mcp_server._export_impl(
assert exported["shared_cache"]["published"] is True  # type: ignore[index]
⋮----
status = mcp_server._reuse_or_status_impl(str(source))
⋮----
for entry in status["available_bases"]  # type: ignore[index]
````

## File: vf-cut/README.md
````markdown
# vf-cut v5.5.0

Motor standalone de decupagem **Clipe-Primeiro / Silêncio-Primeiro** para
vídeos falados. Detecta fala com gate dual-band, transcreve apenas os clipes,
planeja cortes determinísticos, aplica guardas editoriais, exporta o
projeto Kdenlive e, opt-in, MP4 `preview`/`final` renderizado via melt.

## Instalação em 2 passos

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core[asr]`, `vf-cut[align]` e
`vf-captions[asr]`, valida os três e configura `TesteRapido/` com todos os
MCPs. Os bats deste pacote são wrappers de compatibilidade.

1. **Instalar o motor (uma única vez):**
   dê duplo clique em `instalar_vf_cut.bat`.
   O script instala/valida `uv`, roda `uv sync --extra align`, verifica
   FFmpeg/ffprobe e executa `vf-cut health`. O health agora prova um forward
   real do CTC e mostra `aligner.probe.ok`/`device_used`; ele **não** pergunta
   pasta de projeto e **não** instala Qwen.

2. **Preparar cada pasta de edição:**
   execute:
   ```bat
   preparar_pasta_vf_cut.bat "C:\Edicao\Meu Video"
   ```
   Sem argumento, o script pede o caminho. Ele registra o MCP apenas em
   `<pasta>\opencode.json`, copia o `AGENTS.md` e preserva configurações
   existentes.

Requisitos: Windows 11 x64 ou Linux, Python >= 3.11, `uv`, FFmpeg/ffprobe no
PATH e internet na primeira execução. O modelo Whisper `large-v3` é baixado no
primeiro `cut_analyze`.

No Windows, o instalador encerra `vf-cut-mcp.exe`, seta `PYTHONUTF8=1` e
`PYTHONIOENCODING=utf-8` e grava essas variáveis no `opencode.json`; o
`setup_local.py` preserva outras configurações existentes.

## Arquitetura real v5.5.0

1. **Gate dual-band** (`clips.py`): RMS + fricativas `2,5–7,5 kHz`,
   snap acústico, proteção de `/s/` final, offset A/V OBS clampado em
   `[-0,5, 0,5] s` e preservação de blocos `non_speech_audio`.
2. **Auto-Glossário** (`asr.py`): com `sample_only=True`, transcreve até
   três fatias reais de ~30 s (`<= 90 s`), devolve `sample_text` e reutiliza
   WAV/RMS. No modo amostra (`sample_only=True`), não grava
   `transcript.json`; a análise completa reutiliza WAV/RMS e `raw_clips.json`.
3. **Whisper `large-v3` + alinhador CTC** (`asr.py`/`aligner.py`):
   transcrição isolada por clipe (`isolate_clips=True`, 1 chamada por clipe,
   pad de `0,25 s`), split de clipe `> 25 s` no vale RMS, resgate de clipes
   subtranscritos, alucinações isoladas (`Tchau`, `Aham`, `Ahem, ahem`,
   `Cof, cof`, `Teste`, `E aí` isolado, créditos), pontuação isolada,
   sussurros e timestamps absolutos. Nos clipes aparados, `aligner.py`
   realinha fonemas com wav2vec2 CTC: monta `Wav2Vec2Processor` com
   `Wav2Vec2FeatureExtractor` + `Wav2Vec2CTCTokenizer` (sem `AutoProcessor`,
   `pyctcdecode` ou `kenlm`), move os inputs para o device real do modelo,
   usa Viterbi vetorizado, separador `|` e acentos nativos PT-BR, cache em
   memória + `aligned_words.json`, fallback único CUDA → CPU e
   `aligner_error` explícito. Em clipes alinhados, o corte de cauda nunca
   recua antes de `lower`; a extensão pós-spike vai até `+60 ms` e para no 1º
   mínimo local.
4. **Planner modular + Gate Triplo** (`planner.py`, `planner_trims.py`,
   `planner_gates.py`, `planner_reports.py` e `planner_build.py`): retakes,
   `short_boundary_echo` com offsets `0..2`, `destructive_drop_warnings`
   fail-closed e `broken_continuity_warnings`. Inversão de take (inclusive via
   `trim_start`) é inviolável; conteúdo editorial único exige `>= 5` palavras
   para confirmação de descarte; eco de 1 palavra após `.!?` é bloqueante.
   Cobertura de descarte usa janelas locais de clipes mantidos
   (`max_adjacent=2` para clipe único e `3` para grupos); `ABORTED` longo é
   inviolável; sujeito antes de pronome anafórico, eco com `, tá?`/`, né?`,
   prefixo exato `2..4` e overlap `14/24` também bloqueiam.
5. **`trim_clips` + `excise_ranges`**: corte no início, fim, ambos ou no
   meio do clipe; validação fail-closed de `expected_start_word`/
   `expected_end_before_word`; `_tail_protected_cut` usa vale físico
   pico-a-pico entre a palavra mantida e a descartada, preserva decaimento
   RMS/HF, adiciona cushion de até `+35 ms` na cauda e `15 ms` no ataque, sem
   invadir a palavra vizinha; fade normal `5 ms` e fade forçado `6 ms` no
   `tight`; padding nunca re-invade a borda aparada. Em fala colada sem vale
   seguro, `suggested_action` inclui `force: True`; preposição suspensa
   (`no...`, `do...`) sugere `trim_end` apenas da última palavra.
6. **Silêncios longos**: gaps `>= 30 s` recebem probe visual
   `static_pause` / `active_visual_broll` fora de `dry_run`.
7. **Verificação read-only** (`verify.py`): `cut_plan(..., verify_audio=True)`
   costura o áudio editado em RAM só em fronteiras de segmento, mede
   silêncios mortos `>= 0,45 s`, roda Whisper sem cortar nada e grava
   `verify_report.json` + `verify_script.md` com problemas ouvidos, emendas e
   o roteiro contínuo para a 2ª passada da LLM. As emendas fatiam o texto em
   48 kHz, sem `[sem texto]` falso. A checagem textual de junção detecta
   ecos/retakes mesmo quando o Whisper deduplica (`junction_echo`/
   `junction_retake`). `plan_signature` detecta plano alterado depois do
   verify; pendências de repetição trazem `numbered_words`, `fuzzy_restart` e
   `discard_range_suggestion` em `source_sec`. A checagem de junção também
   cobre prefixo curto `2..4` e overlap `14/24`. Autocorreção com troca de
   palavra (`autocorrection: true`) é inviolável e não pode ser liberada por
   `confirm_verify_clip_ids`.
8. **Gate de exportação**: `cut_plan` retorna `verify_passed`; a tool pública
   `cut_export` usa `require_verify=True` e bloqueia com `verify_not_run` ou
   `verify_issues_pending` até o verify passar limpo. `confirm_verify_clip_ids`
   é separado de `confirmed_keep_clip_ids`, só deve ser usado em ênfase
   retórica idêntica e nunca em autocorreção; liste no relatório final.
   Guardas adicionais: retake curto, conteúdo único/data exclusiva,
   `excise_ranges`/`discard_ranges` e CTA editorial único.
9. **Exportação** (`nle.py` + `vf_core.melt`): `kdenlive` (default) e
   `preview`/`final` MP4 opt-in renderizando o `.kdenlive` gerado via
   melt — fail-closed `melt_missing` sem melt — com validação de
   frames/duração; exports concorrentes são serializados por lock de
   `work_dir`. Targets legados retornam `unsupported_export_target`.
10. **Autonomia**: `AGENTS.md` define um único bloco inicial com
    `tight` + `hard` + `kdenlive` (`preview`/`final` são opt-in via melt); depois disso, zero perguntas até
    o export.

### Planner modular v4.3.0

`planner.py` ficou como orquestrador (<= 650 linhas) e delega para módulos sem
import circular: `planner_trims.py` (cortes acústicos e trims),
`planner_gates.py` (gate triplo, guardas e cobertura), `planner_reports.py`
(auditoria, review script e CSV) e `planner_build.py` (quantização, grupos,
J/L-cut e montagem do `CutPlan`). Todos os símbolos continuam re-exportados
por `vf_cut.planner`.

Ajustes editoriais/acústicos da v4.3.0:

1. Vale CTC ampliado até 300 ms em pausas reais.
2. Eco discursivo de 1 conteúdo + tag não bloqueia `trim_start`.
3. `ABORTED` é removido após `trim_end` que deixa a frase limpa.
4. Split VAD colado em preposição não dispara `trailing_preposition`.
5. Match contíguo de 2 tokens só bloqueia quando está na borda real.
6. Cobertura local por clipes adjacentes + guarda para clipe único com 0% de
   cobertura.
7. `prefer_trim_tail` orienta o corte de cauda em clipes longos com `...`.

### Correções v4.4.0

1. Exports concorrentes usam lock por `work_dir`, blocos atômicos e temporários
   com UUID; o MP4 final não colide no mesmo `output_dir`.
2. `cut_plan(verify_audio=True)` faz auto-merge do plano salvo e preserva
   `discard_ranges` com `reason="range"` no `update_mode="merge"`.
3. Reinício interno fuzzy sem pontuação (`C81`) e
   `discard_range_suggestion` preservam integralmente o 2º take.
4. `verify._junction_text_repetitions` fecha os escapes `C56→C57`,
   `C88→C90` e `C98→C101`.
5. Vale alinhado aceita queda menor que 3 dB e não avança sobre RMS crescente.
6. `planner_gates` blinda `C56`, `C88`, `C90`, `C98`, `C61`, `C89`, `C34`,
   `C69`, `C10`, `C58` e `C120→C124`.

### Instaladores separados v5.5.0

O core e o cut têm instaladores e pastas independentes:

- **vf-core:** `instalar_vf_core.bat` e `preparar_pasta_vf_core.bat`
  instalam/validam o `vf-core` e criam `work/`, `output/`, `vf_core.json` e
  `VF_CORE_GUIDE.md`, sem registrar MCP e sem tocar no `opencode.json` global.
- **vf-cut:** `instalar_vf_cut.bat` e `preparar_pasta_vf_cut.bat` continuam
  responsáveis pelo motor de decupagem, MCP local e projeto de edição.

A ponte entre os dois é feita pelos arquivos `edited_transcript.json` e
`job_state.json` gerados no `cut_plan`/`cut_export`.

**Aplicando o preset v5.5.0:** rode `instalar_vf_cut.bat` e
`preparar_pasta_vf_cut.bat` uma vez; depois rode
`cut_health(work_dir, probe_aligner=True)` e confirme `aligner.probe.ok: true`.
O `opencode.json` deve conter `PYTHONUTF8=1` e `PYTHONIOENCODING=utf-8`.
Use `cut_analyze(..., force=True)` se o extra `align` tiver mudado; nas
próximas execuções o cache do ASR é reutilizado.

### Correções v5.5.0

1. `verify` ignora decimais quebrados (`"1 .1"`/`"2."` + `"2"`) em
   `consecutive_word` sem deixar de bloquear `"1 1"`/`"um um"`.
2. `_phonetic_stumble` e `_short_boundary_echo_residuals` não tratam
   `começo?` -> `Como...` como gagueira (pergunta/função interrogativa),
   preservando `tecto.` -> `Técnico, tá?`.
3. `_internal_restart_residuals` consolida reinícios encadeados na cauda em
   um único `trim_end_before_word_index`; `_annotate_destructive_trim`
   rejeita `trim_start` que causaria inversão de take e prefere cortar a
   cauda do clipe anterior.
4. Rode `auto_apply_safe_actions=True` primeiro sem listas manuais e depois
   refine com `update_mode="merge"` + `add_discard_clip_ids`/`add_trim_clips`;
   `_plan_impl` avisa `auto_apply_replaced_saved_plan` quando um `replace`
   com listas manuais sobrescreve um plano salvo.
5. O glossário pós-transcrição filtra palavras comuns PT (`Esse`, `modelo`,
   `Neve` etc.) e siglas isoladas de 1 ocorrência (`SWI`, `BENT`), mantendo
   marcas recorrentes (`DeepSWE`, `AgentTab`).

### Correções v5.4.0

1. `cut_plan(update_mode="merge", remove_discard_clip_ids=[...])` realinha automaticamente clipes restaurados (inclusive `HALLUCINATION`), refletindo em `aligned_clip_ids` e `aligned_words.json`.
2. `add_trim_clips` conflitante retorna erro estruturado com `fix_hint` (`trim_bounds_conflict`, `trim_word_mismatch`, `trim_index_out_of_range`, `overlapping_excisions`), nunca `internal_error`.
3. `cut_plan(update_mode="replace", dry_run=True)` com `trim_clips` explícito avisa `replace_dropped_previous_trims` e orienta `update_mode="merge"` + `add_trim_clips`.
4. No verify, eco de cauda em clipe anterior com `>= 5` palavras sugere `trim_end_before_word_index` em vez de `drop_clip_ids`; clipes curtos (`<= 4`) mantêm o drop.
5. O gate numérico trata `4`↔`quatro` (e demais números PT 0–20, dezenas 30–90, `cem`/`cento`, `mil`) como equivalentes; o pós-glossário filtra ruído coloquial e exige recorrência para termos comuns.
6. `cut_export(..., text_corrections={...})` corrige grafias pontuais no transcript+roteiro sem re-rodar ASR.

## Tools MCP

| Tool | Função |
| --- | --- |
| `cut_health` | FFmpeg, CUDA/NVENC, disco, Silero VAD, `code_mtime` e probe real do alinhador CTC (`aligner.probe.ok`/`device_used`). |
| `cut_analyze` | Detecta clipes e transcreve fala; aceita `sample_only`. |
| `cut_transcript` | Lista clipes com `start_sec`/`end_sec`, flags e palavras. |
| `cut_plan` | Gate Triplo, `excise_ranges`, gaps visuais, `verify_audio`, `verify_passed`, `confirm_verify_clip_ids`, `aligned_clip_ids`, `aligner_error` e `dry_run`. |
| `cut_export` | Kdenlive (default) e MP4 `preview`/`final` opt-in via melt; `require_verify=True` bloqueia gates pendentes; aceita `text_corrections` (dict `grafia -> correção`) para corrigir transcript+roteiro sem 3ª passada de ASR. |
| `cut_reuse_or_status` | Reusa a base verificada do `_vf_cache/` (clone) ou diagnostica cache miss sem rodar Whisper. |
| `cut_locate_phrase` | Localiza palavra/frase no transcript pré-corte com `clip_id`, índices de palavra e `numbered_words` exatos. |

O playbook operacional está em `AGENTS.md`.

## CLI

```bash
vf-cut health
vf-cut analyze video.mp4 ./work --language pt --model-size large-v3
vf-cut analyze video.mp4 ./work --sample-only
vf-cut analyze video.mp4 ./work --glossary "Sam Altman" --glossary "Anthropic"
vf-cut plan ./work --dry-run
vf-cut plan ./work --verify-audio
vf-cut plan ./work --discard-clip-id 3
vf-cut plan ./work --update-mode merge --add-discard-clip-id 7
vf-cut plan ./work --confirm-verify-clip-id 12
vf-cut export ./work --output-dir ./exports
```

### Benchmark

```bash
uv run python -m vf_cut.benchmark \
  --video video.mp4 \
  --golden tests/fixtures/golden.json \
  --aggressiveness balanced
```

O comando grava `benchmark_report.json` e `benchmark_report.md`.

## Instalação manual

```bash
uv sync --extra align
uv run vf-cut health
```

O alinhador CTC usa o extra `align` (PyTorch + transformers) e monta o
processor com `Wav2Vec2FeatureExtractor` + `Wav2Vec2CTCTokenizer`; não usa
`pyctcdecode` nem `kenlm`. Há fallback CPU, mas CUDA é recomendado para os
clipes aparados. O backend opcional `crisper_whisper` usa:

```bash
uv sync --extra crisper
```

## Validação

```bash
uv run ruff check src tests
uv run pytest -q
uv run vf-cut health
uv sync --dry-run --extra align --python-platform x86_64-pc-windows-msvc
```
````

## File: vf-motion/src/vf_motion/camera_fx.py
````python
"""Camera effects on the main ``V1`` track, synced to spoken content."""
⋮----
PUNCH_IN_INTENSITY = 1.14
ZOOM_IN_END_SCALE = 1.12
DRIFT_PAN_SCALE = 1.06
⋮----
_PIVOT_PHRASES = (
_CLOSING_MARKERS = (
_METRIC_UNIT_RE = re.compile(
_MIN_SEMANTIC_SCORE = 2.5
⋮----
rect_w = max(2, int(round(width * scale)))
rect_h = max(2, int(round(height * scale)))
⋮----
def _dedupe_sorted(keyframes: list[dict[str, Any]]) -> list[dict[str, Any]]
⋮----
by_offset: dict[int, dict[str, Any]] = {}
⋮----
"""Build scale keyframes (offsets relative to the fx window start)."""
duration = max(1, int(duration_frames))
last = duration - 1
⋮----
def sample(scale_at: Any, count: int = 9) -> list[dict[str, Any]]
⋮----
points: list[dict[str, Any]] = []
steps = max(2, min(count, duration))
⋮----
offset = (
frac = offset / last if last > 0 else 1.0
⋮----
points = [
steps = max(2, min(9, last))
⋮----
offset = 1 + int(round(step * (last - 1) / (steps - 1))) if steps > 1 else last
frac = (offset - 1) / max(1, last - 1)
⋮----
points = []
⋮----
offset = int(round(step * (last - 1) / (steps - 1))) if steps > 1 else last - 1
frac = offset / max(1, last - 1)
⋮----
ramp = max(1, min(duration // 3, int(round(duration * 0.12)) or 1))
⋮----
rect_w = max(2, int(round(width * DRIFT_PAN_SCALE)))
slack = max(0, rect_w - width)
⋮----
steps = max(2, min(9, duration))
⋮----
ramp = max(
⋮----
steps = max(2, min(7, duration))
⋮----
_fold = fold_text
⋮----
def _sentence_text(sentence: EditedSentence) -> str
⋮----
windows: list[tuple[float, float]] = []
⋮----
"""Snap fx edges to nearest V1 cut within 0.25 s.

    Each edge snap is rejected individually when it would make
    the interval intersect ``blocked_windows``, exceed
    ``duration_sec``, or shrink below 1.0 s; the original edge
    is kept in that case.
    """
profile = getattr(base_timeline, "profile", None)
fps_num = int(getattr(profile, "fps_num", 0) or 0)
fps_den = int(getattr(profile, "fps_den", 0) or 1)
⋮----
fps = fps_num / fps_den
boundaries: set[float] = {0.0}
⋮----
start = clip.timeline_in_frame / fps
⋮----
def snap(value: float) -> float
⋮----
nearest = min(boundaries, key=lambda b: abs(b - value))
⋮----
def _snap_ok(start: float, end: float) -> bool
⋮----
snapped: list[CameraFxSuggestion] = []
⋮----
orig_start = float(suggestion.start_sec)
orig_end = float(suggestion.end_sec)
cand_start = snap(orig_start)
new_start = (
cand_end = snap(orig_end)
new_end = (
⋮----
def _word_count(folded: str) -> int
⋮----
"""Suggest V1 camera effects on semantic emphasis (default).

    Triggers (score >= 2.5): hook opening (< 15 s, snap_zoom_in
    3.5), explicit contrast pivot (jump_punch_in 3.2), metric with
    a real unit (jump_punch_in 3.0), direct question with >= 4 words
    (punch_in 2.8) and final closing/CTA (zoom_out 3.0). Generic
    speech and isolated numbers never trigger. Hybrid/cadence modes
    add periodic fills (~18 s) in free stretches. Windows covered by
    approved B-roll (V2) or motion graphics (V3) are avoided.
    """
duration = float(transcript.edited_duration_sec)
⋮----
quota = max(3, min(10, int(duration // 75)))
⋮----
quota = int(max_effects)
⋮----
sentences = sorted(
⋮----
blocked_windows = _manifest_windows(broll_manifest) + _manifest_windows(
⋮----
blocked_windows = blocked_windows + occupancy.intervals(
except Exception:  # noqa: BLE001 - occupancy is best-effort
⋮----
fill_effects: tuple[CameraFxKind, ...] = (
⋮----
def usable(start: float, end: float) -> bool
⋮----
end = min(end, duration)
⋮----
candidates: list[
⋮----
last_index = len(sentences) - 1
⋮----
text = _sentence_text(sentence)
folded = _fold(text)
start = float(sentence.edited_start_sec)
end = float(sentence.edited_end_sec)
pivot = next(
⋮----
is_closing = index == last_index or any(
⋮----
# Chronological greedy pass: earlier (then higher-score) candidates
# win; min_gap and V2/V3 coverage prune the rest.
⋮----
suggestions: list[CameraFxSuggestion] = []
last_start: float | None = None
⋮----
last_start = float(start)
⋮----
selected = suggestions[:quota]
⋮----
selected = _cadence_fill(
⋮----
selected = _snap_to_v1_boundaries(
⋮----
"""Fill free stretches every ~18 s without repeating effects.

    Each fill carries the real spoken text of the sentence covering the
    fill start; stretches without speech are skipped (never silent).
    """
⋮----
occupied = sorted(
free: list[tuple[float, float]] = []
cursor = 0.0
⋮----
cursor = max(cursor, win_end)
⋮----
result = list(selected)
last_effect = result[-1].effect if result else None
⋮----
at = free_start + 18.0
⋮----
sentence = _sentence_covering(sentences, at)
spoken_text = (
⋮----
effect = next(
⋮----
last_effect = effect
⋮----
# Enforce zero consecutive repeats after sorting (semantic picks
# may sit between fills): reassign fill effects when colliding.
⋮----
replacement = next(
````

## File: vf-motion/src/vf_motion/renderer.py
````python
"""Frame-by-frame alpha WebM rendering via the local system browser."""
⋮----
class MotionRenderError(RuntimeError)
⋮----
"""Render failure with a stable machine-readable code."""
⋮----
def __init__(self, code: str, message: str = "") -> None
⋮----
"""Return fixed 2.5D corner presets (tilt_left / tilt_right)."""
⋮----
def _webm_has_alpha(path: Path) -> bool
⋮----
"""Compatibility wrapper over ``vf_core.probe_webm_has_alpha``."""
⋮----
_kill_process_tree = kill_process_tree
⋮----
class _PersistentBrowserAdapter
⋮----
"""Adapt a persistent context to the browser calls renderers use.

    ``BrowserContext.new_page`` rejects the ``viewport`` kwarg that
    ``Browser.new_page`` accepts, so the viewport is applied with
    ``set_viewport_size`` right after page creation instead.
    """
⋮----
def __init__(self, context: Any) -> None
⋮----
def new_page(self, *, viewport: Any = None) -> Any
⋮----
page = self._context.new_page()
⋮----
def close(self) -> None
⋮----
chromium = playwright.chromium  # type: ignore[attr-defined]
args = ["--no-sandbox", "--disable-gpu"]
⋮----
# Playwright rejects --user-data-dir on launch(); a dedicated
# temp profile must go through launch_persistent_context.
context = chromium.launch_persistent_context(
⋮----
def _has_running_loop() -> bool
⋮----
class MotionBrowserSession
⋮----
"""One Playwright browser reused across multiple graphic renders.

    When entered from a thread with a running asyncio event loop
    (e.g. a FastMCP coroutine), launch, renders and close all run
    on a single dedicated worker thread -- the Playwright Sync API
    is not safe to drive from an event-loop thread. Without a
    running loop everything runs on the calling thread directly.
    """
⋮----
def __init__(self, *, browser_path: Path | None = None) -> None
⋮----
def _enter_sync(self) -> MotionBrowserSession
⋮----
executable = self._browser_path or find_windows_browser()
⋮----
playwright = self._playwright_cm.__enter__()
⋮----
def _exit_sync(self) -> None
⋮----
def _close_browser_and_profile(self) -> None
⋮----
def _call_on_session_thread(self, func: Any, *args: Any, **kwargs: Any) -> Any
⋮----
def __enter__(self) -> MotionBrowserSession
⋮----
def __exit__(self, *_exc: Any) -> bool
⋮----
executor = self._executor
⋮----
"""Render via worker thread when called inside an event loop."""
⋮----
# A shared session browser must stay on its creating thread.
⋮----
"""Render HTML frames to an atomic VP9 yuva420p WebM with real alpha."""
browser_path: Path | None = None
⋮----
browser_path = find_windows_browser()
⋮----
effective_fps = min(int(fps), 30)
dest = Path(output_webm).expanduser()
⋮----
dest = dest.with_suffix(".webm")
⋮----
temporary = dest.with_name(
total_frames = max(1, int(round(duration_sec * effective_fps)))
budget = _render_budget(total_frames, timeout_sec)
deadline = time.monotonic() + budget
progress = TaskProgress(
⋮----
def _check_deadline() -> None
⋮----
ffmpeg = find_ffmpeg()
page: Any = None
process: subprocess.Popen[bytes] | None = None
profile_dir: Path | None = None
stderr_file: Any = None
stderr_path: Path | None = None
⋮----
owns_browser = browser is None
playwright_cm = (
⋮----
profile_dir = Path(
browser = _launch_browser(
⋮----
page = browser.new_page(
⋮----
stderr_file = tempfile.NamedTemporaryFile(
stderr_path = Path(stderr_file.name)
process = subprocess.Popen(
⋮----
progress_step = min(
last_progress_at = time.monotonic()
⋮----
now = time.monotonic()
⋮----
last_progress_at = now
⋮----
png = page.screenshot(
⋮----
remaining = deadline - time.monotonic()
⋮----
return_code = process.wait(timeout=remaining)
⋮----
stderr_tail = b""
⋮----
stderr_tail = stderr_path.read_bytes()[-500:]
⋮----
probe = probe_media(temporary)
⋮----
@dataclass
class HtmlBatchRenderJob
⋮----
"""One HTML graphic in a persistent-browser batch render."""
⋮----
html_content: str
output_webm: Path
asset_id: str = ""
width: int = 1920
height: int = 1080
fps: int = 30
duration_sec: float = 3.0
⋮----
def _emit_batch_progress(callback: Any, event: dict[str, Any]) -> None
⋮----
except Exception:  # noqa: BLE001 - progress is best-effort
⋮----
probes: dict[str, MediaProbe] = {}
errors: dict[str, BaseException] = {}
session: MotionBrowserSession | None = None
browser = shared_browser
⋮----
session = MotionBrowserSession()
⋮----
browser = session.browser
⋮----
key = job.asset_id or str(index)
⋮----
started = time.monotonic()
⋮----
probe = _render_html_alpha_webm_sync(
⋮----
except BaseException as exc:  # noqa: BLE001 - per-item isolation
⋮----
"""Render a batch reusing ONE Chromium for the whole lote.

    Returns ``(probes, errors)`` keyed by ``asset_id`` (or index).
    Honors ``per_item_timeout_sec`` and ``cancel_event`` per item;
    the shared browser must stay on its creating thread (pass a
    ``MotionBrowserSession`` to reuse an already-open browser).
    """
⋮----
"""Capture scrolling via worker thread inside event loops."""
⋮----
"""Capture a scrolling web page screenshot sequence to MP4."""
⋮----
dest = Path(output_mp4).expanduser()
⋮----
dest = dest.with_suffix(".mp4")
⋮----
total_frames = max(1, int(round(duration_sec * fps)))
⋮----
profile_dir = Path(tempfile.mkdtemp(prefix="vf-motion-profile-"))
⋮----
moment = frame / float(fps)
⋮----
png = page.screenshot(type="png")
⋮----
def _worker_main(argv: list[str]) -> int
⋮----
"""Render one graphic in an isolated subprocess (``--worker``)."""
⋮----
spec = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
⋮----
"""Render via a killable subprocess worker with a hard deadline.

    The worker owns its browser and FFmpeg child processes; on
    timeout the whole tree is killed via ``kill_process_tree`` so
    no Chromium/FFmpeg orphan survives.
    """
⋮----
total_frames = max(1, int(round(float(duration_sec) * effective_fps)))
budget = (
⋮----
spec_path = Path(raw) / "job.json"
stderr_path = Path(raw) / "worker.stderr.log"
⋮----
return_code = process.wait(timeout=budget)
⋮----
tail = stderr_path.read_bytes()[-2000:].decode(
````

## File: vf-motion/src/vf_motion/subject_matte.py
````python
"""Presenter foreground alpha extraction for text-behind effects."""
⋮----
_MODEL_FILENAME = "u2net_human_seg.onnx"
⋮----
def _model_cache_path() -> Path
⋮----
env_home = os.environ.get("U2NET_HOME")
⋮----
SegmentFrameFn = Callable[[np.ndarray], Any]
MatteProgressCallback = Callable[[int, int, str], None]
⋮----
except Exception:  # noqa: BLE001 - progress is best-effort
⋮----
def _rembg_available() -> bool
⋮----
extra_paths = [
⋮----
def matte_model_cached() -> bool
⋮----
"""True when the u2net_human_seg weights are already on disk."""
⋮----
def _create_session() -> Any
⋮----
executor = ThreadPoolExecutor(max_workers=1)
⋮----
session = executor.submit(_create_session).result(
⋮----
def segment(frame_rgb: np.ndarray) -> np.ndarray
⋮----
result = rembg.remove(
⋮----
def _result_to_alpha(result: Any) -> np.ndarray
⋮----
array = np.asarray(image.convert("RGBA"))
⋮----
array = np.asarray(result.convert("RGBA"))
⋮----
array = np.asarray(result)
⋮----
seg_height = max(
⋮----
original_shape = (rgb.shape[0], rgb.shape[1])
⋮----
alpha = np.asarray(
⋮----
alpha_image = Image.fromarray(alpha).filter(
alpha = np.asarray(alpha_image)
⋮----
def _write_worker_status(status_path: Path, payload: dict[str, Any]) -> None
⋮----
"""Estimate the face vertical band ``(top, bottom)`` fractions.

    Samples a few frames in ``[start_sec, end_sec]``; uses Haar
    faces when OpenCV is installed, otherwise a skin-tone row
    heuristic over ffmpeg-extracted frames. Returns ``(0.0, 0.0)``
    when no face/skin band is found (caller falls back safely).
    """
source = Path(video_path).expanduser()
⋮----
sample_times = [
⋮----
cv2 = None  # type: ignore[assignment]
⋮----
cascade = cv2.CascadeClassifier(
capture = cv2.VideoCapture(str(source))
top_frac = 1.0
bottom_frac = 0.0
found = False
⋮----
height = frame.shape[0]
gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
faces = cascade.detectMultiScale(
⋮----
top_frac = min(top_frac, float(y) / height)
bottom_frac = max(
found = True
⋮----
except Exception:  # noqa: BLE001 - detection is best-effort
⋮----
# Fallback: skin-tone row density over extracted frames.
⋮----
except Exception:  # noqa: BLE001
⋮----
frames_dir = Path(raw)
⋮----
frame_path = frames_dir / f"f{idx}.png"
⋮----
except Exception:  # noqa: BLE001 - best-effort sampling
⋮----
ycbcr = np.asarray(
⋮----
cb = ycbcr[:, :, 1]
cr = ycbcr[:, :, 2]
skin = (
row_frac = skin.mean(axis=1)
rows = [
⋮----
top_frac = min(top_frac, rows[0] / height)
⋮----
def _matte_worker_main(argv: list[str]) -> int
⋮----
"""Subprocess worker: segment frames with rembg, one alpha PNG each."""
parser = argparse.ArgumentParser(prog="vf_motion.subject_matte")
⋮----
args = parser.parse_args(argv)
frames_dir = Path(args.frames_dir)
alphas_dir = Path(args.alphas_dir)
status_path = Path(args.status_file)
⋮----
frame_files = sorted(frames_dir.glob("frame*.png"))
⋮----
session = rembg.new_session("u2net_human_seg")
⋮----
rgb = np.asarray(image.convert("RGB"))
seg_rgb = _downscale_rgb(rgb, int(args.max_width))
⋮----
alpha = _normalize_alpha(
⋮----
"""Report matte availability/cache without ever downloading weights."""
rembg_ok = importlib.util.find_spec("rembg") is not None
onnx_ok = importlib.util.find_spec("onnxruntime") is not None
model_path = _model_cache_path()
model_cached = model_path.is_file()
deps_ok = bool(rembg_ok and onnx_ok)
payload: dict[str, Any] = {
⋮----
def _smoke() -> np.ndarray
⋮----
segment = _default_segment_fn()
frame = np.zeros((64, 64, 3), dtype=np.uint8)
⋮----
alpha = executor.submit(_smoke).result(timeout=float(timeout_sec))
⋮----
except Exception as exc:  # noqa: BLE001 - reported, not raised
⋮----
def _normalize_alpha(raw: Any, shape: tuple[int, int]) -> np.ndarray
⋮----
array = np.asarray(raw)
⋮----
array = array[:, :, 3]
⋮----
array = array[:, :, 0]
⋮----
image = Image.fromarray(array.astype(np.uint8))
image = image.resize(
array = np.asarray(image)
⋮----
scaled = np.clip(array.astype(np.float64), 0.0, 1.0)
array = (scaled * 255).astype(np.uint8)
⋮----
work_root = rgba_dir.parent / "matte_worker"
frames_dir = work_root / "frames"
alphas_dir = work_root / "alphas"
⋮----
status_path = work_root / "status.json"
command = [
⋮----
popen_kwargs: dict[str, Any] = {
⋮----
process = subprocess.Popen(command, **popen_kwargs)
started = time.monotonic()
last_callback_state: tuple[str, int] | None = None
⋮----
now = time.monotonic()
⋮----
stage = ""
current = 0
⋮----
status = json.loads(
⋮----
stage = str(status.get("stage") or "")
current = int(status.get("current") or 0)
⋮----
state = (stage, current)
⋮----
last_callback_state = state
⋮----
stderr_text = ""
⋮----
stderr_text = (stderr_bytes or b"").decode(
⋮----
alpha_path = alphas_dir / f"frame{index:06d}.png"
⋮----
alpha = np.asarray(alpha_image.convert("L"))
rgba = _compose_rgba(rgb, alpha, feather_px)
⋮----
seg_rgb = _downscale_rgb(rgb, matte_max_width)
⋮----
probe = probe_media(temporary)
⋮----
"""Render only [start, start+duration] of the presenter with alpha."""
⋮----
source = Path(source_video).expanduser()
⋮----
effective_fps = min(int(fps), 15)
expected_frames = max(1, int(round(duration_sec * effective_fps)))
budget = (
deadline = time.monotonic() + budget
⋮----
segment = segment_frame_fn
dest = Path(output_webm).expanduser()
⋮----
dest = dest.with_suffix(".webm")
⋮----
progress = TaskProgress(
⋮----
def _remaining() -> float
⋮----
remaining = deadline - time.monotonic()
⋮----
temporary = dest.with_name(
⋮----
ffmpeg = find_ffmpeg()
⋮----
work_dir = Path(raw_dir)
frames_dir = work_dir / "frames"
rgba_dir = work_dir / "rgba"
⋮----
frame_files = _extract_frames(
⋮----
def _segment_bounds(segment: Any) -> tuple[float, float] | None
⋮----
getter = segment.get
⋮----
getter = lambda key: getattr(segment, key, None)  # noqa: E731
⋮----
start = float(getter("source_start_sec"))
end = float(getter("source_end_sec"))
⋮----
"""Matte the presenter by stitching real BaseTimeline source segments.

    ``source_segments`` comes from
    ``vf_core.envelope.map_edited_window_to_source``; frames are
    extracted per segment in order, so the alpha track stays frame
    synchronized with the edited (mode ``2b``) timeline across cuts.
    """
⋮----
bounds = [
total_duration = sum(end - start for start, end in bounds)
⋮----
expected_frames = max(
⋮----
frame_files: list[Path] = []
````

## File: vf-motion/src/vf_motion/templates.py
````python
"""Deterministic offline HTML/CSS/JS templates with a virtual clock."""
⋮----
_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
⋮----
_BASE_CSS = """
⋮----
_COMMON_JS = """
⋮----
def _esc(value: Any) -> str
⋮----
def _safe_color(value: Any) -> str
⋮----
text = str(value or "")
⋮----
_RGBA_RE = re.compile(
_FONT_RE = re.compile(r"^[A-Za-z0-9 ,\-']+$")
⋮----
def _accent_for(params: dict[str, Any], theme: BrandTheme | None) -> str
⋮----
raw = params.get("accent_color")
⋮----
def _theme_css(theme: BrandTheme) -> str
⋮----
bg = theme.bg_rgba if _RGBA_RE.match(theme.bg_rgba) else "rgba(15, 23, 42, 0.94)"
_alpha_match = re.search(r",\s*([0-9.]+)\s*\)$", bg)
⋮----
bg = "rgba(15, 23, 42, 0.94)"
border = (
font = (
⋮----
def _number(value: Any, default: float = 0.0) -> float
⋮----
parsed = float(value)
⋮----
_PORTRAIT_CSS = """
⋮----
_DOCK_CLASSES = {
⋮----
portrait = height > width
stage_class = "stage portrait" if portrait else "stage"
dock_class = _DOCK_CLASSES.get(str(dock or "auto").casefold())
⋮----
stage_class = f"{stage_class} {dock_class}"
extra_css = _PORTRAIT_CSS if portrait else ""
⋮----
def _kpi_counter(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]
⋮----
value_from = _number(params.get("value_from"), 0.0)
value_to = _number(params.get("value_to"), 0.0)
accent = _accent_for(params, theme)
decimals = 0 if float(value_to).is_integer() else 2
body = (
script = (
⋮----
def _bar_chart(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]
⋮----
bars = params.get("bars")
⋮----
cleaned: list[dict[str, Any]] = []
maximum = 0.0
⋮----
value = _number(bar.get("value"), 0.0)
maximum = max(maximum, abs(value))
⋮----
rows = ""
⋮----
pct = (abs(bar["value"]) / maximum * 100.0) if maximum > 0 else 0.0
⋮----
def _news_card(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]
⋮----
source_text = str(params.get("source", "") or "")
⋮----
def _balanced_sign_text(value: Any) -> str
⋮----
"""Escape a text-behind sign title, balancing long copy into 2 lines."""
text = str(value or "").strip()
⋮----
spaces = [index for index, char in enumerate(text) if char == " "]
⋮----
center = len(text) / 2.0
split_at = min(spaces, key=lambda index: (abs(index - center), index))
left = text[:split_at].strip()
right = text[split_at + 1 :].strip()
⋮----
"""Render the text-behind sign HTML with short balanced lines."""
values = dict(params or {})
raw_text = text
⋮----
values = {**dict(text), **values}
raw_text = values.get("text") or values.get("title") or ""
⋮----
sub = str(values.get("subtitle", subtitle) or "")
accent = _safe_color(
pos = str(values.get("position", position) or "")
⋮----
pos = ""
wrapped = _balanced_sign_text(raw_text)
⋮----
def _kinetic_title(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]
⋮----
position = str(params.get("position") or "")
⋮----
position = ""
⋮----
def _callout_box(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]
⋮----
position = str(params.get("position") or "top_right")
⋮----
position = "top_right"
badge_text = str(params.get("badge", "") or "")
⋮----
points = params.get("points")
⋮----
secondary = theme.secondary_color if theme else "#22D3EE"
cleaned: list[tuple[str, float]] = []
⋮----
values = [value for _label, value in cleaned]
⋮----
span = (high - low) or 1.0
⋮----
coords: list[tuple[float, float]] = []
⋮----
x = pad + index * (width_vb - 2 * pad) / (len(cleaned) - 1)
y = height_vb - pad - ((value - low) / span) * (height_vb - 2 * pad)
⋮----
polyline_points = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
elements = ""
⋮----
slices = params.get("slices")
⋮----
total = 0.0
⋮----
value = max(0.0, _number(item.get("value")))
⋮----
palette = [accent, secondary, "#FACC15", "#EC4899", "#A3E635"]
⋮----
circumference = 2 * _math.pi * 130
arcs = ""
legend = ""
start_frac = 0.0
⋮----
frac = item["value"] / total if total else 0.0
raw_color = item["color"]
color = (
dash = max(0.0, frac * circumference - 6)
offset = circumference * 0.25 - start_frac * circumference
⋮----
winner = str(params.get("winner") or "right")
⋮----
winner = "none"
rows_data = params.get("rows")
⋮----
left_cls = ' class="win"' if winner == "left" else ""
right_cls = ' class="win"' if winner == "right" else ""
⋮----
steps = params.get("steps")
⋮----
blocks = ""
⋮----
alt = " alt" if index % 2 else ""
⋮----
quote_raw = str(params.get("quote", "") or "")
⋮----
cut = quote_raw[:220]
boundary = cut.rfind(" ")
quote_text = (cut[:boundary] if boundary > 0 else cut) + "\u2026"
⋮----
quote_text = quote_raw
⋮----
quote_px = 44
⋮----
quote_px = 38
⋮----
quote_px = 34
parts = ['<div class="quote-wrap" id="quoteCard">']
kicker = str(params.get("kicker") or params.get("source") or "")
⋮----
author = str(params.get("author") or "")
⋮----
role = str(params.get("role") or "")
⋮----
body = "".join(parts)
⋮----
items = params.get("items")
⋮----
position = str(params.get("position") or "right")
⋮----
position = "right"
⋮----
def _code_lines(params: dict[str, Any]) -> list[str]
⋮----
lines = params.get("lines")
⋮----
code = str(params.get("code") or "")
⋮----
lines = _code_lines(params)
⋮----
highlight = {
⋮----
highlight = set()
⋮----
cls = "code-line hl" if (index + 1) in highlight else "code-line"
⋮----
title = str(params.get("title") or "")
language = str(params.get("language") or "")
head = ""
⋮----
head = (
⋮----
def _output_lines(params: dict[str, Any]) -> list[str]
⋮----
output = params.get("output")
⋮----
command = str(params.get("command") or "")
⋮----
lines = _output_lines(params)
⋮----
cls = "term-out first" if index == 0 else "term-out"
⋮----
nodes = params.get("nodes")
⋮----
total = len(nodes) * box_w + (len(nodes) - 1) * gap
start_x = max(20.0, (width_vb - total) / 2.0)
y = 60.0
parts = [
⋮----
x = start_x + index * (box_w + gap)
⋮----
sub = str(node.get("sub") or node.get("subtitle") or "")
⋮----
arrow_x1 = x + box_w
arrow_x2 = arrow_x1 + gap
mid_y = y + box_h / 2.0
⋮----
prompt = str(params.get("prompt") or params.get("text") or "")
⋮----
label = str(params.get("label") or "PROMPT")
badge = str(params.get("model") or params.get("badge") or "")
⋮----
_MIN_READABLE_FLOOR_SEC: dict[str, float] = {
_SKIP_WORD_KEYS = {"accent_color", "color"}
⋮----
def _count_param_words(value: Any) -> int
⋮----
"""Minimum on-screen time so the graphic text can be read."""
floor = _MIN_READABLE_FLOOR_SEC.get(str(template), 4.5)
words = _count_param_words(params or {})
by_words = min(12.0, round(words / 2.5 + 1.8, 1))
⋮----
TEMPLATE_SCREEN_ZONES: dict[str, str] = {
⋮----
def resolve_screen_zone(template: str, params: dict[str, Any] | None = None) -> str
⋮----
"""Effective screen zone for a template + params."""
values = params or {}
position = str(values.get("position") or "").casefold()
⋮----
"""Render one deterministic offline HTML template document."""
values: dict[str, Any] = dict(params or {})
brand_theme = load_brand_theme(
⋮----
render_template_html = render_template
⋮----
def list_templates() -> list[dict[str, Any]]
⋮----
"""List the 16 templates with required params and examples."""
````

## File: vf-shorts/src/vf_shorts/face_tracker.py
````python
"""OpenCV multi-stage speaker tracking and smoothed cover-crop keyframes."""
⋮----
DEADZONE_FRAC = 0.09
EMA_ALPHA = 0.25
MAX_KEYFRAMES = 25
TRACKING_FACE = "haar_face"
TRACKING_CORNER = "corner_facecam"
TRACKING_UPPERBODY = "haar_upperbody"
TRACKING_MOTION = "motion_centroid"
TRACKING_MANUAL = "manual_hint"
TRACKING_SKIN = "skin_region"
TRACKING_CENTERED = "centered_fallback"
⋮----
_CASCADE_FILES = {
⋮----
@lru_cache(maxsize=8)
def _load_cascade_cached(filename: str, classifier: Any) -> Any
⋮----
cascade = classifier(
except Exception:  # noqa: BLE001 - missing XML caches as None
⋮----
except Exception:  # noqa: BLE001 - fakes without empty()
⋮----
def _load_cascade(filename: str) -> Any | None
⋮----
"""Cached Haar cascade (one instance per file/classifier)."""
⋮----
_load_cascade.cache_clear = _load_cascade_cached.cache_clear  # type: ignore[attr-defined]
⋮----
def _load_detector() -> tuple[Any, str] | None
⋮----
cascade = _load_cascade("haarcascade_frontalface_default.xml")
⋮----
ffmpeg = find_ffmpeg()
⋮----
def _load_detectors() -> tuple[dict[str, Any], str] | None
⋮----
detectors = {
⋮----
def _validate_hint(speaker_x_hint: float | None) -> float | None
⋮----
hint = float(speaker_x_hint)
⋮----
duration = max(0.0, source_end_sec - source_start_sec)
count = max(1, int(round(duration * sample_fps)))
⋮----
def _largest_rect(faces: Any) -> tuple[int, int, int, int] | None
⋮----
def _detect_largest(cascade: Any, gray: Any) -> tuple[int, int, int, int] | None
⋮----
faces = cascade.detectMultiScale(
⋮----
"""True when a small face (bw < 0.22) sits in a frame corner."""
⋮----
horizontal = cx < 0.36 or cx > 0.64
vertical = cy < 0.42 or cy > 0.58
⋮----
"""Detect a small facecam in a frame corner (PIP overlay).

    Inspects 36% x 42% corner quadrants (upscaled 1.5x) in the order
    top_right, bottom_right, top_left, bottom_left and returns the
    face center plus normalized ``(bw, bh)``, or ``None``.
    """
⋮----
quad_w = max(1, int(round(width * 0.36)))
quad_h = max(1, int(round(height * 0.42)))
corners = [
clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
⋮----
crop = gray[
⋮----
enhanced = clahe.apply(crop)
upscaled = cv2.resize(
⋮----
rect = _detect_largest(detectors.get(stage_name), upscaled)
⋮----
center_x = origin_x + (rect_x + rect_w / 2.0) / 1.5
center_y = origin_y + (rect_y + rect_h / 2.0) / 1.5
⋮----
"""Centroid of inter-frame motion in the upper 65% band."""
⋮----
region_h = max(1, int(height * 0.65))
diff = cv2.absdiff(gray[:region_h], previous_gray[:region_h])
⋮----
changed = cv2.countNonZero(mask)
minimum = max(50, int(region_h * width * 0.0005))
⋮----
moments = cv2.moments(mask)
total = float(moments.get("m00", 0.0) or 0.0)
⋮----
cx = float(moments["m10"]) / total / width
cy = float(moments["m01"]) / total / height
⋮----
def _detect_skin_region(image: Any) -> tuple[float, float] | None
⋮----
"""Largest skin-tone cluster centroid in the upper 70% band.

    YCrCb skin range (Cr 133-173, Cb 77-127); requires the largest
    blob to cover at least 1% of the searched region.
    """
⋮----
region_h = max(1, int(height * 0.7))
region = image[:region_h]
converted = cv2.cvtColor(region, cv2.COLOR_BGR2YCrCb)
mask = cv2.inRange(
kernel = cv2.getStructuringElement(
mask = cv2.morphologyEx(
⋮----
largest = max(contours, key=cv2.contourArea)
⋮----
moments = cv2.moments(largest)
⋮----
"""Extract a whole segment of raw BGR frames in one spawn."""
frames: list[tuple[int, Any]] = []
⋮----
probe = probe_media(source)
⋮----
expected_frames = 1
scaled_w = 960
scaled_h = max(2, int(round(orig_h * scaled_w / orig_w / 2)) * 2)
frame_bytes = scaled_w * scaled_h * 3
duration_sec = expected_frames / float(sample_fps)
command = [
⋮----
completed = subprocess.run(
⋮----
raw = completed.stdout or b""
count = min(expected_frames, len(raw) // frame_bytes)
⋮----
chunk = raw[index * frame_bytes : (index + 1) * frame_bytes]
image = np.frombuffer(
⋮----
"""Sample frames in RAM via one ``cv2.VideoCapture`` (no PNGs on disk).

    Seeks to ``source_start_sec`` and advances sequentially to each
    sampled frame (``>= 3`` frames wanted by the caller), resized to
    960 px wide like the historical extraction did. Returns ``[]``
    when the capture cannot open
    or read, so the caller falls back to the raw-pipe extractor.
    """
⋮----
duration_sec = max(0.0, float(source_end_sec) - float(source_start_sec))
expected = max(1, int(round(duration_sec * float(sample_fps))))
capture = cv2.VideoCapture(str(source))
⋮----
fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
⋮----
fps = float(sample_fps)
start_frame = max(
⋮----
positioned = int(capture.get(cv2.CAP_PROP_POS_FRAMES) or 0)
current = positioned if positioned >= 0 else start_frame
⋮----
target = start_frame + int(
⋮----
scaled_h = max(
frame = cv2.resize(
⋮----
except Exception:  # noqa: BLE001 - caller falls back to ffmpeg pipe
⋮----
def _segment_reason(method: str, stats: dict[str, Any]) -> str
⋮----
points: list[FaceTrackPoint] = []
counts = {
stats: dict[str, Any] = {
range_duration = max(
⋮----
# At least 3 sampled frames per segment (20/50/80% alike):
# short segments get a denser effective sampling rate.
sample_fps = max(
budget = (
deadline = time.monotonic() + budget
expected_frames = max(1, int(round(range_duration * sample_fps)))
⋮----
progress = TaskProgress(
⋮----
# Frames are decoded straight into RAM via VideoCapture; the
# temporary directory only hosts the progress heartbeat when
# no progress_dir was given (no frame PNGs are written).
frames = _read_frames_cv2(
⋮----
frames = _extract_frames_fallback(
previous_gray: Any = None
luma_total = 0.0
⋮----
previous_gray = None
⋮----
raw_gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
⋮----
gray = clahe.apply(raw_gray)
rect = _detect_largest(detectors.get("alt2"), gray)
stage = TRACKING_FACE
⋮----
rect = _detect_largest(detectors.get("default"), gray)
⋮----
rect = _detect_largest(
⋮----
rect = (
corner_center: tuple[float, float, float, float] | None = None
⋮----
corner_center = _detect_corner_facecam(gray, detectors)
⋮----
stage = TRACKING_CORNER
⋮----
rect = _detect_largest(detectors.get("upperbody"), gray)
stage = TRACKING_UPPERBODY
point: FaceTrackPoint | None = None
⋮----
point = FaceTrackPoint(
⋮----
point_cx = min(
point_cy = min(
point_bw = min(1.0, rect_w / width)
⋮----
# Tiny false positive: skip rect/point and let
# motion/skin fallbacks below take over.
point = None
⋮----
centroid = _motion_centroid(previous_gray, gray)
⋮----
skin_center = _detect_skin_region(image)
⋮----
previous_gray = gray
⋮----
def _method_from_counts(counts: dict[str, int]) -> str
⋮----
"""Track the speaker over ``[start, end)``; return points + method."""
hint = _validate_hint(speaker_x_hint)
⋮----
source = Path(video_path).expanduser()
⋮----
loaded = _load_detectors()
⋮----
"""Detect the largest speaker anchor per sampled frame (2 fps)."""
⋮----
getter = segment.get
⋮----
getter = lambda key: getattr(segment, key, None)  # noqa: E731
⋮----
start = float(getter("source_start_sec"))
end = float(getter("source_end_sec"))
raw_edited = getter("edited_start_sec")
edited = float(raw_edited) if raw_edited is not None else None
raw_duration = getter("duration_sec")
duration = (
⋮----
"""Per-segment tracking with a ``segment_tracking`` breakdown.

    Segment order of preference is haar_face -> corner_facecam ->
    haar_upperbody -> motion_centroid -> centered_fallback, applied
    independently per BaseTimeline segment so framing can change
    between full-screen and PIP sources within one Short.
    """
⋮----
segments = [
⋮----
hint_points: list[FaceTrackPoint] = []
segment_tracking: list[dict[str, Any]] = []
edited_cursor = 0.0
⋮----
edited_start = (
seg_points = _hint_points(
⋮----
edited_cursor = edited_start + seg_duration
⋮----
total_counts = {
segment_tracking = []
⋮----
edited_start = edited_cursor if seg_edited is None else seg_edited
⋮----
seg_method = _method_from_counts(seg_counts)
⋮----
# Fallback segments inherit the Short-wide robust face median
# instead of jumping to the 0.5 center.
face_points = [
⋮----
global_cx = float(
global_cy = float(
⋮----
seg_start_t = float(entry.get("start_sec") or 0.0)
seg_end_t = float(entry.get("end_sec") or 0.0)
replaced = False
⋮----
replaced = True
_ = replaced
⋮----
"""Track speakers over real source segments, in edited (Short) time.

    Each segment (as returned by
    ``vf_core.envelope.map_edited_window_to_source``) is sampled at its
    *source* interval and points are remapped to
    ``[edited_start, edited_start + duration]``, so mode ``2b`` cuts
    stay frame-synchronized with the sliced Short timeline.
    Returns ``(points, tracking_method)``.
    """
⋮----
"""Track faces over real source segments, in edited (Short) time."""
⋮----
"""Crop ``(w, h, x, y)`` keeping 100% of the face box inside.

    The crop has the target aspect and at least ``1.8x`` the face
    width (``2.4x`` with ``tight_head``) of head/shoulder margin;
    the window is shifted (never shrunk below the face) so the
    whole face bbox stays strictly inside, even at frame edges.
    Unknown sizes (bw/bh == 0) fall back to a 20% x 25% estimate.
    """
⋮----
aspect = target_width / target_height
center_x = min(1.0, max(0.0, float(cx)))
center_y = min(1.0, max(0.0, float(cy)))
⋮----
face_w = float(bw) * source_width
⋮----
face_w = 0.20 * source_width
⋮----
face_h = float(bh) * source_height
⋮----
face_h = face_w
⋮----
face_h = 0.25 * source_height
factor = 2.4 if tight_head else 1.8
needed_w = max(face_w * factor, face_h * factor * aspect)
crop_w = min(float(source_width), needed_w)
crop_h = crop_w / aspect
⋮----
crop_h = float(source_height)
crop_w = crop_h * aspect
crop_w_i = max(1, int(round(crop_w)))
crop_h_i = max(1, int(round(crop_h)))
⋮----
crop_w_i = int(source_width)
crop_h_i = max(1, int(round(crop_w_i / aspect)))
⋮----
crop_h_i = int(source_height)
crop_w_i = max(1, int(round(crop_h_i * aspect)))
face_left = center_x * source_width - face_w / 2.0
face_right = face_left + face_w
face_top = center_y * source_height - face_h / 2.0
face_bottom = face_top + face_h
⋮----
max_pos = max(0, int(limit) - int(size))
low = max(0.0, low_contain)
high = min(float(max_pos), high_contain)
⋮----
crop_x = _place(
crop_y = _place(
crop_x = min(crop_x, max(0, int(source_width) - crop_w_i))
crop_y = min(crop_y, max(0, int(source_height) - crop_h_i))
⋮----
scale = max(
rect_w = int(round(source_width * scale))
rect_h = int(round(source_height * scale))
desired_x = int(round(target_width / 2.0 - anchor_cx * rect_w))
desired_y = int(round(target_height / 2.0 - anchor_cy * rect_h))
x = max(target_width - rect_w, min(0, desired_x))
y = max(target_height - rect_h, min(0, desired_y))
⋮----
face_left = (anchor_cx - bw / 2.0) * rect_w
face_right = (anchor_cx + bw / 2.0) * rect_w
low = max(target_width - rect_w, -face_left)
high = min(0, target_width - face_right)
⋮----
x = min(high, max(low, desired_x))
⋮----
face_top = (anchor_cy - bh / 2.0) * rect_h
face_bottom = (anchor_cy + bh / 2.0) * rect_h
low = max(target_height - rect_h, -face_top)
high = min(0, target_height - face_bottom)
⋮----
y = min(high, max(low, desired_y))
⋮----
"""Smooth face centers (deadzone + EMA) into cover qtblend rects."""
⋮----
duration_frames = max(
cap = max(1, int(max_keyframes))
⋮----
def centered() -> dict[str, Any]
⋮----
rect = centered()
⋮----
anchor_cx = float(points[0].cx)
anchor_cy = float(points[0].cy)
smoothed: list[tuple[float, dict[str, Any]]] = []
⋮----
indices = {
smoothed = [
⋮----
keyframes: list[dict[str, Any]] = []
⋮----
frame_offset = min(
entry = {"frame_offset": frame_offset, **rect}
⋮----
first = dict(keyframes[0])
````

## File: vf-shorts/src/vf_shorts/hook_selector.py
````python
"""Deterministic viral-hook window suggestion for Shorts."""
⋮----
_NUMBER_RE = re.compile(r"\d")
⋮----
_UPPER_RE = re.compile(r"\b[A-Z]{2,}\b")
_EDITORIAL_TERMS = {
_SCREEN_TERMS = {
_CTA_PATTERNS = (
_CTA_PENALTY = 2.5
_SCREEN_OPEN_FACE_BONUS = 0.35
_SCREEN_OPEN_WINDOW_SEC = 2.5
⋮----
_DANGLING_END_TOKENS = frozenset(
⋮----
_PREPOSITIONAL_STARTERS = frozenset(
_CONTINUATION_STARTERS = frozenset(
⋮----
def _fold_token(token: str) -> str
⋮----
def _is_prepositional_fragment(text: str) -> bool
⋮----
tokens = [tok for tok in map(_fold_token, text.split()) if tok]
⋮----
def _starts_with_continuation(text: str) -> bool
⋮----
tokens = text.split()
⋮----
def _ends_with_dangling_token(text: str) -> bool
⋮----
def _sentence_text(sentence: EditedSentence) -> str
⋮----
score = 1.0
signals: list[str] = []
⋮----
tokens = {
⋮----
screen = bool(tokens.intersection(_SCREEN_TERMS))
⋮----
folded_text = fold_text(text).casefold()
⋮----
"""Overlap-weighted (face, PiP-corner, screen) ratios."""
total = max(0.0, end_sec - start_sec)
⋮----
face = pip = screen = 0.0
⋮----
overlap = max(
⋮----
layout: ShortLayout = (
ratios: tuple[float, float, float] | None = None
framing_warning = ""
⋮----
ratios = _scene_ratios(scene_map, start_sec, end_sec)
⋮----
framing_warning = (
⋮----
layout = "screen_speaker_split"
⋮----
open_end = min(
opens_with_face = any(
⋮----
"""Suggest non-overlapping viral hook windows of whole sentences."""
⋮----
duration = float(transcript.edited_duration_sec)
effective_min = float(min_duration_sec)
⋮----
effective_min = min(
sentences = sorted(
⋮----
kept = list(sentences)
⋮----
text = " ".join(_sentence_text(item) for item in kept)
⋮----
candidates: list[ShortHookCandidate] = []
seen: set[tuple[float, float]] = set()
⋮----
group: list[EditedSentence] = []
⋮----
candidate_duration = (
⋮----
start_sec = float(group[0].edited_start_sec)
end_sec = float(group[-1].edited_end_sec)
⋮----
text = " ".join(_sentence_text(item) for item in group)
⋮----
key = (start_sec, end_sec)
⋮----
ranked = sorted(
⋮----
# Separation is only enforced on long videos; short ones cannot
# spare the timeline. Fall back to plain non-overlap only when
# spaced candidates cannot fill ``max_hooks``.
effective_separation = (
selected: list[ShortHookCandidate] = []
⋮----
selected_ids = {id(item) for item in selected}
````

## File: vf-shorts/src/vf_shorts/mcp_server.py
````python
"""FastMCP server for 9:16 Shorts projects."""
⋮----
mcp = FastMCP("vf-shorts", version=__version__)
⋮----
_FIX_HINTS = {
⋮----
def _error_code(exc: Exception) -> str
⋮----
message = str(exc)
⋮----
def _tool_error(fn: Callable[..., Any], exc: Exception) -> dict[str, Any]
⋮----
code = _error_code(exc)
⋮----
def tool_guard(fn: Callable[..., Any]) -> Callable[..., Any]
⋮----
"""Guard delegating to ``vf_core.mcp_common.make_tool_guard``.

    Core formats ``{error_code, error}``; this thin wrapper enriches
    failures back to the shorts payload shape (``message`` +
    ``fix_hint`` from ``_FIX_HINTS``), preserving signatures.
    """
signature = inspect.signature(fn)
substring_codes = {
core_guarded = make_tool_guard(error_codes=substring_codes)(fn)
⋮----
@wraps(fn)
    def guarded(*args: Any, **kwargs: Any) -> dict[str, Any]
⋮----
result = core_guarded(*args, **kwargs)
⋮----
code = str(result.get("error_code") or "media_error")
⋮----
code = "media_error"
⋮----
return result  # type: ignore[return-value]
⋮----
guarded.__signature__ = signature  # type: ignore[attr-defined]
⋮----
def _health_payload() -> dict[str, Any]
⋮----
ffmpeg: str | None = None
ffprobe: str | None = None
nvenc_payload: dict[str, object] | None = None
⋮----
ffmpeg = find_ffmpeg()
⋮----
ffprobe = find_ffprobe()
⋮----
nvenc_payload = asdict(probe_nvenc())
⋮----
melt = find_melt()
opencv_version: str | None = None
⋮----
opencv_version = str(cv2.__version__)
⋮----
opencv_version = None
⋮----
def run_self_check() -> dict[str, Any]
⋮----
"""Return the health payload used by installers and setup_local."""
⋮----
loaded = load_job_transcript(job_state_path)
⋮----
job_path = Path(job_state_path).expanduser()
job = read_json_model(job_path, JobState)
raw = transcript_path or job.edited_transcript_path
⋮----
path = Path(raw).expanduser()
⋮----
path = job_path.parent / path
⋮----
video = Path(video_path).expanduser().resolve()
⋮----
@tool_guard
def shorts_health_impl(work_dir: str = "") -> dict[str, Any]
⋮----
"""Report FFmpeg, melt, NVENC, OpenCV and package versions."""
⋮----
@mcp.tool
def shorts_health(work_dir: str = "") -> dict[str, Any]
⋮----
"""Suggest viral hook windows for Shorts from the transcript."""
transcript = _load_transcript(
scene_map = None
⋮----
_job = read_json_model(
scene_map = load_scene_map(_job)
except Exception:  # noqa: BLE001 - scene_map is best-effort
⋮----
hooks = suggest_short_hooks(
⋮----
"""Create a 9:16 Short Kdenlive project without generating MP4."""
effective_bottom_media_path = bottom_media_path
effective_bottom_media_paths = bottom_media_paths
⋮----
_job_path = Path(job_state_path).expanduser()
⋮----
_job = read_json_model(_job_path, JobState)
_discovered = _discover_job_broll_media(
⋮----
effective_bottom_media_paths = _discovered
result = create_short_project(
⋮----
"""Locate a word/phrase in the job transcript exactly."""
⋮----
matches = locate_phrase(
⋮----
"""Render a Short .kdenlive to MP4 explicitly via melt."""
result = render_short_kdenlive(
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-shorts-mcp")
⋮----
args = parser.parse_args(argv)
⋮----
payload = run_self_check()
````

## File: vf-audio/src/vf_audio/cli.py
````python
"""Command line interface for vf-audio."""
⋮----
from .mcp_server import (  # noqa: E402
⋮----
from .pipeline import replay_audio_project  # noqa: E402
⋮----
def _print(payload: dict[str, Any]) -> int
⋮----
def _read_items(raw: str) -> list[dict[str, Any]]
⋮----
path = Path(raw).expanduser()
⋮----
payload = json.loads(path.read_text(encoding="utf-8-sig"))
⋮----
payload = json.loads(raw)
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-audio")
subparsers = parser.add_subparsers(dest="command", required=True)
⋮----
cues_parser = subparsers.add_parser("suggest-cues")
⋮----
search_parser = subparsers.add_parser("search")
⋮----
batch_parser = subparsers.add_parser("search-batch")
⋮----
apply_parser = subparsers.add_parser("apply")
⋮----
replay_parser = subparsers.add_parser("replay")
⋮----
cleanup_parser = subparsers.add_parser("cleanup-unused")
⋮----
render_parser = subparsers.add_parser("render")
⋮----
args = parser.parse_args(argv)
⋮----
providers = [
⋮----
raw_queries = args.queries
⋮----
queries_path = Path(args.queries_file).expanduser()
⋮----
raw_queries = queries_path.read_text(encoding="utf-8-sig")
⋮----
parsed_queries = (
⋮----
queries = parsed_queries["queries"]
⋮----
queries = parsed_queries
⋮----
music = _read_items(args.music)
music_tracks = (
sfx = _read_items(args.sfx)
⋮----
replayed = replay_audio_project(Path(args.job_state))
````

## File: vf-audio/src/vf_audio/ducking.py
````python
"""Speech intervals, smooth ducking keyframes and music loop segments."""
⋮----
"""Merge sentence bounds separated by pauses below the threshold.

    With a non-empty ``audio_envelope``, speech spans come from the
    edited RMS bins (real pauses at/below noise floor + 6 dB);
    the transcript is only the fallback when the envelope is absent.
    """
⋮----
derived = _speech_intervals_from_envelope(
⋮----
sentences = sorted(
intervals: list[tuple[float, float]] = []
⋮----
start = float(sentence.edited_start_sec)
end = float(sentence.edited_end_sec)
⋮----
merged: list[tuple[float, float]] = []
⋮----
clipped_start = max(0.0, start)
clipped_end = min(clip_duration_sec, end)
⋮----
def analyze_sfx_envelope(wav_path: Path) -> tuple[float, float]
⋮----
"""Return (leading_silence_sec, peak_offset_after_trim_sec).

    RMS 10 ms bins over the mono signal; silence floor is the 10th
    percentile + 8 dB. Silent input (peak <= -70 dBFS) returns
    ``(0.0, 0.0)``. Peak offset is measured from the trim point
    ``max(0, leading - 0.015)``.
    """
⋮----
except Exception:  # noqa: BLE001 - envelope is best-effort
⋮----
audio = np.asarray(audio, dtype=np.float64).reshape(-1)
⋮----
bin_len = max(1, int(round(sample_rate * 0.010)))
usable = (audio.size // bin_len) * bin_len
⋮----
frames = audio[:usable].reshape(-1, bin_len)
rms = np.sqrt(np.mean(frames * frames, axis=1))
db = np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -120.0)
⋮----
floor_db = float(np.percentile(db, 10))
threshold_db = floor_db + 8.0
bin_sec = bin_len / float(sample_rate)
active = [i for i, value in enumerate(db) if value > threshold_db]
⋮----
leading = active[0] * bin_sec
peak_bin = int(np.argmax(db))
trim_start = max(0.0, leading - 0.015)
peak_offset = max(0.0, peak_bin * bin_sec - trim_start)
⋮----
"""Speech spans from edited RMS bins above the noise floor."""
hop_sec = max(1, int(envelope.hop_ms)) / 1000.0
# Real pauses: bins at/below noise floor + 6 dB for >= 0.55 s
# split speech (shorter blips are merged back below).
threshold = float(envelope.noise_floor_db) + 6.0
raw: list[tuple[float, float]] = []
start: float | None = None
prev_end = 0.0
⋮----
bin_start = index * hop_sec
bin_end = bin_start + hop_sec
⋮----
start = bin_start
prev_end = bin_end
⋮----
start = None
⋮----
seg_start = max(seg_start, clip_start_sec)
seg_end = min(seg_end, clip_end_sec)
⋮----
# Pauses shorter than 0.90 s stay ducked (no pumping):
# base gain only returns after a real >= 0.90 s pause.
⋮----
# No rise into base gain in the last 0.50 s (fadeout zone).
⋮----
"""Build strictly increasing MLT volume keyframes for one clip."""
⋮----
duration_frames = max(
effective_intervals = speech_intervals
⋮----
envelope_intervals = _speech_intervals_from_envelope(
⋮----
effective_intervals = envelope_intervals
relative = [
intervals = _merge_relative_intervals(
# Unified anti-pumping (envelope and sentence paths alike):
# pauses shorter than 0.90 s stay ducked, so the bed only
# returns to base gain after a real >= 0.90 s pause (leaving a
# >= 0.25 s plateau after the ramps).
merged_unified: list[tuple[float, float]] = []
⋮----
intervals = merged_unified
⋮----
# Never rise inside the final 0.50 s (fadeout zone).
⋮----
points: list[tuple[float, float]] = []
⋮----
envelope_lo = min(float(base_gain_db), float(duck_gain_db))
envelope_hi = max(float(base_gain_db), float(duck_gain_db))
⋮----
def add(moment: float, db: float) -> None
⋮----
clamped = max(0.0, min(clip_duration_sec, moment))
bounded_db = max(envelope_lo, min(envelope_hi, float(db)))
⋮----
initial_db = (
⋮----
up_end = end + ramp_up_sec
⋮----
up_end = min(
up_end = min(up_end, clip_duration_sec)
⋮----
elevated = min(float(base_gain_db), float(duck_gain_db) + 4.5)
boundaries = [
⋮----
rel = float(breath) - clip_timeline_start_sec
⋮----
# No breath envelope near a pause transition: the
# natural ramp already handles those edges smoothly.
⋮----
# Symmetric smooth envelope: ramp in 0.35 s, plateau
# 0.40 s at the elevated level, ramp out 0.35 s.
⋮----
keyframes: list[dict[str, object]] = []
⋮----
frame_offset = min(
entry: dict[str, object] = {
⋮----
"""Split a music bed into consecutive non-overlapping segments.

    With an fps given, the usable loop length is floored to whole
    frames (``floor(duration * fps) / fps``) so segment durations
    rounded to frames never exceed the prepared asset.
    """
⋮----
total = end_sec - start_sec
fade = max(0.0, loop_fade_sec)
effective_duration = track_duration_sec
⋮----
fps = fps_num / fps_den
usable_frames = math.floor(track_duration_sec * fps)
effective_duration = max(0.2, usable_frames / fps)
⋮----
segments: list[tuple[float, float, float, float]] = []
cursor = start_sec
index = 0
⋮----
segment_end = min(end_sec, cursor + effective_duration)
segment_duration = segment_end - cursor
effective_fade = min(fade, segment_duration)
fade_in = effective_fade if index > 0 else 0.0
fade_out = (
⋮----
cursor = segment_end
⋮----
"""Alternate >=2 tracks across a window with crossfade joints.

    Returns ``(track_index, seg_start, seg_end, fade_in, fade_out)``
    tuples: strictly sequential, non-overlapping; the joint between
    tracks gets ``crossfade_sec / 2`` fade-out + fade-in. Within a
    track span the audio loops at its (frame-floored) duration.
    """
durations = [max(0.21, float(d)) for d in track_durations_sec]
⋮----
total = total_end_sec - total_start_sec
span = total / len(durations)
half_fade = max(0.0, float(crossfade_sec)) / 2.0
segments: list[tuple[int, float, float, float, float]] = []
⋮----
span_start = total_start_sec + track_index * span
span_end = total_end_sec if track_index == len(durations) - 1 else span_start + span
effective = duration
⋮----
effective = max(0.2, math.floor(duration * fps) / fps)
cursor = span_start
⋮----
seg_end = min(span_end, cursor + effective)
fade_in = half_fade if (
fade_out = half_fade if (
⋮----
cursor = seg_end
````

## File: vf-captions/src/vf_captions/aligner.py
````python
"""Optional CTC word alignment for selected caption ranges."""
⋮----
MODEL_ID = "lgris/wav2vec2-large-xlsr-open-brazilian-portuguese-v2"
ALIGNER_PAD_SEC = 0.15
DELIMITER = "|"
CACHE_FILENAME = "aligned_captions_cache.json"
AlignMode = Literal["off", "auto", "ctc"]
⋮----
_PT_DIGITS = (
_PT_TENS = {
⋮----
def _dependencies_available() -> bool
⋮----
def aligner_status() -> dict[str, Any]
⋮----
"""Report optional CTC aligner availability without loading a model."""
torch_ok = importlib.util.find_spec("torch") is not None
transformers_ok = (
cuda = False
torch_version = ""
⋮----
cuda = bool(torch.cuda.is_available())
torch_version = str(getattr(torch, "__version__", ""))
⋮----
torch_ok = False
⋮----
ok = torch_ok and transformers_ok
result: dict[str, Any] = {
⋮----
def _fold_text(text: str) -> str
⋮----
normalized = unicodedata.normalize("NFKD", text.casefold())
⋮----
def _number_to_pt(value: int) -> str
⋮----
prefix = _PT_TENS[tens]
⋮----
def _normalize_word_for_ctc(text: str) -> str
⋮----
"""Keep letters and accents, spelling digits in Portuguese."""
parts: list[str] = []
⋮----
chunk = match.group()
⋮----
candidates = (
seen: set[str] = set()
⋮----
token_id = vocab.get(candidate)
⋮----
token_ids: list[int] = []
word_specs: list[tuple[int, int]] = []
delimiter_raw = vocab.get(DELIMITER)
delimiter_id = (
⋮----
normalized = _normalize_word_for_ctc(word)
word_ids: list[int] = []
⋮----
token_id = _ctc_char_id(character, vocab, blank_id)
⋮----
"""Vectorized NumPy Viterbi; one frame span per CTC token."""
probs = np.asarray(log_probs, dtype=np.float64)
tokens = list(token_ids)
⋮----
states = [blank_id]
⋮----
state_count = len(states)
⋮----
score = np.full((frames, state_count), -np.inf, dtype=np.float64)
back = np.full((frames, state_count), -1, dtype=np.int16)
⋮----
states_arr = np.asarray(states, dtype=np.int64)
state_indices = np.arange(state_count, dtype=np.int64)
skip_mask = np.zeros(state_count, dtype=bool)
⋮----
valid_states = (states_arr >= 0) & (states_arr < vocab_size)
clipped_states = np.clip(states_arr, 0, vocab_size - 1)
⋮----
previous_scores = score[frame - 1]
stay = previous_scores
step1 = np.full(state_count, -np.inf, dtype=np.float64)
⋮----
step2 = np.full(state_count, -np.inf, dtype=np.float64)
⋮----
candidates = np.stack((stay, step1, step2), axis=0)
best_index = np.argmax(candidates, axis=0)
best = np.take_along_axis(
previous = state_indices - best_index
valid = np.isfinite(best) & valid_states
⋮----
end_candidates = [state_count - 1]
⋮----
end_state = max(
⋮----
path = [0] * frames
⋮----
previous = int(back[frame, path[frame]])
⋮----
path_arr = np.asarray(path, dtype=np.int64)
spans: list[tuple[int, int]] = []
⋮----
token_state = 2 * token_index + 1
token_frames = np.flatnonzero(path_arr == token_state)
⋮----
"""Map token spans to relative word spans, interpolating empties."""
⋮----
frame_spans: list[tuple[int, int] | None] = []
⋮----
indices = [
⋮----
known_starts = [
result: list[tuple[float, float]] = []
previous_end = 0
⋮----
previous_end = span[1]
⋮----
next_start = total_frames
⋮----
next_start = later
⋮----
end_frame = max(previous_end, next_start)
⋮----
previous_end = end_frame
⋮----
def _even_spans(word_count: int) -> list[tuple[float, float]]
⋮----
def _resolve_device(device: str) -> str
⋮----
def _move_inputs_to_device(inputs: Any, device: Any) -> Any
⋮----
move = getattr(inputs, "to", None)
⋮----
class _CtcWordAligner
⋮----
def __init__(self, model_id: str, *, device: str = "auto") -> None
⋮----
feature_extractor = Wav2Vec2FeatureExtractor.from_pretrained(
tokenizer = Wav2Vec2CTCTokenizer.from_pretrained(model_id)
⋮----
def _sync_device_used(self) -> None
⋮----
parameters = getattr(self.model, "parameters", None)
⋮----
first = next(iter(parameters()), None)
⋮----
actual = getattr(first, "device", None)
⋮----
def _infer_log_probs(self, audio: np.ndarray, sample_rate: int) -> Any
⋮----
torch = self.torch
inputs = self.processor(
inputs = _move_inputs_to_device(inputs, self.device)
⋮----
logits = self.model(**inputs).logits[0]
⋮----
duration = len(audio) / sample_rate if sample_rate > 0 else 0.0
⋮----
tokenizer = self.processor.tokenizer
vocab = tokenizer.get_vocab()
blank_raw = getattr(tokenizer, "pad_token_id", None)
blank_id = (
⋮----
log_probs = self._infer_log_probs(audio, sample_rate)
⋮----
token_spans = _viterbi_align_tokens(
shape_frames = int(np.asarray(log_probs).shape[0])
total_frames = (
⋮----
relative = _even_spans(len(words))
⋮----
relative = _aggregate_word_spans(
⋮----
ffmpeg = find_ffmpeg()
⋮----
offset = sentence.edited_start_sec - sentence.source_start_sec
words: list[EditedWord] = []
previous_end = 0.0
⋮----
span_start = min(max(0.0, span_start), window_duration)
span_end = min(max(span_start, span_end), window_duration)
source_start = window_start + span_start
source_end = window_start + span_end
⋮----
source_end = min(
source_start = min(source_start, source_end)
source_end = max(source_end, source_start)
edited_start = max(
edited_end = min(
⋮----
previous_end = edited_end
⋮----
text = " ".join(word.word for word in sentence.words)
payload = json.dumps(
⋮----
def _load_cache(path: Path) -> dict[str, Any]
⋮----
payload = json.loads(path.read_text(encoding="utf-8"))
⋮----
def _write_cache(path: Path, payload: dict[str, Any]) -> None
⋮----
temporary = path.with_name(
⋮----
def _default_cache_dir() -> Path
⋮----
CUT_MATCH_TOLERANCE_SEC = 1.0
CUT_SAMPLE_RATE = 48000
⋮----
def _cut_word_key(text: str) -> str
⋮----
folded = _fold_text(text.strip())
⋮----
"""Load vf-cut ``aligned_words.json`` entries as (key, start, end).

    Returns ``(pool, status)`` where status is a reuse_reason for the
    empty-pool cases (not found / invalid JSON); tolerant by contract:
    normal CTC alignment proceeds untouched on an empty pool.
    """
⋮----
candidate = Path(path).expanduser()
⋮----
payload = json.loads(candidate.read_text(encoding="utf-8-sig"))
⋮----
entries = payload.get("entries")
⋮----
entries = payload
pool: list[tuple[str, float, float]] = []
⋮----
value = value["entries"]
⋮----
text = item.get("text")
⋮----
start = item.get("start_sample")
end = item.get("end_sample")
⋮----
start_sec = float(start) / CUT_SAMPLE_RATE
end_sec = float(end) / CUT_SAMPLE_RATE
⋮----
# Short-relative format written by vf-shorts:
# edited_start_sec/edited_end_sec in seconds.
es = item.get("edited_start_sec")
ee = item.get("edited_end_sec")
⋮----
start_sec = float(es)
end_sec = float(ee)
⋮----
"""Spans (relative to ``window_start``) when every word matches."""
spans: list[tuple[float, float]] = []
chosen: list[int] = []
taken: set[int] = set()
⋮----
key = _cut_word_key(word.word)
best_index: int | None = None
best_cost = CUT_MATCH_TOLERANCE_SEC * 2 + 1.0
⋮----
start_diff = abs(start - word.source_start_sec)
end_diff = abs(end - word.source_end_sec)
⋮----
cost = start_diff + end_diff
⋮----
best_cost = cost
best_index = pool_index
⋮----
"""Sentence-level reuse by normalized token sequence.

    Covers cache entries whose source clock no longer matches the
    sentence (trim/excision/shorts): an exact contiguous run is
    preferred (closest in time wins); otherwise a fuzzy run
    (``SequenceMatcher >= 0.85`` within +/-15 s, or any position
    when the sentence has >= 4 words and its run is unique in the
    pool) is accepted. Spans are delta-shifted onto the sentence
    source clock so the caller maps them to edited time.
    """
keys = [_cut_word_key(word.word) for word in sentence.words]
count = len(keys)
⋮----
pool_keys = [entry[0] for entry in pool]
⋮----
def is_free(start: int) -> bool
⋮----
by_window = index_cache.get(count)
⋮----
by_window = {}
⋮----
window = tuple(pool_keys[start : start + count])
⋮----
exact_runs = [
⋮----
chosen: int | None = None
⋮----
chosen = min(
⋮----
occurrences = sum(
unique_long = count >= 4 and occurrences == 1
best_ratio = 0.0
best_distance = 0.0
⋮----
distance = abs(pool[start][1] - sentence.source_start_sec)
⋮----
ratio = SequenceMatcher(
⋮----
best_ratio = ratio
best_distance = distance
chosen = start
⋮----
shift = sentence.words[0].source_start_sec - pool[chosen][1]
spans = [
⋮----
"""Recede word ends that live in trailing silence (RMS 10 ms bins).

    Targets the sentence-final word and any word longer than 0.9 s:
    when the tail of the word span is continuous silence
    (``>= 120 ms`` at or below ``floor + 8 dB``), the end moves back
    to the last active bin plus ``release_sec`` (never more than
    0.15 s past the acoustic end). Silent/missing audio keeps the
    original timings untouched.
    """
result = list(words)
⋮----
audio = np.asarray(audio_16k, dtype=np.float64).reshape(-1)
⋮----
bin_len = max(1, int(round(sample_rate * 0.010)))
usable = (audio.size // bin_len) * bin_len
⋮----
frames = audio[:usable].reshape(-1, bin_len)
rms = np.sqrt(np.mean(frames * frames, axis=1))
db = np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -120.0)
floor_db = float(np.percentile(db, 10))
threshold_db = floor_db + 8.0
bin_sec = bin_len / float(sample_rate)
targets = {len(result) - 1}
⋮----
word = result[index]
start_rel = word.source_start_sec - window_start_sec
end_rel = word.source_end_sec - window_start_sec
⋮----
first_bin = max(0, int(math.floor(start_rel / bin_sec)))
end_bin = min(
⋮----
tail_bins = 0
cursor = end_bin - 1
⋮----
last_active = cursor
⋮----
active_end_rel = (last_active + 1) * bin_sec
new_end_rel = min(
new_source_end = window_start_sec + new_end_rel
new_source_end = max(
⋮----
delta = word.source_end_sec - new_source_end
new_edited_end = max(
⋮----
"""Pull chunk words out of trailing silence (edited clock).

    Covers the last word of every chunk (linger-capped) and any
    internal word longer than 0.75 s (receded to last active bin
    + 0.10 s). Returns ``(chunks, clamped_chunk_count)``. Uniform
    audio (silence or steady tone) leaves timings untouched.
    """
result = list(chunks)
⋮----
db = np.asarray(envelope_db, dtype=np.float64).reshape(-1)
⋮----
bin_sec = 0.010
⋮----
audio = np.asarray(
⋮----
db = np.maximum(
⋮----
linger = min(float(tail_linger_sec), 0.14)
clamped_chunks = 0
⋮----
chunk_clamped = False
⋮----
is_last = index == len(chunk.words) - 1
duration = word.end_sec - word.start_sec
⋮----
first_bin = max(
⋮----
last_active_end = (cursor + 1) * bin_sec
release = linger if is_last else 0.10
new_end = min(
⋮----
chunk_clamped = True
⋮----
"""Optionally align selected sentences against the source video with CTC.

    A custom ``model_loader`` must return an object exposing
    ``align_words(audio, sample_rate, words)`` returning spans in seconds
    relative to the extracted audio window. When
    ``cut_aligned_words_path`` points at a vf-cut
    ``aligned_words.json``, sentences whose words all match cached
    48 kHz timings (normalized text, ±0.5 s) are reused directly and
    skip the CTC forward pass; ``reused_cut_alignments`` counts them.
    """
⋮----
windows = list(ranges) or [(0.0, transcript.edited_duration_sec)]
sentences = [
⋮----
pool_reuse_reason = pool_status or (
reused_spans: dict[int, list[tuple[float, float]]] = {}
pool_index_cache: dict[int, dict[tuple[str, ...], list[int]]] = {}
used_pool: set[int] = set()
intersecting: list[int] = []
embedded_ctc: set[int] = set()
⋮----
window_start = max(
spans = _cut_reuse_spans(
⋮----
def _apply_reused() -> EditedTranscript
⋮----
original = transcript.sentences[reused_index]
reused_window_start = max(
aligned_reused = _aligned_sentence(
⋮----
total_reused = len(reused_spans) + len(embedded_ctc)
⋮----
# Cache only covers part of the requested sentences (trimmed
# clips): CTC/cache will complete the rest below.
pool_reuse_reason = "cut_cache_only_covers_trimmed_clips"
⋮----
clamped = _clamp_words_to_speech_end(
⋮----
wav_path = Path(handle.name)
⋮----
except Exception:  # noqa: BLE001 - clamp is best-effort
⋮----
source = Path(source_video).expanduser()
⋮----
aligner = (
⋮----
device_used = str(getattr(aligner, "device_used", "cpu"))
⋮----
resolved_cache_dir = (
cache_path = resolved_cache_dir / CACHE_FILENAME
cache = _load_cache(cache_path)
cache_dirty = False
⋮----
progress_dir = (
task_progress = TaskProgress(
align_deadline = time.monotonic() + (
processed = 0
aligned = 0
reused_applied = 0
⋮----
window_end = sentence.source_end_sec + ALIGNER_PAD_SEC
duration = window_end - window_start
⋮----
reused = reused_spans.get(index)
⋮----
key = _cache_key(MODEL_ID, sentence)
cached = cache.get(key)
spans: list[tuple[float, float]] | None = None
⋮----
raw_spans = cached.get("spans")
⋮----
spans = None
fresh_audio: tuple[Any, int] | None = None
⋮----
fresh_audio = (audio, sample_rate)
spans = aligner.align_words(
⋮----
cache_dirty = True
⋮----
updated = transcript.model_copy(update={"sentences": sentences})
````

## File: vf-core/src/vf_core/kdenlive.py
````python
"""Deterministic Kdenlive 26.08.2 (MLT 7.43.0) project compiler."""
⋮----
MLT_VERSION = "7.43.0"
KDENLIVE_VERSION = "26.08.2"
DOCUMENT_VERSION = "1.1"
KDENLIVE_SEQUENCE_TYPE = "17"
HASH_EDGE_BYTES = 1_000_000
HASH_FULL_LIMIT = 2_000_000
⋮----
_PROFILE_IDS = {
⋮----
class KdenliveProfile(BaseModel)
⋮----
"""Project profile with automatically reduced display aspect."""
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
width: int = Field(gt=0)
height: int = Field(gt=0)
fps_num: int = Field(gt=0)
fps_den: int = Field(gt=0)
description: str = ""
profile_id: str = ""
colorspace: int = Field(default=709, ge=0)
⋮----
@property
    def display_aspect_num(self) -> int
⋮----
divisor = math.gcd(self.width, self.height)
⋮----
@property
    def display_aspect_den(self) -> int
⋮----
@property
    def resolved_profile_id(self) -> str
⋮----
known = _PROFILE_IDS.get(
⋮----
@property
    def resolved_description(self) -> str
⋮----
class KdenliveAsset(BaseModel)
⋮----
asset_id: str = Field(min_length=1)
path: str = Field(min_length=1)
kind: Literal["video", "audio", "image"]
duration_frames: int = Field(gt=0)
width: int = Field(default=0, ge=0)
height: int = Field(default=0, ge=0)
fps_num: int = Field(default=0, ge=0)
fps_den: int = Field(default=1, gt=0)
sample_rate: int = Field(default=48000, gt=0)
channels: int = Field(default=2, ge=0)
video_index: int = 0
audio_index: int = 1
bit_rate: int = Field(default=0, ge=0)
file_size: int = Field(default=0, ge=0)
⋮----
class KdenliveTransformKeyframe(BaseModel)
⋮----
frame_offset: int = Field(ge=0)
x: int
y: int
⋮----
opacity: float = Field(default=1.0, ge=0.0, le=1.0)
rotation: float = 0.0
⋮----
class KdenliveVolumeKeyframe(BaseModel)
⋮----
db: float
⋮----
class KdenliveCropSpec(BaseModel)
⋮----
left: int = Field(default=0, ge=0)
right: int = Field(default=0, ge=0)
top: int = Field(default=0, ge=0)
bottom: int = Field(default=0, ge=0)
⋮----
class KdenliveCornersSpec(BaseModel)
⋮----
tl_x: float = Field(ge=0.0, le=1.0)
tl_y: float = Field(ge=0.0, le=1.0)
tr_x: float = Field(ge=0.0, le=1.0)
tr_y: float = Field(ge=0.0, le=1.0)
br_x: float = Field(ge=0.0, le=1.0)
br_y: float = Field(ge=0.0, le=1.0)
bl_x: float = Field(ge=0.0, le=1.0)
bl_y: float = Field(ge=0.0, le=1.0)
feather: float = Field(default=0.0, ge=0.0, le=1.0)
⋮----
class KdenliveClipItem(BaseModel)
⋮----
timeline_in_frame: int = Field(ge=0)
source_in_frame: int = Field(ge=0)
⋮----
av_group_key: str = ""
fade_in_frames: int = Field(default=0, ge=0)
fade_out_frames: int = Field(default=0, ge=0)
video_fade_in_frames: int = Field(default=0, ge=0)
video_fade_out_frames: int = Field(default=0, ge=0)
transform_keyframes: list[KdenliveTransformKeyframe] = Field(
volume_keyframes: list[KdenliveVolumeKeyframe] = Field(
gain_db: float = Field(default=0.0, ge=-60.0, le=24.0)
crop: KdenliveCropSpec | None = None
corners: KdenliveCornersSpec | None = None
⋮----
class KdenliveTrackSpec(BaseModel)
⋮----
name: str = Field(min_length=1)
kind: Literal["audio", "video"]
clips: list[KdenliveClipItem] = Field(default_factory=list)
mute: bool = False
hide: bool = False
⋮----
class KdenliveProjectSpec(BaseModel)
⋮----
profile: KdenliveProfile
assets: list[KdenliveAsset]
tracks: list[KdenliveTrackSpec]
subtitle_ass_path: str = ""
sequence_name: str = "Sequence 1"
guides: list[KdenliveGuide] = Field(default_factory=list)
⋮----
@model_validator(mode="after")
    def _check_project(self) -> KdenliveProjectSpec
⋮----
asset_ids = [asset.asset_id for asset in self.assets]
⋮----
known = set(asset_ids)
⋮----
"""Convert an integral frame boundary to an MLT HH:MM:SS.mmm timecode."""
⋮----
total_ms = int(round((frame * fps_den * 1000) / fps_num))
⋮----
def compute_kdenlive_file_hash(path: Path) -> str
⋮----
"""Hash a Kdenlive referenced file using the edge rule for large files."""
file_path = Path(path)
⋮----
size = file_path.stat().st_size
⋮----
first = handle.read(HASH_EDGE_BYTES)
⋮----
last = handle.read(HASH_EDGE_BYTES)
⋮----
def _property(parent: ET.Element, name: str, value: object) -> None
⋮----
prop = ET.SubElement(parent, "property", name=name)
⋮----
path = Path(raw_path).expanduser()
⋮----
resolved = path.resolve()
⋮----
resolved = path
⋮----
def _asset_clip_type(asset: KdenliveAsset) -> str
⋮----
def _asset_file_size(asset: KdenliveAsset) -> int
⋮----
path = Path(asset.path).expanduser()
⋮----
out = frames_to_mlt_timecode(
⋮----
element = ET.SubElement(
⋮----
source_in = clip.source_in_frame
source_out = source_in + clip.duration_frames - 1
⋮----
duration = clip.fade_in_frames if fade_in else clip.fade_out_frames
⋮----
start = source_in
end = min(source_out, source_in + duration - 1)
level = (
kdenlive_id = "fadein"
gain_value = "0"
end_value = "1"
⋮----
start = max(source_in, source_out - duration + 1)
end = source_out
⋮----
kdenlive_id = "fadeout"
gain_value = "1"
end_value = "0"
fade_filter = ET.SubElement(
⋮----
"""Guides sorted by pos, deduplicated by (pos, comment)."""
seen: set[tuple[int, str]] = set()
serialized: list[dict[str, Any]] = []
⋮----
key = (guide.pos, guide.comment)
⋮----
duration = (
⋮----
end_tc = frames_to_mlt_timecode(
⋮----
alpha = (
kdenlive_id = "fade_from_black"
⋮----
kdenlive_id = "fade_to_black"
⋮----
rect_values: list[str] = []
rotation_values: list[str] = []
⋮----
frame = source_in + keyframe.frame_offset
timecode = frames_to_mlt_timecode(
⋮----
transform_filter = ET.SubElement(
⋮----
def _crop_active(clip: KdenliveClipItem) -> bool
⋮----
crop = clip.crop
⋮----
src_w = asset.width if asset is not None and asset.width > 0 else profile.width
src_h = (
crop_w = max(2, src_w - crop.left - crop.right)
crop_h = max(2, src_h - crop.top - crop.bottom)
crop_filter = ET.SubElement(entry, "filter", id=f"filter{filter_id}")
⋮----
corners = clip.corners
⋮----
corners_filter = ET.SubElement(
⋮----
coordinates = (
⋮----
level_parts: list[str] = []
⋮----
adjusted_db = max(
⋮----
levels = ";".join(level_parts)
⋮----
levels = f"{clip.gain_db:.2f}"
volume_filter = ET.SubElement(
⋮----
playlist = ET.SubElement(parent, "playlist", id=playlist_id)
⋮----
cursor = 0
⋮----
asset = assets.get(clip.asset_id) if assets else None
⋮----
gap = clip.timeline_in_frame - cursor
⋮----
entry = ET.SubElement(
⋮----
cursor = clip.timeline_in_frame + clip.duration_frames
⋮----
def _sorted_clips(clips: list[KdenliveClipItem]) -> list[KdenliveClipItem]
⋮----
ordered = sorted(clips, key=lambda clip: clip.timeline_in_frame)
previous_end = 0
⋮----
previous_end = clip.timeline_in_frame + clip.duration_frames
⋮----
tractor = ET.SubElement(
⋮----
hide_video = kind == "audio"
⋮----
audio_filter = ET.SubElement(
⋮----
gain_filter = ET.SubElement(
⋮----
audio: dict[str, tuple[int, KdenliveClipItem]] = {}
video: dict[str, tuple[int, KdenliveClipItem]] = {}
track_index = 0
⋮----
target = audio if track.kind == "audio" else video
⋮----
groups: list[dict[str, Any]] = []
⋮----
def _validate_subtitle_file(path: Path) -> None
⋮----
text = path.read_text(encoding="utf-8-sig")
⋮----
def _append_profile(root: ET.Element, profile: KdenliveProfile) -> None
⋮----
bin_info: dict[str, tuple[str, int, str]] = {}
⋮----
mlt_id = (
kdenlive_id = index + 4
control_uuid = f"{{{uuid4()}}}"
path_string = _asset_path(
⋮----
def _append_black_track(root: ET.Element, seq_out: str) -> None
⋮----
black_track = ET.SubElement(
⋮----
producers: dict[str, str] = {}
⋮----
asset = asset_by_id[asset_id]
⋮----
clone_id = f"{bin_mlt_id}_t{track_index}"
⋮----
asset_by_id = {asset.asset_id: asset for asset in spec.assets}
track_tractors: list[str] = []
track_transitions: list[tuple[str, int]] = []
⋮----
clips = _sorted_clips(track.clips)
producers = _clone_track_assets(
playlist_a = f"playlist{track_index * 2 - 2}"
playlist_b = f"playlist{track_index * 2 - 1}"
⋮----
empty_playlist = ET.SubElement(root, "playlist", id=playlist_b)
⋮----
tractor_id = f"tractor{track_index}"
⋮----
sequence = ET.SubElement(
⋮----
subtitle_file = ""
⋮----
subtitle_path = Path(spec.subtitle_ass_path).expanduser()
⋮----
sidecar_ass = subtitle_sidecar or subtitle_path
subtitle_file = sidecar_ass.resolve().as_posix()
⋮----
transition = ET.SubElement(
⋮----
master_filter = ET.SubElement(
⋮----
subtitle_filter = ET.SubElement(
⋮----
main_bin = ET.SubElement(root, "playlist", id="main_bin")
⋮----
sequence_entry = ET.SubElement(
⋮----
asset_entry = ET.SubElement(
⋮----
project_tractor = ET.SubElement(
⋮----
profile = spec.profile
output_dir = output_path.parent
ordered_tracks = [
total_frames = max(
total_frames = max(1, total_frames)
seq_out = frames_to_mlt_timecode(
duration_tc = frames_to_mlt_timecode(
sequence_uuid = f"{{{uuid4()}}}"
filter_ids = [0]
⋮----
root = ET.Element(
⋮----
bin_info = _append_bin_assets(
⋮----
def _property_text(parent: ET.Element, name: str) -> str
⋮----
prop = parent.find(f"property[@name='{name}']")
⋮----
"""Validate the generated Kdenlive document and return a compact report.

    ``parsed_root`` may carry an already-parsed XML tree (single-parse
    callers such as the final-project validator); when given, the file
    is not parsed again.
    """
⋮----
root = parsed_root
⋮----
root = ET.parse(path).getroot()
⋮----
main_bin = root.find("playlist[@id='main_bin']")
⋮----
version = _property_text(main_bin, "kdenlive:docproperties.version")
⋮----
project_tractors = [
⋮----
sequence = next(
⋮----
sequence_uuid = _property_text(sequence, "kdenlive:uuid")
active_timeline = _property_text(
⋮----
track_tractors = [
audio_track_tractors = [
video_track_tractors = [
playlists = {
⋮----
def _count_clips(tractors: list[ET.Element]) -> int
⋮----
total = 0
⋮----
playlist = playlists.get(track.get("producer", ""))
⋮----
audio_clips = _count_clips(audio_track_tractors)
video_clips = _count_clips(video_track_tractors)
⋮----
subtitles_raw = _property_text(
⋮----
subtitles = json.loads(subtitles_raw)
⋮----
subtitle_file = str(subtitles[0]["file"])
_resolved_subtitle = Path(subtitle_file).expanduser()
⋮----
_resolved_subtitle = path.parent / _resolved_subtitle
⋮----
total_frames = int(
⋮----
"""Compile a project atomically and validate it before replacing output."""
output = Path(output_path)
⋮----
_source_ass = Path(spec.subtitle_ass_path).expanduser()
⋮----
_sidecar = output.with_name(f"{output.name}.ass")
⋮----
_tmp_sidecar = _sidecar.with_name(
⋮----
root = _build_project_tree(
temporary = output.with_name(f".{output.name}.{uuid4().hex}.tmp")
````

## File: vf-cut/src/vf_cut/asr.py
````python
"""Speech recognition with faster-whisper and distant retake detection."""
⋮----
DEFAULT_CRISPER_MODEL = "nyralabs/CrisperWhisper2.0_large"
MAX_PLAUSIBLE_WPS = 8.5
MIN_TOKENS_FOR_WPS_CHECK = 5
MAX_COMPRESSION_RATIO = 2.4
⋮----
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_TERMINAL_RE = re.compile(r'[.!?]["\')\]]*$')
_RESTART_BOUNDARY_RE = re.compile(r"(?:\.{3,}|…|[,;])\s*")
_CREDIT_RE = re.compile(
_PROMPT_PREFIXES = {
_PROMPT_MAX_CHARS = 850
_PROTECTED_MEANING_WORDS = frozenset(
PROTECTED_MEANING_WORDS = _PROTECTED_MEANING_WORDS
_ISOLATED_HALLUCINATION_RE = re.compile(
⋮----
terms: list[str] = []
seen: set[str] = set()
⋮----
def add_term(value: str) -> None
⋮----
cleaned = " ".join(value.split())
⋮----
key = cleaned.casefold()
⋮----
"""Build a concise prompt only from explicit episode vocabulary."""
⋮----
terms = _dedupe_terms(glossary, topic)
⋮----
prefix = _PROMPT_PREFIXES.get(
text = f"{prefix} {', '.join(terms)}"
⋮----
text = text[:max_chars].rstrip(" ,;:")
⋮----
"""Bias the decoder with vocabulary without contaminating its text."""
⋮----
text = ", ".join(terms)
⋮----
_FILLER_TOKENS = frozenset(
_EMPHATIC_ECHO_STOPLIST = frozenset(
_STOPWORDS = frozenset(
_CONTRAST_NEGATORS = frozenset({"nao", "nunca", "jamais"})
_PT_GRAMMAR_WORDS = frozenset(
_ORDINALS = frozenset(
⋮----
def detect_cuda_available() -> bool
⋮----
_MODEL_CACHE: dict[tuple[str, str, str], Any] = {}
_MODEL_LOCK = threading.Lock()
_HF_PIPELINE_CACHE: dict[tuple[str, str], Any] = {}
⋮----
def unload_asr_models() -> None
⋮----
_HF_PIPELINE_CACHE = {}
⋮----
key = (model_size, device, compute_type)
⋮----
model = _MODEL_CACHE.get(key)
⋮----
model = _load_model(
⋮----
class _HfWhisperAdapter
⋮----
def __init__(self, pipe: Any) -> None
⋮----
def transcribe(self, audio: np.ndarray, **kwargs: Any)
⋮----
language = kwargs.get("language")
generate_kwargs: dict[str, object] = {}
⋮----
result = self._pipe(
⋮----
result = result[0]
chunks = result.get("chunks") or [
segments = [
info = SimpleNamespace(
⋮----
local_path = Path(model_size).expanduser()
⋮----
model_id = (
key = (model_id, device)
⋮----
cached = _HF_PIPELINE_CACHE.get(key)
⋮----
selected_device = 0 if device == "cuda" else -1
pipe = pipeline(
adapter = _HfWhisperAdapter(pipe)
⋮----
def _common_prefix(left: list[str], right: list[str]) -> int
⋮----
count = 0
⋮----
def _impossible_speech_rate(token_count: int, duration_sec: float) -> bool
⋮----
hotword_tokens = {
⋮----
text_tokens = [
⋮----
matched = sum(token in hotword_tokens for token in text_tokens)
⋮----
def _restart_token_matches(left: str, right: str) -> bool
⋮----
left_tail = list(left_tokens[-8:])
right_head = list(right_tokens[:6])
right_content = [
⋮----
base = len(left_tokens) - len(left_tail)
⋮----
left_content = [
⋮----
matched = 0
limit = min(len(left_content), len(right_content))
⋮----
left_start = max(0, len(left_tokens) - 8)
⋮----
max_length = min(
⋮----
has_content = any(
⋮----
right_start = start + left_length
⋮----
left_span = tokens[start:right_start]
right_span = tokens[right_start : right_start + 6]
⋮----
cursor = 0
⋮----
"""Find a repeated 3-6 token phrase without a punctuation boundary."""
⋮----
left = tokens[position : position + length]
⋮----
right_start = position + length + gap
⋮----
right = tokens[right_start : right_start + length]
⋮----
"""Repeated-marker list items with disjoint contents.

    Enumeration pairs such as "nao tem MP4, nao tem arquivo de
    audio" or "outra guarda xicara, outra guarda cha" share a
    2-4 token marker but list different things; they are rhetoric,
    not a restarted take.
    """
prefix_len = 0
⋮----
_markers = {"nao", "nunca", "sem", "outra", "outro", "nenhum", "nem"}
⋮----
def _content(tokens: Sequence[str]) -> set[str]
⋮----
left_content = _content(left_tokens[prefix_len:])
right_content = _content(right_tokens[prefix_len:])
⋮----
def _detect_internal_restart(text: str) -> bool
⋮----
"""Return True when a repeated phrase restarts after a pause marker."""
tokens = _normalize_tokens(text)
span = _find_unpunctuated_repeat_span(tokens)
⋮----
span_len = span[1] - span[0]
repeated = tokens[span[0] : span[1]]
following = tokens[span[1] : span[1] + span_len]
is_enumeration = _is_enumeration_pair(
⋮----
parts = [
⋮----
left_tokens = _normalize_tokens(left)
right_tokens = _normalize_tokens(right)
⋮----
minimum_gap = int(0.5 * SAMPLE_RATE)
previous_gap = (
next_gap = (
⋮----
min_gap = int(round(min_gap_sec * SAMPLE_RATE))
⋮----
def _supports_hotwords(model: Any) -> bool
⋮----
parameters = inspect.signature(model.transcribe).parameters
⋮----
def _fold_text(text: str) -> str
⋮----
normalized = unicodedata.normalize("NFKD", text.lower())
⋮----
def _normalize_tokens(text: str) -> list[str]
⋮----
def _numbers_match(left: list[str], right: list[str]) -> bool
⋮----
def _ordinals_match(left: list[str], right: list[str]) -> bool
⋮----
ASR_SAMPLE_RATE = 16000
BATCH_MAX_TOTAL_SEC = 25.0
BATCH_MAX_SPEECH_SEC = BATCH_MAX_TOTAL_SEC
BATCH_SEPARATOR_SEC = 0.50
RESCUE_MIN_CLIP_SEC = 0.35
RESCUE_MIN_WORDS_PER_SEC = 0.80
RESCUE_PAD_SEC = 0.30
CLIP_MAP_TOLERANCE_SEC = 0.15
CLIP_MICRO_FADE_SEC = 0.003
ISOLATED_PAD_SEC = 0.25
ISOLATED_MAX_SLICE_SEC = 25.0
ISOLATED_HOTWORDS_MIN_SEC = 1.2
⋮----
@dataclass(frozen=True)
class ClipTranscriptionResult
⋮----
clips: list[AtomicClip]
language: str
language_probability: float
duration_sec: float
model_size: str
device: str
compute_type: str
device_used: str = ""
device_requested: str = ""
cuda_fallback_reason: str | None = None
batch_count: int = 0
editorial_counts: dict[str, int] = field(default_factory=dict)
⋮----
def _clip_tokens(text: str) -> list[str]
⋮----
text = str(getattr(raw_word, "word", "")).strip()
⋮----
start = float(getattr(raw_word, "start", 0.0) or 0.0)
end = float(getattr(raw_word, "end", start) or start)
relative_start = max(0.0, start - window_start_sec)
relative_end = max(relative_start, end - window_start_sec)
start_sample = clip.start_sample + seconds_to_samples(relative_start)
end_sample = clip.start_sample + seconds_to_samples(relative_end)
start_sample = max(
end_sample = max(
raw_probability = getattr(raw_word, "probability", None)
probability = (
⋮----
audio = np.asarray(audio_16k, dtype=np.float32)
pad_samples = int(round(RESCUE_PAD_SEC * ASR_SAMPLE_RATE))
⋮----
duration = (clip.end_sample - clip.start_sample) / SAMPLE_RATE
⋮----
start = max(
end = min(
⋮----
isolated = np.concatenate(
kwargs: dict[str, object] = {
⋮----
rescued: list[Word] = []
⋮----
compression = float(
⋮----
word = _map_word_to_clip(
⋮----
samples = np.asarray(audio[start:end], dtype=np.float32).copy()
fade = min(
⋮----
ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
⋮----
"""Pack speech clips into <=25 s batches with synthetic silence."""
⋮----
separator = np.zeros(
batches: list[tuple[np.ndarray, list[tuple[int, float, float]]]] = []
parts: list[np.ndarray] = []
windows: list[tuple[int, float, float]] = []
current_sec = 0.0
⋮----
def flush() -> None
⋮----
parts = []
windows = []
⋮----
clip_audio = _pack_speech_clip(audio, clip)
⋮----
clip_sec = clip_audio.size / ASR_SAMPLE_RATE
⋮----
start_sec = current_sec
⋮----
ordered = sorted(clips, key=lambda item: item.start_sample)
previous_by_id = {
next_by_id = {
speech_peaks = [
median_speech_peak = (
⋮----
flags = list(dict.fromkeys(clip.flags))
text = clip.text.strip()
⋮----
previous = previous_by_id.get(clip.clip_id)
next_clip = next_by_id.get(clip.clip_id)
isolated = _is_isolated_clip(clip, previous, next_clip)
isolated_3s = _is_isolated_by_gap(
isolated_1s = _is_isolated_by_gap(
isolated_2s = _is_isolated_by_gap(
whisper_isolated = (
credit = bool(_CREDIT_RE.search(text))
numeric_only = bool(
espera_ai = bool(
e_ai_only = bool(
desculpa_only = bool(
beijo_only = bool(
cliche_limit = (
short_isolated = (
short_cliche = (
low_confidence_isolated = (
impossible_rate = _impossible_speech_rate(
hotwords_echo = _is_hotwords_echo(
_punct_only = bool(text) and all(
⋮----
flags = [flag for flag in flags if flag != "HALLUCINATION"]
⋮----
repeated = any(
⋮----
clip.flags = flags  # type: ignore[assignment]
⋮----
content_stop = _STOPWORDS
⋮----
ellipsis = text.endswith("...") or text.endswith("…")
terminal = bool(_TERMINAL_RE.search(text))
next_clip = next(
common = 0
⋮----
next_tokens = _normalize_tokens(next_clip.text)
content = {
next_content = {
common = len(content & next_content)
⋮----
flags = list(clip.flags)
⋮----
next_group = 0
⋮----
left = clips[left_index]
⋮----
left_tokens = _normalize_tokens(left.text)
⋮----
right = clips[right_index]
⋮----
right_tokens = _normalize_tokens(right.text)
⋮----
score = SequenceMatcher(
⋮----
prefix = _common_prefix(left_content, right_content)
⋮----
group = left.retake_group
⋮----
group = right.retake_group
⋮----
group = next_group
⋮----
flags = list(item.flags)
⋮----
item.flags = flags  # type: ignore[assignment]
⋮----
def _flag_counts(clips: Sequence[AtomicClip]) -> dict[str, int]
⋮----
counts: dict[str, int] = {}
⋮----
def _rms_db_10ms(audio: np.ndarray) -> np.ndarray
⋮----
frame = 160
⋮----
usable = (audio.size // frame) * frame
frames = audio[:usable].astype(np.float64).reshape(-1, frame)
rms = np.sqrt(np.mean(frames * frames, axis=1))
⋮----
max_samples = int(round(ISOLATED_MAX_SLICE_SEC * ASR_SAMPLE_RATE))
⋮----
rms = _rms_db_10ms(audio)
windows: list[tuple[int, int]] = []
cursor = start
⋮----
window_start_sec = (
window_end_sec = min(
valley = find_valley_midpoint(
split = int(round(valley.split_sec * ASR_SAMPLE_RATE))
split = max(cursor + 1, min(split, end - 1))
⋮----
cursor = split
⋮----
pad = int(round(ISOLATED_PAD_SEC * ASR_SAMPLE_RATE))
chunk = np.asarray(audio[start:end], dtype=np.float32)
⋮----
copies = [clip.model_copy(deep=True) for clip in clips]
words_by: dict[int, list[Word]] = {}
texts_by: dict[int, list[str]] = {}
no_speech_by: dict[int, float] = {}
first_info: Any | None = None
use_hotwords = bool(hotwords) and _supports_hotwords(model)
call_count = 0
⋮----
clip_start = (
windows = _isolated_windows(clip, audio)
⋮----
padded = _padded_clip_audio(audio, window_start, window_end)
⋮----
first_info = info
clip_offset_sec = (
window_start_sec = ISOLATED_PAD_SEC - clip_offset_sec
⋮----
seg_start = float(
seg_end = float(
⋮----
segment_words = list(
⋮----
no_speech = float(
mapped_any = False
⋮----
mapped_any = True
⋮----
text = str(
⋮----
clip_words = words_by.get(clip.clip_id, [])
segments_text = texts_by.get(clip.clip_id, [])
⋮----
counts = _flag_counts(copies)
info = first_info
⋮----
by_id = {clip.clip_id: clip for clip in copies}
⋮----
window_by_id = {
⋮----
seg_start = float(getattr(segment, "start", 0.0) or 0.0)
seg_end = float(getattr(segment, "end", seg_start) or seg_start)
⋮----
segment_words = list(getattr(segment, "words", None) or [])
⋮----
start = float(getattr(raw_word, "start", seg_start) or seg_start)
⋮----
clip_id = _clip_for_second(windows, (start + end) / 2.0)
⋮----
clip = by_id[clip_id]
window_start = window_by_id[clip_id][0]
⋮----
text = str(getattr(segment, "text", "")).strip()
clip_id = _clip_for_second(
⋮----
fallback = attempt("cpu", "int8")
⋮----
"""Sample real speech windows at five anchors without persisting ASR.

    Anchors sit at 10/30/50/70/90% of the speech clips; the total
    sampled audio stays under the legacy cap (90 s at the default
    30 s slice, hard ceiling of 100 s), so short videos keep every
    anchor while long ones stop adding slices once the cap is hit.
    """
⋮----
speech = [
⋮----
anchors = sorted(
max_slice_samples = int(round(max_slice_sec * ASR_SAMPLE_RATE))
max_total_samples = min(
⋮----
used_ids: set[int] = set()
total_samples = 0
⋮----
slice_parts: list[np.ndarray] = []
slice_samples = 0
index = anchor
⋮----
clip = speech[index]
⋮----
take = min(end - start, max_slice_samples - slice_samples)
⋮----
sample_audio = np.concatenate(parts)[:max_total_samples]
requested_device = (
compute_type = "float16" if requested_device == "cuda" else "int8"
⋮----
def attempt(device: str, selected_compute: str) -> str
⋮----
model = _build_clip_model(
⋮----
def _is_sentence_initial(text: str, start: int) -> bool
⋮----
prefix = text[:start].rstrip()
⋮----
_GLOSSARY_NOISE_FOLDED = frozenset(
⋮----
_COMMON_VERBS_FOLDED = frozenset(
⋮----
_GLOSSARY_COMMON_FOLDED = frozenset(
_GLOSSARY_BLOCKED_FOLDED = frozenset(
_TRAILING_CONNECTOR_FOLDED = frozenset(
_TECH_GLOSSARY_ACRONYMS = frozenset(
⋮----
def _is_unknown_single_token_acronym(surface: str, count: int) -> bool
⋮----
text = str(surface or "").strip()
⋮----
key = "".join(_normalize_tokens(text))
⋮----
"""Suggest glossary terms the transcript itself surfaced.

    Collects proper-name/acronym phrases (skipping lone sentence-initial
    capitals) plus frequent content words, excluding anything already
    in ``existing_glossary``. Proper phrases rank first, then content
    words by frequency; ordering is deterministic (count, first seen).
    """
⋮----
existing_keys = {
token_re = re.compile(r"[^\W_]+", re.UNICODE)
proper: dict[str, dict[str, Any]] = {}
content: dict[str, dict[str, Any]] = {}
sequence = 0
⋮----
entry = bucket.get(key)
⋮----
prepared: list[tuple[str, list[re.Match[str]]]] = []
lowercase_seen: set[str] = set()
⋮----
kind = clip.get("kind", "speech")
text = str(clip.get("text") or "")
⋮----
kind = getattr(clip, "kind", "speech")
text = getattr(clip, "text", "") or ""
⋮----
tokens = list(token_re.finditer(text))
⋮----
trimmed = list(run_matches)
⋮----
first = trimmed[0]
first_key_parts = _normalize_tokens(first.group())
first_key = first_key_parts[0] if first_key_parts else ""
⋮----
last_parts = _normalize_tokens(trimmed[-1].group())
⋮----
only_parts = _normalize_tokens(trimmed[0].group())
⋮----
acronym = (
qualifies = (
⋮----
surface = " ".join(match.group() for match in trimmed)
⋮----
key = " ".join(_normalize_tokens(surface))
⋮----
run: list[re.Match[str]] = []
⋮----
surface_token = match.group()
folded_parts = _normalize_tokens(surface_token)
is_connector = bool(folded_parts) and (
capitalized = (
⋮----
run = []
⋮----
surfaces: dict[str, str] = {}
⋮----
normalized = _normalize_tokens(match.group())
⋮----
surface = surfaces.get(token, token)
is_acronym = len(token) == 2 and surface.isupper()
⋮----
candidates: list[str] = []
seen_keys: set[str] = set()
⋮----
count = int(proper[key]["count"])
surface = str(proper[key]["surface"] or "")
⋮----
count = int(content[key]["count"])
⋮----
surface = str(content[key]["surface"] or "")
has_digit = any(character.isdigit() for character in key)
is_acronym = (
⋮----
suggest_post_glossary_candidates = (
⋮----
"""Transcribe only speech clips, one clip per call by default."""
⋮----
duration = audio.size / ASR_SAMPLE_RATE
speech_clips = [
batches = (
⋮----
hotwords = build_hotwords(glossary, topic)
⋮----
def attempt(device: str, selected_compute: str) -> ClipTranscriptionResult
⋮----
result = _transcribe_isolated_clips(
⋮----
result = _transcribe_batches(
````

## File: vf-cut/src/vf_cut/planner_gates.py
````python
"""Editorial gates, repetition detectors and drop warnings."""
⋮----
DROP_COVERAGE_WINDOW_SEC = 90.0
⋮----
_ORDINALS = frozenset(
⋮----
_PT_NUMBER_WORDS = {
⋮----
_PT_MONTHS = frozenset(
⋮----
def _canonical_number_token(token: str) -> str
⋮----
"""Canonical decimal string for digit/number words, else the token."""
text = str(token or "").strip()
⋮----
folded = unicodedata.normalize("NFKD", text.casefold())
folded = "".join(
⋮----
mapped = _PT_NUMBER_WORDS.get(folded)
⋮----
def _clip_numbers_match(left: list[str], right: list[str]) -> bool
⋮----
def _clip_number_tokens(tokens: Sequence[str]) -> list[str]
⋮----
numbers: list[str] = []
⋮----
value = _PT_NUMBER_WORDS.get(token)
⋮----
def _clip_ordinals_match(left: list[str], right: list[str]) -> bool
⋮----
def _is_content_token(token: str) -> bool
⋮----
def _tokens_match(left: str, right: str) -> bool
⋮----
canonical_left = _canonical_number_token(left)
canonical_right = _canonical_number_token(right)
⋮----
def _clip_content_tokens(tokens: Sequence[str]) -> list[str]
⋮----
def _ordered_match_count(small: Sequence[str], large: Sequence[str]) -> int
⋮----
max_window = max(len(small) * 2, len(small) + 2)
best = 0
⋮----
window = large[start : start + max_window]
small_index = 0
matched = 0
⋮----
best = max(best, matched)
⋮----
small_content = _clip_content_tokens(small_tokens)
large_content = _clip_content_tokens(large_tokens)
⋮----
matched = _ordered_match_count(small_content, large_content)
⋮----
best_length = 0
best_left = 0
best_right = 0
best_content = 0
⋮----
length = 0
content = 0
⋮----
best_length = length
best_left = left_index
best_right = right_index
best_content = content
⋮----
count = 0
⋮----
word_tokens = _normalize_tokens(word.text)
⋮----
residuals: list[ResidualRepetition] = []
⋮----
left_tokens = _clip_text_tokens(left.text)
⋮----
right = kept[right_index]
⋮----
right_tokens = _clip_text_tokens(right.text)
⋮----
matched_subsequence = False
⋮----
matched_subsequence = True
⋮----
left_content = [
⋮----
right_head = right_tokens[:12]
matched = sum(
ratio = matched / len(left_tokens)
⋮----
left_content = _clip_content_tokens(left_tokens)
⋮----
right_head = right_tokens[: len(left_tokens) + 3]
matched = _ordered_match_count(
⋮----
ratio = _containment_ratio(small_tokens, large_tokens)
⋮----
first_index = max(0, right_index - 8)
qualifying: list[tuple[int, float]] = []
⋮----
candidate = kept[index]
⋮----
candidate_tokens = _clip_text_tokens(candidate.text)
⋮----
ratio = _containment_ratio(candidate_tokens, right_tokens)
⋮----
group = kept[qualifying[0][0] : right_index]
⋮----
ids = [clip.clip_id for clip in group] + [right.clip_id]
similarity = sum(ratio for _, ratio in qualifying) / len(qualifying)
⋮----
left_window = list(left_tokens[-14:])
right_window = list(right_tokens[:24])
⋮----
right_content = [
matched_positions: list[int] = []
matched_tokens: set[str] = set()
⋮----
ordered_matches: list[tuple[int, int]] = []
right_cursor = 0
⋮----
right_cursor = right_position + 1
⋮----
matched_left = {item[0] for item in ordered_matches}
matched_right = {item[1] for item in ordered_matches}
phonetic_third = False
⋮----
phonetic_third = True
⋮----
first = min(item[0] for item in ordered_matches)
absolute = len(left_tokens) - len(left_window) + first
⋮----
total_content = len({token for _, token in left_content})
⋮----
first = min(matched_positions)
⋮----
right = kept[index + 1]
⋮----
right = kept[index + 2]
⋮----
left_tail = left_tokens[-14:]
right_head = right_tokens[:14]
edge_left_numbers = _clip_number_tokens(left_tokens[-6:])
edge_right_numbers = _clip_number_tokens(right_tokens[:6])
head_right_numbers = _clip_number_tokens(right_tokens[:24])
⋮----
edge_two_token = (
contiguous = (
content_match = _content_tail_head_match(
⋮----
full_left_numbers = set(
full_right_numbers = set(
⋮----
absolute_left_start = (
overlap_length = length
⋮----
action: dict[str, object] = {
⋮----
word_index = _word_index_for_token_index(
expected = (
⋮----
_pos = min(
word_index = int(left.words[_pos].index)
expected = left.words[_pos].text
⋮----
action = {"drop_clip_ids": [left.clip_id]}
⋮----
action = {
action = _ensure_trim_force(
⋮----
_ISOLATED_TRAILING_TOKENS = frozenset(
⋮----
_CONTINUATION_STARTS = frozenset(
⋮----
_FINAL_PARTICLES = frozenset(
⋮----
_LEADING_ARTICLES = frozenset(
⋮----
_ANAPHORIC_STARTS = frozenset(
⋮----
_DISCOURSE_ECHO_TAGS = frozenset(
⋮----
_DANGLING_CONNECTORS = frozenset(
⋮----
_DANGLING_BLOCKERS = frozenset(
_ABORT_CONTINUATION_JOINERS = _TRAILING_PREPOSITIONS | frozenset(
_TRAILING_ELLIPSIS_JOINERS = _TRAILING_PREPOSITIONS | frozenset(
⋮----
_VALID_PT_TRAILING_SHORT = frozenset(
⋮----
_SPONSOR_KEYWORDS = (
⋮----
_INTERROGATIVE_FUNCTION_WORDS = frozenset(
⋮----
def _accent_token(text: str) -> str
⋮----
tokens = re.findall(r"[^\W_]+", text.casefold())
⋮----
right_first = _accent_token(str(candidates[0] or ""))
⋮----
left_values = _clip_text_tokens(left_token)
⋮----
left = left_values[0]
⋮----
right_values = _clip_text_tokens(candidate)
⋮----
right = right_values[0]
⋮----
word_index = _word_index_for_token_index(clip, token_index)
⋮----
expected = next(
⋮----
text = clip.text.strip()
ellipsis = text.endswith(("...", "…"))
tokens = _clip_text_tokens(text)
⋮----
next_clip = kept[index + 1] if index + 1 < len(kept) else None
next_tokens = (
next_gap_sec = (
comma_abort = False
⋮----
content = [
comma_abort = any(
dangling_article = False
⋮----
dropped = dropped_ids or set()
dangling_article = any(
trailing_preposition = bool(
trailing_conjunction = bool(
ellipsis_restart_index: int | None = None
⋮----
ellipsis_restart_index = len(tokens) - 2
⋮----
ellipsis_restart_index = len(tokens) - 1
⋮----
repeated_start = False
⋮----
tail = tokens[-2:]
repeated_start = len(tail) >= 1 and all(
protected_trailing_short = (
truncated = len(tokens) <= 5 or (
⋮----
target_index = len(clip.words) - 1
⋮----
action = {"drop_clip_ids": [clip.clip_id]}
⋮----
action = _with_prefer_trim_tail(
⋮----
action = _trim_end_action_for_token(
⋮----
content = _clip_content_tokens(tokens)
⋮----
ids = [clip.clip_id]
⋮----
action: dict[str, object] = (
⋮----
def _ends_with_isolated_token(text: str) -> bool
⋮----
stripped = text.strip()
⋮----
maximum = min(3, len(left_tokens), len(right_tokens))
⋮----
window_start = max(0, len(left_tokens) - 6)
⋮----
anchored = start + length >= len(left_tokens) - 1
full_prefix = start == 0 and length >= 2
⋮----
first = _word_index_for_token_index(left, start)
last = _word_index_for_token_index(left, start + length - 1)
⋮----
start = clip.words[word_index - 1].end_sample
end = clip.words[word_index].start_sample
⋮----
start = clip.words[word_index].end_sample
end = clip.words[word_index + 1].start_sample
⋮----
margin = int(round(0.050 * SAMPLE_RATE))
window_start = max(0, start - margin)
window_end = end + margin
valley = find_valley_midpoint(
⋮----
left_contrast = _boundary_contrast_db(
right_contrast = _boundary_contrast_db(
⋮----
target = right.words[1]
⋮----
best = 0.0
⋮----
other_tokens = _clip_text_tokens(other.text)
⋮----
best = max(best, matched / len(content))
⋮----
window = int(round(window_sec * SAMPLE_RATE))
union_tokens: list[str] = []
⋮----
nearby = sorted(
⋮----
window_clips = nearby[index : index + span]
⋮----
tokens = [
⋮----
def _is_sponsor_text(text: str) -> bool
⋮----
normalized = " ".join(_normalize_tokens(text))
⋮----
warnings: list[DestructiveDropWarning] = []
ordered_kept = sorted(kept, key=lambda item: item.start_sample)
kept_by_id = {clip.clip_id for clip in ordered_kept}
⋮----
source = source_by_id.get(trim.clip_id)
⋮----
removed_words = source.words[: trim.trim_start_at_word_index]
⋮----
removed_tokens = [
removed_content = _clip_content_tokens(removed_tokens)
content_ok = len(removed_content) >= 2 or (
⋮----
previous: AtomicClip | None = None
⋮----
previous = candidate
⋮----
previous_tokens = _clip_text_tokens(previous.text)
containment = _containment_ratio(
matched = containment >= 0.55
⋮----
first_removed = removed_content[0]
last_previous = previous_tokens[-1]
matched = _tokens_match(
⋮----
kept = [
source_by_id = {
ordered = sorted(clips, key=lambda item: item.start_sample)
confirmed_drop = set(confirm_drop_ids)
eligible = {
inversion_eligible = {
⋮----
warned_ids: set[int] = set()
⋮----
groups: list[list[AtomicClip]] = []
current: list[AtomicClip] = []
⋮----
current = []
⋮----
coverage = _local_window_coverage(
⋮----
ids = [clip.clip_id for clip in group]
⋮----
clip_tokens = _clip_text_tokens(clip.text)
content = _clip_content_tokens(clip_tokens)
⋮----
inversion: tuple[float, AtomicClip] | None = None
⋮----
previous_content = _clip_content_tokens(previous_tokens)
⋮----
score = max(
⋮----
inversion = (score, previous)
⋮----
following_tokens = _clip_text_tokens(following.text)
⋮----
current_tokens = _clip_text_tokens(current.text)
current_content = [
⋮----
previous_kept: set[str] = set()
⋮----
previous_kept = set(_clip_text_tokens(other.text))
⋮----
following_set = set(following_tokens)
unseen = [
⋮----
tokens = _clip_text_tokens(clip.text)
⋮----
special = [
⋮----
nearby_tokens = {
exclusive = [
⋮----
clip_months = {
⋮----
coverage = _max_single_clip_coverage(
duration = (
⋮----
uncovered = len(content) - int(
⋮----
removed_words: list[Word] = []
⋮----
content = _clip_content_tokens(
⋮----
removed_text = " ".join(word.text for word in removed_words)
⋮----
removed_words = source.words[
⋮----
removed_text = " ".join(
⋮----
range_clips = source_clips or clips
⋮----
overlapping = [
⋮----
removed_words = [
⋮----
confirmed_groups: list[list[AtomicClip]] = []
current_confirmed: list[AtomicClip] = []
⋮----
current_confirmed = []
⋮----
text = " | ".join(clip.text for clip in group)
⋮----
warnings: list[BrokenContinuityWarning] = []
⋮----
dropped_between = [
⋮----
_current_tokens = set(_clip_text_tokens(current.text))
_dropped_all = [
⋮----
_covered = sum(
⋮----
previous_text = previous.text.strip()
previous_tokens = _clip_text_tokens(previous_text)
terminal = bool(re.search(r"[.!?…]\s*$", previous_text))
comma = bool(re.search(r",\s*$", previous_text))
dangling = bool(
dangling_article = bool(
tokens = _clip_text_tokens(current.text)
⋮----
starts_lower = current.text.lstrip()[:1].islower()
⋮----
starts_new = (
anaphoric = tokens[0] in _ANAPHORIC_STARTS
⋮----
continuation = (
⋮----
continuation = starts_lower or starts_new
⋮----
continuation = starts_lower
⋮----
continuation = starts_lower or anaphoric
⋮----
dropped_tokens = {
ordinal_dropped = bool(
anaphoric_start = (
note = (
⋮----
_RHETORICAL_PREFIX_TOKENS = frozenset(
⋮----
"""True for parallel rhetorical lists sharing a functional prefix."""
prefix_len = 0
⋮----
# Enumeration/anaphora with a repeated marker phrase (e.g.
# "nao tem MP4, nao tem arquivo de audio" or "outra guarda
# xicara, outra guarda cha"): complements are disjoint lists,
# never a retake -- even when the marker tokens are contentful.
def _enum_content(tokens: Sequence[str]) -> set[str]
⋮----
enum_left = _enum_content(left_tokens[prefix_len:])
enum_right = _enum_content(right_tokens[prefix_len:])
_enum_markers = {"nao", "nunca", "sem", "outra", "outro", "nenhum", "nem"}
⋮----
prefix = left_tokens[:prefix_len]
⋮----
# Tolerate one shared auxiliary verb right after the valid
# prefix (e.g. "voce nao vai conseguir ..."), as long as the
# main complements still diverge.
valid_len = 0
⋮----
# Keep prefix_len for content slicing: the tolerated shared
# auxiliary verb belongs to the prefix, not both contents.
left_content = set(
right_content = set(
⋮----
token_owners: list[int] = []
⋮----
offsets: list[tuple[int, list[str]]] = []
cursor = 0
⋮----
tokens = _clip_text_tokens(part)
⋮----
all_tokens = _clip_text_tokens(clip.text)
split_matches: list[tuple[int, int, int, int]] = []
⋮----
left_tokens = offsets[index][1]
right_tokens = offsets[index + 1][1]
⋮----
span = _find_internal_restart_span(left_tokens, right_tokens)
⋮----
repeat_start = offsets[index][0] + position
right_start = offsets[index + 1][0]
⋮----
tail_repeat_start = repeat_start
tail_right_start = right_start
tail_candidate = False
⋮----
known_content = _clip_content_tokens(
right_content = _clip_content_tokens(
no_new_content = all(
pair_indices = {item[0] for item in split_matches}
last_pair_index = len(offsets) - 2
chained_tail = False
⋮----
run_start = last_pair_index
⋮----
chained_tail = True
chain_entry = next(
tail_repeat_start = chain_entry[1]
tail_right_start = chain_entry[2]
tail_candidate = no_new_content or chained_tail
⋮----
start_word = token_owners[tail_repeat_start]
⋮----
start_original = clip.words[start_word].index
⋮----
expected_end = clip.words[start_word].text
⋮----
snippet_left = " ".join(
snippet_right = " ".join(
⋮----
candidates: list[tuple[int, int]] = [
⋮----
span = asr._find_unpunctuated_repeat_span(all_tokens)
⋮----
span_len = span_end - span_start
is_enumeration = _is_rhetorical_parallelism(
⋮----
start_word = token_owners[aborted_start_token]
end_word = token_owners[aborted_end_token]
⋮----
expected_start = clip.words[start_word].text
expected_end = clip.words[end_word].text
⋮----
end_original = clip.words[end_word].index
⋮----
snippet_right = " ".join(all_tokens[aborted_end_token:])
⋮----
upper = len(clip.words) if allow_end else len(clip.words) - 1
⋮----
"""True when the trim point sits mid-phrase, not on a dangling tail.

    A dependent preposition in the last two words is a legitimate
    trailing trim (aborted takes, boundary echoes); one followed by
    two or more words is mid-phrase and trimming before it would
    truncate the sentence.
    """
⋮----
words = original.words
position = next(
⋮----
words = clip.words
position = resolved_index
⋮----
"""Positional index of a resolved trim index in its clip."""
value = int(resolved[0])
⋮----
"""Sync/drop suggested trim fields against original word indices.

    When ``original_clips_by_id`` is given (working clips already
    trimmed), indices are resolved by ``word.index`` on the original
    clip and ``expected_*_word`` is synced from that original word, so
    applying the suggestion on the untrimmed clip cannot mismatch.
    Without originals, legacy positional validation on the working
    clip applies. Invalid fields are removed; non-trim keys such as
    ``drop_clip_ids`` are kept.
    """
⋮----
validated: dict[str, object] = dict(action)
has_trim = any(
⋮----
raw_clip_id = validated.get("clip_id")
clip_id = (
clip = clips_by_id.get(clip_id) if clip_id is not None else None
⋮----
original = (
use_original = original is not None
⋮----
def resolve_trim(value: object) -> tuple[int, str] | None
⋮----
word = _word_by_original_index(original, value)
⋮----
positional = _valid_word_index(value, clip)
⋮----
resolved = resolve_trim(
⋮----
_pos = _positional_index(
_limit = (
⋮----
# Trimming before the first word keeps nothing: drop the clip.
⋮----
drops = validated.get("drop_clip_ids")
drop_list = list(drops) if isinstance(drops, list) else []
⋮----
# Cutting right before a dependent preposition mid-phrase
# would leave a truncated phrase ("Você teria coragem");
# drop the trim. Trailing-preposition tails (aborted
# takes, boundary echoes) are legitimate trims and stay.
⋮----
raw_ranges = validated.get("excise_ranges")
⋮----
ranges: list[dict[str, object]] = []
⋮----
raw_start = raw_range.get("start_word_index")
raw_end = raw_range.get("end_before_word_index")
⋮----
start_word = _word_by_original_index(
end_word = _word_by_original_index(original, raw_end)
⋮----
expected_end = (
cleaned = dict(raw_range)
⋮----
range_start = _valid_word_index(raw_start, clip)
range_end = _valid_word_index(
⋮----
end_check = (
⋮----
int(item["start_word_index"]),  # type: ignore[arg-type]
int(item["end_before_word_index"]),  # type: ignore[arg-type]
⋮----
non_overlapping: list[dict[str, object]] = []
last_end = -1
⋮----
range_start = int(cleaned["start_word_index"])  # type: ignore[arg-type]
⋮----
last_end = int(cleaned["end_before_word_index"])  # type: ignore[arg-type]
⋮----
still_has_trim = any(
⋮----
"""Flag trim suggestions that would drop unique content words.

    If the words a trim would remove contain >= 2 content tokens
    absent from the neighboring kept clips, mark the action with
    ``may_trigger_destructive_drop`` (and, for start trims, the
    safer ``trim_previous_clip_end`` alternative) up front.
    """
⋮----
clip_id = action.get("clip_id")
⋮----
clip = clips_by_id.get(clip_id)
⋮----
start_index = action.get("trim_start_at_word_index")
end_index = action.get("trim_end_before_word_index")
⋮----
kept_for_sim = list(ordered_clips)
⋮----
kept_for_sim = sorted(
source_by_id = dict(clips_by_id)
⋮----
trial_trim: ClipTrim | None
⋮----
trial_trim = ClipTrim(
⋮----
trial_trim = None
inversion_warnings = (
⋮----
prev_token_index = -1
⋮----
prev_token_index = len(previous_tokens) - 1
⋮----
prev_word_index = _word_index_for_token_index(
prev_word = (
⋮----
stripped = {
⋮----
removed = [
is_start_trim = True
⋮----
is_start_trim = False
⋮----
removed_tokens = {
⋮----
neighbor_tokens: set[str] = set()
⋮----
action = dict(action)
⋮----
dropped_ids = {
⋮----
warnings: list[ReviewFlag] = []
⋮----
left = kept[left_index]
⋮----
score = SequenceMatcher(
snippet = f"{left.text} | {right.text}"
⋮----
clips_by_id = {clip.clip_id: clip for clip in clips}
unique: list[ResidualRepetition] = []
seen: set[tuple[str, tuple[int, ...]]] = set()
suggested_drops: set[int] = set()
⋮----
validated_action = _validate_suggested_action(
validated_action = _annotate_destructive_trim(
⋮----
residual = residual.model_copy(
_action = validated_action or {}
_drops = {
_trim_clip = _action.get("clip_id")
⋮----
# Coherent resolution: keep the residual, but its
# action becomes the already-suggested drop.
validated_action = {
⋮----
_action = validated_action
_drops = {_trim_clip}
⋮----
# Prefer the drop (earlier/smaller take): convert any
# trim already kept for a dropped clip into the drop.
converted: list[ResidualRepetition] = []
⋮----
_item_action = item.suggested_action or {}
_item_clip = _item_action.get("clip_id")
⋮----
item = item.model_copy(
⋮----
unique = converted
⋮----
key = (residual.kind, tuple(residual.sentence_ids))
⋮----
flags: list[ReviewFlag] = []
⋮----
strong_terminal = bool(
raw_left = re.findall(r"[^\W_]+", left.text.casefold())
raw_right = re.findall(r"[^\W_]+", right.text.casefold())
edge_match: int | None = None
exact_edge_match = False
⋮----
left_edge = raw_left[-1]
⋮----
edge_match = 0
exact_edge_match = True
⋮----
edge_match = 1
⋮----
left_edge_raw = ""
left_parts_raw = left.text.split()
⋮----
left_edge_raw = left_parts_raw[-1].casefold()
edge_match = _phonetic_stumble(
⋮----
# A lone trailing "um" repeated at the next clip start is
# ordinary article flow, not a stutter echo. (Other
# 1-word echoes — "o", "de um", terminal cases — keep
# blocking as established by the legacy guards.)
⋮----
right_first = (
discourse_tag = (
⋮----
target_index = 2 if discourse_tag else 1
⋮----
target = right.words[target_index]
⋮----
right_action = (
⋮----
right_action = _ensure_trim_force(
⋮----
action = (
⋮----
target = right
target_tokens = list(right_tokens)
bridge: AtomicClip | None = None
⋮----
bridge = right
target = kept[index + 2]
target_tokens = [
ids = {left.clip_id, target.clip_id}
⋮----
stripped_left = left.text.strip()
terminal = bool(re.search(r"[.!?]\s*$", stripped_left))
ellipsis = stripped_left.endswith(("...", "…"))
right_offsets = (
⋮----
start = 0
⋮----
candidate_tokens = target_tokens[right_offset:]
⋮----
prefix_match = _content_prefix_match(
⋮----
matched = left_tokens[start : start + length]
has_content = any(_is_content_token(token) for token in matched)
exact_edge_echo = (
short_left = len(left_tokens) <= 2
isolated = _ends_with_isolated_token(left.text)
trailing_particle = (
single_punctuation = (
⋮----
word_index = _word_index_for_token_index(left, start)
````

## File: vf-cut/src/vf_cut/verify.py
````python
"""Read-only verification of the edited audio and heard script."""
⋮----
detect_cuda_available = asr.detect_cuda_available
⋮----
VERIFY_SAMPLE_RATE = 16000
SCALE_48K = SAMPLE_RATE // VERIFY_SAMPLE_RATE
_GENERIC_VERIFY_WORDS = frozenset(
VERIFY_BATCH_SEC = 25.0
DEAD_SILENCE_MIN_SEC = 0.45
DEAD_RMS_MARGIN_DB = 4.5
DEAD_HF_MARGIN_DB = 9.0
VERIFY_FADE_SEC = 0.005
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_LEADING_ARTICLES = frozenset({"o", "a", "os", "as", "um", "uma"})
⋮----
def _accent_token(text: str) -> str
⋮----
tokens = _WORD_RE.findall(text.casefold())
⋮----
def _rms_db_10ms(audio: np.ndarray) -> np.ndarray
⋮----
frame = 160
⋮----
usable = (audio.size // frame) * frame
frames = audio[:usable].astype(np.float64).reshape(-1, frame)
rms = np.sqrt(np.mean(frames * frames, axis=1))
⋮----
def compute_plan_signature(plan: CutPlan) -> str
⋮----
"""Return a deterministic signature for plan changes that affect verify."""
payload = {
encoded = json.dumps(
⋮----
dropped = set(plan.dropped_clip_ids)
⋮----
max_samples = max(1, int(round(max_sec * VERIFY_SAMPLE_RATE)))
groups: list[tuple[int, int]] = []
current_start: int | None = None
current_end = 0
⋮----
start = int(item["edit_start_sample"])
end = int(item["edit_end_sample"])
⋮----
current_start = start
current_end = end
⋮----
chunks: list[tuple[int, int]] = []
rms: np.ndarray | None = None
⋮----
cursor = start
⋮----
window_start_sec = (
window_end_sec = min(
⋮----
rms = _rms_db_10ms(audio)
valley = find_valley_midpoint(
split = int(round(valley.split_sec * VERIFY_SAMPLE_RATE))
split = max(cursor + 1, min(split, end - 1))
⋮----
cursor = split
⋮----
audio = np.asarray(audio_16k, dtype=np.float32)
parts: list[np.ndarray] = []
mapping: list[dict[str, object]] = []
edit_cursor = 0
fade = max(1, int(round(VERIFY_FADE_SEC * VERIFY_SAMPLE_RATE)))
⋮----
start = min(
end = min(
⋮----
chunk = audio[start:end].copy()
local_fade = min(fade, chunk.size // 2)
⋮----
ramp = np.linspace(0.0, 1.0, local_fade, dtype=np.float32)
⋮----
edit_start = edit_cursor
⋮----
sample = int(round(edit_sec * VERIFY_SAMPLE_RATE))
⋮----
return list(item["clip_ids"])  # type: ignore[arg-type]
⋮----
hf = np.asarray(compute_hf_rms_db_10ms(audio), dtype=np.float64)
size = min(rms.size, hf.size)
⋮----
rms = rms[:size]
hf = hf[:size]
rms_floor = (
hf_floor = (
silent = (rms <= rms_floor + DEAD_RMS_MARGIN_DB) & (
runs: list[tuple[int, int]] = []
start: int | None = None
⋮----
start = index
⋮----
start = None
⋮----
dead: list[dict[str, object]] = []
⋮----
duration = (end - start) * 0.01
⋮----
edit_sec = start * 0.01
⋮----
VERIFY_INCREMENTAL_MARGIN_SEC = 3.0
_VERIFY_CHUNKS_CACHE_VERSION = "5.0"
_VERIFY_CHUNKS_CACHE_NAME = "verify_chunks_cache.json"
⋮----
payload = json.dumps(
⋮----
def _chunk_audio_sha(chunk_audio: np.ndarray) -> str
⋮----
"""Dirty edited windows from *source* changes, in current coordinates.

    Fingerprints are ``(edit_start, edit_end, source_in, source_out)``
    sample tuples. A chunk must be re-transcribed when its segment is
    new/changed, when a *junction* (``source_out`` of one segment to
    ``source_in`` of the next) is new -- e.g. a middle clip dropped
    together with an earlier trim, even though the edited shift alone
    would misalign windows computed in previous coordinates -- or when
    the first/last source boundary moved. Every returned window is
    expressed in the *current* edited timeline (``curr_fingerprints``)
    with the ±3 s margin, merged when overlapping.
    """
margin = VERIFY_INCREMENTAL_MARGIN_SEC
rate = VERIFY_SAMPLE_RATE
⋮----
def _edit_window(start_sample: int, end_sample: int) -> tuple[float, float]
⋮----
prev_segments = {
prev_junctions = {
windows: list[tuple[float, float]] = []
⋮----
junction = (
⋮----
junction_sample = curr_fingerprints[index][1]
⋮----
last_end = curr_fingerprints[-1][1] / rate
⋮----
merged: list[tuple[float, float]] = []
⋮----
def _load_verify_chunks_cache(work: Path) -> dict[str, Any]
⋮----
payload = json.loads(
⋮----
raw_words = entry.get("words")
⋮----
words: list[dict[str, object]] = []
⋮----
rel_start = float(raw["rel_start_sec"])
rel_end = float(raw["rel_end_sec"])
⋮----
text = str(entry.get("text") or "")
⋮----
requested_device = (
compute_type = "float16" if requested_device == "cuda" else "int8"
chunks = _build_verify_chunks(audio, mapping)
⋮----
curr_fingerprints = _segment_fingerprints(mapping)
cache_valid = False
cached_chunks: dict[str, Any] = {}
entries: dict[str, Any] = {}
⋮----
work_path = Path(work_dir) if work_dir is not None else None
asr_key = _verify_asr_key(
⋮----
raw_cache = _load_verify_chunks_cache(work_path)
⋮----
cache_valid = True
raw_chunks = raw_cache.get("chunks")
⋮----
cached_chunks = raw_chunks
entries = dict(raw_chunks)
⋮----
prev_fingerprints: list[tuple[int, int, int, int]] = []
⋮----
tuple(int(v) for v in item)  # type: ignore[arg-type]
⋮----
prev_fingerprints = []
⋮----
windows = _changed_edit_windows(
⋮----
per_chunk: list[tuple[list[dict[str, object]], list[str]] | None] = [
dirty: list[int] = []
shas = [
⋮----
chunk_start_sec = chunk_start / VERIFY_SAMPLE_RATE
chunk_end_sec = chunk_end / VERIFY_SAMPLE_RATE
in_changed_window = any(
cached = (
⋮----
transcribed: dict[
⋮----
def attempt(device: str, selected_compute: str)
⋮----
model = asr._build_clip_model(
results: dict[
⋮----
chunk = audio[chunk_start:chunk_end]
kwargs: dict[str, object] = {
⋮----
chunk_offset = chunk_start / VERIFY_SAMPLE_RATE
heard: list[dict[str, object]] = []
texts: list[str] = []
rel_words: list[dict[str, object]] = []
⋮----
text = str(getattr(segment, "text", "")).strip()
⋮----
raw_words = list(getattr(segment, "words", None) or [])
⋮----
word = str(getattr(raw, "word", "")).strip()
⋮----
start = float(
end = float(
⋮----
tokens = _WORD_RE.findall(text)
⋮----
transcribed = asr._run_with_cpu_fallback(
⋮----
heard_all: list[dict[str, object]] = []
texts_all: list[str] = []
⋮----
result = per_chunk[index]
⋮----
result = transcribed[index]
⋮----
clip_ids = _clip_ids_at(mapping, edit_sec)
⋮----
window = tokens[max(0, index - 5) : index + length + 5]
⋮----
_NON_CONTENT_VERIFY_WORDS = frozenset(
_AUTOCORRECTION_MAX_WORD_DISTANCE = 6
⋮----
def _is_content_word(token: str) -> bool
⋮----
normalized = asr._normalize_tokens(token)
key = normalized[0] if normalized else token
⋮----
def _is_fuzzy_content(token: str) -> bool
⋮----
def _tokens_match(left: str, right: str) -> bool
⋮----
edit_start_raw = item.get("edit_start_sample")
edit_end_raw = item.get("edit_end_sample")
source_start_raw = item.get("source_start_sample")
⋮----
edit_start = int(edit_start_raw)
edit_end = int(edit_end_raw)
⋮----
source_start = int(source_start_raw)
⋮----
located = _edit_sec_to_source(mapping, edit_sec)
⋮----
first = _edit_sec_to_source(mapping, first_sec)
second = _edit_sec_to_source(mapping, second_sec)
⋮----
suggestion = _discard_range_suggestion(
⋮----
first_content = [
second_content = [
⋮----
after_first = tokens[first_end : first_end + 2]
after_second = tokens[second_end : second_end + 2]
⋮----
numbered: dict[int, str] = {}
⋮----
clip = clips_by_id.get(clip_id)
⋮----
def _clean(raw: str) -> str
⋮----
"""True for a lone repeated token right after strong punctuation.

    ``"Acabou. Acabou a reunião"`` heard across a stitch/ASR chunk
    boundary is a false positive: the previous word ends with ``.!?``
    and only that single token repeats (neighbours on both sides
    differ), so no content phrase is actually repeated.
    """
⋮----
previous_raw = str(heard[index - 1].get("word", "")).rstrip()
⋮----
token = tokens[index]
⋮----
repetitions: list[dict[str, object]] = []
clips_by_id = {clip.clip_id: clip for clip in clips}
tokens = [
⋮----
raw_prev = str(heard[index - 1].get("word", ""))
raw_curr = str(heard[index].get("word", ""))
⋮----
previous_sec = float(
edit_sec = float(heard[index].get("start_sec", 0.0) or 0.0)
phrase = (
⋮----
boundary_action = _boundary_heard_tail_action(
item: dict[str, object] = {
⋮----
content_positions: list[
⋮----
end = index + length
⋮----
gram = tuple(tokens[index:end])
⋮----
content_count = sum(
⋮----
content = [
⋮----
edit_sec = float(
phrase = " ".join(
⋮----
seen: set[tuple[tuple[str, ...], int]] = set()
⋮----
key = (gram, int(round(right_sec * 10)))
⋮----
clip_ids = _clip_ids_at(mapping, right_sec)
⋮----
item = {
⋮----
starts = [
⋮----
second_pair = False
⋮----
second_pair = True
⋮----
second_start_sec = starts[second]
clip_ids = _clip_ids_at(mapping, second_start_sec)
⋮----
"""Slice clip words; both bounds must be in 48 kHz samples."""
⋮----
matched = 0
cursor = 0
⋮----
trim_action = _boundary_prev_tail_trim_action(
⋮----
"""Trim suggestion for a repeated tail on a long previous clip.

    A previous clip with at least 5 words is trimmed before the
    repeated tail instead of dropping the whole clip. Returns an
    empty dict when the clip is short or the tail cannot be located.
    """
words = list(getattr(left_clip, "words", None) or [])
⋮----
normalized_words = [
phrase = [
⋮----
cut_index: int | None = None
⋮----
cut_index = len(words) - len(phrase)
⋮----
max_len = min(len(words) - 1, len(phrase))
⋮----
cut_index = len(words) - length
⋮----
cut_index = start
⋮----
last_token = phrase[-1]
⋮----
cut_word = words[cut_index]
⋮----
first_ids = _clip_ids_at_half_open(mapping, first_sec)
second_ids = _clip_ids_at_half_open(mapping, second_sec)
⋮----
left_id = first_ids[-1]
⋮----
left_clip = clips_by_id.get(left_id)
⋮----
by_id = {clip.clip_id: clip for clip in clips}
items: list[dict[str, object]] = []
⋮----
left_entry = mapping[index - 1]
right_entry = mapping[index]
left_ids = list(left_entry["clip_ids"])  # type: ignore[arg-type]
right_ids = list(right_entry["clip_ids"])  # type: ignore[arg-type]
⋮----
left_text = " ".join(
right_text = " ".join(
left_tokens = asr._normalize_tokens(left_text)
right_tokens = asr._normalize_tokens(right_text)
⋮----
pair_ids = sorted({left_ids[-1], right_ids[0]})
edit_sec = (
numbered = _numbered_words_for_ids(pair_ids, by_id)
action = {"drop_clip_ids": [left_ids[-1]]}
left_clip = by_id.get(left_ids[-1])
⋮----
left_content = [
⋮----
right_head = right_tokens[: len(left_tokens) + 3]
matched = _ordered_token_match_count(
ratio = matched / len(left_tokens)
⋮----
right_content = [
_overlap_matched = _ordered_token_match_count(
⋮----
phrase = " ".join(right_text.split()[:24])
⋮----
matched_subsequence = False
⋮----
matched_subsequence = True
⋮----
phrase = " ".join(right_text.split()[:2])
⋮----
best = 0
⋮----
best = length
⋮----
left_slice = left_tokens[-length:]
⋮----
phrase = " ".join(right_text.split()[:best])
⋮----
lines: list[str] = []
⋮----
left_tail = " ".join(left_text.split()[-6:]) or "[sem texto]"
right_head = " ".join(right_text.split()[:6]) or "[sem texto]"
⋮----
left_label = (
right_label = (
⋮----
def _continuous_script(texts: Sequence[str]) -> str
⋮----
joined = " ".join(text.strip() for text in texts if text.strip())
⋮----
sentences = re.split(r"(?<=[.!?])\s+", joined)
paragraphs: list[str] = []
⋮----
"""Refine discard suggestions via a local word-level probe.

    When a heard repetition's phrase is absent from the clip's own
    words (restart inaudible to the main ASR pass), re-transcribe
    the source window around the edit point with word timestamps
    and pin ``discard_range_suggestion`` to the exact word edges.
    Any failure (no match, unsupported factory, empty audio)
    leaves the original suggestion untouched.
    """
⋮----
model: Any = None
probe_failed = False
⋮----
clip_ids_raw = item.get("clip_ids")
clip_ids = (
⋮----
phrase_raw = str(item.get("words") or item.get("snippet") or "")
phrase_tokens = [
⋮----
clip_tokens = [
span = len(_phrase_tokens)
⋮----
edit_sec = float(item.get("edit_sec") or 0.0)
⋮----
source_sec = located[0]
window_start_sec = max(0.0, source_sec - 4.0)
window_end_sec = source_sec + 4.0
start_sample = int(round(window_start_sec * VERIFY_SAMPLE_RATE))
end_sample = min(
⋮----
device = (
⋮----
window_audio = audio[start_sample:end_sample]
⋮----
probe_words: list[tuple[str, float, float]] = []
⋮----
text = str(
⋮----
except Exception:  # noqa: BLE001 - probe is best-effort refinement
probe_failed = True
⋮----
probe_tokens = [
span = len(phrase_tokens)
match_at = next(
⋮----
first_word = probe_words[match_at]
last_word = probe_words[match_at + span - 1]
⋮----
"""Audit the edited audio without mutating the cut plan."""
started = time.perf_counter()
work = Path(work_dir)
⋮----
kept_clips = _kept_clips(clips, plan)
⋮----
dead = _dead_silences(
incremental_stats: dict[str, int] = {}
⋮----
repetitions = _heard_repetitions(heard, mapping, kept_clips)
existing_pairs: set[tuple[int, ...]] = set()
⋮----
clip_ids = item.get("clip_ids")
⋮----
pair = (
⋮----
confirmed_ids = set(plan.confirm_verify_clip_ids)
⋮----
ids = (
autocorrection_pending = bool(
⋮----
elapsed = time.perf_counter() - started
⋮----
report_path = work / "verify_report.json"
script_path = work / "verify_script.md"
summary = VerifySummary(
⋮----
lines = [
⋮----
line = (
suggestion = item.get("discard_range_suggestion")
⋮----
junction_lines = _junction_lines(kept_clips, mapping)
````

## File: vf-captions/src/vf_captions/ass_writer.py
````python
"""Kdenlive 26.08.2-native ASS writer and SRT sidecar."""
⋮----
HighlightMode = Literal["active_word", "karaoke_fill"]
⋮----
def escape_ass_text(text: str) -> str
⋮----
"""Escape ASS control characters and literal line breaks."""
escaped = (
⋮----
def format_ass_time(seconds: float) -> str
⋮----
total_cs = int(round(max(0.0, seconds) * 100.0))
⋮----
def format_srt_time(seconds: float) -> str
⋮----
total_ms = int(round(max(0.0, seconds) * 1000.0))
⋮----
text = word.text.upper() if chunk.preset.uppercase else word.text
⋮----
groups: dict[int, list[CaptionWordTiming]] = {}
⋮----
"""Snap event edges to whole centiseconds, strictly monotonic.

    Guarantees ``start_cs >= prev_end_cs`` and
    ``end_cs >= start_cs + 1`` for every consecutive pair, so no
    zero-length or overlapping Dialogue survives float rounding.
    """
quantized: list[tuple[float, float, str, str]] = []
prev_end_cs = 0
⋮----
start_cs = max(int(round(start * 100)), prev_end_cs)
end_cs = max(int(round(end * 100)), start_cs + 1)
⋮----
prev_end_cs = end_cs
⋮----
"""Extend previous chunk tails across small gaps (zero blink)."""
⋮----
gap = events_cs[next_first][0] - events_cs[prev_last][1]
⋮----
"""Word events with exact centisecond contiguity inside chunks.

    ``end_cs[i] == start_cs[i+1]`` for every intra-chunk pair, and
    ``\fad`` is emitted only on the first event of an isolated
    block (silence > bridge gap before it) — never on continuous
    transitions, which pulse opacity and made captions blink.
    """
bridge_gap_cs = max(0, int(round(float(bridge_gap_sec) * 100)))
events_cs: list[list] = []
ranges: list[tuple[int, int]] = []
last_end_cs = 0
prev_chunk_end_cs = 0
⋮----
lines = _line_groups(chunk)
starts_cs: list[int] = []
⋮----
raw_start = (
cs = max(int(round(raw_start * 100)), last_end_cs)
⋮----
cs = max(cs, starts_cs[-1] + 1)
⋮----
gap_before = (
isolated = gap_before is None or gap_before > bridge_gap_cs
first_event = len(events_cs)
⋮----
start_cs = starts_cs[index]
⋮----
end_cs = starts_cs[index + 1]
⋮----
raw_end = min(
end_cs = max(
rendered_lines: list[str] = []
⋮----
parts: list[str] = []
⋮----
text = _rendered_word(word, chunk)
⋮----
color = chunk.preset.active_ass_color
scale = chunk.preset.active_scale_pct
⋮----
pop = min(scale + 2, 108)
⋮----
color = chunk.preset.primary_ass_color
⋮----
event_text = "\\N".join(rendered_lines)
⋮----
event_text = "{\\fad(50,30)}" + event_text
⋮----
event_text = "{\\an8}" + event_text
⋮----
last_end_cs = end_cs
⋮----
prev_chunk_end_cs = events_cs[-1][1]
⋮----
events = [
⋮----
lines: list[str] = []
⋮----
centis = max(
⋮----
event_text = "\\N".join(lines)
start_cs = max(
⋮----
raw_end = max(
end_cs = max(int(round(raw_end * 100)), start_cs + 1)
index = len(events_cs)
⋮----
prev_chunk_end_cs = end_cs
⋮----
preset = chunk.preset
⋮----
primary = preset.active_ass_color
secondary = preset.primary_ass_color
⋮----
primary = preset.primary_ass_color
⋮----
bold = "-1" if preset.bold else "0"
font_name = resolve_installed_font(preset)
⋮----
events = _karaoke_events(
⋮----
events = _active_word_events(
⋮----
presets: list[CaptionChunk] = []
seen: set[str] = set()
⋮----
canvas = chunks[0].preset
style_lines = [
# Kdenlive 26.08.2 SubtitleModel requires a native ``Default``
# style; clone the first preset when none is named Default.
⋮----
styles = "\n".join(style_lines)
default_styles = ",".join(chunk.preset.name for chunk in presets)
dialogues = "\n".join(
⋮----
def render_srt(chunks: Sequence[CaptionChunk]) -> str
⋮----
blocks: list[str] = []
⋮----
lines = [
⋮----
def _atomic_write(path: Path, text: str) -> None
⋮----
ass_text = render_ass(chunks, highlight_mode, animate=animate)
srt_text = render_srt(chunks)
⋮----
def validate_ass_file(path: Path) -> bool
⋮----
text = Path(path).read_text(encoding="utf-8-sig")
⋮----
required = (
````

## File: vf-captions/src/vf_captions/cli.py
````python
"""Command line interface for vf-captions."""
⋮----
from .mcp_server import (  # noqa: E402
⋮----
from .pipeline import replay_captions_project  # noqa: E402
⋮----
def _parse_range(raw: str) -> dict[str, Any]
⋮----
parts = raw.split(":")
⋮----
payload: dict[str, Any] = {
⋮----
def _print(payload: dict[str, Any]) -> int
⋮----
def _parse_text_corrections(raw: str) -> dict[str, str]
⋮----
text = raw
⋮----
text = Path(raw[1:]).read_text(encoding="utf-8-sig")
payload = json.loads(text)
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-captions")
subparsers = parser.add_subparsers(dest="command", required=True)
⋮----
presets_parser = subparsers.add_parser("presets")
⋮----
suggest_parser = subparsers.add_parser("suggest-smart")
⋮----
generate_parser = subparsers.add_parser("generate")
⋮----
replay_parser = subparsers.add_parser("replay")
⋮----
render_parser = subparsers.add_parser("render")
⋮----
args = parser.parse_args(argv)
⋮----
ranges = [
⋮----
glossary = [
⋮----
text_corrections = (
⋮----
replayed = replay_captions_project(Path(args.job_state))
````

## File: vf-captions/src/vf_captions/models.py
````python
"""Pydantic contracts for selective caption generation."""
⋮----
CaptionMode = Literal["full", "first_30s", "smart", "ranges"]
⋮----
class SmartCaptionMoment(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
start_sec: float = Field(ge=0.0)
end_sec: float = Field(gt=0.0)
score: float
is_hook: bool = False
preset: str = ""
text: str = ""
signals: list[str] = Field(default_factory=list)
caption_size: CaptionSize | None = None
caption_position: CaptionPosition | None = None
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> SmartCaptionMoment
⋮----
class CaptionRange(BaseModel)
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> CaptionRange
⋮----
class CaptionWordTiming(BaseModel)
⋮----
text: str = Field(
⋮----
end_sec: float = Field(ge=0.0)
line_index: int = Field(default=0, ge=0)
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> CaptionWordTiming
⋮----
class CaptionChunk(BaseModel)
⋮----
words: list[CaptionWordTiming] = Field(min_length=1)
⋮----
preset: CaptionStylePreset
avoid_bottom_overlap: bool = False
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> CaptionChunk
⋮----
class CaptionPlan(BaseModel)
⋮----
schema_version: Literal[1] = 1
source_video: str = ""
width: int = Field(gt=0)
height: int = Field(gt=0)
fps_num: int = Field(default=30, gt=0)
fps_den: int = Field(default=1, gt=0)
preset: str = "auto"
caption_size: CaptionSize = "media"
caption_position: CaptionPosition = "bottom"
sizes_used: list[str] = Field(default_factory=list)
caption_mode: CaptionMode = "full"
highlight_mode: Literal["active_word", "karaoke_fill"] = "active_word"
tail_linger_sec: float = Field(default=0.22, ge=0.0)
timing_offset_ms: int = 0
selected_moments: list[SmartCaptionMoment] = Field(
range_presets: list[dict[str, Any]] = Field(default_factory=list)
reused_cut_alignments: int = Field(default=0, ge=0)
reused_cut_alignments_unit: str = "sentences"
reused_cut_words_count: int = Field(default=0, ge=0)
selection_diff: list[dict[str, Any]] = Field(default_factory=list)
collision_shifts: int = Field(default=0, ge=0)
clamped_chunks_count: int = Field(default=0, ge=0)
chunks: list[CaptionChunk] = Field(default_factory=list)
dialogue_count: int = Field(default=0, ge=0)
⋮----
class CaptionGenerateResult(BaseModel)
⋮----
kdenlive_path: str = ""
ass_path: str = ""
srt_path: str = ""
manifest_path: str = ""
job_state_path: str = ""
caption_plan_path: str = ""
preset_used: str = ""
chunk_count: int = Field(default=0, ge=0)
⋮----
transcript_origin: str = ""
alignment_applied: bool = False
aligned_sentences: int = Field(default=0, ge=0)
⋮----
reuse_reason: str = ""
effective_tail_linger_sec: float = Field(default=0.0, ge=0.0)
tail_linger_note: str = ""
warnings: list[str] = Field(default_factory=list)
⋮----
alignment_reason: str = ""
````

## File: vf-core/src/vf_core/qa_sheet.py
````python
"""Visual QA contact sheets rendered from real Kdenlive frames."""
⋮----
"""Single XML parse returning (root, fps_num, fps_den, total_frames)."""
⋮----
root = ET.parse(project).getroot()
⋮----
profile = root.find("profile")
⋮----
fps_num = int(profile.get("frame_rate_num", "25"))
fps_den = int(profile.get("frame_rate_den", "1"))
⋮----
report = validate_kdenlive_file(project, parsed_root=root)
total_frames = int(report.get("total_frames") or 0)
⋮----
total_frames = 0
⋮----
count = min(count, total_frames)
⋮----
indices = {
⋮----
def _melt_env(melt: Path) -> dict[str, str]
⋮----
environment = os.environ.copy()
⋮----
command = [
⋮----
mkv_path = Path(raw) / "project.mkv"
⋮----
timestamp = frame / fps if fps > 0 else 0.0
ffmpeg = find_ffmpeg()
⋮----
"""Adaptive budget: ``timeout_sec <= 0`` scales with work size."""
count = max(1, int(frame_count))
⋮----
budget = float(timeout_sec)
⋮----
budget = max(120.0, 20.0 * count + max(0.0, total_sec) * 0.05)
⋮----
payload = json.loads(
⋮----
path = Path(raw).expanduser()
⋮----
candidates = [Path(base) / path for base in bases]
⋮----
def _format_cell_timestamp(timestamp_sec: float) -> str
⋮----
total = max(0.0, float(timestamp_sec))
minutes = int(total // 60)
seconds = total % 60
⋮----
def _ass_time_to_sec(value: str) -> float | None
⋮----
parts = value.strip().split(":")
⋮----
hours = int(parts[0])
minutes = int(parts[1])
seconds = float(parts[2])
⋮----
"""First ``Dialogue`` window per ASS style in ``ass_path``."""
⋮----
lines = ass_path.read_text(
⋮----
windows: dict[str, tuple[float, float]] = {}
⋮----
parts = line[len("Dialogue:"):].split(",", 3)
⋮----
style = parts[3].split(",", 1)[0].strip() or "Default"
start = _ass_time_to_sec(parts[1])
end = _ass_time_to_sec(parts[2])
⋮----
"""Sample frames at real broll/motion/camera_fx asset windows.

    Motion assets are guaranteed: every approved motion item is
    sampled once at ``start + min(1.8, max(0.3, span * 0.45))``
    (middle of its static readable state) before any other
    samples are distributed, up to a 24-frame cap. Caption styles
    present in the active ``.ass`` each get one sample (up to 6)
    right after motion, without dropping mandatory motion frames.
    """
⋮----
job_path = Path(job_state_path).expanduser().resolve()
⋮----
job = json.loads(job_path.read_text(encoding="utf-8-sig"))
raw_manifests = job.get("manifests") if isinstance(job, dict) else None
⋮----
project_root = resolve_project_root(job_path)
total_sec = total_frames / fps if fps > 0 and total_frames > 0 else 0.0
⋮----
def _to_frame(ts: float) -> int
⋮----
clamped = max(0.0, ts)
⋮----
clamped = min(clamped, total_sec)
frame = int(round(clamped * fps)) if fps > 0 else 0
⋮----
frame = max(0, min(frame, total_frames - 1))
⋮----
motion_by_frame: dict[int, str] = {}
other_by_frame: dict[int, str] = {}
ass_candidates: list[Path] = []
⋮----
span = end - start
inset = min(0.3, span * 0.1)
⋮----
manifest_path = _resolve_under(
⋮----
assets = payload.get("assets")
⋮----
kind = str(asset.get("kind") or "")
⋮----
raw_asset_path = str(asset.get("path") or "")
⋮----
candidate = _resolve_under(
⋮----
start = float(asset.get("start_sec", 0.0))
end = float(asset.get("end_sec", 0.0))
⋮----
asset_id = str(asset.get("asset_id") or "asset")
⋮----
stable_ts = start + min(
sample_stamps = [stable_ts]
⋮----
sample_stamps = [
⋮----
ts = min(max(ts, start), end)
⋮----
meta = payload.get("meta")
camera_fx = meta.get("v1_camera_fx") if isinstance(meta, dict) else None
⋮----
start = float(item.get("start_sec", 0.0))
end = float(item.get("end_sec", 0.0))
⋮----
effect = str(item.get("effect") or "camera_fx")
⋮----
caption_samples: list[tuple[int, str]] = []
ass_path = next(
⋮----
raw_kdenlive = str(job.get("kdenlive_path") or "")
⋮----
kdenlive_candidate = _resolve_under(
ass_fallbacks = [
⋮----
legendas_dir = project_root / "_dados" / "legendas"
⋮----
ts = (start + end) / 2.0
⋮----
motion_ordered = sorted(motion_by_frame.items())
other_ordered = sorted(other_by_frame.items())
⋮----
cap = max(0, int(max_frames))
effective_cap = max(cap, min(24, len(motion_ordered)))
⋮----
effective_cap = max(effective_cap, min(24, len(motion_ordered) + len(other_ordered)))
caption_chosen: list[tuple[int, str]] = []
⋮----
caption_chosen = sorted(caption_samples)[:6]
effective_cap = max(
⋮----
picked = motion_ordered
⋮----
picked = [picked[len(picked) // 2]]
⋮----
idxs = {
picked = [
⋮----
remaining = (
chosen_other: list[tuple[int, str]] = []
⋮----
chosen_other = other_ordered
⋮----
chosen_other = [other_ordered[len(other_ordered) // 2]]
⋮----
chosen_other = [
⋮----
"""Extract real frames via melt and build a contact-sheet grid."""
project = Path(kdenlive_path).expanduser().resolve()
output = Path(output_dir).expanduser()
melt = find_melt()
⋮----
fps = fps_num / fps_den if fps_den else 30.0
_profile_el = _root.find("profile")
_canvas_w = (
_canvas_h = (
_is_portrait = _canvas_h > _canvas_w > 0
labelled: list[tuple[int, str]]
⋮----
frame_indices = [
⋮----
labelled = [(frame, f"frame {frame}") for frame in frame_indices]
⋮----
labelled = _directed_samples(
⋮----
labelled = [
⋮----
target_frames = min(
_total_sec_now = total_frames / fps if fps > 0 else 0.0
_first_third_only = bool(
⋮----
_existing_frames = {frame for frame, _l in labelled}
⋮----
_ts = _frac * _total_sec_now
_frame = max(
⋮----
total_sec_now = total_frames / fps if fps > 0 else 0.0
existing = {frame for frame, _label in labelled}
needed = target_frames - len(labelled)
span_count = max(needed * 3, needed)
⋮----
fraction = (
ts = fraction * total_sec_now
frame = int(round(ts * fps))
⋮----
frame_indices = [frame for frame, _label in labelled]
⋮----
total_sec = total_frames / fps if fps > 0 else 0.0
⋮----
job_payload = _load_job_payload(job_state_path)
reports_dir = (
extracted: list[tuple[int, Path, str]] = []
deadline = time.monotonic() + budget_sec
cancel_event = threading.Event()
⋮----
dest_png = frames_dir / f"frame{position:03d}.png"
⋮----
ok = _extract_frame_png(
⋮----
ok = _fallback_frame_via_mkv(
⋮----
kind = "timeout" if exc.code == "melt_timeout" else "error"
⋮----
retained = frames_dir / f"keep{position:03d}.png"
⋮----
return position, frame, label, "ok", retained  # type: ignore[return-value]
⋮----
frames_dir = Path(raw)
⋮----
workers = max(1, min(3, len(labelled)))
⋮----
workers = max(1, min(int(max_workers), len(labelled)))
results: dict[int, tuple[int, Path, str, str, Any]] = {}
⋮----
outcome = _extract_one(
⋮----
futures = {
⋮----
outcome = future.result()
⋮----
outcome = results.get(position)
⋮----
message = (
⋮----
sheet_path = _build_contact_sheet(
⋮----
report_path = _write_qa_report(
⋮----
cell_width = 480
⋮----
scale = cell_width / max(1, first_w)
cell_height = max(1, int(round(first_h * scale)))
columns = max(1, int(math.ceil(math.sqrt(len(extracted)))))
rows = int(math.ceil(len(extracted) / columns))
sheet = Image.new(
draw = ImageDraw.Draw(sheet)
⋮----
column = position % columns
row = position // columns
x0 = column * cell_width
y0 = row * (cell_height + 28)
⋮----
cell = image.convert("RGB").resize(
⋮----
sheet_path = output_dir / "qa_contact_sheet.png"
⋮----
safe_labels = list(labels or [])
rows = "".join(
document = (
report_path = output_dir / "qa_report.html"
⋮----
def _laplacian_variance(gray: Any) -> float
⋮----
"""Sharpness score without OpenCV (pure numpy Laplacian)."""
⋮----
arr = _np.asarray(gray, dtype=_np.float64)
⋮----
lap = (
⋮----
@lru_cache(maxsize=1)
def _load_face_cascade() -> Any | None
⋮----
"""Haar face cascade loaded once (None without OpenCV)."""
⋮----
import cv2 as _cv2  # noqa: PLC0415 - optional accel
⋮----
cascade = _cv2.CascadeClassifier(
⋮----
def _thumbnail_score(image: Image.Image) -> float
⋮----
gray = image.convert("L")
sharpness = _laplacian_variance(_np.asarray(gray))
mean = float(_np.asarray(gray, dtype=_np.float64).mean())
# Balanced exposure: full credit inside [40, 215], linear decay.
⋮----
exposure = 1.0
⋮----
exposure = max(0.0, mean / 40.0)
⋮----
exposure = max(0.0, (255.0 - mean) / 40.0)
score = float(_np.log1p(sharpness)) * (0.35 + 0.65 * exposure)
⋮----
cascade = _load_face_cascade()
⋮----
faces = cascade.detectMultiScale(
⋮----
except Exception:  # noqa: BLE001 - face term is optional
⋮----
def _cover_1920x1080(image: Image.Image) -> Image.Image
⋮----
target_ratio = 16.0 / 9.0
⋮----
ratio = width / max(1, height)
⋮----
new_width = int(height * target_ratio)
left = (width - new_width) // 2
cropped = image.crop(
⋮----
new_height = int(width / target_ratio)
top = (height - new_height) // 2
cropped = image.crop((0, top, width, top + new_height))
⋮----
"""Extract scored 1920x1080 thumbnail candidates from a video.

    Samples candidate frames (skipping B-roll/motion/screen windows
    from the job bus when available), scores sharpness + balanced
    exposure (+ frontal face when OpenCV exists), and writes the
    top ``count`` PNGs plus a contact sheet. Never writes MP4.
    """
source = Path(video_or_kdenlive_path).expanduser().resolve()
⋮----
count = max(1, int(count))
⋮----
probe = probe_media(source)
⋮----
duration = float(probe.duration_sec)
⋮----
blocked: list[tuple[float, float]] = []
⋮----
occupancy = load_timeline_occupancy(
blocked = occupancy.intervals(
⋮----
tracks=("V2", "V3", "screen_recording")  # type: ignore[arg-type]
⋮----
except Exception:  # noqa: BLE001 - blocking is best-effort
blocked = []
sample_total = min(count * 4, max(count, int(duration)))
⋮----
sample_total = count
stamps: list[float] = []
⋮----
at = duration * (index + 0.5) / sample_total
⋮----
stamps = [
thumbs_dir = (
⋮----
scored: list[tuple[float, float, Path]] = []
⋮----
raw_dir = Path(raw)
⋮----
probe_png = raw_dir / f"cand{index:03d}.png"
⋮----
score = _thumbnail_score(image)
⋮----
winners: list[tuple[float, Path]] = []
⋮----
written: list[Path] = []
⋮----
dest = thumbs_dir / f"thumb_{position:02d}.png"
⋮----
converted = _cover_1920x1080(
⋮----
sheet = _write_thumbnail_sheet(written, thumbs_dir)
⋮----
cols = 2
⋮----
rows = math.ceil(len(thumbs) / cols)
⋮----
resized = image.convert("RGB").resize(
⋮----
x = (index % cols) * cell_w
y = (index // cols) * cell_h
⋮----
dest = thumbs_dir / "thumbnails_sheet.png"
⋮----
"""Kdenlive variant: grab melt frames, then score like video."""
⋮----
frames = _sample_frame_indices(
⋮----
free_frames = [
⋮----
frames = free_frames
⋮----
scored: list[tuple[float, int, Path]] = []
⋮----
picked = scored[: max(1, int(count))]
````

## File: vf-broll/src/vf_broll/models.py
````python
"""Pydantic contracts for vf-broll."""
⋮----
FitMode = Literal["auto", "cover", "blur_bg", "custom_bg"]
KenBurnsMotion = Literal[
BrollKind = Literal["video", "image"]
BrollProvider = Literal[
⋮----
class BrollCandidate(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
candidate_id: str = Field(min_length=1)
kind: BrollKind
provider: BrollProvider
title: str = ""
creator: str = ""
license: str = "unknown"
license_version: str = ""
relevance_score: float = Field(default=0.0, ge=0.0, le=1.0)
attribution_required: bool = False
download_location: str = ""
source_url: str = ""
download_url: str = ""
local_path: str = ""
width: int = Field(default=0, ge=0)
height: int = Field(default=0, ge=0)
duration_sec: float = Field(default=0.0, ge=0.0)
query: str = ""
⋮----
class BrollSlotSuggestion(BaseModel)
⋮----
start_sec: float = Field(ge=0.0)
end_sec: float = Field(gt=0.0)
spoken_context: str = ""
suggested_queries: list[str] = Field(
recommended_kind: BrollKind = "video"
suggested_motion: KenBurnsMotion = "zoom_in"
score: float = 0.0
signals: list[str] = Field(default_factory=list)
anchor_word: str = ""
anchor_word_sec: float = 0.0
anchor_lead_sec: float = Field(default=0.5, ge=0.0, le=1.0)
covered_text: str = ""
transition: Literal["auto", "fade", "cut"] = "auto"
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> BrollSlotSuggestion
⋮----
class BrollPlacement(BaseModel)
⋮----
asset_id: str = Field(
candidate_id: str = ""
⋮----
kind: BrollKind = "video"
start_sec: float = Field(default=0.0, ge=0.0)
end_sec: float = Field(default=0.0, ge=0.0)
source_in_sec: float = Field(default=0.0, ge=0.0)
motion: KenBurnsMotion = "zoom_in"
zoom_factor: float = Field(default=1.06, ge=1.0, le=1.18)
fade_in_sec: float = Field(default=0.20, ge=0.0, le=1.0)
fade_out_sec: float = Field(default=0.20, ge=0.0, le=1.0)
⋮----
z_hint: int = Field(default=10, ge=1, le=35)
approved: bool = True
⋮----
provider: str = "local"
⋮----
fit_mode: FitMode = "auto"
background_image_path: str = ""
⋮----
anchor_word_sec: float | None = None
⋮----
anchor_phrase: str = ""
duration_sec: float | None = Field(default=None, gt=0.0)
alternatives: list[dict[str, Any]] = Field(default_factory=list)
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> BrollPlacement
⋮----
# Bounds are resolved at apply time via locate_phrase;
# explicit bounds, when given, must still be valid.
⋮----
class BrollApplyResult(BaseModel)
⋮----
output_dir: str = ""
kdenlive_path: str = ""
manifest_path: str = ""
review_html_path: str = ""
job_state_path: str = ""
placement_count: int = Field(default=0, ge=0)
approved_count: int = Field(default=0, ge=0)
warnings: list[str] = Field(default_factory=list)
duplicate_sources: list[str] = Field(default_factory=list)
applied_video_paths: list[str] = Field(default_factory=list)
````

## File: vf-captions/src/vf_captions/chunker.py
````python
"""Selective word-range chunking for karaoke captions."""
⋮----
MIN_WORD_SEC = 0.06
MIN_WORD_CS_SEC = 0.01
MAX_LAST_WORD_EXTENSION_SEC = 0.45
CHUNK_TAIL_EPS_SEC = 0.02
RANGE_TAIL_EPS_SEC = 0.35
⋮----
parsed = [
ordered = sorted(parsed, key=lambda item: item.start_sec)
⋮----
update: dict[str, object] = {}
⋮----
text = sentence.text.strip()
⋮----
tokens = text.split()
total_chars = sum(len(token) for token in tokens) or 1
start = sentence.edited_start_sec
end = sentence.edited_end_sec
duration = max(0.0, end - start)
result: list[tuple[str, float, float]] = []
elapsed = 0.0
⋮----
share = len(token) / total_chars * duration
word_start = start + elapsed
⋮----
"""Merge ASR-split hyphenated tokens, preserving the joined span."""
merged: list[tuple[str, float, float]] = []
index = 0
items = list(words)
⋮----
words = _merge_hyphen_tokens(_sentence_words(sentence))
⋮----
delta = timing_offset_ms / 1000.0
shifted = [
upper_cap = edited_duration_sec
⋮----
upper_cap = max(
⋮----
sentence_end = sentence.edited_end_sec + delta
⋮----
extended = min(
⋮----
last_end = extended
⋮----
extended = min(last_start + min_last_word_sec, upper_cap)
⋮----
stretched_cap = last_start + max(
⋮----
last_end = max(last_start + MIN_WORD_SEC, stretched_cap)
⋮----
repaired: list[tuple[str, float, float]] = []
previous_end = 0.0
⋮----
start = max(start, previous_end)
start = min(start, edited_duration_sec)
end = max(end, start + MIN_WORD_SEC)
⋮----
next_start = shifted[index + 1][1]
end = min(end, max(start + MIN_WORD_CS_SEC, next_start))
end = min(end, edited_duration_sec)
⋮----
end = min(edited_duration_sec, start + MIN_WORD_CS_SEC)
⋮----
previous_end = end
⋮----
def _correction_token(token: str) -> str
⋮----
"""Replace ASR phrases case-insensitively, preserving word spans.

    A multi-word source (``"team minis"``) merges into the replacement
    span ``[first.start, last.end]``; a multi-word replacement splits
    that span evenly across its tokens, keeping monotonic timings.
    """
⋮----
patterns: list[tuple[list[str], str]] = []
⋮----
source_tokens = [
⋮----
corrected: list[tuple[str, float, float]] = []
⋮----
matched = False
⋮----
width = len(source_tokens)
window = words[index : index + width]
⋮----
span_start = window[0][1]
span_end = window[-1][2]
⋮----
replacement_words = replacement.split()
share = (span_end - span_start) / len(replacement_words)
⋮----
matched = True
⋮----
selected: list[
⋮----
next_sentence_start = (
repaired = _repair_sentence_words(
repaired = _apply_text_corrections(repaired, text_corrections)
⋮----
midpoint = (start + end) / 2.0
chosen = _chosen_range(midpoint, ranges)
⋮----
style = resolve_preset(
effective_size: CaptionSize = (
effective_position: CaptionPosition = (
sized = apply_size_and_position(
overridden = _apply_overrides(
⋮----
overridden = apply_theme_to_preset(overridden, theme)
⋮----
normalised: list[
⋮----
next_start = selected[index + 1][1]
⋮----
end = start + MIN_WORD_CS_SEC
⋮----
"""Extend chunk tails; return ``(clamped, reason)`` when limited."""
⋮----
clamped = False
clamp_reason = ""
⋮----
next_limit = (
limit = min(next_limit, edited_duration_sec)
⋮----
active = _active_tail_range(chunk, ranges)
⋮----
limit = min(limit, active.end_sec + RANGE_TAIL_EPS_SEC)
desired = chunk.end_sec + tail_linger_sec
target = min(limit, desired)
⋮----
clamped = True
⋮----
clamp_reason = "range_end"
⋮----
clamp_reason = "edited_duration"
⋮----
clamp_reason = "next_chunk_gap"
⋮----
def _apply_last_word_ceiling(chunks: list[CaptionChunk]) -> None
⋮----
"""Cap word durations at the physical anti-stuck ceiling.

    Applies to every word followed by silence (>= 0.40 s gap) or
    ending a chunk: ``max(0.45, min(1.25, len*0.11 + 0.22))`` s.
    Also guarantees ``chunk.end_sec <= last_word.end_sec + 0.12``.
    """
⋮----
is_last = index == len(chunk.words) - 1
gap_after = (
⋮----
cap = max(
⋮----
last = chunk.words[-1]
⋮----
_PUNCT_ONLY = {",", ".", ";", ":", "!", "?"}
⋮----
def _capitalize_first_token(text: str) -> str
⋮----
"""Capitalize a lowercase first token, preserving brands.

    Tokens with digits (``n8n``) or a camelCase second character
    (``iPhone``) and all-caps acronyms are left untouched.
    """
⋮----
def _hygiene_chunk(chunk: CaptionChunk) -> CaptionChunk
⋮----
"""Collapse spaces, glue loose punctuation, capitalize start."""
texts: list[str] = []
⋮----
cleaned = " ".join(word.text.split())
cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
⋮----
kept_words = chunk.words[: len(texts)]
new_words = [
⋮----
"""Filter transcript words by ranges and group them into caption chunks."""
project_width = width or transcript.width
project_height = height or transcript.height
explicit_ranges = bool(ranges)
parsed_ranges = _normalise_ranges(ranges)
⋮----
parsed_ranges = [
selected = _selected_words(
requested_tail_linger_sec = float(tail_linger_sec)
effective_tail_linger_sec = min(
normalised = _normalise_words(selected)
⋮----
chunks: list[CaptionChunk] = []
current_words: list[CaptionWordTiming] = []
current_style: CaptionStylePreset | None = None
current_size: CaptionSize = "pequena"
current_position: CaptionPosition = "bottom"
line_index = 0
line_words = 0
line_chars = 0
⋮----
def flush() -> None
⋮----
current_words = []
current_style = None
⋮----
current_style = style
current_size = size
current_position = position
separator = 1 if line_words > 0 else 0
line_too_long = (
⋮----
covers_all = (
⋮----
chunks = [_hygiene_chunk(chunk) for chunk in chunks]
capped_by_max = (
⋮----
reason = "max_0.25" if capped_by_max and not gap_clamped else gap_reason
````

## File: vf-core/src/vf_core/validator.py
````python
"""Final-project validation and attribution (CREDITS) generation.

Offline, read-only checks over a compiled ``.kdenlive`` plus its
JobState/manifests: structure (via ``validate_kdenlive_file``), zero
user filters carrying ``internal_added="237"``, every referenced file
present on disk, zero stray ``.mp4`` (mode ``2b``), the A1 loudness
summary from the audio manifest, and complete creator/license
attributions collected from the stage manifests.
"""
⋮----
USER_FILTER_SERVICES = {
⋮----
_MEDIA_EXTENSIONS = {
⋮----
def _resolve(raw: str, bases: list[Path]) -> Path
⋮----
path = Path(raw).expanduser()
⋮----
candidates = [Path(base) / path for base in bases]
⋮----
def _property_text(parent: ET.Element, name: str) -> str
⋮----
prop = parent.find(f"property[@name='{name}']")
⋮----
def _count_bad_user_filters(root: ET.Element | None) -> int
⋮----
count = 0
⋮----
service = _property_text(element, "mlt_service")
⋮----
# Disabled auto-generated filters (e.g. the default volume
# placeholder on every audio chain) legitimately carry
# internal_added in native Kdenlive XML; only enabled,
# user-editable filters must not.
⋮----
def _looks_like_file(raw: str) -> bool
⋮----
suffix = Path(raw).suffix.lower()
⋮----
def _resource_local_path(raw: str, base_dir: Path) -> Path | None
⋮----
parsed = urlparse(raw)
local = unquote(parsed.path)
⋮----
local = f"//{parsed.netloc}{local}"
⋮----
seen: dict[str, Path] = {}
⋮----
raw = (element.text or "").strip()
⋮----
local = _resource_local_path(raw, kdenlive_dir)
⋮----
local = _resource_local_path(subtitle_file.strip(), kdenlive_dir)
⋮----
def _load_json_object(path: Path) -> dict[str, Any]
⋮----
payload = json.loads(path.read_text(encoding="utf-8-sig"))
⋮----
def _float_or_none(value: Any) -> float | None
⋮----
number = float(value)
⋮----
def _bool_or_none(value: Any) -> bool | None
⋮----
references: list[tuple[str, list[Path]]] = []
assets = manifest.get("assets")
⋮----
raw = asset.get("path")
⋮----
meta = manifest.get("meta")
⋮----
raw_wav = meta.get("dialogue_wav_path")
⋮----
empty: dict[str, Any] = {
⋮----
merged: dict[str, Any] = dict(manifest)
⋮----
raw_mode = merged.get("dialogue_mode_used")
⋮----
raw_mode = merged.get("dialogue_mode")
dialogue_mode = (
⋮----
def _license_requires_attribution(label: str) -> bool
⋮----
normalized = " ".join(str(label or "").upper().split()).replace(
⋮----
"""Index broll/audio catalogs by resolved path and by basename."""
catalogs: dict[str, dict[str, Any]] = {}
seen_dirs: set[str] = set()
⋮----
catalog_dirs = [
⋮----
dir_key = str(Path(catalog_dir).expanduser())
⋮----
path = catalog_dir / name
⋮----
payload = _load_json_object(path.resolve())
⋮----
local = str(entry.get("local_path") or "")
⋮----
resolved = os.path.normcase(
⋮----
hit = catalogs.get(resolved)
⋮----
attributions: list[dict[str, str]] = []
incomplete: list[str] = []
⋮----
entry = {
⋮----
catalog_entry = _catalog_lookup(
⋮----
generated_exempt = (
provider_exempt = entry["provider"].strip().casefold() in {
unknown_license = entry["license"].strip().casefold() in {
⋮----
def _md_cell(value: str) -> str
⋮----
lines = [
⋮----
seen_credits: set[tuple[str, str, str]] = set()
⋮----
resolved_key = (
credit_key = (
⋮----
filename = Path(entry["path"]).name or entry["path"]
source = entry["source_url"]
source_cell = (
⋮----
def _xml_filter_property(element: ET.Element, name: str) -> str
⋮----
def _rect_values(rect_text: str) -> tuple[float, float, float, float] | None
⋮----
first = rect_text.split(";")[0]
values = first.split("=", 1)[-1].split()
⋮----
def _v1_entries(root: ET.Element) -> list[ET.Element]
⋮----
"""Entries of the first (V1) video tractor, as before."""
playlists_by_id = {
v1_playlists: list[ET.Element] = []
⋮----
track_elems = tractor.findall("track")
⋮----
v1_playlists = [
⋮----
entries: list[ET.Element] = []
⋮----
entries = root.findall(".//playlist/entry")
⋮----
def _producer_resources(root: ET.Element) -> dict[str, str]
⋮----
resources: dict[str, str] = {}
⋮----
element_id = element.get("id") or ""
⋮----
def _video_track_clip_counts(root: ET.Element | None) -> list[int]
⋮----
"""Per-video-track clip counts in the order tracks appear in XML."""
⋮----
playlists = {
counts: list[int] = []
⋮----
total = 0
⋮----
playlist = playlists.get(track.get("producer", ""))
⋮----
"""Resolve ``scene_map.json`` segments from job metadata or sibling paths."""
candidates: list[Path] = []
raw = str(job.get("scene_map_path") or "") if isinstance(job, dict) else ""
resolve_bases = [job_path.parent, *bases]
⋮----
raw_path = Path(raw).expanduser()
⋮----
seen: set[str] = set()
⋮----
key = os.path.normcase(str(candidate.resolve()))
⋮----
key = os.path.normcase(str(candidate))
⋮----
scene_map = load_scene_map(candidate)
⋮----
"""Return ``(letterbox_detected, double_crop_detected)``.

    Portrait projects only, V1 clips only. Letterbox: a
    landscape V1 clip with ``avfilter.crop`` but no full-height
    cover qtblend wide enough (``rect_w >= canvas_h * src_w /
    src_h * 0.90``) -- partial-height cover rects (legitimate
    split-screen presenter) never trigger it. Double crop:
    ``>= 2`` simultaneous qtblends or ``rect_w > 4 * canvas_w``.
    """
⋮----
profile = root.find("profile")
⋮----
canvas_w = int(profile.get("width") or 0)
canvas_h = int(profile.get("height") or 0)
⋮----
dims_by_key = dict(asset_dims or {})
resources = _producer_resources(root)
probed: dict[str, tuple[int, int] | None] = {}
⋮----
def _dims_for(entry: ET.Element) -> tuple[int, int] | None
⋮----
producer_id = entry.get("producer") or ""
raw = resources.get(producer_id, "")
⋮----
local = _resource_local_path(
⋮----
key = os.path.normcase(str(local.resolve()))
⋮----
name_key = f"name:{os.path.normcase(local.name)}"
⋮----
probe = probe_media(local)
⋮----
except Exception:  # noqa: BLE001 - dims are best-effort
⋮----
letterbox = False
double_crop = False
⋮----
has_crop = False
rects: list[tuple[float, float, float, float]] = []
⋮----
service = _xml_filter_property(item, "mlt_service")
⋮----
has_crop = True
⋮----
parsed = _rect_values(
⋮----
double_crop = True
⋮----
dims = _dims_for(entry)
⋮----
required_w = canvas_h * dims[0] / dims[1] * 0.90
full_height_rects = [
⋮----
letterbox = True
⋮----
def _short_double_crop_detected(root: ET.Element | None) -> bool
⋮----
"""True when a portrait V1 clip stacks multiple cover transforms."""
⋮----
raw = str(job.get("base_timeline_path") or "")
⋮----
base_path = _resolve(raw, bases)
⋮----
payload = _load_json_object(base_path)
⋮----
dims: dict[str, tuple[int, int]] = {}
⋮----
asset_path = str(asset.get("path") or "")
⋮----
width = int(asset.get("width") or 0)
height = int(asset.get("height") or 0)
⋮----
resolved = _resolve(asset_path, [base_path.parent, *bases])
⋮----
"""Return (broll coverage %, uncovered-gap count) for hide_v1 jobs."""
intervals: list[tuple[float, float]] = []
max_end = 0.0
⋮----
assets = payload.get("assets")
⋮----
start = float(asset.get("start_sec") or 0.0)
end = float(asset.get("end_sec") or 0.0)
⋮----
max_end = max(max_end, end)
span = max_end
base_raw = str(job.get("base_timeline_path") or "")
⋮----
base_path = _resolve(
⋮----
base_payload = _load_json_object(base_path)
span = max(
⋮----
merged: list[tuple[float, float]] = []
⋮----
start = max(0.0, start)
end = min(span, end)
⋮----
covered = sum(end - start for start, end in merged)
gaps = 0
cursor = 0.0
⋮----
cursor = max(cursor, end)
⋮----
v4_meta = v4_entry.get("meta")
⋮----
v3_id = str(v3_entry.get("asset_id") or "")
v4_id = str(v4_entry.get("asset_id") or "")
⋮----
v3_meta = v3_entry.get("meta")
⋮----
aligned_times = (
⋮----
"""Editorial sanity checks over motion/broll manifests.

    Verifies real alpha on motion WebMs, duplicated B-roll
    sources, 45 s window coverage (video/image) and V3/V4
    graphic overlaps.
    """
motion_missing_alpha: list[str] = []
source_counts: dict[str, int] = {}
broll_source_keys: set[str] = set()
motion_source_keys: set[str] = set()
broll_assets: list[dict[str, Any]] = []
broll_anchor_lead_warnings: list[str] = []
v3_assets: list[dict[str, Any]] = []
v4_assets: list[dict[str, Any]] = []
⋮----
asset_id = str(asset.get("asset_id") or "")
raw_path = str(asset.get("path") or "")
⋮----
_resolved_motion = _resolve(
⋮----
resolved = _resolve(
⋮----
z_hint = int(asset.get("z_hint", 20))
⋮----
z_hint = 20
meta = asset.get("meta")
⋮----
key = os.path.normcase(str(resolved.resolve()))
⋮----
_meta = asset.get("meta")
⋮----
_lead = _float_or_none(_meta.get("anchor_lead_sec"))
⋮----
windows_total = int(math.ceil(max_end / 45.0)) if max_end > 0 else 0
windows_with_video = 0
windows_with_image = 0
screen_intervals: list[tuple[float, float]] = []
⋮----
is_screen = bool(segment.get("is_screen_recording"))
raw_start = segment.get("start_sec")
raw_end = segment.get("end_sec")
⋮----
is_screen = bool(
raw_start = getattr(segment, "start_sec", 0.0)
raw_end = getattr(segment, "end_sec", 0.0)
⋮----
seg_start = float(raw_start)
seg_end = float(raw_end)
⋮----
screen_skipped = 0
⋮----
win_start = window_index * 45.0
win_end = win_start + 45.0
kinds = {
⋮----
cover_end = min(win_end, max_end) if max_end > win_start else win_end
⋮----
clipped = sorted(
covered = 0.0
cur_start: float | None = None
cur_end = 0.0
⋮----
cur_end = max(cur_end, seg_end)
⋮----
overlaps: list[dict[str, Any]] = []
⋮----
v3_start = float(v3_entry["start_sec"])
v3_end = float(v3_entry["end_sec"])
v4_start = float(v4_entry["start_sec"])
v4_end = float(v4_entry["end_sec"])
overlap_start = max(v3_start, v4_start)
overlap_end = min(v3_end, v4_end)
⋮----
"""Validate a final cumulative project and (optionally) write reports.

    Never raises for validation failures: every failed check is
    reported in the returned dict with ``ok=False`` plus ``errors``.
    """
kdenlive = Path(kdenlive_path).expanduser().resolve()
job_path = Path(job_state_path).expanduser().resolve()
out_dir = (
errors: list[str] = []
warnings: list[str] = []
⋮----
job: dict[str, Any] = {}
job_ok = True
⋮----
job = _load_json_object(job_path)
⋮----
job_ok = False
⋮----
project_root = resolve_project_root(job_path)
⋮----
root: ET.Element | None = None
⋮----
root = ET.parse(kdenlive).getroot()
⋮----
root = None
⋮----
kdenlive_report: dict[str, Any] | None = None
kdenlive_ok = True
⋮----
kdenlive_report = validate_kdenlive_file(
⋮----
kdenlive_ok = False
⋮----
bad_filters = _count_bad_user_filters(root)
internal_added_ok = bad_filters == 0
⋮----
subtitle_file = ""
⋮----
subtitle_file = str(kdenlive_report.get("subtitle_file") or "")
⋮----
missing: list[str] = []
checked = 0
⋮----
manifests: list[tuple[str, Path, dict[str, Any]]] = []
raw_manifests = job.get("manifests")
manifest_map: dict[str, str] = (
audio_manifest_declared = "audio" in manifest_map
referenced_mp4: set[Path] = set()
motion_mp4_names: set[str] = set()
⋮----
manifest_path = _resolve(
⋮----
payload = _load_json_object(manifest_path)
⋮----
_raw = str(_asset.get("path") or "")
⋮----
files_ok = not missing
⋮----
source_video = str(job.get("source_video") or "")
source_resolved = (
mp4_files: list[str] = []
⋮----
rel_parts = candidate.relative_to(out_dir).parts
⋮----
rel_parts = ()
⋮----
mp4_ok = not require_zero_mp4 or not mp4_files
⋮----
audio_check = "missing"
⋮----
catalogs = _load_catalogs(
⋮----
video_track_roles: dict[str, str] = {}
video_track_count = (
_video_track_clips = _video_track_clip_counts(root)
⋮----
video_track_count = len(_video_track_clips)
_z_by_band: dict[str, bool] = {}
⋮----
_assets = _payload.get("assets")
⋮----
_z = int(_asset.get("z_hint", 10))
⋮----
_track_key = f"V{_track_number}"
⋮----
_has_v4_clips = (
⋮----
_v4_has_clips = (
⋮----
_editorial_bases = [
editorial_checks = _editorial_checks(
⋮----
_hide_v1_job = bool(job.get("hide_v1")) if isinstance(job, dict) else False
⋮----
_dark_blocked = bool(
⋮----
ok = bool(
⋮----
report_path: Path | None = None
credits_path: Path | None = None
⋮----
reports_dir = (
report_path = reports_dir / "final_validation_report.json"
credits_path = reports_dir / "CREDITS.md"
⋮----
result: dict[str, Any] = {
⋮----
FinalValidationReport = dict[str, Any]
⋮----
def build_validation_summary(result: dict[str, Any]) -> dict[str, Any]
⋮----
"""Compact summary payload with unified counters and audio loudness."""
editorial = result.get("editorial_checks")
checks = editorial if isinstance(editorial, dict) else {}
missing_files = result.get("missing_files")
missing_count = result.get("missing_files_count")
⋮----
missing_count = (
audio_loudness = result.get("audio_loudness")
⋮----
audio_loudness = result.get("audio")
⋮----
audio_loudness = {
````

## File: vf-motion/src/vf_motion/cli.py
````python
"""Command line interface for vf-motion."""
⋮----
from .mcp_server import (  # noqa: E402
⋮----
def _print(payload: dict[str, Any]) -> int
⋮----
def _read_json(raw: str) -> Any
⋮----
path = Path(raw).expanduser()
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-motion")
subparsers = parser.add_subparsers(dest="command", required=True)
⋮----
health_parser = subparsers.add_parser("health")
⋮----
locate_parser = subparsers.add_parser("locate-phrase")
⋮----
camera_fx_parser = subparsers.add_parser("suggest-camera-fx")
⋮----
graphic_parser = subparsers.add_parser("render-graphic")
⋮----
scroll_parser = subparsers.add_parser("capture-web-scroll")
⋮----
apply_parser = subparsers.add_parser("apply")
⋮----
review_parser = subparsers.add_parser("apply-review")
⋮----
status_parser = subparsers.add_parser("status")
⋮----
cancel_parser = subparsers.add_parser("cancel")
⋮----
render_parser = subparsers.add_parser("render")
⋮----
args = parser.parse_args(argv)
⋮----
params = _read_json(args.params)
⋮----
items = _read_json(args.items)
````

## File: baixar_assets.bat
````batch
@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
cd /d "%ROOT%"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

echo ============================================
echo  vf-studio v3.7.0 - baixar assets opcionais
echo ============================================

where uv >nul 2>nul
if errorlevel 1 (
    echo ERRO: uv nao encontrado. Execute instalar_vf_studio.bat antes.
    pause
    exit /b 1
)

uv run --project "%ROOT%\vf-core" python "%ROOT%\tools\fetch_assets.py" %*
if errorlevel 1 (
    echo ERRO: falha ao executar fetch_assets.py.
    if "%~1"=="" pause
    exit /b 1
)
if "%~1"=="" pause
````

## File: vf-audio/tests/test_audio_phase2_ducking_and_cues.py
````python
ffmpeg = find_ffmpeg()
⋮----
audio_filter = "anullsrc=channel_layout=mono:sample_rate=48000"
audio_input = [
extra_audio_args: list[str] = []
⋮----
extra_audio_args = ["-af", f"volume={volume_db}dB"]
⋮----
tokens = text.split() or ["palavra"]
share = (end - start) / len(tokens)
words = [
⋮----
video = _make_video(tmp_path / "quiet.mp4", volume_db=-7)
result = measure_dialogue_gain_db(base_timeline_from_video(video))
⋮----
projected = result["measured_lufs"] + result["dialogue_gain_db"]
⋮----
def test_dialogue_gain_loud_video_attenuates(tmp_path: Path) -> None
⋮----
video = _make_video(tmp_path / "loud.mp4", volume_db=12)
⋮----
silence = _make_video(
result = measure_dialogue_gain_db(base_timeline_from_video(silence))
⋮----
def test_speech_intervals_merge_short_pauses() -> None
⋮----
transcript = _transcript(
# default merge_pause_sec=0.40: gap of 0.3 merges, gap of 2.5 stays
⋮----
# a 0.6 s pause is NOT merged at the default threshold, so ducking
# can recover to base level between the sentences
spaced = _transcript(
⋮----
keyframes = build_ducking_keyframes(
keyframe_dbs = [float(item["db"]) for item in keyframes]  # type: ignore[arg-type]
⋮----
empty = _transcript([])
⋮----
def _offsets(keyframes: list[dict[str, object]]) -> list[int]
⋮----
def test_ducking_keyframes_ramp_and_strict_offsets() -> None
⋮----
offsets = _offsets(keyframes)
⋮----
by_offset = {
⋮----
int(item["frame_offset"]): float(item["db"])  # type: ignore[arg-type]
⋮----
# default ramps: down 0.18 s (2.82s) and up 0.45 s (6.45s)
⋮----
def test_ducking_keyframes_speech_at_start_and_clamp() -> None
⋮----
at_start = build_ducking_keyframes(
⋮----
early = build_ducking_keyframes(
offsets = _offsets(early)
⋮----
silent = build_ducking_keyframes(
⋮----
def test_looped_music_segments_cover_without_overlap() -> None
⋮----
segments = build_looped_music_segments(0.0, 120.0, 45.0)
⋮----
single = build_looped_music_segments(5.0, 25.0, 45.0)
⋮----
no_loop = build_looped_music_segments(
⋮----
def test_suggest_audio_cues_music_broll_and_gaps(tmp_path: Path) -> None
⋮----
broll_manifest = StageManifest(
plan_path = tmp_path / "captions_plan.json"
⋮----
cues = suggest_audio_cues(
music = [cue for cue in cues if cue.kind == "music"]
sfx = [cue for cue in cues if cue.kind == "sfx"]
⋮----
# B-roll manifest present: only real visual-change anchors cue,
# never invented midpoints (buckets 24-36 and 48-60 stay empty).
⋮----
only_music = suggest_audio_cues(transcript, max_sfx=0)
⋮----
video = _make_video(
base = base_timeline_from_video(video)
clips = [
batched = base.model_copy(
⋮----
built = build_normalized_dialogue_wav(
⋮----
def test_build_normalized_dialogue_wav(tmp_path: Path) -> None
⋮----
video = _make_video(tmp_path / "quiet_norm.mp4", volume_db=-7)
dest = tmp_path / "dialogue_a1_norm.wav"
⋮----
def test_suggest_audio_cues_uniform_distribution_900s() -> None
⋮----
starts = [cue.start_sec for cue in sfx]
⋮----
def test_sfx_placement_aliases_and_defaults() -> None
⋮----
aliased = SfxPlacement(
⋮----
both = SfxPlacement(
⋮----
def test_suggest_cues_anchored_to_visual_changes() -> None
⋮----
def _sentence(sid: int, start: float, end: float, text: str)
⋮----
transcript = EditedTranscript(
broll = StageManifest(
motion = StageManifest(
⋮----
by_start = {
⋮----
assert by_start[22.0].category == "whoosh"  # basic_only: perspective
⋮----
def test_loop_segments_minus_one_frame_margin() -> None
⋮----
segments = build_looped_music_segments(
usable_frames = math.floor(3.355 * 60)
⋮----
source = tmp_path / "tone.wav"
⋮----
timeline = BaseTimeline(
baseline = dialogue_module.measure_dialogue_gain_db(timeline)
⋮----
original_run = dialogue_module.run_ffmpeg_safe
extract_calls = {"count": 0}
⋮----
def counting_run(argv, **kwargs)
⋮----
measured = dialogue_module.measure_dialogue_gain_db(timeline)
⋮----
video = _make_video(tmp_path / "polish.mp4", volume_db=-7)
⋮----
sample_rate = 48000
samples = np.zeros(int(1.5 * sample_rate), dtype=np.float64)
burst_start = int(0.55 * sample_rate)
burst_end = int(0.75 * sample_rate)
⋮----
path = tmp_path / "whoosh.wav"
⋮----
silent = tmp_path / "silent.wav"
⋮----
def test_suggest_cues_visual_manifests_only_basic_at_visual_starts() -> None
⋮----
starts = {cue.start_sec for cue in sfx}
# Visual starts (10, 60) plus the motion block end (64) only.
⋮----
def test_tight_adaptive_no_pumping_on_short_pauses() -> None
⋮----
# Pauses of 0.25 s never rise back to base gain (-18 dB).
between = [
⋮----
if 90 < int(item["frame_offset"]) < 270  # type: ignore[arg-type]
⋮----
assert all(float(item["db"]) == -30.0 for item in between)  # type: ignore[arg-type]
base_frames = [
⋮----
int(item["frame_offset"])  # type: ignore[arg-type]
⋮----
if float(item["db"]) == -18.0  # type: ignore[arg-type]
⋮----
assert base_frames == [284]  # only after the final interval
⋮----
def test_tight_adaptive_breath_smooth_envelope() -> None
⋮----
by_frame = {
# Elevated plateau at duck+4.5 = -25.5 around the breath point,
# with duck-level points 0.35 s before/after the ramps.
⋮----
# No single-frame jump: consecutive keyframe deltas near the
# breath are the ramp steps, never duck->elevated in one frame.
frames_sorted = sorted(by_frame)
⋮----
def test_cues_skip_broll_suppressed_by_motion_v3() -> None
⋮----
sfx_starts = {cue.start_sec for cue in cues if cue.kind == "sfx"}
⋮----
def test_cues_bucket_tie_prefers_motion_over_broll() -> None
⋮----
in_bucket = [
⋮----
def test_ducking_keyframes_use_audio_envelope_pauses() -> None
⋮----
bins = [-20.0] * 200 + [-60.0] * 200 + [-20.0] * 200
envelope = AudioEnvelope(noise_floor_db=-55.0, rms_db_10ms=bins)
with_envelope = build_ducking_keyframes(
⋮----
without = build_ducking_keyframes(
⋮----
def test_build_speech_intervals_from_envelope() -> None
⋮----
envelope = AudioEnvelope(
intervals = build_speech_intervals(
⋮----
empty = AudioEnvelope(noise_floor_db=-55.0, rms_db_10ms=[])
fallback = build_speech_intervals(
⋮----
def test_ducking_envelope_short_pause_no_pumping() -> None
⋮----
# Speech 0-2s, short pause 0.6s, speech 2.6-5.7s, tail pause 0.3s.
bins = (
⋮----
# No return to base gain during the 0.6 s pause (frames 60-78).
⋮----
# No rise in the last 0.40 s (frames >= 168).
⋮----
def test_ducking_sentence_path_unified_anti_pumping() -> None
⋮----
# Pause of 0.55 s between sentences: stays ducked (no rise).
⋮----
# Tail pause of 0.30 s: never rises in the final 0.50 s.
tail = build_ducking_keyframes(
tail_by_offset = {
⋮----
video = _make_video(tmp_path / "quiet_cache.mp4", volume_db=-7)
⋮----
dest1 = tmp_path / "one" / "dialogue_a1_norm.wav"
dest2 = tmp_path / "two" / "dialogue_a1_norm.wav"
calls = {"count": 0}
real_run = dialogue_module.run_ffmpeg_safe
⋮----
def counting_run(*args, **kwargs)
⋮----
first = build_normalized_dialogue_wav(base, dest1)
⋮----
after_first = calls["count"]
second = build_normalized_dialogue_wav(base, dest2)
````

## File: vf-captions/src/vf_captions/mcp_server.py
````python
"""FastMCP server for selective Kdenlive captions."""
⋮----
mcp = FastMCP("vf-captions", version=__version__)
⋮----
_FIX_HINTS = {
⋮----
def _error_code(exc: Exception) -> str
⋮----
message = str(exc)
⋮----
def _tool_error(fn: Callable[..., Any], exc: Exception) -> dict[str, Any]
⋮----
code = _error_code(exc)
⋮----
def tool_guard(fn: Callable[..., Any]) -> Callable[..., Any]
⋮----
signature = inspect.signature(fn)
⋮----
@wraps(fn)
    def guarded(*args: Any, **kwargs: Any) -> dict[str, Any]
⋮----
guarded.__signature__ = signature  # type: ignore[attr-defined]
⋮----
def _health_payload() -> dict[str, Any]
⋮----
ffmpeg: str | None = None
ffprobe: str | None = None
nvenc_payload: dict[str, object] | None = None
⋮----
ffmpeg = find_ffmpeg()
⋮----
ffprobe = find_ffprobe()
⋮----
nvenc_payload = asdict(probe_nvenc())
⋮----
melt = find_melt()
⋮----
def run_self_check() -> dict[str, Any]
⋮----
"""Return the health payload used by installers and setup_local."""
⋮----
def _read_transcript(path: Path) -> EditedTranscript
⋮----
loaded = load_job_transcript(job_state_path)
⋮----
job_path = Path(job_state_path).expanduser()
job = read_json_model(job_path, JobState)
raw = transcript_path or job.edited_transcript_path
⋮----
path = Path(raw).expanduser()
⋮----
path = job_path.parent / path
⋮----
video = Path(video_path).expanduser().resolve()
⋮----
@tool_guard
def captions_health_impl(work_dir: str = "") -> dict[str, Any]
⋮----
"""Report FFmpeg, melt, NVENC, fonts, ASR and package versions."""
⋮----
@mcp.tool
def captions_health(work_dir: str = "") -> dict[str, Any]
⋮----
"""List the five elegant caption presets by orientation."""
presets = list_presets(
⋮----
"""Generate a Kdenlive-first caption project without intermediate MP4.

    Sem caption_size/caption_position explícitos: 16:9 usa media+bottom e
    9:16 usa grande+lower_third; overrides explícitos sempre vencem.
    """
result = generate_captions_project(
⋮----
"""Suggest smart caption moments without writing project files."""
transcript = _suggest_transcript(
suggest_kwargs: dict[str, Any] = {}
⋮----
_job_path = Path(job_state_path).expanduser()
⋮----
_job = read_json_model(_job_path, JobState)
except Exception:  # noqa: BLE001 - windows are best-effort
_job = None
⋮----
_profile = None
_profile_name = str(
⋮----
_profile = load_channel_profile(
except Exception:  # noqa: BLE001 - unknown profile: defaults
⋮----
_allow_over = bool(
⋮----
moments = select_smart_caption_ranges(
total = sum(
duration = transcript.edited_duration_sec
⋮----
"""Render a caption .kdenlive to MP4 explicitly via melt."""
result = render_captions_kdenlive(
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-captions-mcp")
⋮----
args = parser.parse_args(argv)
⋮----
payload = run_self_check()
````

## File: vf-motion/src/vf_motion/models.py
````python
"""Pydantic contracts for vf-motion."""
⋮----
MotionTemplateKind = Literal[
TemplateKind = MotionTemplateKind
_TEMPLATE_KIND_NAMES: frozenset[str] = frozenset(
MotionDockKind = Literal[
ScreenZone = Literal[
MotionPlacementKind = Literal[
CameraFxKind = Literal[
⋮----
CameraFxMode = Literal["semantic", "hybrid", "cadence"]
⋮----
HYBRID_CAMERA_FX_STYLES: tuple[CameraFxKind, ...] = (
PerspectivePreset = Literal["tilt_left", "tilt_right", "custom"]
⋮----
def _require_param(params: dict[str, Any], key: str, template: str) -> Any
⋮----
value = params.get(key)
⋮----
value_to = _require_param(params, "value_to", template)
⋮----
bars = _require_param(params, "bars", template)
⋮----
value = bar.get("value")
⋮----
points = params.get("points")
⋮----
slices = params.get("slices")
⋮----
total = 0.0
⋮----
rows = _require_param(params, "rows", template)
⋮----
steps = params.get("steps")
⋮----
items = _require_param(params, "items", template)
⋮----
lines = params.get("lines")
code = params.get("code")
has_lines = (
has_code = isinstance(code, str) and bool(code.strip())
⋮----
nodes = params.get("nodes")
⋮----
class MotionGraphicSpec(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
dock: MotionDockKind = "auto"
template: MotionTemplateKind
params: dict[str, Any] = Field(default_factory=dict)
duration_sec: float = Field(default=3.5, gt=0.0, le=60.0)
width: int = Field(default=1920, gt=0)
height: int = Field(default=1080, gt=0)
fps: int = Field(default=30, gt=0)
⋮----
@model_validator(mode="after")
    def _check_params(self) -> MotionGraphicSpec
⋮----
class WebScrollSpec(BaseModel)
⋮----
url: str = Field(min_length=1)
width: int = Field(default=1280, gt=0)
height: int = Field(default=720, gt=0)
⋮----
duration_sec: float = Field(default=5.0, gt=0.0, le=120.0)
scroll_speed_px_s: float = Field(default=120.0, ge=0.0)
⋮----
@model_validator(mode="after")
    def _check_url(self) -> WebScrollSpec
⋮----
class TextBehindSpec(BaseModel)
⋮----
start_sec: float = Field(ge=0.0)
end_sec: float = Field(gt=0.0)
text: str = Field(min_length=1)
subtitle: str = ""
accent_color: str = "#FFD60A"
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> TextBehindSpec
⋮----
class Perspective25DSpec(BaseModel)
⋮----
preset: PerspectivePreset = "tilt_left"
corners: KdenliveCornersSpec | None = None
feather: float = Field(default=0.1, ge=0.0, le=1.0)
⋮----
@model_validator(mode="after")
    def _check_preset(self) -> Perspective25DSpec
⋮----
class CameraFxSuggestion(BaseModel)
⋮----
effect: CameraFxKind
reason: str = ""
score: float = 0.0
signals: list[str] = Field(default_factory=list)
spoken_text: str = ""
trigger_reason: str = ""
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> CameraFxSuggestion
⋮----
class MotionPlacement(BaseModel)
⋮----
asset_id: str = Field(
kind: MotionPlacementKind
start_sec: float = Field(default=0.0, ge=0.0)
end_sec: float = Field(default=0.0, ge=0.0)
local_path: str = ""
anchor_text: str = ""
enforce_reading_time: bool = True
allow_broll_overlap: bool = False
template: MotionTemplateKind | None = None
⋮----
duration_sec: float | None = Field(default=None, gt=0.0)
preset: str = ""
⋮----
text: str = ""
⋮----
source_start_sec: float = Field(default=0.0, ge=0.0)
url: str = ""
⋮----
effect: CameraFxKind | None = None
theme: str = "default"
theme_path: str = ""
fallback_on_matte_error: bool = False
allow_matte_download: bool = False
screen_zone: ScreenZone | None = None
⋮----
polish: bool = True
approved: bool = True
title: str = ""
provider: str = "local"
creator: str = ""
license: str = "local_curated"
license_version: str = ""
source_url: str = ""
⋮----
@model_validator(mode="before")
@classmethod
    def _coerce_template_kind(cls, data: Any) -> Any
⋮----
raw_kind = data.get("kind")
⋮----
template = data.get("template")
⋮----
# Explicit template conflict: keep both fields untouched so
# the strict kind literal rejects the payload fail-closed.
⋮----
coerced = dict(data)
⋮----
@model_validator(mode="after")
    def _check_placement(self) -> MotionPlacement
⋮----
anchor_derived = (
⋮----
is_webm = self.local_path.casefold().endswith(".webm")
⋮----
class MotionApplyResult(BaseModel)
⋮----
output_dir: str = ""
kdenlive_path: str = ""
manifest_path: str = ""
review_html_path: str = ""
job_state_path: str = ""
placement_count: int = Field(default=0, ge=0)
approved_count: int = Field(default=0, ge=0)
result_json_path: str = ""
warnings: list[str] = Field(default_factory=list)
status: Literal["running", "completed", "partial", "failed"] = (
items_status: list[dict[str, Any]] = Field(default_factory=list)
items_total: int = Field(default=0, ge=0)
items_completed: int = Field(default=0, ge=0)
eta_sec: float | None = None
caption_collisions_avoided: int = 0
matte_progress: dict[str, Any] = Field(default_factory=dict)
````

## File: vf-shorts/tests/test_shorts_phase1_hooks_and_tracker.py
````python
ROOT = Path(__file__).resolve().parents[1]
_ALLOWED_THIRD_PARTY = {
⋮----
tokens = text.split()
share = (end - start) / len(tokens)
words = [
⋮----
def test_shorts_isolated_from_sibling_packages() -> None
⋮----
source_dir = Path(vf_shorts.__file__).parent
⋮----
tree = ast.parse(path.read_text(encoding="utf-8"))
⋮----
modules: list[str] = []
⋮----
modules = [alias.name for alias in node.names]
⋮----
modules = [node.module]
⋮----
top = module.split(".", 1)[0]
⋮----
def test_suggest_short_hooks_long_video() -> None
⋮----
texts = [
sentences = [
transcript = _transcript(sentences, duration=180.0)
hooks = suggest_short_hooks(transcript, max_hooks=5)
⋮----
def test_suggest_short_hooks_short_videos() -> None
⋮----
short = _transcript(
hooks = suggest_short_hooks(short)
⋮----
# Adapted min duration (12 s) for short videos: shortest valid
# whole-sentence window wins over the whole 20 s video.
⋮----
tiny = _transcript(
⋮----
def test_smoothed_keyframes_deadzone_ema_and_cap() -> None
⋮----
jitter = [
keyframes = build_smoothed_crop_keyframes(
xs = {int(item["x"]) for item in keyframes}  # type: ignore[arg-type]
⋮----
moving = [
moving_keyframes = build_smoothed_crop_keyframes(
moving_xs = [int(item["x"]) for item in moving_keyframes]  # type: ignore[arg-type]
⋮----
int(item["x"]) >= 1080 - int(item["width"])  # type: ignore[arg-type]
⋮----
many = [
capped = build_smoothed_crop_keyframes(
offsets = [int(item["frame_offset"]) for item in capped]  # type: ignore[arg-type]
⋮----
empty = build_smoothed_crop_keyframes(
⋮----
assert int(empty[0]["width"]) > 1080  # type: ignore[arg-type]
⋮----
def _make_testsrc(path: Path) -> Path
⋮----
ffmpeg = find_ffmpeg()
⋮----
def test_track_speaker_centers_runs_on_real_video(tmp_path: Path) -> None
⋮----
video = _make_testsrc(tmp_path / "tracker.mp4")
points = track_speaker_centers(video, 0.0, 3.0)
⋮----
def _base_multi_clip() -> BaseTimeline
⋮----
profile = KdenliveProfile(
asset = KdenliveAsset(
clips = [
⋮----
def test_slice_base_timeline_and_transcript() -> None
⋮----
sliced = slice_base_timeline(_base_multi_clip(), 1.0, 3.0)
⋮----
transcript = _transcript(
sliced_transcript = slice_edited_transcript(transcript, 1.0, 3.0)
⋮----
first = sliced_transcript.sentences[0]
⋮----
second = sliced_transcript.sentences[1]
⋮----
def _make_black_then_white(path: Path) -> Path
⋮----
class _BrightnessCascade
⋮----
def empty(self) -> bool
⋮----
def detectMultiScale(self, gray, **_kwargs)
⋮----
video = _make_black_then_white(tmp_path / "bw.mp4")
⋮----
points = track_speaker_centers_from_segments(
⋮----
# White source segment (4-6s) remapped to edited [0,2]; the black
# segment contributes nothing. Sampling edited-as-source [0,4]
# would find no faces at all.
⋮----
def test_hooks_never_end_with_dangling_token() -> None
⋮----
transcript = _transcript(sentences, duration=42.0)
⋮----
def test_hooks_adapt_min_duration_on_short_video() -> None
⋮----
transcript = _transcript(sentences, duration=60.0)
⋮----
hooks = suggest_short_hooks(transcript, max_hooks=3)
⋮----
class _EmptyCascade
⋮----
frames_dir = tmp_path / "frames"
⋮----
tsec = index / 10.0
x = 360 + int(40 * math.sin(2 * math.pi * tsec / 2.0))
image = Image.new("RGB", (640, 360), (0, 0, 0))
draw = ImageDraw.Draw(image)
⋮----
video = tmp_path / "moving.mp4"
⋮----
median_cx = statistics.median(point.cx for point in points)
⋮----
def test_manual_hint_and_centered_fallback_tracker() -> None
⋮----
video = tmp_path / "static.mp4"
⋮----
class _CornerOnlyCascade
⋮----
"""Face-like hit only inside upscaled corner crops (small images)."""
⋮----
video = tmp_path / "pip.mp4"
⋮----
median_cy = statistics.median(point.cy for point in points)
⋮----
video = _make_black_then_white(tmp_path / "bw_segments.mp4")
⋮----
step = (end - start) / max(1, len(tokens))
⋮----
def test_hooks_reject_prepositional_fragment_end() -> None
⋮----
transcript = EditedTranscript(
hooks = suggest_short_hooks(transcript)
⋮----
video = tmp_path / "skin.mp4"
⋮----
class _UnopenedCapture
⋮----
def __init__(self, *_args: object, **_kwargs: object) -> None
⋮----
def isOpened(self) -> bool
⋮----
def release(self) -> None
⋮----
entry = segment_tracking[0]
⋮----
# v1.5 contract: fallback_used only for centered_fallback.
⋮----
video = tmp_path / "skin_one_spawn.mp4"
⋮----
rawvideo_calls = {"count": 0}
original_subprocess_run = face_tracker.subprocess.run
⋮----
def counting_subprocess_run(argv, **kwargs)
⋮----
first = face_tracker._load_cascade(
second = face_tracker._load_cascade(
⋮----
reloaded = face_tracker._load_cascade(
⋮----
def test_compute_safe_face_crop_keeps_face_inside_at_edges() -> None
⋮----
def _contained(cx, cy, bw, bh, *, tight=False, sw=1280, sh=720)
⋮----
face_left = (cx - bw / 2) * sw
face_right = (cx + bw / 2) * sw
face_top = (cy - bh / 2) * sh
face_bottom = (cy + bh / 2) * sh
⋮----
# Width factor 1.8x face margin, capped by the full-height
# crop the target aspect allows in this source.
max_feasible_w = min(bw * sw * 1.8, sh * (1080 / 1920))
⋮----
# Face near the right edge (plan case).
⋮----
# Corners and bottom edge.
⋮----
def test_face_track_point_size_defaults_and_corner() -> None
⋮----
point = FaceTrackPoint(time_sec=0.0, cx=0.5, cy=0.5)
⋮----
def test_suggest_short_hooks_screen_terms_pick_speaker_split() -> None
⋮----
def test_suggest_short_hooks_cta_penalty_below_clean_hook() -> None
⋮----
transcript = _transcript(sentences, duration=300.0)
hooks = suggest_short_hooks(transcript, max_hooks=1)
⋮----
def test_suggest_short_hooks_separation_on_long_video() -> None
⋮----
video = _make_testsrc(tmp_path / "memtracker.mp4")
⋮----
frames = face_tracker._read_frames_cv2(video, 0.0, 3.0, 2.0)
⋮----
real_capture = face_tracker.cv2.VideoCapture
opened: list[object] = []
⋮----
class _CountingCapture
⋮----
def __init__(self, *args: object, **kwargs: object) -> None
⋮----
def __getattr__(self, name: str) -> object
⋮----
def _no_fallback(*_args: object, **_kwargs: object) -> None
⋮----
def test_suggest_hooks_scene_map_ratios_and_pip_penalty() -> None
⋮----
transcript = _transcript(sentences, duration=120.0)
scene_map = SceneMap(
top = suggest_short_hooks(
⋮----
# The PiP-corner window at 0s is penalized below the
# centralized-presenter window starting at 30s.
⋮----
hooks = suggest_short_hooks(
⋮----
corner_hooks = [
⋮----
plain = suggest_short_hooks(transcript, max_hooks=2)
⋮----
def test_suggest_short_hooks_clamps_float_scene_ratios() -> None
⋮----
start = 1.05
end = 15.901000000000002
bounds = [
total = end - start
overlap_sum = sum(
⋮----
hook = hooks[0]
⋮----
def test_suggest_short_hooks_screen_open_face_bonus() -> None
⋮----
text = "olha aqui na tela o código completo funcionando"
face_open = _candidate(
no_face_open = _candidate(
⋮----
plain = _candidate(
````

## File: vf-broll/src/vf_broll/cli.py
````python
"""Command line interface for vf-broll."""
⋮----
from .mcp_server import (  # noqa: E402
⋮----
def _print(payload: dict[str, Any]) -> int
⋮----
def _read_items(raw: str) -> list[dict[str, Any]]
⋮----
path = Path(raw).expanduser()
⋮----
payload = json.loads(path.read_text(encoding="utf-8-sig"))
⋮----
payload = json.loads(raw)
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-broll")
subparsers = parser.add_subparsers(dest="command", required=True)
⋮----
slots_parser = subparsers.add_parser("suggest-slots")
⋮----
search_parser = subparsers.add_parser("search")
⋮----
batch_parser = subparsers.add_parser("search-batch")
⋮----
apply_parser = subparsers.add_parser("apply")
⋮----
locate_parser = subparsers.add_parser("locate-phrase")
⋮----
review_parser = subparsers.add_parser("apply-review")
⋮----
cleanup_parser = subparsers.add_parser("cleanup-unused")
⋮----
render_parser = subparsers.add_parser("render")
⋮----
args = parser.parse_args(argv)
⋮----
providers = [
⋮----
queries = json.loads(
⋮----
items = _read_items(args.items)
````

## File: vf-captions/tests/test_captions_sync_fix.py
````python
edited_words = [
sentence = EditedSentence(
⋮----
def _dialogue_rows(ass_text: str) -> list[list[str]]
⋮----
def _ass_seconds(value: str) -> float
⋮----
def test_last_word_extends_to_sentence_end() -> None
⋮----
transcript = _transcript(
chunks = build_caption_chunks(
rows = _dialogue_rows(render_ass(chunks))
last_end = _ass_seconds(rows[-1][2])
# v2.9 ceiling: "ultima" (6 chars) caps at 0.88 s from 1.0 s;
# ASS last event ends at word end + 0.12 linger allowance.
⋮----
def test_active_word_slots_have_zero_flicker() -> None
⋮----
def test_tail_linger_never_overlaps_next_chunk() -> None
⋮----
def test_timing_offset_clamps_to_zero() -> None
⋮----
source = tmp_path / "source.mp4"
⋮----
missing_source = tmp_path / "missing.mp4"
⋮----
def _make_mp4(path: Path) -> Path
⋮----
ffmpeg = find_ffmpeg()
⋮----
source = _make_mp4(tmp_path / "source.mp4")
⋮----
calls: dict[str, object] = {}
⋮----
class FakeAligner
⋮----
# spans are relative to the padded extraction window
⋮----
def loader(model_id: str, *, device: str) -> FakeAligner
⋮----
sentence = aligned.sentences[0]
⋮----
offset = (
⋮----
def test_normalize_word_for_ctc_pt_numbers_and_accents() -> None
⋮----
def test_ctc_tokens_use_delimiter_between_words() -> None
⋮----
vocab = {"a": 1, "b": 2, "|": 9, "[pad]": 0}
⋮----
def test_viterbi_vectorized_spans() -> None
⋮----
log_probs = np.full((12, 4), -20.0)
⋮----
spans = _viterbi_align_tokens(log_probs, [1, 2], 0)
⋮----
def test_aggregate_spans_interpolates_punctuation_word() -> None
⋮----
spans = _aggregate_word_spans(
⋮----
source = _make_mp4(tmp_path / "cache_source.mp4")
⋮----
class CountingAligner
⋮----
def __init__(self) -> None
⋮----
def make_transcript(text: str) -> EditedTranscript
⋮----
aligner = CountingAligner()
⋮----
def loader(model_id: str, *, device: str) -> CountingAligner
⋮----
cache_dir = tmp_path / "cache"
transcript = make_transcript("cache exame")
⋮----
corrupt_dir = tmp_path / "corrupt-cache"
⋮----
cached = json.loads(
⋮----
def _cut_words_file(path: Path, words: list[dict[str, object]]) -> Path
⋮----
cut_file = _cut_words_file(
calls: list[str] = []
⋮----
def exploding_loader(model_id: str, *, device: str)
⋮----
fake = FakeAligner()
⋮----
malformed = tmp_path / "aligned_words.json"
⋮----
partial_file = _cut_words_file(
⋮----
# Last span ends past sentence_end+0.04 (pad leak).
⋮----
last = aligned.sentences[0].words[-1]
⋮----
work_dir = tmp_path / "work"
⋮----
cut_file = work_dir / "aligned_words.json"
⋮----
invalid = tmp_path / "invalid.json"
⋮----
def test_chunker_tail_linger_respected_when_aligned() -> None
⋮----
warnings: list[str] = []
notes: list[str] = []
⋮----
# v1.4: no hidden 0.12 clamp — 0.22 is honored when the gap allows.
⋮----
def test_chunker_tail_linger_clamped_by_next_chunk_note() -> None
⋮----
def test_clamp_words_to_speech_end_rms_synthetic() -> None
⋮----
sample_rate = 16000
tone = (
silence = np.zeros(22400)
audio = np.concatenate([tone, silence]).astype(np.float32)
words = [
clamped = _clamp_words_to_speech_end(words, audio, sample_rate)
⋮----
muted = np.zeros_like(audio)
untouched = _clamp_words_to_speech_end(words, muted, sample_rate)
⋮----
def test_hyphen_tokens_merged_into_single_word() -> None
⋮----
texts = [word.text for chunk in chunks for word in chunk.words]
⋮----
def test_final_word_duration_cap_with_gap() -> None
⋮----
long_sentence = EditedSentence(
next_sentence = EditedSentence(
transcript = EditedTranscript(
⋮----
# cap = max(0.45, min(1.25, 4*0.11+0.22)) = 0.66
⋮----
first = _transcript(
second = EditedSentence(
transcript = first.model_copy(
⋮----
def align_words(self, audio, sample_rate, words)
⋮----
def test_clamp_chunks_to_edited_audio_stretched_word() -> None
⋮----
audio = np.concatenate(
preset = resolve_preset("editorial_gold", 1920, 1080)
chunk = CaptionChunk(
⋮----
muted = CaptionChunk(
⋮----
def test_chunker_last_word_ceiling_without_audio() -> None
⋮----
last = chunks[-1].words[-1]
⋮----
# Nearest occurrence (t=200 s, 0.2 s words) wins over t=10 s (0.5 s).
⋮----
def test_clamp_chunks_internal_long_word() -> None
⋮----
def _tone(seconds: float) -> np.ndarray
⋮----
def _ass_times_cs(ass_text: str) -> list[tuple[int, int]]
⋮----
def _cs(stamp: str) -> int
⋮----
rows = []
⋮----
parts = line.split(",", 3)
⋮----
def test_render_ass_inter_chunk_monotonic_centiseconds() -> None
⋮----
chunks = [
⋮----
rows = _ass_times_cs(render_ass(chunks, mode))  # type: ignore[arg-type]
⋮----
work = tmp_path / "short"
⋮----
video = work / "source.mp4"
⋮----
clip = KdenliveClipItem(
base = BaseTimeline(
base_path = work / "base_timeline.json"
⋮----
word_specs = [
⋮----
transcript_path = work / "edited_transcript.json"
⋮----
aligned_path = work / "aligned_words.json"
⋮----
job = JobState(
job_path = work / "job_state.json"
⋮----
result = generate_captions_project(
⋮----
def test_smart_hygiene_capitalizes_and_glues_punctuation() -> None
⋮----
video = _make_mp4(work / "source.mp4")
⋮----
def exploding_loader(*_args, **_kwargs)
⋮----
def test_clamp_chunks_with_envelope_db() -> None
⋮----
envelope_db = [-20.0] * 120 + [-60.0] * 380
⋮----
work = tmp_path / "job"
⋮----
job = _JobState(
⋮----
def _ass_events(ass_text: str) -> list[tuple[int, int, str]]
⋮----
events: list[tuple[int, int, str]] = []
⋮----
parts = stamp.split(":")
⋮----
fields = line.split(",", 9)
⋮----
def test_ass_intra_chunk_contiguity_and_fad_rules() -> None
⋮----
chunk = _chunk_words(
events = _ass_events(render_ass([chunk]))
⋮----
fad_indexes = [
⋮----
def test_ass_bridge_and_silence_gap() -> None
⋮----
first = _chunk_words(
second = _chunk_words(
third = _chunk_words(
events = _ass_events(render_ass([first, second, third]))
⋮----
# Bridged: chunk1 last end == chunk2 first start (gap 0.25 s).
⋮----
# Silence > 0.40 s preserved before third chunk.
⋮----
boundary_fad = [
⋮----
def test_chunker_applies_range_caption_size_and_position() -> None
⋮----
lines: dict[int, int] = {}
````

## File: vf-core/src/vf_core/contracts.py
````python
"""Universal Pydantic contracts and atomic JSON I/O."""
⋮----
T = TypeVar("T", bound=BaseModel)
⋮----
CaptionSize = Literal["pequena", "media", "grande"]
CaptionPosition = Literal["bottom", "lower_third", "center"]
⋮----
def validate_source_url(value: str) -> str
⋮----
"""Reject malformed/truncated source URLs (empty means unknown)."""
⋮----
class EditedWord(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
word: str
edited_start_sec: float = Field(ge=0.0)
edited_end_sec: float = Field(ge=0.0)
source_start_sec: float = Field(ge=0.0)
source_end_sec: float = Field(ge=0.0)
clip_id: str = ""
prob: float = Field(default=1.0, ge=0.0, le=1.0)
timing_source: Literal["whisper", "ctc"] = "whisper"
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> EditedWord
⋮----
class EditedSentence(BaseModel)
⋮----
id: int = Field(ge=0)
⋮----
text: str
words: list[EditedWord] = Field(default_factory=list)
⋮----
@model_validator(mode="after")
    def _check_bounds(self) -> EditedSentence
⋮----
class EditedTranscript(BaseModel)
⋮----
schema_version: Literal[1] = 1
origin: Literal["vf_cut", "fallback_asr"] = "vf_cut"
language: str = "pt"
source_video: str = Field(min_length=1)
edited_video: str = ""
fps_num: int = Field(gt=0)
fps_den: int = Field(gt=0)
width: int = Field(gt=0)
height: int = Field(gt=0)
edited_duration_sec: float = Field(ge=0.0)
sentences: list[EditedSentence] = Field(default_factory=list)
⋮----
class AssetEntry(BaseModel)
⋮----
asset_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
stage: Literal["captions", "broll", "motion", "audio", "shorts"]
kind: Literal["video", "image", "card", "audio", "music", "sfx", "subtitle"]
path: str = Field(min_length=1)
start_sec: float = Field(ge=0.0)
end_sec: float = Field(gt=0.0)
duration_sec: float = Field(gt=0.0)
z_hint: int = Field(default=10, ge=0, le=50)
has_alpha: bool = False
provider: str = "local"
creator: str = ""
license: str = "unknown"
license_version: str = ""
source_url: str = ""
approved: bool = True
screen_zone: Literal[
meta: dict[str, Any] = Field(default_factory=dict)
⋮----
@model_validator(mode="after")
    def _check_range(self) -> AssetEntry
⋮----
class StageManifest(BaseModel)
⋮----
base_video: str = Field(min_length=1)
assets: list[AssetEntry] = Field(default_factory=list)
kdenlive_path: str = ""
preview_path: str = ""
created_at_utc: str = Field(min_length=1)
⋮----
class JobState(BaseModel)
⋮----
job_id: str = Field(min_length=1)
project_dir: str = Field(min_length=1)
⋮----
base_video: str = ""
base_timeline_path: str = ""
edited_transcript_path: str = ""
source_transcript_path: str = ""
audio_envelope_path: str = ""
scene_map_path: str = ""
channel_profile: str = ""
hide_v1: bool = False
text_corrections: dict[str, str] = Field(default_factory=dict)
glossary: list[str] = Field(default_factory=list)
cut_aligned_words_path: str = ""
⋮----
completed_stages: list[str] = Field(default_factory=list)
skipped_stages: list[str] = Field(default_factory=list)
stale_stages: list[str] = Field(default_factory=list)
layout_version: int = 1
video_fingerprint: str = ""
manifests: dict[str, str] = Field(default_factory=dict)
⋮----
class AudioEnvelope(BaseModel)
⋮----
"""Edited-timeline RMS envelope shared via the JobState bus."""
⋮----
sample_rate: int = 16000
hop_ms: int = 10
noise_floor_db: float = -55.0
rms_db_10ms: list[float] = Field(default_factory=list)
⋮----
def _resolve_bus_path(job: JobState, raw: str) -> Path
⋮----
path = Path(raw).expanduser()
⋮----
"""Load the edited audio envelope referenced by a job, if any.

    Accepts a ``JobState``, a path to a job-state JSON or a direct
    path to an envelope JSON. Returns ``None`` when the bus field is
    empty or the file does not exist (never raises).
    """
⋮----
target = _resolve_bus_path(source, source.audio_envelope_path)
⋮----
path = Path(source).expanduser()
⋮----
payload = json.loads(path.read_text(encoding="utf-8-sig"))
⋮----
job = JobState.model_validate(payload)
⋮----
class ReviewItem(BaseModel)
⋮----
kind: Literal["video", "image", "audio", "card"]
local_path: str = Field(min_length=1)
⋮----
spoken_context: str = ""
title: str = ""
note: str = ""
⋮----
license: str = ""
⋮----
provider: str = ""
⋮----
motion: str = ""
slot_index: int = Field(default=-1)
candidate_id: str = ""
anchor_word: str = ""
anchor_word_sec: float | None = None
covered_text: str = ""
alternatives: list[dict[str, Any]] = Field(default_factory=list)
⋮----
@model_validator(mode="after")
    def _check_source_url(self) -> ReviewItem
⋮----
class KdenliveGuide(BaseModel)
⋮----
"""Native Kdenlive timeline guide marker."""
⋮----
pos: int = Field(ge=0)
comment: str = Field(min_length=1)
type: int = Field(default=0, ge=0, le=8)
⋮----
target = Path(path)
⋮----
payload = (
temporary = target.with_name(
⋮----
def read_json_model(path: Path, model_cls: type[T]) -> T
⋮----
text = Path(path).read_text(encoding="utf-8-sig")
````

## File: vf-motion/src/vf_motion/mcp_server.py
````python
"""FastMCP server for Web Animation motion graphics."""
⋮----
mcp = FastMCP("vf-motion", version=__version__)
⋮----
_TEMPLATE_KINDS: tuple[MotionTemplateKind, ...] = tuple(
⋮----
)  # type: ignore[assignment]
⋮----
_FIX_HINTS = {
⋮----
def _error_code(exc: Exception) -> str
⋮----
message = str(exc)
⋮----
def _tool_error(fn: Callable[..., Any], exc: Exception) -> dict[str, Any]
⋮----
code = _error_code(exc)
⋮----
def tool_guard(fn: Callable[..., Any]) -> Callable[..., Any]
⋮----
signature = inspect.signature(fn)
⋮----
@wraps(fn)
    def guarded(*args: Any, **kwargs: Any) -> dict[str, Any]
⋮----
guarded.__signature__ = signature  # type: ignore[attr-defined]
⋮----
def _frei0r_corners_ok(melt: Path | None) -> bool
⋮----
completed = subprocess.run(
⋮----
def _health_payload(smoke_matte: bool = False) -> dict[str, Any]
⋮----
ffmpeg: str | None = None
ffprobe: str | None = None
nvenc_payload: dict[str, object] | None = None
⋮----
ffmpeg = find_ffmpeg()
⋮----
ffprobe = find_ffprobe()
⋮----
nvenc_payload = asdict(probe_nvenc())
⋮----
melt = find_melt()
browser = find_windows_browser()
matte_report = matte_health_check(smoke_test=smoke_matte)
⋮----
def run_self_check() -> dict[str, Any]
⋮----
"""Return the health payload used by installers and setup_local."""
⋮----
"""Report FFmpeg, melt, NVENC, browser, Playwright and matte."""
⋮----
@tool_guard
def motion_templates_impl() -> dict[str, Any]
⋮----
"""List the sixteen Web Animation templates and example parameters."""
templates = list_templates()
⋮----
@mcp.tool
def motion_templates() -> dict[str, Any]
⋮----
"""Locate a word/phrase in the job transcript exactly."""
transcript = load_job_transcript(job_state_path)
⋮----
matches = locate_phrase(
⋮----
"""Render one transparent WebM graphic asset."""
⋮----
spec = MotionGraphicSpec(
⋮----
template=template,  # type: ignore[arg-type]
⋮----
safe_name = (
output = Path(output_dir)
⋮----
dest = output / f"{safe_name}.webm"
html_content = render_template(
probe = render_html_alpha_webm(
⋮----
"""Capture a scrolling web page to MP4 via local Edge/Chrome."""
spec = WebScrollSpec(
⋮----
dest = output / f"{safe_name}.mp4"
probe = capture_web_scroll_mp4(
⋮----
def _resolve_from(base: Path, raw: str) -> Path
⋮----
path = Path(raw).expanduser()
⋮----
broll_manifest: StageManifest | None = None
motion_manifest: StageManifest | None = None
⋮----
job_path = Path(job_state_path).expanduser()
job = read_json_model(job_path, JobState)
raw = transcript_path or job.edited_transcript_path
⋮----
path = _resolve_from(job_path.parent, raw)
⋮----
transcript = read_json_model(path, EditedTranscript)
⋮----
broll_raw = job.manifests.get("broll")
⋮----
broll_path = _resolve_from(job_path.parent, broll_raw)
⋮----
broll_manifest = read_json_model(
⋮----
broll_manifest = None
motion_raw = job.manifests.get("motion")
⋮----
motion_path = _resolve_from(job_path.parent, motion_raw)
⋮----
motion_manifest = read_json_model(
⋮----
motion_manifest = None
⋮----
video = Path(video_path).expanduser().resolve()
⋮----
"""Suggest semantic V1 camera effects, avoiding B-roll and WebMs."""
⋮----
base_timeline = None
⋮----
_job = read_json_model(
base_timeline = _load_base(
except Exception:  # noqa: BLE001 - snap is best-effort here
⋮----
_profile = resolve_job_profile(job_state_path or None)
⋮----
effective_mode = mode or _profile.camera_fx_mode or "semantic"
effective_allowed = allowed_effects
⋮----
effective_allowed = list(_profile.camera_fx_styles)
_occupancy = None
⋮----
_occupancy = load_timeline_occupancy(
except Exception:  # noqa: BLE001 - occupancy is best-effort
⋮----
suggestions = suggest_camera_fx(
⋮----
allowed_effects=effective_allowed,  # type: ignore[arg-type]
⋮----
"""Suggest semantic V1 camera effects, avoiding B-roll and WebMs.

    ``max_effects=0`` usa a cota proporcional automática; gatilhos
    somente em ênfases semânticas reais (hook, pivô, métrica com
    unidade, pergunta direta, fechamento). ``mode`` aceita
    ``semantic`` (default do perfil), ``hybrid`` ou ``cadence``;
    ``allowed_effects`` restringe os efeitos emitidos;
    ``allow_cadence_fill=False`` desliga os preenchimentos periódicos.
    """
⋮----
"""Apply motion items to a cumulative Kdenlive project."""
result = apply_motion_project(
⋮----
"""Apply motion items to a cumulative Kdenlive project.

    Cada item tem ``kind`` (graphic, perspective_25d, text_behind,
    web_scroll, camera_fx), ``start_sec``/``end_sec`` e ``asset_id``
    opcional (auto g01/persp01/tb01). ``graphic`` aceita ``template``
    com ``params`` (ex.: kpi_counter com ``value_to`` float) ou
    ``local_path`` de WebM pré-renderizado com alfa; ``anchor_text``
    sincroniza o início à palavra falada e
    ``enforce_reading_time`` garante o tempo mínimo de leitura.
    ``perspective_25d`` usa ``preset`` tilt_left/tilt_right (ou
    ``corners`` custom) com ``local_path``.
    """
⋮----
@tool_guard
def motion_status_impl(output_dir: str) -> dict[str, Any]
⋮----
"""Report a motion apply job (running or persisted result)."""
⋮----
@mcp.tool
def motion_status(output_dir: str) -> dict[str, Any]
⋮----
@tool_guard
def motion_cancel_impl(output_dir: str) -> dict[str, Any]
⋮----
"""Cancel a running motion apply job in this output directory."""
⋮----
"""Reapply reviewed motion placements and refresh downstream."""
⋮----
@mcp.tool
def motion_cancel(output_dir: str) -> dict[str, Any]
⋮----
"""Render a motion .kdenlive to MP4 explicitly via melt."""
result = render_motion_kdenlive(
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-motion-mcp")
⋮----
args = parser.parse_args(argv)
⋮----
payload = run_self_check()
````

## File: recipes/shorts.md
````markdown
# Shorts — `/shorts`

Três Shorts 9:16 distintos a partir do vídeo longo, sem MP4 automático.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/shorts` ou peça *"corta 3 shorts do vídeo na pasta raiz"*.

## Fluxo

1. Se ainda não houver job do vídeo longo, rode `/decupar` (receita
   `vf-cut`) para obter `job_state_path`, `BaseTimeline` e
   `EditedTranscript`. No plano final do vídeo longo, use
   `align_scope="all_kept"` para o `aligned_words.json` propagado
   aos Shorts cobrir todos os clipes mantidos. Com
   `scene_map.json` no job (de `vf-core scene-map`), o tracking
   reutiliza as medições de rosto/tela sem re-rodar OpenCV.
2. `shorts_health` → `shorts_suggest_hooks(max_hooks=5)` e escolha
   **3 ganchos distintos** (se o vídeo for curto demais para 3 janelas sem
   sobreposição, avise explicitamente e gere quantas couberem). Com
   `scene_map.json` no job, os hooks expõem `has_face_ratio`,
   `pip_corner_ratio` e `screen_recording_ratio`: evite hooks com
   `pip_corner_risk_avoid_full_face_or_split` (PiP de canto) —
   prefira apresentador centralizado (`full_face`) ou trecho de
   tela (`screen_speaker_split`).
3. Crie os três projetos com `shorts_create` usando
   `generate_qa_sheet=True` (cada Short gera seu
   `qa_contact_sheet.png` vertical 9:16):
   - `short_01/short_01.kdenlive` com `layout="full_face"`;
   - `short_02/short_02.kdenlive` com `layout="split_screen"` **sem**
     `bottom_media_paths`: o `shorts_create(layout="split_screen")`
     carrega automaticamente os B-rolls aprovados do `broll.json` do
     `job_state` pai (sem montar caminhos manuais; `bottom_media_path`/
     `bottom_media_paths` explícitos continuam respeitados), usando um ou
     vários B-rolls da etapa de vídeo longo (`.mp4` ou `.mkv`;
     `bottom_fit_mode="cover"`, metade inferior 100% preenchida);
   - `short_03/short_03.kdenlive` com `layout="screen_speaker_split"`
     (V1 em close-up fechado no rosto do apresentador via `qtblend`
     puro, sem `avfilter.crop`; V2 com a tela em zoom em clipes `.mkv`
     1080×960 pré-cortados longe da facecam — zero vazamento do
     apresentador; com `bottom_media_path` explícito,
     `bottom_fit_mode="blur_bg"` compõe fundo desfocado quando a mídia
     inferior não for 16:9). Com `scene_map`, só segmentos de tela
     (`screen_frac >= 0.35`) são espelhados e os segmentos de
     apresentador full viram `full_face` em tela cheia na V1 (sem
     duplicar a apresentadora em cima e embaixo); sem `bottom_media_path`
     e sem `scene_map`, a V2 prepara um `.mkv` de tela por segmento.
   Os layouts `full_face` e `split_screen` usam `compute_safe_face_crop`:
   100% da caixa facial (`bw`/`bh`) dentro do crop, sem corte na borda;
   no `screen_speaker_split`, o close-up `qtblend` da V1 centraliza a
   caixa facial.
   Confira `tracking_method`/`speaker_cx_median`/`warnings` de cada um
   (`face_tracking_fallback_centered` quando centrado; `speaker_x_hint`
   força `manual_hint`) e o diagnóstico `segment_tracking`
   (`reason`, `mean_luma`, `frames_decoded`, `suggested_speaker_x_hint`).
4. Para cada Short, rode `captions_generate(..., caption_mode="full",
   preset="opus_punch", align_words="auto", caption_size="grande",
   caption_position="lower_third"` e, opcionalmente,
   `theme="bernardes_ai"` ou `channel_profile="bernardes_ai"`) sobre o
   `job_state_path`
   daquele Short (reusa o alinhamento CTC propagado pelo
   `vf-shorts` — confira `reused_cut_alignments >= 1`), atualizando
   cada `short_0X.kdenlive` **no lugar** (in-place) com legendas 9:16.

5. **QA pós-legenda**: rode `vf-core qa-sheet
   <pasta-do-short>/short_XX.kdenlive --output-dir
   <pasta-do-short> --job-state <job_state_path>` (grid multi-frame
   9:16 com legendas e enquadramento em
   `_dados/relatorios/qa_contact_sheet.png`) e inspecione
   visualmente antes do relatório, conferindo 6+ quadros cobrindo
   início, meio e fim do Short (não só os primeiros segundos).

## Entrega

Mostre os 3 caminhos `.kdenlive` (`short_01`, `short_02`, `short_03`),
seus `SHORTS_UPLOAD.md` (título/descrição/hashtags prontos)
e os `qa_contact_sheet.png` de cada um (**inspecione visualmente**
cada contact sheet antes do relatório),
layout e janela de cada um, e só então pergunte se quer render opt-in via
`shorts_render`. Nenhum `.mp4` é gerado automaticamente.

## Organização final

Antes de organizar, rode `vf-core organize-output <pasta-de-saida> --dry-run`
para conferir `would_move`/`kept_root`/`protected_skipped`; **nunca** rode
`organize-output` na pasta raiz do workspace. Depois rode
`vf-core organize-output <pasta-de-saida>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png` (apresentador
centralizado nos Shorts) antes do relatório. Para o cache compartilhado,
`vf-cut reuse-or-status <video>` e `vf-core cache-status <video>` mostram o
reuso sem rodar Whisper de novo; rode `vf-core cache-prune <dir-do-cache>`
para expirar entradas antigas/excedentes do `_vf_cache/`.

`audio_apply`, `broll_apply`, `motion_apply` e `captions_generate` herdam automaticamente o `short_XX.kdenlive` do `JobState` do Short (sem exigir `project_name`). A rotação de `bottom_media_paths` é proporcional automática (janela de 4–6 s; cada mídia é preparada uma vez e reutilizada nos loops; mídia não exibida gera o warning `short_bottom_media_unused`).

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: vf-audio/src/vf_audio/mcp_server.py
````python
"""FastMCP server for free music/SFX and Kdenlive audio projects."""
⋮----
mcp = FastMCP("vf-audio", version=__version__)
⋮----
_FIX_HINTS = {
⋮----
def _error_code(exc: Exception) -> str
⋮----
message = str(exc)
⋮----
def _tool_error(fn: Callable[..., Any], exc: Exception) -> dict[str, Any]
⋮----
code = _error_code(exc)
⋮----
def tool_guard(fn: Callable[..., Any]) -> Callable[..., Any]
⋮----
signature = inspect.signature(fn)
⋮----
@wraps(fn)
    def guarded(*args: Any, **kwargs: Any) -> dict[str, Any]
⋮----
guarded.__signature__ = signature  # type: ignore[attr-defined]
⋮----
def _approved_media_health() -> dict[str, Any]
⋮----
def _health_payload() -> dict[str, Any]
⋮----
ffmpeg: str | None = None
ffprobe: str | None = None
nvenc_payload: dict[str, object] | None = None
⋮----
ffmpeg = find_ffmpeg()
⋮----
ffprobe = find_ffprobe()
⋮----
nvenc_payload = asdict(probe_nvenc())
⋮----
melt = find_melt()
provider_status = providers_status()
keyed = [
keyless = [
capability_summary = {
⋮----
def run_self_check() -> dict[str, Any]
⋮----
"""Return the health payload used by installers and setup_local."""
⋮----
def _resolve_from(base: Path, raw: str) -> Path
⋮----
path = Path(raw).expanduser()
⋮----
job_path = Path(job_state_path).expanduser()
job = read_json_model(job_path, JobState)
raw = transcript_path or job.edited_transcript_path
⋮----
path = _resolve_from(job_path.parent, raw)
⋮----
transcript = read_json_model(path, EditedTranscript)
⋮----
video = Path(video_path).expanduser().resolve()
⋮----
source = _resolve_from(
⋮----
raw = job.manifests.get(stage)
⋮----
project_root = resolve_project_root(job_path)
search_dirs = [
captions_raw = job.manifests.get("captions")
⋮----
manifest_path = _resolve_from(job_path.parent, captions_raw)
⋮----
candidates: list[Path] = []
_seen: set[str] = set()
⋮----
_candidate = _dir / _name
_key = str(_candidate)
⋮----
@tool_guard
def audio_health_impl(work_dir: str = "") -> dict[str, Any]
⋮----
"""Report FFmpeg, melt, NVENC, providers and package versions."""
⋮----
@mcp.tool
def audio_health(work_dir: str = "") -> dict[str, Any]
⋮----
"""Suggest one music bed plus spaced SFX cues from the timeline."""
⋮----
_profile = resolve_job_profile(
occupancy = (
cues = suggest_audio_cues(
⋮----
cues = [cue for cue in cues if cue.kind != "music"]
⋮----
cues = [cue for cue in cues if cue.kind != "sfx"]
⋮----
"""Search free providers in cascade and download valid audio."""
effective_min = min_duration_sec
effective_local = local_audio_dir
⋮----
_profile = resolve_job_profile(job_state_path)
⋮----
effective_min = _profile.music_min_duration_sec
⋮----
effective_local = (
⋮----
"""Search several music/SFX queries in parallel sharing one catalog."""
⋮----
catalog_path = Path(output_dir) / "audio_catalog.json"
serialized_results: list[dict[str, Any]] = []
⋮----
serialized_candidates = [
⋮----
"""Apply dialogue gain, ducked music and SFX without generating MP4."""
result = apply_audio_project(
⋮----
voice_polish=voice_polish,  # type: ignore[arg-type]
ducking_mode=ducking_mode,  # type: ignore[arg-type]
⋮----
"""Apply dialogue gain, ducked music and SFX without generating MP4.

    ``music``/``music_tracks`` são ``MusicPlacement`` (``asset_id``
    opcional: derivado de ``candidate_id``, do stem de ``local_path``
    ou ``music_XX``) e ``sfx`` são ``SfxPlacement``
    (``at_sec``/``max_duration_sec``/``category``); ``candidate_id``
    puro resolve ``local_path`` e créditos via ``audio_catalog.json``.
    """
⋮----
@tool_guard
def audio_cleanup_unused_impl(output_dir: str) -> dict[str, Any]
⋮----
"""Remove unreferenced downloads from ``audio_pool/``."""
⋮----
@mcp.tool
def audio_cleanup_unused(output_dir: str) -> dict[str, Any]
⋮----
"""Render an audio .kdenlive to MP4 explicitly via melt."""
result = render_audio_kdenlive(
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-audio-mcp")
⋮----
args = parser.parse_args(argv)
⋮----
payload = run_self_check()
````

## File: vf-audio/src/vf_audio/providers.py
````python
"""Free music/SFX provider cascade with keyless fallbacks and WAV prep."""
⋮----
USER_AGENT = (
HTTP_TIMEOUT_SEC = 20.0
MAX_SFX_DURATION_SEC = 45.0
SFX_MAX_SOURCE_DURATION_SEC = 3.5
SFX_TRIM_FALLBACK_MAX_SEC = 12.0
_SFX_REJECT_TERMS = (
SFX_TRIM_MAX_SEC = 2.5
MIN_MUSIC_DURATION_SEC = 10.0
RETRY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
RETRY_DELAYS = (0.4, 1.2)
_VOCAL_BLOCKLIST = frozenset(
_SFX_WEATHER_BLOCKLIST = ("wind", "snow", "rain", "storm", "sonification")
_WHOOSH_SYNONYMS = {
_SFX_SPEECH_BLOCKLIST = (
AUDIO_EXTENSIONS = {".mp3", ".ogg", ".wav", ".flac", ".m4a"}
OPENVERSE_AUDIO_API = "https://api.openverse.org/v1/audio/"
WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
⋮----
def providers_status() -> dict[str, Any]
⋮----
"""Report optional API keys and keyless/local provider availability."""
⋮----
text = " ".join(str(raw or "").upper().split())
⋮----
label = "Public Domain" if "PUBLIC DOMAIN" in text else "CC0"
⋮----
slug_match = re.search(r"/LICENSES/([A-Z0-9-]+)", text)
⋮----
slug = slug_match.group(1)
⋮----
def _duration_acceptable(kind: AudioKind, duration_sec: float) -> bool
⋮----
folded = " ".join(str(field or "") for field in fields).casefold()
⋮----
def _is_rejected_sfx(*fields: str) -> bool
⋮----
classified = _classify_license(
⋮----
delays = list(RETRY_DELAYS if retry_delays is None else retry_delays)
⋮----
request_kwargs: dict[str, Any] = {
⋮----
response = client.get(url, **request_kwargs)
⋮----
response = _request_with_retry(
⋮----
def _clean_source_url(value: object) -> str
⋮----
text = str(value or "").strip()
⋮----
def _license_version_from_text(raw: object) -> str
⋮----
match = re.search(r"(\d+\.\d+)", str(raw or ""))
⋮----
def _clean_creator(raw: object) -> str
⋮----
raw = ", ".join(str(item) for item in raw if str(item).strip())
text = re.sub(r"<[^>]+>", " ", str(raw or ""))
text = " ".join(html.unescape(text).split())
⋮----
def _is_vocal_title(title: str) -> bool
⋮----
folded = unicodedata.normalize("NFKD", title.casefold())
folded = "".join(
tokens = set(re.findall(r"[a-z0-9]+", folded))
⋮----
def _safe_stem(value: str) -> str
⋮----
stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-_")
⋮----
key = os.environ.get("FREESOUND_API_KEY", "")
⋮----
payload = _get_json(
candidates: list[AudioCandidate] = []
⋮----
previews = item.get("previews") or {}
download_url = previews.get("preview-hq-mp3")
⋮----
candidate = _online_candidate(
⋮----
client_id = os.environ.get("JAMENDO_CLIENT_ID", "")
⋮----
allowed = item.get("audiodownload_allowed")
⋮----
download_url = str(item["audiodownload"])
⋮----
download_url = str(item.get("audio") or "")
⋮----
raw_license = (
⋮----
download_url = item.get("url")
⋮----
pages = (payload.get("query") or {}).get("pages") or {}
⋮----
infos = page.get("imageinfo") or []
⋮----
info = infos[0]
mime = str(info.get("mime") or "")
download_url = info.get("url")
⋮----
metadata = info.get("extmetadata") or {}
⋮----
def _parse_ia_duration(raw: object) -> float
⋮----
text = str(raw).strip()
⋮----
total = 0.0
⋮----
total = total * 60.0 + float(part)
⋮----
docs = ((payload.get("response") or {}).get("docs") or [])[:limit]
⋮----
identifier = str(doc.get("identifier") or "")
⋮----
metadata_payload = _get_json(
metadata = metadata_payload.get("metadata") or {}
files = metadata_payload.get("files") or []
audio_files = [
⋮----
def _size(entry: dict[str, Any]) -> int
⋮----
mp3_files = [
pool = mp3_files or audio_files
chosen = max(pool, key=_size)
filename = str(chosen.get("name") or "")
⋮----
download_url = (
⋮----
duration_sec = _parse_ia_duration(
⋮----
root = Path(local_audio_dir).expanduser()
⋮----
collected: list[AudioCandidate] = []
⋮----
parent_name = path.parent.name.casefold()
⋮----
probe = probe_media(path)
⋮----
tokens = [
matching = [
pool = matching if matching else collected
⋮----
ffmpeg = find_ffmpeg()
⋮----
"""First 10 ms frame ≥ noise floor (10th pct) + 12 dB, in seconds."""
⋮----
frame = max(1, int(round(sample_rate * 0.010)))
usable = (audio.size // frame) * frame
⋮----
frames = audio[:usable].astype(np.float64).reshape(-1, frame)
rms = np.sqrt(np.mean(frames * frames, axis=1))
db = np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -80.0)
floor_db = float(np.percentile(db, 10))
hits = np.flatnonzero(db >= floor_db + 12.0)
⋮----
"""Cut the first burst ([onset−0,05, onset+trim]) with 0,08 s fade-out."""
⋮----
onset = _first_burst_onset_sec(audio, sample_rate)
⋮----
start_sec = max(0.0, onset - 0.05)
end_sec = onset + float(trim_sfx_max_sec)
duration_sec = max(0.05, end_sec - start_sec)
fade_start = max(0.0, duration_sec - 0.08)
⋮----
"""Convert valid audio to atomic PCM16 48 kHz stereo WAV.

    Long SFX (15–45 s) with ``kind="sfx"`` are trimmed to the first
    RMS burst (≤ ``trim_sfx_max_sec``); pure-silence SFX are rejected.
    """
source = Path(source_path).expanduser()
⋮----
dest = Path(dest_wav_path).expanduser()
⋮----
dest = dest.with_suffix(".wav")
⋮----
source_duration = float(probe_media(source).duration_sec)
⋮----
source_duration = 60.0
timeout_sec = compute_task_timeout(
temporary = dest.with_name(
⋮----
intermediate = dest.with_name(
⋮----
probe = probe_media(temporary)
⋮----
trimmed = dest.with_name(
⋮----
def _audio_suffix(url: str) -> str
⋮----
suffix = Path(url.split("?", 1)[0]).suffix.lower()
⋮----
"""Shared downloads dir when a shared cache is active."""
⋮----
"""First non-empty cached download for ``safe_id``, if any."""
⋮----
dest = downloads_dir / f"{safe_id}.wav"
temporary = downloads_dir / f".{safe_id}.{uuid4().hex}.tmp"
⋮----
pool_dir = Path(output_dir) / "audio_pool"
⋮----
stem = _safe_stem(candidate.candidate_id)
dest = pool_dir / f"{stem}.wav"
cached = _cached_download(downloads_dir, stem)
⋮----
probe = probe_media(dest)
⋮----
raw_temp = pool_dir / (
download_timeout = compute_task_timeout(
⋮----
validated = candidate.model_copy(
⋮----
_VOCAL_TERMS = _VOCAL_BLOCKLIST
⋮----
_COVERR_MUSIC_UNAVAILABLE = False
⋮----
def _set_coverr_music_unavailable() -> None
⋮----
_COVERR_MUSIC_UNAVAILABLE = True
⋮----
key = os.environ.get("COVERR_API_KEY", "")
⋮----
items = payload
⋮----
items = (
⋮----
items = []
⋮----
title = str(item.get("title") or item.get("name") or query)
tags = item.get("tags") or []
tag_text = (
description = str(item.get("description") or "")
⋮----
download_url = ""
⋮----
value = item.get(field)
⋮----
download_url = value
⋮----
creator_raw = (
raw_license = item.get("license") or "CC0"
⋮----
status = (
⋮----
default = [
⋮----
default = ["local", *default]
⋮----
ordered: list[str] = []
⋮----
catalog_path = Path(output_dir) / "audio_catalog.json"
catalog: dict[str, Any] = {}
⋮----
existing = json.loads(
⋮----
existing = None
⋮----
catalog = existing
⋮----
temporary = catalog_path.with_name(
⋮----
def _norm(value: str) -> str
⋮----
_AUDIO_POOL_DELETION_EXTENSIONS = frozenset(
⋮----
def cleanup_unused_audio_pool(output_dir: Path) -> dict[str, Any]
⋮----
"""Delete unreferenced audio files from ``audio_pool/``.

    Fails closed when ``manifests/audio.json`` is missing. Only audio
    extensions are ever considered for deletion; JSON/HTML/TXT
    metadata (``progress*.json``, catalogs, reports) is never touched.
    """
output = Path(output_dir)
manifest_path = next(
⋮----
payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
referenced_paths: set[str] = set()
referenced_names: set[str] = set()
⋮----
def _add_reference(raw: object) -> None
⋮----
resolved = Path(raw).expanduser()
⋮----
resolved = output / resolved
⋮----
assets = payload.get("assets") if isinstance(payload, dict) else None
⋮----
meta = payload.get("meta") if isinstance(payload, dict) else None
⋮----
pool_dir = output / "audio_pool"
removed: list[str] = []
_pool_dirs = [pool_dir, output / "_dados" / "assets" / "audio"]
⋮----
"""Ranked candidates from the approved-media folder."""
files = list_approved_media(
⋮----
def _score(path: Path) -> int
⋮----
haystack = f"{path.parent.name} {path.stem}".casefold()
⋮----
ranked = sorted(files, key=lambda p: (-_score(p), str(p)))
⋮----
suffix_hash = hashlib.sha1(
⋮----
"""Cascade free providers, download valid audio and return warnings."""
⋮----
query = query.strip()
⋮----
resolved_min_duration = (
sfx_max_duration = (
order = _provider_order(
⋮----
results: list[AudioCandidate] = []
warnings: list[str] = []
⋮----
_approved = _approved_audio_candidates(
⋮----
results = _approved[:limit]
⋮----
cache = (
sfx_long_filtered = {"value": False}
deferred_sfx: list[tuple[str, AudioCandidate, str]] = []
cache_key = "|".join(
⋮----
cached_items = cache.get("audio", cache_key)
⋮----
restored: list[AudioCandidate] = []
cache_valid = True
⋮----
restored_candidate = (
except Exception:  # noqa: BLE001 - stale cache refetches
cache_valid = False
⋮----
def collect(effective_query: str, client: httpx.Client) -> None
⋮----
provider_query = effective_query
⋮----
provider_query = f"{effective_query} instrumental"
⋮----
remaining = limit - len(results)
⋮----
candidates = _local_candidates(
⋮----
candidates = _freesound_candidates(
⋮----
candidates = []
⋮----
candidates = _search_coverr_music(
⋮----
candidates = _jamendo_candidates(
⋮----
candidates = _openverse_candidates(
⋮----
candidates = _archive_candidates(
⋮----
candidates = _wikimedia_candidates(
⋮----
validated = _download_prepared(
⋮----
validated = validated.model_copy(
⋮----
client_ctx = (
⋮----
known = {
fallback_tokens = list(known) or tokens[:1]
family_token = next(
⋮----
before = len(results)
⋮----
folded_query = query.casefold()
matched: list[str] = []
⋮----
terms = [category, *spec["queries"]]
⋮----
_trim_warned = False
⋮----
_trim_warned = True
⋮----
_validated = _download_prepared(
⋮----
_validated = _validated.model_copy(
⋮----
long_tracks = [
⋮----
results = long_tracks
⋮----
results = sorted(
⋮----
"""Run music/SFX searches in parallel and persist one catalog.

    ``queries`` accepts strings or dicts with ``query`` (or ``category``)
    and optional ``kind``, ``limit``, ``providers``, ``local_audio_dir``,
    ``allow_attribution``, ``allow_vocals``, ``min_duration_sec`` and
    ``max_duration_sec``.
    """
⋮----
parsed: list[dict[str, Any]] = []
⋮----
raw_query = (
entry_kind = entry.get("kind") or kind
⋮----
entry_kind = "sfx"
⋮----
query = str(item["query"])
⋮----
workers = max(1, min(int(max_workers), len(parsed)))
results_models: list[tuple[list[AudioCandidate], list[str]]] = [
⋮----
futures = {
⋮----
all_candidates: list[AudioCandidate] = []
⋮----
results_by_query: list[dict[str, Any]] = []
all_warnings: list[str] = []
````

## File: vf-audio/tests/test_audio_phase1_providers.py
````python
ROOT = Path(__file__).resolve().parents[1]
_ALLOWED_THIRD_PARTY = {"fastmcp", "httpx", "numpy", "pydantic", "vf_core"}
⋮----
ffmpeg = find_ffmpeg()
⋮----
def _clear_keys(monkeypatch: pytest.MonkeyPatch) -> None
⋮----
def test_audio_isolated_and_no_procedural_synthesis() -> None
⋮----
source_dir = Path(vf_audio.__file__).parent
combined = ""
⋮----
text = path.read_text(encoding="utf-8")
⋮----
tree = ast.parse(text)
⋮----
modules: list[str] = []
⋮----
modules = [alias.name for alias in node.names]
⋮----
modules = [node.module]
⋮----
top = module.split(".", 1)[0]
⋮----
folded = combined.casefold()
⋮----
pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
⋮----
def test_audio_models_validation() -> None
⋮----
music = MusicPlacement(
⋮----
sfx = SfxPlacement(
⋮----
cue = AudioCueSuggestion(
⋮----
def test_providers_status_keyless(monkeypatch: pytest.MonkeyPatch) -> None
⋮----
status = providers_status()
⋮----
configured = providers_status()
⋮----
short_bytes = _tone_bytes(tmp_path, "short.mp3", seconds=2.0)
⋮----
def openverse_ok(request: httpx.Request) -> httpx.Response
⋮----
url = str(request.url)
⋮----
probe = probe_media(candidates[0].local_path)
⋮----
def failing_then_wikimedia(request: httpx.Request) -> httpx.Response
⋮----
short_bytes = _tone_bytes(tmp_path, "fs.mp3", seconds=2.0)
⋮----
def handler(request: httpx.Request) -> httpx.Response
⋮----
short_bytes = _tone_bytes(tmp_path, "fb.mp3", seconds=2.0)
⋮----
long_bytes = _tone_bytes(tmp_path, "long.mp3", seconds=11.0, freq=220)
⋮----
media = tmp_path / "media"
music = _make_tone(
⋮----
sfx = _make_tone(
⋮----
output = tmp_path / "out"
⋮----
leftovers = [
⋮----
source = _make_tone(
dest = tmp_path / "prepared.wav"
⋮----
normalized_dest = tmp_path / "normalized.wav"
⋮----
corrupt = tmp_path / "corrupt.mp3"
⋮----
bad_dest = tmp_path / "bad.wav"
⋮----
short_bytes = _tone_bytes(tmp_path, "ua.mp3", seconds=2.0)
seen_headers: list[dict[str, str]] = []
⋮----
user_agent = headers.get("user-agent", "")
⋮----
short_bytes = _tone_bytes(tmp_path, "ia.mp3", seconds=2.0)
⋮----
query = request.url.params.get("q", "")
⋮----
music_bytes = _tone_bytes(tmp_path, "music.mp3", seconds=12.0)
calls = {"openverse": 0}
⋮----
music_bytes = _tone_bytes(tmp_path, "bed.mp3", seconds=12.0)
⋮----
def write_wav(path: Path, bursts: list[tuple[int, int]]) -> Path
⋮----
sample_rate = 48000
total = 22 * sample_rate
samples = bytearray(total * 2)
⋮----
value = int(16000 * (1 if index % 2 == 0 else -1))
⋮----
burst_source = write_wav(tmp_path / "burst.wav", [(10, 12)])
dest = tmp_path / "trimmed.wav"
⋮----
silence_source = write_wav(tmp_path / "silence.wav", [])
⋮----
tone_bytes = _tone_bytes(tmp_path, "whoosh.mp3", seconds=1.0)
⋮----
catalog = json.loads(
⋮----
entry = catalog["openverse-clean1"]
⋮----
def test_placement_requires_local_path_or_candidate() -> None
⋮----
by_candidate = SfxPlacement(
⋮----
empty_dir = tmp_path / "empty media"
⋮----
def test_whoosh_weather_titles_blocked(tmp_path: Path) -> None
⋮----
def test_cleanup_unused_audio_pool(tmp_path: Path) -> None
⋮----
output = tmp_path / "cleanup out"
pool = output / "audio_pool"
⋮----
manifests_dir = output / "manifests"
⋮----
result = cleanup_unused_audio_pool(output)
⋮----
output = tmp_path / "cleanup protected out"
⋮----
music_bytes = _tone_bytes(
calls = {"api": 0}
transport = _coverr_handler(music_bytes, calls)
⋮----
def test_coverr_sfx_only_warning(tmp_path: Path) -> None
⋮----
transport = httpx.MockTransport(handler)
⋮----
tone_bytes = _tone_bytes(tmp_path, "riser.mp3", seconds=2.0)
⋮----
long_tone = _make_tone(
⋮----
short_only = tmp_path / "short_only"
short = _make_tone(
⋮----
tone = _tone_bytes(tmp_path, "sfx_dl.mp3", seconds=duration)
⋮----
entry = catalog[candidates[0].candidate_id]
⋮----
handler = _sfx_openverse_handler(
⋮----
# v1.10 rescue: 7 s clean whoosh is accepted as trim fallback
# (<= 12 s) instead of being discarded.
⋮----
def test_search_sfx_reject_terms(tmp_path: Path) -> None
⋮----
def test_search_music_default_min_duration_is_60(tmp_path: Path) -> None
⋮----
# Default resolves to 60 s: no long track -> fallback warning,
# but the short track is still returned (existing fallback rule).
⋮----
tone = _tone_bytes(tmp_path, "dl.mp3", seconds=0.8)
calls = {"cdn": 0}
⋮----
shared = tmp_path / "shared"
⋮----
cached_files = list((shared / "downloads").glob("*.wav"))
⋮----
# Served from the shared downloads cache: no second HTTP fetch.
⋮----
downloads = shared / "downloads"
⋮----
(downloads / "openverse-ov-dl-1.wav").write_bytes(b"")  # corrupt/empty
tone = _tone_bytes(tmp_path, "dl2.mp3", seconds=0.8)
⋮----
approved = tmp_path / "approved" / "sfx"
⋮----
calls = {"total": 0}
⋮----
empty = tmp_path / "approved_empty"
⋮----
tone = _tone_bytes(tmp_path, "fb.mp3", seconds=0.8)
⋮----
approved = tmp_path / "approved" / "music"
⋮----
tone = _tone_bytes(tmp_path, "longwhoosh.mp3", seconds=6.0)
⋮----
tone = _tone_bytes(tmp_path, "bed12.mp3", seconds=12.0, freq=220)
⋮----
hits = {"count": 0}
⋮----
short_bytes = _tone_bytes(tmp_path, "pool_short.mp3", seconds=2.0)
⋮----
def make_handler(downloads: list[str])
⋮----
downloads1: list[str] = []
⋮----
downloads2: list[str] = []
⋮----
calls_after_first = calls["api"]
⋮----
catalog_path = tmp_path / "out2" / "audio_catalog.json"
⋮----
catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
⋮----
output = tmp_path / "cleanup case out"
⋮----
out = tmp_path / "proj"
state = out / "_dados" / "state"
⋮----
merged = _load_audio_catalogs([out])
⋮----
whoosh_bytes = _tone_bytes(
click_bytes = _tone_bytes(
⋮----
query = request.url.params.get("q", "").casefold()
⋮----
item = {
⋮----
output = tmp_path / "batch out"
⋮----
expected_ids = {
⋮----
keyless_bytes = _tone_bytes(
hits = {"coverr": 0, "wikimedia": 0}
⋮----
output = tmp_path / "coverr fallback out"
````

## File: vf-core/README.md
````markdown
# vf-core v1.20.0

Biblioteca compartilhada de primitivas de mídia, contratos de transcrição e
revisão para as ferramentas VF.

## Instalação e preparação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que sincroniza `vf-core[asr]`, `vf-cut[align]` e
`vf-captions[asr]`, valida os três e cria `TesteRapido/` com todos os MCPs.
Os bats deste pacote são wrappers de compatibilidade.

O `vf-core` é instalado e preparado separadamente do `vf-cut`.

1. **Instalar o core (uma única vez):**
   dê duplo clique em `instalar_vf_core.bat`.
   O script instala/valida `uv`, roda `uv sync --extra asr`, verifica
   FFmpeg/ffprobe e executa `vf-core health`.

2. **Preparar uma pasta de trabalho:**
   ```bat
   preparar_pasta_vf_core.bat "C:\Edicao\MeuProjetoCore"
   ```
   A pasta recebe `work/`, `output/`, `vf_core.json` e
   `VF_CORE_GUIDE.md`. O script não registra MCP e não altera
   `~/.config/opencode/`.

## Escopo

- Contratos Pydantic universais (`EditedTranscript`, `StageManifest`, `JobState`)
- FFmpeg/ffprobe seguros, NVENC, fontes isoladas, loudness e leitura WAV
- Transcrição dual `2C`, `review.html` e verificador visual de sincronia
- Temas de marca (`BrandTheme`), cache de busca 24 h, `dashboard.html`
  do projeto e limpeza de caches não referenciados
- CLI `vf-core`

## Comandos

```bash
vf-core health
vf-core check-transcript video.mp4 --transcript edited_transcript.json
vf-core themes
vf-core dashboard ./saida --job-state ./work/job_state.json
vf-core clean-cache ./saida --dry-run
vf-core validate-project ./saida/video_final.kdenlive --job-state ./work/job_state.json
vf-core qa-sheet ./saida/video_final.kdenlive --output-dir ./saida --job-state ./work/job_state.json --timeout 0
```

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
````

## File: vf-audio/tests/test_audio_phase3_kdenlive_e2e.py
````python
WIDTH = 1280
HEIGHT = 720
FPS = 30
⋮----
ffmpeg = find_ffmpeg()
⋮----
audio_input = [
audio_filter = [
⋮----
audio_filter = []
⋮----
def _transcript(video: Path) -> EditedTranscript
⋮----
words = [
⋮----
def _write_ass(path: Path) -> Path
⋮----
work = tmp_path / "job"
⋮----
frames = 180
clip = KdenliveClipItem(
base = BaseTimeline(
base_path = work / "base_timeline.json"
⋮----
transcript_path = work / "edited_transcript.json"
⋮----
manifests: dict[str, str] = {}
completed = ["cut"]
⋮----
ass_path = _write_ass(work / "captions.ass")
captions = StageManifest(
captions_path = work / "manifests" / "captions.json"
⋮----
broll_file = work / "broll_dummy.mp4"
⋮----
broll = StageManifest(
broll_path = work / "manifests" / "broll.json"
⋮----
manifests = {
⋮----
job = JobState(
job_path = work / "job_state.json"
⋮----
def _xml_property(element: ET.Element, name: str) -> str
⋮----
prop = element.find(f"property[@name='{name}']")
⋮----
def _extract_audio(path: Path) -> np.ndarray
⋮----
completed = subprocess.run(
⋮----
start = int(start_sec * 48000)
end = int(end_sec * 48000)
window = samples[start:end]
rms = float(np.sqrt(np.mean(np.square(window))))
⋮----
video = _make_video(tmp_path / "base.mp4", speech=True)
music_wav = _make_tone_wav(
sfx_wav = _make_tone_wav(
⋮----
output = tmp_path / "audio out"
result = apply_audio_project(
⋮----
review = Path(result.review_html_path).read_text(encoding="utf-8")
⋮----
job = read_json_model(Path(result.job_state_path), JobState)
⋮----
manifest = read_json_model(
⋮----
music_entries = [
sfx_entries = [
⋮----
# Bed is normalized to the dialogue target; placement gains
# live in the absolute volume keyframes.
⋮----
prepared = list((output / "assets" / "audio").glob("*.wav"))
⋮----
report = validate_kdenlive_file(Path(result.kdenlive_path))
⋮----
root = ET.parse(result.kdenlive_path).getroot()
gain_levels = {
⋮----
# music loop segments share a single Project Bin asset
producers = {
main_bin = root.find("playlist[@id='main_bin']")
⋮----
music_filename = Path(music_entries[0].path).name
bin_hits = 0
⋮----
producer = producers.get(entry.get("producer") or "")
⋮----
original = read_json_model(job_path, JobState)
⋮----
@pytest.mark.integration
def test_ducking_rms_real_melt(tmp_path: Path) -> None
⋮----
video = _make_video(tmp_path / "silent.mp4", speech=False)
⋮----
output = tmp_path / "duck out"
⋮----
rendered = render_audio_kdenlive(
samples = _extract_audio(Path(rendered.output_path))
outside_db = _rms_db_between(samples, 0.3, 1.3)
inside_db = _rms_db_between(samples, 2.5, 3.5)
⋮----
def test_apply_audio_validation_errors(tmp_path: Path) -> None
⋮----
tone = _make_tone_wav(tmp_path / "tone.wav", seconds=3.0, freq=220)
⋮----
missing_output = tmp_path / "missing-asset"
⋮----
video = _make_video(tmp_path / "base.mp4", speech=False)
long_tone = _make_tone_wav(
⋮----
rejected = apply_audio_project(
⋮----
report = validate_kdenlive_file(Path(rejected.kdenlive_path))
⋮----
review = Path(rejected.review_html_path).read_text(encoding="utf-8")
⋮----
def _make_crest_video(path: Path) -> Path
⋮----
# Quiet continuous tone (about -29 LUFS) plus short full-scale
# impulses every 0.5 s: integrated loudness stays low while the
# true peak sits near -2 dBTP, so linear gain cannot reach -16 LUFS.
⋮----
sample_rate = 48000
total_samples = sample_rate * 6
moments = np.arange(total_samples) / sample_rate
samples = 0.05 * np.sin(2 * np.pi * 440 * moments)
impulse = 0.79 * np.exp(-np.arange(3) * 1.5)
⋮----
samples = np.clip(samples, -1.0, 1.0)
wav_path = path.with_suffix(".wav")
⋮----
video = _make_crest_video(tmp_path / "crest.mp4")
⋮----
output = tmp_path / "auto norm out"
⋮----
wav_path = Path(result.dialogue_wav_path)
⋮----
video = _make_crest_video(tmp_path / "crest_track.mp4")
⋮----
output = tmp_path / "track gain out"
⋮----
manifest = json.loads(
⋮----
def test_apply_audio_by_candidate_id(tmp_path: Path) -> None
⋮----
tone = _make_tone_wav(tmp_path / "tone.wav", seconds=1.5, freq=880)
⋮----
output = tmp_path / "candidate out"
⋮----
manifest = read_json_model(Path(result.manifest_path), StageManifest)
⋮----
asset = manifest.assets[0]
⋮----
def test_music_loop_ducking_absolute_envelope(tmp_path: Path) -> None
⋮----
tone = _make_tone_wav(tmp_path / "tone.wav", seconds=0.8, freq=440)
⋮----
music_assets = [
⋮----
all_dbs = [
⋮----
last_keyframes = music_assets[-1].meta["volume_keyframes"]
⋮----
tone = _make_tone_wav(tmp_path / "bed.wav", seconds=8.0, freq=220)
⋮----
output = tmp_path / "license out"
⋮----
by_id = {asset.asset_id: asset for asset in manifest.assets}
⋮----
tone = _make_tone_wav(tmp_path / "whoosh.wav", seconds=1.5, freq=880)
⋮----
original_prepare = audio_pipeline.prepare_audio_wav
prepare_calls = {"count": 0}
⋮----
def counting_prepare(*args, **kwargs)
⋮----
paths = [asset.path for asset in manifest.assets if asset.kind == "sfx"]
⋮----
def test_apply_playlist_tight_ducking_breathes(tmp_path: Path) -> None
⋮----
tone_a = _make_tone_wav(tmp_path / "bed_a.wav", seconds=8.0, freq=220)
tone_b = _make_tone_wav(tmp_path / "bed_b.wav", seconds=8.0, freq=330)
⋮----
paths = {asset.path for asset in music_assets}
⋮----
keyframe_dbs = {
⋮----
samples = np.zeros(int(1.5 * sample_rate), dtype=np.float64)
burst_start = int(0.55 * sample_rate)
burst_end = int(0.75 * sample_rate)
⋮----
sfx_wav = tmp_path / "whoosh_peak.wav"
⋮----
bed = _make_tone_wav(tmp_path / "bed_tone.wav", seconds=3.0, freq=220)
⋮----
music_assets = [a for a in manifest.assets if a.kind == "music"]
⋮----
# Derived from the local file stem (loop segments append _s1/_s2).
bases = {a.asset_id.rsplit("_s", 1)[0] for a in music_assets}
⋮----
bed = _make_tone_wav(tmp_path / "bed_cand.wav", seconds=3.0, freq=220)
output = tmp_path / "cand out"
⋮----
# Derived from candidate_id; local_path resolved via catalog.
⋮----
long_sfx = tmp_path / "whoosh_long.wav"
⋮----
total = 6 * sample_rate
samples = bytearray(total * 2)
⋮----
value = int(16000 * (1 if index % 2 == 0 else -1))
⋮----
prepared_probe = probe_media(asset.path)
⋮----
job = read_json_model(job_path, JobState)
envelope = AudioEnvelope(
env_path = Path(job.project_dir) / "edited_audio_envelope.json"
⋮----
job = job.model_copy(
⋮----
gains = {
⋮----
@pytest.mark.integration
def test_replay_audio_project_realines_sfx(tmp_path: Path) -> None
⋮----
output = tmp_path / "audio replay out"
⋮----
first_manifest = read_json_model(
⋮----
broll_path = Path(job.manifests["broll"])
broll = read_json_model(broll_path, StageManifest)
moved = broll.assets[0].model_copy(
moved_broll = broll.model_copy(update={"assets": [moved]})
⋮----
expected_cues = suggest_audio_cues(
expected_start = [
⋮----
replayed = replay_audio_project(Path(result.job_state_path))
replay_manifest = read_json_model(
sfx_assets = [
⋮----
shared_root = tmp_path / "sharedcache"
⋮----
video = _make_video(tmp_path / "broadcast.mp4", speech=True)
base = base_timeline_from_video(video)
⋮----
dest = tmp_path / "broadcast_norm.wav"
built = build_normalized_dialogue_wav(
⋮----
# Cache removed + disabled: the rebuild must neither read nor
# recreate anything under _vf_cache/.
⋮----
dest2 = tmp_path / "broadcast_norm2.wav"
⋮----
output = tmp_path / "short proj"
state_dir = output / "_dados" / "state"
⋮----
short_kdenlive = output / "short_01.kdenlive"
⋮----
job = read_json_model(job_path, JobState).model_copy(
short_job_path = state_dir / "short_01_job_state.json"
⋮----
review_path = output / "_dados" / "revisao" / "review_audio.html"
⋮----
review_text = review_path.read_text(encoding="utf-8")
⋮----
relative_links = _re.findall(
⋮----
output = tmp_path / "proj"
manifests_dir = output / "_dados" / "manifests"
assets_dir = output / "_dados" / "assets" / "audio"
⋮----
used = assets_dir / "used.wav"
⋮----
unused = assets_dir / "unused.wav"
⋮----
catalog = assets_dir / "audio_catalog.json"
⋮----
result = cleanup_unused_audio_pool(output)
⋮----
def test_apply_sfx_repeated_same_file_warns(tmp_path: Path) -> None
⋮----
tone = _make_tone_wav(tmp_path / "click.wav", seconds=1.5, freq=880)
⋮----
def test_replay_sfx_remap_rotates_files_per_category() -> None
⋮----
spec = [
cues = [
remapped = _remap_replay_sfx(spec, cues)
files = [Path(item.local_path).name for item in remapped]
````

## File: vf-captions/tests/test_captions_styles_and_smart.py
````python
_STYLE_CONTRACT: dict[str, dict[str, object]] = {
⋮----
_LONG_TEXTS = [
⋮----
sentences: list[EditedSentence] = []
⋮----
start = start_sec + index * gap_sec
end = start + sentence_sec
tokens = text.split()
share = sentence_sec / len(tokens)
words = [
⋮----
def _word_count(transcript: EditedTranscript) -> int
⋮----
def _style_line(ass_text: str, name: str) -> list[str]
⋮----
line = next(
⋮----
def test_five_elegant_styles_adapt_to_orientation() -> None
⋮----
transcript = _transcript_from_texts(
outline_colors = set()
active_scales = set()
⋮----
variants = contract["variants"]
⋮----
preset = resolve_preset(name, width, height)
⋮----
chunks = build_caption_chunks(
ass_text = render_ass(chunks)
⋮----
fields = _style_line(ass_text, name)
⋮----
scale = int(str(contract["active_scale"]))
⋮----
# v1.8 caps: border_style=3 -> 100, border_style=1 -> <=106.
⋮----
def test_legacy_presets_remain_available() -> None
⋮----
legacy = list_presets("all", include_legacy=True)
⋮----
editorial = resolve_preset("editorial_gold", 1920, 1080)
cinema = resolve_preset("cinema_pill", 1920, 1080)
mono = resolve_preset("mono_terminal", 1920, 1080)
⋮----
def test_first_seconds_range_contract() -> None
⋮----
transcript = _transcript_from_texts(_LONG_TEXTS)
ranges = select_first_seconds_range(
⋮----
late_only = _transcript_from_texts(
⋮----
short = _transcript_from_texts(
short_ranges = select_first_seconds_range(short)
⋮----
def test_smart_selector_hooks_gap_and_coverage() -> None
⋮----
moments = select_smart_caption_ranges(
⋮----
hooks = [moment for moment in moments if moment.is_hook]
⋮----
covered = sum(
⋮----
body = [moment for moment in moments if not moment.is_hook]
⋮----
auto_moments = select_smart_caption_ranges(
# max_moments=0 auto-scales: max(6, min(28, 180 // 35)) == 6.
⋮----
work = tmp_path / name
⋮----
video = work / "source.mp4"
⋮----
frames = max(
profile = KdenliveProfile(
asset = KdenliveAsset(
clip = KdenliveClipItem(
base = BaseTimeline(
base_path = work / "base_timeline.json"
⋮----
transcript_path = work / "edited_transcript.json"
⋮----
job = JobState(
job_path = work / "job_state.json"
⋮----
def test_pipeline_full_first_smart_and_ranges(tmp_path: Path) -> None
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="job")
⋮----
full = generate_captions_project(
⋮----
full_plan = read_json_model(
⋮----
first = generate_captions_project(
⋮----
first_plan = read_json_model(
⋮----
ranges = generate_captions_project(
⋮----
ranges_plan = read_json_model(
⋮----
smart = generate_captions_project(
⋮----
smart_plan = read_json_model(
⋮----
smart_ass = Path(smart.ass_path).read_text(encoding="utf-8")
⋮----
late = _transcript_from_texts(
job_path = _pipeline_case(tmp_path, late, name="late")
⋮----
def test_pipeline_short_video_first_and_smart(tmp_path: Path) -> None
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="short")
⋮----
def test_smart_moments_never_end_with_dangling_token() -> None
⋮----
moments = select_smart_caption_ranges(transcript, max_moments=4)
⋮----
def test_smart_candidate_extension_and_retreat_close_phrases() -> None
⋮----
extending = _transcript_from_texts(
candidates = _candidate_windows(
⋮----
retreating = _transcript_from_texts(
retreat_candidates = _candidate_windows(
⋮----
def test_smart_auto_scales_coverage_on_long_video() -> None
⋮----
moments = select_smart_caption_ranges(transcript, max_moments=0)
⋮----
explicit = select_smart_caption_ranges(transcript, max_moments=8)
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="ranges-job")
⋮----
correction_transcript = _transcript_from_texts(
correction_job = _pipeline_case(
corrected = generate_captions_project(
corrected_plan = read_json_model(
gemini_words = [
⋮----
ass_text = Path(corrected.ass_path).read_text(encoding="utf-8")
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="paths-job")
⋮----
result = generate_captions_project(
⋮----
final_path = Path(result.kdenlive_path)
⋮----
stage_path = (
⋮----
explicit = generate_captions_project(
⋮----
def test_smart_moment_rejects_invalid_bounds() -> None
⋮----
def test_smart_moments_never_end_with_ellipsis() -> None
⋮----
def test_pop_animation_tags_preserve_active_scale() -> None
⋮----
def test_style_rotation_cycles_body_presets(tmp_path: Path) -> None
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="rotation-job")
⋮----
body_presets = {
⋮----
ass_text = Path(result.ass_path).read_text(encoding="utf-8")
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="short_01")
renamed_job = job_path.parent / "short_01_job_state.json"
⋮----
def test_smart_moment_never_starts_mid_sentence() -> None
⋮----
moments = select_smart_caption_ranges(transcript, max_moments=8)
⋮----
def test_smart_hook_covers_strong_4_to_23s_window() -> None
⋮----
def test_smart_exclude_terms_default_and_disabled() -> None
⋮----
default_moments = select_smart_caption_ranges(
⋮----
allowed = select_smart_caption_ranges(
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="jobcut")
cut_file = tmp_path / "aligned_words.json"
words = []
sample = 0
⋮----
start_sample = int(word.source_start_sec * 48000)
end_sample = int(word.source_end_sec * 48000)
⋮----
job = read_json_model(job_path, JobState).model_copy(
⋮----
def test_apply_theme_to_preset_recolors_and_refonts() -> None
⋮----
base = resolve_preset("editorial_gold", 1920, 1080)
themed = apply_theme_to_preset(
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="jobtheme")
plain = generate_captions_project(
explicit_empty = generate_captions_project(
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="jobbern")
⋮----
# #22D3EE in BGR ASS order.
⋮----
def test_pipeline_custom_theme_path(tmp_path: Path) -> None
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="jobcustom")
theme_file = tmp_path / "meu_tema.json"
⋮----
def test_pipeline_unknown_theme_raises(tmp_path: Path) -> None
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="jobunknown")
⋮----
def test_ass_last_word_end_capped_by_word_plus_linger() -> None
⋮----
preset = resolve_preset("editorial_gold", 1920, 1080)
chunk = CaptionChunk(
rows = [
⋮----
def _seconds(value: str) -> float
⋮----
work = job_path.parent
manifests_dir = work / "manifests"
⋮----
motion_manifest = StageManifest(
motion_path = manifests_dir / "motion.json"
⋮----
job = read_json_model(job_path, JobState)
job = job.model_copy(
⋮----
plan = read_json_model(
⋮----
transcript = _transcript_from_texts(_LONG_TEXTS[:6])
⋮----
expected_color = hex_to_ass_color(
⋮----
def test_smart_selector_blocked_windows() -> None
⋮----
def test_smart_allow_over_broll_from_profile(tmp_path: Path) -> None
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="paula-job")
⋮----
job = job.model_copy(update={"channel_profile": "paula_full"})
⋮----
def test_smart_density_per_minute_caps_moments() -> None
⋮----
texts = [
⋮----
sparse = select_smart_caption_ranges(
dense = select_smart_caption_ranges(
⋮----
def test_smart_vetoes_truncated_fragment_when_complete_nearby() -> None
⋮----
raw = _transcript_from_texts(
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="jobdiff")
⋮----
plan = read_json_model(Path(result.caption_plan_path), CaptionPlan)
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="jobrot")
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="jobdark")
⋮----
long_transcript = _transcript_from_texts(
long_job = _pipeline_case(tmp_path, long_transcript, name="defaults-long")
long_result = generate_captions_project(
⋮----
long_plan = read_json_model(
⋮----
long_ass = Path(long_result.ass_path).read_text(encoding="utf-8")
⋮----
short_transcript = _transcript_from_texts(
short_job = _pipeline_case(
short_result = generate_captions_project(
⋮----
short_plan = read_json_model(
⋮----
short_ass = Path(short_result.ass_path).read_text(encoding="utf-8")
⋮----
job = read_json_model(short_job, JobState).model_copy(
⋮----
portrait_profile = generate_captions_project(
⋮----
override = generate_captions_project(
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="jobreplay")
⋮----
manifest_payload = json.loads(
⋮----
job = read_json_model(Path(first.job_state_path), JobState)
⋮----
replayed = replay_captions_project(job_path)
⋮----
ass_text = Path(replayed.ass_path).read_text(encoding="utf-8")
⋮----
# Missing replay_spec fails closed through the CLI payload.
bare_job = _pipeline_case(tmp_path, transcript, name="jobbare")
⋮----
job_path = _pipeline_case(tmp_path, transcript, name="jobdados")
⋮----
output = job_path.parent
⋮----
report = validate_kdenlive_file(Path(result.kdenlive_path))
⋮----
def test_smart_captions_per_minute_reaches_density_target() -> None
⋮----
def test_suggest_generate_smart_count_parity(tmp_path: Path) -> None
⋮----
job_path = _pipeline_case(
⋮----
suggested = captions_suggest_smart_impl(
generated = generate_captions_project(
⋮----
inherited = generate_captions_project(
ass_text = Path(inherited.ass_path).read_text(encoding="utf-8")
cleaned = re.sub(r"\{[^}]*\}", "", ass_text)
⋮----
overridden = generate_captions_project(
ass2 = Path(overridden.ass_path).read_text(encoding="utf-8")
cleaned2 = re.sub(r"\{[^}]*\}", "", ass2)
⋮----
def test_min_gap_sec_exposed_in_mcp_and_cli() -> None
⋮----
completed = subprocess.run(
⋮----
input_job_path = _pipeline_case(
output = tmp_path / "short proj"
state_dir = output / "_dados" / "state"
⋮----
short_kdenlive = output / "short_01.kdenlive"
⋮----
job = read_json_model(input_job_path, JobState).model_copy(
short_job_path = state_dir / "short_01_job_state.json"
⋮----
short_job_path = _pipeline_case(
short_job = read_json_model(short_job_path, JobState).model_copy(
⋮----
short_cleaned = re.sub(r"\{[^}]*\}", "", short_ass)
⋮----
def test_select_smart_moments_avoid_windows_keeps_coverage_band() -> None
⋮----
avoid_windows = [(0.0, 30.0), (100.0, 130.0), (300.0, 330.0)]
moments = select_smart_moments(
⋮----
coverage = sum(
⋮----
extreme = select_smart_caption_ranges(
⋮----
extreme_coverage = sum(
⋮----
soft_only = select_smart_caption_ranges(
````

## File: vf-core/src/vf_core/workspace.py
````python
"""Project workspace helpers: search cache, dashboard and cache cleanup."""
⋮----
"""Write text atomically via a UUID temp file + ``os.replace``."""
target = Path(path)
⋮----
temporary = target.with_name(
delays = (0.02, 0.05, 0.10, 0.20, 0.40)
⋮----
_write_text_atomic = write_text_atomic
⋮----
"""Explicit arg > ``VF_STUDIO_CACHE_DIR`` > ``output/cache``."""
⋮----
env_value = os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
⋮----
"""Project root for a job file, project path or ``JobState``.

    Walks up from ``source`` to the parent of any ``_dados/``
    ancestor (layout-v2 paths such as ``_dados/state/<job>.json``
    or ``_dados/legendas/<stem>.ass``); legacy root-level files
    resolve to their own parent directory, and a directory resolves
    to itself.
    """
⋮----
path = Path(source).expanduser().resolve()
⋮----
"""True when the project uses the clean ``_dados/`` layout.

    A ``layout_version >= 2`` job always qualifies; otherwise the
    presence of ``_dados/`` under the resolved project root (or
    directly under ``output_dir``) decides. Layout-v1 projects
    without ``_dados/`` keep root-level behavior.
    """
⋮----
version: Any = None
⋮----
version = job.get("layout_version")
⋮----
version = getattr(job, "layout_version", None)
⋮----
root = Path(output_dir).expanduser()
⋮----
def copy_kdenlive_with_sidecar(src: Path, dst: Path) -> None
⋮----
"""Copy a ``.kdenlive`` project together with its ``.ass`` sidecar."""
source = Path(src).expanduser()
dest = Path(dst).expanduser()
⋮----
sidecar = source.with_name(f"{source.name}.ass")
⋮----
dest_sidecar = dest.with_name(f"{dest.name}.ass")
⋮----
def catalog_search_dirs(bases: Sequence[Path]) -> list[Path]
⋮----
"""Search dirs for catalogs, pre- and post-``organize-output``.

    For each base: the base itself, its project root, then the
    ``_dados/`` subdirs where tidy archives catalogs — deduped,
    order preserved.
    """
result: list[Path] = []
seen: set[str] = set()
⋮----
base_path = Path(base).expanduser()
root = resolve_project_root(base_path)
⋮----
key = str(candidate.resolve())
⋮----
_JOB_PATH_FIELDS = (
⋮----
def _absolutize_job_paths(job: JobState, job_path: Path) -> JobState
⋮----
"""Resolve every path field of ``job`` against the project bases."""
bases = [resolve_project_root(job_path), job_path.parent]
⋮----
def _abs(raw: str) -> str
⋮----
candidate = Path(raw).expanduser()
⋮----
updates: dict[str, Any] = {}
⋮----
raw_value = str(getattr(job, field) or "")
resolved_value = _abs(raw_value)
⋮----
manifests = {
⋮----
"""Return the job state for ``output_dir`` without root copies.

    When the job already belongs to ``output_dir`` it is returned
    in place (never copied to a second ``job_state.json`` at the
    root). Otherwise it is copied into the `_dados/` state dir
    (layout-v2 projects) or the output root (legacy), with every
    path field absolutized against the source project.
    """
source_path = Path(job_path).expanduser().resolve()
output = Path(output_dir).expanduser().resolve()
⋮----
job = read_json_model(source_path, JobState)
updated = _absolutize_job_paths(job, source_path)
⋮----
dest_dir = ensure_project_layout(output).state_dir
⋮----
dest_dir = output
dest = dest_dir / source_path.name
⋮----
def _strip_final_suffix_local(stem: str) -> str
⋮----
result = str(stem)
⋮----
result = result[: -len("_final")]
⋮----
"""Return ``(final_path, stage_path)`` for a cumulative compile.

    Preserves an existing ``job.kdenlive_path`` basename (e.g.
    ``short_01.kdenlive``) inside ``output_dir`` when no explicit
    ``project_name`` is given; otherwise derives the canonical
    ``<stem>_final.kdenlive`` name. The stage snapshot goes to
    ``_dados/intermediarios/stages/`` for `_dados/` projects
    (or ``stages/`` legacy); without ``stage`` it equals final.
    """
⋮----
clean_name = str(project_name).removesuffix(".kdenlive")
⋮----
final_path = output / Path(job.kdenlive_path).name
stem = _strip_final_suffix_local(final_path.name.removesuffix(".kdenlive"))
⋮----
stem = str(job.job_id)
final_path = output / f"{stem}.kdenlive"
⋮----
stem = Path(job.project_dir).name
⋮----
stem_source = (
stem = _strip_final_suffix_local(stem_source)
final_path = output / f"{stem}_final.kdenlive"
⋮----
stage_path = (
⋮----
stage_path = output / "stages" / f"{stem}_{stage}.kdenlive"
⋮----
class SearchCache
⋮----
"""Tiny JSON cache with per-entry TTL (default 24 h)."""
⋮----
def _load(self) -> dict[str, Any]
⋮----
stat = self.cache_path.stat()
⋮----
snapshot_key = (stat.st_mtime_ns, stat.st_size)
⋮----
payload = json.loads(
⋮----
payload = {}
⋮----
entries = self._load_locked().get("entries")
⋮----
entry = entries.get(f"{namespace}:{key}")
⋮----
saved_at = float(entry.get("saved_at", 0.0))
⋮----
items = entry.get("items")
⋮----
# Always re-read from disk so entries written by another
# instance/process sharing this cache file are preserved.
payload = self._load_locked(force_reload=True)
entries = payload.get("entries")
⋮----
entries = {}
now = time.time()
pruned: dict[str, Any] = {}
⋮----
def _relative_link(output_dir: Path, path: Path) -> str
⋮----
base = Path(output_dir).expanduser().resolve()
target = Path(path).expanduser().resolve()
⋮----
def _chapter_title(text: str) -> str
⋮----
"""Chapter title cut at a word boundary (<= 60 chars).

    Never ends mid-word or on a dangling connector/preposition.
    """
normalized = " ".join(str(text or "").split())
⋮----
cut = normalized[:60]
boundary = cut.rfind(" ")
⋮----
cut = cut[:boundary]
cut = cut.rstrip(",;:")
dangling = {
⋮----
last = cut.rsplit(" ", 1)[-1].casefold().strip(",;:.")
⋮----
cut = cut.rsplit(" ", 1)[0].rstrip(",;:")
⋮----
"""(timestamp, title) chapters spaced from the edited transcript."""
transcript_path: Path | None = None
duration = 0.0
⋮----
job_payload = json.loads(
⋮----
job_payload = {}
raw = (
⋮----
candidate = Path(job_state_path).parent / candidate
⋮----
transcript_path = candidate
⋮----
transcript = json.loads(
⋮----
transcript = {}
⋮----
duration = float(transcript.get("edited_duration_sec") or 0.0)
⋮----
sentences = transcript.get("sentences")
⋮----
chapters: list[tuple[str, str]] = [
last_chapter_at = 0.0
spacing = max(60.0, duration / 8.0)
⋮----
start = float(sentence.get("edited_start_sec") or 0.0)
⋮----
text = str(sentence.get("text") or "").strip()
title = _chapter_title(text)
⋮----
last_chapter_at = start
⋮----
"""Write ``YOUTUBE_UPLOAD.md`` (chapters + credits + summary)."""
output = Path(output_dir).expanduser()
⋮----
lines = ["# Upload — YouTube", ""]
⋮----
credits_candidates = [
credits_path = next(
⋮----
credits = credits_path.read_text(
⋮----
job_payload: dict[str, Any] = {}
⋮----
_raw = json.loads(
⋮----
job_payload = _raw
⋮----
target = (
⋮----
target = output / "YOUTUBE_UPLOAD.md"
⋮----
"""Write an offline ``dashboard.html`` linking the project artifacts."""
⋮----
job_info: dict[str, Any] = {}
⋮----
job_info = payload
⋮----
job_info = {}
⋮----
target = output / "dashboard.html"
⋮----
def links_for(patterns: list[str]) -> list[Path]
⋮----
found: list[Path] = []
⋮----
unique: list[Path] = []
⋮----
finals = links_for(["*_final.kdenlive"])
kdenlives = links_for(["*.kdenlive"])
ordered_kdenlives = finals + [
qa_sheets = links_for(
thumb_sheets = links_for(
qa_sheets = qa_sheets + [
reviews = links_for(
shorts_dirs = sorted(
⋮----
def link_list(paths: list[Path]) -> str
⋮----
items = []
⋮----
href = html.escape(
⋮----
def shorts_list() -> str
⋮----
clips = sorted(directory.glob("*.kdenlive"))
sheets = sorted(
⋮----
label = html.escape(directory.name)
⋮----
label = f'<a href="{href}">{label}</a>'
suffix_parts: list[str] = []
upload_md = next(
⋮----
upload_href = html.escape(
⋮----
sheet_href = html.escape(
⋮----
suffix = (
⋮----
def _first_existing(candidates: list[Path]) -> Path
⋮----
optional_files = [
optional_items = []
⋮----
href = html.escape(_relative_link(target.parent, path), quote=True)
⋮----
source_video = html.escape(str(job_info.get("source_video") or "—"))
stages = html.escape(
document = f"""<!doctype html>
⋮----
_REFERENCE_KEYS = {
⋮----
resolved = Path(value.replace("\\", "/")).expanduser()
⋮----
resolved = base / resolved
⋮----
resolved_key = str(resolved.resolve())
⋮----
resolved_key = str(resolved)
⋮----
"""Collect every media path referenced anywhere under a project.

    Recursively walks ``output_dir`` (including derived subfolders
    such as ``short_*``) reading manifests, job states, base
    timelines and ``<property name="resource">`` entries of every
    ``.kdenlive``. Corrupt auxiliary files are skipped safely.
    Returns ``(resolved_paths, basenames)`` norm-cased.
    """
⋮----
paths: set[str] = set()
names: set[str] = set()
⋮----
suffix = candidate.suffix.casefold()
⋮----
text = candidate.read_text(
⋮----
"""Remove unreferenced pool downloads and loose ``.tmp`` files."""
⋮----
manifests_dirs = [
⋮----
referenced_paths: set[str] = set()
referenced_names: set[str] = set()
manifest_paths = [
⋮----
resolved = Path(raw).expanduser()
⋮----
bases = [
resolved = next(
⋮----
assets = payload.get("assets")
⋮----
meta = payload.get("meta")
⋮----
preserved_names = {
candidates: list[Path] = []
⋮----
subdir = output / subdir_name
⋮----
removed: list[str] = []
kept = 0
kept_referenced_count = 0
freed_bytes = 0
remaining_bytes = 0
⋮----
def _size(path: Path) -> int
⋮----
relative = candidate.relative_to(output).as_posix()
⋮----
relative = candidate.name
⋮----
_REFRESH_ORDER = ("audio", "captions")
_REFRESH_CLI = {"audio": "vf-audio", "captions": "vf-captions"}
⋮----
"""Resolve the sibling replay command without importing it."""
command_name = _REFRESH_CLI[stage]
executable = shutil.which(command_name)
⋮----
sibling_dir = (
⋮----
"""Read ``meta["replay_spec"]`` from a stage manifest, if any."""
raw = (job.manifests or {}).get(stage)
⋮----
manifest_path = Path(raw).expanduser()
⋮----
manifest_path = job_path.parent / manifest_path
⋮----
spec = meta.get("replay_spec")
⋮----
"""Replay stale downstream stages via sibling CLIs (decoupled).

    Reads ``JobState.stale_stages`` (or an explicit ``stages`` list),
    replays ``audio`` then ``captions`` through their ``replay``
    subcommands when the stage manifest carries a
    ``meta["replay_spec"]``, clears refreshed stages from
    ``stale_stages`` and reports the rest as ``skipped``. Never
    imports sibling packages; ``runner`` is injectable for tests.
    """
job_path = Path(job_state_path).expanduser().resolve()
⋮----
job = read_json_model(job_path, JobState)
except Exception:  # noqa: BLE001 - reported, never raised
⋮----
stale = list(job.stale_stages or [])
wanted = list(stale if stages is None else stages)
triggers = {"broll", "motion"}
skipped: list[dict[str, str]] = [
ordered = [stage for stage in _REFRESH_ORDER if stage in wanted]
⋮----
# A broll/motion change refreshes whatever downstream
# stages are currently marked stale.
ordered = [stage for stage in _REFRESH_ORDER if stage in stale]
⋮----
run = runner if runner is not None else subprocess.run
refreshed: list[str] = []
⋮----
command = _refresh_command(stage, job_path)
⋮----
result = run(command)
except Exception as exc:  # noqa: BLE001 - reported per stage
⋮----
returncode = (
⋮----
remaining = [stage for stage in stale if stage not in refreshed]
⋮----
@dataclass(frozen=True)
class ProjectLayout
⋮----
"""Clean-folder layout: finals at root, everything else in ``_dados/``."""
⋮----
root: Path
dados_dir: Path
state_dir: Path
manifests_dir: Path
broll_dir: Path
motion_dir: Path
audio_dir: Path
legendas_dir: Path
revisao_dir: Path
relatorios_dir: Path
intermediarios_dir: Path
⋮----
def as_dict(self) -> dict[str, str]
⋮----
def ensure_project_layout(output_dir: Path | str) -> ProjectLayout
⋮----
"""Create the ``_dados/`` tree under ``output_dir`` (idempotent)."""
root = Path(output_dir).expanduser().resolve()
dados = root / "_dados"
layout = ProjectLayout(
⋮----
"""Locate ``filename`` in ``_dados/<category>/`` (legacy root fallback)."""
⋮----
clean_category = str(category).strip().strip("/")
dados_candidate = root / "_dados" / clean_category / filename
⋮----
legacy_candidate = root / filename
⋮----
def _tidy_target_dir(layout: ProjectLayout, path: Path) -> Path
⋮----
suffix = path.suffix.lower()
⋮----
def _unique_destination(target: Path) -> Path
⋮----
counter = 1
candidate = target.with_name(f"{target.stem}_{counter}{target.suffix}")
⋮----
candidate = target.with_name(
⋮----
def _job_state_score(payload: dict[str, Any]) -> int
⋮----
def _merge_job_state_into(dest: Path, incoming: Path) -> None
⋮----
"""Merge a root job state into the `_dados/state` one (no `_1`).

    The more advanced job (completed stages + manifests, then
    newest mtime) wins wholesale; completed/manifests are unioned
    and missing path fields are filled from the loser.
    """
⋮----
dest_payload = json.loads(
incoming_payload = json.loads(
⋮----
_shutil_move = shutil.move
⋮----
dest_score = _job_state_score(dest_payload)
incoming_score = _job_state_score(incoming_payload)
⋮----
merged = dict(winner)
completed = list(
⋮----
stale = [
⋮----
_WORKSPACE_MARKERS = {
_PROTECTED_ROOT_NAMES = {
_PROTECTED_ROOT_NAMES_FOLDED = {
⋮----
def _root_job_state_files(root: Path) -> list[Path]
⋮----
found: dict[str, Path] = {}
⋮----
name = candidate.name
⋮----
def _protected_source_video_names(root: Path) -> set[str]
⋮----
raw = payload.get("source_video")
⋮----
name = Path(raw.replace("\\", "/")).expanduser().name
⋮----
folded = name.casefold()
⋮----
def _validate_tidy_target(root: Path, *, force: bool) -> None
⋮----
has_project = root.is_dir() and (
⋮----
keep: set[Path] = set()
kdenlive_files = sorted(root.glob("*.kdenlive"))
⋮----
finals = [
chosen = (
⋮----
sidecar = kept_path.with_name(f"{kept_path.name}.ass")
⋮----
would_move: list[str] = []
kept_root: list[str] = []
protected_skipped: list[str] = []
⋮----
"""Move loose non-final files at the project root into ``_dados/``.

    Refuses OpenCode workspace roots and non-project directories unless
    ``force=True``. Protected metadata, guide files, native subtitle
    sidecars and job ``source_video`` files never leave the root.
    """
⋮----
keep = _tidy_keep_set(root, final_kdenlive, final_mp4)
protected_source_names = _protected_source_video_names(root)
⋮----
layout = ensure_project_layout(root)
moved: list[str] = []
⋮----
target = _unique_destination(
⋮----
dest_dir = layout.dados_dir / "assets" / child.name
⋮----
dest = layout.state_dir / candidate.name
⋮----
target_dir = _tidy_target_dir(layout, candidate)
target = _unique_destination(target_dir / candidate.name)
⋮----
"""Accumulate a stage timing in ``_dados/state/run_metrics.json``."""
layout = ensure_project_layout(output_dir)
path = layout.state_dir / "run_metrics.json"
metrics: dict[str, Any] = {}
⋮----
payload = json.loads(path.read_text(encoding="utf-8-sig"))
⋮----
metrics = payload
⋮----
metrics = {}
stages = metrics.get("stages")
⋮----
stages = {}
entry = stages.get(stage)
⋮----
entry = {}
total = float(entry.get("elapsed_sec") or 0.0) + float(elapsed_sec)
count = int(entry.get("count") or 0) + 1
entry = {
⋮----
runs = metrics.get("runs")
⋮----
runs = []
⋮----
metrics = {"stages": stages, "runs": runs}
````

## File: vf-cut/tests/test_v45_cli_parity_health_and_gates.py
````python
ROOT = Path(__file__).resolve().parents[1]
⋮----
tokens = text.split()
step = (end_sec - start_sec) / max(1, len(tokens))
words = [
⋮----
def _fake_media(tmp_path: Path) -> models.MediaInfo
⋮----
source = tmp_path / "source.mp4"
⋮----
payload = {
⋮----
def test_upsert_clip_trims_merges_fields_additively() -> None
⋮----
base = [
additions = [
⋮----
merged = _upsert_clip_trims(base, additions)
⋮----
trim = merged[0]
⋮----
def test_upsert_clip_trims_dedupes_and_overrides_per_field() -> None
⋮----
excision = _excision(1, 2, expected_start="beta")
⋮----
def test_upsert_clip_trims_rejects_overlapping_excisions() -> None
⋮----
def test_validate_suggested_action_syncs_expected_words() -> None
⋮----
clip = _word_clip(7, "alpha beta gama delta", 0.0, 2.0)
clips_by_id = {7: clip}
⋮----
validated = planner_gates._validate_suggested_action(
⋮----
validated_excise = planner_gates._validate_suggested_action(
⋮----
excision = validated_excise["excise_ranges"][0]  # type: ignore[index]
⋮----
invalid = planner_gates._validate_suggested_action(
⋮----
keep_drop = planner_gates._validate_suggested_action(
⋮----
def test_clip_gate_suggested_trims_match_clip_words() -> None
⋮----
left = _word_clip(
right = _word_clip(
⋮----
trim_residuals = [
⋮----
action = residual.suggested_action or {}
index = int(action["trim_end_before_word_index"])  # type: ignore[arg-type]
⋮----
class _SampleModel
⋮----
def __init__(self) -> None
⋮----
def transcribe(self, audio, **_kwargs)
⋮----
def test_sample_clips_for_glossary_uses_five_anchors() -> None
⋮----
clips = [
audio = np.zeros(20 * 16000, dtype=np.float32)
⋮----
start = (clip.start_sample * 16000) // models.SAMPLE_RATE
end = (clip.end_sample * 16000) // models.SAMPLE_RATE
⋮----
model = _SampleModel()
⋮----
result = asr.sample_clips_for_glossary(
⋮----
# 90% anchor (clip 18/19, amplitude 0.19/0.20) was sampled.
⋮----
def test_post_transcript_glossary_candidates() -> None
⋮----
candidates = asr.extract_post_transcript_glossary_candidates(
⋮----
capped = asr.extract_post_transcript_glossary_candidates(
⋮----
def test_verify_filters_isolated_terminal_echo() -> None
⋮----
heard = [
items = verify._heard_repetitions(heard, [], [])
⋮----
heard_repeat = [
items_repeat = verify._heard_repetitions(heard_repeat, [], [])
⋮----
def _synthetic_plan(tmp_path: Path) -> models.CutPlan
⋮----
info = _fake_media(tmp_path)
⋮----
plan = _synthetic_plan(tmp_path)
plan = plan.model_copy(
⋮----
plan.verify_summary.heard_repetitions[0],  # type: ignore[union-attr]
plan.verify_summary.heard_repetitions[2],  # type: ignore[union-attr]
⋮----
plan.verify_summary.heard_repetitions[1]  # type: ignore[union-attr]
⋮----
payload = mcp_server._plan_impl(
⋮----
assert "repetition_gate_failed" in payload["blocking_reasons"]  # type: ignore[operator]
assert "unchecked_long_silent_gaps" in payload["advisory_warnings"]  # type: ignore[operator]
assert "broken_continuity_warnings" in payload["advisory_warnings"]  # type: ignore[operator]
⋮----
assert set(payload["report_paths"]) == {  # type: ignore[arg-type]
⋮----
previous = _synthetic_plan(tmp_path).model_copy(
⋮----
current = _synthetic_plan(tmp_path).model_copy(
⋮----
assert "replace_dropped_previous_trims" in payload[  # type: ignore[operator]
⋮----
empty_dir = tmp_path / "sem plano anterior"
⋮----
payload2 = mcp_server._plan_impl(
⋮----
assert "replace_dropped_previous_trims" not in payload2[  # type: ignore[operator]
⋮----
payload = mcp_server._health_impl()
⋮----
assert "aligner_probe_failed" in payload["blocking_failures"]  # type: ignore[operator]
⋮----
payload = mcp_server._health_impl(probe_aligner=False)
⋮----
captured = capsys.readouterr()
⋮----
def _cli_run(*args: str) -> subprocess.CompletedProcess[str]
⋮----
def test_cli_transcript_subcommand(tmp_path: Path) -> None
⋮----
work = tmp_path / "work"
⋮----
result = _cli_run(
⋮----
payload = json.loads(result.stdout)
⋮----
def test_cli_plan_trim_clips_at_file_pt_br(tmp_path: Path) -> None
⋮----
trim_file = tmp_path / "trims.json"
⋮----
source = make_mp4("cleanup_case.mp4", seconds=1.0)
info = media.probe_media(source)
⋮----
work = tmp_path / "work_cleanup"
⋮----
wav = work / "analysis_16k.wav"
⋮----
output = tmp_path / "out_cleanup"
payload = mcp_server._export_impl(
⋮----
stage = (
final = output / "cleanup_case_final.kdenlive"
legacy = output / "cleanup_case_kdenlive.kdenlive"
⋮----
# cleanup with the wav already gone is a safe no-op.
payload_again = mcp_server._export_impl(
⋮----
def test_merge_mode_rejects_non_add_params(tmp_path: Path) -> None
⋮----
rejected = mcp_server._plan_impl(
⋮----
def _dummy() -> dict[str, object]
⋮----
payload = mcp_server._tool_error(
⋮----
def test_suggested_action_uses_original_word_indices() -> None
⋮----
working = _flagged_clip(
residuals = planner_gates._internal_restart_residuals(
⋮----
action = residuals[0].suggested_action or {}
# Positional restart at working word 3 must surface as the
# original index 22, never the relative 3.
⋮----
original = _flagged_clip(
⋮----
# Original clip has no word 22 (only 0..5): invalid there, but the
# working-clip indices 19..24 with a shifted original do sync.
⋮----
shifted_original = _flagged_clip(
synced = planner_gates._validate_suggested_action(
⋮----
def test_rhetorical_parallelism_not_blocked_but_retake_is() -> None
⋮----
parallel = _flagged_clip(
⋮----
parallel_voce = _flagged_clip(
⋮----
retake = _flagged_clip(
⋮----
def write_work(name: str, total: int) -> Path
⋮----
work = tmp_path / name
⋮----
work = write_work("w141", 141)
first = mcp_server._transcript_impl(str(work), 0, 40)
⋮----
offset = first["next_offset"]
final = first
iterations = 0
⋮----
final = mcp_server._transcript_impl(str(work), offset, 40)
offset = final["next_offset"]
⋮----
small = write_work("w30", 30)
only = mcp_server._transcript_impl(str(small), 0, 40)
⋮----
def test_post_glossary_rejects_single_letters_and_one_offs() -> None
⋮----
source = make_mp4("video_final.mp4", seconds=1.0)
⋮----
work = tmp_path / "work_finalname"
⋮----
aligned = work / "aligned_words.json"
⋮----
output = tmp_path / "out_finalname"
⋮----
final = output / "video_final.kdenlive"
⋮----
job_files = list((output / "_dados" / "state").glob("*_job_state.json"))
⋮----
job_payload = json.loads(job_files[0].read_text(encoding="utf-8"))
⋮----
def test_boundary_single_stopword_overlap_not_blocked() -> None
⋮----
left = _word_clip(1, "vou comprar um", 0.0, 1.5)
right = _word_clip(2, "um produto novo chegou", 1.6, 3.0)
⋮----
def test_validate_suggested_action_drops_trim_before_preposition() -> None
⋮----
clip = _word_clip(
action = {
⋮----
# The only field was the destructive trim: dropping it drops the
# whole action (None), never a truncated-phrase trim.
⋮----
safe_action = {
validated_safe = planner_gates._validate_suggested_action(
⋮----
def test_rhetorical_parallelism_widened_prefixes() -> None
⋮----
def test_broken_continuity_ordinal_before_anaphora_severity() -> None
⋮----
previous = _word_clip(1, "vou explicar o processo", 0.0, 2.0)
dropped = _word_clip(2, "primeiro o resultado parcial", 2.1, 3.0)
current = _word_clip(3, "ela continua o raciocinio", 3.1, 5.0)
warnings = planner_gates._broken_continuity_warnings(
⋮----
def test_glossary_candidates_reject_discourse_connectors() -> None
⋮----
captured: dict[str, object] = {}
⋮----
def fake_build(work_dir, **kwargs)
⋮----
trims = captured["trim_clips"]
⋮----
def test_rhetorical_anaphora_unpunctuated_not_blocked() -> None
⋮----
anaphora = _word_clip(
⋮----
retake = _word_clip(
⋮----
candidates = extract_post_transcript_glossary_candidates(
⋮----
folded = {
⋮----
fake_clip = _word_clip(1, "texto detectado", 0.0, 1.0)
⋮----
rms_file = tmp_path / "rms.npy"
⋮----
class _Assets
⋮----
media = info
wav_path = tmp_path / "audio.wav"
rms_path = rms_file
analysis_json = tmp_path / "analysis.json"
cached = False
⋮----
payload = mcp_server._analyze_impl(
sample_candidates = payload["post_glossary_candidates"]
⋮----
def test_validate_suggested_action_trim_zero_becomes_drop() -> None
⋮----
clip = _word_clip(7, "um dois tres quatro", 0.0, 2.0)
⋮----
kept = planner_gates._validate_suggested_action(
⋮----
# Non-add confirm fields are unioned via the add_* channels.
⋮----
assert 3 in captured["add_confirm_verify_clip_ids"]  # type: ignore[operator]
⋮----
assert 2 in captured["add_confirm_keep_clip_ids"]  # type: ignore[operator]
⋮----
plan = _synthetic_plan(tmp_path).model_copy(
⋮----
assert "aligner_error" in payload["blocking_reasons"]  # type: ignore[operator]
⋮----
def test_enumeration_parallelism_not_blocked() -> None
⋮----
clip = _flagged_clip(41, text)
⋮----
# Genuine restart keeps being blocked.
⋮----
flagged = _word_clip(
clean = _word_clip(2, "frase limpa sem problema algum", 2.0, 4.0)
⋮----
payload = mcp_server._transcript_impl(
⋮----
clips = payload["clips"]  # type: ignore[assignment]
⋮----
assert payload["read_progress"]["complete"] is False  # type: ignore[index]
# Read state untouched: no read_state.json was written.
⋮----
# Normal full read still completes the gate afterwards.
full = mcp_server._transcript_impl(str(work), 0, 40, False, 5)
assert full["read_progress"]["complete"] is True  # type: ignore[index]
⋮----
# And a later flagged-only pass does not break the gate.
again = mcp_server._transcript_impl(
assert again["read_progress"]["complete"] is True  # type: ignore[index]
⋮----
target = tmp_path / "payload.json"
original_replace = _os.replace
attempts = {"count": 0}
⋮----
def flaky_replace(src, dst)
⋮----
def test_validate_suggested_action_rejects_orphan_and_range() -> None
⋮----
clip = _word_clip(3, "um dois tres quatro", 0.0, 2.0)
# Orphan {"force": True} without any target is not actionable.
⋮----
# trim_end at len(words) is out of range.
⋮----
def test_apply_clip_trims_ex_rejects_out_of_range() -> None
⋮----
clip = _word_clip(5, "um dois tres quatro", 0.0, 2.0)
trim = models.ClipTrim(
⋮----
def test_glossary_candidates_filter_common_stopwords() -> None
⋮----
wav_path = work / "analysis_16k.wav"
⋮----
def fake_align(clips_in, ids, _audio, _work, **_kwargs)
⋮----
plan = planner.build_cut_plan(work, align_scope="all_kept")
⋮----
model_id = aligner.ALIGNER_MODELS["pt"]
⋮----
calls = {"count": 0}
⋮----
def counting_align(*_args, **_kwargs)
⋮----
plan = planner.build_cut_plan(
⋮----
work = tmp_path / "work_profile"
clips = [_word_clip(1, "frase qualquer", 0.0, 1.0)]
⋮----
def fake_transcribe(*_args, **kwargs)
⋮----
result = mcp_server._analyze_impl(
⋮----
manifest = _json.loads(
⋮----
work = tmp_path / "work_auto"
⋮----
rms = np.full(1000, -20.0, dtype=np.float64)
build = planner_build._build_clip_plan(
⋮----
build = _auto_apply_with_action(
⋮----
work = tmp_path / "work_verify_cache"
clips = [_word_clip(1, "frase simples aqui", 0.0, 2.0)]
⋮----
real_run = verify_module.run_read_only_verify
⋮----
def counting_run(*args, **kwargs)
⋮----
def fake_factory(*_args, **_kwargs)
⋮----
# First pass populates the cache via the module-level runner
# double below by calling run directly with a fake transcribe
# path is complex; instead seed the cache file from a summary.
plan1 = planner.build_cut_plan(work, verify_audio=False)
summary = verify_module.VerifySummary(
⋮----
plan2 = planner.build_cut_plan(
⋮----
def test_broken_continuity_suppresses_covered_aborted() -> None
⋮----
previous = _word_clip(1, "frase anterior completa.", 0.0, 2.0)
aborted = _word_clip(2, "trecho abortado aqui", 2.0, 3.0)
aborted = aborted.model_copy(update={"flags": ["ABORTED"]})
current = _word_clip(
⋮----
def test_containment_keeps_later_complete_take() -> None
⋮----
fragment = _word_clip(
complete = _word_clip(
residuals = planner_gates._containment_residuals(
containment = [
⋮----
def test_glossary_candidates_skip_common_and_existing() -> None
⋮----
duration = end_sec - start_sec
⋮----
base_plan = planner.build_plan(
⋮----
segments = [
⋮----
class _CountingVerifyModel
⋮----
def transcribe(self, audio: np.ndarray, **kwargs: object)
⋮----
segment = SimpleNamespace(
info = SimpleNamespace(
⋮----
model = _CountingVerifyModel()
factory = lambda *args, **kwargs: model  # noqa: E731
audio = np.full(75 * 16000, 0.05, dtype=np.float32)
work = tmp_path / "verify work"
⋮----
first = verify.run_read_only_verify(
⋮----
altered = _three_chunk_verify_plan(tmp_path, altered=True)
second = verify.run_read_only_verify(
# First chunk is far from the changed third-segment cut: reused.
# The ±3.0 s margin dirties the neighbouring second chunk too.
⋮----
forced = verify.run_read_only_verify(
⋮----
resized = verify.run_read_only_verify(
⋮----
recovered = verify.run_read_only_verify(
⋮----
work = tmp_path / "verify source work"
⋮----
trimmed = _three_chunk_verify_plan(tmp_path, altered_first=True)
⋮----
# Trimming 1s at the first source cut shifts every edited
# boundary. The changed first segment marks its whole edited
# span ±3.0 s dirty in current coordinates, which also overlaps
# the start of chunk 2; only the distant chunk 3 is reused.
⋮----
def counting_transcribe(*_args, **_kwargs)
⋮----
def make_assets(work: Path)
⋮----
def _ensure(*_args, **_kwargs)
⋮----
work1 = tmp_path / "work_one"
⋮----
first = mcp_server._analyze_impl(
⋮----
def exploding_transcribe(*_args, **_kwargs)
⋮----
work2 = tmp_path / "work_two"
⋮----
second = mcp_server._analyze_impl(
⋮----
# Trim 1.0 s off the first clip AND drop the middle clip:
# the new junction is (25.0 -> 50.0) at edited 24.0 s.
⋮----
def test_changed_edit_windows_new_junction_after_middle_drop() -> None
⋮----
rate = 16000
prev = [
curr = [
⋮----
windows = verify._changed_edit_windows(prev, curr)
⋮----
# Only the new (25 -> 50) junction at edited 25.0 s is dirty.
⋮----
def test_changed_edit_windows_first_segment_dropped() -> None
⋮----
curr = [(0, 25 * rate, 25 * rate, 50 * rate)]
⋮----
audio = np.full(100 * 16000, 0.05, dtype=np.float32)
work = tmp_path / "verify combined work"
⋮----
# Trimmed first chunk and the chunk holding the new junction
# are re-transcribed; the untouched last chunk is reused with
# timestamps rebased to its new edited position (49.0 s).
⋮----
# Echo exactly at the new junction (edited 24.0 s) is heard.
⋮----
video = make_mp4(name="reuse_status.mp4", seconds=1.0)
⋮----
result = subprocess.run(
⋮----
def test_cli_reuse_or_status_missing_video(tmp_path: Path) -> None
⋮----
shared_root = tmp_path / "shared"
⋮----
def _prepare(work: Path) -> None
⋮----
work = tmp_path / f"disabled_work_{index}"
⋮----
# Whisper ran for both works: nothing was read from or written
# to the shared cache while disabled.
⋮----
reuse = mcp_server._reuse_or_status_impl(
⋮----
plan = _four_segment_verify_plan(tmp_path)
published = mcp_server._publish_shared_base(
⋮----
hallucination = _word_clip(2, "tchau isolado", 2.5, 4.0).model_copy(
⋮----
work = tmp_path / "replace_hallucination_work"
⋮----
first = planner.build_cut_plan(
⋮----
second = planner.build_cut_plan(
⋮----
kept = planner.build_cut_plan(
⋮----
not_forced = planner.build_cut_plan(
⋮----
def test_annotate_destructive_trim_flags_unique_content() -> None
⋮----
previous = _word_clip(4, "falando de outro assunto", 6.0, 9.0)
following = _word_clip(6, "continuando a conversa", 15.0, 18.0)
⋮----
annotated = _annotate_destructive_trim(
⋮----
safe = _annotate_destructive_trim(
⋮----
work = tmp_path / "verify probe work"
clips = [_word_clip(1, "fala inicial sem eco", 0.0, 4.0)]
⋮----
summary = verify.run_read_only_verify(
⋮----
probed = [
⋮----
suggestion = probed[0].get("discard_range_suggestion")
⋮----
cases = [
⋮----
def _raise(*_args, _exc=exc, **_kwargs)
⋮----
clips = [_word_clip(1, "um dois tres quatro", 0.0, 2.0)]
work = tmp_path / "work_trim_conflict"
⋮----
plan_payload = json.loads(
⋮----
work = tmp_path / "work_restore_align"
⋮----
merged = planner.build_cut_plan(
⋮----
def test_canonical_number_equivalence_and_destructive_warning() -> None
⋮----
dropped = _word_clip(35, "Esses foram os 4 países", 0.0, 2.0)
covered = _word_clip(36, "quatro países diferentes", 2.1, 4.0)
covered_warnings = planner._destructive_drop_warnings(
⋮----
uncovered = _word_clip(36, "cinco países diferentes", 2.1, 4.0)
uncovered_warnings = planner._destructive_drop_warnings(
⋮----
def test_glossary_filters_colloquial_noise_and_requires_recurrence() -> None
⋮----
def test_glossary_candidates_block_portuguese_stopwords() -> None
⋮----
def test_annotate_destructive_trim_replaces_inverting_trim_start() -> None
⋮----
current = _synthetic_plan(tmp_path).model_copy(update={"applied_trims": []})
⋮----
assert "auto_apply_replaced_saved_plan" in payload[  # type: ignore[operator]
⋮----
def test_glossary_filters_common_words_and_single_uppercase_noise() -> None
⋮----
candidates = asr.extract_post_transcript_glossary_candidates(clips, [])
````

## File: vf-shorts/src/vf_shorts/pipeline.py
````python
"""9:16 Shorts pipeline: slicing, face-tracked cover and split-screen."""
⋮----
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".m4v"}
⋮----
def _resolve_path(base: Path, raw: str) -> Path
⋮----
path = Path(raw).expanduser()
⋮----
raw = (
⋮----
path = _resolve_path(job_path.parent, raw)
⋮----
def _load_base_timeline(job: JobState, job_path: Path) -> BaseTimeline
⋮----
source = _resolve_path(
⋮----
"""Discover applied B-roll media from the job's ``broll.json``.

    Reads only ``StageManifest`` (never imports ``vf_broll``). Priority:
    ``manifest.meta["applied_video_paths"]`` first, then approved assets
    (video before image), keeping only paths that exist on disk.
    """
⋮----
raw_manifest = (job.manifests or {}).get("broll")
⋮----
job_file = Path(job_path).expanduser()
project_dir = Path(job.project_dir).expanduser()
manifest_candidates = [
manifest_path = next(
⋮----
manifest = read_json_model(manifest_path, StageManifest)
⋮----
discovered: list[str] = []
⋮----
def _add(raw_path: object) -> None
⋮----
candidate = Path(raw_path).expanduser()
⋮----
options = [
existing = next(
⋮----
candidate = existing
⋮----
resolved = str(candidate.resolve())
⋮----
meta = manifest.meta or {}
applied = meta.get("applied_video_paths")
⋮----
approved = [
⋮----
def _frame_at(seconds: float, profile: KdenliveProfile) -> int
⋮----
"""Slice every track to [start, end), reindexed from frame 0."""
⋮----
profile = base.profile
start_frame = _frame_at(start_sec, profile)
end_frame = _frame_at(end_sec, profile)
⋮----
sliced_tracks: list[KdenliveTrackSpec] = []
⋮----
clips: list[KdenliveClipItem] = []
⋮----
overlap_start = max(clip.timeline_in_frame, start_frame)
overlap_end = min(
⋮----
target_profile = profile.model_copy(
⋮----
"""Shift edited times by -start, preserving source times."""
⋮----
fps_num = transcript.fps_num
fps_den = transcript.fps_den
start_frame = int(round(start_sec * fps_num / fps_den))
end_frame = int(round(end_sec * fps_num / fps_den))
⋮----
start_exact = start_frame * fps_den / fps_num
duration = (end_frame - start_frame) * fps_den / fps_num
sentences = []
⋮----
words_out: list[EditedWord] = []
⋮----
edited_start = max(
edited_end = min(
⋮----
edited_end = edited_start
⋮----
sent_start = words_out[0].edited_start_sec
sent_end = words_out[-1].edited_end_sec
⋮----
text = sentence.text.strip()
⋮----
win_start = max(sentence.edited_start_sec, start_exact)
win_end = min(sentence.edited_end_sec, end_sec)
⋮----
tokens = text.split()
share = (win_end - win_start) / len(tokens)
words_out = [
⋮----
"""Full-frame cover rect inside an area, for use with ``avfilter.crop``.

    ``qtblend`` scales/positions the *uncropped* producer frame into
    this rect; the crop then cuts the source region, so together they
    fill the area exactly (cover) with no black bars.
    """
⋮----
scale = max(
rect_w = int(round(source_width * scale))
rect_h = int(round(source_height * scale))
desired_x = int(
desired_y = int(
x = max(
y = max(
⋮----
"""Scale a cover rect by ``zoom`` keeping the face point fixed."""
base_w = int(rect["width"])
base_h = int(rect["height"])
new_w = max(1, int(round(base_w * float(zoom))))
new_h = max(1, int(round(base_h * float(zoom))))
face_x = float(rect["x"]) + float(center_x_frac) * base_w
face_y = float(rect["y"]) + float(center_y_frac) * base_h
new_x = int(round(face_x - float(center_x_frac) * new_w))
new_y = int(round(face_y - float(center_y_frac) * new_h))
new_x = max(int(area_width) - new_w, min(0, new_x))
new_y = max(int(area_height) - new_h, min(0, new_y))
⋮----
"""Close-up qtblend rect filling the upper half with the face.

    No ``avfilter.crop`` on V1: the rect scales the uncropped
    producer around the face box; V2 covers the bottom half at
    full opacity so MLT never letterboxes the cropped producer.
    """
⋮----
eff_bw = float(bw) if float(bw) > 0 else 0.11
eff_bh = float(bh) if float(bh) > 0 else 0.16
face_w_px = max(eff_bw, 0.08) * float(source_width)
face_h_px = max(eff_bh, 0.12) * float(source_height)
base_cover = max(
target_scale = min(
# Keep the qtblend rect within 4x the canvas width: the vf-core
# framing validator flags wider rects as a double crop.
scale_cap = min(
⋮----
rect_w = int(round(float(source_width) * scale))
rect_h = int(round(float(source_height) * scale))
⋮----
x = max(int(area_width) - rect_w, min(0, desired_x))
y = max(int(area_height) - rect_h, min(0, desired_y))
⋮----
"""Median ``(cx, cy, bw, bh)`` of face points inside a clip window."""
segment_points = [
⋮----
"""Return an exact-aspect screen crop (w, h, x, y), facecam-free.

    The crop matches ``target_width / bottom_h`` (9:8) with even
    dimensions, excludes the presenter's facecam band/quadrant
    horizontally, caps the width at 56% of the source and centers
    vertically (moving away from the face when the presenter is
    centered).
    """
sw = max(2, int(source_width))
sh = max(2, int(source_height))
tw = max(1, int(target_width))
bh_px = max(1, int(bottom_h))
divisor = gcd(tw, bh_px)
ratio_w = tw // divisor
ratio_h = bh_px // divisor
step_w = ratio_w * 2
step_h = ratio_h * 2
max_w = max(2, int(sw * 0.56))
margin_x = 0.22 if float(bw) <= 0 else max(float(bw) * 1.85, 0.18)
face_bh = float(bh) if float(bh) > 0 else 0.16
centered = 0.45 < float(cx) < 0.55
left_floor = 0
⋮----
avail_w = max(
crop_x = 0
⋮----
left_floor = min(
avail_w = max(int(sw * 0.42), sw - left_floor)
crop_x = -1
⋮----
avail_w = max_w
⋮----
width_limit = min(max_w, avail_w, sw)
k_max = min(
⋮----
crop_w = k_max * step_w
crop_h = k_max * step_h
⋮----
fallback_w = max(2, min(width_limit, sw) - min(width_limit, sw) % 2)
crop_w = fallback_w
crop_h = max(2, min(sh, int(round(crop_w * bh_px / tw))))
⋮----
crop_h = max(2, crop_h)
⋮----
crop_x = max(left_floor, sw - crop_w)
crop_x = max(0, min(crop_x, max(0, sw - crop_w)))
⋮----
face_top_px = int(
face_bottom_px = int(
⋮----
crop_y = face_bottom_px
⋮----
crop_y = face_top_px - crop_h
⋮----
crop_y = max(0, (sh - crop_h) // 2)
⋮----
crop_y = max(0, min(crop_y, max(0, sh - crop_h)))
⋮----
"""Extract a 1080x960 screen-only clip cropped away from the facecam."""
⋮----
temporary = dest_mkv.with_name(
⋮----
prepare_sec = max(0.0, float(duration_sec)) + 0.12
graph = (
args: list[str] = [
⋮----
def _even_ceil(value: float) -> int
⋮----
number = max(2, int(ceil(float(value))))
⋮----
"""Prepare a cover + Ken Burns bottom clip at exact target geometry."""
width = int(target_width)
height = int(target_height)
⋮----
frame_rate = max(1.0, float(fps))
prepare_sec = max(0.1, float(duration_sec)) + 0.15
suffix = source_media.suffix.casefold()
motion = ("zoom_in", "zoom_out", "pan_left", "pan_right")[
total_frames = 1
source_in = 0.0
⋮----
oriented = ImageOps.exif_transpose(image)
⋮----
motion_duration = prepare_sec
total_frames = max(
scale_factor = 1.14
⋮----
probe = probe_media(source_media)
⋮----
source_width = int(probe.width)
source_height = int(probe.height)
⋮----
source_in = max(0.0, float(source_in_sec))
available_duration = float(probe.duration_sec) - source_in
⋮----
motion_duration = min(
scale_factor = 1.10
⋮----
pre_w = _even_ceil(width * scale_factor)
pre_h = _even_ceil(height * scale_factor)
target_aspect = width / height
source_aspect = source_width / max(1, source_height)
⋮----
motion = "pan_up" if motion == "pan_left" else "pan_down"
scale_prefix = (
⋮----
motion_denom = max(
⋮----
zoom_expr = f"1+0.10*on/{motion_denom}"
⋮----
zoom_expr = f"max(1.0,1.10-0.10*on/{motion_denom})"
⋮----
duration_expr = f"{max(0.1, float(motion_duration)):.6f}"
⋮----
pan_x = f"(in_w-out_w)*(1-t/{duration_expr})"
pan_y = "(in_h-out_h)/2"
⋮----
pan_x = f"(in_w-out_w)*t/{duration_expr}"
⋮----
pan_x = "(in_w-out_w)/2"
pan_y = f"(in_h-out_h)*(1-t/{duration_expr})"
⋮----
pan_y = f"(in_h-out_h)*t/{duration_expr}"
⋮----
args: list[str] = [find_ffmpeg(), "-y"]
⋮----
clip_end = clip.timeline_in_frame + clip.duration_frames
prevailing = global_keyframes[0]
⋮----
prevailing = keyframe
points: list[dict[str, Any]] = [
⋮----
offset = int(keyframe["frame_offset"])
⋮----
source_aspect = source_width / source_height
⋮----
crop_w = max(1, int(round(source_height * aspect)))
crop_h = source_height
⋮----
crop_w = source_width
crop_h = max(1, int(round(source_width / aspect)))
center_x = center_x_frac * source_width
center_y = center_y_frac * source_height
left = max(
top = max(
⋮----
"""(cx, cy, bw, bh, in_corner) medians; in_corner if any point is."""
⋮----
"""Safe face crop from median point (None when no size known)."""
⋮----
"""Single exact cover crop (full source height), centered at cx."""
crop_w = int(round(source_height * aspect_w / max(1, aspect_h)))
⋮----
crop_w = max(2, min(int(source_width), crop_w))
cx = min(1.0, max(0.0, float(cx_frac)))
left = int(round(cx * source_width - crop_w / 2.0))
left = max(0, min(int(source_width) - crop_w, left))
⋮----
"""Slice the parent job's AudioEnvelope to the Short window."""
⋮----
candidates: list[Path] = []
⋮----
source_path = next(
⋮----
envelope = read_json_model(source_path, AudioEnvelope)
except Exception:  # noqa: BLE001 - envelope is optional media
⋮----
hop_ms = int(envelope.hop_ms or 10)
start_bin = int(round(float(start_sec) * 1000.0 / hop_ms))
end_bin = int(round(float(end_sec) * 1000.0 / hop_ms))
sliced = envelope.model_copy(
dest = state_dir / "edited_audio_envelope.json"
⋮----
_ALIGNED_SAMPLE_RATE = 48000
⋮----
"""Copy vf-cut aligned_words entries overlapping the Short window.

    Discovery mirrors vf-captions: the original job's
    ``cut_aligned_words_path``, then ``aligned_words.json`` under the
    project/job dirs (and their ``work/`` subdirs). Entry timestamps
    are source-clock samples, preserved verbatim so the Short's
    captions stage can reuse CTC timings (source times are kept by
    the sliced transcript).
    """
⋮----
project_dir = _resolve_path(original_job_dir, original_job.project_dir)
⋮----
payload = json.loads(
⋮----
def _keep(item: object) -> bool
⋮----
start_sample = item.get("start_sample")
end_sample = item.get("end_sample")
⋮----
item_start = float(start_sample) / _ALIGNED_SAMPLE_RATE
item_end = float(end_sample) / _ALIGNED_SAMPLE_RATE
⋮----
def _with_relative_times(item: object) -> object
⋮----
def _filter_value(value: object) -> Any
⋮----
kept = [
⋮----
entries = payload.get("entries")
⋮----
filtered_entries = {
out_payload: dict[str, Any] = {
has_items = any(
⋮----
out_payload = filtered_entries
⋮----
out_payload = {
⋮----
dest = short_dir / "aligned_words.json"
⋮----
temporary = dest.with_name(
⋮----
rgb = ImageOps.exif_transpose(image).convert("RGB")
target_size = (int(width), int(height))
background = ImageOps.fit(
background = background.filter(
background = ImageEnhance.Brightness(background).enhance(0.65)
foreground = ImageOps.contain(
canvas = background.copy()
⋮----
def _sanitize_name(raw: str) -> str
⋮----
cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", raw).strip("-_")
⋮----
"""Face points reusing scene-map measurements (no OpenCV pass)."""
points: list[FaceTrackPoint] = []
tracking: list[dict[str, Any]] = []
⋮----
overlap_start = max(float(segment.start_sec), float(start_sec))
overlap_end = min(float(segment.end_sec), float(end_sec))
⋮----
midpoint = (overlap_start + overlap_end) / 2.0
⋮----
"""Write publication-ready upload notes for one Short."""
sentences = [
title = (sentences[0][:80] if sentences else short_name).strip()
description = " ".join(sentences)[:300].strip()
words: dict[str, int] = {}
⋮----
token = word.word.strip(".,;:!?").casefold()
⋮----
hashtags = ["#shorts"]
⋮----
tag = "#" + token
⋮----
body = (
target = short_dir / "SHORTS_UPLOAD.md"
⋮----
"""Rotate bottom media items every ``window_sec`` (cover/blur).

    ``window_sec=None`` picks a proportional window
    (``min(6, max(4, duration / len(paths)))``). Each path is
    prepared at most once and reused across loops; paths never
    shown are returned as ``unused_paths``.
    """
fps = profile.fps_num / max(1, profile.fps_den)
⋮----
duration_sec = short_frames / max(1.0, fps)
window_sec = min(
window_frames = max(1, int(round(float(window_sec) * fps)))
prepared: dict[Path, dict[str, Any]] = {}
rect = _static_rect(
⋮----
cursor = 0
window_index = 0
⋮----
take_window = min(window_frames, short_frames - cursor)
path_idx = window_index % len(paths)
path = paths[path_idx]
⋮----
entry = prepared[path]
asset_id = entry["asset_id"]
⋮----
usable = entry["usable_frames"]
source_in = entry["source_in_frame"]
remaining = take_window
position = cursor
⋮----
take = min(usable, remaining)
⋮----
final_assets = [item["asset"] for item in prepared.values()]
unused_paths = [
⋮----
"""Median corner/screen facecam box used when a segment lacks a face."""
⋮----
overlapping = [
candidates = [
⋮----
corner_points = [point for point in points if point.in_corner]
⋮----
"""Overlap-weighted (screen, face, corner) flags for one clip."""
duration = max(1e-6, float(end_sec) - float(start_sec))
screen = face = corner = 0.0
⋮----
overlap = max(
⋮----
"""Re-encode a rotated bottom video upright, cover-cropped."""
⋮----
height = int(bottom_h)
⋮----
"""Prepare one rotating bottom item (cover MKV or blur proxy)."""
asset_id = f"{clean_name}_bottom{index}"
suffix = path.suffix.casefold()
broll_dir = output / clean_name / "_dados" / "assets" / "broll"
⋮----
probe = probe_media(path)
⋮----
original_name = path.name
path = _normalize_rotated_bottom(
⋮----
prepared = _prepare_bottom_cover_clip(
⋮----
prepared_probe = probe_media(prepared)
⋮----
frames = int(
asset = KdenliveAsset(
⋮----
prepared = _prepare_bottom_image_blurbg(
⋮----
prepared = _prepare_bottom_video_blurbg(
⋮----
"""Prepare one bottom media as cover+Ken Burns MKV placed in V2."""
suffix = bottom_path.suffix.casefold()
⋮----
prepared_path = bottom_path
⋮----
probe = probe_media(bottom_path)
⋮----
original_name = bottom_path.name
prepared_path = _normalize_rotated_bottom(
⋮----
probe = probe_media(prepared_path)
⋮----
usable = max(1, frames)
⋮----
take = min(usable, int(short_frames) - cursor)
⋮----
"""Create a 9:16 Short envelope project without generating MP4."""
_create_started = time.perf_counter()
⋮----
output = Path(output_dir)
_raw_bottoms = list(bottom_media_paths or [])
⋮----
_raw_bottoms = [bottom_media_path]
subtitle_path: Path | None = None
⋮----
subtitle_path = Path(subtitle_ass_path).expanduser()
⋮----
subtitle_path = Path.cwd() / subtitle_path
⋮----
subtitle_path = subtitle_path.resolve()
⋮----
_candidate = Path(job_state_path).expanduser()
⋮----
_cloned: dict[str, Any] = {}
⋮----
_cloned = clone_cached_base_job(
except Exception:  # noqa: BLE001 - cache is best-effort
_cloned = {}
⋮----
job_state_path = Path(
⋮----
video_path = str(_candidate)
job_state_path = None
transcript: EditedTranscript
base: BaseTimeline
source_video: Path
original_job: JobState | None = None
original_job_dir: Path | None = None
original_job_path: Path | None = None
⋮----
original_job_path = Path(job_state_path).expanduser()
original_job_dir = original_job_path.resolve().parent
original_job = read_json_model(original_job_path, JobState)
base = _load_base_timeline(original_job, original_job_path)
transcript = _load_transcript(
source_video = _resolve_path(
⋮----
video = Path(str(video_path)).expanduser().resolve()
base = base_timeline_from_video(video)
⋮----
source_video = video
⋮----
_raw_bottoms = _discover_job_broll_media(
bottom_paths: list[Path] = []
⋮----
_candidate = Path(str(_raw)).expanduser()
⋮----
_candidate = Path.cwd() / _candidate
⋮----
bottom_path: Path | None = bottom_paths[0] if bottom_paths else None
⋮----
scene_map_obj: SceneMap | None = None
⋮----
_job_profile = resolve_job_profile(original_job)
⋮----
speaker_x_hint = float(_job_profile.speaker_x_hint)
scene_map_obj = load_scene_map(original_job)
edited_duration = float(base.edited_duration_sec)
⋮----
edited_duration = float(transcript.edited_duration_sec)
⋮----
end_sec = min(float(end_sec), edited_duration)
⋮----
original_profile = base.profile
source_asset = next(
source_width = int(
source_height = int(
⋮----
source_width = original_profile.width
⋮----
source_height = original_profile.height
⋮----
sliced_base = slice_base_timeline(
sliced_transcript = slice_edited_transcript(
short_duration = float(sliced_base.edited_duration_sec)
short_frames = max(
⋮----
clean_name_early = _sanitize_name(short_name)
⋮----
tracking_method = "centered_fallback"
segment_tracking: list[dict[str, Any]] = []
short_warnings: list[str] = []
bottom_media_repeat_factor = 0.0
adapted_non_screen_segments_count = 0
pip_segments_count = 0
⋮----
_unique_bottom_duration = 0.0
⋮----
bottom_media_repeat_factor = round(
⋮----
source_segments = map_edited_window_to_source(
⋮----
scene_points: list[FaceTrackPoint] = []
scene_tracking: list[dict[str, Any]] = []
⋮----
points = scene_points
tracking_method = "scene_map"
segment_tracking = scene_tracking
⋮----
speaker_cx_median = float(
⋮----
speaker_cx_median = float(speaker_x_hint)
⋮----
speaker_cx_median = 0.5
⋮----
video_tracks = [
⋮----
_tracks = []
⋮----
sliced_base = sliced_base.model_copy(
⋮----
# Cover-fill qtblend per clip (no avfilter.crop): the
# uncropped producer is scaled to cover the whole
# 1080x1920 canvas (never letterboxed by MLT's crop
# normalizer) and camera_fx composes cleanly on top via
# the envelope's base-transform composition.
_fps_ff = sliced_base.profile.fps_num / max(
_corner_warned = False
new_tracks: list[KdenliveTrackSpec] = []
⋮----
clips = []
⋮----
_clip_start = clip.timeline_in_frame / _fps_ff
_clip_end = (
_seg_points = [
_cx = (
_cy = (
_bw = (
_rect = _cover_area_rect(
⋮----
_corner_warned = True
_rect = _zoom_cover_rect(
⋮----
is_speaker_split = layout == "screen_speaker_split"
⋮----
top_h = int(target_height) // 2
⋮----
top_h = int(round(int(target_height) * float(split_ratio)))
⋮----
top_h = max(2, min(int(target_height) - 2, top_h))
bottom_h = int(target_height) - top_h
⋮----
center_x = float(statistics.median(p.cx for p in points))
center_y = float(statistics.median(p.cy for p in points))
⋮----
center_x = 0.5
center_y = 0.5
presenter_crop: KdenliveCropSpec | None = None
⋮----
presenter_crop = _safe_face_crop_spec(
# Cover rect (not a static rect): MLT's avfilter.crop does
# not propagate cropped geometry to a following qtblend, so
# the rect must frame the uncropped producer to cover the
# top area in every MLT build (Kdenlive included).
top_rect = _cover_area_rect(
⋮----
_median_bw = float(
⋮----
top_rect = _zoom_cover_rect(
bottom_rect = _static_rect(
new_tracks = []
_fps = (
_fallback_pip: tuple[float, float, float, float] | None = None
_seg_full_face: set[tuple[int, int]] = set()
⋮----
_fallback_pip = _compute_fallback_pip(
⋮----
_abs_start = float(start_sec) + (
_abs_end = _abs_start + (
_key = (
⋮----
adapted_non_screen_segments_count = len(
⋮----
_clip_start = clip.timeline_in_frame / _fps
⋮----
_seg_key = (
⋮----
# Genuine full-presenter camera segment:
# cover the whole 9:16 frame.
_seg_crop = None
_seg_rect = _cover_area_rect(
⋮----
# Screen/no-face segment: pure qtblend
# close-up of the presenter face (no
# avfilter.crop) using fallback PiP when
# available; V2 covers the bottom half.
⋮----
_seg_rect = _closeup_face_rect(
⋮----
_seg_crop = presenter_crop
_seg_rect = top_rect
⋮----
clean_name = _sanitize_name(short_name)
⋮----
prepared_bottom = _prepare_bottom_image_blurbg(
bottom_asset = KdenliveAsset(
bottom_clips = [
⋮----
bottom_path = _normalize_rotated_bottom(
⋮----
prepared_bottom_video = _prepare_bottom_video_blurbg(
⋮----
prepared_probe = probe_media(prepared_bottom_video)
⋮----
first_clip = video_tracks[0].clips[0] if (
new_bottom_assets: list[KdenliveAsset] = []
⋮----
# Screen segments in V2 are pre-cut 1080x960 MKVs
# cropped away from the facecam (no avfilter.crop,
# zero presenter leak) placed with a static rect in
# the bottom half. Full-presenter segments keep
# full_face in V1 and stay out of V2.
_mirror_clips = list(video_tracks[0].clips)
⋮----
_mirror_clips = [
⋮----
pip_segments_count = len(_mirror_clips)
_screen_rect = KdenliveTransformKeyframe.model_validate(
bottom_clips: list[KdenliveClipItem] = []
⋮----
_crop_rect = _compute_screen_only_crop(
_screen_asset_id = (
_screen_path = _prepare_screen_split_clip(
⋮----
_screen_probe = probe_media(_screen_path)
⋮----
_screen_frames = int(
⋮----
short_dir = output / clean_name
⋮----
layout_dados = ensure_project_layout(short_dir)
base_path = layout_dados.state_dir / f"{clean_name}_base_timeline.json"
transcript_out = (
job_path_out = layout_dados.state_dir / f"{clean_name}_job_state.json"
kdenlive_path = short_dir / f"{clean_name}.kdenlive"
⋮----
manifests: dict[str, str] = {}
completed = ["shorts"]
⋮----
captions_manifest = StageManifest(
captions_path = layout_dados.manifests_dir / "captions.json"
⋮----
aligned_words_path = _propagate_aligned_words(
envelope_path = _slice_audio_envelope(
⋮----
_video_fingerprint = compute_video_fingerprint(source_video)
except Exception:  # noqa: BLE001 - fingerprint is best-effort
_video_fingerprint = ""
job = JobState(
⋮----
upload_md_path = _write_shorts_upload_md(
⋮----
qa_sheet_path_str = ""
⋮----
qa_timestamps: list[float] | None = [
qa_payload = generate_qa_contact_sheet(
⋮----
qa_sheet_path_str = str(qa_payload.get("qa_sheet_path") or "")
⋮----
except Exception as exc:  # noqa: BLE001 - reported in warnings
⋮----
"""Render a Short .kdenlive to MP4 explicitly through melt."""
project = Path(kdenlive_path)
output = (
````

## File: vf-shorts/tests/test_shorts_phase2_kdenlive_e2e.py
````python
WIDTH = 1280
HEIGHT = 720
FPS = 30
⋮----
ffmpeg = find_ffmpeg()
⋮----
def _make_pattern_bottom_video(path: Path) -> Path
⋮----
def _make_pattern_bottom_image(path: Path) -> Path
⋮----
image = Image.new("RGB", (800, 600), (230, 120, 20))
draw = ImageDraw.Draw(image)
⋮----
def _transcript(video: Path) -> EditedTranscript
⋮----
words = [
⋮----
def _job(tmp_path: Path, video: Path) -> Path
⋮----
work = tmp_path / "job"
⋮----
clip = KdenliveClipItem(
base = BaseTimeline(
base_path = work / "base_timeline.json"
⋮----
transcript_path = work / "edited_transcript.json"
⋮----
job = JobState(
job_path = work / "job_state.json"
⋮----
def _write_ass(path: Path) -> Path
⋮----
raw = tmp_path / f"frame-{width}x{height}-{seconds:.2f}.rgb"
⋮----
data = np.frombuffer(raw.read_bytes(), dtype=np.uint8)
⋮----
def _xml_property(element: ET.Element, name: str) -> str
⋮----
prop = element.find(f"property[@name='{name}']")
⋮----
@pytest.mark.integration
def test_full_face_short_project_and_melt(tmp_path: Path) -> None
⋮----
video = _make_video(tmp_path / "base.mp4", color="blue")
job_path = _job(tmp_path, video)
result = create_short_project(
short_dir = tmp_path / "shorts out" / "short_01"
⋮----
report = validate_kdenlive_file(Path(result.kdenlive_path))
⋮----
root = ET.parse(result.kdenlive_path).getroot()
profile = root.find("profile")
⋮----
services = {
# full_face is cover-fill qtblend (no avfilter.crop at all).
⋮----
rendered = render_short_kdenlive(
frame = _extract_frame(
center = frame[640, 360].astype(int)
⋮----
@pytest.mark.integration
def test_split_screen_short_project_and_melt(tmp_path: Path) -> None
⋮----
green = _make_video(tmp_path / "green.mp4", color="green")
ass = _write_ass(tmp_path / "short.ass")
⋮----
short_dir = tmp_path / "shorts out" / "short_02"
⋮----
rects = [
crop_services = [
# V2 is a prepared 720x640 cover+Ken Burns MKV placed with a
# static rect (no avfilter.crop on V2).
sliced = read_json_model(
tracks = {track.name: track for track in sliced.tracks}
v2_clip = tracks["V2"].clips[0]
⋮----
v2_rect = v2_clip.transform_keyframes[0]
⋮----
v2_asset = next(
v2_path = Path(v2_asset.path)
⋮----
top_pixel = frame[100, 360].astype(int)
bottom_pixel = frame[1100, 360].astype(int)
⋮----
# 100% fill: corners of both halves carry media, never black bars.
top_corner = frame[10, 10].astype(int)
bottom_corner = frame[1270, 10].astype(int)
⋮----
video = _make_video(
bottom_video = _make_pattern_bottom_video(
bottom_image = _make_pattern_bottom_image(
job_path = _job_multi_cut(tmp_path, video, cuts=2)
⋮----
short_dir = tmp_path / "shorts out" / "cover_kb"
⋮----
tracks = {
v1_clips = tracks["V1"].clips
v2_clips = tracks["V2"].clips
⋮----
assets = {asset.asset_id: asset for asset in sliced.assets}
v2_asset_paths: set[str] = set()
⋮----
rect = clip.transform_keyframes[0]
⋮----
asset = assets[clip.asset_id]
path = Path(asset.path)
⋮----
image_a = _extract_frame(
image_b = _extract_frame(
video_a = _extract_frame(
video_b = _extract_frame(
⋮----
bottom = frame[960:]
black = (bottom < 10).all(axis=2)
⋮----
top = frame[:960].astype(int)
blue = (
⋮----
image_diff = np.abs(
⋮----
video_diff = np.abs(
⋮----
def test_create_short_validation_errors(tmp_path: Path) -> None
⋮----
green = _make_video(
⋮----
sliced = _read_model(Path(result.base_timeline_path), BaseTimeline)
bottom_track = next(
⋮----
bottom_asset_id = bottom_track.clips[0].asset_id
bottom_assets = [
⋮----
bottom_path = Path(bottom_assets[0].path)
⋮----
cursor = 0
⋮----
tiny = _make_video(
⋮----
class _BrightnessCascade
⋮----
def empty(self) -> bool
⋮----
def detectMultiScale(self, gray, **_kwargs)
⋮----
video = tmp_path / "bw.mp4"
⋮----
# Edited timeline shows white source [4,8] first, then black [0,4]:
# sampling edited-as-source would invert both windows below.
clips = [
work = tmp_path / "job2b"
⋮----
white_first = create_short_project(
⋮----
black_second = create_short_project(
⋮----
manual = create_short_project(
⋮----
centered = create_short_project(
⋮----
@pytest.mark.integration
def test_split_screen_bottom_blur_bg_proxy(tmp_path: Path) -> None
⋮----
green = _make_video(tmp_path / "green.mp4", color="green", seconds=2.0)
⋮----
@pytest.mark.integration
def test_short_qa_sheet_generated_vertical(tmp_path: Path) -> None
⋮----
sheet = Path(result.qa_sheet_path)
⋮----
short_root = Path(result.output_dir)
reports_dir = short_root / "_dados" / "relatorios"
⋮----
root_files = {
⋮----
def test_split_screen_bottom_media_mkv(tmp_path: Path) -> None
⋮----
green_mkv = _make_video(
⋮----
short_dir = tmp_path / "shorts mkv out" / "short_mkv"
⋮----
@pytest.mark.integration
def test_screen_speaker_split_project_and_melt(tmp_path: Path) -> None
⋮----
short_dir = tmp_path / "shorts out" / "short_speaker"
⋮----
base = read_json_model(
tracks = {track.name: track for track in base.tracks}
⋮----
top_rect = tracks["V1"].clips[0].transform_keyframes[0]
bottom_rect = tracks["V2"].clips[0].transform_keyframes[0]
# V1 close-up is pure qtblend (no avfilter.crop) and
# overscans the upper half so MLT shows no letterbox bars.
⋮----
# V2 is a pre-cut 1080x960 MKV (no avfilter.crop) placed at y=960.
⋮----
base_assets = {asset.asset_id: asset for asset in base.assets}
v2_asset = base_assets[tracks["V2"].clips[0].asset_id]
⋮----
top_pixel = frame[100, 540].astype(int)
bottom_pixel = frame[1500, 540].astype(int)
⋮----
def test_compute_screen_only_crop_contract() -> None
⋮----
common = {
⋮----
# Facecam on the right: crop stays on the left screen.
⋮----
# Facecam on the left: crop stays on the right screen.
⋮----
points = [
⋮----
def fake_track(*_args, **_kwargs)
⋮----
video = _make_screen_facecam_video(
job_path = _job1080(tmp_path, video)
⋮----
payload = json.loads(
⋮----
v1_clip = tracks["V1"]["clips"][0]
v2_clip = tracks["V2"]["clips"][0]
⋮----
top_rect = v1_clip["transform_keyframes"][0]
⋮----
bottom_rect = v2_clip["transform_keyframes"][0]
⋮----
assets = {
v2_asset = assets[v2_clip["asset_id"]]
v2_path = Path(v2_asset["path"])
⋮----
report = validate_final_project(
⋮----
bottom = frame[960:].astype(int)
red_top = (
red_bottom = (
green_bottom = (
black_top = (
⋮----
def test_aligned_words_propagated_to_short_job(tmp_path: Path) -> None
⋮----
job_dir = job_path.parent
⋮----
job = read_json_model(Path(result.job_state_path), JobState)
⋮----
propagated = Path(job.cut_aligned_words_path)
⋮----
payload = json.loads(propagated.read_text(encoding="utf-8"))
texts = [
⋮----
# Source-clock samples preserved verbatim for the captions CTC
# reuse pool (vf-captions is not a dependency of this venv).
item = payload["entries"]["clip_a"][0]
⋮----
total_frames = 240
per = total_frames // cuts
⋮----
job_path = _job_multi_cut(tmp_path, video, cuts=3)
⋮----
v1_clips = tracks["V1"]["clips"]
v2_clips = tracks["V2"]["clips"]
assets_by_id = {
⋮----
v2_asset = assets_by_id[v2_clip["asset_id"]]
⋮----
v1 = next(
v2 = next(
⋮----
v2_paths = [
⋮----
def _ctc_transcript(video: Path) -> EditedTranscript
⋮----
job = read_json_model(job_path, JobState)
transcript_path = Path(job.edited_transcript_path)
⋮----
scene_map = SceneMap(
scene_path = tmp_path / "job" / "scene_map.json"
⋮----
job = job.model_copy(
⋮----
calls = {"count": 0}
⋮----
def counting_tracker(*_args, **_kwargs)
⋮----
upload_path = Path(result.upload_md_path)
⋮----
sliced_words = [
⋮----
def _png_file(path: Path, color: tuple[int, int, int]) -> Path
⋮----
imgs = [
⋮----
v2_asset_paths = set()
⋮----
rect = clip["transform_keyframes"][0]
⋮----
asset = assets[clip["asset_id"]]
path = Path(asset["path"])
⋮----
job = read_json_model(
⋮----
asset_ids = {clip["asset_id"] for clip in v2["clips"]}
⋮----
clean = create_short_project(
⋮----
speaker = create_short_project(
⋮----
def _make_offset_subject_video(path: Path) -> Path
⋮----
video = _make_offset_subject_video(tmp_path / "offset.mp4")
# Job fixture with true 1920x1080 asset geometry (the shared
# _job helper declares 1280x720).
work = tmp_path / "job1080"
⋮----
base1080 = BaseTimeline(
⋮----
job1080 = JobState(
⋮----
short_dir = tmp_path / "shorts out" / "centered_short"
root_files = sorted(
⋮----
raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
⋮----
_short_job = read_json_model(Path(result.job_state_path), JobState)
⋮----
mask = (
columns = np.where(mask.any(axis=0))[0]
⋮----
centroid_x = float(columns.mean())
⋮----
# Zero black bars: top/bottom rows carry the blue source.
⋮----
video = _make_offset_subject_video(tmp_path / "offset2.mp4")
⋮----
def test_short_slices_parent_audio_envelope(tmp_path: Path) -> None
⋮----
envelope_path = tmp_path / "job" / "edited_audio_envelope.json"
envelope = AudioEnvelope(
⋮----
job = read_json_model(job_path, JobState).model_copy(
⋮----
short_job = read_json_model(
⋮----
def _job1080(tmp_path: Path, video: Path) -> Path
⋮----
video = _make_offset_subject_video(tmp_path / "offset_fx.mp4")
⋮----
short_job_path = Path(result.job_state_path)
short_job = read_json_model(short_job_path, JobState)
motion = _StageManifest(
motion_path = (
⋮----
updated_job = short_job.model_copy(
⋮----
work = tmp_path / "joblong"
⋮----
frames = int(round(seconds * FPS))
⋮----
transcript = _transcript(video).model_copy(
⋮----
def _bottom_images(tmp_path: Path, count: int) -> list[Path]
⋮----
paths: list[Path] = []
colors = [
⋮----
path = tmp_path / f"bottom{index}.png"
⋮----
job_path = _job_long(tmp_path, video, seconds=36.0)
bottoms = _bottom_images(tmp_path, 8)
⋮----
base_payload = json.loads(
bottom_assets = {
⋮----
job_path = _job_long(tmp_path, video, seconds=22.0)
bottoms = _bottom_images(tmp_path, 10)
⋮----
scene_path = job_path.parent / "scene_map.json"
⋮----
job_path = _with_scene_map(
⋮----
# Only the screen segment (first half) is mirrored in V2.
⋮----
# Screen segment uses pure qtblend close-up on V1 (no crop)...
⋮----
closeup_rect = v1_clips[0]["transform_keyframes"][0]
⋮----
# ...while the full-presenter segment covers the whole frame.
⋮----
rect = v1_clips[1]["transform_keyframes"][0]
⋮----
job_path = _job_multi_cut(
⋮----
def _write_rotated_video(path: Path) -> Path
⋮----
payload = bytearray(path.read_bytes())
tkhd_at = payload.find(b"tkhd")
⋮----
version = payload[tkhd_at + 4]
matrix_at = (tkhd_at - 4) + (56 if version == 1 else 48)
⋮----
rotated = _write_rotated_video(tmp_path / "rodado.mp4")
⋮----
short_dir = tmp_path / "shorts out" / "short_rotated"
uprights = list(short_dir.rglob("*_upright.mkv"))
⋮----
meta_video = tmp_path / "meta_video.mkv"
⋮----
asset_video = tmp_path / "asset_video.mkv"
⋮----
asset_image = tmp_path / "asset_image.png"
⋮----
unapproved = tmp_path / "unapproved.mkv"
⋮----
background = tmp_path / "cover_bg.png"
⋮----
missing = tmp_path / "missing.mkv"
manifest = StageManifest(
manifest_path = work / "manifests" / "broll.json"
⋮----
discovered = _discover_job_broll_media(job_path, job)
⋮----
limited = _discover_job_broll_media(job_path, job, max_items=2)
⋮----
manifest_no_meta = manifest.model_copy(update={"meta": {}})
⋮----
fallback = _discover_job_broll_media(job_path, job)
⋮----
broll_clip = _make_video(
⋮----
manifest_path = job_path.parent / "manifests" / "broll.json"
⋮----
v2_assets = [
````

## File: vf-broll/src/vf_broll/slot_selector.py
````python
"""Deterministic B-roll slot suggestion from an edited transcript."""
⋮----
_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÿ0-9]+")
_UPPER_ENTITY_RE = re.compile(r"\b[A-Z]{2,}\b")
DEFAULT_ANCHOR_LEAD_SEC = 0.5
MAX_ANCHOR_LEAD_SEC = 1.0
⋮----
_STOPWORDS = {
⋮----
_VISUAL_TERMS = {
⋮----
def _sentence_text(sentence: EditedSentence) -> str
⋮----
def _content_terms(text: str) -> list[str]
⋮----
terms: list[str] = []
⋮----
normalized = raw.casefold()
⋮----
text = _sentence_text(sentence)
terms = _content_terms(text)
signals: list[str] = []
score = 1.0
⋮----
visual = [term for term in terms if term in _VISUAL_TERMS]
⋮----
_fold = fold_text
⋮----
_STOPWORDS_FOLDED = {_fold(term) for term in _STOPWORDS} | {
_VISUAL_FOLDED = {_fold(term) for term in _VISUAL_TERMS}
⋮----
def _clean_token(word: str) -> str
⋮----
_TECH_ACRONYMS = {"ia", "ai", "api", "gpu", "llm", "sql", "svg", "cli"}
⋮----
def _is_valid_anchor_word(word: str) -> bool
⋮----
"""True for alphabetic anchors (len >= 3) or known tech acronyms.

    Rejects punctuation/digit artefacts such as ".5", ".168" or "3,"
    (cleaned to pure digits) and one-letter tokens.
    """
folded = _fold(_clean_token(word))
⋮----
letters = sum(1 for character in folded if character.isalpha())
⋮----
"""Best visual/entity anchor word (never a stopword), or None.

    With ``window=(start, end)`` only words overlapping the window
    are considered, so the anchor always belongs to the slot's
    covered text.
    """
best: EditedWord | None = None
best_key: tuple[int, int, int, int] | None = None
⋮----
cleaned = _clean_token(word.word)
⋮----
folded = _fold(cleaned)
⋮----
visual = 1 if folded in _VISUAL_FOLDED else 0
entity = 1 if (
key = (visual, entity, len(folded), index)
⋮----
best_key = key
best = word
⋮----
words: list[str] = []
⋮----
covered = _covered_text(transcript, start, end)
anchor = _pick_anchor_word(sentence, window=(start, end))
⋮----
# No content word inside the window: fall back to the first
# valid token of the covered text itself (never a word from
# outside [start, end]).
⋮----
_PT_EN_TERMS: dict[str, str] = {
⋮----
_CONCEPT_QUERIES: tuple[tuple[str, str], ...] = (
⋮----
_BLOCKED_QUERIES = frozenset(
_FALLBACK_QUERIES = (
⋮----
def _fallback_query(window_index: int) -> str
⋮----
_GENERIC_BANNED_QUERIES = frozenset(
⋮----
_GENERIC_BANNED_FOLDED = frozenset(
_ABSTRACT_SINGLE_NOUNS = frozenset(
⋮----
_SCENE_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
⋮----
_EN_VISUAL_WHITELIST = frozenset(
⋮----
def _is_allowed_untranslated_token(folded: str) -> bool
⋮----
def _query_is_clean_english(query: str) -> bool
⋮----
tokens = _TOKEN_RE.findall(_fold(query))
⋮----
def _scene_for_folded(folded_text: str) -> str | None
⋮----
"""Concrete 2-4 word EN scene for folded text, by keyword."""
padded = f" {_fold(folded_text)} "
⋮----
"""Guarantee >= 2 concrete words and zero banned single terms."""
out: list[str] = []
⋮----
folded = _fold(query)
words = query.split()
⋮----
scene = _scene_for_folded(folded_text) or _scene_for_folded(
⋮----
scene = _scene_for_folded(folded) or _scene_for_folded(
⋮----
expanded = scene or ""
⋮----
expanded = scene or f"{query} closeup view"
⋮----
scene = _scene_for_folded(folded_text)
⋮----
"""Derive 1-3 short English visual-noun queries (never generics)."""
queries: list[str] = []
folded_text = _fold(f"{text} {covered_text}")
⋮----
nouns: list[str] = []
⋮----
def _add_noun(raw: str, *, allow_untranslated: bool = False) -> None
⋮----
folded = _fold(_clean_token(raw))
⋮----
english = _PT_EN_TERMS.get(folded)
⋮----
noun = english
⋮----
noun = folded
⋮----
noun = ""
⋮----
covered_terms = _content_terms(covered_text)
⋮----
# No EN dictionary coverage for these terms: fall back to the
# original nominal terms so the slot still gets a real query.
⋮----
cleaned: list[str] = []
⋮----
concrete = _ensure_concrete_queries(
validated = [
⋮----
_MOTIONS: tuple[KenBurnsMotion, ...] = (
⋮----
latest = half_end - slot_duration_sec
⋮----
anchor_word_sec = min(max(anchor_word_sec, start), end)
⋮----
anchor_lead_sec = _anchor_lead_for(
⋮----
anchor_lead_sec = 0.0 if anchor_lead_sec is None else anchor_lead_sec
anchor_lead_sec = round(
⋮----
"""Sentence-arc duration clamped to the pacing bounds."""
⋮----
raw = anchor.edited_end_sec + 1.4 - start
⋮----
half_span = max(0.0, float(half_end) - float(allow_start))
floor = min(2.0, float(transcript.edited_duration_sec))
⋮----
def _minimum_slot_floor(duration: float) -> float
⋮----
allow_start = max(half_start, min(skip_initial_sec, half_end))
best: tuple[float, EditedSentence, list[str], list[str]] | None = None
fallback: tuple[float, EditedSentence, list[str], list[str]] | None = None
⋮----
candidate_key = (score, -sentence.edited_start_sec)
entry = (score, sentence, terms, signals)
is_avoided = (
target = fallback if is_avoided else best
current = target
⋮----
fallback = entry
⋮----
best = entry
⋮----
best = fallback
⋮----
anchor = _pick_anchor_word(sentence, window=(allow_start, half_end))
sentence_floor = float(sentence.edited_start_sec)
lower_bound = max(allow_start, sentence_floor)
anchor_word = ""
anchor_sec_value: float | None = None
⋮----
anchor_word = anchor.word
anchor_sec_value = min(
start = max(
⋮----
start = _clamp_start(
effective = _effective_slot_duration(
end = min(half_end, start + effective)
min_dur = _slot_min_duration(
⋮----
earliest = lower_bound
⋮----
earliest = max(
start = max(earliest, float(half_end) - min_dur)
end = min(float(half_end), max(end, start + min_dur))
⋮----
center = (half_start + half_end) / 2.0
overlapping = [
sentence = overlapping[0] if overlapping else None
anchor = (
sentence_floor = (
⋮----
text = _sentence_text(sentence) if sentence else ""
⋮----
floor = _minimum_slot_floor(duration)
⋮----
videos = [s for s in slots if s.recommended_kind == "video"]
images = [s for s in slots if s.recommended_kind == "image"]
result: list[BrollSlotSuggestion] = []
video_index = 0
image_index = 0
⋮----
prefer_video = len(result) % 2 == 0
⋮----
"""Sub-intervals of ``[start, end]`` not covered by ``blocked``."""
gaps: list[tuple[float, float]] = []
cursor = start
⋮----
block_start = max(block_start, start)
block_end = min(block_end, end)
⋮----
cursor = max(cursor, block_end)
⋮----
full_windows = int(math.floor(duration / density_sec))
tail_sec = duration - full_windows * density_sec
window_count = max(
⋮----
window_count = 1
paired: list[BrollSlotSuggestion] = []
screen_windows = (
⋮----
window_start = window * density_sec
window_end = min((window + 1) * density_sec, duration)
⋮----
midpoint = (window_start + window_end) / 2.0
halves: list[tuple[BrollKind, float, float, KenBurnsMotion]] = [
_avoid_start: float | None = None
⋮----
slot = _best_slot_in_half(
⋮----
slot = _anchor_slot(
⋮----
# Shift inside the same density window: search the
# free (non-screen, unoccupied) sub-intervals before
# giving up on this half's slot.
occupied = [
replacement: BrollSlotSuggestion | None = None
⋮----
replacement = _best_slot_in_half(
⋮----
replacement = _anchor_slot(
⋮----
replacement = None
slot = replacement
⋮----
_warning = "broll_skipped_screen_recording_windows"
⋮----
_anchor_sentence = _sentence_at(
⋮----
_avoid_start = float(
⋮----
previous = paired[-1]
distance = _interval_distance(
⋮----
shifted_start = previous.end_sec + min_gap_sec
shifted_end = shifted_start + (
⋮----
updated_anchor_sec = (
slot = slot.model_copy(
⋮----
duration = transcript.edited_duration_sec
candidates: list[BrollSlotSuggestion] = []
⋮----
allow_start = max(
anchor = _pick_anchor_word(sentence, window=(allow_start, duration))
⋮----
start = min(max(lower_bound, sentence_floor), duration)
⋮----
end = min(duration, start + effective)
⋮----
kind = (
⋮----
anchor_sec = (
⋮----
cap = max_slots if max_slots > 0 else len(candidates)
selected: list[BrollSlotSuggestion] = []
⋮----
ordered = sorted(selected, key=lambda item: item.start_sec)
⋮----
windows = _screen_windows(scene_map)
⋮----
kept = [
⋮----
def _occupancy_windows(occupancy: Any) -> list[tuple[float, float]]
⋮----
"""Occupied intervals that B-roll slots must avoid (V3/camera_fx)."""
⋮----
"""Drop slots overlapping ``v1_camera_fx``/V3 occupancy windows."""
windows = _occupancy_windows(occupancy)
⋮----
windows: list[tuple[float, float]] = []
⋮----
sentence = _sentence_at(transcript, (start + end) / 2.0)
⋮----
text = _covered_text(transcript, start, end)
⋮----
"""Second pass: close 1 video + 1 image per eligible window."""
filled = list(slots)
⋮----
occupancy_windows = _occupancy_windows(occupancy)
required = max(
fill_gap = 0.8
windows = _window_bounds(duration, density_sec)
⋮----
present = {
missing = [
⋮----
base_blockers = [*screen_windows, *occupancy_windows]
⋮----
blockers = list(base_blockers)
⋮----
motion = _MOTIONS[
chosen: BrollSlotSuggestion | None = None
⋮----
valid = (
⋮----
span = min(
⋮----
forced = _forced_fill_slot(
⋮----
slot = forced
valid = True
⋮----
chosen = slot
⋮----
"""Suggest deterministic B-roll windows from edited sentences.

    With ``pair_video_and_image=True`` (default) every ``density_sec``
    window yields one ``video`` slot in its first half and one ``image``
    slot in its second half, guaranteeing at least that density.
    ``max_slots=0`` means unlimited (density-based); a positive value
    truncates keeping video/image balance.
    """
⋮----
pre_roll_sec = max(0.0, min(0.35, float(pre_roll_sec)))
⋮----
duration = float(transcript.edited_duration_sec)
⋮----
dense_slots = _dense_slots(
dense_slots = _drop_screen_slots(
dense_slots = _drop_occupancy_slots(dense_slots, occupancy)
dense_slots = _filter_min_slot_duration(dense_slots, duration)
⋮----
slots = _paired_slots(
slots = _drop_screen_slots(
slots = _drop_occupancy_slots(slots, occupancy)
slots = _filter_min_slot_duration(slots, duration)
slots = _fill_paired_window_slots(
⋮----
legacy = _legacy_slots(
legacy = _drop_screen_slots(
legacy = _drop_occupancy_slots(legacy, occupancy)
⋮----
"""2-3 slots of min..max seconds per density window."""
⋮----
parts_n = max(1, min(4, int(slots_per_45s)))
mid_duration = (min_slot_duration_sec + max_slot_duration_sec) / 2.0
slots: list[BrollSlotSuggestion] = []
window_start = 0.0
window_index = 0
⋮----
window_end = min(duration, window_start + density_sec)
window_len = window_end - window_start
effective_parts = max(
part_len = window_len / effective_parts
⋮----
part_start = window_start + part * part_len
part_end = window_start + (part + 1) * part_len
kind: BrollKind = (
⋮----
new_start = max(
new_end = min(
rounded_start = round(float(new_start), 6)
rounded_end = round(float(new_end), 6)
⋮----
window_start = window_end
⋮----
"""Contiguous 100% coverage in min..max blocks (zero gaps)."""
⋮----
target = min(
boundaries = [0.0]
cursor = 0.0
sentence_starts = sorted(
⋮----
remaining = duration - cursor
⋮----
end = duration
⋮----
end = cursor + target
snapped = [
⋮----
end = min(
⋮----
end = max(end, cursor + min_slot_duration_sec)
end = min(end, cursor + max_slot_duration_sec)
⋮----
cursor = float(end)
⋮----
block_start = boundaries[index]
block_end = boundaries[index + 1]
⋮----
kind: BrollKind = "video" if index % 2 == 0 else "image"
motion = _MOTIONS[index % len(_MOTIONS)]
midpoint = (block_start + block_end) / 2.0
sentence = _sentence_at(transcript, midpoint)
⋮----
text = _covered_text(transcript, block_start, block_end)
⋮----
slot = _make_slot(
````

## File: vf-core/src/vf_core/envelope.py
````python
"""Cumulative Kdenlive envelope compiler for staged assets."""
⋮----
class BaseTimeline(BaseModel)
⋮----
model_config = ConfigDict(extra="forbid")
⋮----
schema_version: Literal[1] = 1
source_video: str = Field(min_length=1)
edited_duration_sec: float = Field(ge=0.0)
profile: KdenliveProfile
assets: list[KdenliveAsset] = Field(default_factory=list)
tracks: list[KdenliveTrackSpec] = Field(default_factory=list)
⋮----
def base_timeline_from_video(video_path: Path) -> BaseTimeline
⋮----
"""Build a two-track timeline preserving the whole source video."""
video = Path(video_path).expanduser().resolve()
probe = probe_media(video)
⋮----
duration_frames = probe.total_frames
profile = KdenliveProfile(
asset = KdenliveAsset(
clip = KdenliveClipItem(
audio_clips = [clip] if probe.has_audio else []
⋮----
"""Write a stage manifest and merge it into an existing JobState."""
job_path = Path(job_state_path)
manifest_file = Path(manifest_path)
⋮----
job = read_json_model(job_path, JobState)
completed = list(job.completed_stages)
⋮----
manifests = dict(job.manifests)
⋮----
update: dict[str, Any] = {
⋮----
updated = job.model_copy(update=update)
⋮----
def _resolve_from_job(job_path: Path, raw: str) -> Path
⋮----
path = Path(raw).expanduser()
⋮----
def _load_base_timeline(job: JobState, job_path: Path) -> BaseTimeline
⋮----
source = job.base_video or job.source_video
⋮----
def _frame_at(seconds: float, profile: KdenliveProfile) -> int
⋮----
def strip_final_suffix(stem: str) -> str
⋮----
"""Remove repeated trailing ``_final`` suffixes from a stem."""
result = str(stem)
⋮----
result = result[: -len("_final")]
⋮----
def canonical_final_kdenlive_path(output_dir: Path, stem: str) -> Path
⋮----
"""Single cumulative project path: ``<output_dir>/<stem>_final.kdenlive``."""
⋮----
def stage_kdenlive_path(output_dir: Path, stem: str, stage: str) -> Path
⋮----
"""Per-stage snapshot path (``_dados/intermediarios/stages/`` when
    the `_dados/` layout exists, else ``<output_dir>/stages/``)."""
⋮----
def _first_video_track(base: BaseTimeline) -> KdenliveTrackSpec | None
⋮----
"""Map an edited-timeline window to real source segments on ``V1``.

    Walks the clips of the first video track intersecting
    ``[start_sec, end_sec)`` (frame-accurate via the base profile fps)
    and returns contiguous segments with edited/source bounds, so mode
    ``2b`` consumers (shorts face tracking, motion text-behind) sample
    the *source* video exactly where the edited timeline shows it.
    Returns ``[]`` when nothing intersects (no video track / outside).
    """
⋮----
track = _first_video_track(base)
⋮----
fps = base.profile.fps_num / base.profile.fps_den
window_start = _frame_at(start_sec, base.profile)
window_end = _frame_at(end_sec, base.profile)
segments: list[dict[str, float]] = []
ordered = sorted(track.clips, key=lambda clip: clip.timeline_in_frame)
⋮----
clip_start = clip.timeline_in_frame
clip_end = clip_start + clip.duration_frames
start = max(clip_start, window_start)
end = min(clip_end, window_end)
⋮----
duration_sec = (end - start) / fps
source_start_sec = (
⋮----
def _unique_id(raw: str, used: set[str]) -> str
⋮----
candidate = raw
index = 2
⋮----
candidate = f"{raw}_{index}"
⋮----
start = _frame_at(entry.start_sec, profile)
end = _frame_at(entry.end_sec, profile)
⋮----
def _meta_int(meta: dict[str, Any], key: str, default: int = 0) -> int
⋮----
raw = meta.get(key, default)
⋮----
value = float(raw)
⋮----
def _crop_spec(raw: Any) -> KdenliveCropSpec | None
⋮----
def _corners_spec(raw: Any) -> KdenliveCornersSpec | None
⋮----
def _bin_key(kind: str, raw_path: str) -> tuple[str, str]
⋮----
resolved = Path(raw_path).expanduser().resolve().as_posix()
⋮----
raw = meta.get("transform_keyframes") or []
⋮----
raw = meta.get("volume_keyframes") or []
⋮----
meta = entry.meta
⋮----
video_index = -1
audio_index = _meta_int(meta, "audio_index", 0)
⋮----
video_index = 0
audio_index = -1
⋮----
video_index = _meta_int(meta, "video_index", 0)
audio_index = _meta_int(meta, "audio_index", 1)
⋮----
source_in = max(0, _meta_int(meta, "source_in_frame", 0))
asset_duration = _meta_int(meta, "asset_duration_frames", 0)
⋮----
excess = source_in + duration - asset_duration
⋮----
duration = max(1, asset_duration - source_in)
⋮----
source_in = min(
av_group_key = str(meta.get("av_group_key") or entry.asset_id)
⋮----
crop_spec = _crop_spec(meta.get("crop"))
# Legitimate split-screen / screen-speaker clips combine an
# avfilter.crop with an oversized cover transform; never
# discard transform keyframes based on width alone.
transform_keyframes = _transform_keyframes(meta)
⋮----
def _next_track_number(existing: set[str], prefix: str) -> int
⋮----
numbers = [
⋮----
bin_asset_ids = {}
buckets: list[tuple[KdenliveTrackSpec, list[tuple[int, int]]]] = []
⋮----
entry_kind = _asset_kind(entry) or kind
bin_key = _bin_key(entry_kind, entry.path)
known_asset_id = bin_asset_ids.get(bin_key)
⋮----
asset_id = known_asset_id
reused_asset = True
⋮----
asset_id = _unique_id(
⋮----
reused_asset = False
⋮----
end = start + duration
source_in = max(0, _meta_int(entry.meta, "source_in_frame", 0))
asset_frames = max(
clip = _clip_from_entry(
target: KdenliveTrackSpec | None = None
⋮----
target = track
⋮----
name = preferred_first_name
⋮----
number = _next_track_number(existing_names, prefix)
name = f"{prefix}{number}"
⋮----
target = KdenliveTrackSpec(
⋮----
def _asset_kind(entry: AssetEntry) -> Literal["video", "audio", "image"] | None
⋮----
total_frames = max(
⋮----
sample_rate = 48000
channels = 2
asset_frames = total_frames
⋮----
probe = probe_media(wav_path)
⋮----
probe = None
⋮----
sample_rate = max(1, probe.sample_rate or 48000)
channels = max(0, probe.channels or 2)
probed_frames = int(
asset_frames = max(asset_frames, probed_frames)
bin_key = _bin_key("audio", str(wav_path))
asset_id = bin_asset_ids.get(bin_key)
⋮----
asset_id = _unique_id("audio_dialogue_wav", used_asset_ids)
⋮----
dialogue_clip = KdenliveClipItem(
⋮----
prevailing: dict[str, Any] | None = None
inside: list[tuple[int, dict[str, Any]]] = []
⋮----
offset = int(raw.get("frame_offset", 0))
⋮----
global_frame = fx_start_frame + offset
⋮----
prevailing = raw
⋮----
remapped: list[KdenliveTransformKeyframe] = []
⋮----
candidate = _validated_keyframe(
⋮----
prevailing: KdenliveTransformKeyframe | None = None
inside: list[tuple[int, KdenliveTransformKeyframe]] = []
⋮----
global_frame = clip_start + int(keyframe.frame_offset)
⋮----
prevailing = keyframe
⋮----
"""Interpolated base rect ``(x, y, width, height)`` at an offset."""
⋮----
following: KdenliveTransformKeyframe | None = None
⋮----
following = keyframe
⋮----
first = base_keyframes[0]
⋮----
span = float(following.frame_offset - prevailing.frame_offset)
fraction = (float(frame_offset) - float(prevailing.frame_offset)) / span
fraction = min(1.0, max(0.0, fraction))
⋮----
"""Compose a camera-fx rect over a clip's base cover transform.

    ``scale = fx.width / W`` expands the base rect around the
    canvas center, then the fx translation is added -- a 1.14x
    zoom over a 3413x1920 cover stays 3891x2189 centered on the
    presenter instead of collapsing to canvas size.
    """
⋮----
canvas_w = float(profile.width)
canvas_h = float(profile.height)
scale = float(fx_keyframe.width) / canvas_w
new_w = max(1, int(round(base_w * scale)))
new_h = max(1, int(round(base_h * scale)))
new_x = int(
new_y = int(
⋮----
"""Split ``V1`` clips at camera-fx boundaries and attach keyframes.

    Items look like ``{"start_sec", "end_sec", "effect", "keyframes"}``
    with keyframe ``frame_offset`` relative to the fx window start.
    Overlapping items after the first are ignored. Total frames and
    ``source_in_frame`` continuity are preserved exactly.
    """
accepted: list[tuple[int, int, list[dict[str, Any]]]] = []
⋮----
start_sec = float(raw["start_sec"])
end_sec = float(raw["end_sec"])
⋮----
fx_start = _frame_at(start_sec, profile)
fx_end = _frame_at(end_sec, profile)
⋮----
raw_keyframes = raw.get("keyframes")
keyframes = (
⋮----
fps_value = profile.fps_num / max(1, profile.fps_den)
min_sliver_frames = max(12, int(round(0.20 * fps_value)))
new_clips: list[KdenliveClipItem] = []
ordered = sorted(
⋮----
# Snap fx edges that would leave < min_sliver orphan frames
# on either side of this clip into the clip edges.
clip_windows: list[tuple[int, int, int, list[dict[str, Any]]]] = []
⋮----
adj_start = fx_start
adj_end = fx_end
⋮----
adj_start = clip_start
⋮----
adj_end = clip_end
⋮----
boundaries = {clip_start, clip_end}
⋮----
ordered_bounds = sorted(boundaries)
⋮----
fx = next(
⋮----
fx_keyframes = _fx_segment_keyframes(
⋮----
base_keyframes = _remap_original_keyframes(
⋮----
fx_keyframes = [
⋮----
def _video_z_band(z_hint: int) -> str
⋮----
"""Logical video band for a ``z_hint`` (see envelope contract)."""
⋮----
def _broll_guide_comment(provider: str, query: str) -> str
⋮----
"""B-roll guide text <= 60 chars, word-boundary, quotes closed."""
⋮----
prefix = f'B-roll [{provider}] "'
budget = max(1, 60 - len(prefix) - 1)
text = query.strip()
⋮----
cut = text[:budget]
⋮----
cut = cut.rsplit(" ", 1)[0]
text = cut.rstrip()
⋮----
"""Native guides from manifests, capped prioritizing motion."""
typed: list[tuple[int, int, str]] = []
⋮----
pos = _frame_at(float(entry.start_sec), profile)
⋮----
meta = entry.meta or {}
provider = str(
query = str(
comment = _broll_guide_comment(provider, query)
⋮----
start_sec = float(raw.get("start_sec") or 0.0)
⋮----
effect = str(raw.get("effect") or "fx")
⋮----
priority = {0: 0, 2: 1, 3: 2, 1: 3}
ordered = sorted(typed, key=lambda item: (priority[item[1]], item[0]))
kept = ordered[:max_guides]
guides = [
⋮----
"""Split camera-fx items around V2 (B-roll) windows (frame-exact).

    Keyframe offsets are rebased per surviving sub-window so no
    `camera_fx` ever lands under B-roll regardless of stage order.
    """
fps = profile.fps_num / max(1, profile.fps_den)
windows = [
result: list[dict[str, Any]] = []
⋮----
start_frame = _frame_at(float(item["start_sec"]), profile)
end_frame = _frame_at(float(item["end_sec"]), profile)
⋮----
segments = [(start_frame, end_frame)]
⋮----
remaining: list[tuple[int, int]] = []
⋮----
segments = remaining
⋮----
raw_keyframes = item.get("keyframes")
⋮----
rebased: list[dict[str, Any]] = []
⋮----
global_frame = start_frame + offset
⋮----
prevailing = {
⋮----
"""Close ``<= 0.25 s`` gaps between consecutive V2 B-rolls.

    With ``hide_v1`` there is no presenter underneath, so any
    gap renders as a black flash; extending the previous clip
    (bounded by its available source) and shifting the next
    clip earlier keeps V2 frame-contiguous (zero ``<blank>``).
    """
⋮----
result = list(video_entries)
v2_ordered = sorted(
⋮----
gap = curr.start_sec - prev.end_sec
⋮----
prev_meta = dict(prev.meta or {})
asset_duration = _meta_int(prev_meta, "asset_duration_frames", 0)
source_in = _meta_int(prev_meta, "source_in_frame", 0)
⋮----
available_end = prev.start_sec + max(
new_end = min(curr.start_sec, available_end)
⋮----
new_end = curr.start_sec
⋮----
prev = prev.model_copy(
⋮----
remaining = curr.start_sec - new_end
⋮----
curr_meta = dict(curr.meta or {})
curr_source_in = _meta_int(
shift_frames = int(round(remaining * fps))
⋮----
curr = curr.model_copy(
⋮----
"""Drop black fades at glued B-roll seams on ``V2``.

    Consecutive V2 entries whose gap is ``<= 0.10 s`` (or entries
    with ``meta["transition"] == "cut"``) must not fade to/from
    black at the seam — otherwise back-to-back B-rolls flash
    black. Outer fades (first entry in, last entry out) and fades
    across real V1-visible gaps are preserved.
    """
strip_in: set[int] = set()
strip_out: set[int] = set()
⋮----
seam_limit = 0.25 if hide_v1 else 0.10
⋮----
result: list[tuple[str, AssetEntry]] = []
⋮----
is_cut = str((entry.meta or {}).get("transition") or "") == "cut"
⋮----
meta = dict(entry.meta or {})
⋮----
"""Compile a cumulative Kdenlive project from a JobState envelope."""
⋮----
base = _load_base_timeline(job, job_path)
assets = [asset.model_copy(deep=True) for asset in base.assets]
tracks = [track.model_copy(deep=True) for track in base.tracks]
⋮----
tracks = [
used_asset_ids = {asset.asset_id for asset in assets}
existing_names = {track.name for track in tracks}
bin_asset_ids: dict[tuple[str, str], str] = {
subtitle_ass_path = ""
video_entries: list[tuple[str, AssetEntry]] = []
music_entries: list[tuple[str, AssetEntry]] = []
sfx_entries: list[tuple[str, AssetEntry]] = []
dialogue_gain_db: float | None = None
dialogue_wav_raw: str = ""
camera_fx_items: list[dict[str, Any]] = []
⋮----
manifest_path = _resolve_from_job(job_path, raw_manifest)
⋮----
manifest = read_json_model(manifest_path, StageManifest)
raw_camera_fx = manifest.meta.get("v1_camera_fx")
⋮----
stage = manifest.stage
approved = [
⋮----
subtitle = next(
⋮----
subtitle_ass_path = str(
⋮----
raw_dialogue_wav = manifest.meta.get("dialogue_wav_path")
⋮----
dialogue_wav_raw = raw_dialogue_wav
raw_gain = manifest.meta.get("dialogue_gain_db")
⋮----
gain_value = float(raw_gain)  # type: ignore[arg-type]
⋮----
gain_value = 0.0
⋮----
dialogue_gain_db = max(
⋮----
assets_out: list[KdenliveAsset] = []
music_tracks = _allocate_tracks(
⋮----
assets_out = []
⋮----
sfx_tracks = _allocate_tracks(
⋮----
video_entries = sorted(
# Anticollision V2 x V3: B-roll clips overlapping motion
# windows (unless allow_broll_overlap) are trimmed to the
# longest free segment of >= 2.0 s, or suppressed entirely.
_v3_windows = sorted(
⋮----
_filtered: list[tuple[str, AssetEntry]] = []
⋮----
_segments = subtract_windows(
⋮----
_segments = [
⋮----
_meta = dict(_entry.meta or {})
⋮----
video_entries = _filtered
video_entries = _close_hide_v1_gaps(
video_entries = _strip_glued_v2_fades(
# Logical bands: z 1..14 (B-roll) -> V2, 15..25 (graphics /
# perspective / web_scroll / sign) -> V3, 26+ (presenter matte)
# -> V4. Bands never share a bucket track; V4 is only allocated
# when a >=26 entry exists. Overflow inside a band skips the
# reserved names of the other bands.
band_groups: dict[str, list[tuple[str, AssetEntry]]] = {
⋮----
reserved_video_names = {"V2", "V3", "V4"}
⋮----
band_entries = band_groups[band]
⋮----
band_reserved = reserved_video_names - {band}
band_tracks = _allocate_tracks(
⋮----
v2_windows = [
⋮----
camera_fx_items = _subtract_v2_windows(
⋮----
v1_index = next(
⋮----
spec = KdenliveProjectSpec(
````

## File: recipes/youtube.md
````markdown
# YouTube — `/youtube`

Vídeo longo completo em um único `.kdenlive` cumulativo, sem MP4
automático: decupagem + B-roll denso + motion + áudio
nivelado/ducked + legendas smart, com validação final
(`validate-project --summary`) e QA visual (`qa-sheet`).

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/youtube` ou peça *"monta o vídeo longo completo do vídeo na
pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: siga a receita `/decupar` com
   `cut_health(probe_aligner=True)` (confira `post_glossary_candidates`
   — já devolvidos por `sample_only=True`; **no máximo 2 passadas de
   ASR**: se `== []`, não repita o ASR), `cut_transcript` paginado
   até `read_progress.complete == true`, plan com gates/`verify_audio=True`
   até `export_blocked == false` (cache de verify por assinatura
   na 2ª passada; rode `auto_apply_safe_actions=True` primeiro sem lista
   manual e depois refine com `update_mode="merge"` + `add_*`) (semântica
   unificada: `update_mode="replace"` para lista completa, `update_mode="merge"`
   apenas com `add_*` / `verify_audio=True`;
   `confirm_verify_clip_ids`/`confirm_keep_clip_ids` também são
   aceitos em merge, unidos aos `add_*`) com `align_scope="all_kept"`
    no plano final (popula o `aligned_words.json` completo para
    `vf-captions`/`vf-shorts`); passe `channel_profile` 1 vez no
    analyze/export (herdado via `JobState`) e use `cut_locate_phrase`
    para trims cirúrgicos sem paginar o JSON gigante →
    `vf-core scene-map <job_state>` uma única vez após o export
    (alimenta broll/motion/shorts) →
   export `targets=["kdenlive"]` (grava `_dados/intermediarios/stages/<stem>_cut.kdenlive` +
   `<stem>_final.kdenlive`). Guarde o `job_state_path`. Se restarem
   grafias residuais pontuais do ASR, passe `text_corrections={...}` no
   `cut_export` (ex.: `{"team minis": "Gemini"}`) para corrigir `text` e
   `words` sem 3ª passada de Whisper.
2. **B-roll (`vf-broll`)**: `broll_health` →
   `broll_suggest_slots(max_slots=0, density_sec=45.0, pair_video_and_image=True, pre_roll_sec=0.15, variable_pacing=True)`
   (alinhado à `anchor_word`, nunca antes da sentença; sincronia B-roll
   `0.5 s` antes da palavra-alvo é o ideal, máximo `1.0 s` antes) +
   `broll_search_batch` em lote (`shared_cache_dir` persistente +
    `source_mode="auto"`: aprovados de `~/.vf-studio/approved/broll`
    primeiro, completa online só o necessário; guias preservam
    `query`/`provider`; confira o `_dados/revisao/broll_candidates.html` do lote
    e posicione por frase com `anchor_phrase` + `duration_sec`
    quando preferir não calcular tempos) →
   busque/aplique pelo menos 1 vídeo e 1 imagem para cada 45 segundos
   (variedade `zoom_in`/`zoom_out`/`pan_left`/`pan_right`/`tilt_up`/
   `diagonal_kb`/`slide_in_right`, cover-crop
   full-frame; mídia não-16:9 com `fit_mode="blur_bg"` dentro do item;
   atenção a avisos `broll_image_upscaled`) → `broll_apply` por
   `candidate_id` puro (só `candidate_id` + `start_sec` + `end_sec`;
   créditos do catálogo), com `avoid_screen_recording=True`, os fades
   dentro de cada item e `generate_review_html=True` (downloads em
   `broll_pool/`; o
   `_dados/revisao/review_broll.html` destaca a `anchor_word` e traz seletor de alternativas;
   trocas pós-review via `broll_apply_review` em 1 passo;
   `broll_cleanup_unused` só no fim, após a validação). Shorts derivados
   com `shorts_create(layout="split_screen")` omitem `bottom_media_paths`
   e carregam automaticamente os B-rolls de `broll.json` do `job_state`
   pai (sem montar caminhos manuais).
3. **Motion (`vf-motion`)**: `motion_health` (confira `matte_ok`,
   sem download implícito de pesos do matte) →
   `motion_suggest_camera_fx` (só ênfases semânticas reais, desviando
   de B-roll e WebMs) → `motion_apply` direto, de preferência `background=True` +
   `motion_status` a cada 10–15 s (~12–15 s/gráfico (~3–5 min no lote completo) com browser persistente;
   ETA em `_dados/state/motion_apply_result.json`) (pelo menos 3 animações
   HTML distintas, ex.: `kpi_counter`, `line_chart`, `comparison_table`,
   opcionalmente com `theme="bernardes_ai"` (16 templates, incluindo
    os técnicos `code_block`, `terminal_command`,
    `architecture_flow` e `prompt_card`); placements com
   `anchor_text` exato da fala e `enforce_reading_time=True`, sem
   `motion_render_graphic` duplicado separadamente — `local_path` de
   `.webm` pré-renderizado com alfa é reusado sem re-renderizar) sem
   `project_name` (default `<stem>_final.kdenlive` + `_dados/intermediarios/stages/`) com
   itens `camera_fx` na V1, >= 1 gráfico em V3, 1 `perspective_25d` e,
   se `[matte]` estiver disponível, 1 `text_behind` com
   `fallback_on_matte_error=True`; todo `.webm` exige
   `has_alpha == true` (alfa VP9a verificado fail-closed) e é
   **proibido** `allow_broll_overlap=true` como contorno; confira também o
   `_dados/state/motion_apply_result.json` persistido na saída.
4. **Áudio (`vf-audio`)**: `audio_health` → `audio_suggest_cues`
   (lê manifestos `broll` + `motion`; SFX **básicos** — `whoosh`,
   `click`, `pop`, `hit` — só em mudanças reais na tela, zero cue em
   midpoint, `gain_db` de `-20` a `-14 dB`, `align_peak=True`) →
   `audio_search_batch` em **1 chamada paralela** (`max_workers=4`, música +
   SFX no mesmo lote) com `source_mode="auto"`, `allow_vocals=False`,
    `allow_attribution=True`
    (música/SFX CC-BY com crédito; aprovados exclusivos se existirem
    em `~/.vf-studio/approved/{sfx,music}`, senão online com trim de
    pico para `whoosh` de 3,5–12 s) e `min_duration_sec=60` para música
   (SFX usa fonte ≤ 3,5 s; 1 música instrumental, ou playlist
   `music_tracks` com crossfade, + >= 3 SFX básicos distribuídos) →
   `audio_apply` por `candidate_id` (`MusicPlacement.asset_id`
   opcional) com schema SFX `at_sec`/`max_duration_sec`/`category`/`gain_db`,
   `voice_polish="clean"` e `ducking_mode="tight_adaptive"`,
   `dialogue_mode="auto"`, `normalize_dialogue=True` e
   `dialogue_target_lufs=-16.0` (downloads em `audio_pool/`; ganhos/loop
   da cama dentro do item de música; `audio_cleanup_unused` só no fim);
   confira `target_reached` (warning
   `dialogue_lufs_target_not_reached` se `-16 LUFS` não for atingido).
5. **Legendas (`vf-captions`)**: `captions_health` →
   `captions_suggest_smart` → `captions_generate` com
   `caption_mode="smart"` (lê o `dialogue_a1_norm.wav` da etapa de
   áudio + manifestos `broll`/`motion`: zero legenda sobre WebM ou
   B-roll, zero legenda travada), `smart_max_moments=0`,
   `smart_hook_preset="opus_punch"`,
   `style_rotation=["editorial_gold", "cyber_neon", "cinema_pill", "mono_terminal", "opus_punch"]`,
   `highlight_mode="active_word"`, `caption_size="media"`,
   `caption_position="bottom"` (padrão definitivo de vídeo longo 16:9),
   `align_words="auto"`, opcionalmente `channel_profile="bernardes_ai"` e
   `text_corrections` se necessário e, opcionalmente,
   `theme="bernardes_ai"` (BrandTheme). Sem `project_name`, grava
   `_dados/intermediarios/stages/<stem>_captions.kdenlive` + `<stem>_final.kdenlive`.
6. **Validação (`vf-core`)**: via
   `uv run --project <raiz>/vf-core vf-core validate-project
   <saida>/<stem>_final.kdenlive --job-state <job_state_path>
   --summary` →
   confira `ok == true`, `attributions_complete == true`,
    `editorial_checks.motion_alpha_ok == true`,
    `editorial_checks.v3_v4_graphic_overlaps == []` e
    `editorial_checks.cross_stage_duplicate_sources == []`,
   `_dados/relatorios/final_validation_report.json` e `_dados/relatorios/CREDITS.md`; rode os cleanups
   (`broll_cleanup_unused`/`audio_cleanup_unused`) só agora, no fim;
   em seguida `uv run --project <raiz>/vf-core vf-core qa-sheet
   <saida>/<stem>_final.kdenlive --output-dir <saida>
   --job-state <job_state_path> --timeout 0` para a contact
   sheet de QA visual (**inspecione visualmente** o
   `qa_contact_sheet.png` antes da entrega); depois
   `uv run --project <raiz>/vf-core vf-core youtube-pack <saida>
   --job-state <job_state_path>` (`YOUTUBE_UPLOAD.md`) e
   `uv run --project <raiz>/vf-core vf-core extract-thumbnails
   <saida>/<stem>_final.kdenlive <saida> --job-state <job_state_path>`
   (thumbnails ranqueadas, linkadas no dashboard); depois
   `uv run --project <raiz>/vf-core
   vf-core dashboard <saida> --job-state <job_state_path>` (painel
   `_dados/relatorios/dashboard.html`) e `uv run --project <raiz>/vf-core vf-core
   clean-cache <saida>` (limpa caches não referenciados).

## Entrega

Mostre o `.kdenlive` final único (`<stem>_final.kdenlive`) com V1 com
`camera_fx`/A1, V2/V3/V4, A2/A3 e `.ass`; os intermediários em
`_dados/intermediarios/stages/`; os `_dados/revisao/review_broll.html`/`_dados/revisao/review_audio.html`/`_dados/revisao/review_motion.html`;
o `_dados/relatorios/final_validation_report.json` e o `_dados/relatorios/CREDITS.md`; a tabela de
licenças; e só então pergunte se quer render opt-in via `motion_render`.

## Organização final

Antes de organizar, rode `vf-core organize-output <pasta-de-saida> --dry-run`
para conferir `would_move`/`kept_root`/`protected_skipped`; **nunca** rode
`organize-output` na pasta raiz do workspace. Depois rode
`vf-core organize-output <pasta-de-saida>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png` (apresentador
centralizado nos Shorts) antes do relatório. Para o cache compartilhado,
`vf-cut reuse-or-status <video>` e `vf-core cache-status <video>` mostram o
reuso sem rodar Whisper de novo; rode `vf-core cache-prune <dir-do-cache>`
para expirar entradas antigas/excedentes do `_vf_cache/`.

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: vf-audio/src/vf_audio/pipeline.py
````python
"""Kdenlive-first audio pipeline: dialogue gain, ducking and SFX."""
⋮----
def _clean_source_url(value: str) -> str
⋮----
def _resolve_path(base: Path, raw: str) -> Path
⋮----
path = Path(raw).expanduser()
⋮----
def _frames(seconds: float, profile: KdenliveProfile) -> int
⋮----
def _asset_frames(duration_sec: float, profile: KdenliveProfile) -> int
⋮----
def _unique_id(raw: str, used: set[str]) -> str
⋮----
candidate = raw
index = 2
⋮----
candidate = f"{raw}_{index}"
⋮----
def _segment_id(asset_id: str, index: int, total: int) -> str
⋮----
def _prepare_job_copy(job_path: Path, output_dir: Path) -> Path
⋮----
raw = (
⋮----
path = _resolve_path(job_path.parent, raw)
⋮----
def _load_base_timeline(job: JobState, job_path: Path) -> BaseTimeline
⋮----
source = _resolve_path(
⋮----
base = base_timeline_from_video(video_path)
base_path = output_dir / "base_timeline.json"
⋮----
job = JobState(
job_path = output_dir / "job_state.json"
⋮----
def _resolve_local(placement_path: str, output: Path) -> Path
⋮----
local = Path(placement_path).expanduser()
⋮----
local = output / local
⋮----
# The bed is normalized to the dialogue target; placement gains
# live exclusively in the volume keyframes (absolute dB), so the
# XML envelope reads base_gain_db/duck_gain_db directly.
⋮----
merged: dict[str, dict[str, Any]] = {}
⋮----
catalog_path = Path(base) / "audio_catalog.json"
⋮----
payload = json.loads(
⋮----
entry = catalog.get(candidate_id)
⋮----
target = str(_resolve_local(local_path, output).resolve())
⋮----
raw = str(entry.get("local_path") or "")
⋮----
candidate = Path(raw)
⋮----
candidate = output / candidate
⋮----
update: dict[str, Any] = {}
⋮----
value = entry.get(field)
⋮----
entry_license = str(entry.get("license") or "")
⋮----
entry = _catalog_entry_for(
⋮----
"""Auto-fill empty music asset_id (candidate, stem, or music_XX)."""
⋮----
raw = placement.candidate_id or (
sanitized = re.sub(r"[^A-Za-z0-9_-]", "-", raw).strip("-_")[:64]
derived = sanitized or f"music_{index + 1:02d}"
⋮----
"""Apply dialogue gain, ducked music and SFX to a Kdenlive envelope."""
_apply_started = time.perf_counter()
⋮----
parsed_music = [
⋮----
parsed_sfx = [
_pre_profile = (
_voice_only = (
⋮----
output = Path(output_dir)
⋮----
transcript: EditedTranscript
original_job_dir: Path | None = None
⋮----
original_job_dir = Path(job_state_path).expanduser().parent
job_path = _prepare_job_copy(Path(job_state_path), output)
job = read_json_model(job_path, JobState)
transcript = _load_transcript(
⋮----
video = Path(str(video_path)).expanduser().resolve()
⋮----
channel_profile = resolve_job_profile(job)
⋮----
voice_polish = channel_profile.voice_polish
⋮----
ducking_mode = channel_profile.ducking_mode
_voice_only_profile = (
audio_envelope = load_audio_envelope(job)
catalog_bases = [output, job_path.parent]
⋮----
catalog = _load_audio_catalogs(catalog_bases)
⋮----
resolved_music = [
resolved_sfx = [
base = _load_base_timeline(job, job_path)
profile = base.profile
edited_duration = float(transcript.edited_duration_sec)
⋮----
edited_duration = float(base.edited_duration_sec)
⋮----
measured_lufs: float | None = None
true_peak_dbtp: float | None = None
⋮----
dialogue_gain_db = float(dialogue_gain_db_override)
⋮----
info = measure_dialogue_gain_db(
dialogue_gain_db = float(info.get("dialogue_gain_db") or 0.0)
raw_measured = info.get("measured_lufs")
measured_lufs = (
raw_peak = info.get("true_peak_dbtp")
true_peak_dbtp = (
⋮----
dialogue_gain_db = 0.0
⋮----
use_normalized_wav = False
⋮----
use_normalized_wav = True
⋮----
projected = measured_lufs + dialogue_gain_db
⋮----
dialogue_mode_used = "normalized_wav"
⋮----
dialogue_mode_used = "track_gain"
⋮----
dialogue_mode_used = "off"
⋮----
speech_intervals = build_speech_intervals(
breath_points_sec: list[float] = []
⋮----
breath_points_sec = [0.0, max(0.0, edited_duration - 0.8)]
grid = 90.0
⋮----
_layout2_audio = int(getattr(job, "layout_version", 1) or 1) >= 2
_layout_audio = (
assets_dir = (
⋮----
dialogue_wav_path_str = ""
⋮----
dialogue_dest = assets_dir / "dialogue_a1_norm.wav"
built = build_normalized_dialogue_wav(
dialogue_wav_path_str = str(dialogue_dest.resolve())
raw_measured = built.get("measured_lufs")
⋮----
measured_lufs = float(raw_measured)
raw_peak = built.get("true_peak_dbtp")
⋮----
true_peak_dbtp = float(raw_peak)
⋮----
effective_lufs = measured_lufs
⋮----
effective_lufs = round(measured_lufs + dialogue_gain_db, 2)
⋮----
effective_lufs = None
⋮----
target_reached = True
⋮----
target_reached = (
warnings: list[str] = []
⋮----
_sfx_file_counts: dict[str, int] = {}
_sfx_file_labels: dict[str, str] = {}
⋮----
_key = os.path.normcase(str(_local.resolve()))
⋮----
entries: list[AssetEntry] = []
review_items: list[ReviewItem] = []
used_ids: set[str] = set()
⋮----
playlist_spans: dict[int, list[tuple[int, float, float, float, float]]] = {}
⋮----
_durations = [
_total_start = min(
_total_end = max(
_total_end = min(_total_end, edited_duration)
⋮----
uid = _unique_id(placement.asset_id, used_ids)
⋮----
start_sec = float(placement.start_sec)
end_sec = (
end_sec = min(end_sec, edited_duration)
⋮----
raw_segments = playlist_spans[music_index]
segments = [
⋮----
segments = build_looped_music_segments(
⋮----
is_first = index == 0
is_last = index == len(segments) - 1
fade_in_sec = placement.fade_in_sec if is_first else seg_fade_in
fade_out_sec = (
keyframes = build_ducking_keyframes(
⋮----
sfx_uids = [
sfx_jobs: dict[tuple[str, float], tuple[Path, Path]] = {}
sfx_keys: list[tuple[str, float]] = []
⋮----
key = (
⋮----
sfx_cancel = threading.Event()
⋮----
max_duration = float(_key[1])
⋮----
trim_start = 0.0
⋮----
trim_start = max(0.0, leading_silence - 0.015)
source_duration = float(_probe.duration_sec)
⋮----
# Long SFX fallback: extract the peak-centered window
# (peak - 0.35s .. +max_duration) with short fades.
peak_sec = trim_start + float(peak_offset)
win_start = max(0.0, peak_sec - 0.35)
win_end = min(
fade_out_start = max(win_start, win_end - 0.06)
trimmed = dest_path.with_name(
⋮----
sfx_prepared: dict[tuple[str, float], tuple[Path, Any, float, float]] = {}
⋮----
sfx_errors: dict[tuple[str, float], BaseException] = {}
⋮----
futures = {
⋮----
job_key = futures[fut]
⋮----
except BaseException as exc:  # noqa: BLE001
⋮----
first_key = next(
⋮----
timeline_at = float(placement.at_sec)
⋮----
timeline_at = max(
room = edited_duration - timeline_at
duration_sec = max(
end_sec = timeline_at + duration_sec
⋮----
stage_path = None
manifest = StageManifest(
manifest_path = (
⋮----
review_path: Path | None = None
⋮----
review_path = build_review_html(
approved_count = sum(
⋮----
except Exception as exc:  # noqa: BLE001 - reported in warnings
⋮----
raw = (job.manifests or {}).get(stage)
⋮----
manifest_path = _resolve_path(job_path.parent, raw)
⋮----
def _sfx_file_key(placement: SfxPlacement) -> str
⋮----
"""Remap replay SFX onto fresh cues, rotating files per category.

    The same-category candidate whose file differs from the last
    file used in that category is preferred, so the same sound is
    never repeated consecutively when an alternative exists.
    """
unused = list(spec_sfx)
remapped: list[SfxPlacement] = []
last_file_by_category: dict[str, str] = {}
⋮----
same_category = [
candidates = same_category or unused
⋮----
last_file = last_file_by_category.get(cue.category)
pick = next(
⋮----
"""Re-run audio apply from the stored ``replay_spec``.

    SFX placements are remapped onto fresh ``suggest_audio_cues``
    anchors computed from the *current* broll/motion manifests
    (same downloaded files, same category preferred, ``max_sfx``
    respected); music and voice parameters are replayed as-is.
    Raises ``ValueError("audio_replay_spec_missing")`` fail-closed
    when the audio manifest carries no spec.
    """
job_path = Path(job_state_path).expanduser().resolve()
⋮----
manifest = _load_stage_manifest(job, job_path, "audio")
spec = (manifest.meta or {}).get("replay_spec") if manifest else None
⋮----
spec = dict(spec)
output_dir = Path(str(spec.pop("output_dir", job_path.parent)))
music_spec = spec.pop("music", [])
sfx_spec = spec.pop("sfx", [])
max_sfx = int(spec.pop("max_sfx", len(sfx_spec)) or 0)
spec_sfx = [
replay_sfx: list[SfxPlacement] = spec_sfx
⋮----
transcript = _load_transcript(job, job_path, None)
cues = suggest_audio_cues(
fresh = [cue for cue in cues if cue.kind == "sfx"]
⋮----
replay_sfx = _remap_replay_sfx(spec_sfx, fresh)
⋮----
"""Render an audio .kdenlive to MP4 explicitly through melt."""
project = Path(kdenlive_path)
output = (
````

## File: vf-broll/src/vf_broll/mcp_server.py
````python
"""FastMCP server for free B-roll search and Kdenlive projects."""
⋮----
mcp = FastMCP("vf-broll", version=__version__)
⋮----
_FIX_HINTS = {
⋮----
def _error_code(exc: Exception) -> str
⋮----
message = str(exc)
⋮----
def _tool_error(fn: Callable[..., Any], exc: Exception) -> dict[str, Any]
⋮----
code = _error_code(exc)
⋮----
def tool_guard(fn: Callable[..., Any]) -> Callable[..., Any]
⋮----
signature = inspect.signature(fn)
⋮----
@wraps(fn)
    def guarded(*args: Any, **kwargs: Any) -> dict[str, Any]
⋮----
guarded.__signature__ = signature  # type: ignore[attr-defined]
⋮----
def _approved_media_health() -> dict[str, Any]
⋮----
directory = resolve_approved_dir("broll")
⋮----
def _health_payload() -> dict[str, Any]
⋮----
ffmpeg: str | None = None
ffprobe: str | None = None
nvenc_payload: dict[str, object] | None = None
⋮----
ffmpeg = find_ffmpeg()
⋮----
ffprobe = find_ffprobe()
⋮----
nvenc_payload = asdict(probe_nvenc())
⋮----
melt = find_melt()
provider_status = providers_status()
video_keyed = [
image_keyed = [
video_degraded = not video_keyed
capability_summary = {
⋮----
def run_self_check() -> dict[str, Any]
⋮----
"""Return the health payload used by installers and setup_local."""
⋮----
job_path = Path(job_state_path).expanduser()
job = read_json_model(job_path, JobState)
raw = transcript_path or job.edited_transcript_path
⋮----
path = Path(raw).expanduser()
⋮----
path = job_path.parent / path
⋮----
video = Path(video_path).expanduser().resolve()
⋮----
@tool_guard
def broll_health_impl(work_dir: str = "") -> dict[str, Any]
⋮----
"""Report FFmpeg, melt, NVENC, providers and package versions."""
⋮----
@mcp.tool
def broll_health(work_dir: str = "") -> dict[str, Any]
⋮----
"""Suggest B-roll slots from the edited transcript."""
transcript = _load_transcript(
profile = resolve_job_profile(job_state_path or None)
effective_min = (
effective_max = (
scene_map = None
occupancy = None
job: JobState | None = None
⋮----
job = read_json_model(
except Exception:  # noqa: BLE001 - transcript load already raised
job = None
⋮----
scene_map = load_scene_map(job)
⋮----
occupancy = load_timeline_occupancy(
except Exception:  # noqa: BLE001 - occupancy is best-effort
⋮----
_slot_warnings: list[str] = []
slots = suggest_broll_slots(
warnings: list[str] = list(_slot_warnings)
⋮----
"""Locate a word/phrase in the job transcript exactly."""
transcript = load_job_transcript(job_state_path)
⋮----
matches = locate_phrase(
⋮----
"""Search free providers in cascade and download valid media."""
effective_approved = approved_dir
⋮----
effective_approved = resolve_job_profile(
⋮----
"""Search several queries in batch sharing one HTTP client.

    ``queries`` aceita strings ou dicts
    ``{"query": str, "kind": "any"|"video"|"image",
    "limit": int, "orientation": str}``; circuit-breaker 429 por
    provedor e warnings do lote deduplicados (máx. 25).
    """
⋮----
_warnings_log = Path(output_dir) / "cache" / "broll_warnings.json"
⋮----
"""Search several queries in batch sharing one HTTP client."""
⋮----
"""Apply approved B-roll placements to a cumulative Kdenlive project."""
result = apply_broll_project(
⋮----
"""Reapply review overrides, recompile, validate and dashboard."""
⋮----
"""Render a B-roll .kdenlive to MP4 explicitly via melt."""
result = render_broll_kdenlive(
⋮----
@tool_guard
def broll_cleanup_unused_impl(output_dir: str) -> dict[str, Any]
⋮----
"""Remove unreferenced downloads from ``broll_pool/``."""
⋮----
@mcp.tool
def broll_cleanup_unused(output_dir: str) -> dict[str, Any]
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-broll-mcp")
⋮----
args = parser.parse_args(argv)
⋮----
payload = run_self_check()
````

## File: vf-broll/src/vf_broll/providers.py
````python
"""Free B-roll provider cascade with keyless fallbacks and safe downloads."""
⋮----
USER_AGENT = (
_DEFAULT_MAX_VIDEO_BYTES = 40 * 1024 * 1024
MAX_VIDEO_BYTES = _DEFAULT_MAX_VIDEO_BYTES
MAX_DOWNLOAD_BYTES = _DEFAULT_MAX_VIDEO_BYTES
MAX_VIDEO_DURATION_SEC = 180.0
⋮----
def _max_video_bytes_limit() -> int
_UNSAFE_CONTENT_TERMS = (
ARCHIVE_MAX_VIDEO_BYTES = MAX_VIDEO_BYTES
HTTP_TIMEOUT_SEC = 20.0
MIN_LONG_SIDE = 640
MIN_VIDEO_LONG_SIDE = 960
_SPACE_QUERY_TERMS = (
SearchKind = Literal["any", "video", "image"]
Orientation = Literal["landscape", "portrait", "any"]
⋮----
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".m4v"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_OPENVERSE_LICENSES = ("cc0", "pdm", "by", "by-sa")
_WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
RETRY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
RETRY_DELAYS = (0.4, 1.2)
_RATE_LIMIT_THRESHOLD = 3
_MAX_BATCH_WARNINGS = 25
⋮----
class _RateLimitBreaker
⋮----
"""Per-batch circuit breaker: opens after 3 HTTP 429 per provider."""
⋮----
def __init__(self) -> None
⋮----
def is_open(self, provider: str) -> bool
⋮----
def record_rate_limit(self, provider: str) -> bool
⋮----
"""Count one 429 failure; True only on the transition to open."""
⋮----
def _is_rate_limit_error(exc: BaseException) -> bool
⋮----
response = getattr(exc, "response", None)
⋮----
def _cap_batch_warnings(warnings: Sequence[str]) -> list[str]
⋮----
"""Deduplicate (order-preserving) and cap batch warnings at 25."""
unique = list(dict.fromkeys(warnings))
⋮----
def providers_status() -> dict[str, Any]
⋮----
"""Report optional API keys and the always-available keyless providers."""
⋮----
delays = list(RETRY_DELAYS if retry_delays is None else retry_delays)
⋮----
request_kwargs: dict[str, Any] = {
⋮----
response = client.get(url, **request_kwargs)
⋮----
response = _request_with_retry(
⋮----
def _safe_stem(value: str) -> str
⋮----
stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-_")
⋮----
def _clean_source_url(value: object) -> str
⋮----
"""Drop truncated/malformed source URLs instead of propagating them."""
text = str(value or "").strip()
⋮----
def _fold_tokens(text: str) -> list[str]
⋮----
folded = unicodedata.normalize("NFKD", text.casefold())
folded = "".join(
⋮----
_NEGATIVE_MISMATCH_TERMS: dict[str, tuple[str, ...]] = {
⋮----
def _negative_mismatch_hits(query: str, title: str) -> list[str]
⋮----
"""Title terms that contradict the query domain (negative filter)."""
query_tokens = set(_fold_tokens(query))
⋮----
negative: set[str] = set()
⋮----
title_tokens = set(_fold_tokens(title))
⋮----
def _relevance_score(query: str, title: str) -> float
⋮----
matched = len(query_tokens & title_tokens)
⋮----
def _resolution_bonus(width: int) -> float
⋮----
"""Deterministic image-resolution ranking bonus (tie-break)."""
⋮----
def _license_version_from_text(raw: object) -> str
⋮----
match = re.search(r"(\d+\.\d+)", str(raw or ""))
⋮----
def _split_license_version(label: str) -> tuple[str, str]
⋮----
match = re.match(r"^(.*?)\s+(\d+\.\d+(?:\.\d+)?)$", label.strip())
⋮----
def _clean_creator(raw: object) -> str
⋮----
raw = ", ".join(str(item) for item in raw if str(item).strip())
text = re.sub(r"<[^>]+>", " ", str(raw or ""))
text = " ".join(html.unescape(text).split())
⋮----
key = os.environ.get("PEXELS_API_KEY", "")
⋮----
headers = {"Authorization": key}
params: dict[str, Any] = {"query": query, "per_page": max(1, limit)}
⋮----
payload = _get_json(
candidates: list[BrollCandidate] = []
⋮----
files = [
⋮----
chosen = max(
user = item.get("user") or {}
⋮----
candidates = []
⋮----
source = item.get("src") or {}
url = (
⋮----
def _pixabay_stream_size(entry: dict[str, Any]) -> int
⋮----
raw = entry.get("size")
⋮----
def _pixabay_stream_fits(entry: dict[str, Any]) -> bool
⋮----
size = _pixabay_stream_size(entry)
⋮----
def _pixabay_medium_dims_ok(entry: dict[str, Any]) -> bool
⋮----
width = int(entry.get("width") or 0)
height = int(entry.get("height") or 0)
⋮----
large = videos.get("large")
medium = videos.get("medium")
large = large if isinstance(large, dict) else {}
medium = medium if isinstance(medium, dict) else {}
⋮----
entry = videos.get(name)
⋮----
key = os.environ.get("PIXABAY_API_KEY", "")
⋮----
per_page = max(1, min(limit, 200))
⋮----
chosen = _pixabay_video_stream(item.get("videos"))
⋮----
params: dict[str, Any] = {
⋮----
license_name = str(item.get("license") or "").lower()
url = item.get("url")
⋮----
filetype = "video" if kind == "video" else "bitmap"
params = {
info_key = "imageinfo"
mime_prefix = "video/" if kind == "video" else "image/"
payload = _get_json(client, _WIKIMEDIA_API, params=params)
pages = (payload.get("query") or {}).get("pages") or {}
⋮----
infos = page.get(info_key) or []
⋮----
info = infos[0]
mime = str(info.get("mime") or "")
url = info.get("url")
⋮----
metadata = info.get("extmetadata") or {}
⋮----
def _parse_ia_duration(raw: object) -> float
⋮----
text = str(raw).strip()
⋮----
total = 0.0
⋮----
total = total * 60.0 + float(part)
⋮----
def _archive_license_label(raw: object) -> str | None
⋮----
text = " ".join(str(raw or "").upper().split())
⋮----
docs = ((payload.get("response") or {}).get("docs") or [])[:limit]
⋮----
identifier = str(doc.get("identifier") or "")
⋮----
metadata_payload = _get_json(
metadata = metadata_payload.get("metadata") or {}
license_label = _archive_license_label(
⋮----
files = metadata_payload.get("files") or []
⋮----
def _mp4_size(entry: dict[str, Any]) -> int
⋮----
mp4_files = [
⋮----
chosen = max(mp4_files, key=_mp4_size)
filename = str(chosen.get("name") or "")
⋮----
items = ((payload.get("collection") or {}).get("items") or [])[:limit]
⋮----
data_list = item.get("data") or []
⋮----
data = data_list[0]
⋮----
nasa_id = str(data.get("nasa_id") or "")
collection_url = str(item.get("href") or "")
download_url = ""
⋮----
download_url = collection_url
⋮----
listing = _get_json(client, collection_url)
urls = (
mp4_urls = [
preferred = [
chosen_pool = preferred or mp4_urls
⋮----
download_url = chosen_pool[0]
⋮----
root = Path(local_media_dir).expanduser()
⋮----
extensions = VIDEO_EXTENSIONS if kind == "video" else IMAGE_EXTENSIONS
⋮----
rotation = 0
⋮----
probe = probe_media(path)
⋮----
rotation = int(getattr(probe, "rotation", 0) or 0)
duration = probe.duration_sec
⋮----
duration = 0.0
⋮----
_warning = (
⋮----
def _display_dims(probe: Any) -> tuple[int, int]
⋮----
"""Physical display dimensions (post-rotation metadata)."""
⋮----
def _video_suffix(url: str) -> str
⋮----
suffix = Path(url.split("?", 1)[0]).suffix.lower()
⋮----
def _candidate_filename(candidate: BrollCandidate) -> str
⋮----
stem = _safe_stem(candidate.candidate_id)
⋮----
max_video_bytes = _max_video_bytes_limit()
⋮----
head = client.head(url, timeout=60.0)
⋮----
head = None
⋮----
length_header = head.headers.get("content-length")
⋮----
declared = int(length_header)
⋮----
declared = 0
⋮----
total = 0
⋮----
"""Shared downloads dir when a shared cache is active."""
⋮----
candidate = downloads_dir / filename
⋮----
dest = downloads_dir / filename
temporary = downloads_dir / f".{filename}.{uuid4().hex}.tmp"
⋮----
local = Path(candidate.local_path or candidate.download_url)
⋮----
duration = candidate.duration_sec
⋮----
destination = destination_dir / _candidate_filename(candidate)
temporary = destination.with_name(
⋮----
cached = _cached_download_file(
⋮----
converted = destination.with_name(
⋮----
validated = candidate.model_copy(
⋮----
"""Download and validate one candidate into ``destination_dir``."""
dest_dir = Path(destination_dir)
⋮----
def _is_space_query(query: str) -> bool
⋮----
folded = unicodedata.normalize("NFKD", (query or "").casefold())
⋮----
key = os.environ.get("UNSPLASH_ACCESS_KEY", "")
⋮----
urls = item.get("urls") or {}
download_url = (
⋮----
links = item.get("links") or {}
⋮----
key = os.environ.get("COVERR_API_KEY", "")
⋮----
items = payload
⋮----
items = (
⋮----
items = []
⋮----
filtered_ai = 0
⋮----
is_ai = item.get("is_ai") is True or (
⋮----
value = item.get(field)
⋮----
download_url = value
⋮----
creator_raw = (
⋮----
image_allowed = {
image_base = [
priority = [
default = [
⋮----
default = ["pexels", "pixabay"]
⋮----
# Explicit allowlist always wins; without one, NASA only
# serves space-themed queries.
⋮----
default = [name for name in default if name != "nasa"]
⋮----
allowed = set(default)
⋮----
def _is_unsafe_content(candidate: BrollCandidate) -> bool
⋮----
"""True when title/creator/URLs match unsafe-content terms."""
folded = unicodedata.normalize(
⋮----
"""Atomically claim ``candidate_id``; True when newly claimed."""
⋮----
"""Ranked approved-folder candidates (provider="approved")."""
media_filter = kind if kind in {"video", "image"} else "all"
files = list_approved_media(
⋮----
media_filter=media_filter,  # type: ignore[arg-type]
⋮----
suffix = path.suffix.lower()
is_video = suffix in VIDEO_EXTENSIONS
⋮----
duration = float(probe.duration_sec)
cand_kind: Literal["video", "image"] = "video"
⋮----
cand_kind = "image"
⋮----
suffix_hash = hashlib.sha1(
scoring_text = f"{path.parent.name} {path.stem}"
⋮----
catalog_path = Path(output_dir) / "broll_catalog.json"
catalog: dict[str, Any] = {}
⋮----
existing = json.loads(
⋮----
existing = None
⋮----
catalog = existing
⋮----
_existing = catalog.get(candidate.candidate_id)
_queries: list[str] = []
⋮----
_prev = _existing.get("queries")
⋮----
_queries = [str(q) for q in _prev]
⋮----
_queries = [str(_existing["query"])]
⋮----
_entry = catalog.get(_cid)
⋮----
_merged = [str(q) for q in (_entry.get("queries") or [])]
⋮----
temporary = catalog_path.with_name(
⋮----
_AI_GENERATED_MARKERS = (
⋮----
def is_ai_generated_candidate(candidate: BrollCandidate) -> bool
⋮----
"""True for unambiguously AI-generated media (never approved).

    Approved local media is always trusted; detection requires
    explicit phrases/markers, never the bare token ``ai``.
    """
⋮----
haystack = " ".join(
haystack = haystack.replace("_", " ").replace("-", " ")
⋮----
_AI_GENERATED_BOOL_KEYS = (
_AI_GENERATED_TEXT_RE = re.compile(
⋮----
"""Structural AI-generated check on raw provider payloads.

    True when boolean AI flags are set, ``content_type == "ai"``,
    or title/tags text carries explicit AI-generation markers.
    """
payload = raw_payload if isinstance(raw_payload, dict) else {}
⋮----
tags_text = " ".join(str(tag) for tag in tags)
⋮----
tags_text = str(tags or "")
⋮----
_GENERIC_SCENE_FALLBACKS: dict[str, str] = {
⋮----
"""Expand single generic terms into concrete visual scenes.

    Returns ``(query, expanded)``; only 1-token queries in the
    banned set are rewritten (context keywords win, then the
    per-term fallback scene).
    """
tokens = _fold_tokens(query)
⋮----
scene = _scene_for_folded(f"{query} {context_text}")
⋮----
scene = _GENERIC_SCENE_FALLBACKS.get(tokens[0])
⋮----
"""Cascade free providers, download valid media and return warnings."""
⋮----
query = query.strip()
⋮----
kinds: list[Literal["video", "image"]] = (
output = Path(output_dir)
excluded_ids = set(exclude_candidate_ids or [])
excluded_queries: dict[str, list[str]] = {}
_warned_excluded: set[str] = set()
results: list[BrollCandidate] = []
warnings: list[str] = []
⋮----
cache = (
cache_namespace = "broll"
cache_key = "|".join(
⋮----
cached_items = cache.get(cache_namespace, cache_key)
⋮----
restored: list[BrollCandidate] = []
cache_valid = True
⋮----
restored_candidate = BrollCandidate.model_validate(
except Exception:  # noqa: BLE001 - stale cache refetches
cache_valid = False
⋮----
_claim_key = (
⋮----
order = _provider_order(
⋮----
remaining = limit - len(results)
fetch_limit = min(50, max(remaining * 6, 12))
⋮----
candidates = _local_candidates(
⋮----
candidates = _pexels_candidates(
⋮----
candidates = _pixabay_candidates(
⋮----
candidates = _openverse_candidates(
⋮----
candidates = _archive_video_candidates(
⋮----
candidates = _unsplash_candidates(
⋮----
candidates = _nasa_video_candidates(
⋮----
candidates = _wikimedia_candidates(
⋮----
mismatched = [
⋮----
candidates = [
⋮----
kept_videos: list[BrollCandidate] = []
⋮----
candidates = kept_videos
⋮----
relevant = [
⋮----
candidates = sorted(
_specific_tokens = [
⋮----
folded_title = _fold(candidate.title or "")
⋮----
kept = [
⋮----
candidates = kept
⋮----
validated = _validated_candidate(
⋮----
client_ctx = (
⋮----
tokens = [
⋮----
before = len(results)
⋮----
"""Write an offline top-3-per-query candidate curation page."""
⋮----
sections: list[str] = []
⋮----
items = list(entry.get("items") or [])[:3]
⋮----
query = _html.escape(str(entry.get("query") or ""))
cards: list[str] = []
⋮----
local = str(getattr(item, "local_path", "") or "")
local_path = Path(local).expanduser() if local else None
preview = ""
⋮----
uri = local_path.resolve().as_uri()
⋮----
uri = ""
⋮----
preview = (
⋮----
width = int(getattr(item, "width", 0) or 0)
height = int(getattr(item, "height", 0) or 0)
resolution = (
duration = float(getattr(item, "duration_sec", 0.0) or 0.0)
duration_label = (
candidate_id = str(
title_html = _html.escape(
provider_html = _html.escape(
license_html = _html.escape(
⋮----
document = (
target = (
⋮----
temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
⋮----
"""Run N searches sharing one HTTP client and one catalog write.

    Identical queries (normalized query/kind/orientation/limit) are
    deduplicated to a single execution within the batch; unique
    queries run with at most 2 concurrent workers. The catalog is
    persisted exactly once at the end. Output order and count match
    the input list exactly, duplicates included.
    """
⋮----
parsed: list[dict[str, Any]] = []
⋮----
def dedup_key(item: dict[str, Any]) -> tuple[str, str, str, int]
⋮----
normalized_query = " ".join(item["query"].casefold().split())
⋮----
unique: dict[tuple[str, str, str, int], dict[str, Any]] = {}
⋮----
def run_one(item: dict[str, Any]) -> tuple[list[BrollCandidate], list[str]]
⋮----
results_by_key: dict[tuple[str, str, str, int], tuple[list[BrollCandidate], list[str]]] = {}
breaker = _RateLimitBreaker()
used_ids: set[str] = set()
used_lock = threading.Lock()
⋮----
futures = {
⋮----
all_candidates = [
⋮----
results_by_query: list[dict[str, Any]] = []
all_warnings: list[str] = []
⋮----
capped = _cap_batch_warnings(all_warnings)
⋮----
log_path = output / "cache" / "broll_warnings.json"
⋮----
temporary = log_path.with_name(
````

## File: vf-audio/AGENTS.md
````markdown
# vf-audio v1.19.0 — Áudio free Kdenlive-first

Você opera o `vf-audio` via MCP. O padrão é **modo `2b`**: trabalhe sobre `job_state.json` + `edited_transcript.json` e **não gere MP4**.

## Pergunta única no início

Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso, se quer cama
musical e/ou SFX, pasta local curada (se houver) e se aceita crédito (`allow_attribution`) em faixas CC-BY.

## Fluxo obrigatório

1. `audio_health`: confira FFmpeg/ffprobe, `melt_ok`, NVENC e provedores.
2. `audio_suggest_cues`: 1 cama musical + SFX básicos sutis (`whoosh`,
   `click`, `pop`, `hit`) só em mudanças reais na tela (B-roll →
   `whoosh`, gráfico/card/tabela → `click`, callout/bullet/quote →
   `pop`, KPI → `hit`); com manifestos visuais, zero cue em midpoint.
3. `audio_search`: busque música/SFX free em cascata e baixe só o validado; `audio_search_batch`
   roda música + categorias SFX em paralelo (`max_workers`) com um único `audio_catalog.json`
   deduplicado e Coverr 404/410 marca `_COVERR_MUSIC_UNAVAILABLE` (pula Coverr e usa
   fallback keyless `wikimedia`/`archive` quando faltar música).
   - `FREESOUND_API_KEY`/`JAMENDO_CLIENT_ID`/`COVERR_API_KEY` são opcionais; sem chaves, usa `openverse`/`wikimedia` (keyless) e `local_audio_dir`;
   - zero síntese procedural; se nada for válido, retorne `warnings`.
   - licença: sem atribuição só `CC0`/`PDM`/`Public Domain`/`local_curated`;
     `CC-BY` exige `allow_attribution=True`; `NC`/`ND` são rejeitadas;
   - música: `allow_vocals=False` (default) rejeita faixas com voz/letra.
   - SFX/música aprovados: `source_mode="auto"` usa **só** os arquivos de `~/.vf-studio/approved/{sfx,music}` se existirem (zero HTTP); vazia ⇒ online com resgate por trim de pico (≤12 s; compilações seguem bloqueadas); `min_duration_sec=None` resolve 60 s/0 s; `shared_cache_dir` compartilha cache de buscas e downloads;
   - resultados persistem `audio_catalog.json` (`candidate_id` reutilizável no apply).
4. `audio_apply` (respeita `music_enabled`/`sfx_enabled` do perfil: `False` = só voz tratada): envie `music`/`sfx` aprovados por `local_path` ou `candidate_id`
   do catálogo (ou só `normalize_dialogue`); `MusicPlacement.asset_id` é
   opcional (deriva de `candidate_id`/stem/`music_XX`).
   - A1: ganho de diálogo para `-16 LUFS` (com teto de true peak);
     confira `true_peak_dbtp`/`effective_lufs`/`target_reached`;
     `voice_polish` (`clean`/`broadcast`) limpa a voz antes do loudnorm;
   - A2: música em loop preparada em WAV 48 kHz, normalizada e com
     ducking (`base_gain_db`/`duck_gain_db`, rampas suaves sob a fala);
     `music_tracks` alterna trilhas com crossfade e
     `ducking_mode="tight_adaptive"` faz a cama respirar nos cortes
     (sem pumping unificado (envelope ou sentenças): só sobe à base após pausa ≥ 0,90 s e nunca nos últimos 0,50 s; breaths com
     envelope suave de 1,1 s);
   - A3: SFX com schema `at_sec`/`max_duration_sec`/`category`/`gain_db`
     sutil (`-20` a `-14 dB`; aliases `start_sec`/`duration_sec` aceitos);
     `align_peak` apara o silêncio inicial e alinha o pico ao corte; reutilizar o mesmo arquivo ≥3× emite `audio_sfx_repeated_same_file`.
5. Confira `kdenlive_path`, `manifest_path`, `review_html_path`,
   `job_state_path`, `music_count`, `sfx_count` e `dialogue_gain_db` (`vf-audio replay <job_state>` recalcula SFX pelo `replay_spec`).
6. `audio_cleanup_unused` (opcional): remove downloads não usados do
   `audio_pool/` após o apply (exige `manifests/audio.json`).
7. Só gere MP4 se o usuário pedir: `audio_render` (`preview`/`final`).

## Regras

- **Nunca** chame `audio_render` no fluxo normal; `2b` não cria `.mp4`.
- `audio_apply` valida `100%` dos `local_path` antes de gravar e preserva
  `cut`/`captions`/`broll`/outros manifestos no `job_state.json`.
- `review_audio.html` lista contexto, licença e provedor; `approved=False`
  aparece na revisão mas não entra no `.kdenlive`.
- preserve créditos de faixas com atribuição no relatório final.
- Preserve `opencode.json` local; nunca altere o config global nem grave
  chaves de API em texto ou logs.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre paths gerados, contagens, ganho aplicado e licenças.
````

## File: vf-audio/README.md
````markdown
# vf-audio v1.19.0

Música e SFX free, ganho de diálogo `-16 LUFS`, ducking e compilação
Kdenlive-first (`2b`, sem MP4 intermediário) para o VF Studio.

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core`, `vf-cut`, `vf-captions`,
`vf-broll` e `vf-audio`, valida os pacotes e registra todos os MCPs.

1. No Windows, execute `instalar_vf_studio.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Edicao\MeuProjeto"
   ```

## Chaves opcionais

- `FREESOUND_API_KEY` habilita o Freesound (usa `preview-hq-mp3`).
- `COVERR_API_KEY` habilita a música do Coverr (instrumental filtrado
  por `allow_vocals=False` por padrão).
- `JAMENDO_CLIENT_ID` habilita o Jamendo para música.
- Sem chaves, a cascata usa `openverse` e `wikimedia` (keyless) e depois a
  pasta local curada (`local_audio_dir`, com licença `local_curated`).
- Nenhuma chave é gravada em `opencode.json` nem impressa em erros/logs.
- Use `providers_status()` ou `audio_health` para ver o que está disponível.

## Licenças

- Padrão (`allow_attribution=False`): só `CC0`, `PDM`, `Public Domain` e
  `local_curated`.
- Com `allow_attribution=True`: também `CC-BY`/`CC-BY-SA`, com crédito/URL no
  candidato (`attribution_required=True`) — preserve o crédito no relatório.
- Licenças `NC`/`ND` ou desconhecidas são rejeitadas nas buscas online.

## CLI

```bash
vf-audio health
vf-audio suggest-cues --job-state ./work/job_state.json --max-sfx 4
vf-audio search --query "corporate ambient" --output-dir ./audio \
  --kind music --limit 3
vf-audio search --query "whoosh" --output-dir ./audio \
  --kind sfx --local-audio-dir ./media
vf-audio search-batch --queries-file ./queries.json --output-dir ./audio \
  --local-audio-dir ./media --max-workers 4
vf-audio apply --output-dir ./audio \
  --job-state ./work/job_state.json \
  --music ./music.json --sfx ./sfx.json
vf-audio render ./audio/projeto_audio.kdenlive ./audio/preview.mp4 --mode preview
```

`apply` **não** gera MP4. `render` é sempre opt-in e usa `melt`.

## MCP (7 tools)

- `audio_health` — FFmpeg, melt, NVENC, provedores, versões e
  `capability_summary` (avisa sem chaves FREESOUND/JAMENDO/COVERR).
- `audio_suggest_cues` — cama musical + SFX básicos (`whoosh`/`click`/
  `pop`/`hit`) só em mudanças reais na tela; com manifestos visuais,
  zero cue inventado em midpoint (`basic_only` desliga o filtro).
- `audio_search` — cascata free/keyless/local + download validado;
  `source_mode="auto"` usa **somente** os aprovados de
  `~/.vf-studio/approved/{sfx,music}` quando a pasta tem arquivos
  (zero HTTP), senão busca online (SFX longos ≤ 12 s são resgatados
  com trim ao pico no apply);
  `min_duration_sec=None` resolve 60 s (música) / 0 s (SFX), SFX com
  fonte > 3.5 s ou termos estranhos são rejeitados e
  `shared_cache_dir` compartilha o cache de buscas **e** de downloads
  (`<shared>/downloads/` reusado entre vídeos, sem re-baixar).
- `audio_search_batch` — busca música + categorias SFX em paralelo
  (`ThreadPoolExecutor`, `max_workers=4`) via `httpx` compartilhado e
  consolida um único `audio_catalog.json` deduplicado; Coverr 404/410
  fica indisponível na sessão e o fallback keyless (`wikimedia`/`archive`)
  cobre `kind="music"` quando as fontes com chave retornam menos que `limit`.
- Ducking `tight_adaptive` sem pumping: só volta à base após pausa
  ≥ 0,55 s e os breaths usam envelope suave (rampas de 0,35 s +
  platô de 0,40 s a `duck+4,5 dB`, longe de transições de pausa).
- `audio_apply` — ganho A1, ducking A2 (anti-pumping unificado), SFX A3,
  manifesto e `.kdenlive` (diálogo normalizado com cache em `_vf_cache/`)
  (grava `replay_spec`; `vf-audio replay` realinha os SFX);
  `MusicPlacement.asset_id` é opcional (deriva de `candidate_id`/stem).
- `audio_render` — render opt-in via `melt`.
- `audio_cleanup_unused` — remove downloads não referenciados de `audio_pool/`.

## Áudio

- Diálogo (A1): medição 2b para `-16 LUFS` com teto de true peak, sem render.
- Música (A2): loop + ducking determinístico sob intervalos de fala;
  preparada em WAV PCM 48 kHz estéreo normalizada para `-16 LUFS`.
- SFX (A3): schema `at_sec`/`max_duration_sec`/`category`/`gain_db` sutil
  (`-20` a `-14 dB`; categorias whoosh/riser/hit/click/pop/typewriter/
  shutter/sub_drop/ding/glitch/ambience com queries curtas testadas).
- `review_audio.html` lista contexto, licença e provedor de cada item.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
````

## File: vf-captions/AGENTS.md
````markdown
# vf-captions v1.19.0 — Legendas karaoke Kdenlive-first

Você opera o `vf-captions` via MCP. O padrão é **modo `2b`**: trabalhe sobre
`job_state.json` + `edited_transcript.json` e **não gere MP4**.

## Pergunta única no início

Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso; modo de legenda
(`full`, `first_30s`, `smart` ou `ranges`); orientação 16:9/9:16; preset ou
`auto`; `active_word` (padrão) ou `karaoke_fill`.

## Fluxo obrigatório

1. `captions_health`: confira FFmpeg/ffprobe, `melt_ok`, fontes e ASR.
2. `captions_presets`: 5 estilos elegantes (`editorial_gold`, `opus_punch`,
   `cyber_neon`, `cinema_pill`, `mono_terminal`). `auto` = `editorial_gold`
   16:9 e `opus_punch` 9:16; legados `yt_*`/`short_*` via
   `include_legacy=True`.
3. `captions_suggest_smart` (somente leitura): peça momentos-chave antes de
   gerar; retorna `moments`, `suggested_ranges`, `hook_count` e cobertura.
4. `captions_generate`:
   - modo `2b`: `job_state_path`; avulso: `video_path` (+ `transcript_path`);
   - `caption_mode="full"|"first_30s"|"smart"|"ranges"` (vazio infere);
   - `smart_*` ajusta gancho/corpo (`smart_max_moments=0` auto-escala);
     `ranges` seletivos com `range_presets` por trecho;
   - `style_rotation` alterna os 5 estilos nos momentos do corpo
     (gancho preserva o preset); animação pop/quique via preset;
   - `theme`/`theme_path` (BrandTheme) recolorem a palavra ativa e
     priorizam a fonte do tema; `channel_profile` (`bernardes_ai`/
     `canal_principal`) preenche tema/preset quando vazios; vazio = padrão;
   - anticolisão reversa: gráficos `screen_zone="bottom"` no manifesto
     de motion sobem as legendas sobrepostas para `\an8` (`collision_shifts`);
   - zero piscar: eventos contíguos em centissegundos (bridge ≤0,40 s
     sem `\fad` nas emendas; densidade `smart_captions_per_min` do perfil);
   - `text_corrections`/`glossary` do job saneiam o `EditedTranscript` via `sanitize_transcript_text` antes dos chunks/ASS (longos e Shorts); `aligned_words.json` do `vf-cut` é reusado antes do CTC (`reused_cut_alignments`, `reuse_reason`); Shorts (`short_XX`) atualizam in-place; smart auto (`smart_max_moments=0`) mira cobertura 12–22% (alvo 0,16), preenchendo `free_pool` fora de V2/V3 com gap relaxado até 6 s sem invadir `avoid_windows`.
   - `tail_linger_sec`/`min_last_word_sec`/`timing_offset_ms` controlam sync;
   - `selection_diff` explica remoções `collision_v2`/`collision_v3` do
     `smart`; reuso CTC é em sentenças (`reused_cut_words_count` em palavras);
   - `caption_size` (`pequena`/`media`/`grande`) e `caption_position`
     (`bottom`/`lower_third`/`center`): padrão `media`+`bottom` 16:9 e
     `grande`+`lower_third` 9:16; `size_rotation`/`replay` via `replay_spec`.
   - `align_words="off"|"auto"|"ctc"` (CTC exige `vf-captions[align]`);
   - `preset`, `max_words_per_line`, `max_lines` e `uppercase` opcionais.
5. Confira `kdenlive_path`, `ass_path`, `srt_path`, `caption_mode`,
   `selected_moments`, `alignment_applied`, `chunk_count` e `dialogue_count`.
6. Só gere MP4 se o usuário pedir: `captions_render` (`preview`/`final`).

## Regras

- **Nunca** chame `captions_render` no fluxo normal; `2b` não cria `.mp4`.
- `full` cobre toda a fala; `first_30s` corta após 30 s (+ grace de frase);
  `smart` prioriza ganchos dos primeiros 30 s e respeita gap/cobertura.
- Preserve `opencode.json` local; nunca altere o config global.
- `captions_generate` atualiza `job_state.json` adicionando `captions` sem
  remover `cut`/`broll`/outros manifestos.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre paths, preset, modo, ranges, chunks e diálogos.
````

## File: vf-core/src/vf_core/cli.py
````python
"""vf-core command line interface."""
⋮----
def _health(work_dir: Path | None) -> dict[str, object]
⋮----
ffmpeg_path: str | None = None
ffprobe_path: str | None = None
nvenc_payload: dict[str, object] | None = None
⋮----
ffmpeg_path = find_ffmpeg()
⋮----
ffprobe_path = find_ffprobe()
⋮----
nvenc_payload = asdict(probe_nvenc())
⋮----
nvenc_payload = None
⋮----
fonts_ok = False
temporary: tempfile.TemporaryDirectory | None = None
⋮----
temporary = tempfile.TemporaryDirectory()
font_root = Path(temporary.name)
⋮----
font_root = Path(work_dir)
⋮----
fonts_ok = True
⋮----
browser = find_windows_browser()
melt = find_melt()
asr_available = importlib.util.find_spec("faster_whisper") is not None
ok = bool(ffmpeg_path and ffprobe_path and fonts_ok)
⋮----
def _error_code(exc: Exception) -> str
⋮----
message = str(exc)
⋮----
def _check_transcript(args: argparse.Namespace) -> int
⋮----
video = Path(args.video)
transcript_path = (
⋮----
output = (
html_path = build_transcript_check_html(
payload = {
⋮----
def _render_kdenlive(args: argparse.Namespace) -> int
⋮----
result = render_kdenlive_mp4(
⋮----
payload = {"ok": True, **result.model_dump()}
⋮----
def _qa_sheet(args: argparse.Namespace) -> int
⋮----
project_raw = getattr(args, "kdenlive", "") or getattr(
project = Path(project_raw)
raw_output = getattr(args, "output_dir", "") or ""
output_dir = (
payload = generate_qa_contact_sheet(
⋮----
def _validate_project(args: argparse.Namespace) -> int
⋮----
payload = validate_final_project(
⋮----
summary = build_validation_summary(payload)
⋮----
def _themes(args: argparse.Namespace) -> int
⋮----
themes = [theme.model_dump(mode="json") for theme in list_brand_themes()]
⋮----
def _dashboard(args: argparse.Namespace) -> int
⋮----
path = build_project_dashboard_html(
payload = {"ok": True, "dashboard_path": str(path.resolve())}
except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
⋮----
def _clean_cache(args: argparse.Namespace) -> int
⋮----
payload = clean_project_cache(
⋮----
def _cache_status(args: argparse.Namespace) -> int
⋮----
cache_dir = resolve_video_cache_dir(video)
fingerprint = compute_video_fingerprint(video)
⋮----
index = read_video_cache_index(cache_dir)
bases = index.get("bases") if isinstance(index, dict) else []
⋮----
def _clone_base_job(args: argparse.Namespace) -> int
⋮----
payload = clone_cached_base_job(
⋮----
def _cache_prune(args: argparse.Namespace) -> int
⋮----
include_pool = bool(getattr(args, "include_pool", False))
cache_root = getattr(args, "cache_root", None)
⋮----
payload = prune_video_cache(
⋮----
pool_result = prune_media_pool(
⋮----
def _organize_output(args: argparse.Namespace) -> int
⋮----
payload = tidy_project_output(
⋮----
def _refresh_downstream(args: argparse.Namespace) -> int
⋮----
payload = refresh_downstream_stages(Path(args.job_state))
⋮----
def _profiles(args: argparse.Namespace) -> int
⋮----
profiles = [
⋮----
def _locate_phrase(args: argparse.Namespace) -> int
⋮----
matches = locate_phrase(
⋮----
def _script(args: argparse.Namespace) -> int
⋮----
which = str(getattr(args, "which", "edited") or "edited")
⋮----
transcript = _load_transcript_source(
⋮----
Path(args.source), which=which  # type: ignore[arg-type]
⋮----
def _scene_map(args: argparse.Namespace) -> int
⋮----
job_path = Path(args.job_state).expanduser().resolve()
job = read_json_model(job_path, JobState)
project_root = resolve_project_root(job_path)
⋮----
def _resolve_raw(raw: str) -> Path
⋮----
candidate = Path(raw).expanduser()
⋮----
job = job.model_copy(
base = _load_base_timeline(job, job_path)
video_for_cache: Path | None = None
raw_video = job.source_video or base.source_video
⋮----
resolved_video = _resolve_raw(str(raw_video))
⋮----
video_for_cache = resolved_video
⋮----
output = Path(args.output).expanduser()
⋮----
output = project_root / "_dados" / "state" / "scene_map.json"
⋮----
output = _resolve_raw(job.scene_map_path)
⋮----
output = job_path.parent / "scene_map.json"
output = output.resolve()
cache_map: Path | None = None
⋮----
cache_map = (
force = bool(getattr(args, "force", False))
reused = False
⋮----
scene_map = load_scene_map(output)
reused = True
⋮----
scene_map = build_scene_map(base, output)
⋮----
except Exception:  # noqa: BLE001 - cache mirror is best-effort
⋮----
absolute_output = str(output.resolve())
⋮----
def _melt_path(args: argparse.Namespace) -> int
⋮----
payload = {"ok": bool(melt), "melt_path": str(melt or "")}
⋮----
def _extract_thumbnails(args: argparse.Namespace) -> int
⋮----
payload = extract_thumbnail_candidates(
⋮----
def _youtube_pack(args: argparse.Namespace) -> int
⋮----
path = build_youtube_upload_md(
payload = {"ok": True, "youtube_upload_path": str(path.resolve())}
⋮----
def _main_inner(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-core")
subparsers = parser.add_subparsers(dest="command", required=True)
⋮----
health_parser = subparsers.add_parser("health")
⋮----
check_parser = subparsers.add_parser("check-transcript")
⋮----
render_parser = subparsers.add_parser("render-kdenlive")
⋮----
validate_parser = subparsers.add_parser("validate-project")
⋮----
youtube_pack_parser = subparsers.add_parser("youtube-pack")
⋮----
dashboard_parser = subparsers.add_parser("dashboard")
⋮----
clean_parser = subparsers.add_parser("clean-cache")
⋮----
refresh_parser = subparsers.add_parser("refresh-downstream")
⋮----
cache_status_parser = subparsers.add_parser("cache-status")
⋮----
clone_parser = subparsers.add_parser("clone-base-job")
⋮----
cache_prune_parser = subparsers.add_parser("cache-prune")
⋮----
organize_parser = subparsers.add_parser("organize-output")
⋮----
locate_parser = subparsers.add_parser("locate-phrase")
⋮----
script_parser = subparsers.add_parser("script")
⋮----
scene_map_parser = subparsers.add_parser("scene-map")
⋮----
thumbs_parser = subparsers.add_parser("extract-thumbnails")
⋮----
qa_parser = subparsers.add_parser("qa-sheet")
⋮----
args = parser.parse_args(argv)
⋮----
payload = _health(
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
"""CLI entrypoint; a closed downstream pipe is not an error."""
⋮----
devnull = os.open(os.devnull, os.O_WRONLY)
````

## File: vf-core/tests/test_core_phase4_envelope.py
````python
def _profile() -> KdenliveProfile
⋮----
def _base_timeline(tmp_path: Path) -> tuple[BaseTimeline, Path]
⋮----
source = tmp_path / "source.mp4"
⋮----
profile = _profile()
asset = KdenliveAsset(
clips = [
timeline = BaseTimeline(
path = tmp_path / "base_timeline.json"
⋮----
def _ass_file(tmp_path: Path) -> Path
⋮----
path = tmp_path / "captions.ass"
⋮----
job = JobState(
path = tmp_path / "job_state.json"
⋮----
path = tmp_path / "manifests" / name
⋮----
def _make_mp4(tmp_path: Path, name: str = "video.mp4") -> Path
⋮----
ffmpeg = find_ffmpeg()
output = tmp_path / name
⋮----
def _make_audio_only(tmp_path: Path) -> Path
⋮----
path = tmp_path / "audio.wav"
⋮----
video = _make_mp4(tmp_path)
timeline = base_timeline_from_video(video)
⋮----
source = Path(str(_timeline.source_video))
ass = _ass_file(tmp_path)
manifest = _manifest(
manifest_path = _write_manifest(
⋮----
output = tmp_path / "envelope.kdenlive"
⋮----
report = validate_kdenlive_file(output)
⋮----
root = ET.parse(output).getroot()
main_bin = root.find("playlist[@id='main_bin']")
⋮----
sequence = next(
groups = sequence.find(
⋮----
output = tmp_path / "fallback.kdenlive"
⋮----
source = Path(timeline.source_video)
broll_path = tmp_path / "manifests" / "broll.json"
⋮----
manifest_path = tmp_path / "manifests" / "captions.json"
kdenlive_path = tmp_path / "captions.kdenlive"
updated = upsert_stage_manifest(
⋮----
again = upsert_stage_manifest(
⋮----
ignored = tmp_path / "ignored.mp4"
⋮----
approved = tmp_path / "approved.mp4"
⋮----
broll = _manifest(
captions = _manifest(
broll_path = _write_manifest(tmp_path, "broll.json", broll)
captions_path = _write_manifest(
⋮----
output = tmp_path / "filtered.kdenlive"
⋮----
video = tmp_path / "broll_long.mp4"
⋮----
manifest_path = _write_manifest(tmp_path, "broll.json", manifest)
⋮----
output = tmp_path / "broll_long.kdenlive"
⋮----
chains = [
⋮----
expected_chain_out = frames_to_mlt_timecode(299, 30, 1)
⋮----
expected_entry_out = frames_to_mlt_timecode(89, 30, 1)
broll_entries = [
⋮----
output = tmp_path / "empty_captions.kdenlive"
⋮----
first = tmp_path / "first.mp4"
⋮----
second = tmp_path / "second.mp4"
⋮----
third = tmp_path / "third.mp4"
⋮----
audio_path = tmp_path / "music.wav"
⋮----
audio = _manifest(
⋮----
audio_manifest_path = _write_manifest(
⋮----
output = tmp_path / "layered.kdenlive"
⋮----
services = {
⋮----
def _xml_property(element: ET.Element, name: str) -> str
⋮----
prop = element.find(f"property[@name='{name}']")
⋮----
def _filter_props(element: ET.Element) -> list[dict[str, str]]
⋮----
filters: list[dict[str, str]] = []
⋮----
props = {
⋮----
producers = {
⋮----
playlist_id = playlist.get("id") or ""
⋮----
producer = producers.get(entry.get("producer") or "")
⋮----
resource = _xml_property(producer, "resource")
⋮----
track_ids = {
⋮----
music_path = tmp_path / "music.wav"
⋮----
sfx_path = tmp_path / "whoosh.wav"
⋮----
click_path = tmp_path / "click.wav"
⋮----
captions_path = _write_manifest(tmp_path, "captions.json", captions)
audio_path = _write_manifest(tmp_path, "audio.json", audio)
⋮----
output = tmp_path / "with_audio.kdenlive"
⋮----
a1_tractor = _tractor_for_playlist(
⋮----
a1_gain_filters = [
⋮----
music_volume = [
⋮----
music_levels = [
⋮----
sfx_volume = [
⋮----
legacy = StageManifest.model_validate(
⋮----
output = tmp_path / "dialogue_only.kdenlive"
⋮----
a1_tractor = _tractor_for_playlist(root, a1_playlist)
levels = [
⋮----
producers = {}
⋮----
element_id = element.get("id") or ""
⋮----
count = 0
⋮----
music_path = tmp_path / "loop_music.wav"
⋮----
segments = [
⋮----
output = tmp_path / "loop_dedup.kdenlive"
⋮----
dialogue_wav = tmp_path / "dialogue_a1_norm.wav"
⋮----
output = tmp_path / "dialogue_wav.kdenlive"
⋮----
playlist_el = root.find(f"playlist[@id='{dialogue_playlist}']")
⋮----
video_playlist_el = root.find(
⋮----
tractor = _tractor_for_playlist(root, dialogue_playlist)
⋮----
def test_dialogue_wav_missing_fails_closed(tmp_path: Path) -> None
⋮----
presenter = tmp_path / "presenter.mp4"
⋮----
early = tmp_path / "early_broll.mp4"
⋮----
output = tmp_path / "crop_corners.kdenlive"
⋮----
early_number = int(early_playlist.removeprefix("playlist"))
presenter_number = int(
⋮----
services = [
⋮----
def test_public_envelope_api() -> None
⋮----
def test_strip_final_suffix_and_canonical_path(tmp_path: Path) -> None
⋮----
v1 = next(
keyframes = [
result = _apply_v1_camera_fx(
⋮----
broll_file = tmp_path / "broll_clamp.mp4"
⋮----
motion = _manifest(
motion_path = _write_manifest(tmp_path, "motion.json", motion)
⋮----
output = tmp_path / "fx_clamp.kdenlive"
⋮----
# Camera-FX keyframes land on the V1 source entries as qtblend.
⋮----
fx_services: set[str] = set()
⋮----
broll_file = tmp_path / "band_broll.mp4"
⋮----
graphic_file = tmp_path / "band_graphic.mp4"
⋮----
presenter_file = tmp_path / "band_presenter.mp4"
⋮----
output = tmp_path / "bands.kdenlive"
⋮----
# Disjoint-in-time z=10/z=20 entries must not share a bucket track.
⋮----
def _num(playlist_id: str) -> int
⋮----
def test_envelope_clip_rounding_clamp(tmp_path: Path) -> None
⋮----
video = _make_mp4(tmp_path, "clamp.mp4")
⋮----
def _entry(asset_duration: int) -> AssetEntry
⋮----
# 2.0 s at 30 fps = 60 frames: excess of 1-2 frames is rounding.
clamped_one = _clip_from_entry(
⋮----
clamped_two = _clip_from_entry(
⋮----
# Excess > 2 frames is a real error: duration stays untouched
# so the kdenlive compiler keeps failing closed.
real_excess = _clip_from_entry(
⋮----
def test_camera_fx_sliver_snap_absorbs_tiny_remainders() -> None
⋮----
def _clip(start: int, duration: int, source: int) -> KdenliveClipItem
⋮----
track = KdenliveTrackSpec(
# fx starts 3 frames into clip 0 and ends 1 frame before its end:
# both remainders snap into the fx window -> single 90f clip.
fx = [
result = _apply_v1_camera_fx(track, fx, profile)
durations = [
⋮----
broll_media = _make_mp4(tmp_path, "broll_anti.mp4")
motion_media = _make_mp4(tmp_path, "motion_anti.mp4")
⋮----
def _entry(asset_id, stage, media, start, end, z, meta=None)
⋮----
output = tmp_path / "anticollision.kdenlive"
⋮----
def _producer_ids_for_resource(root: ET.Element, needle: str) -> set[str]
⋮----
ids: set[str] = set()
⋮----
element_id = element.get("id")
⋮----
root = _anticollision_case(tmp_path, allow_overlap=False)
broll_producers = _producer_ids_for_resource(root, "broll_anti.mp4")
used = {
⋮----
root = _anticollision_case(tmp_path, allow_overlap=True)
⋮----
def test_envelope_guides_skip_suppressed_broll(tmp_path: Path) -> None
⋮----
guides_prop = root.find(
⋮----
guides = _json.loads(guides_prop.text or "[]")
comments = [str(item.get("comment") or "") for item in guides]
⋮----
root2 = _anticollision_case(tmp_path, allow_overlap=True)
guides_prop2 = root2.find(
guides2 = _json.loads((guides_prop2.text or "[]") if guides_prop2 is not None else "[]")
comments2 = [str(item.get("comment") or "") for item in guides2]
⋮----
def test_envelope_broll_guide_shows_provider_and_query() -> None
⋮----
profile = KdenliveProfile(
entry = AssetEntry(
guides = _envelope_guides([("broll", entry)], [], profile)
comments = [g.comment for g in guides]
⋮----
without_query = entry.model_copy(
guides2 = _envelope_guides(
⋮----
broll_manifest = _manifest(
motion_manifest = _manifest(
scene_map = SceneMap(
⋮----
manifests = {
⋮----
job = job.model_copy(
⋮----
occupancy = load_timeline_occupancy(job_path)
⋮----
tracks = {window.track for window in occupancy.windows}
⋮----
free = occupancy.free_segments(
⋮----
def test_scene_map_classify_rules() -> None
⋮----
def test_build_scene_map_synthetic_video(tmp_path: Path) -> None
⋮----
cv2 = pytest.importorskip("cv2")
⋮----
base = base_timeline_from_video(video)
output = tmp_path / "scene_map.json"
scene_map = build_scene_map(base, output)
⋮----
segment = scene_map.segments[0]
⋮----
# Haar cascade is cached: same object on repeated calls.
⋮----
def test_scene_map_load_none_cases(tmp_path: Path) -> None
⋮----
source = Path(base.source_video)
⋮----
def _entry_count(hide: bool) -> tuple[int, bool]
⋮----
job = job.model_copy(update={"hide_v1": hide})
⋮----
out = compile_envelope_kdenlive(
report = validate_kdenlive_file(out)
root = _ET.parse(out).getroot()
total = sum(
⋮----
# Base fixture has 2 clips on both A1 and V1: hiding V1 drops
# exactly the 2 video entries, keeping the 2 audio entries.
⋮----
def test_broll_guide_comment_word_boundary_quotes() -> None
⋮----
long_query = (
comment = _broll_guide_comment("pixabay", long_query)
⋮----
fade_meta = {
⋮----
manifest_path = _write_manifest(tmp_path, "broll.json", broll)
⋮----
output = tmp_path / "glued_broll.kdenlive"
⋮----
def _property_text(element, name: str) -> str
⋮----
chains = {
fades_by_file: dict[str, list[str]] = {}
⋮----
resource = chains.get(entry.get("producer") or "", "")
name = Path(resource).name
⋮----
fade_ids = [
collected = fades_by_file.setdefault(name, [])
⋮----
job = read_json_model(job_path, JobState).model_copy(
⋮----
output = tmp_path / "dark_gap.kdenlive"
⋮----
blanks = [
⋮----
raw = output.read_bytes().decode("utf-8")
⋮----
output = tmp_path / "double_crop.kdenlive"
⋮----
raw = output.read_text(encoding="utf-8")
⋮----
class _FakeCapture
⋮----
def __init__(self, _path: str) -> None
⋮----
def isOpened(self) -> bool
⋮----
def set(self, _prop: int, value: float) -> bool
⋮----
def read(self)
⋮----
frame = _np.zeros((360, 640, 3), dtype=_np.uint8)
⋮----
def release(self) -> None
⋮----
def _fake_detect(_cv2: object, frame: object)
⋮----
sec = int(frame[0, 0, 0])  # type: ignore[index]
⋮----
def _fake_density(_cv2: object, frame: object) -> float
⋮----
video = tmp_path / "source.mp4"
⋮----
clip = KdenliveClipItem(
base = BaseTimeline(
scene_map = build_scene_map(base, tmp_path / "scene_map.json")
⋮----
def test_apply_v1_camera_fx_composes_over_base_cover_transform() -> None
⋮----
base_clip = KdenliveClipItem(
⋮----
widths = [
⋮----
broll_file = tmp_path / "broll.mp4"
⋮----
output = tmp_path / "fx_under_broll.kdenlive"
⋮----
def test_strip_glued_v2_fades_hide_v1_widens_seam_window() -> None
⋮----
def _entry(asset_id: str, start: float, end: float) -> AssetEntry
⋮----
entries = [
stripped = _strip_glued_v2_fades(entries, hide_v1=True)
⋮----
# Outer fades survive.
````

## File: vf-cut/src/vf_cut/mcp_server.py
````python
"""FastMCP server exposing the four vf-cut tools."""
⋮----
from . import (  # noqa: F401
⋮----
Aggressiveness = Literal["relaxed", "balanced", "tight"]
CutMode = Literal["hard", "j_cut", "l_cut"]
ExportTarget = Literal["kdenlive", "preview", "final"]
⋮----
DEFAULT_EXPORT_TARGETS: tuple[ExportTarget, ...] = ("kdenlive",)
⋮----
EXPORT_TARGETS: tuple[ExportTarget, ...] = ("kdenlive", "preview", "final")
⋮----
mcp = FastMCP("vf-cut", version=__version__)
_PROGRESS_LOCK = threading.Lock()
_EXPORT_LOCKS: dict[str, threading.Lock] = {}
_EXPORT_LOCKS_GUARD = threading.Lock()
⋮----
def _work_dir_lock(work: Path) -> threading.Lock
⋮----
"""Return the lock serializing exports for one ``work_dir``."""
key = str(Path(work).expanduser().resolve())
⋮----
lock = _EXPORT_LOCKS.get(key)
⋮----
lock = threading.Lock()
⋮----
def _safe_stderr(message: str) -> None
⋮----
def _write_progress(work: Path, stage: str, current: int, total: int) -> None
⋮----
percent = round(100.0 * current / total, 1) if total > 0 else 0.0
payload = {
⋮----
temporary = work / ".progress.tmp"
⋮----
ProgressCallback = Callable[[str, int, int], None]
⋮----
future = asyncio.run_coroutine_threadsafe(
⋮----
loop = asyncio.get_running_loop()
⋮----
def progress(stage: str, current: int, total: int) -> None
⋮----
_FIX_HINTS = {
⋮----
_PLAN_ERROR_CODES = (
⋮----
def _plan_error_code(exc: Exception) -> str
⋮----
message = str(exc)
⋮----
def _plan_error_payload(exc: Exception) -> dict[str, object]
⋮----
code = _plan_error_code(exc)
⋮----
def _tool_error(fn: Callable[..., dict[str, object]], exc: Exception) -> dict[str, object]
⋮----
code = exc.code or "media_error"
payload: dict[str, object] = {
⋮----
value = getattr(exc, key, None)
⋮----
code = "file_not_found"
⋮----
code = "output_file_locked"
⋮----
code = "merge_mode_requires_add_params"
⋮----
code = next(
⋮----
code = "validation_error"
⋮----
code = "internal_error"
⋮----
signature = inspect.signature(fn, eval_str=True)
⋮----
signature = inspect.signature(fn)
⋮----
hints = get_type_hints(fn, include_extras=True)
⋮----
hints = {}
⋮----
def tool_guard(fn: Callable[..., Any]) -> Callable[..., Any]
⋮----
@wraps(fn)
        async def async_guarded(*args: object, **kwargs: object) -> object
⋮----
async_guarded.__signature__ = signature  # type: ignore[attr-defined]
⋮----
@wraps(fn)
    def guarded(*args: object, **kwargs: object) -> dict[str, object]
⋮----
guarded.__signature__ = signature  # type: ignore[attr-defined]
⋮----
def _write_json(path: Path, payload: object) -> None
⋮----
def _write_json_atomic(path: Path, payload: object) -> None
⋮----
def _transcript_sha256(work: Path) -> str
⋮----
def _clip_ids_from_transcript(transcript: dict[str, object]) -> set[int]
⋮----
clips = transcript.get("clips")
⋮----
ids: set[int] = set()
⋮----
clip_id = clip.get("clip_id")
⋮----
def _read_state(work: Path) -> dict[str, object] | None
⋮----
path = work / "read_state.json"
⋮----
payload = json.loads(path.read_text(encoding="utf-8-sig"))
⋮----
def _state_read_ids(state: dict[str, object] | None) -> set[int]
⋮----
raw = state.get("read_clip_ids", [])
⋮----
ids = _clip_ids_from_transcript(transcript)
state: dict[str, object] = {
⋮----
all_ids = _clip_ids_from_transcript(transcript)
sha = _transcript_sha256(work)
state = _read_state(work)
⋮----
read_ids: set[int] = set()
⋮----
read_ids = _state_read_ids(state) & all_ids
⋮----
updated: dict[str, object] = {
⋮----
transcript = _load_transcript(work)
⋮----
missing = sorted(all_ids - read_ids)
⋮----
ordered = sorted(all_ids)
next_offset = ordered.index(missing[0])
⋮----
expected_prompt_hash = prompt_sha256 or hashlib.sha256(
manifest_path = work / "manifest.json"
required = (
⋮----
manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
⋮----
stat = video.stat()
⋮----
def _load_transcript(work: Path) -> dict[str, object]
⋮----
path = work / "transcript.json"
⋮----
def _av_start_offset_sec(info: object) -> float
⋮----
cache_path = work / "raw_clips.json"
key = _raw_clips_cache_key(
⋮----
payload = json.loads(
raw = payload.get("clips") if isinstance(payload, dict) else None
⋮----
clips = detect_atomic_clips(
⋮----
_AUDIO_ONLY_EXTENSIONS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus"}
⋮----
def _is_pure_audio_input(path: Path) -> bool
⋮----
"""True for audio-only containers (no video stream)."""
⋮----
info = _core_probe(path)
⋮----
except Exception:  # noqa: BLE001 - probe is best-effort here
⋮----
def _canvas_for_audio(source: Path, work: Path) -> Path
⋮----
"""Black-video canvas for pure audio (cached by mtime)."""
canvas = work / f".{source.stem}_canvas.mkv"
⋮----
def _shared_cache_enabled() -> bool
⋮----
def _shared_cut_work(video: Path) -> Path
⋮----
_SHARED_CUT_FILES = (
⋮----
"""Copy a matching shared-cache analysis into ``work`` (no Whisper)."""
⋮----
shared = _shared_cut_work(video)
⋮----
meta_path = shared / "cut_cache_meta.json"
⋮----
meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
⋮----
"""Mirror a finished work-dir analysis into the shared cache."""
⋮----
source = work / name
⋮----
video = Path(video_path).resolve()
⋮----
work = Path(work_dir).resolve()
⋮----
work = _shared_cut_work(video)
⋮----
work = (Path.cwd() / "cut_work").resolve()
_is_shared_work = _shared_cache_enabled() and work == _shared_cut_work(
⋮----
glossary_terms = [term for term in (glossary or []) if term.strip()]
⋮----
profile = load_channel_profile(channel_profile)
⋮----
profile = None
⋮----
audio_only_input = _is_pure_audio_input(video)
⋮----
video = _canvas_for_audio(video, work)
resolved_prompt = initial_prompt.strip()
hotwords_used = build_hotwords(glossary_terms, topic)
prompt_sha256 = hashlib.sha256(
task_progress = TaskProgress(work, "analyze", 3)
⋮----
analysis_path = work / "analysis.json"
⋮----
assets = ensure_analysis_assets(video, work, force=force)
info = assets.media
audio = load_wav_16k_float32(assets.wav_path)
rms = np.load(assets.rms_path, allow_pickle=False)
av_offset = _av_start_offset_sec(info)
clips = _load_or_detect_raw_clips(
sample = sample_clips_for_glossary(
sample_text = str(sample.get("sample_text") or "")
pseudo_clips = (
post_candidates = extract_post_transcript_glossary_candidates(
⋮----
pseudo_clips,  # type: ignore[arg-type]
⋮----
reused_shared = False
⋮----
reused_shared = _hydrate_shared_cut_cache(
⋮----
clips_payload = transcript.get("clips", [])
⋮----
clips_payload = []
analysis_payload: dict[str, object] = {}
⋮----
loaded = json.loads(
⋮----
analysis_payload = loaded
⋮----
analysis_payload = {}
device_used = str(
speech_count = sum(
⋮----
clips_payload,  # type: ignore[arg-type]
⋮----
transcription = transcribe_clips(
clips_out = transcription.clips
clips_payload = [
speech_count = sum(clip.kind == "speech" for clip in clips_out)
editorial_counts = transcription.editorial_counts
transcript = {
⋮----
analysis_payload = json.loads(
⋮----
"""Report shared-cache status; optionally clone a verified base."""
video = Path(video_path).expanduser().resolve()
⋮----
fingerprint = compute_video_fingerprint(video)
cache_dir = resolve_video_cache_dir(video)
⋮----
index = read_video_cache_index(cache_dir)
bases = index.get("bases") if isinstance(index, dict) else []
⋮----
bases = []
def _entry_matches(entry: object) -> bool
⋮----
hit = any(_entry_matches(entry) for entry in bases)
available_bases = [
⋮----
cloned = clone_cached_base_job(
⋮----
def _compact_clip_words(clip: dict[str, object]) -> list[dict[str, object]]
⋮----
words = clip.get("words", [])
⋮----
compact: list[dict[str, object]] = []
⋮----
_NUMBERED_WORD_FLAGS = frozenset(
_NUMBERED_WORDS_MAX = 80
⋮----
def _numbered_words(clip: dict[str, object]) -> str
⋮----
parts: list[str] = []
⋮----
text = str(word.get("text", "")).strip()
⋮----
index = word.get("index", position)
⋮----
index = position
⋮----
overlap = min(5, max(0, limit - 1))
⋮----
clips_payload = transcript.get("clips")
⋮----
total = len(clips_payload)
⋮----
source_clips = [
⋮----
source_clips = list(clips_payload)
page = source_clips[offset : offset + limit]
next_offset = (
compact_clips: list[dict[str, object]] = []
filler_count = 0
⋮----
flags = clip.get("flags", [])
⋮----
flags = []
⋮----
start_sample = int(clip.get("start_sample", 0))
end_sample = int(clip.get("end_sample", start_sample))
⋮----
words = []
compact_clip: dict[str, object] = {
⋮----
numbered = _numbered_words(clip)
⋮----
next_step = None
⋮----
next_step = (
page_ids = [
⋮----
# Filtered review reads must never advance the
# require_full_read gate: report current progress
# without recording anything.
_all_ids = _clip_ids_from_transcript(transcript)
_state = _read_state(work)
_sha = _transcript_sha256(work)
⋮----
_read_ids: set[int] = set()
⋮----
_read_ids = _state_read_ids(_state) & _all_ids
read_progress = {
⋮----
read_progress = _record_read_state(
⋮----
def _validate_trim_word_proofs(trims: Sequence[ClipTrim]) -> None
⋮----
summary = plan.verify_summary
⋮----
confirmed_ids = set(plan.confirm_verify_clip_ids)
pending: list[dict[str, object]] = []
confirmed: list[dict[str, object]] = []
⋮----
clip_ids = item.get("clip_ids")
⋮----
clip_ids = []
⋮----
def _verify_passed(plan: CutPlan) -> bool
⋮----
def _verify_gate_payload(plan: CutPlan) -> dict[str, object] | None
⋮----
pending_repetitions = _unconfirmed_verify_repetitions(plan)
⋮----
pending_dead = list(summary.dead_silences)
⋮----
pending_dead = []
⋮----
def _sanitize_trim_dict(item: dict[str, object]) -> dict[str, object]
⋮----
"""Drop informative-only keys ClipTrim forbids (extra="forbid")."""
cleaned = dict(item)
⋮----
# Merge mode unions confirmations: treat the non-add fields
# as additions instead of rejecting them (discard/trim/drop
# still require the add_* params in merge mode).
add_confirm_verify_clip_ids = [
confirm_verify_clip_ids = None
⋮----
add_confirm_keep_clip_ids = [
confirm_keep_clip_ids = None
⋮----
_previous_trim_ids: set[int] = set()
_previous_plan_for_guard: CutPlan | None = None
⋮----
_previous_plan_path = work / "cut_plan.json"
⋮----
_previous_plan = CutPlan.model_validate_json(
_previous_plan_for_guard = _previous_plan
_previous_trim_ids = {
⋮----
_previous_trim_ids = set()
_previous_plan_for_guard = None
verify_progress: TaskProgress | None = (
⋮----
blocked = _incomplete_read_payload(work)
⋮----
ranges = (
trim_models = (
add_trim_models = [
⋮----
plan = planner.build_cut_plan(
⋮----
auto_apply_replaced_saved_plan = False
auto_apply_replaced_fix_hint = ""
⋮----
previous_trims = [
current_trims = [
previous_drops = sorted(
current_drops = sorted(plan.dropped_clip_ids)
⋮----
auto_apply_replaced_saved_plan = True
auto_apply_replaced_fix_hint = _FIX_HINTS[
next_steps: list[str] = []
⋮----
status = "needs_confirmation"
⋮----
status = "needs_review"
⋮----
status = "ok"
⋮----
status = "needs_cleanup"
⋮----
blocking_reasons: list[str] = []
⋮----
advisory_warnings: list[str] = []
⋮----
unchecked_gaps_count = sum(
⋮----
replace_dropped_previous_trims: list[int] = []
replace_dropped_previous_trims_fix_hint = ""
⋮----
replace_dropped_previous_trims = sorted(
⋮----
replace_dropped_previous_trims_fix_hint = _FIX_HINTS[
⋮----
report_paths: dict[str, object] = {
⋮----
_PLAN_RAISE_FRAGMENTS = (
⋮----
def _load_plan(work: Path) -> CutPlan
⋮----
plan_path = work / "cut_plan.json"
⋮----
def _export_error_payload(target: str, exc: Exception) -> dict[str, object]
⋮----
_PREFIX_OUTPUT_NAMES: dict[ExportTarget, str] = {
_DEFAULT_OUTPUT_SUFFIXES: dict[ExportTarget, str] = {
_TARGET_EXTENSIONS: dict[ExportTarget, str] = {
⋮----
name = output_names[target]
⋮----
# A prefix replaces the video stem, preserving the v1.3+ override.
name = f"{filename_prefix}{_PREFIX_OUTPUT_NAMES[target]}"
⋮----
name = f"{stem}{_DEFAULT_OUTPUT_SUFFIXES[target]}"
candidate = Path(name)
⋮----
name = f"{filename_prefix}{name}"
⋮----
name = f"{name}{_TARGET_EXTENSIONS[target]}"
⋮----
def _bus_hide_v1(bus: dict[str, object], profile_name: str) -> bool
⋮----
"""hide_v1 from audio-only input or the resolved profile."""
⋮----
except Exception:  # noqa: BLE001 - unknown profile: no hide
⋮----
work_transcript = work / "edited_transcript.json"
result = {
⋮----
kdenlive = next(
⋮----
_final_raw = str(kdenlive.get("final_path") or "")
kdenlive_path = str(
⋮----
kdenlive_path = ""
primary = next(
⋮----
primary_path = (
⋮----
artifact_stem = primary_path.stem
⋮----
artifact_stem = Path(kdenlive_path).stem
⋮----
artifact_stem = Path(plan.source_path).stem
⋮----
layout = ensure_project_layout(output)
base_timeline = nle.build_base_timeline(plan)
work_base = work / "base_timeline.json"
out_base = layout.state_dir / f"{artifact_stem}_base_timeline.json"
⋮----
transcript = read_json_model(work_transcript, EditedTranscript)
⋮----
transcript = sanitize_transcript_text(
transcript = transcript.model_copy(
⋮----
out_transcript = (
⋮----
out_script = layout.relatorios_dir / f"{artifact_stem}_edited_script.txt"
⋮----
bus = _bridge_bus_artifacts(
effective_profile = channel_profile or bus["channel_profile"]
aligned_words_path = work / "aligned_words.json"
job = JobState(
job_path = layout.state_dir / f"{artifact_stem}_job_state.json"
⋮----
def _load_work_clips(work: Path) -> list[AtomicClip]
⋮----
transcript_path = work / "transcript.json"
⋮----
raw_clips = payload.get("clips") if isinstance(payload, dict) else None
⋮----
clips: list[AtomicClip] = []
⋮----
except Exception:  # noqa: BLE001 - skip malformed clip
⋮----
"""Write source transcript + edited audio envelope artifacts."""
bus: dict[str, object] = {
⋮----
manifest = json.loads(
⋮----
manifest = {}
⋮----
raw_glossary = manifest.get("glossary")
⋮----
_state_dir = layout.state_dir if layout is not None else output
clips = _load_work_clips(work)
⋮----
source_transcript = planner_reports.build_source_transcript(
out_source = (
⋮----
rms_path = work / "rms_10ms.npy"
⋮----
rms = np.load(rms_path, allow_pickle=False)
except Exception:  # noqa: BLE001 - missing/corrupt rms is optional
rms = None
⋮----
envelope = planner_reports.build_edited_audio_envelope(
out_envelope = (
⋮----
"""Locate a phrase in the pre-cut transcript with clip mapping."""
⋮----
sentences: list[_Sentence] = []
offsets: list[tuple[AtomicClip, int]] = []
global_index = 0
⋮----
words = [
⋮----
media_payload: dict[str, object] = {}
media_path = work / "media.json"
⋮----
media_payload = loaded
⋮----
media_payload = {}
transcript = _Transcript(
matches = _core_locate_phrase(
payload_matches: list[dict[str, object]] = []
⋮----
clip = None
base = 0
⋮----
end_index = candidate_base + len(candidate.words)
⋮----
clip = candidate
base = candidate_base
⋮----
"""Publish a verified export as the shared ``base_export/``."""
⋮----
source = Path(plan.source_path).expanduser()
⋮----
cache_dir = resolve_video_cache_dir(source)
base_export = cache_dir / "base_export"
⋮----
copies = {
⋮----
scene_map_candidates = [work / "scene_map.json"]
⋮----
candidate = Path(str(raw)) if raw else None
⋮----
glossary: list[str] = []
⋮----
manifest_payload = json.loads(
⋮----
raw_glossary = manifest_payload.get("glossary")
⋮----
glossary = [str(term) for term in raw_glossary]
⋮----
glossary = []
⋮----
verify_ok = _verify_passed(plan)
⋮----
except Exception as exc:  # noqa: BLE001 - reported in payload
⋮----
"""Export serializing concurrent exports per ``work_dir``."""
⋮----
_export_started = time.perf_counter()
⋮----
selected = list(dict.fromkeys(targets or DEFAULT_EXPORT_TARGETS))
unsupported = [
⋮----
plan = _load_plan(work)
stem = Path(plan.source_path).stem
⋮----
verify_gate = _verify_gate_payload(plan)
⋮----
outputs: list[dict[str, object]] = []
⋮----
output = Path(output_dir).resolve() if output_dir else work / "exports"
⋮----
def emit(stage: str, current: int, total: int) -> None
⋮----
kdenlive_project_path: Path | None = None
⋮----
def _kdenlive_default_naming() -> bool
⋮----
def ensure_kdenlive_project() -> Path
⋮----
project_path = canonical_final_kdenlive_path(
⋮----
project_path = _resolve_output_path(
⋮----
project_path = work / "_render" / stem / f"{stem}.kdenlive"
⋮----
kdenlive_project_path = project_path
⋮----
def render_via_melt(path: Path, mode: str) -> Any
⋮----
project_path = ensure_kdenlive_project()
⋮----
mode=mode,  # type: ignore[arg-type]
⋮----
code = (
⋮----
path = _resolve_output_path(
⋮----
melt_result = render_via_melt(path, target)
actual_path = Path(str(melt_result.output_path))
info = probe_media(actual_path)
plan_fps = plan.media.fps_num / plan.media.fps_den
expected_frames = _expected_target_frames(
⋮----
except Exception:  # noqa: BLE001 - loudness is advisory
⋮----
checks = {
⋮----
path = ensure_kdenlive_project()
kind = "kdenlive"
⋮----
stage_path = (
⋮----
stage_path = output / "stages" / f"{stem}_cut.kdenlive"
final_path = canonical_final_kdenlive_path(output, stem)
⋮----
validation = nle.validate_nle_file(
⋮----
kind,  # type: ignore[arg-type]
⋮----
validation_payload = asdict(validation)
extra_output_fields: dict[str, object] = {}
⋮----
extra_output_fields = {
⋮----
bridge = _bridge_export_artifacts(
kdenlive_output = next(
⋮----
_stage_raw = str(kdenlive_output.get("stage_path") or "")
_stage_path = Path(_stage_raw) if _stage_raw else None
⋮----
_layout = ensure_project_layout(output)
_dest = _layout.intermediarios_dir / _stage_path.name
⋮----
shared_cache = _publish_shared_base(
⋮----
shared_cache = {
⋮----
def _executable_version(executable: str) -> str
⋮----
completed = run_ffmpeg_safe(
first_line = (completed.stdout or "").splitlines()
⋮----
def _code_mtime() -> str
⋮----
source_dir = Path(__file__).resolve().parent
mtimes = [
⋮----
def _rms_db_from_audio(audio_16k: np.ndarray) -> np.ndarray
⋮----
audio = np.asarray(audio_16k, dtype=np.float64)
frame = 160
usable = (audio.size // frame) * frame
⋮----
frames = audio[:usable].reshape(-1, frame)
rms = np.sqrt(np.mean(frames * frames, axis=1))
db = 20.0 * np.log10(np.maximum(rms, 1e-9))
⋮----
audio_path = temp_dir / "health_vad.wav"
⋮----
audio = load_wav_16k_float32(audio_path)
⋮----
sample_rate = 16000
duration = 1.5
times = np.arange(int(sample_rate * duration)) / sample_rate
carrier = (
envelope = 0.5 * (1.0 - np.cos(2.0 * np.pi * 4.0 * times))
audio = (carrier * (0.2 + 0.8 * envelope)).astype(np.float32)
⋮----
aligner_payload = aligner.aligner_status()
aligner_probe: dict[str, object] | None = None
⋮----
aligner_probe = aligner.probe_aligner()
⋮----
blocking_failures: list[str] = []
⋮----
result: dict[str, object] = {
⋮----
error_code = (
⋮----
temp_root: Path | None = None
temporary_dir: Path | None = None
⋮----
probe_file = work / ".vf_cut_health.tmp"
⋮----
temp_root = work
⋮----
temp_root = Path(tempfile.mkdtemp(prefix="vf-cut-health-"))
⋮----
ffmpeg = find_ffmpeg()
⋮----
ffprobe = find_ffprobe()
⋮----
probe = probe_nvenc()
⋮----
temporary_dir = Path(
vad_status: dict[str, object] = {"ok": False}
⋮----
rms = _rms_db_from_audio(vad_audio)
started = time.perf_counter()
vad_clips = detect_atomic_clips(
inference_ms = (time.perf_counter() - started) * 1000.0
active_frames = sum(
vad_status = {
⋮----
sample = temporary_dir / "health.mp4"
⋮----
elapsed = time.perf_counter() - started
⋮----
def run_self_check() -> dict[str, object]
⋮----
"""Extract media, detect atomic clips and transcribe only speech."""
⋮----
"""Report the shared video cache; clone a verified base if asked.

    With ``output_dir`` set and a verified base cached, clones it
    into the clean ``_dados/`` layout without running Whisper,
    planning or verification again.
    """
⋮----
"""Locate a word/phrase in the pre-cut transcript.

    Returns exact ``clip_id``/word indices plus ``numbered_words``
    so trims can be built without paging the full transcript.
    """
⋮----
"""Return a compact transcript with 40-clip pages by default.

    With ``only_flagged=True`` only clips with flags are returned
    (with ``numbered_words``) and the read state is never touched,
    so ``require_full_read`` in ``cut_plan`` is unaffected.
    """
effective_overlap = min(overlap, max(0, limit - 1))
⋮----
"""Build cut_plan.json and cut_audit.md from the analyzed transcript."""
⋮----
"""Write Kdenlive (default); preview/final render MP4 opt-in via melt."""
⋮----
"""Prove that FFmpeg, ffprobe, NVENC and the MCP subprocess path work."""
⋮----
def main(argv: list[str] | None = None) -> int
⋮----
parser = argparse.ArgumentParser(prog="vf-cut-mcp")
⋮----
args = parser.parse_args(argv)
````

## File: vf-motion/src/vf_motion/__init__.py
````python
"""Web Animation alpha graphics and Kdenlive motion projects."""
⋮----
__version__ = "1.18.0"
````

## File: vf-motion/tests/test_motion_phase1_templates_and_render.py
````python
ROOT = Path(__file__).resolve().parents[1]
_ALLOWED_THIRD_PARTY = {
⋮----
_ALL_KINDS: list[MotionTemplateKind] = [
⋮----
_VALID_PARAMS: dict[str, dict] = {
⋮----
def test_motion_isolated_from_sibling_packages() -> None
⋮----
source_dir = Path(vf_motion.__file__).parent
⋮----
tree = ast.parse(path.read_text(encoding="utf-8"))
⋮----
modules: list[str] = []
⋮----
modules = [alias.name for alias in node.names]
⋮----
modules = [node.module]
⋮----
top = module.split(".", 1)[0]
⋮----
def test_vf_motion_source_has_no_deprecated_vsync() -> None
⋮----
offenders = [
⋮----
def test_all_templates_offline_with_virtual_clock() -> None
⋮----
html = render_template(
⋮----
def test_templates_are_responsive_portrait_9x16() -> None
⋮----
portrait = render_template(
⋮----
landscape = render_template(
⋮----
html_content = render_template(
output = tmp_path / "kpi_portrait.webm"
probe = render_html_alpha_webm(
⋮----
frame = _extract_png_rgba(output, 0.5, tmp_path)
⋮----
def test_template_escapes_xss_text() -> None
⋮----
def test_graphic_spec_validation() -> None
⋮----
spec = MotionGraphicSpec(
⋮----
"nope",  # type: ignore[arg-type]
⋮----
def test_perspective_presets() -> None
⋮----
left = perspective_preset_corners("tilt_left")
right = perspective_preset_corners("tilt_right")
⋮----
custom = Perspective25DSpec(preset="custom", corners=left)
⋮----
ffmpeg = find_ffmpeg()
raw = tmp_path / f"alpha-{seconds:.2f}.png"
⋮----
def test_render_html_alpha_webm_real_browser(tmp_path: Path) -> None
⋮----
output = tmp_path / "kpi.webm"
⋮----
# ffprobe reports yuv420p + alpha_mode=1 for VP9a; alpha is
# verified by decoding with libvpx in _extract_png_rgba below
⋮----
early = _extract_png_rgba(output, 0.2, tmp_path)
late = _extract_png_rgba(output, 1.2, tmp_path)
⋮----
diff = np.abs(
⋮----
def _make_blue_video(path: Path) -> Path
⋮----
def test_extract_frames_real_mp4_without_vsync(tmp_path: Path) -> None
⋮----
video = _make_blue_video(tmp_path / "extract.mp4")
frames_dir = tmp_path / "frames"
frames = subject_matte._extract_frames(
⋮----
def test_foreground_matte_with_segment_fn(tmp_path: Path) -> None
⋮----
video = _make_blue_video(tmp_path / "presenter.mp4")
⋮----
def segment(frame: np.ndarray) -> np.ndarray
⋮----
mask = np.zeros(frame.shape[:2], dtype=np.uint8)
⋮----
output = tmp_path / "foreground.webm"
probe = render_foreground_alpha_webm(
⋮----
frame = _extract_png_rgba(output, 0.2, tmp_path)
⋮----
video = _make_blue_video(tmp_path / "presenter_cap.mp4")
seen_frames: list[int] = []
⋮----
events: list[tuple[int, int, str]] = []
⋮----
def failing_callback(_current: int, _total: int, _message: str) -> None
⋮----
fallback_probe = render_foreground_alpha_webm(
⋮----
video = _make_blue_video(tmp_path / "presenter2.mp4")
⋮----
def test_matte_timeout_slow_segment_fn(tmp_path: Path) -> None
⋮----
video = _make_blue_video(tmp_path / "slow_presenter.mp4")
⋮----
def slow_segment(frame: np.ndarray) -> np.ndarray
⋮----
started = time.monotonic()
⋮----
video = _make_blue_video(tmp_path / "init_presenter.mp4")
# The rembg session now runs in a killable subprocess worker, so
# the fake must be importable by that subprocess via PYTHONPATH.
fake_dir = tmp_path / "fake_rembg_pkg"
⋮----
path = tmp_path / "big_presenter.mp4"
⋮----
seen_shapes: list[tuple[int, ...]] = []
⋮----
output = tmp_path / "big_foreground.webm"
⋮----
def test_motion_render_timeout_is_fast_and_typed(tmp_path: Path) -> None
⋮----
def test_matte_health_check_never_downloads() -> None
⋮----
payload = matte_health_check(smoke_test=True)
⋮----
def test_camera_fx_keyframes_shapes() -> None
⋮----
def widths(effect: str) -> list[int]
⋮----
effect,  # type: ignore[arg-type]
⋮----
zoom_in = widths("zoom_in")
⋮----
zoom_out = widths("zoom_out")
⋮----
punch_in = widths("punch_in")
⋮----
punch_out = widths("punch_out")
⋮----
drift = build_camera_fx_keyframes(
⋮----
all_kfs = build_camera_fx_keyframes(
offsets = [int(item["frame_offset"]) for item in all_kfs]
⋮----
tokens = text.split()
share = 4.0 / len(tokens)
⋮----
def test_suggest_camera_fx_rules_and_broll_avoidance() -> None
⋮----
transcript = _fx_transcript(
broll = _broll_manifest(
⋮----
suggestions = suggest_camera_fx(
⋮----
by_start = {round(item.start_sec): item.effect for item in suggestions}
⋮----
pivot = next(item for item in suggestions if item.start_sec == 40.0)
⋮----
def test_suggest_camera_fx_all_broll_covered_returns_empty() -> None
⋮----
broll = _broll_manifest([(0.0, 12.0, True)])
⋮----
def test_suggest_camera_fx_ignores_generic_continuous_speech() -> None
⋮----
specs = [
⋮----
transcript = _fx_transcript(specs, duration=210.0)
⋮----
suggestions = suggest_camera_fx(transcript)
⋮----
effects = [item.effect for item in suggestions]
⋮----
def test_suggest_camera_fx_ignores_isolated_number_without_unit() -> None
⋮----
def test_suggest_camera_fx_avoids_motion_manifest_windows() -> None
⋮----
motion = _broll_manifest([(40.0, 44.0, True)]).model_copy(
⋮----
suggestions = suggest_camera_fx(transcript, motion_manifest=motion)
⋮----
starts = {round(item.start_sec) for item in suggestions}
⋮----
def test_compute_min_readable_duration_floors_and_cap() -> None
⋮----
rows = [
table = compute_min_readable_duration(
⋮----
many_words = " ".join(["palavra"] * 40)
⋮----
def test_no_template_font_below_readable_floor() -> None
⋮----
all_params = {**_VALID_PARAMS, **_NEW_TEMPLATE_PARAMS}
⋮----
name,  # type: ignore[arg-type]
⋮----
css_sizes = [
svg_sizes = [
⋮----
def test_motion_placement_prerendered_webm_without_template() -> None
⋮----
placement = MotionPlacement(
⋮----
video = _make_blue_video(tmp_path / "preflight.mp4")
⋮----
video = _make_blue_video(tmp_path / "worker_slow.mp4")
fake_dir = tmp_path / "fake_rembg_slow"
⋮----
output = tmp_path / "capped.webm"
⋮----
_NEW_TEMPLATE_PARAMS: dict[str, dict] = {
⋮----
def test_twelve_templates_listed_and_rendered() -> None
⋮----
listed = {item["name"]: item for item in list_templates()}
⋮----
def test_new_templates_escape_xss() -> None
⋮----
payload = "<script>alert(1)</script>"
cases = {
⋮----
def test_new_template_param_validation() -> None
⋮----
themed = render_template(
⋮----
custom = tmp_path / "tema.json"
⋮----
by_path = render_template(
⋮----
explicit = render_template(
⋮----
def test_template_portrait_layout() -> None
⋮----
def test_new_camera_fx_effects_keyframes() -> None
⋮----
jump = build_camera_fx_keyframes(
⋮----
snap_in = build_camera_fx_keyframes(
⋮----
snap_out = build_camera_fx_keyframes(
⋮----
micro = build_camera_fx_keyframes(
⋮----
launches = {"count": 0}
original_launch = __import__(
⋮----
def counting_launch(playwright, executable, *args, **kwargs)
⋮----
dest = tmp_path / f"shared{index}.webm"
⋮----
@pytest.mark.integration
def test_new_template_real_render_has_alpha(tmp_path: Path) -> None
⋮----
output = tmp_path / f"{name}.webm"
⋮----
async def _run() -> list[Path]
⋮----
outputs: list[Path] = []
⋮----
dest = tmp_path / f"async{index}.webm"
⋮----
outputs = asyncio.run(_run())
⋮----
def test_isolated_render_real_alpha(tmp_path: Path) -> None
⋮----
dest = tmp_path / "isolated.webm"
probe = render_html_alpha_webm_isolated(
⋮----
def test_render_template_rejects_nan_and_inf_values() -> None
⋮----
line_html = render_template(
⋮----
donut_html = render_template(
⋮----
def test_suggest_camera_fx_snaps_to_v1_cut() -> None
⋮----
def _sentence(sid: int, start: float, end: float, text: str)
⋮----
words = text.split()
step = (end - start) / len(words)
⋮----
transcript = EditedTranscript(
clips = [
base = BaseTimeline(
⋮----
def test_snap_to_v1_boundaries_rejects_blocked_and_shrink() -> None
⋮----
def _clip(start_frame: int, duration: int)
⋮----
base = SimpleNamespace(
blocked = [
snapped = _snap_to_v1_boundaries(
# Snapping start to the 10.0 cut would intersect the blocked
# window, so the original edge is kept.
⋮----
shrinking = [
snapped2 = _snap_to_v1_boundaries(
# Either snap would shrink below 1.0 s: keep original edges.
⋮----
beyond = [
snapped3 = _snap_to_v1_boundaries(
⋮----
free = [
snapped4 = _snap_to_v1_boundaries(
⋮----
def test_quote_card_long_quote_no_overlap_or_header() -> None
⋮----
quote = " ".join(["palavra"] * 30)
⋮----
# Decorative quote glyph is its own block, never absolute.
mark_block = html_content.split(".quote-mark", 1)[1].split("}", 1)[0]
⋮----
# 239-char quote truncates at a word boundary with ellipsis
# and shrinks the font tier.
⋮----
over = render_template(
⋮----
out = tmp_path / f"{template}.webm"
⋮----
def test_technical_templates_render_and_escape() -> None
⋮----
code_html = render_template(
⋮----
flow_html = render_template(
⋮----
def test_terminal_command_webm_has_alpha(tmp_path: Path) -> None
⋮----
output = tmp_path / "terminal.webm"
⋮----
def test_camera_fx_hard_cut_curves() -> None
⋮----
def scales(effect: str, frames: int = 90)
⋮----
kfs = build_camera_fx_keyframes(
⋮----
drop_in = scales("drop_in")
⋮----
drop_out = scales("drop_out")
⋮----
combo_in = scales("drop_in_slow_zoom_out")
⋮----
combo_out = scales("slow_zoom_in_drop_out")
⋮----
tiny = scales("drop_out", frames=2)
offsets = [offset for offset, _s in tiny]
⋮----
def test_suggest_camera_fx_hybrid_fills_without_repeat() -> None
⋮----
sentences = []
⋮----
start = index * 5.0
⋮----
broll = StageManifest(
allowed = [
⋮----
allowed_effects=allowed,  # type: ignore[arg-type]
⋮----
def test_suggest_camera_fx_hybrid_spoken_text_and_allow_cadence_fill() -> None
⋮----
transcript = _fx_transcript(specs, duration=120.0)
⋮----
sentence_texts = {sentence.text for sentence in transcript.sentences}
⋮----
disabled = suggest_camera_fx(
⋮----
sparse = _fx_transcript(
sparse_suggestions = suggest_camera_fx(
⋮----
def test_placement_duration_sec_derives_end() -> None
⋮----
real_launch = renderer_module._launch_browser
⋮----
def counting_launch(*args, **kwargs)
⋮----
jobs = []
⋮----
events: list[dict] = []
⋮----
kinds = [event["type"] for event in events]
⋮----
def test_suggest_camera_fx_avoids_occupancy_windows() -> None
⋮----
occupancy = TimelineOccupancy(
⋮----
starts = [round(item.start_sec) for item in suggestions]
⋮----
def test_all_templates_dock_classes_and_contrast() -> None
⋮----
entries = list_templates()
⋮----
name = entry["name"]
params = entry["example_params"]
right = render_template(
⋮----
bottom = render_template(
⋮----
auto = render_template(
⋮----
output = tmp_path / f"{name}_dock.webm"
⋮----
alpha = frame[:, :, 3]
⋮----
face_rect = alpha[180:680, 720:1140]
⋮----
def test_motion_placement_template_kind_coercion() -> None
⋮----
coerced = MotionPlacement(
⋮----
kind="lower_third",  # type: ignore[arg-type]
⋮----
kind="invalido",  # type: ignore[arg-type]
⋮----
def test_text_behind_sign_breaks_long_text_balanced() -> None
⋮----
long_text = "Uma frase bem longa para o letreiro"
html = _text_behind_sign(long_text)
⋮----
left_text = left.rsplit(">", 1)[-1]
right_text = right
⋮----
short_html = _text_behind_sign("Oi")
⋮----
rendered = render_template(
⋮----
params_html = _text_behind_sign(
````

## File: vf-motion/AGENTS.md
````markdown
# vf-motion v1.18.0 — Web Animation Kdenlive-first

Você opera o `vf-motion` via MCP. Trabalhe sobre `job_state.json` +
`edited_transcript.json` (modo `2b`) e **não gere MP4** no fluxo normal.

## Pergunta única no início
Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso, quais
gráficos/efeitos entram (template, 2.5D, texto atrás), janelas e mídia
local para perspectiva.

## Fluxo obrigatório

1. `motion_health` (`smoke_matte=True` opcional, sem baixar pesos):
   confira FFmpeg/ffprobe, `melt_ok`, NVENC, browser local, Playwright,
   extra `[matte]`, cache do modelo e `frei0r.c0rners`.
2. `motion_templates`: escolha entre os 16 templates (`kpi_counter`,
   `bar_chart`, `lower_third`, `news_card`, `kinetic_title`, `callout_box`,
   `line_chart`, `donut_chart`, `comparison_table`, `timeline_steps`,
   `quote_card`, `bullet_checklist`, `code_block`, `terminal_command`,
   `architecture_flow`, `prompt_card`), com `theme`/`theme_path` de
   `BrandTheme` (`bernardes_ai`, `canal_principal`, `default`); perfil herdado do `JobState.channel_profile` e `motion_locate_phrase`.
3. `motion_render_graphic` (opcional): gere só o asset WebM VP9 com alfa
   real a partir de template + params (deadline proporcional, sem travar).
   `motion_capture_web_scroll`: capture uma página rolando para MP4.
   `motion_suggest_camera_fx`: sugira efeitos de câmera na V1 só em
   ênfases semânticas reais (hook, pivô, métrica com unidade, pergunta,
   fechamento), desviando de B-roll, WebMs, gráficos V3/V4 e tela (ocupação total);
   `spoken_text` sempre traz a fala real da janela e `allow_cadence_fill=False`
   suprime preenchimentos periódicos.
4. `motion_apply` (`background=True` + polling `motion_status`/`motion_cancel` para lotes longos; snapshot `motion_apply_result.json` ao vivo com `current_item`/`eta_sec`/`matte_progress` separado): `camera_fx` e `perspective_25d` rodam primeiro; matte `text_behind` roda em thread (1 worker) em paralelo com `render_html_alpha_batch`; aplique itens ao envelope cumulativo:
   - `kind="graphic"` (ou `kind=<template>` normalizado para `kind="graphic", template=<valor>`; conflito explícito com `template` falha): Web Animation transparente (`z_hint=20`, sobre V1;
     `screen_zone` + anticolisão com legendas via `--vf-bottom-safe`; renders idênticos reusam cache por hash SHA-256 (`assets/motion/.<id>.hash`, `meta["cached"]`) sem re-renderizar;
     `asset_id` é opcional (auto `g01`/`persp01`/`tb01`), `anchor_text`
     sincroniza o início à palavra falada, `enforce_reading_time=True`
     garante o tempo mínimo de leitura sem invadir B-roll em `V2` (`motion_reading_time_extended:<id>:<orig>-><new>` quando estende) e `local_path` de `.webm` com alfa
     é reusado sem re-renderizar; `allow_broll_overlap` vai para a meta);
   - `kind="perspective_25d"`: mídia com `corners` 2.5D (`z_hint=15`),
     polida por padrão (`polish=True`: PNG emoldurado + `qtblend` suave);
   - `kind="web_scroll"`: captura rolando (`url`, `z_hint=20`);
   - `kind="text_behind"`: letreiro (`z_hint=20`, texto >14 chars em até 2 linhas balanceadas com `<br>`, `max-width: 78vw`, `line-height: 0.94`) + apresentador recortado
     com alfa (`z_hint=30`) — janela ≤ 8 s, exige `[matte]`; matte padrão
     ≤ 15 fps preservando duração em thread paralela ao lote HTML com `matte_progress`; `matte_timeout_sec` (> 0) configura o timeout
     separado de `per_item_timeout_sec`; `fallback_on_matte_error=True`
     mantém só o letreiro com alfa real e warning explícito em
     `ValueError`/`CoreMediaError`/`OSError` sem abortar o lote;
   - `kind="camera_fx"`: movimento de câmera na V1 (`effect` = `zoom_in`,
     `zoom_out`, `punch_in`, `punch_out`, `drift_pan`, `jump_punch_in`,
     `snap_zoom_in`, `snap_zoom_out`, `micro_drift`, `drop_in`, `drop_out`, `drop_in_slow_zoom_out`, `slow_zoom_in_drop_out`) via
     `meta["v1_camera_fx"]`, sem asset próprio (`dock` face-safe: `auto` nunca cobre o rosto; `center` só explícito; gravação de tela usa borda não intrusiva `bottom`/`top_left` sem warning falso; `screen_zone` sincroniza com o dock resolvido).
5. Confira `kdenlive_path`, `manifest_path`, `review_motion.html`,
   `job_state_path` e as contagens no retorno.
6. Só gere MP4 se o usuário pedir: `motion_render` (`preview`/`final`).
## Regras

- **Nunca** chame `motion_render` no fluxo normal; `2b` não cria `.mp4`.
- `motion_apply` preserva `cut`/`captions`/`broll`/`audio` no `job_state.json` e valida itens dentro do `BaseTimeline`.
- Templates são 100% offline (zero CDN) e renderizam frame a frame pelo relógio `__vfSetTime` no Edge/Chrome local — sem baixar Chromium extra.
- Preserve `opencode.json` local; nunca altere o config global.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre paths gerados, itens aplicados e se o render foi opt-in.
````

## File: vf-motion/instalar_vf_motion.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-motion v1.18.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-motion/preparar_pasta_vf_motion.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-motion v1.18.0 - wrapper do preparador unificado vf-studio
if not exist "%ROOT%\preparar_pasta_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\preparar_pasta_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-motion/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-motion"
version = "1.18.0"
description = "Web Animation alpha graphics and Kdenlive motion for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "numpy>=1.26",
    "pillow>=10",
    "playwright>=1.48",
    "pydantic>=2.8",
    "vf-core",
]

[project.optional-dependencies]
matte = [
    "onnxruntime>=1.19",
    "rembg>=2.0",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-motion = "vf_motion.cli:main"
vf-motion-mcp = "vf_motion.mcp_server:main"

[tool.uv.sources]
vf-core = { path = "../vf-core", editable = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_motion"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_motion/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that require melt or long media jobs",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_motion"]
````

## File: vf-motion/README.md
````markdown
# vf-motion v1.18.0

Gráficos Web Animation com alfa real, perspectiva 2.5D e Texto Atrás do
Apresentador, compilados cumulativamente no `.kdenlive` em modo
Kdenlive-first (`2b`, sem MP4 intermediário).

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core`, `vf-cut`, `vf-captions`,
`vf-broll`, `vf-audio`, `vf-shorts` e `vf-motion`, valida os pacotes e
registra os MCPs.

1. No Windows, execute `instalar_vf_studio.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Edicao\MeuProjeto"
   ```

O render de templates usa o Edge/Chrome já instalado via Playwright (sem
baixar Chromium). O recorte de apresentador é opcional:
`uv sync --extra matte` instala `rembg`/`onnxruntime`.

## CLI

```bash
vf-motion health
vf-motion templates
vf-motion render-graphic --output-dir ./motion --template kpi_counter \
  --params '{"value_to": 42, "label": "receita"}' --name kpi_01
vf-motion apply --output-dir ./motion \
  --job-state ./work/job_state.json --items ./items.json \
  --matte-timeout 240
vf-motion render ./motion/projeto_motion.kdenlive ./motion/preview.mp4 --mode preview
```

`apply` **não** gera MP4. `render` é sempre opt-in e usa `melt`.

## MCP (5 tools)

- `motion_health` — FFmpeg, melt, NVENC, browser, Playwright e matte.
- `motion_templates` — os 16 templates com parâmetros e exemplos.
- `motion_render_graphic` — gera um WebM VP9 transparente isolado.
- `motion_apply` — gráficos V3, 2.5D e texto atrás (V3+V4) no envelope,
  com cache de WebMs por hash de conteúdo (re-render só quando
  template/params/duração/tema mudam), zero sobreposição entre
  gráficos (`V4` só para o presenter matte real) e alfa VP9a real
  verificado em todo WebM (`yuva420p` fail-closed);
  `asset_id` opcional (auto `g01`/`persp01`/`tb01`), `anchor_text`
  sincroniza à palavra falada, `enforce_reading_time` garante leitura
  mínima e `local_path` de WebM com alfa pré-renderizado é reusado sem
  re-renderizar; `matte_timeout_sec` (> 0) controla o timeout do matte
  separado de `per_item_timeout_sec`, o matte padrão roda até 15 fps
  preservando a duração e snapshots ao vivo (`motion_apply_result.json`)
  atualizam `current_item`/`eta_sec` desde o início de cada item.
- `motion_suggest_camera_fx` — sugere `camera_fx` na V1 (9 efeitos:
  `zoom_in`, `zoom_out`, `punch_in`, `punch_out`, `drift_pan`,
  `jump_punch_in`, `snap_zoom_in`, `snap_zoom_out`, `micro_drift`) somente
  em ênfases semânticas reais da fala (hook, pivô de contraste, métrica
  com unidade, pergunta direta, fechamento/CTA), desviando de B-roll e
  WebMs; toda sugestão carrega `spoken_text` real e `allow_cadence_fill=False`
  desliga os fills periódicos; aplicado via `kind="camera_fx"` no `motion_apply`.
- `motion_render` — render opt-in via `melt`.

## Efeitos

- Gráficos (16 templates: os 6 clássicos + `line_chart`, `donut_chart`,
  `comparison_table`, `timeline_steps`, `quote_card`,
  `bullet_checklist`, `code_block`, `terminal_command`,
  `architecture_flow`, `prompt_card`): WebM VP9 `yuva420p` com alfa real, renderizado
  frame a frame pelo relógio determinístico `__vfSetTime`, com tema de
  marca (`theme`/`theme_path` de `BrandTheme`) e sessão de browser
  reutilizada em applies com vários gráficos.
- 2.5D: presets `tilt_left`/`tilt_right` via `frei0r.c0rners`.
- Texto Atrás do Apresentador: letreiro atrás do apresentador recortado
  (janela ≤ 8 s) com máscara suavizada; matte padrão até 15 fps (duração
  preservada no WebM) e orçamento automático de timeout proporcional;
  `matte_timeout_sec` configurável; com `fallback_on_matte_error=True`,
  falhas de extração do matte (`ValueError`/`CoreMediaError`/`OSError`)
  preservam o letreiro com alfa real e não abortam o lote.
- Dock face-safe: `dock="auto"` nunca cobre o rosto; em gravação de tela
  usa bordas não intrusivas (`bottom`/`top_left`) sem warning falso.

## Correções v1.18.0

- `MotionPlacement(kind="<template>")` (ex.: `lower_third`) normaliza para
  `kind="graphic", template="<template>"`; conflito explícito com `template`
  continua falhando em `ValidationError`.
- Letreiro `text_behind` (e `kinetic_title`) quebra textos com mais de 14
  caracteres em até 2 linhas balanceadas (`<br>` no espaço mais próximo do
  centro, `max-width: 78vw`, `line-height: 0.94`).
- `motion_apply` executa `camera_fx` e `perspective_25d` primeiro, dispara o
  matte dos `text_behind` em `ThreadPoolExecutor(max_workers=1)` em paralelo
  ao lote `render_html_alpha_batch` e grava `matte_progress` separado no
  `motion_apply_result.json` sem congelar `items_completed`/`eta_sec`.
- `enforce_reading_time` não invade o início de um B-roll em `V2`
  (`broll_start - start >= 2.0`): limita `new_end = round(broll_start - 0.1, 3)`
  e registra `motion_reading_time_extended:<asset_id>:<orig>-><new>`.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
````

## File: vf-shorts/src/vf_shorts/__init__.py
````python
"""9:16 Shorts projects with face tracking and split-screen."""
⋮----
__version__ = "1.18.0"
````

## File: vf-shorts/tests/test_shorts_phase3_mcp_cli_setup.py
````python
ROOT = Path(__file__).resolve().parents[1]
⋮----
tokens = text.split()
share = (end - start) / len(tokens)
words = [
⋮----
def _shorts_job(tmp_path: Path) -> tuple[Path, Path]
⋮----
source = tmp_path / "source.mp4"
⋮----
texts = [
sentences = [
transcript = EditedTranscript(
transcript_path = tmp_path / "edited_transcript.json"
⋮----
clip = KdenliveClipItem(
base = BaseTimeline(
base_path = tmp_path / "base_timeline.json"
⋮----
job = JobState(
job_path = tmp_path / "job_state.json"
⋮----
def test_mcp_tools_registered_and_full_flow(tmp_path: Path) -> None
⋮----
output = tmp_path / "out"
⋮----
async def _run() -> tuple[dict, dict, dict]
⋮----
tools = await client.list_tools()
⋮----
health = await client.call_tool("shorts_health", {})
hooks = await client.call_tool(
created = await client.call_tool(
⋮----
report = validate_kdenlive_file(Path(created["kdenlive_path"]))
⋮----
def test_mcp_structured_errors(tmp_path: Path) -> None
⋮----
no_input = await client.call_tool(
no_hooks_input = await client.call_tool(
bad_bounds = await client.call_tool(
⋮----
def test_cli_health_and_suggest_subprocess(tmp_path: Path) -> None
⋮----
health = subprocess.run(
⋮----
health_payload = json.loads(health.stdout)
⋮----
suggest = subprocess.run(
⋮----
suggest_payload = json.loads(suggest.stdout)
⋮----
home = tmp_path / "home"
⋮----
target = tmp_path / "project"
⋮----
original_agents = "# existing vf-cut guide\n"
⋮----
config = {
⋮----
summary = setup_local.run(
⋮----
persisted = json.loads(
⋮----
entry = persisted["mcp"]["vf-shorts"]
⋮----
global_dir = home / ".config" / "opencode"
⋮----
def test_wrappers_agents_and_readme_contract() -> None
⋮----
install_wrapper = (ROOT / "instalar_vf_shorts.bat").read_text(
prepare_wrapper = (
agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
readme = (ROOT / "README.md").read_text(encoding="utf-8")
⋮----
payload = mcp_server.shorts_locate_phrase_impl(
⋮----
missing = mcp_server.shorts_locate_phrase_impl(
````

## File: vf-shorts/AGENTS.md
````markdown
# vf-shorts v1.18.0 — Shorts 9:16 Kdenlive-first

Você opera o `vf-shorts` via MCP. Trabalhe sobre `job_state.json` +
`edited_transcript.json` (modo `2b`) e **não gere MP4** no fluxo normal.

## Pergunta única no início

Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso, janela do
Short (`start_sec`/`end_sec`) ou gancho sugerido, layout (`full_face`,
`split_screen` ou `screen_speaker_split`) e mídia inferior/`bottom_media_path` quando aplicável.

## Fluxo obrigatório

1. `shorts_health`: confira FFmpeg/ffprobe, `melt_ok`, NVENC e OpenCV.
2. `shorts_suggest_hooks`/`shorts_locate_phrase`: peça 3–5 ganchos virais (25–55 s, frases
   completas, não sobrepostos; CTA no meio penaliza −2,5 e vídeos
   ≥180 s exigem 15 s entre hooks) com `recommended_layout` e score
   (`screen_speaker_split` quando o trecho menciona tela/código;
   `scene_map` expõe `has_face/pip_corner/screen_recording_ratio`,
   PiP de canto penaliza com `pip_corner_risk_...`; `screen_speaker_split` com rosto nos primeiros 2,5 s recebe bônus +0,35).
3. `shorts_create`: crie o projeto 9:16 do Short na própria pasta-envelope (internos em `_dados/`, só `short_XX.kdenlive` na raiz; cover-fill `qtblend` sem `avfilter.crop` no `full_face`):
   - fatia `BaseTimeline` + `EditedTranscript` (tempos de fonte preservados);
   - `layout="full_face"`: apresentador em tela cheia com face tracking
     multi-estágio (CLAHE `alt2`/`default`/`profile`/`upperbody` →
     `motion_centroid` → centrado) por segmentos-fonte, deadzone + EMA,
     ≤25 keyframes `qtblend`; retornos trazem `tracking_method`,
     `speaker_cx_median` e `warnings` (`face_tracking_fallback_centered`
     quando centrado); `speaker_x_hint` força `manual_hint`;
   - `layout="split_screen"` (loop de bottom em vídeo >3x avisa; `max_loop_repeats` trava): apresentador na metade superior e
     `bottom_media_path` preparado uma vez em `_dados/assets/broll/*.mkv` (1080x960) com
     cover + Ken Burns por `motion_index % 4`, `crop=None` e rect estático `0 960 1080 960 1.0`
     (zero tarjas/`avfilter.crop` em V2); sem `bottom_media_paths`, carrega automaticamente os B-rolls aprovados de `broll.json` do job pai (`applied_video_paths`/assets, nunca importa `vf_broll`); `bottom_fit_mode="blur_bg"` compõe fundo desfocado em proxy;
   - `layout="screen_speaker_split"`: close-up fechado no rosto do
     apresentador na metade superior V1 (`qtblend` puro sem crop) e a
     tela em zoom na inferior V2 (clipe pré-cortado 1080x960 longe da
     facecam; ou `bottom_media_path`); só adapta a `full_face` se
     `not is_screen_recording and has_face and not in_corner`, senão `fallback_pip`
     mantém apresentador em V1; retorna `adapted_non_screen_segments_count`/`pip_segments_count`; legenda recomendada `grande`/`lower_third` em todos os layouts;
   - `aligned_words.json` do `vf-cut` é fatiado para a pasta do Short e
     apontado em `JobState.cut_aligned_words_path` (reuso CTC nas legendas);
   - `scene_map.json` do job é reutilizado no tracking (sem re-rodar
     OpenCV) e cada Short ganha `SHORTS_UPLOAD.md` pronto para publicar;
   - `subtitle_ass_path` opcional embute o `.ass` 9:16 no envelope.
   - `faceless_broll` (Dark): sem V1, B-rolls 1080x1920 preparados em `.mkv` com cover + Ken Burns
     (`crop=None`, rect `0 0 1080 1920 1.0`); `bottom_media_paths` rotativos a cada 4–6 s; auto-descoberta de `broll.json` quando omitido.
4. Confira `kdenlive_path`, `job_state_path`, layout, janela e
   `face_points` no retorno.
5. Só gere MP4 se o usuário pedir: `shorts_render` (`preview`/`final`).

## Regras

- **Nunca** chame `shorts_render` no fluxo normal; `2b` não cria `.mp4`.
- Cada Short vive em `output_dir/<short_name>/` com base/transcript/job
  próprios fatiados — não altere o job original do vídeo longo.
- Rosto ausente mantém o último centro âncora (sem saltos); sem detecção,
  o cover fica centrado.
- Preserve `opencode.json` local; nunca altere o config global.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre o `.kdenlive` do Short, layout, janela fatiada e se
  o render foi opt-in.
````

## File: vf-shorts/instalar_vf_shorts.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-shorts v1.18.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-shorts/preparar_pasta_vf_shorts.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-shorts v1.18.0 - wrapper do preparador unificado vf-studio
if not exist "%ROOT%\preparar_pasta_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\preparar_pasta_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-shorts/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-shorts"
version = "1.18.0"
description = "9:16 Shorts projects with face tracking and split-screen for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "numpy>=1.26",
    "opencv-python-headless>=4.10,<5",
    "pillow>=10",
    "pydantic>=2.8",
    "vf-core",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-shorts = "vf_shorts.cli:main"
vf-shorts-mcp = "vf_shorts.mcp_server:main"

[tool.uv.sources]
vf-core = { path = "../vf-core", editable = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_shorts"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_shorts/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that require melt or long media jobs",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_shorts"]
````

## File: vf-shorts/README.md
````markdown
# vf-shorts v1.18.0

Projetos `.kdenlive` verticais 9:16 (Shorts) a partir do envelope do vídeo
longo, em modo Kdenlive-first (`2b`, sem MP4 intermediário).

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core`, `vf-cut`, `vf-captions`,
`vf-broll`, `vf-audio` e `vf-shorts`, valida os pacotes e registra os MCPs.

1. No Windows, execute `instalar_vf_studio.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Edicao\MeuProjeto"
   ```

## CLI

```bash
vf-shorts health
vf-shorts suggest-hooks --job-state ./work/job_state.json --max-hooks 5
vf-shorts create --output-dir ./shorts \
  --job-state ./work/job_state.json \
  --start 12 --end 52 --layout full_face --short-name short_01
vf-shorts create --output-dir ./shorts \
  --job-state ./work/job_state.json \
  --start 70 --end 110 --layout split_screen \
  --bottom-media ./broll/clipe.mp4 --subtitle ./shorts/short_02.ass \
  --short-name short_02
vf-shorts render ./shorts/short_01/short_01.kdenlive ./short_01.mp4 --mode preview
```

`create` **não** gera MP4. `render` é sempre opt-in e usa `melt`.
Em `split_screen`/`faceless_broll`, se `bottom_media_path`/`bottom_media_paths`
forem omitidos, os B-rolls aprovados são descobertos automaticamente no
`broll.json` do job pai (`meta.applied_video_paths` e assets aprovados,
lidos via `StageManifest` sem importar `vf_broll`).

## MCP (4 tools)

- `shorts_health` — FFmpeg, melt, NVENC, OpenCV e versões.
- `shorts_suggest_hooks` — ganchos virais com layout recomendado
  (`screen_speaker_split` quando o trecho menciona tela/código);
  trechos com CTA ("deixa o like", "seja membro"…) penalizam −2,5,
  vídeos ≥180 s mantêm ≥15 s entre hooks selecionados e hooks
  `screen_speaker_split` com rosto nos primeiros 2,5 s recebem +0,35.
- `shorts_create` — fatia timeline/transcript e compila o Short 9:16
  (cover-fill qtblend por segmento sem duplo-crop, envelope de áudio fatiado
  do job pai e internos em `_dados/`, só o `.kdenlive` na raiz)
  (avisa/trava loop excessivo de bottom em vídeo e recomenda
  `caption_size="grande"`/`caption_position="lower_third"` em todos os layouts).
- `shorts_render` — render opt-in via `melt`.

## Modos

- `full_face`: apresentador em tela cheia 9:16 seguindo o rosto rastreado
  (Haar OpenCV, deadzone + EMA, ≤25 keyframes `qtblend`).
- `split_screen`: apresentador recortado na metade superior; metade
  inferior com `bottom_media_path`/`bottom_media_paths` preparados uma
  vez em `_dados/assets/broll/*.mkv` (1080×960) com cover total + Ken
  Burns suave (`motion_index % 4`), `crop=None` e rect estático
  `0 960 1080 960 1.0` (zero tarjas pretas e zero `avfilter.crop` em V2).
  `bottom_fit_mode="blur_bg"` compõe fundo desfocado em proxy.
- `faceless_broll`: sem V1, B-rolls 1080×1920 preparados em `.mkv` com
  cover + Ken Burns, `crop=None` e rect estático `0 0 1080 1920 1.0`.
- `screen_speaker_split`: close-up fechado no rosto do apresentador na
  metade superior V1 (`qtblend` puro, sem `avfilter.crop`) e a tela em
  zoom na metade inferior V2 — clipes `.mkv` 1080×960 pré-cortados longe
  da facecam do canto (zero vazamento do apresentador), ou
  `bottom_media_path` explícito. Só segmentos genuinamente de câmera
  cheia (`not is_screen_recording and has_face and not in_corner`) viram
  `full_face`; os demais usam o `fallback_pip` mediano para manter o
  apresentador em V1 e a tela em V2. O retorno traz
  `adapted_non_screen_segments_count` (segmentos de câmera cheia
  adaptados) e `pip_segments_count` (segmentos espelhados em PiP/V2).
- Rosto nunca cortado na borda: nos layouts com `avfilter.crop`
  (`full_face`/`split_screen`), `compute_safe_face_crop` garante 100%
  da caixa facial (`bw`/`bh` do tracker) dentro do crop; no
  `screen_speaker_split` o close-up `qtblend` de V1 centraliza a caixa
  facial. `aligned_words.json` do `vf-cut` é propagado ao Short para
  reuso CTC nas legendas.
- Cada Short grava `<nome>_base_timeline.json`,
  `<nome>_edited_transcript.json`, `<nome>_job_state.json` e
  `<nome>.kdenlive` em `output_dir/<nome>/`.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
````

## File: recipes/teste_completo.md
````markdown
# Teste completo de todos os MCPs — `/teste-completo`

Receita canônica ativável no OpenCode: digite `/teste-completo` ou peça
*"faça um teste completo usando o vídeo na pasta raiz"*.

Objetivo: exercitar **todos os 6 MCPs instalados** (`vf-cut`,
`vf-captions`, `vf-broll`, `vf-audio`, `vf-motion`, `vf-shorts`) sobre um
único vídeo, gerando **1 `.kdenlive` longo final unificado**
(`<stem>_final.kdenlive`, com decupagem + >= 1 vídeo e 1 imagem de
B-roll a cada 45 s + áudio nivelado/ducked/SFX + motion + legendas smart
alinhadas; etapas intermediárias em `_dados/intermediarios/stages/`) **e 3 projetos
`.kdenlive` de 3 Shorts diferentes** (`short_01`, `short_02`,
`short_03`), sem nenhum `.mp4` automático.
Ao adicionar um MCP futuro ao `mcp_registry.json`, some a etapa dele aqui.

> **Pré-requisito `matte_ok`**: confira `matte_ok` no `motion_health`
> (`u2net_human_seg.onnx` **não** baixa implicitamente; se `false`,
> todo `text_behind` entra em modo letreiro fallback
> `matte_model_not_cached_sign_only_fallback`, sem baixar nada).

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Passo 0 — Descoberta do vídeo raiz

1. Liste arquivos de vídeo (`*.mp4`, `*.mkv`, `*.mov`) diretamente na pasta
   raiz do projeto. Ignore subpastas (`work/`, `teste_completo_out/`,
   `exports/`).
2. Se houver `0` vídeos: pare e avise o usuário.
3. Se houver `> 1`: liste-os e peça ao usuário escolher exatamente 1 antes de
   começar (única pergunta permitida nesta receita).
4. Se houver exatamente `1`: siga de forma autônoma até o final, sem novas
   perguntas.
5. Crie a subpasta `teste_completo_out/` e use-a como saída de todas as
   etapas. Guarde `<stem>` = nome do vídeo sem extensão.

## Etapa 1 — `vf-cut` (decupagem modo `2b`, sem MP4)


`cut_health(probe_aligner=True)` → `cut_analyze` (com auto-glossário
`sample_only=True` se o usuário não passou glossário; confira
`post_glossary_candidates` — já devolvidos pela amostra — e, havendo
termos novos, repita com `glossary=[...]`; **no máximo 2 passadas de ASR** no total: se `post_glossary_candidates == []`, **não repita o
ASR** e pare após a 1ª passada com glossário) → `cut_transcript`
paginado: repita com `offset=next_offset` até
`read_progress.complete == true` → `cut_plan` (resolver gates +
`verify_audio=True` até `verify_passed == true` e
`export_blocked == false` (1ª passada ~45–60 s; repetições
instantâneas via cache por `plan_signature` — `force_verify=True`
invalida; `auto_apply_safe_actions=True` aplica ações seguras
com rollback — rode `auto_apply_safe_actions=True` primeiro sem lista manual e
depois refine com `update_mode="merge"` + `add_*` (`add_trim_clips`/
`add_discard_clip_ids`)); com `align_scope="all_kept"` no
plano final, alinhando todos os clipes mantidos e populando o
`aligned_words.json` completo para `vf-captions` e `vf-shorts`; semântica unificada:
`update_mode="replace"` para a lista completa e
`update_mode="merge"` apenas com `add_*` (`add_trim_clips=[...]`,
`add_discard_clip_ids=[...]`) / `verify_audio=True` — merge sem
`add_*` falha fechado) → `cut_export(targets=["kdenlive"],
output_dir="teste_completo_out")` (grava o cumulativo em
`_dados/intermediarios/stages/<stem>_cut.kdenlive` e `<stem>_final.kdenlive`).
Passe `channel_profile` uma única vez no `cut_analyze`/`cut_export`
(gravado no `JobState` e herdado por todos os MCPs seguintes) e use
`cut_locate_phrase` para achar `clip_id`/`word_index` exatos em trims
cirúrgicos, sem paginar o JSON gigante. Havendo grafias residuais pontuais
do ASR, passe `text_corrections={...}` no `cut_export` (ex.:
`{"team minis": "Gemini"}`) para corrigir `text` e `words` sem 3ª passada
de Whisper.

Confira a criação de `*_job_state.json`, `*_base_timeline.json` e
`*_edited_transcript.json`, e `0` arquivos `.mp4` gerados nesta etapa.
Guarde o `job_state_path` retornado: ele alimenta todas as etapas seguintes.
Logo após o export, rode o mapa de cena uma única vez:

```bash
uv run --project <raiz>/vf-core vf-core scene-map <job_state_path>
```

Ele grava `scene_map.json` no barramento (rostos/tela por segmento),
alimentando `vf-broll`, `vf-motion` e `vf-shorts` sem re-varrer o vídeo.

## Etapa 2 — `vf-broll` (B-roll denso + Ken Burns + `_dados/revisao/review_broll.html`)


`broll_health` → `broll_suggest_slots(max_slots=0, density_sec=45.0, pair_video_and_image=True, pre_roll_sec=0.15)`
(alinhado à `anchor_word`: o B-roll entra 0,15 s **antes** da
palavra-chave — nunca antes do início da sentença — e sai depois
dela, com `covered_text` na janela; **sincronia B-roll**: `0.5 s` antes
da palavra-alvo é o ideal, máximo `1.0 s` antes; `variable_pacing=True`
dá durações de 2.5–5.5 s pelo arco da frase)
→ `broll_search_batch` em lote (1 cliente/catálogo, até 2 por slot;
`shared_cache_dir` compartilhado — default persistente entre
vídeos) e `source_mode="auto"` (todos os aprovados de
`~/.vf-studio/approved/broll` primeiro, completando online só o
necessário; ver `docs/MIDIA_APROVADA.md`) e `broll_search` buscando
em cascata pelo menos o suficiente para aplicar
**pelo menos 1 vídeo e 1 imagem para cada 45 segundos** do vídeo editado
(variedade de `zoom_in`,
`zoom_out`, `pan_left`, `pan_right`, `tilt_up`, `tilt_down`,
`diagonal_kb`, `slide_in_right`, `slide_in_bottom` com cover-crop
full-frame; mídia que
não preenche 16:9 usa `fit_mode="blur_bg"` no item — ou
`default_fit_mode` no apply — em vez de distorcer) → `broll_apply` com o
`job_state_path` atualizado, `avoid_screen_recording=True` e
`generate_review_html=True`, enviando cada
item por `candidate_id` puro (só `candidate_id` + `start_sec` +
`end_sec` são obrigatórios — ou posicione por frase com
`anchor_phrase` + `duration_sec`, resolvido via `locate_phrase`:
escolha as palavras no texto limpo e confirme os tempos com
`broll_locate_phrase`, sem matemática manual; título, licença e créditos são herdados
do `broll_catalog.json` da busca; os guias Kdenlive preservam
`query`/`provider` de cada item) e com
`fade_in_sec`/`fade_out_sec` **dentro de cada item**, nunca como
argumentos do apply. Limites duros da busca: vídeo `<= 40 MB` e
`<= 180 s` (pré-corte `.mkv` na aplicação); downloads novos ficam
em `broll_pool/` (nada de mídia solta na raiz da saída).

**Não** rode `broll_cleanup_unused` ainda: a limpeza dos downloads
não referenciados só acontece no fim (Etapa 7, após os Shorts), para
não apagar originais que o `_dados/revisao/review_broll.html` pode querer trocar.

Confira o `_dados/revisao/broll_candidates.html` do lote (top-3 por query com
preview, resolução e licença) para curadoria visual rápida, e o
`_dados/revisao/review_broll.html` (com a `anchor_word` destacada, as
palavras cobertas e o seletor de mídia alternativa por card; clipes
`slide_in_*` sem fade duplo), a
contagem vídeo+imagem por janela de 45 s
(meta `1+1 / 45 s`), avisos `broll_image_upscaled` quando houver, e
`0` `.mp4` gerados. Se o usuário rearranjar a revisão interativa
(Drag & Drop), reaplique com `broll_apply_review` (1 passo:
recompila, valida, atualiza `_dados/relatorios/CREDITS.md` e o dashboard) ou passando
`overrides_path` = `review_overrides.json` exportado no apply.

## Etapa 3 — `vf-motion` (compilação final unificada do vídeo longo)


`motion_health` (confira `matte_ok` — sempre igual a
`matte_health.ok`, **sem download implícito** de pesos; baixe o modelo
só com `allow_matte_download=True` explícito se quiser `text_behind`
real; com `matte_ok=false` e `text_behind` no projeto, rode
`baixar_assets.bat --fetch-matte` antes) →
`motion_suggest_camera_fx(mode="hybrid")` (só ênfases semânticas reais — hook,
pivô, métrica com unidade, pergunta, fechamento — desviando de
B-roll/WebMs e com snap às bordas reais da `V1`) →
`motion_apply` direto, de preferência `background=True` +
polling `motion_status(output_dir)` a cada 10–15 s (~12–15 s/gráfico,
~3–5 min no lote completo com browser persistente; progresso/ETA incremental em
`_dados/state/motion_apply_result.json`) (**pelo menos 5 animações HTML distintas**
distribuídas ao longo do vídeo inteiro — `lower_third`,
`kpi_counter`, `line_chart` ou `bar_chart`, `comparison_table`,
`timeline_steps` ou `bullet_checklist` ou `quote_card` —
opcionalmente com `theme="bernardes_ai"`; **sem**
`motion_render_graphic` duplicado separadamente: cada placement
traz `anchor_text` exato da fala sincronizada,
`enforce_reading_time=True`, `asset_id` opcional e pode reusar
`local_path` de `.webm` pré-renderizado com alfa sem
re-renderizar) sem
`project_name` (default) e `generate_review_html=True`, incluindo
`camera_fx` na V1 (efeitos `zoom_in`, `zoom_out`, `punch_in`,
`punch_out`, `drift_pan`, `jump_punch_in`, `snap_zoom_in`,
`snap_zoom_out`, `micro_drift` combinados a partir das sugestões),
`>= 1` gráfico Web Animation em `V3`, `1` efeito `perspective_25d`
polido (PNG emoldurado + `qtblend` suave, `polish=True`) e
(se `[matte]` disponível) `1` efeito `text_behind` sincronizado pelos
segmentos-fonte da decupagem, com `fallback_on_matte_error=True` para
o letreiro nunca travar o fluxo.

**Pré-voo `scene_map` (obrigatório)**: antes de escolher a janela
do `text_behind`, confira o `scene_map.json` do job e só use
janelas com `has_face && !is_screen_recording && !in_corner`
(nunca sobre gravação de tela nem PiP de canto — o pipeline emite
`text_behind_segment_not_presenter_face` e força o letreiro para
baixo/canto nesses casos). Os gráficos dockam face-safe
(`dock="auto"` nunca cobre o rosto; `center` só explícito).

Isto atualiza **1 único arquivo `.kdenlive` final**
(`teste_completo_out/<stem>_final.kdenlive`, estágios em
`_dados/intermediarios/stages/<stem>_motion.kdenlive`) contendo tudo junto no mesmo projeto,
com o retorno persistido em `_dados/state/motion_apply_result.json` (`status`/
`items_status` incrementais, warnings, contagens e caminhos — mesmo
se a sessão cair no meio — e `has_alpha == true` obrigatório em
todo `.webm` (alfa real VP9a verificado fail-closed:
`motion_webm_missing_alpha` reprova; **proibido**
`allow_broll_overlap=true` como contorno — sobreposição se corrige
cortando, movendo ou descartando, nunca autorizando manualmente):
decupagem (`V1`/`A1`), B-rolls vídeo+imagem (`V2`), motion (`V3`/`V4`),
áudio nivelado/ducked/SFX (`A1`/`A2`/`A3`) e legendas smart alinhadas
(`.ass`). Confira o `_dados/revisao/review_motion.html` e `0` `.mp4` gerados.

## Etapa 4 — `vf-audio` (A1 `-16 LUFS` + A2 ducking + A3 SFX)


`audio_health` → `audio_suggest_cues(max_sfx=4)` (lê os manifestos
`broll` + `motion` do job; SFX **básicos** — `whoosh`, `click`,
`pop`, `hit` — só em mudanças reais na tela, com `gain_db` sutil
de `-20` a `-14 dB`; com manifestos visuais, zero cue em midpoint) →
`audio_search_batch` em **1 chamada paralela** (`max_workers=4`, música +
categorias SFX no mesmo lote) com `source_mode="auto"` buscando `1` trilha
`kind="music"` com `allow_vocals=False` e `allow_attribution=True`
(aprovados exclusivos se `~/.vf-studio/approved/{sfx,music}` tiver
arquivos — zero HTTP; senão online, com trim de pico para `whoosh`
de 3,5–12 s)
(música/SFX CC-BY entram com crédito; `shared_cache_dir` opcional) e `min_duration_sec=60`
(sem voz; playlist `music_tracks` com 2 trilhas + `crossfade_sec`
se disponíveis) e `>= 3` efeitos
`kind="sfx"` sem voz falada (bloqueio anti-pronúncia da cascata
free/keyless/local, zero síntese procedural) → `audio_apply` com o
`job_state_path` atualizado, `dialogue_mode="auto"`,
`normalize_dialogue=True`, `dialogue_target_lufs=-16.0`,
`voice_polish="clean"`, `ducking_mode="tight_adaptive"` e
`generate_review_html=True`, referenciando música e SFX por
`candidate_id` do `audio_catalog.json` (downloads em `audio_pool/`;
itens SFX com schema `at_sec`/`max_duration_sec`/`category`/`gain_db`
e `align_peak=True` (pico alinhado ao corte); varie os arquivos
de SFX por categoria — nunca repita o mesmo clique 3× seguidos
(o apply emite `audio_sfx_repeated_same_file`);
a limpeza `audio_cleanup_unused` só roda no fim, na Etapa 7).
Os ganhos e o loop da cama vão
**dentro do item de música** (`loop`, `base_gain_db` e `duck_gain_db`
de cada item), nunca como argumentos do apply.

Confira o `_dados/revisao/review_audio.html`, o `dialogue_mode_used` (track_gain ou
normalized_wav com `dialogue_a1_norm.wav`), `true_peak_dbtp`/
`effective_lufs`/`target_reached` (atenção ao warning
`dialogue_lufs_target_not_reached`) e `0` `.mp4` gerados.

## Etapa 5 — `vf-captions` (smart captions + anticolisão V2/V3)


`captions_health` → `captions_presets` → `captions_suggest_smart` →
`captions_generate` usando `job_state_path` da Etapa 1
(o modo `smart` lê o `dialogue_a1_norm.wav` da Etapa 4 e os
manifestos `broll` (Etapa 2) + `motion` (Etapa 3) do job como
janelas bloqueadas/suaves: zero legenda sobre WebM/B-roll e
zero legenda travada; `captions_ass` sai com
`provider/license="generated"`),
(opcionalmente `channel_profile="bernardes_ai"` ou
`"canal_principal"` no início para herdar tema/preset do canal),
`caption_mode="smart"`, `smart_max_moments=0` (auto-escala 12–22% em
vídeos longos), `smart_hook_preset="opus_punch"`,
`style_rotation=["editorial_gold", "cyber_neon", "cinema_pill", "mono_terminal", "opus_punch"]`
(os 5 estilos alternam ciclicamente nos momentos do corpo; o gancho
mantém o preset do hook), `preset="editorial_gold"` (base),
`highlight_mode="active_word"`,
`caption_size="media"`, `caption_position="bottom"` (padrão
definitivo de vídeo longo 16:9), `tail_linger_sec=0.22`,
`min_last_word_sec=0.22`, `align_words="auto"`
(reusa `aligned_words.json` do `vf-cut` quando presente) e
`text_corrections` se necessário (ex.: `{"team minis": "Gemini"}`) e,
opcionalmente, `theme="bernardes_ai"` (ou `"canal_principal"`) para
herdar cor ativa e fonte do `BrandTheme` em todos os estilos.

Confira `selected_moments` (gancho `is_hook` nos primeiros 30 s, nenhum
terminando em conector suspenso), `range_presets`, o status do
alinhamento (`alignment_applied`/`alignment_reason`/
`reused_cut_alignments`/`reuse_reason`; confira
`reused_cut_alignments > 0` quando o `vf-cut` já alinhou) e ausência
de `.mp4`. As legendas passam pelo clamp acústico anti-travamento
sobre o áudio editado (nenhuma palavra fica presa após o fim da fala). Sem
`project_name`, grava `_dados/intermediarios/stages/<stem>_captions.kdenlive` +
`<stem>_final.kdenlive`.

## Etapa 6 — `vf-shorts` (3 projetos de Shorts diferentes)


`shorts_health` → `shorts_suggest_hooks(max_hooks=5)` → escolha **3
ganchos distintos** (sem terminar em conector suspenso) e chame
`shorts_create` 3 vezes com `generate_qa_sheet=True` (cada Short ganha
seu `qa_contact_sheet.png` vertical 9:16 para conferência visual):

- `short_01/short_01.kdenlive` com `layout="full_face"`
  (legendas `caption_size="grande"`, `caption_position="lower_third"`);
- `short_02/short_02.kdenlive` com `layout="split_screen"` **sem**
  `bottom_media_paths`: o `shorts_create(layout="split_screen")`
  reaproveita automaticamente os B-rolls aprovados do `broll.json` do
  `job_state` pai (sem montar caminhos manuais; `bottom_media_paths`
  explícito continua respeitado) e usa vários B-rolls distintos da
  Etapa 2 (evitando `short_bottom_media_excessive_loop`; legendas
  `caption_size="grande"`, `caption_position="lower_third"`) (`.mp4` ou
  `.mkv` pré-cortado são aceitos; `bottom_fit_mode="cover"`, metade
  inferior 100% preenchida com `avfilter.crop`);
- `short_03/short_03.kdenlive` com `layout="screen_speaker_split"`
  (V1 em close-up fechado no rosto do apresentador via `qtblend` puro,
  sem `avfilter.crop`; V2 com a tela em zoom em clipes `.mkv` 1080×960
  pré-cortados longe da facecam — zero vazamento do apresentador; com
  `bottom_media_path` explícito, `bottom_fit_mode="blur_bg"` compõe
  fundo desfocado quando a mídia inferior não for 16:9). Legendas com
  `caption_size="grande"`, `caption_position="lower_third"`.

Confira `tracking_method`/`warnings` de cada Short
(`face_tracking_fallback_centered` quando o rastreio cai no centro;
`speaker_x_hint` força `manual_hint`) e o diagnóstico
`segment_tracking` de cada segmento (`reason`, `mean_luma`,
`frames_decoded`, `suggested_speaker_x_hint`).

Para cada Short, rode `captions_generate(..., caption_mode="full",
preset="opus_punch", align_words="auto", caption_size="grande",
caption_position="lower_third")`
sobre o `job_state_path` daquele Short (`short_01`, `short_02` e
`short_03` usam `caption_size="grande"` e `caption_position="lower_third"`),
atualizando cada `short_0X.kdenlive` **no lugar**
(in-place, sem criar `<stem>_final.kdenlive` novo) com legendas 9:16.

**QA pós-legenda (obrigatório por Short)**: para cada um dos 3
Shorts, rode `vf-core qa-sheet` **depois** do `captions_generate`
e inspecione visualmente antes da Etapa 7 (6+ quadros cobrindo
início, meio e fim do Short, com as legendas visíveis):

```bash
uv run --project <raiz>/vf-core vf-core qa-sheet teste_completo_out/short_01/short_01.kdenlive --output-dir teste_completo_out/short_01 --job-state <job_state_short_01> --timeout 0
uv run --project <raiz>/vf-core vf-core qa-sheet teste_completo_out/short_02/short_02.kdenlive --output-dir teste_completo_out/short_02 --job-state <job_state_short_02> --timeout 0
uv run --project <raiz>/vf-core vf-core qa-sheet teste_completo_out/short_03/short_03.kdenlive --output-dir teste_completo_out/short_03 --job-state <job_state_short_03> --timeout 0
```

Se o vídeo for curto demais (< 90 s) para 3 janelas sem sobreposição,
gere quantas couberem e avise explicitamente quais faltaram.

## Etapa 7 — Validação final (`vf-core validate-project` + QA visual)


Se houve `broll_apply_review(..., refresh_downstream=True)` (ou
`vf-core refresh-downstream <job_state>`), áudio e legendas já
foram recalculados em cascata — confira `stale_stages` vazio no
`JobState`. Só agora, após os Shorts, rode `broll_cleanup_unused` e
`audio_cleanup_unused` (se ainda não rodaram) e a limpeza de cache
(`clean-cache`) abaixo.

Via CLI do `vf-core`, sem depender do binário no `PATH`:

```bash
uv run --project <raiz>/vf-core vf-core validate-project teste_completo_out/<stem>_final.kdenlive --job-state <job_state_path> --summary
uv run --project <raiz>/vf-core vf-core qa-sheet teste_completo_out/<stem>_final.kdenlive --output-dir teste_completo_out --job-state <job_state_path> --timeout 0
uv run --project <raiz>/vf-core vf-core youtube-pack teste_completo_out --job-state <job_state_path>
uv run --project <raiz>/vf-core vf-core extract-thumbnails teste_completo_out/<stem>_final.kdenlive teste_completo_out --job-state <job_state_path>
uv run --project <raiz>/vf-core vf-core dashboard teste_completo_out --job-state <job_state_path>
uv run --project <raiz>/vf-core vf-core clean-cache teste_completo_out
```

Confira `ok == true` e `attributions_complete == true` no relatório
(o `--summary` imprime só o resumo: contagens, atribuições e áudio),
mais `editorial_checks.motion_alpha_ok == true`,
`editorial_checks.v3_v4_graphic_overlaps == []` e
`editorial_checks.cross_stage_duplicate_sources == []`
de validação, a geração de
`_dados/relatorios/final_validation_report.json` e **`_dados/relatorios/CREDITS.md`** (tabela de
atribuições pronta para a descrição), além das imagens da contact
sheet de QA visual. Inspecione visualmente
`_dados/relatorios/thumbnails/thumbnails_sheet.png` e leia
`_dados/relatorios/YOUTUBE_UPLOAD.md` antes do relatório final.

## Etapa 8 — Relatório final (zero `.mp4` automático)


Entregue um resumo estruturado contendo:

- caminho do `.kdenlive` longo unificado (`<stem>_final.kdenlive`),
  contendo V1 com `camera_fx`/A1 (cortes), V2/V3/V4 (B-roll + motion),
  `.ass` smart alinhado, A1/A2/A3 de áudio, e os intermediários em
  `_dados/intermediarios/stages/`;
- caminhos dos 3 projetos de Shorts (`short_01`, `short_02`, `short_03`);
- caminhos de `_dados/revisao/review_broll.html`, `_dados/revisao/review_audio.html` e `_dados/revisao/review_motion.html`;
- caminhos de `_dados/relatorios/final_validation_report.json` e `_dados/relatorios/CREDITS.md`;
- caminho de `_dados/state/motion_apply_result.json` e os `qa_contact_sheet.png`
  dos Shorts (`short_01`/`short_02`/`short_03`) — **inspecione
  visualmente** os `qa_contact_sheet.png` (longo e Shorts, que
  amostram legendas) conferindo a legibilidade (`media` + `bottom`
  no vídeo longo e `grande` + `lower_third` nos Shorts) antes de
  fechar este relatório;
- tabela de licenças/atribuições de todos os assets usados;
- estatísticas: vídeos/imagens de B-roll aplicados vs. meta `1+1 / 45 s`,
  status do alinhamento CTC (`alignment_applied`/`alignment_reason`/
  `reused_cut_alignments`), modo de normalização da A1
  (`dialogue_mode_used`/`target_reached`), efeitos `camera_fx` na V1 e
  `tracking_method` de cada Short;
- pergunta única final oferecendo renderização opt-in via
  `motion_render` (`melt.exe`) apenas se o usuário pedir.

## Resiliência controlada

Se, em ambiente sem internet, `broll_search` ou `audio_search` retornar `0`
resultados online e não houver pasta local, reporte explicitamente qual
etapa ficou sem mídia externa, registre os `warnings` retornados e continue
as demais etapas sem inventar mídia procedural. Se o browser local ou o
extra `[matte]` estiverem ausentes, reporte as etapas de `vf-motion`
afetadas e siga com o restante.

## Organização final

Antes de organizar, rode `vf-core organize-output <pasta-de-saida> --dry-run`
para conferir `would_move`/`kept_root`/`protected_skipped`; **nunca** rode
`organize-output` na pasta raiz do workspace. Depois rode
`vf-core organize-output <pasta-de-saida>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png` (apresentador
centralizado nos Shorts) antes do relatório. Para o cache compartilhado,
`vf-cut reuse-or-status <video>` e `vf-core cache-status <video>` mostram o
reuso sem rodar Whisper de novo; rode `vf-core cache-prune <dir-do-cache>`
para expirar entradas antigas/excedentes do `_vf_cache/`.

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
````

## File: vf-broll/tests/test_broll_phase1_providers_and_motion.py
````python
ROOT = Path(__file__).resolve().parents[1]
_ALLOWED_THIRD_PARTY = {
⋮----
def _png_bytes(width: int, height: int) -> bytes
⋮----
buffer = BytesIO()
⋮----
def _write_png(path: Path, width: int, height: int) -> Path
⋮----
def _write_mp4(path: Path, *, seconds: float = 2.0) -> Path
⋮----
ffmpeg = find_ffmpeg()
⋮----
def test_broll_isolated_from_sibling_packages() -> None
⋮----
source_dir = Path(vf_broll.__file__).parent
⋮----
tree = ast.parse(path.read_text(encoding="utf-8"))
⋮----
modules: list[str] = []
⋮----
modules = [alias.name for alias in node.names]
⋮----
modules = [node.module]
⋮----
top = module.split(".", 1)[0]
⋮----
pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
⋮----
def test_contracts_and_placement_validation() -> None
⋮----
placement = BrollPlacement(
⋮----
slot = BrollSlotSuggestion(
⋮----
scaled_width = int(round(canvas_width * zoom_factor))
scaled_height = int(round(canvas_height * zoom_factor))
dx = scaled_width - canvas_width
dy = scaled_height - canvas_height
end = max(1, duration_frames - 1)
center_x = -dx // 2
center_y = -dy // 2
⋮----
keyframes = build_ken_burns_keyframes(
⋮----
motion,  # type: ignore[arg-type]
⋮----
expected = _expected_keyframes(
⋮----
parsed = KdenliveTransformKeyframe.model_validate(keyframe)
⋮----
def test_ken_burns_rejects_invalid_inputs() -> None
⋮----
"spin",  # type: ignore[arg-type]
⋮----
status = providers_status()
⋮----
image_bytes = _png_bytes(800, 600)
⋮----
def handler(request: httpx.Request) -> httpx.Response
⋮----
url = str(request.url)
⋮----
def test_local_media_dir_finds_real_files(tmp_path: Path) -> None
⋮----
media = tmp_path / "media"
⋮----
video = _write_mp4(media / "clipe.mp4")
⋮----
transport = httpx.MockTransport(
candidate = BrollCandidate(
downloaded = download_candidate(
path = Path(downloaded.local_path)
⋮----
corrupt = httpx.MockTransport(
⋮----
small = httpx.MockTransport(
⋮----
def test_archive_video_keyless_provider(tmp_path: Path) -> None
⋮----
video_bytes = _write_mp4(tmp_path / "src.mp4").read_bytes()
⋮----
def test_nasa_video_keyless_provider(tmp_path: Path) -> None
⋮----
seen: list[tuple[dict[str, str], dict[str, str]]] = []
⋮----
user_agent = headers.get("user-agent", "")
⋮----
def test_video_short_query_fallback(tmp_path: Path) -> None
⋮----
calls = {"openverse": 0}
⋮----
seen_page_sizes: list[int] = []
⋮----
results = []
⋮----
calls = {"head": 0, "get": 0}
⋮----
client = httpx.Client(transport=httpx.MockTransport(handler))
⋮----
def test_archive_video_over_180s_rejected(tmp_path: Path) -> None
⋮----
catalog = json.loads(
entry = catalog[candidates[0].candidate_id]
⋮----
image_bytes = _png_bytes(1280, 720)
⋮----
local = Path(candidates[0].local_path)
⋮----
root_media = [
⋮----
nasa_calls = {"count": 0}
⋮----
transport = httpx.MockTransport(handler)
⋮----
def test_local_video_below_960_rejected(tmp_path: Path) -> None
⋮----
small = media / "small.mp4"
⋮----
pings = {"count": 0}
⋮----
candidate = candidates[0]
⋮----
calls = {"api": 0}
transport = _coverr_handler(video_bytes, calls)
⋮----
def test_all_ten_motion_presets_cover_canvas() -> None
⋮----
motions = [
⋮----
offsets = [int(item["frame_offset"]) for item in keyframes]
⋮----
last = keyframes[-1]
⋮----
client_builds = {"count": 0}
original_build = providers_module._build_client
⋮----
def counting_build(transport=None)
⋮----
query = request.url.params.get("q", "")
⋮----
candidate = entry["items"][0]
⋮----
api_queries: list[str] = []
persist_calls = {"count": 0}
original_persist = providers_module._persist_catalog
⋮----
def counting_persist(output_dir, candidates)
⋮----
# Cross-query dedup: exactly one of alpha/beta claims the shared
# hit (batch workers race); the duplicate query mirrors the winner.
⋮----
def test_suggest_slots_variable_pacing_varies() -> None
⋮----
transcript = EditedTranscript(
slots = suggest_broll_slots(
⋮----
durations = [slot.end_sec - slot.start_sec for slot in slots]
⋮----
fixed = suggest_broll_slots(
⋮----
def test_anchor_word_sanitization_and_sentence_floor() -> None
⋮----
def _sentence(sid: int, start: float, specs: list[tuple[str, float, float]])
⋮----
first = _sentence(
picked = _pick_anchor_word(first)
⋮----
anchor_first = _sentence(
⋮----
by_anchor = {slot.anchor_word: slot for slot in slots}
⋮----
# Anchor is the first word: start never precedes the sentence.
city_slot = by_anchor["cidade"]
⋮----
banned = {"stock footage", "technology innovation", "abstract background"}
⋮----
def test_anchor_lead_half_second_on_long_sentence() -> None
⋮----
words = [
sentence = _Sentence(
⋮----
slot = slots[0]
⋮----
def _openverse_handler(calls: dict | None = None, title_infix: str = "")
⋮----
def test_catalog_entries_carry_candidate_id(tmp_path: Path) -> None
⋮----
counts = {"pexels": 0}
lock = threading.Lock()
base_handler = _openverse_handler()
⋮----
queries = [f"tema{index} gato" for index in range(5)]
⋮----
# Without a breaker every query would retry pexels (>= 15 calls);
# the breaker opens after 3 failed invocations (<= 12 raw calls).
⋮----
# Cross-query dedup: the shared fallback candidate is
# claimed once; at least one slot proves the fallback.
⋮----
def test_search_batch_warnings_deduped_and_capped(tmp_path: Path) -> None
⋮----
results = [
⋮----
queries = [f"tema{index}" for index in range(5)]
⋮----
calls: dict = {}
transport = httpx.MockTransport(_openverse_handler(calls))
shared = tmp_path / "shared-cache"
⋮----
calls_after_first = calls.get("api", 0)
⋮----
calls = {"cdn": 0}
⋮----
shared = tmp_path / "shared"
⋮----
order = _provider_order("image", None)
⋮----
small_bytes = _png_bytes(1280, 720)
big_bytes = _png_bytes(1920, 1080)
⋮----
def _approved_dir(tmp_path: Path, names: list[str]) -> Path
⋮----
directory = tmp_path / "approved_broll"
⋮----
approved = _approved_dir(
calls = {"total": 0}
⋮----
all_items = [entry["items"][0] for entry in results]
⋮----
empty = tmp_path / "empty_approved"
⋮----
ids = [entry["items"][0].candidate_id for entry in results]
⋮----
shared_entry = next(
⋮----
approved = _approved_dir(tmp_path, ["a&b.png", "beta.png"])
⋮----
html_path = tmp_path / "out" / "broll_candidates.html"
⋮----
content = html_path.read_text(encoding="utf-8")
⋮----
seen_queries: list[str] = []
⋮----
def test_search_low_relevance_filtered(tmp_path: Path) -> None
⋮----
def _slots_transcript(duration: float, step: float)
⋮----
sentences = []
cursor = 0.0
index = 0
⋮----
end = min(duration, cursor + step)
⋮----
cursor = end
⋮----
def test_full_cover_slots_contiguous_no_cap() -> None
⋮----
transcript = _slots_transcript(660.0, 8.0)
⋮----
def test_sparse_slots_avoid_v1_camera_fx_windows() -> None
⋮----
transcript = _slots_transcript(60.0, 4.0)
occupancy = TimelineOccupancy(
⋮----
def _pixabay_handler(hits: list[dict], downloads: list[str])
⋮----
def _pixabay_hit(item_id: int, tags: str, **extra: object) -> dict
⋮----
hit: dict = {
⋮----
downloads: list[str] = []
hits = [
⋮----
transport = httpx.MockTransport(_pixabay_handler(hits, downloads))
output = tmp_path / "out"
⋮----
entry = catalog["pixabay-image-202"]
⋮----
hits = [_pixabay_hit(301, "robot, technology")]
downloads1: list[str] = []
⋮----
downloads2: list[str] = []
⋮----
video_bytes = _write_mp4(tmp_path / "source.mp4", seconds=1.0).read_bytes()
⋮----
def test_suggest_slots_min_two_seconds_near_half_end() -> None
⋮----
tokens = text.split()
share = (end - start) / max(1, len(tokens))
⋮----
slots = suggest_broll_slots(transcript, max_slots=0)
⋮----
short = _slots_transcript(1.5, 1.5)
short_slots = suggest_broll_slots(
⋮----
def test_queries_never_mix_portuguese_verbs_or_stopwords() -> None
⋮----
banned = {
⋮----
queries = _queries(phrase.split(), phrase)
⋮----
def test_queries_clean_abstract_translations() -> None
⋮----
forbidden = {
⋮----
abstract_terms = {
⋮----
queries = _queries([term], term)
⋮----
def test_suggest_slots_visual_english_queries_and_anchor() -> None
⋮----
def _write_rotated_mp4(path: Path) -> Path
⋮----
"""1280x720 MP4 whose tkhd matrix rotates it 90 degrees.

    ffmpeg 6.1 ignores ``rotate=90`` metadata on encode, so patch
    the first tkhd display matrix (what real phones carry).
    """
⋮----
payload = bytearray(path.read_bytes())
tkhd_at = payload.find(b"tkhd")
⋮----
version = payload[tkhd_at + 4]
matrix_at = (tkhd_at - 4) + (56 if version == 1 else 48)
⋮----
rotated = _write_rotated_mp4(media / "rodado.mp4")
probe = probe_media(rotated)
⋮----
def _word_at(text: str, start: float, end: float) -> EditedWord
⋮----
def test_anchor_fields_stays_inside_window() -> None
⋮----
def test_paired_slots_shift_around_screen_recording() -> None
⋮----
visuals = [
⋮----
start = index * 5.0
⋮----
scene_map = SceneMap(
slots = _paired_slots(
⋮----
def test_search_broll_cache_hit_persists_catalog(tmp_path: Path) -> None
⋮----
catalog_path = tmp_path / "out2" / "broll_catalog.json"
⋮----
catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
⋮----
used_ids: set[str] = set()
used_lock = _threading.Lock()
⋮----
# Same claimed ids: the cache hit must not re-return the used
# candidate (it falls through to the normal collect path).
⋮----
def test_candidates_html_dados_layout(tmp_path: Path) -> None
⋮----
entry = {
dados_out = tmp_path / "dados out"
⋮----
target = _candidates_html(dados_out, [entry])
⋮----
legacy_out = tmp_path / "legacy out"
⋮----
legacy_target = _candidates_html(legacy_out, [entry])
⋮----
out = tmp_path / "proj"
state = out / "_dados" / "state"
⋮----
merged = _load_broll_catalogs(out, out / "job_state.json")
⋮----
def test_queries_clean_new_mappings_and_rotating_fallback() -> None
⋮----
tool_queries = _queries(["ferramenta"], "ferramenta")
⋮----
model_queries = _queries(
⋮----
start = index * 10.0
text = "e o a de que em"
⋮----
step = 5.0 / len(tokens)
⋮----
slots = suggest_broll_slots(transcript, density_sec=45.0)
windows = sorted({int(slot.start_sec // 45.0) for slot in slots})
⋮----
fallback_by_window: dict[int, str] = {}
⋮----
query = slot.suggested_queries[0]
⋮----
ordered = [fallback_by_window[index] for index in range(4)]
⋮----
def test_suggest_slots_fill_pass_closes_window_after_occupancy() -> None
⋮----
def sentence(index: int) -> EditedSentence
⋮----
start = index * 9.0
text = f"cidade carro praia montanha radio numero {index}"
⋮----
step = 8.0 / len(tokens)
⋮----
window_slots = [
⋮----
ordered = sorted(window_slots, key=lambda item: item.start_sec)
⋮----
def test_suggest_slots_all_screen_window_warns_skipped() -> None
⋮----
text = "cidade carro praia montanha"
⋮----
step = 4.0 / len(tokens)
sentence = EditedSentence(
⋮----
warnings: list[str] = []
⋮----
query = "developer typing laptop code"
````

## File: vf-broll/tests/test_broll_phase2_kdenlive_e2e.py
````python
WIDTH = 1280
HEIGHT = 720
FPS = 30
⋮----
ffmpeg = find_ffmpeg()
⋮----
def _make_red_square_png(path: Path) -> Path
⋮----
image = Image.new("RGB", (1920, 1080), (0, 0, 0))
draw = ImageDraw.Draw(image)
⋮----
def _make_small_png(path: Path, color: tuple[int, int, int]) -> Path
⋮----
total_frames = int(round(duration_sec * FPS))
cut_frames = total_frames // cuts
clips = [
asset = KdenliveAsset(
⋮----
def _write_ass(path: Path) -> Path
⋮----
work = tmp_path / "job"
⋮----
base_path = work / "base_timeline.json"
⋮----
manifests: dict[str, str] = {}
completed = ["cut"]
⋮----
ass_path = _write_ass(work / "captions.ass")
captions_manifest = StageManifest(
captions_path = work / "manifests" / "captions.json"
⋮----
job = JobState(
job_path = work / "job_state.json"
⋮----
raw = tmp_path / f"frame-{seconds:.2f}.rgb"
⋮----
data = np.frombuffer(raw.read_bytes(), dtype=np.uint8)
⋮----
diff = np.abs(
⋮----
def test_suggest_broll_slots_contract() -> None
⋮----
words = text.split()
share = 4.0 / len(words)
edited_words = [
⋮----
transcript = EditedTranscript(
slots = suggest_broll_slots(
⋮----
unlimited = suggest_broll_slots(transcript, max_slots=0)
⋮----
stopwords_only = EditedTranscript(
filler = suggest_broll_slots(
⋮----
def test_apply_broll_validation_errors(tmp_path: Path) -> None
⋮----
video = _make_video(
job_path = _job_fixture(
image = _make_small_png(tmp_path / "ok.png", (200, 40, 40))
placement = {
⋮----
missing = dict(placement, local_path=str(tmp_path / "missing.png"))
⋮----
short_video = _make_video(
⋮----
def test_approved_false_and_overlap_tracks(tmp_path: Path) -> None
⋮----
rejected = _make_small_png(tmp_path / "rejected.png", (255, 0, 0))
first = _make_small_png(tmp_path / "first.png", (0, 255, 0))
second = _make_small_png(tmp_path / "second.png", (0, 0, 255))
result = apply_broll_project(
# Approved V2 windows never overlap: the second clip cannot keep
# >= 1.5 s after being pushed past the first, so it is dropped.
# The unapproved review-only placement is untouched.
⋮----
report = validate_kdenlive_file(Path(result.kdenlive_path))
⋮----
review = Path(result.review_html_path).read_text(encoding="utf-8")
⋮----
manifest = read_json_model(
⋮----
approved = [a for a in manifest.assets if a.approved]
⋮----
def test_apply_resolves_v2_overlap_trim_and_push(tmp_path: Path) -> None
⋮----
third = _make_small_png(tmp_path / "third.png", (255, 255, 0))
⋮----
main = [
by_id = {asset.asset_id: asset for asset in main}
# Trim branch: first end trimmed to 3.0 - 0.10 keeping >= 1.8 s.
⋮----
# Push branch: third trimmed would keep < 1.8 s on the second, so
# it is pushed to second.end + 0.10 instead (keeps >= 1.5 s) --
# unless trimming wins; either way windows must not overlap.
ordered = sorted(main, key=lambda asset: asset.start_sec)
⋮----
image = _make_red_square_png(tmp_path / "red_square.png")
green = _make_video(
⋮----
output = tmp_path / "broll out"
⋮----
review_path = Path(result.review_html_path)
⋮----
review = review_path.read_text(encoding="utf-8")
⋮----
job = read_json_model(Path(result.job_state_path), JobState)
⋮----
original = read_json_model(job_path, JobState)
⋮----
stage_manifest = read_json_model(
⋮----
baseline = compile_envelope_kdenlive(
⋮----
rendered = render_broll_kdenlive(
⋮----
first_move = _extract_rgb(
second_move = _extract_rgb(
⋮----
baseline_green = _extract_rgb(
broll_green = _extract_rgb(
⋮----
no_caption = _extract_rgb(
with_caption = _extract_rgb(
⋮----
def test_standalone_video_builds_job(tmp_path: Path) -> None
⋮----
transcript_path = tmp_path / "standalone_transcript.json"
⋮----
image = _make_small_png(tmp_path / "image.png", (20, 160, 60))
⋮----
def test_density_guarantees_video_and_image_per_45s() -> None
⋮----
text = "cidade noite carros 3"
tokens = text.split()
words = [
⋮----
sentences: list[EditedSentence] = []
⋮----
slots = suggest_broll_slots(transcript)
videos = [s for s in slots if s.recommended_kind == "video"]
images = [s for s in slots if s.recommended_kind == "image"]
⋮----
@pytest.mark.integration
def test_cover_image_full_frame_melt(tmp_path: Path) -> None
⋮----
vertical = Image.new("RGB", (736, 1472), (230, 20, 20))
draw = ImageDraw.Draw(vertical)
⋮----
image_path = tmp_path / "vertical.png"
⋮----
prepared = Path(manifest.assets[0].path)
⋮----
root = ET.parse(result.kdenlive_path).getroot()
⋮----
props = {
⋮----
frame = _extract_rgb(
top_left = frame[10, 10].astype(int)
right_center = frame[360, 1270].astype(int)
⋮----
def test_suggest_slots_queries_in_english() -> None
⋮----
slots = suggest_broll_slots(transcript, max_slots=0)
all_queries = [
⋮----
image = _make_small_png(tmp_path / "small.png", (10, 200, 30))
⋮----
output = tmp_path / "broll out2"
⋮----
asset = manifest.assets[0]
⋮----
stage_path = output / "stages" / "base_broll.kdenlive"
⋮----
job_path = _job_fixture(tmp_path, video, duration_sec=6.0)
output = tmp_path / "candidate out"
⋮----
portrait = tmp_path / "portrait.png"
⋮----
center = frame[HEIGHT // 2, WIDTH // 2].astype(int)
corner = frame[8, 8].astype(int)
⋮----
@pytest.mark.integration
def test_custom_bg_video_43_melt(tmp_path: Path) -> None
⋮----
clip43 = tmp_path / "clip43.mp4"
⋮----
background = tmp_path / "bg.png"
⋮----
image_a = _make_small_png(tmp_path / "a.png", (220, 30, 30))
image_b = _make_small_png(tmp_path / "b.png", (30, 220, 30))
⋮----
overrides = tmp_path / "review_overrides.json"
⋮----
transcript_path = job_path.parent / "edited_transcript.json"
⋮----
job_data = read_json_model(job_path, JobState).model_copy(
⋮----
review_text = Path(result.review_html_path).read_text(
⋮----
def test_suggest_slots_conceptual_queries_and_tail_window() -> None
⋮----
sentences = [sentence(0, 0.0, "corrida de ia muito rapida")]
⋮----
short_clip = _make_video(
⋮----
first = manifest.assets[0]
⋮----
prepared = probe_media(first.path)
# Prepared .mkv carries the +0.12 s safety margin over the
# exact 4.0 s slot (manifest end stays exact).
⋮----
services = []
⋮----
prop = item.find("property[@name='mlt_service']")
⋮----
def test_cleanup_unused_broll_pool(tmp_path: Path) -> None
⋮----
output = tmp_path / "pool out"
pool = output / "broll_pool"
⋮----
manifest = StageManifest(
manifests_dir = output / "manifests"
⋮----
result = cleanup_unused_broll_pool(output)
⋮----
@pytest.mark.integration
def test_new_motions_diagonal_and_slide_melt(tmp_path: Path) -> None
⋮----
green = _make_small_png(tmp_path / "green.png", (30, 220, 30))
⋮----
slide_frames = manifest.assets[1].meta["transform_keyframes"]
⋮----
diag_frame = _extract_rgb(
center = diag_frame[HEIGHT // 2, WIDTH // 2].astype(int)
⋮----
slide_frame = _extract_rgb(
center = slide_frame[HEIGHT // 2, WIDTH // 2].astype(int)
⋮----
base_video = _make_video(
job_path = _job_fixture(tmp_path, base_video, duration_sec=6.0)
⋮----
def _placement(index: int, clip: Path) -> BrollPlacement
⋮----
start = 0.2 + index * 1.1
⋮----
prepared = probe_media(asset.path)
⋮----
broken = tmp_path / "broken.mp4"
⋮----
mixed_clips = [clips[0], broken, clips[2], clips[3]]
fail_output = tmp_path / "parallel fail out"
⋮----
def test_slot_anchor_word_preroll_and_covered() -> None
⋮----
sentence = EditedSentence(
⋮----
slot = slots[0]
⋮----
# Default anchor lead is 0.5 s (maximum 1.0 s): 10.0 - 0.5.
⋮----
clip_a = _make_video(pool / "clip_a.mp4", seconds=3.0, color="red")
clip_b = _make_video(pool / "clip_b.mp4", seconds=3.0, color="green")
catalog = {
⋮----
def test_apply_overrides_candidate_swap(tmp_path: Path) -> None
⋮----
output = tmp_path / "swap out"
⋮----
def test_slide_in_zero_fade_from_black(tmp_path: Path) -> None
⋮----
clip = _make_video(
⋮----
document = Path(result.kdenlive_path).read_text(encoding="utf-8")
⋮----
output = tmp_path / "review step out"
⋮----
first = apply_broll_project(
⋮----
outcome = apply_broll_review_overrides(
⋮----
credits = Path(outcome["credits_path"]).read_text(encoding="utf-8")
⋮----
output = tmp_path / "review stale out"
⋮----
audio_manifest = StageManifest(
audio_path = (
⋮----
job = read_json_model(Path(first.job_state_path), JobState)
job = job.model_copy(
⋮----
seen_stale: list[list[str]] = []
⋮----
def fake_refresh(path: Path) -> dict
⋮----
current = read_json_model(Path(path), JobState)
⋮----
# Review reapply preserves the persisted transition meta.
manifest_after = read_json_model(
⋮----
image = _make_small_png(tmp_path / "typing.png", (40, 200, 40))
⋮----
guides_prop = root.find(
⋮----
guide_comments = [
⋮----
def _anchor_transcript(video: Path) -> EditedTranscript
⋮----
specs = [
sentences = []
⋮----
step = (end - start) / len(tokens)
⋮----
def _anchor_job(tmp_path: Path, video: Path) -> Path
⋮----
work = tmp_path / "anchorjob"
⋮----
transcript_path = work / "edited_transcript.json"
⋮----
transcript = _anchor_transcript(video)
scene_map = SceneMap(
⋮----
all_screen = SceneMap(
⋮----
job_path = _anchor_job(tmp_path, video)
image = _make_red_square_png(tmp_path / "img.png")
⋮----
job = read_json_model(job_path, JobState)
⋮----
scene_path = tmp_path / "anchorjob" / "scene_map.json"
⋮----
match_start = 2.4
⋮----
default_result = apply_broll_project(
default_manifest = read_json_model(
default_asset = default_manifest.assets[0]
⋮----
custom_result = apply_broll_project(
custom_manifest = read_json_model(
custom_asset = custom_manifest.assets[0]
⋮----
first = _make_red_square_png(tmp_path / "first.png")
second = _make_small_png(tmp_path / "second.png", (20, 180, 40))
⋮----
adjusted = apply_broll_project(
adjusted_manifest = read_json_model(
far_asset = adjusted_manifest.assets[0]
⋮----
collided = apply_broll_project(
⋮----
collided_manifest = read_json_model(
by_id = {
⋮----
warnings: list[str] = []
⋮----
def test_suggest_slots_coverage_modes(tmp_path: Path) -> None
⋮----
dense = suggest_broll_slots(
⋮----
duration = slot.end_sec - slot.start_sec
⋮----
full = suggest_broll_slots(
⋮----
short_dir = output / "short_02"
⋮----
def test_apply_blocks_ai_generated_candidate(tmp_path: Path) -> None
⋮----
image = _make_small_png(tmp_path / "ai.png", (10, 200, 10))
⋮----
def test_paired_slots_diversify_anchors(tmp_path: Path) -> None
⋮----
slots = suggest_broll_slots(transcript, density_sec=45.0)
⋮----
first_pair = slots[:2]
⋮----
def test_full_cover_dark_channel_zero_gaps(tmp_path: Path) -> None
⋮----
job = read_json_model(job_path, JobState).model_copy(
⋮----
placements: list[dict[str, object]] = []
⋮----
start = index * 2.0 + (0.05 if index else 0.0)
end = (index + 1) * 2.0
⋮----
media = _make_video(
kind = "video"
⋮----
media = _make_small_png(
kind = "image"
⋮----
output = tmp_path / "dark_out"
⋮----
report = validate_final_project(
⋮----
raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
⋮----
input_job_path = _job_fixture(
output = tmp_path / "short_proj"
state_dir = output / "_dados" / "state"
⋮----
source_job = read_json_model(input_job_path, JobState)
short_kdenlive = output / "short_01.kdenlive"
⋮----
job = source_job.model_copy(
job_path = state_dir / "short_01_job_state.json"
⋮----
output = tmp_path / "proj"
manifests_dir = output / "_dados" / "manifests"
assets_dir = output / "_dados" / "assets" / "broll"
⋮----
used = assets_dir / "used.mp4"
⋮----
unused = assets_dir / "unused.mp4"
⋮----
catalog = assets_dir / "broll_catalog.json"
⋮----
def test_prepare_video_clip_zeroes_rotation(tmp_path: Path) -> None
⋮----
source = _make_video(
payload = bytearray(source.read_bytes())
tkhd_at = payload.find(b"tkhd")
⋮----
version = payload[tkhd_at + 4]
matrix_at = (tkhd_at - 4) + (56 if version == 1 else 48)
⋮----
probe = probe_media(source)
⋮----
dest = tmp_path / "assets" / "broll" / "clip.mkv"
profile = KdenliveProfile(
⋮----
prepared = probe_media(dest)
⋮----
sentence = transcript.sentences[0]
overall = _pick_anchor_word(sentence)
windowed = _pick_anchor_word(sentence, window=(2.0, 4.0))
⋮----
image = _make_small_png(tmp_path / "img.png", (10, 200, 10))
⋮----
review = Path(result.review_html_path).read_text(
marked = _re.search(r"<mark[^>]*>([^<]+)</mark>", review)
⋮----
image = _make_small_png(tmp_path / "manual.png", (10, 200, 10))
⋮----
speech_asset = manifest.assets[0]
⋮----
silent_result = apply_broll_project(
silent_manifest = read_json_model(
silent_asset = silent_manifest.assets[0]
⋮----
video_result = apply_broll_project(
video_manifest = read_json_model(
applied = video_manifest.meta["applied_video_paths"]
⋮----
path = Path(raw)
⋮----
main_video = [
⋮----
image = _make_small_png(tmp_path / "dup.png", (200, 20, 20))
placements = [
⋮----
scene_path = job_path.parent / "scene_map.json"
⋮----
image = _make_small_png(tmp_path / "move.png", (20, 20, 200))
⋮----
moved = manifest.assets[0]
````

## File: vf-broll/AGENTS.md
````markdown
# vf-broll v1.20.0 — B-roll free Kdenlive-first

Você opera o `vf-broll` via MCP. O padrão é **modo `2b`**: trabalhe sobre
`job_state.json` + `edited_transcript.json` e **não gere MP4**.

## Pergunta única no início

Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso, tema/cena,
quantidade de inserções e se aceita o fallback keyless sem chaves de API.

## Fluxo obrigatório

1. `broll_health`: confira FFmpeg/ffprobe, `melt_ok`, NVENC e provedores.
2. `broll_suggest_slots`/`broll_locate_phrase`: slots do transcript com `spoken_context` (slots pulam gravações de tela do `scene_map`; perfil do canal herdado do `JobState.channel_profile`),
   `suggested_queries`, `anchor_word` (lead padrão `0.5 s`, teto `1.0 s` antes da palavra; `anchor_lead_sec`),
   `covered_text`, pacing variável (`variable_pacing`, 2.5–5.5 s), piso de 2.0 s por slot e queries 100% EN visuais sem `closeup view` abstrato; 2ª passagem fecha 1 vídeo + 1 imagem por janela elegível de `density_sec` (gap >= 0,8 s, respeitando `screen_recording`/V3), fallback rotativo por janela (`person/workspace/desk`), sem `"software tool"`/`"3d modeling design computer screen"`/`"daily life scene"`.
3. `broll_search`: busque mídia free em cascata e baixe só o que for validado.
   - `PEXELS_API_KEY`/`PIXABAY_API_KEY`/`UNSPLASH_ACCESS_KEY`/
     `COVERR_API_KEY` são opcionais (Unsplash fotos, Coverr vídeo;
     cache de busca de 24 h em `cache/search_cache.json`);
   - sem chaves, usa `openverse`/`wikimedia` (keyless) e `local_media_dir`;
   - busca com retry/backoff (429/5xx), queries em inglês e relevância
     por título; downloads vão para `broll_pool/` (nada solto na raiz);
     imagem menor que o canvas gera `broll_image_upscaled`;
   - nunca invente mídia procedural; se nada for válido, retorne `warnings`.
   - imagem: bônus de score `+3.0` se `width>=1920`, `0.0` em `1600..1919`, `-1.5` se `<1600`; provedores de imagem com chave põem `unsplash`/`pexels` antes de `pixabay`; Pixabay vídeo troca `large` por `medium` `>=1280x720` quando `size` excede 40 MB e falha de tamanho vira warning por candidato `broll_video_too_large_skipped:<candidate_id>` sem abortar o provedor.
   - `broll_search_batch`: lote de queries com 1 cliente/catálogo (`limit=2` por slot), circuit-breaker 429 por provedor (3× abre) e warnings deduplicados (máx. 25, log completo em `cache/broll_warnings.json`); `shared_cache_dir` compartilha cache de busca **e** downloads (`<shared>/downloads/`, sem re-baixar a mesma mídia) e `broll_health.capability_summary` avisa vídeo keyless degradado.
   - Mídia aprovada: `source_mode="auto"` (default) usa todos os aprovados de `~/.vf-studio/approved/broll` primeiro e só completa online o que faltar (zero HTTP se bastarem); `"approved_only"`/`"online_only"` forçam o lado; candidatos online com termos de violência/NSFW (`_UNSAFE_CONTENT_TERMS`) ou vídeo > 180 s nos metadados nunca são baixados; guias Kdenlive mostram `B-roll [provedor] "busca"`; queries genéricas de 1 palavra viram cenas visuais (`broll_generic_query_expanded`), candidatos online abaixo da relevância mínima caem (`broll_low_relevance_filtered`), filtro negativo por domínio descarta mismatch (`broll_negative_mismatch_filtered`, ex.: `axe woodworking tool` para `developer typing laptop code`) e os modos `dense`/`full_cover` vêm de `broll_coverage_mode` do perfil (`full_cover`: blocos contíguos gap 0 até o fim do vídeo com `transition="cut"`; `sparse`/`dense` fora das janelas `v1_camera_fx`).
4. `broll_apply`: envie os `items` aprovados por `local_path` ou
   `candidate_id` puro (ou `anchor_phrase`+`duration_sec` resolvidos via `locate_phrase`; `anchor_lead_sec` default 0.5, máximo 1.0; créditos do catálogo `broll_catalog.json`; placement manual sem `anchor_word` recebe auto-âncora com `anchor_lead_sec <= 1.0` e `0.0` sem fala), janelas aprovadas sem sobreposição em V2 (apara/empurra/descarta) e fora de `screen_recording` quando `avoid_screen_recording=True` (reposiciona; avisa `broll_over_screen_recording` só se não houver espaço), duplicado gera `broll_duplicate_source_detected` e falha com `reject_duplicates=True`; `broll.json` grava `meta.applied_video_paths` com caminhos absolutos existentes dos vídeos aprovados, com `start_sec`,
   `end_sec`, `kind`, `motion` (10 movimentos: `zoom_in`, `zoom_out`,
   `pan_left`, `pan_right`, `tilt_up`, `tilt_down`, `diagonal_kb`,
   `slide_in_right`, `slide_in_bottom` ou `static`), `transition` (`auto`/`fade`/`cut`) e fades **dentro de cada item**. Mídia que
   não preenche o frame usa `fit_mode` (`cover`, `blur_bg` com fundo
   desfocado ou `custom_bg` com `background_image_path`); imagens usam
   Ken Burns no `qtblend` e vídeos são pré-cortados em `.mkv` (limites
   40 MB/180 s na busca; `slide_in_*` sem fade duplo). Cada `AssetEntry` grava em `meta` `motion`, `fit_mode`, `candidate_id`, `anchor_word`, `anchor_word_sec` e `anchor_lead_sec` (nunca `motion`/`fit_mode`/`candidate_id` nulos). Após revisar, reaplique com `broll_apply_review` (1 passo; recalcula áudio/legendas via `refresh_downstream=True`) ou `overrides_path`.
5. Confira `kdenlive_path`, `manifest_path`, `review_html_path`,
   `job_state_path`, `placement_count` e `approved_count`.
6. Só gere MP4 se o usuário pedir: `broll_render` (`preview`/`final`).

## Regras

- **Nunca** chame `broll_render` no fluxo normal; `2b` não cria `.mp4`.
- `broll_apply` valida `100%` dos `local_path` antes de gravar e preserva
  `cut`/`captions`/outros manifestos no `job_state.json`.
- `review.html` lista contexto/licença/provedor, destaca a `anchor_word` e
  as palavras cobertas e troca a mídia por alternativas no card;
  `approved=False` aparece na revisão mas não entra no `.kdenlive`.
- Imagem: quadrado/padrão deve cobrir o canvas; use `zoom_factor` 1.06–1.18.
- Vídeo B-roll: `source_in_sec` é clampado; vídeo inteiro < 0,2 s falha com
  `broll_video_too_short`.
- `broll_cleanup_unused` remove downloads do `broll_pool/` não referenciados (exige `broll_apply` prévio; retorna `freed_bytes`/`kept_referenced_count`, preserva referências de qualquer `.kdenlive` incl. `short_*`; vídeo 90°/270° rejeitado em `landscape` e imagem <1600px avisada).
- Preserve `opencode.json` local; nunca altere o config global nem grave
  chaves de API em texto.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre paths gerados, slots, licenças, provedores e se o
  render foi opt-in.
````

## File: vf-broll/README.md
````markdown
# vf-broll v1.20.0

Busca de B-roll free, revisão e compilação Kdenlive-first (`2b`, sem MP4
intermediário), com Ken Burns via `qtblend`.

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core`, `vf-cut`, `vf-captions` e
`vf-broll`, valida os quatro e registra todos os MCPs.

1. No Windows, execute `instalar_vf_studio.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Edicao\MeuProjeto"
   ```

## Chaves opcionais

- `PEXELS_API_KEY`, `PIXABAY_API_KEY`, `UNSPLASH_ACCESS_KEY` e
  `COVERR_API_KEY` habilitam os provedores com chave (Unsplash:
  fotos com tracking `download_location`; Coverr: vídeos, com
  `allow_ai_generated=False` por padrão). Configure pelo
  `configurar_apis.bat` da raiz.
- Sem chaves, a cascata usa `openverse` e `wikimedia` (keyless) e depois
  `local_media_dir`. Nenhuma chave é gravada em `opencode.json` nem logada.
- Use `providers_status()` ou `broll_health` para ver o que está disponível.

## CLI

```bash
vf-broll health
vf-broll suggest-slots --job-state ./work/job_state.json
vf-broll search --query "cidade à noite" --output-dir ./broll \
  --kind image --orientation landscape --limit 5
vf-broll apply --output-dir ./broll \
  --job-state ./work/job_state.json --items ./items.json
vf-broll render ./broll/projeto_broll.kdenlive ./broll/preview.mp4 --mode preview
```

`apply` **não** gera MP4. `render` é sempre opt-in e usa `melt`.

## MCP (9 tools)

`broll_locate_phrase` localiza palavras/frases no transcript do job;
`anchor_phrase` + `duration_sec` posicionam placements por frase,
slots evitam gravação de tela (`scene_map`) e o lote gera
`broll_candidates.html` para curadoria visual.

- `broll_health` — FFmpeg, melt, NVENC, provedores, versões e
  `capability_summary` (avisa vídeo keyless degradado sem chaves).
- `broll_suggest_slots` — janelas de B-roll a partir do transcript, alinhadas
  à palavra-chave (`anchor_word`) com `anchor_lead_sec` padrão de `0,5 s`
  (teto rígido de `1,0 s` antes da palavra, nunca antes da sentença),
  piso de 2,0 s por slot e queries visuais em inglês (sem misturar
  stopwords/verbos em português nem sufixo `closeup view` abstrato).
- `broll_search` — cascata free + download validado + warnings;
  `shared_cache_dir` compartilha o cache de buscas **e** de downloads
  (`<shared>/downloads/` reusado entre vídeos, sem re-baixar a mesma
  mídia); ranking de imagens com bônus de score (`+3,0` para `>=1920px`,
  `0,0` em `1600..1919px`, `-1,5` abaixo de `1600px`), provedores de
  imagem com `unsplash`/`pexels` antes de `pixabay`, fallback Pixabay
  `large`→`medium` (`>=1280x720`) acima de 40 MB e skip por candidato
  `broll_video_too_large_skipped:<candidate_id>`. `source_mode`
  (`auto` default): aprovados de `~/.vf-studio/approved/broll` primeiro
  (zero HTTP se bastarem), completa online só o que faltar; candidatos
  com violência/NSFW ou vídeo > 180 s (metadados) nunca são baixados.
- `broll_search_batch` — lote de queries com 1 cliente HTTP/catálogo,
  circuit-breaker 429 por provedor, warnings deduplicados (máx. 25,
  log completo em `cache/broll_warnings.json`) e dedup cross-query
  (mesmo candidato nunca se repete entre slots).
- `broll_apply` — manifesto, `review.html` (âncora destacada + alternativas)
  e `.kdenlive` cumulativo em V2/V3; aceita `candidate_id` puro,
  `anchor_phrase` com `anchor_lead_sec` (`0,5 s` default, `0,8 s`
  configurável, teto `1,0 s`, ajuste de lead >1 s com aviso
  `broll_anchor_lead_exceeded:<asset_id>` se colidir) e grava em cada
  `AssetEntry.meta` `motion`, `fit_mode`, `candidate_id`, `anchor_word`,
  `anchor_word_sec` e `anchor_lead_sec`; garante zero sobreposição entre
  janelas aprovadas em V2.
- `broll_apply_review` — reaplica `review_overrides.json` em 1 passo
  (`full_cover` sem teto de slots e `sparse`/`dense` fora de
  `v1_camera_fx`; layout `_dados/` em jobs v2);
  placements aceitam `transition` (`auto`/`fade`/`cut`, sem flash preto
  na emenda) e o review recalcula áudio/legendas (`refresh_downstream`)
  (recompila, atualiza `CREDITS.md` e o `dashboard.html`).
- `broll_render` — render opt-in via `melt`.
- `broll_cleanup_unused` — remove downloads não referenciados de `broll_pool/`.

## Movimentos

- `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `tilt_up`, `tilt_down`, `diagonal_kb`, `slide_in_right`, `slide_in_bottom` e `static`.
- Imagens: keyframes `qtblend` (`frame_offset`, `x`, `y`, `width`, `height`,
  `opacity`, `rotation`) com `zoom_factor` entre `1.00` e `1.18`.
- Vídeos: `source_in_sec` clampado e fades configuráveis.
- Pacing variável de slots (`variable_pacing`, 2.5–5.5 s ao redor da
  `anchor_word`); sincronia B-roll↔palavra com lead padrão de `0,5 s`
  (`0,0 <= anchor_word_sec - start_sec <= 1,0`); `slide_in_*` sem fade
  duplo (só a rampa `qtblend`).

## Correções v1.20.0

- `broll_suggest_slots`: 2ª passagem garante 1 vídeo + 1 imagem por janela
  elegível de `density_sec` (gap mínimo 0,8 s), mesmo quando a 1ª metade
  está ocupada (V3/`v1_camera_fx`/gravação de tela). Janela inteira em
  gravação de tela continua pulada (`broll_windows_screen_skipped`).
- Queries: `"developer typing laptop code"` substitui `"software tool"`,
  `"computer monitor interface workspace"` substitui a query de modelagem
  3D e o fallback fixo virou pool rotativo por janela.
- `broll_search`: filtro negativo por domínio (`_NEGATIVE_MISMATCH_TERMS`)
  descarta mismatch como `axe woodworking tool` para query de código
  (`broll_negative_mismatch_filtered`).
- `broll_apply`: auto-âncora em placement manual (`anchor_lead_sec <= 1,0`
  com fala; `0,0` sem fala), reposicionamento fora de `screen_recording`,
  deduplicação com aviso `broll_duplicate_source_detected` (falha com
  `reject_duplicates=True`) e `manifest.meta["applied_video_paths"]` com
  caminhos absolutos dos vídeos preparados.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
````

## File: vf-captions/instalar_vf_captions.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-captions v1.19.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-captions/preparar_pasta_vf_captions.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-captions v1.19.0 - wrapper do preparador unificado vf-studio
if not exist "%ROOT%\preparar_pasta_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\preparar_pasta_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-captions/README.md
````markdown
# vf-captions v1.19.0

Legendas karaoke seletivas, nativas do Kdenlive 26.08.2, para projetos
Kdenlive-first (`2b`, sem MP4 intermediário) ou vídeos avulsos (`2C`).

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core[asr]`, `vf-cut[align]` e
`vf-captions[asr]`, valida os três e cria `TesteRapido/` com todos os MCPs.
Os bats deste pacote são wrappers de compatibilidade.

1. No Windows, execute `instalar_vf_studio.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Edicao\MeuProjeto"
   ```

O instalador unificado roda `uv sync`, valida FFmpeg/ffprobe, executa os
health checks e registra todos os MCPs. O alinhamento CTC é opcional:
`uv sync --extra align`.

## CLI

```bash
vf-captions health
vf-captions presets --orientation 9:16
vf-captions suggest-smart --job-state ./work/job_state.json
vf-captions generate --output-dir ./captions \
  --job-state ./work/job_state.json \
  --mode smart --smart-hook-preset opus_punch --align-words off
vf-captions generate --output-dir ./captions \
  --job-state ./work/job_state.json --range 1.0:3.0
vf-captions render ./captions/projeto.kdenlive ./captions/preview.mp4 --mode preview
```

`generate` **não** gera MP4. `render` é sempre opt-in e usa `melt`.

## MCP (5 tools)

- `captions_health` — FFmpeg, melt, NVENC, fontes, ASR e versões.
- `captions_presets` — 5 estilos elegantes 16:9/9:16 (legados opcionais).
- `captions_suggest_smart` — momentos-chave somente leitura.
- `captions_generate` — gera `.ass`/`.srt`, manifesto e `.kdenlive`.
- `captions_render` — render opt-in via `melt`.

## Estilos

- `editorial_gold`, `opus_punch`, `cyber_neon`, `cinema_pill`,
  `mono_terminal`: cada um resolve automaticamente 16:9 ou 9:16.
- `auto`: horizontal → `editorial_gold`; vertical → `opus_punch`.
- Legados `yt_*`/`short_*` continuam aceitos por `preset` e aparecem em
  `captions_presets` com `include_legacy=True`.

## Modos

- `full`: legenda toda a fala.
- `first_30s`: cobre os primeiros 30 s (+ grace de frase).
- `smart`: ganchos dos primeiros 30 s + melhores momentos do corpo,
  respeitando `min_gap_sec` e `max_coverage_ratio`; momentos sem
  pontuação final só entram sem candidato completo por perto, e o
  retorno traz `selection_diff` (remoções `collision_v2`/`collision_v3`)
  + `reused_cut_alignments_unit="sentences"`/`reused_cut_words_count`.
  No modo auto (`smart_max_moments=0`), a meta é `target_coverage=0.16`
  (faixa 12–22%): após colisões com B-roll/Motion (V2/V3), o seletor
  repõe `free_pool` fora das `avoid_windows` relaxando o gap até 6,0 s
  para atingir cobertura >= 0,12 sem nunca invadir as janelas evitadas
  quando `allow_over_broll=False` (limitado a <= 0,22).
- `text_corrections` e `glossary` do `job_state.json` são aplicados com
  `sanitize_transcript_text` no `EditedTranscript` carregado antes dos
  chunks/ASS, tanto em vídeos longos quanto em Shorts.
- Tamanho/posição: `caption_size` (`pequena` 1.0x, `media` 1.3x,
  `grande` 1.6x, com quebra proporcional), `caption_position`
  (`bottom`, `lower_third`, `center`), `size_rotation` por momento e
  herança do `channel_profile`; padrão definitivo: vídeos longos 16:9 usam
  `media` + `bottom` e Shorts 9:16 usam `grande` + `lower_third`
  (overrides explícitos sempre vencem); `vf-captions replay <job_state>`
  recalcula a partir do `replay_spec` gravado no manifesto.
- `ranges`: apenas as faixas informadas (retrocompatível).

## Sincronia

- `tail_linger_sec`: mantém a última palavra visível sem invadir o próximo chunk.
- `min_last_word_sec`: piso de duração da última palavra.
- `timing_offset_ms`: deslocamento global com clamp em `0.0`.
- `align_words`: `off`, `auto` (silencioso sem dependências) ou `ctc`.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
````

## File: vf-core/tests/test_core_phase6_themes_env_workspace.py
````python
ROOT = Path(__file__).resolve().parents[1]
⋮----
def test_brand_theme_presets_and_validation() -> None
⋮----
names = {theme.name for theme in list_brand_themes()}
⋮----
default = load_brand_theme()
⋮----
bernardes = load_brand_theme("bernardes_ai")
⋮----
canal = load_brand_theme("canal_principal")
⋮----
def test_hex_to_ass_color_bgr_and_invalid() -> None
⋮----
def test_load_brand_theme_precedence(tmp_path: Path) -> None
⋮----
custom = tmp_path / "custom.json"
⋮----
theme = load_brand_theme(theme_path=custom)
⋮----
local_dir = tmp_path / "project"
⋮----
local = load_brand_theme("bernardes_ai", search_from=local_dir)
⋮----
# Explicit path beats the local brand_theme.json.
explicit = load_brand_theme(
⋮----
def test_mask_secret_shapes() -> None
⋮----
env_path = tmp_path / ".env"
⋮----
text = env_path.read_text(encoding="utf-8")
⋮----
cache = SearchCache(tmp_path / "cache", ttl_sec=60.0)
⋮----
payload = json.loads(cache.cache_path.read_text(encoding="utf-8"))
⋮----
fresh = SearchCache(tmp_path / "cache", ttl_sec=60.0)
⋮----
def test_dashboard_html_lists_artifacts(tmp_path: Path) -> None
⋮----
out = tmp_path / "out"
⋮----
short = out / "short_01"
⋮----
job_path = tmp_path / "job_state.json"
⋮----
path = build_project_dashboard_html(out, job_state_path=job_path)
⋮----
html_text = path.read_text(encoding="utf-8")
⋮----
def test_clean_project_cache_dry_run_and_real(tmp_path: Path) -> None
⋮----
manifests = out / "manifests"
⋮----
pool = out / "broll_pool"
⋮----
dry = clean_project_cache(out, dry_run=True)
⋮----
def test_cli_themes_dashboard_clean_cache(tmp_path: Path) -> None
⋮----
out = tmp_path / "cli out"
⋮----
themes = subprocess.run(
⋮----
payload = json.loads(themes.stdout)
⋮----
dashboard = subprocess.run(
⋮----
clean = subprocess.run(
⋮----
clean_payload = json.loads(clean.stdout)
⋮----
# Simulate Windows semantics on POSIX: normcase folds case.
⋮----
used = pool / "Used.MP4"
⋮----
result = clean_project_cache(out)
⋮----
cache_dir = tmp_path / "cache"
cache = SearchCache(cache_dir, ttl_sec=60.0)
⋮----
reloaded = json.loads(cache.cache_path.read_text(encoding="utf-8"))
⋮----
loads = {"count": 0}
original_loads = json.loads
⋮----
def counting_loads(text, *args, **kwargs)
⋮----
stat_before = cache.cache_path.stat()
⋮----
# External rewrite with identical size + restored mtime: the
# in-memory snapshot must still be served without re-reading.
original_text = cache.cache_path.read_text(encoding="utf-8")
mutated = original_text.replace("fresh", "XXXXX")
⋮----
# A changed mtime invalidates the snapshot and forces a reload.
⋮----
def test_theme_parity_between_builtins_and_repo_files() -> None
⋮----
repo_root = Path(__file__).resolve().parents[2]
⋮----
from_file = _load_theme_file(repo_root / "themes" / f"{name}.json")
⋮----
def test_task_progress_concurrent_updates(tmp_path: Path) -> None
⋮----
progress = TaskProgress(tmp_path, "render", 200)
⋮----
def work(worker: int) -> None
⋮----
payload = json.loads(
⋮----
cache = SearchCache(tmp_path / "cache", ttl_sec=3600.0)
⋮----
def work(index: int) -> list[dict[str, object]] | None
⋮----
results = list(executor.map(work, range(32)))
⋮----
unused = pool / "unused.mp4"
⋮----
def test_fold_text_strips_accents_and_case() -> None
⋮----
assert vf_core.fold_text(None) == ""  # type: ignore[arg-type]
⋮----
def test_scene_map_classify_four_corner_pip() -> None
⋮----
builtins = {p.name: p for p in list_channel_profiles()}
⋮----
from_file = load_channel_profile(
⋮----
expected_caption_profiles = {
⋮----
builtin = builtins[profile_name]
⋮----
loaded = load_channel_profile(profile_name)
⋮----
raw = json.loads(
⋮----
loaded = load_channel_profile(
⋮----
local_dir = tmp_path / "proj"
⋮----
local = load_channel_profile(
⋮----
transcript = {
transcript_path = tmp_path / "edited_transcript.json"
⋮----
path = build_youtube_upload_md(
document = path.read_text(encoding="utf-8")
⋮----
dashboard = build_project_dashboard_html(tmp_path)
⋮----
profiles_payload = json.loads(capsys.readouterr().out)
⋮----
pack_payload = json.loads(capsys.readouterr().out)
⋮----
target = tmp_path / "out.txt"
original_replace = _os.replace
attempts = {"count": 0}
⋮----
def flaky_replace(src, dst)
⋮----
def always_denied(_src, _dst)
⋮----
progress = TaskProgress(tmp_path, "render", 10)
progress.update(5, "halfway")  # must not raise
⋮----
home = tmp_path / "home"
user_env = home / ".vf-studio" / ".env"
⋮----
workspace = tmp_path / "ws"
⋮----
loaded = load_workspace_env(search_from=workspace)
⋮----
cache_a = SearchCache(tmp_path)
cache_b = SearchCache(tmp_path)
⋮----
def test_clean_project_cache_bytes_and_assets_tmp(tmp_path: Path) -> None
⋮----
assets_tmp = out / "assets" / "motion" / ".leftover.tmp"
⋮----
cache_tmp = out / "cache" / "junk.tmp"
⋮----
def test_chapter_title_word_boundary() -> None
⋮----
long_text = (
title = _chapter_title(long_text)
⋮----
# Short titles untouched.
⋮----
# Empty local value must not shadow the persistent user value.
⋮----
profile_path = tmp_path / "meu" / "perfil.json"
⋮----
ws = tmp_path / "ws"
⋮----
env_root = tmp_path / "envroot"
⋮----
def test_clean_project_cache_retention_reason(tmp_path: Path) -> None
⋮----
def _thumb_test_video(tmp_path: Path) -> Path
⋮----
output = tmp_path / "thumb_src.mp4"
⋮----
def test_extract_thumbnail_candidates(tmp_path: Path) -> None
⋮----
video = _thumb_test_video(tmp_path)
result = vf_core.extract_thumbnail_candidates(
⋮----
sheet = Path(result["sheet_path"])
⋮----
output = tmp_path / "tiny.mp4"
⋮----
thumbs = tmp_path / "thumbnails"
⋮----
sheet = thumbs / "thumbnails_sheet.png"
⋮----
short_dir = tmp_path / "short_01"
⋮----
content = dashboard.read_text(encoding="utf-8")
⋮----
profile = KdenliveProfile(
asset = KdenliveAsset(
clip = KdenliveClipItem(
spec = KdenliveProjectSpec(
project = tmp_path / "proj.kdenlive"
⋮----
work = tmp_path / "job"
⋮----
manifest = StageManifest(
manifest_path = work / "broll.json"
⋮----
job = JobState(
job_path = work / "job_state.json"
⋮----
occupancy = load_timeline_occupancy(job_path)
⋮----
requested: list[int] = []
real_extract = qa_module._extract_frame_png
⋮----
def recording_extract(melt, proj, frame, dest, **kwargs)
⋮----
result = _extract_thumbnails_from_project(
⋮----
pool = tmp_path / "broll_pool"
⋮----
shared = pool / "pixabay-video-30870.mp4"
⋮----
short_dir = tmp_path / "short_02"
⋮----
manifests_dir = tmp_path / "manifests"
⋮----
result = clean_project_cache(tmp_path)
⋮----
work = tmp_path / "proj"
manifests = work / "manifests"
⋮----
manifest_paths: dict[str, str] = {}
⋮----
path = manifests / f"{stage}.json"
⋮----
calls: list[list[str]] = []
⋮----
def fake_runner(command: list[str]) -> object
⋮----
result = refresh_downstream_stages(job_path, runner=fake_runner)
⋮----
updated = read_json_model(job_path, JobState)
⋮----
idle = refresh_downstream_stages(job_path, runner=fake_runner)
⋮----
# Missing replay_spec: skipped with reason, runner untouched.
⋮----
job = job.model_copy(update={"stale_stages": ["captions"]})
⋮----
missing = refresh_downstream_stages(job_path, runner=fake_runner)
⋮----
# Decoupled: workspace never imports sibling packages.
tree = ast.parse(
imported: set[str] = set()
⋮----
video = tmp_path / "source.mp4"
⋮----
first = compute_video_fingerprint(video)
⋮----
changed = compute_video_fingerprint(video)
⋮----
cache_dir = resolve_video_cache_dir(video)
base_export = cache_dir / "base_export"
⋮----
output = tmp_path / "dark_out"
started = _time.perf_counter()
result = clone_cached_base_job(
elapsed = _time.perf_counter() - started
⋮----
job_path = output / "_dados" / "state" / "source_job_state.json"
⋮----
job = _read_model(job_path, _JobState)
⋮----
miss = clone_cached_base_job(
⋮----
out = tmp_path / "proj"
⋮----
short_dir = out / "short_01"
⋮----
result = tidy_project_output(out)
⋮----
root_files = {
⋮----
metrics = record_stage_metric(out, "cut", 2.5)
⋮----
on_disk = json.loads(
⋮----
workspace = tmp_path / "workspace"
⋮----
error_payload = json.loads(capsys.readouterr().out)
⋮----
empty = tmp_path / "empty"
⋮----
video = out / "source_video.mp4"
⋮----
dry = tidy_project_output(out, dry_run=True)
⋮----
cli_dry = json.loads(capsys.readouterr().out)
⋮----
def test_video_fingerprint_full_file_streaming(tmp_path: Path) -> None
⋮----
payload = bytes(range(256)) * 1200
⋮----
copied = tmp_path / "elsewhere" / "renamed.mp4"
⋮----
mutated = bytearray(payload)
⋮----
result = clone_cached_base_job(video, tmp_path / "out")
⋮----
index = update_video_cache_index(cache_dir, {"bases": []})
⋮----
def test_prune_video_cache_dry_run_and_eviction(tmp_path: Path) -> None
⋮----
root = tmp_path / "_vf_cache"
⋮----
old_entry = root / "old_aaa"
⋮----
new_entry = root / "new_bbb"
⋮----
keep_dir = root / "keepme"
⋮----
old_mtime = _time.time() - 40 * 86400
⋮----
dry = prune_video_cache(root, dry_run=True)
⋮----
real = prune_video_cache(root, dry_run=False)
⋮----
missing = prune_video_cache(tmp_path / "does-not-exist")
⋮----
oversized = prune_video_cache(root, max_total_gb=1e-9)
⋮----
empty = {
⋮----
pool = tmp_path / "pool"
⋮----
other_dir = pool / "other"
⋮----
old_broll = pool / "broll" / "old.mp4"
⋮----
new_audio = pool / "audio" / "new.wav"
⋮----
other_file = other_dir / "old.mp4"
⋮----
loose = pool / "loose.bin"
⋮----
old_mtime = time.time() - 40 * 86400
⋮----
dry = prune_media_pool(pool, dry_run=True)
⋮----
oversized = prune_media_pool(pool, max_total_gb=1e-9, dry_run=True)
⋮----
real = prune_media_pool(pool, dry_run=False)
⋮----
cli_pool = tmp_path / "cli_pool"
⋮----
outside = cli_pool / "outside"
⋮----
cli_old = cli_pool / "broll" / "old.mp4"
⋮----
cli_new = cli_pool / "audio" / "new.wav"
⋮----
cli_outside = outside / "keep.mp4"
⋮----
cache_root = tmp_path / "_vf_cache"
⋮----
dry_payload = json.loads(capsys.readouterr().out)
⋮----
real_payload = json.loads(capsys.readouterr().out)
⋮----
def test_legacy_profiles_glossary_parity() -> None
⋮----
expected = {
⋮----
root = tmp_path / "proj"
state_job = root / "_dados" / "state" / "job_state.json"
legacy_job = root / "job_state.json"
⋮----
layout = ensure_project_layout(root)
⋮----
job = _JobState(
job_path = layout.state_dir / "source_job_state.json"
⋮----
resolved = resolve_or_copy_job_state(job_path, root)
⋮----
source_root = tmp_path / "source_proj"
⋮----
job_path = source_root / "_dados" / "state" / "source_job_state.json"
⋮----
output = tmp_path / "target_proj"
⋮----
resolved = resolve_or_copy_job_state(job_path, output)
⋮----
copied = _JobState.model_validate_json(
⋮----
layout = ensure_project_layout(out)
⋮----
state_job = layout.state_dir / "source_job_state.json"
⋮----
merged = json.loads(state_job.read_text(encoding="utf-8"))
⋮----
def test_clean_project_cache_in_dados_layout(tmp_path: Path) -> None
⋮----
manifests_dir = out / "_dados" / "manifests"
⋮----
used = out / "_dados" / "assets" / "broll" / "used.mp4"
⋮----
unused = out / "_dados" / "assets" / "broll" / "unused.mp4"
⋮----
def test_dashboard_links_dados_credits_and_qa(tmp_path: Path) -> None
⋮----
reports = out / "_dados" / "relatorios"
⋮----
dashboard = vf_core.build_project_dashboard_html(out)
text = dashboard.read_text(encoding="utf-8")
⋮----
# v1.17.1: the dashboard lives in _dados/relatorios/ and its
# hrefs resolve relative to that directory.
⋮----
hit = clone_cached_base_job(video, tmp_path / "hit_out")
⋮----
job = _read_model(Path(hit["job_state_path"]), _JobState)
⋮----
def test_cli_melt_path(capsys: pytest.CaptureFixture[str]) -> None
⋮----
payload = json.loads(capsys.readouterr().out)
⋮----
def test_tidy_preserves_kdenlive_ass_sidecar(tmp_path: Path) -> None
⋮----
class _BrokenStdout
⋮----
def write(self, _data: str) -> int
⋮----
def flush(self) -> None
⋮----
def reconfigure(self, **_kwargs: object) -> None
⋮----
def isatty(self) -> bool
⋮----
def test_copy_kdenlive_with_sidecar(tmp_path: Path) -> None
⋮----
src_dir = tmp_path / "src"
⋮----
src = src_dir / "proj_final.kdenlive"
⋮----
dst = tmp_path / "dst" / "snap.kdenlive"
⋮----
# Without sidecar: copies only the project, no error.
dst2 = tmp_path / "dst2" / "plain.kdenlive"
⋮----
# Same file: early return leaves content untouched.
before = src.read_bytes()
⋮----
def test_catalog_search_dirs_after_tidy(tmp_path: Path) -> None
⋮----
state_catalog = (
⋮----
dirs = catalog_search_dirs([out, out])
⋮----
resolved = [str(directory.resolve()) for directory in dirs]
⋮----
job_path = layout.state_dir / "job_state.json"
⋮----
upload = build_youtube_upload_md(out, job_state_path=job_path)
⋮----
short_rel = out / "short_01" / "_dados" / "relatorios"
⋮----
dashboard = build_project_dashboard_html(
⋮----
hrefs = _re.findall(r'href="([^"]+)"', text)
⋮----
# Legacy layout (no _dados): root-level outputs are preserved.
legacy = tmp_path / "legacy"
⋮----
legacy_upload = build_youtube_upload_md(legacy)
⋮----
legacy_dashboard = build_project_dashboard_html(legacy)
````

## File: vf-motion/src/vf_motion/pipeline.py
````python
"""Kdenlive-first motion pipeline: graphics, 2.5D and text-behind."""
⋮----
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".m4v"}
_MATTE_FAILURE_CODES = (
⋮----
def _matte_failure_code(exc: BaseException) -> str
⋮----
message = str(exc)
⋮----
timeout = float(value)
⋮----
def _clean_source_url(value: str) -> str
⋮----
def _resolve_path(base: Path, raw: str) -> Path
⋮----
path = Path(raw).expanduser()
⋮----
def _frame_at(seconds: float, profile: KdenliveProfile) -> int
⋮----
def _unique_id(raw: str, used: set[str]) -> str
⋮----
candidate = raw
index = 2
⋮----
candidate = f"{raw}_{index}"
⋮----
def _prepare_job_copy(job_path: Path, output_dir: Path) -> Path
⋮----
raw = (
⋮----
path = _resolve_path(job_path.parent, raw)
⋮----
def _load_base_timeline(job: JobState, job_path: Path) -> BaseTimeline
⋮----
source = _resolve_path(
⋮----
base = base_timeline_from_video(video_path)
base_path = output_dir / "base_timeline.json"
⋮----
job = JobState(
job_path = output_dir / "job_state.json"
⋮----
def _resolve_local(raw: str, output: Path) -> Path
⋮----
local = Path(raw).expanduser()
⋮----
local = output / local
⋮----
def _image_size(path: Path) -> tuple[int, int]
⋮----
spec = MotionGraphicSpec(
⋮----
template=template,  # type: ignore[arg-type]
⋮----
html_content = render_template(
⋮----
_DOCK_SCREEN_ZONES: dict[str, str] = {
⋮----
dock_zone = _DOCK_SCREEN_ZONES.get(str(resolved_dock or ""))
⋮----
"""Active caption windows from captions_plan.json (best-effort)."""
project_root = resolve_project_root(job_path)
search_dirs = [
raw_manifest = (job.manifests or {}).get("captions")
⋮----
candidates: list[Path] = []
_seen_candidates: set[str] = set()
⋮----
_candidate = _dir / _name
_key = str(_candidate)
⋮----
payload = json.loads(
⋮----
windows: list[tuple[float, float]] = []
⋮----
items = payload.get(key)
⋮----
start = float(item.get("start_sec") or 0.0)
end = float(item.get("end_sec") or 0.0)
⋮----
"""Soft 0.25 s fade-in/out opacity ramp for polished clips."""
fps = profile.fps_num / max(1, profile.fps_den)
total = max(1, int(duration_frames))
fade = min(
⋮----
def kf(offset: int, opacity: float) -> dict[str, Any]
⋮----
by_offset: dict[int, dict[str, Any]] = {}
⋮----
"""Rounded-corner framed card with soft shadow on transparency."""
⋮----
rgba = image.convert("RGBA")
⋮----
radius = max(8, int(min(width, height) * 0.04))
mask = Image.new("L", (width, height), 0)
draw = ImageDraw.Draw(mask)
⋮----
rounded = Image.new("RGBA", (width, height), (0, 0, 0, 0))
⋮----
accent = (
border_w = max(3, int(min(width, height) * 0.008))
border_draw = ImageDraw.Draw(rounded)
⋮----
pad = max(12, int(min(width, height) * 0.03))
shadow_alpha = mask.point(lambda value: int(value * 0.45))
shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
⋮----
shadow = shadow.filter(ImageFilter.GaussianBlur(8))
canvas = Image.new(
⋮----
"""Short SHA-256 digest of everything determining the render."""
theme = load_brand_theme(
payload = {
raw = json.dumps(
⋮----
dest = assets_dir / f"{uid}.webm"
hash_path = assets_dir / f".{uid}.hash"
⋮----
"""Independent HTML renders (graphic + text_behind signs)."""
jobs: list[dict[str, Any]] = []
⋮----
window = float(placement.end_sec - placement.start_sec)
⋮----
frames = probe.total_frames or max(
⋮----
src_ar = source_width / source_height
canvas_ar = profile.width / profile.height
⋮----
target_size = (int(profile.width), int(profile.height))
⋮----
temporary = dest.with_name(f"{dest.stem}.tmp.{uuid4().hex}.png")
⋮----
rgb = ImageOps.exif_transpose(image).convert("RGB")
background = ImageOps.fit(
background = background.filter(ImageFilter.GaussianBlur(24))
background = ImageEnhance.Brightness(background).enhance(0.65)
foreground = ImageOps.contain(
canvas = background.copy()
offset = (
⋮----
temporary = dest.with_name(f"{dest.stem}.tmp.{uuid4().hex}{dest.suffix}")
width = int(profile.width)
height = int(profile.height)
graph = (
args: list[str] = [find_ffmpeg(), "-y"]
⋮----
"""Index ``broll_catalog.json`` entries by resolved local path."""
by_path: dict[str, dict[str, Any]] = {}
loaded_any = False
seen: set[str] = set()
⋮----
catalog_path = base_path / "broll_catalog.json"
⋮----
loaded_any = True
⋮----
local = str(entry.get("local_path") or "")
⋮----
local_path = Path(local).expanduser()
⋮----
local_path = base_path / local_path
⋮----
_ASSET_ID_PREFIXES: dict[str, str] = {
_V3_KINDS = {"graphic", "perspective_25d", "web_scroll", "text_behind"}
⋮----
_OVERLAY_KINDS = {"graphic", "perspective_25d", "text_behind"}
⋮----
"""Guarantee zero overlap (+0.30 s gap) between motion overlays.

    Approved graphic/perspective/text_behind placements are
    processed in applied-start order: on collision the previous
    end is trimmed when its readable minimum still fits,
    otherwise the current start shifts past it (dropped when
    nothing fits before the video end).
    """
warnings: list[str] = []
dropped: list[int] = []
approved_overlays = sorted(
kept: list[tuple[int, MotionPlacement]] = []
⋮----
trimmed_end = float(placement.start_sec) - 0.30
⋮----
min_required = compute_min_readable_duration(
⋮----
min_required = 1.0
⋮----
update: dict[str, Any] = {
⋮----
shifted_start = float(prev.end_sec) + 0.30
⋮----
new_end = min(float(placement.end_sec), float(edited_duration))
⋮----
paired: list[tuple[int, MotionPlacement]] = []
kept_by_index = dict(kept)
⋮----
_FOOTER_TEMPLATES = {
⋮----
_POSITION_DOCKS = {
⋮----
"""Resolve the on-screen dock that never covers the presenter's face.

    Explicit ``dock``/``params.position`` win; footer templates dock
    at the bottom; screen recordings dock at non-intrusive edges
    (bottom for footer templates, top-left otherwise) without a
    warning; face segments dock on the side opposite the face
    (alternating sides for a centralized presenter). ``center`` is
    only ever returned when explicitly requested.
    """
explicit = str(getattr(placement, "dock", "auto") or "auto")
⋮----
position = str((placement.params or {}).get("position") or "").casefold()
⋮----
segment = _scene_segment_at(scene_map, float(placement.start_sec))
horizontal = placement.template in _FOOTER_TEMPLATES
⋮----
cx = float(segment.cx)
⋮----
# No scene_map (or no segment at start): assume a
# centralized presenter — the safe default.
cx = 0.5
⋮----
"""Derive ids, align ``anchor_text`` and enforce reading time."""
⋮----
counters: dict[str, int] = {}
staged: list[MotionPlacement] = []
⋮----
update: dict[str, Any] = {}
⋮----
prefix = _ASSET_ID_PREFIXES.get(placement.kind, "m")
⋮----
matches = locate_phrase(
⋮----
aligned = float(matches[0].start_sec)
duration = float(
⋮----
duration = float(placement.duration_sec or 0.0)
⋮----
duration = compute_min_readable_duration(
⋮----
duration = 3.5
new_end = min(edited_duration, aligned + duration)
⋮----
start_for_side = float(
segment = _scene_segment_at(scene_map, start_for_side)
⋮----
side = "right"
⋮----
side = "left"
⋮----
side = ""
⋮----
params = dict(placement.params or {})
⋮----
v3_starts = sorted(
normalized: list[MotionPlacement] = []
⋮----
minimum = compute_min_readable_duration(
current = float(placement.end_sec - placement.start_sec)
⋮----
orig_end = float(placement.end_sec)
limit = float(edited_duration)
following = [
⋮----
limit = min(limit, following[0] - 0.15)
new_end = min(
⋮----
v2_windows = occupancy.intervals(
⋮----
v2_windows = []
⋮----
broll_start = float(interval[0])
⋮----
broll_start = float(
⋮----
new_duration = new_end - float(placement.start_sec)
ext: dict[str, Any] = {
⋮----
placement = placement.model_copy(update=ext)
⋮----
def _motion_result_path(output: Path) -> Path
⋮----
"""Result JSON path honoring the clean ``_dados/`` layout."""
state_candidate = (
legacy_candidate = Path(output) / "motion_apply_result.json"
⋮----
"""Apply motion graphics to a cumulative Kdenlive envelope."""
⋮----
matte_timeout_sec = _validate_matte_timeout_sec(matte_timeout_sec)
⋮----
parsed = [
⋮----
output = Path(output_dir)
resolved: list[tuple[MotionPlacement, Path | None]] = []
⋮----
local: Path | None = None
⋮----
local = _resolve_local(placement.local_path, output)
⋮----
_job_id = start_motion_apply_job(
⋮----
transcript: EditedTranscript
⋮----
job_path = _prepare_job_copy(Path(job_state_path), output)
job = read_json_model(job_path, JobState)
transcript = _load_transcript(
source_video = _resolve_path(job_path.parent, job.source_video)
⋮----
video = Path(str(video_path)).expanduser().resolve()
⋮----
source_video = video
_ = transcript
base = _load_base_timeline(job, job_path)
profile = base.profile
edited_duration = float(base.edited_duration_sec)
⋮----
edited_duration = float(transcript.edited_duration_sec)
_profile = resolve_job_profile(job)
_scene_map = load_scene_map(job)
⋮----
_occupancy = load_timeline_occupancy(job_path)
⋮----
_occupancy = None
⋮----
before = len(parsed)
parsed = [item for item in parsed if item.kind != "graphic"]
⋮----
_planned_starts = [float(p.start_sec) for p in parsed]
⋮----
_dropped_placements = [
parsed = [placement for _idx, placement in _paired_overlays]
_planned_by_position = [
resolved = []
⋮----
local = None
⋮----
_layout2_motion = int(getattr(job, "layout_version", 1) or 1) >= 2
_layout_motion = (
assets_dir = (
⋮----
entries: list[AssetEntry] = []
review_items: list[ReviewItem] = []
used_ids: set[str] = set()
warnings: list[str] = [
camera_fx_items: list[dict[str, Any]] = []
⋮----
progress = TaskProgress(output, "motion_apply", len(parsed))
⋮----
uids = [
result_path = _motion_result_path(output)
items_status: list[dict[str, Any]] = []
⋮----
snapshot_lock = threading.Lock()
current_uid = ""
current_kind = ""
_apply_job_id = uuid4().hex
_apply_started = time.monotonic()
matte_progress_state: dict[str, Any] = {
matte_results: dict[int, tuple[Any, BaseException | None, str]] = {}
_batch_progress: dict[str, Any] = {"done": 0, "active": False}
_batch_items_status: dict[str, dict[str, Any]] = {}
_batch_done_ids: set[str] = set()
_batch_item_durations: list[float] = []
_batch_last_done_at = time.monotonic()
⋮----
def _write_result_snapshot(status: str) -> None
⋮----
def _write_result_snapshot_locked(status: str) -> None
⋮----
total = len(parsed)
_done_ids = {
completed = min(total, len(_done_ids))
elapsed = max(0.0, time.monotonic() - _apply_started)
eta: float | None = None
⋮----
eta = (
⋮----
eta = elapsed / completed * (total - completed)
⋮----
eta = 0.0
_known_ids = {
_snapshot_items = list(items_status) + [
⋮----
def _cancelled_result() -> MotionApplyResult
⋮----
def _process_item(item_index: int) -> None
⋮----
current_kind = placement.kind
current_uid = uids[item_index]
⋮----
uid = uids[item_index]
current_uid = uid
⋮----
item_has_alpha = False
duration = float(placement.end_sec - placement.start_sec)
⋮----
pre_rendered = local is not None
pre_rendered_alpha = False
⋮----
pre_rendered_alpha = True
⋮----
probe = probe_media(dest)
⋮----
render_duration = (
⋮----
probe = rendered_probes[item_index]
⋮----
probe = _render_graphic(
_digest = webm_digests.get(item_index)
⋮----
item_has_alpha = bool(
⋮----
corners = (
catalog_entry = catalog_by_path.get(str(local.resolve()))
eff_creator = placement.creator
eff_license = placement.license
eff_license_version = placement.license_version
eff_provider = placement.provider
eff_source_url = placement.source_url
⋮----
eff_creator = eff_creator or str(
⋮----
eff_license = str(
eff_license_version = eff_license_version or str(
⋮----
eff_provider = str(
eff_source_url = eff_source_url or str(
suffix = local.suffix.lower()
asset_path = local
blur_bg = False
⋮----
asset_path = _prepare_blur_bg_image(
⋮----
blur_bg = True
kind: Literal["image", "video"] = "image"
⋮----
_accent = load_brand_theme(
asset_path = _polish_perspective_image(
⋮----
meta: dict[str, Any] = {
review_kind: Literal["video", "image"] = "image"
item_has_alpha = bool(placement.polish)
⋮----
kind = "video"
review_kind = "video"
⋮----
probe = probe_media(local)
⋮----
source_in_frame = _frame_at(
⋮----
asset_path = _prepare_blur_bg_video(
probe = probe_media(asset_path)
source_in_frame = 0
⋮----
meta = {
⋮----
scroll_dest = assets_dir / f"{uid}.mp4"
scroll_probe = capture_web_scroll_mp4(
⋮----
effect = placement.effect or "zoom_in"
⋮----
duration_frames = max(
⋮----
else:  # text_behind
sign_dest = assets_dir / f"{uid}_sign.webm"
_tb_segment = _scene_segment_at(
_tb_forced_dock = ""
_tb_effective_dock = ""
⋮----
_tb_forced_dock = (
⋮----
sign_probe = rendered_probes[item_index]
⋮----
sign_probe = _render_graphic(
presenter_dest = assets_dir / f"{uid}_presenter.webm"
source_segments = map_edited_window_to_source(
⋮----
fallback_band = ""
presenter_probe: Any = None
⋮----
presenter_probe = matte_probe
⋮----
presenter_probe = None
_seg0 = source_segments[0]
_scene_seg = _scene_segment_at(
⋮----
_band_top = float(
_band_bottom = float(
⋮----
_band_center = (_band_top + _band_bottom) / 2.0
_sign_position = (
fallback_band = _sign_position
⋮----
_sign_position = "bottom"
fallback_band = "bottom_default"
_tb_effective_dock = (
⋮----
item_has_alpha = probe_webm_has_alpha(sign_dest)
⋮----
browser_session: MotionBrowserSession | None = None
shared_browser = None
matte_executor: ThreadPoolExecutor | None = None
⋮----
cancel_event = threading.Event()
rendered_probes: dict[int, Any] = {}
render_errors: dict[int, BaseException] = {}
⋮----
caption_windows = _caption_windows(job, job_path, output)
_dock_by_index: dict[int, str] = {}
⋮----
bottom_safe_by_index: dict[int, int] = {}
caption_collisions_avoided = 0
⋮----
webm_digests: dict[int, str] = {}
cached_indices: set[int] = set()
⋮----
_window = float(_placement.end_sec - _placement.start_sec)
_render_duration = (
_digest = _webm_cache_digest(
⋮----
html_jobs = _html_render_jobs(
_early_indices = [
_early_set = set(_early_indices)
⋮----
matte_indices = [
⋮----
matte_futures: list[tuple[int, Any]] = []
⋮----
matte_executor = ThreadPoolExecutor(max_workers=1)
⋮----
_uid = uids[_idx]
_source_segments = map_edited_window_to_source(
_presenter_dest = assets_dir / f"{_uid}_presenter.webm"
_effective_allow = bool(
⋮----
_total_int = int(_total)
_current_int = int(_current)
⋮----
_probe = None
_error: BaseException | None = None
_code = ""
⋮----
_probe = (
⋮----
_error = _exc
_code = _matte_failure_code(_exc)
⋮----
browser_session = MotionBrowserSession()
⋮----
shared_browser = browser_session.browser
batch_jobs: list[HtmlBatchRenderJob] = []
⋮----
_spec = MotionGraphicSpec(
_html = render_template(
⋮----
def _on_batch_event(event: dict[str, Any]) -> None
⋮----
current_uid = uids[int(event["asset_id"])]
⋮----
current_uid = str(event.get("asset_id") or "")
⋮----
_uid = uids[int(event["asset_id"])]
⋮----
_uid = str(event.get("asset_id") or "")
⋮----
_now = time.monotonic()
⋮----
_batch_last_done_at = _now
⋮----
matte_executor = None
⋮----
except BaseException as exc:  # noqa: BLE001 - persisted, re-raised
⋮----
stage_path = None
manifest = StageManifest(
manifest_path = (
⋮----
except Exception as exc:  # noqa: BLE001 - reported in warnings
⋮----
review_path: Path | None = None
⋮----
review_path = build_review_html(
⋮----
_final_completed = min(
result = MotionApplyResult(
⋮----
_ACTIVE_MOTION_JOBS: dict[str, dict[str, Any]] = {}
_ACTIVE_MOTION_LOCK = threading.Lock()
⋮----
def _motion_job_key(output_dir: Path) -> str
⋮----
"""Validate placements synchronously, then run apply on a thread.

    Returns the new ``job_id``. Raises ``ValueError`` with
    ``motion_job_already_running: <job_id>`` when a job is already
    active for the same output directory.
    """
⋮----
key = _motion_job_key(Path(output_dir))
job_id = uuid4().hex
⋮----
existing = _ACTIVE_MOTION_JOBS.get(key)
⋮----
def _run() -> None
⋮----
except BaseException:  # noqa: BLE001 - persisted to result file
⋮----
thread = threading.Thread(
⋮----
def _read_motion_result(output: Path) -> dict[str, Any] | None
⋮----
def get_motion_job_status(output_dir: Path) -> dict[str, Any]
⋮----
"""Live registry status, falling back to the result file."""
output = Path(output_dir).expanduser().resolve()
key = _motion_job_key(output)
⋮----
entry = _ACTIVE_MOTION_JOBS.get(key)
payload = _read_motion_result(output)
⋮----
status: dict[str, Any] = dict(payload or {})
⋮----
_started = entry.get("started_monotonic")
⋮----
def cancel_motion_job(output_dir: Path) -> dict[str, Any]
⋮----
"""Signal cancellation and wait briefly for clean shutdown."""
⋮----
payload = _read_motion_result(output) or {
⋮----
"""Reapply motion placements from a review overrides file.

    The overrides file is a JSON list of full ``MotionPlacement``
    dicts (or ``{"items": [...]}``). After reaplication, audio and
    captions stages present in the job are marked stale and,
    when ``refresh_downstream`` is true, replayed through
    ``vf_core.refresh_downstream_stages`` (no sibling imports).
    """
⋮----
items = payload.get("items") if isinstance(payload, dict) else payload
⋮----
result = apply_motion_project(
downstream_refresh: dict[str, Any] | None = None
result_job_path = Path(result.job_state_path)
⋮----
updated_job = read_json_model(result_job_path, JobState)
except Exception:  # noqa: BLE001 - stale marking is best-effort
updated_job = None
⋮----
newly_stale = [
merged_stale = list(
⋮----
downstream_refresh = refresh_downstream_stages(result_job_path)
⋮----
"""Render a motion .kdenlive to MP4 explicitly through melt."""
project = Path(kdenlive_path)
output = (
````

## File: vf-motion/tests/test_motion_phase2_kdenlive_and_mcp.py
````python
ROOT = Path(__file__).resolve().parents[1]
WIDTH = 1280
HEIGHT = 720
FPS = 30
⋮----
ffmpeg = find_ffmpeg()
⋮----
def _write_ass(path: Path) -> Path
⋮----
def _job(tmp_path: Path, video: Path) -> Path
⋮----
work = tmp_path / "job"
⋮----
clip = KdenliveClipItem(
base = BaseTimeline(
base_path = work / "base_timeline.json"
⋮----
words = [
transcript = EditedTranscript(
transcript_path = work / "edited_transcript.json"
⋮----
ass = _write_ass(work / "captions.ass")
captions = StageManifest(
captions_path = work / "manifests" / "captions.json"
⋮----
broll_file = _make_video(
broll = StageManifest(
broll_path = work / "manifests" / "broll.json"
⋮----
audio_file = work / "music_dummy.wav"
⋮----
audio_manifest = StageManifest(
audio_path = work / "manifests" / "audio.json"
⋮----
job = JobState(
job_path = work / "job_state.json"
⋮----
def _fake_segment(frame: np.ndarray) -> np.ndarray
⋮----
mask = np.zeros((height, width), dtype=np.uint8)
⋮----
def _raising_segment(frame: np.ndarray) -> np.ndarray
⋮----
def _invalid_matte_segment(frame: np.ndarray) -> np.ndarray
⋮----
raw = tmp_path / f"frame-{seconds:.2f}.rgb"
⋮----
data = np.frombuffer(raw.read_bytes(), dtype=np.uint8)
⋮----
video = _make_video(tmp_path / "base.mp4")
green_image = tmp_path / "green.png"
⋮----
job_path = _job(tmp_path, video)
output = tmp_path / "motion out"
result = apply_motion_project(
⋮----
review = Path(result.review_html_path).read_text(encoding="utf-8")
⋮----
job = read_json_model(Path(result.job_state_path), JobState)
⋮----
preserved = read_json_model(
⋮----
manifest = read_json_model(
⋮----
by_z = {}
⋮----
root = ET.parse(result.kdenlive_path).getroot()
services = {
⋮----
report = validate_kdenlive_file(Path(result.kdenlive_path))
⋮----
rendered = render_motion_kdenlive(
graphic_frame = _extract_rgb(
# v1.15.0 face-safe dock: with no scene_map the KPI docks to
# the right (index 0) instead of the old bottom-left corner.
kpi_asset = next(
⋮----
card_region = graphic_frame[310:410, 950:1230].astype(float)
⋮----
outside_card = graphic_frame[10, 640].astype(int)
⋮----
perspective_frame = _extract_rgb(
center = perspective_frame[360, 640].astype(int)
⋮----
behind_frame = _extract_rgb(
presenter_center = behind_frame[360, 640].astype(int)
⋮----
yellow = (
⋮----
def test_mcp_tools_templates_render_and_errors(tmp_path: Path) -> None
⋮----
async def _run() -> tuple[dict, dict, dict, dict]
⋮----
tools = await client.list_tools()
⋮----
templates = await client.call_tool("motion_templates", {})
unknown = await client.call_tool(
health = await client.call_tool("motion_health", {})
⋮----
async def _render() -> dict
⋮----
rendered = await client.call_tool(
⋮----
rendered = asyncio.run(_render())
⋮----
def test_mcp_apply_structured_errors(tmp_path: Path) -> None
⋮----
video = _make_video(tmp_path / "base.mp4", seconds=6.0)
⋮----
async def _run() -> tuple[dict, dict]
⋮----
empty = await client.call_tool(
out_of_bounds = await client.call_tool(
⋮----
# duration 4s window itself is within matte limit; timeline bounds
# (end 9 > edited 6) must be reported as out of bounds by pipeline
⋮----
def test_cli_health_templates_subprocess() -> None
⋮----
health = subprocess.run(
⋮----
health_payload = json.loads(health.stdout)
⋮----
templates = subprocess.run(
⋮----
templates_payload = json.loads(templates.stdout)
⋮----
home = tmp_path / "home"
⋮----
target = tmp_path / "project"
⋮----
original_agents = "# existing vf-cut guide\n"
⋮----
config = {
⋮----
summary = setup_local.run(
⋮----
persisted = json.loads(
⋮----
entry = persisted["mcp"]["vf-motion"]
⋮----
global_dir = home / ".config" / "opencode"
⋮----
def test_wrappers_agents_and_readme_contract() -> None
⋮----
install_wrapper = (ROOT / "instalar_vf_motion.bat").read_text(
prepare_wrapper = (
agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
readme = (ROOT / "README.md").read_text(encoding="utf-8")
⋮----
def _make_red_blue_video(path: Path) -> Path
⋮----
def _job_2b(tmp_path: Path, video: Path) -> Path
⋮----
work = tmp_path / "job2b"
⋮----
# Edited: [0,2) shows source red [0,2); [2,6) shows source blue
# [4,8). Edited-as-source sampling of [2,4] would be red.
clips = [
⋮----
video = _make_red_blue_video(tmp_path / "base2b.mp4")
job_path = _job_2b(tmp_path, video)
⋮----
sign_asset = manifest.assets[0]
⋮----
frame = _extract_rgb(Path(rendered.output_path), 3.0, tmp_path)
center = frame[HEIGHT // 2, WIDTH // 2].astype(int)
# Presenter matte at edited t=1.0 local must come from the blue
# source segment [4,6], not the red edited-as-source [2,4].
⋮----
def test_web_scroll_invalid_url_fails_closed(tmp_path: Path) -> None
⋮----
payload = mcp_server.motion_capture_web_scroll_impl(
⋮----
def _write_tall_page(path: Path) -> Path
⋮----
def _serve_page(tmp_path: Path) -> tuple[object, str]
⋮----
server = http.server.ThreadingHTTPServer(
thread = threading.Thread(target=server.serve_forever, daemon=True)
⋮----
url = f"http://127.0.0.1:{server.server_address[1]}/page.html"
⋮----
def test_web_scroll_capture_real_browser(tmp_path: Path) -> None
⋮----
server.shutdown()  # type: ignore[attr-defined]
⋮----
@pytest.mark.integration
def test_pipeline_web_scroll_kind(tmp_path: Path) -> None
⋮----
asset = manifest.assets[0]
⋮----
@pytest.mark.integration
def test_camera_fx_zoom_and_punch_melt_on_v1(tmp_path: Path) -> None
⋮----
# Static white bar on black: zooming V1 moves the bar outward.
patterned = tmp_path / "pattern.mp4"
⋮----
job_path = _job(tmp_path, patterned)
output = tmp_path / "camera fx out"
⋮----
manifest = read_json_model(Path(result.manifest_path), StageManifest)
fx_items = manifest.meta["v1_camera_fx"]
⋮----
punch_widths = [int(kf["width"]) for kf in fx_items[1]["keyframes"]]
⋮----
rects = []
⋮----
service_el = item.find("property[@name='mlt_service']")
rect_el = item.find("property[@name='rect']")
⋮----
def bar_centroid(seconds: float) -> float
⋮----
frame = _extract_rgb(Path(rendered.output_path), seconds, tmp_path)
band = frame[300:420].astype(int)
white = (
⋮----
early = bar_centroid(0.6)
late = bar_centroid(2.4)
⋮----
portrait = tmp_path / "portrait.png"
⋮----
@pytest.mark.integration
def test_text_behind_matte_fallback_keeps_sign(tmp_path: Path) -> None
⋮----
item = {
⋮----
sign = manifest.assets[0]
⋮----
by_id = {asset.asset_id: asset for asset in manifest.assets}
⋮----
fx_items = manifest.meta.get("v1_camera_fx") or []
⋮----
snapshots: list[tuple[int, list[str]]] = []
original_write = pipeline_module.write_json_atomic
⋮----
def recording_write(path, payload, *args, **kwargs)
⋮----
progress = [
⋮----
latest_by_completed: dict[int, list[str]] = {}
⋮----
fixture = _make_webm_fixture(tmp_path / "sign_fixture.webm", alpha=True)
output = tmp_path / "matte live out"
⋮----
def fake_render_graphic(*, dest, **kwargs)
⋮----
seen: dict = {}
⋮----
def fake_matte(source_video, source_segments, output_webm, **kwargs)
⋮----
snap_path = pipeline_module._motion_result_path(output)
snapshot = json.loads(snap_path.read_text(encoding="utf-8"))
⋮----
callback = kwargs.get("progress_callback")
⋮----
updated = json.loads(snap_path.read_text(encoding="utf-8"))
⋮----
payload = mcp_server.motion_apply_impl(
⋮----
output = tmp_path / "persp catalog out"
⋮----
result_path = Path(result.result_json_path)
⋮----
persisted = json.loads(result_path.read_text(encoding="utf-8"))
⋮----
@pytest.mark.integration
def test_camera_fx_new_effects_melt(tmp_path: Path) -> None
⋮----
micro_frames = fx_items[1]["keyframes"]
⋮----
frame = _extract_rgb(
⋮----
def test_apply_three_graphics_isolated_completed(tmp_path: Path) -> None
⋮----
items = [
⋮----
calls = {"count": 0}
original_batch = pipeline_module.render_html_alpha_webm_batch
⋮----
def failing_batch(jobs, **kwargs)
⋮----
probes = dict(probes)
errors = dict(errors)
⋮----
output_dir = tmp_path / "failing apply out"
⋮----
statuses = {
⋮----
output_dir = tmp_path / "collision out"
⋮----
captured: list[int] = []
original_template = pipeline_module.render_template
⋮----
def capturing_template(*args, **kwargs)
⋮----
def test_perspective_polished_png_and_ramp(tmp_path: Path) -> None
⋮----
image_path = tmp_path / "portrait.png"
⋮----
ramp = asset.meta["transform_keyframes"]
⋮----
def _make_webm_fixture(path: Path, *, alpha: bool) -> Path
⋮----
source = "color=c=red@0.5:s=1280x720:d=2:r=30,format=yuva420p"
pix_fmt = "yuva420p"
⋮----
source = "color=c=blue:s=1280x720:d=1:r=30"
pix_fmt = "yuv420p"
⋮----
def test_apply_anchor_text_aligns_and_missing_warns(tmp_path: Path) -> None
⋮----
anchored = by_id["g01"]
# "simulada" is spoken at edited t=3.0; never start before it.
⋮----
def test_apply_enforces_reading_time(tmp_path: Path) -> None
⋮----
# The fixture has a V2 B-roll starting at 3.0 s; the reading-time
# extension stops at 2.9 s instead of invading it.
⋮----
def test_normalize_clamps_reading_extension_before_next_v3_item() -> None
⋮----
fixture = _make_webm_fixture(
⋮----
def counting_render(**kwargs)
⋮----
output_dir = tmp_path / "reuse out"
⋮----
dest = output_dir / "assets" / "motion" / "g01.webm"
⋮----
def test_apply_prerendered_opaque_webm_fails_closed(tmp_path: Path) -> None
⋮----
fixture = _make_webm_fixture(tmp_path / "opaque.webm", alpha=False)
⋮----
def counting_batch(jobs, **kwargs)
⋮----
output_dir = tmp_path / "cache out"
⋮----
first = apply_motion_project(
⋮----
hash_path = output_dir / "assets" / "motion" / ".cache_gfx.hash"
⋮----
second = apply_motion_project(
⋮----
manifest = read_json_model(Path(second.manifest_path), StageManifest)
⋮----
changed = dict(item)
⋮----
third = apply_motion_project(
⋮----
manifest3 = read_json_model(
⋮----
graphics = sorted(
⋮----
by_id = {
⋮----
entry = by_id[asset_id]
⋮----
def _normalize_transcript(video: Path) -> EditedTranscript
⋮----
video = tmp_path / "source.mp4"
⋮----
transcript = _normalize_transcript(video)
scene_map = SceneMap(
placement = _MP(
⋮----
item = normalized[0]
⋮----
explicit = _MP(
⋮----
def test_motion_locate_phrase_impl(tmp_path: Path) -> None
⋮----
payload = mcp_server.motion_locate_phrase_impl(
⋮----
@pytest.mark.integration
def test_apply_prompt_card_anchor_e2e(tmp_path: Path) -> None
⋮----
job = read_json_model(job_path, JobState)
job = job.model_copy(update={"channel_profile": "dark_channel"})
⋮----
payload = mcp_server.motion_suggest_camera_fx_impl(
⋮----
@pytest.mark.integration
def test_apply_camera_fx_drop_in_on_v1(tmp_path: Path) -> None
⋮----
fx = manifest.meta.get("v1_camera_fx") or []
⋮----
@pytest.mark.integration
def test_apply_background_status_and_cancel(tmp_path: Path) -> None
⋮----
output = tmp_path / "bg out"
⋮----
seen_running: dict | None = None
deadline = _time.monotonic() + 120.0
final: dict = {}
⋮----
final = mcp_server.motion_status_impl(str(output))
⋮----
seen_running = final
⋮----
cancelled = mcp_server.motion_cancel_impl(str(output))
⋮----
@pytest.mark.integration
def test_apply_background_completes(tmp_path: Path) -> None
⋮----
output = tmp_path / "bg done"
⋮----
deadline = _time.monotonic() + 180.0
⋮----
work = job_path.parent
manifests = work / "manifests"
⋮----
extra: dict[str, str] = {}
⋮----
path = manifests / f"{stage}.json"
⋮----
stage=stage,  # type: ignore[arg-type]
⋮----
job = read_json_model(job_path, JobState).model_copy(
⋮----
overrides = tmp_path / "motion_overrides.json"
⋮----
seen_stale: list[list[str]] = []
⋮----
def fake_refresh(path: Path) -> dict
⋮----
current = read_json_model(Path(path), JobState)
⋮----
outcome = apply_motion_review(
⋮----
@pytest.mark.integration
def test_motion_status_live_elapsed_and_items(tmp_path: Path) -> None
⋮----
output = tmp_path / "live out"
⋮----
first = mcp_server.motion_status_impl(str(output))
⋮----
second = mcp_server.motion_status_impl(str(output))
⋮----
seen_items: list = list(second.get("items_status") or [])
⋮----
current = mcp_server.motion_status_impl(str(output))
seen_items = list(current.get("items_status") or [])
⋮----
input_job_path = _job(tmp_path, video)
output = tmp_path / "short proj"
state_dir = output / "_dados" / "state"
⋮----
short_kdenlive = output / "short_01.kdenlive"
⋮----
job = read_json_model(input_job_path, JobState).model_copy(
short_job_path = state_dir / "short_01_job_state.json"
⋮----
review_path = output / "_dados" / "revisao" / "review_motion.html"
⋮----
review_text = review_path.read_text(encoding="utf-8")
relative_links = _re.findall(
⋮----
def test_resolve_face_safe_dock_sides_and_center_never_auto() -> None
⋮----
valid_params = {
⋮----
def placement(template: str, **kwargs)
⋮----
template=template,  # type: ignore[arg-type]
⋮----
central = SceneMap(segments=[_dock_segment(cx=0.52)])
⋮----
def test_resolve_face_safe_dock_screen_recording_edges_no_warning() -> None
⋮----
screen = SceneMap(
warnings: list[str] = []
graphic = _MP(
⋮----
footer = _MP(
warnings2: list[str] = []
⋮----
def test_webm_cache_digest_includes_dock() -> None
⋮----
profile = KdenliveProfile(
base = _MP(
docked = base.model_copy(update={"dock": "right"})
digest_auto = _webm_cache_digest(
digest_right = _webm_cache_digest(
⋮----
scene_path = job_path.parent / "scene_map.json"
⋮----
output = tmp_path / "fx only out"
⋮----
status = mcp_server.motion_status_impl(str(output))
⋮----
legendas = work / "_dados" / "legendas"
⋮----
payload = {
⋮----
def test_effective_screen_zone_follows_resolved_dock() -> None
⋮----
explicit = graphic.model_copy(
⋮----
legendas = job_path.parent / "_dados" / "legendas"
⋮----
output = tmp_path / "dock out"
out_legendas = output / "_dados" / "legendas"
⋮----
asset = next(
⋮----
result = mcp_server.motion_render_graphic_impl(
⋮----
webm = Path(result["path"])
raw = tmp_path / "frame.png"
⋮----
frame = np.asarray(image.convert("RGBA"))
alpha = frame[:, :, 3]
⋮----
out = tmp_path / "proj"
state = out / "_dados" / "state"
⋮----
media = tmp_path / "media.mp4"
⋮----
output = tmp_path / "parallel out"
matte_started = threading.Event()
batch_started = threading.Event()
overlap = {"value": False}
seen_snapshots: list[dict] = []
⋮----
snapshot_path = pipeline_module._motion_result_path(output)
⋮----
def fake_batch(jobs, **kwargs)
⋮----
probes = {}
⋮----
during = seen_snapshots[0]
⋮----
transcript = read_json_model(
⋮----
empty = TimelineOccupancy(windows=[])
⋮----
occupied = TimelineOccupancy(
````

## File: vf-audio/instalar_vf_audio.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-audio v1.19.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-audio/preparar_pasta_vf_audio.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-audio v1.19.0 - wrapper do preparador unificado vf-studio
if not exist "%ROOT%\preparar_pasta_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\preparar_pasta_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-broll/instalar_vf_broll.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-broll v1.20.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-broll/preparar_pasta_vf_broll.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-broll v1.20.0 - wrapper do preparador unificado vf-studio
if not exist "%ROOT%\preparar_pasta_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\preparar_pasta_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-captions/src/vf_captions/__init__.py
````python
"""vf-captions: selective Kdenlive karaoke captions."""
⋮----
__version__ = "1.19.0"
⋮----
__all__ = ["__version__", "apply_size_and_position"]
````

## File: vf-captions/src/vf_captions/pipeline.py
````python
"""Kdenlive-first caption pipeline with opt-in MP4 rendering."""
⋮----
HighlightMode = Literal["active_word", "karaoke_fill"]
⋮----
def _resolve_path(base: Path, raw: str) -> Path
⋮----
path = Path(raw).expanduser()
⋮----
raw = (
⋮----
path = _resolve_path(job_path.parent, raw)
⋮----
transcript = read_json_model(path, EditedTranscript)
⋮----
base_path = _resolve_path(
base = read_json_model(base_path, BaseTimeline)
⋮----
name = project_name
⋮----
name = name[: -len(".kdenlive")]
⋮----
base = base_timeline_from_video(video_path)
base_path = output_dir / "base_timeline.json"
⋮----
job = JobState(
job_path = output_dir / "job_state.json"
⋮----
"""Locate vf-cut's ``aligned_words.json`` near the job state."""
candidates: list[Path] = []
⋮----
seen: set[Path] = set()
⋮----
resolved = candidate.resolve()
⋮----
"""Explain suggested moments dropped or substituted by collisions.

    ``suggested`` is the unconstrained smart selection; anything not
    present in the final ``selected`` list is reported with a
    ``collision_v3`` (motion V3/V4), ``collision_v2`` (B-roll V2) or
    ``substituted`` reason, plus the overlapping replacement when one
    exists.
    """
selected_keys = {
diff: list[dict[str, Any]] = []
⋮----
key = (round(moment.start_sec, 3), round(moment.end_sec, 3))
⋮----
reason = "collision_v3"
⋮----
reason = "collision_v2"
⋮----
reason = "substituted"
entry: dict[str, Any] = {
replacement = next(
⋮----
"""Words whose timing was reused from the vf-cut alignments.

    ``reused_cut_alignments`` counts sentences; when every
    intersecting sentence was reused, all of its words count. In
    mixed alignments only embedded-CTC words are attributable.
    """
reused = int(alignment.get("reused_cut_alignments", 0) or 0)
⋮----
intersecting = [
⋮----
names: list[str] = []
⋮----
name = chunk.preset.name
⋮----
candidates = [
audio_manifest = (job.manifests or {}).get("audio")
⋮----
payload = json.loads(
⋮----
payload = {}
assets = payload.get("assets") if isinstance(payload, dict) else None
⋮----
raw = str(asset.get("path") or "")
⋮----
"""Edited-timeline mono 16 kHz audio, best-effort (or ``None``).

    Prefers ``dialogue_a1_norm.wav``; otherwise rebuilds the edited
    track by concatenating the BaseTimeline audio clip slices from
    the source video. Any failure leaves caption timing untouched.
    """
⋮----
source = _resolve_path(
⋮----
fps = base.profile.fps_num / max(1, base.profile.fps_den)
clips = [
⋮----
total_frames = max(
⋮----
cap_frames = int(needed_until_sec * fps) + 1
total_frames = min(total_frames, cap_frames)
⋮----
buffer = np.zeros(
⋮----
src_start = clip.source_in_frame / fps
src_end = src_start + clip.duration_frames / fps
⋮----
wav_path = Path(handle.name)
⋮----
offset = int(clip.timeline_in_frame / fps * 16000)
segment = np.asarray(segment, dtype=np.float64).reshape(-1)
end = min(buffer.size, offset + segment.size)
⋮----
except Exception:  # noqa: BLE001 - acoustic clamp is best-effort
⋮----
"""Windows of motion assets sitting in the bottom screen zone."""
raw = (job.manifests or {}).get("motion")
⋮----
manifest_path = _resolve_path(job_path.parent, raw)
⋮----
manifest = read_json_model(manifest_path, StageManifest)
⋮----
"""Occupied windows from the shared bus, manifest fallback."""
⋮----
occupancy = load_timeline_occupancy(job_path)
except Exception:  # noqa: BLE001 - best-effort bus read
occupancy = None
⋮----
return occupancy.intervals(tracks=tracks)  # type: ignore[arg-type]
⋮----
"""Approved asset windows of one stage manifest (best-effort)."""
raw = (job.manifests or {}).get(stage)
⋮----
_gen_started = time.perf_counter()
⋮----
output = Path(output_dir)
⋮----
job_path = _prepare_job_copy(
job = read_json_model(job_path, JobState)
⋮----
video = Path(str(video_path)).expanduser().resolve()
⋮----
_job_glossary = tuple(
_job_corrections = dict(
effective_text_corrections: dict[str, str] = {
_effective_glossary = tuple(
⋮----
transcript = sanitize_transcript_text(
explicit_ranges = [
effective_mode: CaptionMode = (
selected_moments: list[SmartCaptionMoment] = []
selection_diff: list[dict[str, Any]] = []
computed_ranges = explicit_ranges
_job_profile = None
_effective_profile_name = channel_profile or str(
⋮----
_job_profile = load_channel_profile(
effective_allow_over_broll = (
_portrait = transcript.height > transcript.width
⋮----
effective_caption_size: CaptionSize = caption_size
⋮----
effective_caption_size = "grande"
⋮----
effective_caption_size = _job_profile.caption_size
⋮----
effective_caption_size = "media"
⋮----
effective_caption_position: CaptionPosition = caption_position
⋮----
effective_caption_position = "lower_third"
⋮----
effective_caption_position = _job_profile.caption_position
⋮----
effective_caption_position = "bottom"
rotation_sizes = [item for item in size_rotation if item]
⋮----
computed_ranges = []
⋮----
computed_ranges = select_first_seconds_range(
⋮----
blocked_windows = _occupancy_windows(
soft_windows = (
smart_kwargs: dict[str, Any] = {
selected_moments = select_smart_caption_ranges(
suggested_moments = select_smart_caption_ranges(
selection_diff = _selection_diff(
⋮----
# Contiguous chronological bands: moment i of N takes
# rotation band i * len(rotation) // N (1st third
# pequena, 2nd media, 3rd grande for the 3-size list).
selected_moments = [
computed_ranges = [
⋮----
effective_channel_profile = channel_profile or str(
⋮----
_profile = load_channel_profile(
⋮----
theme = _profile.theme
⋮----
preset = _profile.caption_preset
source_video = _resolve_path(job_path.parent, job.source_video)
range_windows = [
⋮----
find_dirs: list[Path] = []
⋮----
cut_aligned_words_path = _find_cut_aligned_words(
⋮----
reused_cut_alignments = int(
reused_cut_words_count = _reused_cut_words_count(
⋮----
alignment_applied = bool(alignment.get("applied"))
effective_tail_linger_sec = min(float(tail_linger_sec), 0.25)
chunk_warnings: list[str] = []
tail_linger_notes: list[str] = []
max_sentence_tail_expand_sec = (
brand_theme = (
chunks = build_caption_chunks(
sizes_used: list[str] = []
⋮----
chunk_size = chunk.caption_size or effective_caption_size
⋮----
clamped_chunks_count = 0
has_dialogue_wav = any(
edited_audio = None
⋮----
edited_audio = _load_edited_audio_16k(
⋮----
envelope = load_audio_envelope(job)
⋮----
collision_shifts = 0
⋮----
# Centered captions already sit outside the bottom
# band; forcing \an8 would move them to the top.
⋮----
chunk_warnings = [
range_presets = _range_presets(computed_ranges, selected_moments)
source_stem = Path(job.source_video).stem
stage_path: Path | None = None
job_stem = (
short_stem = (
⋮----
stem = _project_stem(job, project_name)
⋮----
stem = f"{short_stem}_captions"
⋮----
stem = f"{source_stem}_captions"
⋮----
stage_path = None
_use_dados = int(getattr(job, "layout_version", 1) or 1) >= 2 or (
_layout = ensure_project_layout(output) if _use_dados else None
ass_path = (
srt_path = (
⋮----
total_dialogues = dialogue_count(chunks, highlight_mode)
first_start = chunks[0].start_sec
last_end = chunks[-1].end_sec
caption_plan = CaptionPlan(
plan_path = (
⋮----
replay_spec: dict[str, Any] = {
manifest = StageManifest(
manifest_path = (
⋮----
sidecar_ass = kdenlive_path.with_name(
⋮----
except Exception as exc:  # noqa: BLE001 - reported in warnings
⋮----
"""Re-run caption generation from the stored ``replay_spec``.

    The spec lives in ``manifests/captions.json -> meta`` and keeps
    only serializable generation parameters, so downstream refresh
    (e.g. after a B-roll review) recomputes occupancy/anticollision
    against the current manifests without sibling imports.
    """
job_path = Path(job_state_path).expanduser().resolve()
⋮----
raw = (job.manifests or {}).get("captions")
spec: Any = None
⋮----
manifest = read_json_model(
⋮----
manifest = None
⋮----
spec = (manifest.meta or {}).get("replay_spec")
⋮----
spec = dict(spec)
output_dir = Path(str(spec.pop("output_dir", job_path.parent)))
⋮----
project = Path(kdenlive_path)
output = (
````

## File: vf-captions/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-captions"
version = "1.19.0"
description = "Kdenlive-native selective karaoke captions for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "numpy>=1.26",
    "pydantic>=2.8",
    "vf-core",
]

[project.optional-dependencies]
asr = ["vf-core[asr]"]
align = [
    "torch>=2.5",
    "transformers>=4.48",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-captions = "vf_captions.cli:main"
vf-captions-mcp = "vf_captions.mcp_server:main"

[[tool.uv.index]]
name = "pytorch-cu128"
url = "https://download.pytorch.org/whl/cu128"
explicit = true

[tool.uv.sources]
torch = { index = "pytorch-cu128" }
vf-core = { path = "../vf-core", editable = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_captions"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_captions/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that require melt or long media jobs",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_captions"]
````

## File: vf-audio/src/vf_audio/__init__.py
````python
"""Free music/SFX search, dialogue gain and ducking for VF Studio."""
⋮----
__version__ = "1.19.0"
````

## File: vf-audio/tests/test_audio_phase4_mcp_cli_setup.py
````python
ROOT = Path(__file__).resolve().parents[1]
⋮----
ffmpeg = find_ffmpeg()
⋮----
tokens = text.split()
share = (end - start) / len(tokens)
words = [
⋮----
def _audio_job(tmp_path: Path) -> tuple[Path, Path]
⋮----
source = tmp_path / "source.mp4"
⋮----
transcript = EditedTranscript(
transcript_path = tmp_path / "edited_transcript.json"
⋮----
clip = KdenliveClipItem(
base = BaseTimeline(
base_path = tmp_path / "base_timeline.json"
⋮----
job = JobState(
job_path = tmp_path / "job_state.json"
⋮----
def test_mcp_tools_registered_and_full_flow(tmp_path: Path) -> None
⋮----
media = tmp_path / "media"
sfx_file = _tone_wav(media / "sfx" / "whoosh.wav", seconds=1.0, freq=880)
music_file = _tone_wav(
output = tmp_path / "out"
⋮----
async def _run() -> tuple[dict, dict, dict, dict]
⋮----
tools = await client.list_tools()
⋮----
health = await client.call_tool("audio_health", {})
suggestions = await client.call_tool(
search = await client.call_tool(
candidate = search.data["candidates"][0]
applied = await client.call_tool(
⋮----
report = validate_kdenlive_file(Path(applied["kdenlive_path"]))
⋮----
manifest = read_json_model(
⋮----
def test_mcp_structured_errors(tmp_path: Path) -> None
⋮----
tone = _tone_wav(tmp_path / "tone.wav", seconds=1.0, freq=440)
⋮----
async def _run() -> tuple[dict, dict, dict]
⋮----
no_input = await client.call_tool(
empty = await client.call_tool(
empty_query = await client.call_tool(
⋮----
def test_cli_health_and_suggest_subprocess(tmp_path: Path) -> None
⋮----
health = subprocess.run(
⋮----
health_payload = json.loads(health.stdout)
⋮----
suggest = subprocess.run(
⋮----
suggest_payload = json.loads(suggest.stdout)
⋮----
home = tmp_path / "home"
⋮----
target = tmp_path / "project"
⋮----
original_agents = "# existing vf-cut guide\n"
⋮----
config = {
⋮----
summary = setup_local.run(
⋮----
persisted = json.loads(
⋮----
entry = persisted["mcp"]["vf-audio"]
⋮----
global_dir = home / ".config" / "opencode"
⋮----
def test_wrappers_agents_and_readme_contract() -> None
⋮----
install_wrapper = (ROOT / "instalar_vf_audio.bat").read_text(
prepare_wrapper = (
agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
readme = (ROOT / "README.md").read_text(encoding="utf-8")
⋮----
def test_mcp_candidate_not_found_error_code(tmp_path: Path) -> None
⋮----
async def _run() -> dict
⋮----
payload = asyncio.run(_run())
⋮----
payload = mcp_server.audio_health_impl("")
summary = payload["capability_summary"]
⋮----
captured: dict[str, object] = {}
profile = ChannelProfile(
⋮----
def fake_search(_query, _out, **kwargs)
⋮----
payload = mcp_server.audio_search_impl(
⋮----
def test_find_captions_plan_dados_legendas(tmp_path: Path) -> None
⋮----
work = tmp_path / "proj"
legendas = work / "_dados" / "legendas"
⋮----
job = _JobState(
job_path = work / "_dados" / "state" / "job_state.json"
⋮----
def test_audio_search_batch_mcp_and_cli(tmp_path: Path) -> None
⋮----
whoosh_file = _tone_wav(
queries = [
output = tmp_path / "mcp batch out"
payload = mcp_server.audio_search_batch_impl(
⋮----
catalog_path = output / "audio_catalog.json"
⋮----
catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
⋮----
queries_file = tmp_path / "queries.json"
⋮----
cli_output = tmp_path / "cli batch out"
completed = subprocess.run(
⋮----
cli_payload = json.loads(completed.stdout)
````

## File: vf-audio/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-audio"
version = "1.19.0"
description = "Free music/SFX search, dialogue gain and ducking for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "httpx>=0.27",
    "numpy>=1.26",
    "pydantic>=2.8",
    "vf-core",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-audio = "vf_audio.cli:main"
vf-audio-mcp = "vf_audio.mcp_server:main"

[tool.uv.sources]
vf-core = { path = "../vf-core", editable = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_audio"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_audio/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that require melt or long media jobs",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_audio"]
````

## File: vf-broll/src/vf_broll/__init__.py
````python
"""Free B-roll search and Ken Burns Kdenlive projects."""
⋮----
__version__ = "1.20.0"
````

## File: vf-broll/src/vf_broll/pipeline.py
````python
"""Kdenlive-first B-roll pipeline with opt-in melt rendering."""
⋮----
def _clean_source_url(value: str) -> str
⋮----
def _resolve_path(base: Path, raw: str) -> Path
⋮----
path = Path(raw).expanduser()
⋮----
source = _resolve_path(
⋮----
base = base_timeline_from_video(video_path)
base_path = output_dir / "base_timeline.json"
⋮----
job = JobState(
job_path = output_dir / "job_state.json"
⋮----
def _unique_id(raw: str, used: set[str]) -> str
⋮----
candidate = raw
index = 2
⋮----
candidate = f"{raw}_{index}"
⋮----
def _even_dimension(value: float) -> int
⋮----
rounded = int(round(value))
⋮----
target_size = (
temporary = dest.with_name(
⋮----
fitted = ImageOps.fit(
⋮----
def _image_size(path: Path) -> tuple[int, int]
⋮----
def _save_png_atomic(image: Image.Image, dest: Path) -> Path
⋮----
rgb = ImageOps.exif_transpose(image).convert("RGB")
background = ImageOps.fit(rgb, target_size, method=Image.LANCZOS)
background = background.filter(ImageFilter.GaussianBlur(24))
background = ImageEnhance.Brightness(background).enhance(0.65)
foreground = ImageOps.contain(rgb, target_size, method=Image.LANCZOS)
canvas = background.convert("RGBA")
offset = (
⋮----
rgba = ImageOps.exif_transpose(image).convert("RGBA")
foreground = ImageOps.contain(
canvas = Image.new("RGBA", target_size, (0, 0, 0, 0))
⋮----
"""Cut one placement window, normalized to the exact canvas frame.

    The prepared ``.mkv`` already carries the cover crop (scale +
    center crop to canvas size), so envelope clips must never add a
    second ``avfilter.crop`` on top of it. The output duration is
    the exact slot duration (looped when the source window is short).
    """
⋮----
width = int(profile.width)
height = int(profile.height)
fps_value = max(
graph = (
available_sec = float(probe.duration_sec) - float(source_in_sec)
prepare_sec = float(duration_sec) + 0.12
args: list[str] = [find_ffmpeg(), "-y"]
⋮----
fps_value = max(1, int(round(profile.fps_num / max(1, profile.fps_den))))
⋮----
args: list[str] = [
⋮----
"""``probe_media`` memoized by resolved path for one apply call."""
⋮----
key = str(Path(path).resolve())
⋮----
hit = cache.get(key)
⋮----
probed = probe_media(path)
⋮----
duration_frames = max(
fade_in_frames = (
fade_out_frames = _frame_at(
meta: dict[str, object] = {
⋮----
bg_entry: AssetEntry | None = None
⋮----
prepared = _prepare_blur_bg_image(
⋮----
bg_prepared = _prepare_cover_image(
bg_entry = _background_asset_entry(
prepared = _prepare_contain_rgba(
⋮----
prepared = _prepare_cover_image(
⋮----
asset_path = prepared
kind: Literal["image", "video"] = "image"
⋮----
probe = _probe_cached(local, probe_cache, probe_lock)
⋮----
clip_seconds = placement.end_sec - placement.start_sec
source_in_sec = min(
⋮----
prepared = _prepare_custom_fg_video(
⋮----
prepared = _prepare_blur_bg_video(
⋮----
prepared = _prepare_video_clip(
prepared_probe = _probe_cached(
⋮----
kind = "video"
entry = AssetEntry(
⋮----
"""Prepare one placement in isolation (safe for worker threads).

    Returns ``(entry, bg_entry, upscaled_warning)``; the caller
    consolidates results by original index so assets, review items
    and warnings keep the exact sequential order.
    """
⋮----
warning: str | None = None
⋮----
warning = (
fit_mode = _resolve_fit_mode(
bg_path = (
⋮----
resolved = _resolve_path(job_path.parent, job.edited_transcript_path)
⋮----
merged: dict[str, dict[str, Any]] = {}
⋮----
catalog_path = base / "broll_catalog.json"
⋮----
payload = json.loads(
⋮----
"""Merge catalog credits onto a placement (catalog wins).

    With a ``candidate_id`` present, non-empty catalog fields
    (creator/license/version/source_url/provider) replace stale or
    placeholder placement values so prepared assets never carry
    ``unknown`` credits for catalogued media. Unknown ids fail
    closed unless an explicit ``local_path`` is also given.
    """
⋮----
entry = catalog.get(placement.candidate_id)
⋮----
def _pick(field: str, current: str) -> str
⋮----
value = entry.get(field)
⋮----
"""Other catalog candidates from the same query/kind (max 4)."""
⋮----
own = catalog.get(placement.candidate_id) or {}
own_query = str(own.get("query") or "")
⋮----
alternatives: list[dict[str, Any]] = []
⋮----
items = payload.get("items") if isinstance(payload, dict) else payload
⋮----
by_asset = {placement.asset_id: placement for placement in placements}
⋮----
def slot_key(pair: tuple[int, object]) -> tuple[int, int]
⋮----
raw_slot = item.get("slot_index") if isinstance(item, dict) else None
slot = (
⋮----
result: list[BrollPlacement] = []
⋮----
base_placement = by_asset.get(str(item.get("asset_id") or ""))
⋮----
update: dict[str, Any] = {}
⋮----
update["start_sec"] = float(item["start_sec"])  # type: ignore[arg-type]
⋮----
update["end_sec"] = float(item["end_sec"])  # type: ignore[arg-type]
⋮----
mode = placement.fit_mode
⋮----
mode = default_fit_mode
⋮----
probed = _probe_cached(local, probe_cache, probe_lock)
⋮----
src_ar = src_w / src_h
canvas_ar = profile.width / profile.height
⋮----
raw = placement.background_image_path or default_background
⋮----
resolved = Path(raw).expanduser()
⋮----
resolved = output / resolved
⋮----
def cleanup_unused_broll_pool(output_dir: Path) -> dict[str, Any]
⋮----
"""Delete ``broll_pool/`` downloads not referenced by the manifest.

    Fails closed when ``manifests/broll.json`` is missing. The pool
    catalog JSON is never removed.
    """
output = Path(output_dir)
manifest_path = next(
⋮----
referenced_paths: set[str] = set()
referenced_names: set[str] = set()
assets = payload.get("assets") if isinstance(payload, dict) else None
⋮----
raw = str(asset.get("path") or "")
⋮----
pool_dir = output / "broll_pool"
removed: list[str] = []
freed_bytes = 0
kept_referenced_count = 0
pool_dirs = [pool_dir, output / "_dados" / "assets" / "broll"]
⋮----
ordered = sorted(
merged: list[tuple[float, float]] = []
⋮----
gaps: list[tuple[float, float]] = []
cursor = float(start)
limit = float(end)
⋮----
clipped_start = max(block_start, start)
clipped_end = min(block_end, limit)
⋮----
cursor = max(cursor, clipped_end)
⋮----
warnings: list[str] = []
⋮----
screen_windows = [
⋮----
duration = max(
⋮----
result = list(placements)
⋮----
start = float(placement.start_sec)
end = float(placement.end_sec)
overlap = any(
⋮----
span = end - start
⋮----
blockers = list(screen_windows)
⋮----
best_start: float | None = None
best_distance: float | None = None
⋮----
candidate_start = max(
distance = abs(candidate_start - start)
⋮----
best_start = candidate_start
best_distance = distance
⋮----
new_start = round(best_start, 6)
new_end = round(best_start + span, 6)
delta = new_start - start
update: dict[str, Any] = {
⋮----
"""Guarantee strict non-overlap of approved placements in V2.

    Approved placements are processed in start order: when the next
    starts before ``prev.end + 0.10``, the previous end is trimmed if
    it keeps >= 1.8 s; otherwise the next start is pushed to
    ``prev.end + 0.10`` if it keeps >= 1.5 s, else it is dropped with
    a ``broll_overlap_dropped`` warning. Unapproved placements keep
    their windows (review-only). Output is chronological.
    """
⋮----
approved = sorted(
kept_approved: list[BrollPlacement] = []
⋮----
previous = kept_approved[-1]
⋮----
trimmed_end = float(placement.start_sec) - min_gap_sec
⋮----
pushed_start = float(previous.end_sec) + min_gap_sec
⋮----
# Unapproved placements keep their windows; output chronological.
normalized = [
⋮----
"""Resolve ``anchor_phrase`` placements via ``locate_phrase``."""
resolved: list[BrollPlacement] = []
⋮----
matches = locate_phrase(
explicit_ok = placement.end_sec > placement.start_sec > 0
⋮----
match = matches[0]
lead = min(
start = max(0.0, float(match.start_sec) - lead)
duration = float(placement.duration_sec or 3.2)
actual_lead = round(
⋮----
updated = list(placements)
⋮----
anchored = bool(placement.anchor_phrase or placement.anchor_word)
⋮----
anchor_sec = float(placement.anchor_word_sec)
start_sec = float(placement.start_sec)
⋮----
new_start = max(
new_end = round(new_start + duration, 6)
collision = any(
⋮----
new_lead = round(max(0.0, anchor_sec - new_start), 3)
⋮----
"""Close micro-gaps (< 0.5 s) for continuous full coverage."""
⋮----
ordered = sorted(placements, key=lambda item: item.start_sec)
closed: list[BrollPlacement] = []
⋮----
start = 0.0
⋮----
next_start = float(ordered[index + 1].start_sec)
⋮----
end = next_start
⋮----
end = float(duration_sec)
⋮----
"""Compile B-roll placements into a cumulative Kdenlive project."""
_apply_started = time.perf_counter()
⋮----
parsed = [
⋮----
candidate_local = Path(placement.local_path).expanduser()
⋮----
candidate_local = output / candidate_local
⋮----
transcript: EditedTranscript | None
⋮----
job_path = _prepare_job_copy(Path(job_state_path), output)
job = read_json_model(job_path, JobState)
transcript = _load_transcript_for_broll(
⋮----
video = Path(str(video_path)).expanduser().resolve()
⋮----
channel_profile = resolve_job_profile(job)
⋮----
parsed = _resolve_anchor_phrases(parsed, transcript)
is_full_cover = bool(
⋮----
parsed = _apply_review_overrides(parsed, Path(overrides_path))
⋮----
parsed = _close_full_cover_gaps(
base = _load_base_timeline(job, job_path)
profile = base.profile
⋮----
scene_map = load_scene_map(job)
⋮----
screen_duration = (
⋮----
catalog = _load_broll_catalogs(output, job_path)
resolved: list[tuple[BrollPlacement, Path]] = []
⋮----
placement = _resolve_candidate(placement, catalog)
⋮----
raw_id = placement.candidate_id or (
sanitized = re.sub(
placement = placement.model_copy(
⋮----
_probe = BrollCandidate(
⋮----
provider=placement.provider,  # type: ignore[arg-type]
⋮----
local = Path(placement.local_path).expanduser()
⋮----
local = output / local
⋮----
fallback = (
⋮----
local = fallback
⋮----
_layout2 = int(getattr(job, "layout_version", 1) or 1) >= 2
_layout = ensure_project_layout(output) if _layout2 else None
prepared_dir = (
⋮----
assets: list[AssetEntry] = []
review_items: list[ReviewItem] = []
warnings: list[str] = [*_overlap_warnings, *_anchor_warnings]
_seen_sources: set[str] = set()
duplicate_sources: list[str] = []
⋮----
_keys: list[str] = []
⋮----
_duplicate_hit = next(
⋮----
_dup = _duplicate_hit.split(":", 1)[1]
⋮----
_dup = _local.name
⋮----
_warning = f"broll_duplicate_source_detected: {_dup}"
⋮----
used_ids: set[str] = set()
tasks: list[tuple[BrollPlacement, Path, str]] = [
progress = TaskProgress(output, "broll_apply", len(tasks))
⋮----
cancel_event = threading.Event()
prepared: dict[
⋮----
probe_cache: dict[str, Any] = {}
probe_lock = threading.Lock()
⋮----
errors: dict[int, BaseException] = {}
⋮----
futures = {
⋮----
task_index = futures[future]
⋮----
except BaseException as exc:  # noqa: BLE001 - re-raised below
⋮----
anchor_word = placement.anchor_word
anchor_word_sec = placement.anchor_word_sec
auto_anchored = False
⋮----
picked = _pick_anchor_word(
⋮----
anchor_word = picked.word
anchor_word_sec = min(
auto_anchored = True
⋮----
covered_text = placement.covered_text
⋮----
covered_text = " ".join(
has_anchor = bool(
⋮----
lead_actual = 0.0
⋮----
raw_lead = max(
⋮----
raw_lead = min(MAX_ANCHOR_LEAD_SEC, raw_lead)
lead_actual = round(raw_lead, 3)
⋮----
lead_actual = round(
resolved_meta: dict[str, object] = {
entry = entry.model_copy(
⋮----
bg_entry = bg_entry.model_copy(
⋮----
alternatives = placement.alternatives or _catalog_alternatives(
⋮----
stage_path = None
applied_video_paths: list[str] = []
⋮----
raw_asset_path = Path(asset.path).expanduser()
⋮----
raw_asset_path = output / raw_asset_path
⋮----
resolved_path = str(raw_asset_path.resolve())
⋮----
manifest = StageManifest(
manifest_path = (
⋮----
except Exception as exc:  # noqa: BLE001 - reported in warnings
⋮----
review_path: Path | None = None
⋮----
review_path = build_review_html(
⋮----
"""Rebuild placements from persisted broll manifest assets."""
fps = profile.fps_num / max(1, profile.fps_den)
by_local: dict[str, str] = {}
by_source: dict[str, str] = {}
⋮----
local = str(entry.get("local_path") or "")
⋮----
source_url = str(entry.get("source_url") or "")
⋮----
asset_ids = {asset.asset_id for asset in manifest.assets}
placements: list[BrollPlacement] = []
⋮----
meta = asset.meta or {}
motion = str(meta.get("motion") or "zoom_in")
⋮----
motion = "zoom_in"
transition = str(meta.get("transition") or "auto")
⋮----
transition = "auto"
candidate_id = (
⋮----
motion=motion,  # type: ignore[arg-type]
⋮----
transition=transition,  # type: ignore[arg-type]
⋮----
"""Reapply review overrides in one step (compile+validate+dash).

    Reads the persisted ``manifests/broll.json`` items, applies the
    ``review_overrides.json`` diff (candidate/local swap, approved,
    motion, window), re-runs the apply, validates the final project
    (refreshing ``CREDITS.md``) and regenerates the dashboard.
    """
_ = theme
_ = compile_kdenlive
job_path = Path(job_state_path).expanduser().resolve()
⋮----
raw_manifest = (job.manifests or {}).get("broll")
⋮----
manifest_path = _resolve_path(job_path.parent, raw_manifest)
⋮----
manifest = read_json_model(manifest_path, StageManifest)
⋮----
placements = _placements_from_manifest(
overridden = _apply_review_overrides(
result = apply_broll_project(
downstream_refresh: dict[str, Any] | None = None
result_job_path = Path(result.job_state_path)
⋮----
updated_job = read_json_model(result_job_path, JobState)
except Exception:  # noqa: BLE001 - stale marking is best-effort
updated_job = None
⋮----
newly_stale = [
merged_stale = list(
⋮----
downstream_refresh = refresh_downstream_stages(
validation = validate_final_project(
dashboard = build_project_dashboard_html(
⋮----
"""Render a B-roll .kdenlive to MP4 explicitly through melt."""
project = Path(kdenlive_path)
output = (
````

## File: vf-broll/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-broll"
version = "1.20.0"
description = "Free B-roll search and Ken Burns Kdenlive projects for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "httpx>=0.27",
    "numpy>=1.26",
    "pillow>=10",
    "pydantic>=2.8",
    "vf-core",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-broll = "vf_broll.cli:main"
vf-broll-mcp = "vf_broll.mcp_server:main"

[tool.uv.sources]
vf-core = { path = "../vf-core", editable = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_broll"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_broll/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that require melt or long media jobs",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_broll"]
````

## File: vf-captions/tests/test_captions_phase3_mcp_cli_setup.py
````python
ROOT = Path(__file__).resolve().parents[1]
⋮----
source = tmp_path / "source.mp4"
⋮----
words = [
sentence = EditedSentence(
transcript = EditedTranscript(
transcript_path = tmp_path / "edited_transcript.json"
⋮----
base = BaseTimeline(
base_path = tmp_path / "base_timeline.json"
⋮----
job = JobState(
job_path = tmp_path / "job_state.json"
⋮----
tools = asyncio.run(mcp_server.mcp.get_tools())
⋮----
async def _run() -> tuple[dict, dict, dict]
⋮----
health = await client.call_tool("captions_health", {})
presets = await client.call_tool(
generated = await client.call_tool(
⋮----
report = validate_kdenlive_file(
⋮----
async def _run() -> dict
⋮----
result = await client.call_tool(
⋮----
payload = asyncio.run(_run())
⋮----
def test_mcp_suggest_smart_is_read_only(tmp_path: Path) -> None
⋮----
async def _run() -> tuple[dict, dict]
⋮----
suggestion = await client.call_tool(
missing = await client.call_tool(
⋮----
def test_mcp_generate_smart_mode(tmp_path: Path) -> None
⋮----
generated = asyncio.run(_run())
⋮----
ass_text = Path(generated["ass_path"]).read_text(encoding="utf-8")
⋮----
def test_mcp_generate_ctc_without_align_extra(tmp_path: Path) -> None
⋮----
def test_cli_suggest_smart_subprocess(tmp_path: Path) -> None
⋮----
result = subprocess.run(
⋮----
payload = json.loads(result.stdout)
⋮----
def test_cli_health_subprocess() -> None
⋮----
home = tmp_path / "home"
⋮----
target = tmp_path / "project"
⋮----
original_agents = "# existing vf-cut guide\n"
⋮----
config = {
⋮----
summary = setup_local.run(
⋮----
persisted = json.loads(
⋮----
entry = persisted["mcp"]["vf-captions"]
⋮----
global_dir = home / ".config" / "opencode"
⋮----
def test_bat_installers_and_agents_contract() -> None
⋮----
workspace = ROOT.parent
install_wrapper = (ROOT / "instalar_vf_captions.bat").read_text(
prepare_wrapper = (
unified_install = (
unified_prepare = (
agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
readme = (ROOT / "README.md").read_text(encoding="utf-8")
⋮----
lowered_install = unified_install.lower()
⋮----
lowered_prepare = unified_prepare.lower()
````

## File: vf-core/tests/test_core_phase3_transcript_review_cli.py
````python
ROOT = Path(__file__).resolve().parents[1]
⋮----
ffmpeg = find_ffmpeg()
output = tmp_path / name
command = [
⋮----
def _transcript(video: Path, *, text: str = "ola mundo") -> EditedTranscript
⋮----
words = [
sentence = EditedSentence(
⋮----
def test_discover_transcript_path_precedence(tmp_path: Path) -> None
⋮----
video = tmp_path / "clip.mp4"
⋮----
specific = tmp_path / "clip_edited_transcript.json"
generic = tmp_path / "edited_transcript.json"
work = tmp_path / "work" / "edited_transcript.json"
⋮----
explicit = tmp_path / "explicit.json"
⋮----
transcript = _transcript(video)
path = tmp_path / "clip_edited_transcript.json"
⋮----
def unexpected_factory() -> object
⋮----
def test_resolve_transcript_error_contracts(tmp_path: Path) -> None
⋮----
invalid = tmp_path / "clip_edited_transcript.json"
⋮----
class _FakeModel
⋮----
def __init__(self) -> None
⋮----
segment = SimpleNamespace(
⋮----
video = _make_mp4(tmp_path)
model = _FakeModel()
work = tmp_path / "work"
⋮----
words = transcript.sentences[0].words
⋮----
with_audio = _make_mp4(tmp_path, name="with_audio.mp4")
⋮----
silent = _make_mp4(tmp_path, name="silent.mp4", audio=False)
⋮----
project = tmp_path / "project"
⋮----
items = [
output = build_review_html(project, items)
text = output.read_text(encoding="utf-8")
⋮----
clip = project / "clip.mp4"
⋮----
def _raise_relpath(*args: object, **kwargs: object) -> str
⋮----
output = build_review_html(
⋮----
transcript = _transcript(
transcript_path = tmp_path / "source_edited_transcript.json"
⋮----
output = tmp_path / "checks" / "transcript_check.html"
result = build_transcript_check_html(
text = result.read_text(encoding="utf-8")
⋮----
def test_public_api_reexports() -> None
⋮----
health = subprocess.run(
⋮----
health_payload = json.loads(health.stdout)
⋮----
output = tmp_path / "transcript_check.html"
check = subprocess.run(
⋮----
payload = json.loads(check.stdout)
⋮----
def test_cli_check_transcript_error_code(tmp_path: Path) -> None
⋮----
result = subprocess.run(
⋮----
payload = json.loads(result.stdout)
⋮----
def test_cli_render_kdenlive_invalid_project(tmp_path: Path) -> None
⋮----
source = tmp_path / "source.mp4"
⋮----
spec = KdenliveProjectSpec(
output = compile_kdenlive_project(
⋮----
def _word_at(text: str, start: float, end: float) -> EditedWord
⋮----
def _bus_transcript(video: Path) -> EditedTranscript
⋮----
s0 = EditedSentence(
s1 = EditedSentence(
⋮----
def test_locate_phrase_single_and_phrase(tmp_path: Path) -> None
⋮----
video = tmp_path / "source.mp4"
transcript = _bus_transcript(video)
single = locate_phrase(transcript, "transforma")
⋮----
phrase = locate_phrase(
⋮----
def test_locate_phrase_cross_sentence_and_near(tmp_path: Path) -> None
⋮----
cross = locate_phrase(transcript, "trabalho de novo")
⋮----
both = locate_phrase(transcript, "inteligência artificial")
⋮----
near = locate_phrase(
⋮----
folded = locate_phrase(transcript, "INTELIGENCIA artificial")
⋮----
def test_locate_phrase_empty_and_missing(tmp_path: Path) -> None
⋮----
def test_locate_phrase_from_job_state_path(tmp_path: Path) -> None
⋮----
transcript_path = tmp_path / "edited_transcript.json"
⋮----
job = _JobState(
job_path = tmp_path / "job_state.json"
⋮----
matches = locate_phrase(job_path, "transforma")
⋮----
direct = locate_phrase(transcript_path, "transforma")
⋮----
def test_render_compact_script_is_compact(tmp_path: Path) -> None
⋮----
catchall = _bus_transcript(tmp_path / "source.mp4")
script = render_compact_script(catchall)
lines = script.splitlines()
⋮----
plain = render_compact_script(
⋮----
original = EditedTranscript(
cleaned = sanitize_transcript_text(
texts = [
⋮----
merged = cleaned.sentences[0].words[texts.index("5.5")]
⋮----
text_only = EditedSentence(
⋮----
first = cleaned.sentences[0]
⋮----
agent = first.words[3]
⋮----
span = [
⋮----
sentences = [
⋮----
split_words = [
split_original = make_transcript(
split_cleaned = sanitize_transcript_text(
first = split_cleaned.sentences[0]
⋮----
glued_words = [
glued_original = make_transcript(
glued_cleaned = sanitize_transcript_text(
⋮----
def test_cli_locate_phrase(tmp_path: Path) -> None
⋮----
def test_locate_phrase_which_source(tmp_path: Path) -> None
⋮----
edited = _bus_transcript(video)
edited_path = tmp_path / "edited_transcript.json"
⋮----
source = _bus_transcript(video)
source = source.model_copy(
source_path = tmp_path / "source_transcript.json"
⋮----
bare = _JobState(
⋮----
out = capsys.readouterr().out
⋮----
out2 = capsys.readouterr().out
⋮----
asset_dir = project / "_dados" / "assets" / "broll"
⋮----
clip = asset_dir / "clip.mp4"
⋮----
item = ReviewItem(
````

## File: vf-core/tests/test_core_phase5_validator_and_mapping.py
````python
ROOT = Path(__file__).resolve().parents[1]
⋮----
def _profile() -> KdenliveProfile
⋮----
def _multi_cut_base(tmp_path: Path) -> BaseTimeline
⋮----
source = tmp_path / "source.mp4"
⋮----
asset = KdenliveAsset(
clips = [
⋮----
class _FakeStream
⋮----
def __init__(self) -> None
⋮----
def reconfigure(self, **kwargs: str) -> None
⋮----
stdout = _FakeStream()
stderr = _FakeStream()
⋮----
expected = {"encoding": "utf-8", "errors": "replace"}
⋮----
filters = [
⋮----
pattern = filters[0][3]
⋮----
match = pattern.match if hasattr(pattern, "match") else None
⋮----
def test_attribution_fields_and_source_url_validation() -> None
⋮----
entry = AssetEntry(
⋮----
payload = entry.model_dump()
⋮----
defaults = AssetEntry(
⋮----
review = ReviewItem(
⋮----
def test_map_edited_window_to_source_multi_cut(tmp_path: Path) -> None
⋮----
base = _multi_cut_base(tmp_path)
⋮----
segments = map_edited_window_to_source(base, 1.0, 3.0)
⋮----
tail = map_edited_window_to_source(base, 3.0, 10.0)
⋮----
head = map_edited_window_to_source(base, 0.0, 0.5)
⋮----
def test_stage_and_final_path_helpers(tmp_path: Path) -> None
⋮----
def _ass_file(tmp_path: Path) -> Path
⋮----
path = tmp_path / "captions.ass"
⋮----
source = Path(base.source_video)
base_path = tmp_path / "base_timeline.json"
⋮----
broll_file = tmp_path / "broll.mp4"
⋮----
music_file = tmp_path / "music.wav"
⋮----
ass = _ass_file(tmp_path)
⋮----
manifests_dir = tmp_path / "manifests"
⋮----
broll = StageManifest(
broll_path = manifests_dir / "broll.json"
⋮----
captions = StageManifest(
captions_path = manifests_dir / "captions.json"
⋮----
manifests: dict[str, str] = {
⋮----
audio = StageManifest(
audio_path = manifests_dir / "audio.json"
⋮----
job = JobState(
job_path = tmp_path / "job_state.json"
⋮----
out_dir = tmp_path / "out"
⋮----
kdenlive = canonical_final_kdenlive_path(out_dir, "video")
⋮----
result = validate_final_project(kdenlive, job_path)
⋮----
credits = out_dir / "CREDITS.md"
⋮----
credits_text = credits.read_text(encoding="utf-8")
⋮----
report = out_dir / "final_validation_report.json"
⋮----
report_payload = json.loads(report.read_text(encoding="utf-8"))
⋮----
stray = out_dir / "rendered.mp4"
⋮----
tree = ET.parse(kdenlive)
root = tree.getroot()
injected = False
⋮----
service_prop = element.find("property[@name='mlt_service']")
service = (
disable_prop = element.find("property[@name='disable']")
disabled = (
⋮----
prop = ET.SubElement(element, "property")
⋮----
injected = True
⋮----
def test_cli_validate_project_exit_codes(tmp_path: Path) -> None
⋮----
ok_run = subprocess.run(
⋮----
payload = json.loads(ok_run.stdout)
⋮----
fail_run = subprocess.run(
⋮----
fail_payload = json.loads(fail_run.stdout)
⋮----
def test_public_phase5_api() -> None
⋮----
def test_task_progress_and_timeout(tmp_path: Path) -> None
⋮----
progress = vf_core.TaskProgress(tmp_path, "render", 10)
⋮----
payload = json.loads(
⋮----
done_payload = json.loads(
⋮----
def test_validator_exempts_pool_mp4s(tmp_path: Path) -> None
⋮----
pool_dir = out_dir / "broll_pool"
⋮----
motion_assets = out_dir / "assets" / "motion"
⋮----
def test_attribution_required_only_for_by_licenses() -> None
⋮----
def manifest_with(asset: dict[str, object]) -> list
⋮----
def test_credits_dedupes_identical_lines() -> None
⋮----
entry = {
markdown = _credits_markdown(
⋮----
data_lines = [
⋮----
def test_review_html_drag_drop_and_overrides(tmp_path: Path) -> None
⋮----
media_a = tmp_path / "a.png"
⋮----
media_b = tmp_path / "b.png"
⋮----
items = [
⋮----
output = build_review_html(tmp_path, items)
text = output.read_text(encoding="utf-8")
⋮----
audio_pool = out_dir / "audio_pool"
⋮----
cache_dir = out_dir / "cache"
⋮----
catalogs = _load_catalogs([tmp_path])
⋮----
ffmpeg = find_ffmpeg()
alpha_webm = tmp_path / "alpha.webm"
⋮----
opaque_webm = tmp_path / "opaque.webm"
⋮----
corrupt = tmp_path / "corrupt.webm"
⋮----
def test_qa_time_budget_adaptive() -> None
⋮----
def test_qa_contact_sheet_portrait_cell_ratio(tmp_path: Path) -> None
⋮----
frames: list[tuple[int, Path, str]] = []
⋮----
path = tmp_path / f"portrait{index}.png"
⋮----
sheet_path = _build_contact_sheet(
⋮----
# 2 columns x 1 row of 480x853 cells + 28px label strip.
⋮----
def test_qa_sheet_directed_samples_from_job(tmp_path: Path) -> None
⋮----
video = tmp_path / "directed.mp4"
⋮----
clip = KdenliveClipItem(
spec = KdenliveProjectSpec(
project = tmp_path / "directed.kdenlive"
⋮----
motion = StageManifest(
motion_path = manifests_dir / "motion.json"
⋮----
base = BaseTimeline(
⋮----
result = generate_qa_contact_sheet(
⋮----
labels = result["labels"]
⋮----
report_html = Path(result["qa_report_path"]).read_text(
⋮----
hit = _catalog_lookup("/tmp/shared.mp4", catalogs, [tmp_path])
⋮----
original_parse = ET.parse
calls = {"count": 0}
⋮----
def counting_parse(*args, **kwargs)
⋮----
alpha_webm = tmp_path / "alpha1pass.webm"
⋮----
original = ffmpeg_module.run_ffmpeg_safe
calls = {"ffprobe": 0}
⋮----
def counting_run(argv, **kwargs)
⋮----
def test_qa_sheet_parallel_order_and_timeout(tmp_path: Path) -> None
⋮----
video = tmp_path / "parallel.mp4"
⋮----
project = tmp_path / "parallel.kdenlive"
⋮----
capped = generate_qa_contact_sheet(
⋮----
timed_out = generate_qa_contact_sheet(
⋮----
def test_attribution_unknown_license_incomplete() -> None
⋮----
def test_task_progress_dual_write_per_stage(tmp_path: Path) -> None
⋮----
progress = TaskProgress(tmp_path, "motion apply!", 4)
⋮----
default_payload = json.loads(
stage_payload = json.loads(
⋮----
other = TaskProgress(tmp_path, "broll_apply", 4)
⋮----
video = tmp_path / "clip.mp4"
⋮----
alternative = tmp_path / "alt.mp4"
⋮----
item = ReviewItem(
document = build_review_html(tmp_path, [item]).read_text(
⋮----
unsafe = item.model_copy(
unsafe_doc = build_review_html(
⋮----
def test_attribution_captions_ass_exempt_unknown() -> None
⋮----
# External unknown media still incomplete.
⋮----
def test_validator_v4_only_at_z30(tmp_path: Path) -> None
⋮----
manifest_dir = Path(job_path).parent / "manifests"
broll_manifest = manifest_dir / "broll.json"
payload = _json.loads(broll_manifest.read_text(encoding="utf-8"))
asset = dict(payload["assets"][0])
⋮----
result28 = validate_final_project(kdenlive, job_path)
⋮----
result30 = validate_final_project(kdenlive, job_path)
⋮----
manifests_dir = Path(job_path).parent / "manifests"
# Opaque dummy webm (not a real VP9a file) as a motion graphic.
opaque = tmp_path / "opaque.webm"
⋮----
presenter = tmp_path / "presenter.mp4"
⋮----
# Duplicate the broll source path under a second asset id.
broll_payload = json.loads(
duplicate = dict(broll_payload["assets"][0])
⋮----
job_payload = json.loads(
⋮----
checks = result["editorial_checks"]
⋮----
overlaps = checks["v3_v4_graphic_overlaps"]
⋮----
strict = validate_final_project(
⋮----
manifests_dir = job_path.parent / "manifests"
sign = tmp_path / "tb01_sign.png"
⋮----
presenter = tmp_path / "tb01_presenter.mp4"
⋮----
graphic = tmp_path / "g01.png"
⋮----
other_presenter = tmp_path / "g02.mp4"
⋮----
job_payload = json.loads(job_path.read_text(encoding="utf-8"))
⋮----
result = validate_final_project(
overlaps = result["editorial_checks"]["v3_v4_graphic_overlaps"]
⋮----
pairs = {
⋮----
audio_path = job_path.parent / "manifests" / "audio.json"
audio_payload = json.loads(audio_path.read_text(encoding="utf-8"))
⋮----
report = json.loads(
⋮----
summary = build_validation_summary(result)
⋮----
cli_summary = json.loads(capsys.readouterr().out)
⋮----
payload = json.loads(broll_path.read_text(encoding="utf-8"))
⋮----
scene_path = job_path.parent / "scene_map.json"
⋮----
partial = validate_final_project(
partial_checks = partial["editorial_checks"]
⋮----
motion_assets = []
⋮----
asset = AssetEntry(
⋮----
samples = _directed_samples(
labels = [label for _frame, label in samples]
⋮----
ass_path = tmp_path / "captions.ass"
⋮----
shared_path = broll_payload["assets"][0]["path"]
⋮----
def test_validator_dark_channel_black_gaps(tmp_path: Path) -> None
⋮----
def test_validator_detects_short_double_crop(tmp_path: Path) -> None
⋮----
kdenlive = tmp_path / "double.kdenlive"
⋮----
occupancy = load_timeline_occupancy(job_path)
⋮----
payload = json.loads(job_path.read_text(encoding="utf-8"))
⋮----
reports_dir = out_dir / "_dados" / "relatorios"
⋮----
project_dir = tmp_path / "proj"
⋮----
reports_dir = (out_dir / "_dados" / "relatorios").resolve()
⋮----
root = tmp_path / "proj"
state_dir = root / "_dados" / "state"
manifests_dir = root / "_dados" / "manifests"
⋮----
clip = root / "_dados" / "assets" / "broll" / "clip.mp4"
⋮----
manifest = StageManifest(
⋮----
occupancy = load_timeline_occupancy(job)
⋮----
def _framing_job(tmp_path: Path) -> Path
⋮----
def test_validator_detects_short_letterbox_crop(tmp_path: Path) -> None
⋮----
kdenlive = tmp_path / "letterbox.kdenlive"
⋮----
kdenlive = tmp_path / "split.kdenlive"
⋮----
def test_validate_dark_channel_gate_is_blocking(tmp_path: Path) -> None
⋮----
project_dir = tmp_path / "short_01"
⋮----
project = project_dir / "short_01.kdenlive"
⋮----
calls: list[tuple[Path, Path]] = []
⋮----
def fake_generate(kdenlive: Path, output_dir: Path, **kwargs)
⋮----
output = json.loads(capsys.readouterr().out)
````

## File: vf-core/instalar_vf_core.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-core v1.20.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-core/preparar_pasta_vf_core.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-core v1.20.0 - wrapper do preparador unificado vf-studio
if not exist "%ROOT%\preparar_pasta_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\preparar_pasta_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-core/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-core"
version = "1.20.0"
description = "Shared media, transcript and review primitives for VF tools"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "numpy>=1.26",
    "pillow>=10",
    "pydantic>=2.8",
]

[project.optional-dependencies]
asr = ["faster-whisper>=1.1"]
vision = ["opencv-python-headless>=4.10,<5"]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-core = "vf_core.cli:main"

[tool.hatch.build.targets.wheel]
packages = ["src/vf_core"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_core"]
````

## File: vf-core/tests/test_setup_local.py
````python
def test_setup_local_creates_workspace(tmp_path) -> None
⋮----
target = tmp_path / "projeto"
⋮----
summary = setup_local.run(target, create=True)
⋮----
payload = json.loads((target / "vf_core.json").read_text(encoding="utf-8"))
⋮----
def test_setup_local_requires_create(tmp_path) -> None
⋮----
def test_setup_local_refuses_global_opencode_config() -> None
⋮----
target = tmp_path / "project"
⋮----
config_path = target / "opencode.json"
⋮----
guide = tmp_path / "GUIDE_SOURCE.md"
⋮----
global_dir = tmp_path / "global"
⋮----
summary = register_mcp_package(
⋮----
raw = config_path.read_bytes()
⋮----
payload = json.loads(raw.decode("utf-8-sig"))
⋮----
entry = payload["mcp"]["vf-fake"]
⋮----
broken_target = tmp_path / "broken"
⋮----
broken_config = broken_target / "opencode.json"
⋮----
def test_setup_local_public_helpers(tmp_path: Path) -> None
⋮----
root = find_package_project_root(
⋮----
command = build_mcp_uv_command(root, "vf-motion-mcp")
⋮----
fallback = build_mcp_uv_command(None, "vf-motion-mcp")
⋮----
dirs = default_global_config_dirs()
⋮----
pkg = tmp_path / "pkg"
⋮----
guide = find_package_guide(pkg / "src" / "vf_x" / "setup_local.py")
````

## File: vf-broll/tests/test_broll_phase3_mcp_cli_setup.py
````python
ROOT = Path(__file__).resolve().parents[1]
⋮----
def _broll_job(tmp_path: Path) -> tuple[Path, Path]
⋮----
source = tmp_path / "source.mp4"
⋮----
transcript = EditedTranscript(
transcript_path = tmp_path / "edited_transcript.json"
⋮----
profile = KdenliveProfile(
clip = KdenliveClipItem(
base = BaseTimeline(
base_path = tmp_path / "base_timeline.json"
⋮----
job = JobState(
job_path = tmp_path / "job_state.json"
⋮----
def _write_png(path: Path) -> Path
⋮----
def test_mcp_tools_registered_and_full_flow(tmp_path: Path) -> None
⋮----
media = tmp_path / "media"
⋮----
output = tmp_path / "out"
⋮----
async def _run() -> tuple[dict, dict, dict, dict]
⋮----
tools = await client.list_tools()
⋮----
health = await client.call_tool("broll_health", {})
slots = await client.call_tool(
search = await client.call_tool(
candidate = search.data["candidates"][0]
applied = await client.call_tool(
⋮----
report = validate_kdenlive_file(
⋮----
manifest = read_json_model(
⋮----
def test_mcp_structured_errors(tmp_path: Path) -> None
⋮----
image = _write_png(tmp_path / "ok.png")
missing = tmp_path / "missing.png"
⋮----
async def _run() -> tuple[dict, dict, dict]
⋮----
no_input = await client.call_tool(
missing_asset = await client.call_tool(
empty_query = await client.call_tool(
⋮----
def test_cli_health_subprocess() -> None
⋮----
result = subprocess.run(
⋮----
payload = json.loads(result.stdout)
⋮----
home = tmp_path / "home"
⋮----
target = tmp_path / "project"
⋮----
original_agents = "# existing vf-cut guide\n"
⋮----
config = {
⋮----
summary = setup_local.run(
⋮----
persisted = json.loads(
⋮----
entry = persisted["mcp"]["vf-broll"]
⋮----
global_dir = home / ".config" / "opencode"
⋮----
def test_wrappers_agents_and_readme_contract() -> None
⋮----
install_wrapper = (ROOT / "instalar_vf_broll.bat").read_text(
prepare_wrapper = (
unified_install = (
unified_prepare = (
agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
readme = (ROOT / "README.md").read_text(encoding="utf-8")
⋮----
payload = mcp_server.broll_health_impl("")
summary = payload["capability_summary"]
⋮----
def test_broll_locate_phrase_impl(tmp_path: Path) -> None
⋮----
payload = mcp_server.broll_locate_phrase_impl(
⋮----
profile = ChannelProfile(
⋮----
payload = mcp_server.broll_suggest_slots_impl(
⋮----
durations = [
⋮----
# Profile bounds (9-10 s) exceed the old 5.5 s ceiling.
⋮----
captured: dict[str, object] = {}
⋮----
def fake_search(_query, _out, **kwargs)
⋮----
payload = mcp_server.broll_search_impl(
````

## File: vf-core/src/vf_core/__init__.py
````python
"""vf-core: shared media, transcript and review primitives."""
⋮----
__version__ = "1.20.0"
⋮----
__all__ = [
````

## File: vf-core/tests/test_studio_setup.py
````python
REPO_ROOT = Path(__file__).resolve().parents[2]
⋮----
from tools import vf_studio_setup  # noqa: E402
⋮----
def _fake_workspace(tmp_path: Path) -> Path
⋮----
root = tmp_path / "vf-studio"
⋮----
project = root / name
⋮----
guide_path = root / guide
⋮----
registry = json.loads(
⋮----
source = REPO_ROOT / str(recipe["source"])
destination = root / str(recipe["source"])
⋮----
def test_registry_has_all_packages_and_mcps() -> None
⋮----
registry = vf_studio_setup.load_registry(REPO_ROOT)
package_names = {
⋮----
extras = {
⋮----
def test_sync_and_health_commands_cover_all_packages() -> None
⋮----
commands: list[list[str]] = []
⋮----
sync_commands = [
health_commands = [
⋮----
home = tmp_path / "home"
⋮----
workspace = _fake_workspace(tmp_path)
target = tmp_path / "project"
⋮----
summary = vf_studio_setup.register_mcps(
⋮----
payload = json.loads(
⋮----
entry = payload["mcp"]["vf-captions"]
⋮----
broll = payload["mcp"]["vf-broll"]
⋮----
audio = payload["mcp"]["vf-audio"]
⋮----
shorts_entry = payload["mcp"]["vf-shorts"]
⋮----
motion_entry = payload["mcp"]["vf-motion"]
⋮----
agents_text = (target / "AGENTS.md").read_text(encoding="utf-8")
⋮----
recipe_command_path = (
⋮----
recipe_guide = target / "MCP_GUIDES" / "teste-completo.md"
⋮----
recipe_command = (
⋮----
command_text = recipe_command.read_text(encoding="utf-8")
⋮----
# v2.7: _write_config preserves an existing UTF-8 BOM.
⋮----
second = vf_studio_setup.register_mcps(
⋮----
summary = vf_studio_setup.create_quick_test(workspace)
⋮----
quick_payload = json.loads(
⋮----
result = vf_studio_setup.install_all(
⋮----
global_dir = home / ".config" / "opencode"
⋮----
def test_unified_bats_and_wrappers_contract() -> None
⋮----
installer = (REPO_ROOT / "instalar_vf_studio.bat").read_text(
preparer = (
lowered = installer.lower()
⋮----
prepared = preparer.lower()
⋮----
install_wrapper = (
prepare_wrapper = (
⋮----
custom_agents = "# meu guia customizado\n"
⋮----
other_command = target / ".opencode" / "commands" / "meu-comando.md"
⋮----
def test_recipe_covers_every_registered_mcp() -> None
⋮----
recipe_text = (
⋮----
prefix = mcp["name"].removeprefix("vf-")
⋮----
# v2.2.0/v2.3.0 guards retained; v2.4.0 consolidation guards below.
⋮----
# Per-item fields must never be written as top-level apply arguments.
⋮----
lowered = line.casefold()
⋮----
# v2.3.0 consolidation guards: isolated pools, cleanup tools,
# directed QA sheet and persisted motion result.
⋮----
minimal_workspace = _fake_workspace(tmp_path / "min-case")
minimal_target = tmp_path / "min-case" / "project"
⋮----
minimal = vf_studio_setup.register_mcps(
⋮----
minimal_payload = json.loads(
⋮----
youtube_workspace = _fake_workspace(tmp_path / "yt-case")
youtube_target = tmp_path / "yt-case" / "project"
⋮----
youtube = vf_studio_setup.register_mcps(
⋮----
bad_workspace = _fake_workspace(tmp_path / "bad-case")
bad_target = tmp_path / "bad-case" / "project"
⋮----
workspace = _fake_workspace(tmp_path / "versioned-case")
versioned = workspace / "vf-cut-4.4.1"
⋮----
resolved = vf_studio_setup._resolve_package_dir(
⋮----
target = tmp_path / "versioned-case" / "project"
⋮----
guide_copy = target / "MCP_GUIDES" / "vf-cut-AGENTS.md"
⋮----
newest = workspace / "vf-cut-4.5.0"
⋮----
second_target = tmp_path / "versioned-case" / "project2"
⋮----
second_payload = json.loads(
⋮----
def test_v24_root_organization_artifacts() -> None
⋮----
gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
⋮----
# v2.6.0 consolidation guards.
⋮----
# Cache cleanup only after the Shorts stage.
⋮----
# v2.8.0 consolidation guards.
⋮----
lowered = (
⋮----
config_path = tmp_path / "opencode.json"
⋮----
raw = config_path.read_bytes()
⋮----
payload = json.loads(raw.decode("utf-8-sig"))
⋮----
def test_recipe_v290_pipeline_order_and_terms() -> None
⋮----
recipe = (
# Canonical order: cut -> broll -> motion -> audio -> captions.
order = [
⋮----
# Motion renders directly via motion_apply (no duplicated
# standalone graphic renders), audio before captions.
⋮----
youtube = (
youtube_order = [
⋮----
# Old plan files removed in the v2.9.0/v2.10.0 cleanups.
⋮----
# v2.11.0 consolidation guards.
⋮----
# v2.12.0 consolidation guards.
⋮----
# v2.14.0 consolidation guards (strict again after v3.5.0).
⋮----
# v3.0.0 consolidation guards.
repomix_config = REPO_ROOT / "repomix.config.json"
⋮----
_repomix = json.loads(repomix_config.read_text(encoding="utf-8"))
_patterns = _repomix.get("ignore", {}).get("customPatterns", [])
⋮----
_recipe_text = (
⋮----
_short_text = _short_recipe.read_text(encoding="utf-8")
⋮----
# v3.1.0 consolidation guards.
_src_config_path = REPO_ROOT / "repomix.src.config.json"
⋮----
_src_config = json.loads(
⋮----
_src_patterns = _src_config.get("ignore", {}).get(
⋮----
_long_text = (
⋮----
_short_full = (
⋮----
_viral_text = (
⋮----
# v3.3.0 consolidation guards.
⋮----
_split_path = REPO_ROOT / _split_config_name
⋮----
_split_cfg = json.loads(
⋮----
_qa_text = (
⋮----
_legendas_pos = _qa_text.find("Legendas")
⋮----
_legendas_pos = _qa_text.index("captions_generate")
⋮----
_full_text = (
⋮----
decupar = (
⋮----
channels_doc = (
⋮----
# v3.4.0 consolidation guards: native subtitle sidecar, dados
# artifact paths and scene_map preflight in the recipes.
⋮----
_recipe_body = _recipe_file.read_text(encoding="utf-8")
⋮----
_shorts_text = (
⋮----
# v3.4.1 consolidation guards: uncompressed split Repomixes,
# vf-cut AGENTS naming and per-short post-caption QA sheet.
⋮----
_cut_agents = (
⋮----
_etapa6 = recipe[
⋮----
def test_v350_consolidation_guards() -> None
⋮----
offenders: list[str] = []
⋮----
text = path.read_text(encoding="utf-8")
⋮----
recipe = (REPO_ROOT / "recipes" / "teste_completo.md").read_text(
⋮----
etapa6 = recipe[recipe.index("## Etapa 6") : recipe.index("## Etapa 7")]
⋮----
short_demo = (REPO_ROOT / "recipes" / "short_demo.md").read_text(
⋮----
body = (REPO_ROOT / "recipes" / name).read_text(encoding="utf-8")
⋮----
baixar = (REPO_ROOT / "baixar_assets.bat").read_text(encoding="utf-8")
⋮----
expected_configs = {
⋮----
config = json.loads(
⋮----
def test_v360_consolidation_guards() -> None
⋮----
expected = (
⋮----
normalized = " ".join(body.split())
⋮----
cfg = json.loads(
⋮----
target = tmp_path / "opencode.json"
⋮----
original_replace = _os.replace
attempts = {"count": 0}
⋮----
def flaky_replace(src, dst)
⋮----
payload = json.loads(target.read_text(encoding="utf-8-sig"))
⋮----
def test_v370_consolidation_guards() -> None
⋮----
normalized_recipe = " ".join(recipe.split())
⋮----
body = (REPO_ROOT / "recipes" / name).read_text(
normalized_body = " ".join(body.split())
````

## File: instalar_vf_studio.bat
````batch
@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

echo ============================================
echo  vf-studio v3.7.0 - instalador unificado
echo ============================================

where uv >nul 2>nul
if errorlevel 1 (
    echo [1/5] uv nao encontrado. Instalando...
    powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    if errorlevel 1 (
        echo ERRO: falha ao instalar o uv.
        pause
        exit /b 1
    )
    set "PATH=!USERPROFILE!\.local\bin;!PATH!"
    where uv >nul 2>nul
    if errorlevel 1 (
        echo ERRO: uv foi instalado, mas nao esta no PATH desta sessao.
        echo Feche e abra este instalador novamente.
        pause
        exit /b 1
    )
) else (
    echo [1/5] uv encontrado.
)

echo [2/5] Encerrando MCPs antigos...
taskkill /F /IM vf-cut-mcp.exe >nul 2>nul
taskkill /F /IM vf-captions-mcp.exe >nul 2>nul
taskkill /F /IM vf-broll-mcp.exe >nul 2>nul
taskkill /F /IM vf-audio-mcp.exe >nul 2>nul
taskkill /F /IM vf-shorts-mcp.exe >nul 2>nul
taskkill /F /IM vf-motion-mcp.exe >nul 2>nul

where ffmpeg >nul 2>nul
if not errorlevel 1 (
    where ffprobe >nul 2>nul
    if not errorlevel 1 goto :ffmpeg_ready
)

echo [3/5] FFmpeg/ffprobe nao encontrados. Tentando instalar com winget...
where winget >nul 2>nul
if errorlevel 1 (
    echo ERRO: winget indisponivel.
    echo Instale manualmente com: winget install Gyan.FFmpeg
    pause
    exit /b 1
)
winget install Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements --silent
if errorlevel 1 (
    echo ERRO: winget nao conseguiu instalar o FFmpeg.
    echo Instale manualmente com: winget install Gyan.FFmpeg
    pause
    exit /b 1
)
set "PATH=!LOCALAPPDATA!\Microsoft\WinGet\Links;!PATH!"
where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo FFmpeg foi instalado, mas nao esta no PATH desta sessao.
    echo Feche e abra este instalador novamente.
    pause
    exit /b 1
)
where ffprobe >nul 2>nul
if errorlevel 1 (
    echo ffprobe nao encontrado apos instalar o FFmpeg.
    pause
    exit /b 1
)

:ffmpeg_ready
echo [3/5] FFmpeg e ffprobe encontrados.

echo [4/5] Sincronizando vf-core, vf-cut, vf-captions, vf-broll, vf-audio, vf-shorts e vf-motion...
uv run --no-project python "%~dp0tools\vf_studio_setup.py" install
if errorlevel 1 (
    echo ERRO: a instalacao unificada falhou.
    pause
    exit /b 1
)

echo [5/5] Workspace instalado e TesteRapido configurado.
echo.
echo Para preparar outra pasta de edicao, execute:
echo   preparar_pasta_vf_studio.bat "C:\Caminho\Da\Sua\Pasta"
echo.
echo Chaves de API (opcional): execute configurar_apis.bat
echo Guia de APIs: docs\APIS_E_CHAVES.md
echo Temas de marca: docs\THEMES.md e pasta themes\
echo.
pause
endlocal
exit /b 0
````

## File: preparar_pasta_vf_studio.bat
````batch
@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

echo ============================================
echo  vf-studio v3.7.0 - preparar pasta de edicao
echo ============================================

where uv >nul 2>nul
if errorlevel 1 (
    echo ERRO: uv nao encontrado. Rode instalar_vf_studio.bat primeiro.
    pause
    exit /b 1
)

set "TARGET_DIR=%~1"
if not defined TARGET_DIR (
    set /p "TARGET_DIR=Digite o caminho completo da pasta de edicao: "
)
if not defined TARGET_DIR (
    echo ERRO: caminho da pasta de edicao vazio.
    pause
    exit /b 1
)
set "TARGET_DIR=%TARGET_DIR:"=%"
:strip_slash
if "%TARGET_DIR:~-1%"=="\" if not "%TARGET_DIR:~-2%"==":\" (
    set "TARGET_DIR=%TARGET_DIR:~0,-1%"
    goto :strip_slash
)

set "PROFILE=all"
set "PROFILE_ARG=%~2"
if defined PROFILE_ARG (
    if "%PROFILE_ARG:~0,10%"=="--profile=" set "PROFILE=!PROFILE_ARG:~10!"
    if "%PROFILE_ARG%"=="--profile" set "PROFILE=%~3"
)
echo Sincronizando pacotes e registrando MCPs (perfil %PROFILE%) em "%TARGET_DIR%"...
uv run --no-project python "%~dp0tools\vf_studio_setup.py" prepare "%TARGET_DIR%" --create --profile "%PROFILE%"
if errorlevel 1 (
    echo ERRO: o registro local dos MCPs falhou.
    pause
    exit /b 1
)

echo Concluido.
echo Abra o OpenCode dentro de "%TARGET_DIR%" e reinicie a sessao.
echo Chaves de API (opcional): execute configurar_apis.bat na raiz do bundle.
echo Guia: docs\APIS_E_CHAVES.md - Temas: docs\THEMES.md e pasta themes\
pause
endlocal
exit /b 0
````

## File: README.md
````markdown
# VF Studio

Workspace único das ferramentas de edição VF:

Foco exclusivo em **Kdenlive** (projetos `.kdenlive` cumulativos,
sem exportadores para outros editores):

| Componente | Versão | Papel |
| --- | --- | --- |
| [`vf-core`](vf-core/README.md) | 1.20.0 | Primitivas compartilhadas de mídia, contratos de transcrição e revisão |
| [`vf-cut`](vf-cut/README.md) | 5.5.0 | Motor standalone de decupagem com MCP, planner e export Kdenlive-first |
| [`vf-captions`](vf-captions/README.md) | 1.19.0 | Legendas karaoke seletivas `.ass`/`.srt` nativas do Kdenlive |
| [`vf-broll`](vf-broll/README.md) | 1.20.0 | B-roll free com fallback keyless, Ken Burns e compilação Kdenlive-first |
| [`vf-audio`](vf-audio/README.md) | 1.19.0 | Música/SFX free, ganho `-16 LUFS`, ducking e compilação Kdenlive-first |
| [`vf-shorts`](vf-shorts/README.md) | 1.18.0 | Shorts 9:16 com face tracking, full-face, split-screen e screen_speaker_split |
| [`vf-motion`](vf-motion/README.md) | 1.18.0 | Web Animation com alfa real, 2.5D e texto atrás do apresentador |

## Origem

Este repositório é um snapshot de
[`ticosanjr/vf-cut`](https://github.com/ticosanjr/vf-cut) no commit
[`f02a7e0`](https://github.com/ticosanjr/vf-cut/commit/f02a7e0)
(`docs: clarify v4.4.1 core extraction layout`), que corresponde a
**vf-cut 4.4.1 + vf-core 1.0.0**.

O histórico Git anterior, as tags e os releases antigos do `vf-cut` **não**
foram transportados. Veja [MIGRATION.md](MIGRATION.md).

## Estrutura

```text
vf-studio/
├── instalar_vf_studio.bat          # instalador único
├── preparar_pasta_vf_studio.bat    # preparador único
├── baixar_assets.bat               # assets opt-in (matte/aprovados)
├── mcp_registry.json               # pacotes + MCPs disponíveis
├── tools/vf_studio_setup.py        # motor compartilhado
├── TesteRapido/                    # criado pelo instalador
├── vf-core/                        # biblioteca compartilhada
├── vf-cut/                         # motor de decupagem
├── vf-captions/                    # legendas karaoke Kdenlive-first
├── vf-broll/                       # B-roll free + Ken Burns Kdenlive-first
├── vf-audio/                       # música/SFX free + ducking Kdenlive-first
├── vf-shorts/                      # Shorts 9:16 (face tracking + split)
├── vf-motion/                      # Web Animation alfa + 2.5D + texto atrás
├── recipes/                        # /teste-completo, /decupar, /youtube, /shorts
├── docs/MIDIA_APROVADA.md          # biblioteca local de mídia aprovada
├── .env.example                    # modelo de chaves gratuitas opcionais
├── _vf_cache/                      # cache compartilhado por vídeo (1x Whisper)
├── _dados/ (nos projetos)         # estado/manifestos/assets/legendas/revisão
├── releases/                       # uma pasta por versão, no máximo 3
```

## Novidades v3.7.0

Consolidação final sobre a v3.6.0 com as 4 fases de otimização/blindagem
e o alinhamento de receitas, wrappers e release:

- **`vf-core` 1.20.0**: `organize-output` fail-closed com `--dry-run`/`--force`
  (nunca move workspace, `source_video` ou `.kdenlive.ass`); `text_corrections`
  decimal-safe (`"BENT 4 .1"` -> `"Bento 4.1"`); `qa-sheet` paralelo;
  `v3_v4_graphic_overlaps` ignora pares do mesmo `text_behind` e validação
  com `missing_files_count` + `audio_loudness` unificados.
- **`vf-cut` 5.5.0**: `verify` ignora decimais quebrados (`1 .1`/`2.` + `2`);
  `_phonetic_stumble` não confunde pergunta (`começo?`/`Como`); reinícios
  encadeados na cauda viram um único `trim_end_before_word_index`;
  `_annotate_destructive_trim` evita `trim_start` que inverte take;
  `auto_apply_safe_actions=True` primeiro sem lista manual e depois
  `update_mode="merge"` com `add_*`; glossário pós-transcrição limpo.
- **`vf-broll` 1.20.0 + `vf-shorts` 1.18.0**: `broll_suggest_slots` fecha
  1 vídeo + 1 imagem a cada 45 s; queries novas e fallback rotativo; filtro
  negativo por domínio; auto-âncora, deduplicação e reposicionamento fora de
  `screen_recording`; `applied_video_paths` em `broll.json` e
  `vf-shorts` carrega automaticamente `bottom_media_paths` do job pai.
- **`vf-motion` 1.18.0 + `vf-audio` 1.19.0 + `vf-captions` 1.19.0**:
  coerção `kind=<template>`, letreiro em 2 linhas, matte em paralelo com
  lote HTML (`matte_progress`) e proteção de `V2` no `enforce_reading_time`;
  `audio_search_batch` paralelo com fallback keyless após Coverr 404; smart
  captions 12–22% com `avoid_windows` e `text_corrections` no `.ass`.
- **Receitas e release**: `teste_completo`/`youtube` usam `audio_search_batch`,
  `avoid_screen_recording=True`, `organize-output --dry-run` e reuso
  automático de B-rolls nos Shorts; wrappers sincronizados para
  `vf-studio v3.7.0`; 3 Repomix `v3.7.0` e assets completos.

## Novidades v3.6.0

Consolidação final sobre a v3.5.0 fechando os defeitos reais e melhorias
levantados na execução `/teste-completo`:

- **Shorts com B-roll cover total e rosto preservado**: `vf-shorts` 1.17.0
  prepara `.mkv` cover+Ken Burns em `_dados/assets/broll/` para o B-roll
  inferior (1080×960/1080×1920, zero letterbox/bleed) e mantém o
  apresentador no `screen_speaker_split` com `fallback_pip` quando o
  primeiro segmento é tela sem rosto.
- **B-roll na palavra e busca resiliente**: `vf-broll` 1.19.0 usa lead
  padrão `0.5 s` (máximo `1.0 s` antes da palavra-alvo), queries visuais
  abstratas limpas, prioridade `>= 1920 px`, fallback medium do Pixabay e
  metadados completos em `broll.json`.
- **Decupagem cirúrgica**: `vf-cut` 5.4.0 realinha clipes restaurados em
  `merge`, devolve erros semânticos estruturados com `fix_hint` em
  `add_trim_clips`, sugere trim na cauda anterior no `verify`, aceita
  equivalência numérica (`4`↔`quatro`) e filtra ruído do glossário.
- **Motion e áudio robustos**: `vf-motion` 1.17.0 separa
  `matte_timeout_sec`, extrai matte a até 15 fps preservando a duração,
  atualiza snapshots com `current_item`/`eta_sec` em tempo real (inclusive
  no matte de `tb01`), garante `spoken_text` real no `cadence_fill`
  (`allow_cadence_fill=False` suprime fills), adapta o dock a gravações de
  tela (`bottom`/`top_left`) sem warning falso e `vf-audio` 1.18.2 só
  remove extensões de áudio no `cleanup_unused_audio_pool` (preservando
  `progress*.json`).
- **Core/validador/receitas**: `vf-core` 1.19.0 mapeia dinamicamente
  trilhas de vídeo (`V4` explícito como `presenter_matte`/`unused`),
  expõe `broll_windows_eligible`/`broll_windows_screen_skipped` e
  `broll_anchor_lead_warnings`, aceita `qa-sheet` sem `--output-dir`,
  aplica `text_corrections` multi-palavra em `text` e `words`,
  `clean_project_cache` preserva mídia referenciada por Shorts e retorna
  `kept_referenced_count`; receitas sincronizam `--output-dir` dos Shorts,
  `text_corrections={...}` no `cut_export` e regra B-roll
  (`0.5 s` ideal, máximo `1.0 s` antes da palavra-alvo).
- **Receitas e release**: wrappers `.bat` sincronizados para
  `vf-studio v3.6.0`, Repomix v3.6.0 com splits sem compressão e bundle
  Windows/Python atualizados.

## Novidades v3.5.0

Consolidação final sobre a v3.4.1 fechando os requisitos da execução
`/teste-completo`:

- **Shorts `screen_speaker_split` real**: `vf-shorts` 1.16.0 aplica
  close-up fechado no rosto do apresentador em V1 (`qtblend` puro, sem
  `avfilter.crop`) e tela em zoom 1080×960 pré-cortada longe da facecam
  em V2 (zero vazamento), com `caption_size="grande"`/
  `caption_position="lower_third"` em todos os layouts e clamp de ratios
  em `shorts_suggest_hooks`.
- **Motion resiliente**: `vf-motion` 1.16.0 remove `-vsync` (FFmpeg
  9.0.2), amplia o fallback de matte de `text_behind` para
  `ValueError`/`CoreMediaError`/`OSError` sem abortar o lote e atualiza
  `motion_apply_result.json` a cada item; `baixar_assets.bat` usa
  `%ROOT%` absoluto.
- **Legendas padrão definitivo + scene_map/pool**: `vf-core` 1.18.0 e
  `vf-captions` 1.18.0 padronizam vídeos longos 16:9 em `media`+`bottom`
  e Shorts 9:16 em `grande`+`lower_third`; `scene_map` detecta PiP nos 4
  cantos com CLAHE/`alt2`; `prune_media_pool` e
  `vf-core cache-prune --include-pool` limpam o pool global.
- **Decupagem/B-roll**: `vf-cut` 5.3.0 impede tocos no
  `auto_apply_safe_actions`, ignora `"IA"`/`"ia"` e falsos
  `autocorrection`; `vf-broll` 1.18.0 impõe piso de 2,0 s por slot e
  queries visuais 100% EN.
- **Receitas e release**: receitas alinhadas (longos `media`+`bottom`,
  Shorts `grande`+`lower_third`, `_dados/revisao/review_broll.html`),
  wrappers v3.5.0, Repomix v3.5.0 com splits sem compressão e bundle
  Windows/Python atualizados.

## Novidades v3.4.1

Polimento sobre a v3.4.0 fechando os bugs objetivos da
auditoria pós-release:

- **Anticolisão `_dados/legendas/` restaurada**: `vf-motion`
  lê `captions_plan.json`/`caption_plan.json` do layout novo
  e sincroniza `screen_zone` com o `dock` resolvido (legendas
  sobem com `\an8` sob gráficos de rodapé); `dock` exposto no
  `motion_render_graphic` standalone e no CLI.
- **Cache hit com paridade**: `search_broll`/`search_audio`
  persistem o catálogo do output atual mesmo em hit e o
  broll respeita `_used_ids` sem duplicar candidatos entre
  queries do lote.
- **Caminhos `_dados/` consistentes**: `dashboard.html` e
  `YOUTUBE_UPLOAD.md` em `_dados/relatorios/`,
  `broll_candidates.html` em `_dados/revisao/`, catálogos
  acessíveis pós-`organize-output` via `catalog_search_dirs`,
  snapshots `stages/` com sidecar `.kdenlive.ass` e
  `project_name` explícito preservando o stem exato.
- **Receitas/AGENTS realinhados** e Repomix split sem
  compressão (`"compress": false`) para inspeção integral.

## Novidades v3.4.0

Correção dos bloqueadores P0 observados no Kdenlive real e dos
achados P1/P2 da execução `/teste-completo` sobre a v3.3.0:

- **Legendas nativas de volta no Kdenlive**: o compilador grava
  o sidecar `<projeto>.kdenlive.ass` ao lado do `.kdenlive`
  com `subtitlesList` relativo; o `vf-captions` 1.17.0 emite
  sempre o estilo `Default` (UTF-8 sem BOM), o tidy preserva o
  sidecar na raiz e o token `"ex -diretores"` virou
  `"ex-diretores"`.
- **Rosto livre nos letreiros**: sistema de dock face-safe nos
  16 templates do `vf-motion` 1.15.0 (laterais alternadas para
  apresentador centralizado, nunca `center` em auto), alto
  contraste, guarda `scene_map` no `text_behind` e contadores
  precisos de `motion_status`.
- **Rotação e pré-voo**: `MediaProbe` expõe `rotation` e
  dimensões de exibição; B-roll rejeita vídeo 90°/270° em
  `landscape`, ancora só dentro da janela do slot, desloca
  slots em janelas de 45 s com tela e avisa imagem <1600px;
  hooks de Shorts ganham razões de `scene_map` com penalidade
  anti-PiP, `screen_speaker_split` não duplica mais a
  apresentadora e mídia inferior rotacionada é normalizada.
- **QA e progresso**: contact sheet em toda a duração do Short
  com ponto estável de motion, `trim_end` cirúrgico no verify
  do `vf-cut` 5.2.0 (em vez de descartar clipe longo),
  `replace_dropped_previous_trims` no `dry_run`, rotação de
  SFX no replay do `vf-audio` 1.18.0 e CLI tolerante a
  `BrokenPipeError`.

## Novidades v3.3.0

Correção de todos os defeitos P0/P1/P2 das 4 sessões reais
(`/teste-completo`, `/dark-channel`, `/short-split-broll`,
`/short-viral`) sobre a v3.1.0:

- **Shorts sem letterbox**: `full_face` virou cover-fill
  `qtblend` (sem `avfilter.crop` rejeitado pelo MLT), com
  `camera_fx` composto sobre o transform base e provado por
  pixel real no melt; PiP de canto ganha zoom 1.45× + warning.
- **DarkChannel 100%**: `full_cover` sem o recorte de 0,10 s,
  fechamento contíguo pós-overlap e `.mkv` com margem de
  +0,12 s — `validate-project` bloqueia (`ok=false`) com gaps.
- **Layout `_dados/` unificado**: nada de cópia de
  `job_state` para a raiz nem `_job_state_1.json`; Shorts
  herdam `short_XX.kdenlive` automaticamente em todos os
  pacotes; HTMLs de revisão com links relativos válidos.
- **Cache compartilhado completo**: `scene_map.json` e
  `text_corrections` viajam no clone da base, pool global de
  mídia em `~/.vf-studio/pool/{broll,audio}` (respeitando
  `VF_STUDIO_DISABLE_SHARED_CACHE`) e `vf-core melt-path`.
- **`vf-cut` 5.1.0**: defaults unificados (`tight`),
  `replace` preserva alucinações, aviso prévio de trim
  destrutivo, probe local por palavra no verify e stopwords
  PT fora do glossário sugerido. No Windows, use
  `uv run --project vf-cut` para manter a `cublas64_12.dll`
  (CUDA) ativa nos comandos do `vf-cut`.
- **Legendas na densidade alvo**: `smart_captions_per_min`
  vira alvo real (com fill determinístico), paridade
  `suggest`↔`generate`, `min_gap_sec` exposto e herança de
  `text_corrections` do job.
- **`vf-broll` 1.16.0**: filtro estrutural
  `allow_ai_generated`, dedup com `exclude_candidate_ids` e
  queries visuais EN limpas; **`vf-motion` 1.14.0**:
  `motion_status` ao vivo confiável.

## Novidades v3.1.0

Faxina profunda sobre a v3.0.0, fechando os defeitos
remanescentes dos projetos reais:

- **Fingerprint SHA-256 completo**: o cache `_vf_cache/` é
  chaveado pelo SHA-256 streaming do arquivo inteiro (1 MiB por
  bloco) — cópias com outro `mtime`/nome reusam a mesma base e
  1 byte alterado invalida. `vf-core cache-prune <cache>` expira
  entradas antigas/excedentes (fail-closed), e
  `VF_STUDIO_DISABLE_SHARED_CACHE=1` desliga o cache
  compartilhado em analyze/export/reuse.
- **Escrita nativa em `_dados/`**: validator, QA sheet, review
  e timeline occupancy resolvem caminhos contra a raiz do
  projeto e gravam relatórios direto em `_dados/relatorios/`
  (sem links HTML quebrados a partir de `_dados/revisao/`).
- **`vf-cut` 5.0.0 sem legado**: removidos Recut, Resolve,
  Premiere e o renderizador FFmpeg; `preview`/`final` são
  opt-in renderizando o `.kdenlive` via melt. O `verify_audio`
  incremental agora marca janelas sujas por junções de *source*
  em coordenadas editadas atuais, e a CLI ganhou
  `reuse-or-status` (paridade total com o MCP).
- **Loudnorm unificado**: `normalize_loudness_2pass(pre_filter=...)`
  no `vf-core` é a única implementação (o `vf-audio` delega).
- **Shorts sem PNGs em disco**: face tracking lê frames em RAM
  via `cv2.VideoCapture` (fallback por pipe raw) e a QA sheet
  dos Shorts grava em `_dados/relatorios/`.

## Novidades v3.0.0

Versão definitiva consolidada sobre a v2.15.0:

- **Cache compartilhado por vídeo** (`_vf_cache/`): Whisper,
  decupagem, scene-map e diálogo normalizado rodam **1 única vez
  por vídeo** entre todos os projetos/formatos (fingerprint
  SHA-256 streaming do arquivo inteiro; `vf-core cache-prune`
  expira entradas antigas/excedentes).
- **Pasta limpa** (`_dados/`): raiz do projeto só com
  `.kdenlive`/`.mp4` finais; estado, manifestos, assets,
  legendas, revisão e relatórios em `_dados/` (+ `run_metrics.json`).
- **Shorts centrados**: fim do duplo-crop `avfilter.crop` +
  `qtblend` (crop único exato no `full_face`), tracking
  multi-frame com mediana robusta e `AudioEnvelope` fatiado.
- **`vf-cut` 4.5.0**: descongelado e deduplicado contra o
  `vf-core`, `targets=["kdenlive"]` default, verify incremental
  por intervalos de *source* e auto-apply em lote com
  realinhamento CTC.
- **`dark_channel` sem tela preta**: `full_cover` contíguo sem
  teto de slots, gaps fechados no envelope, ocupação
  `v1_camera_fx` respeitada e ducking anti-pumping unificado.
- **Coordenação entre camadas**: `camera_fx` evita V2/V3/V4/tela,
  cascata pós-review (`refresh_downstream_stages`) em broll e
  motion, e legendas smart com 3 tamanhos × 3 posições.

## Novidades v2.15.0

- **Legendas em 3 tamanhos e 3 posições** (`vf-captions` 1.14.0 +
  `vf-core` 1.13.0): `caption_size` (`pequena` 1.0x, `media` 1.3x,
  `grande` 1.6x com quebra proporcional), `caption_position`
  (`bottom`/`lower_third`/`center`), `size_rotation` por momento
  e defaults por perfil de canal; a contact sheet de QA agora
  amostra frames com legenda por estilo.
- **Cortes limpos**: B-rolls colados na V2 sem flash preto na
  emenda (`transition="cut"`/`fade` no `vf-broll` 1.14.0).
- **Cascata pós-review desacoplada**: `broll_apply_review`
  recalcula áudio/legendas via `vf_core.refresh_downstream_stages`
  (`replay_spec` + `vf-audio replay`/`vf-captions replay`), sem
  imports entre pacotes irmãos.
- **Shorts sem loop curto** (`vf-shorts` 1.11.0): aviso/trava
  `short_bottom_media_excessive_loop` e tamanhos de legenda
  recomendados por layout.
- **`vf-cut` 4.4.1 cirúrgico**: `verify_audio` incremental por
  chunk com margem ±3,0 s e cache por hash de PCM.

## Novidades v2.14.0

- **Motion sem travamento** (`vf-motion` 1.12.0): Chromium
  persistente por lote VP9a com alfa real, progresso por item
  com ETA em `motion_apply_result.json`, modo `background=True`
  com `motion_status`/`motion_cancel` e `duration_sec` derivando
  `end_sec` automaticamente.
- **Cleanup seguro** (`vf-core` 1.12.0 + `vf-broll`/`vf-audio`
  1.13.0): coleta recursiva de referências protege mídia de
  Shorts/jobs derivados; filtro AI no apply de B-roll, âncoras
  diversificadas, breaker do Coverr 404 e ducking sem pumping.
- **`vf-cut` 4.4.1 tolerante**: `align_scope="all_kept"` pula
  clipes tokenless, cache de `verify_audio` por assinatura,
  `auto_apply_safe_actions` com rollback e `text_corrections`
  compartilhado via `JobState`.
- **Legendas transparentes** (`vf-captions` 1.13.0): veto de
  frase incompleta no `smart`, `selection_diff` explicado e
  métrica CTC em sentenças + palavras.
- **Hooks limpos** (`vf-shorts` 1.10.0): penalidade de CTA
  (−2,5) e separação mínima de 15 s entre hooks em vídeos longos.

## Novidades v2.13.0

- **Zero piscar nas legendas** (`vf-captions` 1.12.0):
  contiguidade exata em centissegundos dentro do chunk, bridge
  inter-chunk de até 0,40 s e nenhum `\fad` em transições
  contínuas; densidade smart por minuto e `allow_over_broll`
  herdados do perfil.
- **B-roll específico** (`vf-broll` 1.12.0): queries genéricas de
  1 palavra expandidas para cenas visuais concretas, corte mínimo
  de relevância online e modos `dense`/`full_cover` de cobertura.
- **6 movimentos de câmera híbridos** (`vf-motion` 1.11.0):
  `zoom_in`, `zoom_out`, `drop_in`, `drop_out`,
  `drop_in_slow_zoom_out` e `slow_zoom_in_drop_out` com corte seco
  de 1 frame, modo híbrido (semântico + cadência) e herança de
  `camera_fx_*`/`motion_graphics_enabled` do perfil.
- **Áudio puro + DarkChannel**: `vf-cut` envolve `.wav`/`.mp3`
  em canvas `.mkv` preto (zero MP4) propagando `hide_v1`;
  `vf-audio` respeita `music_enabled`/`sfx_enabled`;
  `vf-shorts` ganha `faceless_broll` e `split_screen` com
  `bottom_media_paths` rotativos.
- **10 comandos dedicados**: `/paula-simples`, `/paula-full`,
  `/dark-channel`, `/tech-demo`, `/news-rapido`, `/aula-limpa`,
  `/short-viral`, `/short-demo`, `/short-split-broll` e
  `/short-dark` (14 receitas no total), 9 perfis de canal e
  abertura automática da pasta de aprovados no
  `baixar_assets.bat`.

## Novidades v2.12.1

- **Hotfix de completude da v2.12.0**: extra `vision`
  (`opencv-python-headless`) no `vf-core` para o `scene-map`
  standalone, cache do classificador Haar, filtro de janelas
  bloqueadas nos thumbnails `.kdenlive` e auditoria das linhas
  truncadas (`vf-broll` 1.11.1, `vf-audio` 1.11.1).
- **Ergonomia para o LLM**: `vf-core script` +
  `<stem>_edited_script.txt` no `cut_export`,
  `locate_phrase(which="edited"|"source")` e
  `shorts_locate_phrase` com `make_tool_guard` no `vf-shorts`.

## Novidades v2.12.0

- **Barramento de dados compartilhado** (`vf-core` 1.10.0):
  `JobState` ganha `channel_profile`, `source_transcript_path`,
  `audio_envelope_path`, `scene_map_path` e `glossary` opcionais;
  `EditedWord.timing_source` (`whisper`/`ctc`), `locate_phrase`
  determinística, `render_compact_script`,
  `sanitize_transcript_text`, `timeline_occupancy`, `scene_map`
  (rosto/tela por segmento) e `mcp_common` para os MCPs.
- **Publicação limpa no `vf-cut`** (4.4.1 cirúrgico): CTC embutido
  no `edited_transcript.json`, `source_transcript` preservado,
  `edited_audio_envelope.json` e tool `cut_locate_phrase`.
- **Posicionamento por frase**: `anchor_phrase` no `vf-broll`
  (com `broll_candidates.html` e proteção de gravação de tela via
  `scene_map`) e `anchor_text` unificado no `vf-motion`, que ganha
  4 templates técnicos (`code_block`, `terminal_command`,
  `architecture_flow`, `prompt_card` — 16 no total) e posicionamento
  consciente do rosto.
- **Consumo direto do barramento**: `vf-audio` herda o perfil e
  usa o envelope de RMS no ducking; `vf-captions` reutiliza CTC
  embutido sem rodar o modelo e faz clamp pelo envelope.
- **Ferramentas de canal**: `SHORTS_UPLOAD.md` por Short,
  `vf-core extract-thumbnails` e `baixar_assets.bat`
  (`tools/fetch_assets.py` opt-in para matte e pastas aprovadas).

## Novidades v2.11.0

- **Mídia aprovada local** (`vf-core` 1.9.0): biblioteca curada em
  `~/.vf-studio/approved/{sfx,music,broll}` (ver
  [`docs/MIDIA_APROVADA.md`](docs/MIDIA_APROVADA.md)) com resolução
  por precedência, guias B-roll `B-roll [provider] "query"` e
  `editorial_checks` no `validate-project` (alfa de motion,
  duplicados, cobertura de janelas de 45 s e overlaps V3/V4).
- **B-roll só com aprovados quando a pasta existe** (`vf-broll`
  1.10.0): `source_mode` auto completa online, `approved_only` é
  zero-HTTP, filtro NSFW fail-closed, dedup entre queries e bônus
  de resolução no ranking.
- **Áudio estrito com aprovados** (`vf-audio` 1.10.0): pasta
  não-vazia ⇒ só aprovados; `whoosh` online de 3,5–12 s é resgatado
  com trim de pico; vocais com `feat.`/`ft.` rejeitados.
- **Alfa VP9a real** (`vf-motion` 1.9.0): WebM sem alfa reprova
  fail-closed (`motion_webm_missing_alpha`), `quote_card` e
  `text_behind` consertados e zero overlap V3 resolvido por
  deslocamento/trim/descarte com telemetria.
- **Legendas higiênicas e CTC em Shorts** (`vf-captions` 1.10.0,
  `vf-shorts` 1.7.0): modo smart higieniza espaços/pontuação e
  capitaliza preservando marcas, `screen_speaker_split` espelha
  cada segmento na V2 com crop por segmento e o reuso CTC lê o
  formato editado.
- **`vf-cut` 4.4.1 cirúrgico**: suggestions acionáveis-ou-`None`,
  trim fail-closed tipado, conflito drop×trim coerente, glossário
  sem stopwords comuns, `align_scope="all_kept"` e escritas
  Windows reforçadas.

## Novidades v2.10.0

- **Blindagem Windows no núcleo** (`vf-core` 1.8.0): retry em
  `replace_file_atomic`/`_write_config`, guards no
  `probe_webm_has_alpha`, `SearchCache` multi-processo sem
  perda de chaves, guias sem B-rolls suprimidos e capítulos
  cortados em limite de palavra.
- **Ducking sem pumping** (`vf-audio` 1.9.0): `tight_adaptive`
  só volta à base após pausa ≥ 0,55 s, breaths com envelope
  suave; cues ignoram B-rolls suprimidos por WebMs.
- **Downloads compartilhados**: broll 1.9.0 e audio 1.9.0
  reusam `<shared_cache_dir>/downloads/` entre vídeos (sem
  re-baixar a mesma mídia); broll prefere imagens ≥ 1920px.
- **Motion mais rápido e seguro** (`vf-motion` 1.8.0): cache
  de WebMs por hash de conteúdo e snap `V1` que nunca invade
  `V2`/`V3` nem encolhe abaixo de 1,0 s.
- **Shorts/captions polidos** (`vf-shorts` 1.6.0,
  `vf-captions` 1.9.0): `hook_selector` sugere
  `screen_speaker_split` em trechos de tela, reuso CTC
  provado E2E nos Shorts e monotonicidade ASS inter-chunk.
- **`vf-cut` 4.4.1 cirúrgico**: escritas atômicas via
  `vf_core.write_text_atomic` (WAVs temporários com UUID),
  `cut_transcript(only_flagged=True)` sem tocar o gate de
  leitura completa.
- **DRY de setup**: helpers públicos de `vf_core.setup_local`
  reutilizados pelos 5 pacotes irmãos.

## Novidades v2.9.0

- **Windows sem `PermissionError`**: retry com backoff no
  `write_text_atomic`, heartbeat tolerante no `TaskProgress`,
  anticolisão `V2×V3` no envelope e `--summary` no
  `validate-project`; `captions_ass` gerado não derruba mais
  `attributions_complete`.
- **Chaves persistentes**: `configurar_apis.bat` grava em
  `~/.vf-studio/.env` (lê workspace + persistente, local vence).
- **Legendas sem travamento/sobreposição** (`vf-captions` 1.8.0):
  quebra em pausas ≥ 0,40 s, teto físico em toda palavra, clamp
  RMS em palavras internas, caixas `BorderStyle=3` sem zoom e
  modo `smart` desviando de WebMs/B-rolls.
- **WebMs legíveis** (`vf-motion` 1.7.0): tipografia grande,
  tempo mínimo de leitura, sync por `anchor_text`, reuso de WebM
  pré-renderizado sem re-renderizar e `camera_fx` só em ênfases
  semânticas reais.
- **B-roll na palavra** (`vf-broll` 1.8.0): `pre_roll_sec=0.15`
  nunca antes da sentença, queries nominais EN, breaker 429 por
  lote, cache compartilhado e zero sobreposição em `V2`.
- **SFX básicos** (`vf-audio` 1.8.0): só `whoosh`/`click`/`pop`/
  `hit` em mudanças reais de tela, fonte ≤ 3,5 s, `min_duration`
  por kind e `MusicPlacement.asset_id` opcional.
- **Shorts sem rosto cortado** (`vf-shorts` 1.5.0): crop seguro
  da caixa facial em todos os layouts + `screen_speaker_split`
  (cabeça em cima, tela embaixo); `vf-cut` 4.4.1 cirúrgico
  (trim=0 vira drop, merge com `confirm_*`, enumerações livres).

## Novidades v2.8.0

- **100% Kdenlive-first**: micro-clipes `< 12` frames eliminados na
  `V1`, guias nativos do Kdenlive gerados dos manifestos e
  `fade_to_black` provado no melt; foco exclusivo em Kdenlive.
- **Canais**: `ChannelProfile` (`bernardes_ai`, `canal_principal`)
  com `channels/*.json` e `docs/CHANNELS.md`, atalho
  `channel_profile` no captions e `vf-core youtube-pack` gerando
  o `YOUTUBE_UPLOAD.md` (capítulos + créditos).
- **B-roll editorial**: pacing variável de 2.5–5.5 s na
  `anchor_word`, zero fade duplo em `slide_in_*` e
  `vf-broll apply-review` em 1 passo.
- **Áudio de canal**: `voice_polish` (`clean`/`broadcast`) na A1,
  SFX com pico alinhado ao corte, playlist multi-trilha com
  crossfade e ducking `tight_adaptive`.
- **Anticolisão bidirecional**: motion eleva overlays inferiores
  (`--vf-bottom-safe`) e legendas sobem para `\an8` quando há
  gráfico em `screen_zone="bottom"`; `perspective_25d` polido e
  `camera_fx` com snap nos cortes da `V1`.

## Novidades v2.7.0

- **Concorrência e handles seguros no Windows**: `SearchCache` com
  lock, `clean-cache` fail-closed com manifesto corrompido, escrita
  atômica com UUID em todo o core e no setup, `melt` com 1 parse
  XML e `stderr` em arquivo, `qa_sheet` com cancelamento propagado.
- **Motion paralelo limitado**: até 2 workers isolados no
  `motion_apply` com ordem determinística, limpeza estrita de
  perfis/logs e SVG blindado contra `NaN`/`inf`.
- **Captions O(1) e monotônico**: índice por sequência no reuso de
  `aligned_words.json`, eventos ASS quantizados em centissegundos
  estritamente crescentes e extração de áudio só no intervalo usado.
- **Fim dos gargalos N+1**: batch do broll deduplicado/paralelo com
  catálogo gravado 1 vez, probes memoizados, loudness em lote e
  preparo de SFX deduplicado/paralelo no audio.
- **Shorts enxuto**: cascades Haar cacheadas e fallback FFmpeg de
  1 spawn por segmento no face tracking.

## Novidades v2.6.0

- **Motion sem travar**: cada gráfico HTML roda em subprocesso isolado
  matável (watchdog + `stderr` em arquivo), com
  `motion_apply_result.json` incremental, `has_alpha` real e fallback
  de letreiro no `text_behind` sem o modelo de matte.
- **Legendas sem travar**: clamp acústico incondicional sobre o áudio
  editado + teto físico por palavra + reuso de `aligned_words.json`
  por similaridade textual.
- **B-roll sincronizado à palavra-chave**: pré-roll de 0,5–1,0 s antes
  da `anchor_word`, créditos propagados ao `.mkv`, `candidate_id` puro,
  `broll_search_batch` e `review.html` com âncora destacada, palavras
  cobertas e seletor de alternativas.
- **SFX clássicos sutis**: taxonomia testada (`-20` a `-14 dB`)
  ancorada em mudanças reais na tela, aliases de schema
  (`at_sec`/`max_duration_sec`), licença do catálogo preservada e
  loop com margem de frame.
- **Shorts/cut cirúrgicos**: `.mkv` em `bottom_media_path`, face
  tracking com fallback FFmpeg + pele + diagnóstico por segmento,
  hooks sem fragmentos; `prefer_trim_tail` aceito no plano, anáfora
  retórica liberada e glossário limpo também no `sample_only`.

## Novidades v2.5.0

- **Refatoração técnica pura** (sem funcionalidade nova e sem tocar
  no `vf-cut`): correções de bugs silenciosos no Windows
  (`normcase` em comparações de caminho, escrita atômica com UUID,
  `TaskProgress` thread-safe, paridade `themes/*.json` × built-ins
  garantida por teste, handles HTTP fechados no
  `configure_apis.py`).
- **Paralelismo real**: `qa_sheet` com até 3 workers (deadline/
  cancel compartilhados, 1 único parse XML), pré-recorte `.mkv` do
  B-roll em paralelo com ordem determinística, e `SearchCache`
  com pruning de expirados + snapshot por `mtime`/`size`.
- **Motion thread-safe**: `MotionBrowserSession` seguro sob event
  loop (worker dedicada única) e tuning VP9a
  (`-row-mt 1 -cpu-used 4 -deadline good`) com alfa real preservado;
  fontes de legenda varredas uma única vez via cache.
- **Setups unificados**: os 5 `setup_local.py` delegam ao
  `register_mcp_package` do `vf-core`, preservando hooks de teste e
  o comportamento byte a byte (incl. descarte do BOM).

## Novidades v2.4.0

- **Configuração trivial de APIs**: `configurar_apis.bat` +
  `tools/configure_apis.py` (menu interativo e CLI `--status`/`--set`/
  `--unset`/`--test`/`--open`, sempre mascarando segredos) e o guia
  `docs/APIS_E_CHAVES.md`; `.env` real fora do git por padrão.
- **Provedores novos**: Coverr (vídeo no `vf-broll`, música no
  `vf-audio`) e Unsplash (fotos com `download_location`), com
  `SearchCache` de 24 h e cliente HTTP reutilizado nas buscas.
- **Visual**: 10 movimentos `qtblend` no broll; 12 templates HTML e
  9 efeitos `camera_fx` no motion, com sessão Playwright reutilizada
  e `BrandTheme` (`bernardes_ai`, `canal_principal`, `default`)
  herdado por motion e captions (`docs/THEMES.md`, `themes/`).
- **Organização**: `vf-core dashboard` gera o `dashboard.html` do
  projeto e `vf-core clean-cache` remove caches não referenciados
  dos pools sem tocar no que os manifestos usam.

## Novidades v2.3.0

- `vf-core` 1.3.0: QA sheet adaptativa e dirigida por
  `job_state_path` (timeout proporcional, labels por overlay/motion),
  pools `audio_pool/`/`cache/` isentos no validator com fallback
  de catálogo, faixas lógicas `V1`–`V4` por `z_hint` no envelope,
  `probe_webm_has_alpha()` e `JobState.cut_aligned_words_path`.
- `vf-motion` 1.3.0: fim do hang — preflight de matte sem download
  implícito, `rembg` em subprocesso matável, `matte_ok` consistente,
  gráficos a ≤30 fps, `progress.json` vivo e retorno persistido em
  `motion_apply_result.json`.
- `vf-captions` 1.4.0: clamp acústico RMS do fim da fala, teto de
  palavra final, `tail_linger_sec` transparente com nota, smart sem
  início truncado, `exclude_terms` e reuso explícito via
  `cut_aligned_words_path`.
- `vf-broll` 1.4.0: pool isolado `broll_pool/`, bloqueio NASA fora
  de tema espacial, vídeo ≥960 px, duração exata sem crop duplo,
  warning de fonte duplicada e `broll_cleanup_unused`.
- `vf-audio` 1.4.0: ducking absoluto (sem flat −12 dB nem salto
  para 0 dB), `audio_pool/`, warnings em busca vazia, sinônimos de
  whoosh anti-clima e `audio_cleanup_unused`.
- `vf-cut` 4.4.1: fim do `_final_final`, `cut_aligned_words_path`
  no JobState, stopword única de overlap, paralelismo retórico
  ampliado, guard de trim truncado e glossário sem conectores.
- `vf-shorts` 1.3.0: facecam PIP nos cantos por segmento
  (`corner_facecam`, `segment_tracking`) e QA sheet vertical por
  Short (`generate_qa_sheet`).

## Novidades v2.2.0

- `vf-core` 1.2.0: `TaskProgress` + `compute_task_timeout`,
  `avfilter.crop` substituindo o `crop` MLT, `qa-sheet` (contact
  sheet visual), Drag & Drop interativo no `review.html` e
  `camera_fx` na `V1` via `meta["v1_camera_fx"]`.
- `vf-captions` 1.3.0: sincronia cirúrgica (clamp da última
  palavra, `tail_linger` efetivo), animação pop, `style_rotation`
  dos 5 estilos e Shorts in-place (`short_XX.kdenlive`).
- `vf-broll` 1.3.0: limites `40 MB / 180 s`, pré-corte `.mkv`,
  `fit_mode` `blur_bg`/`custom_bg`, `candidate_id` + catálogo.
- `vf-audio` 1.3.0: SFX anti-voz (blocklist de pronúncias),
  `audio_catalog.json`, SFX distribuídos pela timeline e
  `candidate_id` no apply.
- `vf-shorts` 1.2.0: tracker multi-estágio (CLAHE → Haar →
  `motion_centroid` → centrado com warning), `speaker_x_hint` e
  `split_screen` 100% com `avfilter.crop`/`blur_bg`.
- `vf-motion` 1.2.0: anti-hang com deadlines no Playwright e no
  `rembg` (640 px, health com smoke-test) e motor `camera_fx`
  (`zoom_in`/`zoom_out`/`punch_in`/`punch_out`/`drift_pan`).
- Receitas `/teste-completo`, `/youtube` e `/shorts` alinhadas
  às assinaturas reais (campos por item, `uv run --project`,
  `validate-project` + `qa-sheet`).

## Novidades v2.1.0

- `vf-core` 1.1.0: `configure_clean_cli()`, atribuição completa
  (`creator`/`license_version`/`source_url` validada),
  `map_edited_window_to_source()` para consumidores `2b`,
  `validator.py` (`vf-core validate-project` + `CREDITS.md`),
  helpers `stages/` + `<stem>_final.kdenlive` e descoberta resiliente
  de pastas versionadas (`vf-cut-4.4.1`) no setup.
- `vf-cut`: health fail-closed do alinhador, paridade total CLI
  (`transcript`, `plan --trim-clips/@arquivo.json`), trims aditivos,
  gates com `export_blocked`/`blocking_reasons` e glossário em 5 âncoras.
- `vf-captions` 1.2.0: reuso de `aligned_words.json` do `vf-cut`,
  smart sem frase truncada (`smart_max_moments=0` auto-escala),
  `range_presets` e `text_corrections`.
- `vf-broll`/`vf-audio` 1.2.0: retry `504`, over-fetch/relevância/
  queries EN/upscale warning (broll); anti-vocal, trim RMS de SFX
  15–45 s, loudness auditável e batching do `dialogue_a1_norm.wav` (audio).
- Hotfix `2b`: `vf-shorts` 1.1.0 com face tracking por segmentos-fonte,
  loop do bottom no split-screen e ganchos sem conector suspenso;
  `vf-motion` 1.1.0 com `text_behind` por segmentos, `web_scroll`
  (6ª tool) e templates responsivos 16:9/9:16.
- Receitas no contrato final único `<stem>_final.kdenlive` (+ `stages/`)
  com etapa obrigatória `vf-core validate-project` gerando
  `final_validation_report.json` e `CREDITS.md`.

## Novidades v2.0.0

- Hotfixes da v1.5.x: XML nativo Kdenlive 26.08.2 sem `internal_added` em
  filtros editáveis, registro fail-closed de todos os MCPs (incl. `vf-cut`),
  `dialogue_wav` normalizado na A1 do `vf-audio` 1.1.0 (ducking real 0.40 s,
  Archive keyless + UA Wikimedia), cover-crop e densidade
  `1 vídeo + 1 imagem / 45 s` no `vf-broll` 1.1.0 (Archive/NASA keyless) e
  CTC vetorizado GPU no `vf-captions` 1.1.1 (`extras: asr+align` ativos).
- `vf-shorts` 1.0.0: ganchos virais, face tracking OpenCV suavizado,
  projetos `full_face` e `split_screen` 9:16 em envelope próprio.
- `vf-motion` 1.0.0: 6 templates Web Animation com alfa real (VP9
  `yuva420p` via Edge/Chrome local), captura web, 2.5D `frei0r.c0rners`
  e Texto Atrás do Apresentador com matte ≤8 s.
- Perfis de MCP (`all`, `youtube`, `shorts`, `minimal`) no instalador e
  receitas oficiais `/decupar`, `/youtube`, `/shorts`, `/teste-completo`.
- `/teste-completo` gera 1 `.kdenlive` longo unificado
  (`<stem>_completo.kdenlive`) + 3 projetos de Shorts distintos.

## Novidades v1.5.0

- `vf-audio` 1.0.0: busca free em cascata (`Freesound`/`Jamendo` opcionais →
  `Openverse`/`Wikimedia` keyless → pasta local curada), ganho de diálogo
  `-16 LUFS` na A1, música com ducking na A2, SFX na A3, `review_audio.html`,
  5 tools MCP e compilação cumulativa sem MP4 automático.
- `vf-core`: ganho de trilha/clipe (`gain_db`), `StageManifest.meta` e
  roteamento determinístico `A1` (diálogo), `A2` (música) e `A3` (SFX).
- Receita ativável `/teste-completo`: exercita `vf-cut`, `vf-captions`,
  `vf-broll` e `vf-audio` sobre o vídeo da pasta raiz em um único comando,
  instalada automaticamente em toda pasta preparada.
- Instalador unificado v1.5.0 com os 5 pacotes e 4 MCPs.

## Novidades v1.4.0

- `vf-captions` 1.1.0: correção da última palavra/flicker, alinhador CTC
  opcional, 5 estilos elegantes auto-adaptáveis e modos `full`, `first_30s`,
  `smart` e `ranges`.
- `vf-broll` 1.0.0: busca free em cascata (`Pexels`/`Pixabay` opcionais →
  `Openverse`/`Wikimedia` keyless → pasta local), Ken Burns `qtblend`,
  `review.html`, 5 tools MCP e compilação cumulativa em V2/V3.
- `vf-core`: `kdenlive:id` em todos os `<entry>` e `asset_duration_frames`
  para B-roll com `source_in_frame > 0`.
- Instalador unificado v1.4.0 com os 4 pacotes e 3 MCPs.

## Instalação

O fluxo oficial é único para todo o workspace. Os `.bat` dentro dos pacotes
são apenas wrappers de compatibilidade.

### Windows

1. Baixe o bundle único `vf-studio-v3.7.0-windows.zip` em
   [`releases/v3.7.0/`](releases/v3.7.0/) e extraia.
2. Execute **`instalar_vf_studio.bat`** uma única vez.
   Ele instala `vf-core[asr]`, `vf-cut[align]`, `vf-captions[asr,align]`,
   `vf-broll`, `vf-audio`, `vf-shorts` e `vf-motion[matte]`, valida
   FFmpeg/ffprobe e registra os 6 MCPs.
3. O instalador cria `TesteRapido/` já com `opencode.json`, guias, as
   receitas oficiais e todos os MCPs para teste imediato.
4. Para outra pasta, execute:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Caminho\Da\Sua\Pasta"
   preparar_pasta_vf_studio.bat "C:\Caminho\Da\Sua\Pasta" --profile youtube
   ```
   Perfis: `all` (padrão, 6 MCPs), `youtube` (sem shorts), `shorts`
   (sem motion) e `minimal` (`vf-cut` + `vf-captions`). Todos incluem
   `vf-cut`; perfil inválido falha fechado.

### Teste completo (`/teste-completo`)

Coloque um vídeo (`.mp4`/`.mkv`/`.mov`) na raiz da pasta preparada, abra o
OpenCode nela e digite `/teste-completo` (ou peça *"faça um teste completo
usando o vídeo na pasta raiz"*). A receita encadeia `vf-cut` →
`vf-broll` (1+1 a cada 45 s) → `vf-motion` → `vf-audio` →
`vf-captions` (smart alinhado) → `vf-shorts` em modo `2b`, sem MP4 automático,
e entrega o `.kdenlive` longo unificado (`<stem>_final.kdenlive`, com
intermediários em `stages/` e validação `vf-core validate-project` +
`CREDITS.md`) mais 3 Shorts (`short_01`–`short_03`) em
`teste_completo_out/`. O setup grava
as receitas em `MCP_GUIDES/` e `.opencode/commands/`. Chaves opcionais de
API ficam no modelo `.env.example` (nunca commite valores reais).

### Python wheels

```bash
uv pip install vf_core-1.20.0-py3-none-any.whl
uv pip install vf_cut-5.5.0-py3-none-any.whl
uv pip install vf_captions-1.19.0-py3-none-any.whl
uv pip install vf_broll-1.20.0-py3-none-any.whl
uv pip install vf_audio-1.19.0-py3-none-any.whl
uv pip install vf_shorts-1.18.0-py3-none-any.whl
uv pip install vf_motion-1.18.0-py3-none-any.whl
vf-core health
vf-cut health
vf-captions health
vf-broll health
vf-audio health
vf-shorts health
vf-motion health
```

Consulte [`vf-core/README.md`](vf-core/README.md),
[`vf-cut/README.md`](vf-cut/README.md),
[`vf-captions/README.md`](vf-captions/README.md),
[`vf-broll/README.md`](vf-broll/README.md),
[`vf-audio/README.md`](vf-audio/README.md),
[`vf-shorts/README.md`](vf-shorts/README.md) e
[`vf-motion/README.md`](vf-motion/README.md) para requisitos, comandos e
fluxo de edição.

## Release

O release atual é [`v3.7.0`](https://github.com/ticosanjr/vf-studio/releases/tag/v3.7.0):
**vf-studio v3.7.0 — cobertura 1+1/45 s nos B-rolls, Shorts reutilizando
B-roll automaticamente, `vf-cut` 5.5.0 com verify decimal-safe e merge
seguro, `vf-motion` 1.18.0 com matte paralelo e `V2` protegido,
`vf-audio` 1.19.0 com `audio_search_batch`/fallback keyless e
`vf-captions` 1.19.0 smart 12–22% com `text_corrections`**,
com `vf-core` 1.20.0, `vf-cut` 5.5.0, `vf-captions` 1.19.0,
`vf-broll` 1.20.0, `vf-audio` 1.19.0, `vf-shorts` 1.18.0 e
`vf-motion` 1.18.0. Assets e checksums em
[`releases/v3.7.0/`](releases/v3.7.0/); o histórico fica nas pastas
por versão em [`releases/`](releases/). O `v2.15.0` trouxe legendas
em 3 tamanhos; o `v2.14.0` destravou o
motion; o `v2.13.0` zerou o piscar
das legendas; o `v2.12.1` fechou a
completude da v2.12.0; o `v2.12.0` trouxe o
barramento de dados; o `v2.11.0` trouxe a mídia
aprovada local; o `v2.10.0` blindou o
Windows e acelerou o pipeline; o `v2.9.0` endureceu
Windows/legendas/WebMs; o `v2.8.0` fechou o canal
100% Kdenlive; o `v2.7.0` otimizou sem
funcionalidades novas (thread-safety e fim dos N+1); o `v2.6.0` fechou a produção
sem travamentos; o `v2.5.0` foi a refatoração
técnica (Windows, paralelismo e setups unificados); o `v2.4.0` trouxe
Coverr/Unsplash, 10 movimentos, 12 templates, 9 `camera_fx`,
BrandTheme e configuração trivial de APIs; o `v2.3.0` eliminou os
hangs do matte, a sincronia física das legendas e os defeitos do
XML v2.2.0; o `v2.2.0` trouxe `blur_bg`/`custom_bg`, Drag & Drop e
`camera_fx` na V1.

Cada release exige um repomix novo e mantém no máximo 3 versões em
`releases/`.
````
