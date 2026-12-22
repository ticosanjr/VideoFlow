# VideoFlow 1.0.5

Monorepo modular para edição editorial automatizada com Kdenlive-first
(`2b`, sem MP4 intermediário por padrão): decupagem por dois motores
intercambiáveis, planejamento editorial validado por `vf-planner`
(`RecipeSpec` + `EditPlan` + Golden Set), Asset Vault com busca semântica e
Enum fechado para LLMs, MoGraph HTML em WebM VP9 Alpha, B-roll, áudio com
ducking/SFX, legendas nativas `.ass`, Shorts `9:16` e orquestração em CLI JSON.

## Instalação rápida (Windows)

1. Extraia o ZIP de release (`releases/videoflow-studio-v1.0.5-windows.zip`).
2. Execute `instalar_videoflow.bat` (duplo clique) na raiz extraída. O instalador otimizado:
   - faz pré-check fail-fast de `uv`, `ffmpeg` e `ffprobe`;
   - importa chaves legadas de `Legado/VF_Studio/.env` e `Legado/BRolling/.env` para `~/.vf-studio/.env` sem sobrescrever chaves existentes (`configure_apis.py --import-legacy-auto`);
   - sincroniza o workspace uma única vez com `uv sync` e mantém o stamp idempotente `.venv\.vf_install_stamp` (hash SHA-256 de `pyproject.toml` + `packages/*/pyproject.toml`); sem mudanças, as execuções seguintes pulam o sync;
   - baixa o Playwright Chromium somente se o binário ainda não existir no cache local (`%LOCALAPPDATA%\ms-playwright` ou `PLAYWRIGHT_BROWSERS_PATH`);
   - cria/atualiza `TesteRapido/` com MCPs e comandos `/teste-completo` e `/testar-vf-decupp` (`.opencode/commands/` + espelho `.opencode/command/`);
   - executa o self-test integrado (`vf-studio doctor` + `uv run python scripts/run_tests.py smoke`) e, com `--with-showcase`, o mini-showcase sintético (`tools/run_full_showcase.py --synthetic-only`, que gera um vídeo de 6 s em `<tmp>` e valida fixtures, Vault e `EditPlan`).
   Flags do instalador: `--no-pause` (ou `VF_NO_PAUSE=1`), `--force` (ignora o stamp e refaz o sync), `--skip-test`, `--with-showcase` e `--lite`.
3. Para preparar outra pasta de edição (com `opencode.json` local e guias):

```bat
preparar_pasta_videoflow.bat "C:\Edicao\MeuProjeto" --profile all --no-pause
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
   para comparar `vf_cut` e `vf_decup` lado a lado. O progresso ao vivo sai em
   `stderr` (`[i/N] <estágio>... inicio/ok/reused/FAIL`) e pode ser silenciado
   com `--quiet`; `stdout` permanece JSON puro. `--resume` reaproveita estágios
   válidos após falha parcial somente se fingerprint do vídeo, hash do
   `edit_plan.json`, manifesto e assets aprovados conferirem, registrando
   `stages_reused`/`stages_executed` em `run_summary.json`.

## Uso diário (`videoflow.bat`)

| Comando | Função |
| --- | --- |
| `videoflow.bat install [--lite]` | Instalação completa (pacotes, Chromium, `TesteRapido/`, health) |
| `videoflow.bat install-lite` | Instalação sem extras CUDA/SigLIP pesados |
| `videoflow.bat prepare <pasta> [--profile ...]` | Prepara pasta de edição e MCPs locais |
| `videoflow.bat test-quick` | Prepara/atualiza `TesteRapido/` e roda health offline |
| `videoflow.bat test-showcase [args]` | Executa o showcase dual (`vf-cut` + `vf-decup`) em `TesteRapido/`; use `--synthetic` para mídia determinística, `--resume-review` para retomar patches pendentes e `--synthetic-only` para o smoke curto |
| `videoflow.bat run <video> [args]` | Executa o pipeline em 1 comando (`--output-dir`, `--decup-engine vf_cut\|vf_decup\|ab`, `--render-mode preview\|none`) |
| `videoflow.bat doctor` | Diagnóstico consolidado de ambiente, Vault e ambos os motores de decupagem (JSON + `fix_hints`) |
| `videoflow.bat apis` | Assistente de chaves de API (`tools/configure_apis.py`) |
| `videoflow.bat configure-apis [args]` | Atalho CLI para `tools/configure_apis.py` (ex.: `--import-legacy-auto`) |
| `videoflow.bat vault-import [args]` | Importa em lote pastas locais ou `~/.vf-studio/approved/` para o Vault (`vf-vault import-dir`) |
| `videoflow.bat vault-ui` | Sobe a UI local do Vault em `http://127.0.0.1:64011` |
| `videoflow.bat vault-stop` | Libera a porta `64011` |
| `videoflow.bat repomix` | Gera os 4 arquivos Repomix versionados em `releases/` |
| `videoflow.bat release [--verify-zip]` | Gera o ZIP Windows + `releases/SHA256SUMS.txt` |
| `videoflow.bat clean [args]` | Higiene de disco fail-closed (`tools/clean_workspace.py`): dry-run por padrão com MB por área; `--apply`, `--max-age-days`, `--max-gb` e `--include-showcase` |

`--no-pause` é aceito em qualquer posição em `videoflow.bat` e
`preparar_pasta_videoflow.bat` (ou via `VF_NO_PAUSE=1`) e é removido antes de
repassar os argumentos ao Python. Subcomandos CLI nunca exibem
`Press any key to continue . . .` e propagam exatamente o `ERRORLEVEL`; o
`pause` fica restrito ao menu interativo/ao fim de uma falha quando o console é
interativo e o pause não foi desativado.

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
Short derivado e o `short_02` recebem múltiplos `bottom_media_paths` dos
B-rolls 1080p do showcase; as fixtures sintéticas
(`tools/generate_showcase_fixtures.py`) geram 6 B-rolls de vídeo distintos
`1920x1080` com `>= 5.0 s` (30/60 fps, `>= 30 s` no total), 3 fotos distintas
`1920x1080`, 8 SFX distintos (2 variantes por categoria `whoosh`, `click`,
`pop` e `hit`/`sfx:impact`) e 2 músicas, todos ingeridos no Vault como
`approved` com o mesmo `data_dir` dos workers. Os 6 B-rolls cobrem um Short de
27–30 s em uma única passada, evitando `short_bottom_media_excessive_loop` e
`short_bottom_media_loop_capped`.

O cache de decupagem fica **ativo por padrão** em
`<showcase_out>/_decup_cache` (precedência: `--decup-cache-dir` >
`VF_STUDIO_VIDEO_CACHE_DIR` > default) e é preservado entre execuções; o
relatório registra `decup_origin` por motor (`native` | `cache` |
`pre_revised`), sempre fora de `warnings`. Flags úteis:
`--auto-approve-clean` (padrão ativo em vídeos reais/repetições; desative com
`--no-auto-approve-clean`), `--resume-review`, `--cut-review-patch <json>`,
`--decup-review-patch <json>`, `--decup-cache-dir <dir>`, `--keep-out`,
`--cut-job-state <path>` e `--decup-job-state <path>`.

**Retomada automática e proteção de revisão:** sem flags manuais, o showcase
auto-detecta um `JobState` revisado válido em `<showcase_out>` ou no
`<decup_cache_dir>` (inclusive snapshots de cache com `base_timeline.json` e
`edited_transcript.json` irmãos) e o retoma como `decup_origin="pre_revised"`.
A limpeza de `<showcase_out>` nunca apaga diretórios que contenham ou sejam
ancestrais de `--cut-job-state`, `--decup-job-state`, `<decup_cache_dir>` ou
`decup_work`/`job_state*.json`; apenas os alvos transitórios fora do caminho
protegido são removidos. Em `decup_needs_review`, o showcase aborta
imediatamente com exit code 1, `stage_aborted="decup"`,
`composite_status="NEEDS_REVIEW"`, `review_summary`, `blocking_reasons` e
`review_checklist_path`, sem rodar validações vazias nem gerar erros sintéticos
em cascata (`shorts:vf_cut_job_missing`, `kdenlive_missing`,
`review_artifact_missing`).

Transparência no `showcase_report.json`, nos dashboards HTML e no console:
`ok = bool(pipeline_ok and all_gates_passed)` e `composite_status` no topo é
`PASS` (`pipeline_ok=True`, `all_gates_passed=True`),
`PASS_COM_ALERTA_GOLDEN` (`pipeline_ok=True`, `all_gates_passed=False`, com
`golden_failure_reasons` no topo), `NEEDS_REVIEW` (decupagem parada para
revisão manual) ou `FAIL` (`pipeline_ok=False`). Em `decup_needs_review`,
console e JSON imprimem o `review_summary` acionável (contagens de pendências
incluindo `dead_silences_count`, top clipes pendentes e caminhos de
`cut_plan.json`, `verify_report.json`, `verify_script.md` e
`review_checklist.md`). O relatório também traz `pipeline_ok`,
`golden_passed`, `all_gates_passed`, `ok`, `manual_decisions` por motor
(`origin`, contagens de drops/trims/confirmações/discard ranges,
`review_patch_path` e `applied_discard_ranges`), `melt_executed: false`,
`missing_effects: []`, `engines_validated`, `shorts_validation`,
`planner_mode_used` (`llm_api` ou `explicit_plan`) e `outputs` (com
`kdenlive_dir`, `kdenlive_files`, `golden_reference`, `edit_plan_seed`,
`benchmark_html` e entregáveis legados). O relatório também traz no topo
`stages_summary`, `stages_skipped`, `stages_reused_from_previous_run`,
`input_copies` (cópias de input separadas de `unexpected_render_mp4s` na
validação) e `shorts_tracking_summary`, com `segment_tracking` completo por
Short (`tracking_mode`, `reason`, `mean_luma`, `frames_decoded`,
`suggested_speaker_x_hint` e `manual_hint`; quando o Short herda
`SceneMap.dominant_speaker_x`, o motivo é `scene_map_dominant_speaker_x`).
B-rolls reposicionados por `screen_recording` registram
`manifest.meta["repositioned_slots"]` (`reason="screen_recording_overlap"` ou
`"no_non_screen_window_available"`), e SFX com alternativas validadas no
catálogo/pool são rotacionados por categoria com cooldown de 2 usos, zerando
`audio_sfx_repeated_same_file`.
No Golden, `golden_file` mantém o limite estrito de 600 ms por padrão; o
`auto_baseline` ignora pausas naturais `<= 850 ms` e tokens de retakes
descartados/abortados. `thresholds_used` (por motor e no HTML do comparativo)
distingue `residual_silences_gt_600ms` (contagem estrita de silêncios `> 600
ms`) de `residual_silences_above_gate` (acima do gate efetivo, inclusive
`auto_baseline`), além de `silence_gate_threshold_ms`, `silence_gate_passed` e
`max_residual_silence_ms`. O `melt` nunca é chamado por padrão:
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

# Retomada fail-closed após falha parcial (ou --quiet para stderr vazio)
uv run --project packages/vf-orchestrator vf-studio run video.mp4 --output-dir out --resume

# Lote independente (cada item falha isoladamente)
uv run --project packages/vf-orchestrator vf-studio batch a.mp4 b.mp4 --output-dir lote

# Multi-fonte com papéis e PiP do narrador
uv run --project packages/vf-orchestrator vf-studio run alvo.mp4 --mode multi_source \
  --a-roll host.mp4 --b-roll-source pool.mp4 --audio-narrator voz.wav \
  --narrator-pip --narrator-pip-corner top_right --output-dir multi

# Planejamento validado (edit_plan.json) com receita estruturada
uv run --project packages/vf-orchestrator vf-studio run video.mp4 --output-dir out \
  --recipe-slug teste_completo --planner-mode explicit_plan --edit-plan plan.json

# Inspeção pré-render: roda decupagem/cache + scene_map + vf-planner e salva
# out/_dados/state/edit_plan.json sem renderizar MoGraph/B-roll/áudio
uv run --project packages/vf-orchestrator vf-studio plan-only video.mp4 --output-dir out \
  --recipe-slug teste_completo

# Depois de revisar/editar livremente o edit_plan.json, execute o pipeline
# completo reaproveitando o plano revisado (validação fail-closed imediata)
uv run --project packages/vf-orchestrator vf-studio run video.mp4 --output-dir out \
  --recipe-slug teste_completo --edit-plan out/_dados/state/edit_plan.json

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
supressão em `hide_v1`. Em `multi_source` com arquivos `b_roll_source`, o
`vf-broll` (`source_slicer.py`) recorta automaticamente cada fonte em subclipes
determinísticos de `3.0–6.0 s` com FFmpeg + Pillow/NumPy, descartando trechos
pretos, estáticos ou duplicados e devolvendo candidatos `provider="local"` com
`license="local_curated"`; `search_broll` aceita `source_broll_paths` com
prioridade logo após `vault_asset_id` explícito e antes de APIs externas. O
orquestrador probeia a duração real, alterna as fontes em round-robin e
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
uv run --project packages/vf-vault vf-vault query-batch-json --data-dir data \
  --request-json batch.json --no-embed
```

`catalog-enum` devolve `VaultEnumCatalog` (`tags_by_type`, `labels`,
`audio_ids`, `updated_at_utc`) e usa cache em disco atômico
`<data-dir>/_catalog_enum_cache.json`, invalidado por `mtime/size` do SQLite e
do `-wal`. `query-json` valida tags/IDs contra esse Enum
(`strict_enum=true` por padrão), aplica cooldown sobre `recent_used_ids` e
retorna `peak_frame_ms` para alinhamento de SFX; `query-batch-json` recebe
`{"queries": [...]}` e resolve o lote em 1 processo/embedder, isolando erros
por item. O uso é registrado com `record-use`. O `vf-vault` não mantém cópia local de templates HTML: catálogo de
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

O `vf-cut` expõe `--review-patch '@arquivo.json'` com `--dry-run`: o patch é
aplicado em passo atômico (snapshot/rollback de `cut_plan.json` em erro),
aceitando `drop_clip_ids`, `trim_clips`, `discard_ranges`,
`confirm_drop_clip_ids`, `confirm_verify_clip_ids` e `confirm_keep_clip_ids`.
O template contém apenas ações ativas de clipes `kept`, no máximo 1 ação
não-conflitante por `clip_id` (drop vence trim) e zero sugestões obsoletas;
`review_discard_template.json` do `vf-decup` contém apenas `discard_ranges`
ativos e deduplicados. Exemplo no PowerShell:

```powershell
videoflow.bat run video.mp4 --output-dir saida
# em caso de decup_needs_review, edite review_patch_template.json e valide:
uv run --project packages/vf-cut vf-cut plan "<work_dir>" --update-mode merge --review-patch '@review_patch_template.json' --dry-run
uv run --project packages/vf-cut vf-cut plan "<work_dir>" --update-mode merge --review-patch '@review_patch_template.json'
```

Planos limpos geram apenas o status limpo, sem template vazio. O caminho
`review_checklist.md` também aparece em
`DecupResult.review_summary["artifacts"]["review_checklist_path"]`.

### Decupagem: flags e cache de verificação

- `--aggressiveness`/`--profile` tem default `balanced`; em
  `update_mode="merge"` com plano compatível, o `profile_used` existente é
  preservado quando o perfil não é informado.
- `vf-cut plan` aceita `--align-scope {all_kept,risky,none}` (default
  `all_kept`); `vf-decup plan` aceita `--crossfade-ms` (0..50 ms) e
  `--align-scope` repassado ao alinhador.
- `cut_plan.json` persiste `verify_passed`, `export_blocked`,
  `blocking_reasons` (sempre não vazio quando bloqueado) e `profile_used`.
- O `verify_audio` do `vf-cut` reutiliza `verify_window_cache.json` (atômico,
  chaveado por bytes PCM da janela + intervalo + modelo); cache corrompido é
  ignorado e regravado, e só janelas alteradas são re-transcritas após patches.
- **Cache `cut_work` pós-`NEEDS_REVIEW`:** o `vf-cut` persiste em
  `<video_cache>/cut_work` (por `video_fingerprint`) `transcript.json`,
  `media.json`, `analysis_16k.wav`, `rms_10ms.npy`, `aligned_words.json` e
  `asr_shared/` de forma atômica; um plano `needs_review` já materializa esse
  cache e a execução seguinte o reutiliza (`analysis_cache_hit`,
  `asr_cache_hit`, `decup_cache_hit`). `VF_STUDIO_DISABLE_SHARED_CACHE=1`
  desliga o reuso.
- No `vf-decup`, `auto_approve_clean=True` converge `dead_silences` seguros via
  `discard_range_suggestion` em até 3 iterações: margem de 60 ms em relação a
  palavras ativas, duração mínima de 0.25 s, RMS `<= noise_floor + 6 dB` e fade
  de 15 ms; casos dúbios permanecem fail-closed com `blocking_reasons`
  explícito. Termos do glossário e palavras de conteúdo (>= 3 caracteres)
  com energia acima de `noise_floor + 4 dB` são protegidos de auto-drop;
  `ABORTED` curto só é marcado quando a repetição/sobreposição é comprovada.
- `cut_plan.json` e a resposta JSON dos dois motores persistem
  `review_patch_path`, `revision_origin` (`review_patch`,
  `auto_dead_silence_trim` ou `manual_discard_ranges`) e
  `applied_discard_ranges` (ranges manuais + dead silences aplicados), também
  refletidos em `manual_decisions` no showcase.

### Encoding UTF-8 no Windows

Os três `.bat` (`videoflow.bat`, `instalar_videoflow.bat` e
`preparar_pasta_videoflow.bat`) definem no topo `chcp 65001 >nul`,
`PYTHONUTF8=1` e `PYTHONIOENCODING=utf-8:replace`, preservando CRLF. Os CLIs
usam `vf_core.configure_clean_cli()` (stdout/stderr UTF-8 com `errors=replace`)
para exibir acentos PT-BR (`Inversão`, `revisão`, etc.) sem mojibake.

### Caches de desempenho

- `probe_media` usa cache em memória por `(path, size, mtime)` (FIFO 512),
  preenche `video_start_time_sec`, `audio_start_time_sec`,
  `audio_duration_samples` e `audio_nb_frames` na mesma leitura JSON do
  `ffprobe` e fornece esses campos ao `vf-cut` sem segundo spawn;
  `compute_video_fingerprint` combina cache em memória com sidecar atômico
  `_fingerprints.json`, respeitando `VF_STUDIO_DISABLE_SHARED_CACHE=1`.
- `vf_core.ctc_utils` centraliza normalização PT-BR e Viterbi CTC (stdlib +
  `numpy`) reutilizados por `vf-cut`, `vf-captions` e `vf-decup`; os motores
  `vf-captions`/`vf-decup` fazem fallback `CUDA OOM -> CPU` com
  `release_cuda_cache()`. O `vf-audio` pula a medição redundante de ganho de
  diálogo quando `dialogue_mode="normalized_wav"` ou `voice_polish != "off"`.
- `classify_long_gap` (`vf-cut`) usa 1 única abertura OpenCV com seek em frames
  `160x90` cinza e fallback FFmpeg; o `source_slicer` (`vf-broll`) avalia
  frames centrais em 1 abertura OpenCV (fallback por janela) e paraleliza
  encodes em até 4 workers preservando a ordem cronológica.
- `compute_kdenlive_file_hash` usa cache thread-safe stat-keyed
  `(path normalizado, st_mtime_ns, st_size)` (limite 1024 entradas, com
  `clear_kdenlive_hash_cache()`), evitando reler assets a cada compile.
- O `.kdenlive` final abre organizado no Kdenlive 26.08.2: `main_bin` com
  pastas nativas `A-Roll`, `Audio`, `B-Roll`, `Motion` (criadas só quando há
  assets) + `Sequences`, tractors com `kdenlive:track_name` legível
  (`A1 Voz`, `A2 SFX`, `A3 Música`, `V1 Principal`, `V2 B-Roll`, `V3 Motion`,
  `V4 PiP`), guias de capítulos sincronizadas com `YOUTUBE_UPLOAD.md` e gate
  de `.ass` em `final_validation_report.json` (`subtitle_checks`).
- O `vf-mograph` reutiliza uma sessão Playwright compartilhada (`reuse_render_browser`/`current_render_browser`) sem abrir navegador em cache hits.
- Com `EditPlan` fixo, o orquestrador prepara `vf-mograph` e `vf-broll` em
  paralelo com `--defer-compile`, grava os manifestos próprios de cada worker e
  consolida `job_state.json` uma única vez (`motion` e depois `broll`); o
  `.kdenlive` final é compilado/validado no `finalize`. Sem `EditPlan` fixo, a
  execução permanece sequencial (`motion` -> `broll`) para preservar ocupação.
  `run_summary.json` inclui `cache_stats` (`decup`, `mograph`, `vault`).
- O `vf-audio` costura a A1 em 1 única extração PCM16 48 kHz + fatiamento e
  rampa cosine anti-click de 6 ms em NumPy (precisão de sample), grava
  `dialogue_a1_norm.wav` e mantém cache SHA-256 de SFX/música preparados com
  sidecar de envelope (`leading_silence_sec`/`peak_offset_sec`). O `vf-decup`
  exporta `aligned_words.json` a 48 kHz reaproveitado pelo `vf-captions` sem
  rodar CTC novamente.
- O `vf-captions` extrai a fonte 16 kHz uma única vez para alinhamento CTC e
  `_load_edited_audio_16k`, fatia janelas via `wave.setpos()`/NumPy, usa
  `torch.inference_mode()` com cache de modelo por `(model_id, device)` e
  registra `caption_font_fallback_used:<pedida>-><resolvida>` quando a fonte
  primária não existe no SO.
- O `vf-vault` expõe `query-batch-json` (1 processo/embedder para N queries) e
  cache em disco WAL-safe de `catalog-enum` (`_catalog_enum_cache.json`,
  invalidado por `mtime/size` do SQLite e do `-wal`); `vf-broll` e `vf-audio`
  pré-resolvem lotes Vault em 1 único spawn.
- `probe_webm_has_alpha` ganhou cache stat-keyed (`_ALPHA_CACHE`, limite 512,
  limpo por `clear_probe_cache()`), `scene_map` analisa frames em `<= 640px`
  expondo `dominant_speaker_x`/`screen_recording_ratio`, e o `qa_sheet`
  compartilha 1 MKV de fallback por chamada, adiciona telemetria `visual_qa`
  (frames pretos/baixo contraste) no JSON/HTML e usa seek OpenCV no
  `extract_thumbnail_candidates` com fallback FFmpeg.
- B-rolls preparados (`.mkv`/`.png`/`.webm`) são cacheados em
  `<shared_cache>/prepared_broll/<sha256>.<ext>` por hash da origem + geometria/
  fps/recorte/fit_mode, materializados por `link_or_copy_file` e desligados por
  `VF_STUDIO_DISABLE_SHARED_CACHE=1`.
- PiP do narrador com `pip_corner="auto"` escolhe o canto seguro via
  `choose_safe_pip_corner(SceneMap)`; o `dashboard.html` exibe a seção
  **"Tempo por Estágio"** lendo `_dados/state/run_metrics.json` quando presente.
- Camas musicais curtas (`< 30 s`, `loop=True`) em timelines `>= 60 s` são
  pré-montadas em WAV tiled contínuo (`>= 60 s`, crossfade de 0.15 s) no
  `vf-audio`, reduzindo drasticamente as entradas `<entry>`/`<filter>` no
  `.kdenlive`.

`videoflow.bat clean` executa `tools/clean_workspace.py` em dry-run por padrão
e reporta o uso em MB por área (`_vf_cache/`, pool `~/.vf-studio/pool/`,
`data/tmp/` e `TesteRapido/showcase_out/`). Use `--apply` para remover apenas
caches/temporários elegíveis (via `prune_video_cache`/`prune_media_pool`),
`--include-showcase` para incluir o showcase e `--max-age-days`/`--max-gb` para
ajustar os limites. `Legado/`, `packages/`, `data/*.db`, mídia aprovada e
`.env` são protegidos e nunca removidos.

### Portabilidade Windows ↔ Linux (`vf-core export-portable`)

Para enviar um projeto Kdenlive a outra máquina/editor sem relink manual:

```bash
uv run --project packages/vf-core vf-core export-portable \
  saida/video_final.kdenlive --out bundle_portatil
```

O comando copia todos os recursos referenciados para `bundle_portatil/media/`
(colisões de basename viram `<hash6>_<nome>`), copia o sidecar
`video_final.kdenlive.ass`, reescreve `root="."`, recursos, `subtitlesList` e
`av.filename` para caminhos relativos POSIX e valida o `.kdenlive` resultante
com `validate_kdenlive_file`; a pasta movida abre no Windows e no Linux sem
relink. Use `--hardlink` quando origem e destino estiverem no mesmo volume.
Recurso ausente falha fechado com `missing_resource:<path>` sem deixar projeto
quebrado.

O `dashboard.html` gerado pelo `vf-core dashboard`/finalize inclui a tabela
**"Tempo por Estágio"** quando `_dados/state/run_metrics.json` existe
(`record_stage_metric`), com tempo acumulado e número de execuções por estágio;
se o arquivo faltar ou estiver corrompido, a seção é omitida sem quebrar o
dashboard.

## Teste rápido e receitas

- `videoflow.bat test-quick` prepara `TesteRapido/` com `opencode.json`,
  `AGENTS.md`, `MCP_GUIDES/`, `.opencode/commands/` (espelho em
  `.opencode/command/`, incluindo `teste-completo.md` e `testar-vf-decup.md`)
  e `vault_seed/`.
- `videoflow.bat test-showcase --synthetic` roda o teste completo dual
  (`vf-cut` + `vf-decup`) com Golden Set, `decup_comparison.html`, 7
  `.kdenlive` em `<showcase_out>/kdenlive/`, Shorts atuais/legados, 6 B-rolls
  e 8 SFX rotacionados, e entregáveis de QA/release, sem `melt`. Use
  `--resume-review`/`--cut-review-patch`/`--decup-review-patch` para retomar
  revisões e `--synthetic-only` para o mini-showcase rápido de 6 s em `<tmp>`.
  Com um vídeo real na raiz e sem `golden_reference.json`, o comparativo usa
  `golden_mode="auto_baseline"`.
- `docs/DECUP_ENGINES.md` documenta o cache ASR compartilhado
  (`<video_cache>/asr_shared/asr_<model>_<lang>.json`), o cache
  `cut_work`/`decup_work` por fingerprint reutilizável pós-`NEEDS_REVIEW`,
  `update_mode="merge"`, o loop de convergência pós-verify e
  `discard_range_suggestion` de `dead_silences`, proteção de glossário e
  palavras de conteúdo, `verify_window_cache.json`, `--review-patch`,
  `review_patch_path`/`applied_discard_ranges`/`revision_origin`,
  `--crossfade-ms`, `--align-scope`, a retomada automática do showcase e o
  status tripartido `ok` / `ok_with_advisories` / `needs_review`.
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

# Exporta um bundle portátil com caminhos relativos (Windows <-> Linux sem relink)
uv run --project packages/vf-core vf-core export-portable \
  saida/video_final.kdenlive --out bundle_portatil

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

Os arquivos gerados usam a versão de `pyproject.toml` (`1.0.5`):

- `releases/repomix-videoflow-v1.0.5.md` (consolidado);
- `releases/repomix-videoflow-v1.0.5-src.md` (src/docs/contratos);
- `releases/repomix-videoflow-v1.0.5-src-core-decup.md` (inclui `vf-planner`);
- `releases/repomix-videoflow-v1.0.5-src-media-vault.md`;
- `releases/videoflow-studio-v1.0.5-windows.zip`;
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
