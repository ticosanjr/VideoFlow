---
description: Auditoria detalhada de resultados de execuções MCP com referências exatas
---

# /resultados — Auditoria detalhada de execuções

Analise uma pasta de saída do VideoFlow Studio (`showcase_out`, projeto
individual ou pasta de job) e apresente **todos** os erros, problemas,
avisos, dificuldades, inconsistências e melhorias priorizadas, sempre com
referências exatas de arquivo e campo (`arquivo:chave=valor`).

## Como executar

1. Use a tool MCP `studio_resultados` (do `vf-orchestrator`) com
   `target_dir` apontando para a pasta a auditar.
2. Alternativamente, execute pela CLI:

```bash
uv run python tools/audit_results.py "<pasta>"
# ou via slash/atalho:
vf-studio resultados "<pasta>"
videoflow.bat resultados "<pasta>"
```

3. O auditor grava `RESULTADOS_AUDITORIA.md` na pasta auditada e retorna
   também o JSON estruturado completo (`summary`, `blocking_errors`,
   `problems_and_warnings`, `inconsistencies_and_frictions`,
   `improvements`).

## O que apresentar ao usuário

- Resumo executivo com `composite_status` e contagens.
- Todos os **erros bloqueantes** com MCP, código, detalhe e referência exata.
- Todos os **problemas e avisos por MCP** (`vf-cut`, `vf-decup`,
  `vf-broll`, `vf-mograph`, `vf-captions`, `vf-audio`, `vf-shorts`,
  `vf-vault`, `vf-planner`, `vf-orchestrator`).
- Todas as **inconsistências e dificuldades** (por exemplo:
  `run_summary.validation_ok != validation.ok`, `review_patch_path`
  inexistente, `frames_decoded == 0`, drift entre `cut_plan.json` e
  `edited_transcript.json`, Golden alert, mojibake UTF-8 e gargalos > 30 s).
- Checagens novas por MCP: `captions_sidecar_missing` e
  `captions_empty_dialogues` (`vf-captions`), `planner_empty_edit_plan` e
  `planner_fallback_used` como `info` (`vf-planner`), `vault_catalog_empty`
  como `info` (`vf-vault`), `repetition_gate_failed` como bloqueante para
  `cut_plan.json:repetition_gate_passed=False` e `progress_failed` para
  `progress*.json` com `status` em `error`/`failed`; `progress*.json`
  saudáveis/concluídos não entram em `artifacts_scanned`. O
  `planner_empty_edit_plan` inspeciona os campos reais do `EditPlan`
  (`brolls`, `mographs`, `camera_fx`, `captions`, `music`, `sfx`, `shorts`)
  além de `segments`/`blocks`/`actions`, emitindo aviso somente se todos
  estiverem vazios.
- `long_silent_gaps_present` ignora gaps já resolvidos com
  `reason="discard"` e `visual_kind != "unchecked"`; gaps pendentes
  (`visual_kind="unchecked"`) ou mantidos na timeline continuam gerando aviso.
- Cópias canônicas do mesmo Short (`.kdenlive`) são deduplicadas antes da
  auditoria XML, preferindo o entregável em `kdenlive/` ou `shorts/` sobre
  `shorts/_projects/<short>/`, sem duplicar achados. O par canônico de vídeos
  longos também é deduplicado por digest que ignora apenas `<mlt root=...>`
  (`kdenlive/01_longo_vf_cut_*` == `vf_cut/*_final.kdenlive` e
  `kdenlive/02_longo_vf_decup_*` == `vf_decup/*_final.kdenlive`), preferindo
  sempre o entregável em `kdenlive/`; se apenas `vf_cut/video_final.kdenlive`
  existir, ele é auditado normalmente.
- `slow_stage_bottleneck` avalia exclusivamente estágios individuais `> 30 s`
  (`decup`, `broll`, `motion`, `audio`, `captions`, `shorts`, `finalize`) e
  ignora chaves agregadas `total`, `total_sec`, `elapsed_sec` e `wall_sec` em
  `timings_sec`/`timings`/`stages`/`runs`.
- Warnings idênticos propagados do mesmo motor entre `run_summary.json`,
  `showcase_report.json` e `final_validation_report.json` são normalizados
  (`<stage>_<msg>` e `<stage>:<msg>`) e consolidados em 1 única entrada limpa
  com a referência primária; o mesmo warning em `vf_cut` e `vf_decup` continua
  gerando 1 entrada para cada motor (não colapsa entre projetos distintos).
- A saída do `tools/audit_results.py` e o `RESULTADOS_AUDITORIA.md` são
  sempre UTF-8 (`errors="replace"`), preservando acentos (`Diretório`,
  `Inconsistências`, `—`) sem mojibake em CMD/PowerShell.
- Auditoria XML dos `.kdenlive` finais: são **bloqueantes** (entram em
  `blocking_errors` e forçam `composite_status="FAIL"`)
  `orientation_mismatch` (nome `16x9`/`9x16` incompatível com o profile ou
  guia `safe_area` divergente do canvas), `entry_exceeds_producer_out`
  (`<entry out>` maior que o `out` do `<producer>`/`<chain>`, ex.: `qimage`
  truncado), `pip_fade_before_drawbox` (`fade_from_black`/`fade_to_black`
  antes de `avfilter.drawbox` em `V4 PiP`) e `suspicious_low_bitrate_asset`
  (`<chain>` de vídeo no `main_bin` com `>= 3 s` e
  `kdenlive:file_size / duration < 15_000 B/s`, ex.: `facepip_1.mkv` de
  79 KB); são **avisos** `v2_broll_repeated_resource` (mesma mídia repetida
  em `V2 B-Roll` de vídeo longo `16:9` com `>= 120 s`, sem falso positivo em
  Shorts split-screen), `camera_fx_micro_gap` (clipe V1 `< 0,50 s` sem FX
  entre dois clipes com `qtblend`), `v2_broll_noop_qtblend` (`qtblend`
  identidade em `V2 B-Roll`), `v2_broll_micro_flash_gap` (`<blank>` de
  `0,05..1,50 s` em vídeo `>= 120 s`), `v2_broll_desert_or_late_start` (1º
  clipe `> 35 s` ou blank interno `> 50 s` em vídeo `>= 180 s`),
  `camera_fx_collapsed_styles` (`>= 6` labels e `>= 50%` dos estilos não-pan
  com a mesma sequência normalizada), `camera_fx_micro_sliver` (V1 `< 0,45 s`
  com camera_fx), `music_loop_micro_fade_dip` (`fadein`/`fadeout` `<= 0,05 s`
  em `A3 Música`) e `chapter_dangling_or_late` (stopword final PT ou capítulo
  a `< 15 s` do fim). Sempre cite `arquivo:tractor/guia` e a recomendação
  retornada.
- Exclusões e higiene: `_decup_cache/` e `_vf_cache/` nunca entram em
  `artifacts_scanned`; o `clean_workspace.py` remove com segurança
  `_decup_cache/` e `progress*.json` concluídos em áreas temporárias/showcase,
  preservando `.kdenlive` finais, `.kdenlive.ass`, `Legado/`, `.git/`, `.env` e
  mídia protegida.
- As **melhorias priorizadas** em `P0`, `P1` e `P2`, com ação sugerida e
  evidência exata.
- Caminho do `RESULTADOS_AUDITORIA.md` gerado.

Não invente itens nem omita achados: reproduza as referências exatas
retornadas pelo auditor. Se algum JSON estiver ausente ou corrompido, informe
o caminho exato e continue mostrando os demais achados.
