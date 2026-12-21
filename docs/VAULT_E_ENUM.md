# Asset Vault e Enum fechado

O `vf-vault` é o acervo local de mídia aprovada (SQLite + arquivos em
`data/`). Para chamadas de LLM e agentes, ele expõe um catálogo fechado
(`VaultEnumCatalog`) e um worker JSON (`query-json`) que rejeita
fail-closed qualquer ID ou tag fora do Enum.

## Modelo `VaultEnumCatalog`

Definido em `packages/vf-core/src/vf_core/contracts.py`:

```json
{
  "schema_version": 1,
  "tags_by_type": {
    "video": ["tema:tech", "tipo:video"],
    "image": ["tema:tech", "tipo:image"],
    "sfx": ["sfx:whoosh", "tipo:sfx", "uso:transition"],
    "music": ["music:ambient", "mood:calm", "tipo:music", "uso:bgm"]
  },
  "labels": ["minha-pasta"],
  "audio_ids": {
    "sfx": ["12:Whoosh de transição"],
    "music": ["9:Calm Ambient"]
  },
  "updated_at_utc": "2026-01-01T00:00:00+00:00"
}
```

- `tags_by_type`: chaves de mídia `video`, `image`, `sfx`, `music`; apenas
  assets com status `approved`.
- `labels`: slugs das labels/pastas do Vault.
- `audio_ids`: até 20 SFX e 10 músicas aprovadas, no formato `id:título`.
- Tags são normalizadas e validadas contra prefixos permitidos (`ent`, `tipo`,
  `tema`, `uso`, `sfx`, `music`, `mood`, `fmt`, `orient`, `src`, `img`, `vid`).

## CLI

```bash
# Popular o Vault em ambiente limpo/offline (packs procedurais)
uv run --project packages/vf-vault vf-vault seed-sfx --data-dir data --no-embed --json
uv run --project packages/vf-vault vf-vault seed-music --data-dir data --no-embed --json

# Ingerir mídia local
uv run --project packages/vf-vault vf-vault ingest-image foto.png \
  --approve --no-embed --data-dir data --json
uv run --project packages/vf-vault vf-vault ingest-json --data-dir data \
  --request-json asset.json

# Catálogo e consulta estruturada
uv run --project packages/vf-vault vf-vault catalog-enum --data-dir data
uv run --project packages/vf-vault vf-vault query-json --data-dir data \
  --request-json request.json --no-embed
uv run --project packages/vf-vault vf-vault record-use --data-dir data --asset-id 12
```

Também existe o MCP `vf-vault-mcp` com as mesmas operações.

## Importação em lote (`import-dir` / `vault-import`)

Popule o Vault a partir de pastas locais ou da mídia aprovada do usuário:

```bash
# Pastas por tipo (ou pastas posicionais com detecção por extensão)
uv run --project packages/vf-vault vf-vault import-dir \
  --videos "C:\midia\videos" --images "C:\midia\imagens" \
  --sfx "C:\midia\sfx" --music "C:\midia\musicas" \
  --tags tema:meu-canal --labels pasta-aprovada \
  --auto-approve --no-embed --data-dir data

# Mídia aprovada local (~/.vf-studio/approved/{sfx,music,broll})
uv run --project packages/vf-vault vf-vault import-dir \
  --from-approved --auto-approve --no-embed --data-dir data

# Atalho Windows equivalente
videoflow.bat vault-import --from-approved --auto-approve --data-dir data
```

Flags: `--videos`, `--images`, `--sfx`, `--music` (pasta/arquivo por tipo ou
filtro de categoria), `--from-approved`, `--approved-root`
(default `~/.vf-studio/approved` com `--from-approved`), `--tags`, `--labels`,
`--auto-approve`, `--no-embed` e `--json`. São aceitas as extensões
`.mp4/.mkv/.mov/.webm` (vídeos), `.png/.jpg/.jpeg/.webp` (imagens) e
`.wav/.mp3/.ogg/.flac/.m4a` (SFX/música); arquivos ocultos, `.tmp` e 0 bytes são
ignorados.

O comando reutiliza os pipelines de ingestão (normalização de áudio, thumbnail,
dHash e embedding quando habilitado), é idempotente por SHA-256 e devolve JSON
resumido com `imported`, `reused` e `errors`. Um arquivo corrompido é registrado
em `errors` sem abortar o lote; rodar de novo reutiliza os assets existentes
(`reused`) sem duplicar registros. Com `--auto-approve`, os assets entram com
`status="approved"` e aparecem imediatamente em `catalog-enum`. Sem nenhuma
pasta/fonte nem `--from-approved`, retorna exit code `2` e JSON
`{"ok": false, "error_code": "no_import_source"}`.

## `query-json`

Requisição (`VaultQueryRequest`, `extra="forbid"`):

| Campo | Default | Descrição |
| --- | --- | --- |
| `media_type` | obrigatório | `video`, `image`, `sfx` ou `music` |
| `query` | `""` | Texto de busca (semântica quando houver embedder; senão lexical) |
| `required_tags` | `[]` | Todas devem existir em `tags_by_type[media_type]` |
| `prefer_tags` | `[]` | Priorizam ranking |
| `asset_ids` | `[]` | Busca direta por IDs aprovados (ignora query) |
| `orientation` | `"any"` | `landscape`, `portrait` ou `any` (imagens/vídeos) |
| `min_score` | `0.0` | Score mínimo (0–1) |
| `limit` | `10` | Máximo de resultados |
| `exclude_ids` | `[]` | IDs excluídos |
| `recent_used_ids` | `[]` | Histórico para política de cooldown |
| `cooldown_window` | `3` | Quantos IDs recentes bloquear |
| `strict_enum` | `true` | Rejeita tags fora de `tags_by_type` com `invalid_enum_tag` |
| `no_embed` | `false` | Força busca lexical sem carregar embedder |

Exemplo:

```json
{
  "media_type": "sfx",
  "query": "whoosh",
  "required_tags": ["sfx:whoosh"],
  "prefer_tags": ["uso:transition"],
  "limit": 3,
  "recent_used_ids": [7, 8],
  "cooldown_window": 3,
  "no_embed": true
}
```

Resposta:

```json
{
  "ok": true,
  "media_type": "sfx",
  "search_mode": "lexical",
  "cooldown_window": 3,
  "cooldown_relaxed": false,
  "count": 1,
  "results": [
    {
      "asset_id": 12,
      "media_type": "sfx",
      "file_path": ".../data/sfx/whoosh.wav",
      "title": "Whoosh de transição",
      "duration_ms": 700,
      "peak_frame_ms": 80,
      "has_alpha": false,
      "tags": ["sfx:whoosh", "tipo:sfx", "uso:transition"],
      "labels": [],
      "license": "local_curated",
      "creator": "vf-vault",
      "source_url": "",
      "score": 0.9,
      "cooldown_relaxed": false,
      "gain_jitter_db": 0.4,
      "search_mode": "lexical"
    }
  ],
  "items": ["..."],
  "assets": ["..."]
}
```

`results`, `items` e `assets` são equivalentes. `peak_frame_ms` é derivado do
pico do áudio e alimenta o alinhamento de SFX no `vf-audio`.

## Enum fail-closed e cooldown

- `strict_enum=true` (default): qualquer `required_tags` fora do catálogo
  retorna erro `invalid_enum_tag` (exit code diferente de zero no CLI). O
  `fix_hint` orienta a consultar `catalog-enum` para ver as tags permitidas.
- `required_tags` vazio não é validado contra o Enum; `prefer_tags` são só
  priorização.
- Cooldown (`apply_cooldown_policy`): IDs em `recent_used_ids` (últimos
  `cooldown_window`) são bloqueados. Se o pool aprovado do tipo for menor ou
  igual à janela, a política relaxa e sinaliza `cooldown_relaxed=true`.
- `record-use` registra `use_count`/`last_used_at` para alimentar
  `recent_used_ids` nas próximas buscas. `vf-broll` e `vf-audio` consultam o
  Vault via CLI JSON e chamam `record-use` automaticamente após aplicar itens
  com `vault_asset_id`.

## Integração com os workers

- `vf-broll search --source-mode vault_first|vault_only --vault-data-dir data`
  retorna candidatos `vault-<id>` com `local_path` e créditos; `apply` registra
  uso. Em `vault_first`, `allow_external_fallback` resolve para `True` por
  padrão e aciona a cascata externa quando o Vault está vazio/indisponível,
  abaixo de `min_score` ou retorna menos que `limit`, emitindo
  `broll_vault_fallback_to_external` ou
  `broll_vault_unavailable_fallback_external`; `vault_only` ou
  `allow_external_fallback=False` nunca fazem HTTP.
- `vf-audio search --kind sfx|music --source-mode vault_only --vault-data-dir data`
  retorna candidatos com `peak_frame_ms`; `apply` usa esse pico para alinhar
  `at_sec` ao evento visual e registra uso. O áudio mantém `vault_only` e
  `allow_external_fallback=False` por padrão; fallback externo é opt-in via
  `--allow-external-fallback`/`--audio-allow-external-fallback`.
- `vf-planner` consulta o Enum do Vault em `video` e `image`, mescla os
  candidatos por score em cada janela com `PlannerCandidate.media_type` e
  expõe `PlannerBrief.broll_external_fallback_available`. `BrollIntent` com
  `source="vault_tags"` aceita `query` mesmo sem tags; ambos vazios falham com
  `empty_broll_query_and_tags`.
- `vf-mograph render-card`/`render-site3d` geram `AssetTimingMeta` com
  `peak_frame_ms` e `duration_ms` para sincronização dos SFX; o sidecar
  `<arquivo>.webm.manifest.json` é preservado por `vf-mograph apply` em
  `AssetEntry.meta["timing"]` e `manifest.meta["asset_timings"]`.
- `vf-mograph` é a fonte única de cards, schemas e templates HTML built-in do
  `vf-vault` via `render_bridge` (CLI JSON com cache em memória e falha fechada
  `mograph_unavailable`); o Vault não possui `render/templates/` local e usa
  `default_alpha_format="webm"`.
- A exportação de roteiro do Vault é `export-plan-json`
  (`POST /api/export/kdenlive-plan`), gerando JSON determinístico compatível
  com Kdenlive/`vf_core.edit_plan`; não existe exportador FCPXML.
- `vf-core` exporta `VaultEnumCatalog`; `vf-orchestrator` oferece
  `vf-studio catalog-enum --data-dir data`.
