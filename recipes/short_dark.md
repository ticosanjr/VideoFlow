<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "short_dark",
  "name": "Short Dark",
  "video_kind": "dark_faceless",
  "aspect_preset": "portrait_9_16",
  "decup_profile": "aggressive",
  "hide_v1": true,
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
    0.9,
    1.0
  ],
  "allow_pip_narrator": false,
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
  "camera_fx_enabled": false,
  "allowed_camera_fx": [],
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

# Short Dark — `/short-dark`

Short faceless `9:16`: nenhuma filmagem principal em tela; B-roll vertical cobre 100% do Short sobre a narração decupada.

## Ativação
Digite `/short-dark` ou peça *"corta um short dark faceless do vídeo ou do job DarkChannel"*.

## Fluxo
1. **Ganchos**: `shorts_suggest_hooks(max_hooks=5)` sobre o job; escolha gancho completo, sem conector suspenso.
2. **B-roll (`vf-broll`)**: selecione 4–8 mídias verticais/cover de 3–5 s para cobrir 100% do Short; queries visuais de 2–4 palavras.
3. **Short (`vf-shorts`)**: `shorts_create(layout="faceless_broll", bottom_media_paths=[...], generate_qa_sheet=True)` — V1 sem clips, V2 `1080x1920` em `cover`, A1 preservada.
4. **Áudio (`vf-audio`)**: música ducked contínua e SFX nas trocas de B-roll.
5. **Legendas (`vf-captions`)**: `mode="full"`, `caption_size="grande"`, `caption_position="lower_third"`, zero piscar e reuso do alinhamento CTC.
6. **QA**: `vf-core qa-sheet` do Short e inspeção visual do `qa_contact_sheet.png` (zero frames pretos).

## Entrega
Mostre o `short_XX.kdenlive`, a contact sheet e o `SHORTS_UPLOAD.md`; render só sob pedido.
