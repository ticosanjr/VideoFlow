# Short Viral — `/short-viral`

Short 9:16 de apresentador em tela cheia, com câmera ativa,
B-rolls rápidos e legendas cheias sem piscar.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/short-viral` ou peça *"corta um short viral do vídeo na
pasta raiz"*.

## Fluxo

1. **Ganchos**: `shorts_suggest_hooks(max_hooks=5)` e escolha o
   melhor gancho completo (sem terminar em conector suspenso).
2. **Short (`vf-shorts`)**: `shorts_create(layout="full_face")`;
   o tracking reutiliza o `scene_map.json` quando o job o trouxer.
   Em `screen_speaker_split`, a V1 faz close-up no rosto do apresentador
   via `qtblend` puro e a V2 usa tela em zoom 1080×960 pré-cortada longe
   da facecam, sem vazamento.
3. **B-roll (`vf-broll`)**: 2–3 inserções rápidas de 2–3 s
   posicionadas por `anchor_phrase`, como cutaway tela cheia de 2–3 s
   (antes do Motion, para o envelope filtrar `camera_fx` sob B-roll).
4. **Motion (`vf-motion`)**: `camera_fx` a cada 6–8 s nos
   trechos de ênfase do Short (confirme as frases com
   `motion_locate_phrase`).
5. **Áudio (`vf-audio`)**: música ducked + SFX sutis nas trocas.
6. **Legendas (`vf-captions`)**: `mode="full"`, preset
   `opus_punch`, zero piscar, reaproveitando o CTC embutido;
   `caption_size="grande"`, `caption_position="lower_third"`.
7. **QA pós-legenda**: rode `vf-core qa-sheet
   <pasta-do-short>/short_XX.kdenlive --output-dir
   <pasta-do-short> --job-state <job_state_path>` (grid multi-frame
   9:16 com legendas e enquadramento em
   `_dados/relatorios/qa_contact_sheet.png`) e inspecione
   visualmente antes do relatório.

## Entrega

Mostre o `short_XX.kdenlive`, o `qa_contact_sheet.png` e o
`SHORTS_UPLOAD.md`; render opt-in via `shorts_render` só se pedirem.

## Organização final

Rode `vf-core organize-output <pasta-do-projeto>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png` (apresentador
centralizado nos Shorts) antes do relatório.

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
