# Mídia aprovada local (`~/.vf-studio/approved/`)

Bibliotecas locais curadas pelo editor: mídia já revisada que os
`vf-broll` e `vf-audio` preferem (ou usam exclusivamente) em vez de
baixar da internet a cada projeto.

## Estrutura e resolução

```text
~/.vf-studio/approved/
├── sfx/      # efeitos curtos (.wav/.mp3/.ogg/.flac/.m4a/.opus)
├── music/    # trilhas (.wav/.mp3/.ogg/.flac/.m4a/.opus)
└── broll/    # vídeos (.mp4/.mkv/.webm/.mov) e imagens (.png/.jpg/.jpeg/.webp)
```

A pasta de cada kind é resolvida nesta precedência
(`vf_core.approved_media.resolve_approved_dir`):

1. `approved_dir` explícito (parâmetro das buscas/MCPs);
2. `$VF_STUDIO_APPROVED_DIR/<kind>` (variável de ambiente);
3. `<pasta do projeto>/approved/<kind>` (se existir);
4. `~/.vf-studio/approved/<kind>` (default persistente por usuário).

No `vf-broll`, o perfil do canal pode apontar uma pasta própria via
`ChannelProfile.local_broll_dir` (alta precedência sobre o default).

A listagem é determinística (ordenada) e ignora arquivos ocultos,
restos `.tmp` e arquivos de 0 byte.

## `source_mode` e regras default

Toda busca aceita `source_mode`:

- `"auto"` (default): usa os aprovados e só vai à rede quando
  necessário — com regras diferentes por pacote (abaixo);
- `"approved_only"`: somente a pasta local, zero HTTP (pasta vazia
  devolve `[]` + warning `approved_*_dir_empty`);
- `"online_only"`: ignora a pasta local por completo.

### `vf-audio` (SFX e música) — estrito

Pasta de aprovados **não-vazia ⇒ somente aprovados** (zero HTTP,
inclusive sem leitura do cache de busca online), ranqueados por
match de nome/subpasta com a query, `provider="approved"`,
`license="local_curated"`. Vazia ⇒ busca online normal. SFX online
de 3,5–12 s entram como candidatos adiados (`needs_peak_trim`): só
são baixados se faltarem candidatos curtos e são cortados na janela
do pico ao aplicar.

### `vf-broll` — aprovados primeiro, completa online

Todos os aprovados da pasta entram como candidatos (completando o
lote); no modo `auto`, o que faltar para atingir o `limit` é
completado online. Cada candidato carrega `provider`/`query` que
sobrevivem até os guias Kdenlive (`B-roll [provider] "query"`).

## Operação

- Coloque arquivos já revisados nas pastas acima (subpastas são
  bem-vindas e contam no match por nome).
- Nada é baixado implicitamente para essas pastas: downloads novos
  continuam indo para os pools compartilhados de cada pacote.
- Estruture as pastas e baixe o modelo do matte (opt-in, nunca
  automático) com `baixar_assets.bat` na raiz do bundle ou
  `uv run --project vf-core python tools/fetch_assets.py`:
  `--init-approved` cria as três pastas com `LEIA-ME.txt`,
  `--status` mostra contagens + cache do `u2net_human_seg.onnx` e
  `--fetch-matte` baixa o modelo explicitamente. Sem argumentos,
  o `baixar_assets.bat` cria as pastas e já abre a pasta de
  aprovados no Explorer (`--no-open` suprime a abertura).
