# DarkChannel — `/dark-channel`

Formato faceless: a filmagem principal nunca aparece (`hide_v1`) e
B-roll cobre 100% da timeline. Aceita `.mp4` **ou áudio puro**
(`.wav`, `.mp3`, `.m4a`, `.flac`, `.ogg`) na pasta raiz — áudio puro
vira canvas preto no `vf-cut`, sem gerar MP4.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/dark-channel` ou peça *"monta o vídeo DarkChannel a
partir do arquivo na pasta raiz"*.

## Fluxo

1. **Decupagem (`vf-cut`)**: `channel_profile="dark_channel"`
   (`hide_v1=True` gravado no `JobState`), `align_scope="all_kept"`;
   `cut_locate_phrase` para trims e `vf-core script` para leitura.
2. **B-roll (`vf-broll`)**: modo `full_cover` — blocos contínuos de
   4–8 s de `0.0` até o fim (gap 0, `transition="cut"` entre
   blocos, sem flash preto), misto vídeo+imagem trocando a cada
   bloco, `source_mode="auto"`, queries visuais de 2–4 palavras;
   confira o `_dados/revisao/broll_candidates.html` e exija
   `dark_channel_black_gaps == 0` e
   `dark_channel_coverage_pct >= 99.0` na validação.
3. **Áudio (`vf-audio`)**: voz `broadcast` normalizada, música
   ducked contínua e SFX sutis nas trocas de B-roll.
4. **Legendas (`vf-captions`)**: `smart` a 3 por 45 s
   (`smart_captions_per_min=4.0`, janela 45 s), `editorial_gold`,
   `allow_over_broll=True` e zero piscar; `caption_size="media"`,
   `caption_position="bottom"`.
5. **Validação (`vf-core`)**: `validate-project --summary`,
   `qa-sheet` e `dashboard` (a V1 fica vazia de propósito: fundo
   preto sob o B-roll, com a A1 decupada intacta).

## Entrega

Mostre o `.kdenlive` final único e confirme que nenhuma filmagem
principal aparece; pergunte pelo render opt-in só no fim.

## Organização final

Rode `vf-core organize-output <pasta-do-projeto>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `qa_contact_sheet.png` (confirme
zero frames pretos e B-roll 100% preenchido) antes do relatório.
 Validação bloqueante: `vf-core validate-project --summary` retorna `ok=false` se `dark_channel_black_gaps > 0` ou a cobertura ficar abaixo de 99% — corrija os gaps antes de entregar. No modo `smart`, `smart_captions_per_min=4.0` do perfil persegue o alvo de ~3 momentos por 45 s (densidade real, não teto).

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
