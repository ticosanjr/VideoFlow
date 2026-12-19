# Shorts — `/shorts`

Três Shorts 9:16 distintos a partir do vídeo longo, sem MP4 automático.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

## Ativação

Digite `/shorts` ou peça *"corta 3 shorts do vídeo na pasta raiz"*.

## Fluxo

1. Se ainda não houver job do vídeo longo, rode `/decupar` (receita
   `vf-cut`) para obter `job_state_path`, `BaseTimeline` e
   `EditedTranscript`. No plano final do vídeo longo, use
   `align_scope="all_kept"` para o `aligned_words.json` propagado
   aos Shorts cobrir todos os clipes mantidos. Com
   `scene_map.json` no job (de `vf-core scene-map`), o tracking
   reutiliza as medições de rosto/tela sem re-rodar OpenCV.
2. `shorts_health` → `shorts_suggest_hooks(max_hooks=5)` e escolha
   **3 ganchos distintos** (se o vídeo for curto demais para 3 janelas sem
   sobreposição, avise explicitamente e gere quantas couberem). Com
   `scene_map.json` no job, os hooks expõem `has_face_ratio`,
   `pip_corner_ratio` e `screen_recording_ratio`: evite hooks com
   `pip_corner_risk_avoid_full_face_or_split` (PiP de canto) —
   prefira apresentador centralizado (`full_face`) ou trecho de
   tela (`screen_speaker_split`).
3. Crie os três projetos com `shorts_create` usando
   `generate_qa_sheet=True` (cada Short gera seu
   `qa_contact_sheet.png` vertical 9:16):
   - `short_01/short_01.kdenlive` com `layout="full_face"`;
   - `short_02/short_02.kdenlive` com `layout="split_screen"` **sem**
     `bottom_media_paths`: o `shorts_create(layout="split_screen")`
     carrega automaticamente os B-rolls aprovados do `broll.json` do
     `job_state` pai (sem montar caminhos manuais; `bottom_media_path`/
     `bottom_media_paths` explícitos continuam respeitados), usando um ou
     vários B-rolls da etapa de vídeo longo (`.mp4` ou `.mkv`;
     `bottom_fit_mode="cover"`, metade inferior 100% preenchida);
   - `short_03/short_03.kdenlive` com `layout="screen_speaker_split"`
     (V1 em close-up fechado no rosto do apresentador via `qtblend`
     puro, sem `avfilter.crop`; V2 com a tela em zoom em clipes `.mkv`
     1080×960 pré-cortados longe da facecam — zero vazamento do
     apresentador; com `bottom_media_path` explícito,
     `bottom_fit_mode="blur_bg"` compõe fundo desfocado quando a mídia
     inferior não for 16:9). Com `scene_map`, só segmentos de tela
     (`screen_frac >= 0.35`) são espelhados e os segmentos de
     apresentador full viram `full_face` em tela cheia na V1 (sem
     duplicar a apresentadora em cima e embaixo); sem `bottom_media_path`
     e sem `scene_map`, a V2 prepara um `.mkv` de tela por segmento.
   Os layouts `full_face` e `split_screen` usam `compute_safe_face_crop`:
   100% da caixa facial (`bw`/`bh`) dentro do crop, sem corte na borda;
   no `screen_speaker_split`, o close-up `qtblend` da V1 centraliza a
   caixa facial.
   Confira `tracking_method`/`speaker_cx_median`/`warnings` de cada um
   (`face_tracking_fallback_centered` quando centrado; `speaker_x_hint`
   força `manual_hint`) e o diagnóstico `segment_tracking`
   (`reason`, `mean_luma`, `frames_decoded`, `suggested_speaker_x_hint`).
4. Para cada Short, rode `captions_generate(..., caption_mode="full",
   preset="opus_punch", align_words="auto", caption_size="grande",
   caption_position="lower_third"` e, opcionalmente,
   `theme="bernardes_ai"` ou `channel_profile="bernardes_ai"`) sobre o
   `job_state_path`
   daquele Short (reusa o alinhamento CTC propagado pelo
   `vf-shorts` — confira `reused_cut_alignments >= 1`), atualizando
   cada `short_0X.kdenlive` **no lugar** (in-place) com legendas 9:16.

5. **QA pós-legenda**: rode `vf-core qa-sheet
   <pasta-do-short>/short_XX.kdenlive --output-dir
   <pasta-do-short> --job-state <job_state_path>` (grid multi-frame
   9:16 com legendas e enquadramento em
   `_dados/relatorios/qa_contact_sheet.png`) e inspecione
   visualmente antes do relatório, conferindo 6+ quadros cobrindo
   início, meio e fim do Short (não só os primeiros segundos).

## Entrega

Mostre os 3 caminhos `.kdenlive` (`short_01`, `short_02`, `short_03`),
seus `SHORTS_UPLOAD.md` (título/descrição/hashtags prontos)
e os `qa_contact_sheet.png` de cada um (**inspecione visualmente**
cada contact sheet antes do relatório),
layout e janela de cada um, e só então pergunte se quer render opt-in via
`shorts_render`. Nenhum `.mp4` é gerado automaticamente.

## Organização final

Antes de organizar, rode `vf-core organize-output <pasta-de-saida> --dry-run`
para conferir `would_move`/`kept_root`/`protected_skipped`; **nunca** rode
`organize-output` na pasta raiz do workspace. Depois rode
`vf-core organize-output <pasta-de-saida>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png` (apresentador
centralizado nos Shorts) antes do relatório. Para o cache compartilhado,
`vf-cut reuse-or-status <video>` e `vf-core cache-status <video>` mostram o
reuso sem rodar Whisper de novo; rode `vf-core cache-prune <dir-do-cache>`
para expirar entradas antigas/excedentes do `_vf_cache/`.

`audio_apply`, `broll_apply`, `motion_apply` e `captions_generate` herdam automaticamente o `short_XX.kdenlive` do `JobState` do Short (sem exigir `project_name`). A rotação de `bottom_media_paths` é proporcional automática (janela de 4–6 s; cada mídia é preparada uma vez e reutilizada nos loops; mídia não exibida gera o warning `short_bottom_media_unused`).

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
