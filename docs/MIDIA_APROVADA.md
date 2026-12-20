# Mídia aprovada local (`~/.vf-studio/approved/`)

O `vf-vault` é a fonte curada primária do VideoFlow: catálogo fechado
(`VaultEnumCatalog`), tags/IDs de áudio e histórico de uso sustentam as
buscas `vault-only`/`vault-first` de `vf-broll` e `vf-audio`.

As pastas locais aprovadas abaixo são bibliotecas curadas pelo editor
para complementar ou substituir o catálogo em buscas locais, sem baixar
mídia da internet a cada projeto:

```text
~/.vf-studio/approved/
├── sfx/      # efeitos curtos (.wav/.mp3/.ogg/.flac/.m4a/.opus)
├── music/    # trilhas (.wav/.mp3/.ogg/.flac/.m4a/.opus)
└── broll/    # vídeos (.mp4/.mkv/.webm/.mov) e imagens (.png/.jpg/.jpeg/.webp)
```

## Resolução e precedência

A pasta de cada kind é resolvida em `vf_core.approved_media.resolve_approved_dir`:

1. `approved_dir` explícito (parâmetro de buscas/MCPs);
2. `$VF_STUDIO_APPROVED_DIR/<kind>` (variável de ambiente);
3. `<pasta do projeto>/approved/<kind>` (se existir);
4. `~/.vf-studio/approved/<kind>` (default persistente por usuário).

No `vf-broll`, o perfil do canal pode apontar uma pasta própria via
`ChannelProfile.local_broll_dir` (alta precedência sobre o default).
A listagem é determinística, ignora arquivos ocultos, restos `.tmp` e
arquivos de 0 byte.

## Relação com o `vf-vault`

- O `vf-vault` permanece prioritário na curadoria e no enum fechado de
  tags/áudio; IDs e tags de áudio continuam vindo do catálogo do Vault.
- As pastas aprovadas locais entram conforme o `source_mode` da busca
  (`vault_first`/`vault_only`/`local`): em `vault-only`, nada fora do
  Vault é usado; em `vault-first`, o Vault é consultado primeiro e a
  biblioteca local aprovada cobre lacunas quando permitida, com fallback
  externo automático para APIs configuradas em `~/.vf-studio/.env`/`.env`
  quando o Vault não atende (desligável com `--no-external-fallback`).
- Em `vf-audio`, a pasta aprovada não-vazia evita HTTP e ranqueia por
  nome/subpasta (`provider="approved"`, `license="local_curated"`).
- Em `vf-broll`, os aprovados locais entram como candidatos locais e
  podem ser complementados online quando a política permitir.

## Operação

- Coloque arquivos já revisados nas pastas acima (subpastas são
  bem-vindas e contam no match por nome).
- Nada é baixado implicitamente para essas pastas; downloads novos
  continuam indo para os pools compartilhados de cada pacote.
- Para estruturar as pastas e baixar o modelo de matte (opt-in, nunca
  automático), use `baixar_assets.bat` na raiz do bundle ou
  `uv run --project vf-core python tools/fetch_assets.py`:
  `--init-approved` cria as três pastas com `LEIA-ME.txt`, `--status`
  mostra contagens e o cache do `u2net_human_seg.onnx`, e
  `--fetch-matte` baixa o modelo explicitamente.
