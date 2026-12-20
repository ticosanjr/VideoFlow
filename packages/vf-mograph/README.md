# vf-mograph v1.18.0

Gráficos Web Animation com alfa real, perspectiva 2.5D e Texto Atrás do
Apresentador, compilados cumulativamente no `.kdenlive` em modo
Kdenlive-first (`2b`, sem MP4 intermediário).

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_videoflow.bat`), que instala `vf-core`, `vf-cut`, `vf-captions`,
`vf-broll`, `vf-audio`, `vf-shorts` e `vf-mograph`, valida os pacotes e
registra os MCPs.

1. No Windows, execute `instalar_videoflow.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_videoflow.bat "C:\Edicao\MeuProjeto"
   ```

O render de templates usa o Edge/Chrome já instalado via Playwright (sem
baixar Chromium). O recorte de apresentador é opcional:
`uv sync --extra matte` instala `rembg`/`onnxruntime`.

## CLI

```bash
vf-mograph health
vf-mograph templates
vf-mograph render-graphic --output-dir ./motion --template kpi_counter \
  --params '{"value_to": 42, "label": "receita"}' --name kpi_01
vf-mograph apply --output-dir ./motion \
  --job-state ./work/job_state.json --items ./items.json \
  --matte-timeout 240
vf-mograph render ./motion/projeto_motion.kdenlive ./motion/preview.mp4 --mode preview
```

`apply` **não** gera MP4. `render` é sempre opt-in e usa `melt`.

## MCP (5 tools)

- `motion_health` — FFmpeg, melt, NVENC, browser, Playwright e matte.
- `motion_templates` — os 16 templates com parâmetros e exemplos.
- `motion_render_graphic` — gera um WebM VP9 transparente isolado.
- `motion_apply` — gráficos V3, 2.5D e texto atrás (V3+V4) no envelope,
  com cache de WebMs por hash de conteúdo (re-render só quando
  template/params/duração/tema mudam), zero sobreposição entre
  gráficos (`V4` só para o presenter matte real) e alfa VP9a real
  verificado em todo WebM (`yuva420p` fail-closed);
  `asset_id` opcional (auto `g01`/`persp01`/`tb01`), `anchor_text`
  sincroniza à palavra falada, `enforce_reading_time` garante leitura
  mínima e `local_path` de WebM com alfa pré-renderizado é reusado sem
  re-renderizar; `matte_timeout_sec` (> 0) controla o timeout do matte
  separado de `per_item_timeout_sec`, o matte padrão roda até 15 fps
  preservando a duração e snapshots ao vivo (`motion_apply_result.json`)
  atualizam `current_item`/`eta_sec` desde o início de cada item.
- `motion_suggest_camera_fx` — sugere `camera_fx` na V1 (9 efeitos:
  `zoom_in`, `zoom_out`, `punch_in`, `punch_out`, `drift_pan`,
  `jump_punch_in`, `snap_zoom_in`, `snap_zoom_out`, `micro_drift`) somente
  em ênfases semânticas reais da fala (hook, pivô de contraste, métrica
  com unidade, pergunta direta, fechamento/CTA), desviando de B-roll e
  WebMs; toda sugestão carrega `spoken_text` real e `allow_cadence_fill=False`
  desliga os fills periódicos; aplicado via `kind="camera_fx"` no `motion_apply`.
- `motion_render` — render opt-in via `melt`.

## Efeitos

- Gráficos (16 templates: os 6 clássicos + `line_chart`, `donut_chart`,
  `comparison_table`, `timeline_steps`, `quote_card`,
  `bullet_checklist`, `code_block`, `terminal_command`,
  `architecture_flow`, `prompt_card`): WebM VP9 `yuva420p` com alfa real, renderizado
  frame a frame pelo relógio determinístico `__vfSetTime`, com tema de
  marca (`theme`/`theme_path` de `BrandTheme`) e sessão de browser
  reutilizada em applies com vários gráficos.
- 2.5D: presets `tilt_left`/`tilt_right` via `frei0r.c0rners`.
- Texto Atrás do Apresentador: letreiro atrás do apresentador recortado
  (janela ≤ 8 s) com máscara suavizada; matte padrão até 15 fps (duração
  preservada no WebM) e orçamento automático de timeout proporcional;
  `matte_timeout_sec` configurável; com `fallback_on_matte_error=True`,
  falhas de extração do matte (`ValueError`/`CoreMediaError`/`OSError`)
  preservam o letreiro com alfa real e não abortam o lote.
- Dock face-safe: `dock="auto"` nunca cobre o rosto; em gravação de tela
  usa bordas não intrusivas (`bottom`/`top_left`) sem warning falso.

## Correções v1.18.0

- `MotionPlacement(kind="<template>")` (ex.: `lower_third`) normaliza para
  `kind="graphic", template="<template>"`; conflito explícito com `template`
  continua falhando em `ValidationError`.
- Letreiro `text_behind` (e `kinetic_title`) quebra textos com mais de 14
  caracteres em até 2 linhas balanceadas (`<br>` no espaço mais próximo do
  centro, `max-width: 78vw`, `line-height: 0.94`).
- `motion_apply` executa `camera_fx` e `perspective_25d` primeiro, dispara o
  matte dos `text_behind` em `ThreadPoolExecutor(max_workers=1)` em paralelo
  ao lote `render_html_alpha_batch` e grava `matte_progress` separado no
  `motion_apply_result.json` sem congelar `items_completed`/`eta_sec`.
- `enforce_reading_time` não invade o início de um B-roll em `V2`
  (`broll_start - start >= 2.0`): limita `new_end = round(broll_start - 0.1, 3)`
  e registra `motion_reading_time_extended:<asset_id>:<orig>-><new>`.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
