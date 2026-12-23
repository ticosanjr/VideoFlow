# vf_decup 0.5.0

Motor standalone de decupagem **Word-Atomic** para vídeos falados. O áudio é
extraído uma única vez em 16 kHz e normalizado em memória por loudness
K-weighted (ITU-R BS.1770-4, alvo `-16 LUFS`); o Whisper batched transcreve
macro-chunks do VAD Silero com overlap seguro; o alinhador global **MMS-300M**
(`torchaudio.pipelines.MMS_FA`) alinha 100% das palavras; o planejador aplica
espaçamento por palavra/frase, descarte/trims por palavra e gates editoriais; a
verificação cirúrgica audita a timeline editada e o exportador gera Kdenlive
(default) e, opt-in, MP4 `preview`/`final` via melt.

## Instalação no monorepo VideoFlow Studio

A instalação oficial é sempre pelos scripts unificados da raiz do monorepo:

```bat
instalar_videoflow.bat
preparar_pasta_videoflow.bat "C:\Edicao\Meu Video"
videoflow.bat doctor
```

O instalador unificado valida `uv`, FFmpeg/ffprobe e as dependências do
workspace; o preparador registra os MCPs no `opencode.json` local da pasta
preparada (nunca no global), preserva configurações existentes e instala o
comando OpenCode **`/testarVFDecup`**.

Entrypoints instalados pelo pacote: `vf_decup`/`vf_decup-mcp` (canônicos) e
`vf-decup`/`vf-decup-mcp` (aliases equivalentes). `vf-cut`/`vf-cut-mcp`
pertencem ao pacote separado `vf-cut` e não são aliases do `vf_decup`.

Requisitos: Windows 11 x64 ou Linux, Python >= 3.11, `uv`, FFmpeg/ffprobe no
PATH e internet na primeira execução. O modelo Whisper `large-v3` e o pacote
MMS-300M são baixados na primeira execução do alinhamento.

No Windows, o fluxo unificado encerra `vf_decup-mcp.exe`, define
`PYTHONUTF8=1` e `PYTHONIOENCODING=utf-8` e preserva outras configurações do
`opencode.json` via `setup_local.py`.

## Arquitetura Word-Atomic 0.5.0

1. **Mídia single-pass** (`media.py`): uma única extração FFmpeg 16 kHz PCM16,
   medição/normalização linear em memória por loudness K-weighted ITU-R
   BS.1770-4 (alvo `-16 LUFS`, ganho constante limitado a `[-12, +20] dB`,
   soft-clip `tanh` acima de `0.85`), envelopes `rms_10ms.npy` e
   `hf_rms_10ms.npy`, cache validado por `NORM_VERSION`
   (`v6_mem_kweighted_16lufs`).
2. **Acústica vetorizada** (`acoustic.py`): RMS e fricativas `2,5–7,5 kHz` em
   passada única, pisos de ruído, vale acústico, `expand_word_acoustic_bounds`
   (protege `/s, z, f, ʃ/` sem invadir vizinhos) e
   `snap_coarticulation_cut`.
3. **ASR batched** (`asr.py`): Silero VAD 10 ms, macro-chunks de até 28 s
   quebrando em silêncios >= 1,2 s ou pausas de respiração >= 120 ms; trecho
   contínuo sem respiro usa overlap seguro de `0,50 s` com deduplicação de
   palavras por contexto; `BatchedInferencePipeline` em GPU, fallback explícito
   CUDA → CPU `int8`, filtro de alucinação por compressão (> 2,4) e taxa
   impossível (> 8,5 wps com >= 5 tokens).
4. **Alinhador global MMS-300M** (`aligner.py`): janelas de até 60 s, tokens
   ASCII compatíveis com `MMS_FA`, normalização de números PT/EN/IT, Viterbi
   forçado, fallback `whisper_fallback` por baixa confiança/token vazio/desvio
   > 1,5 s, monotonicidade estrita e cache atômico `aligned_words.json`.
5. **Grafo de palavras** (`graph.py`): `WordGraph` com `WordNode` (limites
   fonéticos/acústicos em 48 kHz), clips de leitura (frase, pausa >= 350 ms,
   máximo 25 palavras), intercalação de `non_speech_audio` e Camada 1
   determinística: `HALLUCINATION`, `FILLER`, `INTERNAL_STUTTER`,
   `RETAKE_CANDIDATE`, `INTERNAL_RESTART`, `ABORTED` e `retake_group`, com
   proteção de enumerações retóricas, prova estrita de retake de abertura
   (`opening_retake_is_proven`) e proteção de conteúdo/glossário
   (`should_protect_content_node`).
6. **Planejador Word-Atomic** (`planner.py`): espaçamento simples por
   `word_gap_ms`, `sentence_gap_ms`, `min_cut_silence_ms`, `edge_guard_ms` e
   `crossfade_ms` (presets `tight`/`balanced`/`relaxed` + overrides legados);
   descarte por palavra (`discard_word_ids`, `add_discard_word_ids`,
   `remove_discard_word_ids`), remoção/aparamento por palavra
   (`trim_clips`/`excise_ranges`), quantização por frame mais próximo com
   guarda de fonema, fades seletivos (`force_fade_in`/`force_fade_out`),
   micro-slip sub-frame com lip-sync e continuidade exata, `RemovedSegment`,
   `LongSilentGap` >= 30 s, gates de repetição/destreza/continuidade,
   proteção da abertura e de conteúdo/glossário, `_coalesce_short_internal_gaps`
   (limiares `0.22 s`/`0.32 s`/`0.42 s`, teto `0.45 s`) e
   `auto_apply_safe_actions` (até 3 passadas com rollback). `PLAN_VERSION` é
   `"0.5"` e `SUPPORTED_PLAN_VERSIONS` aceita `{"0.5", "6.0"}` — planos
   legados `6.0` são aceitos em `update_mode="merge"` e regravados como
   `0.5`.
7. **Relatórios `vf_core`** (`reports.py`): `EditedTranscript` editado e de
   origem, `AudioEnvelope`, `cut_plan.json`, `cut_audit.md`,
   `review_script.md`, `cut_plan.csv`, `dropped_clips_diff.md` e
   `edited_transcript.json`.
8. **Micro-verify cirúrgico** (`verify.py`): auditoria acústica determinística
   em 100% da timeline editada, detecção de silêncios mortos em duas bandas com
   limiar adaptativo (`adaptive_dead_silence_threshold_db`), ASR apenas em
   janelas de 3 s ao redor de emendas de risco (fades forçados, trims, descarte
   de palavras, retakes ou `risky_cuts`; ou timeline completa com
   `full_verify=True`), cache por `plan_signature`, auto-convergência de
   pendências seguras (`auto_dead_silence_trim`/`auto_consecutive_word_trim`),
   gravação de `verify_report.json` + `verify_script.md`, patches de revisão
   imutáveis em `review_patches/` e descarregamento de VRAM.
9. **Exportação** (`nle.py` + `vf_core.melt`): Kdenlive (default) e
   `preview`/`final` MP4 opt-in renderizando o `.kdenlive` via melt
   (`melt_missing` sem melt); validação de frames/duração, lock por
   `work_dir`, `_dados/state/*`, `_relatorios/*` e publicação no cache
   compartilhado `_vf_cache/`.

## Protocolo v2 (`decup_*`) e compatibilidade `vf_studio`

O `vf_decup 0.5.0` adiciona o protocolo v2 para integração direta no
`vf_studio`, preservando 100% das 7 tools `cut_*`, dos 7 subcomandos CLI e
dos artefatos `vf_core`/Kdenlive:

| Tool | Função |
| --- | --- |
| `decup_run` | Fluxo 1-shot `analyze → plano → verify → export`; se houver pendência retorna `ok=true`, `status="needs_review"`, `stage_stopped="plan"`, `review` e `export=null`; erro de análise retorna `ok=false` com `error_code`. |
| `decup_review` | Leitura completa em uma chamada: clipes com `w0`/`w1`, flags, `editorial_candidates`, `editorial_counts`, palavras opcionais (`include_clean_words=True`) e `read_progress.complete=true` (marca `read_state.json` como 100% lido). |
| `decup_apply` | Aplica `drop_word_ids`/`keep_word_ids`, `drop_clip_ids`/`keep_clip_ids`, `confirm_*`, `trim_clips`, `discard_ranges`, espaçamento e `crossfade_ms`, devolvendo `protocol_version="2.0"` e `spacing_applied`. |

Entrypoints instalados: `vf_decup`/`vf_decup-mcp` (canônicos) e
`vf-decup`/`vf-decup-mcp` (aliases equivalentes). O `vf-cut` pertence ao
pacote `vf-cut`. Planos legados `6.0` são aceitos em
`SUPPORTED_PLAN_VERSIONS` e regravados como `0.5` no merge.
O CLI expõe `review`, `apply` e `run` além dos 7 subcomandos legados.

## Tools MCP legadas (`cut_*`)

| Tool | Função |
| --- | --- |
| `cut_health` | FFmpeg, ffprobe, NVENC, disco, Silero VAD (`compute_vad_probs_10ms`), `code_mtime` e probe real do MMS-300M (`aligner.probe.ok`/`device_used`). |
| `cut_analyze` | Pipeline 0.5.0 completo em 1 passada: assets, Whisper batched, MMS-300M, `WordGraph`, `aligned_words.json` e relatórios; aceita `sample_only`. |
| `cut_transcript` | Lista clipes com `start_sec`/`end_sec`, flags, palavras (com `word_id` em `include_words=True`) e `read_progress`; `compact=True` devolve todos os clipes em leitura compacta numa única chamada. |
| `cut_plan` | Espaçamento por palavra/frase (`word_gap_ms`, `sentence_gap_ms`, `min_cut_silence_ms`, `edge_guard_ms`), descarte por palavra (`discard_word_ids`, `add_discard_word_ids`, `remove_discard_word_ids`), trims/excisões, gates, `auto_apply_safe_actions`, `verify_audio` e `full_verify`. |
| `cut_export` | Kdenlive (default) e MP4 `preview`/`final` opt-in via melt; `require_verify=True` bloqueia gates pendentes; aceita `text_corrections`. |
| `cut_reuse_or_status` | Reusa a base verificada do `_vf_cache/` ou diagnostica cache miss sem rodar Whisper. |
| `cut_locate_phrase` | Localiza palavra/frase no transcript pré-corte com `clip_id`, `word_id`/`word_ids`, índices e `numbered_words`. |

O playbook operacional está em `AGENTS.md`.

## CLI

```bash
vf_decup health
vf_decup analyze video.mp4 ./work --language pt --model-size large-v3
vf_decup analyze video.mp4 ./work --sample-only
vf_decup analyze video.mp4 ./work --glossary "OpenCode" --glossary "FastAPI"
vf_decup transcript ./work --limit 40 --include-words
vf_decup transcript ./work --compact
vf_decup plan ./work --dry-run
vf_decup plan ./work --word-gap-ms 40 --sentence-gap-ms 110 --min-cut-silence-ms 160
vf_decup plan ./work --discard-word-id 12
vf_decup plan ./work --verify-audio
vf_decup plan ./work --full-verify --verify-audio
vf_decup plan ./work --update-mode merge --add-discard-clip-id 7
vf_decup plan ./work --update-mode merge --add-discard-word-id 12
vf_decup export ./work --output-dir ./exports
vf_decup review ./work --include-clean-words
vf_decup apply ./work --drop-word-id 12 --word-gap-ms 40 --sentence-gap-ms 110
vf_decup apply ./work --keep-word-id 12 --crossfade-ms 12
vf_decup run video.mp4 ./work --output-dir ./exports --glossary "OpenCode"
```

## Instalação manual e validação

```bash
uv sync --all-packages --all-extras --all-groups
uv run --project packages/vf-decup vf_decup health
uv run --project packages/vf-decup ruff check src tests
uv run --project packages/vf-decup pytest -q -m "not real_media"
uv run --project packages/vf-decup pytest -q -m real_media -s
uv run --project packages/vf-decup vf_decup --version
uv run --project packages/vf-decup vf-decup --version
uv run --project packages/vf-decup vf_decup-mcp --check
```

O extra `align` usa PyTorch CUDA (`cu128`) + `torchaudio` (`MMS_FA`) e
`transformers`; não requer `pyctcdecode` nem `kenlm`. Há fallback CPU, mas CUDA
é recomendado para o alinhamento MMS-300M. O backend opcional `crisper_whisper`
usa:

```bash
uv sync --all-packages --all-extras --all-groups
uv run --project packages/vf-decup vf_decup --version
```

O golden smoke `pytest -m real_media` é opt-in e usa `VF_DECUP_GOLDEN_VIDEO` se
definido; sem ele, gera um MP4 sintético com fala via filtro FFmpeg `flite`
(ou uma mídia em `TesteRapido/`). Se não houver `VF_DECUP_GOLDEN_VIDEO`,
`TesteRapido/` nem `flite`, o teste falha explicitamente instruindo
`VF_DECUP_GOLDEN_VIDEO=<caminho.mp4>`.
