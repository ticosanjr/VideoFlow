<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "paula_simples",
  "name": "Paula Simples",
  "video_kind": "youtube_long",
  "aspect_preset": "landscape_16_9",
  "decup_profile": "balanced",
  "hide_v1": false,
  "broll_enabled": false,
  "broll_cadence_sec": [
    12.0,
    35.0
  ],
  "broll_duration_sec": [
    2.5,
    8.0
  ],
  "broll_coverage_target": [
    0.0,
    0.0
  ],
  "allow_pip_narrator": false,
  "mograph_enabled": false,
  "allowed_mograph_templates": [],
  "mograph_cadence_sec": [
    20.0,
    60.0
  ],
  "mograph_duration_sec": [
    2.5,
    6.0
  ],
  "allow_site_3d": false,
  "camera_fx_enabled": true,
  "allowed_camera_fx": [
    "zoom_in",
    "zoom_out",
    "punch_in"
  ],
  "camera_fx_cadence_sec": [
    12.0,
    30.0
  ],
  "sfx_enabled": false,
  "sfx_cooldown_uses": 3,
  "sfx_min_gap_sec": 3.0,
  "sfx_allowed_tags": [],
  "music_enabled": false,
  "music_duck_gain_db": -28.0,
  "music_base_gain_db": -18.0,
  "music_allowed_tags": [],
  "captions_mode": "smart",
  "editorial_instructions_md": ""
}
-->

# Paula Simples — `/paula-simples`

Vídeo longo limpo, só voz e presença: decupagem enxuta, câmera com movimento híbrido e legendas smart contidas, sem MP4 automático.

## Ativação
Digite `/paula-simples` ou peça *"monta o vídeo no formato Paula Simples a partir do vídeo na pasta raiz"*.

## Fluxo
1. **Decupagem (`vf-cut`)**: perfil `paula_simples`, `align_scope="all_kept"`; reutilize cache verificado e gere o roteiro limpo com `vf-core script`.
2. **Áudio (`vf-audio`)**: apenas voz tratada — `normalize_dialogue=True`, alvo `-16 LUFS`, polimento `clean`; música e SFX desligados.
3. **Motion (`vf-mograph`)**: somente `camera_fx` na V1 em movimento híbrido (`zoom_in`, `zoom_out`, `punch_in`), sem cards HTML.
4. **Legendas (`vf-captions`)**: `smart` a 2,5/min, `preset="opus_punch"`, sem legenda sobre B-roll, zero piscar, `caption_size="media"`, `caption_position="bottom"`.
5. **Validação (`vf-core`)**: `validate-project --summary`, `qa-sheet`, `dashboard` e `clean-cache`.

## Entrega
Mostre o `.kdenlive` final, `final_validation_report.json` e `CREDITS.md`; pergunte pelo render opt-in só no fim.
