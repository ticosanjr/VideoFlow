<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "news_rapido",
  "name": "News Rápido",
  "video_kind": "news",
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
    "quote_card",
    "kpi_counter"
  ],
  "mograph_cadence_sec": [
    18.0,
    45.0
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
    "drop_in",
    "drop_out",
    "punch_in",
    "drift_pan"
  ],
  "camera_fx_cadence_sec": [
    8.0,
    24.0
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

# News Rápido — `/news-rapido`

Vídeo de notícias ágil: cortes secos, câmera híbrida constante, identidade de notícia e legendas frequentes.

## Ativação
Digite `/news-rapido` ou peça *"monta o vídeo de notícias rápido a partir do vídeo na pasta raiz"*.

## Fluxo
1. **Decupagem (`vf-cut`)**: perfil `news_rapido`, `align_scope="all_kept"`, cache verificado e `vf-core scene-map` após o export.
2. **B-roll (`vf-broll`)**: modo `sparse`, 1–2 slots a cada 45 s nas viradas de tema, `source_mode="auto"`, queries visuais de 2–4 palavras.
3. **Motion (`vf-mograph`)**: `camera_fx` `hybrid` na V1 (`zoom_in`, `zoom_out`, `punch_in`, `drop_in`, `drop_out`, `drift_pan`) + cards de identidade (`lower_third`, `quote_card`, `kpi_counter`) em WebM VP9 Alpha.
4. **Áudio (`vf-audio`)**: voz `clean` normalizada, cama curta com ducking e SFX de transição nas viradas.
5. **Legendas (`vf-captions`)**: `smart` a 3–4/min, `allow_over_broll=True`, zero piscar, `caption_size="media"`, `caption_position="bottom"`.
6. **Validação (`vf-core`)**: `validate-project --summary`, `qa-sheet` e `dashboard`.

## Entrega
Mostre o `.kdenlive` final único e o relatório de validação; render opt-in só se pedirem.
