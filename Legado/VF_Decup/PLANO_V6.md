## TL;DR

* **Objetivo:** Reescrever do zero o motor interno do `vf_decup` para arquitetura **Word-Atomic v6.0.0** pronta para produção (Whisper batched com overlap seguro + alinhador global MMS-300M com normalização fonética técnica + K-weighted LUFS em NumPy + guarda anti-respiração + preservação de `non_speech_audio` + quantização `round` inteligente com fade seletivo em coarticulação + micro-verify cirúrgico + golden smoke real), mantendo 100% da interface MCP/CLI e dos protocolos de saída `vf_core`/Kdenlive.
* **Plano:** 7 fases em ordem sequencial (`Fase 1` -> `Fase 7`), mantendo o pacote importável e verde ao final de cada fase.
* **Critério global de pronto:** `uv run ruff check src tests`, `uv run pytest`, `uv run pytest -m real_media`, artefatos `vf_core`/Kdenlive validados ponta a ponta, `repomix` atualizado e release `6.0.0` concluída com PASS.

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; criar abstrações fora do especificado.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Pré-flight de Contratos, Ambiente Windows CUDA e Modelos Word-Atomic v6.0.0 [P0]

### TL;DR

Audita consumidores de artefatos do `vf_decup` no monorepo, trava `torchaudio` no mesmo índice CUDA do `torch` no `pyproject.toml`/instaladores Windows, atualiza a versão para `6.0.0`, reescreve `models.py` com `WordNode`/`WordGraph`/`SpacingConfig`/`CutPlan` v6.0 e substitui os testes legados. Validação via `uv run pytest tests/test_models.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `vf-core/` (`contracts.py`, `envelope.py`, `kdenlive.py`, `video_cache.py`) | Conferir schemas exatos exigidos pelo ecossistema `vf_core` |
| LER | Demais pacotes MCP irmãos no repositório (busca somente leitura por `cut_aligned_words_path`, `aligned_words.json`, `edited_audio_envelope`, `base_timeline`) | Verificar se algum MCP lê o formato interno de `aligned_words.json` ou campos extras |
| LER | `vf_decup/pyproject.toml`, `vf_decup/instalar_vf_decup.bat`, `vf_decup/preparar_pasta_vf_decup.bat`, `vf_decup/src/vf_decup/setup_local.py`, `vf_decup/src/vf_decup/models.py` | Inspecionar índices CUDA, versões de `faster-whisper`/`torch` e contratos atuais |
| EDITAR | `vf_decup/pyproject.toml` | Versão `"6.0.0"`; incluir `torchaudio` em `optional-dependencies.align` no mesmo índice CUDA de `torch`; registrar marker pytest `real_media`; remover entrypoint `vf_decup-benchmark` se existir |
| EDITAR | `vf_decup/instalar_vf_decup.bat`, `vf_decup/src/vf_decup/setup_local.py` | Garantir instalação/verificação de `torchaudio` na build CUDA (falhar se wheel CPU for instalada com GPU NVIDIA presente) e checagem de `torchaudio.pipelines.MMS_FA` |
| EDITAR | `vf_decup/src/vf_decup/__init__.py` | Definir `__version__ = "6.0.0"` sem imports pesados |
| EDITAR | `vf_decup/src/vf_decup/models.py` | Reescrever do zero com `WordNode`, `WordGraph`, `SpacingConfig`, `CutSegment` (`force_fade_in`/`force_fade_out`), `CutPlan` v6.0 (`dropped_word_ids`), campos VFR em `MediaInfo` e helpers racionais |
| REMOVER | `vf_decup/tests/test_*.py` | Remover testes legados v1–v5 |
| EDITAR | `vf_decup/tests/conftest.py` | Fixtures compartilhadas (`synthetic_media`, `make_wav_16k`, `make_word_graph`) |
| CRIAR | `vf_decup/tests/test_models.py` | Testes unitários dos modelos v6.0, conversões racionais, presets e compatibilidade de overrides |
| NÃO TOCAR | `vf-core/`, módulos de outros MCPs, `vf_decup/src/vf_decup/clips.py`, `vf_decup/src/vf_decup/mcp_server.py` | Protegidos nesta fase |

**Contratos e Invariantes:**

* Constantes: `SAMPLE_RATE = 48000`, `ANALYSIS_SAMPLE_RATE = 16000`, `MIN_SEGMENT_MS = 120`, `PLAN_VERSION = "6.0"`.
* Helpers racionais exatos (`Fraction`, arredondamento half-up, fail-closed em `< 0` ou `<= 0`):
* `frame_to_sample(frame: int, fps_num: int, fps_den: int, sample_rate: int = SAMPLE_RATE) -> int`
* `sample_to_frame(sample: int, fps_num: int, fps_den: int, sample_rate: int = SAMPLE_RATE) -> int`
* `seconds_to_samples(seconds: float, sample_rate: int = SAMPLE_RATE) -> int`
* `samples_to_seconds(sample: int, sample_rate: int = SAMPLE_RATE) -> float`


* `SpacingConfig(BaseModel)` (`extra="forbid"`, `frozen=True`):
* `word_gap_ms: int = Field(ge=0, le=2000)`
* `sentence_gap_ms: int = Field(ge=0, le=3000)`
* `min_cut_silence_ms: int = Field(ge=0, le=5000)`
* `edge_guard_ms: int = Field(default=15, ge=5, le=60)`
* `crossfade_ms: int = Field(default=6, ge=0, le=50)`
* `SPACING_PRESETS`:
* `"tight"`: `word_gap_ms=35, sentence_gap_ms=95, min_cut_silence_ms=160, edge_guard_ms=15, crossfade_ms=6`
* `"balanced"`: `word_gap_ms=70, sentence_gap_ms=170, min_cut_silence_ms=260, edge_guard_ms=18, crossfade_ms=10`
* `"relaxed"`: `word_gap_ms=130, sentence_gap_ms=280, min_cut_silence_ms=400, edge_guard_ms=20, crossfade_ms=15`


* `resolve_spacing(aggressiveness, *, word_gap_ms=None, sentence_gap_ms=None, min_cut_silence_ms=None, edge_guard_ms=None, crossfade_ms=None, max_pause_ms=None, min_silence_ms=None, pad_before_ms=None, pad_after_ms=None) -> SpacingConfig`:
* Overrides diretos prevalecem sobre legados (`max_pause_ms -> word_gap_ms`, `min_silence_ms -> min_cut_silence_ms`, `pad_before_ms/pad_after_ms -> edge_guard_ms` clampado em `5..60`).
* Se `sentence_gap_ms` explícito `< word_gap_ms`, levantar `ValueError`.




* `MediaInfo`: preservar todos os campos atuais e adicionar `is_vfr: bool = False`, `r_frame_rate: str = ""`, `avg_frame_rate: str = ""`.
* `WordNode(BaseModel)` (`extra="forbid"`): `word_id: int`, `clip_id: int`, `index_in_clip: int`, `text: str`, `norm_text: str`, `phonetic_start_sample: int`, `phonetic_end_sample: int`, `acoustic_start_sample: int`, `acoustic_end_sample: int`, `asr_prob: float | None`, `align_score: float = 1.0`, `align_source: Literal["mms", "whisper_fallback"] = "mms"`, `is_sentence_end: bool = False`, `flags: list[ClipFlag]`, `dropped: bool = False`, `drop_reason: str | None = None`.
* `WordGraph(BaseModel)` (`extra="forbid"`): `version: str = PLAN_VERSION`, `sample_rate: int = SAMPLE_RATE`, `duration_samples: int`, `noise_floor_db: float`, `hf_noise_floor_db: float`, `words: list[WordNode]`, `clips: list[AtomicClip]`.
* `CutSegment`: preservar todos os campos atuais e adicionar `force_fade_in: bool = False` e `force_fade_out: bool = False` (sinalizando bordas de coarticulação/alta energia que exigem fade de 1 frame no Kdenlive).
* `CutPlan`: `version: str = "6.0"`, `spacing: SpacingConfig`, `dropped_word_ids: list[int] = Field(default_factory=list)`, preservando demais campos exigidos por `mcp_server.py` e `nle.py` e validadores de lip-sync (`video_shift == audio_shift`) e continuidade sem gaps/overlaps.

**Passos (ordem estrita):**

1. Ler os arquivos de `vf-core/` e buscar referências a `cut_aligned_words_path`, `aligned_words.json`, `edited_audio_envelope` e `base_timeline` nos demais pacotes MCP do repositório; documentar o schema exato exigido em comentário no topo de `models.py`.
2. Ler `vf_decup/pyproject.toml`, `vf_decup/instalar_vf_decup.bat`, `vf_decup/src/vf_decup/setup_local.py` e checar versões instaladas via `uv run python -c "import faster_whisper, torch; print(faster_whisper.__version__, torch.__version__, torch.cuda.is_available())"`.
3. Atualizar `vf_decup/pyproject.toml` (`version = "6.0.0"`, `torchaudio` no extra `align` com mesmo índice CUDA de `torch`, marker `real_media`), `vf_decup/instalar_vf_decup.bat` e `vf_decup/src/vf_decup/setup_local.py`.
4. Atualizar `vf_decup/src/vf_decup/__init__.py` e reescrever `vf_decup/src/vf_decup/models.py`.
5. Remover todos os `vf_decup/tests/test_*.py` legados, atualizar `vf_decup/tests/conftest.py` e criar `vf_decup/tests/test_models.py`.

**Edge Cases e Erros Previstos:**

* `frame_to_sample`/`sample_to_frame` com valor negativo ou `fps <= 0` -> `ValueError`.
* `resolve_spacing` com `sentence_gap_ms < word_gap_ms` explícito -> `ValueError`.
* `CutPlan` com `video_shift != audio_shift` ou gap/overlap entre segmentos consecutivos -> `ValidationError`.
* `torchaudio` sem build CUDA quando `torch.cuda.is_available()` for `True` -> `setup_local.py` retorna erro explícito de mismatch CUDA.

**Validação (PASS/FAIL):**

* **Comando:** `cd vf_decup && uv run ruff check src/vf_decup/__init__.py src/vf_decup/models.py src/vf_decup/setup_local.py tests/conftest.py tests/test_models.py && uv run pytest tests/test_models.py`
* **PASS:** exit code `0`, zero erros de lint e 100% dos testes passando.

---

## Fase 2: Motor Acústico Anti-Respiração, K-Weighted LUFS em NumPy e Mídia Single-Pass com VFR [P1]

### TL;DR

Substitui as 5 chamadas sequenciais de FFmpeg na análise por 1 extração 16 kHz + medição real ITU-R BS.1770-4 K-weighted LUFS e normalização linear em NumPy puro (`-16.0 LUFS`), adiciona detecção de VFR no `probe_media` e implementa expansão acústica por palavra com trava anti-respiração na borda esquerda. Validação via `uv run pytest tests/test_media_acoustic.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `vf_decup/src/vf_decup/acoustic.py`, `vf_decup/src/vf_decup/media.py`, `vf_decup/src/vf_decup/models.py` | Conferir constantes de banda fricativa, wrappers `vf_core` e campos de `MediaInfo` |
| EDITAR | `vf_decup/src/vf_decup/acoustic.py` | Reescrever motor vetorizado com `expand_word_acoustic_bounds` (anti-respiração) e `snap_coarticulation_cut` |
| EDITAR | `vf_decup/src/vf_decup/media.py` | Reescrever `ensure_analysis_assets` para 1 FFmpeg + K-weighted LUFS/normalização/RMS/HF em NumPy puro + detecção VFR em `probe_media` |
| CRIAR | `vf_decup/tests/test_media_acoustic.py` | Testes de anti-respiração, `/s/` final, K-weighted LUFS em NumPy, normalização, detecção VFR e cache |
| NÃO TOCAR | `vf_decup/src/vf_decup/models.py`, `vf_decup/src/vf_decup/mcp_server.py` | Fronteiras de outras fases |

**Contratos e Invariantes:**

* `acoustic.py`:
* `BIN_SECONDS = 0.01`, `BIN_SAMPLES_16K = 160`, `BIN_SAMPLES_48K = 480`.
* `compute_rms_and_hf_10ms(audio_16k: np.ndarray, *, low_hz: float = 2500.0, high_hz: float = 7500.0) -> tuple[np.ndarray, np.ndarray]`: calcula ambos em float64 em chunks de `20_000` frames (clamp `-80.0 dBFS`).
* `compute_hf_rms_db_10ms(audio_16k, *, low_hz=2500.0, high_hz=7500.0) -> np.ndarray`: wrapper fino sobre `compute_rms_and_hf_10ms` (mantém compatibilidade com `clips.py` até a Fase 6).
* `estimate_noise_floor_db(rms_db_10ms) -> float` (percentil 8 sobre `> -75.0`, clamp `[-65.0, -45.0]`).
* `estimate_hf_noise_floor_db(hf_rms_db_10ms) -> float` (percentil 10 sobre `> -75.0`, clamp `[-75.0, -52.0]`).
* `find_valley_midpoint(rms_db_10ms, start_sec, end_sec) -> ValleyMidpoint`.
* `expand_word_acoustic_bounds(words, rms_db_10ms, hf_rms_db_10ms, *, vad_probs_10ms=None, noise_floor_db, hf_noise_floor_db, media_samples, max_expand_left_ms=80, max_expand_right_ms=160) -> list[WordNode]`:
* **Borda esquerda (anti-respiração):** expandir SOMENTE enquanto `rms > noise_floor_db + 4.5` E (quando `vad_probs_10ms` fornecido) `vad_probs_10ms[bin] >= 0.35`. NUNCA expandir à esquerda por `hf_rms`.
* **Borda direita (proteção seletiva de fricativa):** expandir enquanto `rms > noise_floor_db + 4.5`, OU (`hf_rms > hf_noise_floor_db + 9.0` E (`norm_text` termina em `("s", "z", "x", "f", "v", "r", "ch", "sh", "th")` OU `vad_probs_10ms[bin] >= 0.25`)).
* **Não-invasão:** nunca ultrapassa o ponto médio/vale entre `prev.phonetic_end_sample` e `curr.phonetic_start_sample`.


* `snap_coarticulation_cut(target_sample, rms_db_10ms, *, window_ms=25, min_sample, max_sample) -> int`: retorna o sample central do bin de menor energia em `±window_ms`.


* `media.py`:
* `NORM_VERSION = "v6_mem_kweighted_16lufs"`.
* `measure_k_weighted_lufs_16k(audio_16k: np.ndarray) -> float`: implementa ITU-R BS.1770-4 em NumPy puro sem dependências extras:
* Calcula a resposta em frequência combinada $H(f) = H_{\text{shelf}}(f) \cdot H_{\text{hp}}(f)$ pela transformada bilinear exata em `fs = 16000.0 Hz` (Estágio 1 high-shelf: $f_0 = 1681.97445\text{ Hz}$, $G = +3.99984\text{ dB}$, $Q = 0.707175$; Estágio 2 high-pass RLB: $f_0 = 38.13547\text{ Hz}$, $Q = 0.500327$).
* Aplica filtragem FFT por blocos (overlap-save, tamanho `16384` samples) em float64.
* Calcula loudness integrado com janelas de `400 ms` (`6400` samples), passo `100 ms` (`1600` samples, 75% overlap), gate absoluto `-70.0 LUFS` e gate relativo `-10.0 LU` (`-0.691 + 10 * log10(mean_gated_power)`). Retorna `-70.0` se sinal for mudo ou `< 400 ms` (fallback RMS K-weighted se `0 < len < 6400`).


* `normalize_audio_linear_mem(audio_16k: np.ndarray, *, target_lufs: float = -16.0) -> tuple[np.ndarray, float, float, float]`: mede `input_lufs = measure_k_weighted_lufs_16k(audio_16k)`, aplica ganho linear constante `clamp(target_lufs - input_lufs, -12.0, +20.0) dB` (ou `0.0 dB` se `input_lufs <= -69.5`), soft-limiter `tanh` acima de `0.85` (`-1.4 dBFS`), mede `output_lufs` e retorna `(normalized_f32, input_lufs, applied_gain_db, output_lufs)`.
* `ensure_analysis_assets(video_path, work_dir, *, force=False) -> AnalysisAssets`: 1 `probe_media`, 1 `extract_analysis_wav`, `normalize_audio_linear_mem`, gravação atômica de `analysis_16k.wav`, `rms_10ms.npy`, `hf_rms_10ms.npy`, `media.json` (com `applied_gain_db`), `analysis.json`. `AnalysisAssets` inclui `hf_rms_path: Path`.
* `probe_media(path) -> MediaInfo`: preenche `r_frame_rate`, `avg_frame_rate` e `is_vfr = True` quando ambos positivos e `abs(r_fps - avg_fps) / max(r_fps, avg_fps) > 0.01`.
* Preservar wrappers públicos delegados a `vf_core`: `MediaError`, `NvencProbe`, `find_ffmpeg`, `find_ffprobe`, `run_ffmpeg_safe`, `probe_nvenc`, `nvenc_args`, `load_wav_16k_float32`, `register_windows_cuda_dlls`, `probe_gap_visual_motion`, `measure_loudness_details`.



**Passos (ordem estrita):**

1. Ler `vf_decup/src/vf_decup/acoustic.py` e `vf_decup/src/vf_decup/media.py`.
2. Reescrever `vf_decup/src/vf_decup/acoustic.py` com regras anti-respiração e proteção seletiva de fricativas.
3. Reescrever `vf_decup/src/vf_decup/media.py` com `measure_k_weighted_lufs_16k`, `normalize_audio_linear_mem`, 1 única extração FFmpeg, `hf_rms_10ms.npy` e detecção VFR.
4. Criar `vf_decup/tests/test_media_acoustic.py` cobrindo: respiração 4 kHz com `vad=0.05` antes da palavra não expandida; `/s/` final em `"dados"` expandido; ruído pós-palavra em `"casa"` não expandido; precisão de `measure_k_weighted_lufs_16k` em senoide 1 kHz `-20 dBFS` (deve medir `-20.7 ± 1.0 LUFS`) e atenuação de 30 Hz pelo filtro RLB; áudio mudo sem `NaN`; detecção `is_vfr`; cache hit/miss de `ensure_analysis_assets`.

**Edge Cases e Erros Previstos:**

* Áudio 100% zeros -> `measure_k_weighted_lufs_16k` retorna `-70.0` e `normalize_audio_linear_mem` retorna ganho `0.0 dB` sem `NaN`/`Inf`.
* Áudio `< 160` samples -> `compute_rms_and_hf_10ms` retorna dois arrays vazios float64.
* `avg_frame_rate == "0/0"` no `ffprobe` -> sem divisão por zero; `is_vfr = False`.
* Palavras coladas (`gap == 0`) -> `expand_word_acoustic_bounds` garante `start < end` e zero overlap.

**Validação (PASS/FAIL):**

* **Comando:** `cd vf_decup && uv run ruff check src/vf_decup/acoustic.py src/vf_decup/media.py tests/test_media_acoustic.py && uv run pytest tests/test_models.py tests/test_media_acoustic.py`
* **PASS:** exit code `0`, zero erros de lint e 100% dos testes passando.

---

## Fase 3: Normalização Fonética Técnica, ASR Batched com Overlap Seguro e Alinhador Global MMS-300M [P1]

### TL;DR

Cria `phonetics.py` (normalização PT-BR/EN/IT para termos técnicos, anos, decimais, moedas e siglas), reescreve `asr.py` para Silero VAD + macro-chunks `<= 28 s` com corte em respiração ou overlap `0.50 s` + `BatchedInferencePipeline`, e reescreve `aligner.py` para `MMS_FA` em janelas `<= 60 s` com liberação de VRAM por janela e compatibilidade preservada de `aligned_words.json`. Validação via `uv run pytest tests/test_asr_aligner.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `vf_decup/src/vf_decup/asr.py`, `vf_decup/src/vf_decup/aligner.py` | Conferir `build_hotwords`, `sample_clips_for_glossary`, `extract_post_transcript_glossary_candidates` e schema de `aligned_words.json` |
| CRIAR | `vf_decup/src/vf_decup/phonetics.py` | Normalizador fonético técnico PT-BR/EN/IT para dicionário ASCII do `MMS_FA` |
| EDITAR | `vf_decup/src/vf_decup/asr.py` | Reescrever para Silero VAD 10 ms + macro-chunks seguros (breath split + overlap `0.50 s` com deduplicação) + Whisper batched + fallback CPU + unload VRAM |
| EDITAR | `vf_decup/src/vf_decup/aligner.py` | Reescrever para `MMS_FA` em janelas `<= 60 s` com limpeza de VRAM por janela, fallback por confiança/drift e `aligned_words.json` retrocompatível |
| CRIAR | `vf_decup/tests/test_asr_aligner.py` | Testes de `phonetics`, split de fala contínua > 28 s sem cortar palavras, deduplicação de overlap, Whisper batched/fallback, MMS-300M e cache |
| NÃO TOCAR | `vf_decup/src/vf_decup/models.py`, `vf_decup/src/vf_decup/acoustic.py`, `vf_decup/src/vf_decup/media.py` | Camadas fechadas |

**Contratos e Invariantes:**

* `phonetics.py`:
* `normalize_word_for_mms(text: str, language: str = "pt") -> str`:
* Inteiros/anos `0..9999` por extenso (`2026 -> "dois mil e vinte e seis"`, `3060 -> "tres mil e sessenta"`), decimais/versões (`v5.5 -> "ve cinco ponto cinco"`, `4.1 -> "quatro ponto um"`), porcentagens (`80% -> "oitenta por cento"`), moedas (`R$ 500 -> "quinhentos reais"`, `€ 60 -> "sessenta euros"`, `$ 20 -> "vinte dolares"`).
* Siglas soletradas PT-BR (`MCP`, `API`, `LLM`, `OBS`, `SQL`, `CPU`, `GPU`, `CLI`, `SDK`, `FPS`, `CSV`, `PDF`, `HTML`, `CSS`, `IA`, `AI`, `URL`, `VRAM`, `JSON`, `CUDA`, `NLE`, `XML`, `MP4`, `WAV`).
* Dobra diacríticos (NFKD) mantendo apenas `[a-z']` separados por espaço único; retorna `""` para pontuação pura.




* `asr.py`:
* `MACRO_CHUNK_MAX_SEC = 28.0`, `VAD_SPLIT_SILENCE_SEC = 1.2`, `MACRO_CHUNK_OVERLAP_SEC = 0.50`, `BREATH_SPLIT_MIN_MS = 120`, `BREATH_MAX_VAD_PROB = 0.20`, `DEFAULT_CUDA_BATCH_SIZE = 8`, `DEFAULT_CPU_BATCH_SIZE = 4`.
* `MacroChunk(dataclass)`: `start_sample_16k: int`, `end_sample_16k: int`, `overlap_left_samples: int = 0`, `overlap_right_samples: int = 0`.
* `build_macro_chunks(audio_16k, vad_probs_10ms, rms_db_10ms, *, noise_floor_db) -> tuple[list[MacroChunk], list[tuple[int, int, float]]]`:
* Quebra fala contínua em silêncios `>= 1.2 s`.
* Se um bloco exceder `28.0 s`: busca primeiro pausa de respiração (`vad_prob < 0.20` por `>= 120 ms`) dentro de `[18.0 s, 28.0 s]` e divide no midpoint sem overlap. Se não existir respiração nessa janela, divide no bin de menor RMS em `[22.0 s, 28.0 s]` adicionando `0.50 s` de overlap nas bordas adjacentes.
* Detecta trechos `non_speech_spans` (`vad_p90 < 0.25`, duração `>= 1.2 s`, pico `>= -24.0 dBFS`).


* `deduplicate_overlap_words(chunk_results: Sequence[tuple[MacroChunk, list[RawAsrWord]]]) -> list[RawAsrWord]`: para palavras caindo na zona de overlap entre chunk `i` e `i+1`, mantém a palavra cujo midpoint está mais distante da borda externa do seu chunk (maior contexto acústico), eliminando duplicatas na fronteira sem perder palavras.
* `transcribe_audio_batched(...) -> AsrTranscriptionResult`: inspeciona `inspect.signature(pipeline.transcribe).parameters` antes de usar `BatchedInferencePipeline` (fallback para `model.transcribe` se indisponível), filtra `compression_ratio > 2.4` e taxa `> 8.5 wps` (`>= 5` tokens), faz fallback explícito CUDA -> CPU `int8`.
* Preservar `detect_cuda_available()`, `unload_asr_models()`, `build_hotwords()`, `sample_audio_for_glossary()`, `extract_post_transcript_glossary_candidates()`.


* `aligner.py`:
* `ALIGNER_BACKEND = "mms_fa"`, `ALIGNER_CACHE_VERSION = "6.0"`, `ALIGN_WINDOW_MAX_SEC = 60.0`, `MIN_ALIGN_CONFIDENCE = 0.25`, `MAX_ALIGN_DRIFT_SEC = 1.5`.
* `align_words_global(words, audio_16k, *, work_dir=None, language="pt", device="auto", bundle_loader=None) -> tuple[list[WordNode], str | None]`:
* Processa janelas `<= 60 s` com pad `0.25 s`; libera explicitamente tensores e chama `torch.cuda.empty_cache()` ao final de cada janela quando em CUDA.
* Fallback individual para `align_source="whisper_fallback"` se `normalize_word_for_mms == ""`, `align_score < 0.25` ou `abs(aligned_mid - whisper_mid) > 1.5 s`, mantendo monotonicidade estrita.
* Salva cache `mms_aligned_words.json` e, quando exigido pelos consumidores auditados na Fase 1, grava `aligned_words.json` no formato retrocompatível.





**Passos (ordem estrita):**

1. Ler `vf_decup/src/vf_decup/asr.py` e `vf_decup/src/vf_decup/aligner.py`.
2. Criar `vf_decup/src/vf_decup/phonetics.py`.
3. Reescrever `vf_decup/src/vf_decup/asr.py` com `build_macro_chunks` (breath split + overlap `0.50 s`), `deduplicate_overlap_words` e `transcribe_audio_batched`.
4. Reescrever `vf_decup/src/vf_decup/aligner.py` com `MMS_FA` por janela `<= 60 s`, limpeza de VRAM por janela, fallback por confiança/drift e cache.
5. Criar `vf_decup/tests/test_asr_aligner.py` cobrindo todos os cenários de `phonetics`, fala contínua de `45 s` com e sem pausa de respiração, deduplicação exata na zona de overlap, filtro de alucinação, fallback CUDA->CPU, janelas `> 60 s` no MMS, fallback por confiança/drift e cache.

**Edge Cases e Erros Previstos:**

* Vídeo sem fala -> `transcribe_audio_batched` retorna `words=[]` e `align_words_global` retorna `([], None)`.
* Palavra exatamente na fronteira de um macro-chunk sem respiração -> transcrita por ambos os chunks no overlap `0.50 s` e deduplicada para 1 única ocorrência intacta.
* OOM CUDA em uma janela do MMS -> libera cache CUDA e refaz a janela em CPU antes de falhar.
* `torchaudio` ou `MMS_FA` ausente -> `aligner_status()["ok"] == False` (`reason="optional_extra_align_not_installed"`).

**Validação (PASS/FAIL):**

* **Comando:** `cd vf_decup && uv run ruff check src/vf_decup/phonetics.py src/vf_decup/asr.py src/vf_decup/aligner.py tests/test_asr_aligner.py && uv run pytest tests/test_models.py tests/test_media_acoustic.py tests/test_asr_aligner.py`
* **PASS:** exit code `0`, zero erros de lint e 100% dos testes passando.

---

## Fase 4: Grafo de Palavras, Planejador Unificado (`WordNode | NonSpeechUnit`), Quantização `round` e Relatórios `vf_core` [P1]

### TL;DR

Cria `graph.py` e `reports.py` e reescreve `planner.py` operando sobre sequência unificada de palavras + clipes `non_speech_audio`, com motor de espaçamento em 3 parâmetros, `discard_word_ids`, quantização inteligente por frame mais próximo (`round` com guarda de fonema) e marcação seletiva `force_fade_in`/`force_fade_out`. Validação via `uv run pytest tests/test_graph_planner.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `vf_decup/src/vf_decup/planner_reports.py`, `vf_decup/src/vf_decup/planner.py` | Conferir contratos exatos de `EditedTranscript`, `source_transcript`, `edited_audio_envelope` e `build_cut_plan` |
| CRIAR | `vf_decup/src/vf_decup/graph.py` | Construtor de `WordGraph`, agrupamento em `AtomicClip` e detecção determinística Camada 1 sobre palavras |
| CRIAR | `vf_decup/src/vf_decup/reports.py` | Geração atômica de `cut_plan.json`, relatórios Markdown/CSV e artefatos `vf_core` |
| EDITAR | `vf_decup/src/vf_decup/planner.py` | Reescrever planejador Word-Atomic unificado (`WordNode | NonSpeechUnit`), `discard_word_ids`, quantização `round` com guarda de fonema, fades seletivos e gates |
| CRIAR | `vf_decup/tests/test_graph_planner.py` | Testes de espaçamento, preservação de `non_speech_audio`, `discard_word_ids`, quantização `round` vs `floor/ceil`, `force_fade`, enumerações e artefatos `vf_core` |
| NÃO TOCAR | `vf_decup/src/vf_decup/clips.py`, `vf_decup/src/vf_decup/planner_reports.py`, `vf_decup/src/vf_decup/mcp_server.py`, `vf_decup/src/vf_decup/cli.py` | Removidos/migrados na Fase 6 para manter integridade entre fases |

**Contratos e Invariantes:**

* `graph.py`:
* `build_word_graph(aligned_words, non_speech_spans, rms_db_10ms, hf_rms_db_10ms, *, vad_probs_10ms=None, media_samples, hotwords=None, av_start_offset_sec=0.0) -> WordGraph`:
* Aplica `av_start_offset_sec` (clamp `[-0.5, +0.5] s`) e `expand_word_acoustic_bounds(..., vad_probs_10ms=vad_probs_10ms)`.
* Marca `is_sentence_end` em pontuação terminal `.!?` (inclusive antes de aspas/parênteses).
* Agrupa em `AtomicClip`s quebrando em fim de frase, pausa acústica `>= 350 ms` ou `25` palavras; intercala `non_speech_spans` como `AtomicClip(kind="non_speech_audio", flags=["NON_SPEECH_AUDIO"])`.
* **Camada 1 determinística:** `HALLUCINATION`, `FILLER`, `INTERNAL_STUTTER` (protegendo ênfases e negações), `RETAKE_CANDIDATE` / `INTERNAL_RESTART` / `ABORTED` em janela deslizante de `80` palavras / `60 s` (preservando números/ordinais e protegendo enumerações `"não tem X, não tem Y"`).




* `planner.py`:
* `PlannerError(RuntimeError)`.
* `build_cut_plan(work_dir: Path, *, aggressiveness="tight", cut_mode="hard", cut_offset_ms=120, handle_check=True, word_gap_ms=None, sentence_gap_ms=None, min_cut_silence_ms=None, edge_guard_ms=None, max_pause_ms=None, min_silence_ms=None, pad_before_ms=None, pad_after_ms=None, auto_drop_hallucinations=True, auto_drop_retakes=False, discard_ranges=None, discard_clip_ids=None, discard_word_ids=None, add_discard_word_ids=(), remove_discard_word_ids=(), confirm_keep_clip_ids=None, update_mode="replace", add_discard_clip_ids=(), remove_discard_clip_ids=(), add_confirm_keep_clip_ids=(), confirm_drop_clip_ids=None, add_confirm_drop_clip_ids=(), confirm_verify_clip_ids=None, add_confirm_verify_clip_ids=(), trim_clips=None, add_trim_clips=(), remove_trim_clip_ids=(), inspect_long_gaps=True, dry_run=False, verify_audio=False, full_verify=False, verify_model_factory=None, auto_apply_safe_actions=False, force_verify=False) -> CutPlan`.
* **Sequência unificada `KeptUnit`:** ordena por `start_sample` todos os `WordNode`s + blocos `_NonSpeechUnit` (derivados dos `AtomicClip` com `kind="non_speech_audio"`). Descartes via `discard_clip_ids`, `discard_word_ids`, `trim_clips`, `discard_ranges`, `auto_drop_hallucinations` e `auto_drop_retakes` (similaridade `>= 0.94`, `>= 5` tokens) marcam `dropped=True` na respectiva unidade — garantindo que `non_speech_audio` seja preservado a menos que explicitamente descartado.
* **Motor de Espaçamento Word-Atomic:**
* Para pares consecutivos mantidos `(prev, curr)`:
* Se `not has_dropped_between` e `raw_gap < ms_to_samples(spacing.min_cut_silence_ms)` -> permanece contínuo no mesmo span.
* Caso contrário -> quebra em novo span alocando `target_gap = sentence_gap_ms if (prev.is_sentence_end or prev.is_non_speech or curr.is_non_speech) else word_gap_ms`, respeitando `edge_guard_ms` e nunca invadindo unidades descartadas.
* **Coarticulação:** se `has_dropped_between` e distância para unidade descartada `< 30 ms` -> aplica `snap_coarticulation_cut(..., window_ms=25)` e marca a borda como corte forçado.




* **Quantização inteligente por frame (`round` com guarda de fonema):**
* `cand_in = sample_to_frame(exact_in, fps_num, fps_den)`: se `frame_to_sample(cand_in) > first_unit_acoustic_start`, usar `_floor_frame(exact_in)`; caso contrário manter `cand_in`.
* `cand_out = sample_to_frame(exact_out, fps_num, fps_den)`: se `frame_to_sample(cand_out) < last_unit_acoustic_end`, usar `_ceil_frame(exact_out)`; caso contrário manter `cand_out`.
* Garantir `src_out > src_in` e `src_out <= media.total_frames`.


* **Fades seletivos (fix de clique em coarticulação):**
* `force_fade_in = True` se a borda esquerda for corte forçado/coarticulação OU `rms_at(src_in) > noise_floor_db + 12.0`.
* `force_fade_out = True` se a borda direita for corte forçado/coarticulação OU `rms_at(src_out) > noise_floor_db + 12.0`.
* Em vales limpos de silêncio, `force_fade_in = False` e `force_fade_out = False`.


* Gates editoriais: `residual_repetitions` (com `suggested_action`), `destructive_drop_warnings` (`>= 3` palavras únicas ausentes em 90 s sem `confirm_drop_clip_ids`), `broken_continuity_warnings`, `risky_cuts` e `auto_apply_safe_actions` (até 3 passadas com rollback).


* `reports.py`:
* `build_edited_transcript`, `build_source_transcript`, `build_edited_audio_envelope` 100% aderentes aos schemas `vf_core` e `write_plan_reports` atômico.



**Passos (ordem estrita):**

1. Ler `vf_decup/src/vf_decup/planner_reports.py` e `vf_decup/src/vf_decup/planner.py`.
2. Criar `vf_decup/src/vf_decup/graph.py`.
3. Criar `vf_decup/src/vf_decup/reports.py`.
4. Reescrever `vf_decup/src/vf_decup/planner.py` com sequência unificada `WordNode | NonSpeechUnit`, `discard_word_ids`, quantização `round` com guarda de fonema e `force_fade_in`/`force_fade_out`.
5. Criar `vf_decup/tests/test_graph_planner.py` validando: preservação de `non_speech_audio` (e descarte quando listado em `discard_clip_ids`), espaçamento `word_gap_ms`/`sentence_gap_ms`/`min_cut_silence_ms`, remoção direta por `discard_word_ids` e `excise_ranges`, quantização `round` não invadindo fonema (fallback para `floor`/`ceil` quando necessário), `force_fade_in/out=True` apenas em coarticulação/borda alta, proteção de enumerações, `update_mode="merge"` e schemas `vf_core`.

**Edge Cases e Erros Previstos:**

* 0 unidades mantidas após descartes -> `PlannerError("no kept units after discards")`.
* `discard_word_ids` contendo todos os `word_id` de um clipe -> equivalente a descartar o clipe sem criar span vazio.
* `trim_clips` com palavra divergente, índice fora de faixa ou excisões sobrepostas -> `PlannerError` com código exato (`trim_word_mismatch`, `trim_index_out_of_range`, `trim_bounds_conflict`, `overlapping_excisions`).
* Dois spans adjacentes após quantização `round` com `prev.src_out >= next.src_in` -> fundir em 1 único span contínuo sem overlap.

**Validação (PASS/FAIL):**

* **Comando:** `cd vf_decup && uv run ruff check src/vf_decup/graph.py src/vf_decup/reports.py src/vf_decup/planner.py tests/test_graph_planner.py && uv run pytest tests/test_models.py tests/test_media_acoustic.py tests/test_asr_aligner.py tests/test_graph_planner.py`
* **PASS:** exit code `0`, zero erros de lint e 100% dos testes passando.

---

## Fase 5: Micro-Verify Cirúrgico e Exportador Kdenlive com Fades Seletivos [P1]

### TL;DR

Reescreve `verify.py` para auditoria acústica total (< 0,2 s) + ASR cirúrgico apenas em emendas de risco (`full_verify=True` opt-in), conecta o verify ao `planner.py` e corrige `nle.py` para emitir `fade_in_frames = 1`/`fade_out_frames = 1` exclusivamente nas bordas marcadas com `force_fade_in`/`force_fade_out` (XML MLT 100% limpo, sem keyframes de volume quebrados). Validação via `uv run pytest tests/test_verify_nle.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `vf_decup/src/vf_decup/verify.py`, `vf_decup/src/vf_decup/nle.py` | Conferir formato de `verify_report.json`/`verify_script.md` e geração de `KdenliveProjectSpec`/`BaseTimeline` |
| EDITAR | `vf_decup/src/vf_decup/verify.py` | Reescrever para auditoria acústica total + ASR batched cirúrgico em janelas de 3 s (com `full_verify=True` opt-in) |
| EDITAR | `vf_decup/src/vf_decup/nle.py` | Aplicar fade seletivo de `1` frame em `A1` somente quando `segment.force_fade_in`/`force_fade_out` forem `True` (evitando estalos sem gerar buracos em vales limpos) |
| EDITAR | `vf_decup/src/vf_decup/planner.py` | Conectar `verify.run_read_only_verify` quando `verify_audio=True` com cache por `plan_signature` |
| CRIAR | `vf_decup/tests/test_verify_nle.py` | Testes de dead silence, ASR cirúrgico vs `full_verify`, cache, `.kdenlive` com fades seletivos e `BaseTimeline` |
| NÃO TOCAR | `vf_decup/src/vf_decup/mcp_server.py`, `vf_decup/src/vf_decup/cli.py`, `vf-core/` | Integrados na Fase 6 / biblioteca compartilhada |

**Contratos e Invariantes:**

* `verify.py`:
* `compute_plan_signature(plan: CutPlan) -> str`: SHA-256 determinístico dos `segments` (`source_in_frame`, `source_out_frame`, `audio_source_in_sample`, `audio_source_out_sample`, `fade_in_samples`, `fade_out_samples`, `force_fade_in`, `force_fade_out`) e `version`.
* `render_edited_audio_16k(plan: CutPlan, audio_16k: np.ndarray) -> tuple[np.ndarray, list[dict[str, object]]]`: concatena segmentos de áudio aplicando fades reais e retorna lista de emendas.
* `detect_dead_silences(edited_audio_16k, *, noise_floor_db, hf_floor_db, max_allowed_silence_ms) -> list[dict[str, object]]`: varre 100% da timeline em bins de 10 ms e sinaliza silêncio contínuo `>= max(plan.spacing.sentence_gap_ms + 350, 750) ms`.
* `run_read_only_verify(plan, graph, audio_16k, work_dir, *, language="pt", model_size="large-v3", hotwords=None, force_verify=False, full_verify=False, model_factory=None) -> VerifySummary`:
* Reusa `verify_report.json` se `plan_signature` coincidir e `not force_verify`.
* Em `full_verify=False`: seleciona apenas janelas de `3.0 s` (`±1.5 s`) ao redor de emendas com `force_fade_in/out`, `risky_cuts`, `trim`/`discard_word_ids` ou descarte de `RETAKE_CANDIDATE`, mesclando janelas sobrepostas (`0` chamadas Whisper se `0` janelas).
* Em `full_verify=True`: transcreve toda a timeline editada em chunks batched de `25 s`.
* Sempre chama `unload_asr_models()` no `finally` e grava atomicamente `verify_report.json` e `verify_script.md`.




* `nle.py`:
* Preserva exatamente `build_kdenlive_spec`, `build_base_timeline`, `write_kdenlive`, `validate_nle_file`.
* Em `_kdenlive_audio_clips(plan)`:
* `fade_in_frames = max(1, _samples_to_frames(segment.fade_in_samples, plan)) if segment.force_fade_in else 0`
* `fade_out_frames = max(1, _samples_to_frames(segment.fade_out_samples, plan)) if segment.force_fade_out else 0`
* Clamp seguro quando `duration <= fade_in_frames + fade_out_frames`: reduz proporcionalmente para manter `fade_in_frames + fade_out_frames <= max(0, duration - 1)`.
* Nenhum filtro MLT extra ou keyframe manual de volume injetado no XML.





**Passos (ordem estrita):**

1. Ler `vf_decup/src/vf_decup/verify.py` e `vf_decup/src/vf_decup/nle.py`.
2. Reescrever `vf_decup/src/vf_decup/verify.py`.
3. Atualizar `vf_decup/src/vf_decup/nle.py` aplicando a regra determinística de `fade_in_frames`/`fade_out_frames` baseada em `force_fade_in`/`force_fade_out`.
4. Conectar `verify.run_read_only_verify` no `planner.py` (com cache por `plan_signature`).
5. Criar `vf_decup/tests/test_verify_nle.py` cobrindo: detecção de `dead_silences`, `0` chamadas ASR sem emendas de risco, ASR restrito às janelas mescladas, `full_verify=True`, cache hit/miss, `.kdenlive` com `fade_in_frames=1` em borda `force_fade_in=True` e `0` em vale limpo, clamp em clipe de 2 frames, J/L-cut e `BaseTimeline`.

**Edge Cases e Erros Previstos:**

* `verify_audio=True` sem `analysis_16k.wav` -> `PlannerError("analysis_16k.wav required for verify_audio=True")`.
* Clipe de áudio com `duration == 1` frame e `force_fade_in=True` -> clamp para `fade_in_frames = 0`, `fade_out_frames = 0` sem gerar XML inválido.
* Emendas de risco distantes `< 3.0 s` -> mescladas em 1 janela sem duplicar transcrição.
* `validate_nle_file` com XML corrompido ou contagem de clipes divergente -> `NleError`.

**Validação (PASS/FAIL):**

* **Comando:** `cd vf_decup && uv run ruff check src/vf_decup/verify.py src/vf_decup/nle.py src/vf_decup/planner.py tests/test_verify_nle.py && uv run pytest tests/test_models.py tests/test_media_acoustic.py tests/test_asr_aligner.py tests/test_graph_planner.py tests/test_verify_nle.py`
* **PASS:** exit code `0`, zero erros de lint e 100% dos testes passando.

---

## Fase 6: Integração MCP/CLI, Leitura Compacta, Limpeza de Legado e Testes E2E [P1]

### TL;DR

Conecta as 7 tools MCP e 7 comandos CLI ao motor Word-Atomic v6.0.0, expõe os parâmetros simples de espaçamento + `discard_word_ids` + `compact=True` em `cut_transcript`, remove os 6 módulos legados obsoletos e valida ponta a ponta todos os protocolos de saída `vf_core`/Kdenlive. Validação via `uv run pytest tests/test_e2e_mcp_cli.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `vf_decup/src/vf_decup/mcp_server.py`, `vf_decup/src/vf_decup/cli.py` | Preservar 100% das assinaturas MCP/CLI, códigos de erro, cache compartilhado e bridge `vf_core` |
| EDITAR | `vf_decup/src/vf_decup/mcp_server.py` | Integrar pipeline v6.0.0; adicionar `word_gap_ms`, `sentence_gap_ms`, `min_cut_silence_ms`, `edge_guard_ms`, `discard_word_ids`, `add_discard_word_ids`, `remove_discard_word_ids`, `full_verify` em `cut_plan`; adicionar `compact: bool = False` em `cut_transcript`; expor `word_id` em `include_words`/`cut_locate_phrase`; emitir `vfr_warning` |
| EDITAR | `vf_decup/src/vf_decup/cli.py` | Adicionar `--word-gap-ms`, `--sentence-gap-ms`, `--min-cut-silence-ms`, `--edge-guard-ms`, `--discard-word-id`, `--add-discard-word-id`, `--remove-discard-word-id`, `--full-verify` em `plan` e `--compact` em `transcript` |
| REMOVER | `vf_decup/src/vf_decup/clips.py` | Substituído por `graph.py` |
| REMOVER | `vf_decup/src/vf_decup/planner_build.py` | Substituído por `planner.py` |
| REMOVER | `vf_decup/src/vf_decup/planner_gates.py` | Substituído por `graph.py` + `planner.py` |
| REMOVER | `vf_decup/src/vf_decup/planner_reports.py` | Substituído por `reports.py` |
| REMOVER | `vf_decup/src/vf_decup/planner_trims.py` | Substituído por `planner.py` |
| REMOVER | `vf_decup/src/vf_decup/benchmark.py` | Substituído pelo golden smoke na Fase 7 |
| CRIAR | `vf_decup/tests/test_e2e_mcp_cli.py` | Testes E2E completos das 7 tools MCP, 7 comandos CLI, validadores `vf_core`/Kdenlive e códigos de erro |
| NÃO TOCAR | `vf-core/` | Biblioteca compartilhada fora do escopo |

**Contratos e Invariantes:**

* **7 tools MCP preservadas:** `cut_analyze`, `cut_transcript`, `cut_plan`, `cut_export`, `cut_locate_phrase`, `cut_reuse_or_status`, `cut_health`.
* **7 subcomandos CLI preservados:** `analyze`, `transcript`, `plan`, `export`, `locate-phrase`, `reuse-or-status`, `health`.
* **Pipeline `cut_analyze` v6.0.0 (GPU sequencial, sem modelos simultâneos em VRAM):**
1. `ensure_analysis_assets` (1 FFmpeg + K-weighted LUFS + RMS + HF-RMS + VFR).
2. `transcribe_audio_batched` (Silero VAD + macro-chunks seguros + Whisper batched).
3. `unload_asr_models()` obrigatório antes do alinhamento.
4. `align_words_global` (MMS-300M em janelas `<= 60 s`) + `unload_aligner_models()`.
5. `build_word_graph` (anti-respiração + fricativas + Camada 1).
6. Grava atomicamente `word_graph.json`, `transcript.json`, `clips.json`, `analysis.json`, `manifest.json` e espelha no cache compartilhado (`_SHARED_CUT_FILES` incluindo `word_graph.json` e `hf_rms_10ms.npy`).
7. Se `media.is_vfr` for `True`, incluir `vfr_warning` explícito no payload.


* **`cut_transcript(..., compact: bool = False)`:**
* `compact=True`: retorna todos os clipes (até `2000`) em formato enxuto (`id`, `t0`, `t1`, `text`, `flags`, `rg`, e `numbered_words` apenas em clipes com flags) em 1 chamada, marcando `read_state.json` como 100% lido.
* `compact=False`: paginação retrocompatível (`offset`/`limit`/`overlap`); com `include_words=True`, cada palavra inclui `word_id` além de `index`, `word`, `start_sec`, `end_sec`.


* **Saídas invioláveis de `cut_export` (protocolo de integração com demais MCPs):**
* `.kdenlive` em `canonical_final_kdenlive_path(output, stem)` + cópia em `_intermediarios/stages/{stem}_cut.kdenlive` + `preview`/`final` via `vf_core.melt` quando solicitados.
* `_dados/state/{stem}_job_state.json` (`JobState`, `layout_version=2`, `completed_stages=["cut"]`, `cut_aligned_words_path` preservado).
* `_dados/state/{stem}_base_timeline.json` (`BaseTimeline`).
* `_dados/state/{stem}_edited_transcript.json` (`EditedTranscript`).
* `_dados/state/{stem}_source_transcript.json`.
* `_dados/state/{stem}_audio_envelope.json`.
* `_relatorios/{stem}_edited_script.txt`.
* `_publish_shared_base` e `record_stage_metric`.



**Passos (ordem estrita):**

1. Ler `vf_decup/src/vf_decup/mcp_server.py` e `vf_decup/src/vf_decup/cli.py`.
2. Atualizar `vf_decup/src/vf_decup/mcp_server.py` conectando as 7 tools ao motor v6.0.0, incluindo `word_gap_ms`/`sentence_gap_ms`/`min_cut_silence_ms`/`edge_guard_ms`/`discard_word_ids`/`full_verify`/`compact`/`vfr_warning` e garantindo `merge_mode` exigir `add_discard_word_ids` quando `update_mode="merge"`.
3. Atualizar `vf_decup/src/vf_decup/cli.py` com as novas flags opcionais.
4. Remover os 6 módulos legados (`clips.py`, `planner_build.py`, `planner_gates.py`, `planner_reports.py`, `planner_trims.py`, `benchmark.py`) e verificar zero imports órfãos em `vf_decup/src/` e `vf_decup/tests/`.
5. Criar `vf_decup/tests/test_e2e_mcp_cli.py` cobrindo: fluxo completo MCP + CLI, validação com `vf_core` (`JobState`, `BaseTimeline`, `EditedTranscript`, `validate_kdenlive_file`), preservação de `non_speech_audio`, remoção por `discard_word_ids`, `compact=True`, áudio-only (`hide_v1=True`), `sample_only=True`, `vfr_warning` e erros fail-closed.

**Edge Cases e Erros Previstos:**

* `cut_analyze` sem extra `align` -> `ok=False`, `error_code="aligner_unavailable"`, sem gravar `manifest.json` parcial.
* `cut_export` com `require_verify=True` sem verify válido -> `error_code="verify_not_run"`.
* `cut_plan` com `update_mode="merge"` passando `discard_clip_ids`, `discard_word_ids` ou `trim_clips` (sem `add_*`) -> `error_code="merge_mode_requires_add_params"`.
* Exports concorrentes no mesmo `work_dir` -> serializados por `_work_dir_lock`.

**Validação (PASS/FAIL):**

* **Comando:** `cd vf_decup && uv run ruff check src tests && uv run pytest -q && uv run vf_decup --version && uv run vf_decup-mcp --check`
* **PASS:** exit code `0`, versão `6.0.0`, zero erros de lint, 100% dos testes passando e zero imports órfãos.

---

## Fase 7: Golden Smoke em Mídia Real, Documentação, Repomix e Release `6.0.0` [P2]

### TL;DR

Implementa e executa o golden smoke em mídia real (`@pytest.mark.real_media`) validando GPU/VRAM (`< 10.5 GiB`), ASR+MMS reais, `dead_silences == 0`, `.kdenlive` e `melt`, atualiza `README.md`/`AGENTS.md`, gera o `repomix` atualizado e conclui o fluxo de release `6.0.0`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `vf_decup/README.md`, `vf_decup/AGENTS.md` | Atualizar documentação para v6.0.0 |
| LER | Raiz do repositório (`repomix.config.*`, `Makefile`, scripts de release, `.github/workflows/`, tags git) | Confirmar comandos exatos de `repomix` e release sem inventar flags |
| CRIAR | `vf_decup/tests/test_real_media_golden.py` | Golden smoke opt-in em mídia real (`@pytest.mark.real_media`) validando pipeline completo em GPU/CPU, VRAM e `melt` |
| EDITAR | `vf_decup/README.md`, `vf_decup/AGENTS.md` | Documentar Word-Atomic v6.0.0, parâmetros simples de espaçamento, `discard_word_ids`, `compact=True`, `torchaudio` CUDA e `pytest -m real_media` |
| NÃO TOCAR | `vf-core/` | Biblioteca compartilhada fora do escopo |

**Contratos e Invariantes:**

* `test_real_media_golden.py`:
* Decorado com `@pytest.mark.real_media` (excluído da suíte rápida padrão por `addopts` ou seleção explícita `-m real_media`).
* Resolução de mídia de teste: usa `VF_DECUP_GOLDEN_VIDEO` se definido e existente; senão gera MP4 sintético de fala via FFmpeg `flite` com pausas conhecidas de `0.8 s` e `1.5 s` (ou usa vídeo em `TesteRapido/` se presente).
* Asserções obrigatórias:
* `cut_health()` -> `ok == True`, `aligner.forward_ok == True`, `vad_ok == True`.
* `cut_analyze()` -> `ok == True`, `torch.cuda.max_memory_allocated() < 10.5 * 1024**3` quando CUDA ativo.
* `cut_transcript(compact=True)` -> `ok == True` e `read_progress.complete == True`.
* `cut_plan(word_gap_ms=40, sentence_gap_ms=110, min_cut_silence_ms=180, verify_audio=True)` -> `ok == True`, `verify_passed == True`, `dead_silences_count == 0`.
* `cut_export(targets=["kdenlive"])` -> `ok == True`, `.kdenlive` válido em `validate_kdenlive_file`, todos os arquivos `vf_core` em `_dados/state/` validam sem erro; se `vf_core.melt.find_melt()` existir, renderiza `preview` e valida duração/frames/áudio.





**Passos (ordem estrita):**

1. Ler `vf_decup/README.md` e `vf_decup/AGENTS.md`.
2. Criar `vf_decup/tests/test_real_media_golden.py`.
3. Atualizar `vf_decup/README.md` e `vf_decup/AGENTS.md` para a v6.0.0.
4. Executar lint + suíte rápida (`cd vf_decup && uv run ruff check src tests && uv run pytest -m "not real_media" -q`) e o golden smoke real (`cd vf_decup && uv run pytest -m real_media -s`).
5. Inspecionar a raiz do repositório (`repomix.config.*`, `Makefile`, scripts `.bat`/`.sh`/`.py`, `.github/workflows/` e `git tag --sort=-creatordate | head -n 10`) para identificar os comandos exatos de `repomix` e do fluxo de release configurados no projeto.
6. Executar o `repomix` conforme a configuração encontrada para gerar/atualizar o empacotamento da versão `6.0.0`.
7. Executar o fluxo de release configurado no repositório para a versão `6.0.0` (build, changelog/artefatos, commit, tag e publicação conforme definido no projeto; não inventar flags nem pular etapas).

**Edge Cases e Erros Previstos:**

* `pytest -m real_media` sem `VF_DECUP_GOLDEN_VIDEO`, sem `TesteRapido/` e sem filtro `flite` no FFmpeg -> falha explícita instruindo definir `VF_DECUP_GOLDEN_VIDEO=<caminho.mp4>`.
* Pico de VRAM `>= 10.5 GiB` -> falha o golden smoke imediatamente para impedir regressão de OOM em GPUs de 12 GB.
* Script/workflow de `repomix` ou release ausente ou falhando -> acionar Circuit Breaker reportando arquivo, causa e output bruto.

**Validação (PASS/FAIL):**

* **Comando:** `cd vf_decup && uv run ruff check src tests && uv run pytest -m "not real_media" -q && uv run pytest -m real_media -q && uv run vf_decup --version && uv run vf_decup-mcp --check` + verificação do artefato `repomix` gerado em disco (existente e não vazio) + confirmação de conclusão sem erros do fluxo de release `v6.0.0` do repositório.
* **PASS:** exit code `0` em todos os comandos, versão `6.0.0`, 100% dos testes (unitários, E2E e `real_media`) passando, artefato `repomix` atualizado em disco e release `v6.0.0` concluída.
