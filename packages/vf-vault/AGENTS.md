# vf-vault — guia para agentes OpenCode

Biblioteca local de mídia do VideoFlow (`vf-vault` / `vf-vault-mcp` / WebUI
em `http://127.0.0.1:64011`). Não importa pacotes irmãos: usa `vf-core` e
fala com `vf-mograph` via `vf_vault.render_bridge` (CLI JSON).

## Contratos principais

- **Vault:** `AssetRepository` em SQLite (`broll.db`), ingestão de vídeo,
  imagem, SFX e música, aprovação/rejeição, Labels/Sublabels e busca
  lexical/semântica (SigLIP opcional).
- **Enum fechado:** `vf-vault catalog-enum --data-dir data` expõe
  `VaultEnumCatalog` (`tags_by_type`, `labels`, `audio_ids`).
  `query-json` valida tags/IDs contra o catálogo (`strict_enum=true`),
  aplica cooldown e retorna `peak_frame_ms`; `record-use` registra uso.
- **Alpha padrão:** `Settings().default_alpha_format == "webm"` (WebM VP9
  Alpha, consistente com `vf-mograph`; `mov` só por configuração explícita).
- **Render bridge:** catálogo, schemas e templates HTML built-in vêm do
  `vf-mograph` via `cards_catalog_via_mograph()`,
  `card_schema_via_mograph(kind)` e `builtin_templates_via_mograph()` com
  cache em memória (`clear_bridge_cache()` para testes). Se o worker
  `vf-mograph` estiver indisponível, falha fechado com
  `RenderBridgeError("mograph_unavailable")` — nunca há cópia local de
  templates em `vf_vault/render/templates/`.
- **Exportação:** `export-plan-json` (`pipeline.export_plan`) gera rascunho
  JSON determinístico de `MatchPlan`/`ScriptSuggestionReport` compatível com
  Kdenlive/`vf_core.edit_plan`; não existe mais exportador FCPXML.

## Comandos úteis

```bash
uv run --project packages/vf-vault vf-vault seed-sfx --no-embed --data-dir data --json
uv run --project packages/vf-vault vf-vault seed-music --no-embed --data-dir data --json
uv run --project packages/vf-vault vf-vault catalog-enum --data-dir data
uv run --project packages/vf-vault vf-vault query-json --data-dir data \
  --request-json request.json --no-embed
uv run --project packages/vf-vault vf-vault record-use --data-dir data --asset-id 1
uv run --project packages/vf-vault vf-vault export-plan-json --srt roteiro.srt \
  --out plan_draft.json --project-name MeuProjeto --aspect-preset landscape_16_9
uv run --project packages/vf-vault vf-vault inspect-template site_3d --json
```

## WebUI e API

`create_app` (`vf_vault.api.server`) mantém a UI offline de 7 áreas:
Curadoria (inbox `A`/`D`, `J`/`K`), Collection, Criação & Ingestão
(URLs em lote, upload local, Estúdio de Cards e Templates HTML),
Entidades & YouTube, Roteiro & Sugestões, Preferências & Taxonomia e
Diagnóstico & Logs. Endpoints de cards/templates usam `vf-mograph`; a
exportação de roteiro é `POST /api/export/kdenlive-plan` (JSON).

## Testes

```bash
uv run --project packages/vf-vault ruff check packages/vf-vault/src packages/vf-vault/tests
uv run --project packages/vf-vault pytest packages/vf-vault/tests/test_vault_mograph_dedup_and_plan_export.py -q
```
