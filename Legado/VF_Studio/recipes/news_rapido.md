# News Rápido — `/news-rapido`

Vídeo de notícias ágil: cortes secos, câmera híbrida constante,
identidade de notícia e legendas frequentes.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/news-rapido` ou peça *"monta o vídeo de notícias rápido
a partir do vídeo na pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: `channel_profile="news_rapido"`,
   `align_scope="all_kept"`; `vf-core script` para o roteiro e
   `cut_locate_phrase` para cortes exatos. Depois do export,
   `vf-core scene-map <job_state>` uma vez.
2. **B-roll (`vf-broll`)**: modo `sparse`, 1–2 slots a cada 45 s
   nas viradas de tema, `source_mode="auto"`, queries visuais de
   2–4 palavras (confira o `_dados/revisao/broll_candidates.html`).
3. **Motion (`vf-motion`)**: os 6 `camera_fx` em modo `hybrid` (`motion_apply(..., background=True)` + polling `motion_status`)
   (`zoom_in`, `zoom_out`, `drop_in`, `drop_out`,
   `drop_in_slow_zoom_out`, `slow_zoom_in_drop_out`) + cards de
   identidade (`lower_third`, `quote_card`, `kpi_counter`).
4. **Áudio (`vf-audio`)**: voz normalizada, cama curta ducked e
   SFX de transição nas viradas.
5. **Legendas (`vf-captions`)**: `smart` a 3–4/min,
   `allow_over_broll=True`, zero piscar; `caption_size="media"`,
   `caption_position="bottom"`.
6. **Validação (`vf-core`)**: `validate-project --summary`,
   `qa-sheet` e `dashboard`.

## Entrega

Mostre o `.kdenlive` final único e o relatório de validação;
render opt-in só se pedirem.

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
