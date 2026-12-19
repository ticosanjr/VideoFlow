# Paula Full — `/paula-full`

Vídeo longo completo com presença, B-roll denso, câmera híbrida,
música/SFX sutis e legendas frequentes, em um único `.kdenlive`,
sem MP4 automático.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/paula-full` ou peça *"monta o vídeo completo no formato
Paula Full a partir do vídeo na pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: `channel_profile="paula_full"` uma
   única vez; `align_scope="all_kept"` no plano final,
   `cut_locate_phrase` para trims e `vf-core script` para o
   roteiro limpo. Após o export, rode
   `vf-core scene-map <job_state>` uma vez.
2. **B-roll (`vf-broll`)**: modo `dense` do perfil — 2–3 slots de
   4–8 s a cada 45 s, misto vídeo+imagem, `source_mode="auto"`,
   queries visuais de 2–4 palavras em inglês sem termos genéricos
   (confira o `_dados/revisao/broll_candidates.html`); posicione por frase com
   `anchor_phrase` quando ajudar.
3. **Motion (`vf-motion`)**: somente os 6 `camera_fx` na `V1` em
   `mode="hybrid"` (gatilhos semânticos + cadência nos trechos
   livres); zero cards HTML.
4. **Áudio (`vf-audio`)**: voz `clean` normalizada, cama ducked
   (`tight_adaptive`) e SFX sutis nas mudanças de tela.
5. **Legendas (`vf-captions`)**: `smart` a 4/min, com
   `allow_over_broll=True` do perfil e zero piscar;
   `caption_size="media"`, `caption_position="bottom"`.
6. **Validação (`vf-core`)**: `validate-project --summary`,
   `qa-sheet`, `extract-thumbnails` (antes do dashboard) e
   `dashboard`.

## Entrega

Mostre o `.kdenlive` final, `final_validation_report.json`,
`CREDITS.md` e as thumbnails; pergunte pelo render opt-in só no fim.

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
