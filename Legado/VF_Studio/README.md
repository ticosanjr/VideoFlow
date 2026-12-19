# VF Studio

Workspace único das ferramentas de edição VF:

Foco exclusivo em **Kdenlive** (projetos `.kdenlive` cumulativos,
sem exportadores para outros editores):

| Componente | Versão | Papel |
| --- | --- | --- |
| [`vf-core`](vf-core/README.md) | 1.20.0 | Primitivas compartilhadas de mídia, contratos de transcrição e revisão |
| [`vf-cut`](vf-cut/README.md) | 5.5.0 | Motor standalone de decupagem com MCP, planner e export Kdenlive-first |
| [`vf-captions`](vf-captions/README.md) | 1.19.0 | Legendas karaoke seletivas `.ass`/`.srt` nativas do Kdenlive |
| [`vf-broll`](vf-broll/README.md) | 1.20.0 | B-roll free com fallback keyless, Ken Burns e compilação Kdenlive-first |
| [`vf-audio`](vf-audio/README.md) | 1.19.0 | Música/SFX free, ganho `-16 LUFS`, ducking e compilação Kdenlive-first |
| [`vf-shorts`](vf-shorts/README.md) | 1.18.0 | Shorts 9:16 com face tracking, full-face, split-screen e screen_speaker_split |
| [`vf-motion`](vf-motion/README.md) | 1.18.0 | Web Animation com alfa real, 2.5D e texto atrás do apresentador |

## Origem

Este repositório é um snapshot de
[`ticosanjr/vf-cut`](https://github.com/ticosanjr/vf-cut) no commit
[`f02a7e0`](https://github.com/ticosanjr/vf-cut/commit/f02a7e0)
(`docs: clarify v4.4.1 core extraction layout`), que corresponde a
**vf-cut 4.4.1 + vf-core 1.0.0**.

O histórico Git anterior, as tags e os releases antigos do `vf-cut` **não**
foram transportados. Veja [MIGRATION.md](MIGRATION.md).

## Estrutura

```text
vf-studio/
├── instalar_vf_studio.bat          # instalador único
├── preparar_pasta_vf_studio.bat    # preparador único
├── baixar_assets.bat               # assets opt-in (matte/aprovados)
├── mcp_registry.json               # pacotes + MCPs disponíveis
├── tools/vf_studio_setup.py        # motor compartilhado
├── TesteRapido/                    # criado pelo instalador
├── vf-core/                        # biblioteca compartilhada
├── vf-cut/                         # motor de decupagem
├── vf-captions/                    # legendas karaoke Kdenlive-first
├── vf-broll/                       # B-roll free + Ken Burns Kdenlive-first
├── vf-audio/                       # música/SFX free + ducking Kdenlive-first
├── vf-shorts/                      # Shorts 9:16 (face tracking + split)
├── vf-motion/                      # Web Animation alfa + 2.5D + texto atrás
├── recipes/                        # /teste-completo, /decupar, /youtube, /shorts
├── docs/MIDIA_APROVADA.md          # biblioteca local de mídia aprovada
├── .env.example                    # modelo de chaves gratuitas opcionais
├── _vf_cache/                      # cache compartilhado por vídeo (1x Whisper)
├── _dados/ (nos projetos)         # estado/manifestos/assets/legendas/revisão
├── releases/                       # uma pasta por versão, no máximo 3
```

## Novidades v3.7.0

Consolidação final sobre a v3.6.0 com as 4 fases de otimização/blindagem
e o alinhamento de receitas, wrappers e release:

- **`vf-core` 1.20.0**: `organize-output` fail-closed com `--dry-run`/`--force`
  (nunca move workspace, `source_video` ou `.kdenlive.ass`); `text_corrections`
  decimal-safe (`"BENT 4 .1"` -> `"Bento 4.1"`); `qa-sheet` paralelo;
  `v3_v4_graphic_overlaps` ignora pares do mesmo `text_behind` e validação
  com `missing_files_count` + `audio_loudness` unificados.
- **`vf-cut` 5.5.0**: `verify` ignora decimais quebrados (`1 .1`/`2.` + `2`);
  `_phonetic_stumble` não confunde pergunta (`começo?`/`Como`); reinícios
  encadeados na cauda viram um único `trim_end_before_word_index`;
  `_annotate_destructive_trim` evita `trim_start` que inverte take;
  `auto_apply_safe_actions=True` primeiro sem lista manual e depois
  `update_mode="merge"` com `add_*`; glossário pós-transcrição limpo.
- **`vf-broll` 1.20.0 + `vf-shorts` 1.18.0**: `broll_suggest_slots` fecha
  1 vídeo + 1 imagem a cada 45 s; queries novas e fallback rotativo; filtro
  negativo por domínio; auto-âncora, deduplicação e reposicionamento fora de
  `screen_recording`; `applied_video_paths` em `broll.json` e
  `vf-shorts` carrega automaticamente `bottom_media_paths` do job pai.
- **`vf-motion` 1.18.0 + `vf-audio` 1.19.0 + `vf-captions` 1.19.0**:
  coerção `kind=<template>`, letreiro em 2 linhas, matte em paralelo com
  lote HTML (`matte_progress`) e proteção de `V2` no `enforce_reading_time`;
  `audio_search_batch` paralelo com fallback keyless após Coverr 404; smart
  captions 12–22% com `avoid_windows` e `text_corrections` no `.ass`.
- **Receitas e release**: `teste_completo`/`youtube` usam `audio_search_batch`,
  `avoid_screen_recording=True`, `organize-output --dry-run` e reuso
  automático de B-rolls nos Shorts; wrappers sincronizados para
  `vf-studio v3.7.0`; 3 Repomix `v3.7.0` e assets completos.

## Novidades v3.6.0

Consolidação final sobre a v3.5.0 fechando os defeitos reais e melhorias
levantados na execução `/teste-completo`:

- **Shorts com B-roll cover total e rosto preservado**: `vf-shorts` 1.17.0
  prepara `.mkv` cover+Ken Burns em `_dados/assets/broll/` para o B-roll
  inferior (1080×960/1080×1920, zero letterbox/bleed) e mantém o
  apresentador no `screen_speaker_split` com `fallback_pip` quando o
  primeiro segmento é tela sem rosto.
- **B-roll na palavra e busca resiliente**: `vf-broll` 1.19.0 usa lead
  padrão `0.5 s` (máximo `1.0 s` antes da palavra-alvo), queries visuais
  abstratas limpas, prioridade `>= 1920 px`, fallback medium do Pixabay e
  metadados completos em `broll.json`.
- **Decupagem cirúrgica**: `vf-cut` 5.4.0 realinha clipes restaurados em
  `merge`, devolve erros semânticos estruturados com `fix_hint` em
  `add_trim_clips`, sugere trim na cauda anterior no `verify`, aceita
  equivalência numérica (`4`↔`quatro`) e filtra ruído do glossário.
- **Motion e áudio robustos**: `vf-motion` 1.17.0 separa
  `matte_timeout_sec`, extrai matte a até 15 fps preservando a duração,
  atualiza snapshots com `current_item`/`eta_sec` em tempo real (inclusive
  no matte de `tb01`), garante `spoken_text` real no `cadence_fill`
  (`allow_cadence_fill=False` suprime fills), adapta o dock a gravações de
  tela (`bottom`/`top_left`) sem warning falso e `vf-audio` 1.18.2 só
  remove extensões de áudio no `cleanup_unused_audio_pool` (preservando
  `progress*.json`).
- **Core/validador/receitas**: `vf-core` 1.19.0 mapeia dinamicamente
  trilhas de vídeo (`V4` explícito como `presenter_matte`/`unused`),
  expõe `broll_windows_eligible`/`broll_windows_screen_skipped` e
  `broll_anchor_lead_warnings`, aceita `qa-sheet` sem `--output-dir`,
  aplica `text_corrections` multi-palavra em `text` e `words`,
  `clean_project_cache` preserva mídia referenciada por Shorts e retorna
  `kept_referenced_count`; receitas sincronizam `--output-dir` dos Shorts,
  `text_corrections={...}` no `cut_export` e regra B-roll
  (`0.5 s` ideal, máximo `1.0 s` antes da palavra-alvo).
- **Receitas e release**: wrappers `.bat` sincronizados para
  `vf-studio v3.6.0`, Repomix v3.6.0 com splits sem compressão e bundle
  Windows/Python atualizados.

## Novidades v3.5.0

Consolidação final sobre a v3.4.1 fechando os requisitos da execução
`/teste-completo`:

- **Shorts `screen_speaker_split` real**: `vf-shorts` 1.16.0 aplica
  close-up fechado no rosto do apresentador em V1 (`qtblend` puro, sem
  `avfilter.crop`) e tela em zoom 1080×960 pré-cortada longe da facecam
  em V2 (zero vazamento), com `caption_size="grande"`/
  `caption_position="lower_third"` em todos os layouts e clamp de ratios
  em `shorts_suggest_hooks`.
- **Motion resiliente**: `vf-motion` 1.16.0 remove `-vsync` (FFmpeg
  9.0.2), amplia o fallback de matte de `text_behind` para
  `ValueError`/`CoreMediaError`/`OSError` sem abortar o lote e atualiza
  `motion_apply_result.json` a cada item; `baixar_assets.bat` usa
  `%ROOT%` absoluto.
- **Legendas padrão definitivo + scene_map/pool**: `vf-core` 1.18.0 e
  `vf-captions` 1.18.0 padronizam vídeos longos 16:9 em `media`+`bottom`
  e Shorts 9:16 em `grande`+`lower_third`; `scene_map` detecta PiP nos 4
  cantos com CLAHE/`alt2`; `prune_media_pool` e
  `vf-core cache-prune --include-pool` limpam o pool global.
- **Decupagem/B-roll**: `vf-cut` 5.3.0 impede tocos no
  `auto_apply_safe_actions`, ignora `"IA"`/`"ia"` e falsos
  `autocorrection`; `vf-broll` 1.18.0 impõe piso de 2,0 s por slot e
  queries visuais 100% EN.
- **Receitas e release**: receitas alinhadas (longos `media`+`bottom`,
  Shorts `grande`+`lower_third`, `_dados/revisao/review_broll.html`),
  wrappers v3.5.0, Repomix v3.5.0 com splits sem compressão e bundle
  Windows/Python atualizados.

## Novidades v3.4.1

Polimento sobre a v3.4.0 fechando os bugs objetivos da
auditoria pós-release:

- **Anticolisão `_dados/legendas/` restaurada**: `vf-motion`
  lê `captions_plan.json`/`caption_plan.json` do layout novo
  e sincroniza `screen_zone` com o `dock` resolvido (legendas
  sobem com `\an8` sob gráficos de rodapé); `dock` exposto no
  `motion_render_graphic` standalone e no CLI.
- **Cache hit com paridade**: `search_broll`/`search_audio`
  persistem o catálogo do output atual mesmo em hit e o
  broll respeita `_used_ids` sem duplicar candidatos entre
  queries do lote.
- **Caminhos `_dados/` consistentes**: `dashboard.html` e
  `YOUTUBE_UPLOAD.md` em `_dados/relatorios/`,
  `broll_candidates.html` em `_dados/revisao/`, catálogos
  acessíveis pós-`organize-output` via `catalog_search_dirs`,
  snapshots `stages/` com sidecar `.kdenlive.ass` e
  `project_name` explícito preservando o stem exato.
- **Receitas/AGENTS realinhados** e Repomix split sem
  compressão (`"compress": false`) para inspeção integral.

## Novidades v3.4.0

Correção dos bloqueadores P0 observados no Kdenlive real e dos
achados P1/P2 da execução `/teste-completo` sobre a v3.3.0:

- **Legendas nativas de volta no Kdenlive**: o compilador grava
  o sidecar `<projeto>.kdenlive.ass` ao lado do `.kdenlive`
  com `subtitlesList` relativo; o `vf-captions` 1.17.0 emite
  sempre o estilo `Default` (UTF-8 sem BOM), o tidy preserva o
  sidecar na raiz e o token `"ex -diretores"` virou
  `"ex-diretores"`.
- **Rosto livre nos letreiros**: sistema de dock face-safe nos
  16 templates do `vf-motion` 1.15.0 (laterais alternadas para
  apresentador centralizado, nunca `center` em auto), alto
  contraste, guarda `scene_map` no `text_behind` e contadores
  precisos de `motion_status`.
- **Rotação e pré-voo**: `MediaProbe` expõe `rotation` e
  dimensões de exibição; B-roll rejeita vídeo 90°/270° em
  `landscape`, ancora só dentro da janela do slot, desloca
  slots em janelas de 45 s com tela e avisa imagem <1600px;
  hooks de Shorts ganham razões de `scene_map` com penalidade
  anti-PiP, `screen_speaker_split` não duplica mais a
  apresentadora e mídia inferior rotacionada é normalizada.
- **QA e progresso**: contact sheet em toda a duração do Short
  com ponto estável de motion, `trim_end` cirúrgico no verify
  do `vf-cut` 5.2.0 (em vez de descartar clipe longo),
  `replace_dropped_previous_trims` no `dry_run`, rotação de
  SFX no replay do `vf-audio` 1.18.0 e CLI tolerante a
  `BrokenPipeError`.

## Novidades v3.3.0

Correção de todos os defeitos P0/P1/P2 das 4 sessões reais
(`/teste-completo`, `/dark-channel`, `/short-split-broll`,
`/short-viral`) sobre a v3.1.0:

- **Shorts sem letterbox**: `full_face` virou cover-fill
  `qtblend` (sem `avfilter.crop` rejeitado pelo MLT), com
  `camera_fx` composto sobre o transform base e provado por
  pixel real no melt; PiP de canto ganha zoom 1.45× + warning.
- **DarkChannel 100%**: `full_cover` sem o recorte de 0,10 s,
  fechamento contíguo pós-overlap e `.mkv` com margem de
  +0,12 s — `validate-project` bloqueia (`ok=false`) com gaps.
- **Layout `_dados/` unificado**: nada de cópia de
  `job_state` para a raiz nem `_job_state_1.json`; Shorts
  herdam `short_XX.kdenlive` automaticamente em todos os
  pacotes; HTMLs de revisão com links relativos válidos.
- **Cache compartilhado completo**: `scene_map.json` e
  `text_corrections` viajam no clone da base, pool global de
  mídia em `~/.vf-studio/pool/{broll,audio}` (respeitando
  `VF_STUDIO_DISABLE_SHARED_CACHE`) e `vf-core melt-path`.
- **`vf-cut` 5.1.0**: defaults unificados (`tight`),
  `replace` preserva alucinações, aviso prévio de trim
  destrutivo, probe local por palavra no verify e stopwords
  PT fora do glossário sugerido. No Windows, use
  `uv run --project vf-cut` para manter a `cublas64_12.dll`
  (CUDA) ativa nos comandos do `vf-cut`.
- **Legendas na densidade alvo**: `smart_captions_per_min`
  vira alvo real (com fill determinístico), paridade
  `suggest`↔`generate`, `min_gap_sec` exposto e herança de
  `text_corrections` do job.
- **`vf-broll` 1.16.0**: filtro estrutural
  `allow_ai_generated`, dedup com `exclude_candidate_ids` e
  queries visuais EN limpas; **`vf-motion` 1.14.0**:
  `motion_status` ao vivo confiável.

## Novidades v3.1.0

Faxina profunda sobre a v3.0.0, fechando os defeitos
remanescentes dos projetos reais:

- **Fingerprint SHA-256 completo**: o cache `_vf_cache/` é
  chaveado pelo SHA-256 streaming do arquivo inteiro (1 MiB por
  bloco) — cópias com outro `mtime`/nome reusam a mesma base e
  1 byte alterado invalida. `vf-core cache-prune <cache>` expira
  entradas antigas/excedentes (fail-closed), e
  `VF_STUDIO_DISABLE_SHARED_CACHE=1` desliga o cache
  compartilhado em analyze/export/reuse.
- **Escrita nativa em `_dados/`**: validator, QA sheet, review
  e timeline occupancy resolvem caminhos contra a raiz do
  projeto e gravam relatórios direto em `_dados/relatorios/`
  (sem links HTML quebrados a partir de `_dados/revisao/`).
- **`vf-cut` 5.0.0 sem legado**: removidos Recut, Resolve,
  Premiere e o renderizador FFmpeg; `preview`/`final` são
  opt-in renderizando o `.kdenlive` via melt. O `verify_audio`
  incremental agora marca janelas sujas por junções de *source*
  em coordenadas editadas atuais, e a CLI ganhou
  `reuse-or-status` (paridade total com o MCP).
- **Loudnorm unificado**: `normalize_loudness_2pass(pre_filter=...)`
  no `vf-core` é a única implementação (o `vf-audio` delega).
- **Shorts sem PNGs em disco**: face tracking lê frames em RAM
  via `cv2.VideoCapture` (fallback por pipe raw) e a QA sheet
  dos Shorts grava em `_dados/relatorios/`.

## Novidades v3.0.0

Versão definitiva consolidada sobre a v2.15.0:

- **Cache compartilhado por vídeo** (`_vf_cache/`): Whisper,
  decupagem, scene-map e diálogo normalizado rodam **1 única vez
  por vídeo** entre todos os projetos/formatos (fingerprint
  SHA-256 streaming do arquivo inteiro; `vf-core cache-prune`
  expira entradas antigas/excedentes).
- **Pasta limpa** (`_dados/`): raiz do projeto só com
  `.kdenlive`/`.mp4` finais; estado, manifestos, assets,
  legendas, revisão e relatórios em `_dados/` (+ `run_metrics.json`).
- **Shorts centrados**: fim do duplo-crop `avfilter.crop` +
  `qtblend` (crop único exato no `full_face`), tracking
  multi-frame com mediana robusta e `AudioEnvelope` fatiado.
- **`vf-cut` 4.5.0**: descongelado e deduplicado contra o
  `vf-core`, `targets=["kdenlive"]` default, verify incremental
  por intervalos de *source* e auto-apply em lote com
  realinhamento CTC.
- **`dark_channel` sem tela preta**: `full_cover` contíguo sem
  teto de slots, gaps fechados no envelope, ocupação
  `v1_camera_fx` respeitada e ducking anti-pumping unificado.
- **Coordenação entre camadas**: `camera_fx` evita V2/V3/V4/tela,
  cascata pós-review (`refresh_downstream_stages`) em broll e
  motion, e legendas smart com 3 tamanhos × 3 posições.

## Novidades v2.15.0

- **Legendas em 3 tamanhos e 3 posições** (`vf-captions` 1.14.0 +
  `vf-core` 1.13.0): `caption_size` (`pequena` 1.0x, `media` 1.3x,
  `grande` 1.6x com quebra proporcional), `caption_position`
  (`bottom`/`lower_third`/`center`), `size_rotation` por momento
  e defaults por perfil de canal; a contact sheet de QA agora
  amostra frames com legenda por estilo.
- **Cortes limpos**: B-rolls colados na V2 sem flash preto na
  emenda (`transition="cut"`/`fade` no `vf-broll` 1.14.0).
- **Cascata pós-review desacoplada**: `broll_apply_review`
  recalcula áudio/legendas via `vf_core.refresh_downstream_stages`
  (`replay_spec` + `vf-audio replay`/`vf-captions replay`), sem
  imports entre pacotes irmãos.
- **Shorts sem loop curto** (`vf-shorts` 1.11.0): aviso/trava
  `short_bottom_media_excessive_loop` e tamanhos de legenda
  recomendados por layout.
- **`vf-cut` 4.4.1 cirúrgico**: `verify_audio` incremental por
  chunk com margem ±3,0 s e cache por hash de PCM.

## Novidades v2.14.0

- **Motion sem travamento** (`vf-motion` 1.12.0): Chromium
  persistente por lote VP9a com alfa real, progresso por item
  com ETA em `motion_apply_result.json`, modo `background=True`
  com `motion_status`/`motion_cancel` e `duration_sec` derivando
  `end_sec` automaticamente.
- **Cleanup seguro** (`vf-core` 1.12.0 + `vf-broll`/`vf-audio`
  1.13.0): coleta recursiva de referências protege mídia de
  Shorts/jobs derivados; filtro AI no apply de B-roll, âncoras
  diversificadas, breaker do Coverr 404 e ducking sem pumping.
- **`vf-cut` 4.4.1 tolerante**: `align_scope="all_kept"` pula
  clipes tokenless, cache de `verify_audio` por assinatura,
  `auto_apply_safe_actions` com rollback e `text_corrections`
  compartilhado via `JobState`.
- **Legendas transparentes** (`vf-captions` 1.13.0): veto de
  frase incompleta no `smart`, `selection_diff` explicado e
  métrica CTC em sentenças + palavras.
- **Hooks limpos** (`vf-shorts` 1.10.0): penalidade de CTA
  (−2,5) e separação mínima de 15 s entre hooks em vídeos longos.

## Novidades v2.13.0

- **Zero piscar nas legendas** (`vf-captions` 1.12.0):
  contiguidade exata em centissegundos dentro do chunk, bridge
  inter-chunk de até 0,40 s e nenhum `\fad` em transições
  contínuas; densidade smart por minuto e `allow_over_broll`
  herdados do perfil.
- **B-roll específico** (`vf-broll` 1.12.0): queries genéricas de
  1 palavra expandidas para cenas visuais concretas, corte mínimo
  de relevância online e modos `dense`/`full_cover` de cobertura.
- **6 movimentos de câmera híbridos** (`vf-motion` 1.11.0):
  `zoom_in`, `zoom_out`, `drop_in`, `drop_out`,
  `drop_in_slow_zoom_out` e `slow_zoom_in_drop_out` com corte seco
  de 1 frame, modo híbrido (semântico + cadência) e herança de
  `camera_fx_*`/`motion_graphics_enabled` do perfil.
- **Áudio puro + DarkChannel**: `vf-cut` envolve `.wav`/`.mp3`
  em canvas `.mkv` preto (zero MP4) propagando `hide_v1`;
  `vf-audio` respeita `music_enabled`/`sfx_enabled`;
  `vf-shorts` ganha `faceless_broll` e `split_screen` com
  `bottom_media_paths` rotativos.
- **10 comandos dedicados**: `/paula-simples`, `/paula-full`,
  `/dark-channel`, `/tech-demo`, `/news-rapido`, `/aula-limpa`,
  `/short-viral`, `/short-demo`, `/short-split-broll` e
  `/short-dark` (14 receitas no total), 9 perfis de canal e
  abertura automática da pasta de aprovados no
  `baixar_assets.bat`.

## Novidades v2.12.1

- **Hotfix de completude da v2.12.0**: extra `vision`
  (`opencv-python-headless`) no `vf-core` para o `scene-map`
  standalone, cache do classificador Haar, filtro de janelas
  bloqueadas nos thumbnails `.kdenlive` e auditoria das linhas
  truncadas (`vf-broll` 1.11.1, `vf-audio` 1.11.1).
- **Ergonomia para o LLM**: `vf-core script` +
  `<stem>_edited_script.txt` no `cut_export`,
  `locate_phrase(which="edited"|"source")` e
  `shorts_locate_phrase` com `make_tool_guard` no `vf-shorts`.

## Novidades v2.12.0

- **Barramento de dados compartilhado** (`vf-core` 1.10.0):
  `JobState` ganha `channel_profile`, `source_transcript_path`,
  `audio_envelope_path`, `scene_map_path` e `glossary` opcionais;
  `EditedWord.timing_source` (`whisper`/`ctc`), `locate_phrase`
  determinística, `render_compact_script`,
  `sanitize_transcript_text`, `timeline_occupancy`, `scene_map`
  (rosto/tela por segmento) e `mcp_common` para os MCPs.
- **Publicação limpa no `vf-cut`** (4.4.1 cirúrgico): CTC embutido
  no `edited_transcript.json`, `source_transcript` preservado,
  `edited_audio_envelope.json` e tool `cut_locate_phrase`.
- **Posicionamento por frase**: `anchor_phrase` no `vf-broll`
  (com `broll_candidates.html` e proteção de gravação de tela via
  `scene_map`) e `anchor_text` unificado no `vf-motion`, que ganha
  4 templates técnicos (`code_block`, `terminal_command`,
  `architecture_flow`, `prompt_card` — 16 no total) e posicionamento
  consciente do rosto.
- **Consumo direto do barramento**: `vf-audio` herda o perfil e
  usa o envelope de RMS no ducking; `vf-captions` reutiliza CTC
  embutido sem rodar o modelo e faz clamp pelo envelope.
- **Ferramentas de canal**: `SHORTS_UPLOAD.md` por Short,
  `vf-core extract-thumbnails` e `baixar_assets.bat`
  (`tools/fetch_assets.py` opt-in para matte e pastas aprovadas).

## Novidades v2.11.0

- **Mídia aprovada local** (`vf-core` 1.9.0): biblioteca curada em
  `~/.vf-studio/approved/{sfx,music,broll}` (ver
  [`docs/MIDIA_APROVADA.md`](docs/MIDIA_APROVADA.md)) com resolução
  por precedência, guias B-roll `B-roll [provider] "query"` e
  `editorial_checks` no `validate-project` (alfa de motion,
  duplicados, cobertura de janelas de 45 s e overlaps V3/V4).
- **B-roll só com aprovados quando a pasta existe** (`vf-broll`
  1.10.0): `source_mode` auto completa online, `approved_only` é
  zero-HTTP, filtro NSFW fail-closed, dedup entre queries e bônus
  de resolução no ranking.
- **Áudio estrito com aprovados** (`vf-audio` 1.10.0): pasta
  não-vazia ⇒ só aprovados; `whoosh` online de 3,5–12 s é resgatado
  com trim de pico; vocais com `feat.`/`ft.` rejeitados.
- **Alfa VP9a real** (`vf-motion` 1.9.0): WebM sem alfa reprova
  fail-closed (`motion_webm_missing_alpha`), `quote_card` e
  `text_behind` consertados e zero overlap V3 resolvido por
  deslocamento/trim/descarte com telemetria.
- **Legendas higiênicas e CTC em Shorts** (`vf-captions` 1.10.0,
  `vf-shorts` 1.7.0): modo smart higieniza espaços/pontuação e
  capitaliza preservando marcas, `screen_speaker_split` espelha
  cada segmento na V2 com crop por segmento e o reuso CTC lê o
  formato editado.
- **`vf-cut` 4.4.1 cirúrgico**: suggestions acionáveis-ou-`None`,
  trim fail-closed tipado, conflito drop×trim coerente, glossário
  sem stopwords comuns, `align_scope="all_kept"` e escritas
  Windows reforçadas.

## Novidades v2.10.0

- **Blindagem Windows no núcleo** (`vf-core` 1.8.0): retry em
  `replace_file_atomic`/`_write_config`, guards no
  `probe_webm_has_alpha`, `SearchCache` multi-processo sem
  perda de chaves, guias sem B-rolls suprimidos e capítulos
  cortados em limite de palavra.
- **Ducking sem pumping** (`vf-audio` 1.9.0): `tight_adaptive`
  só volta à base após pausa ≥ 0,55 s, breaths com envelope
  suave; cues ignoram B-rolls suprimidos por WebMs.
- **Downloads compartilhados**: broll 1.9.0 e audio 1.9.0
  reusam `<shared_cache_dir>/downloads/` entre vídeos (sem
  re-baixar a mesma mídia); broll prefere imagens ≥ 1920px.
- **Motion mais rápido e seguro** (`vf-motion` 1.8.0): cache
  de WebMs por hash de conteúdo e snap `V1` que nunca invade
  `V2`/`V3` nem encolhe abaixo de 1,0 s.
- **Shorts/captions polidos** (`vf-shorts` 1.6.0,
  `vf-captions` 1.9.0): `hook_selector` sugere
  `screen_speaker_split` em trechos de tela, reuso CTC
  provado E2E nos Shorts e monotonicidade ASS inter-chunk.
- **`vf-cut` 4.4.1 cirúrgico**: escritas atômicas via
  `vf_core.write_text_atomic` (WAVs temporários com UUID),
  `cut_transcript(only_flagged=True)` sem tocar o gate de
  leitura completa.
- **DRY de setup**: helpers públicos de `vf_core.setup_local`
  reutilizados pelos 5 pacotes irmãos.

## Novidades v2.9.0

- **Windows sem `PermissionError`**: retry com backoff no
  `write_text_atomic`, heartbeat tolerante no `TaskProgress`,
  anticolisão `V2×V3` no envelope e `--summary` no
  `validate-project`; `captions_ass` gerado não derruba mais
  `attributions_complete`.
- **Chaves persistentes**: `configurar_apis.bat` grava em
  `~/.vf-studio/.env` (lê workspace + persistente, local vence).
- **Legendas sem travamento/sobreposição** (`vf-captions` 1.8.0):
  quebra em pausas ≥ 0,40 s, teto físico em toda palavra, clamp
  RMS em palavras internas, caixas `BorderStyle=3` sem zoom e
  modo `smart` desviando de WebMs/B-rolls.
- **WebMs legíveis** (`vf-motion` 1.7.0): tipografia grande,
  tempo mínimo de leitura, sync por `anchor_text`, reuso de WebM
  pré-renderizado sem re-renderizar e `camera_fx` só em ênfases
  semânticas reais.
- **B-roll na palavra** (`vf-broll` 1.8.0): `pre_roll_sec=0.15`
  nunca antes da sentença, queries nominais EN, breaker 429 por
  lote, cache compartilhado e zero sobreposição em `V2`.
- **SFX básicos** (`vf-audio` 1.8.0): só `whoosh`/`click`/`pop`/
  `hit` em mudanças reais de tela, fonte ≤ 3,5 s, `min_duration`
  por kind e `MusicPlacement.asset_id` opcional.
- **Shorts sem rosto cortado** (`vf-shorts` 1.5.0): crop seguro
  da caixa facial em todos os layouts + `screen_speaker_split`
  (cabeça em cima, tela embaixo); `vf-cut` 4.4.1 cirúrgico
  (trim=0 vira drop, merge com `confirm_*`, enumerações livres).

## Novidades v2.8.0

- **100% Kdenlive-first**: micro-clipes `< 12` frames eliminados na
  `V1`, guias nativos do Kdenlive gerados dos manifestos e
  `fade_to_black` provado no melt; foco exclusivo em Kdenlive.
- **Canais**: `ChannelProfile` (`bernardes_ai`, `canal_principal`)
  com `channels/*.json` e `docs/CHANNELS.md`, atalho
  `channel_profile` no captions e `vf-core youtube-pack` gerando
  o `YOUTUBE_UPLOAD.md` (capítulos + créditos).
- **B-roll editorial**: pacing variável de 2.5–5.5 s na
  `anchor_word`, zero fade duplo em `slide_in_*` e
  `vf-broll apply-review` em 1 passo.
- **Áudio de canal**: `voice_polish` (`clean`/`broadcast`) na A1,
  SFX com pico alinhado ao corte, playlist multi-trilha com
  crossfade e ducking `tight_adaptive`.
- **Anticolisão bidirecional**: motion eleva overlays inferiores
  (`--vf-bottom-safe`) e legendas sobem para `\an8` quando há
  gráfico em `screen_zone="bottom"`; `perspective_25d` polido e
  `camera_fx` com snap nos cortes da `V1`.

## Novidades v2.7.0

- **Concorrência e handles seguros no Windows**: `SearchCache` com
  lock, `clean-cache` fail-closed com manifesto corrompido, escrita
  atômica com UUID em todo o core e no setup, `melt` com 1 parse
  XML e `stderr` em arquivo, `qa_sheet` com cancelamento propagado.
- **Motion paralelo limitado**: até 2 workers isolados no
  `motion_apply` com ordem determinística, limpeza estrita de
  perfis/logs e SVG blindado contra `NaN`/`inf`.
- **Captions O(1) e monotônico**: índice por sequência no reuso de
  `aligned_words.json`, eventos ASS quantizados em centissegundos
  estritamente crescentes e extração de áudio só no intervalo usado.
- **Fim dos gargalos N+1**: batch do broll deduplicado/paralelo com
  catálogo gravado 1 vez, probes memoizados, loudness em lote e
  preparo de SFX deduplicado/paralelo no audio.
- **Shorts enxuto**: cascades Haar cacheadas e fallback FFmpeg de
  1 spawn por segmento no face tracking.

## Novidades v2.6.0

- **Motion sem travar**: cada gráfico HTML roda em subprocesso isolado
  matável (watchdog + `stderr` em arquivo), com
  `motion_apply_result.json` incremental, `has_alpha` real e fallback
  de letreiro no `text_behind` sem o modelo de matte.
- **Legendas sem travar**: clamp acústico incondicional sobre o áudio
  editado + teto físico por palavra + reuso de `aligned_words.json`
  por similaridade textual.
- **B-roll sincronizado à palavra-chave**: pré-roll de 0,5–1,0 s antes
  da `anchor_word`, créditos propagados ao `.mkv`, `candidate_id` puro,
  `broll_search_batch` e `review.html` com âncora destacada, palavras
  cobertas e seletor de alternativas.
- **SFX clássicos sutis**: taxonomia testada (`-20` a `-14 dB`)
  ancorada em mudanças reais na tela, aliases de schema
  (`at_sec`/`max_duration_sec`), licença do catálogo preservada e
  loop com margem de frame.
- **Shorts/cut cirúrgicos**: `.mkv` em `bottom_media_path`, face
  tracking com fallback FFmpeg + pele + diagnóstico por segmento,
  hooks sem fragmentos; `prefer_trim_tail` aceito no plano, anáfora
  retórica liberada e glossário limpo também no `sample_only`.

## Novidades v2.5.0

- **Refatoração técnica pura** (sem funcionalidade nova e sem tocar
  no `vf-cut`): correções de bugs silenciosos no Windows
  (`normcase` em comparações de caminho, escrita atômica com UUID,
  `TaskProgress` thread-safe, paridade `themes/*.json` × built-ins
  garantida por teste, handles HTTP fechados no
  `configure_apis.py`).
- **Paralelismo real**: `qa_sheet` com até 3 workers (deadline/
  cancel compartilhados, 1 único parse XML), pré-recorte `.mkv` do
  B-roll em paralelo com ordem determinística, e `SearchCache`
  com pruning de expirados + snapshot por `mtime`/`size`.
- **Motion thread-safe**: `MotionBrowserSession` seguro sob event
  loop (worker dedicada única) e tuning VP9a
  (`-row-mt 1 -cpu-used 4 -deadline good`) com alfa real preservado;
  fontes de legenda varredas uma única vez via cache.
- **Setups unificados**: os 5 `setup_local.py` delegam ao
  `register_mcp_package` do `vf-core`, preservando hooks de teste e
  o comportamento byte a byte (incl. descarte do BOM).

## Novidades v2.4.0

- **Configuração trivial de APIs**: `configurar_apis.bat` +
  `tools/configure_apis.py` (menu interativo e CLI `--status`/`--set`/
  `--unset`/`--test`/`--open`, sempre mascarando segredos) e o guia
  `docs/APIS_E_CHAVES.md`; `.env` real fora do git por padrão.
- **Provedores novos**: Coverr (vídeo no `vf-broll`, música no
  `vf-audio`) e Unsplash (fotos com `download_location`), com
  `SearchCache` de 24 h e cliente HTTP reutilizado nas buscas.
- **Visual**: 10 movimentos `qtblend` no broll; 12 templates HTML e
  9 efeitos `camera_fx` no motion, com sessão Playwright reutilizada
  e `BrandTheme` (`bernardes_ai`, `canal_principal`, `default`)
  herdado por motion e captions (`docs/THEMES.md`, `themes/`).
- **Organização**: `vf-core dashboard` gera o `dashboard.html` do
  projeto e `vf-core clean-cache` remove caches não referenciados
  dos pools sem tocar no que os manifestos usam.

## Novidades v2.3.0

- `vf-core` 1.3.0: QA sheet adaptativa e dirigida por
  `job_state_path` (timeout proporcional, labels por overlay/motion),
  pools `audio_pool/`/`cache/` isentos no validator com fallback
  de catálogo, faixas lógicas `V1`–`V4` por `z_hint` no envelope,
  `probe_webm_has_alpha()` e `JobState.cut_aligned_words_path`.
- `vf-motion` 1.3.0: fim do hang — preflight de matte sem download
  implícito, `rembg` em subprocesso matável, `matte_ok` consistente,
  gráficos a ≤30 fps, `progress.json` vivo e retorno persistido em
  `motion_apply_result.json`.
- `vf-captions` 1.4.0: clamp acústico RMS do fim da fala, teto de
  palavra final, `tail_linger_sec` transparente com nota, smart sem
  início truncado, `exclude_terms` e reuso explícito via
  `cut_aligned_words_path`.
- `vf-broll` 1.4.0: pool isolado `broll_pool/`, bloqueio NASA fora
  de tema espacial, vídeo ≥960 px, duração exata sem crop duplo,
  warning de fonte duplicada e `broll_cleanup_unused`.
- `vf-audio` 1.4.0: ducking absoluto (sem flat −12 dB nem salto
  para 0 dB), `audio_pool/`, warnings em busca vazia, sinônimos de
  whoosh anti-clima e `audio_cleanup_unused`.
- `vf-cut` 4.4.1: fim do `_final_final`, `cut_aligned_words_path`
  no JobState, stopword única de overlap, paralelismo retórico
  ampliado, guard de trim truncado e glossário sem conectores.
- `vf-shorts` 1.3.0: facecam PIP nos cantos por segmento
  (`corner_facecam`, `segment_tracking`) e QA sheet vertical por
  Short (`generate_qa_sheet`).

## Novidades v2.2.0

- `vf-core` 1.2.0: `TaskProgress` + `compute_task_timeout`,
  `avfilter.crop` substituindo o `crop` MLT, `qa-sheet` (contact
  sheet visual), Drag & Drop interativo no `review.html` e
  `camera_fx` na `V1` via `meta["v1_camera_fx"]`.
- `vf-captions` 1.3.0: sincronia cirúrgica (clamp da última
  palavra, `tail_linger` efetivo), animação pop, `style_rotation`
  dos 5 estilos e Shorts in-place (`short_XX.kdenlive`).
- `vf-broll` 1.3.0: limites `40 MB / 180 s`, pré-corte `.mkv`,
  `fit_mode` `blur_bg`/`custom_bg`, `candidate_id` + catálogo.
- `vf-audio` 1.3.0: SFX anti-voz (blocklist de pronúncias),
  `audio_catalog.json`, SFX distribuídos pela timeline e
  `candidate_id` no apply.
- `vf-shorts` 1.2.0: tracker multi-estágio (CLAHE → Haar →
  `motion_centroid` → centrado com warning), `speaker_x_hint` e
  `split_screen` 100% com `avfilter.crop`/`blur_bg`.
- `vf-motion` 1.2.0: anti-hang com deadlines no Playwright e no
  `rembg` (640 px, health com smoke-test) e motor `camera_fx`
  (`zoom_in`/`zoom_out`/`punch_in`/`punch_out`/`drift_pan`).
- Receitas `/teste-completo`, `/youtube` e `/shorts` alinhadas
  às assinaturas reais (campos por item, `uv run --project`,
  `validate-project` + `qa-sheet`).

## Novidades v2.1.0

- `vf-core` 1.1.0: `configure_clean_cli()`, atribuição completa
  (`creator`/`license_version`/`source_url` validada),
  `map_edited_window_to_source()` para consumidores `2b`,
  `validator.py` (`vf-core validate-project` + `CREDITS.md`),
  helpers `stages/` + `<stem>_final.kdenlive` e descoberta resiliente
  de pastas versionadas (`vf-cut-4.4.1`) no setup.
- `vf-cut`: health fail-closed do alinhador, paridade total CLI
  (`transcript`, `plan --trim-clips/@arquivo.json`), trims aditivos,
  gates com `export_blocked`/`blocking_reasons` e glossário em 5 âncoras.
- `vf-captions` 1.2.0: reuso de `aligned_words.json` do `vf-cut`,
  smart sem frase truncada (`smart_max_moments=0` auto-escala),
  `range_presets` e `text_corrections`.
- `vf-broll`/`vf-audio` 1.2.0: retry `504`, over-fetch/relevância/
  queries EN/upscale warning (broll); anti-vocal, trim RMS de SFX
  15–45 s, loudness auditável e batching do `dialogue_a1_norm.wav` (audio).
- Hotfix `2b`: `vf-shorts` 1.1.0 com face tracking por segmentos-fonte,
  loop do bottom no split-screen e ganchos sem conector suspenso;
  `vf-motion` 1.1.0 com `text_behind` por segmentos, `web_scroll`
  (6ª tool) e templates responsivos 16:9/9:16.
- Receitas no contrato final único `<stem>_final.kdenlive` (+ `stages/`)
  com etapa obrigatória `vf-core validate-project` gerando
  `final_validation_report.json` e `CREDITS.md`.

## Novidades v2.0.0

- Hotfixes da v1.5.x: XML nativo Kdenlive 26.08.2 sem `internal_added` em
  filtros editáveis, registro fail-closed de todos os MCPs (incl. `vf-cut`),
  `dialogue_wav` normalizado na A1 do `vf-audio` 1.1.0 (ducking real 0.40 s,
  Archive keyless + UA Wikimedia), cover-crop e densidade
  `1 vídeo + 1 imagem / 45 s` no `vf-broll` 1.1.0 (Archive/NASA keyless) e
  CTC vetorizado GPU no `vf-captions` 1.1.1 (`extras: asr+align` ativos).
- `vf-shorts` 1.0.0: ganchos virais, face tracking OpenCV suavizado,
  projetos `full_face` e `split_screen` 9:16 em envelope próprio.
- `vf-motion` 1.0.0: 6 templates Web Animation com alfa real (VP9
  `yuva420p` via Edge/Chrome local), captura web, 2.5D `frei0r.c0rners`
  e Texto Atrás do Apresentador com matte ≤8 s.
- Perfis de MCP (`all`, `youtube`, `shorts`, `minimal`) no instalador e
  receitas oficiais `/decupar`, `/youtube`, `/shorts`, `/teste-completo`.
- `/teste-completo` gera 1 `.kdenlive` longo unificado
  (`<stem>_completo.kdenlive`) + 3 projetos de Shorts distintos.

## Novidades v1.5.0

- `vf-audio` 1.0.0: busca free em cascata (`Freesound`/`Jamendo` opcionais →
  `Openverse`/`Wikimedia` keyless → pasta local curada), ganho de diálogo
  `-16 LUFS` na A1, música com ducking na A2, SFX na A3, `review_audio.html`,
  5 tools MCP e compilação cumulativa sem MP4 automático.
- `vf-core`: ganho de trilha/clipe (`gain_db`), `StageManifest.meta` e
  roteamento determinístico `A1` (diálogo), `A2` (música) e `A3` (SFX).
- Receita ativável `/teste-completo`: exercita `vf-cut`, `vf-captions`,
  `vf-broll` e `vf-audio` sobre o vídeo da pasta raiz em um único comando,
  instalada automaticamente em toda pasta preparada.
- Instalador unificado v1.5.0 com os 5 pacotes e 4 MCPs.

## Novidades v1.4.0

- `vf-captions` 1.1.0: correção da última palavra/flicker, alinhador CTC
  opcional, 5 estilos elegantes auto-adaptáveis e modos `full`, `first_30s`,
  `smart` e `ranges`.
- `vf-broll` 1.0.0: busca free em cascata (`Pexels`/`Pixabay` opcionais →
  `Openverse`/`Wikimedia` keyless → pasta local), Ken Burns `qtblend`,
  `review.html`, 5 tools MCP e compilação cumulativa em V2/V3.
- `vf-core`: `kdenlive:id` em todos os `<entry>` e `asset_duration_frames`
  para B-roll com `source_in_frame > 0`.
- Instalador unificado v1.4.0 com os 4 pacotes e 3 MCPs.

## Instalação

O fluxo oficial é único para todo o workspace. Os `.bat` dentro dos pacotes
são apenas wrappers de compatibilidade.

### Windows

1. Baixe o bundle único `vf-studio-v3.7.0-windows.zip` em
   [`releases/v3.7.0/`](releases/v3.7.0/) e extraia.
2. Execute **`instalar_vf_studio.bat`** uma única vez.
   Ele instala `vf-core[asr]`, `vf-cut[align]`, `vf-captions[asr,align]`,
   `vf-broll`, `vf-audio`, `vf-shorts` e `vf-motion[matte]`, valida
   FFmpeg/ffprobe e registra os 6 MCPs.
3. O instalador cria `TesteRapido/` já com `opencode.json`, guias, as
   receitas oficiais e todos os MCPs para teste imediato.
4. Para outra pasta, execute:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Caminho\Da\Sua\Pasta"
   preparar_pasta_vf_studio.bat "C:\Caminho\Da\Sua\Pasta" --profile youtube
   ```
   Perfis: `all` (padrão, 6 MCPs), `youtube` (sem shorts), `shorts`
   (sem motion) e `minimal` (`vf-cut` + `vf-captions`). Todos incluem
   `vf-cut`; perfil inválido falha fechado.

### Teste completo (`/teste-completo`)

Coloque um vídeo (`.mp4`/`.mkv`/`.mov`) na raiz da pasta preparada, abra o
OpenCode nela e digite `/teste-completo` (ou peça *"faça um teste completo
usando o vídeo na pasta raiz"*). A receita encadeia `vf-cut` →
`vf-broll` (1+1 a cada 45 s) → `vf-motion` → `vf-audio` →
`vf-captions` (smart alinhado) → `vf-shorts` em modo `2b`, sem MP4 automático,
e entrega o `.kdenlive` longo unificado (`<stem>_final.kdenlive`, com
intermediários em `stages/` e validação `vf-core validate-project` +
`CREDITS.md`) mais 3 Shorts (`short_01`–`short_03`) em
`teste_completo_out/`. O setup grava
as receitas em `MCP_GUIDES/` e `.opencode/commands/`. Chaves opcionais de
API ficam no modelo `.env.example` (nunca commite valores reais).

### Python wheels

```bash
uv pip install vf_core-1.20.0-py3-none-any.whl
uv pip install vf_cut-5.5.0-py3-none-any.whl
uv pip install vf_captions-1.19.0-py3-none-any.whl
uv pip install vf_broll-1.20.0-py3-none-any.whl
uv pip install vf_audio-1.19.0-py3-none-any.whl
uv pip install vf_shorts-1.18.0-py3-none-any.whl
uv pip install vf_motion-1.18.0-py3-none-any.whl
vf-core health
vf-cut health
vf-captions health
vf-broll health
vf-audio health
vf-shorts health
vf-motion health
```

Consulte [`vf-core/README.md`](vf-core/README.md),
[`vf-cut/README.md`](vf-cut/README.md),
[`vf-captions/README.md`](vf-captions/README.md),
[`vf-broll/README.md`](vf-broll/README.md),
[`vf-audio/README.md`](vf-audio/README.md),
[`vf-shorts/README.md`](vf-shorts/README.md) e
[`vf-motion/README.md`](vf-motion/README.md) para requisitos, comandos e
fluxo de edição.

## Release

O release atual é [`v3.7.0`](https://github.com/ticosanjr/vf-studio/releases/tag/v3.7.0):
**vf-studio v3.7.0 — cobertura 1+1/45 s nos B-rolls, Shorts reutilizando
B-roll automaticamente, `vf-cut` 5.5.0 com verify decimal-safe e merge
seguro, `vf-motion` 1.18.0 com matte paralelo e `V2` protegido,
`vf-audio` 1.19.0 com `audio_search_batch`/fallback keyless e
`vf-captions` 1.19.0 smart 12–22% com `text_corrections`**,
com `vf-core` 1.20.0, `vf-cut` 5.5.0, `vf-captions` 1.19.0,
`vf-broll` 1.20.0, `vf-audio` 1.19.0, `vf-shorts` 1.18.0 e
`vf-motion` 1.18.0. Assets e checksums em
[`releases/v3.7.0/`](releases/v3.7.0/); o histórico fica nas pastas
por versão em [`releases/`](releases/). O `v2.15.0` trouxe legendas
em 3 tamanhos; o `v2.14.0` destravou o
motion; o `v2.13.0` zerou o piscar
das legendas; o `v2.12.1` fechou a
completude da v2.12.0; o `v2.12.0` trouxe o
barramento de dados; o `v2.11.0` trouxe a mídia
aprovada local; o `v2.10.0` blindou o
Windows e acelerou o pipeline; o `v2.9.0` endureceu
Windows/legendas/WebMs; o `v2.8.0` fechou o canal
100% Kdenlive; o `v2.7.0` otimizou sem
funcionalidades novas (thread-safety e fim dos N+1); o `v2.6.0` fechou a produção
sem travamentos; o `v2.5.0` foi a refatoração
técnica (Windows, paralelismo e setups unificados); o `v2.4.0` trouxe
Coverr/Unsplash, 10 movimentos, 12 templates, 9 `camera_fx`,
BrandTheme e configuração trivial de APIs; o `v2.3.0` eliminou os
hangs do matte, a sincronia física das legendas e os defeitos do
XML v2.2.0; o `v2.2.0` trouxe `blur_bg`/`custom_bg`, Drag & Drop e
`camera_fx` na V1.

Cada release exige um repomix novo e mantém no máximo 3 versões em
`releases/`.
