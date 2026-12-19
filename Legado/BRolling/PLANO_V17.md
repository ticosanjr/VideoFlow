## TL;DR

* **Objetivo:** Fechar todas as lacunas reais auditadas na `v0.13.3` (`v0.13.3` → `v0.14.0`): corrigir o bug de `schemaFields` em `html_templates.js`, entregar redesign visual real com ícones SVG em todos os botões/cards, cores por classe de asset, grade responsiva de largura total na Curadoria (removendo o inspetor lateral redundante), drag-and-drop de cards em Labels/Sublabels e de arquivos no Upload, sublinks hierárquicos de Labels/Sublabels na sidebar sob Collection, aba `Templates & Overlays HTML` com preview inline em cada card, painel clicável de tags com tags correlatas por classe, animação 3D/wallpaper/alpha a partir de imagens, geração multi-estilo de cards, YouTube embed inline no card, Roteiro 100% Kdenlive/MCP (sem FCPXML na UI), logs verbosos completos e tooltips `?` universais.
* **Plano:** 5 fases em ordem sequencial (`Fase 1` → `Fase 5`).
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix-broll-factory-v0.14.0.md` gerado + release `v0.14.0` concluída com PASS.



## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; usar CDN externa ou `innerHTML` com dados dinâmicos; misturar classes de asset em consultas individuais.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` / `encoding="utf-8-sig"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Backend de Lacunas — Tags Correlatas, Thumbnail de Templates HTML, Imagem → Animação 3D/Alpha, Multi-Estilo de Cards e Logs Verbosos [P0]

### TL;DR

Adiciona busca de tags correlatas por co-ocorrência na mesma classe (`list_related_tags`), thumbnail cacheado com Lorem Ipsum para preview inline de templates HTML (`GET /api/templates/{slug}/thumb`), animação 3D com wallpaper/alpha a partir de imagens (`generate_broll_from_image`), geração de múltiplas variações de estilo de cards (`POST /api/cards/generate-variants`) e logs verbosos em todas as mutações de curadoria/templates. Validado por `pytest tests/test_backend_gaps_v14.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/db.py` | Inspecionar `list_tags_by_media_type` e consultas de `asset_tags` |
| LER | `src/broll_factory/pipeline/ingest.py` | Inspecionar `generate_broll_from_image` e integração com `render_site_3d` / `image_to_ken_burns` |
| LER | `src/broll_factory/render/templates_manager.py` | Confirmar `preview_managed_template_lorem` e `LOREM_IPSUM_SAMPLE` |
| LER | `src/broll_factory/api/server.py` | Mapear endpoints `/api/tags*`, `/api/templates*`, `/api/cards*` e `/api/assets/{id}/generate-broll` |
| EDITAR | `src/broll_factory/db.py` | Adicionar `list_related_tags(media_type, current_tags=(), limit=24) -> list[dict[str, object]]` calculando tags co-ocorrentes na mesma classe `media_type` |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Estender `generate_broll_from_image` com `animation_mode: Literal["ken_burns", "3d_orbit", "3d_tilt", "3d_zoom"] = "ken_burns"`, `wallpaper: WallpaperConfig |
| EDITAR | `src/broll_factory/api/server.py` | Adicionar `GET /api/tags/related`, `GET /api/templates/{slug}/thumb` (cache em `thumb_dir` invalidado por `updated_at`), `POST /api/cards/generate-variants` (1–6 variações aleatórias/de presets), estender `POST /api/assets/{id}/generate-broll` com `animation_mode`/`wallpaper`/`alpha`/`easing` e emitir `log_event` verbosos em `PATCH /api/assets/{id}`, `DELETE /api/assets/{id}`, `POST/PUT/DELETE /api/templates*` e `POST /api/cards/generate*` |
| CRIAR | `tests/test_backend_gaps_v14.py` | Testes de `list_related_tags` isolado por `media_type`, `GET /api/templates/{slug}/thumb` (cache + invalidação após `PUT`), `generate_broll_from_image` em modo `3d_orbit` + `alpha=True` mantendo a imagem original, `POST /api/cards/generate-variants` e logs verbosos no `LogStore` |

**Contratos e Invariantes:**

* `AssetRepository.list_related_tags(media_type: MediaType, current_tags: Sequence[str] = (), limit: int = 24) -> list[dict[str, object]]` em `src/broll_factory/db.py`:
* Consulta exclusivamente assets com `media_type == media_type` (jamais mistura classes!).
* Se `current_tags` não for vazio: conta quais outras tags aparecem nos assets que compartilham ao menos 1 tag de `current_tags` (ordenado por `co_count DESC, total_count DESC, tag ASC`) e complementa até `limit` com as tags mais frequentes daquele `media_type`.
* Cada item retorna `{"tag": str, "count": int, "related_score": int, "prefix": str, "media_type": str}`.


* `IngestPipeline.generate_broll_from_image(...)` em `src/broll_factory/pipeline/ingest.py`:
* Assinatura retrocompatível adicionando: `animation_mode: Literal["ken_burns", "3d_orbit", "3d_tilt", "3d_zoom"] = "ken_burns"`, `wallpaper: WallpaperConfig | None = None`, `alpha: bool = False`, `easing: EasingCurve = "slow_fast_slow"`.
* Quando `animation_mode == "ken_burns"`: mantém o fluxo existente `image_to_ken_burns`.
* Quando `animation_mode in ("3d_orbit", "3d_tilt", "3d_zoom")`: renderiza via `render_site_3d` usando `screenshot_path=image_record.file_path`, `show_chrome=False`, `window_fit="fill"`, `scroll_mode="none"`, `enable_scroll=False`, `enable_3d=True`, `camera_easing=easing`, `zoom_easing=easing`, `camera_preset` mapeado (`3d_orbit` → `"gentle_orbit"`, `3d_tilt` → `"subtle_pan"`, `3d_zoom` → `"zoom_focus"`), `wallpaper=wallpaper`, `alpha=bool(alpha or (wallpaper and wallpaper.mode == "transparent"))`, mantendo o asset `image` original intacto e criando o novo `video` com `parent_asset_id=image_asset_id`, `source_url=image_record.source_url` e `infer_smart_tags`.


* `src/broll_factory/api/server.py` (todos protegidos por `API_TOKEN`):
* `GET /api/tags/related?media_type=video&tags=tema:ia&limit=24` → `200 list[dict]`.
* `GET /api/templates/{slug}/thumb` → gera/serve PNG cacheado `thumb_dir / f"tpl_{slug}_{stamp}.png"` via `preview_managed_template_lorem(..., sample_t=0.5)` (`404` se template inexistente); em `PUT /api/templates/{slug}` e `DELETE /api/templates/{slug}` remove thumbs antigos `tpl_{slug}_*.png`.
* `POST /api/cards/generate-variants` (body: `kind`, `payload`, `count: int = 3` com `1 <= count <= 6`, `style_presets: list[str] = []`, `randomize: bool = True`, `extra_tags: list[str] = []`, `labels: list[str] = []`, `duration_sec: float = 5.0`, `fps: int = 30`, `aspect_preset: AspectPreset = "landscape_16_9"`, `auto_approve: bool = False`) → gera `count` assets distintos com estilos variados (`style_presets` + `randomize_card_style(seed=i)`), grava log `card_variants_generated` e retorna `201 list[AssetRecord]`.
* Logs verbosos obrigatórios (`logger="curation"` / `"templates"` / `"cards"`): gravar `details` com `asset_id`, `media_type`, `title`, `status_before`/`status_after`, `added_tags`/`removed_tags`, `deleted_files` em todas as mutações.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/db.py`, `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/render/templates_manager.py` e `src/broll_factory/api/server.py`.
2. Implementar `list_related_tags` em `src/broll_factory/db.py`.
3. Estender `generate_broll_from_image` em `src/broll_factory/pipeline/ingest.py` com `animation_mode`, `wallpaper`, `alpha` e `easing`.
4. Implementar `GET /api/tags/related`, `GET /api/templates/{slug}/thumb`, `POST /api/cards/generate-variants`, estender `POST /api/assets/{id}/generate-broll` e adicionar logs verbosos em `src/broll_factory/api/server.py`.
5. Criar `tests/test_backend_gaps_v14.py` validando todos os contratos e casos de borda.

**Edge Cases e Erros Previstos:**

* `GET /api/tags/related?media_type=sfx` quando existem tags `tema:whoosh` apenas em vídeos → retorna exclusivamente tags presentes em assets `media_type="sfx"`.
* `POST /api/cards/generate-variants` com `count=0` ou `count=10` → HTTP `422`/`400`.
* `GET /api/templates/inexistente/thumb` → HTTP `404`.
* `POST /api/assets/{id}/generate-broll` com `animation_mode="3d_orbit"` e `alpha=True` em uma imagem → cria vídeo `.mov` com `has_alpha=True`, `parent_asset_id=id`, `source_url` preservado e imagem original inalterada.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_backend_gaps_v14.py tests/test_api_v13.py tests/test_foundation_v13.py tests/test_schemas_youtube_script_v13.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: Redesign Visual Real — Design System Studio, Sidebar com Sublinks de Labels/Sublabels, Curadoria em Largura Total e Ajuda `?` Universal (`styles.css`, `index.html`, `icons.js`, `ui_helpers.js`) [P0]

### TL;DR

Aplica a transformação gráfica completa da WebUI: paleta escura de alto contraste com cores distintas por classe de asset, ícones SVG em toda a interface, remoção do inspetor lateral que esmagava os cards da Curadoria, sublinks clicáveis (e alvos de drag-and-drop) de Labels/Sublabels diretamente sob Collection na sidebar, 5 abas de classe em Collection (incluindo `Templates & Overlays HTML`), remoção total de FCPXML da aba Roteiro (100% Kdenlive + MCP/API) e painel interativo de tags correlatas + tooltips `?` universais. Validado por `pytest tests/test_ui_design_v13.py tests/test_ui_v5.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/static/icons.js` | Conferir ícones disponíveis e adicionar ícones faltantes (`paste`, `sparkles`, `eye`, `trash`, `edit`, `rotate`, `layers`, `frame`, `wallpaper`, `filter`, `plus`, `check`, `x`, `search`, `external`) |
| LER | `src/broll_factory/api/static/styles.css` | Mapear estilos atuais para reconstrução visual completa |
| LER | `src/broll_factory/api/static/index.html` | Mapear IDs preservados e seções a reestruturar |
| LER | `src/broll_factory/api/static/ui_helpers.js` | Conferir `createQuickTagPanel`, `renderLabelTree` e `bindHelpPopovers` |
| EDITAR | `src/broll_factory/api/static/icons.js` | Adicionar ícones SVG faltantes (`paste`, `sparkles`, `trash`, `edit`, `layers`, `frame`, `wallpaper`, `filter`, `plus`, `check`, `x`, `search`, `external`, `drag`) via `createElementNS` |
| EDITAR | `src/broll_factory/api/static/styles.css` | Redesign visual completo: tokens de cor por classe (`--cls-video`, `--cls-image`, `--cls-sfx`, `--cls-music`, `--cls-html`), tipografia e elevação modernas, grade fluida 1/2/3 colunas de cards grandes (`minmax(min(390px, 100%), 1fr)` na Curadoria e `minmax(min(360px, 100%), 1fr)` em Collection), sublinks de labels na sidebar (`.sidebar-sublinks`), estados drag-and-drop (`.drop-target-active`, `.card.dragging`), barras compactas de ícones (`.icon-toolbar`), abas coloridas por classe e popovers `?` de alto contraste |
| EDITAR | `src/broll_factory/api/static/index.html` | Remover a coluna lateral `#inbox-inspector` de `#tab-inbox` deixando `#queue` ocupar 100% da largura; adicionar `#sidebar-collection-labels` (sublinks de Labels/Sublabels sob Collection); adicionar 5ª aba `Templates & Overlays HTML` em Collection; reorganizar `Criação & Ingestão` em seções limpas com ícones e acordeão de ajustes avançados; remover qualquer botão/referência de FCPXML de `#tab-script` adicionando banner explicativo Kdenlive + MCP/API; garantir ícones SVG e `?` (`help-tip`) + `data-tooltip` em todos os títulos, cabeçalhos e controles |
| EDITAR | `src/broll_factory/api/static/ui_helpers.js` | Aprimorar `createQuickTagPanel` com abas de filtro (`Correlatas`, `Todas`, `Entidades`, `Temas`, `Origem`, `Técnicas`) + busca instantânea consumindo `/api/tags/related` + `/api/tags?media_type=...`; adicionar `renderSidebarLabelSublinks(container, labels, opts)` com drag-and-drop; garantir `bindHelpPopovers()` com posicionamento clampado na viewport |
| EDITAR | `tests/test_ui_design_v13.py` | Expandir testes garantindo: ausência de `#inbox-inspector` bloqueando a Curadoria, presença de `#sidebar-collection-labels`, 5 abas de classe em Collection, ausência de FCPXML em `#tab-script`, cores por classe no CSS e zero `innerHTML`/CDN |

**Contratos e Invariantes:**

* **Cores por classe de asset (`styles.css`):**
* Vídeo: `--cls-video: #4f8cff` (azul)
* Imagem: `--cls-image: #a855f7` (violeta)
* Efeito Sonoro (SFX): `--cls-sfx: #f59e0b` (âmbar)
* Música (BGM): `--cls-music: #10b981` (esmeralda)
* Template / Overlay HTML: `--cls-html: #06b6d4` (ciano)
* Cada card usa `border-top: 3px solid var(--cls-<tipo>)` e badge colorido da sua classe para reconhecimento visual instantâneo.


* **Curadoria em largura total (`index.html` + `styles.css`):**
* `#tab-inbox`: sem `.inbox-split` com inspetor lateral; `#queue` ocupa 100% da largura de `main`, usando `grid-template-columns: repeat(auto-fill, minmax(min(390px, 100%), 1fr))` (1 coluna em tela pequena, 2 colunas em ~1100px, 3 colunas em ~1500px+).
* Mantém uma barra superior compacta limpa: seletor de 4 classes com ícones (`Vídeos`, `Imagens`, `Efeitos (SFX)`, `Músicas (BGM)`), checkbox `Selecionar todos`, ações em lote (`Aprovar selecionados`, `Rejeitar e apagar selecionados`) e ajuda `?`.


* **Sidebar com sublinks de Labels/Sublabels (`index.html` + `ui_helpers.js`):**
* Logo abaixo do botão `Collection` na sidebar: container `#sidebar-collection-labels` com os sublinks hierárquicos de Labels e Sublabels (indentados, ícone `folder`/`sub_folder`, ponto colorido, nome e contador).
* Clicar em um sublink ativa a aba `Collection` já filtrada por aquela label/sublabel.
* Arrastar um card sobre qualquer sublink destaca `.drop-target-active` e ao soltar atribui aquela label ao asset via `PUT /api/assets/{id}/labels`!


* **`createQuickTagPanel(mediaType, currentTags, onToggle)` em `ui_helpers.js`:**
* Contém campo de filtro rápido de tags + pílulas de filtro (`Correlatas`, `Todas`, `Entidades`, `Temas`, `Origem`, `Técnicas`).
* Mostra até 40 tags daquele `media_type` como botões clicáveis com estado `.active` (selecionada) / inativa; clicar liga/desliga a tag imediatamente no asset.
* Carrega `/api/tags/related?media_type=...&tags=...` na aba `Correlatas` e `/api/tags?media_type=...` nas demais abas.


* **Roteiro & Sugestões (`#tab-script` em `index.html`):**
* Banner explicativo claro no topo (`#script-explainer`) detalhando: para que serve (descobrir múltiplos B-rolls, imagens, SFX e músicas aprovados para cada trecho do roteiro), como usar no **Kdenlive** (copiar caminho) e como integrar via **MCP/API** (copiar/baixar JSON).
* Nenhum botão, texto ou campo de FCPXML em `#tab-script`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/static/icons.js`, `src/broll_factory/api/static/styles.css`, `src/broll_factory/api/static/index.html`, `src/broll_factory/api/static/ui_helpers.js`, `tests/test_ui_v5.py` e `tests/test_ui_design_v13.py`.
2. Atualizar `src/broll_factory/api/static/icons.js` adicionando os novos ícones SVG.
3. Reconstruir `src/broll_factory/api/static/styles.css` e `src/broll_factory/api/static/index.html` seguindo os contratos acima (preservando IDs funcionais esperados pela JS e atualizando `tests/test_ui_v5.py` apenas se alguma asserção antiga depender do inspetor lateral removido ou de FCPXML).
4. Aprimorar `src/broll_factory/api/static/ui_helpers.js` com o novo `createQuickTagPanel` (correlatas + filtros de prefixo), `renderSidebarLabelSublinks` (com drag-and-drop) e `bindHelpPopovers` universal.
5. Atualizar `tests/test_ui_design_v13.py` e rodar validação.

**Edge Cases e Erros Previstos:**

* Popover `?` aberto e usuário rola a página ou pressiona `Escape` → fechar popover limpo sem erro.
* Nenhuma label cadastrada ainda → `#sidebar-collection-labels` exibe link discreto `"+ Criar label"` que abre a criação rápida.
* Tela pequena (`<= 768px`) → `#queue` e `#gallery-grid` colapsam para 1 coluna ocupando 100% da largura sem scroll horizontal.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ui_design_v13.py tests/test_ui_v5.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: Curadoria, Collection, Drag-and-Drop, YouTube Embed Inline, Roteiro Kdenlive e Logs Verbosos (`curation_ui.js`, `app.js`) [P0]

### TL;DR

Reescreve o visual e a ergonomia dos cards em `curation_ui.js` (ícones SVG em todos os botões/badges, barra compacta de propagação de tags com Copiar/Colar + Próximo Mesclar/Substituir, painel de tags correlatas, drag-and-drop sobre Labels/cards e conversão Imagem → 3D/Ken Burns) e atualiza `app.js` integrando sublinks na sidebar, aba `Templates & Overlays HTML` em Collection com previews inline, YouTube embed direto no card, Roteiro Kdenlive/MCP e Logs Verbosos com métricas. Validado por `pytest tests/test_webui_curation_collection_v13.py tests/test_ui_e2e_v6.py tests/test_ui_v7_e2e.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/static/curation_ui.js` | Mapear toda a estrutura atual do card compartilhado |
| LER | `src/broll_factory/api/static/app.js` | Mapear Curadoria, Collection, Entidades, Roteiro, Preferências e Diagnóstico |
| LER | `src/broll_factory/api/static/ui_helpers.js` | Confirmar `renderSidebarLabelSublinks` e novo `createQuickTagPanel` |
| EDITAR | `src/broll_factory/api/static/curation_ui.js` | Injetar ícones SVG em todos os botões/badges/acordeões; adicionar barra compacta de propagação de tags (`Copiar tags`, `Colar: Mesclar`, `Colar: Substituir`, `→ Próx. Mesclar`, `→ Próx. Substituir`, `→ Selecionados`); adicionar seletor de modo (`Ken Burns` / `3D Orbit` / `3D Tilt` / `3D Zoom` + `Alpha`) ao gerar B-roll de imagem; habilitar `draggable="true"` (arrastar card para Label ou outro card); auto-salvar título em `Enter`/`blur` |
| EDITAR | `src/broll_factory/api/static/app.js` | Remover referências ao antigo `#inbox-inspector` mantendo atalhos `J`/`K`/`A`/`D`/`Space`/`T`; renderizar sublinks de Labels/Sublabels na sidebar (`#sidebar-collection-labels`) com drop de cards; adicionar 5ª aba `Templates & Overlays HTML` em Collection renderizando cards com `<img src="/api/templates/{slug}/thumb">` inline; atualizar YouTube Discovery com card rico (thumbnail + botão play que troca para `<iframe>` embed no próprio card); atualizar Roteiro com previews inline + `Copiar JSON (MCP/API)` + `Baixar JSON`; adicionar resumo de contadores + filtros de categoria no visualizador de Logs Verbosos |
| EDITAR | `tests/test_webui_curation_collection_v13.py` | Cobrir ícones nos cards, copiar/colar tags entre cards, arrastar/atribuir label, 5ª aba `Templates & Overlays HTML` em Collection, YouTube thumbnail + embed inline e Roteiro Kdenlive sem FCPXML |

**Contratos e Invariantes:**

* **Card unificado (`curation_ui.js`):**
* Todo botão e badge contém ícone SVG via `window.__BrollIcons.svg(...)` + `data-tooltip` claro.
* Clipboard interno de tags (`window.__BrollTagClipboard = { sourceId, mediaType, tags }`):
* Botão `Copiar tags` no card salva `tags` no clipboard interno e habilita `Colar (+Mesclar)` / `Colar (=Substituir)` nos outros cards da mesma classe (funciona tanto em Curadoria quanto em Collection!).
* Na Curadoria, mantém botões compactos com ícone `→ Próx. +Mesclar` e `→ Próx. =Substituir` (nunca alteram título, descrição ou `source_url`).


* Drag-and-drop no card (`draggable="true"`):
* `dragstart` grava `application/x-broll-asset` com `JSON.stringify({ id: asset.id, media_type: asset.media_type })`.
* Soltar card sobre outro card da mesma classe → chama `POST /api/assets/copy-tags` (`mode="merge"`) mesclando tags rapidamente!
* Soltar card sobre qualquer sublink de Label/Sublabel (na sidebar ou em Collection) → adiciona aquela label via `PUT /api/assets/{id}/labels` com toast de confirmação!


* Em cards de `image`: dentro do acordeão `Detalhes`, controle limpo para escolher `Modo de animação` (`Ken Burns`, `3D Orbit`, `3D Tilt`, `3D Zoom`) + checkbox `Transparente (alpha)` + botão `Gerar B-roll (Vídeo)`.


* **Collection (`app.js`):**
* 5 abas individuais de classe com ícones e cores: `Vídeos`, `Imagens`, `Efeitos (SFX)`, `Músicas (BGM)`, `Templates & Overlays HTML`.
* Trocar de aba preserva `#gallery-q` e a Label/Sublabel ativa.
* Na aba `Templates & Overlays HTML`: chama `GET /api/templates`, filtra por `#gallery-q` (nome/slug/descrição/tags) e label ativa, e renderiza cada template num card grande com `<img src="/api/templates/{slug}/thumb">` inline, tags, labels, botão `Abrir no Editor de Templates` e botão `Copiar Schema (MCP)`.


* **Entidades & YouTube (`app.js`):**
* Cada vídeo descoberto aparece num card visual limpo com thumbnail `16:9` + botão play sobreposto; ao clicar, substitui a thumbnail pelo `<iframe>` embed (`video.embed_url`) dentro do próprio card (fechando qualquer outro iframe ativo) + botão `Fatiar para Entidade`.


* **Roteiro & Sugestões (`app.js`):**
* Cada sugestão retornada por `/api/script/suggest-assets` exibe preview inline (mini `<video controls>`, `<img>` ou `<audio controls>`), score, tags, botão `Copiar caminho (Kdenlive)` e barra superior com `Copiar JSON (MCP/API)` e `Baixar JSON`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/static/curation_ui.js`, `src/broll_factory/api/static/app.js` e `src/broll_factory/api/static/ui_helpers.js`.
2. Refatorar `src/broll_factory/api/static/curation_ui.js` (ícones SVG, clipboard de tags, drag-and-drop, conversão Imagem → 3D/Ken Burns, auto-save de título, zero `innerHTML`).
3. Atualizar `src/broll_factory/api/static/app.js` (sidebar sublinks + drop, Collection 5 classes + aba Templates HTML com preview inline, YouTube embed inline no card, Roteiro Kdenlive/MCP, Logs verbosos com contadores).
4. Atualizar testes Playwright afetados (`tests/test_webui_curation_collection_v13.py` e, se houver asserção legada específica de `#inbox-inspector`, ajustar em `tests/test_ui_e2e_v6.py`/`tests/test_ui_v7_e2e.py`).

**Edge Cases e Erros Previstos:**

* Arrastar card `video` e soltar sobre card `sfx` → ignorar com toast `warn` (`"Só é possível copiar tags entre assets da mesma classe."`) preservando separação estrita!
* Clicar em `Copiar tags` no card `#1` e clicar em `Colar (+Mesclar)` no card `#2` → chama `POST /api/assets/copy-tags`, atualiza chips do card `#2` imediatamente e preserva título/origem do `#2`.
* Rejeitar o último card da Curadoria → anima `.exiting-reject`, apaga arquivo no disco e exibe estado vazio limpo com botão `Ir para Criação & Ingestão`.
* Carregar `Templates & Overlays HTML` em Collection quando o servidor ainda não tem templates customizados → exibe os templates built-in com seus thumbnails inline via `/api/templates/{slug}/thumb`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_webui_curation_collection_v13.py tests/test_ui_e2e_v6.py tests/test_ui_v7_e2e.py tests/test_inbox_video_preview_e2e_v101.py tests/test_webui_v12_e2e.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 4: Criação, Estúdio de Cards e Templates HTML — Fix `schemaFields`, Preview Inline nos Cards de Template, Smart Upload Drag-and-Drop e Multi-Estilo (`html_templates.js`, `card_studio.js`, `app.js`) [P0]

### TL;DR

Corrige o bug real em `html_templates.js` onde `schemaFields[name] = input` nunca era gravado (fazendo o preenchimento de campos dinâmicos refletir imediatamente no auto-preview e no render), adiciona preview thumbnail inline em cada card de template HTML, melhora o Estúdio de Cards com `Gerar 3 Variações` + ícones + auto-preview imediato, e simplifica `Criação & Ingestão` com Smart Dropzone unificada (arrastar vídeo/imagem/SFX/música/`.html`). Validado por `pytest tests/test_webui_studio_ingest_v13_e2e.py tests/test_webui_fixes_v121.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/static/html_templates.js` | Confirmar `renderTemplateSchemaFields` (bug `schemaFields`), `renderTemplateList` e `requestTemplatePreview` |
| LER | `src/broll_factory/api/static/card_studio.js` | Confirmar `buildTypeGrid`, auto-preview, `Estilo Aleatório` e adicionar `Gerar Variações` |
| LER | `src/broll_factory/api/static/app.js` | Confirmar Smart Dropzone em `subtab-upload` e fluxo multi-estilo/aleatório em `subtab-urls` |
| EDITAR | `src/broll_factory/api/static/html_templates.js` | Corrigir `schemaFields[name] = input` em `renderTemplateSchemaFields`; adicionar `<img class="template-card-thumb" src="/api/templates/{slug}/thumb?v=...">` em cada card da lista de templates; adicionar ícones SVG nos botões; adicionar dropzone de arrastar arquivo `.html` no editor |
| EDITAR | `src/broll_factory/api/static/card_studio.js` | Adicionar ícones SVG nos 13 botões de tipo de card e nos botões de ação; adicionar botão `Gerar 3 Variações` chamando `POST /api/cards/generate-variants`; garantir tooltips `?` em todos os controles de estilo/wallpaper/Ken Burns/alpha |
| EDITAR | `src/broll_factory/api/static/app.js` | Tornar `#upload-dropzone` uma Smart Dropzone unificada que aceita arrastar Vídeo, Imagem, SFX, Música ou `.html` (detecta automaticamente o tipo e mostra botão principal destacado + opção de gerar B-roll 3D/Ken Burns ao arrastar imagem) e limpar/destacar os controles de Multi-Estilo e Aleatório na ingestão de URLs |
| EDITAR | `tests/test_webui_studio_ingest_v13_e2e.py` | Adicionar teste Playwright comprovando que: digitar no campo dinâmico do schema de um template HTML envia esse valor exato em `/api/templates/{slug}/preview` (regressão do bug `schemaFields`), cada card de template HTML exibe `<img class="template-card-thumb">` carregado com `naturalWidth > 0`, e `Gerar 3 Variações` no Estúdio cria 3 assets distintos |

**Contratos e Invariantes:**

* `src/broll_factory/api/static/html_templates.js`:
* Em `renderTemplateSchemaFields(schema)`: atribuir obrigatoriamente `schemaFields[name] = input;` para cada campo criado!
* Em `renderTemplateList()`: cada `.template-card` exibe `<img class="template-card-thumb" loading="lazy" alt="Preview" src="/api/templates/{slug}/thumb?v={updated_at}">` diretamente no card (atualizando o query `v=` ao salvar edição via `PUT`).
* Arrastar um arquivo `.html` sobre `#tpl-html` (ou dropzone dedicada) lê o arquivo automaticamente, preenche `#tpl-html` e `#tpl-name`, e exibe toast `success`.


* `src/broll_factory/api/static/card_studio.js`:
* Botão `#studio-generate-variants-btn` (`Gerar 3 Variações`, com ícone `dice` + tooltip explicativo) envia `POST /api/cards/generate-variants` com `count: 3, randomize: true`, exibe resumo no `#studio-report`, atualiza badges e recarrega Curadoria.
* Selecionar qualquer um dos 13 cards carrega imediatamente o preview automático (com dados de exemplo se campos vazios, ou dados preenchidos se o usuário já digitou).


* `src/broll_factory/api/static/app.js` (`#upload-dropzone`):
* Detecta extensão do(s) arquivo(s) arrastado(s):
* `.png/.jpg/.jpeg/.webp` → rota `/api/upload/image` (oferece checkbox `Gerar B-roll animado` + seletor `Ken Burns / 3D Orbit / 3D Tilt / 3D Zoom`).
* `.mp4/.mov/.mkv/.webm` → rota `/api/upload/media`.
* `.wav/.mp3/.ogg/.flac/.m4a/.aac` → destaca escolha direta `Enviar como SFX` vs `Enviar como Música (BGM)`.
* `.html/.htm` → redireciona para sub-aba `Templates & Overlays HTML` preenchendo `#tpl-html` automaticamente!





**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/static/html_templates.js`, `src/broll_factory/api/static/card_studio.js`, `src/broll_factory/api/static/app.js` e `tests/test_webui_studio_ingest_v13_e2e.py`.
2. Corrigir `schemaFields[name] = input` e adicionar preview thumbnail inline + ícones + drop `.html` em `src/broll_factory/api/static/html_templates.js`.
3. Atualizar `src/broll_factory/api/static/card_studio.js` com ícones SVG nos 13 tipos e botão `Gerar 3 Variações`.
4. Atualizar `src/broll_factory/api/static/app.js` com Smart Dropzone unificada (Vídeo/Imagem/SFX/Música/`.html`) e destaque visual para Multi-Estilo/Aleatório.
5. Expandir `tests/test_webui_studio_ingest_v13_e2e.py` cobrindo todos os cenários e rodar a validação.

**Edge Cases e Erros Previstos:**

* Template HTML editado via `PUT /api/templates/{slug}` → `updated_at` muda, URL `/api/templates/{slug}/thumb?v=...` invalida cache do navegador e mostra o novo preview imediatamente.
* Usuário digita valor num campo dinâmico do schema e limpa o campo depois → `collectSchemaValues()` omite o campo vazio e o backend volta a preencher com `"Lorem Ipsum"` no preview sem erro.
* Usuário arrasta um `.html` na Smart Dropzone da aba Upload → abre automaticamente a sub-aba `Templates & Overlays HTML` com o HTML preenchido no editor e nome preenchido pelo filename.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_webui_studio_ingest_v13_e2e.py tests/test_webui_fixes_v121.py tests/test_ui_v10_e2e.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 5: MCP v0.14 + CLI, Suíte E2E Completa, Bump `v0.14.0`, `repomix-broll-factory-v0.14.0.md` e Release [P1]

### TL;DR

Atualiza MCP e CLI com todas as novas capacidades (busca estritamente separada por classe com `search_videos`, tags correlatas `list_related_tags`, animação 3D/wallpaper/alpha em `generate_broll_from_image`, e `generate_card_variants`), executa teste E2E ponta-a-ponta da `v0.14.0`, promove a versão para `0.14.0`, gera `repomix-broll-factory-v0.14.0.md` e conclui a release `v0.14.0`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/mcp_server.py` | Conferir tools atuais e `@tool_guard` |
| LER | `src/broll_factory/cli.py` | Conferir subcomandos atuais |
| LER | `pyproject.toml` | Confirmar versão atual (`0.13.3`) e `package-data` |
| LER | `scripts/pack_repomix.py` | Confirmar geração versionada `repomix-broll-factory-v<VERSAO>.md` |
| LER | `README.md` | Conferir documentação atual |
| EDITAR | `src/broll_factory/mcp_server.py` | Adicionar `search_videos` (alias claro de `search_broll`, sempre `media_type="video"`), `list_related_tags(media_type, current_tags=None, limit=24)`, `generate_card_variants(...)`, e parâmetros `animation_mode`/`wallpaper`/`alpha`/`easing` em `generate_broll_from_image` |
| EDITAR | `src/broll_factory/cli.py` | Adicionar flags `--animation-mode`, `--wallpaper-preset`, `--alpha` no fluxo de conversão imagem → vídeo e `--variants` no comando `card` |
| CRIAR | `tests/test_v14_complete_e2e.py` | Testes MCP/CLI das novas tools + suíte Playwright E2E ponta-a-ponta validando todos os itens da `v0.14.0` (Curadoria em 2+ colunas em 1440px, ícones SVG, sidebar sublinks de Labels/Sublabels, 5 abas em Collection incluindo Templates HTML com preview inline, bug `schemaFields` corrigido, copiar/colar tags, drag-and-drop de card em label, tooltips `?` clicáveis e zero `pageerror`/`console.error`/`innerHTML`/CDN) |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.14.0"` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.14.0"` |
| EDITAR | `src/broll_factory/api/static/index.html` | Atualizar badge de versão para `v0.14.0` |
| EDITAR | `README.md` | Documentar a `v0.14.0` (redesign visual completo, sublinks de Labels/Sublabels, 5 classes em Collection, tags correlatas, Imagem → Animação 3D/Alpha, multi-estilo de cards e Kdenlive/MCP) |

**Contratos e Invariantes:**

* `src/broll_factory/mcp_server.py` (todas registradas via `tool_guard`):
* `search_videos(query, tags=None, prefer_tags=None, labels=None, limit=5, exclude_ids=None, min_score=0.0)` → busca exclusivamente `media_type="video"`, `status="approved"`.
* `list_related_tags(media_type: MediaType, current_tags: list[str] | None = None, limit: int = 24) -> list[dict[str, object]]`.
* `generate_broll_from_image(image_asset_id: int, motion="zoom_in", duration_sec=5.0, animation_mode="ken_burns", wallpaper=None, alpha=False, easing="slow_fast_slow", extra_tags=None, auto_approve=False) -> dict[str, object]`.
* `generate_card_variants(kind: CardKind, payload: dict[str, object], count: int = 3, style_presets: list[str] | None = None, randomize: bool = True, duration_sec: float = 5.0, fps: int = 30, aspect_preset: AspectPreset = "landscape_16_9", extra_tags: list[str] | None = None, labels: list[str] | None = None, auto_approve: bool = False) -> list[dict[str, object]]`.


* Versão sincronizada em `pyproject.toml`, `src/broll_factory/__init__.py` e `index.html`: `"0.14.0"`.
* Repomix obrigatório com versão no nome: `repomix-broll-factory-v0.14.0.md`.

**Passos (ordem estrita):**

1. Ler `src/broll_factory/mcp_server.py`, `src/broll_factory/cli.py`, `pyproject.toml`, `src/broll_factory/__init__.py`, `scripts/pack_repomix.py`, `repomix.config.json`, `README.md` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Atualizar `src/broll_factory/mcp_server.py` e `src/broll_factory/cli.py`.
3. Criar `tests/test_v14_complete_e2e.py` validando MCP, CLI e todos os fluxos visuais/funcionais no Playwright Chromium real (`viewport={"width": 1440, "height": 900}`).
4. Atualizar `pyproject.toml` (`0.14.0`), `src/broll_factory/__init__.py` (`0.14.0`), `src/broll_factory/api/static/index.html` (`v0.14.0`) e `README.md`.
5. Executar auditoria final de limpeza/DRY em `src/` e `tests/` e rodar `ruff check . && mypy src tests && pytest -q`.
6. Executar `python scripts/pack_repomix.py` confirmando geração de `repomix-broll-factory-v0.14.0.md` e sincronização de `repomix.config.json`.
7. Executar o fluxo de release `v0.14.0`:
* Limpar artefatos antigos de `dist/` e rodar `python -m build`.
* Validar via `zipfile` todos os módulos e estáticos na wheel `dist/broll_factory-0.14.0-*.whl`.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.14.0` (`git tag -a v0.14.0 -m "Release v0.14.0"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que build local e tag `v0.14.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* `list_related_tags("invalido")` via MCP → `@tool_guard` retorna `{"ok": False, "error_code": "validation_error", ...}`.
* `generate_card_variants(..., count=99)` via MCP → `@tool_guard` retorna erro de validação (`1 <= count <= 6`).
* `dist/` contendo wheels antigos (`0.13.x`) → limpar `dist/` antes de `python -m build`.
* `repomix` ou `npx` ausente no `PATH` → parar no Circuit Breaker reportando ausência do binário.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && python scripts/pack_repomix.py && python -m build && python -c "import glob, pathlib, zipfile; from broll_factory import __version__; assert __version__ == '0.14.0'; rp = pathlib.Path(f'repomix-broll-factory-v{__version__}.md'); assert rp.exists() and rp.stat().st_size > 10000, rp; w = sorted(glob.glob(f'dist/broll_factory-{__version__}-*.whl'))[-1]; names = set(zipfile.ZipFile(w).namelist()); required = ('broll_factory/api/static/icons.js', 'broll_factory/api/static/curation_ui.js', 'broll_factory/api/static/favicon.svg', 'broll_factory/api/static/html_templates.js', 'broll_factory/api/static/index.html', 'broll_factory/api/static/styles.css', 'broll_factory/api/static/app.js', 'broll_factory/api/static/ui_helpers.js', 'broll_factory/api/static/card_studio.js'); missing = [r for r in required if r not in names]; assert not missing, missing"`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada (incluindo `tests/test_v14_complete_e2e.py`), `repomix-broll-factory-v0.14.0.md` gerado sem binários/logs/repomixes antigos, wheel `0.14.0` validada e tag `v0.14.0` confirmada via `git tag -l v0.14.0` (quando em repositório Git).
