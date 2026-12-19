# vf-broll v1.20.0

Busca de B-roll free, revisão e compilação Kdenlive-first (`2b`, sem MP4
intermediário), com Ken Burns via `qtblend`.

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core`, `vf-cut`, `vf-captions` e
`vf-broll`, valida os quatro e registra todos os MCPs.

1. No Windows, execute `instalar_vf_studio.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Edicao\MeuProjeto"
   ```

## Chaves opcionais

- `PEXELS_API_KEY`, `PIXABAY_API_KEY`, `UNSPLASH_ACCESS_KEY` e
  `COVERR_API_KEY` habilitam os provedores com chave (Unsplash:
  fotos com tracking `download_location`; Coverr: vídeos, com
  `allow_ai_generated=False` por padrão). Configure pelo
  `configurar_apis.bat` da raiz.
- Sem chaves, a cascata usa `openverse` e `wikimedia` (keyless) e depois
  `local_media_dir`. Nenhuma chave é gravada em `opencode.json` nem logada.
- Use `providers_status()` ou `broll_health` para ver o que está disponível.

## CLI

```bash
vf-broll health
vf-broll suggest-slots --job-state ./work/job_state.json
vf-broll search --query "cidade à noite" --output-dir ./broll \
  --kind image --orientation landscape --limit 5
vf-broll apply --output-dir ./broll \
  --job-state ./work/job_state.json --items ./items.json
vf-broll render ./broll/projeto_broll.kdenlive ./broll/preview.mp4 --mode preview
```

`apply` **não** gera MP4. `render` é sempre opt-in e usa `melt`.

## MCP (9 tools)

`broll_locate_phrase` localiza palavras/frases no transcript do job;
`anchor_phrase` + `duration_sec` posicionam placements por frase,
slots evitam gravação de tela (`scene_map`) e o lote gera
`broll_candidates.html` para curadoria visual.

- `broll_health` — FFmpeg, melt, NVENC, provedores, versões e
  `capability_summary` (avisa vídeo keyless degradado sem chaves).
- `broll_suggest_slots` — janelas de B-roll a partir do transcript, alinhadas
  à palavra-chave (`anchor_word`) com `anchor_lead_sec` padrão de `0,5 s`
  (teto rígido de `1,0 s` antes da palavra, nunca antes da sentença),
  piso de 2,0 s por slot e queries visuais em inglês (sem misturar
  stopwords/verbos em português nem sufixo `closeup view` abstrato).
- `broll_search` — cascata free + download validado + warnings;
  `shared_cache_dir` compartilha o cache de buscas **e** de downloads
  (`<shared>/downloads/` reusado entre vídeos, sem re-baixar a mesma
  mídia); ranking de imagens com bônus de score (`+3,0` para `>=1920px`,
  `0,0` em `1600..1919px`, `-1,5` abaixo de `1600px`), provedores de
  imagem com `unsplash`/`pexels` antes de `pixabay`, fallback Pixabay
  `large`→`medium` (`>=1280x720`) acima de 40 MB e skip por candidato
  `broll_video_too_large_skipped:<candidate_id>`. `source_mode`
  (`vault_first` default) consulta primeiro `vf-vault query-json` via
  `vf_core.cli_bridge` (tags/IDs do Enum fechado + busca semântica);
  fallback externo é opt-in (`allow_external_fallback=True` e score
  local < `min_score=0.22`); `vault_only` nunca sai do Vault e registra
  `gap_unfilled`; candidatos com violência/NSFW ou vídeo > 180 s nunca
  são baixados. `pip_narrator`/`pip_corner` são propagados ao manifesto
  e compilados com `qtblend`; `timing`/`peak_frame_ms` alimentam o
  sincronismo de SFX.
- `broll_search_batch` — lote de queries com 1 cliente HTTP/catálogo,
  circuit-breaker 429 por provedor, warnings deduplicados (máx. 25,
  log completo em `cache/broll_warnings.json`) e dedup cross-query
  (mesmo candidato nunca se repete entre slots).
- `broll_apply` — manifesto, `review.html` (âncora destacada + alternativas)
  e `.kdenlive` cumulativo em V2/V3; aceita `candidate_id` puro,
  `anchor_phrase` com `anchor_lead_sec` (`0,5 s` default, `0,8 s`
  configurável, teto `1,0 s`, ajuste de lead >1 s com aviso
  `broll_anchor_lead_exceeded:<asset_id>` se colidir) e grava em cada
  `AssetEntry.meta` `motion`, `fit_mode`, `candidate_id`, `anchor_word`,
  `anchor_word_sec` e `anchor_lead_sec`; garante zero sobreposição entre
  janelas aprovadas em V2.
- `broll_apply_review` — reaplica `review_overrides.json` em 1 passo
  (`full_cover` sem teto de slots e `sparse`/`dense` fora de
  `v1_camera_fx`; layout `_dados/` em jobs v2);
  placements aceitam `transition` (`auto`/`fade`/`cut`, sem flash preto
  na emenda) e o review recalcula áudio/legendas (`refresh_downstream`)
  (recompila, atualiza `CREDITS.md` e o `dashboard.html`).
- `broll_render` — render opt-in via `melt`.
- `broll_cleanup_unused` — remove downloads não referenciados de `broll_pool/`.

## Movimentos

- `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `tilt_up`, `tilt_down`, `diagonal_kb`, `slide_in_right`, `slide_in_bottom` e `static`.
- Imagens: keyframes `qtblend` (`frame_offset`, `x`, `y`, `width`, `height`,
  `opacity`, `rotation`) com `zoom_factor` entre `1.00` e `1.18`.
- Vídeos: `source_in_sec` clampado e fades configuráveis.
- Pacing variável de slots (`variable_pacing`, 2.5–5.5 s ao redor da
  `anchor_word`); sincronia B-roll↔palavra com lead padrão de `0,5 s`
  (`0,0 <= anchor_word_sec - start_sec <= 1,0`); `slide_in_*` sem fade
  duplo (só a rampa `qtblend`).

## Correções v1.20.0

- `broll_suggest_slots`: 2ª passagem garante 1 vídeo + 1 imagem por janela
  elegível de `density_sec` (gap mínimo 0,8 s), mesmo quando a 1ª metade
  está ocupada (V3/`v1_camera_fx`/gravação de tela). Janela inteira em
  gravação de tela continua pulada (`broll_windows_screen_skipped`).
- Queries: `"developer typing laptop code"` substitui `"software tool"`,
  `"computer monitor interface workspace"` substitui a query de modelagem
  3D e o fallback fixo virou pool rotativo por janela.
- `broll_search`: filtro negativo por domínio (`_NEGATIVE_MISMATCH_TERMS`)
  descarta mismatch como `axe woodworking tool` para query de código
  (`broll_negative_mismatch_filtered`).
- `broll_apply`: auto-âncora em placement manual (`anchor_lead_sec <= 1,0`
  com fala; `0,0` sem fala), reposicionamento fora de `screen_recording`,
  deduplicação com aviso `broll_duplicate_source_detected` (falha com
  `reject_duplicates=True`) e `manifest.meta["applied_video_paths"]` com
  caminhos absolutos dos vídeos preparados.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
