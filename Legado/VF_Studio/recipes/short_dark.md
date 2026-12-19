# Short Dark — `/short-dark`

Short faceless: nenhuma filmagem principal em tela — B-roll
vertical cobre 100% do Short sobre a narração decupada.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/short-dark` ou peça *"corta um short dark faceless do
vídeo ou do job DarkChannel"*.

## Fluxo

1. **Ganchos**: `shorts_suggest_hooks(max_hooks=5)` sobre o job
   (aceita job DarkChannel com `hide_v1=True`).
2. **B-roll (`vf-broll`)**: selecione mídias de 3–5 s para
   cobrir 100% do Short (queries visuais de 2–4 palavras;
   confira o `_dados/revisao/broll_candidates.html`).
3. **Short (`vf-shorts`)**:
   `shorts_create(layout="faceless_broll",
   bottom_media_paths=[...])` — V1 sem clips, V2 1080×1920 em
   `cover` trocando a cada 3–5 s, A1 preservada.
   Em `screen_speaker_split`, a V1 faz close-up no rosto do apresentador
   via `qtblend` puro e a V2 usa tela em zoom 1080×960 pré-cortada longe
   da facecam, sem vazamento.
4. **Áudio (`vf-audio`)**: música ducked contínua + SFX nas
   trocas de B-roll.
5. **Legendas (`vf-captions`)**: `mode="full"` em `lower_third`,
   zero piscar, reuso CTC propagado pelo Short;
   `caption_size="grande"`, `caption_position="lower_third"`, com
   vários B-rolls distintos (sem loop excessivo).

6. **QA pós-legenda**: rode `vf-core qa-sheet
   <pasta-do-short>/short_XX.kdenlive --output-dir
   <pasta-do-short> --job-state <job_state_path>` (grid multi-frame
   9:16 com legendas e enquadramento em
   `_dados/relatorios/qa_contact_sheet.png`) e inspecione
   visualmente antes do relatório.

## Entrega

Mostre o `short_XX.kdenlive` (V1 vazia de propósito), a contact
sheet e o `SHORTS_UPLOAD.md`.

## Organização final

Rode `vf-core organize-output <pasta-do-projeto>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png` (confirme B-roll 100% preenchido e zero frames pretos).

`audio_apply`, `broll_apply`, `motion_apply` e `captions_generate` herdam automaticamente o `short_XX.kdenlive` do `JobState` do Short (sem exigir `project_name`).

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
