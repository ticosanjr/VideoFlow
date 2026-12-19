<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "youtube",
  "name": "YouTube",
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
    "kpi_counter",
    "line_chart",
    "comparison_table",
    "timeline_steps",
    "quote_card",
    "code_block",
    "terminal_command",
    "architecture_flow",
    "prompt_card",
    "site_3d"
  ],
  "mograph_cadence_sec": [
    20.0,
    55.0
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

# YouTube — `/youtube`

Vídeo longo completo em um único `.kdenlive` cumulativo, sem MP4 automático: decupagem + B-roll denso + MoGraph + áudio nivelado/ducked + legendas smart, com validação e QA visual.

## Ativação
Digite `/youtube` ou peça *"monta o vídeo longo completo do vídeo na pasta raiz"*.

## Fluxo
1. **Decupagem (`vf-cut`/`vf-decup`)**: perfil conservador, cache verificado, gates/`verify_audio=True`, `align_scope="all_kept"` e `text_corrections` para grafias residuais; rode `vf-core scene-map` após o export.
2. **B-roll (`vf-broll`)**: modo denso — ≥1 vídeo e ≥1 imagem a cada 45 s, `anchor_word` até 0,5 s antes da fala, `source_mode="auto"`, fades dentro de cada item e revisão em `_dados/revisao/review_broll.html`.
3. **MoGraph (`vf-mograph`)**: ≥3 animações HTML distintas (`kpi_counter`, `line_chart`, `comparison_table`, `quote_card`), `site_3d` offline opcional, `camera_fx` na V1, `perspective_25d` e `text_behind` se `[matte]` disponível; WebMs exigem alfa VP9 real.
4. **Áudio (`vf-audio`)**: normalize diálogo a `-16 LUFS`, música instrumental com ducking e SFX básicos (`whoosh`, `pop`, `click`, `hit`) alinhados aos eventos visuais.
5. **Legendas (`vf-captions`)**: `smart` com estilos rotativos e `caption_size="media"`, `caption_position="bottom"`, `align_words="auto"`, `.ass` nativo sem colisões.
6. **Validação (`vf-core`)**: `validate-project --summary` (`ok`, `attributions_complete`, `motion_alpha_ok`, sem overlaps), `qa-sheet`, `youtube-pack`, `extract-thumbnails`, `dashboard` e `clean-cache`.

## Entrega
Mostre o `.kdenlive` final, intermediários, revisões, relatório/CREDITS, licenças e thumbnails; render opt-in via `melt` só ao final.
