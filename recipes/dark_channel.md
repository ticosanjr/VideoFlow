<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "dark_channel",
  "name": "DarkChannel",
  "video_kind": "dark_faceless",
  "aspect_preset": "landscape_16_9",
  "decup_profile": "balanced",
  "hide_v1": true,
  "broll_enabled": true,
  "broll_cadence_sec": [
    12.0,
    35.0
  ],
  "broll_duration_sec": [
    4.0,
    8.0
  ],
  "broll_coverage_target": [
    0.9,
    1.0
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

# DarkChannel — `/dark-channel`

Formato faceless: a filmagem principal nunca aparece (`hide_v1`) e B-roll cobre 100% da timeline. Aceita `.mp4` ou áudio puro (canvas preto no `vf-cut`), sem MP4 automático.

## Ativação
Digite `/dark-channel` ou peça *"monta o vídeo DarkChannel a partir do arquivo na pasta raiz"*.

## Fluxo
1. **Decupagem (`vf-cut`)**: perfil `dark_channel` (`hide_v1=True` no `JobState`), `align_scope="all_kept"`; reutilize cache verificado antes de rodar ASR. Faça `vf-core scene-map` após o export.
2. **B-roll (`vf-broll`)**: `broll_coverage_mode="full_cover"`, blocos contínuos de 4–8 s do início ao fim, `transition="cut"` entre blocos, sem gap preto, misto de vídeo+imagem e `source_mode="auto"`.
3. **Áudio (`vf-audio`)**: voz `broadcast` normalizada, música contínua com ducking e SFX sutis nas trocas de B-roll.
4. **Legendas (`vf-captions`)**: `smart` a ~3 por 45 s (`smart_captions_per_min=4.0`, janela 45 s), `editorial_gold`, `allow_over_broll=True`, `caption_size="media"`, `caption_position="bottom"`.
5. **Validação (`vf-core`)**: `validate-project --summary`, `qa-sheet` e `dashboard`; exija `dark_channel_black_gaps == 0` e cobertura `>= 99%`.

## Entrega
Mostre o `.kdenlive` final único; confirme que a filmagem principal não aparece; render via `melt` só no fim e sob pedido.
