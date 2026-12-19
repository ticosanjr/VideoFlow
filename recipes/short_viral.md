<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "short_viral",
  "name": "Short Viral",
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
    "zoom_out",
    "punch_in",
    "drop_in",
    "drop_out"
  ],
  "camera_fx_cadence_sec": [
    6.0,
    8.0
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

# Short Viral — `/short-viral`

Short `9:16` de apresentador em tela cheia, com câmera ativa, B-rolls rápidos e legendas cheias sem piscar.

## Ativação
Digite `/short-viral` ou peça *"corta um short viral do vídeo na pasta raiz"*.

## Fluxo
1. **Ganchos**: `shorts_suggest_hooks(max_hooks=5)`; escolha gancho completo, sem terminar em conector suspenso.
2. **Short (`vf-shorts`)**: `shorts_create(layout="full_face", generate_qa_sheet=True)`; o tracking reutiliza `scene_map.json` quando presente.
3. **B-roll (`vf-broll`)**: 2–3 cutaways rápidos de 2–3 s posicionados por `anchor_phrase`, antes do Motion.
4. **Motion (`vf-mograph`)**: `camera_fx` (`zoom_in`, `zoom_out`, `punch_in`, `drop_in`, `drop_out`) a cada 6–8 s nos trechos de ênfase.
5. **Áudio (`vf-audio`)**: música ducked + SFX sutis nas trocas.
6. **Legendas (`vf-captions`)**: `mode="full"`, `preset="opus_punch"`, `caption_size="grande"`, `caption_position="lower_third"`, zero piscar.
7. **QA**: `vf-core qa-sheet` e inspeção visual da contact sheet 9:16.

## Entrega
Mostre o `short_XX.kdenlive`, a contact sheet e o `SHORTS_UPLOAD.md`; render opt-in só se pedirem.
