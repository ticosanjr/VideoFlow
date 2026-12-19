# vf_decup 0.5.0 — Estabilidade, protocolo v2 e golden real

Release oficial `vf_decup 0.5.0` com correções P0/P1 do motor Word-Atomic,
protocolo v2 (`decup_run`, `decup_review`, `decup_apply`) para integração
direta no `vf_studio` e compatibilidade total com as 7 tools `cut_*`, os 7
subcomandos CLI e os artefatos `vf_core`/Kdenlive.

## Destaques

- Versão única `0.5.0` no pacote, CLI, docs e scripts Windows; entrypoints
  `vf_decup`/`vf_decup-mcp` (canônicos), `vf-decup`/`vf-decup-mcp` e
  `vf-cut`/`vf-cut-mcp` (aliases compatíveis).
- **Protocolo v2**:
  - `decup_run(video_path, work_dir, output_dir, ...)` executa
    `analyze → plano → verify → export` em chamada única; pendências
    editoriais/verify retornam `ok=true`, `status="needs_review"`,
    `stage_stopped="plan"`, `review` e `export=null`; falha de análise retorna
    `ok=false` com `error_code` (`aligner_unavailable`, etc.).
  - `decup_review(work_dir, include_clean_words=False)` devolve todos os clipes
    com `w0`/`w1`, flags, `editorial_candidates`, `editorial_counts`,
    `read_progress.complete=true` e marca `read_state.json` como 100% lido.
  - `decup_apply(work_dir, ...)` aplica `drop_word_ids`/`keep_word_ids`,
    `drop_clip_ids`/`keep_clip_ids`, `confirm_*`, `trim_clips`,
    `discard_ranges`, espaçamento e `crossfade_ms`, retornando
    `protocol_version="2.0"` e `spacing_applied`.
  - CLI v2 com os subcomandos `run`, `review` e `apply` além dos 7 legados.
- **Transcript e alinhamento**:
  - `cut_transcript(compact=True)` sempre inclui `w0`/`w1` por clipe e
    `word_ids_text` (`word_id:texto`) em clipes flagrados.
  - `cut_analyze` grava `aligned_words.json` pós-`WordGraph` com `clip_id`
    reais e timestamps acústicos expandidos.
  - `cut_analyze` valida `asr_backend` fail-closed (`validation_error` para
    backend desconhecido), propaga limiares VAD/não-fala e mantém
    `audio_envelope` mesmo sem `word_graph.json`.
- **Correções do motor (Fases 1–3)**:
  - Acústica/alinhador/fonética: `expand_word_acoustic_bounds` restrito aos
    campos `acoustic_*`; blank `"-"` prioritário com
    `torchaudio.functional.forced_align` + fallback NumPy; normalização
    PT/EN/IT de milhares, decimais, moedas, `%` e siglas.
  - ASR/grafo/mídia: batching real via `clip_timestamps` com fallback por
    chunk, cache/liberação de modelos (`get_cached_model`,
    `unload_asr_models`), preservação de `phonetic_*` com limites acústicos
    expandidos, `INTERNAL_RESTART` restrito ao mesmo `clip_id`, quantização
    PCM em memória e cache de verificação por `plan_signature` com `unload`
    em `finally`.
  - Modelos/NLE/planner: `PLAN_VERSION = "0.5"` com
    `SUPPORTED_PLAN_VERSIONS = {"0.5", "6.0"}`, remoção de drift de timeline do
    Kdenlive, correção de inflação dupla de `edge_guard`, merge sem
    `HALLUCINATION` em avisos destrutivos e `crossfade_ms` validado em 0..50.
- Scripts Windows (`vf_decup.bat`, `instalar_vf_decup.bat`,
  `preparar_pasta_vf_decup.bat`) alinhados à versão `0.5.0` e à validação
  `torch` + `torchaudio` CUDA + `MMS_FA`.
- Documentação (`README.md`, `AGENTS.md`, `/testarVFDecup`) atualizada para
  `0.5.0`, protocolo v2 e compatibilidade `cut_*`/`vf_studio`.

## Compatibilidade

- 7 tools MCP preservadas: `cut_analyze`, `cut_transcript`, `cut_plan`,
  `cut_export`, `cut_locate_phrase`, `cut_reuse_or_status`, `cut_health`.
- 7 subcomandos CLI preservados: `analyze`, `transcript`, `plan`, `export`,
  `locate-phrase`, `reuse-or-status`, `health`.
- Artefatos `vf_core`/Kdenlive preservados (`JobState`, `BaseTimeline`,
  `EditedTranscript`, `AudioEnvelope`, `.kdenlive` final e cópia de estágio).
- Extra `align` com `torch` CUDA `cu128`, `torchaudio` (`MMS_FA`, fallback
  CPU) e `transformers`.

## Instalação e uso no Windows

1. Baixe `vf_decup-0.5.0-windows.zip` (ou clone o repositório) e extraia.
2. Execute `vf_decup.bat` (menu interativo) ou:
   ```bat
   vf_decup.bat install
   vf_decup.bat prepare "C:\Caminho\Da\Sua\Pasta"
   vf_decup.bat test "C:\Caminho\Da\Sua\Pasta"
   ```
   O modo `install` instala/valida `uv` e FFmpeg/ffprobe, roda
   `uv sync --extra align` e valida `vf_decup --version` +
   `vf_decup-mcp --check`; o wrapper `instalar_vf_decup.bat` reforça
   `torchaudio.pipelines.MMS_FA` com `setup_local --check-align`.
   O modo `prepare` registra o MCP apenas em `<pasta>\opencode.json`, copia o
   `AGENTS.md`, preserva configurações e instala o comando OpenCode
   **`/testarVFDecup`** em `<pasta>\.opencode\commands\testarVFDecup.md`
   (com compatibilidade em `.opencode\command\`).
3. Os wrappers `instalar_vf_decup.bat` e `preparar_pasta_vf_decup.bat`
   delegam para o `vf_decup.bat` unificado.

## Validação

- `uv run ruff check src tests` — PASS
- `uv run pytest -m "not real_media" -q` — 169 passed, 1 deselected
- `uv run pytest -m real_media -s` — 1 passed (golden smoke via FFmpeg
  `flite` em CPU: `version=0.5.0`, `decup_run` protocolo v2, `aligned_words`
  multi-clipe com 2 clipes/10 palavras, `decup_review`, plano com micro-verify
  `dead_silences_count == 0`, export Kdenlive com 5 artefatos `vf_core`;
  melt ausente, render `preview` opt-in não executado)
- `uv run vf_decup --version` — `0.5.0`
- `uv run vf-cut --version` — `0.5.0`
- `uv run vf_decup-mcp --check` — exit 0, `package_version: 0.5.0`
- `repomix-vf_decup-v0.5.0.md` gerado e empacotado em `releases/`.
