<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "decupar",
  "name": "Decupar",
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
  "mograph_enabled": false,
  "allowed_mograph_templates": [],
  "mograph_cadence_sec": [
    20.0,
    60.0
  ],
  "mograph_duration_sec": [
    2.5,
    6.0
  ],
  "allow_site_3d": false,
  "camera_fx_enabled": false,
  "allowed_camera_fx": [],
  "camera_fx_cadence_sec": [
    10.0,
    30.0
  ],
  "sfx_enabled": false,
  "sfx_cooldown_uses": 3,
  "sfx_min_gap_sec": 3.0,
  "sfx_allowed_tags": [],
  "music_enabled": false,
  "music_duck_gain_db": -28.0,
  "music_base_gain_db": -18.0,
  "music_allowed_tags": [],
  "captions_mode": "off",
  "editorial_instructions_md": ""
}
-->

# Decupar — `/decupar`

Receita enxuta de decupagem (`vf-cut`/`vf-decup`) em modo `2b` Kdenlive-first, sem MP4 automático.

## Ativação
Digite `/decupar` ou peça *"decupa o vídeo na pasta raiz"*.

## Fluxo
1. Localize o vídeo na pasta raiz (se houver mais de um, pergunte qual) e crie `decupar_out/`.
2. Verifique o cache compartilhado (`vf-core cache-status <video>` / `vf-cut reuse-or-status`) antes de rodar ASR; no máximo 2 passadas de Whisper.
3. Pagine o transcript até `read_progress.complete == true`; rode `cut_plan` com gates e `verify_audio=True` até `verify_passed == true`, usando `align_scope="all_kept"` no plano final e `auto_apply_safe_actions=True` com rollback.
4. Exporte `targets=["kdenlive"]` para `decupar_out/`; aplique `text_corrections` apenas em grafias residuais pontuais e rode `vf-core scene-map <job_state>` uma vez.
5. Confira `job_state_path`, base timeline, transcript editado e `0` arquivos `.mp4`.

## Entrega
Mostre o `job_state_path` e os artefatos gerados; pergunte somente ao final se o usuário quer render opt-in. As etapas seguintes continuam a partir deste job.
