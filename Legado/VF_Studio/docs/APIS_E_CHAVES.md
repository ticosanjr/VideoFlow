# APIs e chaves — VF Studio

Guia prático para configurar as chaves gratuitas dos provedores de
mídia. O jeito mais rápido é rodar o assistente:

```bat
configurar_apis.bat
```

Ele mostra as 6 APIs com status mascarado (`[OK abcd...wxyz]` ou
`[VAZIA]`), abre a página de cada API se você quiser, salva a chave
em **`~/.vf-studio/.env`** (persistente entre atualizações e novas
pastas de versão do `vf-studio`; espelha no `.env` local do workspace
se ele já existir) e pode testar a autenticação na hora — **nunca**
imprime o valor completo de nenhuma chave. Pela linha de comando:

```bash
uv run --project <raiz>/vf-core python tools/configure_apis.py --status
uv run --project <raiz>/vf-core python tools/configure_apis.py --set PIXABAY_API_KEY=sua-chave
uv run --project <raiz>/vf-core python tools/configure_apis.py --test pixabay
uv run --project <raiz>/vf-core python tools/configure_apis.py --unset PIXABAY_API_KEY
```

Sem nenhuma chave configurada, tudo continua funcionando com os
provedores keyless (Openverse, Wikimedia, Archive, NASA) e pastas
locais curadas.

## Onde as chaves ficam (`~/.vf-studio/.env`)

- `configurar_apis.bat` (sem `--env-file`) **grava em
  `~/.vf-studio/.env`** e lê workspace + esse arquivo; as chaves
  sobrevivem a novas pastas/versões do bundle.
- Precedência de leitura: variável já definida no ambiente >
  `.env` local do workspace/projeto > `~/.vf-studio/.env` (o local
  vence; chaves ausentes são preenchidas do persistente).
- Com `--env-file <caminho>` explícito, o assistente usa
  **estritamente** esse arquivo (isolado, para testes/scripts),
  sem ler nem gravar o persistente.
- Nunca commite valores reais; o `.env` real está no `.gitignore`.

## Tabela das 6 APIs

| API | Variável | Uso | Licença | Limite grátis | Onde obter |
| --- | --- | --- | --- | --- | --- |
| Pixabay | `PIXABAY_API_KEY` | Fotos + vídeos | Pixabay Content License (sem atribuição) | 100 req/min | https://pixabay.com/api/docs/ |
| Coverr | `COVERR_API_KEY` | Vídeos + música | Coverr (atribuição recomendada) | 50 req/h | https://coverr.co/developers |
| Unsplash | `UNSPLASH_ACCESS_KEY` | Fotos | Unsplash (atribuir ao fotógrafo) | 50 req/h Demo (1.000/h Prod) | https://unsplash.com/developers |
| Pexels | `PEXELS_API_KEY` | Fotos + vídeos | Pexels License (sem atribuição) | 200 req/h | https://www.pexels.com/api/ |
| Freesound | `FREESOUND_API_KEY` | SFX + música | CC0/CC-BY conforme a faixa | Tier gratuito com chave | https://freesound.org/apiv2/apply/ |
| Jamendo | `JAMENDO_CLIENT_ID` | Música instrumental | Jamendo (atribuição quando CC-BY) | Tier gratuito com client_id | https://devportal.jamendo.com/ |

## Passo a passo por API

### Pixabay (`PIXABAY_API_KEY`)

1. Crie a conta em https://pixabay.com
2. Abra https://pixabay.com/api/docs/ e copie sua chave de API
3. Cole no assistente ou no `.env` como `PIXABAY_API_KEY=...`

### Coverr (`COVERR_API_KEY`)

1. Crie a conta em https://coverr.co
2. Abra https://coverr.co/developers e gere sua chave
3. Cole no assistente ou no `.env` como `COVERR_API_KEY=...`

No `vf-broll`, vídeos do Coverr com `is_ai=True` são descartados por
padrão (`allow_ai_generated=False`); na música do `vf-audio`, faixas
vocais são filtradas com `allow_vocals=False` (padrão).

### Unsplash (`UNSPLASH_ACCESS_KEY`)

1. Crie um app em https://unsplash.com/developers
2. Copie a **Access Key** na seção *Keys* do app
3. Cole no assistente ou no `.env` como `UNSPLASH_ACCESS_KEY=...`

O cadastro usa apenas o tier Demo (50 req/h); o download dispara o
tracking oficial `download_location` do Unsplash.

### Pexels (`PEXELS_API_KEY`)

1. A emissão de novas chaves pode estar pausada — se você já possui
   uma chave, ela continua valendo
2. Copie a chave gerada no painel em https://www.pexels.com/api/
3. Cole no assistente ou no `.env` como `PEXELS_API_KEY=...`

### Freesound (`FREESOUND_API_KEY`)

1. Crie a conta em https://freesound.org
2. Solicite a chave da API v2 em https://freesound.org/apiv2/apply/
3. Cole no assistente ou no `.env` como `FREESOUND_API_KEY=...`

Confira a licença de cada som na página de origem: CC0 não exige
crédito; CC-BY exige atribuição (o `CREDITS.md` do
`vf-core validate-project` monta a tabela para você).

### Jamendo (`JAMENDO_CLIENT_ID`)

1. Crie a conta em https://devportal.jamendo.com
2. Registre um aplicativo e copie o **Client Id**
3. Cole no assistente ou no `.env` como `JAMENDO_CLIENT_ID=...`

## Licenças e crédito no YouTube monetizado

- **CC0 / Public Domain / PDM**: uso livre, sem atribuição obrigatória.
- **CC-BY (e BY-SA)**: atribuição obrigatória — por isso as buscas só
  as aceitam com `allow_attribution=True`, e o `CREDITS.md` gerado na
  validação final lista criador, licença/versão e fonte de cada asset.
  Cole essa tabela na descrição do vídeo.
- **NC/ND**: rejeitadas automaticamente pelos provedores.
- **Unsplash**: atribuir ao fotógrafo (`user.name` + link da foto) é a
  prática recomendada pela licença; o bot do `vf-broll` já preenche
  criador e fonte no catálogo.
- **Coverr**: vídeos/músicas podem pedir atribuição conforme a página
  do item; o catálogo guarda criador e URL de origem para o crédito.
- Em caso de dúvida sobre um item específico, siga a licença da
  **página de origem** do asset (guardada em `source_url`).

## Exemplo pronto de `.env`

Copie `.env.example` para `.env` na raiz do workspace (ou rode o
`configurar_apis.bat`, que grava no persistente
`~/.vf-studio/.env`) e preencha só o que tiver:

```ini
# Pixabay — fotos e vídeos (100 req/min grátis)
PIXABAY_API_KEY=

# Coverr — vídeos e música (50 req/h grátis)
COVERR_API_KEY=

# Unsplash — fotos (50 req/h Demo)
UNSPLASH_ACCESS_KEY=

# Pexels — fotos e vídeos (se já possuir chave)
PEXELS_API_KEY=

# Freesound — SFX e música CC0/CC-BY
FREESOUND_API_KEY=

# Jamendo — música instrumental (client_id)
JAMENDO_CLIENT_ID=
```

O `.env` real está no `.gitignore` — nunca commite valores reais.
