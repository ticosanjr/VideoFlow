# Arquitetura — VideoFlow 0.4.0

Este documento descreve as fronteiras, os contratos compartilhados e o fluxo
de dados do monorepo. A regra central é: **pacotes irmãos nunca importam
módulos Python uns dos outros**. A única dependência interna permitida é
`vf-core`; toda comunicação entre workers acontece por subprocesso CLI com
JSON estrito em `stdout` e artefatos em disco.

## Camadas

```text
┌──────────────────────────────────────────────────────────────────────┐
│ Orquestração / MCP agregado                                         │
│   vf-orchestrator (vf-studio, vf-studio-mcp)                        │
└───────────────┬───────────────────────────────┬──────────────────────┘
                │ CLI JSON (run_worker_json)    │ CLI JSON
                ▼                               ▼
┌─────────────────────────────┐   ┌────────────────────────────────────┐
│ Editorial Core              │   │ Editorial Planner                  │
│   vf-core (biblioteca)      │   │   vf-planner (brief_only/llm_api)  │
│   contratos, EditPlan,      │   │   PlannerBrief + edit_plan.json    │
│   RecipeSpec, Golden Set,   │   │   (Enum fechado + repair)          │
│   envelope, validador,      │   └────────────────────────────────────┘
│   vault_client,             │
│   decup_protocol            │   ┌────────────────────────────────────┐
│                             │   │ Asset Producers                    │
│ Motores de decupagem        │   │   vf-vault ──CLI JSON──▶ vf-mograph│
│   vf-cut  ◀─ mesma paridade │   │   vf-broll      vf-audio           │
│   vf-decup                  │   │   vf-captions   vf-shorts          │
│                             │   │ (cada worker é um processo com     │
│                             │   │  CLI JSON e MCP individuais)       │
└─────────────────────────────┘   └────────────────────────────────────┘
```

- **Editorial Core (`vf-core`)**: contratos Pydantic v2 (`extra="forbid"`),
  compilador de envelope Kdenlive, validador final, perfis/temas, protocolo de
  decupagem, `cli_bridge` e `vf_core.vault_client` (cliente único de
  `catalog-enum`/`query-json`/`record-use` com lock + escrita atômica UUID).
- **Motores de decupagem (`vf-cut`, `vf-decup`)**: `vf-cut` e `vf-decup`
  implementam a mesma paridade de contrato `DecupRequest`/`DecupResult` via
  `protocol-run` e `DecupHealth`, com métricas idênticas e validação
  fail-closed dos artefatos obrigatórios antes de entregar o `JobState`.
- **Asset Producers**: cada pacote gera/gerencia um tipo de ativo e compila
  seu estágio via `vf_core.envelope` (sem importar irmãos). O `vf-vault` usa
  `render_bridge` via `vf_core.cli_bridge` para obter schemas/templates e
  delegar renderização ao `vf-mograph` (fluxo `vf-vault` -> `vf-mograph` 100%
  CLI JSON, `default_alpha_format="webm"`), sem cópia local de templates, e
  exporta planos JSON Kdenlive (`export-plan-json`) sem exportador FCPXML.
- **Planejador (`vf-planner`)**: gera `PlannerBrief` compacto e `EditPlan`
  validado fail-closed por `validate_edit_plan` + `validate_plan_against_catalog`
  contra `RecipeSpec` e `VaultEnumCatalog`, com até 2 retries determinísticos e
  erro estruturado `plan_enum_violation`. Consulta o Vault somente via CLI
  JSON e nunca importa pacotes irmãos. Cada janela combina uma shortlist única
  `video`+`image` mesclada por score e o brief expõe
  `broll_external_fallback_available`.
- **Orquestrador (`vf-orchestrator`)**: compõe os workers em estágios
  (incluindo `plan`), controla cache, lote, multi-source, Shorts e MCP
  agregado. `--render-mode none` mantém o modo `2b` puro (só `.kdenlive`
  validado); `preview`/`final` executam `validate_final_project` antes de
  chamar `melt`.

O teste `tests/test_import_boundaries.py` varre via AST `packages/*/src/**/*.py`
e falha se qualquer pacote importar outro pacote irmão.

## Estrutura de saída (layout `_dados`)

Projetos compilados usam a raiz de saída com os finais `.kdenlive` no topo e o
restante dentro de `_dados/`:

```text
<saida>/
  <stem>_final.kdenlive
  <stem>_final.kdenlive.ass          # sidecar nativo de legendas (quando houver)
  _dados/
    state/        # JobState, BaseTimeline, transcrições, envelopes, caches de estágio
    manifests/    # StageManifest por estágio (broll.json, motion.json, audio.json, captions.json)
    assets/       # broll/, motion/, audio/ (mídia preparada/normalizada)
    legendas/     # .ass/.srt e captions_plan.json
    revisao/      # review_broll.html, review_audio.html, review_motion.html
    relatorios/   # final_validation_report.json, CREDITS.md, QA sheets, dashboard
    intermediarios/ # snapshots por estágio em stages/<stem>_<stage>.kdenlive
```

O `JobState` aponta para `base_timeline_path`, `edited_transcript_path`,
`audio_envelope_path`, `manifests` e `kdenlive_path`; todos os caminhos são
resolvidos e absolutizados ao copiar o estado para outra pasta
(`resolve_or_copy_job_state`).

## Contratos principais

| Contrato | Onde vive | Conteúdo |
| --- | --- | --- |
| `DecupEngine`, `DecupProfile`, `AspectPreset`, `MediaInputRole` | `vf_core.contracts` | Enums canônicos compartilhados (`vf_cut`/`vf_decup`, `conservative`/`balanced`/`aggressive`, `landscape_16_9`/`portrait_9_16`/`square_1_1`, `a_roll`/`b_roll_source`/`audio_narrator`/`screen`) |
| `MediaInputSpec` | `vf_core.contracts` | Entrada multi-fonte (`path`, `role`, `label`, `start_sec`, `end_sec`) |
| `SafeAreaSpec` + `safe_area_for` | `vf_core.contracts` | Safe areas por aspecto (ex.: `1080x1920` com `bottom_px=480`, `right_px=160`, `top_px=180`, `left_px=60`) |
| `AssetTimingMeta` | `vf_core.contracts` | `duration_ms`, `peak_frame_ms`, `aspect`, `has_alpha`, `content_hash` |
| `VaultEnumCatalog` | `vf_core.contracts` | Catálogo fechado do Vault (`schema_version=1`, `tags_by_type`, `labels`, `audio_ids`, `updated_at_utc`) |
| `JobState` | `vf_core.contracts` | Estado cumulativo do projeto: origem, `source_video`, `base_timeline_path`, `edited_transcript_path`, `inputs`, `decup_engine`, `aspect_preset`, `safe_area`, `channel_profile`, `manifests`, `completed_stages`, `kdenlive_path` |
| `StageManifest` / `AssetEntry` | `vf_core.contracts` | Manifesto de estágio com ativos aprovados, `path`, janela temporal, `z_hint`/faixa, `has_alpha`, provedor/licença/créditos e `meta` |
| `EditedTranscript` / `EditedSentence` / `EditedWord` | `vf_core.contracts` | Transcrição editada em timeline e tempo-fonte, com `origin` (`vf_cut`/`vf_decup`/`fallback_asr`), palavras, confiança e duração |
| `AudioEnvelope` | `vf_core.contracts` | Envelope de áudio (`rms_db_10ms`, etc.) usado por legendas e validação |
| `RecipeSpec` | `vf_core.recipe_spec` | Bloco `recipe_spec:json` das receitas Markdown: cadências, durações, templates/efeitos permitidos, regras de SFX/música/legendas |
| `EditPlan` (`BrollIntent`, `MoGraphIntent`, `CameraFxIntent`, `SfxIntent`, `MusicIntent`, `CaptionIntent`) | `vf_core.edit_plan` | Plano editorial restrito e validado por `validate_edit_plan` contra receita, duração real e `VaultEnumCatalog` |
| `GoldenReferenceSpec` / `DecupComparisonReport` | `vf_core.golden_benchmark` | Golden Set determinístico, avaliação de recall/silêncios e comparativo HTML/JSON `vf-cut` vs `vf-decup` (inclui `execution_notes` por motor, com aviso visual de fallback) |
| `BaseTimeline` | `vf_core.envelope` | Timeline base compilável com perfil Kdenlive, assets e tracks (A1/V1 e multi-fonte) |
| `DecupRequest` / `DecupResult` | `vf_core.decup_protocol` | Contrato agnóstico de execução dos motores de decupagem |
| `ChannelProfile` | `vf_core.profiles` | Defaults editoriais por canal (tema, legendas, áudio, B-roll, câmera, `decup_engine`, `decup_profile`) |
| `BrandTheme` | `vf_core.themes` | Identidade visual imutável (cores, fontes, cor ativa de legenda) |

## Faixas de timeline e compilação

`vf_core.envelope.compile_envelope_kdenlive` compila o `JobState` e seus
`StageManifest`s em um único projeto Kdenlive válido:

- **A1** diálogo editado (com ganho ou WAV normalizado `dialogue_a1_norm.wav`);
- **A2** SFX (alinhados por `peak_frame_ms` quando há evento visual);
- **A3** música com ducking adaptativo (`base_gain_db`/`duck_gain_db`);
- **V1** fonte A-roll com `camera_fx` (keyframes `qtblend` de zoom/pan/punch/drop);
- **V2** B-roll vídeo/imagem (Ken Burns via `qtblend`), recortado para não
  colidir com gráficos quando aplicável;
- **V3** PiP do narrador/presentador e sobreposições de sujeito; B-rolls
  aprovados com `meta["pip_narrator"] = True` sintetizam automaticamente um
  clipe V3 por segmento mapeado (`map_edited_window_to_source`), com
  `source_in_frame` exato, `z_hint=20`, `allow_broll_overlap=True` e fonte
  auxiliar opcional via `pip_source_path` (suprimido em `hide_v1`);
- **V4** MoGraph HTML (WebM VP9 Alpha) e textos atrás do apresentador;
- **V5** legendas nativas `.ass` referenciadas como sidecar
  `<projeto>.kdenlive.ass` com `avfilter.subtitles`.

O envelope grava guias nativas (`kdenlive:sequenceproperties.guides`), incluindo
a guia de `safe_area`, preserva créditos/licenças dos assets e valida o XML
antes de substituir o arquivo final. O modo `hide_v1` oculta a V1 e exige
cobertura de B-roll sem buracos pretos.

O validador `vf_core.validator.validate_final_project` verifica XML Kdenlive,
arquivos referenciados, ausência de `.mp4` inesperados, atribuições
obrigatórias, métricas de loudness do estágio de áudio, alpha real dos WebMs e
colisões entre faixas gráficas.

## Comunicação e cache

- `vf_core.cli_bridge.run_worker_json(command, cwd=..., timeout_sec=...,
  env_extra=...)`: executa subprocesso sem shell com `PYTHONUTF8=1`, exige
  `stdout` JSON objeto e falha com `WorkerBridgeError` (`worker_timeout`,
  `worker_launch_failed`, `worker_failed`, `invalid_worker_json`).
- O orquestrador usa cache por vídeo/fingerprint em
  `engine_<engine>/profile_<profile>/cache_entry.json`; misturar motores ou
  perfis nunca reutiliza o slot errado.
- O Vault expõe `catalog-enum`/`query-json`/`record-use`/`ingest-json`; os
  workers de mídia consultam o Vault somente via CLI JSON e registram uso.

## Pipeline editorial e TesteRapido

1. `decup` — um dos motores (`vf-cut` ou `vf-decup`) via protocolo unificado,
   gera `JobState`, `BaseTimeline`, `EditedTranscript`, `AudioEnvelope` e o
   `.kdenlive` base.
2. `plan` — resolve a `RecipeSpec` da receita e valida `_dados/state/edit_plan.json`;
   com `vf-planner` em `llm_api` (ou MCP `brief_only`) gera via LLM, ou valida
   plano determinístico `--edit-plan`/`explicit_plan`. O `JobState` guarda
   `edit_plan.json` + `planner_brief.json`; violações falham fechadas.
3. `broll` — `vf-broll` busca/aplica B-roll vídeo/imagem em V2; PiP do narrador
   em V3 quando solicitado (automático por slot via `pip_narrator`). Em
   `vault_first` (default do orquestrador), o Vault é consultado primeiro e a
   cascata externa com APIs configuradas em `~/.vf-studio/.env`/`.env` completa
   lacunas, score baixo ou indisponibilidade do Vault, com warnings
   `broll_vault_fallback_to_external`/`broll_vault_unavailable_fallback_external`;
   `vault_only` ou `--no-external-fallback` permanecem estritamente offline. Em
   `multi_source`, entradas `b_roll_source` são probeadas por duração real e os
   `source_in_sec` são distribuídos em round-robin com passos determinísticos
   dentro de `[start_sec, end_sec]`; `pip_source_path`/`pip_face_box` são
   propagados ao estágio.
4. `mograph` — `vf-mograph` renderiza cards/templates/site 3D em WebM VP9 Alpha
   (13 cards unificados, `site_3d` e templates nativos; templates desconhecidos
   falham com `unknown_mograph_template`) e aplica `camera_fx` na V1. O
   sidecar `<arquivo>.webm.manifest.json` preserva `timing`/`asset_timings`
   (`peak_frame_ms`, `duration_ms`, `content_hash`) para o sync de SFX.
5. `audio` — `vf-audio` normaliza diálogo (`-16 LUFS` alvo), aplica música com
   ducking e SFX alinhados (`peak_frame_ms`). O áudio usa `vault_only` e
   `allow_external_fallback=False` por padrão; fallback externo só ocorre com
   opt-in explícito (`--audio-allow-external-fallback`).
6. `captions` — `vf-captions` gera `.ass` nativo respeitando safe area e
   anti-colisão; `smart` seleciona momentos.
7. `shorts` (opcional) — `vf-shorts` cria projetos `9:16` derivados do longo
   ou verticais standalone.
8. `finalize` — recompila o `.kdenlive` cumulativo, valida, gera dashboard,
   `YOUTUBE_UPLOAD.md`, QA sheet e créditos. MP4 só com render explícito via
   `melt` (nunca no padrão).

`tools/vf_studio_setup.py` sincroniza pacotes, registra MCPs em `opencode.json`
locais (preservando BOM/outros MCPs; inclui `vf-planner`) e cria `TesteRapido/`
com receitas em `.opencode/commands/` e espelho `.opencode/command/`. O
installer importa chaves legadas opcionalmente com
`tools/configure_apis.py --import-legacy` (sem sobrescrever valores de
`~/.vf-studio/.env`) e propaga o exit code real do health check.

### Teste completo dual e Golden Set

`tools/generate_showcase_fixtures.py` gera mídia sintética determinística,
seed do Vault, `golden_reference.json` alinhado ao áudio sintético e
`showcase_edit_plan_seed.json` validado. `tools/run_full_showcase.py --dir
<pasta> [--synthetic]` executa duas edições completas independentes — uma em
`showcase_out/vf_cut/<stem>_vf_cut_final.kdenlive` e outra em
`showcase_out/vf_decup/<stem>_vf_decup_final.kdenlive` — aplicando `edit_plan.json`
e o catálogo completo de efeitos: Camera FX `zoom_in`, `zoom_out`, `drop_in`,
`drop_out`, `pan_left` e `pan_right`; B-roll de vídeo + foto com Ken Burns +
PiP do narrador; MoGraph HTML (cards + `site_3d` + overlay WebM VP9 Alpha);
legendas karaoke/smart respeitando safe areas; SFX do Vault peak-synced por
`peak_frame_ms` e música com ducking, sem nunca chamar `melt`.

O comparativo `showcase_out/decup_comparison.json` + `decup_comparison.html`
usa `vf_core.golden_benchmark.build_decup_comparison` e
`render_decup_comparison_html` com links relativos aos dois `.kdenlive`; com
vídeo real sem Golden manual, usa `golden_mode="auto_baseline"`. O runner gera
ainda `showcase_out/shorts/short_derived_9x16.kdenlive`,
`short_standalone_9x16.kdenlive`, `dashboard.html` e
`showcase_report.json` (`ok`, `melt_executed: false`, `missing_effects`,
`engines_validated`, `planner_mode_used`, `effects` com checks por motor e por
efeito). Falha de um motor mantém o HTML com o erro e retorna exit code `1`
(fail-closed). O runner tenta `vf-decup` nativamente primeiro; só em
`error_code="aligner_unavailable"` executa o seed determinístico derivado do
`vf-cut` e reexecuta planner/export reais, marcando `execution_mode` como
`seeded_fallback_aligner_unavailable` (ou `native`) em `showcase_report.json` e
no comparativo.

## Fronteiras de release e documentação local

- `Legado/` é referência histórica somente leitura e é excluído de Git,
  Repomix e do ZIP de release.
- `scripts/pack_repomix.py` sincroniza `output.filePath` dos quatro configs
  versionados (`0.4.0`) e falha fechado se `repomix`/`npx` faltar, se o
  arquivo sair vazio ou se o conteúdo incluir entradas de origem `Legado/`;
  os configs incluem `packages/vf-planner/src/**/*.py` e
  `packages/vf-planner/AGENTS.md`.
- `scripts/build_release.py` valida lint e testes transversais, exige
  `packages/vf-planner` (com README), `packages/vf-vault/AGENTS.md`,
  `docs/MIDIA_APROVADA.md` e `recipes/testar_vf_decup.md` no ZIP, exige
  coerência de versão entre `pyproject.toml`, `mcp_registry.json` e
  `videoflow.bat`, coleta os arquivos permitidos, normaliza `.bat` em CRLF,
  bloqueia `Legado/`, `.env`, caches, `TesteRapido/`, `releases/`,
  `packages/vf-vault/.../render/templates/` e `pipeline/export.py` (FCPXML),
  gera o ZIP Windows `videoflow-studio-v0.4.0-windows.zip` e
  `SHA256SUMS.txt`, verifica o pacote com `--verify-zip` e publica o GitHub
  Release `v<versão>` via `gh` (ZIP + 4 Repomixes + `SHA256SUMS.txt`, marcado
  como Latest). No fluxo padrão de release, o script incrementa a versão
  automaticamente (`--bump patch` padrão; `minor`/`major` opcionais), atualiza
  todas as referências versionadas, executa os 4 Repomix, faz commit, cria a
  tag anotada `v<versão>` e envia branch/tag ao `origin` antes de criar um novo
  GitHub Release (nunca reutiliza release/tag existente); use
  `--no-publish-github --no-git-push --bump none` para build local offline.
