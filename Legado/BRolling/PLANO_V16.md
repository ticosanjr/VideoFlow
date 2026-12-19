## TL;DR

* **Objetivo:** Realinhar o `broll-factory` (`v0.12.x` → `v0.13.0`) como plataforma MCP + API + WebUI de gestão, curadoria e geração de assets separados por classe (`video`, `image`, `sfx`, `music` e templates/overlays HTML), com sublabels hierárquicas, conversão bidirecional Imagem ↔ Vídeo, auto-tagging que reutiliza tags existentes no banco, introspecção de schema de templates/cards, sugestões multi-asset para roteiro (Kdenlive), logs verbosos e redesign visual completo com ícones SVG offline, tooltips `?` universais, previews inline nos cards e propagação rápida de tags.
* **Plano:** 7 fases em ordem sequencial (`Fase 1` → `Fase 7`).
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix-broll-factory-v0.13.0.md` gerado + release `v0.13.0` concluída com PASS.

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; usar CDN externa ou `innerHTML` com dados dinâmicos; misturar classes de asset em consultas individuais.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` / `encoding="utf-8-sig"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Fundação Backend — Sublabels Hierárquicas, Extração Vídeo → Imagens, Auto-Tagging com Tags Existentes e Logs Verbosos [P0]

### TL;DR

Adiciona suporte a sublabels hierárquicas (`parent_slug`) no SQLite, implementa extração de frames de vídeos para assets `image` (`extract_frames_from_video` / `extract_images_from_video`), faz o auto-tagging reaproveitar tags já cadastradas no banco para o mesmo `media_type` e adiciona propagação de tags (`merge`/`replace`) e logs estruturados verbosos de auditoria. Validado por `pytest tests/test_foundation_v13.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/db.py` | Inspecionar tabela `labels`, `LabelRecord`, `list_assets` e `set_tags` |
| LER | `src/broll_factory/media/ffmpeg.py` | Inspecionar `extract_middle_frame` e `probe_media` |
| LER | `src/broll_factory/pipeline/tagging.py` | Inspecionar `infer_smart_tags` e `extract_content_tags` |
| LER | `src/broll_factory/pipeline/ingest.py` | Inspecionar `generate_broll_from_image`, `ingest_image_file` e chamadas a `infer_smart_tags` |
| EDITAR | `src/broll_factory/db.py` | Migrar `labels.parent_slug`, adicionar validação anti-ciclo, filtro recursivo por sublabels em `list_assets`, e método `copy_tags_between_assets(source_id, target_ids, mode, include_labels)` |
| EDITAR | `src/broll_factory/media/ffmpeg.py` | Adicionar `extract_frames_from_video(video_path, output_dir, *, count=4, timestamps=None) -> list[Path]` |
| EDITAR | `src/broll_factory/media/__init__.py` | Exportar `extract_frames_from_video` |
| EDITAR | `src/broll_factory/pipeline/tagging.py` | Adicionar `match_existing_tags(text, existing_tags)` e parâmetro `existing_tags: Sequence[str] = ()` em `infer_smart_tags` |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Adicionar `extract_images_from_video(...)`, passar tags existentes do `repo` por `media_type` para `infer_smart_tags` e emitir `log_event` verboso em cada criação/conversão |
| EDITAR | `src/broll_factory/pipeline/sfx.py` | Passar `existing_tags` de `media_type="sfx"` para `infer_smart_tags` |
| EDITAR | `src/broll_factory/pipeline/music.py` | Passar `existing_tags` de `media_type="music"` para `infer_smart_tags` |
| CRIAR | `tests/test_foundation_v13.py` | Testes de sublabels (árvore, anti-ciclo, filtro recursivo), `extract_images_from_video` (preservando vídeo original e `source_url`), `match_existing_tags` por `media_type` e `copy_tags_between_assets` (`merge` vs `replace` sem tocar `title`/`source_url`) |

**Contratos e Invariantes:**

* `src/broll_factory/db.py`:
* Migração idempotente em `init_schema()`: `ALTER TABLE labels ADD COLUMN parent_slug TEXT NULL` + `CREATE INDEX IF NOT EXISTS idx_labels_parent ON labels(parent_slug)`.
* `LabelRecord`: incluir `parent_slug: str | None = None` e `full_path: str = ""` (ex.: `"canal-paula/ia-noticias"`).
* `create_label(name, color="#4f8cff", description="", slug=None, parent_slug=None) -> LabelRecord` e `update_label(slug, ..., parent_slug=...) -> LabelRecord`:
* Se `parent_slug` informado, exige que o pai exista (`ValueError` caso contrário) e proíbe ciclos (`parent_slug == slug` ou ancestral descendente → `ValueError`).


* `delete_label(slug)`: promove filhos diretos para o `parent_slug` do excluído (ou `None`) antes de deletar, sem perder sublabels órfãs.
* `list_assets(..., labels=None, include_sublabels: bool = True)`: quando `include_sublabels=True`, filtrar por uma label pai inclui assets vinculados a ela ou a qualquer sublabel descendente.
* `copy_tags_between_assets(source_asset_id: int, target_asset_ids: Sequence[int], *, mode: Literal["merge", "replace"] = "merge", include_labels: bool = False) -> list[AssetRecord]`:
* Valida existência do `source_asset_id` (`KeyError`/`ValueError` se ausente) e ignora `source_asset_id` na lista de alvos.
* `"merge"`: união ordenada preservando tags já existentes no alvo e adicionando as novas do `source`.
* `"replace"`: substitui as tags do alvo exatamente pelas do `source`.
* **Invariante absoluto:** nunca modifica `title`, `description`, `source_url`, `canonical_url`, `parent_asset_id`, `status` ou `media_type` dos alvos.




* `src/broll_factory/media/ffmpeg.py`:
* `extract_frames_from_video(video_path: Path, output_dir: Path, *, count: int = 4, timestamps: Sequence[float] | None = None) -> list[Path]`:
* Valida `video_path.exists()` (`FileNotFoundError`), `1 <= count <= 20` (`ValueError`).
* Se `timestamps` não fornecido, distribui `count` instantes uniformemente em `[10%, 90%]` de `probe_media(video_path).duration_sec` (para vídeos muito curtos `< 0.2s`, extrai 1 frame em `0.0s`).
* Extrai cada frame como PNG atômico em `output_dir / f"frame_{i:02d}.png"` via `run_ffmpeg`.


* `src/broll_factory/pipeline/tagging.py`:
* `match_existing_tags(text: str, existing_tags: Sequence[str], *, max_matches: int = 8) -> list[str]`:
* Normaliza `text` (NFKD, sem acentos, lowercase, espaços limpos).
* Para cada tag `prefix:slug` em `existing_tags` (ignorando prefixos puramente técnicos `fmt`, `orient`, `tipo`, `uso`): converte `slug` em frase (`slug.replace("-", " ")`); se `len(phrase) >= 3` e ocorrer como fronteira de palavra (`\b...\b`) em `text`, adiciona a tag original `prefix:slug` (priorizando `ent:` antes de `tema:`/`src:`/`sfx:`/`music:`/`mood:`).
* `infer_smart_tags(..., existing_tags: Sequence[str] = ())`: mescla `match_existing_tags` (ex.: se `ent:sam-altman` já existe no banco de `video` e o título contém `"Sam Altman apresenta..."`, anexa `ent:sam-altman` automaticamente!) antes de gerar novos `tema:*`.


* `src/broll_factory/pipeline/ingest.py`:
* `extract_images_from_video(video_asset_id: int, *, count: int = 4, timestamps: Sequence[float] | None = None, extra_tags: Sequence[str] = (), labels: Sequence[str] = (), auto_approve: bool = False) -> list[AssetRecord]`:
* Exige que `video_asset_id` exista e tenha `media_type == "video"` (`ValueError` caso contrário).
* Extrai frames via `extract_frames_from_video`, ingere cada frame via `ingest_image_file` com `parent_asset_id=video_asset_id`, `source_url=video_record.source_url`, `title=f"{video_record.title} (frame {i})"`, preservando o vídeo original intacto e logando `video_frames_extracted`.





**Passos (ordem estrita):**

1. Ler `src/broll_factory/db.py`, `src/broll_factory/media/ffmpeg.py`, `src/broll_factory/pipeline/tagging.py`, `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/pipeline/sfx.py` e `src/broll_factory/pipeline/music.py`.
2. Implementar sublabels (`parent_slug`), filtro descendente e `copy_tags_between_assets` em `src/broll_factory/db.py`.
3. Implementar `extract_frames_from_video` em `src/broll_factory/media/ffmpeg.py` e exportar em `src/broll_factory/media/__init__.py`.
4. Implementar `match_existing_tags` e `existing_tags` em `src/broll_factory/pipeline/tagging.py` e conectar nos pipelines (`ingest.py`, `sfx.py`, `music.py`).
5. Implementar `extract_images_from_video` em `src/broll_factory/pipeline/ingest.py` e adicionar logs verbosos de criação/conversão.
6. Criar `tests/test_foundation_v13.py` cobrindo todos os contratos e edge cases.

**Edge Cases e Erros Previstos:**

* Criar ciclo de sublabels (`A -> B -> A`) → `ValueError("ciclo detectado em sublabels")`.
* `extract_images_from_video` chamado em asset `media_type="sfx"` ou `"image"` → `ValueError`.
* `match_existing_tags("Novo app da OpenAI", ["ent:openai", "fmt:mp4", "tema:ia"])` → retorna `["ent:openai"]` (ignora `fmt:mp4` e ignora `"ia"` de 2 letras ou que não esteja como palavra inteira).
* `copy_tags_between_assets(..., mode="replace")` → substitui tags do alvo mas preserva intactos `title`, `description` e `source_url`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_foundation_v13.py tests/test_db_v12_models.py tests/test_smart_tags_and_media_extract_v12.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: Introspecção de Schemas de Templates/Cards, Estilos Aleatórios/Multi-Estilo, YouTube Thumbnail/Embed e Sugestões de Roteiro (Kdenlive) [P1]

### TL;DR

Implementa introspecção automática de schema para todos os 13 cards e templates HTML customizados (`inspect_template_schema`), adiciona suporte a Ken Burns + wallpaper + alpha em templates HTML, cria gerador de estilos aleatórios/variantes em `recipes.py`, enriquece `DiscoveredVideo` com `video_id`/`thumbnail_url`/`embed_url` e cria `suggest_assets_for_script` retornando múltiplos candidatos separados por classe para MCP/API/Kdenlive. Validado por `pytest tests/test_schemas_youtube_script_v13.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/cards.py` | Inspecionar `CARD_REGISTRY` e modelos Pydantic dos 13 cards |
| LER | `src/broll_factory/render/templates_manager.py` | Inspecionar `prepare_animatable_html`, `LOREM_IPSUM_SAMPLE` e `render_managed_template` |
| LER | `src/broll_factory/pipeline/recipes.py` | Inspecionar `BUILTIN_RECIPES` e `apply_recipe_to_ingest_kwargs` |
| LER | `src/broll_factory/extractors/video.py` | Inspecionar `DiscoveredVideo` e `search_youtube_urls` |
| LER | `src/broll_factory/pipeline/matcher.py` | Inspecionar `ScriptCue`, `parse_srt` e `match_cues` |
| EDITAR | `src/broll_factory/render/cards.py` | Adicionar `get_card_schema(kind: CardKind) -> dict[str, object]` derivando campos, tipos, obrigatoriedade, enums, defaults e exemplo diretamente do `payload_model` Pydantic |
| EDITAR | `src/broll_factory/render/templates_manager.py` | Adicionar `inspect_html_template_schema(template_record) -> dict[str, object]` (extraindo `data-slot="..."` e `{{campo}}` do HTML + `sample_data`), suporte a `ken_burns: bool = False` no harness/render e função unificada `inspect_any_template_schema(slug_or_kind, repo=None)` |
| EDITAR | `src/broll_factory/render/__init__.py` | Exportar `get_card_schema`, `inspect_html_template_schema`, `inspect_any_template_schema` |
| EDITAR | `src/broll_factory/pipeline/recipes.py` | Adicionar `randomize_site_config(base, seed=None)`, `randomize_card_style(seed=None)` e `expand_style_variants(recipes_or_styles)` |
| EDITAR | `src/broll_factory/extractors/video.py` | Adicionar `video_id: str = ""`, `thumbnail_url: str = ""` e `embed_url: str = ""` em `DiscoveredVideo` e preencher em `search_youtube_urls` |
| EDITAR | `src/broll_factory/pipeline/matcher.py` | Adicionar `ScriptAssetSuggestion`, `CueSuggestions`, `ScriptSuggestionReport` e `suggest_assets_for_script(...)` retornando candidatos separados por classe (`videos`, `images`, `sfx`, `music`) para roteiro texto livre ou SRT |
| CRIAR | `tests/test_schemas_youtube_script_v13.py` | Testes de `get_card_schema` nos 13 cards, `inspect_html_template_schema` em HTML com `data-slot` e `{{mustache}}`, `randomize_card_style`/`randomize_site_config`, `DiscoveredVideo` com thumbnail/embed_url e `suggest_assets_for_script` em texto livre e SRT |

**Contratos e Invariantes:**

* `src/broll_factory/render/cards.py` + `templates_manager.py`:
* `get_card_schema(kind: CardKind) -> dict[str, object]` retorna:
* `{"id": kind, "category": "card", "label": info.label, "description": info.description, "default_tag": info.default_tag, "fields": [{"name": str, "type": str, "required": bool, "default": Any, "options": list[str] | None}], "example": dict, "supports": {"wallpaper": True, "alpha": True, "ken_burns": True}}`.


* `inspect_html_template_schema(template_record) -> dict[str, object]`:
* Varre `raw_html` com regex `data-slot=["']([a-zA-Z0-9_-]+)["']` e `\{\{\s*([a-zA-Z0-9_-]+)\s*\}\}` + chaves de `template_record.sample_data`.
* Retorna o mesmo formato de schema com `"category": "html_template"`, `"slug": template_record.slug`, `"fields": [...]`, `"lorem_sample": dict` (combinando `LOREM_IPSUM_SAMPLE` + `template_record.sample_data` + fallback `"Lorem Ipsum"` para slots customizados), `"supports": {"wallpaper": True, "alpha": True, "ken_burns": True}`.


* Em `templates_manager.py`: quando `payload` ou `style` pedir `ken_burns=True` (ou `motion_effect="ken_burns_subtle"`), garante `motion_effect="ken_burns_subtle"` no render sem quebrar templates existentes.


* `src/broll_factory/pipeline/recipes.py`:
* `randomize_card_style(seed: int | None = None) -> CardStyleConfig`: escolhe determinística/aleatoriamente combinação harmônica de `theme`, `accent_color`, `entry_effect`, `motion_effect`, `entry_easing`, `motion_easing` e `wallpaper` preset.
* `randomize_site_config(base: SiteRenderConfig | None = None, seed: int | None = None) -> SiteRenderConfig`: varia `camera_preset` (entre `ELEGANT_SITE_PRESETS`), `scroll_easing`, `camera_easing`, `window_distance` (`close`/`medium`), `zoom_end` (`1.04`–`1.10`) e `wallpaper` preset, preservando `dedup_mode`, `duration_sec`, `viewport_mode` e `aspect_preset` da base.


* `src/broll_factory/extractors/video.py`:
* `DiscoveredVideo`: `video_id: str = ""`, `thumbnail_url: str = ""`, `embed_url: str = ""`.
* Se `video_id` obtido do yt-dlp (`entry["id"]` ou extraído da URL), preencher `thumbnail_url = entry.get("thumbnail") or f"[https://i.ytimg.com/vi/](https://i.ytimg.com/vi/){video_id}/hqdefault.jpg"` e `embed_url = f"[https://www.youtube-nocookie.com/embed/](https://www.youtube-nocookie.com/embed/){video_id}"`.


* `src/broll_factory/pipeline/matcher.py`:
* `parse_script_or_srt(content: str, *, default_cue_sec: float = 6.0) -> list[ScriptCue]`: se contém `-->`, chama `parse_srt(content)`; senão divide texto livre por parágrafos/linhas não vazias criando cues sequenciais de `default_cue_sec` segundos!
* `suggest_assets_for_script(script_or_srt: str, repo: AssetRepository, search_engine: SemanticSearchEngine | None = None, *, max_per_class: int = 3, min_score: float = 0.15, labels: Sequence[str] | None = None) -> ScriptSuggestionReport`:
* Para cada cue, busca separadamente em cada classe (`video`, `image`, `sfx`, `music`, sempre `status="approved"`, respeitando `labels` quando informado) e retorna até `max_per_class` sugestões por classe com `asset_id`, `media_type`, `title`, `file_path`, `duration_sec`, `source_url`, `tags`, `labels`, `score` e `reason`.





**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/cards.py`, `src/broll_factory/render/templates_manager.py`, `src/broll_factory/render/__init__.py`, `src/broll_factory/pipeline/recipes.py`, `src/broll_factory/extractors/video.py` e `src/broll_factory/pipeline/matcher.py`.
2. Implementar `get_card_schema`, `inspect_html_template_schema`, `inspect_any_template_schema` e suporte explícito a `ken_burns` em `cards.py` e `templates_manager.py`, exportando em `render/__init__.py`.
3. Implementar `randomize_card_style` e `randomize_site_config` em `src/broll_factory/pipeline/recipes.py`.
4. Atualizar `DiscoveredVideo` e `search_youtube_urls` em `src/broll_factory/extractors/video.py`.
5. Implementar `parse_script_or_srt` e `suggest_assets_for_script` em `src/broll_factory/pipeline/matcher.py`.
6. Criar `tests/test_schemas_youtube_script_v13.py` validando todos os contratos.

**Edge Cases e Erros Previstos:**

* Template HTML customizado com `<span data-slot="preco"></span>` e `{{produto}}` sem `sample_data` → `inspect_html_template_schema` descobre ambos os campos (`preco`, `produto`) e preenche `"Lorem Ipsum"` em `lorem_sample`.
* `suggest_assets_for_script` com roteiro em texto corrido (sem timestamps SRT) e banco contendo vídeos + imagens + SFX + músicas → gera cues automáticos e retorna sugestões estritamente separadas em `cue.videos`, `cue.images`, `cue.sfx`, `cue.music`.
* `suggest_assets_for_script` com string vazia → `ValueError`.
* `randomize_site_config(base, seed=42)` chamado 2 vezes → determinístico com mesma seed, diferente com seeds distintas.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_schemas_youtube_script_v13.py tests/test_templates_recipes_and_window_v12.py tests/test_matcher_and_export.py tests/test_extractors.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: API REST v0.13 — Sublabels, Vídeo → Imagens, Propagar Tags, Schemas de Templates, Multi-Estilo, Rejeição Automática e Sugestões de Roteiro [P1]

### TL;DR

Expõe todos os novos contratos na API FastAPI (`server.py`) e no `JobManager` (`jobs.py`), incluindo sublabels (`parent_slug`), extração de frames `POST /api/assets/{id}/extract-images`, `POST /api/assets/copy-tags`, rejeição com deleção automática + logs verbosos, endpoints de schema de templates/cards, geração multi-estilo/aleatória no job de ingestão e `POST /api/script/suggest-assets`. Validado por `pytest tests/test_api_v13.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/server.py` | Mapear rotas atuais de assets, labels, templates, jobs e script |
| LER | `src/broll_factory/pipeline/jobs.py` | Integrar `style_variants` e `randomize_styles` em `submit_ingest_urls` / `_run_ingest_urls` |
| EDITAR | `src/broll_factory/pipeline/jobs.py` | Aceitar `style_variants: Sequence[str] = ()` e `randomize_styles: bool = False` (gerando variações de estilo ou estilo aleatório por URL no lote) + logs verbosos de resultado por item |
| EDITAR | `src/broll_factory/api/server.py` | Adicionar `parent_slug` em `/api/labels`, `POST /api/assets/{id}/extract-images`, `POST /api/assets/copy-tags`, default `delete_file: bool = True` em `POST /api/assets/{id}/reject` + logs verbosos em approve/reject/tags/labels, `GET /api/templates/catalog`, `GET /api/templates/{slug}/schema`, `GET /api/cards/{kind}/schema`, `POST /api/script/suggest-assets` e `style_variants`/`randomize_styles` em `/api/jobs/ingest` |
| CRIAR | `tests/test_api_v13.py` | Testes HTTP de todos os novos endpoints, logs verbosos gravados no `LogStore` em approve/reject/copy-tags, auth `401` e multi-estilo/aleatório em `/api/jobs/ingest` |

**Contratos e Invariantes:**

* `src/broll_factory/api/server.py` (todos protegidos por `API_TOKEN`):
* **Sublabels**: `POST /api/labels` e `PATCH /api/labels/{slug}` aceitam `parent_slug: str | None = None`; `GET /api/labels` retorna cada label com `parent_slug`, `full_path` e `asset_count`; `GET /api/assets` aceita `include_sublabels: bool = True`.
* **Curadoria & Logs Verbosos**:
* `POST /api/assets/{asset_id}/approve`: emite `log_event("INFO", "curation", "asset_approved", ..., details={"asset_id": id, "media_type": ..., "title": ..., "tags": ..., "labels": ...})`.
* `POST /api/assets/{asset_id}/reject`: muda default para `delete_file: bool = True` (ainda aceita `?delete_file=false` caso algum caller legado passe explicitamente); quando `delete_file=True`, apaga arquivos master, thumbnail e proxy `preview_v2_*` e emite `log_event("INFO", "curation", "asset_rejected_deleted", ..., details={"asset_id": id, "media_type": ..., "title": ..., "deleted_files": True})`.
* `PUT /api/assets/{asset_id}/tags` e `PUT /api/assets/{asset_id}/labels`: emitem `log_event("INFO", "curation", "asset_tags_updated" / "asset_labels_updated", ...)`.


* **Propagar Tags**:
* `POST /api/assets/copy-tags` (body: `source_asset_id: int`, `target_asset_ids: list[int]`, `mode: Literal["merge", "replace"] = "merge"`, `include_labels: bool = False`) → `200 {"updated": list[AssetRecord], "mode": str}` + `log_event("INFO", "curation", "asset_tags_copied", ...)`.


* **Vídeo → Imagens**:
* `POST /api/assets/{asset_id}/extract-images` (body: `count: int = 4`, `timestamps: list[float] | None = None`, `extra_tags: list[str] = []`, `labels: list[str] = []`, `auto_approve: bool = False`) → `201 list[AssetRecord]` (`400` se não for `video`, `404` se inexistente).


* **Introspecção de Templates & Cards**:
* `GET /api/templates/catalog` → `200 {"cards": [...], "html_templates": [...]}` (cada entrada contendo `id`/`slug`, `label`/`name`, `description`, `schema`, `supports`).
* `GET /api/templates/{slug}/schema` → `200 dict` (`404` se inexistente).
* `GET /api/cards/{kind}/schema` → `200 dict` (`404` se `kind` desconhecido).


* **Roteiro & Sugestões**:
* `POST /api/script/suggest-assets` (body: `script_content: str`, `max_per_class: int = 3`, `min_score: float = 0.15`, `labels: list[str] = []`) → `200 ScriptSuggestionReport`.


* **Ingestão Multi-Estilo / Aleatório**:
* `POST /api/jobs/ingest`: aceita `style_variants: list[str] = []` (lista de slugs de receitas/estilos a rodar para cada URL aplicável) e `randomize_styles: bool = False` (aplica `randomize_site_config` por URL usando seed determinística).


* Verificar testes existentes que chamam `POST /api/assets/{id}/reject` sem query esperando manter o arquivo no disco; se algum teste legado em `tests/test_api_webui_v7.py` ou `tests/test_api_v*.py` testar `reject` esperando arquivo preservado, passar explicitamente `?delete_file=false` naquele teste específico ou alinhar conforme a nova regra de negócio!



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/server.py`, `src/broll_factory/pipeline/jobs.py` e checar testes que chamam `/reject` (`grep` em `tests/`).
2. Atualizar `src/broll_factory/pipeline/jobs.py` com `style_variants` e `randomize_styles`.
3. Atualizar `src/broll_factory/api/server.py` com todos os endpoints e logs verbosos de curadoria.
4. Criar `tests/test_api_v13.py` validando todos os novos endpoints, logs no `LogStore` e auth `401`.

**Edge Cases e Erros Previstos:**

* `POST /api/assets/{image_id}/extract-images` em asset `image` → HTTP `400`.
* `POST /api/assets/copy-tags` com `source_asset_id` inexistente → HTTP `404`; com `target_asset_ids=[]` → HTTP `400`.
* `GET /api/cards/invalido/schema` → HTTP `404`.
* `POST /api/jobs/ingest` com `style_variants=["site_elegant_3d", "site_distant_wallpaper"]` para 1 URL → total do job = 2 e gera 2 B-rolls distintos da mesma URL com estilos diferentes.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_api_v13.py tests/test_api_v12.py tests/test_api_and_ui_v11.py tests/test_api_webui_v7.py tests/test_jobs_and_batch_api.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 4: Redesign Visual v0.13 — Ícones SVG Offline (`icons.js`), Tooltips/Ajuda Universais (`?`), Navegação Limpa e Componente Unificado de Card (`styles.css`, `index.html`, `ui_helpers.js`) [P0]

### TL;DR

Reconstrói a base visual e a arquitetura de componentes da WebUI: cria biblioteca de ícones SVG inline offline (`icons.js`), adiciona sistema universal de ajuda/tooltips `?` clicáveis e por hover em toda a interface, reorganiza a sidebar em 7 áreas claras (renomeando Inbox → **Curadoria**, removendo admin de tags de Collection para **Preferências & Taxonomia**, e renomeando Roteiro → **Roteiro & Sugestões** para Kdenlive) e implementa o componente `renderAssetCard` grande e responsivo com preview inline, acordeão de detalhes, painel clicável de tags, sublabels e propagação de tags. Validado por `pytest tests/test_ui_v5.py tests/test_ui_design_v13.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/static/index.html` | Mapear todos os IDs e seções existentes |
| LER | `src/broll_factory/api/static/styles.css` | Mapear tokens CSS e estilos atuais |
| LER | `src/broll_factory/api/static/ui_helpers.js` | Mapear `createTagChipEditor`, `createLabelPicker`, `openAssetDrawer` |
| LER | `tests/test_ui_v5.py` | Verificar marcadores HTML assercionados pela suíte legada |
| CRIAR | `src/broll_factory/api/static/icons.js` | Biblioteca offline `window.__BrollIcons` com ícones SVG limpos (`icon(name, size)`) para navegação, tipos de mídia, ações, labels, ajuda `?` e aleatorizar |
| EDITAR | `src/broll_factory/api/static/styles.css` | Novo design system studio moderno: maior contraste, tipografia hierárquica, grid responsivo de cards grandes (`minmax(360px, 1fr)` em Curadoria e `minmax(340px, 1fr)` em Collection), acordeão `<details class="card-details">`, painel clicável de tags `.tag-quick-panel`, árvore de labels/sublabels `.label-tree`, popover de ajuda `.help-popover` e ícones alinhados |
| EDITAR | `src/broll_factory/api/static/index.html` | Reestruturar sidebar com ícones SVG + badge `v0.13`, renomear **Inbox** → **Curadoria**, **Roteiro & FCPXML** → **Roteiro & Sugestões (Kdenlive)**, criar aba **Preferências & Taxonomia** (`#tab-preferences`), remover admin de tags/renomeio de Collection, remover caixa separada de áudio preview, adicionar ícones `?` + `data-tooltip` explicativos em todos os títulos, seções e campos, e carregar `<script src="/static/icons.js"></script>` + `<script src="/static/curation_ui.js"></script>` |
| EDITAR | `src/broll_factory/api/static/ui_helpers.js` | Adicionar `bindHelpPopovers()` (abre explicação detalhada ao clicar ou passar o mouse em `?` e títulos com `data-tooltip`), `renderLabelTree(...)` (sublinks hierárquicos de Labels/Sublabels) e `createQuickTagPanel(mediaType, currentTags, onToggle)` (painel clicável com filtros de categoria + tags correlatas daquele `media_type`) |
| CRIAR | `tests/test_ui_design_v13.py` | Testes estáticos e DOM comprovando: zero `innerHTML`/CDN externa, ícones SVG em todas as abas, cobertura de tooltips `?` em todas as 7 abas, renomeação **Curadoria** / **Collection** / **Preferências & Taxonomia** / **Roteiro & Sugestões**, ausência de botão "Visualizar" nos cards e ausência de renomeio de tags em Collection |

**Contratos e Invariantes:**

* `src/broll_factory/api/static/icons.js`:
* Expõe `window.__BrollIcons = { svg(name, size) }` usando exclusivamente `document.createElementNS("[http://www.w3.org/2000/svg](http://www.w3.org/2000/svg)", ...)` (ZERO `innerHTML`!).
* Ícones obrigatórios: `curadoria`, `collection`, `ingest`, `entities`, `script`, `preferences`, `system`, `video`, `image`, `sfx`, `music`, `template`, `tag`, `folder`, `sub_folder`, `approve`, `reject`, `copy_tags`, `merge`, `replace`, `dice`, `upload`, `link`, `help`, `play`, `download`, `copy`, `kdenlive`, `chevron`.


* Layout responsivo de cards (`src/broll_factory/api/static/styles.css`):
* `#queue` (Curadoria): `display: grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap: 18px; align-items: start;` (1 coluna em telas < 800px, 2–3 colunas grandes em telas médias/grandes; nunca esmaga o card!).
* `#gallery-grid` (Collection): `display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 18px; align-items: start;`.
* Mídia dentro dos cards: `<video>` com `aspect-ratio: 16 / 9; min-height: 210px`, `<img>` com `max-height: 260px; width: 100%; object-fit: contain; background: #000`, áudio com waveform + `<audio controls>` completo diretamente no card.


* Ajuda universal (`index.html` + `ui_helpers.js`):
* Todo cabeçalho de seção, campo de formulário e botão principal possui `data-tooltip="..."` E/OU `<button type="button" class="help-tip" data-help="..." aria-label="Ajuda">?</button>`.
* Clicar em `.help-tip` abre um `.help-popover` legível e acessível (fechado em `Escape` ou clique fora) sem bloquear o formulário.


* Sidebar (7 abas limpas com ícones SVG):
1. `Curadoria` (`data-tab="inbox"`, mantendo o ID `tab-inbox` e `#queue` para retrocompatibilidade de atalhos/APIs, exibindo texto `"Curadoria"`!)
2. `Collection` (`data-tab="gallery"`, `#tab-gallery`, somente aprovados, com sublinks de Labels/Sublabels e abas por tipo de asset)
3. `Criação & Ingestão` (`data-tab="ingest"`, `#tab-ingest`)
4. `Entidades & YouTube` (`data-tab="entities"`, `#tab-entities`)
5. `Roteiro & Sugestões` (`data-tab="script"`, `#tab-script`, focado em Kdenlive + saída MCP/API, sem FCPXML na interface)
6. `Preferências & Taxonomia` (`data-tab="preferences"`, `#tab-preferences`: gestão de Tags por tipo, gestão de Labels/Sublabels e biblioteca de Wallpapers)
7. `Diagnóstico & Logs` (`data-tab="system"`, `#tab-system`)


* Atualizar `tests/test_ui_v5.py` caso alguma asserção verifique os textos antigos (`"Inbox"` ou `"FCPXML"`) na sidebar/títulos, preservando todas as demais verificações estruturais.

**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/static/index.html`, `src/broll_factory/api/static/styles.css`, `src/broll_factory/api/static/ui_helpers.js` e `tests/test_ui_v5.py`.
2. Criar `src/broll_factory/api/static/icons.js` (100% `createElementNS`, zero `innerHTML`).
3. Refatorar `src/broll_factory/api/static/styles.css` e `src/broll_factory/api/static/index.html` com o novo design system, 7 abas limpas, cards grandes responsivos, acordeões e ajuda `?` universal.
4. Estender `src/broll_factory/api/static/ui_helpers.js` com `bindHelpPopovers`, `renderLabelTree` e `createQuickTagPanel`.
5. Atualizar `tests/test_ui_v5.py` se necessário e criar `tests/test_ui_design_v13.py`.

**Edge Cases e Erros Previstos:**

* Tooltip `.help-tip` próximo à borda direita da tela → posicionar `.help-popover` clampado dentro de `window.innerWidth` para nunca cortar texto fora da viewport.
* `<details class="card-details">` dentro de card com atalhos de teclado (`A`/`D`/`J`/`K`) → clicar no `<summary>` abre/fecha suavemente sem disparar seleção/aprovação acidental.
* Tela estreita (`width: 640px`) → `minmax(min(360px, 100%), 1fr)` evita overflow horizontal.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ui_design_v13.py tests/test_ui_v5.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 5: WebUI v0.13 Parte 2 — Curadoria, Collection (Sublinks de Labels/Sublabels + Abas por Classe), Preferências & Taxonomia, Entidades/YouTube e Roteiro (Kdenlive) [P0]

### TL;DR

Implementa o motor modular de cards de curadoria (`curation_ui.js`) compartilhado entre **Curadoria** e **Collection** (preview inline para todos os tipos, sem botão Visualizar, rejeitar=apagar automático, acordeão de detalhes, painel clicável de tags, sublabels, propagação de tags `Mesclar`/`Substituir` e conversão Vídeo ↔ Imagem), sublinks hierárquicos de Labels/Sublabels em Collection com preservação de busca entre abas, **Preferências & Taxonomia**, **Entidades & YouTube** com thumbnail + preview embed sob demanda e **Roteiro & Sugestões** para Kdenlive. Validado por `pytest tests/test_webui_curation_collection_v13.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/static/app.js` | Mapear lógica atual de Inbox, Collection, Entidades, Roteiro e Sistema |
| LER | `src/broll_factory/api/static/ui_helpers.js` | Reutilizar `createTagChipEditor`, `createQuickTagPanel`, `createLabelPicker`, `renderLabelTree` |
| LER | `src/broll_factory/api/static/icons.js` | Aplicar ícones SVG em todos os cards e controles |
| CRIAR | `src/broll_factory/api/static/curation_ui.js` | Componente compartilhado `window.__BrollCuration` com `createAssetCard(asset, opts)` (Curadoria + Collection), fluxo `Propagar Tags` (`Mesclar`/`Substituir`), conversão `Gerar B-roll` / `Extrair Imagens`, e painel de Preferências & Taxonomia |
| EDITAR | `src/broll_factory/api/static/app.js` | Integrar `window.__BrollCuration` em Curadoria e Collection (abas de 4 classes individuais preservando busca/label, sublinks de Labels/Sublabels, rejeitar+apagar automático na Curadoria), atualizar Entidades/YouTube com thumbnail + embed sob demanda e Roteiro com `/api/script/suggest-assets` (Kdenlive + JSON MCP) |
| CRIAR | `tests/test_webui_curation_collection_v13.py` | Suíte Playwright E2E testando Curadoria (card grande com preview inline, sem botão Visualizar, acordeão, clique em tag do painel, Propagar Tags `Mesclar` e `Substituir` preservando título/origem, Rejeitar apagando do banco/disco), Collection (sublinks de Label/Sublabel, troca entre abas de classe mantendo busca, curadoria completa inline, Vídeo → Imagens), Preferências & Taxonomia, Entidades com thumbnail e Roteiro multi-asset |

**Contratos e Invariantes:**

* `src/broll_factory/api/static/curation_ui.js` (`window.__BrollCuration.createAssetCard(asset, opts)`):
* Usado tanto em **Curadoria** (`mode: "curation"`) quanto em **Collection** (`mode: "collection"`):
* **Mídia inline**:
* `video`: `<video controls preload="metadata" muted loop playsinline src="/media/{id}?web_preview=1" poster="/thumbs/{id}">` (com fallback de erro legível).
* `image`: `<img src="/media/{id}">` clicável para ampliar em tela se desejado.
* `sfx`/`music`: `<img class="waveform" src="/thumbs/{id}">` + `<audio controls preload="metadata" src="/media/{id}">` diretamente no card (sem player externo!).
* **Sem botão "Visualizar"**: a visualização acontece ali no card.
* **Cabeçalho & Edição Rápida**: input de Título, chips de Tags (`createTagChipEditor`) + botão `Tags sugeridas` abrindo `createQuickTagPanel(asset.media_type, ...)` para clicar e marcar/desmarcar tags daquele tipo com 1 clique + `createLabelPicker` com Labels e Sublabels.
* **Propagar Tags**: menu/botões rápidos no card:
* Em Curadoria: `Aplicar no próximo (Mesclar)` e `Aplicar no próximo (Substituir)` + `Aplicar nos selecionados`.
* Em Collection: `Copiar tags para selecionados (Mesclar)` e `(Substituir)`.
* Chama `POST /api/assets/copy-tags` — nunca sobrescreve título, descrição ou `source_url`.
* **Acordeão `<details class="card-details">`**: contém Descrição editável, link clicável `source_url`, dimensões/duração/BPM/LUFS/alpha, `Copiar caminho (Kdenlive)`, `Baixar master`, e ações de conversão (`Gerar B-roll (Vídeo)` para `image`, `Extrair Imagens` para `video`, `Aplicar Wallpaper` para `video` com alpha).
* **Ações principais**:
* Em Curadoria: `Aprovar (A)` (saída suave `.exiting-approve` → move para Collection) e `Rejeitar (D)` (chama `POST /api/assets/{id}/reject?delete_file=true`, saída suave `.exiting-reject`, apaga arquivo e nunca entra em Collection!).
* Em Collection: `Detalhes`, `Voltar para Curadoria` (`status="inbox"`) e `Excluir` (com confirmação).






* **Collection (`app.js`)**:
* Sidebar/topo com sublinks clicáveis de **Labels e Sublabels** (`renderLabelTree`) + botão `+ Nova Label / Sublabel` (permitindo escolher label pai).
* 4 abas individuais de classe (`Vídeos`, `Imagens`, `Efeitos`, `Músicas`): ao trocar de aba, mantém intactos o texto de `#gallery-q` e a label/sublabel selecionada, disparando busca específica para aquela classe!
* Nenhum controle de renomeio/exclusão global de tags dentro de Collection (ficam em **Preferências & Taxonomia**).


* **Entidades & YouTube (`app.js`)**:
* Cada item retornado por `/api/discover` mostra `<img class="yt-thumb" src="video.thumbnail_url">`, título, canal, duração, botão `Assistir Preview` (ao clicar, injeta `<iframe src="video.embed_url" allow="autoplay; encrypted-media" allowfullscreen>`) e botão `Fatiar para Entidade`.
* **Roteiro & Sugestões (`app.js`)**:
* Chama `POST /api/script/suggest-assets` e exibe por trecho do roteiro abas/grupos separados (`Vídeos`, `Imagens`, `SFX`, `Músicas`) com preview inline + botão `Copiar caminho (Kdenlive)` + botão `Copiar JSON (MCP/API)` (sem FCPXML).



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/static/app.js`, `src/broll_factory/api/static/ui_helpers.js`, `src/broll_factory/api/static/icons.js` e `src/broll_factory/api/static/index.html`.
2. Criar `src/broll_factory/api/static/curation_ui.js`.
3. Atualizar `src/broll_factory/api/static/app.js` integrando Curadoria, Collection (sublinks + abas individuais preservando busca), Preferências & Taxonomia, Entidades/YouTube com thumbnail/embed e Roteiro & Sugestões (Kdenlive).
4. Atualizar testes Playwright legados (`tests/test_ui_e2e_v6.py`, `tests/test_ui_v7_e2e.py`, `tests/test_inbox_video_preview_e2e_v101.py`, `tests/test_webui_v12_e2e.py`) apenas nas asserções impactadas pela nova UX (ex.: ausência do botão "Visualizar", rejeitar com deleção automática, admin de tags movido para `#tab-preferences`, remoção de FCPXML da UI).
5. Criar `tests/test_webui_curation_collection_v13.py` validando todo o fluxo no Playwright Chromium real.

**Edge Cases e Erros Previstos:**

* Trocar de `Vídeos` para `Imagens` em Collection com `"skydive"` digitado e label `canal-paula` ativa → mantém `"skydive"` e `canal-paula`, busca apenas `media_type=image`.
* `Aplicar no próximo` no último card da fila de Curadoria → exibe toast `info` claro (`"Não há próximo item na fila."`) sem erro.
* Rejeitar um card na Curadoria → arquivo removido do disco, `GET /api/assets?status=approved` nunca retorna o asset rejeitado, log `asset_rejected_deleted` gravado.
* Clicar `Assistir Preview` no 2º resultado do YouTube → fecha o `<iframe>` do 1º resultado para não tocar dois vídeos ao mesmo tempo.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_webui_curation_collection_v13.py tests/test_ui_v5.py tests/test_ui_e2e_v6.py tests/test_ui_v7_e2e.py tests/test_inbox_video_preview_e2e_v101.py tests/test_webui_v12_e2e.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes (incluindo Playwright E2E) aprovados.

## Fase 6: WebUI v0.13 Parte 3 — Criação & Ingestão Multi-Estilo/Aleatório, Auto-Preview Instantâneo em Cards & Templates HTML e Logs Verbosos [P1]

### TL;DR

Atualiza a experiência de Criação & Ingestão (seleção de múltiplos estilos/receitas e aleatorização por recurso), implementa auto-preview automático imediato ao selecionar qualquer Card ou Template HTML (usando dados fictícios ou já preenchidos + schema visual + background/Ken Burns/alpha) e aprimora o visualizador de Logs Verbosos em Diagnóstico. Validado por `pytest tests/test_webui_studio_ingest_v13_e2e.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/static/card_studio.js` | Mapear `setActiveKind`, `previewBtn`, `collectPayload` e `collectStyle` |
| LER | `src/broll_factory/api/static/html_templates.js` | Mapear seleção de template, `previewBtn` e `renderBtn` |
| LER | `src/broll_factory/api/static/app.js` | Mapear `#ingest-btn`, barra de receitas e `loadLogs` |
| EDITAR | `src/broll_factory/api/static/card_studio.js` | Disparar auto-preview imediato (via `AbortController` + debounce `300ms`) ao selecionar qualquer um dos 13 cards usando exemplo fictício (quando vazio) ou dados digitados; adicionar botão `Estilo Aleatório` (ícone dado), controle de `Ken Burns` / `Wallpaper` / `Transparência` e tooltips nos campos derivados de `/api/cards/{kind}/schema` |
| EDITAR | `src/broll_factory/api/static/html_templates.js` | Disparar auto-preview automático imediato ao selecionar qualquer template HTML (com Lorem Ipsum ou dados preenchidos), renderizar formulário dinâmico a partir de `GET /api/templates/{slug}/schema`, adicionar controles de `Wallpaper` / `Ken Burns` / `Transparência` e botão `+ Novo Template HTML` claro |
| EDITAR | `src/broll_factory/api/static/app.js` | Adicionar seleção de múltiplos estilos (`style_variants`) + checkbox `Aleatorizar estilos por recurso` (`randomize_styles`) na Ingestão de URLs, e enriquecer o visualizador de logs com filtro por categoria (`curation`, `ingest`, `renderer`, `web`, `jobs`) e detalhes JSON expansíveis |
| CRIAR | `tests/test_webui_studio_ingest_v13_e2e.py` | Teste Playwright E2E comprovando: ao clicar em um Card no Estúdio o preview PNG carrega automaticamente SEM clicar "Preview"; ao selecionar um Template HTML o preview Lorem Ipsum carrega automaticamente e exibe os campos do schema; botão `Estilo Aleatório` altera controles; ingestão com `randomize_styles` e `style_variants` envia payload correto; visualizador de logs exibe eventos `asset_approved` / `asset_rejected_deleted` |

**Contratos e Invariantes:**

* Auto-preview em `card_studio.js` e `html_templates.js`:
* Usa `AbortController` para cancelar preview em voo se o usuário trocar rapidamente de card/template (sem race condition nem imagens trocadas!).
* Em `card_studio.js`: ao chamar `setActiveKind(kind)`, se os campos do novo card estiverem vazios, usa `card.example` para o preview automático (exibindo badge discreto `"Preview com dados de exemplo"`) e, assim que o usuário edita qualquer campo/estilo, agenda preview com debounce `450ms` usando os dados reais digitados.
* Em `html_templates.js`: ao selecionar qualquer template da lista, chama `GET /api/templates/{slug}/schema` (preenchendo campos dinâmicos legíveis com tooltips) E dispara imediatamente `POST /api/templates/{slug}/preview` exibindo o PNG com Lorem Ipsum (ou com os valores preenchidos nos campos).


* Criação & Ingestão (`app.js`):
* Multi-estilo: usuário pode marcar 2+ receitas (ex.: `site_elegant_3d` + `site_distant_wallpaper`) ou ativar `Aleatorizar estilos por recurso` (`randomize_styles: true`) com botão visual de dado.


* Diagnóstico & Logs (`app.js`):
* Filtro por logger (`Todos`, `Curadoria`, `Ingestão`, `Jobs`, `Render`, `Web`) + linha expansível (`<details>`) mostrando `details` completo de cada evento sem poluir a visão resumida.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/static/card_studio.js`, `src/broll_factory/api/static/html_templates.js` e `src/broll_factory/api/static/app.js`.
2. Atualizar `card_studio.js` com auto-preview imediato (`AbortController`), botão `Estilo Aleatório`, schema tooltips e controles de Wallpaper/Ken Burns/Alpha.
3. Atualizar `html_templates.js` com auto-preview imediato, campos dinâmicos vindos de `/api/templates/{slug}/schema` e controles de Wallpaper/Ken Burns/Alpha.
4. Atualizar `app.js` com `style_variants`, `randomize_styles` e visualizador de logs verboso com filtros por categoria.
5. Criar `tests/test_webui_studio_ingest_v13_e2e.py` e rodar as suítes Playwright completas.

**Edge Cases e Erros Previstos:**

* Usuário clica em 4 cards seguidos em menos de 1 segundo → `AbortController` aborta as 3 requisições anteriores e exibe somente o preview do 4º card sem toast de erro para `AbortError`.
* Template HTML recém-criado com `{{titulo}}` e `data-slot="subtitulo"` selecionado na lista → gera automaticamente 2 inputs (`titulo`, `subtitulo`) e carrega preview Lorem Ipsum imediatamente.
* Erro real de validação no formulário durante auto-preview debounced → mostra mensagem discreta no rodapé do preview sem spammar toasts a cada tecla digitada.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_webui_studio_ingest_v13_e2e.py tests/test_webui_fixes_v121.py tests/test_ui_v10_e2e.py tests/test_webui_v12_e2e.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 7: MCP v0.13 (Classes Separadas + Introspecção + Vídeo ↔ Imagem + Roteiro), CLI, Bump `v0.13.0`, `repomix` e Release [P1]

### TL;DR

Atualiza o servidor MCP e a CLI com separação estrita por classe de asset, introspecção de schemas de templates/cards (`inspect_template_schema`, `list_available_templates`), `extract_images_from_video`, `create_label` com sublabels, `copy_tags_between_assets` e `suggest_assets_for_script` (Kdenlive), promove a versão para `0.13.0`, gera `repomix-broll-factory-v0.13.0.md` e conclui a release `v0.13.0`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/mcp_server.py` | Mapear todas as tools MCP atuais e `@tool_guard` |
| LER | `src/broll_factory/cli.py` | Mapear subcomandos atuais da CLI |
| LER | `pyproject.toml` | Confirmar versão atual e `[tool.setuptools.package-data]` |
| LER | `scripts/pack_repomix.py` | Confirmar geração de `repomix-broll-factory-v<VERSAO>.md` |
| LER | `README.md` | Conferir documentação atual |
| EDITAR | `src/broll_factory/mcp_server.py` | Garantir separação estrita por classe nas tools de busca (`search_broll`=só `video`, `search_images`=só `image`, `search_sfx`=só `sfx`, `search_music`=só `music`), adicionar `inspect_template_schema`, `list_available_templates`, `extract_images_from_video`, `create_label`, `copy_tags_between_assets`, `suggest_assets_for_script`, e `style_variants`/`randomize_styles` em `ingest_urls` |
| EDITAR | `src/broll_factory/cli.py` | Adicionar subcomandos `extract-images`, `inspect-template`, `suggest-script`, `--parent` em `labels`, e `--style-variant`/`--randomize-styles` em `ingest` |
| CRIAR | `tests/test_mcp_cli_v13.py` | Testes de todas as novas tools MCP (garantindo isolamento estrito por `media_type`, introspecção de schema antes de render, auto-tagging reaproveitando tags existentes, extração vídeo→imagens, sublabels, propagação de tags e sugestões de roteiro) e dos novos subcomandos CLI |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.13.0"` e garantir `icons.js` e `curation_ui.js` cobertos por `api/static/*.js` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.13.0"` |
| EDITAR | `src/broll_factory/api/static/index.html` | Confirmar badge visual `v0.13.0` |
| EDITAR | `README.md` | Documentar a arquitetura realinhada da `v0.13.0` (classes separadas, Curadoria, Collection com Sublabels, Vídeo↔Imagem, Introspecção de Templates HTML, Roteiro para Kdenlive/MCP e Logs Verbosos) |

**Contratos e Invariantes:**

* `src/broll_factory/mcp_server.py` (todas registradas com `@tool_guard` e funções puras testáveis):
* Isolamento estrito em buscas:
* `search_broll(...)` → SEMPRE `media_type="video"`, `status="approved"`, aceita `labels` (com `include_sublabels=True`).
* `search_images(...)` → SEMPRE `media_type="image"`, `status="approved"`, aceita `labels`.
* `search_sfx(...)` → SEMPRE `media_type="sfx"`, `status="approved"`, aceita `labels`.
* `search_music(...)` → SEMPRE `media_type="music"`, `status="approved"`, aceita `labels`.


* Novas tools MCP:
* `list_available_templates() -> dict[str, object]`: retorna `{"cards": [...], "html_templates": [...]}` com descrição e lista resumida de campos.
* `inspect_template_schema(slug_or_kind: str) -> dict[str, object]`: retorna schema completo (campos esperados, tipos, defaults, exemplo Lorem Ipsum, suporte a wallpaper/Ken Burns/alpha) para o agente preencher corretamente antes de chamar `render_card_broll` ou `render_html_template_broll`.
* `extract_images_from_video(video_asset_id: int, count: int = 4, timestamps: list[float] | None = None, extra_tags: list[str] | None = None, labels: list[str] | None = None, auto_approve: bool = False) -> list[dict[str, object]]`.
* `create_label(name: str, parent_slug: str | None = None, color: str = "#4f8cff", description: str = "") -> dict[str, object]`.
* `copy_tags_between_assets(source_asset_id: int, target_asset_ids: list[int], mode: Literal["merge", "replace"] = "merge", include_labels: bool = False) -> dict[str, object]`.
* `suggest_assets_for_script(script_or_srt: str, max_per_class: int = 3, min_score: float = 0.15, labels: list[str] | None = None) -> dict[str, object]`.


* Versão sincronizada em `pyproject.toml`, `src/broll_factory/__init__.py` e `index.html`: `"0.13.0"`.
* Repomix obrigatório com versão no nome: `repomix-broll-factory-v0.13.0.md`.

**Passos (ordem estrita):**

1. Ler `src/broll_factory/mcp_server.py`, `src/broll_factory/cli.py`, `pyproject.toml`, `src/broll_factory/__init__.py`, `scripts/pack_repomix.py`, `repomix.config.json`, `README.md` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Atualizar `src/broll_factory/mcp_server.py` e `src/broll_factory/cli.py`.
3. Criar `tests/test_mcp_cli_v13.py` validando todas as novas tools MCP e subcomandos CLI.
4. Atualizar `pyproject.toml` (`0.13.0`), `src/broll_factory/__init__.py` (`0.13.0`), `src/broll_factory/api/static/index.html` (`v0.13.0`) e `README.md`.
5. Executar auditoria final de limpeza/DRY em `src/` e `tests/` e rodar a suíte completa `ruff check . && mypy src tests && pytest -q`.
6. Executar `python scripts/pack_repomix.py` confirmando geração de `repomix-broll-factory-v0.13.0.md` e sincronização de `repomix.config.json` sem binários/logs/repomixes antigos.
7. Executar o fluxo de release `v0.13.0`:
* Limpar artefatos antigos de `dist/` e rodar `python -m build`.
* Validar via `zipfile` todos os módulos novos e estáticos (`api/static/icons.js`, `api/static/curation_ui.js`, `api/static/favicon.svg`, `api/static/html_templates.js`, `api/static/index.html`, `api/static/styles.css`, `api/static/app.js`, `api/static/ui_helpers.js`, `api/static/card_studio.js`) dentro de `dist/broll_factory-0.13.0-*.whl`.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.13.0` (`git tag -a v0.13.0 -m "Release v0.13.0"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que build local e tag `v0.13.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* `inspect_template_schema("nao-existe")` via MCP → `@tool_guard` retorna `{"ok": False, "error_code": "not_found", ...}` sem traceback.
* `search_sfx("whoosh")` com vídeos contendo `"whoosh"` no título → retorna EXCLUSIVAMENTE assets `media_type="sfx"`.
* `dist/` contendo wheels antigos (`0.12.x`) → limpar `dist/` antes de `python -m build`.
* `repomix` ou `npx` ausente no `PATH` → parar no Circuit Breaker reportando a ausência do binário.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && python scripts/pack_repomix.py && python -m build && python -c "import glob, pathlib, zipfile; from broll_factory import __version__; assert __version__ == '0.13.0'; rp = pathlib.Path(f'repomix-broll-factory-v{__version__}.md'); assert rp.exists() and rp.stat().st_size > 10000, rp; w = sorted(glob.glob(f'dist/broll_factory-{__version__}-*.whl'))[-1]; names = set(zipfile.ZipFile(w).namelist()); required = ('broll_factory/api/static/icons.js', 'broll_factory/api/static/curation_ui.js', 'broll_factory/api/static/favicon.svg', 'broll_factory/api/static/html_templates.js', 'broll_factory/api/static/index.html', 'broll_factory/api/static/styles.css', 'broll_factory/api/static/app.js', 'broll_factory/api/static/ui_helpers.js', 'broll_factory/api/static/card_studio.js', 'broll_factory/render/templates_manager.py', 'broll_factory/pipeline/tagging.py', 'broll_factory/pipeline/recipes.py'); missing = [r for r in required if r not in names]; assert not missing, missing"`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada (incluindo `tests/test_webui_curation_collection_v13.py`, `tests/test_webui_studio_ingest_v13_e2e.py` e `tests/test_mcp_cli_v13.py`), `repomix-broll-factory-v0.13.0.md` gerado sem binários/logs/repomixes antigos, wheel `0.13.0` validada e tag `v0.13.0` confirmada via `git tag -l v0.13.0` (quando em repositório Git).
