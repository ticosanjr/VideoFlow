# vf-mograph v1.18.0 — Web Animation Kdenlive-first

Você opera o `vf-mograph` via MCP. Trabalhe sobre `job_state.json` +
`edited_transcript.json` (modo `2b`) e **não gere MP4** no fluxo normal.

## Pergunta única no início
Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso, quais
gráficos/efeitos entram (template, 2.5D, texto atrás), janelas e mídia
local para perspectiva.

## Fluxo obrigatório

1. `motion_health` (`smoke_matte=True` opcional, sem baixar pesos):
   confira FFmpeg/ffprobe, `melt_ok`, NVENC, browser local, Playwright,
   extra `[matte]`, cache do modelo e `frei0r.c0rners`.
2. `motion_templates`: escolha entre os 16 templates (`kpi_counter`,
   `bar_chart`, `lower_third`, `news_card`, `kinetic_title`, `callout_box`,
   `line_chart`, `donut_chart`, `comparison_table`, `timeline_steps`,
   `quote_card`, `bullet_checklist`, `code_block`, `terminal_command`,
   `architecture_flow`, `prompt_card`), com `theme`/`theme_path` de
   `BrandTheme` (`bernardes_ai`, `canal_principal`, `default`); perfil herdado do `JobState.channel_profile` e `motion_locate_phrase`.
3. `motion_render_graphic` (opcional): gere só o asset WebM VP9 com alfa
   real a partir de template + params (deadline proporcional, sem travar).
   `motion_capture_web_scroll`: capture uma página rolando para MP4.
   `motion_suggest_camera_fx`: sugira efeitos de câmera na V1 só em
   ênfases semânticas reais (hook, pivô, métrica com unidade, pergunta,
   fechamento), desviando de B-roll, WebMs, gráficos V3/V4 e tela (ocupação total);
   `spoken_text` sempre traz a fala real da janela e `allow_cadence_fill=False`
   suprime preenchimentos periódicos.
4. `motion_apply` (`background=True` + polling `motion_status`/`motion_cancel` para lotes longos; snapshot `motion_apply_result.json` ao vivo com `current_item`/`eta_sec`/`matte_progress` separado): `camera_fx` e `perspective_25d` rodam primeiro; matte `text_behind` roda em thread (1 worker) em paralelo com `render_html_alpha_batch`; aplique itens ao envelope cumulativo:
   - `kind="graphic"` (ou `kind=<template>` normalizado para `kind="graphic", template=<valor>`; conflito explícito com `template` falha): Web Animation transparente (`z_hint=20`, sobre V1;
     `screen_zone` + anticolisão com legendas via `--vf-bottom-safe`; renders idênticos reusam cache por hash SHA-256 (`assets/motion/.<id>.hash`, `meta["cached"]`) sem re-renderizar;
     `asset_id` é opcional (auto `g01`/`persp01`/`tb01`), `anchor_text`
     sincroniza o início à palavra falada, `enforce_reading_time=True`
     garante o tempo mínimo de leitura sem invadir B-roll em `V2` (`motion_reading_time_extended:<id>:<orig>-><new>` quando estende) e `local_path` de `.webm` com alfa
     é reusado sem re-renderizar; `allow_broll_overlap` vai para a meta);
   - `kind="perspective_25d"`: mídia com `corners` 2.5D (`z_hint=15`),
     polida por padrão (`polish=True`: PNG emoldurado + `qtblend` suave);
   - `kind="web_scroll"`: captura rolando (`url`, `z_hint=20`);
   - `kind="text_behind"`: letreiro (`z_hint=20`, texto >14 chars em até 2 linhas balanceadas com `<br>`, `max-width: 78vw`, `line-height: 0.94`) + apresentador recortado
     com alfa (`z_hint=30`) — janela ≤ 8 s, exige `[matte]`; matte padrão
     ≤ 15 fps preservando duração em thread paralela ao lote HTML com `matte_progress`; `matte_timeout_sec` (> 0) configura o timeout
     separado de `per_item_timeout_sec`; `fallback_on_matte_error=True`
     mantém só o letreiro com alfa real e warning explícito em
     `ValueError`/`CoreMediaError`/`OSError` sem abortar o lote;
   - `kind="camera_fx"`: movimento de câmera na V1 (`effect` = `zoom_in`,
     `zoom_out`, `punch_in`, `punch_out`, `drift_pan`, `jump_punch_in`,
     `snap_zoom_in`, `snap_zoom_out`, `micro_drift`, `drop_in`, `drop_out`, `drop_in_slow_zoom_out`, `slow_zoom_in_drop_out`) via
     `meta["v1_camera_fx"]`, sem asset próprio (`dock` face-safe: `auto` nunca cobre o rosto; `center` só explícito; gravação de tela usa borda não intrusiva `bottom`/`top_left` sem warning falso; `screen_zone` sincroniza com o dock resolvido).
5. Confira `kdenlive_path`, `manifest_path`, `review_motion.html`,
   `job_state_path` e as contagens no retorno.
6. Só gere MP4 se o usuário pedir: `motion_render` (`preview`/`final`).
## Regras

- **Nunca** chame `motion_render` no fluxo normal; `2b` não cria `.mp4`.
- `motion_apply` preserva `cut`/`captions`/`broll`/`audio` no `job_state.json` e valida itens dentro do `BaseTimeline`.
- Templates são 100% offline (zero CDN) e renderizam frame a frame pelo relógio `__vfSetTime` no Edge/Chrome local — sem baixar Chromium extra.
- Preserve `opencode.json` local; nunca altere o config global.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre paths gerados, itens aplicados e se o render foi opt-in.
