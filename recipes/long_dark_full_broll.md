<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "long_dark_full_broll",
  "name": "Longo Dark 100% B-Roll",
  "video_kind": "dark_faceless",
  "aspect_preset": "landscape_16_9",
  "decup_profile": "balanced",
  "hide_v1": true,
  "pip_mode": "none",
  "caption_preset": "obsidian_amber",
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
  "allow_pip_narrator": false,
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

# Longo Dark 100% B-Roll — `/long-dark-full-broll`

Formato longo `16:9` **Dark 100% B-Roll**: narrador nunca aparece em tela (`hide_v1=true`, `pip_mode="none"`, V4 PiP ausente), V1 Principal fica oculto (`kdenlive:hide=1`) e a V2 B-Roll cobre 100% da timeline sem buracos.

## Fluxo
1. **Decupagem (`vf-cut`)**: perfil `balanced`, `align_scope="all_kept"`; reaproveite `JobState` revisado quando existir.
2. **B-roll (`vf-broll`)**: `broll_coverage_target=(1.0, 1.0)`, `full_cover=true`, blocos contínuos de 3.5–5.5 s de `0.0 s` ao fim, `transition="cut"`, sem `<blank>` internos, alternando ativos sem repetição consecutiva, Ken Burns em 100% dos clipes e cover-crop `1920x1080` sem barras pretas.
3. **Motion (`vf-mograph`)**: V3 Motion com cards leves (`lower_third`, `stat_card`, `headline_card`, `chart_card`) sobrepostos ao B-roll (`allow_broll_overlap=true`).
4. **Áudio (`vf-audio`)**: `A1 Voz` normalizada, `A2 SFX` e `A3 Música` contínua com ducking dinâmico.
5. **Legendas (`vf-captions`)**: preset `obsidian_amber` (`smart`, `allow_over_broll=true`, `bottom`).
6. **Validação (`vf-core`)**: `validate_final_project` exige 0 barras pretas, `dark_channel_black_gaps == 0`, cobertura `>= 99%` e V1 oculto.
