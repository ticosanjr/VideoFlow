<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "long_broll_narrator_overlay",
  "name": "Longo Narrador Overlay + 100% B-Roll",
  "video_kind": "youtube_long",
  "aspect_preset": "landscape_16_9",
  "decup_profile": "balanced",
  "hide_v1": false,
  "pip_mode": "always",
  "caption_preset": "royal_electric",
  "broll_enabled": true,
  "broll_cadence_sec": [
    4.0,
    8.0
  ],
  "broll_duration_sec": [
    2.5,
    5.5
  ],
  "broll_coverage_target": [
    1.0,
    1.0
  ],
  "allow_pip_narrator": true,
  "mograph_enabled": true,
  "allowed_mograph_templates": [
    "lower_third",
    "stat_card",
    "headline_card",
    "chart_card"
  ],
  "mograph_cadence_sec": [
    20.0,
    60.0
  ],
  "mograph_duration_sec": [
    2.5,
    6.0
  ],
  "allow_site_3d": false,
  "camera_fx_enabled": false,
  "allowed_camera_fx": [],
  "camera_fx_cadence_sec": [
    20.0,
    60.0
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

# Longo Narrador Overlay + 100% B-Roll — `/long-broll-narrator-overlay`

Formato longo `16:9` com **narrador sempre visível em overlay** (`pip_mode="always"`) sobre **100% de B-roll contínuo**: V2 cobre a timeline sem lacunas e V4 PiP acompanha o narrador do frame 0 ao último frame.

## Fluxo
1. **Decupagem (`vf-cut`)**: perfil `balanced`, `align_scope="all_kept"`; reaproveite `JobState` revisado quando existir.
2. **B-roll (`vf-broll`)**: `full_cover=true`, blocos contínuos de 3.5–5.5 s de `0.0 s` ao fim, `transition="cut"`, sem `<blank>` internos, ativos distintos sem repetição consecutiva, Ken Burns e cover-crop `1920x1080` sem barras pretas.
3. **PiP (`V4 PiP`)**: `pip_mode="always"`, narrador em `V4 PiP` de ponta a ponta sem buracos entre cortes, `avfilter.crop` com face centralizada via `vf_core.face_framing`, borda `avfilter.drawbox` limpa e alternância entre `top_right`/`top_left` por capítulo, longe das legendas na base.
4. **Motion (`vf-mograph`)**: V3 Motion com cards (`lower_third`, `stat_card`, `headline_card`, `chart_card`) e `allow_broll_overlap=true`.
5. **Áudio (`vf-audio`)**: `A1 Voz`, `A2 SFX` e `A3 Música` com ducking dinâmico.
6. **Legendas (`vf-captions`)**: preset `royal_electric` (`smart`, `allow_over_broll=true`, `bottom`).
7. **Validação (`vf-core`)**: `validate_final_project` exige 0 barras pretas, V2/V4 com cobertura `>= 99%` e 0 `<blank>` internos.
