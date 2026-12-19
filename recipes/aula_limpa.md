<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "aula_limpa",
  "name": "Aula Limpa",
  "video_kind": "tutorial",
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
  "mograph_enabled": true,
  "allowed_mograph_templates": [
    "lower_third",
    "bullet_checklist"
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
  "camera_fx_enabled": true,
  "allowed_camera_fx": [
    "zoom_in",
    "zoom_out",
    "punch_in"
  ],
  "camera_fx_cadence_sec": [
    20.0,
    60.0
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

# Aula Limpa — `/aula-limpa`

Aula direta sobre a filmagem: cortes suaves, voz broadcast, legendas esparsas e capítulos prontos para publicar.

## Ativação
Digite `/aula-limpa` ou peça *"monta a aula limpa a partir do vídeo na pasta raiz"*.

## Fluxo
1. **Decupagem (`vf-cut`)**: perfil `aula_limpa`, `align_scope="all_kept"`; antes de decupar, reutilize cache verificado (`vf-core cache-status <video>` / `vf-core clone-base-job`). Gere o roteiro limpo com `vf-core script`.
2. **Áudio (`vf-audio`)**: somente voz `broadcast` normalizada a `-16 LUFS`; música e SFX ficam desligados.
3. **Motion (`vf-mograph`)**: `camera_fx` semântico na V1 apenas em ênfases reais + `lower_third`/`bullet_checklist` nos tópicos, ancorados por frase.
4. **Legendas (`vf-captions`)**: `smart` a 1–2/min, `caption_size="media"`, `caption_position="bottom"`, zero piscar e dentro da safe area.
5. **Validação (`vf-core`)**: `validate-project --summary`, `qa-sheet`, `youtube-pack` (capítulos no `YOUTUBE_UPLOAD.md`) e `dashboard`.

## Entrega
Mostre o `.kdenlive` final e o `YOUTUBE_UPLOAD.md` com capítulos; render via `melt` só sob pedido explícito.
