## TL;DR

* **Objetivo:** Corrigir os bugs reais de produção na `v0.12.0` (18 arquivos `.mp4` corrompidos em `data/media/` por `[youtube-nocookie.com/embed](https://youtube-nocookie.com/embed)`, re-download N+1 de mídia embutida/imagem principal nas 23 passagens da mesma página, tentativa de abrir `.svg` via PIL, `TAG_PATTERN` desatualizado no frontend e edição vazia de templates HTML), eliminar duplicações DRY entre módulos e otimizar a reutilização do browser Playwright em lotes (`v0.12.0` → `v0.12.1`).
* **Plano:** 4 fases em ordem sequencial (`Fase 1` → `Fase 4`).
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix-broll-factory-v0.12.1.md` gerado + release `v0.12.1` concluída com PASS.



## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; criar abstrações fora do especificado.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` / `encoding="utf-8-sig"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Correção P0 — `youtube-nocookie.com`, Validação Temporária de Mídia Embutida/SVG e Deduplicação por Página no Lote [P0]

### TL;DR

Corrige a gravação de arquivos HTML corrompidos (`moov atom not found`) em `data/media/`, canoniza `youtube-nocookie.com`, ignora imagens `.svg` na seleção de `primary_image_url`, e garante que imagem principal e vídeos embutidos sejam extraídos no máximo 1 vez por página canônica por lote sem poluir `created_ids` com IDs reutilizados. Validado por `pytest tests/test_ingest_media_fixes_v121.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/extractors/web_utils.py` | Conferir `_YOUTUBE_HOSTS` e `canonicalize_url` |
| LER | `src/broll_factory/extractors/web.py` | Inspecionar extração de `primary_image_url` e `embedded_video_urls` |
| LER | `src/broll_factory/pipeline/ingest.py` | Inspecionar `_ingest_website`, download de imagem principal, download de vídeos embutidos e `last_reused_ids` |
| LER | `src/broll_factory/pipeline/jobs.py` | Inspecionar loop `_run_ingest_urls` e separação `created_ids` vs `reused_ids` |
| EDITAR | `src/broll_factory/extractors/web_utils.py` | Incluir `youtube-nocookie.com` e `[www.youtube-nocookie.com](https://www.youtube-nocookie.com)` em `_YOUTUBE_HOSTS` e helper `is_svg_url(url: str) -> bool` |
| EDITAR | `src/broll_factory/extractors/web.py` | Filtrar `.svg`/`image/svg` ao escolher `primary_image_url` (priorizando `og:image`/`twitter:image` raster e maior `<img>` raster) e canonizar/deduplicar `embedded_video_urls` |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Baixar vídeos embutidos e imagem principal exclusivamente em `work_dir` temporário com validação de `Content-Type` + `probe_media`/PIL antes de mover para `data/media/`/`data/images/`; rotear embeds `youtube-nocookie.com`/`youtube.com`/`youtu.be` para `yt-dlp` (com dedupe por `canonical_url`); aceitar `extracted_media_pages: set[str] |
| EDITAR | `src/broll_factory/pipeline/jobs.py` | Manter `extracted_media_pages: set[str] = set()` durante o job de lote e passar para `pipeline.ingest_url`, garantindo que `created_ids` contenha apenas novos IDs e `reused_ids` apenas reutilizados |
| CRIAR | `tests/test_ingest_media_fixes_v121.py` | Testes para canonização de `youtube-nocookie.com`, rejeição de HTML/SVG sem deixar arquivo lixo em `data/media/`, extração única de `primary_image`/`embedded_videos` em múltiplas passagens da mesma URL e separação exata de `created_ids` vs `reused_ids` |
| NÃO TOCAR | `src/broll_factory/db.py` | Schema SQLite já estabilizado na `v0.12.0` |

**Contratos e Invariantes:**

* `src/broll_factory/extractors/web_utils.py`:
* `_YOUTUBE_HOSTS`: adicionar `"youtube-nocookie.com"` e `"[www.youtube-nocookie.com](https://www.youtube-nocookie.com)"`.
* `canonicalize_url("[https://www.youtube-nocookie.com/embed/suIHOhNhgao?autoplay=0](https://www.youtube-nocookie.com/embed/suIHOhNhgao?autoplay=0)")` → `"[https://www.youtube.com/watch?v=suIHOhNhgao](https://www.youtube.com/watch?v=suIHOhNhgao)"`.
* `is_svg_url(url: str) -> bool`: retorna `True` para path terminando em `.svg` (case-insensitive, ignorando query/fragmento) ou `data:image/svg+xml`.


* `src/broll_factory/extractors/web.py`:
* Ao escolher `primary_image_url`: ignorar candidatos com `is_svg_url(candidate)` ou `data:image/svg`; se `og:image`/`twitter:image` for SVG, fazer fallback para a maior imagem raster (`naturalWidth >= 320 and naturalHeight >= 180`) da página, ou `None` se não houver.
* Em `embedded_video_urls`: deduplicar usando `canonicalize_url` (preservando ordem da primeira ocorrência) e ignorar URLs sem esquema `http(s)`.


* `src/broll_factory/pipeline/ingest.py`:
* **Regra fail-closed de I/O:** Nenhum download de imagem principal ou vídeo embutido pode escrever em `settings.media_dir` ou `settings.images_dir` antes de validar:
* Para vídeo embutido:
1. Canonizar `embedded_url` via `canonicalize_url`; se já existir no banco (`repo.find_by_canonical_url(canon)`), registrar em `_last_reused_ids` e não re-baixar nem retornar como novo em `created_ids`.
2. Se `classify_url(canon) == "video"` (inclui `youtube-nocookie.com` agora canonizado para `[youtube.com/watch?v=](https://youtube.com/watch?v=)...`), usar fluxo `yt-dlp` (`download_video_section`), nunca `download_with_limit` direto.
3. Para download direto (`.mp4`/`.webm`), baixar para `work_dir / "embedded_raw.mp4"`, verificar que `Content-Type` não começa com `text/` ou `application/json` (rejeitando HTML antes de tocar `ffprobe`), rodar `probe_media` + `normalize_video` dentro de `work_dir`, e somente então mover atomicamente para `settings.media_dir`.


* Para imagem principal:
1. Se `is_svg_url(primary_image_url)` → ignorar com `log_event("DEBUG", "ingest", "primary_image_svg_skipped", ...)` sem baixar.
2. Baixar para `work_dir / "primary_image"`, rejeitar `Content-Type` `image/svg+xml` ou `text/*`, inferir extensão real via `PIL.Image.open(path).format` (`PNG`/`JPEG`/`WEBP`) antes de chamar `ingest_image_file`.




* `ingest_url(..., _extracted_media_pages: set[str] | None = None)`:
* Em `_ingest_website`, se `_extracted_media_pages is not None`:
* Se `canon in _extracted_media_pages`: pular extração de `primary_image_url` e `embedded_video_urls` (evita 22 execuções repetidas na mesma página!).
* Caso contrário: adicionar `canon` a `_extracted_media_pages` após tentar a extração secundária da 1ª passagem.




* `_last_reused_ids`: todo asset retornado via dedupe (`get_by_sha256` ou `find_by_canonical_url`) durante `_ingest_website`/`ingest_image_file` DEVE ser registrado em `self._last_reused_ids` para que `JobManager` nunca o liste em `created_ids`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/extractors/web_utils.py`, `src/broll_factory/extractors/web.py`, `src/broll_factory/pipeline/ingest.py` e `src/broll_factory/pipeline/jobs.py`.
2. Atualizar `src/broll_factory/extractors/web_utils.py` adicionando `youtube-nocookie.com` em `_YOUTUBE_HOSTS` e `is_svg_url` em `__all__`.
3. Atualizar `src/broll_factory/extractors/web.py` para ignorar `.svg` em `primary_image_url` e canonizar/deduplicar `embedded_video_urls`.
4. Atualizar `src/broll_factory/pipeline/ingest.py` aplicando download exclusivamente em `work_dir`, checagem de `Content-Type`, roteamento `yt-dlp` para embeds YouTube/Vimeo, `_extracted_media_pages` por página canônica e registro completo em `_last_reused_ids`.
5. Atualizar `src/broll_factory/pipeline/jobs.py` criando `extracted_media_pages: set[str] = set()` no `_run_ingest_urls` e passando `_extracted_media_pages=extracted_media_pages` (com fallback seguro para fakes de teste que não aceitem o kwarg via `inspect.signature` ou checagem).
6. Criar `tests/test_ingest_media_fixes_v121.py` validando todos os cenários abaixo.

**Edge Cases e Erros Previstos:**

* `[https://www.youtube-nocookie.com/embed/suIHOhNhgao?autoplay=0&controls=1](https://www.youtube-nocookie.com/embed/suIHOhNhgao?autoplay=0&controls=1)` → canonizado para `[https://www.youtube.com/watch?v=suIHOhNhgao](https://www.youtube.com/watch?v=suIHOhNhgao)` e deduplicado caso já exista no banco ou no lote; zero arquivos gravados em `data/media/` se falhar.
* Endpoint de vídeo embutido retornando HTTP 200 com `Content-Type: text/html` → rejeitado antes do `ffprobe`, arquivo temporário apagado no `finally`, zero arquivos órfãos em `data/media/`.
* `primary_image_url` apontando para `.svg` (ex.: `huggingface_logo-noborder.svg`, `ps_cc_app_RGB.svg`) → ignorado sem erro nem log `WARNING` de imagem inválida.
* 3 passagens `#:~:text=` da mesma página `[openai.com/index/meet-skydive/](https://openai.com/index/meet-skydive/)` no mesmo job → `primary_image` e `embedded_videos` processados exatamente 1 vez (na 1ª passagem); passagens 2 e 3 retornam apenas seus próprios B-rolls de site em `created_ids` (sem repetir IDs secundários).
* Fake `pipeline.ingest_url` usado em testes antigos de `JobManager` sem parâmetro `_extracted_media_pages` → detectar suporte antes de passar o kwarg para manter 100% de retrocompatibilidade.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ingest_media_fixes_v121.py tests/test_smart_tags_and_media_extract_v12.py tests/test_dedup_mode_logs_and_antibot_v101.py tests/test_jobs_and_batch_api.py tests/test_web_capture_v8.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: Refatoração DRY — Tagging por `source_type`, Wallpapers/Data-URI, Templates HTML Livres e Matcher v0.12 [P1]

### TL;DR

Remove duplicações estruturais entre `tagging.py`/`sfx.py`/`music.py` e entre `wallpapers.py`/`cards.py`/`templates_manager.py`, corrige `infer_smart_tags` para respeitar `source_type` sem adicionar `tipo:footage` indevido em cards/sites/tweets, preserva CSS próprio em HTML livre no `templates_manager.py` e atualiza o mapeamento de SFX em `matcher.py` para os 13 cards. Validado por `pytest tests/test_refactor_dry_v121.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/pipeline/tagging.py` | Conferir `infer_smart_tags`, `_SFX_KEYWORDS` e `_MUSIC_KEYWORDS` |
| LER | `src/broll_factory/pipeline/sfx.py` | Remover `_TAG_KEYWORDS` duplicado delegando para `tagging.py` |
| LER | `src/broll_factory/pipeline/music.py` | Remover `_TAG_KEYWORDS` duplicado e cálculo redundante de `tags` na linha 99 |
| LER | `src/broll_factory/render/wallpapers.py` | Centralizar `file_to_data_uri` e `resolve_wallpaper_for_render` |
| LER | `src/broll_factory/render/cards.py` | Substituir `_file_to_data_uri` e `_resolve_card_wallpaper` pelo helper de `wallpapers.py` |
| LER | `src/broll_factory/render/templates_manager.py` | Substituir `_file_to_data_uri` / `_resolve_style_wallpaper` pelo helper de `wallpapers.py` e não sobrescrever estilo próprio de HTML livre quando `styleObj` vazio |
| LER | `src/broll_factory/pipeline/matcher.py` | Expandir `_SFX_TAGS_BY_BROLL_TAG` para os novos tipos de cards |
| EDITAR | `src/broll_factory/pipeline/tagging.py` | Mapear `source_type` corretamente em `infer_smart_tags` (evitando `tipo:footage` em `site3d`/`tweet`/`card`/`headline`/`quote`/`template`) e exportar `infer_sfx_tags_from_text` / `infer_music_tags_from_text` |
| EDITAR | `src/broll_factory/pipeline/sfx.py` | Reutilizar `infer_sfx_tags_from_text` de `tagging.py` em `infer_sfx_tags_from_name` e `ingest_file` |
| EDITAR | `src/broll_factory/pipeline/music.py` | Reutilizar `infer_music_tags_from_text` de `tagging.py` em `infer_music_tags_from_name` e remover atribuição redundante de `tags` antes de `infer_smart_tags` |
| EDITAR | `src/broll_factory/render/wallpapers.py` | Adicionar e exportar `file_to_data_uri(path: Path) -> str` e `resolve_wallpaper_for_render(wallpaper: WallpaperConfig, wallpapers_dir: Path |
| EDITAR | `src/broll_factory/render/cards.py` | Usar `resolve_wallpaper_for_render` de `wallpapers.py` e remover `_file_to_data_uri` duplicado |
| EDITAR | `src/broll_factory/render/templates_manager.py` | Usar `resolve_wallpaper_for_render` de `wallpapers.py`, remover `_file_to_data_uri` duplicado, e em `_free_html_harness` chamar `Common.applyCardStyle` apenas quando `styleObj && Object.keys(styleObj).length > 0` |
| EDITAR | `src/broll_factory/pipeline/matcher.py` | Adicionar mapeamento de SFX para `tipo:stat`, `tipo:comparison`, `tipo:chart`, `tipo:code`, `tipo:list`, `tipo:comment`, `tipo:news`, `tipo:lower-third`, `tipo:chapter`, `tipo:metrics` em `_SFX_TAGS_BY_BROLL_TAG` |
| CRIAR | `tests/test_refactor_dry_v121.py` | Testes de `infer_smart_tags` por `source_type`, equivalência de `infer_sfx_tags_from_name`/`infer_music_tags_from_name`, `resolve_wallpaper_for_render`, preservação de CSS customizado em `_free_html_harness` sem `styleObj`, e sugestão de SFX em `matcher.py` para cards `tipo:news`/`tipo:stat`/`tipo:code` |

**Contratos e Invariantes:**

* `src/broll_factory/pipeline/tagging.py`:
* Mapa `_VIDEO_TIPO_BY_SOURCE_TYPE`:
* `"site3d"` → `"tipo:site3d"`
* `"tweet"` → `"tipo:tweet"`
* `"tweet_video"` → `"tipo:tweet-video"`
* `"headline"` → `"tipo:headline"`
* `"quote"` → `"tipo:quote"`
* `"kenburns"` → `"tipo:kenburns"`
* `"card"` → `""` (cards já recebem `info.default_tag` como `tipo:stat`, `tipo:news`, etc.; não poluir com `tipo:footage`)
* `"html_template"` / `"template"` → `"tipo:template"`
* `""` / `"youtube"` / `"video"` / `"upload"` / outros → `"tipo:footage"`


* Funções `infer_sfx_tags_from_text(text: str) -> list[str]` e `infer_music_tags_from_text(text: str) -> list[str]` exportadas em `__all__` e consumidas por `sfx.py` e `music.py` (assinaturas existentes `infer_sfx_tags_from_name` e `infer_music_tags_from_name` preservadas intactas como delegação de 1 linha).


* `src/broll_factory/render/wallpapers.py`:
* `file_to_data_uri(path: Path) -> str`: valida `path.exists()` (`FileNotFoundError`), detecta MIME `image/*` via `mimetypes.guess_type` (fallback `image/png`) e retorna `data:{mime};base64,{encoded}`.
* `resolve_wallpaper_for_render(wallpaper: WallpaperConfig, wallpapers_dir: Path | None) -> tuple[WallpaperConfig, bool]`: retorna `(resolved_wallpaper, is_transparent)`, levantando `FileNotFoundError` se `mode == "image"` sem `image_data_uri` e imagem ausente.


* `src/broll_factory/render/templates_manager.py`:
* No `_free_html_harness`: só executar `Common.applyCardStyle(cardEl, styleObj, state)` quando `styleObj && Object.keys(styleObj).length > 0` (se o usuário subiu HTML/CSS livre com `style: null` ou `{}`, mantém o visual original do HTML enquanto ainda aplica `Common.applyCardMotionV2`).


* `src/broll_factory/pipeline/matcher.py`:
* `_SFX_TAGS_BY_BROLL_TAG`: adicionar `"tipo:stat": ("sfx:pop", "sfx:click")`, `"tipo:comparison": ("sfx:whoosh", "sfx:pop")`, `"tipo:chart": ("sfx:whoosh", "sfx:pop")`, `"tipo:code": ("sfx:typing", "sfx:click")`, `"tipo:list": ("sfx:click", "sfx:pop")`, `"tipo:comment": ("sfx:pop", "sfx:notification")`, `"tipo:news": ("sfx:impact", "sfx:whoosh")`, `"tipo:lower-third": ("sfx:whoosh", "sfx:pop")`, `"tipo:chapter": ("sfx:impact", "sfx:riser")`, `"tipo:metrics": ("sfx:pop", "sfx:click")`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/pipeline/tagging.py`, `src/broll_factory/pipeline/sfx.py`, `src/broll_factory/pipeline/music.py`, `src/broll_factory/render/wallpapers.py`, `src/broll_factory/render/cards.py`, `src/broll_factory/render/templates_manager.py` e `src/broll_factory/pipeline/matcher.py`.
2. Refatorar `tagging.py`, `sfx.py` e `music.py` eliminando tabelas de keywords duplicadas e o cálculo redundante de `tags`.
3. Centralizar `file_to_data_uri` e `resolve_wallpaper_for_render` em `wallpapers.py` e atualizar `cards.py` e `templates_manager.py`.
4. Ajustar `_free_html_harness` em `templates_manager.py` para não sobrescrever estilos de HTML livre quando `styleObj` estiver vazio.
5. Expandir `_SFX_TAGS_BY_BROLL_TAG` em `matcher.py`.
6. Criar `tests/test_refactor_dry_v121.py` validando cada alteração.

**Edge Cases e Erros Previstos:**

* `infer_smart_tags(media_type="video", source_type="site3d", ...)` → contém `"tipo:site3d"` e NÃO contém `"tipo:footage"`.
* `infer_smart_tags(media_type="video", source_type="card", ...)` → NÃO contém `"tipo:footage"`.
* `resolve_wallpaper_for_render(WallpaperConfig(mode="image", image_name="missing.png"), tmp_path)` → `FileNotFoundError`.
* Template HTML livre contendo `<div style="background:#ff00aa">Teste</div>` renderizado com `style=None` → preserva a cor `#ff00aa` sem ser sobrescrita por `applyCardStyle`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_refactor_dry_v121.py tests/test_smart_tags_and_media_extract_v12.py tests/test_easing_and_wallpapers_v11.py tests/test_new_cards_v11.py tests/test_templates_recipes_and_window_v12.py tests/test_matcher_and_export.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: Correções de Consistência, DRY e Edição na WebUI + Endpoint `GET /api/templates/{slug}` [P1]

### TL;DR

Adiciona `GET /api/templates/{slug}` (retornando `html_content` para edição real), unifica validação/coerção de tags nos 12 prefixos em `ui_helpers.js`, substitui o editor antigo de tags do Drawer por `createTagChipEditor` (eliminando rejeição de `fmt:*`/`orient:*`/`src:*`), corrige a seleção de templates built-in em `html_templates.js` e remove textos residuais de "Acervo" em `card_studio.js`. Validado por `pytest tests/test_webui_fixes_v121.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/server.py` | Mapear endpoints `/api/templates*` |
| LER | `src/broll_factory/api/static/ui_helpers.js` | Conferir `TAG_PATTERN`, `validateTags` e seção de tags do Drawer |
| LER | `src/broll_factory/api/static/html_templates.js` | Conferir `loadRecordIntoForm`, `selectBtn` e `normalizeTemplateTag` |
| LER | `src/broll_factory/api/static/card_studio.js` | Conferir toast `"Acervo"` e coleta de `extra_tags` |
| LER | `src/broll_factory/api/static/index.html` | Conferir IDs do Drawer (`#drawer-tags-chips`, `#drawer-tags-input`, `#drawer-tags-add-btn`) preservados para retrocompatibilidade |
| EDITAR | `src/broll_factory/api/server.py` | Adicionar `GET /api/templates/{slug}` retornando `HtmlTemplateRecord` + `html_content: str` (`404` se inexistente) |
| EDITAR | `src/broll_factory/api/static/ui_helpers.js` | Atualizar `TAG_PATTERN` com os 12 prefixos (`ent |
| EDITAR | `src/broll_factory/api/static/html_templates.js` | Usar `UI.coerceTag` (removendo duplicação de `ALLOWED_TAG_PREFIXES`/`normalizeTemplateTag`), carregar `html_content` via `GET /api/templates/{slug}` em `loadRecordIntoForm`, e não setar `editingSlug` ao clicar "Selecionar" em template built-in |
| EDITAR | `src/broll_factory/api/static/card_studio.js` | Trocar `"Inbox/Acervo"` por `"Inbox/Collection"` e normalizar `extra_tags` com `UI.coerceTag` |
| CRIAR | `tests/test_webui_fixes_v121.py` | Testes HTTP de `GET /api/templates/{slug}` (custom, built-in e `404`), teste Playwright validando edição de tags `fmt:mp4`/`src:openai`/texto livre no Drawer, carregamento do `html_content` ao clicar Editar em um template e bloqueio de `editingSlug` em template built-in |

**Contratos e Invariantes:**

* `GET /api/templates/{slug}` em `src/broll_factory/api/server.py`:
* Protegido por `API_TOKEN`.
* Suporta tanto templates customizados do banco quanto built-in listados em `GET /api/templates`.
* Retorna JSON com todos os campos de `HtmlTemplateRecord` acrescido de `"html_content": str` (lido com `read_text_utf8`).
* Se não existir → HTTP `404`.


* `window.__BrollUI` em `src/broll_factory/api/static/ui_helpers.js`:
* `ALLOWED_TAG_PREFIXES`: `["ent", "tipo", "tema", "uso", "sfx", "music", "mood", "fmt", "orient", "src", "img", "vid"]`.
* `TAG_PATTERN`: `/^(ent|tipo|tema|uso|sfx|music|mood|fmt|orient|src|img|vid):[a-z0-9]+(?:-[a-z0-9]+)*$/`.
* `coerceTag(raw, defaultPrefix)`: normaliza NFD/sem acentos/lowercase/hífens; se tiver prefixo válido preserva `prefixo:slug`, senão aplica `(defaultPrefix || "tema") + ":" + slug`; retorna `""` se vazio.
* Em `bindDrawerOnce` (`addTag`): usar `coerceTag(value)` antes de enviar para `PUT /api/assets/{id}/tags` (mantendo os IDs `#drawer-tags-input`, `#drawer-tags-add-btn`, `#drawer-tags-chips`, `#drawer-tags-error` intactos para testes existentes e aceitando tags com qualquer um dos 12 prefixos ou entrada livre!).


* `src/broll_factory/api/static/html_templates.js`:
* Clicar `"Selecionar"` em template built-in define `activeSlug = slug` e `editingSlug = null` (habilita Preview/Render usando `activeSlug`, sem habilitar `PUT` contra built-in).
* `ensureActiveTemplateSlug()` prioriza `activeSlug || editingSlug` antes de criar novo template.
* `loadRecordIntoForm(record)` chama `GET /api/templates/{slug}` e preenche `#tpl-html` com `detail.html_content`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/server.py`, `src/broll_factory/api/static/ui_helpers.js`, `src/broll_factory/api/static/html_templates.js`, `src/broll_factory/api/static/card_studio.js` e `src/broll_factory/api/static/index.html`.
2. Adicionar `GET /api/templates/{slug}` em `src/broll_factory/api/server.py`.
3. Atualizar `ui_helpers.js`, `html_templates.js` e `card_studio.js` (zero `innerHTML`, zero CDN externa).
4. Criar `tests/test_webui_fixes_v121.py` validando o novo endpoint e os fluxos no Playwright Chromium sem `pageerror`/`console.error`.

**Edge Cases e Erros Previstos:**

* `GET /api/templates/nao-existe` → HTTP `404`.
* Clicar `"Editar"` em template customizado cujo arquivo foi editado no disco → `#tpl-html` carrega o HTML real, permitindo salvar ajustes incrementais sem re-colar o código.
* Clicar `"Selecionar"` em template built-in e depois `"Preview (Lorem Ipsum)"` → envia `POST /api/templates/{builtin_slug}/preview` sem tentar criar duplicata nem chamar `PUT`.
* Adicionar tag `"src:openai"` ou `"Inteligência Artificial"` no Drawer → salvo como `"src:openai"` / `"tema:inteligencia-artificial"` sem erro de validação.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_webui_fixes_v121.py tests/test_api_v12.py tests/test_webui_v12_e2e.py tests/test_ui_v10_e2e.py tests/test_ui_v7_e2e.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 4: Otimização de Sessão Browser no Render em Lote, Limpeza em `maintenance.py`, Bump `v0.12.1`, `repomix` e Release [P2]

### TL;DR

Reutiliza o processo Chromium durante lotes de renderização em `renderer.py` (reduzindo overhead de abrir/fechar browser 50+ vezes por job mantendo páginas isoladas e cancelamento cooperativo), adiciona limpeza de `.tmp` expirados em `maintenance.py`, promove a versão para `0.12.1`, executa a suíte completa, gera `repomix-broll-factory-v0.12.1.md` e conclui a release `v0.12.1`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/renderer.py` | Inspecionar `render_html_template` e ciclo de vida do Playwright Chromium |
| LER | `src/broll_factory/pipeline/jobs.py` | Integrar contexto de sessão de render compartilhada no `_run_ingest_urls` |
| LER | `src/broll_factory/pipeline/maintenance.py` | Conferir `garbage_collect` para adicionar limpeza de `.tmp` órfãos/expirados em `tmp_dir` |
| LER | `pyproject.toml` | Confirmar versão atual (`0.12.0`) e `package-data` |
| LER | `scripts/pack_repomix.py` | Conferir script de geração versionada do Repomix |
| LER | `README.md` | Conferir documentação atual |
| EDITAR | `src/broll_factory/render/renderer.py` | Adicionar context manager thread-local `reuse_render_browser()` que mantém 1 browser Chromium aberto por thread durante um lote, criando/fechando uma `page` nova a cada render e garantindo `browser.close()` no `finally` |
| EDITAR | `src/broll_factory/pipeline/jobs.py` | Envolver o loop de renderização de `_run_ingest_urls` em `with reuse_render_browser():` |
| EDITAR | `src/broll_factory/pipeline/maintenance.py` | Adicionar contagem/remoção opcional de diretórios/arquivos órfãos antigos (> 1h) em `tmp_dir` durante `garbage_collect` (respeitando `dry_run`) |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.12.1"` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.12.1"` |
| EDITAR | `src/broll_factory/api/static/index.html` | Atualizar badge visual de versão para `v0.12.1` |
| EDITAR | `README.md` | Documentar correções e otimizações da `v0.12.1` |
| CRIAR | `tests/test_render_session_and_gc_v121.py` | Testes de `reuse_render_browser()` (comprovando 1 único `launch` para 2 renders sequenciais, isolamento de páginas e fechamento garantido mesmo sob exceção) e de limpeza de temporários antigos em `garbage_collect` |

**Contratos e Invariantes:**

* `reuse_render_browser()` em `src/broll_factory/render/renderer.py`:
* Usa `threading.local()` para armazenar `(playwright_ctx, browser)` de forma segura com `ThreadPoolExecutor` (sem compartilhar objetos Playwright entre threads!).
* Suporta chamadas aninhadas (contador de profundidade `depth`); só encerra `browser` e `playwright` quando `depth` retorna a `0`, sempre dentro de `try/finally`.
* Se `render_html_template` rodar fora de `reuse_render_browser()`, mantém comportamento idêntico atual (abre e fecha browser na chamada).
* Dentro de `reuse_render_browser()`, `render_html_template` abre `context = browser.new_context(...)` + `page = context.new_page()` novos para cada render e fecha `context.close()` no `finally` (isolamento total de memória/DOM/CSS entre clipes, sem custo de respawn do Chromium!).
* Se `browser.is_connected()` for `False` (crash inesperado), descarta e relança um browser limpo automaticamente.


* `garbage_collect` em `src/broll_factory/pipeline/maintenance.py`:
* Preserva 100% dos campos existentes do relatório; adiciona `stale_tmp_entries: list[str] = Field(default_factory=list)` listando entradas em `settings.tmp_dir` com `mtime` mais antigo que `stale_tmp_age_sec: float = 3600.0` (removidas apenas quando `dry_run=False`).


* Versão sincronizada em `pyproject.toml`, `src/broll_factory/__init__.py` e `index.html`: `"0.12.1"`.
* Repomix obrigatório com versão no nome: `repomix-broll-factory-v0.12.1.md`.

**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/renderer.py`, `src/broll_factory/pipeline/jobs.py`, `src/broll_factory/pipeline/maintenance.py`, `pyproject.toml`, `src/broll_factory/__init__.py`, `src/broll_factory/api/static/index.html`, `scripts/pack_repomix.py`, `repomix.config.json`, `README.md` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Implementar `reuse_render_browser()` em `src/broll_factory/render/renderer.py`, exportar em `src/broll_factory/render/__init__.py` e ativar em `src/broll_factory/pipeline/jobs.py`.
3. Atualizar `src/broll_factory/pipeline/maintenance.py` com detecção/limpeza segura de `stale_tmp_entries`.
4. Criar `tests/test_render_session_and_gc_v121.py` validando reutilização de browser, recuperação em desconexão/exceção e `stale_tmp_entries` no `garbage_collect`.
5. Atualizar `pyproject.toml` (`0.12.1`), `src/broll_factory/__init__.py` (`0.12.1`), `src/broll_factory/api/static/index.html` (`v0.12.1`) e `README.md`.
6. Executar auditoria final de limpeza/DRY em `src/` e `tests/` e rodar `ruff check . && mypy src tests && pytest -q`.
7. Executar `python scripts/pack_repomix.py` confirmando geração de `repomix-broll-factory-v0.12.1.md` e sincronização de `repomix.config.json`.
8. Executar o fluxo de release `v0.12.1`:
* Limpar artefatos antigos de `dist/` e rodar `python -m build`.
* Validar via `zipfile` todos os módulos e estáticos na wheel `dist/broll_factory-0.12.1-*.whl`.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.12.1` (`git tag -a v0.12.1 -m "Release v0.12.1"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que build local e tag `v0.12.1` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* Exceção ou `OperationCancelledError` no meio de `with reuse_render_browser():` → `finally` sempre fecha `context`, `browser` e `playwright` sem deixar processos `chrome.exe` zumbis no Windows.
* Dois jobs concorrentes no `ThreadPoolExecutor` (`max_workers=2`) → `threading.local()` garante 1 sessão Playwright independente por thread worker, zero race condition.
* `garbage_collect(dry_run=True)` com diretórios recentes (< 1h) em `data/tmp/` (job ativo rodando!) → nunca lista nem apaga temporários recentes.
* `dist/` contendo wheels antigos (`0.12.0`) → limpar `dist/` antes de `python -m build`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && python scripts/pack_repomix.py && python -m build && python -c "import glob, pathlib, zipfile; from broll_factory import __version__; assert __version__ == '0.12.1'; rp = pathlib.Path(f'repomix-broll-factory-v{__version__}.md'); assert rp.exists() and rp.stat().st_size > 10000, rp; w = sorted(glob.glob(f'dist/broll_factory-{__version__}-*.whl'))[-1]; names = set(zipfile.ZipFile(w).namelist()); required = ('broll_factory/extractors/web_utils.py', 'broll_factory/pipeline/tagging.py', 'broll_factory/render/wallpapers.py', 'broll_factory/render/renderer.py', 'broll_factory/render/templates_manager.py', 'broll_factory/api/static/favicon.svg', 'broll_factory/api/static/html_templates.js', 'broll_factory/api/static/ui_helpers.js', 'broll_factory/api/static/card_studio.js'); missing = [r for r in required if r not in names]; assert not missing, missing"`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada, `repomix-broll-factory-v0.12.1.md` gerado sem binários/logs/repomixes antigos, wheel `0.12.1` validada e tag `v0.12.1` confirmada via `git tag -l v0.12.1` (quando em repositório Git).
