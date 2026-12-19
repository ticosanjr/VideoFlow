## TL;DR

* **Objetivo:** Reformular completamente a WebUI do `broll-factory` (`v0.6.x` → `v0.7.0`) com arquitetura visual limpa e intuitiva (layout 2 colunas no Inbox com inspetor fixo, sub-abas em Ingestão & Criação, cards limpos na Galeria com Drawer lateral de detalhes/edição, Estúdio de Cards completo com Tweet/Manchete/Citação e Preview PNG lado a lado, Dropzone Drag-and-Drop, Dock global de jobs ativos, tooltips explicativos em todos os controles, feedback claro com spinners/toasts por severidade/modais de confirmação e painel de manutenção/MCP), completando os endpoints faltantes em `server.py`.
* **Plano:** 5 fases em ordem sequencial (`Fase 1` → `Fase 5`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix` atualizado + release `v0.7.0` concluída com PASS

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; usar CDN externa ou `innerHTML` com dados dinâmicos; quebrar qualquer marcador/ID validado pelos testes existentes.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Endpoints Faltantes na API FastAPI para Funcionalidades Básicas da WebUI [P0]

### TL;DR

Completa a API REST em `server.py` com endpoints de preview/criação de Headline e Quote, troca de status e deleção explícita de assets, ações de manutenção (`reindex`, `gc`, `backup`) e leitura de `mcp-config`, respeitando integralmente o middleware `API_TOKEN`. Validado por `pytest tests/test_api_webui_v7.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/renderer.py` | Confirmar assinaturas de `HeadlineCardPayload`, `QuoteCardPayload`, `render_headline_card`, `render_quote_card`, `render_preview_png` e templates `_HEADLINE_TEMPLATE`/`_QUOTE_TEMPLATE` |
| LER | `src/broll_factory/pipeline/maintenance.py` | Confirmar assinaturas de `reindex_embeddings`, `backfill_dhashes`, `garbage_collect`, `backup_database` |
| LER | `src/broll_factory/cli.py` | Reutilizar formato exato do JSON de `mcp-config` |
| EDITAR | `src/broll_factory/api/server.py` | Adicionar `/api/preview/headline`, `/api/preview/quote`, `/api/ingest/quote`, `POST /api/assets/{asset_id}/status`, `DELETE /api/assets/{asset_id}`, `/api/maintenance/reindex`, `/api/maintenance/gc`, `/api/maintenance/backup` e `GET /api/mcp-config` |
| CRIAR | `tests/test_api_webui_v7.py` | Testes HTTP de todos os novos endpoints, validações fail-closed, proteção `API_TOKEN` e limpeza de temporários |
| NÃO TOCAR | `src/broll_factory/api/static/` | Interface web será reescrita nas Fases 2–4 |

**Contratos e Invariantes:**

* Novos endpoints em `src/broll_factory/api/server.py` (todos cobertos pelo middleware existente de `API_TOKEN`):
* `POST /api/preview/headline` (body: `HeadlineCardPayload`) → `200 image/png` via `render_preview_png` em `asyncio.to_thread`, limpando PNG temporário em `finally`.
* `POST /api/preview/quote` (body: `QuoteCardPayload`) → `200 image/png` via `render_preview_png` em `asyncio.to_thread`, limpando PNG temporário em `finally`.
* `POST /api/ingest/quote` (body: `payload: QuoteCardPayload`, `extra_tags: list[str] = []`, `duration_sec: float = 5.0`) → valida `extra_tags` via `normalize_tag` e `duration_sec > 0` ANTES de renderizar; renderiza via `render_quote_card` (respeitando `settings.default_alpha_format` quando `alpha=True`), registra no `AssetRepository` (`inbox`, tags `tipo:quote` + `uso:alpha`/`uso:fullscreen` + `extra_tags`), extrai thumbnail, calcula `dhash`, indexa embedding se `search_engine` ativo e retorna `201 AssetRecord`.
* `POST /api/assets/{asset_id}/status` (body: `{"status": Literal["inbox", "approved", "rejected"]}`) → `200 AssetRecord` (`404` se inexistente).
* `DELETE /api/assets/{asset_id}` (query `delete_file: bool = True`) → `200 {"deleted": True, "asset_id": asset_id, "files_removed": bool}` (`404` se inexistente; quando `delete_file=True`, remove mídia e thumbnail com `unlink(missing_ok=True)` após ler registro e deleta linha do SQLite).
* `POST /api/maintenance/reindex` (body opcional `{"force": bool = False}`) → executa `backfill_dhashes(repo)` + `reindex_embeddings(repo, search_engine, force=force, run_backfill=False)` (ou apenas `backfill_dhashes` se `search_engine is None`, retornando `embeddings_skipped_reason`) via `asyncio.to_thread`; retorna `200 {"dhashes_updated": int, "indexed": int, "skipped": int, "errors": list[tuple[int, str]]}`.
* `POST /api/maintenance/gc` (body opcional `{"dry_run": bool = True}`) → executa `garbage_collect(settings, repo, dry_run=dry_run)` via `asyncio.to_thread`; retorna `200 GcReport`.
* `POST /api/maintenance/backup` → gera backup online consistente em `settings.data_dir / "backups" / f"broll-{timestamp_utc}.db"` via `backup_database(db_path, dest)` em `asyncio.to_thread`; retorna `200 {"backup_path": str, "size_bytes": int}` (`404` se `db_path` não existir).
* `GET /api/mcp-config` → retorna `200` com o mesmo payload JSON `{"mcpServers": {"broll-factory": {"command": ..., "args": ["mcp"], "cwd": ...}}}` apontando para `Path.cwd().resolve() / "broll-factory.bat"`.


* DRY em `server.py`: extrair helper interno `_render_preview_bytes(template_path, payload_dict, alpha, tmp_dir) -> bytes` compartilhado entre `/api/preview/tweet`, `/api/preview/headline` e `/api/preview/quote`, e helper `_register_rendered_card(...)` compartilhado entre `/api/ingest/manual-tweet`, `/api/ingest/headline` e `/api/ingest/quote`.

**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/renderer.py`, `src/broll_factory/pipeline/maintenance.py`, `src/broll_factory/cli.py` e `src/broll_factory/api/server.py`.
2. Refatorar os helpers `_render_preview_bytes` e `_register_rendered_card` em `src/broll_factory/api/server.py` e adicionar os 9 endpoints listados nos contratos.
3. Criar `tests/test_api_webui_v7.py` cobrindo: `/api/preview/headline`, `/api/preview/quote`, `/api/ingest/quote` (201 + 400 tag inválida antes do render), `POST /api/assets/{id}/status` (transição `approved` → `inbox`), `DELETE /api/assets/{id}` (com e sem `delete_file`, + 404), `/api/maintenance/reindex`, `/api/maintenance/gc` (`dry_run=True` preservando órfão e `dry_run=False` removendo), `/api/maintenance/backup` (arquivo criado e íntegro), `GET /api/mcp-config` e `401` quando `api_token` configurado.

**Edge Cases e Erros Previstos:**

* `POST /api/ingest/quote` com `extra_tags=["tag-invalida"]` ou `duration_sec <= 0` → HTTP `400` antes de iniciar Playwright.
* `DELETE /api/assets/9999` ou `POST /api/assets/9999/status` → HTTP `404`.
* `POST /api/maintenance/backup` quando arquivo SQLite não existe → HTTP `404`.
* `POST /api/preview/headline` ou `/api/preview/quote` falhando no Chromium → limpar arquivo temporário em `finally` e retornar erro HTTP explícito.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_api_webui_v7.py tests/test_api_and_mcp.py tests/test_api_mcp_v2.py tests/test_api_mcp_v3.py tests/test_api_v5.py tests/test_jobs_and_batch_api.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: Design System Profissional, Tooltips, Sub-abas e Estrutura Semântica da WebUI (`styles.css`, `index.html`) [P0]

### TL;DR

Reescreve completamente `styles.css` e `index.html` com visual dark studio moderno, hierarquia clara por painéis/sub-abas, Inbox em 2 colunas (fila + inspetor fixo de tags), Galeria limpa com Drawer lateral de edição, Estúdio de Cards unificado com preview lado a lado, tooltips `[data-tooltip]` em todos os controles, barra de progresso/jobs global, modal de confirmação e pilha de toasts por severidade, preservando todos os marcadores esperados pelos testes existentes. Validado por `pytest tests/test_ui_v5.py tests/test_api_mcp_v2.py tests/test_api_mcp_v3.py tests/test_jobs_and_batch_api.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `tests/test_ui_v5.py` | Conferir todas as strings, IDs e classes assercionadas em `GET /` e `/static/styles.css` |
| LER | `tests/test_ui_e2e_v6.py` | Conferir seletores usados pelo teste E2E atual |
| LER | `tests/test_api_mcp_v2.py` | Conferir strings validadas em `test_root_ui_has_manual_creation_section` |
| LER | `tests/test_api_mcp_v3.py` | Conferir strings validadas em `test_root_ui_has_sfx_tab` |
| LER | `tests/test_jobs_and_batch_api.py` | Conferir strings validadas em `test_root_ui_has_jobs_progress_and_batch_controls` |
| LER | `src/broll_factory/api/static/index.html` | Mapear todos os IDs existentes antes da reestruturação |
| EDITAR | `src/broll_factory/api/static/styles.css` | Novo design system responsivo (paleta refinada, cards de painel `.surface`, split 2 colunas `.inbox-split`, `.subtabs`, `.dropzone`, `[data-tooltip]`, `.drawer`, `.modal`, `.jobs-dock`, `.toast-stack` com severidade, `.is-loading` spinner) |
| EDITAR | `src/broll_factory/api/static/index.html` | Novo HTML semântico com `<label>`, textos explicativos, tooltips `[data-tooltip]`, sub-abas em Ingestão, Estúdio de Cards (Tweet/Manchete/Citação), Drawer lateral, Modal de confirmação e script `/static/ui_helpers.js` + `/static/app.js` |
| NÃO TOCAR | `src/broll_factory/api/server.py` | API já pronta na Fase 1 |

**Contratos e Invariantes:**

* Zero CDN externa (`https://cdn`, `unpkg`, `jsdelivr`, `fonts.googleapis` proibidos em HTML e CSS).
* Compatibilidade estrita com testes existentes: preservar todos os IDs e textos esperados nos 5 arquivos de teste lidos no passo 1, incluindo:
* Abas: `"Inbox"`, `"Acervo"`, `"Ingestão &amp; Criação"`, `"Entidades &amp; YouTube"`, `"Roteiro &amp; FCPXML"`, `"Diagnóstico &amp; Sistema"`.
* Painéis: `tab-inbox`, `tab-gallery`, `tab-ingest`, `tab-entities`, `tab-script`, `tab-system`.
* Textos/atributos: `"Criar Manual (Tweet / Headline)"`, `"Preview PNG"`, `"/api/preview/tweet"`, `"/api/ingest/manual-tweet"`, `"/api/ingest/headline"`, `"Efeitos Sonoros (SFX)"`, `"Músicas (BGM)"`, `"<audio"`, `"Gerar Pack SFX Inicial (8 efeitos)"`, `"Gerar Pack Músicas Inicial (4 beds)"`, `"/api/upload/sfx"`, `"sfx:whoosh"`, `"job-progress-bar"`, `"/api/jobs/ingest"`, `"/api/assets/batch-status"`, `"Aprovar Selecionados"`, `"Rejeitar Selecionados"`, `"batch-select"`, `"Fatiar para Entidade"`, `"Planejar B-rolls"`, `"Exportar FCPXML 1.9"`, `"API Token"`.
* Classes em `styles.css`: `.sidebar`, `.tab-panel`.


* Arquitetura visual obrigatória em `styles.css` e `index.html`:
* **Sidebar refinada:** logo + badge versão `v0.7`, status dot de conexão (`#api-status-dot`), navegação com contadores ao vivo (`#badge-inbox-count`, `#badge-jobs-count`) e cartão compacto de atalhos.
* **Sistema de Tooltips CSS puro (`[data-tooltip]`):** tooltip escuro elegante ao passar o mouse/focar (`:hover`, `:focus-visible`) sobre qualquer botão, badge `.help-tip` (`?`) ou campo com `data-tooltip="..."`, sem cortar fora da tela (`max-width: 280px`, `z-index: 80`).
* **Cabeçalhos de aba (`.page-header`):** cada uma das 6 abas abre com título claro + subtítulo de 1 linha explicando exatamente o propósito da tela e o fluxo recomendado.
* **Aba 1 — Inbox (`.inbox-split`):**
* Coluna esquerda (`.inbox-main`): barra de tipo (`Vídeos`, `Efeitos Sonoros (SFX)`, `Músicas (BGM)` com tooltips), barra de seleção em lote (`Selecionar todos`, contagem `#inbox-selected-count`, `Aprovar Selecionados`, `Rejeitar Selecionados`, `Rejeitar e Apagar Selecionados`) e `#queue`.
* Coluna direita fixa (`.inbox-inspector` com `position: sticky; top: 20px`): mostra o item ativo selecionado (`#inspector-title`, `#inspector-meta`, `#inspector-chips` com remoção por clique), editor de tags (`#tags-input`, erro inline `#tags-error`, botões agrupados por categoria `Entidade`, `Tipo`, `SFX`, `Música/Mood` com tooltips explicando a taxonomia `prefixo:slug`), botão `Salvar tags` e player `#sfx-preview-audio`.


* **Aba 2 — Acervo (Galeria):**
* Painel `.surface` de filtros com `<label>` explícitos e tooltips (Tipo, Status, Orientação, Tag(s), Busca textual/semântica, Ordenação, botão `Limpar filtros`).
* Barra de ações em lote da Galeria (`Selecionar página`, contador, `Aprovar`, `Rejeitar`, campo `#gallery-batch-tags` com botões `Adicionar tags` e `Remover tags`).
* Área `#gallery-results` (resultados semânticos em grid compacto) + `#gallery-grid` (cards limpos sem formulários pesados dentro do card) + barra de paginação.


* **Aba 3 — Ingestão & Criação (3 sub-abas `.subtab-btn` / `.subtab-panel`):**
* Sub-aba `urls`: Lote de URLs (`#ingest-urls`, `#ingest-tags`, `#ingest-fit-mode`, `#ingest-alpha`, `#ingest-ken-burns`, `#ingest-btn`, barra de progresso `#job-progress-wrap`/`#job-progress-bar`/`#job-progress-label`, `#ingest-report`) com explicação clara de como cada link (X, YouTube/Facebook, Site) é processado.
* Sub-aba `upload`: Dropzone Drag-and-Drop (`#upload-dropzone` + `#upload-file` + resumo do arquivo selecionado `#upload-file-info`), detecção/escolha de destino (`Vídeo/Imagem`, `SFX`, `Música`), opções condicionais (`#upload-fit-mode`, `#upload-motion`, `#upload-music-bpm`, `#upload-tags`, `#upload-auto-approve`), painel secundário para importar **pasta local** ou **URL de áudio** (SFX/Música) e cartões de **Starter Packs** (`Gerar Pack SFX Inicial (8 efeitos)` e `Gerar Pack Músicas Inicial (4 beds)`).
* Sub-aba `studio` ("Criar Manual (Tweet / Headline)"): layout 2 colunas (Esquerda: seletor de tipo `Tweet` / `Manchete (Headline)` / `Citação (Quote)` + campos claros com labels + tema `dark`/`light`, preset de câmera, duração, highlight, tags, alpha; Direita: painel sticky de **Preview PNG** instantâneo `#manual-preview-img` + estado vazio orientativo + botão `Preview PNG` e `Gerar B-roll`).


* **Aba 4 — Entidades & YouTube:** grid 2 colunas `.two-col` separando claramente **1. Descobrir entrevistas no YouTube** (com filtros `min_sec`/`max_sec`/`max_results`) e **2. Fatiar vídeo para biblioteca de entidade** (URL/arquivo, `entity_slug` com preview da tag `ent:...`, `max_clips`, `fit_mode`, `auto_approve`, barra de progresso e exibição clara de erros).
* **Aba 5 — Roteiro & FCPXML:** layout 2 colunas: Esquerda = área `.srt` (colar ou carregar arquivo) + controles rotulados (`min_score` com tooltip explicando o limiar 0.22, janela min/max, `include_sfx`, `include_music`, `music_query`, `project_name`, `fps`); Direita = cards de resumo de cobertura + barra visual de cobertura + sub-abas de resultado (`Matched`, `Gaps`, `SFX`, `Música`) + botão `Exportar FCPXML 1.9`.
* **Aba 6 — Diagnóstico & Sistema:**
* Cards de métricas + breakdown visual de uso de disco por diretório.
* Painel **Manutenção do Banco** (`Reindexar Embeddings & dHash`, `Auditar Órfãos (Dry-Run)`, `Limpar Órfãos`, `Criar Backup SQLite`) com saída clara em `#maintenance-output`.
* Painel **Diagnóstico (Doctor)** com badges `OK`/`WARN`/`FAIL` e dicas acionáveis.
* Painel **Integração MCP & Segurança LAN** (bloco JSON `#mcp-config-code` + botão `Copiar JSON MCP` + configuração de `API Token`).


* **Overlays globais:**
* `#jobs-dock`: barra/dock discreta no canto inferior direito mostrando jobs ativos mesmo ao trocar de aba.
* `#asset-drawer`: gaveta lateral deslizante para inspecionar e editar metadados completos de qualquer asset da Galeria (mídia em destaque, `title`, `description`, `bpm`/`musical_key` condicionais, `creator`, `license`, `license_version`, `attribution_required`, editor de tags por chips, troca de status `inbox`/`approved`/`rejected`, copiar caminho, baixar e excluir).
* `#confirm-modal`: modal acessível (`role="dialog"`, `aria-modal="true"`) para confirmar ações destrutivas.
* `#toast-stack` + `#toast` (suportando severidade `info`/`success`/`warn`/`error`).


* Incluir `<script src="/static/ui_helpers.js"></script>` imediatamente antes de `<script src="/static/app.js"></script>` em `index.html`.



**Passos (ordem estrita):**

1. Ler `tests/test_ui_v5.py`, `tests/test_ui_e2e_v6.py`, `tests/test_api_mcp_v2.py`, `tests/test_api_mcp_v3.py`, `tests/test_jobs_and_batch_api.py` e `src/broll_factory/api/static/index.html`.
2. Reescrever `src/broll_factory/api/static/styles.css` com o novo design system completo, responsivo e sem dependência externa.
3. Reescrever `src/broll_factory/api/static/index.html` com estrutura limpa, labels, tooltips, sub-abas, inspetor fixo no Inbox, Drawer, Modal e Dock de jobs (mantendo todos os marcadores exigidos pelos testes existentes).
4. Criar placeholder mínimo funcional temporário apenas? **PROIBIDO** (não criar stubs/placeholders). Se `test_ui_e2e_v6.py` carrega `/static/ui_helpers.js`, criar nesta fase apenas `styles.css` e `index.html` **SEM** quebrar testes — para evitar `404` de `ui_helpers.js` antes da Fase 3, adicionar a tag `<script src="/static/ui_helpers.js"></script>` na Fase 3 (quando `ui_helpers.js` for criado), garantindo que a Fase 2 passe isolada com `pytest` verde!

**Edge Cases e Erros Previstos:**

* Teste `test_ui_v5.py` verificando ausência de CDN (`https://cdn`, `unpkg`, `jsdelivr`, `fonts.googleapis`) → zero URLs externas em `index.html` e `styles.css`.
* Teste `test_jobs_and_batch_api.py` e `test_api_mcp_v2.py` verificando `data-endpoint` e textos exatos em `GET /` → validar todos os textos diretamente rodando a suíte na validação da fase.
* Telas estreitas (`<= 960px`) → `.inbox-split` e `.two-col` colapsam para 1 coluna com `position: static` no inspetor.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ui_v5.py tests/test_api_mcp_v2.py tests/test_api_mcp_v3.py tests/test_jobs_and_batch_api.py tests/test_ui_e2e_v6.py -q`
* **PASS:** exit code 0 e 100% dos testes aprovados (incluindo E2E atual).

## Fase 3: Camada JS Modular (`ui_helpers.js`) e Reformulação do Inbox + Galeria/Drawer (`app.js` Parte 1) [P0]

### TL;DR

Cria `ui_helpers.js` (toasts tipados por severidade, parsing humano de erros HTTP, `withLoading` com spinner, `confirmDialog`, `JobsDock` global persistente entre abas, validador inline de tags e controlador do Drawer lateral) e atualiza `index.html` + `app.js` com Inbox em 2 colunas (inspetor fixo, chips removíveis, navegação por teclado `J`/`K`/`Setas`) e Galeria limpa com edição via Drawer e ações em lote (status + adicionar/remover tags). Validado por `pytest tests/test_ui_v5.py tests/test_ui_e2e_v6.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/static/index.html` | Confirmar IDs exatos dos novos painéis, inspetor, drawer, modal e dock |
| LER | `src/broll_factory/api/static/app.js` | Mapearpeer funções atuais que serão modularizadas/preservadas |
| CRIAR | `src/broll_factory/api/static/ui_helpers.js` | Runtime compartilhado `window.__BrollUI` (DOM seguro, `apiFetch`, `formatApiError`, toasts por severidade, `withLoading`, `confirmDialog`, `validateTagsInput`, `JobsDock`, contadores da sidebar e Drawer de Asset) |
| EDITAR | `src/broll_factory/api/static/index.html` | Registrar `<script src="/static/ui_helpers.js"></script>` antes de `/static/app.js` |
| EDITAR | `src/broll_factory/api/static/app.js` | Integrar `window.__BrollUI`, reescrever Inbox (inspetor fixo, chips removíveis, navegação `J`/`K`/`ArrowDown`/`ArrowUp`, confirmação em deleção) e Galeria (cards limpos + abertura do Drawer + status/tags em lote com remoção) |
| NÃO TOCAR | `src/broll_factory/api/server.py` | Contratos REST congelados na Fase 1 |

**Contratos e Invariantes:**

* Zero `innerHTML` tanto em `ui_helpers.js` quanto em `app.js` (construção 100% via `document.createElement` e `textContent`).
* `window.__BrollUI` em `src/broll_factory/api/static/ui_helpers.js`:
* `$(id)`, `el(tag, className, text)`, `getToken()`, `mediaUrl(kind, assetId)`, `parseTags(text)`.
* `formatApiError(status, rawText) -> string`: tenta `JSON.parse(rawText)` extraindo `detail` (string ou lista de erros Pydantic `loc: msg`), devolvendo mensagem curta e legível em português (em `401`, orienta configurar o `API Token`).
* `toast(message, level = "info")`: suporta `"info"`, `"success"`, `"warn"`, `"error"`; renderiza card com ícone/borda colorida + botão `×` no `#toast-stack` (e atualiza `#toast` para retrocompatibilidade).
* `apiFetch(path, options)`: envia `X-API-Key` se token salvo, lança `Error(formatApiError(...))` em `!response.ok`.
* `withLoading(button, asyncFn, loadingLabel?)`: desabilita botão, adiciona classe `.is-loading`, restaura texto/estado em `finally` (impede cliques duplos).
* `confirmDialog({ title, message, confirmLabel, danger }) -> Promise<boolean>`: controla `#confirm-modal`, fecha em `Esc`, botão cancelar ou backdrop; resolve `true`/`false`.
* `validateTags(tags) -> { valid: string[], invalid: string[] }`: valida localmente regex `^(ent|tipo|tema|uso|sfx|music|mood):[a-z0-9]+(?:-[a-z0-9]+)*$` para feedback inline imediato antes do envio à API.
* `JobsDock`: `track(jobId, label, inlineUi, onDone)` mantém mapa de jobs ativos no `#jobs-dock`, atualiza `#badge-jobs-count`, exibe erros claramente no card do job e continua ativo ao trocar de aba.
* `refreshBadges()`: consulta `GET /api/stats` (ou `/api/health` + `/api/stats`) para atualizar `#api-status-dot` (online/offline) e `#badge-inbox-count`.


* **Inbox (`app.js`):**
* `setActive(index)`: atualiza classe `.active` in-place (sem destruir DOM, preservando checkboxes), e atualiza o painel direito fixo (`renderInspector(asset)`): título, dimensões/duração/BPM/LUFS, chips removíveis de tag (clicar no `×` do chip salva via `PUT /api/assets/{id}/tags` imediatamente), input `#tags-input` com validação inline e preview de áudio.
* Atalhos de teclado (ativos apenas em `#tab-inbox.active` e fora de `INPUT`/`TEXTAREA`/`SELECT`):
* `ArrowDown` / `j` → próximo card (`scrollIntoView({ block: "nearest" })`)
* `ArrowUp` / `k` → card anterior
* `a` / `A` → aprovar item ativo (toast `success`)
* `d` / `D` → rejeitar item ativo (`Shift+D` rejeita e apaga do disco)
* `t` / `T` → focar `#tags-input`
* `Space` → tocar/pausar áudio (SFX/Música) ou vídeo do item ativo


* Botão `Rejeitar e apagar` no card e `Rejeitar e Apagar Selecionados` no lote pedem `confirmDialog` antes de apagar arquivos do disco (enquanto `Shift+D` segue imediato para triagem rápida por teclado).
* Empty state do Inbox exibe botão de ação rápida `Ir para Ingestão & Criação`.


* **Galeria + Drawer (`app.js`):**
* Cards limpos em `#gallery-grid`: checkbox de lote, preview de mídia (`<video>` com poster ou waveform + `<audio>`), título, badges (status, duração, orientação/resolução, BPM, LUFS), até 4 chips de tags (+ contador `+N`), e 3 ações compactas (`Detalhes / Editar`, `Copiar caminho`, `Baixar`).
* Clicar em `Detalhes / Editar` abre `#asset-drawer` com:
* Player em destaque + metadados técnicos (`ID`, `media_type`, `width x height`, `has_alpha`, `use_count`, `last_used_at`, `source_url` clicável se http/https).
* Campos editáveis rotulados: `Título`, `Descrição`, `Creator`, `Licença`, `Versão da licença`, checkbox `Requer atribuição`, e **somente para áudio/música** `BPM` e `Tom musical` (para SFX também exibe `peak_offset_sec` somente leitura ou editável).
* Editor de tags por chips removíveis + input de adição com validação inline.
* Seletor de status (`inbox` / `approved` / `rejected` via `POST /api/assets/{id}/status`), botão `Salvar alterações` (`PATCH /api/assets/{id}` com `withLoading`) e botão `Excluir permanentemente` (`DELETE /api/assets/{id}?delete_file=true` com `confirmDialog`).


* Barra de lote na Galeria: botões `Aprovar`, `Rejeitar`, `Adicionar tags` e `Remover tags` (`POST /api/assets/batch-tags` com `remove_tags`).



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/static/index.html`, `src/broll_factory/api/static/app.js`, `tests/test_ui_v5.py` e `tests/test_ui_e2e_v6.py`.
2. Criar `src/broll_factory/api/static/ui_helpers.js` implementando `window.__BrollUI` sem `innerHTML`.
3. Editar `src/broll_factory/api/static/index.html` incluindo `<script src="/static/ui_helpers.js"></script>` antes de `/static/app.js`.
4. Atualizar `src/broll_factory/api/static/app.js` integrando `window.__BrollUI` e implementando a nova lógica completa de navegação, Inbox (2 colunas + inspetor fixo + chips + teclado) e Galeria + Drawer lateral (mantendo temporariamente funcionando as demais abas já existentes até a Fase 4).
5. Executar `tests/test_ui_v5.py` e `tests/test_ui_e2e_v6.py` confirmando zero regressão e funcionamento real no Chromium.

**Edge Cases e Erros Previstos:**

* Erro 422 do FastAPI retornando `{"detail": [{"loc": ["body", "bpm"], "msg": "..."}]}` → `formatApiError` formata em texto legível sem despejar JSON bruto no toast.
* Tag inválida digitada em `#tags-input` → mostra erro inline `#tags-error` explicando `prefixo:slug` e os 7 prefixos aceitos antes de chamar a API.
* `Esc` pressionado com `#confirm-modal` ou `#asset-drawer` aberto → fecha o overlay ativo sem disparar atalhos do Inbox.
* Checkbox marcado na fila do Inbox + hover sobre outro card → `setActive` não recria DOM e preserva todos os checkboxes marcados.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ui_v5.py tests/test_ui_e2e_v6.py -q`
* **PASS:** exit code 0 e 100% dos testes (incluindo Playwright E2E) aprovados.

## Fase 4: Fluxos Completos da WebUI — Sub-abas de Ingestão, Dropzone, Estúdio de Cards, Entidades, Roteiro e Manutenção (`app.js` Parte 2) [P1]

### TL;DR

Conclui a atualização de `app.js` ligando todos os novos fluxos das abas 3–6: sub-abas de Ingestão (`URLs em Lote` com `fit_mode`/`ken_burns`, Dropzone Drag-and-Drop multi-arquivo com auto-detecção + ingestão por pasta/URL de áudio, Estúdio de Cards unificado para Tweet/Manchete/Citação com Preview PNG lado a lado), Entidades & YouTube com filtros de duração e `fit_mode`, Roteiro & FCPXML com barra de cobertura e sub-abas de resultado, e Diagnóstico & Sistema com manutenção (`reindex`/`gc`/`backup`) e cópia do JSON MCP. Validado por `pytest tests/test_ui_v5.py tests/test_ui_e2e_v6.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/static/index.html` | Conferir IDs exatos das sub-abas de Ingestão, Estúdio de Cards, Entidades, Roteiro e Sistema |
| LER | `src/broll_factory/api/static/ui_helpers.js` | Reutilizar `apiFetch`, `toast`, `withLoading`, `confirmDialog`, `JobsDock`, `validateTags`, `refreshBadges` |
| EDITAR | `src/broll_factory/api/static/app.js` | Implementar toda a lógica das abas Ingestão & Criação (3 sub-abas), Entidades & YouTube, Roteiro & FCPXML e Diagnóstico & Sistema com feedback rico e loading states |
| NÃO TOCAR | `src/broll_factory/api/server.py` | Contratos REST já finalizados na Fase 1 |

**Contratos e Invariantes:**

* **Aba 3 — Ingestão & Criação (`app.js`):**
* Navegação de sub-abas (`.subtab-btn` / `.subtab-panel`): `urls`, `upload`, `studio`.
* **Sub-aba `urls`:**
* Valida URLs não vazias e `validateTags` antes do POST.
* Envia `urls`, `extra_tags`, `alpha`, `include_ken_burns` e `fit_mode` para `POST /api/jobs/ingest` dentro de `withLoading`.
* Registra no `JobsDock.track(...)` atualizando também a barra inline `#job-progress-wrap` e exibindo lista detalhada de erros caso algum link falhe (sem esconder mensagens).


* **Sub-aba `upload`:**
* Dropzone `#upload-dropzone`: suporta `dragover`/`dragleave`/`drop` e clique para abrir `#upload-file` (suporta `multiple`); exibe nome, tamanho formatado (KB/MB) e tipo auto-detectado (`.wav/.mp3/.ogg/.flac/.m4a/.aac` → áudio; `.mp4/.mov/.mkv/.webm/.png/.jpg/.jpeg/.webp` → vídeo/imagem).
* Envia arquivos sequencialmente com feedback de progresso (`Enviando 1/3...`) para `/api/upload/media`, `/api/upload/sfx` ou `/api/upload/music`, respeitando `fit_mode`, `motion`, `bpm` (omitindo quando vazio) e `auto_approve`.
* Painel secundário **Importar Pasta Local ou URL de Áudio**: chama `/api/sfx/ingest-folder`, `/api/sfx/ingest-url`, `/api/music/ingest-folder` ou `/api/music/ingest-url` com `withLoading` e relatório de criados/erros.
* Starter Packs (`#seed-sfx-btn`, `#seed-music-btn`): executam dentro de `withLoading`, exibem toast `success` e atualizam contadores da sidebar.


* **Sub-aba `studio` (Estúdio de Cards):**
* Seletor de modo `tweet` / `headline` / `quote` exibindo somente os campos relevantes daquele card (eliminando confusão visual entre campos de Tweet e Manchete).
* Botão `Preview PNG` chama `/api/preview/tweet`, `/api/preview/headline` ou `/api/preview/quote` conforme o modo ativo, dentro de `withLoading`, revogando o ObjectURL anterior.
* Botões `Gerar B-roll (tweet)` (`/api/ingest/manual-tweet`), `Gerar B-roll (headline)` (`/api/ingest/headline`) e `Gerar B-roll (citação)` (`/api/ingest/quote`) validam campos obrigatórios + tags inline, respeitam `theme`, `camera_preset`, `duration_sec` e `alpha`, exibem toast `success` com link/ação para ir ao Inbox e atualizam badges.




* **Aba 4 — Entidades & YouTube (`app.js`):**
* `discover-btn`: envia `query`, `max_results`, `min_sec`, `max_sec` dentro de `withLoading`; exibe cards limpos com título, canal, duração formatada (`mm:ss`) e botão `Fatiar para Entidade`.
* `slice-submit-btn`: valida `url_or_path` e `entity_slug` (`^[a-z0-9]+(?:-[a-z0-9]+)*$`) inline; envia `fit_mode` para `POST /api/jobs/slice-entity` e monitora via `JobsDock.track` mostrando erros claramente se falhar.


* **Aba 5 — Roteiro & FCPXML (`app.js`):**
* Suporta arrastar/carregar `.srt` ou colar texto.
* `script-match-btn`: envia `srt_content`, `min_score`, `min_window_sec`, `max_window_sec`, `include_sfx`, `include_music`, `music_query` dentro de `withLoading`; atualiza barra visual de cobertura (`0%`–`100%`) e sub-abas de resultado (`Matched`, `Gaps`, `SFX`, `Música`) mantendo os containers `#script-matched-list`, `#script-gaps-list`, `#script-sfx-list`, `#script-music-list`.
* `script-export-btn`: envia `plan`, `project_name` e `fps` para `POST /api/export/fcpxml` dentro de `withLoading` e dispara download com nome `{project_name}.fcpxml`.


* **Aba 6 — Diagnóstico & Sistema (`app.js`):**
* Carrega em paralelo `GET /api/stats`, `GET /api/doctor` e `GET /api/mcp-config`.
* Exibe barra visual de uso de disco por pasta (`media`, `sfx`, `music`, `thumbs`, `db`) e top entidades/moods/SFX.
* Botões de manutenção com `withLoading`:
* `Reindexar` → `POST /api/maintenance/reindex`
* `Auditar Órfãos (Dry-Run)` → `POST /api/maintenance/gc` (`dry_run: true`)
* `Limpar Órfãos` → `confirmDialog(...)` → `POST /api/maintenance/gc` (`dry_run: false`)
* `Backup do Banco` → `POST /api/maintenance/backup`


* Botão `Copiar JSON MCP` copia o JSON de `#mcp-config-code` para o clipboard com toast `success`.
* Salvar `API Token` limpa erro 401 e recarrega `loadSystem()` + `loadQueue()` + `refreshBadges()`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/static/index.html`, `src/broll_factory/api/static/ui_helpers.js` e `src/broll_factory/api/static/app.js`.
2. Atualizar `src/broll_factory/api/static/app.js` implementando integralmente todos os fluxos das abas 3–6 com feedback claro, zero `innerHTML` e tratamento limpo de erros.
3. Rodar validação garantindo que todos os testes de UI e E2E existentes continuam verdes.

**Edge Cases e Erros Previstos:**

* Upload de arquivo não suportado arrastado na Dropzone → exibir toast `error` legível vindo do `formatApiError` sem travar o botão em `.is-loading`.
* `Entity slug` digitado com maiúsculas ou espaços (ex.: `"Sam Altman"`) → mostrar aviso inline sugerindo `"sam-altman"` antes de enviar ao backend.
* `Backup` ou `GC` clicado quando a API retorna erro → exibir mensagem formatada em `#maintenance-output` e toast `error`, sempre removendo `.is-loading`.
* `navigator.clipboard.writeText` bloqueado em contexto HTTP não-localhost → fallback exibindo toast `info` ou selecionando texto sem exceção não tratada.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ui_v5.py tests/test_ui_e2e_v6.py tests/test_api_webui_v7.py -q`
* **PASS:** exit code 0 e 100% dos testes aprovados.

## Fase 5: Suíte E2E Completa da WebUI v0.7 no Playwright, Bump `v0.7.0`, `repomix` e Release [P1]

### TL;DR

Adiciona testes E2E reais em Playwright cobrindo todas as melhorias da WebUI v0.7 (zero erros JS no console em todas as 6 abas, inspetor fixo do Inbox + chips removíveis + navegação por teclado, Drawer lateral na Galeria, sub-abas de Ingestão + Estúdio de Cards Quote/Headline/Tweet, manutenção e MCP Config), promove versão para `0.7.0`, atualiza `README.md` e `repomix` e executa a release `v0.7.0`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `tests/test_ui_e2e_v6.py` | Reutilizar padrão enxuto de boot do servidor efêmero `uvicorn` em thread |
| LER | `pyproject.toml` | Confirmar `version` atual e `[tool.setuptools.package-data]` empacotando `api/static/*.js` |
| LER | `repomix.config.json` | Confirmar inclusão de `src/**/*` (incluindo `ui_helpers.js`) |
| LER | `README.md` | Conferir seção da Interface Web |
| CRIAR | `tests/test_ui_v7_e2e.py` | Testes E2E reais em Playwright cobrindo as 6 abas, zero erros de console, tooltips, inspetor fixo + chips, Drawer da Galeria, Estúdio de Cards, manutenção GC dry-run e cópia MCP |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.7.0"` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.7.0"` |
| EDITAR | `README.md` | Atualizar documentação da WebUI v0.7 (Inbox 2 colunas, Galeria + Drawer, Estúdio de Cards Tweet/Headline/Quote, Dropzone, Manutenção/MCP na UI) |

**Contratos e Invariantes:**

* `tests/test_ui_v7_e2e.py` deve:
* Capturar `page.on("pageerror", ...)` e erros `console.error` (exceto quando o teste provoca intencionalmente um `400`/`401`) e assertar lista vazia de erros JS ao navegar pelas 6 abas.
* Verificar presença de tooltips `[data-tooltip]` nas abas principais.
* Validar Inbox split: editor de tags (`#tags-input`) visível lado a lado, tecla `j`/`ArrowDown` navega para o próximo card sem destruir checkboxes, adicionar e remover tag via chip funciona contra a API real.
* Validar Galeria + Drawer: clicar em `Detalhes / Editar` abre `#asset-drawer`, editar título/creator e salvar persiste no SQLite (`repo.get_asset`), pressionar `Escape` fecha o Drawer.
* Validar Ingestão & Criação: alternar sub-abas `urls`, `upload` e `studio`; no Estúdio alternar para `Citação (Quote)`, gerar `Preview PNG` e gerar B-roll (`/api/ingest/quote`), confirmando criação no banco.
* Validar Diagnóstico & Sistema: conferir `#mcp-config-code` contendo `"broll-factory"`, clicar em `Auditar Órfãos (Dry-Run)` e validar saída no `#maintenance-output`.


* Wheel `dist/broll_factory-0.7.0-*.whl` deve obrigatoriamente conter `broll_factory/api/static/index.html`, `broll_factory/api/static/styles.css`, `broll_factory/api/static/app.js`, `broll_factory/api/static/ui_helpers.js` e `broll_factory/render/templates/_common.js`.

**Passos (ordem estrita):**

1. Ler `tests/test_ui_e2e_v6.py`, `pyproject.toml`, `src/broll_factory/__init__.py`, `repomix.config.json`, `README.md` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Criar `tests/test_ui_v7_e2e.py` com encerramento garantido do servidor `uvicorn` e browser Playwright em `finally`.
3. Atualizar `pyproject.toml` (`version = "0.7.0"`), `src/broll_factory/__init__.py` (`__version__ = "0.7.0"`) e `README.md`.
4. Executar auditoria final de limpeza/DRY em `src/` e `tests/` e rodar a suíte completa `ruff check . && mypy src tests && pytest -q`.
5. Executar `repomix` (ou `npx -y repomix` se não instalado globalmente) confirmando inclusão de `ui_helpers.js`, `app.js`, `styles.css`, `index.html` e exclusão de binários/caches.
6. Executar o fluxo de release `v0.7.0`:
* Limpar artefatos antigos de `dist/` e executar `python -m build`.
* Validar via `zipfile` todos os arquivos estáticos (incluindo `ui_helpers.js`) e templates dentro de `dist/broll_factory-0.7.0-*.whl`.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.7.0` (`git tag -a v0.7.0 -m "Release v0.7.0"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que o build local e a tag `v0.7.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* `test_ui_v5.py` exigindo ausência de `innerHTML` em `app.js` → verificar ausência de `innerHTML` também em `ui_helpers.js` dentro de `tests/test_ui_v7_e2e.py`.
* `dist/` contendo wheels antigos (`0.6.x`) → limpar `dist/` antes de `python -m build`.
* `repomix` ausente no `PATH` → parar no Circuit Breaker reportando a ausência do binário.
* `repomix` ou `npx` ausente no `PATH` → parar no Circuit Breaker reportando a ausência do binário.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && npx -y repomix && python -m build && python -c "import glob, zipfile; w = sorted(glob.glob('dist/broll_factory-0.7.0-*.whl'))[-1]; names = set(zipfile.ZipFile(w).namelist()); required = ('broll_factory/api/static/index.html', 'broll_factory/api/static/styles.css', 'broll_factory/api/static/app.js', 'broll_factory/api/static/ui_helpers.js', 'broll_factory/render/templates/_common.js'); missing = [r for r in required if r not in names]; assert not missing, missing"`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada (incluindo `tests/test_ui_v7_e2e.py` e `tests/test_ui_e2e_v6.py`), `repomix` atualizado sem mídia binária/caches, wheel `0.7.0` contendo `ui_helpers.js` e todos os estáticos, e tag `v0.7.0` confirmada via `git tag -l v0.7.0` (quando em repositório Git).
