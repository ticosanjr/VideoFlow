<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "short_split_broll",
  "name": "Short Split B-roll",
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
  "mograph_enabled": false,
  "allowed_mograph_templates": [],
  "mograph_cadence_sec": [
    8.0,
    24.0
  ],
  "mograph_duration_sec": [
    1.8,
    3.5
  ],
  "allow_site_3d": false,
  "camera_fx_enabled": true,
  "allowed_camera_fx": [
    "zoom_in",
    "zoom_out"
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

# Short Split B-roll — `/short-split-broll`

Short dividido `9:16`: apresentador em cima e B-roll rotativo embaixo, trocando a cada 4–6 segundos durante todo o Short.

## Ativação
Digite `/short-split-broll` ou peça *"corta um short split com B-rolls do vídeo na pasta raiz"*.

## Fluxo
1. **Ganchos**: `shorts_suggest_hooks(max_hooks=5)`.
2. **B-roll (`vf-broll`)**: selecione 4–8 mídias verticais (ou cortáveis em `cover`) coerentes com o tema, com queries visuais de 2–4 palavras.
3. **Short (`vf-shorts`)**: `shorts_create(layout="split_screen", generate_qa_sheet=True)` sem `bottom_media_paths`; o worker carrega automaticamente os B-rolls aprovados do `broll.json` do job pai, cobrindo o Short inteiro.
4. **Áudio (`vf-audio`)**: música ducked + SFX sutis nas trocas de B-roll.
5. **Legendas (`vf-captions`)**: `mode="full"` respeitando a divisória, `caption_size="grande"`, `caption_position="lower_third"`, zero piscar.
6. **QA**: `vf-core qa-sheet` do Short e inspeção visual da contact sheet 9:16.

## Entrega
Mostre o `short_XX.kdenlive`, a contact sheet e o `SHORTS_UPLOAD.md`; pergunte pelo render opt-in no fim.
