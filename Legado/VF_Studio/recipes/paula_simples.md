# Paula Simples — `/paula-simples`

Vídeo longo limpo, só voz e presença: decupagem enxuta, câmera com
movimento híbrido e legendas smart contidas, em um único
`.kdenlive`, sem MP4 automático.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/paula-simples` ou peça *"monta o vídeo no formato Paula
Simples a partir do vídeo na pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: `channel_profile="paula_simples"` no
   `cut_analyze`/`cut_export`, `aggressiveness="tight"` e
   `align_scope="all_kept"` no `cut_plan` final; use
   `cut_locate_phrase` para trims cirúrgicos e
   `vf-core script <job_state>` para ler o roteiro limpo sem
   despejar o transcript inteiro no contexto.
2. **Áudio (`vf-audio`)**: só voz tratada — `audio_apply` com
   `normalize_dialogue=True` (`-16 LUFS`, polimento `clean`);
   o perfil desliga música e SFX (`music_enabled=False`,
   `sfx_enabled=False`), então não busque cama nem efeitos.
3. **Motion (`vf-motion`)**: somente `camera_fx` na `V1` em modo
   `hybrid` com os 6 estilos do perfil (`zoom_in`, `zoom_out`,
   `drop_in`, `drop_out`, `drop_in_slow_zoom_out`,
   `slow_zoom_in_drop_out`) via `motion_suggest_camera_fx` +
   `motion_apply`; zero cards HTML (`motion_graphics_enabled=False`).
4. **Legendas (`vf-captions`)**: `caption_mode="smart"` com a
   densidade do perfil (2,5/min), `preset="opus_punch"`, zero
   piscar (transições contínuas sem fade) e sem legenda sobre
   B-roll (`captions_allow_over_broll=False`); `caption_size="media"`
   e `caption_position="bottom"` (default do perfil).
5. **Validação (`vf-core`)**: `validate-project --summary`
   (confira `ok`, `attributions_complete` e `editorial_checks`),
   `qa-sheet`, `dashboard` e `clean-cache`.

## Entrega

Mostre o `.kdenlive` final único, os caminhos de
`final_validation_report.json`/`CREDITS.md` e só então pergunte se
quer o render opt-in via `motion_render`.

## Organização final

Rode `vf-core organize-output <pasta-do-projeto>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `qa_contact_sheet.png` (confirme
enquadramento, B-roll, gráficos e legibilidade das legendas) antes do relatório.

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
