# vf-vault

Asset Vault local do VideoFlow Studio: catálogo SQLite de mídia aprovada
(`video`, `image`, `sfx`, `music`) com tags curadas, busca lexical/semântica,
cooldown de reuso e Enum fechado consumido pelos demais workers via CLI JSON.

## Contratos CLI JSON

```bash
vf-vault catalog-enum --data-dir data
vf-vault query-json --data-dir data --request-json request.json --no-embed
vf-vault record-use --data-dir data --asset-id 12
vf-vault doctor --data-dir data
```

- `catalog-enum` retorna `VaultEnumCatalog` determinístico contendo apenas
  assets `status="approved"`, com `tags_by_type`, `labels` e `audio_ids`
  (`id:título`) ordenados lexicograficamente; assets órfãos sem arquivo em
  disco são ignorados com warning estruturado.
- `query-json` aceita `media_type`, `query`, `limit`, `orientation`,
  `min_score`, `strict_enum` e `no_embed`, consultando o catálogo fechado e
  registrando warnings para órfãos.
- `record-use` atualiza o histórico de cooldown de forma atômica (lock +
  arquivo temporário UUID + `os.replace`) via `vf_core.vault_client`.

## API e WebUI

`vf-vault serve --host 127.0.0.1 --port 64011` sobe a API FastAPI e a WebUI
local de curadoria (ingestão, aprovação/rejeição, tags e labels). O launcher
Windows sobe a interface com `videoflow.bat vault-ui`, liberando a porta via
`scripts/free_port.py` antes de iniciar. Rotas de seed procedural
(`/api/sfx/seed`, `/api/music/seed`) existem somente como fixtures explícitas
de teste e nunca são acionadas pelo fluxo produtivo.

## Fronteiras e renderização

- O Vault não importa pacotes irmãos: toda chamada a workers acontece por
  `vf_core.cli_bridge.run_worker_json`.
- Renderização de cards/templates/`site_3d` é delegada exclusivamente ao
  `vf-mograph` via `render_bridge` (WebM VP9 Alpha por padrão); o Vault mantém
  apenas fallbacks mínimos de compatibilidade e exporta `export-plan-json` sem
  exportador FCPXML local.
- Chaves de API nunca são gravadas em `opencode.json` nem impressas em logs.

## Desenvolvimento

```bash
uv run --project packages/vf-vault ruff check src tests
uv run --project packages/vf-vault pytest -q
```
