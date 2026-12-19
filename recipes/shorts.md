<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "shorts",
  "name": "Shorts",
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

# Shorts — `/shorts`

Três Shorts `9:16` distintos a partir do vídeo longo, sem MP4 automático.

## Ativação
Digite `/shorts` ou peça *"corta 3 shorts do vídeo na pasta raiz"*.

## Fluxo
1. **Base**: se necessário rode `/decupar` para obter `job_state_path`, `BaseTimeline` e `EditedTranscript`; use `align_scope="all_kept"` no longo e `vf-core scene-map` para reutilizar tracking.
2. **Ganchos**: `shorts_health` → `shorts_suggest_hooks(max_hooks=5)`; escolha 3 ganchos distintos e sem sobreposição (se o vídeo for curto, gere quantos couberem e avise).
3. **Projetos (`vf-shorts`)**: crie com `generate_qa_sheet=True`:
   - `short_01`: `layout="full_face"`;
   - `short_02`: `layout="split_screen"` sem `bottom_media_paths` (carrega B-rolls do `broll.json`), `bottom_fit_mode="cover"`;
   - `short_03`: `layout="screen_speaker_split"` (V1 close-up via `qtblend`; V2 tela pré-cortada longe da facecam).
4. **Legendas (`vf-captions`)**: em cada Short, `caption_mode="full"`, `preset="opus_punch"`, `align_words="auto"`, `caption_size="grande"`, `caption_position="lower_third"`, atualizando in-place.
5. **QA**: rode `vf-core qa-sheet` dos três Shorts e inspecione visualmente cada `qa_contact_sheet.png` (6+ quadros).

## Entrega
Mostre os três `.kdenlive`, seus `SHORTS_UPLOAD.md` e contact sheets; pergunte pelo render opt-in via `shorts_render` só no fim.
