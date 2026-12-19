<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "short_demo",
  "name": "Short Demo",
  "video_kind": "short_vertical",
  "aspect_preset": "portrait_9_16",
  "decup_profile": "aggressive",
  "hide_v1": false,
  "broll_enabled": true,
  "broll_cadence_sec": [
    6.0,
    18.0
  ],
  "broll_duration_sec": [
    1.5,
    4.0
  ],
  "broll_coverage_target": [
    0.15,
    0.5
  ],
  "allow_pip_narrator": true,
  "mograph_enabled": true,
  "allowed_mograph_templates": [
    "code_block",
    "terminal_command",
    "prompt_card"
  ],
  "mograph_cadence_sec": [
    6.0,
    18.0
  ],
  "mograph_duration_sec": [
    1.8,
    3.5
  ],
  "allow_site_3d": false,
  "camera_fx_enabled": true,
  "allowed_camera_fx": [
    "zoom_in",
    "zoom_out",
    "punch_in"
  ],
  "camera_fx_cadence_sec": [
    6.0,
    16.0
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

# Short Demo — `/short-demo`

Short técnico `9:16` com apresentador em cima, tela embaixo, cards de código/prompt e legendas na faixa segura.

## Ativação
Digite `/short-demo` ou peça *"corta um short de demo técnica do vídeo na pasta raiz"*.

## Fluxo
1. **Ganchos**: `shorts_suggest_hooks(max_hooks=5)` e escolha um trecho com tela/código.
2. **Short (`vf-shorts`)**: `shorts_create(layout="screen_speaker_split", generate_qa_sheet=True)` — V1 em close-up no rosto do apresentador via `qtblend` puro; V2 com tela em zoom pré-cortada longe da facecam.
3. **Motion (`vf-mograph`)**: 1–2 cards técnicos (`code_block`, `terminal_command`, `prompt_card`) ancorados por frase, em WebM VP9 Alpha.
4. **Áudio (`vf-audio`)**: voz `broadcast` + música baixa com ducking.
5. **Legendas (`vf-captions`)**: `mode="full"`, `caption_size="grande"`, `caption_position="lower_third"`, zero piscar, reuso CTC do Short.
6. **QA**: `vf-core qa-sheet` do Short e inspeção visual da contact sheet 9:16.

## Entrega
Mostre o `short_XX.kdenlive`, a contact sheet e o `SHORTS_UPLOAD.md`; render só sob pedido.
