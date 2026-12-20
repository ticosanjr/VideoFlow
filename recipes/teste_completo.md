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
    12.0,
    35.0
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
    "site_3d"
  ],
  "mograph_cadence_sec": [
    15.0,
    45.0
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
    "drift_pan",
    "drop_in",
    "drop_out"
  ],
  "camera_fx_cadence_sec": [
    10.0,
    30.0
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

# Teste completo dual — `/teste-completo`

Receita canônica para exercitar todos os módulos sobre um vídeo, gerando **duas edições completas** (uma com `vf-cut` e outra com `vf-decup`, ambas no mesmo contrato) com planejamento via `vf-planner`, Golden Set e zero `.mp4` automático.

## Ativação
Digite `/teste-completo`, peça *"faça um teste completo usando o vídeo na pasta raiz"* ou rode `videoflow.bat test-showcase --synthetic`.
Flags oficiais do showcase: `--auto-approve-clean`, `--decup-cache-dir`, `--keep-out`, `--cut-job-state` e `--decup-job-state` (revisão manual prévia sem rodar decupagem de novo).

## Fluxo dual obrigatório
1. **Descoberta e fixtures**: localize o vídeo real na raiz (ou use a mídia sintética determinística de `tools/generate_showcase_fixtures.py`); fixtures B-roll nativas em `1920x1080` (3 vídeos 30/60 fps, 3 fotos, 4 SFX e 2 músicas), auto-aprovadas no Vault do showcase; gere `golden_reference.json` e `showcase_edit_plan_seed.json`, seed do Vault e saída `showcase_out/`.
2. **Decupagem dual**: rode `vf-cut` e `vf-decup` em pastas independentes (`showcase_out/vf_cut` e `showcase_out/vf_decup`) com cache verificado (`VF_STUDIO_VIDEO_CACHE_DIR`/`--decup-cache-dir`), `verify_audio=True` e `align_scope="all_kept"`.
3. **Planejamento editorial em 6 atos**: `vf-planner` gera `edit_plan.json` validado fail-closed contra `RecipeSpec` + `VaultEnumCatalog`; sem `VF_LLM_BASE_URL`/`VF_LLM_MODEL` use o plano determinístico em 6 atos proporcionais à duração editada (5%..92% da timeline, nunca empilhado nos 5 primeiros segundos).
4. **Mídia e efeitos por motor**: em cada motor rode `plan -> broll -> mograph -> audio -> captions -> finalize`, aplicando B-roll vídeo/foto do Vault com Ken Burns, PiP do narrador, Camera FX na V1 (cada janela limitada a `min(10.0, max(2.5, D * 0.04))` e sempre `<= 15 s`), MoGraph WebM VP9 Alpha (`lower_third`, `site_3d` e cards), SFX do Vault peak-synced, duas camas musicais com ducking `tight_adaptive` e legendas `.ass` nativas em modo `smart`/safe area com `style_rotation` e `size_rotation` variando estilo e tamanho por trecho.
5. **Roteiro dos 6 atos (D > 15 s)**:
   - Ato 1 (Abertura/Hook): `lower_third` alpha, `zoom_in` curto, legenda `opus_punch`/`grande` e SFX de entrada.
   - Ato 2 (Apresentador limpo, sem B-roll): `drop_in`, `drop_out`, `pan_left` e `pan_right` espaçados; legenda `editorial_gold`/`media`.
   - Ato 3 (B-roll vídeo + fotos Ken Burns, sem MoGraph): vídeo 1 com `zoom_in`, pausa do apresentador, fotos 1 e 2 com `pan_right` e `diagonal_kb`; legenda `cinema_pill`/`pequena`.
   - Ato 4 (B-roll + PiP narrador): vídeo 2 e foto 3 com `pip_narrator` em `top_right`/`bottom_right` e `zoom_out` fora dos slots; legenda `cyber_neon`.
   - Ato 5 (MoGraph Cards + Site 3D): `stat_card`, `headline_card`/`chart_card` e `site_3d` WebM VP9 Alpha espaçados sem colidir com B-roll, com SFX sincronizados por `event_asset_id`; legenda `mono_terminal`.
   - Ato 6 (Respiro editorial + Fechamento): trecho sem legenda e sem B-roll seguido de fechamento com B-roll e música ducked respirando nas pausas.
   - Para `D <= 15 s` (fixture sintético curto), os mesmos elementos são fatiados proporcionalmente sem sobreposição por trilha.
6. **Golden Set e comparativo**: avalie os dois motores contra `golden_reference.json` e gere `showcase_out/decup_comparison.json` + `decup_comparison.html` com links relativos diretos para os dois `.kdenlive` finais; sem Golden manual com vídeo real, use `golden_mode="auto_baseline"`.
7. **Shorts**: gere `showcase_out/shorts/short_derived_9x16.kdenlive` (derivado do longo) e `short_standalone_9x16.kdenlive` (vertical standalone), ambos com sidecar `.ass`.
8. **Publicação centralizada e validação fail-closed**: copie os 4 `.kdenlive` (+ `.ass`) com `copy_kdenlive_with_sidecar` para `showcase_out/kdenlive/`; valide os projetos via `vf-core validate-project`, audite todos os efeitos (`missing_effects: []`) e grave `showcase_out/showcase_report.json` com `ok: true`, `melt_executed: false`, `engines_validated: ["vf_cut", "vf_decup"]` e `planner_mode_used`.

## Saídas obrigatórias
- `showcase_out/kdenlive/01_longo_vf_cut_completo_16x9.kdenlive` (+ `.ass`)
- `showcase_out/kdenlive/02_longo_vf_decup_completo_16x9.kdenlive` (+ `.ass`)
- `showcase_out/kdenlive/03_short_derivado_longo_9x16.kdenlive` (+ `.ass`)
- `showcase_out/kdenlive/04_short_standalone_9x16.kdenlive` (+ `.ass`)
- `showcase_out/vf_cut/<stem>_vf_cut_final.kdenlive` e `showcase_out/vf_decup/<stem>_vf_decup_final.kdenlive`
- `showcase_out/decup_comparison.json` e `showcase_out/decup_comparison.html`
- `showcase_out/shorts/short_derived_9x16.kdenlive` e `short_standalone_9x16.kdenlive`
- `showcase_out/showcase_report.json` e `showcase_out/dashboard.html`

## Entrega
Mostre `decup_comparison.html`, os quatro projetos em `showcase_out/kdenlive/` e o `showcase_report.json`; render via `melt` só ao final e sob pedido explícito (`melt_executed: false` por padrão).
