# `vf-planner` — planejador editorial restrito

Pacote de planejamento editorial do VideoFlow Studio. Converte o
transcript editado + `RecipeSpec` + enum fechado do `vf-vault` em um
`PlannerBrief` determinístico e gera um `EditPlan` validado (sem
importar pacotes irmãos; depende apenas de `vf-core`).

## CLI

```bash
# Saúde e diagnóstico (não imprime segredos)
uv run --project packages/vf-planner vf-planner health --json

# Brief determinístico (janelas de fala + menus fechados do Vault)
uv run --project packages/vf-planner vf-planner build-brief \
  --recipe recipes/teste_completo.md \
  --job-state saida/_dados/state/video_job_state.json \
  --vault-data-dir data \
  --output saida/_dados/state/planner_brief.json

# Gerar EditPlan via LLM (com reparo determinístico de validação)
uv run --project packages/vf-planner vf-planner plan \
  --recipe recipes/teste_completo.md \
  --job-state saida/_dados/state/video_job_state.json \
  --mode llm_api \
  --output saida/_dados/state/edit_plan.json

# Validar um EditPlan existente contra receita, duração e enum do Vault
uv run --project packages/vf-planner vf-planner validate \
  --edit-plan saida/_dados/state/edit_plan.json \
  --recipe recipes/teste_completo.md \
  --job-state saida/_dados/state/video_job_state.json
```

`build-brief` e `plan` aceitam `--transcript` no lugar de `--job-state`,
além de `--vault-enum-json`, `--vault-data-dir`, `--workspace-root` e
`--max-candidates`; `plan` aceita `--max-retries` (default `1`) e
`--mode brief_only` para devolver apenas o brief.

## MCP

O entrypoint `vf-planner-mcp` expõe as tools FastMCP:

- `planner_health()` — saúde e presença das variáveis `VF_LLM_*`.
- `planner_build_brief(...)` — monta o `PlannerBrief` determinístico.
- `planner_generate_edit_plan(...)` — gera/repara o `EditPlan` e
  devolve JSON com erros de validação quando bloqueado.
- `planner_validate_edit_plan(...)` — valida um plano contra receita,
  transcript/duração e enum fechado.

## `VF_LLM_*`

O cliente LLM usa apenas HTTP compatível com OpenAI:

- `VF_LLM_BASE_URL` — URL base do provedor (obrigatória para `llm_api`);
- `VF_LLM_MODEL` — nome do modelo (obrigatório para `llm_api`);
- `VF_LLM_API_KEY` — chave opcional (nunca é impressa em logs/health);
- `VF_LLM_TIMEOUT_SEC` — timeout opcional por requisição.

Sem `VF_LLM_BASE_URL`/`VF_LLM_MODEL`, `health` indica
`llm_configured: false` e o modo `llm_api` falha fechado; use
`brief_only` ou um `EditPlan` explícito.

## `PlannerBrief` e repair

- `PlannerBrief` resume duração editada, receita, janelas de fala,
  enum do Vault (`tags_by_type`, `audio_ids`) e candidatos fechados
  por janela; o LLM só pode escolher IDs/tags presentes no brief.
- A shortlist de cada janela combina consultas `media_type="video"` e
  `media_type="image"`, mescladas por score e limitadas por janela; cada
  `PlannerCandidate` carrega `media_type`. O brief inclui
  `broll_external_fallback_available` (bool derivado da receita).
- O `EditPlan` é validado com `vf_core.edit_plan.validate_edit_plan`;
  em violação, o planner envia uma mensagem de reparo determinística
  com as violações e tenta novamente até `max_retries` (default 1).
  `BrollIntent(source="vault_tags")` pode usar apenas `query` com
  `required_tags=[]`; query e tags vazias juntas retornam
  `empty_broll_query_and_tags`.
- Persistência em JSON atômico; nenhuma exceção de validação é
  silenciada (modo fail-closed).
