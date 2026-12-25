# Arquitetura — VideoFlow 1.0.17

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
  `broll_external_fallback_available`. A transcrição é compactada em linhas
  `[MM:SS-MM:SS] frase` (sem timestamps por palavra), com
  `screen_recording_windows`/`forbidden_broll_windows` do `SceneMap` e resumo
  ordenado de tags; vídeos com `edited_duration_sec > 480 s` no `llm_api` são
  planejados em janelas disjuntas de `300 s` com repair isolado e merge
  cronológico (`slot_###`, zero sobreposição, uma cama musical global).
- **Orquestrador (`vf-orchestrator`)**: compõe os workers em estágios
  (incluindo `plan`), controla cache, lote, multi-source, Shorts e MCP
  agregado. Expõe `plan-only` (decupagem/cache + `scene_map` + `vf-planner`
  sem mídia) e `run --edit-plan <path>` com preflight fail-closed. Com
  `EditPlan` fixo, prepara `vf-mograph` e `vf-broll` em paralelo usando
  `--defer-compile` (workers gravam somente seus manifestos; o orquestrador
  consolida `job_state.json` uma vez, `motion` depois `broll`, e restaura o
  snapshot em falha); sem `EditPlan`, executa `motion -> broll` sequencial.
  Registra `cache_stats` (`decup`/`mograph`/`vault`) em `run_summary.json`.
  Emite progresso conciso em `stderr` (`[i/N] <stage>... inicio/ok/reused/FAIL`,
  suprimível com `--quiet`) sem contaminar o JSON de `stdout`; `--resume`
  valida fail-closed `video_fingerprint`, `edit_plan_hash`, manifestos e assets
  aprovados antes de reaproveitar estágios e registra `stages_reused`/
  `stages_executed` no relatório e em `run_summary.json`.
  `--render-mode none` mantém o modo `2b` puro (só `.kdenlive` validado);
  `preview`/`final` executam `validate_final_project` antes de chamar `melt`.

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
| `EditPlan` (`BrollIntent`, `MoGraphIntent`, `CameraFxIntent`, `SfxIntent`, `MusicIntent`, `CaptionIntent`) | `vf_core.edit_plan` | Plano editorial restrito e validado por `validate_edit_plan` contra receita, duração real e `VaultEnumCatalog`; `BrollIntent.kind: Literal["video", "image", "auto"] = "auto"` mantém `extra="forbid"` e é propagado por `plan_translator.to_broll_payload` para os placements (`video`/`image` explícitos ou `auto`) |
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
- **V1 Principal** fonte A-roll com `camera_fx` (15 estilos com curvas
  distintas — rampas, holds, settles, overshoots, shifts e `drift_pan`
  diagonal — keyframes `qtblend` que iniciam/encerram em `0 0 W H` e
  `rotation=0`, sem jump cut de 1 frame; `drop_out` órfão suavizado,
  micro-clipes preservados, janelas limitadas a `<= 5.0 s`, snap `0.50 s` e
  zero slivers `< 0.45 s`, filtros `qtblend` 100% identidade descartados em
  todas as trilhas de vídeo); `_heal_camera_fx_flash_gaps`
  fecha deterministicamente lacunas `< 2.0 s` — inclusive corridas de clipes
  sem `qtblend` e clipes de 1 frame — usando o rect final do clipe anterior até
  o rect inicial do seguinte, sem tocar descansos reais `>= 2.0 s`;
- **V2 B-Roll** B-roll vídeo/imagem (Ken Burns via `qtblend`), recortado para
  não colidir com gráficos; excedentes vão para `V2b B-Roll`;
- **V3 Motion** MoGraph HTML (WebM VP9 Alpha), gráficos e sobreposições de
  sujeito; excedentes vão para `V3b Motion`;
  B-rolls aprovados com `meta["pip_narrator"] = True` sintetizam
  automaticamente um clipe de narrador por segmento mapeado
  (`map_edited_window_to_source`), com `source_in_frame` exato, `z_hint=20`,
  `allow_broll_overlap=True` e fonte auxiliar opcional via `pip_source_path`
  (suprimido em `hide_v1`);
- **V4 PiP** PiP do narrador/presentador e sobreposições; excedentes vão para
  `V4b PiP` (nunca é criada uma trilha genérica `V6`). Sub-segmentos residuais
  `< 0.35 s` são descartados, o primeiro/último segmento de cada janela recebe
  `fade_from_black`/`fade_to_black` sincronizado ao B-roll de V2; o crop é
  `0.54` com dimensões pares (`1036x582` em 1920x1080, `692x388` em 1280x720),
  centralizado em `(cx, cy)` por `SceneMap.dominant_speaker_x`/
  `dominant_speaker_y` (fallback `0.50`/`0.36`, âncora vertical `42%`,
  clampado à fonte), e a ordem de filtros é normalizada para
  `avfilter.crop -> avfilter.drawbox -> fade_from_black/fade_to_black ->
  qtblend` (`x/y=0`, `w/h=iw/ih`, espessura `max(8, round(crop_w*0.012))`,
  cor `BrandTheme.accent_color@0.95`, default
  `#38BDF8@0.95`). `SceneMap.dominant_speaker_y` é opcional e JSONs legados
  sem o campo carregam com `None`;
- **V5** legendas nativas `.ass` referenciadas como sidecar
  `<projeto>.kdenlive.ass` com `avfilter.subtitles`.

O envelope grava guias nativas (`kdenlive:sequenceproperties.guides`), incluindo
a guia técnica de `safe_area` emitida com `type=4` (fora do `type=0` reservado
aos capítulos YouTube) e os capítulos extraídos do `edited_transcript.json` pelo
helper `vf_core.workspace.extract_chapters_from_job` (sincronizados 1:1 com
`YOUTUBE_UPLOAD.md`, sem duplicar `00:00 Início`). A seleção de capítulos aplica
`sanitize_transcript_text` com `glossary`/`text_corrections` do `JobState`,
descarta candidatos com menos de 4 palavras limpas, reticências, conectivo
inicial, frase iniciada em minúscula ou CTA (`se inscreve`, `membro do canal`,
`comenta aqui`, `deixa o like`) e procura uma sentença limpa em `±25 s` com
inicial maiúscula; quando não há título limpo, seleciona a sentença falada mais
informativa na janela `±45 s` (limpando pontuação/reticências, capitalizando a
primeira palavra e exigindo `>= 3` palavras) e só recorre a
`Parte N — Continuação` (`>= 3` palavras, nunca o fallback de 2 palavras
`Parte N`) quando não existe cláusula falada válida na janela. O título final
remove pontuação final solta. O envelope preserva créditos/licenças dos assets
e valida o XML antes de substituir o arquivo final. Cada tractor de trilha
recebe `kdenlive:track_name` com nomes legíveis (`A1 Voz`, `A2 SFX`,
`A3 Música`, `V1 Principal`, `V2 B-Roll`, `V3 Motion`, `V4 PiP`), e o
`main_bin` organiza os assets em pastas nativas (`A-Roll`, `Audio`, `B-Roll`,
`Motion`) criadas apenas quando há assets ativos na categoria, mantendo
`Sequences` e `kdenlive:sequenceFolder = 2`. O modo `hide_v1` oculta a V1 e
exige cobertura de B-roll sem buracos pretos.

### Decupagem: abertura, coalescing e proteção de conteúdo

O `vf-decup` aplica prova estrita de retake na abertura (similaridade
`>= 0,80`, take posterior com comprimento `>= 1,2x` e cobertura lexical
`>= 0,90`, obrigatoriamente dentro dos primeiros `25 s`) e protege
integralmente o 1º bloco de fala real (`start_sec < 12 s`, `>= 2` palavras de
conteúdo) contra descarte automático por `retake`/`ABORTED`/baixa confiança,
hallucination, ranges automáticos, repetições consecutivas e palavras extras;
o `planner.py` garante que o
1º segmento mantido não tenha palavras iniciais podadas por ranges
automáticos, hallucination/low-prob ou repetições consecutivas quando o bloco
de abertura foi preservado. Em
`_build_once` (hard cut), `_coalesce_short_internal_gaps` une pausas internas
curtas com teto rígido de `0,32 s` (`COALESCE_HARD_MAX_BRIDGE_SEC`) e checagem
acústica obrigatória: nunca funde se o intervalo tiver corrida silenciosa acima
do limite (`0,40 s` abaixo de `noise_floor + 4.5 dB`), sem atravessar
`discard_ranges`, palavras descartadas, finais de frase ou não-fala; timelines
e lip-sync são reconstruídos após cada fusão. O passo determinístico
`_split_internal_dead_silences` divide segmentos mantidos que ainda contenham
silêncio interno contínuo `> 0,55 s` (RMS `<= noise_floor + 4.5 dB` e
`vad < 0.25`) no vale, removendo `residual_silences_gt_600ms` e silêncios
residuais longos. No `vf-cut`, o passo equivalente
`_split_internal_dead_silences_cut(segments, rms_db_10ms, max_silence_sec=0.58)`
divide segmentos mantidos com corrida silenciosa interna estritamente `> 0,58 s`
abaixo de `noise_floor + 4.5 dB`, preservando margem de ataque/cauda `>= 40 ms`
e aplicando fade suave para zerar silêncios residuais `> 600 ms` sem mutilar
palavras adjacentes; timelines e samples de áudio/lip-sync são recalculados.
Os passos `_trim_boundary_concatenated_silences` (`vf-decup`) e
`_trim_boundary_concatenated_silences_cut` (`vf-cut`) limitam o silêncio
combinado nas emendas de segmentos a `<= 520 ms`
(`BOUNDARY_SILENCE_MAX_COMBINED_MS`), preservando respiro mínimo de `60 ms`
sem cortar fala. Em `balanced`, o `vf-decup` só comprova retake com cobertura
`>= 0,85`, duração `>= 0,90x` e janela `<= 35 s`; no `vf-cut`, o auto-drop de
conteúdo exige `>= 0,85` de cobertura em janela de `45 s` para não perder
`lost_words`. Caches antigos de flags editoriais são higienizados por
`recompute_clip_editorial_flags`/`recompute_graph_editorial_flags`,
`long_silent_gaps` `unchecked` são sondados automaticamente em `dry_run=False`
quando a fonte existe, e `edited_transcript.json`/`base_timeline.json` são
sincronizados em `work_dir` e `_dados/state`, falhando fechado com
`transcript_duration_drift` acima de `0,5 s`.
A classificação de `long_silent_gaps` no `vf-decup` usa
`probe_gap_visual_activity`: gaps são rotulados como `static_pause` ou
`active_visual_broll` quando `dry_run=False` e a fonte está acessível (falha de
probe mantém `unchecked` sem lançar exceção), e `static_pause > 2,0 s` é
descartado automaticamente. A detecção de `INTERNAL_STUTTER` normaliza
fragmentos decimais quebrados (`"1 .1"`/`"4 .1"` → `1.1`/`4.1`) antes da
comparação de tokens adjacentes em ambos os motores, preservando gagueiras
lexicais reais (`"do do modelo"`), e só dispara com repetição adjacente real de
tokens normalizados com `len >= 2` caracteres alfabéticos (ignorando pontuação
solta, reticências, dígitos/versões e artefatos descartados); payloads de cache
ASR do `vf-decup` carregam `flag_hygiene_version` e passam por
`sanitize_internal_stutter_flags` ao restaurar, removendo `INTERNAL_STUTTER`
obsoleto de frases limpas (clips 52/109) sem apagar gagueiras reais; no `vf-decup`,
clipes compostos apenas por repetições de `{"ahem","aham","uhm","hmm"}`
(`>= 2` tokens) recebem `HALLUCINATION` e são descartados, sem notas legadas
`"Recut"` nos `review_flags` do `vf-cut`. No `vf-cut`, o detector de
`INTERNAL_RESTART` reutiliza o filtro de enumeração/paralelismo retórico de
`planner_gates` (ex.: `"todos os modelos, todos os big techs..."` não vira
flag) e a guarda de `HALLUCINATION` protege clipes com
`vad_speech_prob >= 0.70` e `>= 2` palavras de conteúdo contra descarte falso,
reduzindo `lost_words` no Golden. `vf_core.transcript.sanitize_transcript_text`
(usado também na exportação do `vf-decup`) une hífens quebrados pelo ASR
(`"bate" + "-papo"` → `"bate-papo"`, `"pré-" + "pago"` → `"pré-pago"`)
preservando spans/timestamps monotônicos e mantendo hífen solto como
separador (`"IA - modelo"`). O relatório Golden de `vf_core.golden_benchmark`
inclui `lost_word_samples` (até 15 palavras perdidas determinísticas) para
diagnosticar `lost_words > 0`. A proteção de conteúdo usa janela de `45 s` e
razão de sobreposição `0,85` para impedir que a remoção de retakes consuma
conteúdo útil. Aplicações de `--review-patch`/`--discard-ranges`/`--resume-review`
arquivam snapshot imutável em `<work_dir>/review_patches/`
(`review_patch_<utc>_<sha8>.applied.json` ou
`review_discard_<utc>_<sha8>.applied.json`) com `review_patch_sha256`; ambos
os motores recompilam `edited_transcript.json` a partir do `cut_plan.json`
efetivo e falham fechado com `transcript_duration_drift` se a duração divergir
mais de `0,5 s`.

### Convergência de verify e warnings no orquestrador/showcase

O `vf-orchestrator` e o `tools/run_full_showcase.py` executam um loop
determinístico de auto-convergência de `verify` (máximo 3 iterações) para
`vf_cut` e `vf_decup`: rodam `verify_audio=True`, e quando `verify_passed=False`
reaplicam somente ações seguras (`dead_silences` via `discard_ranges` e
`heard_repetitions` com `suggested_action`/`discard_range_suggestion` que não
introduzam `destructive_drop_warnings`), reverificando em seguida. Se o limite
de 3 passadas esgotar sem convergir, o motivo exato é registrado em
`decup_convergence_warnings` sem mascarar `verify_passed`; o showcase só segue
para o `cut_export` após convergência real e o `decup_comparison.ok` considera
`verify_passed`/`verify_converged` dos dois motores. Warnings de payload são
normalizados por `_dedupe_prefixed_warnings` (colapsa `broll:broll_x` →
`broll:x` e `pipeline:openverse:x` → `openverse:x`, preservando ordem), e
`final_validation_report.json` mantém o invariante `ok == (len(errors) == 0)`,
derivando `errors` explícitos quando `ok=False`.

## Retenção contínua, Shorts, áudio e auditoria XML

- **Showcase de alta retenção:** o plano explícito de
  `tools/run_full_showcase.py` cobre 100% do vídeo longo com cadência variável
  `4.0..8.0 s`, `max_visual_gap_sec <= 12 s`, `camera_fx` limitado a
  `2.5..5.5 s` com `MIN_CAMERA_FX_GAP_SEC=2.5` e espaçamento mínimo entre
  janelas no plano contínuo; a grade estratificada de B-roll garante 1º slot
  em `[12, 25] s`, `min_gap >= 3.0 s` e `max_gap <= 35.0 s` fora de
  `screen_recording`, imagens sempre com Ken Burns não-estático (inclusive
  drift pós-`slide_in`) e PNG preparado validado (`target_w x target_h`,
  `rgb_std >= 6.0`, rejeição/promoção de placeholder); `_camera_fx_catalog_slots` e
  `_guard_camera_fx_slots` ordenam as janelas, garantem
  `end_sec + 2.5 <= próximo start_sec` e `end_sec <= duração - 0.5 s`,
  descartando/deslocando janelas fora dos limites, e o `EditPlan` é validado
  fail-closed (`_validate_showcase_plan_or_raise`) antes de disparar
  `vf_cut`/`vf_decup` (com limpeza prévia de `manual_patch_*.json` órfãos e
  `kdenlive/` antigo), MoGraphs variados (12 templates distintos
  disponíveis, com piso de tempo de leitura e meta proporcional à duração) e
  `10..24` SFX sincronizados em vídeos longos. Os MoGraphs longos são
  distribuídos em buckets/4 quartis cobrindo 100% da duração (sem concentração
  no 1º minuto) e o `vf-broll` deduplica imagens preparadas `.png` por caminho
  resolvido/fit/geometria (um único `<producer mlt_service="qimage">` no Bin)
  com `producer.out >= entry.out` para todos os placements e
  `length >= producer_out_frames + 1` (mínimo 300 frames, máximo entre todos os
  placements). O plano longo não repete nenhum `vault_asset_id`/`candidate_id`/
  `file_hash` (`forbid_any_source_reuse=True` no apply do showcase), mantém
  paridade `abs(video_count - image_count) <= 1` e 1º B-roll `<= 25 s`; se o
  pool único limita os pares, emite `broll_pool_limited` em vez de repetir.
  `vf-broll search-batch` aceita `media_kind` dedicado (`video`/`image`),
  `min_pool` e `limit=8` com paginação `page=1,2` e expansão de variações de
  cena EN; consultas derivadas do transcript cobrem as janelas elegíveis de
  `45 s`, alternando `video` e `image`, com fallback determinístico para
  Vault/`b_roll_source` quando `--offline`, `--synthetic-only` ou sem chaves.
  B-rolls com `pip_narrator=True` usam cantos seguros `top_left`/`top_right`
  quando há legendas e `V4 PiP` com borda `drawbox`. O bloco
  `retention_pacing` expõe contagens, cobertura de janelas, estilos de
  `camera_fx`, templates de MoGraph, `max_visual_gap_sec`,
  `max_camera_fx_duration_sec` e `sfx_count`. As queries de B-roll enviadas às
  APIs passam por `sanitize_search_query_en` (termos EN + contexto de cena,
  preservando a query original no candidato), o Unsplash envia/filtra
  `orientation`, o circuit breaker abre no primeiro `429` para
  `openverse`/`wikimedia`; assets preparados `.mkv` são deduplicados por chave
  determinística com registry/pending/lock, evitando `duplicate_bin_file_hash`
  no Project Bin. Legendas longas rotacionam os 12 estilos elegantes
  (`DEFAULT_STYLE_ROTATION` em `vf_captions.presets`: os 5 históricos +
  `minimal_clean`, `viral_box`, `studio_serif`, `bold_impact`, `podcast_warm`,
  `crimson_alert`, `mint_glass`, todos 16:9/9:16 com safe area e regras
  anti-artefato ASS); os 5 Shorts do showcase usam presets distintos
  (`viral_box`, `bold_impact`, `opus_punch`, `podcast_warm`, `crimson_alert`).
- **Shorts (`vf-shorts`):** `hook_selector` aceita `exclude_windows` com
  separação mínima de `10 s`/zero sobreposição e fallback gradual em vídeos
  curtos; o showcase gera 4 janelas disjuntas (`overlap_ratio < 0,20`) para
  `short_derived_9x16`, `short_01`, `short_02` e `short_03`. O loop de B-roll
  inferior (`broll_with_face_pip`/`split_screen`) nunca emite stub final
  `< 1,80 s`: sobras finais são absorvidas pelo clipe anterior ou
  redistribuídas entre os últimos clipes; todo clipe preparado passa por
  `_verify_prepared_mkv` (duração `>= 85%`, `>= 20_000 B/s` para `>= 2 s`,
  frame `std >= 3.0`, retry com seek preciso e falha fechada
  `short_prepared_clip_corrupt`); `short_standalone` gera
  `edited_audio_envelope.json`; em `broll_with_face_pip` o
  `facepip` fica na safe area superior-direita (`x=596`, `y=200`, `w=324`,
  `h=576` em `1080x1920`, ocupando `y=200..776` acima da zona `lower_third`),
  com crop mais próximo (`zoom_factor=1.35x`), centralizado no rosto e headroom
  superior de ~18%, e borda FFmpeg `drawbox` accent `@0.95:t=10` + externa
  escura `#0F172A@0.70:t=3` no `*_facepip_*.mkv`. A saída do Short é isolada
  em `shorts/_projects/<short>` e `vf-shorts` rejeita
  `short_output_collides_with_parent_job`; Shorts legados gravam em
  `<showcase_out>/<short>/` sem colidir com o job pai.
  Cada Short do showcase gera MoGraphs (`lower_third`, `stat_card`,
  `callout_box`) com título/métrica/callout extraídos da transcrição real do
  Short (fallback determinístico específico do slug) e o `short_01` agenda 4
  `camera_fx` curtos (`3.0..4.5 s`, espaçados `>= 3.0 s`) em vez de blocos
  longos. Em
  `screen_speaker_split` (`short_03`), a V1 recebe `avfilter.crop` fechado
  `1080:960` (944x840 em fonte 1920x1080 e 632x562 em 1280x720, `av.x`
  centralizado em `cx` e `av.y` com headroom `0.42`) com `qtblend` em
  `0 0 1080 960`, divisor `avfilter.drawbox` de `4 px` (`av.y=ih-4`,
  `av.t=fill`, accent `@0.95`) e a tela em V2 `0 960 1080 960`;
  sem segmento de tela no `SceneMap`, V1 mantém crop `0 0 1080 960` e V2 recebe
  `0 960 1080 960`; `broll_with_face_pip` marca a V1 com `hide=True` sob
  B-roll opaco. O tracking
  de rosto usa cascata explícita `face -> saliency -> scene_map_hint ->
  profile_hint -> center`, com fallback garantido por
  `decode_video_frame_rgb` (FFmpeg em pipe binário `text=False`, `RGB24`,
  `320x180`, até 4 amostras uniformes, clamp de timestamp e cache limitado por
  stat) quando OpenCV está ausente/falha; saliência estática/movimento e pele
  usam fallback NumPy puro (YCbCr + gradiente, sem `cv2`), e
  `decode_backend`/`decode_error` são registrados por segmento. O `SceneMap`
  usa o mesmo decode binário + saliência NumPy como fallback, `scene_map_path`
  é propagado aos Shorts derivados via CLI/MCP (`--scene-map-path`) e a
  prioridade de `screen_recording` é preservada no pipeline. A V1 oculta
  (`hide_v1`/`track.hide`) não recebe `qtblend`
  identidade e `screen_speaker_split` sem `screen_recording` mantém
  `avfilter.crop` + split V1/V2; o pipeline herda `SceneMap.dominant_speaker_x`, cacheia
  o tracking por janela, resolve `probe_media` uma única vez por vídeo fonte
  (repassado como `probe=` ao `face_tracker`, com fallback sob demanda para
  callers antigos) e executa o tracking de segmentos independentes em
  `ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2))` preservando a
  ordem determinística de `segment_tracking`. Em `broll_with_face_pip` os
  cortes/encodes `*_facepip_*.mkv` também rodam em paralelo (até 4 workers)
  usando `nvenc_args(probe_nvenc(), quality="preview")` com fallback
  `libx264 -preset veryfast`, temp único `uuid4().hex` + replace atômico e
  ordenação final por índice original; `facepip` vira `AssetEntry` `V4 PiP`
  (`z_hint=35`, `meta["role"]="face_pip"`). Shorts `>= 20 s` recebem 3
  MoGraphs (`lower_third`, `stat_card`/`kpi_counter`, `callout_box`), SFX a
  cada `6..8 s` e `camera_fx` em `short_01`; o standalone de 8 s mantém 1
  MoGraph, 2 SFX e 1 `camera_fx`.
- **Áudio (`vf-audio`):** arquivos SFX preparados são deduplicados por
  `(resolved_source_path, gain_normalize)` e reutilizados no `AssetEntry`/Project
  Bin (um único `<chain>` por origem, mesmo com ganhos/durações diferentes).
  `music_tracks` com `>= 2` faixas (automáticas ou explícitas contíguas) e
  loops de uma faixa são pré-renderizados em WAV contínuo com overlap-add
  NumPy e crossfade real de `1,5 s` (`_render_continuous_music_wav`), gerando
  um único clipe contínuo por seção (abertura `1,0 s`, fecho `1,5 s`, emenda
  entre faixas `<= 0,35 s`; zero filtros `fadein`/`fadeout` `<= 0,05 s` em
  `A3 Música`). Em Shorts (`<= 60 s`), `tight_adaptive` aplica elevação suave
  de `+4,5 dB` apenas em pausas reais `>= 0,25 s` do
  `edited_audio_envelope.json` (e margem final), nunca no fade-in inicial
  `0..1 s` e sem bumps periódicos sintéticos sobre fala ativa; segmentos
  internos de loop têm `t=0` clampado ao ganho real do envelope global.
  Os SFX recebem ganho por categoria (`whoosh`/`click`/`pop`/`hit`) + jitter
  determinístico `±1,5 dB` clampado em `[-21,0, -14,0] dB`, com `base_gain_db=-18.0`,
  `duck_gain_db=-28.0` e envelope/transcrição dos Shorts carregados via
  fallback de diretório. `suggest_audio_cues` distribui SFX em todos os eventos
  de entrada de V2 B-Roll/V3 Motion, aceita `camera_fx` de impacto
  (`punch_in`, `jump_punch_in`, `snap_zoom_in`, `drop_in`) e marcos de
  capítulo, respeitando espaçamento mínimo `>= 4 s` e preenchendo janelas
  visuais `> 28 s` para manter `max_gap <= 32 s`.
  O `vf-broll`/showcase mantém unicidade global de B-roll no orquestrador
  (`candidate_id`, `resolved_source_path`, `file_hash`, `asset_id`/`source_url`
  em `_BrollCandidateSelection`), busca complementar com
  `--exclude-candidate-id`/query alternativa e `--forbid-any-source-reuse` no
  apply, incluindo `hash:<sha256>`; o pool `shared_cache_dir/prepared_broll`
  reutiliza `.mkv`/`.png` por hardlink/cópia atômica e a busca/download do
  `vf-broll` roda em paralelo (`max_workers=6`, timeout `<= 10 s`, vídeo
  limitado a `25 MB`). O diálogo normalizado usa cache estável por fingerprint
  de conteúdo/tamanho do vídeo fonte + `(voice_polish, target_lufs, true_peak,
  timeline)` em `<shared_cache>/audio_cache/`, independente de `output_dir`,
  nome de cópia ou diretório temporário, com fallback local quando o cache
  compartilhado está desligado. A fonte PCM16 48 kHz estéreo é extraída uma
  única vez para `<shared_cache_dir>/source_audio/<video_fingerprint>_48k.wav`
  (reutilizada entre motores e Shorts) e o diálogo editado é montado em RAM
  via NumPy (`np.frombuffer`/slicing) com micro-fade linear de `5 ms` nas
  emendas; diálogo longo (`> 120 s`) usa medição BS.1770 integrada em NumPy,
  `voice_polish`, ganho linear e `alimiter` numa passada (com probe curto do
  delta de polish e correção opcional), sem `normalize_loudness_2pass`, mantendo
  duração sample-exact e cache hit sem spawn FFmpeg; `apply_audio_project`
  registra `dialogue_sec`/`music_sec`/`sfx_sec` em `manifest.meta.timings_sec` e
  nas métricas do estágio, propaga `shared_cache_dir` ao `replay_spec`; os
  provedores HTTP usam timeout `10 s` (`connect=5 s`, `read=10 s`) e abrem
  circuit-breaker imediato no primeiro `429`/timeout keyless
  (`openverse`/`wikimedia`/`archive`), sem consultas redundantes quando
  local/Vault já suprem o `limit`. Para SFX, a atribuição aplica rotação
  round-robin estrita por categoria (esgotando os arquivos disponíveis antes de
  repetir; `max_uses - min_uses <= 1`) e `audio_sfx_repeated_same_file` só é
  emitido quando há viés contra outro arquivo da mesma categoria (`>= 3x`) ou
  uso `>= 5x` em vídeos `> 5 min` (mantendo o aviso legado de arquivo único em
  vídeos curtos). O showcase gera 22 variações acústicas distintas de SFX (6
  `whoosh`, 6 `pop`, 6 `click`, 4 `hit`).
- **Auditoria XML no `/resultados`:** `vf_core.results_audit.audit_kdenlive_xml`
  inspeciona cada `.kdenlive` encontrado e reporta com referência
  `arquivo:tractor/guia` e recomendação acionável:
  `track_name_mismatch`, `long_visual_drought`, `camera_fx_flash_gap`,
  `duplicate_bin_file_hash` (cobrindo `<chain>` e `<producer mlt_service="qimage">`
  no `main_bin`), `mograph_timeline_clustered` (vídeos `>= 180 s` com `>= 75%`
  dos MoGraphs antes de 30% ou últimos 40% vazios), `camera_fx_noop_filter`
  (`qtblend` 100% identidade em V1), `short_duplicate_source_window`,
  `split_screen_missing_crop`, `truncated_chapter_guide`, `invalid_kdenlive_xml`
  (XML malformado não aborta a auditoria), além dos novos checks:
  `orientation_mismatch` (bloqueante: nome `16x9` com profile retrato, `9x16`
  com profile paisagem ou guia `safe_area` divergente do canvas/profile) e
  `entry_exceeds_producer_out` (bloqueante: `<entry out>` maior que o `out` do
  `<chain>`/`<producer>` referenciado, pegando o bug `qimage`); ambos viram
  `blocking_errors` e forçam `composite_status="FAILED"`; e os avisos
  `v2_broll_repeated_resource` (mesma mídia `>= 2` vezes em `V2 B-Roll` de
  vídeo longo `16:9` com `>= 120 s`, sem falso positivo em Shorts split-screen)
  e `camera_fx_micro_gap` (clipe V1 `< 0,50 s` sem FX entre dois clipes com
  `qtblend`). Os 9 gates preventivos adicionais são: bloqueantes
  `pip_fade_before_drawbox` (fade antes de `avfilter.drawbox` em V4 PiP) e
  `suspicious_low_bitrate_asset` (`<chain>` de vídeo no `main_bin` com
  `>= 3 s` e `< 15_000 B/s`, ex.: `facepip_1.mkv` de 79 KB); avisos
  `v2_broll_noop_qtblend`, `v2_broll_micro_flash_gap` (`0,05..1,50 s` em
  vídeo `>= 120 s`), `v2_broll_desert_or_late_start` (1º clipe `> 35 s` ou
  blank interno `> 50 s` em vídeo `>= 180 s`), `camera_fx_collapsed_styles`
  (`>= 6` labels e `>= 50%` dos estilos não-pan com a mesma sequência
  normalizada), `camera_fx_micro_sliver` (V1 `< 0,45 s` com camera_fx),
  `music_loop_micro_fade_dip` (`fadein`/`fadeout` `<= 0,05 s` em A3 Música) e
  `chapter_dangling_or_late` (stopword final PT ou capítulo a `< 15 s` do fim).
  Capítulos limpos exigem `>= 3` palavras, sem stopwords finais
  (`_PT_TRAILING_STOPWORDS`), sem fragmentos de interjeição e com
  `time_sec <= duração - 20 s`. O auditor
  ignora snapshots intermediários `_dados/intermediarios/stages/*.kdenlive`,
  deduplica cópias canônicas do mesmo Short
  (`short_01`/`short_02`/`short_03`/`short_derived_9x16`/`short_standalone_9x16`)
  antes de `short_duplicate_source_window`, classifica `facepip` sob
  `/broll/` como PiP (mantendo `track_name_mismatch` em `V3 Motion`) e aplica
  a polaridade correta de `editorial_checks` (`*_detected`/`has_*`: falha só em
  `True`; `*_ok`/`*_passed`/`*_valid`: falha em `False`). O
  `run_summary.validation_ok`/`validation_errors` acompanha o veredito de
  `final_validation_report.json` (e os run summaries do showcase são
  sincronizados ao relatório final).
- **Higiene do `/resultados`:** `results_audit.py` exclui caches internos
  `_decup_cache/` e `_vf_cache/` de `artifacts_scanned`; deduplica `.kdenlive`
  e `final_validation_report.json` byte-a-byte idênticos por SHA-256 e também
  cópias canônicas do mesmo Short com bytes diferentes (preferindo o
  entregável em `kdenlive/` ou `shorts/` sobre `shorts/_projects/<short>/`),
  evitando achados XML duplicados; `long_silent_gaps_present` ignora gaps já
  resolvidos (`reason="discard"` com `visual_kind != "unchecked"`), mantendo
  aviso apenas para gaps `unchecked` ou mantidos; `tools/audit_results.py`
  força stdout/stderr UTF-8 (`errors="replace"`) e o Markdown é gravado em
  UTF-8 explícito sem mojibake;
  consolida achados de tracking (`shorts_frames_decoded_zero` e
  `shorts_tracking_mode_center`) em 1 entrada por `(short_slug, code)` com
  `segments=[0..6]`, contagem e referência primária ao manifesto
  `<short>/_dados/manifests/shorts.json` (ou `showcase_report.json` como
  fallback); preenche `detail="ok=False sem errors explícitos (ver
  warnings/editorial_checks)"` em `final_validation_failed` quando `errors=[]`;
  e trata `cut_plan.json:repetition_gate_passed=False` como erro bloqueante
  `repetition_gate_failed` (chave ausente não gera falso positivo).
  Também audita `vf-captions` (`captions_plan.json` com `dialogue_count=0` e
  `caption_mode != "off"` gera `captions_empty_dialogues`; `.kdenlive` cujo
  `job_state.json` do mesmo projeto tenha `manifests.captions` exige sidecar
  `<arquivo>.kdenlive.ass` não-vazio, senão `captions_sidecar_missing`),
  `vf-planner` (`edit_plan.json` inspeciona os campos reais do contrato
  (`brolls`/`mographs`/`camera_fx`/`captions`/`music`/`sfx`/`shorts`) e legados
  (`segments`/`blocks`/`actions`), emitindo `planner_empty_edit_plan` somente
  quando todos estão vazios; `fallback_used=True` ou
  `source="deterministic_seed"` gera `planner_fallback_used` como `info`) e
  `vf-vault` (`vault_enum.json` com `tags_by_type`/`audio_ids` vazios gera
  `vault_catalog_empty` como `info`). `progress*.json` saudáveis/concluídos
  (`percent >= 100` ou `status` em `done`/`ok`/`completed`) são omitidos de
  `artifacts_scanned` e não geram ruído; corrompidos viram
  `corrupt_json_artifact` bloqueante e `status` em `error`/`failed` são
  reportados como `progress_failed`. Em `slow_stage_bottleneck`, chaves
  agregadas (`total`, `total_sec`, `elapsed_sec`, `wall_sec`) são ignoradas e
  apenas estágios individuais `> 30 s` geram aviso. `.kdenlive` longos são
  deduplicados por digest canônico que ignora apenas o atributo
  `<mlt root=...>` (preferindo o entregável em `kdenlive/` sobre
  `vf_cut/*_final.kdenlive`/`vf_decup/*_final.kdenlive`), e warnings idênticos
  propagados entre `run_summary.json`, `showcase_report.json` e
  `final_validation_report.json` são normalizados (`stage_msg`/`stage:msg`) e
  consolidados em 1 única entrada com referência primária por motor/projeto
  (sem colapsar `vf_cut` e `vf_decup`).

O validador `vf_core.validator.validate_final_project` verifica XML Kdenlive,
arquivos referenciados, ausência de `.mp4` inesperados, atribuições
obrigatórias, métricas de loudness do estágio de áudio, alpha real dos WebMs,
colisões entre faixas gráficas e o gate de `.ass` (`subtitle_checks`):
sobreposição de `Dialogue:` por camada `Layer` bloqueia com
`subtitle_overlap_detected`, eventos que excedem `kdenlive_duration_sec + 0.5`
geram warning `subtitle_exceeds_timeline` e legenda vazia com fala no
transcript gera `subtitle_empty_with_speech`. Eventos contíguos
(`start_cs == prev_end_cs`) e camadas distintas são válidos.

## Comunicação e cache

- `vf_core.cli_bridge.run_worker_json(command, cwd=..., timeout_sec=...,
  env_extra=...)`: executa subprocesso sem shell com `PYTHONUTF8=1`, exige
  `stdout` JSON objeto e falha com `WorkerBridgeError` (`worker_timeout`,
  `worker_launch_failed`, `worker_failed`, `invalid_worker_json`).
- `vf_core.ctc_utils` centraliza utilitários puros (stdlib + `numpy`, sem
  `torch`/`transformers`) de normalização PT-BR e CTC: `number_to_pt`,
  `normalize_word_for_ctc`, `ctc_char_id`, `viterbi_align_tokens`,
  `fold_text_for_ctc` e `release_cuda_cache()`. `vf-captions` e `vf-decup`
  reutilizam esses helpers e fazem fallback automático `CUDA OOM -> CPU` na
  inferência CTC, liberando o cache CUDA ao final.
- `MediaProbe`/`vf_core.ffmpeg.probe_media` possuem cache LRU em memória
  bounded (`maxsize=512`, `OrderedDict`) indexado por
  `(resolved_path, stat.st_size, stat.st_mtime_ns)`, invalidado automaticamente
  se o arquivo mudar no disco, com `clear_probe_cache()` para testes; quando
  `VF_PROBE_CACHE_DIR` está definido, persistem também
  `<dir>/probe_<sha1(path)>.json` validado por `(resolved_path, st_size,
  st_mtime_ns)` com escrita atômica, reaproveitando `ffprobe` entre
  subprocessos do orquestrador/showcase (JSON corrompido é ignorado e
  reescrito). Preenchem na mesma leitura JSON cacheada do `ffprobe` os campos
  `video_start_time_sec`, `audio_start_time_sec`, `audio_duration_samples` e
  `audio_nb_frames`; `vf_cut.media.probe_media` consome esses campos sem
  segundo spawn. O orquestrador propaga `VF_PROBE_CACHE_DIR=<shared_cache_dir>/
  probe_cache` aos workers CLI e o estágio `finalize` valida o `.kdenlive` uma
  única vez, reaproveitando o XML/relatório em `validate_final_project` e
  `generate_qa_contact_sheet` com validação e QA executando em paralelo. O
  `vf-audio` pula a medição redundante `measure_dialogue_gain_db` quando
  `dialogue_mode == "normalized_wav"` ou `voice_polish != "off"` (sem override
  explícito de `dialogue_gain_db`), usando `measured_lufs`/`true_peak_dbtp` de
  `build_normalized_dialogue_wav`.
- `vf_cut.media.classify_long_gap` usa fast-path de 1 única abertura
  `cv2.VideoCapture` com seek dos frames `160x90` em escala de cinza e fallback
  determinístico FFmpeg; `vf_broll.source_slicer.slice_broll_source` avalia os
  frames centrais das janelas em 1 abertura OpenCV (fallback FFmpeg por
  janela) e paraleliza encodes aprovados em `ThreadPoolExecutor` (máx. 4
  workers) preservando ordem cronológica, com cancelamento e limpeza de
  temporários em falha.
- `vf-studio` (`vf-orchestrator`) mantém `stdout` exclusivamente JSON e envia
  o progresso por estágio a `stderr` com `flush=True` (`--quiet` silencia).
  `--resume` é idempotente e fail-closed: só reaproveita estágios cujo
  `video_fingerprint` confere, cujo SHA-256 do `edit_plan.json` coincide com
  `edit_plan_hash` salvo em `studio_state.json` e cujo manifesto e assets
  aprovados existem em disco; qualquer divergência reexecuta o estágio e os
  downstream.
- O orquestrador usa cache por vídeo/fingerprint em
  `engine_<engine>/profile_<profile>/cache_entry.json`; misturar motores ou
  perfis nunca reutiliza o slot errado.
- O Vault expõe `catalog-enum`/`query-json`/`query-batch-json`/`record-use`/
  `ingest-json`; os workers de mídia consultam o Vault somente via CLI JSON e
  registram uso. `query-batch-json` aceita `{"queries": [...]}` e devolve
  `{"ok": true, "count": N, "results": [{"index": i, "ok": true, "items": [...]}, ...]}`
  usando 1 única conexão SQLite/repositório e 1 única instância de embedder por
  lote; erro em um item retorna `{"index": i, "ok": false, "error_code": ...,
  "items": []}` sem derrubar os demais. `vf_core.vault_client.VaultAdapter
  .query_batch` chama esse subcomando em 1 spawn com fallback transparente para
  `query-json` individual em runners legados; `vf-broll.search_broll_batch` e
  `vf-audio.search_audio_batch` pré-resolvem todas as queries Vault em 1
  `query_batch` (deduplicando IDs usados entre slots no B-roll).
- `catalog-enum` usa cache em disco atômico
  `<data_dir>/_catalog_enum_cache.json` (temp `uuid4().hex` + `os.replace`),
  chaveado por `(db_mtime_ns, db_size, wal_mtime_ns, wal_size,
  schema_version)` — escritas no SQLite em modo WAL invalidam imediatamente.
- `vf_core.kdenlive.compute_kdenlive_file_hash` mantém cache thread-safe
  stat-keyed `(path normalizado, st_mtime_ns, st_size)` com limite de 1024
  entradas e `clear_kdenlive_hash_cache()`, evitando releitura de assets a cada
  compilação do envelope.
- O `validator.py` inclui `subtitle_checks` no `final_validation_report.json`
  com contagem de diálogos, sobreposições por `Layer`, eventos fora da timeline
  e aviso de `.ass` vazio quando há fala no transcript; o `--resume` do
  orquestrador registra `stages_reused` e `stages_executed` no
  `run_summary.json` ao lado de `cache_stats` e `timings_sec`.
- `vf_core.ffmpeg.probe_webm_has_alpha` mantém `_ALPHA_CACHE` thread-safe
  stat-keyed `(normcase(path resolvido), st_mtime_ns, st_size)` (limite 512),
  inclusive para resultados `False`, limpo por `clear_probe_cache()` junto ao
  cache de `probe_media`.
- O `vf-audio` refatorou a costura A1: 1 extração PCM16 48 kHz estéreo da fonte
  para `<shared_cache_dir>/source_audio/<video_fingerprint>_48k.wav` e
  fatiamento/costura em RAM via NumPy (`np.frombuffer`/slicing) com precisão de
  sample e micro-fade linear de `5 ms` nas emendas; `prepare_audio_wav` cacheia
  SFX/música por SHA-256 + parâmetros em `<shared_cache>/prepared_audio/` com
  sidecar de envelope (`leading_silence_sec`/`peak_offset_sec`), materializado
  por `link_or_copy_file` e desligável por `VF_STUDIO_DISABLE_SHARED_CACHE=1`.
  Cues de `motion` posteriores ao último B-roll usam `last_visual_end`.
  O preparo FFmpeg de SFX e faixas musicais únicos no `apply_audio_project`
  roda em `ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2, len(...)))`
  com consolidação ordenada por índice original, mantendo placements,
  `main_bin` e XML `.kdenlive` determinísticos; `shared_cache_dir` é propagado
  a SFX/música/diálogo.
- O `vf-captions` faz 1 extração 16 kHz mono do span `[min_start, max_end]`
  para >= 2 sentenças CTC (1 janela quando só há 1 miss), fatia janelas via
  `wave.setpos()`/NumPy, envolve a inferência em `torch.inference_mode()` com
  fallback `torch.no_grad()` e cacheia a instância do modelo por
  `(model_id, device)` via `clear_aligner_model_cache()`. Sentenças cobertas
  por `aligned_words.json` ou cache CTC não disparam FFmpeg/modelo;
  `_load_edited_audio_16k` também usa 1 extração 16 kHz + costura em memória;
  a resolução de fonte registra `font_resolved` no plano/manifesto/resultado;
  fallback para fonte declarada em `preset.font_fallbacks` é resolução normal
  de plataforma (sem warning) e `caption_font_fallback_used:<pedida>-><resolvida>`
  só é emitido quando nenhuma fonte de `[font_name, *font_fallbacks]` está
  instalada ou quando o fallback fica fora da lista declarada.
- `vf_core.scene_map` redimensiona frames para largura `<= 640px` antes de
  CLAHE/Canny/Haar (coordenadas normalizadas preservadas) e preenche
  `SceneMap.dominant_speaker_x` e `dominant_speaker_y` (medianas ponderadas por
  duração dos segmentos com rosto não-screen) e `screen_recording_ratio`, com
  defaults retrocompatíveis para `scene_map.json` antigos (sem `y` carrega
  `dominant_speaker_y=None`). `choose_safe_pip_corner`
  usa esses segmentos para `pip_corner="auto"`.
- `vf_core.qa_sheet` compartilha 1 único render MKV de fallback por chamada de
  `generate_qa_contact_sheet` (cache protegido por lock), extrai timestamps em
  paralelo com `ThreadPoolExecutor(max_workers=min(4, max(1, len(timestamps))))`
  mantendo a ordem determinística da grade, usa `-ss <t>` antes de `-i <video>`
  (fast input seek) nas extrações FFmpeg, calcula telemetria visual por frame
  (`mean_luma`, `std_luma`, `is_black`, `is_low_contrast`) e devolve
  `visual_qa` no JSON, com alerta/destaque no `qa_report.html`;
  `extract_thumbnail_candidates` usa 1 abertura OpenCV `VideoCapture` com seek
  por frame, fechando em `finally` e caindo para FFmpeg paralelo (até 4
  workers, ordem preservada) em ausência/falha.
- B-rolls preparados são cacheados em
  `<shared_cache>/prepared_broll/<sha256_key>.<ext>` (chave = SHA-256 do fonte
  + operação/geometria/fps/recorte/duração/fit_mode), materializados por
  `link_or_copy_file`/temp único `uuid4().hex` + `os.replace` e desligados por
  `VF_STUDIO_DISABLE_SHARED_CACHE=1`; `apply_broll_project` aceita
  `shared_cache_dir` explícito e o preparo FFmpeg dos B-rolls únicos roda em
  `ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2, len(tasks)))`
  preservando a ordem determinística dos `AssetEntry` e a thread-safety do
  `TaskProgress`. A detecção de duplicata de origem (`broll_duplicate_source_detected`)
  mantém checagem estrita para imagens pelo mesmo caminho resolvido e, para
  vídeos, só alerta/rejeita quando duas janelas do mesmo vídeo se sobrepõem ou
  têm `abs(source_in_a - source_in_b) < max(3.0, min(dur_a, dur_b))`, permitindo
  fatias disjuntas (`>= 3.0 s`) sem falso aviso; com
  `forbid_any_source_reuse=True` qualquer reutilização de
  `resolved_source_path`/`candidate_id`/`source_url` levanta
  `ValueError("broll_duplicate_source_forbidden")`. O `vf-broll` também aplica
  fallback em cascata quando a busca primária de um slot retorna
  vazia/filtrada/rate-limited (query visual genérica EN rotativa +
  `local_media_dir`/pool disponível), emitindo `gap_unfilled` apenas quando
  nenhuma fonte tem ativo válido.
- `vf-mograph` e `vf-broll` suportam `defer_compile=True`/`--defer-compile`
  (default `False`, retrocompatível): renderizam/preparam mídia e gravam
  `manifests/motion.json`/`manifests/broll.json` sem tocar `job_state.json` nem
  compilar `.kdenlive`. O orquestrador usa esse modo em paralelo apenas quando
  os timestamps já estão fixados no `EditPlan`.
- `vf_core.workspace.export_portable_kdenlive` exporta bundles Kdenlive
  autocontidos: copia recursos referenciados para `media/` (colisão de
  basename com prefixo `<hash6>_`), copia o sidecar `.ass`, reescreve
  `root="."`, `resource`, `subtitlesList` e `av.filename` para caminhos
  relativos POSIX, valida com `validate_kdenlive_file` e falha fechado com
  `missing_resource:<path>`. O `dashboard.html` lê `_dados/state/run_metrics.json`
  e renderiza a tabela "Tempo por Estágio" (seção omitida se ausente/corrompido).
- `videoflow.bat clean` delega para `tools/clean_workspace.py` (dry-run por
  padrão) com `prune_video_cache`/`prune_media_pool`, limpeza de `data/tmp/` e
  `TesteRapido/showcase_out/` opt-in; remove com segurança diretórios
  `_decup_cache/` em pastas temporárias de saída/showcase e `progress*.json`
  concluídos dentro das áreas limpas (preservando `progress*.json` em
  andamento/erro e `.kdenlive` finais/`.kdenlive.ass` inclusive no modo
  `--include-showcase`); caminhos protegidos (`Legado/`, `.git/`,
  `packages/`, `data/*.db`, mídia aprovada e `.env`) nunca são removidos.

## Pipeline editorial e TesteRapido

1. `decup` — um dos motores (`vf-cut` ou `vf-decup`) via protocolo unificado,
   gera `JobState`, `BaseTimeline`, `EditedTranscript`, `AudioEnvelope` e o
   `.kdenlive` base.
2. `plan` — resolve a `RecipeSpec` da receita e valida `_dados/state/edit_plan.json`;
   com `vf-planner` em `llm_api` (ou MCP `brief_only`) gera via LLM, ou valida
   plano determinístico `--edit-plan`/`explicit_plan`. O `JobState` guarda
   `edit_plan.json` + `planner_brief.json`; violações falham fechadas.
   `vf-studio plan-only` executa apenas `decup` + `plan` (incluindo scene map)
   para revisão manual antes do render, e `run --edit-plan` revalida o JSON
   revisado antes de qualquer worker (`file_not_found`/`invalid_edit_plan`).
3. `broll` — `vf-broll` busca/aplica B-roll vídeo/imagem em V2; PiP do narrador
   em V3 quando solicitado (automático por slot via `pip_narrator`). Em
   `vault_first` (default do orquestrador), o Vault é consultado primeiro e a
   cascata externa com APIs configuradas em `~/.vf-studio/.env`/`.env` completa
   lacunas, score baixo ou indisponibilidade do Vault, com warnings
   `broll_vault_fallback_to_external`/`broll_vault_unavailable_fallback_external`;
   `vault_only` ou `--no-external-fallback` permanecem estritamente offline. Em
   `multi_source`, `source_slicer.slice_broll_source` fatia cada
   `b_roll_source` em candidatos locais de `3.0–6.0 s` (FFmpeg + Pillow/NumPy,
   descartando pretos/estáticos/duplicados) e `search_broll` prioriza
   `source_broll_paths` após `vault_asset_id` explícito e antes das APIs
   externas; o orquestrador probeia a duração real e distribui `source_in_sec`
   em round-robin dentro de `[start_sec, end_sec]`; `pip_source_path`/
   `pip_face_box` são propagados ao estágio.
4. `mograph` — `vf-mograph` renderiza cards/templates/site 3D em WebM VP9 Alpha
   (13 cards unificados, `site_3d` e templates nativos; templates desconhecidos
   falham com `unknown_mograph_template`) e aplica `camera_fx` na V1. O
   sidecar `<arquivo>.webm.manifest.json` preserva `timing`/`asset_timings`
   (`peak_frame_ms`, `duration_ms`, `content_hash`) para o sync de SFX. Quando
   há `EditPlan`, `mograph` e `broll` podem preparar em paralelo com
   `--defer-compile` e consolidar manifestos/job state uma única vez no
   orquestrador; caso contrário rodam em sequência (`motion` -> `broll`).
5. `audio` — `vf-audio` normaliza diálogo (`-16 LUFS` alvo), reutiliza a fonte
   PCM16 48 kHz cacheada em `<shared_cache_dir>/source_audio/` e monta
   `dialogue_a1_norm.wav` em RAM via NumPy com micro-fade linear de 5 ms nas
   emendas (sem clicks), música com ducking e SFX alinhados
   (`peak_frame_ms`) com rotação round-robin por categoria. O áudio usa
   `vault_only` e
   `allow_external_fallback=False` por padrão; fallback externo só ocorre com
   opt-in explícito (`--audio-allow-external-fallback`).
6. `captions` — `vf-captions` gera `.ass` nativo respeitando safe area e
   anti-colisão; `smart` seleciona momentos. O `vf-decup export` grava
   `aligned_words.json` atômico (`48000 Hz`, `entries: [{text,start_sample,
   end_sample}]`) e registra `cut_aligned_words_path` no `JobState`, permitindo
   ao `vf-captions` reutilizar alinhamentos sem rodar o modelo CTC novamente.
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
efeito). O layout do `showcase_out` mantém `motion_apply_result.json` apenas
em `<engine>/_dados/state/` (nunca solto em `_dados/state/` raiz), unifica o
stem dos arquivos de estado em `<video_stem>_<engine>_base_timeline.json`/
`<video_stem>_<engine>_job_state.json` (removendo órfãos
`<video_stem>_base_timeline.json`/`<video_stem>_job_state.json`) e grava JSONs
de Shorts como `{slug}_motion_items.json`/`{slug}_music.json`/`{slug}_sfx.json`
sem prefixo duplicado `short_short_*`. Falha de um motor mantém o HTML com o
erro e retorna exit code `1` (fail-closed). O runner tenta `vf-decup` nativamente primeiro; só em
`error_code="aligner_unavailable"` executa o seed determinístico derivado do
`vf-cut` e reexecuta planner/export reais, marcando `execution_mode` como
`seeded_fallback_aligner_unavailable` (ou `native`) em `showcase_report.json` e
no comparativo.

## Fronteiras de release e documentação local

- `Legado/` é referência histórica somente leitura e é excluído de Git,
  Repomix e do ZIP de release.
- `scripts/pack_repomix.py` sincroniza `output.filePath` dos configs
  versionados (`1.0.17`), incluindo o consolidado, os três recortes por área
  (`src`, `src-core-decup`, `src-media-vault`) e o recorte dedicado de
  Interfaces, APIs e MCPs (`repomix.interfaces-apis-mcps.config.json`), que
  reúne CLIs, FastMCP/registro de MCPs, adapters/HTTP/Web/UI, provedores de
  APIs externas, contratos, modelos, comandos OpenCode, receitas, canais,
  temas e guias; gera ainda um repomix individual
  `repomix-videoflow-v<versão>-pkg-<pacote>.md` para cada subprojeto
  `packages/*/pyproject.toml` (src, testes, docs, templates e configs do
  subprojeto, sem mídia/caches/`Legado/`) e falha fechado se
  `repomix`/`npx` faltar, se o arquivo sair vazio ou se o conteúdo incluir
  entradas de origem `Legado/`; os configs incluem
  `packages/vf-planner/src/**/*.py` e `packages/vf-planner/AGENTS.md`.
- `scripts/build_release.py` valida lint e testes transversais, inclui no ZIP
  `tools/clean_workspace.py` e
  `packages/vf-broll/src/vf_broll/source_slicer.py`, exige
  `packages/vf-planner` (com README), `packages/vf-vault/AGENTS.md`,
  `docs/MIDIA_APROVADA.md` e `recipes/testar_vf_decup.md`, exige
  coerência de versão entre `pyproject.toml`, `mcp_registry.json` e
  `videoflow.bat`, coleta os arquivos permitidos, normaliza `.bat` em CRLF,
  bloqueia `Legado/`, `.env`, caches, `TesteRapido/`, `releases/`,
  `packages/vf-vault/.../render/templates/` e `pipeline/export.py` (FCPXML),
  gera o ZIP Windows `videoflow-studio-v1.0.17-windows.zip` e
  `SHA256SUMS.txt`, verifica o pacote com `--verify-zip` e publica o GitHub
  Release `v<versão>` via `gh` (ZIP + Repomixes consolidados e por
  subprojeto + `SHA256SUMS.txt`, marcado como Latest). No fluxo padrão de
  release, o script incrementa a versão
  automaticamente (`--bump patch` padrão; `minor`/`major` opcionais), atualiza
  todas as referências versionadas, executa todos os Repomix (consolidados +
  Interfaces/APIs/MCPs + um por subprojeto), faz commit, cria a
  tag anotada `v<versão>` e envia branch/tag ao `origin` antes de criar um novo
  GitHub Release (nunca reutiliza release/tag existente); use
  `--no-publish-github --no-git-push --bump none` para build local offline.
