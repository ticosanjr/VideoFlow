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
- As **melhorias priorizadas** em `P0`, `P1` e `P2`, com ação sugerida e
  evidência exata.
- Caminho do `RESULTADOS_AUDITORIA.md` gerado.

Não invente itens nem omita achados: reproduza as referências exatas
retornadas pelo auditor. Se algum JSON estiver ausente ou corrompido, informe
o caminho exato e continue mostrando os demais achados.
