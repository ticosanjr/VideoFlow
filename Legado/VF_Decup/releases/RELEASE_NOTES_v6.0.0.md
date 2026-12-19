# vf_decup v6.0.0 — Word-Atomic

Release da reescrita interna Word-Atomic, preservando 100% da interface MCP/CLI
e dos protocolos de saída `vf_core`/Kdenlive.

O nome canônico do projeto, pacote Python, CLI e servidor MCP é `vf_decup`.
A preparação de pastas registra `vf_decup` em `opencode.json`, expõe o guia
`VF_DECUP_GUIDE.md` (ou copia `AGENTS.md`) e mantém o comando
`/testarVFDecup`.

## Instalação e uso no Windows

1. Baixe `vf_decup-6.0.0-windows.zip` (ou clone o repositório) e extraia.
2. Execute `vf_decup.bat` (menu interativo) ou:
   ```bat
   vf_decup.bat install
   vf_decup.bat prepare "C:\Caminho\Da\Sua\Pasta"
   vf_decup.bat test "C:\Caminho\Da\Sua\Pasta"
   ```
   O modo `install` instala/valida `uv` e FFmpeg/ffprobe, roda
   `uv sync --extra align` (`torch` CUDA `cu128` + `torchaudio`/MMS-300M +
   `transformers`) e valida `vf_decup --version` + `vf_decup-mcp --check`.
   O modo `prepare` registra o MCP apenas em `<pasta>\opencode.json`, copia o
   `AGENTS.md`, preserva configurações e instala o comando OpenCode
   **`/testarVFDecup`** em `<pasta>\.opencode\commands\testarVFDecup.md`
   (com compatibilidade em `.opencode\command\`).
   Abra o OpenCode na pasta preparada e digite `/testarVFDecup` para rodar o
   teste completo (health → analyze → transcript → locate-phrase → plan com
   micro-verify → export Kdenlive → validação dos artefatos →
   reuse-or-status).
3. Os wrappers `instalar_vf_decup.bat` e `preparar_pasta_vf_decup.bat` delegam
   para o `vf_decup.bat` unificado.

O pacote inclui `vendor/vf-core` (cópia fiel da biblioteca compartilhada
`vf-core 1.20.0`), permitindo `uv sync` standalone sem depender de pasta
irmã no monorepo.

## Arquitetura

- Extração única de mídia em 16 kHz e normalização linear em memória por
  loudness K-weighted ITU-R BS.1770-4 (alvo `-16 LUFS`, ganho constante
  limitado a `[-12, +20] dB`, soft-clip `tanh` acima de `0.85`), envelopes RMS
  e HF-RMS de 10 ms persistidos e cache `v6_mem_kweighted_16lufs`.
- ASR batched com Silero VAD 10 ms e `BatchedInferencePipeline` em macro-chunks
  de até 28 s; quebra em silêncios >= 1,2 s ou pausas de respiração >= 120 ms
  e overlap seguro de `0,50 s` com deduplicação por contexto em fala contínua;
  fallback explícito CUDA → CPU `int8`.
- Alinhador fonético global MMS-300M (`torchaudio.pipelines.MMS_FA`) em janelas
  de até 60 s, com normalização PT/EN/IT, fallback `whisper_fallback`,
  monotonicidade e cache `aligned_words.json`.
- Grafo `WordGraph`/`WordNode`, clips de leitura, detecção Camada 1
  (`HALLUCINATION`, `FILLER`, `INTERNAL_STUTTER`, `RETAKE_CANDIDATE`,
  `INTERNAL_RESTART`, `ABORTED`) e proteção de enumerações.
- Planejador Word-Atomic com `word_gap_ms`, `sentence_gap_ms`,
  `min_cut_silence_ms`, `edge_guard_ms`, `crossfade_ms`, presets e overrides
  legados; descarte por palavra (`discard_word_ids`, `add_discard_word_ids`,
  `remove_discard_word_ids`), trims/excisões fail-closed, quantização por frame
  mais próximo com guarda de fonema, fades seletivos
  (`force_fade_in`/`force_fade_out`), micro-slip sub-frame, gates editoriais e
  `auto_apply_safe_actions` com até 3 passadas e rollback.
- Relatórios `vf_core` (`EditedTranscript`, `AudioEnvelope`) e artefatos de
  plano: `cut_plan.json`, `cut_audit.md`, `review_script.md`, `cut_plan.csv`,
  `dropped_clips_diff.md` e `edited_transcript.json`.
- Micro-verify cirúrgico: auditoria acústica total + ASR apenas em janelas de
  3 s em emendas de risco (fades forçados, trims, descarte de palavras, retakes
  ou `risky_cuts`; `full_verify=True` para timeline completa), cache por
  `plan_signature`, `verify_report.json` e `verify_script.md`.
- Exportador Kdenlive endurecido para micro-slip sub-frame e push
  `_dados/state/*`, `_relatorios/*`, cache compartilhado e métricas.

## Compatibilidade

- 7 tools MCP preservadas: `cut_analyze`, `cut_transcript`, `cut_plan`,
  `cut_export`, `cut_locate_phrase`, `cut_reuse_or_status`, `cut_health`.
- `cut_transcript(compact=True)` devolve todos os clipes em leitura compacta
  numa única chamada; `include_words=True` e `cut_locate_phrase` expõem
  `word_id`/`word_ids`.
- `cut_plan` aceita `word_gap_ms`, `sentence_gap_ms`, `min_cut_silence_ms`,
  `edge_guard_ms`, `discard_word_ids`, `add_discard_word_ids`,
  `remove_discard_word_ids` e `full_verify` (merge exige `add_*`).
- 7 subcomandos CLI preservados com as flags correspondentes
  (`--word-gap-ms`, `--sentence-gap-ms`, `--min-cut-silence-ms`,
  `--edge-guard-ms`, `--discard-word-id`, `--add-discard-word-id`,
  `--remove-discard-word-id`, `--compact`, `--full-verify`).
- Extra `align` com `torch` CUDA `cu128`, `torchaudio` (`MMS_FA`, fallback
  CPU) e `transformers`.
- `cut_export` mantém `require_verify=True`, gates fail-closed e
  `unsupported_export_target`/`melt_missing`.

## Validação

- `uv run ruff check src tests` — PASS
- `uv run pytest -m "not real_media" -q` — 138 passed
- `uv run pytest -m real_media -s` — 1 passed (golden smoke via FFmpeg `flite`
  em CPU: health/analyze/transcript compacto/plan com micro-verify
  `dead_silences_count == 0`/export Kdenlive com 5 artefatos `vf_core`; melt
  ausente, render `preview` opt-in não executado)
- `uv run vf_decup --version` — `6.0.0`
- `uv run vf_decup-mcp --check` — exit 0, `package_version: 6.0.0`
- `repomix-vf_decup-v6.0.0.md` gerado e empacotado em `releases/`.
