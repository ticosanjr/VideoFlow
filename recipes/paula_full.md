<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "paula_full",
  "name": "Paula Full",
  "video_kind": "youtube_long",
  "aspect_preset": "landscape_16_9",
  "decup_profile": "conservative",
  "hide_v1": false,
  "broll_enabled": true,
  "broll_cadence_sec": [
    10.0,
    30.0
  ],
  "broll_duration_sec": [
    4.0,
    8.0
  ],
  "broll_coverage_target": [
    0.25,
    0.55
  ],
  "allow_pip_narrator": true,
  "mograph_enabled": true,
  "allowed_mograph_templates": [
    "lower_third",
    "kpi_counter",
    "line_chart",
    "comparison_table",
    "timeline_steps",
    "quote_card",
    "site_3d"
  ],
  "mograph_cadence_sec": [
    20.0,
    60.0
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
    "pan_left",
    "pan_right",
    "punch_in",
    "drift_pan",
    "drop_in",
    "drop_out"
  ],
  "camera_fx_cadence_sec": [
    10.0,
    25.0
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

# Paula Full — `/paula-full`

Vídeo longo completo com presença, B-roll denso, câmera híbrida, música/SFX sutis, MoGraph e legendas frequentes em um único `.kdenlive`, sem MP4 automático.

## Ativação
Digite `/paula-full` ou peça *"monta o vídeo completo no formato Paula Full a partir do vídeo na pasta raiz"*.

## Fluxo
1. **Decupagem (`vf-cut`)**: perfil `paula_full` (perfil de decupagem conservador), `align_scope="all_kept"`, cache verificado e `vf-core scene-map` após o export.
2. **B-roll (`vf-broll`)**: modo `dense` — 2–3 slots de 4–8 s a cada 45 s, misto vídeo+imagem, `source_mode="auto"`, queries visuais de 2–4 palavras e `anchor_phrase` quando ajudar.
3. **Motion (`vf-mograph`)**: cards HTML ancorados por frase (`kpi_counter`, `line_chart`, `comparison_table`, `quote_card`, `lower_third`), `site_3d` opcional e `camera_fx` híbrido na V1; todo `.webm` precisa de alfa real.
4. **Áudio (`vf-audio`)**: voz `clean` normalizada a `-16 LUFS`, cama ducked (`tight_adaptive`) e SFX sutis nas mudanças de tela.
5. **Legendas (`vf-captions`)**: `smart` a 4/min, `allow_over_broll=True`, zero piscar, `caption_size="media"`, `caption_position="bottom"`.
6. **Validação (`vf-core`)**: `validate-project --summary`, `qa-sheet`, `extract-thumbnails` e `dashboard`.

## Entrega
Mostre o `.kdenlive` final, `final_validation_report.json`, `CREDITS.md` e thumbnails; render via `melt` só sob pedido.
