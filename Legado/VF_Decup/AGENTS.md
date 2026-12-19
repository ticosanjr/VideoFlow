# vf_decup 0.5.0 — Word-Atomic, MMS-300M e cache compartilhado
Você opera o motor `vf_decup` via MCP. Trabalhe dentro da pasta do vídeo.
## Protocolo v2 (`decup_*`) e compatibilidade `vf_studio`
- `decup_run(video_path, work_dir="", output_dir="", ...)`: fluxo 1-shot analyze → plano → verify → export. Pendência editorial/verify retorna `ok=true`, `status="needs_review"`, `stage_stopped="plan"`, `review` e `export=null`; falha de análise retorna `ok=false` com `error_code` (`aligner_unavailable`, etc.).
- `decup_review(work_dir, include_clean_words=False)`: devolve todos os clipes com `w0`/`w1`, flags, `editorial_candidates`, `editorial_counts` e `read_progress.complete=true` (marca `read_state.json` como 100% lido).
- `decup_apply(work_dir, ...)`: aplica `drop_word_ids`/`keep_word_ids`, `drop_clip_ids`/`keep_clip_ids`, `confirm_*`, `trim_clips`, `discard_ranges`, espaçamento e `crossfade_ms`; retorna `protocol_version="2.0"` e `spacing_applied`.
- As 7 tools `cut_*`, os 7 subcomandos CLI e os artefatos `vf_core`/Kdenlive permanecem 100% compatíveis; use `vf_decup`, `vf-decup` ou `vf-cut` indiferentemente.
## Pergunta única no início (NUNCA pergunte depois)
Padrão do usuário: `aggressiveness="tight"`, `cut_mode="hard"`, `targets=["kdenlive"]` (preview/final são opt-in; para tela de código/terminal use `preview_height=720`). Retakes: remover takes repetidos mantendo o último; patrocínio e `[FILLER]` mantidos; silêncios e B-roll mudo cortados.
1. Confirme em **um único bloco curto** apenas o que faltar: vídeo(s) + tema/glossário e se mantém o padrão acima. Sem glossário, rode `cut_analyze(..., sample_only=True)`, extraia 15–35 termos de `sample_text` e repita com `glossary=[...]`.
2. Se o usuário já passou o vídeo e pediu o padrão, **execute direto**.
## Comando OpenCode `/testarVFDecup`
A pasta preparada recebe `.opencode/commands/testarVFDecup.md` (e
`.opencode/command/testarVFDecup.md`). Digite `/testarVFDecup` no OpenCode
para executar o teste completo: seleciona mídia (ou gera MP4 sintético),
roda `cut_health`, `cut_analyze`, lê 100% do `cut_transcript` (ou usa
`decup_review`), `cut_locate_phrase`, `cut_plan` com micro-verify,
`cut_export` Kdenlive, valida os artefatos e `cut_reuse_or_status`, e devolve
um relatório PASS/FAIL; o protocolo v2 (`decup_run`/`decup_review`/`decup_apply`)
está disponível para o fluxo 1-shot.
No Windows, `vf_decup.bat` (menu) concentra instalação, preparação da pasta e
teste local; `instalar_vf_decup.bat` e `preparar_pasta_vf_decup.bat` delegam para
ele.

## Fluxo obrigatório (autônomo após o início)
0. `cut_health(work_dir)`: confira FFmpeg, ffprobe, NVENC, disco, `vad_ok`, `code_mtime`, `aligner.ok`, `aligner.probe.ok`, `aligner.probe.device_used` e `forward_ok`; se `ok: false` ou `aligner.probe.ok: false`, pare e mostre `error_code`/`aligner.probe.error`.
1. `cut_analyze(video_path, work_dir, language, model_size="large-v3", glossary=[...], topic="...")`:
   pipeline 0.5.0 em 1 passada — 1 extração FFmpeg + normalização em memória, Silero VAD + Whisper batched, `unload_asr_models()`, alinhador global MMS-300M, `unload_aligner_models()`, `WordGraph` e `aligned_words.json`. `work_dir=""` resolve para `_vf_cache/` do vídeo; se `reused_from_shared_cache=true`, não repita o ASR. `force=True` só se o vídeo mudar. Leia `clip_count`, `speech_clip_count`, `non_speech_clip_count`, `editorial_counts`.
2. `cut_transcript(work_dir, offset=0, limit=40, overlap=5, include_words=False, compact=False)`.
   Leia 100% (`start_sec`/`end_sec`) até `next_offset == null` e `read_progress.complete == true`. Use `compact=True` para leitura compacta completa em uma única chamada; `include_words=True` expõe `word_id` por palavra. Flags: `HALLUCINATION`, `EMPTY_ASR_CHECK`, `INTERNAL_RESTART`, `FILLER`, `ABORTED`, `RETAKE_CANDIDATE`, `INTERNAL_STUTTER`, `NON_SPEECH_AUDIO`. Clipes flagados trazem `numbered_words`.
3. `cut_plan(work_dir, ...)`:
   use os parâmetros simples de espaçamento (`word_gap_ms`, `sentence_gap_ms`, `min_cut_silence_ms`, `edge_guard_ms`) ou overrides legados (`max_pause_ms`, `min_silence_ms`, `pad_before_ms`, `pad_after_ms`); `dry_run=True` primeiro. Para remover palavras específicas use `discard_word_ids` com o `word_id` de `cut_transcript(..., include_words=True)`/`cut_locate_phrase`; em `update_mode="merge"` use `add_discard_word_ids`/`remove_discard_word_ids`. Confira `profile_used`, `residual_repetitions`, `destructive_drop_warnings`, `broken_continuity_warnings`, `long_silent_gaps`, `risky_cuts_count`, `aligned_clip_ids` e `aligner_error`. Se `aligner_error` não for nulo, **pare** e reporte o texto exato. Use `auto_apply_safe_actions=True` e, para refinar, `update_mode="merge"` com `add_discard_clip_ids`, `confirm_keep_clip_ids`, `add_trim_clips` e `excise_ranges`.
   Se `destructive_drop_warnings` apontar conteúdo único/data, **aparar ou restaurar**; só use `confirm_drop_clip_ids` para retake 100% coberto. Gaps `long_silent_gaps`: cortar automaticamente. Repita até `repetition_gate_passed == true` e sem avisos pendentes.
4. Leia `dropped_clips_diff.md`, `review_flags` e `review_script.md` (`[EDIT` | SRC], `C{id}`): `## Cortes Arriscados` e demais seções.
5. Segunda passada: rode `cut_plan(..., update_mode="merge", verify_audio=True, dry_run=False)` (ou `full_verify=True` para auditar a timeline inteira). O micro-verify roda auditoria acústica em 100% da timeline e Whisper apenas em janelas de 3 s ao redor de emendas de risco, com cache por `plan_signature`. Leia 100% de `verify_script.md` (`## Problemas Ouvidos no Áudio Editado`, `## Emendas para Conferência`). Para cada `pending_heard_repetitions`, use `numbered_words` + `trim_clips`/`excise_ranges`/`discard_clip_ids`; se o trecho não estiver em `clip.words`, aplique `discard_range_suggestion` em `discard_ranges`. **Proibido** usar `confirm_verify_clip_ids` em autocorreção/troca de palavra (`autocorrection: true`); só em ênfase retórica idêntica, e liste no relatório final. Repita até `verify_passed == true`.
6. `cut_export(work_dir, output_dir, targets=["kdenlive"], preview_height=480, preview_fps=30, output_names=None, filename_prefix="", text_corrections=None)` (estado/relatórios em `_dados/state` + `_relatorios`; a base verificada é publicada no `_vf_cache/` para reuso). `text_corrections` (dict `grafia -> correção`) aplica correções pontuais em transcript+roteiro sem 3ª passada de ASR.
   A tool usa `require_verify=True` e bloqueia se `verify_passed != true`, `repetition_gate_passed == false` ou houver aviso destrutivo. Arquivos finais usam `<video_stem>_final.kdenlive` (default) e `<video_stem>_preview.mp4`/`_final.mp4` só no opt-in, renderizados do `.kdenlive` via melt (sem melt: `error_code="melt_missing"`); targets legados são rejeitados com `unsupported_export_target`. `cleanup_temp=False` preserva blocos.
## Regras
- Não faça perguntas depois do bloco inicial; execute até o export.
- Nunca exporte com `repetition_gate_passed == false` ou `verify_passed != true`.
- `cut_plan.json` é a fonte da verdade; use caminhos absolutos. Áudio puro vira canvas `.mkv` preto; `text_corrections` no `cut_export` corrige transcript+roteiro sem re-rodar ASR.
- `confirm_drop_clip_ids` só para retake 100% coberto; `confirm_verify_clip_ids` só para ênfase retórica idêntica, sempre listando no relatório final.
- `dry_run=True` não persiste estado; use `update_mode="merge"` com `add_*` para preservar descartes/trims anteriores (`add_discard_word_ids`/`remove_discard_word_ids` para palavras). Renders concorrentes no `cut_export` são isolados por `work_dir`.
- Se `ok: false`, leia `error_code` e `fix_hint`; não apague arquivos.
- Ao terminar, mostre `profile_used`, flags, gate, `applied_trims`, `long_silent_gaps`, `verify_summary`, avisos e saídas.
- Erros de trim retornam `error_code` semântico com `fix_hint` (`trim_bounds_conflict`, `trim_word_mismatch`, `trim_index_out_of_range`, `overlapping_excisions`). O extra `align` precisa de `torch` + `torchaudio` (`MMS_FA`, CUDA `cu128` com fallback CPU) + `transformers`; rode `uv sync --extra align` se `aligner.ok` for falso. Golden smoke real: `uv run pytest -m real_media -s` (opcional `VF_DECUP_GOLDEN_VIDEO=<caminho.mp4>`).
