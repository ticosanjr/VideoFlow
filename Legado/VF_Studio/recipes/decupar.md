# Decupar — `/decupar`

Receita enxuta de decupagem (somente `vf-cut`), em modo `2b` Kdenlive-first
e sem MP4 automático.

Reuso global (antes de decupar): rode `vf-core cache-status <video>`
(ou `cut_reuse_or_status`) — havendo decupagem verificada no
`_vf_cache/` do vídeo, clone direto via `vf-core clone-base-job`
(**zero re-execução de Whisper**; um Whisper só por vídeo entre
todos os projetos); só rode o `vf-cut` completo sem cache ou
para ajuste pedido na decupagem.

Depois do export, gere o roteiro com `vf-core script <job_state>`.

## Ativação

Digite `/decupar` ou peça *"decupa o vídeo na pasta raiz"*.

## Fluxo

1. Localize o vídeo na pasta raiz (se houver mais de um, pergunte qual —
   única pergunta desta receita) e crie `decupar_out/`.
2. `cut_health` → `cut_analyze` (auto-glossário `sample_only=True` se o
   usuário não passou glossário — já devolve `post_glossary_candidates`;
   **no máximo 2 passadas de ASR**) → `cut_transcript` (ler 100%) →
   `cut_plan(..., auto_apply_safe_actions=True)` (resolver gates +
   `verify_audio=True` até
   `verify_passed == true`; rode `auto_apply_safe_actions=True` primeiro
   sem lista manual e depois refine com `update_mode="merge"` + `add_*`;
   com `align_scope="all_kept"` no plano final; `update_mode="replace"`
   para lista completa, `"merge"` apenas com `add_*` / `verify_audio=True`) →
   `cut_export(targets=["kdenlive"], output_dir="decupar_out")`.
   Passe `channel_profile` 1 vez no analyze/export (herdado via
   `JobState`) e use `cut_locate_phrase` para trims cirúrgicos. Para
   grafias residuais pontuais do ASR, passe `text_corrections={...}` no
   `cut_export` (ex.: `{"team minis": "Gemini"}`) — corrige `text` e
   `words` sem 3ª passada de Whisper.
3. Confira `*_job_state.json`, `*_base_timeline.json`,
   `*_edited_transcript.json` e `0` `.mp4` gerados. Opcionalmente,
   rode `vf-core scene-map <job_state>` 1 vez para alimentar as
   etapas seguintes com o mapa de cena. Nas etapas seguintes, a
   sincronia B-roll deve entrar `0.5 s` antes da palavra-alvo (ideal;
   máximo `1.0 s` antes), nunca antes do início da sentença.

## Entrega

Mostre o `job_state_path`, os caminhos dos arquivos da Etapa 2 e pergunte
somente no final se o usuário quer render opt-in via `cut_export`/render
do MCP. As etapas seguintes (`/youtube`, `/shorts`, `/teste-completo`)
continuam a partir deste job.

## Organização final

Antes de organizar, rode `vf-core organize-output <pasta-de-saida> --dry-run`
para conferir `would_move`/`kept_root`/`protected_skipped`; **nunca** rode
`organize-output` na pasta raiz do workspace. Depois rode
`vf-core organize-output <pasta-de-saida>`: a raiz mantém
apenas `.kdenlive` (e `.mp4` opt-in) finais e, ao lado de cada
`.kdenlive`, o sidecar `<projeto>.kdenlive.ass` de legendas
(nunca movê-lo para `_dados/`); todo o restante vive em `_dados/`. Inspecione visualmente o `_dados/relatorios/qa_contact_sheet.png`
antes do relatório. Para o cache compartilhado, `vf-cut reuse-or-status <video>`
e `vf-core cache-status <video>` mostram o reuso sem rodar Whisper de novo;
rode `vf-core cache-prune <dir-do-cache>` para expirar entradas
antigas/excedentes do `_vf_cache/`.

## Cache compartilhado

`vf-core clone-base-job <video> <out> --channel-profile ...` sem
`--aggressiveness`/`--cut-mode` auto-seleciona a base verificada mais
recente do `_vf_cache/` e herda `scene_map.json` e `text_corrections`
do cache; `vf-core clean-cache <pasta>` funciona direto na raiz com
`_dados/`; `vf-core melt-path` mostra o melt ativo.
