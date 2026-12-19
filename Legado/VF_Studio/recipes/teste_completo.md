# Teste completo de todos os MCPs — `/teste-completo`

Receita canônica ativável no OpenCode: digite `/teste-completo` ou peça
*"faça um teste completo usando o vídeo na pasta raiz"*.

Objetivo: exercitar **todos os 6 MCPs instalados** (`vf-cut`,
`vf-captions`, `vf-broll`, `vf-audio`, `vf-motion`, `vf-shorts`) sobre um
único vídeo, gerando **1 `.kdenlive` longo final unificado**
(`<stem>_final.kdenlive`, com decupagem + >= 1 vídeo e 1 imagem de
B-roll a cada 45 s + áudio nivelado/ducked/SFX + motion + legendas smart
alinhadas; etapas intermediárias em `_dados/intermediarios/stages/`) **e 3 projetos
`.kdenlive` de 3 Shorts diferentes** (`short_01`, `short_02`,
`short_03`), sem nenhum `.mp4` automático.
Ao adicionar um MCP futuro ao `mcp_registry.json`, some a etapa dele aqui.

> **Pré-requisito `matte_ok`**: confira `matte_ok` no `motion_health`
> (`u2net_human_seg.onnx` **não** baixa implicitamente; se `false`,
> todo `text_behind` entra em modo letreiro fallback
> `matte_model_not_cached_sign_only_fallback`, sem baixar nada).

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Passo 0 — Descoberta do vídeo raiz

1. Liste arquivos de vídeo (`*.mp4`, `*.mkv`, `*.mov`) diretamente na pasta
   raiz do projeto. Ignore subpastas (`work/`, `teste_completo_out/`,
   `exports/`).
2. Se houver `0` vídeos: pare e avise o usuário.
3. Se houver `> 1`: liste-os e peça ao usuário escolher exatamente 1 antes de
   começar (única pergunta permitida nesta receita).
4. Se houver exatamente `1`: siga de forma autônoma até o final, sem novas
   perguntas.
5. Crie a subpasta `teste_completo_out/` e use-a como saída de todas as
   etapas. Guarde `<stem>` = nome do vídeo sem extensão.

## Etapa 1 — `vf-cut` (decupagem modo `2b`, sem MP4)


`cut_health(probe_aligner=True)` → `cut_analyze` (com auto-glossário
`sample_only=True` se o usuário não passou glossário; confira
`post_glossary_candidates` — já devolvidos pela amostra — e, havendo
termos novos, repita com `glossary=[...]`; **no máximo 2 passadas de ASR** no total: se `post_glossary_candidates == []`, **não repita o
ASR** e pare após a 1ª passada com glossário) → `cut_transcript`
paginado: repita com `offset=next_offset` até
`read_progress.complete == true` → `cut_plan` (resolver gates +
`verify_audio=True` até `verify_passed == true` e
`export_blocked == false` (1ª passada ~45–60 s; repetições
instantâneas via cache por `plan_signature` — `force_verify=True`
invalida; `auto_apply_safe_actions=True` aplica ações seguras
com rollback — rode `auto_apply_safe_actions=True` primeiro sem lista manual e
depois refine com `update_mode="merge"` + `add_*` (`add_trim_clips`/
`add_discard_clip_ids`)); com `align_scope="all_kept"` no
plano final, alinhando todos os clipes mantidos e populando o
`aligned_words.json` completo para `vf-captions` e `vf-shorts`; semântica unificada:
`update_mode="replace"` para a lista completa e
`update_mode="merge"` apenas com `add_*` (`add_trim_clips=[...]`,
`add_discard_clip_ids=[...]`) / `verify_audio=True` — merge sem
`add_*` falha fechado) → `cut_export(targets=["kdenlive"],
output_dir="teste_completo_out")` (grava o cumulativo em
`_dados/intermediarios/stages/<stem>_cut.kdenlive` e `<stem>_final.kdenlive`).
Passe `channel_profile` uma única vez no `cut_analyze`/`cut_export`
(gravado no `JobState` e herdado por todos os MCPs seguintes) e use
`cut_locate_phrase` para achar `clip_id`/`word_index` exatos em trims
cirúrgicos, sem paginar o JSON gigante. Havendo grafias residuais pontuais
do ASR, passe `text_corrections={...}` no `cut_export` (ex.:
`{"team minis": "Gemini"}`) para corrigir `text` e `words` sem 3ª passada
de Whisper.

Confira a criação de `*_job_state.json`, `*_base_timeline.json` e
`*_edited_transcript.json`, e `0` arquivos `.mp4` gerados nesta etapa.
Guarde o `job_state_path` retornado: ele alimenta todas as etapas seguintes.
Logo após o export, rode o mapa de cena uma única vez:

```bash
uv run --project <raiz>/vf-core vf-core scene-map <job_state_path>
```

Ele grava `scene_map.json` no barramento (rostos/tela por segmento),
alimentando `vf-broll`, `vf-motion` e `vf-shorts` sem re-varrer o vídeo.

## Etapa 2 — `vf-broll` (B-roll denso + Ken Burns + `_dados/revisao/review_broll.html`)


`broll_health` → `broll_suggest_slots(max_slots=0, density_sec=45.0, pair_video_and_image=True, pre_roll_sec=0.15)`
(alinhado à `anchor_word`: o B-roll entra 0,15 s **antes** da
palavra-chave — nunca antes do início da sentença — e sai depois
dela, com `covered_text` na janela; **sincronia B-roll**: `0.5 s` antes
da palavra-alvo é o ideal, máximo `1.0 s` antes; `variable_pacing=True`
dá durações de 2.5–5.5 s pelo arco da frase)
→ `broll_search_batch` em lote (1 cliente/catálogo, até 2 por slot;
`shared_cache_dir` compartilhado — default persistente entre
vídeos) e `source_mode="auto"` (todos os aprovados de
`~/.vf-studio/approved/broll` primeiro, completando online só o
necessário; ver `docs/MIDIA_APROVADA.md`) e `broll_search` buscando
em cascata pelo menos o suficiente para aplicar
**pelo menos 1 vídeo e 1 imagem para cada 45 segundos** do vídeo editado
(variedade de `zoom_in`,
`zoom_out`, `pan_left`, `pan_right`, `tilt_up`, `tilt_down`,
`diagonal_kb`, `slide_in_right`, `slide_in_bottom` com cover-crop
full-frame; mídia que
não preenche 16:9 usa `fit_mode="blur_bg"` no item — ou
`default_fit_mode` no apply — em vez de distorcer) → `broll_apply` com o
`job_state_path` atualizado, `avoid_screen_recording=True` e
`generate_review_html=True`, enviando cada
item por `candidate_id` puro (só `candidate_id` + `start_sec` +
`end_sec` são obrigatórios — ou posicione por frase com
`anchor_phrase` + `duration_sec`, resolvido via `locate_phrase`:
escolha as palavras no texto limpo e confirme os tempos com
`broll_locate_phrase`, sem matemática manual; título, licença e créditos são herdados
do `broll_catalog.json` da busca; os guias Kdenlive preservam
`query`/`provider` de cada item) e com
`fade_in_sec`/`fade_out_sec` **dentro de cada item**, nunca como
argumentos do apply. Limites duros da busca: vídeo `<= 40 MB` e
`<= 180 s` (pré-corte `.mkv` na aplicação); downloads novos ficam
em `broll_pool/` (nada de mídia solta na raiz da saída).

**Não** rode `broll_cleanup_unused` ainda: a limpeza dos downloads
não referenciados só acontece no fim (Etapa 7, após os Shorts), para
não apagar originais que o `_dados/revisao/review_broll.html` pode querer trocar.

Confira o `_dados/revisao/broll_candidates.html` do lote (top-3 por query com
preview, resolução e licença) para curadoria visual rápida, e o
`_dados/revisao/review_broll.html` (com a `anchor_word` destacada, as
palavras cobertas e o seletor de mídia alternativa por card; clipes
`slide_in_*` sem fade duplo), a
contagem vídeo+imagem por janela de 45 s
(meta `1+1 / 45 s`), avisos `broll_image_upscaled` quando houver, e
`0` `.mp4` gerados. Se o usuário rearranjar a revisão interativa
(Drag & Drop), reaplique com `broll_apply_review` (1 passo:
recompila, valida, atualiza `_dados/relatorios/CREDITS.md` e o dashboard) ou passando
`overrides_path` = `review_overrides.json` exportado no apply.

## Etapa 3 — `vf-motion` (compilação final unificada do vídeo longo)


`motion_health` (confira `matte_ok` — sempre igual a
`matte_health.ok`, **sem download implícito** de pesos; baixe o modelo
só com `allow_matte_download=True` explícito se quiser `text_behind`
real; com `matte_ok=false` e `text_behind` no projeto, rode
`baixar_assets.bat --fetch-matte` antes) →
`motion_suggest_camera_fx(mode="hybrid")` (só ênfases semânticas reais — hook,
pivô, métrica com unidade, pergunta, fechamento — desviando de
B-roll/WebMs e com snap às bordas reais da `V1`) →
`motion_apply` direto, de preferência `background=True` +
polling `motion_status(output_dir)` a cada 10–15 s (~12–15 s/gráfico,
~3–5 min no lote completo com browser persistente; progresso/ETA incremental em
`_dados/state/motion_apply_result.json`) (**pelo menos 5 animações HTML distintas**
distribuídas ao longo do vídeo inteiro — `lower_third`,
`kpi_counter`, `line_chart` ou `bar_chart`, `comparison_table`,
`timeline_steps` ou `bullet_checklist` ou `quote_card` —
opcionalmente com `theme="bernardes_ai"`; **sem**
`motion_render_graphic` duplicado separadamente: cada placement
traz `anchor_text` exato da fala sincronizada,
`enforce_reading_time=True`, `asset_id` opcional e pode reusar
`local_path` de `.webm` pré-renderizado com alfa sem
re-renderizar) sem
`project_name` (default) e `generate_review_html=True`, incluindo
`camera_fx` na V1 (efeitos `zoom_in`, `zoom_out`, `punch_in`,
`punch_out`, `drift_pan`, `jump_punch_in`, `snap_zoom_in`,
`snap_zoom_out`, `micro_drift` combinados a partir das sugestões),
`>= 1` gráfico Web Animation em `V3`, `1` efeito `perspective_25d`
polido (PNG emoldurado + `qtblend` suave, `polish=True`) e
(se `[matte]` disponível) `1` efeito `text_behind` sincronizado pelos
segmentos-fonte da decupagem, com `fallback_on_matte_error=True` para
o letreiro nunca travar o fluxo.

**Pré-voo `scene_map` (obrigatório)**: antes de escolher a janela
do `text_behind`, confira o `scene_map.json` do job e só use
janelas com `has_face && !is_screen_recording && !in_corner`
(nunca sobre gravação de tela nem PiP de canto — o pipeline emite
`text_behind_segment_not_presenter_face` e força o letreiro para
baixo/canto nesses casos). Os gráficos dockam face-safe
(`dock="auto"` nunca cobre o rosto; `center` só explícito).

Isto atualiza **1 único arquivo `.kdenlive` final**
(`teste_completo_out/<stem>_final.kdenlive`, estágios em
`_dados/intermediarios/stages/<stem>_motion.kdenlive`) contendo tudo junto no mesmo projeto,
com o retorno persistido em `_dados/state/motion_apply_result.json` (`status`/
`items_status` incrementais, warnings, contagens e caminhos — mesmo
se a sessão cair no meio — e `has_alpha == true` obrigatório em
todo `.webm` (alfa real VP9a verificado fail-closed:
`motion_webm_missing_alpha` reprova; **proibido**
`allow_broll_overlap=true` como contorno — sobreposição se corrige
cortando, movendo ou descartando, nunca autorizando manualmente):
decupagem (`V1`/`A1`), B-rolls vídeo+imagem (`V2`), motion (`V3`/`V4`),
áudio nivelado/ducked/SFX (`A1`/`A2`/`A3`) e legendas smart alinhadas
(`.ass`). Confira o `_dados/revisao/review_motion.html` e `0` `.mp4` gerados.

## Etapa 4 — `vf-audio` (A1 `-16 LUFS` + A2 ducking + A3 SFX)


`audio_health` → `audio_suggest_cues(max_sfx=4)` (lê os manifestos
`broll` + `motion` do job; SFX **básicos** — `whoosh`, `click`,
`pop`, `hit` — só em mudanças reais na tela, com `gain_db` sutil
de `-20` a `-14 dB`; com manifestos visuais, zero cue em midpoint) →
`audio_search_batch` em **1 chamada paralela** (`max_workers=4`, música +
categorias SFX no mesmo lote) com `source_mode="auto"` buscando `1` trilha
`kind="music"` com `allow_vocals=False` e `allow_attribution=True`
(aprovados exclusivos se `~/.vf-studio/approved/{sfx,music}` tiver
arquivos — zero HTTP; senão online, com trim de pico para `whoosh`
de 3,5–12 s)
(música/SFX CC-BY entram com crédito; `shared_cache_dir` opcional) e `min_duration_sec=60`
(sem voz; playlist `music_tracks` com 2 trilhas + `crossfade_sec`
se disponíveis) e `>= 3` efeitos
`kind="sfx"` sem voz falada (bloqueio anti-pronúncia da cascata
free/keyless/local, zero síntese procedural) → `audio_apply` com o
`job_state_path` atualizado, `dialogue_mode="auto"`,
`normalize_dialogue=True`, `dialogue_target_lufs=-16.0`,
`voice_polish="clean"`, `ducking_mode="tight_adaptive"` e
`generate_review_html=True`, referenciando música e SFX por
`candidate_id` do `audio_catalog.json` (downloads em `audio_pool/`;
itens SFX com schema `at_sec`/`max_duration_sec`/`category`/`gain_db`
e `align_peak=True` (pico alinhado ao corte); varie os arquivos
de SFX por categoria — nunca repita o mesmo clique 3× seguidos
(o apply emite `audio_sfx_repeated_same_file`);
a limpeza `audio_cleanup_unused` só roda no fim, na Etapa 7).
Os ganhos e o loop da cama vão
**dentro do item de música** (`loop`, `base_gain_db` e `duck_gain_db`
de cada item), nunca como argumentos do apply.

Confira o `_dados/revisao/review_audio.html`, o `dialogue_mode_used` (track_gain ou
normalized_wav com `dialogue_a1_norm.wav`), `true_peak_dbtp`/
`effective_lufs`/`target_reached` (atenção ao warning
`dialogue_lufs_target_not_reached`) e `0` `.mp4` gerados.

## Etapa 5 — `vf-captions` (smart captions + anticolisão V2/V3)


`captions_health` → `captions_presets` → `captions_suggest_smart` →
`captions_generate` usando `job_state_path` da Etapa 1
(o modo `smart` lê o `dialogue_a1_norm.wav` da Etapa 4 e os
manifestos `broll` (Etapa 2) + `motion` (Etapa 3) do job como
janelas bloqueadas/suaves: zero legenda sobre WebM/B-roll e
zero legenda travada; `captions_ass` sai com
`provider/license="generated"`),
(opcionalmente `channel_profile="bernardes_ai"` ou
`"canal_principal"` no início para herdar tema/preset do canal),
`caption_mode="smart"`, `smart_max_moments=0` (auto-escala 12–22% em
vídeos longos), `smart_hook_preset="opus_punch"`,
`style_rotation=["editorial_gold", "cyber_neon", "cinema_pill", "mono_terminal", "opus_punch"]`
(os 5 estilos alternam ciclicamente nos momentos do corpo; o gancho
mantém o preset do hook), `preset="editorial_gold"` (base),
`highlight_mode="active_word"`,
`caption_size="media"`, `caption_position="bottom"` (padrão
definitivo de vídeo longo 16:9), `tail_linger_sec=0.22`,
`min_last_word_sec=0.22`, `align_words="auto"`
(reusa `aligned_words.json` do `vf-cut` quando presente) e
`text_corrections` se necessário (ex.: `{"team minis": "Gemini"}`) e,
opcionalmente, `theme="bernardes_ai"` (ou `"canal_principal"`) para
herdar cor ativa e fonte do `BrandTheme` em todos os estilos.

Confira `selected_moments` (gancho `is_hook` nos primeiros 30 s, nenhum
terminando em conector suspenso), `range_presets`, o status do
alinhamento (`alignment_applied`/`alignment_reason`/
`reused_cut_alignments`/`reuse_reason`; confira
`reused_cut_alignments > 0` quando o `vf-cut` já alinhou) e ausência
de `.mp4`. As legendas passam pelo clamp acústico anti-travamento
sobre o áudio editado (nenhuma palavra fica presa após o fim da fala). Sem
`project_name`, grava `_dados/intermediarios/stages/<stem>_captions.kdenlive` +
`<stem>_final.kdenlive`.

## Etapa 6 — `vf-shorts` (3 projetos de Shorts diferentes)


`shorts_health` → `shorts_suggest_hooks(max_hooks=5)` → escolha **3
ganchos distintos** (sem terminar em conector suspenso) e chame
`shorts_create` 3 vezes com `generate_qa_sheet=True` (cada Short ganha
seu `qa_contact_sheet.png` vertical 9:16 para conferência visual):

- `short_01/short_01.kdenlive` com `layout="full_face"`
  (legendas `caption_size="grande"`, `caption_position="lower_third"`);
- `short_02/short_02.kdenlive` com `layout="split_screen"` **sem**
  `bottom_media_paths`: o `shorts_create(layout="split_screen")`
  reaproveita automaticamente os B-rolls aprovados do `broll.json` do
  `job_state` pai (sem montar caminhos manuais; `bottom_media_paths`
  explícito continua respeitado) e usa vários B-rolls distintos da
  Etapa 2 (evitando `short_bottom_media_excessive_loop`; legendas
  `caption_size="grande"`, `caption_position="lower_third"`) (`.mp4` ou
  `.mkv` pré-cortado são aceitos; `bottom_fit_mode="cover"`, metade
  inferior 100% preenchida com `avfilter.crop`);
- `short_03/short_03.kdenlive` com `layout="screen_speaker_split"`
  (V1 em close-up fechado no rosto do apresentador via `qtblend` puro,
  sem `avfilter.crop`; V2 com a tela em zoom em clipes `.mkv` 1080×960
  pré-cortados longe da facecam — zero vazamento do apresentador; com
  `bottom_media_path` explícito, `bottom_fit_mode="blur_bg"` compõe
  fundo desfocado quando a mídia inferior não for 16:9). Legendas com
  `caption_size="grande"`, `caption_position="lower_third"`.

Confira `tracking_method`/`warnings` de cada Short
(`face_tracking_fallback_centered` quando o rastreio cai no centro;
`speaker_x_hint` força `manual_hint`) e o diagnóstico
`segment_tracking` de cada segmento (`reason`, `mean_luma`,
`frames_decoded`, `suggested_speaker_x_hint`).

Para cada Short, rode `captions_generate(..., caption_mode="full",
preset="opus_punch", align_words="auto", caption_size="grande",
caption_position="lower_third")`
sobre o `job_state_path` daquele Short (`short_01`, `short_02` e
`short_03` usam `caption_size="grande"` e `caption_position="lower_third"`),
atualizando cada `short_0X.kdenlive` **no lugar**
(in-place, sem criar `<stem>_final.kdenlive` novo) com legendas 9:16.

**QA pós-legenda (obrigatório por Short)**: para cada um dos 3
Shorts, rode `vf-core qa-sheet` **depois** do `captions_generate`
e inspecione visualmente antes da Etapa 7 (6+ quadros cobrindo
início, meio e fim do Short, com as legendas visíveis):

```bash
uv run --project <raiz>/vf-core vf-core qa-sheet teste_completo_out/short_01/short_01.kdenlive --output-dir teste_completo_out/short_01 --job-state <job_state_short_01> --timeout 0
uv run --project <raiz>/vf-core vf-core qa-sheet teste_completo_out/short_02/short_02.kdenlive --output-dir teste_completo_out/short_02 --job-state <job_state_short_02> --timeout 0
uv run --project <raiz>/vf-core vf-core qa-sheet teste_completo_out/short_03/short_03.kdenlive --output-dir teste_completo_out/short_03 --job-state <job_state_short_03> --timeout 0
```

Se o vídeo for curto demais (< 90 s) para 3 janelas sem sobreposição,
gere quantas couberem e avise explicitamente quais faltaram.

## Etapa 7 — Validação final (`vf-core validate-project` + QA visual)


Se houve `broll_apply_review(..., refresh_downstream=True)` (ou
`vf-core refresh-downstream <job_state>`), áudio e legendas já
foram recalculados em cascata — confira `stale_stages` vazio no
`JobState`. Só agora, após os Shorts, rode `broll_cleanup_unused` e
`audio_cleanup_unused` (se ainda não rodaram) e a limpeza de cache
(`clean-cache`) abaixo.

Via CLI do `vf-core`, sem depender do binário no `PATH`:

```bash
uv run --project <raiz>/vf-core vf-core validate-project teste_completo_out/<stem>_final.kdenlive --job-state <job_state_path> --summary
uv run --project <raiz>/vf-core vf-core qa-sheet teste_completo_out/<stem>_final.kdenlive --output-dir teste_completo_out --job-state <job_state_path> --timeout 0
uv run --project <raiz>/vf-core vf-core youtube-pack teste_completo_out --job-state <job_state_path>
uv run --project <raiz>/vf-core vf-core extract-thumbnails teste_completo_out/<stem>_final.kdenlive teste_completo_out --job-state <job_state_path>
uv run --project <raiz>/vf-core vf-core dashboard teste_completo_out --job-state <job_state_path>
uv run --project <raiz>/vf-core vf-core clean-cache teste_completo_out
```

Confira `ok == true` e `attributions_complete == true` no relatório
(o `--summary` imprime só o resumo: contagens, atribuições e áudio),
mais `editorial_checks.motion_alpha_ok == true`,
`editorial_checks.v3_v4_graphic_overlaps == []` e
`editorial_checks.cross_stage_duplicate_sources == []`
de validação, a geração de
`_dados/relatorios/final_validation_report.json` e **`_dados/relatorios/CREDITS.md`** (tabela de
atribuições pronta para a descrição), além das imagens da contact
sheet de QA visual. Inspecione visualmente
`_dados/relatorios/thumbnails/thumbnails_sheet.png` e leia
`_dados/relatorios/YOUTUBE_UPLOAD.md` antes do relatório final.

## Etapa 8 — Relatório final (zero `.mp4` automático)


Entregue um resumo estruturado contendo:

- caminho do `.kdenlive` longo unificado (`<stem>_final.kdenlive`),
  contendo V1 com `camera_fx`/A1 (cortes), V2/V3/V4 (B-roll + motion),
  `.ass` smart alinhado, A1/A2/A3 de áudio, e os intermediários em
  `_dados/intermediarios/stages/`;
- caminhos dos 3 projetos de Shorts (`short_01`, `short_02`, `short_03`);
- caminhos de `_dados/revisao/review_broll.html`, `_dados/revisao/review_audio.html` e `_dados/revisao/review_motion.html`;
- caminhos de `_dados/relatorios/final_validation_report.json` e `_dados/relatorios/CREDITS.md`;
- caminho de `_dados/state/motion_apply_result.json` e os `qa_contact_sheet.png`
  dos Shorts (`short_01`/`short_02`/`short_03`) — **inspecione
  visualmente** os `qa_contact_sheet.png` (longo e Shorts, que
  amostram legendas) conferindo a legibilidade (`media` + `bottom`
  no vídeo longo e `grande` + `lower_third` nos Shorts) antes de
  fechar este relatório;
- tabela de licenças/atribuições de todos os assets usados;
- estatísticas: vídeos/imagens de B-roll aplicados vs. meta `1+1 / 45 s`,
  status do alinhamento CTC (`alignment_applied`/`alignment_reason`/
  `reused_cut_alignments`), modo de normalização da A1
  (`dialogue_mode_used`/`target_reached`), efeitos `camera_fx` na V1 e
  `tracking_method` de cada Short;
- pergunta única final oferecendo renderização opt-in via
  `motion_render` (`melt.exe`) apenas se o usuário pedir.

## Resiliência controlada

Se, em ambiente sem internet, `broll_search` ou `audio_search` retornar `0`
resultados online e não houver pasta local, reporte explicitamente qual
etapa ficou sem mídia externa, registre os `warnings` retornados e continue
as demais etapas sem inventar mídia procedural. Se o browser local ou o
extra `[matte]` estiverem ausentes, reporte as etapas de `vf-motion`
afetadas e siga com o restante.

## Organização final

Antes de organizar, rode `vf-core organize-output <pasta-de-saida> --dry-run`
para conferir `would_move`/`kept_root`/`protected_skipped`; **nunca** rode
`organize-output` na pasta raiz do workspace. Depois rode
`vf-core organize-output <pasta-de-saida>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png` (apresentador
centralizado nos Shorts) antes do relatório. Para o cache compartilhado,
`vf-cut reuse-or-status <video>` e `vf-core cache-status <video>` mostram o
reuso sem rodar Whisper de novo; rode `vf-core cache-prune <dir-do-cache>`
para expirar entradas antigas/excedentes do `_vf_cache/`.

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
