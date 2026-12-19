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

## Fluxo dual obrigatório
1. **Descoberta e fixtures**: localize o vídeo real na raiz (ou use a mídia sintética determinística de `tools/generate_showcase_fixtures.py`); gere `golden_reference.json` e `showcase_edit_plan_seed.json`, seed do Vault e saída `showcase_out/`.
2. **Decupagem dual**: rode `vf-cut` e `vf-decup` em pastas independentes (`showcase_out/vf_cut` e `showcase_out/vf_decup`) com cache verificado, `verify_audio=True` e `align_scope="all_kept"`.
3. **Planejamento editorial**: `vf-planner` gera `edit_plan.json` validado fail-closed contra `RecipeSpec` + `VaultEnumCatalog`; sem `VF_LLM_BASE_URL`/`VF_LLM_MODEL` use o plano determinístico via `--edit-plan` (validado pelo mesmo `validate_edit_plan`).
4. **Mídia e efeitos por motor**: em cada motor rode `plan -> broll -> mograph -> audio -> captions -> finalize`, aplicando B-roll vídeo/imagem com Ken Burns, PiP do narrador, Camera FX na V1, MoGraph WebM VP9 Alpha (`lower_third`, `site_3d` e cards), SFX do Vault peak-synced, música com ducking e legendas `.ass` nativas em modo `smart`/safe area.
5. **Golden Set e comparativo**: avalie os dois motores contra `golden_reference.json` e gere `showcase_out/decup_comparison.json` + `decup_comparison.html` com links relativos diretos para os dois `.kdenlive` finais. Sem Golden manual com vídeo real, use `golden_mode="auto_baseline"`.
6. **Shorts**: gere `showcase_out/shorts/short_derived_9x16.kdenlive` (derivado do longo) e `short_standalone_9x16.kdenlive` (vertical standalone).
7. **Validação fail-closed**: valide os dois `.kdenlive` via `vf-core validate-project`, audite todos os efeitos (`missing_effects: []`) e grave `showcase_out/showcase_report.json` com `ok: true`, `melt_executed: false`, `engines_validated: ["vf_cut", "vf_decup"]` e `planner_mode_used`.

## Saídas obrigatórias
- `showcase_out/vf_cut/<stem>_vf_cut_final.kdenlive`
- `showcase_out/vf_decup/<stem>_vf_decup_final.kdenlive`
- `showcase_out/decup_comparison.json` e `showcase_out/decup_comparison.html`
- `showcase_out/shorts/short_derived_9x16.kdenlive` e `short_standalone_9x16.kdenlive`
- `showcase_out/showcase_report.json` e `showcase_out/dashboard.html`

## Entrega
Mostre `decup_comparison.html`, os dois `.kdenlive` finais, os Shorts e o `showcase_report.json`; render via `melt` só ao final e sob pedido explícito (`melt_executed: false` por padrão).
