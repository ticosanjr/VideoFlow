# VideoFlow 1.0.3

Monorepo modular para edição editorial automatizada com Kdenlive-first
(`2b`, sem MP4 intermediário por padrão): decupagem por dois motores
intercambiáveis, planejamento editorial validado por `vf-planner`
(`RecipeSpec` + `EditPlan` + Golden Set), Asset Vault com busca semântica e
Enum fechado para LLMs, MoGraph HTML em WebM VP9 Alpha, B-roll, áudio com
ducking/SFX, legendas nativas `.ass`, Shorts `9:16` e orquestração em CLI JSON.

## Instalação rápida (Windows)

1. Extraia o ZIP de release (`releases/videoflow-studio-v1.0.3-windows.zip`).
2. Execute `instalar_videoflow.bat` (duplo clique) na raiz extraída:
   - instala/valida `uv`;
   - encerra MCPs antigos e libera a porta `64011`;
   - importa chaves legadas de `Legado/VF_Studio/.env` para `~/.vf-studio/.env` sem sobrescrever chaves existentes;
   - verifica/instala FFmpeg e ffprobe via winget;
   - sincroniza os 11 pacotes (incluindo `vf-planner`), instala Playwright Chromium e cria `TesteRapido/` com MCPs e comandos `/teste-completo` e `/testar-vf-decupp` (`.opencode/commands/` + espelho `.opencode/command/`).
3. Para preparar outra pasta de edição (com `opencode.json` local e guias):

```bat
preparar_pasta_videoflow.bat "C:\Edicao\MeuProjeto" --profile all
```

A instalação leve (sem extras pesados `ai`, `align`, `asr`, `matte`, `vision`)
pode ser feita com `videoflow.bat install-lite` ou
`instalar_videoflow.bat --lite`.

## Teste Real em 3 Passos (Windows)

```bat
videoflow.bat doctor
videoflow.bat vault-ui
videoflow.bat run "C:\Edicao\video.mp4" --output-dir "C:\Edicao\saida"
```

1. `doctor` valida FFmpeg/ffprobe, `melt`, NVENC, Playwright, os dois motores de
   decupagem e as contagens de assets aprovados no Vault (com avisos e
   `fix_hints` acionáveis).
2. `vault-ui` abre a curadoria local em `http://127.0.0.1:64011` para aprovar
   vídeos, imagens, SFX e músicas no Vault.
3. `run` executa o pipeline em 1 comando e grava `.kdenlive` validado,
   `dashboard.html` e `run_summary.json` com tempos, contagens e warnings na
   pasta de saída. O padrão segue Kdenlive-first (sem `.mp4`); use
   `--render-mode preview` para rascunho via `melt` ou `--decup-engine ab`
   para comparar `vf_cut` e `vf_decup` lado a lado.

## Uso diário (`videoflow.bat`)

| Comando | Função |
| --- | --- |
| `videoflow.bat install [--lite]` | Instalação completa (pacotes, Chromium, `TesteRapido/`, health) |
| `videoflow.bat install-lite` | Instalação sem extras CUDA/SigLIP pesados |
| `videoflow.bat prepare <pasta> [--profile ...]` | Prepara pasta de edição e MCPs locais |
| `videoflow.bat test-quick` | Prepara/atualiza `TesteRapido/` e roda health offline |
| `videoflow.bat test-showcase [args]` | Executa o showcase dual (`vf-cut` + `vf-decup`) em `TesteRapido/`; use `--synthetic` para mídia determinística |
| `videoflow.bat run <video> [args]` | Executa o pipeline em 1 comando (`--output-dir`, `--decup-engine vf_cut\|vf_decup\|ab`, `--render-mode preview\|none`) |
| `videoflow.bat doctor` | Diagnóstico consolidado de ambiente, Vault e ambos os motores de decupagem (JSON + `fix_hints`) |
| `videoflow.bat apis` | Assistente de chaves de API (`tools/configure_apis.py`) |
| `videoflow.bat configure-apis [args]` | Atalho CLI para `tools/configure_apis.py` (ex.: `--import-legacy-auto`) |
| `videoflow.bat vault-import [args]` | Importa em lote pastas locais ou `~/.vf-studio/approved/` para o Vault (`vf-vault import-dir`) |
| `videoflow.bat vault-ui` | Sobe a UI local do Vault em `http://127.0.0.1:64011` |
| `videoflow.bat vault-stop` | Libera a porta `64011` |
| `videoflow.bat repomix` | Gera os 4 arquivos Repomix versionados em `releases/` |
| `videoflow.bat release [--verify-zip]` | Gera o ZIP Windows + `releases/SHA256SUMS.txt` |

Também é possível executar os fluxos diretamente:

```bash
uv run --project packages/vf-orchestrator vf-studio run video.mp4 --output-dir saida
uv run --project packages/vf-orchestrator vf-studio compare-decup video.mp4 --output-dir cmp
uv run --project packages/vf-core python tools/vf_studio_setup.py health

# Showcase dual completo (offline, zero melt)
uv run --project packages/vf-orchestrator python tools/run_full_showcase.py \
  --dir TesteRapido --synthetic
```

O showcase grava `TesteRapido/showcase_out/vf_cut/<stem>_vf_cut_final.kdenlive`,
`TesteRapido/showcase_out/vf_decup/<stem>_vf_decup_final.kdenlive`,
`decup_comparison.html`, `decup_comparison.json`, `showcase_report.json`,
`showcase_edit_plan_seed.json`, `golden_reference.json`, `dashboard.html`
(topo e `_dados/relatorios/dashboard.html`), `YOUTUBE_UPLOAD.md`, `CREDITS.md`,
`final_validation_report.json`, `thumbnails_sheet.png` e os Shorts atuais e
legados. Os 7 projetos finais ficam publicados diretamente em
`<showcase_out>/kdenlive/` com nomes autoexplicativos e sidecars `.ass`:
`01_longo_vf_cut_completo_16x9.kdenlive`,
`02_longo_vf_decup_completo_16x9.kdenlive`,
`03_short_derivado_longo_9x16.kdenlive`,
`04_short_standalone_9x16.kdenlive`,
`05_short_01_full_face_9x16.kdenlive`,
`06_short_02_split_screen_9x16.kdenlive` e
`07_short_03_screen_speaker_split_9x16.kdenlive` (mais os `.kdenlive.ass`). O
Short derivado recebe múltiplos `bottom_media_paths` dos B-rolls 1080p do
showcase; as fixtures sintéticas (`tools/generate_showcase_fixtures.py`) geram
3 B-rolls de vídeo `1920x1080` com `>= 5.0 s`, 3 fotos distintas `1920x1080`
e SFX/música, todos ingeridos no Vault como `approved` com o mesmo `data_dir`
dos workers.

O cache de decupagem fica **ativo por padrão** em
`<showcase_out>/_decup_cache` (precedência: `--decup-cache-dir` >
`VF_STUDIO_VIDEO_CACHE_DIR` > default) e é preservado entre execuções; o
relatório registra `decup_origin` por motor (`native` | `cache` |
`pre_revised`), sempre fora de `warnings`. Flags úteis:
`--auto-approve-clean`, `--decup-cache-dir <dir>`, `--keep-out`,
`--cut-job-state <path>` e `--decup-job-state <path>`.

Transparência no `showcase_report.json`, nos dashboards HTML e no console:
`composite_status` no topo é `PASS` (`pipeline_ok=True`,
`all_gates_passed=True`), `PASS_COM_ALERTA_GOLDEN` (`pipeline_ok=True`,
`all_gates_passed=False`, com `golden_failure_reasons` no topo) ou `FAIL`
(`pipeline_ok=False`). Em `decup_needs_review`, console e JSON imprimem o
`review_summary` acionável (contagens de pendências incluindo
`dead_silences_count`, top clipes pendentes e caminhos de `cut_plan.json`,
`verify_report.json` e `verify_script.md`). O relatório também traz
`pipeline_ok`, `golden_passed`, `all_gates_passed`, `ok`, `melt_executed:
false`, `missing_effects: []`, `engines_validated`, `shorts_validation`,
`planner_mode_used` (`llm_api` ou `explicit_plan`) e `outputs` (com
`kdenlive_dir`, `kdenlive_files`, `golden_reference`, `edit_plan_seed`,
`benchmark_html` e entregáveis legados). O `melt` nunca é chamado por padrão:
`thumbnails_sheet.png` é extraído via FFmpeg e `qa_contact_sheet.png` é
best-effort quando `melt` existe; sem `melt`, o aviso explícito
`qa_contact_sheet_skipped:melt_not_found` não quebra `.kdenlive`, thumbnails,
`YOUTUBE_UPLOAD.md` nem dashboard. O showcase tenta `vf-decup` nativamente
primeiro e só usa o seed derivado do `vf-cut` quando o motor retorna
`aligner_unavailable`, registrando `execution_mode` (`native` ou
`seeded_fallback_aligner_unavailable`) no relatório e no comparativo.

## Arquitetura de pastas

```text
packages/        # 11 pacotes isolados (workspace uv)
  vf-core/       # contratos, EditPlan/RecipeSpec, Golden Set, envelope Kdenlive, validação, perfis/temas, decup_protocol, cli_bridge
  vf-cut/        # motor de decupagem Clip-first / Silence-first
  vf-decup/      # motor de decupagem Word-Atomic
  vf-vault/      # Asset Vault local (SQLite), packs, busca e Enum fechado
  vf-planner/    # PlannerBrief/EditPlan via LLM OpenAI-compatible ou brief_only + validação fail-closed
  vf-mograph/    # cards HTML -> WebM VP9 Alpha, camera_fx, site_3d, templates
  vf-broll/      # busca/aplicação de B-roll (vídeo/imagem, Ken Burns) em V2
  vf-audio/      # diálogo normalizado A1, música ducked A3, SFX A2
  vf-captions/   # legendas nativas .ass (.kdenlive.ass) e SRT
  vf-shorts/     # Shorts 9:16 derivados e verticais
  vf-orchestrator/ # vf-studio / vf-studio-mcp (estágios, lote, multi-source, compare-decup)
tools/           # setup, chaves de API, assets e showcase
scripts/         # free_port, pack_repomix, build_release
recipes/         # 15 receitas de edição em Markdown
channels/        # 8 perfis de canal (ChannelProfile) + default embutido
themes/          # 2 temas de marca (BrandTheme) + default embutido
docs/            # documentação técnica detalhada
tests/           # testes transversais (fronteiras, setup/bats, repomix/release)
TesteRapido/     # pasta criada pelo instalador (mídia, vault_seed, opencode.json)
Legado/          # referência histórica SOMENTE LEITURA (fora de Git/Repomix/Release)
```

## Módulos e binários

| Pacote | Binário principal | Papel |
| --- | --- | --- |
| `vf-core` | `vf-core` | Contratos e utilitários compartilhados; único import interno permitido |
| `vf-cut` | `vf-cut` / `vf-cut-mcp` | Decupagem por clipes e silêncios |
| `vf-decup` | `vf-decup` / `vf-decup-mcp` | Decupagem word-atomic com alinhador MMS |
| `vf-vault` | `vf-vault` / `vf-vault-mcp` | Vault de mídia, packs iniciais e consulta JSON |
| `vf-planner` | `vf-planner` / `vf-planner-mcp` | Planejamento editorial (`PlannerBrief`/`edit_plan.json`) validado contra `RecipeSpec` e `VaultEnumCatalog` |
| `vf-mograph` | `vf-mograph` / `vf-mograph-mcp` | Cards e templates em WebM VP9 Alpha; câmera V1 |
| `vf-broll` | `vf-broll` / `vf-broll-mcp` | B-roll e Ken Burns na V2 |
| `vf-audio` | `vf-audio` / `vf-audio-mcp` | Normalização de voz, música com ducking e SFX |
| `vf-captions` | `vf-captions` / `vf-captions-mcp` | Legendas `.ass` nativas e smart |
| `vf-shorts` | `vf-shorts` / `vf-shorts-mcp` | Shorts `9:16` |
| `vf-orchestrator` | `vf-studio` / `vf-studio-mcp` | Orquestração dos estágios e MCP agregado |

Regras completas de fronteiras e contratos: [ARCHITECTURE.md](ARCHITECTURE.md).

## Pipeline e multi-vídeo

O orquestrador executa por padrão:

```text
decup -> plan -> broll -> mograph -> audio -> captions -> finalize
```

O estágio `plan` gera `_dados/state/edit_plan.json` com `vf-planner` (`llm_api`)
ou valida um plano determinístico explícito (`--planner-mode explicit_plan
--edit-plan plano.json`) contra `RecipeSpec` + `VaultEnumCatalog` + timestamps
reais da decupagem. As receitas em `recipes/*.md` carregam um bloco
`recipe_spec:json` estruturado (`RecipeSpec`), e `golden_reference.json` +
`vf-core compare-decup/--golden-json` produzem o Golden Set lado a lado.
`shorts` é opcional (`--stages ...,shorts`). Os modos disponíveis são:

```bash
# Um vídeo (single)
uv run --project packages/vf-orchestrator vf-studio run video.mp4 --output-dir out

# Lote independente (cada item falha isoladamente)
uv run --project packages/vf-orchestrator vf-studio batch a.mp4 b.mp4 --output-dir lote

# Multi-fonte com papéis e PiP do narrador
uv run --project packages/vf-orchestrator vf-studio run alvo.mp4 --mode multi_source \
  --a-roll host.mp4 --b-roll-source pool.mp4 --audio-narrator voz.wav \
  --narrator-pip --narrator-pip-corner top_right --output-dir multi

# Planejamento validado (edit_plan.json) com receita estruturada
uv run --project packages/vf-orchestrator vf-studio run video.mp4 --output-dir out \
  --recipe-slug teste_completo --planner-mode explicit_plan --edit-plan plan.json
uv run --project packages/vf-orchestrator vf-studio run video.mp4 --output-dir out \
  --recipe-slug teste_completo --plan-only

# Comparação lado a lado dos dois motores de decupagem (Golden Set opcional)
uv run --project packages/vf-orchestrator vf-studio compare-decup video.mp4 \
  --output-dir cmp --decup-profile balanced --golden-json golden_reference.json
```

**B-roll Vault-first com fallback de APIs:** o orquestrador usa
`source_mode="vault_first"` e `allow_external_fallback=True` por padrão para
B-roll. O Vault é consultado primeiro; se estiver vazio/indisponível, se o
melhor score ficar abaixo de `min_score` ou se retornar menos que `limit`, a
busca completa com as APIs configuradas em `~/.vf-studio/.env`/`.env`
registrando `broll_vault_fallback_to_external` ou
`broll_vault_unavailable_fallback_external`. `vault_only`,
`--no-external-fallback` ou `allow_external_fallback=False` nunca fazem HTTP.
O `vf-audio` permanece `vault_only`/`allow_external_fallback=False` por padrão,
com fallback externo apenas opt-in via `--audio-allow-external-fallback`.

**Planner com shortlist `video` + `image`:** o `vf-planner` consulta o Enum do
Vault para os dois tipos de mídia, mescla os candidatos por score em cada
janela e expõe `media_type` em `PlannerCandidate` e
`broll_external_fallback_available` no `PlannerBrief`. Intenções
`source="vault_tags"` aceitam `query` mesmo com `required_tags=[]`; query e
tags vazias juntas falham com `empty_broll_query_and_tags`.

**PiP automático e `b_roll_source` fatiado:** todo B-roll aprovado com
`meta["pip_narrator"] = True` sintetiza automaticamente clipes V3 sincronizados
em `vf_core.envelope.compile_envelope_kdenlive` via
`map_edited_window_to_source` (inclusive quando há corte de decupagem no meio
do B-roll), com `source_in_frame` exato, `pip_source_path` auxiliar opcional e
supressão em `hide_v1`. Em `multi_source` com vários arquivos `b_roll_source`,
o orquestrador probeia a duração real, alterna as fontes em round-robin e
distribui `source_in_sec` distintos dentro da janela configurada; o envelope
de SFX sincroniza 1:1 por `event_asset_id`/`peak_frame_ms`.

Detalhes de papéis, envelope, safe areas e cache: [ARCHITECTURE.md](ARCHITECTURE.md)
e [docs/DECUP_ENGINES.md](docs/DECUP_ENGINES.md). A decupagem pode ser escolhida
por `--decup-engine vf_cut|vf_decup` e `--decup-profile
conservative|balanced|aggressive`, ou herdada do `ChannelProfile`.

## Asset Vault e Enum fechado

O Vault guarda mídia aprovada em SQLite local (`data/` por padrão) e expõe um
catálogo fechado para consultas de LLM/agentes:

```bash
uv run --project packages/vf-vault vf-vault seed-sfx --no-embed --data-dir data --json
uv run --project packages/vf-vault vf-vault seed-music --no-embed --data-dir data --json
uv run --project packages/vf-vault vf-vault ingest-image foto.png --approve --no-embed --data-dir data
uv run --project packages/vf-vault vf-vault catalog-enum --data-dir data
uv run --project packages/vf-vault vf-vault query-json --data-dir data \
  --request-json request.json --no-embed
```

`catalog-enum` devolve `VaultEnumCatalog` (`tags_by_type`, `labels`,
`audio_ids`, `updated_at_utc`). `query-json` valida tags/IDs contra esse Enum
(`strict_enum=true` por padrão), aplica cooldown sobre `recent_used_ids` e
retorna `peak_frame_ms` para alinhamento de SFX. O uso é registrado com
`record-use`. O `vf-vault` não mantém cópia local de templates HTML: catálogo de
cards, schemas e templates built-in vêm do `vf-mograph` via CLI JSON
(`render_bridge`, fail-closed `mograph_unavailable`), o alpha padrão é WebM VP9
(`default_alpha_format="webm"`) e a exportação de roteiro é o plano JSON
compatível com Kdenlive (`export-plan-json` / `/api/export/kdenlive-plan`, sem
exportador FCPXML). Documentação completa: [docs/VAULT_E_ENUM.md](docs/VAULT_E_ENUM.md).

Para popular o Vault em lote a partir de pastas locais (vídeos, imagens, SFX e
músicas) ou da mídia aprovada em `~/.vf-studio/approved/`:

```bat
videoflow.bat vault-import --from-approved --auto-approve
videoflow.bat vault-import --videos "C:\midia\videos" --images "C:\midia\imagens" --sfx "C:\midia\sfx" --music "C:\midia\musicas" --tags tema:meu-canal --auto-approve
```

A importação é idempotente por SHA-256 (`imported`/`reused`/`errors`), ignora
ocultos, `.tmp` e arquivos vazios e, com `--auto-approve`, publica os assets
imediatamente no `catalog-enum`.

### Revisão automática da decupagem (`review_checklist.md`)

Ao persistir um plano com pendências (`residual_repetitions`,
`heard_repetitions`/`verify_summary`, `destructive_drop_warnings` ou
`broken_continuity_warnings`), `vf-cut` e `vf-decup` gravam atomicamente em
`work_dir`:

- `review_checklist.md`: tabela com `clip_id`/`segment_id`, tipo, relógios
  `edit_sec` e `source_sec` em `MM:SS.ss`, texto e comando pronto (incluindo
  `@arquivo.json`);
- `review_patch_template.json` (`vf-cut`) ou `review_discard_template.json`
  (`vf-decup`): JSON UTF-8 complementar para edição e passagem via
  `'@arquivo.json'` no PowerShell.

Planos limpos geram apenas o status limpo, sem template vazio. O caminho
`review_checklist.md` também aparece em
`DecupResult.review_summary["artifacts"]["review_checklist_path"]`.

### Caches de desempenho

- `probe_media` usa cache em memória por `(path, size, mtime)` (FIFO 512) e
  `compute_video_fingerprint` combina cache em memória com sidecar atômico
  `_fingerprints.json`, respeitando `VF_STUDIO_DISABLE_SHARED_CACHE=1`.
- O `vf-mograph` reutiliza uma sessão Playwright compartilhada (`reuse_render_browser`/`current_render_browser`) sem abrir navegador em cache hits.
- Camas musicais curtas (`< 30 s`, `loop=True`) em timelines `>= 60 s` são
  pré-montadas em WAV tiled contínuo (`>= 60 s`, crossfade de 0.15 s) no
  `vf-audio`, reduzindo drasticamente as entradas `<entry>`/`<filter>` no
  `.kdenlive`.

## Teste rápido e receitas

- `videoflow.bat test-quick` prepara `TesteRapido/` com `opencode.json`,
  `AGENTS.md`, `MCP_GUIDES/`, `.opencode/commands/` (espelho em
  `.opencode/command/`, incluindo `teste-completo.md` e `testar-vf-decup.md`)
  e `vault_seed/`.
- `videoflow.bat test-showcase --synthetic` roda o teste completo dual
  (`vf-cut` + `vf-decup`) com Golden Set, `decup_comparison.html`, 7
  `.kdenlive` em `<showcase_out>/kdenlive/`, Shorts atuais/legados e
  entregáveis de QA/release, sem `melt`. Com um vídeo real na raiz e sem
  `golden_reference.json`, o comparativo usa `golden_mode="auto_baseline"`.
- `docs/DECUP_ENGINES.md` documenta o cache ASR compartilhado
  (`<video_cache>/asr_shared/asr_<model>_<lang>.json`), `update_mode="merge"`,
  o loop de convergência pós-verify, `discard_range_suggestion` de
  `dead_silences` e o status tripartido `ok` / `ok_with_advisories` /
  `needs_review`.
- As 15 receitas ficam em `recipes/` (por exemplo `recipes/teste_completo.md`,
  `recipes/youtube.md`, `recipes/shorts.md`, `recipes/testar_vf_decup.md`). No
  OpenCode, use os comandos `/teste-completo` ou `/testar-vf-decup` ou peça o
  fluxo desejado.
- O padrão é Kdenlive-first: nada de `.mp4` automático. Renderização via
  `melt` é sempre opt-in (`--render-melt` ou comando explícito de render).

## Qualidade, testes, Repomix e release

```bash
# Lint global
uv run ruff check packages scripts tools tests

# Camadas oficiais de teste (smoke e core)
uv run python scripts/run_tests.py smoke
uv run python scripts/run_tests.py core

# Testes transversais e do núcleo diretamente
uv run pytest -q tests/ packages/vf-core/tests/test_edit_plan_and_recipes.py \
  packages/vf-core/tests/test_golden_benchmark_and_html.py
uv run --project packages/vf-planner pytest packages/vf-planner/tests -q
uv run --project packages/vf-orchestrator pytest packages/vf-orchestrator/tests -q

# Gera os 4 repomixes versionados em releases/ (sem Legado/)
uv run --project packages/vf-core python scripts/pack_repomix.py

# Fluxo completo de release: incrementa a versão automaticamente (patch),
# sincroniza versões/manifests/docs, gera os 4 Repomixes, valida, empacota o
# ZIP Windows, verifica SHA-256, faz commit/tag/push e publica um GitHub
# Release NOVO (Latest) com ZIP + 4 Repomixes + SHA256SUMS.txt
uv run --project packages/vf-core python scripts/build_release.py --verify-zip
# Opcional: --bump minor|major para subir versão menor/maior

# Build local sem publicar nem fazer push (não incrementa versão):
uv run --project packages/vf-core python scripts/build_release.py \
  --verify-zip --no-publish-github --no-git-push --bump none
```

Por padrão o `scripts/build_release.py` executa o release completo: incrementa
a versão (`patch` padrão; `--bump minor|major` sob demanda), atualiza todas as
referências de versão, roda `pack_repomix.py`, valida lint/testes, gera o ZIP
Windows e `SHA256SUMS.txt`, faz commit, cria a tag anotada `v<versão>`, envia
branch e tag para `origin` e cria um **novo** GitHub Release `v<versão>` via
`gh` (ZIP + 4 Repomixes + `SHA256SUMS.txt`, marcado como **Latest**). Tags e
releases existentes nunca são reutilizados; cada release sobe a versão. Em
falha de validação, `git`, `repomix` ou `gh`, o comando retorna exit code `1`
fail-closed.

Os arquivos gerados usam a versão de `pyproject.toml` (`1.0.3`):

- `releases/repomix-videoflow-v1.0.3.md` (consolidado);
- `releases/repomix-videoflow-v1.0.3-src.md` (src/docs/contratos);
- `releases/repomix-videoflow-v1.0.3-src-core-decup.md` (inclui `vf-planner`);
- `releases/repomix-videoflow-v1.0.3-src-media-vault.md`;
- `releases/videoflow-studio-v1.0.3-windows.zip`;
- `releases/SHA256SUMS.txt`.

`Legado/`, `.venv/`, `.git/`, caches, `.env` real, `TesteRapido/`, artefatos de
`releases/` e os caminhos proibidos `vf-vault/.../render/templates/` e
`pipeline/export.py` (FCPXML) nunca entram no ZIP nem nos Repomix. O ZIP exige
`packages/vf-planner` (com README), `packages/vf-vault/AGENTS.md`,
`docs/MIDIA_APROVADA.md` e `recipes/testar_vf_decup.md`, e falha fechado se
faltarem. Os `.bat` são normalizados em CRLF no empacotamento. Configs:
`repomix.config.json`, `repomix.src.config.json`,
`repomix.src-core-decup.config.json` e `repomix.src-media-vault.config.json`.

## Variáveis de ambiente úteis

| Variável | Uso |
| --- | --- |
| `VF_STUDIO_VIDEO_CACHE_DIR` | Raiz do cache compartilhado por fingerprint de vídeo (`vf-cut`/`vf-decup`/orquestrador); no showcase equivale a `--decup-cache-dir <dir>` |
| `HF_HUB_DISABLE_SYMLINKS_WARNING=1` | Silencia avisos de symlink do cache Hugging Face no Windows (definido pelos `.bat` quando ausente) |
| `UV_LINK_MODE=copy` | Evita avisos de hardlink/symlink do `uv` em volumes Windows (definido pelos `.bat` quando ausente) |
| `VF_STUDIO_DISABLE_SHARED_CACHE=1` | Desliga o reuso de `_vf_cache` e do cache ASR compartilhado entre motores (`asr_shared/`) |

No PowerShell: `$env:VF_STUDIO_VIDEO_CACHE_DIR = "C:\cache\videoflow"`; para
JSON inline em CLI use `'@arquivo.json'` (aspas simples protegem o `@`).

## Chaves de API e mídia local

Copie `.env.example` para `.env` ou rode `videoflow.bat apis` (ou
`videoflow.bat configure-apis`) (o assistente grava em `~/.vf-studio/.env` e
espelha no `.env` local existente). Use
`configure_apis.py --import-legacy-auto` (ou
`videoflow.bat configure-apis --import-legacy-auto`) para detectar
`Legado/VF_Studio/.env` e `Legado/BRolling/.env` e importar apenas chaves
conhecidas ausentes/vazias, nunca sobrescrevendo valores existentes e nunca
imprimindo segredos. Nenhuma chave é impressa por completo. Sem chaves, os
provedores keyless e as pastas locais aprovadas continuam funcionando; o
B-roll usa `vault_first` com fallback às APIs configuradas (`--no-external-broll`
desliga HTTP e `--ingest-external-to-vault` alimenta o Vault em best-effort).
Guia completo: [docs/APIS_E_CHAVES.md](docs/APIS_E_CHAVES.md).

## Documentação

- [ARCHITECTURE.md](ARCHITECTURE.md) — camadas, fronteiras, contratos e fluxo.
- [AGENTS.md](AGENTS.md) — guia operacional para agentes OpenCode.
- [docs/APIS_E_CHAVES.md](docs/APIS_E_CHAVES.md) — chaves e provedores.
- [docs/CHANNELS.md](docs/CHANNELS.md) — perfis de canal.
- [docs/THEMES.md](docs/THEMES.md) — temas de marca.
- [docs/VAULT_E_ENUM.md](docs/VAULT_E_ENUM.md) — Vault e Enum fechado.
- [docs/DECUP_ENGINES.md](docs/DECUP_ENGINES.md) — `vf-cut` vs `vf-decup`.
- [docs/MIDIA_APROVADA.md](docs/MIDIA_APROVADA.md) — mídia aprovada local vs `vf-vault`.
- [packages/vf-planner/README.md](packages/vf-planner/README.md) — CLI/MCP e contratos do planejador.
