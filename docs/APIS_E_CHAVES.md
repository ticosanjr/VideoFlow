# APIs e chaves

Guia prático para configurar as chaves gratuitas dos provedores de mídia do
VideoFlow Studio. O jeito mais rápido é rodar o assistente:

```bat
videoflow.bat apis
```

O assistente mostra as 6 APIs com status mascarado (`[OK abcd...wxyz]` ou
`[VAZIA]`), pode abrir a página de cada API, testar a autenticação e gravar a
chave em `~/.vf-studio/.env` (persistente entre atualizações, espelhando no
`.env` local do workspace quando ele já existe). O valor completo nunca é
impresso em stdout/stderr nem gravado em `opencode.json`.

Também há modo CLI:

```bash
uv run --project packages/vf-core python tools/configure_apis.py --status
uv run --project packages/vf-core python tools/configure_apis.py --set PIXABAY_API_KEY=sua-chave
uv run --project packages/vf-core python tools/configure_apis.py --test pixabay
uv run --project packages/vf-core python tools/configure_apis.py --unset PIXABAY_API_KEY
uv run --project packages/vf-core python tools/configure_apis.py --open unsplash
```

Use `--env-file <caminho>` para operar estritamente em um arquivo isolado
(testes/scripts), sem ler nem gravar o persistente.

## Precedência de leitura

`vf_core.env.load_workspace_env` carrega o primeiro `.env` encontrado nas
pastas do workspace/projeto e completa variáveis ausentes ou vazias com
`~/.vf-studio/.env`. Variáveis já definidas no ambiente do processo têm
prioridade. O `.env` real está no `.gitignore` e nunca entra em Git, Repomix
ou ZIP de release; `.env.example` serve de modelo.

## Tabela das 6 APIs

| API | Variável | Uso | Licença | Limite grátis | Onde obter |
| --- | --- | --- | --- | --- | --- |
| Pixabay | `PIXABAY_API_KEY` | Fotos + vídeos | Pixabay Content License (sem atribuição) | 100 req/min | https://pixabay.com/api/docs/ |
| Coverr | `COVERR_API_KEY` | Vídeos + música | Coverr (atribuição recomendada) | 50 req/h | https://coverr.co/developers |
| Unsplash | `UNSPLASH_ACCESS_KEY` | Fotos | Unsplash (atribuir ao fotógrafo) | 50 req/h Demo | https://unsplash.com/developers |
| Pexels | `PEXELS_API_KEY` | Fotos + vídeos | Pexels License (sem atribuição) | 200 req/h | https://www.pexels.com/api/ |
| Freesound | `FREESOUND_API_KEY` | SFX + música | CC0/CC-BY conforme a faixa | Tier gratuito com chave | https://freesound.org/apiv2/apply/ |
| Jamendo | `JAMENDO_CLIENT_ID` | Música instrumental | Jamendo (atribuição quando CC-BY) | Tier gratuito com client_id | https://devportal.jamendo.com/ |

## Provedores keyless e mídia local

Sem nenhuma chave configurada o fluxo continua funcionando:

- `vf-broll`: provedores keyless (Openverse/Wikimedia), pastas locais
  aprovadas e `source_mode="vault_only"`/`"vault_first"` usando o `vf-vault`.
- `vf-audio`: provedores keyless + pastas locais aprovadas + Vault.
- `vf-vault`: packs iniciais sintéticos (`seed-sfx`, `seed-music`) e mídia
  ingerida localmente (`ingest-image`, `ingest-json`) funcionam 100% offline
  com `--no-embed`.

## Mídia aprovada local

Bibliotecas curadas pelo editor ficam em
`~/.vf-studio/approved/{sfx,music,broll}` (ou
`$VF_STUDIO_APPROVED_DIR/<kind>`, ou `approved/<kind>` no projeto). Use:

```bash
uv run --project packages/vf-core python tools/fetch_assets.py --init-approved
uv run --project packages/vf-core python tools/fetch_assets.py --status
```

`--fetch-matte` baixa explicitamente o modelo `u2net_human_seg.onnx` quando
o extra `[matte]` do `vf-mograph` for usado; nada é baixado implicitamente.

## Observações por provedor

- **Coverr**: no `vf-broll`, vídeos `is_ai=True` são descartados por padrão
  (`allow_ai_generated=False`); no `vf-audio`, faixas vocais são filtradas
  (`allow_vocals=False`).
- **Unsplash**: o download usa o `download_location` oficial para tracking.
- **Pexels**: a emissão de novas chaves pode estar pausada; chaves existentes
  continuam válidas.
- **Freesound/Jamendo**: confira a licença de cada faixa. CC0 dispensa
  crédito; CC-BY/BY-SA exigem atribuição e entram na busca apenas com
  `allow_attribution=True`. O `vf-core validate-project` gera `CREDITS.md`
  com criador, licença/versão e fonte de cada asset.
- Itens com licença NC/ND são rejeitados automaticamente.

## Exemplo de `.env`

Copie `.env.example` para `.env` (ou use `videoflow.bat apis`) e preencha só
o que tiver:

```ini
PIXABAY_API_KEY=
COVERR_API_KEY=
UNSPLASH_ACCESS_KEY=
PEXELS_API_KEY=
FREESOUND_API_KEY=
JAMENDO_CLIENT_ID=
DATA_DIR=data
VIDEO_ENCODER=auto
API_HOST=127.0.0.1
API_PORT=64011
```

Variáveis adicionais do Vault, render e login web estão documentadas em
`.env.example`.
