# YouTube — `/youtube`

Vídeo longo completo em um único `.kdenlive` cumulativo, sem MP4
automático: decupagem + B-roll denso + motion + áudio
nivelado/ducked + legendas smart, com validação final
(`validate-project --summary`) e QA visual (`qa-sheet`).

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/youtube` ou peça *"monta o vídeo longo completo do vídeo na
pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: siga a receita `/decupar` com
   `cut_health(probe_aligner=True)` (confira `post_glossary_candidates`
   — já devolvidos por `sample_only=True`; **no máximo 2 passadas de
   ASR**: se `== []`, não repita o ASR), `cut_transcript` paginado
   até `read_progress.complete == true`, plan com gates/`verify_audio=True`
   até `export_blocked == false` (cache de verify por assinatura
   na 2ª passada; rode `auto_apply_safe_actions=True` primeiro sem lista
   manual e depois refine com `update_mode="merge"` + `add_*`) (semântica
   unificada: `update_mode="replace"` para lista completa, `update_mode="merge"`
   apenas com `add_*` / `verify_audio=True`;
   `confirm_verify_clip_ids`/`confirm_keep_clip_ids` também são
   aceitos em merge, unidos aos `add_*`) com `align_scope="all_kept"`
    no plano final (popula o `aligned_words.json` completo para
    `vf-captions`/`vf-shorts`); passe `channel_profile` 1 vez no
    analyze/export (herdado via `JobState`) e use `cut_locate_phrase`
    para trims cirúrgicos sem paginar o JSON gigante →
    `vf-core scene-map <job_state>` uma única vez após o export
    (alimenta broll/motion/shorts) →
   export `targets=["kdenlive"]` (grava `_dados/intermediarios/stages/<stem>_cut.kdenlive` +
   `<stem>_final.kdenlive`). Guarde o `job_state_path`. Se restarem
   grafias residuais pontuais do ASR, passe `text_corrections={...}` no
   `cut_export` (ex.: `{"team minis": "Gemini"}`) para corrigir `text` e
   `words` sem 3ª passada de Whisper.
2. **B-roll (`vf-broll`)**: `broll_health` →
   `broll_suggest_slots(max_slots=0, density_sec=45.0, pair_video_and_image=True, pre_roll_sec=0.15, variable_pacing=True)`
   (alinhado à `anchor_word`, nunca antes da sentença; sincronia B-roll
   `0.5 s` antes da palavra-alvo é o ideal, máximo `1.0 s` antes) +
   `broll_search_batch` em lote (`shared_cache_dir` persistente +
    `source_mode="auto"`: aprovados de `~/.vf-studio/approved/broll`
    primeiro, completa online só o necessário; guias preservam
    `query`/`provider`; confira o `_dados/revisao/broll_candidates.html` do lote
    e posicione por frase com `anchor_phrase` + `duration_sec`
    quando preferir não calcular tempos) →
   busque/aplique pelo menos 1 vídeo e 1 imagem para cada 45 segundos
   (variedade `zoom_in`/`zoom_out`/`pan_left`/`pan_right`/`tilt_up`/
   `diagonal_kb`/`slide_in_right`, cover-crop
   full-frame; mídia não-16:9 com `fit_mode="blur_bg"` dentro do item;
   atenção a avisos `broll_image_upscaled`) → `broll_apply` por
   `candidate_id` puro (só `candidate_id` + `start_sec` + `end_sec`;
   créditos do catálogo), com `avoid_screen_recording=True`, os fades
   dentro de cada item e `generate_review_html=True` (downloads em
   `broll_pool/`; o
   `_dados/revisao/review_broll.html` destaca a `anchor_word` e traz seletor de alternativas;
   trocas pós-review via `broll_apply_review` em 1 passo;
   `broll_cleanup_unused` só no fim, após a validação). Shorts derivados
   com `shorts_create(layout="split_screen")` omitem `bottom_media_paths`
   e carregam automaticamente os B-rolls de `broll.json` do `job_state`
   pai (sem montar caminhos manuais).
3. **Motion (`vf-motion`)**: `motion_health` (confira `matte_ok`,
   sem download implícito de pesos do matte) →
   `motion_suggest_camera_fx` (só ênfases semânticas reais, desviando
   de B-roll e WebMs) → `motion_apply` direto, de preferência `background=True` +
   `motion_status` a cada 10–15 s (~12–15 s/gráfico (~3–5 min no lote completo) com browser persistente;
   ETA em `_dados/state/motion_apply_result.json`) (pelo menos 3 animações
   HTML distintas, ex.: `kpi_counter`, `line_chart`, `comparison_table`,
   opcionalmente com `theme="bernardes_ai"` (16 templates, incluindo
    os técnicos `code_block`, `terminal_command`,
    `architecture_flow` e `prompt_card`); placements com
   `anchor_text` exato da fala e `enforce_reading_time=True`, sem
   `motion_render_graphic` duplicado separadamente — `local_path` de
   `.webm` pré-renderizado com alfa é reusado sem re-renderizar) sem
   `project_name` (default `<stem>_final.kdenlive` + `_dados/intermediarios/stages/`) com
   itens `camera_fx` na V1, >= 1 gráfico em V3, 1 `perspective_25d` e,
   se `[matte]` estiver disponível, 1 `text_behind` com
   `fallback_on_matte_error=True`; todo `.webm` exige
   `has_alpha == true` (alfa VP9a verificado fail-closed) e é
   **proibido** `allow_broll_overlap=true` como contorno; confira também o
   `_dados/state/motion_apply_result.json` persistido na saída.
4. **Áudio (`vf-audio`)**: `audio_health` → `audio_suggest_cues`
   (lê manifestos `broll` + `motion`; SFX **básicos** — `whoosh`,
   `click`, `pop`, `hit` — só em mudanças reais na tela, zero cue em
   midpoint, `gain_db` de `-20` a `-14 dB`, `align_peak=True`) →
   `audio_search_batch` em **1 chamada paralela** (`max_workers=4`, música +
   SFX no mesmo lote) com `source_mode="auto"`, `allow_vocals=False`,
    `allow_attribution=True`
    (música/SFX CC-BY com crédito; aprovados exclusivos se existirem
    em `~/.vf-studio/approved/{sfx,music}`, senão online com trim de
    pico para `whoosh` de 3,5–12 s) e `min_duration_sec=60` para música
   (SFX usa fonte ≤ 3,5 s; 1 música instrumental, ou playlist
   `music_tracks` com crossfade, + >= 3 SFX básicos distribuídos) →
   `audio_apply` por `candidate_id` (`MusicPlacement.asset_id`
   opcional) com schema SFX `at_sec`/`max_duration_sec`/`category`/`gain_db`,
   `voice_polish="clean"` e `ducking_mode="tight_adaptive"`,
   `dialogue_mode="auto"`, `normalize_dialogue=True` e
   `dialogue_target_lufs=-16.0` (downloads em `audio_pool/`; ganhos/loop
   da cama dentro do item de música; `audio_cleanup_unused` só no fim);
   confira `target_reached` (warning
   `dialogue_lufs_target_not_reached` se `-16 LUFS` não for atingido).
5. **Legendas (`vf-captions`)**: `captions_health` →
   `captions_suggest_smart` → `captions_generate` com
   `caption_mode="smart"` (lê o `dialogue_a1_norm.wav` da etapa de
   áudio + manifestos `broll`/`motion`: zero legenda sobre WebM ou
   B-roll, zero legenda travada), `smart_max_moments=0`,
   `smart_hook_preset="opus_punch"`,
   `style_rotation=["editorial_gold", "cyber_neon", "cinema_pill", "mono_terminal", "opus_punch"]`,
   `highlight_mode="active_word"`, `caption_size="media"`,
   `caption_position="bottom"` (padrão definitivo de vídeo longo 16:9),
   `align_words="auto"`, opcionalmente `channel_profile="bernardes_ai"` e
   `text_corrections` se necessário e, opcionalmente,
   `theme="bernardes_ai"` (BrandTheme). Sem `project_name`, grava
   `_dados/intermediarios/stages/<stem>_captions.kdenlive` + `<stem>_final.kdenlive`.
6. **Validação (`vf-core`)**: via
   `uv run --project <raiz>/vf-core vf-core validate-project
   <saida>/<stem>_final.kdenlive --job-state <job_state_path>
   --summary` →
   confira `ok == true`, `attributions_complete == true`,
    `editorial_checks.motion_alpha_ok == true`,
    `editorial_checks.v3_v4_graphic_overlaps == []` e
    `editorial_checks.cross_stage_duplicate_sources == []`,
   `_dados/relatorios/final_validation_report.json` e `_dados/relatorios/CREDITS.md`; rode os cleanups
   (`broll_cleanup_unused`/`audio_cleanup_unused`) só agora, no fim;
   em seguida `uv run --project <raiz>/vf-core vf-core qa-sheet
   <saida>/<stem>_final.kdenlive --output-dir <saida>
   --job-state <job_state_path> --timeout 0` para a contact
   sheet de QA visual (**inspecione visualmente** o
   `qa_contact_sheet.png` antes da entrega); depois
   `uv run --project <raiz>/vf-core vf-core youtube-pack <saida>
   --job-state <job_state_path>` (`YOUTUBE_UPLOAD.md`) e
   `uv run --project <raiz>/vf-core vf-core extract-thumbnails
   <saida>/<stem>_final.kdenlive <saida> --job-state <job_state_path>`
   (thumbnails ranqueadas, linkadas no dashboard); depois
   `uv run --project <raiz>/vf-core
   vf-core dashboard <saida> --job-state <job_state_path>` (painel
   `_dados/relatorios/dashboard.html`) e `uv run --project <raiz>/vf-core vf-core
   clean-cache <saida>` (limpa caches não referenciados).

## Entrega

Mostre o `.kdenlive` final único (`<stem>_final.kdenlive`) com V1 com
`camera_fx`/A1, V2/V3/V4, A2/A3 e `.ass`; os intermediários em
`_dados/intermediarios/stages/`; os `_dados/revisao/review_broll.html`/`_dados/revisao/review_audio.html`/`_dados/revisao/review_motion.html`;
o `_dados/relatorios/final_validation_report.json` e o `_dados/relatorios/CREDITS.md`; a tabela de
licenças; e só então pergunte se quer render opt-in via `motion_render`.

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
