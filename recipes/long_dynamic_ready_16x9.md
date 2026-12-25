<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "long_dynamic_ready_16x9",
  "name": "Longo Dinâmico Pronto 16:9",
  "video_kind": "youtube_long",
  "aspect_preset": "landscape_16_9",
  "decup_profile": "balanced",
  "hide_v1": false,
  "pip_mode": "auto",
  "caption_preset": "editorial_gold",
  "broll_enabled": true,
  "broll_cadence_sec": [
    4.0,
    8.0
  ],
  "broll_duration_sec": [
    4.0,
    8.0
  ],
  "broll_coverage_target": [
    0.4,
    0.75
  ],
  "allow_pip_narrator": true,
  "mograph_enabled": true,
  "allowed_mograph_templates": [
    "lower_third",
    "stat_card",
    "headline_card",
    "chart_card"
  ],
  "mograph_cadence_sec": [
    18.0,
    42.0
  ],
  "mograph_duration_sec": [
    4.0,
    6.5
  ],
  "allow_site_3d": false,
  "camera_fx_enabled": true,
  "allowed_camera_fx": [
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "punch_in",
    "snap_zoom_in",
    "drift_pan",
    "micro_drift",
    "drop_in_slow_zoom_out"
  ],
  "camera_fx_cadence_sec": [
    4.0,
    8.0
  ],
  "sfx_enabled": true,
  "sfx_cooldown_uses": 3,
  "sfx_min_gap_sec": 10.0,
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

# Longo Dinâmico Pronto 16:9 — `/long-dynamic-ready-16x9`

Formato longo `16:9` **Longo Dinâmico Pronto**: a timeline inteira é particionada
em blocos contínuos não-uniformes de `4.0s` a `8.0s`, alternando modalidades
base (`a_roll_fx`, `broll_video`, `broll_image`) por PRNG determinístico sem
ciclo fixo. Cada bloco garante mudança visual efetiva, com efeitos de câmera no
A-roll, B-roll de vídeo/imagem com transições e Ken Burns variados, PiP do
narrador em subconjunto (~25%–40%) com dwell mínimo de 4 s, MoGraphs em V4
espaçados entre 18 s e 42 s e durações de 4.0–6.5 s variando templates sem
repetição consecutiva.

## Fluxo
1. **Decupagem (`vf-cut`)**: base revisada reaproveitada, `balanced`, `16:9`.
2. **Planejamento visual**: `plan_dynamic_visual_blocks` gera blocos `4–8 s`
   com desvio padrão `>= 0.85 s`, sem repetição periódica rígida.
3. **B-roll (`vf-broll`)**: V2 recebe os blocos `broll_video`/`broll_image`
   com `kind` correto, Ken Burns, transições não-uniformes e PiP seletivo.
4. **A-roll (`vf-mograph`)**: V1 recebe `camera_fx` sincronizado aos blocos
   `a_roll_fx`, sem repetir efeito consecutivamente; V4 Motion recebe os
   MoGraphs em safe-area de legenda.
5. **Áudio e legendas**: A1 Voz normalizada, A2 SFX pontuais (gap `>= 10 s`),
   A3 Música com ducking e legendas `.ass` em 100% do diálogo.
6. **Validação**: cadência `4–8 s`, camadas presentes, não-uniformidade e
   integridade MLT/Kdenlive validadas fail-closed.
