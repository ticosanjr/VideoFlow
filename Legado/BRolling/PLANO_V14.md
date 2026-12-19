## TL;DR

* **Objetivo:** Evoluir o `broll-factory` (`v0.11.0` → `v0.12.0`) com separação estrita dos 4 tipos de recurso (`video`, `image`, `sfx`, `music`), sistema de **Labels** (pastas para conjuntos pré-aprovados de canais/formatos), reformulação completa da edição de tags por tipo + auto-tagging inteligente (inclusive MCP), extração de imagem principal e vídeos embutidos em X/Facebook/Instagram/sites (com suporte a extensões Chromium como FetchV), **Collection** (apenas aprovados, busca livre digitando no topo), ícone B-Roll (`favicon.svg`), preenchimento interno + distância da janela em `site_3d.html`, saída suave de cards no Inbox com edição inline, gestão de **Templates HTML** como assets com preview "Lorem Ipsum", preservação obrigatória de `source_url` e **Receitas** 1-clique selecionáveis por link.
* **Plano:** 7 fases em ordem sequencial (`Fase 1` → `Fase 7`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix-broll-factory-v0.12.0.md` gerado + release `v0.12.0` concluída com PASS

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; usar CDN externa ou `innerHTML` com dados dinâmicos; destruir o asset `image` original ao gerar um B-roll `video` dele.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` / `encoding="utf-8-sig"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Modelo de Dados v0.12 — Recurso `image`, Labels (Pastas), Tags por Tipo, Templates HTML, Receitas e Fix de Redação [P0]

### TL;DR

Estende `Settings` (`images_dir`, `templates_dir`, `web_extension_dirs`), migra o SQLite em `db.py` para suportar `media_type="image"`, `parent_asset_id`, `labels`/`asset_labels`, gestão de tags separada por `media_type`, tabelas `html_templates` e `recipes`, e corrige a redação indevida de `anchor_key`/`musical_key` em `logging_utils.py`. Validado por `pytest tests/test_db_v12_models.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/config.py` | Conferir diretórios derivados e validadores existentes |
| LER | `src/broll_factory/db.py` | Inspecionar schema atual, `MediaType`, `AssetCreate`, `AssetRecord`, `list_assets` e migrações |
| LER | `src/broll_factory/logging_utils.py` | Corrigir `_SECRET_KEY_MARKERS` que mascara `anchor_key` e `musical_key` como `[REDACTED]` |
| EDITAR | `src/broll_factory/config.py` | Adicionar `images_dir`, `templates_dir` (em `all_dirs()`) e `web_extension_dirs: str = ""` + helper `parsed_web_extension_dirs() -> list[Path]` |
| EDITAR | `.env.example` | Documentar `IMAGES_DIR`, `TEMPLATES_DIR` e `WEB_EXTENSION_DIRS` (ex.: pasta da extensão FetchV descompactada) |
| EDITAR | `src/broll_factory/db.py` | Expandir `MediaType` com `"image"`, migrar `parent_asset_id`, criar tabelas `labels`, `asset_labels`, `html_templates`, `recipes`, adicionar `coerce_tag` e CRUDs de labels, tags por tipo, templates e receitas |
| EDITAR | `src/broll_factory/logging_utils.py` | Adicionar `_NON_SECRET_KEYS = frozenset({"anchor_key", "musical_key", "sort_key"})` para não mascarar chaves de domínio nos logs |
| CRIAR | `tests/test_db_v12_models.py` | Testes de migração v0.11 → v0.12, recurso `image` + `parent_asset_id`, CRUD de Labels + filtro em `list_assets`, tags separadas por `media_type` (listar/renomear/excluir), CRUD de `html_templates` e `recipes`, e fix de redação de `anchor_key` |

**Contratos e Invariantes:**

* `src/broll_factory/config.py`:
* `images_dir: Path | None = None` → derivado `data_dir / "images"`.
* `templates_dir: Path | None = None` → derivado `data_dir / "templates"`.
* `web_extension_dirs: str = ""` → `parsed_web_extension_dirs() -> list[Path]` (separado por `;` ou `,`, ignorando vazios, expandindo `~`).


* `src/broll_factory/db.py`:
* `MediaType = Literal["video", "image", "sfx", "music"]`.
* `ALLOWED_TAG_PREFIXES`: expandir para incluir `"fmt"`, `"orient"`, `"src"`, `"img"`, `"vid"` além dos existentes (`ent`, `tipo`, `tema`, `uso`, `sfx`, `music`, `mood`), mantendo `normalize_tag` estrito e adicionando `coerce_tag(raw: str, default_prefix: str = "tema") -> str` que aceita entrada livre do usuário (ex.: `"OpenAI Skydive"` → `"tema:openai-skydive"`, removendo acentos via NFKD e normalizando espaços/símbolos para `-`; lança `ValueError` apenas se vazio após limpeza).
* Migrações idempotentes em `init_schema()`:
* `ALTER TABLE assets ADD COLUMN parent_asset_id INTEGER NULL`
* `CREATE INDEX IF NOT EXISTS idx_assets_parent ON assets(parent_asset_id)`
* `CREATE TABLE IF NOT EXISTS labels (id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL, color TEXT NOT NULL DEFAULT '#4f8cff', description TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)`
* `CREATE TABLE IF NOT EXISTS asset_labels (asset_id INTEGER NOT NULL, label_id INTEGER NOT NULL, PRIMARY KEY (asset_id, label_id), FOREIGN KEY (asset_id) REFERENCES assets(id) ON DELETE CASCADE, FOREIGN KEY (label_id) REFERENCES labels(id) ON DELETE CASCADE)`
* `CREATE TABLE IF NOT EXISTS html_templates (id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', file_path TEXT NOT NULL, sample_data_json TEXT NOT NULL DEFAULT '{}', default_duration_sec REAL NOT NULL DEFAULT 5.0, tags_json TEXT NOT NULL DEFAULT '[]', labels_json TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)`
* `CREATE TABLE IF NOT EXISTS recipes (slug TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', target_kind TEXT NOT NULL DEFAULT 'any', config_json TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)`


* Novos campos retrocompatíveis em `AssetCreate` e `AssetRecord`:
* `parent_asset_id: int | None = None`
* `labels: list[str] = Field(default_factory=list)` (em `AssetRecord`, populado com slugs das labels vinculadas em `get_asset`, `get_assets_by_ids` e `list_assets`).


* `list_assets(..., labels: Sequence[str] | None = None)`: filtra assets que possuem TODAS as labels solicitadas (por `slug`).
* Métodos novos em `AssetRepository`:
* Labels: `create_label(name, color="#4f8cff", description="", slug=None) -> LabelRecord`, `list_labels() -> list[LabelRecord]` (com `asset_count`), `update_label(slug, ...) -> LabelRecord`, `delete_label(slug) -> bool`, `set_asset_labels(asset_id, label_slugs) -> AssetRecord`, `batch_update_labels(asset_ids, add_labels=(), remove_labels=()) -> BatchUpdateResult`.
* Tags por tipo: `list_tags_by_media_type(media_type: MediaType | None = None) -> list[dict[str, object]]` (`[{"tag": str, "count": int, "media_type": str}]`), `rename_tag(old_tag, new_tag, media_type: MediaType | None = None) -> int`, `delete_tag(tag, media_type: MediaType | None = None) -> int`.
* Templates HTML: `create_html_template(...) -> HtmlTemplateRecord`, `get_html_template(slug_or_id) -> HtmlTemplateRecord | None`, `list_html_templates() -> list[HtmlTemplateRecord]`, `update_html_template(...) -> HtmlTemplateRecord`, `delete_html_template(slug_or_id) -> bool`.
* Receitas customizadas: `save_recipe(slug, name, description, target_kind, config) -> RecipeRecord`, `list_custom_recipes() -> list[RecipeRecord]`, `delete_recipe(slug) -> bool`.


* Atualizar `get_stats()` para contabilizar `by_media_type["image"]` e `disk_usage_mb["images"]`.


* `src/broll_factory/logging_utils.py`:
* Em `redact_secrets`, nunca mascarar chaves presentes em `_NON_SECRET_KEYS = frozenset({"anchor_key", "musical_key", "sort_key"})` (mantendo redação de `api_token`, `twitterapi_io_key`, `cookie`, `authorization`, `password`, `secret`).



**Passos (ordem estrita):**

1. Ler `src/broll_factory/config.py`, `.env.example`, `src/broll_factory/db.py` e `src/broll_factory/logging_utils.py`.
2. Atualizar `src/broll_factory/config.py` e `.env.example`.
3. Atualizar `src/broll_factory/db.py` com migrações idempotentes, `MediaType` com `"image"`, `parent_asset_id`, `coerce_tag`, e CRUDs de labels, tags por tipo, `html_templates` e `recipes`.
4. Corrigir `src/broll_factory/logging_utils.py` preservando `anchor_key` e `musical_key` legíveis nos logs.
5. Criar `tests/test_db_v12_models.py` validando cada novo contrato e a retrocompatibilidade com bancos criados na `v0.11.0`.

**Edge Cases e Erros Previstos:**

* `rename_tag("tema:ia", "tema:ai", media_type="video")` → renomeia apenas nos assets `video`, sem alterar assets `image`/`sfx`/`music` que tenham a mesma tag.
* `create_label("Canal Paula")` seguido de `create_label("canal-paula")` → slug único colide e lança `ValueError` claro (fail-closed).
* `set_asset_labels(asset_id, ["inexistente"])` → lançar `ValueError` explicitando label não cadastrada.
* `coerce_tag("Vídeo Técnico / IA!")` → retorna `"tema:video-tecnico-ia"`; `coerce_tag("   !!!   ")` → lança `ValueError`.
* `redact_secrets({"anchor_key": "500 credits", "api_token": "abc", "musical_key": "Am"})` → mantém `"500 credits"` e `"Am"`, mascara `"api_token"` como `"[REDACTED]"`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_db_v12_models.py tests/test_db.py tests/test_canonical_and_logging_v9.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: Auto-Tagging Inteligente por Tipo (`tagging.py`), Extração Social/Mídia Embutida (`web.py`, `ingest.py`) e Separação `image` vs `video` [P1]

### TL;DR

Cria o motor determinístico de auto-tagging separado por tipo de recurso (`pipeline/tagging.py`), adiciona suporte a extensões Chromium (como FetchV via `WEB_EXTENSION_DIRS`) e captura de imagem principal + vídeos internos em `web.py`, e atualiza `ingest.py`/`sfx.py`/`music.py` para manter imagens como `media_type="image"`, gerar B-rolls como `video` vinculados por `parent_asset_id`, processar mídias de X/Facebook/Instagram/sites e sempre preservar `source_url`. Validado por `pytest tests/test_smart_tags_and_media_extract_v12.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/extractors/web.py` | Inspecionar `_open_web_context`, `capture_website` e `capture_website_passages` |
| LER | `src/broll_factory/pipeline/ingest.py` | Inspecionar `classify_url`, `_register_file`, `_ingest_tweet`, `_ingest_website`, `_ingest_video`, `_ingest_image` |
| LER | `src/broll_factory/pipeline/sfx.py` | Conectar auto-tagging inteligente no SFX mantendo isolamento de namespace |
| LER | `src/broll_factory/pipeline/music.py` | Conectar auto-tagging inteligente na Música mantendo isolamento de namespace |
| CRIAR | `src/broll_factory/pipeline/tagging.py` | `infer_smart_tags`, `domain_to_source_tag`, `extract_content_tags` com taxonomia estritamente separada por `media_type` (`video`, `image`, `sfx`, `music`) |
| EDITAR | `src/broll_factory/extractors/web.py` | Adicionar `extension_dirs` em `WebSessionConfig` (para extensões unpacked como FetchV), interceptação de respostas de vídeo (`video/mp4`, `video/webm`, `.m3u8`), extração de `primary_image_url` (`og:image`/hero) e `embedded_video_urls` em `WebCaptureResult` |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Classificar `instagram.com`, salvar imagens como `media_type="image"` em `images_dir` (com `generate_broll_from_image` criando `video` filho com `parent_asset_id` e preservando `source_url`), extrair imagem principal + vídeos embutidos em tweets/social/sites e aplicar `infer_smart_tags` |
| EDITAR | `src/broll_factory/pipeline/sfx.py` | Enriquecer tags de SFX via `infer_smart_tags(media_type="sfx", ...)` |
| EDITAR | `src/broll_factory/pipeline/music.py` | Enriquecer tags de Música via `infer_smart_tags(media_type="music", ...)` |
| EDITAR | `src/broll_factory/pipeline/__init__.py` | Exportar `infer_smart_tags` |
| CRIAR | `tests/test_smart_tags_and_media_extract_v12.py` | Testes de auto-tagging por tipo (`video`/`image`/`sfx`/`music`), preservação de `image` + criação de `video` filho via `generate_broll_from_image`, extração de imagem principal e `<video>` embutido em página local, e classificação de Instagram/Facebook/X |

**Contratos e Invariantes:**

* `src/broll_factory/pipeline/tagging.py`:
* `infer_smart_tags(*, media_type: MediaType, title: str = "", description: str = "", source_url: str | None = None, source_type: str = "", file_path: Path | None = None, width: int = 0, height: int = 0, has_alpha: bool = False, duration_sec: float = 0.0, bpm: float | None = None, extra_text: str = "") -> list[str]`:
* **Separação estrita por tipo:**
* `video`: prefixos `tipo:`, `uso:`, `fmt:`, `orient:`, `src:`, `tema:`, `ent:`. Nunca gera `sfx:*`, `music:*`, `img:*`.
* `image`: prefixos `tipo:image`, `img:`, `fmt:`, `orient:`, `src:`, `tema:`, `ent:`. Nunca gera `sfx:*`, `music:*`, `tipo:footage`.
* `sfx`: prefixos `tipo:sfx`, `sfx:`, `uso:`, `fmt:`, `src:`. Nunca gera `music:*`, `orient:*`, `img:*`.
* `music`: prefixos `tipo:music`, `music:`, `mood:`, `uso:bgm`, `fmt:`, `src:`, mais faixa de tempo (`mood:slow` `<90`, `mood:mid` `90-120`, `mood:fast` `>120` quando `bpm` presente). Nunca gera `sfx:*`, `orient:*`, `img:*`.


* Sempre inclui `src:<dominio-limpo>` quando `source_url` for `http(s)` (ex.: `openai.com` → `src:openai`, `youtube.com` → `src:youtube`, `x.com` → `src:x`, `instagram.com` → `src:instagram`, `facebook.com` → `src:facebook`, `helpx.adobe.com` → `src:adobe`).
* Sempre inclui formato (`fmt:mp4`, `fmt:mov`, `fmt:webm`, `fmt:png`, `fmt:jpg`, `fmt:wav`, `fmt:flac`, `fmt:alpha` quando `has_alpha`) e orientação para `video`/`image` (`orient:landscape` se `width > height`, `orient:portrait` se `height > width`, `orient:square` se `width == height`).
* Extrai até 4 tags `tema:<slug>` determinísticas a partir de tokens significativos (≥ 3 chars, filtrando stopwords PT/EN) de `title`, `extra_text` e slug da URL.




* `src/broll_factory/extractors/web.py`:
* `WebSessionConfig`: adicionar `extension_dirs: list[Path] = Field(default_factory=list)` (carregado de `settings.parsed_web_extension_dirs()`). Quando `extension_dirs` não estiver vazio e `cdp_url is None`: valida existência dos diretórios e carrega via `launch_persistent_context` com `--disable-extensions-except=...` e `--load-extension=...` (forçando `headless=False` pois extensões Chromium como FetchV requerem modo headed ou `--headless=new`).
* `WebCaptureResult`: novos campos opcionais retrocompatíveis `primary_image_url: str | None = None`, `embedded_video_urls: list[str] = Field(default_factory=list)` (capturados do DOM `<meta property="og:image">`, `<video src>`, `<source src>`, `<iframe src>` YouTube/Vimeo e listener `page.on("response", ...)` para `video/mp4`, `video/webm`, `application/vnd.apple.mpegurl`/`.m3u8`).


* `src/broll_factory/pipeline/ingest.py`:
* `classify_url`: classificar `instagram.com` / `instagr.am` como `"social"` (ou `"video"`/`"tweet"`? Adicionar `"social"` em `UrlKind = Literal["tweet", "video", "social", "image", "website", "data_video", "data_image"]` para `instagram.com`, `instagr.am`, `facebook.com`, `fb.watch` — mantendo vídeos puros do YouTube como `"video"` e atualizando testes que verificam `facebook.com` se necessário: ler `tests/test_search_and_ingest.py` antes!).
* Se `tests/test_search_and_ingest.py` asserta `classify_url("[https://facebook.com/](https://facebook.com/)...") == "video"`, manter `facebook.com`/`fb.watch` em `"video"` e adicionar fallback em `_ingest_video` para baixar a imagem principal quando um link Facebook/Instagram for post de foto (não tiver vídeo via `yt-dlp`)! Assim ZERO testes legados quebram e Instagram/Facebook com foto OU vídeo funcionam ambos!
* `ingest_image_file(image_path: Path, *, title="", description="", source_url=None, extra_tags=(), labels=(), auto_approve=False, generate_broll=False, motion="zoom_in", duration_sec=5.0, look_effect="none", transition_effect="none") -> list[AssetRecord]`:
* Valida imagem real via `PIL.Image`, salva arquivo original (ex.: `.png`/`.jpg`/`.webp`) em `settings.images_dir`, gera thumbnail/preview se necessário (ou usa próprio arquivo), calcula `dhash` e registra no SQLite como `media_type="image"` com `source_url` preservado e `infer_smart_tags`.
* Se `generate_broll=True`: chama `generate_broll_from_image(image_record.id, ...)` e retorna `[image_record, video_record]`; caso contrário retorna `[image_record]`.


* `generate_broll_from_image(image_asset_id: int, *, motion="zoom_in", duration_sec=5.0, encoder=None, look_effect="none", transition_effect="none", extra_tags=(), auto_approve=False) -> AssetRecord`:
* Exige que `image_asset_id` exista e tenha `media_type == "image"` (`ValueError` caso contrário).
* Executa `image_to_ken_burns` mantendo o arquivo/registro `image` original intacto e cria novo asset `media_type="video"` com `parent_asset_id=image_asset_id`, `source_url=image_record.source_url` e tags de vídeo via `infer_smart_tags`.


* `_ingest_tweet`: além do card/vídeo do tweet, quando `extract_media=True` (default `True`) e `tweet.media_urls` tiver imagens, baixa a imagem principal e salva como `media_type="image"` vinculada ao mesmo `source_url`.
* `_ingest_website`: quando `extract_primary_image=True` e `result.primary_image_url` presente, baixa e salva a imagem principal como `media_type="image"` com o mesmo `source_url`; quando `extract_embedded_videos=True` e `result.embedded_video_urls` presente, tenta baixar até `max_embedded_videos=3` vídeos internos (via `download_with_limit` para `.mp4`/`.webm` ou `download_video_section` para `.m3u8`/YouTube iframe) registrando cada vídeo com `source_url` preservado (erros em vídeo embutido são logados sem derrubar a captura principal do site!).



**Passos (ordem estrita):**

1. Ler `tests/test_search_and_ingest.py`, `src/broll_factory/extractors/web.py`, `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/pipeline/sfx.py`, `src/broll_factory/pipeline/music.py` e `src/broll_factory/pipeline/__init__.py`.
2. Criar `src/broll_factory/pipeline/tagging.py` e exportar `infer_smart_tags` em `src/broll_factory/pipeline/__init__.py`.
3. Atualizar `src/broll_factory/extractors/web.py` com `extension_dirs`, captura de `primary_image_url` e `embedded_video_urls`.
4. Atualizar `src/broll_factory/pipeline/ingest.py` com `ingest_image_file`, `generate_broll_from_image`, extração de mídia principal/vídeos internos em tweets/Instagram/Facebook/sites, `source_url` sempre preservado e `infer_smart_tags`.
5. Integrar `infer_smart_tags` em `src/broll_factory/pipeline/sfx.py` e `src/broll_factory/pipeline/music.py`.
6. Criar `tests/test_smart_tags_and_media_extract_v12.py` cobrindo todos os contratos acima.

**Edge Cases e Erros Previstos:**

* `generate_broll_from_image` chamado com ID de um asset `video` ou `sfx` → lançar `ValueError("asset não é imagem")`.
* Post de Instagram/Facebook contendo apenas foto (sem stream de vídeo) → `yt-dlp` falha e fallback automático baixa a imagem principal (`og:image`/Playwright) salvando como `media_type="image"` sem falhar o lote.
* `WEB_EXTENSION_DIRS` apontando para pasta inexistente → lançar `FileNotFoundError` explícito ao abrir contexto web.
* Vídeo embutido em página `.m3u8` inacessível → logar `WARNING` `embedded_video_skipped` e concluir o B-roll principal do site.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_smart_tags_and_media_extract_v12.py tests/test_search_and_ingest.py tests/test_web_capture_v8.py tests/test_sfx_audio_and_db.py tests/test_music_pipeline_and_export.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: Preenchimento Interno & Distância da Janela (`site_3d.html`), Templates HTML Gerenciados com "Lorem Ipsum" (`templates_manager.py`) e Receitas por Link (`recipes.py`) [P1]

### TL;DR

Aprimora `site_3d.html` com preenchimento interno da página (`page_zoom`) e distância da janela (`window_distance`/`window_scale`), cria `render/templates_manager.py` (gestão de templates HTML como assets + preview "Lorem Ipsum" + animação automática de HTML cru) e cria `pipeline/recipes.py` com receitas prontas 1-clique aplicáveis individualmente a cada link no `JobManager`. Validado por `pytest tests/test_templates_recipes_and_window_v12.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/templates/site_3d.html` | Conferir layout interno `#viewport`/`#shot` e `#window` |
| LER | `src/broll_factory/render/renderer.py` | Conferir `SiteRenderConfig`, `Site3DPayload`, `render_html_template` e `render_preview_png` |
| LER | `src/broll_factory/pipeline/jobs.py` | Conferir `_run_ingest_urls` para suportar receitas individuais por link |
| EDITAR | `src/broll_factory/render/templates/site_3d.html` | Adicionar `page_zoom` (escala/crop interno da página dentro da janela eliminando margens brancas laterais) e `window_distance` (`close`/`medium`/`far`) + `window_scale` (aproximar ou distanciar a janela inteira) |
| EDITAR | `src/broll_factory/render/renderer.py` | Adicionar `WindowDistance`, `page_zoom`, `window_distance` e `window_scale` em `SiteRenderConfig` e `Site3DPayload` |
| EDITAR | `src/broll_factory/render/__init__.py` | Exportar `WindowDistance` e símbolos públicos de `templates_manager.py` |
| CRIAR | `src/broll_factory/render/templates_manager.py` | `LOREM_IPSUM_SAMPLE`, `prepare_animatable_html`, `preview_managed_template_lorem`, `render_managed_template` (suporta templates completos `__initTemplate`/`__renderFrame` e HTML livre com wrapper automático de animação!) |
| CRIAR | `src/broll_factory/pipeline/recipes.py` | `IngestRecipe`, `BUILTIN_RECIPES` (11 receitas prontas), `list_all_recipes`, `resolve_recipe`, `suggest_recipe_for_url` e `apply_recipe_to_ingest_kwargs` |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Repassar `page_zoom`/`window_distance`/`window_scale`, aceitar `recipe` opcional e incluir `suggested_recipe` em `UrlGroupItem` |
| EDITAR | `src/broll_factory/pipeline/jobs.py` | Aceitar `default_recipe: str |
| EDITAR | `src/broll_factory/pipeline/__init__.py` | Exportar `BUILTIN_RECIPES`, `IngestRecipe`, `list_all_recipes`, `resolve_recipe`, `suggest_recipe_for_url` |
| CRIAR | `tests/test_templates_recipes_and_window_v12.py` | Testes de `page_zoom`/`window_distance` em `site_3d.html`, criação + preview "Lorem Ipsum" + render animado de template HTML cru (sem `__initTemplate`) e de template completo, e job com receitas diferentes por link no mesmo lote |

**Contratos e Invariantes:**

* `src/broll_factory/render/renderer.py` + `site_3d.html`:
* `WindowDistance = Literal["close", "medium", "far"]` (`close` → escala janela `1.0` / `96vw x 94vh`; `medium` → `0.86` / `86vw x 84vh`; `far` → `0.74` / `76vw x 74vh` exibindo bastante wallpaper ao redor).
* `window_scale: float | None = Field(default=None, ge=0.55, le=1.15)` (sobrescreve o fator numérico de `window_distance` quando explicitado).
* `page_zoom: float = Field(default=1.08, ge=0.85, le=1.60)`: dentro de `#viewport`, aplica `width: (pageZoom * 100)%` centralizado (`left: -((pageZoom - 1) * 50)%`) em `#shot` (cortando suavemente as margens brancas laterais de artigos/documentações para que o conteúdo preencha muito melhor o interior da janela!).


* `src/broll_factory/render/templates_manager.py`:
* `LOREM_IPSUM_SAMPLE: dict[str, object]`: payload padrão rico (`title`, `subtitle`, `headline`, `text`, `quote`, `author`, `source_name`, `label`, `value`, `items`, `code`, `style`) com texto "Lorem Ipsum" limpo para pré-visualizar qualquer template imediatamente.
* `prepare_animatable_html(raw_html: str, output_html: Path) -> Path`:
* Se `raw_html` já define `__initTemplate` e `__renderFrame`, grava diretamente (garantindo script `_common.js` resolvido via URI local se referenciado).
* Se for HTML livre (ex.: código HTML/CSS gerado por IA ou usuário com `{{title}}`/`{{text}}` ou conteúdo estático), envolve automaticamente num harness seguro offline (`_common.js`) que injeta os dados via `textContent` nos seletores `[data-slot="..."]`, renderiza o HTML num container `#card` e implementa `__initTemplate`/`__renderFrame` com `Common.applyCardStyle` + `Common.applyWallpaper` + `Common.applyCardMotionV2`!


* `preview_managed_template_lorem(template_record, output_png, *, sample_data=None, style=None, aspect_preset="landscape_16_9", sample_t=0.5, wallpapers_dir=None) -> Path`: gera preview PNG usando `sample_data or template_record.sample_data or LOREM_IPSUM_SAMPLE`.
* `render_managed_template(template_record, output_video, *, payload=None, style=None, options=None, aspect_preset="landscape_16_9", wallpapers_dir=None, cancel_event=None) -> MediaInfo`.


* `src/broll_factory/pipeline/recipes.py`:
* `BUILTIN_RECIPES` (11 receitas prontas com 1 clique):
1. `site_elegant_3d` (Site 3D suave, janela próxima, preenchimento interno `1.08`, scroll `down` com curva `slow_fast_slow`, 8s)
2. `site_close_clean` (Site janela bem próxima sem chrome, `page_zoom=1.12`, `window_distance="close"`, 8s)
3. `site_distant_wallpaper` (Site janela distante sobre wallpaper, `window_distance="far"`, `gentle_orbit`, 8s)
4. `site_static_anchor` (Site parado focado na âncora `#:~:text=`, 5s)
5. `site_mobile_vertical` (Visão mobile `viewport_mode="mobile"` + `portrait_9_16`, 8s)
6. `site_alpha_transparent` (Site 3D com fundo transparente `.mov` para aplicar wallpaper depois)
7. `site_news_card` (Extrai apenas metadados base da notícia e gera card `news_brief` em vez da página inteira!)
8. `social_full_media` (Tweet/Instagram/Facebook: baixa imagem principal como `image` + vídeo interno + card)
9. `video_smart_slice` (YouTube/vídeo: baixa e fatia clipes automaticamente)
10. `image_only` (Salva somente a imagem como recurso `image` sem gerar vídeo)
11. `image_to_broll` (Salva a imagem como `image` E gera B-roll `video` Ken Burns vinculado por `parent_asset_id`)


* `suggest_recipe_for_url(url: str) -> str`: sugere automaticamente a melhor receita conforme o tipo da URL (`video` → `video_smart_slice`, `tweet` → `social_full_media`, `image` → `image_to_broll`, `website` → `site_elegant_3d`).
* Em `JobManager._run_ingest_urls`: resolve a receita individual `url_recipes.get(url) or default_recipe` para cada item; quando a receita for `site_news_card`, chama `extract_news_metadata_from_url` + `render_card("news_brief", ...)` preservando `source_url=url` e aplicando `infer_smart_tags`!



**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/templates/site_3d.html`, `src/broll_factory/render/renderer.py`, `src/broll_factory/render/__init__.py`, `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/pipeline/jobs.py` e `src/broll_factory/pipeline/__init__.py`.
2. Atualizar `site_3d.html` e `renderer.py` adicionando `page_zoom`, `window_distance` e `window_scale`.
3. Criar `src/broll_factory/render/templates_manager.py` e exportar em `src/broll_factory/render/__init__.py`.
4. Criar `src/broll_factory/pipeline/recipes.py`, exportar em `src/broll_factory/pipeline/__init__.py` e integrar em `ingest.py` e `jobs.py`.
5. Criar `tests/test_templates_recipes_and_window_v12.py` cobrindo: `site_3d` com `window_distance="close"` vs `"far"` e `page_zoom=1.2`, template HTML cru renderizado em PNG ("Lorem Ipsum") e MP4 animado, e `JobManager` processando 2 links com receitas diferentes (`site_news_card` no link 1 e `site_static_anchor` no link 2) no mesmo job.

**Edge Cases e Erros Previstos:**

* Template HTML enviado pelo usuário contendo `<div><h1>Exemplo</h1></div>` sem `__initTemplate` → `prepare_animatable_html` encapsula automaticamente e anima sem lançar `RenderTemplateError`.
* `url_recipes` contendo slug de receita inexistente → falhar fail-fast com `ValueError` no `submit_ingest_urls` antes de enfileirar o job.
* `page_zoom` fora de `[0.85, 1.60]` ou `window_scale` fora de `[0.55, 1.15]` → `ValidationError`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_templates_recipes_and_window_v12.py tests/test_site3d_curves_mobile_wallpaper_v11.py tests/test_dedup_mode_logs_and_antibot_v101.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 4: API REST v0.12 — Collection (Apenas Aprovados), Imagens, Labels, Tags por Tipo, Templates HTML e Receitas (`server.py`) [P1]

### TL;DR

Expõe todos os novos recursos na API FastAPI em `server.py`: upload/conversão de imagens (`POST /api/upload/image`, `POST /api/assets/{id}/generate-broll`), CRUD de Labels e vínculo em lote, gestão de Tags separada por `media_type`, CRUD/preview "Lorem Ipsum"/render de Templates HTML, CRUD de Receitas + preview de links com receita sugerida e execução com receitas individuais por link. Validado por `pytest tests/test_api_v12.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/server.py` | Mapear rotas atuais de assets, tags, upload, preview e jobs |
| LER | `src/broll_factory/render/templates_manager.py` | Confirmar assinaturas de preview/render de templates gerenciados |
| LER | `src/broll_factory/pipeline/recipes.py` | Confirmar assinaturas de `list_all_recipes`, `resolve_recipe` |
| EDITAR | `src/broll_factory/api/server.py` | Adicionar rotas de Labels, Tags por tipo, Imagens (`upload/image`, `generate-broll`), Templates HTML (`/api/templates/*`), Receitas (`/api/recipes/*`), `url_recipes`/`default_recipe` em `/api/jobs/ingest` e filtro `labels` + `media_type="image"` em `/api/assets` |
| CRIAR | `tests/test_api_v12.py` | Testes HTTP cobrindo todos os novos endpoints, separação `image` vs `video` em `generate-broll`, Labels, renomear/excluir tag por tipo, templates HTML com preview Lorem Ipsum, receitas por link e auth `401` |

**Contratos e Invariantes:**

* Todos os novos endpoints em `src/broll_factory/api/server.py` são protegidos pelo middleware `API_TOKEN`:
* **Imagens & Conversão para B-roll:**
* `POST /api/upload/image`: multipart `file`, `tags: str = ""`, `labels: str = ""`, `source_url: str = ""`, `generate_broll: bool = False`, `auto_approve: bool = False` → salva imagem original como `media_type="image"` (e opcionalmente gera B-roll `video` filho) → `201 list[AssetRecord]`.
* `POST /api/assets/{asset_id}/generate-broll` (body: `motion="zoom_in"`, `duration_sec=5.0`, `look_effect="none"`, `transition_effect="none"`, `extra_tags=[]`, `auto_approve=False`) → exige asset `image` (`400` se outro tipo, `404` se inexistente) → retorna `201 AssetRecord` (`media_type="video"`, `parent_asset_id=asset_id`, `source_url` preservado).
* `GET /media/{asset_id}` e `GET /thumbs/{asset_id}`: quando `asset.media_type == "image"`, serve o arquivo de imagem com `media_type` MIME correto (`image/png`, `image/jpeg`, `image/webp`).


* **Labels (Pastas):**
* `GET /api/labels` → `200 list[LabelRecord]`
* `POST /api/labels` (body: `name`, `color="#4f8cff"`, `description=""`, `slug=None`) → `201 LabelRecord` (`400` em duplicata/inválido)
* `PATCH /api/labels/{slug}` → `200 LabelRecord` (`404` se inexistente)
* `DELETE /api/labels/{slug}` → `200 {"deleted": True, "slug": slug}` (`404` se inexistente)
* `PUT /api/assets/{asset_id}/labels` (body: `{"labels": list[str]}`) → `200 AssetRecord`
* `POST /api/assets/batch-labels` (body: `{"asset_ids": list[int], "add_labels": list[str], "remove_labels": list[str]}`) → `200 BatchUpdateResult`


* **Tags Separadas por Tipo:**
* `GET /api/tags?media_type=video|image|sfx|music` → `200 list[{"tag": str, "count": int, "media_type": str}]`
* `POST /api/tags/rename` (body: `old_tag`, `new_tag`, `media_type: MediaType | None = None`) → `200 {"updated": int}`
* `DELETE /api/tags` (query: `tag`, `media_type: MediaType | None = None`) → `200 {"removed": int}`
* `PUT /api/assets/{asset_id}/tags` e `POST /api/assets/batch-tags`: aceitam tags limpas via `coerce_tag` (permitindo digitar livremente sem quebrar compatibilidade com tags `prefixo:slug`).


* **Collection / Busca:**
* `GET /api/assets`: aceita `labels: list[str] | None = Query(None)` (suportando `?labels=a,b` e `?labels=a&labels=b`), `media_type` (`video`, `image`, `sfx`, `music` ou vazio para busca unificada), `status`, `q`, `tags`, `orientation`, `sort_by`.


* **Templates HTML como Assets:**
* `GET /api/templates` → `200 list[HtmlTemplateRecord]` (built-in + custom).
* `POST /api/templates` (body: `name`, `html_content`, `description=""`, `sample_data={}`, `default_duration_sec=5.0`, `tags=[]`, `labels=[]`) → grava em `settings.templates_dir` e SQLite → `201 HtmlTemplateRecord`.
* `PUT /api/templates/{slug}` → atualiza HTML/metadados → `200 HtmlTemplateRecord` (`404` se inexistente).
* `DELETE /api/templates/{slug}` → `200 {"deleted": True, "slug": slug}` (`404` se inexistente).
* `POST /api/templates/{slug}/preview` (body opcional: `sample_data`, `style`, `aspect_preset`, `sample_t=0.5`) → `200 image/png` com dados "Lorem Ipsum" por padrão!
* `POST /api/templates/{slug}/render` (body: `payload`, `style`, `duration_sec=5.0`, `fps=30`, `aspect_preset`, `source_url=""`, `extra_tags=[]`, `labels=[]`, `auto_approve=False`) → renderiza vídeo, salva `source_url`, aplica `infer_smart_tags` → `201 AssetRecord`.


* **Receitas & Preview por Link:**
* `GET /api/recipes` → `200 list[IngestRecipe]` (built-in + custom).
* `POST /api/recipes` → `201 IngestRecipe` (`400` se colidir com built-in).
* `DELETE /api/recipes/{slug}` → `200 {"deleted": True, "slug": slug}` (`400` se built-in, `404` se inexistente).
* `POST /api/ingest/preview-urls`: devolve `UrlGroupingPlan` enriquecido com `suggested_recipe` em cada item + `recipes` disponíveis.
* `POST /api/jobs/ingest`: aceita `default_recipe: str | None = None`, `url_recipes: dict[str, str] | None = None` e `labels: list[str] = []`.





**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/server.py`, `src/broll_factory/render/templates_manager.py` e `src/broll_factory/pipeline/recipes.py`.
2. Atualizar `src/broll_factory/api/server.py` implementando todos os contratos acima com helpers curtos e DRY.
3. Criar `tests/test_api_v12.py` testando todos os novos endpoints, proteção `API_TOKEN`, validações fail-closed (`400`/`404`) e manutenção da imagem original após `generate-broll`.

**Edge Cases e Erros Previstos:**

* `POST /api/assets/{video_id}/generate-broll` em asset que não é `image` → HTTP `400`.
* `DELETE /api/recipes/site_elegant_3d` (receita built-in) → HTTP `400`.
* `POST /api/templates` com `html_content` vazio → HTTP `400`.
* `POST /api/jobs/ingest` com `url_recipes={"[https://a.com](https://a.com)": "receita-inexistente"}` → HTTP `400` antes de criar job.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_api_v12.py tests/test_api_and_ui_v11.py tests/test_cards_api_and_presets_v10.py tests/test_api_webui_v7.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 5: WebUI v0.12 Parte 1 — Ícone B-Roll (`favicon.svg`), Collection (Apenas Aprovados + Busca no Topo), Edição Inline/Suave no Inbox e Novo Sistema de Tags & Labels [P0]

### TL;DR

Cria o ícone SVG de Rolo de Filme com **B** na frente (`favicon.svg` + marca na sidebar), renomeia "Acervo" para **Collection** exibindo exclusivamente recursos aprovados com barra de pesquisa livre digitando no topo e abas de tipo (`Todos`, `Vídeos`, `Imagens`, `Efeitos`, `Músicas`), reformula o Inbox com edição inline completa antes de aprovar + transição de saída suave sem pulo, e substitui o editor de tags por um componente interativo de chips/autocomplete separado por tipo + gestão de **Labels** (pastas). Validado por `pytest tests/test_ui_v5.py tests/test_ui_e2e_v6.py tests/test_ui_v7_e2e.py tests/test_inbox_video_preview_e2e_v101.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/static/index.html` | Conferir estrutura atual de sidebar, `tab-inbox`, `tab-gallery` e overlays |
| LER | `src/broll_factory/api/static/styles.css` | Conferir classes existentes e estilos de cards/tags |
| LER | `src/broll_factory/api/static/app.js` | Mapear `cardFor`, `removeActive`, `galleryCard`, `loadGallery`, `tagsSave` |
| LER | `src/broll_factory/api/static/ui_helpers.js` | Conferir `openAssetDrawer`, `CmdPalette` e helpers compartilhados |
| LER | `tests/test_ui_v5.py` | Confirmar textos assercionados na sidebar (`Acervo` → atualizar teste apenas se necessário? Checar primeiro!) |
| CRIAR | `src/broll_factory/api/static/favicon.svg` | Ícone vetorial limpo e marcante: rolo de filme de cinema com perfurações/bobina + letra **B** em destaque na frente (B-Roll) |
| EDITAR | `src/broll_factory/api/static/index.html` | Referenciar `<link rel="icon" type="image/svg+xml" href="/static/favicon.svg">`, exibir ícone na `.brand` + badge `v0.12`, renomear botão/título da aba `gallery` para **Collection** (removendo status selector ou fixando `approved` com aviso claro), colocar barra de pesquisa livre `#gallery-q` no TOPO de Collection + abas de tipo (`Todos`, `Vídeos`, `Imagens`, `SFX`, `Músicas`) + barra de Labels + botão `Imagens` no Inbox + painel de gestão de Tags & Labels por tipo |
| EDITAR | `src/broll_factory/api/static/styles.css` | Estilos para `.brand-icon`, `.card.exiting-approve` / `.card.exiting-reject` (transição suave 320ms sem pulo), `.inline-edit-box`, `.tag-chip-editor` + `.tag-suggestions`, `.label-pill` (pastas coloridas) e `.collection-search-hero` |
| EDITAR | `src/broll_factory/api/static/ui_helpers.js` | Criar componente reutilizável `createTagChipEditor(opts)` (autocomplete por `media_type`, Enter/Vírgula adiciona, `×` remove), `createLabelPicker(opts)` (pills coloridas de pastas), `loadLabels()` e suporte a `media_type="image"` + botão `Gerar B-roll (Vídeo)` + Labels no `#asset-drawer` |
| EDITAR | `src/broll_factory/api/static/app.js` | Implementar edição inline direta em cada card do Inbox (título, descrição, `source_url`, tags por chips, labels), saída animada suave em `approve`/`reject`, modo `Imagens` no Inbox, Collection estritamente `status=approved` com busca live debounced (`220ms`) no topo + divisão por 4 tipos + botão `Gerar B-roll` em imagens + gestão de Labels e Tags por tipo |

**Contratos e Invariantes:**

* `src/broll_factory/api/static/favicon.svg`: SVG autônomo `viewBox="0 0 64 64"`, fundo arredondado escuro `#0f172a`, rolo de filme de cinema (círculo com perfurações radiais + ponta de película) em `#4f8cff`/`#38bdf8` com letra **"B"** bold estilizada na frente em `#ffffff`.
* **Collection (`tab-gallery`):**
* Título e botão na sidebar: **"Collection"** (`data-tab="gallery"`).
* `loadGallery()` SEMPRE envia `status=approved` (Collection mostra exclusivamente itens aprovados; itens pendentes ficam no Inbox).
* Ordem visual no topo de `#tab-gallery`:
1. Barra de pesquisa livre em destaque (`#gallery-q` + botão `Busca Semântica`), com debounce de `220ms` no evento `input` disparando `loadGallery(0)` automaticamente enquanto digita!
2. Abas de tipo de recurso (`Todos`, `Vídeos`, `Imagens`, `Efeitos (SFX)`, `Músicas (BGM)`) sincronizando `#gallery-media-type`.
3. Barra de **Labels (Pastas)** clicáveis + botão `+ Nova Label`.
4. Filtros compactos (Tag com autocomplete específico do `media_type` selecionado, Orientação, Ordenação default `newest` — "Mais novos aprovados").


* Cards de `media_type="image"` exibem `<img>` com zoom/preview + botão **"Gerar B-roll (Vídeo)"** (`POST /api/assets/{id}/generate-broll`), mantendo a imagem original em `Imagens` e criando o B-roll em `Vídeos`.


* **Inbox (`tab-inbox`):**
* 4 abas de tipo completamente separadas: `Vídeos`, `Imagens`, `Efeitos Sonoros (SFX)`, `Músicas (BGM)`.
* Cada card do Inbox exibe:
* Mídia (`<video>` com controles/web_preview, `<img>` para imagem, ou waveform+`<audio>`).
* Link de origem clicável (`source_url`) sempre visível quando presente.
* Edição inline direta no card (sem obrigar ir para o painel lateral): inputs limpos de `Título` e `Descrição` (com auto-save em `blur` ou botão `Salvar`), `createTagChipEditor` com sugestões filtradas pelo `media_type` daquele recurso e `createLabelPicker` para atribuir pastas antes de aprovar!


* **Animação sutil ao aprovar/rejeitar (`animateRemoveCard(cardEl, kind)`):**
* Em vez de destruir o DOM instantaneamente dando um "pulo", marca o card com `.exiting-approve` (borda verde + selo `"✓ Aprovado"`) ou `.exiting-reject` (borda vermelha + selo `"✗ Rejeitado"`), desliza suavemente (`opacity: 0; transform: translateX(±24px); max-height: 0; margin: 0; padding: 0` em `320ms`) e só então remove o nó e atualiza o item ativo (sem recriar os outros cards nem pular o scroll!).



* **Compatibilidade com testes existentes:**
* Ler `tests/test_ui_v5.py` no passo 1; se `test_ui_v5.py` asserta a palavra `"Acervo"`, atualizar explicitamente essa asserção em `tests/test_ui_v5.py` para `"Collection"` nesta mesma fase (já que o usuário ordenou explicitamente *"mude para Collection e nao mais acervo"*).



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/static/index.html`, `src/broll_factory/api/static/styles.css`, `src/broll_factory/api/static/ui_helpers.js`, `src/broll_factory/api/static/app.js` e `tests/test_ui_v5.py`.
2. Criar `src/broll_factory/api/static/favicon.svg`.
3. Atualizar `index.html`, `styles.css`, `ui_helpers.js` e `app.js` (zero `innerHTML`, zero CDN externa).
4. Atualizar `tests/test_ui_v5.py` trocando a verificação de texto `"Acervo"` para `"Collection"` (mantendo todas as outras asserções intactas).

**Edge Cases e Erros Previstos:**

* Usuário aprova 3 cards rapidamente com a tecla `A` durante a animação de `320ms` → ignorar cards já marcados com `dataset.exiting === "1"` ao selecionar próximo `activeAsset()` para nunca aprovar o mesmo item duas vezes.
* Usuário digita uma tag livre como `"OpenAI Mac"` e aperta Enter no `createTagChipEditor` → envia ao backend que normaliza via `coerce_tag` para `"tema:openai-mac"` e atualiza o chip sem erro frustrante.
* Usuário seleciona `Efeitos (SFX)` em Collection → autocomplete de tags mostra exclusivamente tags de `media_type="sfx"` (nunca mistura tags de vídeo/música/imagem).

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ui_v5.py tests/test_ui_e2e_v6.py tests/test_ui_v7_e2e.py tests/test_inbox_video_preview_e2e_v101.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes (incluindo suítes Playwright E2E) aprovados.

## Fase 6: WebUI v0.12 Parte 2 — Receitas 1-Clique + Preview Individual por Link, Templates HTML ("Lorem Ipsum") e E2E Completo (`html_templates.js`, `tests/test_webui_v12_e2e.py`) [P1]

### TL;DR

Adiciona na WebUI a barra de **Receitas 1-Clique** + **Preview interativo de links com seletor de receita individual por URL**, os novos controles de preenchimento interno (`page_zoom`) e distância da janela (`window_distance`), e a gestão completa de **Templates HTML** como assets (`html_templates.js` com preview "Lorem Ipsum" e animação), validando toda a experiência real em Playwright (`tests/test_webui_v12_e2e.py`).

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/static/index.html` | Conferir sub-abas de `tab-ingest` e controles de URLs |
| LER | `src/broll_factory/api/static/app.js` | Integrar barra de receitas, preview por link com seletor individual e controles `page_zoom`/`window_distance` |
| LER | `src/broll_factory/api/static/ui_helpers.js` | Reutilizar `apiFetch`, `toast`, `withLoading`, `createTagChipEditor`, `createLabelPicker` |
| CRIAR | `src/broll_factory/api/static/html_templates.js` | Módulo da sub-aba **Templates HTML** (listar/criar/editar/excluir templates como assets, preview "Lorem Ipsum" em 1 clique, customizar estilo/wallpaper e renderizar vídeo preservando `source_url`) |
| EDITAR | `src/broll_factory/api/static/index.html` | Adicionar barra de Receitas 1-clique + controles `page_zoom`/`window_distance` + tabela de preview individual por link em `subtab-urls`, botão `Upload de Imagem` em `subtab-upload`, nova sub-aba `Templates HTML` (`#subtab-templates`) e `<script src="/static/html_templates.js"></script>` |
| EDITAR | `src/broll_factory/api/static/styles.css` | Estilos para `.recipe-bar`, `.recipe-pill`, `.link-preview-row` (seletor individual por link) e `.template-grid` |
| EDITAR | `src/broll_factory/api/static/app.js` | Carregar `GET /api/recipes`, aplicar receita em 1 clique nos controles, renderizar cada link analisado com seu `<select class="link-recipe-select">` individual e enviar `url_recipes` + `default_recipe` + `page_zoom` + `window_distance` + `labels` para `POST /api/jobs/ingest` |
| CRIAR | `tests/test_webui_v12_e2e.py` | Suíte Playwright E2E completa cobrindo `favicon.svg`, **Collection** (approved-only, pesquisa live digitando, abas de 4 tipos, Image → B-roll mantendo imagem), **Inbox** (edição inline de título/tags/labels + transição suave ao aprovar), **Receitas 1-clique + seleção individual por link**, e **Templates HTML** com preview "Lorem Ipsum" + zero `pageerror` |

**Contratos e Invariantes:**

* **Receitas 1-Clique + Preview Individual por Link (`app.js` + `index.html`):**
* Carrega `GET /api/recipes` exibindo botões rápidos `.recipe-pill` (com `data-tooltip` descrevendo a receita) e um botão `Salvar configurações como receita` (`POST /api/recipes`).
* Clicar em **Analisar & Pré-visualizar Links** (`#ingest-group-btn` → `POST /api/ingest/preview-urls`) renderiza cada grupo por tipo e, dentro de cada grupo, cada link com:
* Tipo, domínio/URL truncada com tooltip completo, trecho `#:~:text=` (se houver), status (`Criar`/`Já existe`/`Duplicado`), e um `<select class="link-recipe-select" data-url="...">` pré-selecionado com `item.suggested_recipe` permitindo escolher uma receita diferente para cada link!


* Clicar em **Enfileirar Ingestão** coleta `url_recipes` de todos os `.link-recipe-select` ativos (além de `default_recipe`, `labels` selecionadas, `page_zoom` e `window_distance`) e envia em `POST /api/jobs/ingest`.


* **Templates HTML como Assets (`src/broll_factory/api/static/html_templates.js`):**
* Zero `innerHTML` (construção 100% DOM seguro).
* Permite criar/editar/excluir templates HTML (`#tpl-name`, `#tpl-description`, `#tpl-html`, `#tpl-duration`, tags e labels), carregar arquivo `.html` do disco, clicar em **Preview (Lorem Ipsum)** (`POST /api/templates/{slug}/preview`, revogando ObjectURL anterior) e clicar em **Gerar B-roll Animado** (`POST /api/templates/{slug}/render` com campo `URL de origem (source_url)` opcional sempre preservado).



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/static/index.html`, `src/broll_factory/api/static/styles.css`, `src/broll_factory/api/static/ui_helpers.js` e `src/broll_factory/api/static/app.js`.
2. Criar `src/broll_factory/api/static/html_templates.js`.
3. Atualizar `index.html`, `styles.css` e `app.js`.
4. Criar `tests/test_webui_v12_e2e.py` validando no Playwright Chromium real:
* `GET /static/favicon.svg` retorna `200 image/svg+xml` e `.brand img` carrega visível.
* Em **Collection**: somente assets `approved` aparecem; digitar no `#gallery-q` (1º controle) filtra em tempo real sem clicar botão; alternar abas `Vídeos`/`Imagens`/`SFX`/`Músicas` separa completamente; clicar `Gerar B-roll (Vídeo)` numa imagem cria novo asset `video` preservando o `image` original.
* Em **Inbox**: editar título + adicionar tag via chip + marcar uma Label diretamente no card antes de aprovar, clicar `Aprovar`, verificar classe `.exiting-approve` e persistência no SQLite.
* Em **Ingestão**: clicar `Analisar & Pré-visualizar Links` com 2 URLs, alterar a receita individual do link 2 no `<select class="link-recipe-select">`.
* Em **Templates HTML**: criar um template HTML simples (`<div><h1 data-slot="title"></h1></div>`), clicar `Preview (Lorem Ipsum)` confirmando PNG carregado e renderizar um B-roll animado.
* Varredura estática garantindo zero `innerHTML` em todos os `.js` de `api/static/` e zero CDN externa.



**Edge Cases e Erros Previstos:**

* Usuário cola 54 links e muda a receita de apenas 2 deles → os outros 52 usam sua receita sugerida/padrão sem exigir edição manual um a um.
* Preview "Lorem Ipsum" clicado múltiplas vezes seguidas em `html_templates.js` → revogar ObjectURL anterior antes de atribuir o novo.
* Erro de sintaxe ou campo vazio ao criar template HTML → exibir toast `error` claro e restaurar botão fora de `.is-loading`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_webui_v12_e2e.py tests/test_ui_v10_e2e.py tests/test_api_and_ui_v11.py tests/test_ui_v5.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes (incluindo Playwright E2E completo) aprovados.

## Fase 7: MCP Inteligente + CLI v0.12, Bump `v0.12.0`, Auditoria Final, `repomix-broll-factory-v0.12.0.md` e Release [P1]

### TL;DR

Atualiza MCP (auto-tagging inteligente em todas as ingestões, separação estrita por recurso + busca unificada `search_all_resources`, tools para Imagens, Labels, Receitas e Templates HTML) e CLI (`--recipe`, `--page-zoom`, `--window-distance`, `--label`, `ingest-image`, `labels`, `recipes`, `templates`), promove a versão para `0.12.0`, gera `repomix-broll-factory-v0.12.0.md` e conclui a release `v0.12.0`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/mcp_server.py` | Mapear tools existentes e `_tool_fn` registradas com `@tool_guard` |
| LER | `src/broll_factory/cli.py` | Mapear subcomandos e flags de `ingest` |
| LER | `pyproject.toml` | Confirmar versão atual e `[tool.setuptools.package-data]` empacotando `*.svg` e `*.js` |
| LER | `scripts/pack_repomix.py` | Confirmar geração versionada `repomix-broll-factory-v<VERSAO>.md` |
| LER | `README.md` | Conferir documentação atual |
| EDITAR | `src/broll_factory/mcp_server.py` | Aplicar `infer_smart_tags` em todas as ingestões MCP, adicionar filtro `labels` em buscas, adicionar `search_images`, `search_all_resources`, `ingest_image`, `generate_broll_from_image`, `list_labels`, `assign_labels`, `list_recipes`, `list_html_templates`, `render_html_template_broll` com `@tool_guard` |
| EDITAR | `src/broll_factory/cli.py` | Adicionar `--recipe`, `--page-zoom`, `--window-distance`, `--label` em `ingest`, e subcomandos `ingest-image`, `labels`, `recipes`, `templates` |
| CRIAR | `tests/test_cli_mcp_v12.py` | Testes das novas tools MCP (auto-tagging automático, busca separada por tipo + `search_all_resources`, Labels, `ingest_image` + `generate_broll_from_image`, `render_html_template_broll`) e novos subcomandos da CLI |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.12.0"` e garantir `api/static/*.svg` em `[tool.setuptools.package-data]` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.12.0"` |
| EDITAR | `README.md` | Documentar `v0.12.0`: separação dos 4 tipos de recurso, Collection, Labels (pastas), auto-tagging inteligente, extração social/FetchV, Templates HTML ("Lorem Ipsum") e Receitas por link |

**Contratos e Invariantes:**

* `src/broll_factory/mcp_server.py`:
* `search_broll`, `search_sfx`, `search_music` aceitam `labels: list[str] | None = None` mantendo 100% de retrocompatibilidade.
* Novas funções puras + tools MCP registradas via `tool_guard`:
* `search_images(query: str, tags=None, labels=None, limit=5, exclude_ids=None) -> list[dict[str, object]]` (busca exclusivamente `media_type="image"` aprovados).
* `search_all_resources(query: str, labels=None, limit_per_type=5) -> dict[str, object]` (retorna `{"videos": [...], "images": [...], "sfx": [...], "music": [...]}` claramente separados por tipo).
* `ingest_image(source: str, extra_tags=None, labels=None, source_url=None, generate_broll=False, auto_approve=False) -> dict[str, object]` (aplica `infer_smart_tags` e preserva `source_url`).
* `generate_broll_from_image(image_asset_id: int, motion="zoom_in", duration_sec=5.0, extra_tags=None, auto_approve=False) -> dict[str, object]`.
* `list_labels() -> list[dict[str, object]]`, `assign_labels(asset_id: int, labels: list[str]) -> dict[str, object]`.
* `list_recipes() -> list[dict[str, object]]`.
* `list_html_templates() -> list[dict[str, object]]`, `render_html_template_broll(slug: str, payload=None, source_url="", duration_sec=5.0, extra_tags=None, labels=None, auto_approve=False) -> dict[str, object]`.


* `ingest_urls`: aceita `recipe: str | None = None`, `url_recipes: dict[str, str] | None = None`, `labels: list[str] | None = None` e sempre aplica `infer_smart_tags`.


* Versão sincronizada em `pyproject.toml`, `src/broll_factory/__init__.py` e `index.html`: `"0.12.0"`.
* Repomix obrigatório com versão no nome: `repomix-broll-factory-v0.12.0.md`.

**Passos (ordem estrita):**

1. Ler `src/broll_factory/mcp_server.py`, `src/broll_factory/cli.py`, `pyproject.toml`, `src/broll_factory/__init__.py`, `scripts/pack_repomix.py`, `repomix.config.json`, `README.md` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Atualizar `src/broll_factory/mcp_server.py` e `src/broll_factory/cli.py`.
3. Criar `tests/test_cli_mcp_v12.py` cobrindo todas as novas tools MCP (incluindo auto-tagging automático e `@tool_guard`) e subcomandos da CLI.
4. Atualizar `pyproject.toml` (`0.12.0` + `*.svg` em `package-data`), `src/broll_factory/__init__.py` (`0.12.0`) e `README.md`.
5. Executar auditoria final de limpeza/DRY em `src/` e `tests/` e rodar a suíte completa `ruff check . && mypy src tests && pytest -q`.
6. Executar `python scripts/pack_repomix.py` confirmando geração de `repomix-broll-factory-v0.12.0.md` completo e livre de binários/logs/repomixes antigos.
7. Executar o fluxo de release `v0.12.0`:
* Limpar artefatos antigos de `dist/` e rodar `python -m build`.
* Validar via `zipfile` todos os novos módulos (`pipeline/tagging.py`, `pipeline/recipes.py`, `render/templates_manager.py`) e novos estáticos (`api/static/favicon.svg`, `api/static/html_templates.js`) dentro de `dist/broll_factory-0.12.0-*.whl`.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.12.0` (`git tag -a v0.12.0 -m "Release v0.12.0"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que build local e tag `v0.12.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* `pyproject.toml` sem `*.svg` em `[tool.setuptools.package-data]` → `favicon.svg` faltaria na wheel instalada; validar explicitamente no comando `zipfile` final.
* `search_images` via MCP quando existem apenas vídeos no banco → retornar `[]` (nunca misturar vídeos em resultado de imagens).
* `dist/` contendo wheels antigos (`0.11.0`) → limpar `dist/` antes de `python -m build`.
* `repomix` ou `npx` ausente no `PATH` → parar no Circuit Breaker reportando a ausência do binário.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && python scripts/pack_repomix.py && python -m build && python -c "import glob, pathlib, zipfile; from broll_factory import __version__; assert __version__ == '0.12.0'; rp = pathlib.Path(f'repomix-broll-factory-v{__version__}.md'); assert rp.exists() and rp.stat().st_size > 10000, rp; w = sorted(glob.glob(f'dist/broll_factory-{__version__}-*.whl'))[-1]; names = set(zipfile.ZipFile(w).namelist()); required = ('broll_factory/pipeline/tagging.py', 'broll_factory/pipeline/recipes.py', 'broll_factory/render/templates_manager.py', 'broll_factory/api/static/favicon.svg', 'broll_factory/api/static/html_templates.js', 'broll_factory/api/static/index.html', 'broll_factory/api/static/styles.css', 'broll_factory/api/static/app.js', 'broll_factory/api/static/ui_helpers.js', 'broll_factory/api/static/card_studio.js'); missing = [r for r in required if r not in names]; assert not missing, missing"`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada (incluindo `tests/test_webui_v12_e2e.py` e `tests/test_cli_mcp_v12.py`), `repomix-broll-factory-v0.12.0.md` gerado sem binários/logs/repomixes antigos, wheel `0.12.0` validada com `favicon.svg` e `html_templates.js`, e tag `v0.12.0` confirmada via `git tag -l v0.12.0` (quando em repositório Git).
