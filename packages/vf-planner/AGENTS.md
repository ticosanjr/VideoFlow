# vf-planner — guia para agentes OpenCode

Planejador editorial restrito do VideoFlow Studio. Ele **não** importa
pacotes irmãos: consulta o `vf-vault` exclusivamente via
`vf_core.cli_bridge.run_worker_json` (`vf-vault catalog-enum` e
`vf-vault query-json`) e valida o plano com `vf_core.validate_edit_plan`.

## Fluxos

1. **Modo `llm_api` (autônomo)** — exige `VF_LLM_BASE_URL` e
   `VF_LLM_MODEL` (OpenAI-compatible; `VF_LLM_API_KEY` e
   `VF_LLM_TIMEOUT_SEC` opcionais):

```bash
uv run --project packages/vf-planner vf-planner health
uv run --project packages/vf-planner vf-planner build-brief \
  --recipe recipes/teste_completo.md --transcript edited_transcript.json \
  --vault-data-dir data --output planner_brief.json
uv run --project packages/vf-planner vf-planner plan \
  --recipe recipes/teste_completo.md --transcript edited_transcript.json \
  --vault-data-dir data --mode llm_api --output edit_plan.json
```

2. **Modo `brief_only` (agente OpenCode via MCP)**:

```bash
uv run --project packages/vf-planner vf-planner plan \
  --recipe recipes/teste_completo.md --transcript edited_transcript.json \
  --vault-data-dir data --mode brief_only --output planner_brief.json
```

O agente preenche o `EditPlan` e valida com:

```bash
uv run --project packages/vf-planner vf-planner validate \
  --edit-plan edit_plan.json --recipe recipes/teste_completo.md \
  --vault-data-dir data --transcript edited_transcript.json
```

## Regras

- O `PlannerBrief` é compacto: janelas resumidas por cadência da receita,
  no máximo 3 candidatos (`vault_asset_id`, `title`, `tags`, `duration_ms`)
  por janela + `audio_ids` fechados (`<=20` SFX, `<=10` músicas) +
  `available_b_roll_sources` multi-vídeo.
- O LLM nunca recebe transcrição crua gigante nem catálogo bruto; só pode
  escolher `vault_asset_id`, `required_tags`, `template` e `effect`
  presentes no `PlannerBrief`/`RecipeSpec`.
- Em erro de schema ou violação, há no máximo **1 retry** determinístico
  devolvendo o JSON anterior + `EditPlanViolation`s (`code`, `field_path`,
  `message`, `fix_hint`). Persistindo, falha com
  `edit_plan_validation_failed` e grava `edit_plan_failed_debug.json`.
- Sem `VF_LLM_BASE_URL`/`VF_LLM_MODEL`, `llm_api` falha com
  `llm_not_configured`; `brief_only` e `validate` continuam funcionando.
- JSON extraído de cerca ```` ```json ... ``` ```` só é aceito se o texto
  inteiro for exatamente uma cerca com JSON objeto; sobras falham com
  `invalid_llm_json`.

## MCP

`vf-planner-mcp` expõe: `planner_health`, `planner_build_brief`,
`planner_generate_edit_plan` e `planner_validate_edit_plan`.
`vf-planner-mcp --check` imprime o autocheck JSON e sai.

## Testes

```bash
uv run --project packages/vf-planner pytest packages/vf-planner/tests -q
uv run --project packages/vf-planner ruff check packages/vf-planner/src packages/vf-planner/tests
```
