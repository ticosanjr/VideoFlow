<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "tech_demo",
  "name": "Tech Demo",
  "video_kind": "tech_demo",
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
    "code_block",
    "terminal_command",
    "architecture_flow",
    "prompt_card"
  ],
  "mograph_cadence_sec": [
    15.0,
    40.0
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
    "punch_in",
    "drift_pan"
  ],
  "camera_fx_cadence_sec": [
    12.0,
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

# Tech Demo — `/tech-demo`

Vídeo técnico com gráficos de código/terminal e câmera semântica: denso em informação visual, sem tapar gravações de tela.

## Ativação
Digite `/tech-demo` ou peça *"monta a demo técnica a partir do vídeo na pasta raiz"*.

## Fluxo
1. **Decupagem (`vf-cut`)**: perfil `tech_demo`, `align_scope="all_kept"`, cache verificado e `vf-core scene-map` após o export.
2. **B-roll (`vf-broll`)**: modo `sparse` com `avoid_screen_recording=True` (nunca cobre a tela do demo) e queries visuais específicas.
3. **Motion (`vf-mograph`)**: 4–6 gráficos técnicos (`code_block`, `terminal_command`, `architecture_flow`, `prompt_card`) ancorados por frase, `site_3d` opcional quando houver screenshot local, e `camera_fx` semântico na V1.
4. **Áudio (`vf-audio`)**: voz `broadcast`, cama ducked e SFX sutis nos gráficos.
5. **Legendas (`vf-captions`)**: `smart` a 2–3/min, zero piscar, `caption_size="media"`, `caption_position="bottom"`.
6. **Validação (`vf-core`)**: `validate-project --summary`, `qa-sheet`, `extract-thumbnails` e `dashboard`.

## Entrega
Mostre o `.kdenlive` final, as thumbnails e o relatório de validação; render só se o usuário pedir.
