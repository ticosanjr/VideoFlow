# Tech Demo — `/tech-demo`

Vídeo técnico com gráficos de código/terminal e câmera semântica:
denso em informação visual, sem tapar gravações de tela.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/tech-demo` ou peça *"monta a demo técnica a partir do
vídeo na pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: `channel_profile="tech_demo"`,
   `align_scope="all_kept"`; `vf-core script` para o roteiro e
   `cut_locate_phrase` para cortes exatos. Depois do export,
   `vf-core scene-map <job_state>` uma vez.
2. **B-roll (`vf-broll`)**: modo `sparse` com
   `avoid_screen_recording=True` (nunca cobre a tela do demo),
   `source_mode="auto"` e queries visuais específicas.
3. **Motion (`vf-motion`)**: 4–6 gráficos técnicos
   (`code_block`, `terminal_command`, `architecture_flow`,
   `prompt_card`) ancorados por frase (`anchor_text` via
   `motion_locate_phrase`) + `camera_fx` semântico na V1; `motion_apply(..., background=True)` + polling `motion_status`.
4. **Áudio (`vf-audio`)**: voz `broadcast`, cama ducked e SFX
   sutis nos gráficos.
5. **Legendas (`vf-captions`)**: `smart` a 2–3/min, zero piscar,
   `caption_size="media"`, `caption_position="bottom"`.
6. **Validação (`vf-core`)**: `validate-project --summary`,
   `qa-sheet`, `extract-thumbnails` e `dashboard`.

## Entrega

Mostre o `.kdenlive` final, as thumbnails e o relatório de
validação; render só se o usuário pedir.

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
