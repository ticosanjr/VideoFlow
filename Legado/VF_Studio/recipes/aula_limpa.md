# Aula Limpa — `/aula-limpa`

Aula direta sobre a filmagem: cortes suaves, voz broadcast,
legendas esparsas e capítulos prontos para publicar.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/aula-limpa` ou peça *"monta a aula limpa a partir do
vídeo na pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: `channel_profile="aula_limpa"`,
   `aggressiveness="relaxed"`, `align_scope="all_kept"`;
   `vf-core script` para o roteiro limpo.
2. **Áudio (`vf-audio`)**: somente voz `broadcast` normalizada a
   `-16 LUFS` — o perfil desliga música e SFX
   (`music_enabled=False`, `sfx_enabled=False`); não busque cama
   nem efeitos.
3. **Motion (`vf-motion`)**: `camera_fx` semântico na V1 (`motion_apply(..., background=True)` + polling `motion_status`; só
   ênfases reais) + `lower_third`/`bullet_checklist` nos tópicos,
   ancorados por frase.
4. **Legendas (`vf-captions`)**: `smart` a 1–2/min, zero piscar,
   `caption_size="media"`, `caption_position="bottom"`.
5. **Validação (`vf-core`)**: `validate-project --summary`,
   `qa-sheet`, `youtube-pack` (capítulos no `YOUTUBE_UPLOAD.md`)
   e `dashboard`.

## Entrega

Mostre o `.kdenlive` final e o `YOUTUBE_UPLOAD.md` com capítulos;
render só sob pedido explícito.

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
