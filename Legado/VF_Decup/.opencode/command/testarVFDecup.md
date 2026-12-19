---
description: Teste completo do vf_decup 0.5.0 (Word-Atomic) na pasta atual
---

# /testarVFDecup — teste completo do vf_decup 0.5.0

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
