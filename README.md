# VideoFlow 1.0.20

Monorepo modular para edição editorial automatizada com Kdenlive-first
(`2b`, sem MP4 intermediário por padrão): decupagem por dois motores
intercambiáveis, planejamento editorial validado por `vf-planner`
(`RecipeSpec` + `EditPlan` + Golden Set), Asset Vault com busca semântica e
Enum fechado para LLMs, MoGraph HTML em WebM VP9 Alpha, B-roll, áudio com
ducking/SFX, legendas nativas `.ass`, Shorts `9:16`, showcase contínuo de alta
retenção (4–8 s, sem buracos > 12 s), auditoria XML de `.kdenlive` no
`/resultados` e orquestração em CLI JSON.

### Correções críticas e novidades desta versão

- **Auditoria v1.0.20 (Fases 1–5):** convergência sem perda de palavras no
  Golden (`lost_words`/anti-drop `>= 0,85` de cobertura em `±45 s`, retakes
  `balanced` com `>= 0,85`/`>= 0,90x` em `±35 s`), trim de silêncios
  concatenados de fronteira `<= 520 ms` (respiro mínimo `60 ms`),
  `long_silent_gaps` `unchecked` sondados e sincronização fail-closed de
  `edited_transcript.json`/`base_timeline.json`; `decode_video_frame_rgb`
  binário puro (`RGB24` `320x180`, até 4 amostras) + saliência NumPy no
  `vf-shorts`/`SceneMap`; unicidade global de B-roll por
  `candidate_id`/`resolved_source_path`/`file_hash` no orquestrador com
  `--forbid-any-source-reuse` e cache compartilhado `.mkv`/`.png`; fonte de
  áudio PCM16 48 kHz extraída uma vez em
  `<shared_cache_dir>/source_audio/<video_fingerprint>_48k.wav` + montagem
  NumPy do diálogo com micro-fade linear de 5 ms e normalização 1-pass
  (`alimiter`); `VF_PROBE_CACHE_DIR` persistente em disco; 22 variações de SFX
  (6 `whoosh`/6 `pop`/6 `click`/4 `hit`) com rotação round-robin e warning só
  em viés/uso excessivo; e `/resultados` sem `total` em
  `slow_stage_bottleneck`, sem `.kdenlive` longo duplicado por `<mlt root>` e
  sem eco 3x de warnings propagados.
- **Shorts isolados e sem colisão pai/filho:** `vf-shorts` rejeita
  `short_output_collides_with_parent_job`; o showcase isola cada Short em
  `shorts/_projects/<short>` e grava os legados em `<showcase_out>/<short>/`,
  mantendo janelas disjuntas e `screen_speaker_split` com fallback de crop
  `V1 0 0 1080 960` + `V2 0 960 1080 960` quando não há segmento de tela.
- **B-roll 100% único e 50/50 vídeo/imagem:** o plano longo não repete nenhum
  `vault_asset_id`/`candidate_id`/`file_hash` (`forbid_any_source_reuse=True`),
  equilibra `abs(video_count - image_count) <= 1`, cobre desde a abertura
  (1º B-roll `<= 25 s`) e busca pools dedicados `video`/`image` com `limit=8`,
  paginação `page=1,2` e expansão de variações de cena EN. `qimage` agora tem
  `producer.out >= entry.out` e `length >= producer_out_frames + 1` (mínimo 300
  frames, máximo entre todos os placements).
- **Narrador PiP mais próximo, centralizado e com borda:** `V4 PiP` usa crop
  `0.54` (`1036x582` em 1080p, `692x388` em 720p), centraliza por
  `SceneMap.dominant_speaker_x`/`dominant_speaker_y` (fallback `0.50`/`0.36`,
  clampado) e normaliza a ordem `avfilter.crop -> avfilter.drawbox ->
  fade_from_black/fade_to_black -> qtblend`, com espessura `>= 8` e cor do
  `BrandTheme` (`@0.95`, default `#38BDF8`). Shorts `broll_with_face_pip`
  usam crop `1.35x` com headroom de ~18%, borda FFmpeg accent `t=10` +
  externa escura `t=3`, `_verify_prepared_mkv` (duração/bitrate/frame com
  retry de seek preciso) e envelope `edited_audio_envelope.json` também no
  `standalone`; `split_screen`/`screen_speaker_split` usam crop fechado
  `944x840` (1080p) ou `632x562` (720p) + divisor `drawbox` de `4 px`.
- **18 estilos elegantes de legendas:** `ELEGANT_PRESETS` tem
  `editorial_gold`, `opus_punch`, `cyber_neon`, `cinema_pill`,
  `mono_terminal`, `minimal_clean`, `viral_box`, `studio_serif`,
  `bold_impact`, `podcast_warm`, `crimson_alert`, `mint_glass` e os seis
  presets WCAG AAA (`>= 7.0:1`) `obsidian_amber`, `royal_electric`,
  `emerald_dark`, `sunset_coral`, `ivory_editorial` e `lavender_night`,
  com `DEFAULT_STYLE_ROTATION` nos vídeos longos e presets variados por
  Short (`emerald_dark`, `sunset_coral`, `ivory_editorial`,
  `lavender_night`, `obsidian_amber`).
- **Contrato do plano e showcase:** `EditPlan.brolls[*].kind` aceita
  `video`/`image`/`auto` e é propagado por `plan_translator.to_broll_payload`;
  o gerador de `camera_fx` do showcase ordena e valida janelas com espaçamento
  `>= 2.5 s` e limite `duração - 0.5 s`, valida o `EditPlan` fail-closed antes
  dos motores e limpa `manual_patch_*.json` órfãos e `kdenlive/` antigo.
- **Decupagem, capítulos, áudio e auditoria:** `vf-decup` protege a abertura
  real (`< 12 s`, `>= 2` palavras de conteúdo) contra poda automática, salvo
  retake comprovado (`>= 0,90` cobertura lexical em `<= 25 s`); capítulos usam
  sentença limpa em `±35 s`, removem stopwords finais (`_PT_TRAILING_STOPWORDS`),
  exigem `>= 3` palavras e descartam candidatos nos últimos `20 s`; B-roll usa
  grade estratificada (1º slot `[12, 25] s`, `min_gap >= 3 s`, `max_gap <= 35 s`),
  imagens sempre com Ken Burns não-estático (inclusive drift pós-slide) e PNG
  validado (`rgb_std >= 6.0`); `INTERNAL_STUTTER` ignora frases limpas (clips
  52/109) e payloads de cache são higienizados/versionados; Shorts ganham
  ducking dinâmico apenas em pausas reais `>= 0,25 s` do envelope (sem bumps
  sintéticos) e A3 Música usa WAV contínuo com crossfade `1,5 s` (zero
  micro-fades `<= 0,05 s`); SFX cobrem eventos V2/V3, `camera_fx` de impacto e
  capítulos com espaçamento `>= 4 s` e `max_gap <= 32 s`; áudio longo
  (`> 120 s`) usa normalização 1-pass com `alimiter` e cache em
  `<shared_cache>/audio_cache/`; provedores keyless têm timeout `10 s` e
  circuit-breaker no 1º `429`/timeout; o `/resultados` bloqueia
  `orientation_mismatch`, `entry_exceeds_producer_out`,
  `pip_fade_before_drawbox` e `suspicious_low_bitrate_asset` (status `FAIL`),
  avisa os 7 novos gates preventivos e filtra gaps longos já descartados.

### Entregas principais

- **Tracking e PiP em Shorts (`vf-shorts`/`vf-core`):** cascata
  `face -> saliency -> scene_map_hint -> profile_hint -> center` com fallback
  garantido por `decode_video_frame_rgb` (FFmpeg em pipe binário `text=False`,
  `RGB24`, `320x180`, até 4 amostras uniformes, clamp de timestamp e cache por
  stat) + saliência/pele NumPy pura (YCbCr + gradiente) para `cv2=None`;
  `decode_backend`/`decode_error` são registrados por segmento, o `SceneMap`
  usa o mesmo fallback binário e `scene_map_path` é propagado aos Shorts
  derivados via `--scene-map-path`; `SceneMap.dominant_speaker_x` é herdado em
  todos
  os modos, o tracking é cacheado por janela e `facepip` vira `AssetEntry` da
  trilha `V4 PiP` (`z_hint=35`, `meta["role"]="face_pip"`); o PiP usa crop
  `0.54`, centralização `(cx, cy)` por `dominant_speaker_x`/`dominant_speaker_y`
  e `avfilter.drawbox` com a cor do `BrandTheme` (`t >= 8`).
- **Anti-flash de `camera_fx` (`vf-core`/`vf-mograph`/showcase):**
  curvas autônomas iniciam e encerram em `0 0 W H`/`rotation=0` sem jump cut de
  1 frame, estilos de saída isolados viram curvas simétricas, janelas têm teto
  de `5.0 s` e filtros `qtblend` 100% identidade são descartados (também em
  `hide_v1=True`); `_heal_camera_fx_flash_gaps` fecha lacunas `< 2.0 s`
  (inclusive corridas de clipes sem `qtblend` e clipes de 1 frame) sem tocar
  descansos `>= 2.0 s`; `MIN_CAMERA_FX_GAP_SEC=2.5`, janelas contínuas
  espaçadas e piso de tempo de leitura dos MoGraphs. `V4 PiP` descarta
  sub-segmentos `< 0.35 s`, aplica fade sincronizado, calcula crop `0.54`
  centralizado em `SceneMap.dominant_speaker_x`/`dominant_speaker_y` e desenha
  borda nativa `avfilter.drawbox` antes do `qtblend`.
- **Decupagem robusta (`vf-cut`/`vf-decup`):**
  `_coalesce_short_internal_gaps` com teto `0,32 s` e checagem acústica
  obrigatória; `_split_internal_dead_silences` remove silêncios internos
  contínuos `> 0,55 s`; no `vf-cut`,
  `_split_internal_dead_silences_cut(..., max_silence_sec=0.58)` elimina
  corridas internas `> 0,58 s` abaixo de `noise_floor + 4.5 dB` com margem
  `>= 40 ms` e fade suave (zero silêncios residuais `> 600 ms`); patches de
  revisão arquivados atomicamente em `review_patches/` com
  `review_patch_sha256` (arquivo original preservado) e recompilação de
  `edited_transcript.json` com falha fechada `transcript_duration_drift` se a
  duração divergir. O `INTERNAL_STUTTER` normaliza decimais quebrados
  (`"1 .1"`/`"4 .1"` → `1.1`/`4.1`) preservando gagueiras reais e exige
  repetição adjacente real com `len >= 2` caracteres alfabéticos; no `vf-cut`,
  o `INTERNAL_RESTART` ignora enumeração/paralelismo retórico
  (`"todos os modelos, todos os big techs..."`) e a guarda de `HALLUCINATION`
  protege clipes com `vad_speech_prob >= 0.70` e `>= 2` palavras de conteúdo.
  `sanitize_transcript_text` une hífens quebrados (`"bate -papo"` →
  `"bate-papo"`, `"pré -pago"` → `"pré-pago"`) preservando timestamps, e o
  Golden expõe `lost_word_samples` (até 15 palavras) para diagnosticar
  `lost_words`. O `vf-decup` marca `"Ahem ahem ahem"` como `HALLUCINATION`
  sem `INTERNAL_STUTTER` e classifica `long_silent_gaps` via
  `probe_gap_visual_activity` (`static_pause`/`active_visual_broll`,
  descartando `static_pause > 2,0 s`).
- **Convergência de verify (`vf-orchestrator`/showcase):** loop determinístico
  de até 3 iterações com `verify_audio=True` e aplicação exclusiva de ações
  seguras (`dead_silences` via `discard_ranges` e `heard_repetitions` com
  sugestão não destrutiva), reverificando a cada passada; falha persistente
  registra o motivo exato em `decup_convergence_warnings` sem mascarar
  `verify_passed`. O showcase só exporta após convergência real e
  `decup_comparison.ok` considera `verify_passed`/`verify_converged`.
- **B-roll e Project Bin (`vf-broll`/showcase):**
  `sanitize_search_query_en` gera queries EN com termos de cena preservando a
  original no candidato; Unsplash envia/filtra `orientation`; circuit breaker
  abre no primeiro `429` para `openverse`/`wikimedia`; quando a busca primária
  de um slot volta vazia/filtrada/rate-limited, fallback em cascata tenta query
  visual genérica EN rotativa e depois `local_media_dir`/pool disponível,
  emitindo `gap_unfilled` só quando nenhuma fonte tem ativo válido (mantendo
  fail-closed em `vault_only`/`--no-external-fallback`); assets preparados
  `.mkv` são deduplicados por chave determinística com registry/pending/lock
  (zero `duplicate_bin_file_hash`), paralelizados até 6 workers e reutilizados
  em `<shared_cache_dir>/prepared_broll/<hash>.mkv`/`.png`; o `search-batch` aceita
  `media_kind` dedicado (`video`/`image`), `limit=8` com paginação `page=1,2`
  e expansão de variações de cena EN para completar o pool único.
  `broll_duplicate_source_detected` mantém checagem estrita para imagens
  repetidas e, para vídeos, só alerta quando as janelas de origem se sobrepõem
  ou distam menos de `max(3.0, min(dur_a, dur_b))` segundos no modo padrão;
  `forbid_any_source_reuse=True` (showcase) proíbe absolutamente qualquer
  reutilização de `resolved_source_path`/`candidate_id`/`file_hash` e falha
  com `broll_duplicate_source_forbidden`.
- **`/resultados`, validação e áudio (`vf-core`/`vf-orchestrator`/`vf-audio`):**
  polaridade correta de `editorial_checks` (`*_detected`/`has_*` falham só em
  `True`), snapshots `_dados/intermediarios/stages/*.kdenlive` ignorados,
  identidade canônica de Shorts deduplicada antes de
  `short_duplicate_source_window` e na coleta de `.kdenlive` (entregável em
  `kdenlive/`/`shorts/` preferido sobre `shorts/_projects/...`), `facepip`
  classificado como PiP no `track_name_mismatch`, `_decup_cache/` e `_vf_cache/`
  fora de `artifacts_scanned`, deduplicação SHA-256 de `.kdenlive` e
  `final_validation_report.json` idênticos (preferindo `kdenlive/` canônico),
  tracking (`frames_decoded=0`/`tracking_mode=center`) consolidado em 1 achado
  por Short com `segments=[0..N]` e referência ao manifesto primário,
  `final_validation_failed` com `errors=[]` sempre com `detail` explícito,
  bloqueio `repetition_gate_failed` para `cut_plan.json:repetition_gate_passed=False`,
  auditoria de `captions_plan.json`/sidecar `.kdenlive.ass`
  (`captions_empty_dialogues`/`captions_sidecar_missing`), `edit_plan.json`
  usando os campos reais (`brolls`/`mographs`/`camera_fx`/`captions`/`music`/
  `sfx`/`shorts` + legados) para `planner_empty_edit_plan`/`planner_fallback_used`
  e `vault_enum.json` (`vault_catalog_empty`), filtragem de
  `long_silent_gaps_present` para `reason="discard"` já inspecionado, além de
  ignorar `progress*.json` concluídos;
  paridade estrita `run_summary.validation_ok == final_validation_report.ok`
  (sincronizada também no showcase), `ok == (len(errors) == 0)` com
  `verify_passed_false`/`golden_passed_false` explícitos, warnings
  normalizados sem prefixo duplo (`broll:broll_*`/`pipeline:<provider>:*`), e
  cache de diálogo estável por fingerprint de conteúdo/tamanho +
  `(voice_polish, target_lufs, true_peak, timeline)`, independente de
  `output_dir`/diretórios temporários; `RESULTADOS_AUDITORIA.md` e stdout do
  `tools/audit_results.py` são sempre UTF-8 (`errors="replace"`, sem mojibake).
  Na auditoria XML, `orientation_mismatch`
  (nome `16x9`/`9x16` vs profile ou `safe_area` divergente),
  `entry_exceeds_producer_out` (entry out > producer out, ex.: `qimage`),
  `pip_fade_before_drawbox` (fade antes de `avfilter.drawbox` em V4 PiP) e
  `suspicious_low_bitrate_asset` (`<chain>` de vídeo no `main_bin` com
  `>= 3 s` e `< 15_000 B/s`) são bloqueantes e forçam
  `composite_status="FAIL"`; os avisos preventivos incluem
  `v2_broll_repeated_resource`, `camera_fx_micro_gap`,
  `v2_broll_noop_qtblend`, `v2_broll_micro_flash_gap`,
  `v2_broll_desert_or_late_start`, `camera_fx_collapsed_styles`,
  `camera_fx_micro_sliver`, `music_loop_micro_fade_dip` e
  `chapter_dangling_or_late`.
- **Kdenlive/trilhas:** nomes semânticos `V1 Principal`, `V2 B-Roll`,
  `V3 Motion`, `V4 PiP` (excedentes `V2b`/`V3b`/`V4b`, sem `V6`), `camera_fx`
  contínuo em micro-clipes, `drop_out` órfão suavizado, guia técnica
  `safe_area ...` em `type=4` (separada dos capítulos YouTube em `type=0`) e
  capítulos limpos: aplicam `sanitize_transcript_text` (`glossary`/
  `text_corrections`), rejeitam fragmentos em minúscula e CTAs
  (`se inscreve`/`membro do canal`/`comenta aqui`/`deixa o like`), garantem
  inicial maiúscula e `>= 3` palavras, removem stopwords finais e fragmentos
  de interjeição, buscam sentença limpa em `±35 s` e, se não houver título
  limpo, escolhem a sentença falada mais informativa em `±45 s` (limpando
  pontuação/reticências e capitalizando a primeira palavra, `>= 3` palavras),
  reservando `Parte N — Continuação` (`>= 3` palavras) apenas quando não existe
  cláusula falada válida; nenhum capítulo é emitido nos últimos `20 s`.
- **`vf-decup`:** prova estrita de retake na abertura (`>= 0,90` cobertura
  lexical, `>= 1,2x` comprimento, take posterior em `<= 25 s`), proteção
  integral do 1º bloco de fala real (`< 12 s`, `>= 2` palavras de conteúdo)
  contra descarte automático por `retake`/`ABORTED`/baixa confiança (com o
  `planner.py` sem podar palavras iniciais do 1º segmento mantido), coalescing de pausas
  internas por perfil (`tight 0,22 s`, `balanced 0,32 s`, `relaxed 0,42 s`,
  teto `0,45 s`) preservando descartes/fins de frase/não-fala e proteção de
  conteúdo (`0,85` em janela de `45 s`) e retakes `balanced` com cobertura
  `>= 0,85`, duração `>= 0,90x` e janela `<= 35 s`; trim de silêncios
  concatenados de fronteira `<= 520 ms` com respiro mínimo de `60 ms` em ambos
  os motores.
- **`vf-shorts`:** isolamento pai/filho (`short_output_collides_with_parent_job`)
  e saída em `shorts/_projects/<short>`, `exclude_windows` com ganchos
  separados `>= 10 s`, 4 janelas disjuntas no showcase (`overlap_ratio < 0,20`),
  crop exato `1080:960` em `screen_speaker_split` (`short_03`) com fallback
  `V1 0 0 1080 960` + `V2 0 960 1080 960` sem segmento de tela, V1 oculta em
  `broll_with_face_pip`, facepip com crop `1.35x`/headroom ~18% e borda FFmpeg
  accent `t=10` + escura `t=3`,
  loop de B-roll inferior sem micro-clipes `< 1,0 s` (sobra absorvida/
  redistribuída) e `facepip` na safe area superior-direita (`x=596`, `y=200`,
  `w=324`, `h=576`, fora da zona de legendas); MoGraphs dos Shorts extraem
  título/métrica/callout da transcrição real de cada Short (fallback
  determinístico por slug) e `short_01` recebe 4 `camera_fx` curtos
  (`3.0..4.5 s`, espaçados `>= 3.0 s`); `probe_media` único por fonte, tracking
  de segmentos em paralelo (até 4 workers, ordem determinística) e
  `facepip_*.mkv` preparados em paralelo com NVENC preview/fallback
  `libx264 -preset veryfast` e replace atômico.
- **`vf-audio`:** deduplicação de SFX preparados no Project Bin (um `<chain>`
  por origem), `music_tracks` com `>= 2` faixas (automáticas ou explícitas
  contíguas) usando fades estritos de `build_multi_track_music_segments`:
  loops internos `0,05 s`, abertura/fecho externos `1,0/1,5 s` e emenda entre
  faixas com `crossfade <= 0,35 s` por lado (nunca sobrescrita pelos
  placements); Shorts herdam envelope/transcrição, usam
  `base_gain_db=-18.0`/`duck_gain_db=-28.0` com `tight_adaptive`, respirações
  reais `>= 0,28 s`, pausas `>= 0,45 s` e rampas de intro/outro (fala 100%
  contínua permanece ducked sem pumping), além de SFX com ganho por categoria
  (`whoosh`/`click`/`pop`/`hit`) + jitter determinístico `±1,5 dB` clampado em
  `[-21,0, -14,0] dB`; `suggest_audio_cues` cobre todos os eventos de entrada
  V2 B-Roll/V3 Motion com espaçamento `>= 4 s` e sem janelas `> 35 s` quando há
  eventos visuais distribuídos. Diálogo longo (`> 120 s`) usa medição BS.1770
  em NumPy + `voice_polish` + ganho linear + `alimiter` em passada única
  (duração sample-exact e cache hit sem FFmpeg); provedores keyless limitam
  timeout a `10 s` (`connect=5 s`) e abrem circuit-breaker no 1º
  `429`/timeout; o estágio registra `dialogue_sec`/`music_sec`/`sfx_sec` em
  `timings_sec` e nas métricas.
- **Showcase e `/resultados`:** cadência contínua 4–8 s em 100% do vídeo,
  `camera_fx` `2.5..5.5 s`, MoGraphs distribuídos em 4 quartis/buckets
  (nunca concentrados no 1º minuto), B-rolls 100% únicos com paridade
  `|vídeos - imagens| <= 1`, 1º B-roll `<= 25 s` e pools API dedicados por
  `media_kind` (`limit=8`, paginação/variações), `qimage` com `producer out`
  máximo entre placements e `length >= out+1` (mínimo 300 frames), rotação de
  12 estilos de legenda no longo e 5 presets distintos nos Shorts, e
  `audit_kdenlive_xml` detectando `orientation_mismatch`,
  `entry_exceeds_producer_out`, `v2_broll_repeated_resource`,
  `camera_fx_micro_gap`, `mograph_timeline_clustered`,
  `camera_fx_noop_filter`, `duplicate_bin_file_hash` em `<chain>`/`qimage` e as
  demais regressões estruturais + XML malformado. Novos bloqueantes tornam
  `composite_status="FAILED"`.

## Instalação rápida (Windows)

1. Extraia o ZIP de release (`releases/videoflow-studio-v1.0.20-windows.zip`).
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
| `videoflow.bat test-showcase [args]` | Executa o showcase dual (`vf-cut` + `vf-decup`) em `TesteRapido/` em modo Alta Retenção YouTube (troca visual variável 4–8 s, B-rolls das APIs com fallback Vault, 15 `camera_fx`, MoGraphs e legendas rotacionadas); use `--synthetic`, `--offline`, `--allow-golden-alert`, `--resume-review` e `--synthetic-only` |
| `videoflow.bat resultados <pasta>` | Auditoria detalhada de resultados/execuções MCP (`tools/audit_results.py`), gera `RESULTADOS_AUDITORIA.md` e JSON com erros, avisos, inconsistências e melhorias priorizadas |
| `videoflow.bat run <video> [args]` | Executa o pipeline em 1 comando (`--output-dir`, `--decup-engine vf_cut\|vf_decup\|ab`, `--render-mode preview\|none`) |
| `videoflow.bat doctor` | Diagnóstico consolidado de ambiente, Vault e ambos os motores de decupagem (JSON + `fix_hints`) |
| `videoflow.bat apis` | Assistente de chaves de API (`tools/configure_apis.py`) |
| `videoflow.bat configure-apis [args]` | Atalho CLI para `tools/configure_apis.py` (ex.: `--import-legacy-auto`) |
| `videoflow.bat vault-import [args]` | Importa em lote pastas locais ou `~/.vf-studio/approved/` para o Vault (`vf-vault import-dir`) |
| `videoflow.bat vault-ui` | Sobe a UI local do Vault em `http://127.0.0.1:64011` |
| `videoflow.bat vault-stop` | Libera a porta `64011` |
| `videoflow.bat repomix` | Gera os Repomix versionados em `releases/` (consolidados + um por subprojeto) |
| `videoflow.bat release [--verify-zip]` | Gera o ZIP Windows + `releases/SHA256SUMS.txt` |
| `videoflow.bat clean [args]` | Higiene de disco fail-closed (`tools/clean_workspace.py`): dry-run por padrão com MB por área; `--apply`, `--max-age-days`, `--max-cache-gb` (`--max-gb` alias) e `--include-showcase` |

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
legados. Os 9 projetos finais ficam publicados diretamente em
`<showcase_out>/kdenlive/` com nomes autoexplicativos e sidecars `.ass`:
`01_longo_vf_cut_completo_16x9.kdenlive`,
`02_longo_vf_decup_completo_16x9.kdenlive`,
`03_short_derivado_longo_9x16.kdenlive`,
`04_short_standalone_9x16.kdenlive`,
`05_short_01_full_face_9x16.kdenlive`,
`06_short_02_split_screen_9x16.kdenlive`,
`07_short_03_screen_speaker_split_9x16.kdenlive`,
`08_longo_dark_100_broll_16x9.kdenlive` (100% B-roll, V1 oculto,
`obsidian_amber`) e
`09_longo_narrator_overlay_broll_16x9.kdenlive` (100% B-roll + narrador
sempre em V4 PiP, `royal_electric`) (mais os `.kdenlive.ass`). O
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
`--cut-job-state <path>`, `--decup-job-state <path>`, `--offline` (desliga
qualquer busca de API de B-roll e usa 100% Vault/fixtures) e
`--allow-golden-alert` (ver abaixo).

**Alta Retenção YouTube:** o plano explícito do showcase
(`build_high_retention_showcase_plan`) percorre 100% da duração do
`EditedTranscript` alternando estímulos visuais não-sobrepostos em cadência
variável determinística de `4.0..8.0 s` alinhada aos inícios de sentenças, com
`max_visual_gap_sec <= 12 s`: B-rolls vídeo/foto com os 10 movimentos Ken Burns
e PiP narrador em cantos seguros `top_left`/`top_right` quando há legendas
(pool único 50/50 vídeo/imagem por janela elegível de `45 s` fora de
`screen_recording`, sem repetição e com `abs(video_count - image_count) <= 1` e
1º B-roll `<= 25 s`), MoGraphs variados contextualizados pelo transcript (12
templates distintos disponíveis; `>= 12` MoGraphs em vídeos longos, com
`lower_third` em `screen_zone="bottom"` e
`\an8`/`caption_collisions_avoided >= 1`), todos os 15 estilos de `camera_fx`
da receita (vídeos `>= 90 s`) com duração limitada a `2.5..5.5 s`, `10..24`
SFX sincronizados em vídeos longos, `voice_polish` alinhado ao perfil
`bernardes_ai` (`broadcast`) e legendas com rotação dos 12 estilos elegantes
(`DEFAULT_STYLE_ROTATION`) + 3 tamanhos; os Shorts usam presets distintos
(`viral_box`, `bold_impact`, `opus_punch`, `podcast_warm`, `crimson_alert`).
Quando existem chaves de API de B-roll (`PEXELS_API_KEY`,
`PIXABAY_API_KEY`, `UNSPLASH_ACCESS_KEY`, `COVERR_API_KEY`) e não é
`--offline`/`--synthetic-only`, o showcase executa `vf-broll search-batch` com
queries derivadas do transcript proporcionais às janelas elegíveis de `45 s`
(alternando `video`/`image`, `limit=8` com paginação `page=1,2` e expansão de
variações EN), cache compartilhado `~/.vf-studio/pool/broll`,
`source_mode="vault_first"` e fallback externo, preenchendo os slots com mídia
real e caindo suavemente para o Vault em falha de rede/sem chave; o relatório
registra `broll_sources_used` (`api`/`vault`). O bloco `retention_pacing` fica
no topo de `showcase_report.json` e do dashboard com
`interval_sec`/`intervals_sec`, `cadence_ok`, `camera_fx_styles`,
`mograph_templates`, `broll_sources_used`, `caption_collisions_avoided`,
`voice_polish`, `max_visual_gap_sec`, `max_camera_fx_duration_sec`,
`sfx_count` e métricas de cobertura das janelas de `45 s`.

**Shorts e áudio no showcase:** os Shorts recebem MoGraphs com conteúdo real
da transcrição de cada janela (título/métrica/callout distintos, fallback por
slug), `short_01` agenda 4 `camera_fx` curtos (`3.0..4.5 s`, espaçados
`>= 3.0 s`), o loop de B-roll inferior nunca gera clipe `< 1,0 s` e o
`facepip` fica em `y=200..776` acima das legendas, com crop `1.35x`/headroom
~18% e borda FFmpeg accent `@0.95:t=10` + externa escura `t=3`; a saída de cada
Short é isolada em `shorts/_projects/<short>`. O áudio dos Shorts envia
`base_gain_db=-18.0`, `duck_gain_db=-28.0`, `ducking_mode="tight_adaptive"` e
SFX com categorias reais (`whoosh`/`click`/`pop`/`hit`) + jitter determinístico
em `[-21,0, -14,0] dB`; `hook_selector` aceita `exclude_windows`
(separação mínima `10 s`/zero sobreposição, fallback gradual em vídeo curto) e
o showcase gera 4 janelas disjuntas (`overlap_ratio < 0,20`) para
`short_derived_9x16`, `short_01`, `short_02` e `short_03`; em
`screen_speaker_split` a V1 recebe `avfilter.crop` fechado `1080:960`
(944x840 na fonte 1920x1080, 632x562 em 1280x720, `x` centralizado em `cx`,
`y` com headroom `0.42`) com `qtblend` em `0 0 1080 960`, divisor
`avfilter.drawbox` de `4 px` (`av.y=ih-4`, `av.t=fill`) e tela V2 em
`0 960 1080 960`, enquanto `broll_with_face_pip` oculta a V1 redundante e
nunca emite stub final `< 1,80 s`. Shorts `>= 20 s` recebem 3
MoGraphs (`lower_third`, `stat_card`/`kpi_counter`, `callout_box`), 4–6 SFX
espaçados e `camera_fx` em `short_01` como 4 janelas curtas (standalone de
8 s mantém 1 MoGraph, 2 SFX e 1 `camera_fx`). No `vf-audio`, SFX preparados
são deduplicados por origem no Project Bin (um único `<chain>`),
`music_tracks` com `>= 2` faixas e loops usam WAV contínuo pré-renderizado
com overlap-add NumPy e crossfade real `1,5 s` (um clipe por seção;
`opening_fade=1,0 s`/`closing_fade=1,5 s` nas extremidades absolutas e
`crossfade=0,35 s` na emenda `music_01 -> music_02`; zero micro-fades
`<= 0,05 s` em A3 Música); os Shorts usam ducking dinâmico real
(`tight_adaptive`, apenas pausas reais `>= 0,25 s` do envelope e margem
final, sem bumps sintéticos sobre fala ativa) e SFX cobrindo eventos V2/V3,
`camera_fx` de impacto e capítulos com espaçamento `>= 4 s` e `max_gap <= 32 s`
(ganho por categoria + jitter determinístico).

**Retomada automática e proteção de revisão:** sem flags manuais, o showcase
auto-detecta um `JobState` revisado válido em `<showcase_out>` ou no
`<decup_cache_dir>` (inclusive snapshots de cache com `base_timeline.json` e
`edited_transcript.json` irmãos) e o retoma como `decup_origin="pre_revised"`.
Patches aplicados são copiados atomicamente para
`<work_dir>/review_patches/<stem>_<sha8>.applied.json` (`review_patch_...` no
`vf-cut` e `review_discard_...` no `vf-decup`), o arquivo original nunca é
apagado e `manual_decisions.<engine>` registra `review_patch_path` (apontando
para a cópia imutável) e `review_patch_sha256`. Em `--resume-review`, motor
com plano exportado válido e patch já aplicado é pulado com
`revision_action="already_applied_skipped"`; se o patch falhar no verify, o
`decup_work` é restaurado a partir de backup atômico. Na rodada de revisão, os
dois motores são executados e reportados juntos (`pending_engines`,
`review_checklists`) antes do aborto fail-closed, evitando uma segunda parada.
A limpeza de `<showcase_out>` nunca apaga diretórios que contenham ou sejam
ancestrais de `--cut-job-state`, `--decup-job-state`, `<decup_cache_dir>` ou
`decup_work`/`job_state*.json`; apenas os alvos transitórios fora do caminho
protegido são removidos. Em `decup_needs_review`, o showcase aborta
imediatamente com exit code 1, `stage_aborted="decup"`,
`composite_status="NEEDS_REVIEW"`, `review_summary`, `blocking_reasons`,
`review_checklist_path`, `pending_engines` e `review_checklists` por motor,
sem rodar validações vazias nem gerar erros sintéticos em cascata
(`shorts:vf_cut_job_missing`, `kdenlive_missing`,
`review_artifact_missing`).

Transparência no `showcase_report.json`, nos dashboards HTML e no console:
`ok = bool(pipeline_ok and all_gates_passed)` e `composite_status` no topo é
`PASS` (`pipeline_ok=True`, `all_gates_passed=True`),
`PASS_COM_ALERTA_GOLDEN` (`pipeline_ok=True`, `all_gates_passed=False`,
`ok_with_golden_alert=True`, com `golden_failure_reasons` no topo),
`NEEDS_REVIEW` (decupagem parada para revisão manual) ou `FAIL`
(`pipeline_ok=False`). A flag `--allow-golden-alert` mantém
`ok_with_golden_alert=True` e `all_gates_passed=False`, exibe banner de alerta
no topo do dashboard e retorna exit code `0` somente para
`PASS_COM_ALERTA_GOLDEN`. Em `decup_needs_review`,
console e JSON imprimem o `review_summary` acionável (contagens de pendências
incluindo `dead_silences_count`, top clipes pendentes e caminhos de
`cut_plan.json`, `verify_report.json`, `verify_script.md` e
`review_checklist.md`). O relatório também traz `pipeline_ok`,
`ok_with_golden_alert`, `golden_passed`, `all_gates_passed`, `ok`,
`retention_pacing`, `broll_sources_used`, `manual_decisions` por motor
(`origin`, contagens de drops/trims/confirmações/discard ranges,
`review_patch_path`, `review_patch_sha256` e `applied_discard_ranges`, com o
histórico consolidado preservado em `update_mode="merge"`),
`melt_executed: false`,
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
catálogo/pool são rotacionados em round-robin estrito por categoria
(`max_uses - min_uses <= 1`), zerando `audio_sfx_repeated_same_file`; o aviso
só permanece quando há viés contra outro arquivo da mesma categoria (`>= 3x`)
ou uso `>= 5x` em vídeos `> 5 min` (além do aviso legado de arquivo único em
vídeos curtos).
No Golden, `golden_file` mantém o limite estrito de 600 ms por padrão; o
`auto_baseline` ignora pausas naturais `<= 850 ms` e tokens de retakes
descartados/abortados. `thresholds_used` (por motor e no HTML do comparativo)
distingue `residual_silences_gt_600ms` (contagem estrita de silêncios `> 600
ms`) de `residual_silences_above_gate` (acima do gate efetivo, inclusive
`auto_baseline`), além de `silence_gate_threshold_ms`, `silence_gate_passed`,
`effective_silence_gate_ms` e `recipe_strict_silence_ms`
(`recipe_strict_silence_ms` é o limite estrito da receita; em
`auto_baseline` o gate efetivo sobe para `max(strict, 850 ms)` sem esconder a
contagem estrita), e `max_residual_silence_ms`. O `melt` nunca é chamado por
padrão:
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
recipes/         # 17 receitas de edição em Markdown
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

### Auditoria detalhada de resultados (`/resultados`)

Para investigar uma execução do showcase, um projeto individual ou uma pasta
de job, use o comando `/resultados <pasta>` no OpenCode (arquivo
`.opencode/commands/resultados.md`, instalado também em `TesteRapido/`),
a tool MCP `studio_resultados` do `vf-orchestrator`, a CLI
`vf-studio resultados <pasta>` ou `videoflow.bat resultados <pasta>`. O
auditor percorre todos os artefatos JSON/Markdown/Kdenlive sem quebrar com
arquivo ausente/corrompido, cruza os contratos entre MCPs (`vf-cut`,
`vf-decup`, `vf-broll`, `vf-mograph`, `vf-captions`, `vf-audio`,
`vf-shorts`, `vf-vault`, `vf-planner`, `vf-orchestrator`) e devolve:

- `summary`, `blocking_errors`, `problems_and_warnings`,
  `inconsistencies_and_frictions` e `improvements` priorizados (`P0`/`P1`/`P2`);
- caches internos `_decup_cache/` e `_vf_cache/` nunca entram em
  `artifacts_scanned`; `progress*.json` concluídos (`percent >= 100` ou
  `status` em `done`/`ok`/`completed`) são omitidos sem ruído, `status` em
  `error`/`failed` vira `progress_failed` e JSON corrompido continua
  bloqueante; cópias byte-a-byte idênticas de `.kdenlive` e
  `final_validation_report.json` são deduplicadas por SHA-256 (`.kdenlive`
  canônico em `kdenlive/` tem preferência) e relatórios com conteúdo diferente
  continuam auditados individualmente; `.kdenlive` longos também são
  deduplicados por digest canônico que ignora apenas `<mlt root=...>`
  (`kdenlive/01_longo_vf_cut_*` == `vf_cut/*_final.kdenlive` e
  `kdenlive/02_longo_vf_decup_*` == `vf_decup/*_final.kdenlive`, preferindo o
  entregável em `kdenlive/`); warnings idênticos propagados entre
  `run_summary.json`, `showcase_report.json` e
  `final_validation_report.json` são normalizados (`stage_msg`/`stage:msg`) e
  consolidados em 1 única entrada com referência primária por motor (sem
  colapsar `vf_cut`/`vf_decup`); `slow_stage_bottleneck` ignora chaves
  agregadas (`total`, `total_sec`, `elapsed_sec`, `wall_sec`) e avalia apenas
  estágios individuais `> 30 s`;
- `vf-captions` audita `captions_plan.json` (`captions_empty_dialogues` quando
  `dialogue_count == 0` e `caption_mode != "off"`) e exige sidecar
  `<kdenlive>.kdenlive.ass` não-vazio quando o `job_state.json` do mesmo
  projeto tem `manifests.captions` (`captions_sidecar_missing`); `vf-planner`
  flagra `planner_empty_edit_plan` e `planner_fallback_used` como `info`; e
  `vf-vault` reporta `vault_catalog_empty` como `info` quando
  `tags_by_type`/`audio_ids` estão vazios;
- hash de `cut_plan.json:repetition_gate_passed=False` gera erro bloqueante
  `repetition_gate_failed` (chave ausente em planos antigos não gera falso
  bloqueio) e `final_validation_report.json` com `ok=False`/`errors=[]` sempre
  recebe `detail="ok=False sem errors explícitos (ver warnings/editorial_checks)"`;
- referências exatas (`arquivo:campo=valor`) para cada achado, incluindo
  `run_summary.validation_ok != final_validation_report.ok`,
  `review_patch_path` inexistente, `frames_decoded == 0`,
  `tracking_mode == "center"` consolidados em 1 achado por `(short_slug, code)`
  com contagem e `segments=[0..N]` referenciando o manifesto primário do Short
  (`<short>/_dados/manifests/shorts.json` ou `showcase_report.json` como
  fallback), drift entre `cut_plan.json` e `edited_transcript.json`, alerta
  Golden, mojibake UTF-8 e gargalos `> 30 s`;
- **auditoria XML de cada `.kdenlive` final** via `audit_kdenlive_xml`: nome de
  trilha incompatível (`track_name_mismatch`, com `facepip` sempre tratado como
  PiP mesmo sob `/broll/` e alerta se estiver em `V3 Motion`), bloqueantes
  `orientation_mismatch` (nome `16x9`/`9x16` vs profile ou guia `safe_area`
  divergente) e `entry_exceeds_producer_out` (`entry out > producer out`, ex.:
  `qimage`; ambos forçam `composite_status="FAIL"`), bloqueantes
  `pip_fade_before_drawbox` (fade antes de `avfilter.drawbox` em V4 PiP) e
  `suspicious_low_bitrate_asset` (`<chain>` de vídeo no `main_bin` com
  `>= 3 s` e `< 15_000 B/s`), avisos
  `v2_broll_repeated_resource` (mesma mídia repetida em V2 B-Roll de vídeo
  longo `>= 120 s` 16:9, sem falso positivo em Shorts split-screen),
  `camera_fx_micro_gap` (clipe V1 `< 0,50 s` sem FX entre dois com `qtblend`),
  `v2_broll_noop_qtblend`, `v2_broll_micro_flash_gap`,
  `v2_broll_desert_or_late_start`, `camera_fx_collapsed_styles`,
  `camera_fx_micro_sliver`, `music_loop_micro_fade_dip` e
  `chapter_dangling_or_late`, lacuna visual
  `> 20 s` em vídeo `>= 60 s` (`long_visual_drought`), flash de `camera_fx`
  `< 2 s` (`camera_fx_flash_gap`), `qtblend` 100% identidade em V1
  (`camera_fx_noop_filter`), MoGraphs concentrados no 1º minuto ou ausentes no
  último terço em vídeos `>= 180 s` (`mograph_timeline_clustered`), `<chain>`
  ou `<producer mlt_service="qimage">` duplicado no `main_bin` com mesmo
  `file_hash` (`duplicate_bin_file_hash`), Shorts **distintos** com mesma janela
  de origem (`short_duplicate_source_window`, após deduplicar cópias canônicas
  do mesmo Short), split-screen/short_03 sem `avfilter.crop` na V1
  (`split_screen_missing_crop`), capítulo truncado
  (`truncated_chapter_guide`) e XML malformado (`invalid_kdenlive_xml`, sem
  abortar a auditoria), sempre com `arquivo:tractor/guia` e recomendação;
- snapshots intermediários `_dados/intermediarios/stages/*.kdenlive` são
  ignorados (sem multiplicar achados dos projetos finais) e
  `editorial_checks` usa polaridade correta: chaves `*_detected`/`has_*`
  falham apenas quando `True`, enquanto `*_ok`/`*_passed`/`*_valid` falham
  quando `False`;
- relatório Markdown `RESULTADOS_AUDITORIA.md` na pasta auditada (desativável
  com `--no-write-markdown`); o arquivo temporário fica fora do ZIP de release.

```bash
uv run --project packages/vf-orchestrator vf-studio resultados <pasta>
uv run --project packages/vf-core python tools/audit_results.py <pasta> --format both
videoflow.bat resultados <pasta>
```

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
ativos e deduplicados. Toda aplicação de patch arquiva uma cópia imutável em
`<work_dir>/review_patches/` (`review_patch_<utc>_<sha8>.applied.json` ou
`review_discard_<utc>_<sha8>.applied.json`), mantém o arquivo original no
lugar e persiste `review_patch_path` + `review_patch_sha256`; em
`update_mode="merge"`, `applied_discard_ranges` do plano anterior é fundido e
deduplicado por `(start_sample, end_sample)`. Exemplo no PowerShell:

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
- O orquestrador e o showcase executam auto-convergência de `verify` em até 3
  iterações (`verify_audio=True` → ações seguras de `dead_silences`/
  `heard_repetitions` → reverificação); se não convergir, registram o motivo
  exato em `decup_convergence_warnings` sem mascarar `verify_passed`.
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
  O 1º bloco de fala real de abertura (`< 12 s`, `>= 2` palavras de conteúdo)
  fica protegido contra retake/`ABORTED`/baixa confiança automáticos, salvo
  take posterior comprovado dentro de `25 s` (`>= 0,90` cobertura lexical e
  `>= 1,2x` comprimento), e o plano não poda palavras iniciais do 1º segmento
  mantido.
- `cut_plan.json` e a resposta JSON dos dois motores persistem
  `review_patch_path`, `revision_origin` (`review_patch`,
  `auto_dead_silence_trim` ou `manual_discard_ranges`) e
  `applied_discard_ranges` (ranges manuais + dead silences aplicados), também
  refletidos em `manual_decisions` no showcase.
- **Abertura, coalescing e silêncios internos (`vf-decup`):** retakes na
  abertura exigem prova estrita (similaridade `>= 0,80`, take posterior
  `>= 1,2x` maior, cobertura lexical `>= 0,90` e início em `<= 25 s`), com o
  1º bloco de fala real (`< 12 s`, `>= 2` palavras de conteúdo) protegido em
  todos os passos de poda; `_coalesce_short_internal_gaps` une
  pausas internas curtas com teto rígido de `0,32 s` e checagem acústica
  obrigatória (nunca atravessa `discard_ranges`, palavras descartadas, finais
  de frase ou não-fala), reconstruindo timeline/lip-sync;
  `_split_internal_dead_silences` divide segmentos mantidos com silêncio
  interno contínuo `> 0,55 s` (RMS `<= noise_floor + 4.5 dB`, `vad < 0,25`);
  a proteção de conteúdo usa janela de `45 s` e razão de sobreposição `0,85`.
  O `cut_export`/exportação recompila `edited_transcript.json` a partir do
  `cut_plan.json` efetivo e falha fechado com `transcript_duration_drift` se a
  duração divergir mais de `0,5 s`.

### Encoding UTF-8 no Windows

Os três `.bat` (`videoflow.bat`, `instalar_videoflow.bat` e
`preparar_pasta_videoflow.bat`) definem no topo `chcp 65001 >nul`,
`PYTHONUTF8=1` e `PYTHONIOENCODING=utf-8:replace`, preservando CRLF. Os CLIs
usam `vf_core.configure_clean_cli()` (stdout/stderr UTF-8 com `errors=replace`)
para exibir acentos PT-BR (`Inversão`, `revisão`, etc.) sem mojibake.

### Caches de desempenho

- `probe_media` usa cache LRU em memória bounded (`maxsize=512`, `OrderedDict`)
  por `(resolved_path, size, mtime_ns)`, invalidando automaticamente quando o
  arquivo muda no disco e expondo `clear_probe_cache()`; com
  `VF_PROBE_CACHE_DIR` definido, persiste também
  `<dir>/probe_<sha1(path)>.json` validado por `(resolved_path, st_size,
  st_mtime_ns)` com escrita atômica (JSON corrompido é ignorado e reescrito),
  compartilhando `ffprobe` entre subprocessos do orquestrador/showcase; preenche
  `video_start_time_sec`, `audio_start_time_sec`, `audio_duration_samples` e
  `audio_nb_frames` na mesma leitura JSON do `ffprobe` e fornece esses campos
  ao `vf-cut` sem segundo spawn; `compute_video_fingerprint` combina cache em
  memória com sidecar atômico `_fingerprints.json`, respeitando
  `VF_STUDIO_DISABLE_SHARED_CACHE=1`. O orquestrador propaga
  `VF_PROBE_CACHE_DIR=<shared_cache_dir>/probe_cache` aos workers CLI e o
  `finalize` valida o `.kdenlive` uma única vez, reaproveitando XML/relatório
  em validação e QA sheet em paralelo.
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
  `V4 PiP`; excedentes `V2b`/`V3b`/`V4b`, sem trilha genérica `V6`), guias de
  capítulos limpas sincronizadas com `YOUTUBE_UPLOAD.md` (candidatos com
  `>= 4` palavras sem reticências/conectivo inicial, busca em `±25 s`,
  fallback na sentença falada mais informativa em `±45 s` com `>= 3` palavras e
  `Parte N — Continuação` apenas sem fala válida na janela) e gate de `.ass` em `final_validation_report.json`
  (`subtitle_checks`).
- O `vf-mograph` reutiliza uma sessão Playwright compartilhada (`reuse_render_browser`/`current_render_browser`) sem abrir navegador em cache hits.
- Com `EditPlan` fixo, o orquestrador prepara `vf-mograph` e `vf-broll` em
  paralelo com `--defer-compile`, grava os manifestos próprios de cada worker e
  consolida `job_state.json` uma única vez (`motion` e depois `broll`); o
  `.kdenlive` final é compilado/validado no `finalize`. Sem `EditPlan` fixo, a
  execução permanece sequencial (`motion` -> `broll`) para preservar ocupação.
  `run_summary.json` inclui `cache_stats` (`decup`, `mograph`, `vault`).
- O `vf-audio` extrai a fonte PCM16 48 kHz estéreo uma única vez para
  `<shared_cache_dir>/source_audio/<video_fingerprint>_48k.wav` (reutilizada
  entre motores e Shorts), monta o diálogo em RAM via NumPy
  (`np.frombuffer`/slicing) com micro-fade linear de 5 ms nas emendas, grava
  `dialogue_a1_norm.wav` e mantém cache SHA-256 de SFX/música preparados com
  sidecar de envelope (`leading_silence_sec`/`peak_offset_sec`). O WAV
  normalizado também é cacheado por fingerprint de conteúdo/tamanho do vídeo
  fonte + `(voice_polish, target_lufs, true_peak, timeline)` em
  `<shared_cache>/audio_cache/`, reutilizado entre `output_dir` distintos e
  recompilações; diálogos `> 120 s` usam normalização 1-pass com `alimiter`
  (sem `normalize_loudness_2pass`). O `vf-decup` exporta `aligned_words.json`
  a 48 kHz reaproveitado pelo `vf-captions` sem rodar CTC novamente.
- O `vf-captions` extrai a fonte 16 kHz uma única vez para alinhamento CTC e
  `_load_edited_audio_16k`, fatia janelas via `wave.setpos()`/NumPy, usa
  `torch.inference_mode()` com cache de modelo por `(model_id, device)` e
  registra `font_resolved` no plano/manifesto/resultado; fallback para fonte
  declarada em `preset.font_fallbacks` é resolução normal de plataforma (sem
  warning) e `caption_font_fallback_used:<pedida>-><resolvida>` só é emitido
  quando nenhuma fonte de `[font_name, *font_fallbacks]` está instalada ou o
  fallback fica fora da lista declarada.
- O `vf-vault` expõe `query-batch-json` (1 processo/embedder para N queries) e
  cache em disco WAL-safe de `catalog-enum` (`_catalog_enum_cache.json`,
  invalidado por `mtime/size` do SQLite e do `-wal`); `vf-broll` e `vf-audio`
  pré-resolvem lotes Vault em 1 único spawn.
- `probe_webm_has_alpha` ganhou cache stat-keyed (`_ALPHA_CACHE`, limite 512,
  limpo por `clear_probe_cache()`), `scene_map` analisa frames em `<= 640px`
  expondo `dominant_speaker_x`/`dominant_speaker_y`/`screen_recording_ratio`,
  e o `qa_sheet`
  compartilha 1 MKV de fallback por chamada, extrai timestamps em paralelo
  (`ThreadPoolExecutor`, até 4 workers, ordem determinística) com fast seek
  `-ss` antes de `-i`, adiciona telemetria `visual_qa` (frames
  pretos/baixo contraste) no JSON/HTML e usa seek OpenCV no
  `extract_thumbnail_candidates` com fallback FFmpeg paralelo (até 4 workers,
  ordem preservada). O `vf-shorts` consome `dominant_speaker_x` na cascata
  `face -> saliency -> scene_map_hint -> profile_hint -> center` (fallback
  garantido por `decode_video_frame_rgb` em pipe binário `RGB24` `320x180`,
  até 4 amostras uniformes, + saliência/pele NumPy sem `cv2`;
  `decode_backend`/`decode_error` por segmento e `scene_map_path` propagado
  via `--scene-map-path`) e roteia `facepip` para `V4 PiP`.
- B-rolls preparados (`.mkv`/`.png`/`.webm`) são cacheados em
  `<shared_cache>/prepared_broll/<sha256>.<ext>` por hash da origem + geometria/
  fps/recorte/fit_mode, materializados por hardlink/cópia atômica
  (`uuid4().hex` + `os.replace`) e desligados por
  `VF_STUDIO_DISABLE_SHARED_CACHE=1`; `apply_broll_project` aceita
  `shared_cache_dir` explícito e paraleliza o preparo FFmpeg dos B-rolls únicos
  até `min(6, cpu_count)` workers preservando a ordem dos `AssetEntry`; o
  orquestrador garante unicidade global por `candidate_id`/
  `resolved_source_path`/`file_hash`/`asset_id`/`source_url` e envia
  `--forbid-any-source-reuse` (incluindo `hash:<sha256>`) ao apply, com busca
  complementar `--exclude-candidate-id`/query alternativa. No `vf-audio`, SFX e
  faixas musicais únicos também são preparados em paralelo (até
  `min(6, cpu_count)`), mantendo placements, `main_bin` e XML determinísticos;
  o showcase gera 22 variações acústicas de SFX (6 `whoosh`/6 `pop`/6
  `click`/4 `hit`).
- PiP do narrador com `pip_corner="auto"` escolhe o canto seguro via
  `choose_safe_pip_corner(SceneMap)`; o `dashboard.html` exibe a seção
  **"Tempo por Estágio"** lendo `_dados/state/run_metrics.json` quando presente.
- Camas musicais curtas (`< 30 s`, `loop=True`) em timelines `>= 60 s` são
  pré-montadas em WAV tiled contínuo (`>= 60 s`, crossfade de 0.15 s) no
  `vf-audio`, reduzindo drasticamente as entradas `<entry>`/`<filter>` no
  `.kdenlive`.

`videoflow.bat clean` executa `tools/clean_workspace.py` em dry-run por padrão
e reporta o uso em MB por área (`_vf_cache/`, `_cache/prepared_media/`, pool
`~/.vf-studio/pool/`, `data/tmp/`, `_decup_cache/`, `progress_json` e
`TesteRapido/showcase_out/`). Use `--apply` para remover apenas
caches/temporários elegíveis (via `prune_video_cache`/`prune_media_pool`,
`_cache/prepared_media/` e `*.tmp` órfãos), incluindo diretórios `_decup_cache/`
em pastas de saída/showcase e `progress*.json` concluídos dentro das áreas
limpas, `--include-showcase` para incluir o showcase e
`--max-age-days`/`--max-cache-gb` (`--max-gb` alias) para ajustar os limites.
`Legado/`, `.git/`, `packages/`, `data/broll.db`, `data/*.db`, `data/media/**`,
mídia aprovada em `~/.vf-studio/approved/**`, `.env` e `.kdenlive` são
protegidos e nunca removidos.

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
  (`vf-cut` + `vf-decup`) em Alta Retenção YouTube contínua (4–8 s em 100% do
  vídeo, `max_visual_gap_sec <= 12 s`) com Golden Set,
  `decup_comparison.html`, 7 `.kdenlive` em `<showcase_out>/kdenlive/`,
  Shorts atuais/legados com 4 janelas disjuntas, B-rolls das APIs (com fallback
  Vault/`--offline`), 6 B-rolls sintéticos, 8 SFX rotacionados, 15 `camera_fx`
  (`2.5..5.5 s`), MoGraphs variados, B-rolls únicos 50/50, legendas com 12
  estilos rotacionados e
  `retention_pacing` no relatório/dashboard, sem `melt`. Use
  `--resume-review`/`--cut-review-patch`/`--decup-review-patch`
  para retomar revisões, `--offline` para forçar 100% Vault,
  `--allow-golden-alert` para exit `0` em `PASS_COM_ALERTA_GOLDEN` (mantendo
  `ok_with_golden_alert=true`/`all_gates_passed=false`) e `--synthetic-only`
  para o mini-showcase rápido de 6 s em `<tmp>`. Com um vídeo real na raiz e
  sem `golden_reference.json`, o comparativo usa
  `golden_mode="auto_baseline"`.
- Para auditar um resultado ou execução MCP, rode `/resultados <pasta>` no
  OpenCode, `videoflow.bat resultados <pasta>` ou `vf-studio resultados
  <pasta>`; o relatório é gravado em `RESULTADOS_AUDITORIA.md`.
- `docs/DECUP_ENGINES.md` documenta o cache ASR compartilhado
  (`<video_cache>/asr_shared/asr_<model>_<lang>.json`), o cache
  `cut_work`/`decup_work` por fingerprint reutilizável pós-`NEEDS_REVIEW`,
  `update_mode="merge"`, o loop de convergência pós-verify e
  `discard_range_suggestion` de `dead_silences`/`consecutive_word`, proteção de
  glossário e palavras de conteúdo, `verify_window_cache.json`,
  `--review-patch` e patches imutáveis em `review_patches/` com
  `review_patch_sha256`, `applied_discard_ranges`/`revision_origin`,
  `--crossfade-ms`, `--align-scope`, a retomada automática/idempotente do
  showcase, a coleta unificada dos 2 motores em `NEEDS_REVIEW`, o alinhamento
  do limiar de silêncio `vf-decup` <-> Golden e o status tripartido `ok` /
  `ok_with_advisories` / `needs_review`.
- As 17 receitas ficam em `recipes/` (por exemplo `recipes/teste_completo.md`,
  `recipes/youtube.md`, `recipes/shorts.md`, `recipes/long_dark_full_broll.md`,
  `recipes/long_broll_narrator_overlay.md`, `recipes/testar_vf_decup.md`). No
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

# Gera os repomixes versionados em releases/ (consolidados + 1 por subprojeto, sem Legado/)
uv run --project packages/vf-core python scripts/pack_repomix.py

# Exporta um bundle portátil com caminhos relativos (Windows <-> Linux sem relink)
uv run --project packages/vf-core vf-core export-portable \
  saida/video_final.kdenlive --out bundle_portatil

# Fluxo completo de release: incrementa a versão automaticamente (patch),
# sincroniza versões/manifests/docs, gera os Repomixes (consolidados + 1 por
# subprojeto), valida, empacota o ZIP Windows, verifica SHA-256, faz
# commit/tag/push e publica um GitHub Release NOVO (Latest) com ZIP +
# Repomixes + SHA256SUMS.txt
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
`gh` (ZIP + Repomixes consolidados e por subprojeto + `SHA256SUMS.txt`,
marcado como **Latest**). Tags e
releases existentes nunca são reutilizados; cada release sobe a versão. Em
falha de validação, `git`, `repomix` ou `gh`, o comando retorna exit code `1`
fail-closed.

Os arquivos gerados usam a versão de `pyproject.toml` (`1.0.20`):

- `releases/repomix-videoflow-v1.0.20.md` (consolidado);
- `releases/repomix-videoflow-v1.0.20-src.md` (src/docs/contratos);
- `releases/repomix-videoflow-v1.0.20-src-core-decup.md` (inclui `vf-planner`);
- `releases/repomix-videoflow-v1.0.20-src-media-vault.md`;
- `releases/repomix-videoflow-v1.0.20-interfaces-apis-mcps.md` (Interfaces,
  CLIs, APIs externas/locais, Web/UI do Vault, MCPs, contratos, comandos
  OpenCode, receitas, canais, temas e guias de comunicação/uso);
- `releases/repomix-videoflow-v1.0.20-pkg-<subprojeto>.md` (um para cada
  subprojeto em `packages/*/pyproject.toml`: `vf-core`, `vf-cut`, `vf-decup`,
  `vf-vault`, `vf-planner`, `vf-mograph`, `vf-broll`, `vf-audio`,
  `vf-captions`, `vf-shorts`, `vf-orchestrator`);
- `releases/videoflow-studio-v1.0.20-windows.zip`;
- `releases/SHA256SUMS.txt`.

`Legado/`, `.venv/`, `.git/`, caches, `.env` real, `TesteRapido/`, artefatos de
`releases/`, `RESULTADOS_AUDITORIA.md` temporário e os caminhos proibidos
`vf-vault/.../render/templates/` e `pipeline/export.py` (FCPXML) nunca entram
no ZIP nem nos Repomix; o comando `/resultados`
(`.opencode/commands/resultados.md`) e o auditor (`tools/audit_results.py` +
`packages/vf-core/src/vf_core/results_audit.py`) entram no ZIP. O ZIP exige
`packages/vf-planner` (com README), `packages/vf-vault/AGENTS.md`,
`docs/MIDIA_APROVADA.md` e `recipes/testar_vf_decup.md`, e falha fechado se
faltarem. Os `.bat` são normalizados em CRLF no empacotamento. Configs:
`repomix.config.json`, `repomix.src.config.json`,
`repomix.src-core-decup.config.json`, `repomix.src-media-vault.config.json` e
`repomix.interfaces-apis-mcps.config.json`.

## Variáveis de ambiente úteis

| Variável | Uso |
| --- | --- |
| `VF_STUDIO_VIDEO_CACHE_DIR` | Raiz do cache compartilhado por fingerprint de vídeo (`vf-cut`/`vf-decup`/orquestrador) e de `source_audio/<video_fingerprint>_48k.wav`; no showcase equivale a `--decup-cache-dir <dir>` |
| `VF_PROBE_CACHE_DIR` | Cache persistente de `probe_media` em disco (`probe_<sha1(path)>.json` validado por `st_size`/`st_mtime_ns` com escrita atômica); compartilhado entre subprocessos dos workers CLI do orquestrador/showcase |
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
