# vf-broll v1.20.0 — B-roll free Kdenlive-first

Você opera o `vf-broll` via MCP. O padrão é **modo `2b`**: trabalhe sobre
`job_state.json` + `edited_transcript.json` e **não gere MP4**.

## Pergunta única no início

Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso, tema/cena,
quantidade de inserções e se aceita o fallback keyless sem chaves de API.

## Fluxo obrigatório

1. `broll_health`: confira FFmpeg/ffprobe, `melt_ok`, NVENC e provedores.
2. `broll_suggest_slots`/`broll_locate_phrase`: slots do transcript com `spoken_context` (slots pulam gravações de tela do `scene_map`; perfil do canal herdado do `JobState.channel_profile`),
   `suggested_queries`, `anchor_word` (lead padrão `0.5 s`, teto `1.0 s` antes da palavra; `anchor_lead_sec`),
   `covered_text`, pacing variável (`variable_pacing`, 2.5–5.5 s), piso de 2.0 s por slot e queries 100% EN visuais sem `closeup view` abstrato; 2ª passagem fecha 1 vídeo + 1 imagem por janela elegível de `density_sec` (gap >= 0,8 s, respeitando `screen_recording`/V3), fallback rotativo por janela (`person/workspace/desk`), sem `"software tool"`/`"3d modeling design computer screen"`/`"daily life scene"`.
3. `broll_search`: busque mídia free em cascata e baixe só o que for validado.
   - `PEXELS_API_KEY`/`PIXABAY_API_KEY`/`UNSPLASH_ACCESS_KEY`/
     `COVERR_API_KEY` são opcionais (Unsplash fotos, Coverr vídeo;
     cache de busca de 24 h em `cache/search_cache.json`);
   - sem chaves, usa `openverse`/`wikimedia` (keyless) e `local_media_dir`;
   - busca com retry/backoff (429/5xx), queries em inglês e relevância
     por título; downloads vão para `broll_pool/` (nada solto na raiz);
     imagem menor que o canvas gera `broll_image_upscaled`;
   - nunca invente mídia procedural; se nada for válido, retorne `warnings`.
   - imagem: bônus de score `+3.0` se `width>=1920`, `0.0` em `1600..1919`, `-1.5` se `<1600`; provedores de imagem com chave põem `unsplash`/`pexels` antes de `pixabay`; Pixabay vídeo troca `large` por `medium` `>=1280x720` quando `size` excede 40 MB e falha de tamanho vira warning por candidato `broll_video_too_large_skipped:<candidate_id>` sem abortar o provedor.
   - `broll_search_batch`: lote de queries com 1 cliente/catálogo (`limit=2` por slot), circuit-breaker 429 por provedor (3× abre) e warnings deduplicados (máx. 25, log completo em `cache/broll_warnings.json`); `shared_cache_dir` compartilha cache de busca **e** downloads (`<shared>/downloads/`, sem re-baixar a mesma mídia) e `broll_health.capability_summary` avisa vídeo keyless degradado.
   - Vault local primeiro: `source_mode="vault_first"` (default) consulta `vf-vault query-json`/`catalog-enum` via CLI JSON (tags/IDs do Enum fechado + busca semântica); fallback externo é opt-in (`allow_external_fallback=True` e melhor score local < `min_score` 0.22); `vault_only` nunca sai do Vault; `online_only` ignora o Vault; vazio/bloqueado registra `gap_unfilled`. Modos legados `auto`/`approved_only` continuam aceitos; candidatos online com violência/NSFW (`_UNSAFE_CONTENT_TERMS`) ou vídeo > 180 s nunca são baixados; guias Kdenlive mostram `B-roll [provedor] "busca"`; queries genéricas viram cenas visuais (`broll_generic_query_expanded`), baixa relevância cai (`broll_low_relevance_filtered`), filtro negativo descarta mismatch (`broll_negative_mismatch_filtered`) e `dense`/`full_cover` vêm de `broll_coverage_mode` (`full_cover`: blocos contíguos gap 0 com `transition="cut"`).
4. `broll_apply`: envie os `items` aprovados por `local_path` ou
   `candidate_id` puro (ou `anchor_phrase`+`duration_sec` resolvidos via `locate_phrase`; `anchor_lead_sec` default 0.5, máximo 1.0; créditos do catálogo `broll_catalog.json`; placement manual sem `anchor_word` recebe auto-âncora com `anchor_lead_sec <= 1.0` e `0.0` sem fala), janelas aprovadas sem sobreposição em V2 (apara/empurra/descarta) e fora de `screen_recording` quando `avoid_screen_recording=True` (reposiciona; avisa `broll_over_screen_recording` só se não houver espaço), duplicado gera `broll_duplicate_source_detected` e falha com `reject_duplicates=True`; `broll.json` grava `meta.applied_video_paths` com caminhos absolutos existentes dos vídeos aprovados, com `start_sec`,
   `end_sec`, `kind`, `motion` (10 movimentos: `zoom_in`, `zoom_out`,
   `pan_left`, `pan_right`, `tilt_up`, `tilt_down`, `diagonal_kb`,
   `slide_in_right`, `slide_in_bottom` ou `static`), `transition` (`auto`/`fade`/`cut`) e fades **dentro de cada item**. Mídia que
   não preenche o frame usa `fit_mode` (`cover`, `blur_bg` com fundo
   desfocado ou `custom_bg` com `background_image_path`); imagens usam
   Ken Burns no `qtblend` e vídeos são pré-cortados em `.mkv` (limites 40 MB/180 s na busca; `slide_in_*` sem fade duplo). Cada `AssetEntry` grava em `meta` `motion`, `fit_mode`, `candidate_id`, `anchor_word`, `anchor_word_sec`, `anchor_lead_sec`, `pip_narrator`/`pip_corner` e `timing` (AssetTimingMeta com `peak_frame_ms` + `asset_timings` no manifest); `vf-vault record-use` alimenta o cooldown. Após revisar, reaplique com `broll_apply_review` (1 passo; recalcula áudio/legendas via `refresh_downstream=True`) ou `overrides_path`.
5. Confira `kdenlive_path`, `manifest_path`, `review_html_path`,
   `job_state_path`, `placement_count` e `approved_count`.
6. Só gere MP4 se o usuário pedir: `broll_render` (`preview`/`final`).

## Regras

- **Nunca** chame `broll_render` no fluxo normal; `2b` não cria `.mp4`.
- `broll_apply` valida `100%` dos `local_path` antes de gravar e preserva
  `cut`/`captions`/outros manifestos no `job_state.json`.
- `review.html` lista contexto/licença/provedor, destaca a `anchor_word` e
  as palavras cobertas e troca a mídia por alternativas no card;
  `approved=False` aparece na revisão mas não entra no `.kdenlive`.
- Imagem: quadrado/padrão deve cobrir o canvas; use `zoom_factor` 1.06–1.18.
- Vídeo B-roll: `source_in_sec` é clampado; vídeo inteiro < 0,2 s falha com
  `broll_video_too_short`.
- `broll_cleanup_unused` remove downloads do `broll_pool/` não referenciados (exige `broll_apply` prévio; retorna `freed_bytes`/`kept_referenced_count`, preserva referências de qualquer `.kdenlive` incl. `short_*`; vídeo 90°/270° rejeitado em `landscape` e imagem <1600px avisada).
- Preserve `opencode.json` local; nunca altere o config global nem grave
  chaves de API em texto.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre paths gerados, slots, licenças, provedores e se o
  render foi opt-in.
