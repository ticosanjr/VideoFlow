## TL;DR

* **Objetivo:** Corrigir os bugs P0/P1 e gargalos reais auditados na `v0.6.0` do `broll-factory` (`v0.6.0` → `v0.6.1`): launcher `broll-factory.bat` (`mcp` sem argumento duplicado, `BROWSER_HOST` para `0.0.0.0`, `pause` mantido em todos os modos exceto `mcp`), token base-36 com parte fracionária em `extractors/tweet.py`, retry em `http_utils.py`, UI `app.js` sem destruir o DOM no `mouseenter` + guard de aba ativa + teste E2E real em Playwright, eliminação do gargalo N+1 no SQLite em `search/embedder.py`, single-pass FFmpeg em `slice_video_into_brolls`/`normalize_sfx`, DRY de `download_audio_section`, reúso de Chromium por worker em `renderer.py` e limpeza de código morto.
* **Plano:** 5 fases em ordem sequencial (`Fase 1` → `Fase 5`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix` atualizado + release `v0.6.1` concluída com PASS

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; criar abstrações fora do especificado.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` / `encoding="utf-8-sig"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Correções P0 em `broll-factory.bat`, `_syndication_token` e Retry HTTP (`http_utils.py`) [P0]

### TL;DR

Corrige a duplicação de argumento em `broll-factory.bat mcp`, o bind LAN `0.0.0.0` em `:mode_open`, o parsing de `TORCH_CUDA_INDEX_URL` e a checagem de `errorlevel` de `seed-sfx` (mantendo `pause` em todos os modos exceto `mcp`), corrige `_syndication_token` com conversão fracionária base-36 em `tweet.py` e adiciona retry/backoff com `Retry-After` em `http_utils.py`. Validado por `pytest tests/test_bat_scripts.py tests/test_io_http_and_db_v6.py tests/test_extractors.py tests/test_ingest_hardening_v6.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| EDITAR | `broll-factory.bat` | Corrigir `:mode_mcp` sem `%*` duplicado, usar `BROWSER_HOST=127.0.0.1` quando `API_HOST=0.0.0.0`, parsing limpo de `TORCH_CUDA_INDEX_URL`, validar `errorlevel` entre `seed-sfx` e `seed-music`, manter `pause` exceto em `mcp` |
| EDITAR | `src/broll_factory/extractors/tweet.py` | Corrigir `_syndication_token` incluindo parte fracionária em base-36 (compatível com `react-tweet`), pre-check `Content-Length` em `download_image_as_data_uri` e remover código morto |
| EDITAR | `src/broll_factory/http_utils.py` | Respeitar header `Retry-After` (limitado a `5.0s`) em `request_with_retry` e adicionar retry em `429`/`5xx`/timeout em `download_with_limit` |
| EDITAR | `tests/test_bat_scripts.py` | Validar ausência de `mcp %*`, presença de `BROWSER_HOST` para `0.0.0.0`, erro separado após `seed-sfx` e `pause` preservado nos modos não-MCP |
| EDITAR | `tests/test_io_http_and_db_v6.py` | Cobrir retry em `download_with_limit` (429/503 → 200) e header `Retry-After` em `request_with_retry` |
| EDITAR | `tests/test_extractors.py` | Validar `_syndication_token` em IDs reais de 19 dígitos (contendo parte fracionária base-36, nunca truncado em inteiro puro) |

**Contratos e Invariantes:**

* `broll-factory.bat` (ASCII puro, CRLF, cabeçalho `@echo off` / `setlocal enabledelayedexpansion` / `cd /d "%~dp0"`):
* `:mode_mcp`: **ZERO** `echo` em `stdout` e **ZERO** `pause`. Remove `mcp` de `%1` e encaminha argumentos restantes sem usar `%*` (acumular em loop `shift` em `MCP_ARGS` e executar `".venv\Scripts\broll-factory.exe" mcp!MCP_ARGS!`, propagando `exit /b %errorlevel%`).
* `CLI_MODE`: definir `set "CLI_MODE=1"` quando `%~1` não estiver vazio e `set "CLI_MODE="` ao entrar em `:menu`. Em todos os modos exceto `:mode_mcp`, manter `pause` ao final; se `defined CLI_MODE` encerrar com `exit /b %RC%`, caso contrário `goto :menu`.
* `:usage_error`: incluir `stats` na lista de uso (`[mcp install install-lite open update doctor mcp-config stats]`) em `stderr` (`1>&2`) e `exit /b 2`.
* `:install_common`:
* Ler `TORCH_CUDA_INDEX_URL` do `.env` via Python (strip de espaços, aspas e comentários `#`; manter default `[https://download.pytorch.org/whl/cu124](https://download.pytorch.org/whl/cu124)` se ausente ou vazio).
* Checar `if errorlevel 1 goto :fail` imediatamente após `seed-sfx` E novamente após `seed-music`.


* `:mode_open`:
* Derivar `set "BROWSER_HOST=%API_HOST%"` e, se `/I "%API_HOST%"=="0.0.0.0"` ou `"%API_HOST%"=="::"`, definir `set "BROWSER_HOST=127.0.0.1"`.
* Usar `set "URL=http://%BROWSER_HOST%:%API_PORT%"` para `/api/health`, waiter e abertura do navegador, mantendo `"%VENV_EXE%" serve --host %API_HOST% --port %API_PORT%`.




* `_syndication_token(tweet_id: str) -> str` em `src/broll_factory/extractors/tweet.py`:
* Calcula `value = abs((int(tweet_id) / 1e15) * math.pi)`.
* Converte parte inteira e até 11 dígitos fracionários para base 36 (`int_part = int(value)`, `frac = value - int_part`, multiplicando `frac *= 36` iterativamente), concatena `f"{int_b36}.{frac_b36}"` e aplica `re.sub(r"(0+|\.)", "", raw)`.
* Nunca retorna string vazia (fallback `"1"`).
* Remover `_MAX_IMAGE_BYTES`, `parse_manual_tweet_json` e `loads_tweet_json` não utilizados (confirmar com busca em `src/` e `tests/` antes de remover).
* Em `download_image_as_data_uri`: verificar `Content-Length` antes de iterar chunks.


* `src/broll_factory/http_utils.py`:
* Helper `_retry_delay_for(response: httpx.Response, fallback: float, max_retry_after: float = 5.0) -> float`: se header `Retry-After` for numérico positivo, retorna `min(float(val), max_retry_after)`; caso contrário retorna `fallback`.
* `request_with_retry`: usa `_retry_delay_for(response, delays[attempt])`.
* `download_with_limit(..., retry_delays: Sequence[float] | None = None)`: faz retry em `httpx.TimeoutException` ou `response.status_code in RETRY_STATUS_CODES` limpando `tmp` entre tentativas antes de falhar.



**Passos (ordem estrita):**

1. Ler `broll-factory.bat`, `src/broll_factory/extractors/tweet.py`, `src/broll_factory/http_utils.py`, `tests/test_bat_scripts.py`, `tests/test_io_http_and_db_v6.py` e `tests/test_extractors.py`.
2. Atualizar `broll-factory.bat` preservando ASCII estrito e quebras de linha CRLF.
3. Atualizar `src/broll_factory/extractors/tweet.py` corrigindo `_syndication_token`, adicionando pre-check `Content-Length` em `download_image_as_data_uri` e removendo código morto (após confirmar ausência de uso em `tests/test_extractors.py`).
4. Atualizar `src/broll_factory/http_utils.py` com `_retry_delay_for` e retry no stream de `download_with_limit`.
5. Atualizar `tests/test_bat_scripts.py`, `tests/test_io_http_and_db_v6.py` e `tests/test_extractors.py` cobrindo cada correção.

**Edge Cases e Erros Previstos:**

* `broll-factory.bat mcp` chamado sem argumentos extras → executa `".venv\Scripts\broll-factory.exe" mcp` (sem duplicar `mcp`, sem stdout, sem `pause`).
* `broll-factory.bat mcp --data-dir "C:\meus dados"` → encaminha `--data-dir "C:\meus dados"` corretamente após `mcp`.
* `.env` com `TORCH_CUDA_INDEX_URL=` vazio → mantém default `[https://download.pytorch.org/whl/cu124](https://download.pytorch.org/whl/cu124)`.
* `_syndication_token("20")` (valor `< 1.0`, parte inteira `0`) → gera dígitos da fração base-36 (não retorna `"1"` fixo).
* `download_with_limit` recebendo 1º `503` e 2º `200` → baixa completo sem deixar `.tmp` órfão; se exceder `max_bytes` no 1º `200`, não faz retry e lança `DownloadTooLargeError`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_bat_scripts.py tests/test_io_http_and_db_v6.py tests/test_extractors.py tests/test_ingest_hardening_v6.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: Correções P0/P1 na Interface Web (`app.js`, `index.html`, `server.py`) e Teste E2E Real em Playwright [P0]

### TL;DR

Corrige a destruição do DOM no `mouseenter`/click do Inbox em `app.js`, restringe atalhos de teclado à aba `#tab-inbox.active`, corrige envio de `bpm=""` vazio no upload de música, exibe erros de fatiamento na UI, revoga ObjectURLs em previews, expõe filtros/campos da `v0.6.0` (orientação, `fit_mode`, `motion`, créditos) na UI e valida toda a interação real no navegador com Playwright. Validado por `pytest tests/test_ui_e2e_v6.py tests/test_ui_v5.py tests/test_api_v5.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/server.py` | Inspecionar assinaturas exatas de `GET /api/assets` (`tags`), `POST /api/upload/music` (`bpm`) e `POST /api/upload/media` (`fit_mode`, `motion`) |
| EDITAR | `src/broll_factory/api/server.py` | Garantir que `GET /api/assets` aceita múltiplas tags (`tags: list[str] |
| EDITAR | `src/broll_factory/api/static/index.html` | Atualizar label de versão (`v0.6`), adicionar seletores `orientation` na galeria e `fit_mode`/`motion` no upload de mídia |
| EDITAR | `src/broll_factory/api/static/app.js` | Corrigir `setActive` in-place sem `renderQueue()`, remover `mouseenter` duplicado, guardar atalhos por `#tab-inbox.active`, omitir `bpm` vazio, mostrar erros em `slice-submit-btn`, revogar ObjectURLs, enviar todas as tags na galeria e expor edição de `creator`/`license` + ações na busca semântica |
| CRIAR | `tests/test_ui_e2e_v6.py` | Teste E2E real via Playwright contra servidor local (`uvicorn` em thread na porta efêmera) validando hover no Inbox sem perder checkboxes, atalho `A` bloqueado fora do Inbox e upload de música sem BPM |

**Contratos e Invariantes:**

* `src/broll_factory/api/static/app.js`:
* `setActive(index)`:
* Calcula `nextIndex = Math.max(0, Math.min(index, Math.max(0, state.assets.length - 1)))`.
* **Proibido** chamar `renderQueue()` dentro de `setActive`.
* Atualiza apenas a classe `.active` nos filhos `.card` de `queueEl` (`node.classList.toggle("active", i === state.activeIndex)`).
* Só atualiza `tagsInput.value` se o `asset.id` ativo mudou (evita apagar o que o usuário começou a digitar).


* `cardFor(asset, index)`:
* Um único listener `mouseenter` no card: chama `setActive(index)` e, se vídeo, `playCardMedia(card)`.
* Listener `click` no card: se `event.target` for `INPUT`, `BUTTON`, `A`, `AUDIO` ou `VIDEO`, não dispara efeitos destrutivos; apenas chama `setActive(index)` (que é in-place e preserva `.checked` dos checkboxes).


* `keydown`:
* Mantém `?` funcionando globalmente (fora de inputs).
* Antes de processar `Space`, `A`, `D`, `T`, verifica `var inboxPanel = $("tab-inbox"); if (!inboxPanel || !inboxPanel.classList.contains("active")) { return; }`.


* `uploadFileTo(endpoint)`:
* Em `/api/upload/music`: só faz `form.append("bpm", bpmVal)` se `bpmVal.trim()` não estiver vazio.
* Em `/api/upload/media`: envia `fit_mode` e `motion` a partir dos `<select>` `#upload-fit-mode` e `#upload-motion` quando presentes.


* `manual-preview-btn`: guarda último ObjectURL em variável de módulo `lastPreviewObjectUrl` e chama `URL.revokeObjectURL(lastPreviewObjectUrl)` antes de atribuir o novo.
* `slice-submit-btn`: no `onDone(current)`, se `current.status === "failed"` ou `(current.errors || []).length > 0`, exibe a contagem e a primeira mensagem de erro no toast e em `#slice-progress-label`.
* `galleryCard(asset)`: adiciona campos editáveis `creator` e `license` enviados no `PATCH /api/assets/{id}`.
* `loadGallery(page)`: envia todas as tags em `parseTags(tagText)` (`params.append("tags", tag)`) e `orientation` se selecionado em `#gallery-orientation`.
* `gallery-semantic-btn`: em cada resultado semântico, inclui botão `Copiar caminho` e link/botão `Baixar` (`/media/{assetId}`).


* `src/broll_factory/api/server.py`:
* `GET /api/assets`: aceitar tanto `?tags=a,b` quanto `?tags=a&tags=b` (normalizando lista plana de tags não vazias).
* `POST /api/upload/music`: aceitar `bpm: str = Form("")` e converter para `float | None` (`None` quando string vazia; `400` se não numérico ou fora de `[30, 300]`).



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/server.py`, `src/broll_factory/api/static/index.html` e `src/broll_factory/api/static/app.js`.
2. Atualizar `src/broll_factory/api/server.py` para suportar múltiplas tags em `GET /api/assets` e `bpm` vazio em `POST /api/upload/music`.
3. Atualizar `src/broll_factory/api/static/index.html` preservando todas as marcas esperadas por `tests/test_ui_v5.py`, `tests/test_api_mcp_v2.py`, `tests/test_api_mcp_v3.py` e `tests/test_jobs_and_batch_api.py`.
4. Atualizar `src/broll_factory/api/static/app.js` corrigindo todos os bugs listados nos contratos (zero `innerHTML`, zero CDN externa).
5. Criar `tests/test_ui_e2e_v6.py` iniciando o FastAPI app via `uvicorn.Server` em thread com porta `0`/efêmera em `127.0.0.1` (desligando em `finally`) e abrindo no Playwright Chromium para validar:
* Marcar checkbox do card 1, mover o mouse (`hover()`) sobre o card 2 e confirmar que o checkbox do card 1 permanece marcado e o nó DOM do card 1 não foi destruído.
* Mudar para a aba `Acervo`, pressionar tecla `a` no teclado e confirmar que o item do Inbox **não** foi aprovado.
* Voltar à aba `Inbox`, pressionar `a` e confirmar que o item ativo **foi** aprovado.
* Enviar `POST /api/upload/music` via `TestClient` com `data={"bpm": ""}` retornando `201`.



**Edge Cases e Erros Previstos:**

* `GET /api/assets?tags=ent:ana&tags=tipo:footage` e `GET /api/assets?tags=ent:ana,tipo:footage` → ambos filtram pela interseção das 2 tags.
* `POST /api/upload/music` com `data={"bpm": ""}` → `201` (usa `estimate_bpm`); com `data={"bpm": "abc"}` → `400`.
* Usuário digita tags no `#tags-input` e encosta o mouse no mesmo card ativo → `tagsInput.value` não é sobrescrito.
* Porta efêmera no teste E2E → usar socket bind em `("127.0.0.1", 0)` para descobrir porta livre e aguardar `/api/health` com timeout `10s`, encerrando `server.should_exit = True` + `thread.join(timeout=5)` em `finally`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ui_e2e_v6.py tests/test_ui_v5.py tests/test_api_v5.py tests/test_api_mcp_v2.py tests/test_api_mcp_v3.py tests/test_jobs_and_batch_api.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes (incluindo E2E real no Chromium) aprovados.

## Fase 3: Eliminação do Gargalo N+1 no SQLite (`db.py`, `embedder.py`) e Robustez da Fila de Jobs (`jobs.py`, `server.py`) [P1]

### TL;DR

Elimina as consultas SQLite N+1 dentro de `SemanticSearchEngine.search` usando carregamento em lote `get_assets_by_ids`, move o filtro `min_bpm`/`max_bpm` de música para antes do truncamento por `limit`, e aprimora `JobManager` com status `"failed"` em erro total, progresso arquivo-a-arquivo em `ingest_sfx_folder`, propagação de `fit_mode` e limite de histórico em RAM (`max_history=200`). Validado por `pytest tests/test_search_perf_and_jobs_v61.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/db.py` | Inspecionar a implementação completa de `AssetRepository` (`_load_tags_for_assets` ou `_row_to_record`) |
| LER | `src/broll_factory/api/server.py` | Inspecionar rotas `/api/jobs/ingest` e `/api/jobs/slice-entity` |
| EDITAR | `src/broll_factory/db.py` | Adicionar `get_assets_by_ids(asset_ids: Sequence[int]) -> dict[int, AssetRecord]` em uma única conexão SQLite (com chunking seguro para SQLite `<= 500` parâmetros) |
| EDITAR | `src/broll_factory/search/embedder.py` | Eliminar N+1 em `search` (pré-filtrar `base_sim >= min_score` e `excluded` antes de chamar `get_assets_by_ids` 1 única vez) e mover filtro `min_bpm`/`max_bpm` para dentro de `search` antes do `limit` |
| EDITAR | `src/broll_factory/pipeline/jobs.py` | Status `"failed"` em falha total de `slice_entity`/`ingest_sfx_folder`, progresso real por arquivo em `_run_ingest_sfx_folder`, parâmetro opcional `fit_mode: FitMode = "auto"` e `max_history: int = 200` |
| EDITAR | `src/broll_factory/api/server.py` | Aceitar `fit_mode: FitMode = "auto"` em `/api/jobs/ingest` e `/api/jobs/slice-entity` |
| CRIAR | `tests/test_search_perf_and_jobs_v61.py` | Testes comprovando 1 única chamada batch em `search` (sem N+1), `search_music` encontrando faixa válida após posição 50 com filtro BPM, job `slice_entity` falhando com `status="failed"`, progresso incremental de pasta SFX e poda de `max_history` |

**Contratos e Invariantes:**

* `AssetRepository.get_assets_by_ids(asset_ids: Sequence[int]) -> dict[int, AssetRecord]` em `src/broll_factory/db.py`:
* Deduplica `ids = list(dict.fromkeys(int(i) for i in asset_ids))`; se vazio retorna `{}`.
* Abre **uma única conexão** SQLite e consulta em chunks de até `500` IDs tanto `assets` quanto `asset_tags JOIN tags`, montando `dict[int, AssetRecord]` completo (evita `sqlite3.OperationalError: too many SQL variables` mesmo acima de 999 IDs).


* `SemanticSearchEngine.search` em `src/broll_factory/search/embedder.py`:
* Novos parâmetros opcionais retrocompatíveis: `min_bpm: float | None = None`, `max_bpm: float | None = None` (validados `min_bpm <= max_bpm`).
* Etapa 1 (zero SQL extra): percorre `rows`, ignora `asset_id in excluded`, `model_id != self.embedder.model_id` ou dimensão divergente, calcula `base_sim` via `np.dot` e retém somente `(row, base_sim)` com `base_sim >= min_score`.
* Etapa 2 (1 única query em lote): chama `assets_by_id = self.repo.get_assets_by_ids([int(r.asset_id) for r, _ in passed])` (com fallback para `get_asset` apenas se um mock de repositório nos testes não implementar `get_assets_by_ids`).
* Etapa 3: aplica `_asset_passes_filters` (incluindo `min_bpm`/`max_bpm`), calcula `boost`/`penalty`, ordena e fatia `[:limit]`.
* Simplificar `search_music` para delegar `min_bpm`/`max_bpm` diretamente para `self.search(...)` sem `internal_limit` artificial.


* `JobManager` em `src/broll_factory/pipeline/jobs.py`:
* `__init__(..., max_history: int = 200)`: valida `max_history >= 1`; ao finalizar um job ou criar novo job, se `len(self._jobs) > self.max_history`, remove os jobs mais antigos com `status in ("completed", "failed")`.
* `submit_ingest_urls(..., fit_mode: FitMode = "auto")` e `submit_slice_entity(..., fit_mode: FitMode = "auto")`: encaminham `fit_mode` (quando a pipeline real/fake aceitar; passar `fit_mode=fit_mode` diretamente já que `IngestPipeline` e `FakeIngestPipeline` com `**kwargs` aceitam).
* `_run_slice_entity`: se ocorrer exceção, registra erro, chama `_advance` e finaliza com `status="failed"`; se sucesso, finaliza com `status="completed"`.
* `_run_ingest_sfx_folder`: itera arquivo a arquivo chamando `self.sfx_pipeline.ingest_file(...)` e chamando `self._advance(...)` a cada arquivo (atualizando `progress_pct` progressivamente); se exceção fatal impedir o loop, finaliza com `status="failed"`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/db.py`, `src/broll_factory/search/embedder.py`, `src/broll_factory/pipeline/jobs.py` e `src/broll_factory/api/server.py`.
2. Implementar `get_assets_by_ids` em `src/broll_factory/db.py`.
3. Otimizar `src/broll_factory/search/embedder.py` removendo o loop N+1 de `get_asset` e integrando `min_bpm`/`max_bpm` antes do `limit`.
4. Atualizar `src/broll_factory/pipeline/jobs.py` e `src/broll_factory/api/server.py`.
5. Criar `tests/test_search_perf_and_jobs_v61.py` validando: contador de chamadas de `get_asset` == 0 durante `search` com 20 assets indexados, `search_music` com 60 faixas de 80 BPM e 1 faixa de 140 BPM encontrando a faixa de 140 BPM com `min_bpm=130, limit=1`, `_run_slice_entity` marcando `status="failed"` em erro, progresso arquivo-a-arquivo em `submit_ingest_sfx_folder`, e `max_history=3` podando jobs antigos concluídos.

**Edge Cases e Erros Previstos:**

* `get_assets_by_ids` com lista vazia `[]` → retornar `{}` sem abrir SQLite.
* `get_assets_by_ids` com > 500 IDs → processar em chunks de 500 sem erro de limite de variáveis SQLite.
* `submit_ingest_sfx_folder` em diretório vazio (0 arquivos de áudio suportados) → concluir com `status="completed"`, `progress_pct=100.0`, `created_ids=[]`, `errors=[]`.
* `max_history < 1` em `JobManager` → lançar `ValueError`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_search_perf_and_jobs_v61.py tests/test_db.py tests/test_matcher.py tests/test_search_batch_api_v6.py tests/test_jobs_and_batch_api.py tests/test_music_pipeline_and_export.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 4: Otimização e DRY de Mídia, Extratores, Ingestão e Render (`ffmpeg.py`, `audio.py`, `video.py`, `ingest.py`, `renderer.py`) [P1]

### TL;DR

Elimina o duplo re-encode em `slice_video_into_brolls` (corte + normalização em passada única no FFmpeg), elimina o 4º FFmpeg em `normalize_sfx` + torna `generate_waveform_png` atômico, centraliza `download_audio_section` removendo duplicação entre `sfx.py` e `music.py`, corrige `ingest.py` (`default_alpha_format`, `duration_sec` em `extract_middle_frame`, `media_type="video"` em `_find_visual_duplicate`) e refatora `renderer.py` (reúso de Chromium por worker, helper único Playwright, `http_utils` em `_ensure_data_uri`, preview atômico e limpeza de JS morto nos templates). Validado pela suíte de mídia, render e ingestão.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `tests/test_search_and_ingest.py` | Verificar se algum teste asserta `.webm` fixo quando `alpha=True` antes de aplicar `settings.default_alpha_format` |
| LER | `tests/test_sfx_audio_and_db.py` | Confirmar contratos testados de `normalize_sfx` |
| EDITAR | `src/broll_factory/media/ffmpeg.py` | Adicionar `start_sec`/`duration_sec` opcionais em `normalize_video`, remover `_image_size` morto e proteger `os.replace` de `encode_png_stream` com `finally: remove_partial` |
| EDITAR | `src/broll_factory/extractors/video.py` | Usar single-pass `normalize_video(..., start_sec=..., duration_sec=...)` em `slice_video_into_brolls` (removendo `_cut_segment`), passar `duration_sec` em `extract_middle_frame`, extrair `download_audio_section` e exportar em `__all__` |
| EDITAR | `src/broll_factory/extractors/__init__.py` | Exportar `download_audio_section` |
| EDITAR | `src/broll_factory/media/audio.py` | Eliminar o 4º FFmpeg em `normalize_sfx` (calcular `lufs` projetado e medir pico final via NumPy em `<1ms`) e tornar `generate_waveform_png` atômico via temporário + `os.replace` |
| EDITAR | `src/broll_factory/pipeline/sfx.py` | Substituir bloco duplicado de `yt-dlp` por `download_audio_section` |
| EDITAR | `src/broll_factory/pipeline/music.py` | Substituir bloco duplicado de `yt-dlp` por `download_audio_section` |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Respeitar `settings.default_alpha_format` em `_ingest_tweet`/`_ingest_website`, passar `duration_sec=info.duration_sec` em `extract_middle_frame` e `media_type="video"` em `_find_visual_duplicate` |
| EDITAR | `src/broll_factory/render/renderer.py` | Usar `download_image_as_data_uri` em `_ensure_data_uri`, unificar inicialização Playwright em `_open_template_page`, tornar `render_preview_png` atômico (`write_bytes_atomic`) e reutilizar 1 Chromium por worker em `render_batch_parallel` |
| EDITAR | `src/broll_factory/render/templates/tweet_card.html` | Remover variáveis JS locais não utilizadas (`clamp01`, `easeOutBack`, `easeInOut`) |
| EDITAR | `src/broll_factory/render/templates/headline_card.html` | Remover variáveis JS locais não utilizadas (`clamp01`, `easeOutBack`, `easeInOut`) |
| EDITAR | `src/broll_factory/render/templates/quote_card.html` | Remover variáveis JS locais não utilizadas (`clamp01`, `easeOutBack`, `easeInOut`, `waitForImages`) |
| CRIAR | `tests/test_pipeline_optimizations_v61.py` | Testes de `normalize_video` com `start_sec`/`duration_sec`, `download_audio_section`, contagem de FFmpeg em `normalize_sfx` (`<= 3`), `ingest` respeitando `default_alpha_format`, `_find_visual_duplicate` ignorando `sfx`/`music` e `render_batch_parallel` com 3 jobs em 2 workers |

**Contratos e Invariantes:**

* `normalize_video(..., start_sec: float | None = None, duration_sec: float | None = None)` em `src/broll_factory/media/ffmpeg.py`:
* Valida `start_sec >= 0.0` e `duration_sec > 0.0` quando fornecidos (`ValueError` caso contrário).
* Quando `start_sec is not None`, insere `["-ss", f"{float(start_sec):.6f}"]` antes de `"-i"`.
* Quando `duration_sec is not None`, insere `["-t", f"{float(duration_sec):.6f}"]` após `"-i"`.


* `download_audio_section(url: str, output_dir: Path, start_sec: float | None = None, end_sec: float | None = None, cookies_file: Path | None = None, cookies_from_browser: str | None = None, js_runtime: str | None = None, timeout: int = 600) -> Path` em `src/broll_factory/extractors/video.py`:
* Mesmas validações fail-closed de `url` e `start_sec`/`end_sec`, executa `sys.executable -m yt_dlp -x --audio-format wav` com `build_ytdlp_auth_args(...)` e retorna `Path` do arquivo baixado.


* `normalize_sfx` em `src/broll_factory/media/audio.py`:
* No ramo curto (`< 2.5s`), após executar `final_cmd` (volume + `alimiter`), **NÃO** executar `_measure_loudnorm(final_tmp)`:
* Se `input_i` e `input_tp` forem finitos: `lufs = round(float(input_i) + float(gain_db), 2)` e calcula `peak` exato em dBFS direto via NumPy nos samples já carregados em `_load_mono_samples(final_tmp)` (ou `round(min(float(true_peak_db), float(input_tp) + float(gain_db)), 2)`), garantindo `peak <= 0.0` e `lufs` dentro da faixa esperada nos testes.
* Se silêncio (`input_i is None`): `lufs = None`, `peak = None`.


* `generate_waveform_png`: grava em `_tmp_output_path(destination)` e move via `os.replace` em `try/finally: remove_partial(tmp_path)`.


* `IngestPipeline` em `src/broll_factory/pipeline/ingest.py`:
* `_find_visual_duplicate`: passa `media_type="video"` para `self.repo.load_embeddings(status=status, media_type="video")`.
* `_register_file`: chama `extract_middle_frame(final_path, thumb_path, duration_sec=float(info.duration_sec))`.
* `_ingest_tweet` e `_ingest_website`: quando `alpha=True`, usa `alpha_fmt = self.settings.default_alpha_format`, `suffix = alpha_fmt` e `RenderOptions(alpha=True, alpha_format=alpha_fmt, encoder=self.settings.video_encoder)` (respeitando qualquer teste existente que configure `default_alpha_format` ou inspecionar `test_search_and_ingest.py` antes!).


* `src/broll_factory/render/renderer.py`:
* `_ensure_data_uri`: para `http://`/`https://`, usa `download_image_as_data_uri(uri)` (com `User-Agent` e limite de 10 MB, sem `httpx.get` cru).
* `_open_template_page(browser, template, payload, width, height, alpha)`: context manager compartilhado entre `render_html_template`, `render_preview_png` e `_run_render_chunk`.
* `render_preview_png`: escreve PNG atomicamente usando `write_bytes_atomic(destination, bytes(page.screenshot(type="png", omit_background=bool(alpha))))`.
* `render_batch_parallel`: divide `job_jsons` em até `min(max_workers, len(job_list))` chunks (mantendo índice original), executa `_run_render_chunk(indexed_jobs_json)` que abre **um único Chromium por worker**, cria novo `context`/`page` isolado por job dentro do chunk e fecha tudo em `finally`, reconstruindo a lista de `RenderJobResult` na ordem original exata.



**Passos (ordem estrita):**

1. Ler `tests/test_search_and_ingest.py`, `tests/test_sfx_audio_and_db.py`, `src/broll_factory/media/ffmpeg.py`, `src/broll_factory/extractors/video.py`, `src/broll_factory/extractors/__init__.py`, `src/broll_factory/media/audio.py`, `src/broll_factory/pipeline/sfx.py`, `src/broll_factory/pipeline/music.py`, `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/render/renderer.py` e os 3 templates HTML (`tweet_card.html`, `headline_card.html`, `quote_card.html`).
2. Atualizar `src/broll_factory/media/ffmpeg.py`, `src/broll_factory/extractors/video.py` e `src/broll_factory/extractors/__init__.py`.
3. Atualizar `src/broll_factory/media/audio.py`, `src/broll_factory/pipeline/sfx.py`, `src/broll_factory/pipeline/music.py` e `src/broll_factory/pipeline/ingest.py`.
4. Atualizar `src/broll_factory/render/renderer.py` e limpar JS morto nos 3 templates HTML.
5. Criar `tests/test_pipeline_optimizations_v61.py` validando todas as otimizações e contratos desta fase.

**Edge Cases e Erros Previstos:**

* `normalize_video(..., start_sec=-1.0)` ou `duration_sec=0.0` → lançar `ValueError`.
* `render_batch_parallel` onde o job 1 de um chunk falha com `FileNotFoundError` ou `RenderTemplateError` → isolar erro no `RenderJobResult` do job 1 e continuar renderizando o job 2 no mesmo browser worker.
* `download_audio_section` com `start_sec >= end_sec` → lançar `ValueError` antes de iniciar `yt-dlp`.
* `_find_visual_duplicate` quando há embeddings de `sfx`/`music` com vetor idêntico no banco → ignorar `sfx`/`music` e não bloquear vídeo válido.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_pipeline_optimizations_v61.py tests/test_ffmpeg.py tests/test_media_quality_v6.py tests/test_sfx_audio_and_db.py tests/test_search_and_ingest.py tests/test_quality_and_tweet_video.py tests/test_renderer.py tests/test_templates_and_parallel.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 5: Limpeza Final (`cli.py`, testes duplicados), `repomix.config.json`, Bump `v0.6.1`, `repomix` e Release [P2]

### TL;DR

Elimina execução duplicada de `backfill_dhashes` em `cli.py` (se existir), remove `FakePipeline` duplicado em `tests/test_cli.py` e asserção tautológica em `tests/test_api_mcp_v3.py`, ajusta `repomix.config.json` para não truncar `src/`, atualiza versão para `0.6.1`, roda suíte completa + `repomix` + release `v0.6.1`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/cli.py` | Verificar se `reindex` chama `backfill_dhashes` duplamente (já chamado dentro de `reindex_embeddings`) |
| LER | `pyproject.toml` | Verificar versão `0.6.0` e `package-data` |
| LER | `repomix.config.json` | Inspecionar `include`/`ignore` atuais |
| LER | `README.md` | Conferir seção de versão/uso |
| EDITAR | `src/broll_factory/cli.py` | Remover chamada duplicada a `backfill_dhashes` em `reindex` se `reindex_embeddings` já o executa (ou passar `run_backfill=False` em `reindex_embeddings` quando CLI já executou) |
| EDITAR | `tests/test_cli.py` | Reutilizar `FakePipeline` de `tests/conftest.py` (ou adaptar import sem duplicar classe) |
| EDITAR | `tests/test_api_mcp_v3.py` | Remover linha tautológica `assert len(str(folder_report["created"])) >= 0` |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.6.1"` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.6.1"` |
| EDITAR | `repomix.config.json` | Excluir `tests/**` do empacotamento padrão de produção (ou manter apenas `src/**/*`, `broll-factory.bat`, `pyproject.toml`, `README.md`, `.env.example`, `.gitignore`) para que `src/` nunca seja truncado |
| EDITAR | `README.md` | Atualizar menção de versão para `v0.6.1` e nota sobre `broll-factory.bat` com `pause` |

**Contratos e Invariantes:**

* `src/broll_factory/__init__.py` e `pyproject.toml` sincronizados em `"0.6.1"`.
* `repomix.config.json` garantindo empacotamento completo de `src/**/*`, `broll-factory.bat`, `pyproject.toml`, `README.md`, `.env.example` e `.gitignore` excluindo `.venv`, `data`, `dist`, `tests/**`, caches e binários de mídia/áudio.

**Passos (ordem estrita):**

1. Ler `src/broll_factory/cli.py`, `pyproject.toml`, `src/broll_factory/__init__.py`, `repomix.config.json`, `README.md`, `tests/test_cli.py`, `tests/test_api_mcp_v3.py` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Ajustar `src/broll_factory/cli.py` evitando dupla varredura de `backfill_dhashes` em `reindex` (preservando o formato de saída esperado pelos testes em `tests/test_maintenance_and_cli_v2.py`).
3. Limpar `tests/test_cli.py` e `tests/test_api_mcp_v3.py`.
4. Atualizar `pyproject.toml` (`0.6.1`), `src/broll_factory/__init__.py` (`0.6.1`), `repomix.config.json` e `README.md`.
5. Executar auditoria final de limpeza/DRY e rodar a suíte completa `ruff check . && mypy src tests && pytest -q`.
6. Executar `repomix` (ou `npx -y repomix` se não estiver no `PATH`) confirmando atualização limpa contendo todos os arquivos de `src/` e `broll-factory.bat` sem arquivos binários nem `.venv/`.
7. Executar o fluxo de release `v0.6.1`:
* Limpar artefatos antigos de `dist/` e rodar `python -m build`.
* Validar via `zipfile` que `dist/broll_factory-0.6.1-*.whl` contém `api/static/index.html`, `api/static/styles.css`, `api/static/app.js`, `render/templates/_common.js`, `io_utils.py` e `http_utils.py`.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.6.1` (`git tag -a v0.6.1 -m "Release v0.6.1"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que build local e tag `v0.6.1` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* `tests/test_cli.py` usando `FakePipeline` de `conftest.py` onde `IngestPipeline(settings, repo, embedder)` é instanciado pela CLI → verificar assinatura de `FakePipeline.__init__` em `conftest.py` e passar factory/lambda em `monkeypatch.setattr(cli_module, "IngestPipeline", ...)` sem quebrar outros testes que usam `FakePipeline`.
* `repomix` ou `npx` ausente no `PATH` → parar no Circuit Breaker reportando a ausência do binário.
* `dist/` contendo wheels antigos `0.6.0` → limpar `dist/` antes do `python -m build`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && npx -y repomix && python -m build && python -c "import glob, zipfile; w = glob.glob('dist/broll_factory-0.6.1-*.whl')[0]; names = set(zipfile.ZipFile(w).namelist()); required = ('broll_factory/io_utils.py', 'broll_factory/http_utils.py', 'broll_factory/api/static/index.html', 'broll_factory/api/static/styles.css', 'broll_factory/api/static/app.js', 'broll_factory/render/templates/_common.js'); missing = [r for r in required if r not in names]; assert not missing, missing"`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada (incluindo `tests/test_ui_e2e_v6.py`), `repomix` atualizado sem mídia binária/caches, wheel `0.6.1` validada e tag `v0.6.1` confirmada via `git tag -l v0.6.1` (quando em repositório Git).
