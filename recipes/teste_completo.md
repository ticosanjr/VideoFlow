<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "teste_completo",
  "name": "Teste Completo",
  "video_kind": "youtube_long",
  "aspect_preset": "landscape_16_9",
  "decup_profile": "balanced",
  "hide_v1": false,
  "broll_enabled": true,
  "broll_cadence_sec": [
    4.0,
    8.0
  ],
  "broll_duration_sec": [
    2.5,
    8.0
  ],
  "broll_coverage_target": [
    0.15,
    0.55
  ],
  "allow_pip_narrator": true,
  "mograph_enabled": true,
  "allowed_mograph_templates": [
    "lower_third",
    "kpi_counter",
    "line_chart",
    "comparison_table",
    "timeline_steps",
    "quote_card",
    "code_block",
    "terminal_command",
    "architecture_flow",
    "prompt_card",
    "headline_card",
    "tweet_card",
    "stat_card",
    "chart_card",
    "metric_grid",
    "list_timeline",
    "comparison",
    "quote",
    "headline",
    "code_card",
    "chapter_title",
    "site_3d"
  ],
  "mograph_cadence_sec": [
    4.0,
    8.0
  ],
  "mograph_duration_sec": [
    2.5,
    6.0
  ],
  "allow_site_3d": true,
  "camera_fx_enabled": true,
  "allowed_camera_fx": [
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "punch_in",
    "punch_out",
    "drift_pan",
    "jump_punch_in",
    "snap_zoom_in",
    "snap_zoom_out",
    "micro_drift",
    "drop_in",
    "drop_out",
    "drop_in_slow_zoom_out",
    "slow_zoom_in_drop_out"
  ],
  "camera_fx_cadence_sec": [
    4.0,
    8.0
  ],
  "sfx_enabled": true,
  "sfx_cooldown_uses": 3,
  "sfx_min_gap_sec": 3.0,
  "sfx_allowed_tags": [
    "sfx:whoosh",
    "sfx:click",
    "sfx:pop",
    "sfx:impact"
  ],
  "music_enabled": true,
  "music_duck_gain_db": -28.0,
  "music_base_gain_db": -18.0,
  "music_allowed_tags": [
    "music:tech",
    "music:ambient",
    "music:cinematic",
    "music:lofi"
  ],
  "captions_mode": "smart",
  "editorial_instructions_md": ""
}
-->

# Teste completo super-showcase — `/teste-completo` (Alta Retenção YouTube)

Receita canônica que exercita todos os módulos (`vf-cut`, `vf-decup`, `vf-planner`, `vf-broll`, `vf-mograph` (MoGraph/motion), `vf-audio`, `vf-captions` e `vf-shorts`) sobre um vídeo, preservando o teste completo legado (`teste_completo_out/`) e o showcase dual atual (`showcase_out/`): duas edições longas, Shorts, Vault, Golden Set, revisões, QA, thumbnails, publicação e zero `.mp4` automático. O modo **Alta Retenção YouTube** usa troca de estímulo visual variável a cada `4.0..8.0 s` guiada pelo transcript, B-rolls reais das APIs configuradas com fallback limpo para o Vault, catálogo completo de `camera_fx`, MoGraphs variados e legendas rotacionadas.

## Ativação e cache padrão
Digite `/teste-completo`, peça *"faça um teste completo usando o vídeo na pasta raiz"* ou rode `videoflow.bat test-showcase --synthetic`;
flags: `--auto-approve-clean` (padrão ativo em vídeos reais; desative com `--no-auto-approve-clean`), `--resume-review`, `--cut-review-patch`, `--decup-review-patch`, `--decup-cache-dir`, `--keep-out`, `--cut-job-state` e `--decup-job-state` (revisão manual prévia sem re-rodar ASR), `--offline`, `--allow-golden-alert` e `--synthetic-only` (mini-showcase de 6 s em `<tmp>`). `--offline`/`--synthetic-only` nunca fazem chamadas de API de B-roll.
Cache compartilhado de decupagem/ASR **ativo por padrão** em `showcase_out/_decup_cache` (ou `VF_STUDIO_VIDEO_CACHE_DIR` / `--decup-cache-dir`), reutilizado entre motores/execuções (`cache-status`, `clone-base-job`, `cache-prune`, `clean-cache`), incluindo o cache `cut_work` persistido mesmo após `NEEDS_REVIEW`.
O showcase também retoma automaticamente um `JobState` revisado válido presente em `showcase_out/` ou no cache de decupagem, sem exigir flags manuais, preservando `decup_work` e `job_state*.json` durante a limpeza. Em `decup_needs_review`, a execução para imediatamente com `stage_aborted="decup"`, `composite_status="NEEDS_REVIEW"`, `review_summary` e `review_checklist_path`, sem validações vazias em cascata.

## 0. Descoberta, fixtures e Vault
- Localize o vídeo real na raiz (ou mídia sintética determinística de `tools/generate_showcase_fixtures.py`); saída em `showcase_out/` (compatível com o layout legado em `teste_completo_out/`).
- 6 B-rolls de vídeo distintos `1920x1080` com `>= 5.0 s` (30/60 fps, `>= 30 s` totais), 3 fotos distintas `1920x1080`, 8 SFX distintos (2 variantes por categoria `whoosh`, `click`, `pop` e `hit`/`sfx:impact`) e 2 músicas; **todos** os assets ingeridos/auto-aprovados (`status="approved"`) no Vault do showcase com o mesmo `data_dir` repassado aos workers (`vault_record_use_failed` zero). Os 6 B-rolls são repassados a `short_derived_9x16` e `short_02` (`bottom_media_paths`) para cobrir Shorts de 27–30 s sem loop excessivo.
- Gere `golden_reference.json` e `showcase_edit_plan_seed.json`; `vf-planner` valida `edit_plan.json` fail-closed contra `RecipeSpec` + `VaultEnumCatalog`; registre `planner_mode_used` (`llm_api` ou `explicit_plan`).

## 1. Decupagem dual (`vf-cut` + `vf-decup`)
- Rode os dois motores em pastas independentes (`showcase_out/vf_cut` e `showcase_out/vf_decup`) no contrato `protocol-run`, `verify_audio=True`, `align_scope="all_kept"`, `text_corrections` quando houver grafia residual, `scene-map` → `scene_map.json` e cache por fingerprint (sem 2ª passada ASR), com `cut_work`/`decup_work` materializados por fingerprint e reutilizados após `NEEDS_REVIEW` (`analysis_cache_hit`/`asr_cache_hit`/`decup_cache_hit`).
- Preserve `cut_health`/`cut_analyze` (auto-glossário `sample_only=True`, `post_glossary_candidates`, até 2 passadas de ASR), `cut_transcript` paginado (`offset=next_offset`/`read_progress.complete`), `cut_plan` (`verify_passed`, `export_blocked`, `blocking_reasons`, `profile_used`, `auto_apply_safe_actions=True`, `update_mode="merge"`/`"replace"`, default `balanced` com herança em `merge`, `--align-scope`, `--crossfade-ms`, `add_trim_clips`, `add_discard_clip_ids`, convergência pós-verify, `--review-patch '@arquivo.json'` com `--dry-run` e rollback atômico, `--discard-ranges '@arquivo.json'`, persistência de `review_patch_path`/`revision_origin`/`applied_discard_ranges`, template só com ações ativas/kept e sem conflitos), `verify_window_cache.json` no `verify_audio` do `vf-cut`, `cut_locate_phrase` e `cut_export(targets=["kdenlive"])` em `_dados/intermediarios/stages/` + `<stem>_final.kdenlive`; `decup_needs_review` imprime exatamente `review_summary` (blocking_reasons não vazio, residual/heard/dead_silences, top_pending_clips, `review_patch_path`/`applied_discard_ranges` e caminhos `cut_plan.json`/`verify_report.json`/`verify_script.md`/`review_checklist.md`).
- No `vf-decup`, `auto_approve_clean=True` converge `dead_silences` seguros em até 3 iterações (margem 60 ms de palavras ativas, mínimo 0.25 s, RMS `<= noise_floor + 6 dB`, fade 15 ms, fail-closed para casos dúbios); termos do glossário e palavras de conteúdo (`>= 3` caracteres acima de `noise_floor + 4 dB`) são protegidos de auto-drop e `ABORTED` curto exige repetição/sobreposição comprovada.

## 2. B-roll e Motion/MoGraph de Alta Retenção
- `broll_health` → `broll_suggest_slots(max_slots=0, density_sec=45.0, pair_video_and_image=True, pre_roll_sec=0.15)` (âncora `anchor_word`/`anchor_phrase`/`anchor_lead_sec` 0,5 s ideal, máximo 1,0 s, `covered_text`, `variable_pacing` 2,5–5,5 s) → `broll_search_batch`/`broll_search` com `source_mode="auto"`, `shared_cache_dir`, `>= 1 vídeo + 1 imagem a cada 45 s` (meta `1+1 / 45 s`), `broll_catalog.json`, `broll_pool/`, limites 40 MB/180 s e `broll_image_upscaled` quando aplicável. Quando houver `PEXELS_API_KEY`/`PIXABAY_API_KEY`/`UNSPLASH_ACCESS_KEY`/`COVERR_API_KEY` e não for `--offline`/`--synthetic-only`, o plano de alta retenção executa `vf-broll search-batch` com queries do `EditedTranscript` (`shared_cache_dir=~/.vf-studio/pool/broll`, `source_mode="vault_first"`, `allow_external_fallback=True`) e reporta `broll_sources_used: {"api": X, "vault": Y}`; sem chaves ou offline cai suavemente para 100% Vault/fixtures.
- `broll_apply` (`avoid_screen_recording=True`, `generate_review_html=True`, fades `fade_in_sec`/`fade_out_sec` por item, `candidate_id` puro ou `anchor_phrase`+`duration_sec`, `fit_mode="cover"`/`"blur_bg"`/`"custom_bg"`, motion `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `tilt_up`, `tilt_down`, `diagonal_kb`, `slide_in_right`, `slide_in_bottom`, `static`); o plano explícito do showcase ancora B-rolls em janelas `is_screen_recording == False` do `scene_map.json` e qualquer reposicionamento por tela registra `manifest.meta["repositioned_slots"]` com `asset_id`, `original_start_sec`, `original_end_sec`, `new_start_sec`, `new_end_sec` e `reason` (`screen_recording_overlap` ou `no_non_screen_window_available` em vídeo 100% tela); gere `_dados/revisao/review_broll.html` + `broll_candidates.html`; `broll_apply_review` com `overrides_path`/`refresh_downstream=True`; `broll_cleanup_unused` só ao final.
- `motion_health` (`matte_ok`; sem download implícito; `allow_matte_download=True` só explícito; fallback `matte_model_not_cached_sign_only_fallback`) → `motion_suggest_camera_fx(mode="hybrid")` → `motion_apply` com `background=True`/`motion_status`, `anchor_text`, `enforce_reading_time=True`, `theme="bernardes_ai"`, `>= 5` animações HTML (`lower_third`, `kpi_counter`, `line_chart`/`bar_chart`/`chart_card`, `comparison_table`, `timeline_steps`/`bullet_checklist`/`quote_card`, `stat_card`, `headline_card`, `metric_grid`, `list_timeline`, `comparison`, `quote`, `headline`, `code_card`, `chapter_title`), `site_3d`, WebM VP9 Alpha (`has_alpha=true`, sem `motion_webm_missing_alpha`), `camera_fx` na V1 (catálogo completo `zoom_in`, `zoom_out`, `punch_in`, `punch_out`, `drift_pan`, `jump_punch_in`, `snap_zoom_in`, `snap_zoom_out`, `micro_drift`, `drop_in`, `drop_out`, `pan_left`, `pan_right`, `drop_in_slow_zoom_out`, `slow_zoom_in_drop_out`), `perspective_25d` (`polish=True`) e `text_behind` (só `has_face && !is_screen_recording && !in_corner`, `fallback_on_matte_error=True`; `allow_broll_overlap=true` proibido), `motion_apply_result.json` e `_dados/revisao/review_motion.html`. O plano de alta retenção alterna estímulos visuais não-sobrepostos em intervalos variáveis `4.0..8.0 s` alinhados a sentenças, com `>= 8` templates MoGraph distintos contextualizados pelo transcript, `lower_third` em `screen_zone="bottom"` sobre legenda ativa (`caption_collisions_avoided >= 1`, `\an8`) e cap de no máximo 18 cards únicos em vídeos longos.

## 3. Áudio e legendas
- `audio_health` → `audio_suggest_cues(max_sfx=4)` (SFX `whoosh`/`click`/`pop`/`hit` em mudanças reais, `gain_db` -20..-14) → `audio_search_batch(max_workers=4)` com `source_mode="auto"`/`shared_cache_dir`, música `kind="music"` `allow_vocals=False`, `allow_attribution=True`, `min_duration_sec=60` (2 trilhas + crossfade quando disponíveis) e `>= 3` SFX sem voz falada → `audio_apply` (`dialogue_mode="auto"`, `normalize_dialogue=True`, `dialogue_target_lufs=-16.0`, `voice_polish="broadcast"`, `ducking_mode="tight_adaptive"`, `audio_catalog.json`, `audio_pool/`, `at_sec`/`max_duration_sec`/`category`/`gain_db`, `align_peak=True`, `loop`/`base_gain_db`/`duck_gain_db` no item de música; quando há `>= 2` arquivos validados da mesma categoria no catálogo/pool, o `vf-audio` rotaciona os 8 SFX distintos com cooldown de 2 usos e zera `audio_sfx_repeated_same_file`; com apenas 1 arquivo na categoria mantém o aviso se usado `>= 3x`); confira `dialogue_a1_norm.wav`, `dialogue_mode_used`, `true_peak_dbtp`, `effective_lufs`, `target_reached`, aviso `dialogue_lufs_target_not_reached`, `review_audio.html` e `audio_cleanup_unused` ao final. `voice_polish="broadcast"` alinha o showcase ao perfil `bernardes_ai`.
- `captions_health` → `captions_presets` → `captions_suggest_smart` → `captions_generate` (smart lê diálogo normalizado + manifestos broll/motion para anticolisão V2/V3/V4), `caption_mode="smart"`/`"full"`, `smart_max_moments=0`, `smart_hook_preset="opus_punch"`, `style_rotation=["editorial_gold","cyber_neon","cinema_pill","mono_terminal","opus_punch"]`, `size_rotation=["grande","media","pequena"]`, `preset="editorial_gold"`, `highlight_mode="active_word"`, `caption_size="media"`/`"grande"`, `caption_position="bottom"`/`"lower_third"`, `tail_linger_sec=0.22`, `min_last_word_sec=0.22`, `align_words="auto"` (`aligned_words.json`, `reused_cut_alignments`, `alignment_applied`), clamp acústico anti-travamento, `.ass` sidecar `*.kdenlive.ass` e `_dados/intermediarios/stages/<stem>_captions.kdenlive`. Em alta retenção use `smart_captions_per_min >= 4.0` (ou ranges narrativos), rotação dos 5 estilos + 3 tamanhos e interseção controlada com `lower_third` (`caption_collisions_avoided >= 1` com `\an8`).

## 4. Shorts, Golden, artefatos legados e publicação
- `shorts_health` → `shorts_suggest_hooks(max_hooks=5)` → atuais `short_derived_9x16` (`broll_with_face_pip`, múltiplos `bottom_media_paths`) e `short_standalone_9x16` (`standalone_vertical`, `full_face`); preservando os 3 legados `short_01` (`full_face`), `short_02` (`split_screen` com os 6 B-rolls distintos aprovados auto-carregados do `broll.json`/`vault_clips`, sem `short_bottom_media_excessive_loop`/`short_bottom_media_loop_capped`) e `short_03` (`screen_speaker_split`, `bottom_fit_mode="blur_bg"` quando aplicável), com legendas `grande`/`lower_third` (`opus_punch`), `SHORTS_UPLOAD.md`, `qa_contact_sheet.png` pós-legenda (quando `melt` disponível) e diagnóstico completo `tracking_method`/`warnings`/`segment_tracking` (`tracking_mode`, `reason`, `mean_luma`, `frames_decoded`, `suggested_speaker_x_hint` e `manual_hint` acionável quando cai em centro). Sem `speaker_x_hint` explícito, o Short herda `SceneMap.dominant_speaker_x` do job longo com `reason="scene_map_dominant_speaker_x"` antes de cair em centro fixo.
- Golden/comparativo: avalie os dois motores (`golden_file` estrito, com `max_residual_silence_ms=600` por padrão, ou `auto_baseline`, que ignora pausas naturais `<= 850 ms` e tokens de retakes descartados/abortados), gere `decup_comparison.json` + `decup_comparison.html` e registre no topo de `showcase_report.json`/dashboard `ok` (`ok = pipeline_ok and all_gates_passed`), `ok_with_golden_alert`, `pipeline_ok`, `all_gates_passed`, `composite_status` (`PASS`, `PASS_COM_ALERTA_GOLDEN`, `NEEDS_REVIEW`, `FAIL`), `golden_failure_reasons`, `golden_passed`, `retention_pacing` (`interval_sec`, `cadence_ok`, `camera_fx_styles`, `mograph_templates`, `broll_sources_used`, `caption_collisions_avoided`, `voice_polish`), `decup_origin` (`native`/`cache`/`pre_revised`, nunca em `warnings`), `manual_decisions` por motor (`origin`, contagens de drops/trims/confirmações/discard ranges, `review_patch_path` e `applied_discard_ranges`), `stage_aborted`/`review_checklist_path` em `NEEDS_REVIEW`, `planner_mode_used`, `errors`/`missing_effects`, `stages_summary`, `stages_skipped`, `stages_reused_from_previous_run`, `input_copies` e `shorts_tracking_summary` (com o `segment_tracking` completo por Short). `--allow-golden-alert` retorna exit code `0` em `PASS_COM_ALERTA_GOLDEN`, mantendo `ok_with_golden_alert=true`, `all_gates_passed=false` e banner de alerta no topo. O Golden expõe `thresholds_used` (motor e HTML), separando `residual_silences_gt_600ms` (contagem estrita de silêncios `> 600 ms`) de `residual_silences_above_gate` (acima do gate efetivo), além de `silence_gate_threshold_ms`, `silence_gate_passed` e `max_residual_silence_ms`; a validação separa `input_mp4_copies` de `unexpected_render_mp4s`.
- Pasta `showcase_out/kdenlive/` com todos os `.kdenlive` finais (+ sidecars `.kdenlive.ass`) em ordem numérica imediata: 4 atuais (`01_longo_vf_cut_completo_16x9`, `02_longo_vf_decup_completo_16x9`, `03_short_derivado_longo_9x16`, `04_short_standalone_9x16`) + 3 extras legados (`05_short_01_full_face_9x16`, `06_short_02_split_screen_9x16`, `07_short_03_screen_speaker_split_9x16`) + 3 formatos longos prontos (`08_longo_dark_100_broll_16x9` com `long_dark_full_broll`/`obsidian_amber`, `09_longo_narrator_overlay_broll_16x9` com `long_broll_narrator_overlay`/`royal_electric` e `10_longo_dinamico_pronto_16x9` com `long_dynamic_ready_16x9`/`editorial_gold`, blocos visuais dinâmicos de `4s–8s` não-uniformes com A-roll FX, B-roll vídeo/imagem, PiP seletivo e MoGraphs em V4 Motion; variações de perfil como `canal_principal`, `dark_channel` e `tech_demo` quando requisitadas), todos validados por `validate_final_project`.
- Entregáveis legados/QA: `dashboard.html` (topo e `_dados/relatorios/dashboard.html` com `ok`, `ok_with_golden_alert`, `pipeline_ok`, `all_gates_passed`, `composite_status`, `retention_pacing`, `golden_failure_reasons`, `thresholds_used`, `stages_summary`, `input_copies` e `shorts_tracking_summary` no topo), `YOUTUBE_UPLOAD.md`, `CREDITS.md`, `_dados/relatorios/final_validation_report.json` (`ok = pipeline_ok and all_gates_passed`, `pipeline_ok`, `all_gates_passed`, `composite_status`, `golden_failure_reasons`, `attributions_complete`, `editorial_checks.motion_alpha_ok == true`, e `v3_v4_graphic_overlaps == []` e `cross_stage_duplicate_sources == []` tanto no topo quanto em `editorial_checks`), `extract_thumbnail_candidates` via FFmpeg (`_dados/relatorios/thumbnails/thumbnails_sheet.png`) e `qa_contact_sheet.png` best-effort quando `melt` existir; sem `melt`, `qa_contact_sheet_skipped:melt_not_found` explícito sem quebrar `.kdenlive`, thumbnails, `YOUTUBE_UPLOAD.md` ou dashboard; `review_broll.html`/`review_audio.html`/`review_motion.html`, `motion_apply_result.json`, `aligned_words.json`, `scene_map.json` e `SHORTS_UPLOAD.md` por Short.
- Organização/validação final: mantenha sidecars `.kdenlive.ass` ao lado dos projetos, intermediários em `_dados/intermediarios/stages/` e relatórios em `_dados/relatorios/`; aplique `clean-cache`/`organize-output --dry-run`/`organize-output` com proteção, `cache-prune` e `melt-path` quando aplicável; resuma caminhos, créditos, estatísticas e status em `showcase_report.json`.

## Entrega e render opt-in
Mostre todos os `.kdenlive` de `showcase_out/kdenlive/`, `decup_comparison.html`, `showcase_report.json`, status composto/alertas, `manual_decisions`, `review_summary` e `review_checklist_path` quando houver `decup_needs_review`, créditos e QA; renderize via `melt` somente sob pedido explícito (`melt_executed: false` por padrão, zero `.mp4` automático; `motion_render` opt-in).
