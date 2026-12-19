# Short Split B-roll — `/short-split-broll`

Short dividido: apresentador em cima e B-roll rotativo embaixo,
trocando a cada 4–6 segundos durante todo o Short.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/short-split-broll` ou peça *"corta um short split com
B-rolls do vídeo na pasta raiz"*.

## Fluxo

1. **Ganchos**: `shorts_suggest_hooks(max_hooks=5)`.
2. **B-roll (`vf-broll`)**: selecione 4–8 mídias verticais (ou
   cortáveis em `cover`) coerentes com o tema e confira o
   `_dados/revisao/broll_candidates.html`; queries visuais de 2–4 palavras.
3. **Short (`vf-shorts`)**:
   `shorts_create(layout="split_screen")` **sem** `bottom_media_paths`
   carrega automaticamente os B-rolls aprovados do `broll.json` do
   `job_state` pai (sem montar caminhos manuais; `bottom_media_paths`
   explícito continua respeitado) — a metade inferior roda as mídias
   em sequência a cada 4–6 s cobrindo o Short inteiro.
   Em `screen_speaker_split`, a V1 faz close-up no rosto do apresentador
   via `qtblend` puro e a V2 usa tela em zoom 1080×960 pré-cortada longe
   da facecam, sem vazamento.
4. **Áudio (`vf-audio`)**: música ducked + SFX sutis nas trocas
   de B-roll.
5. **Legendas (`vf-captions`)**: `mode="full"` respeitando a
   divisória (split), zero piscar; `caption_size="grande"`,
   `caption_position="lower_third"`, com vários B-rolls distintos
   em `bottom_media_paths` (sem loop excessivo).

6. **QA pós-legenda**: rode `vf-core qa-sheet
   <pasta-do-short>/short_XX.kdenlive --output-dir
   <pasta-do-short> --job-state <job_state_path>` (grid multi-frame
   9:16 com legendas e enquadramento em
   `_dados/relatorios/qa_contact_sheet.png`) e inspecione
   visualmente antes do relatório.

## Entrega

Mostre o `short_XX.kdenlive`, a contact sheet e o
`SHORTS_UPLOAD.md`; pergunte pelo render opt-in no fim.

## Organização final

Antes de organizar, rode `vf-core organize-output <pasta-de-saida> --dry-run`
para conferir `would_move`/`kept_root`/`protected_skipped`; **nunca** rode
`organize-output` na pasta raiz do workspace. Depois rode
`vf-core organize-output <pasta-de-saida>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png` (confirme apresentador centralizado sem duplo-crop).

`audio_apply`, `broll_apply`, `motion_apply` e `captions_generate` herdam automaticamente o `short_XX.kdenlive` do `JobState` do Short (sem exigir `project_name`). A rotação de `bottom_media_paths` é proporcional automática (janela de 4–6 s; cada mídia é preparada uma vez e reutilizada nos loops; mídia não exibida gera o warning `short_bottom_media_unused`).

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
