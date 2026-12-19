## TL;DR

* **Objetivo:** Evoluir o `broll-factory` (`v0.8.0` → `v0.9.0`) com canonização determinística de URLs e deduplicação estrita por página (reaproveitando páginas já geradas, exceto em modo estático com âncora `#:~:text=` localizada exatamente na tela), novos presets de câmera elegantes e defaults suaves com janela adaptativa ao conteúdo em `site_3d.html`, agrupamento de links por tipo na ingestão, barras de progresso ricas com cancelamento cooperativo real (`Parar`), e sistema completo de logs estruturados JSONL com exportação fácil (`JSONL`/`TXT`/`ZIP`) na API, WebUI, CLI e MCP.
* **Plano:** 6 fases em ordem sequencial (`Fase 1` → `Fase 6`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix` atualizado + release `v0.9.0` concluída com PASS

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; vazar `API_TOKEN`, `TWITTERAPI_IO_KEY` ou cookies em arquivos de log/exportação.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` / `encoding="utf-8-sig"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Canonização de URLs, Migração SQLite (`canonical_url`/`anchor_key`) e Logging Estruturado (`logging_utils.py`) [P0]

### TL;DR

Implementa canonização determinística de URLs (removendo parâmetros de tracking e normalizando YouTube/X/sites) + `normalize_anchor_key` em `web_utils.py`, migra o SQLite para indexar `canonical_url` e `anchor_key` e cria o subsistema de logs rotativos JSONL com redação de segredos e exportação `JSONL`/`TXT`/`ZIP`. Validado por `pytest tests/test_canonical_and_logging_v9.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/extractors/web_utils.py` | Inspecionar `parse_text_fragment` e `parse_text_fragment_parts` antes de adicionar canonização |
| LER | `src/broll_factory/io_utils.py` | Reutilizar `write_bytes_atomic` e `write_text_atomic` |
| EDITAR | `src/broll_factory/config.py` | Adicionar `log_dir: Path |
| EDITAR | `.env.example` | Documentar `LOG_DIR` e atualizar `SITE_DEFAULT_DURATION_SEC=8.0` |
| EDITAR | `src/broll_factory/extractors/web_utils.py` | Adicionar `canonicalize_url`, `normalize_anchor_key` e `TrackingParams` strip |
| EDITAR | `src/broll_factory/extractors/__init__.py` | Exportar `canonicalize_url` e `normalize_anchor_key` |
| EDITAR | `src/broll_factory/db.py` | Migração idempotente das colunas `canonical_url` e `anchor_key`, índice `idx_assets_canonical_anchor`, campos em `AssetCreate`/`AssetRecord` e `find_by_canonical_url` |
| CRIAR | `src/broll_factory/logging_utils.py` | `LogEntry`, `LogStore` (JSONL rotativo + buffer thread-safe), `redact_secrets`, `log_event`, `query_logs` e `export_debug_bundle` (`jsonl`/`txt`/`zip`) |
| CRIAR | `tests/test_canonical_and_logging_v9.py` | Testes de canonização (YouTube, X, sites, `utm_*`, portas, barras), migração SQLite `v0.8` → `v0.9`, `find_by_canonical_url`, redação de segredos e exportação `jsonl`/`txt`/`zip` |

**Contratos e Invariantes:**

* `src/broll_factory/extractors/web_utils.py`:
* `_TRACKING_QUERY_PREFIXES = ("utm_", "mc_", "oly_")` e `_TRACKING_QUERY_KEYS = frozenset({"fbclid", "gclid", "dclid", "msclkid", "ref", "ref_src", "ref_url", "si", "feature", "s", "t", "igsh", "yclid", "_hsenc", "_hsmi", "spm"})` (exceção: no YouTube, nunca remover `v`; preservar `list` apenas se não for `watch?v=`).
* `canonicalize_url(url: str) -> str`:
* Se `url.strip().startswith("data:")`: retorna `f"data-sha256:{sha256(url.strip().encode())[:24]}"` (chave canônica leve sem duplicar blob).
* Valida esquema `http`/`https` e hostname não vazio (`ValueError` caso contrário).
* Normaliza esquema para lowercase, hostname para lowercase removendo porta padrão (`:80` em `http`, `:443` em `https`), colapsa barras repetidas no path e remove trailing slash exceto na raiz `"/"`.
* Casos especiais determinísticos:
* YouTube (`youtube.com`, `[www.youtube.com](https://www.youtube.com)`, `m.youtube.com`, `youtu.be`): extrai ID de `/watch?v={id}`, `/shorts/{id}`, `/embed/{id}` ou `youtu.be/{id}` → retorna `f"[https://www.youtube.com/watch?v=](https://www.youtube.com/watch?v=){video_id}"`.
* X/Twitter (`x.com`, `twitter.com` com `/status/{id}`): retorna `f"[https://x.com/i/status/](https://x.com/i/status/){tweet_id}"`.
* Sites comuns: remove fragmento (`#...` e `#:~:text=...`), remove parâmetros de tracking, ordena query params restantes alfabeticamente (`urlencode(..., doseq=True)`) e normaliza `www.` opcional removendo apenas `m.`/`mobile.`? Manter `www.` removido apenas se não quebrar subdomínios (`help.openai.com`, `learn.chatgpt.com`, `deploymentsafety.openai.com` preservam integralmente seu subdomínio; apenas `www.` é removido em sites genéricos, exceto YouTube já canonizado acima).




* `normalize_anchor_key(highlight_text: str | None) -> str`:
* Retorna `""` se `None` ou vazio.
* Aplica NFKC, substitui `×` → `x`, aspas curvas → retas, colapsa espaços, `casefold()` e trunca em `240` chars.




* `src/broll_factory/db.py`:
* Migração idempotente em `init_schema()`:
* `ALTER TABLE assets ADD COLUMN canonical_url TEXT NOT NULL DEFAULT ''`
* `ALTER TABLE assets ADD COLUMN anchor_key TEXT NOT NULL DEFAULT ''`
* `CREATE INDEX IF NOT EXISTS idx_assets_canonical_anchor ON assets(canonical_url, anchor_key)`


* Novos campos opcionais retrocompatíveis em `AssetCreate` e `AssetRecord`: `canonical_url: str = ""`, `anchor_key: str = ""`.
* `AssetRepository.find_by_canonical_url(canonical_url: str, *, anchor_key: str | None = None, media_type: MediaType | None = "video", statuses: Sequence[AssetStatus] = ("inbox", "approved")) -> AssetRecord | None`:
* Se `not canonical_url.strip()` → retorna `None`.
* Quando `anchor_key is None`: busca qualquer asset com `canonical_url = ?` (preferindo `anchor_key = ''` — página completa/animada — primeiro, depois o mais recente).
* Quando `anchor_key is not None`: exige correspondência exata `canonical_url = ? AND anchor_key = ?`.




* `src/broll_factory/logging_utils.py`:
* `LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]`.
* `LogEntry(BaseModel)`: `timestamp_utc: str`, `level: LogLevel`, `logger: str`, `event: str`, `message: str`, `job_id: str | None = None`, `url: str | None = None`, `canonical_url: str | None = None`, `stage: str | None = None`, `duration_ms: float | None = None`, `details: dict[str, object] = Field(default_factory=dict)`.
* `redact_secrets(value: object) -> object`: mascara recursivamente chaves contendo `token`, `key`, `secret`, `password`, `cookie`, `authorization` com `"[REDACTED]"` e remove queries `?token=...` em strings.
* `LogStore(log_dir: Path, max_memory: int = 2000, max_bytes: int = 5 * 1024 * 1024, backup_count: int = 5)`:
* Escreve 1 JSON por linha em `log_dir / "broll-factory.jsonl"` via `RotatingFileHandler` (`encoding="utf-8"`) + guarda `collections.deque(maxlen=max_memory)` sob `threading.Lock`.
* `record(...) -> LogEntry`, `query(level=None, job_id=None, q=None, limit=200) -> list[LogEntry]` (mais recentes primeiro; lê do arquivo `broll-factory.jsonl` caso o buffer em memória esteja vazio após restart), `clear() -> int`.
* `export_bytes(fmt: Literal["jsonl", "txt", "zip"], *, job_id: str | None = None, level: LogLevel | None = None, extra_files: Mapping[str, bytes] | None = None) -> tuple[bytes, str, str]` (retorna `(payload_bytes, media_type, filename)`).


* Helpers de módulo `configure_log_store(settings: Settings) -> LogStore`, `get_log_store() -> LogStore | None` e `log_event(...) -> LogEntry | None` (nunca falha a operação principal se `log_store` ainda não foi configurado em testes unitários isolados).



**Passos (ordem estrita):**

1. Ler `src/broll_factory/config.py`, `.env.example`, `src/broll_factory/extractors/web_utils.py`, `src/broll_factory/extractors/__init__.py`, `src/broll_factory/io_utils.py` e `src/broll_factory/db.py`.
2. Atualizar `src/broll_factory/config.py` e `.env.example`.
3. Atualizar `src/broll_factory/extractors/web_utils.py` e `src/broll_factory/extractors/__init__.py` com `canonicalize_url` e `normalize_anchor_key`.
4. Atualizar `src/broll_factory/db.py` com migração idempotente de `canonical_url`/`anchor_key` e método `find_by_canonical_url`.
5. Criar `src/broll_factory/logging_utils.py`.
6. Criar `tests/test_canonical_and_logging_v9.py` validando: canonização de URLs idênticas com `utm_source`/`fbclid`/`#:~:text=`/barra final/`[https://youtu.be/PTuBIC_1tmc?si=abc](https://youtu.be/PTuBIC_1tmc?si=abc)` == `[https://www.youtube.com/watch?v=PTuBIC_1tmc](https://www.youtube.com/watch?v=PTuBIC_1tmc)`, preservação de subdomínios `help.openai.com`/`deploymentsafety.openai.com`, migração SQLite legada, `find_by_canonical_url` com e sem `anchor_key`, redação de `api_token`/`cookie` no `LogStore` e geração íntegra de exports `jsonl`, `txt` e `zip` (verificado via `zipfile`).

**Edge Cases e Erros Previstos:**

* `[https://openai.com/index/meet-skydive/#:~:text=December%2014%2C%202026](https://openai.com/index/meet-skydive/#:~:text=December%2014%2C%202026)` e `[https://www.openai.com/index/meet-skydive?utm_source=x#:~:text=26%C3%97%20faster](https://www.openai.com/index/meet-skydive?utm_source=x#:~:text=26%C3%97%20faster)` → ambos produzem a mesma `canonical_url == "[https://openai.com/index/meet-skydive](https://openai.com/index/meet-skydive)"`.
* `normalize_anchor_key("26× faster")` e `normalize_anchor_key("  26x   FASTER ")` → produzem a mesma chave `"26x faster"`.
* `LogStore.record(..., details={"api_token": "segredo", "url": "http://x/?token=abc"})` → `"segredo"` e `"abc"` nunca aparecem no JSONL nem no ZIP exportado.
* `find_by_canonical_url` quando asset existente tem `status="rejected"` → retorna `None` (permite gerar novamente após rejeição).
* `canonicalize_url("javascript:alert(1)")` → lançar `ValueError`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_canonical_and_logging_v9.py tests/test_web_utils_and_links.py tests/test_db.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: Cancelamento Cooperativo (`cancellation.py`), Efeitos Elegantes e Janela Adaptativa em `site_3d.html`, `renderer.py` e `web.py` [P0]

### TL;DR

Cria `cancellation.py` (`OperationCancelledError` + `check_cancelled`), adiciona 5 novos efeitos de câmera elegantes (`gentle_orbit`, `cinematic_push`, `drift_left`, `drift_right`, `showcase_reveal`) + `auto_rotate` com defaults suaves (`gentle_orbit`, `scroll_mode="down"`, `duration_sec=8.0`), implementa adaptação inteligente da janela ao tamanho da página (`window_fit="adaptive"` reduzindo bordas mortas) e propaga `cancel_event` + logs detalhados em `web.py` e `renderer.py`. Validado por `pytest tests/test_elegant_site3d_and_cancel_v9.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/logging_utils.py` | Integrar `log_event` em `web.py` e `renderer.py` |
| CRIAR | `src/broll_factory/cancellation.py` | `OperationCancelledError(RuntimeError)` e `check_cancelled(cancel_event)` |
| EDITAR | `src/broll_factory/render/templates/site_3d.html` | Adicionar os 5 novos presets elegantes, suavizar `full_turn`, e implementar `window_fit` (`adaptive`/`wide`/`compact`/`fullscreen`) ajustando a janela à proporção do screenshot para eliminar bordas excessivas |
| EDITAR | `src/broll_factory/render/renderer.py` | Expandir `SiteCameraPreset`, adicionar `SiteWindowFit`, atualizar defaults elegantes em `SiteRenderConfig`, propagar `cancel_event` frame-a-frame em `render_html_template` e instrumentar `log_event` |
| EDITAR | `src/broll_factory/render/__init__.py` | Exportar `SiteWindowFit` e `ELEGANT_SITE_PRESETS` |
| EDITAR | `src/broll_factory/extractors/web.py` | Propagar `cancel_event` em `capture_website` e `capture_website_passages` (entre passagens e durante challenge wait) e registrar logs detalhados via `log_event` |
| CRIAR | `tests/test_elegant_site3d_and_cancel_v9.py` | Testes dos novos presets elegantes, `window_fit` adaptativo em página curta vs longa, cancelamento mid-render sem deixar arquivo parcial nem Chromium órfão e cancelamento entre passagens em `web.py` |

**Contratos e Invariantes:**

* `src/broll_factory/cancellation.py`:
* `class OperationCancelledError(RuntimeError): ...`
* `def check_cancelled(cancel_event: threading.Event | None, stage: str = "") -> None`: se `cancel_event is not None and cancel_event.is_set()`, lança `OperationCancelledError(f"operação cancelada pelo usuário ({stage})" if stage else "operação cancelada pelo usuário")`.


* `src/broll_factory/render/renderer.py`:
* `SiteCameraPreset = Literal["gentle_orbit", "cinematic_push", "drift_left", "drift_right", "showcase_reveal", "auto_rotate", "static", "flat", "tilt_left", "tilt_right", "zoom_in", "zoom_out", "full_turn", "spin_360"]`
* `ELEGANT_SITE_PRESETS: tuple[SiteCameraPreset, ...] = ("gentle_orbit", "cinematic_push", "drift_left", "drift_right", "showcase_reveal")`
* `SiteWindowFit = Literal["adaptive", "wide", "compact", "fullscreen"]`
* `SiteRenderConfig` (defaults bonitos e elegantes, mantendo todas as opções agressivas/estáticas selecionáveis):
* `duration_sec: float = Field(default=8.0, gt=0.0, le=60.0)`
* `camera_preset: SiteCameraPreset = "gentle_orbit"`
* `scroll_mode: SiteScrollMode = "down"`
* `window_fit: SiteWindowFit = "adaptive"`
* `animated: bool = True`, `enable_3d: bool = True`, `enable_scroll: bool = True`, `enable_highlight: bool = True`
* `tilt_x_deg: float = Field(default=3.5, ge=-45.0, le=45.0)`
* `tilt_y_deg: float = Field(default=-6.0, ge=-45.0, le=45.0)`


* `Site3DPayload`: adicionar `window_fit: SiteWindowFit = "adaptive"` mantendo compatibilidade retroativa.
* `render_html_template(..., cancel_event: threading.Event | None = None)` e `render_site_3d(..., cancel_event: threading.Event | None = None)`: chama `check_cancelled(cancel_event, "render_frame")` antes de iniciar e dentro do generator `frame_pngs()`. Se cancelado no meio, o `encode_png_stream` encerra o `ffmpeg`, apaga `.tmp` e propaga `OperationCancelledError`.


* Comportamento visual em `src/broll_factory/render/templates/site_3d.html`:
* **Adaptação da janela (`window_fit`):**
* No `__initTemplate`, após `await waitForImages(windowEl)`, ler `imgW = shotEl.naturalWidth || 1920` e `imgH = shotEl.naturalHeight || 1080`:
* `"adaptive"` (default): `maxW = 95vw`, `maxH = 92vh`; calcula altura exibida da imagem na largura disponível (`fittedH = windowW * (imgH / imgW) + chromeH`); se `fittedH < 92vh` (página curta), ajusta `windowEl.style.height = Math.max(480, Math.round(fittedH)) + "px"` para abraçar o conteúdo sem espaço morto embaixo; se página alta, ocupa `95vw x 92vh` com bordas externas sutis (reduzindo desperdício de margem). Barra `.chrome` afinada para `40px` elegantes.
* `"wide"`: `min(1780px, 95vw)` x `min(990px, 92vh)`.
* `"fullscreen"`: `98.5vw x 97vh`, `border-radius: 10px`, `.chrome` compacto `34px`.
* `"compact"`: `min(1520px, 88vw)` x `min(920px, 86vh)`.




* **Efeitos suaves e elegantes em `__renderFrame`:**
* `"gentle_orbit"`: `tiltY = Math.sin(t * Math.PI) * -5.0 + Math.cos(t * Math.PI) * 3.0`, `tiltX = 2.5 + Math.sin(t * Math.PI * 2) * 1.2`, `scale = 1.00 + 0.03 * eased` (muito suave e legível).
* `"cinematic_push"`: `tiltY = baseTiltY * (1 - 0.55 * eased)`, `tiltX = baseTiltX * (1 - 0.5 * eased)`, `scale = 0.99 + 0.07 * eased` (aproxima devagar alinhando para leitura).
* `"drift_left"`: `tiltY = -6.0 + 3.0 * eased`, `tiltX = 2.5`, `translateX = (14 - 28 * eased)px`, `scale = 1.02`.
* `"drift_right"`: `tiltY = 6.0 - 3.0 * eased`, `tiltX = 2.5`, `translateX = (-14 + 28 * eased)px`, `scale = 1.02`.
* `"showcase_reveal"`: entrada suave `intro = easeInOut(clamp01(t / 0.18))` trazendo `opacity: 0.35 + 0.65 * intro`, `translateY: (1 - intro) * 28px`, depois respiração leve `scale = 0.98 + 0.03 * eased` e `tiltY = -5.0 + 3.0 * eased`.
* `"full_turn"` (suavizado): `tiltY = Math.sin(t * Math.PI * 2) * 14.0`, `tiltX = baseTiltX + Math.cos(t * Math.PI * 2) * 2.5`, `scale = 0.97 + 0.04 * Math.sin(t * Math.PI)`.
* `"spin_360"`, `"static"`, `"flat"`, `"tilt_left"`, `"tilt_right"`, `"zoom_in"`, `"zoom_out"`: todos preservados e selecionáveis.




* `src/broll_factory/extractors/web.py`:
* Aceitar `cancel_event: threading.Event | None = None` em `capture_website` e `capture_website_passages`; checar antes do launch, a cada segundo do challenge wait e antes de cada passagem.
* Emitir `log_event` estruturados (`web_capture_start`, `web_capture_ok`, `web_capture_blocked`, `web_passage_highlight`) com `canonical_url`, `highlight_found`, `duration_ms` e `stage`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/logging_utils.py`, `src/broll_factory/render/templates/site_3d.html`, `src/broll_factory/render/renderer.py`, `src/broll_factory/render/__init__.py` e `src/broll_factory/extractors/web.py`.
2. Criar `src/broll_factory/cancellation.py`.
3. Atualizar `src/broll_factory/render/templates/site_3d.html`, `src/broll_factory/render/renderer.py` e `src/broll_factory/render/__init__.py`.
4. Atualizar `src/broll_factory/extractors/web.py` com `cancel_event` e `log_event`.
5. Criar `tests/test_elegant_site3d_and_cancel_v9.py` cobrindo: todos os 5 novos presets elegantes + `window_fit` (`adaptive`, `wide`, `fullscreen`, `compact`) em screenshots curtos e longos, cancelamento via `cancel_event` pré-setado e disparado no meio do `render_html_template` (confirmando `OperationCancelledError` e ausência de arquivo parcial) e cancelamento entre passagens em `capture_website_passages`.

**Edge Cases e Erros Previstos:**

* `cancel_event.set()` disparado após o 3º frame de um vídeo de 150 frames → interrompe imediatamente no 4º frame, encerra Chromium + FFmpeg, remove `.tmp` e lança `OperationCancelledError`.
* `Site3DPayload(camera_preset="auto_rotate")` passado direto para `render_site_3d` → resolver para `"gentle_orbit"` (nunca falhar no template).
* Página muito estreita/curta com `window_fit="adaptive"` → manter altura mínima `480px` e largura máxima `95vw` sem quebrar layout flex.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_elegant_site3d_and_cancel_v9.py tests/test_site3d_modes.py tests/test_web_capture_v8.py tests/test_renderer.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: Deduplicação Inteligente por Canonização/Âncora, Agrupamento de Links por Tipo e `JobManager` Cancelável com ETA/Logs [P1]

### TL;DR

Implementa a regra estrita de não repetir páginas (salvo modo estático com âncora encontrada exatamente na tela), adiciona `group_urls_for_ingest` organizando URLs por grupos de tipos com previsão de reúso/duplicatas, e evolui `JobManager` com cancelamento real (`cancel_job`), etapa/item atual, tempo decorrido, ETA, `reused_ids` e logs detalhados por job. Validado por `pytest tests/test_dedupe_grouping_and_cancel_jobs_v9.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/cancellation.py` | Reutilizar `OperationCancelledError` e `check_cancelled` |
| LER | `src/broll_factory/logging_utils.py` | Integrar `log_event` em `ingest.py` e `jobs.py` |
| LER | `src/broll_factory/db.py` | Reutilizar `find_by_canonical_url`, `canonical_url`, `anchor_key` |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Implementar `UrlGroupItem`, `UrlGroupBucket`, `UrlGroupingPlan`, `group_urls_for_ingest`, deduplicação por `canonical_url` / `(canonical_url, anchor_key)` estático, rotação elegante para `auto_rotate`, `cancel_event` e `log_event` |
| EDITAR | `src/broll_factory/pipeline/jobs.py` | Adicionar `cancelling`/`cancelled`, `cancel_job`, `current_item`, `current_stage`, `reused_ids`, `skipped_count`, `started_at`, `elapsed_sec`, `eta_sec`, `cancel_requested`, `url_groups` em `JobRecord` + propagação de `cancel_event` e `log_event` |
| EDITAR | `src/broll_factory/pipeline/__init__.py` | Exportar `UrlGroupBucket`, `UrlGroupItem`, `UrlGroupingPlan`, `group_urls_for_ingest`, `OperationCancelledError` |
| CRIAR | `tests/test_dedupe_grouping_and_cancel_jobs_v9.py` | Testes da regra de deduplicação animado vs estático-com-âncora vs estático-sem-âncora-encontrada, agrupamento dos 54 links por tipo, `cancel_job` em fila e em execução e logs emitidos por `job_id` |

**Contratos e Invariantes:**

* **Regra determinística de deduplicação de páginas em `src/broll_factory/pipeline/ingest.py`:**
* `is_static_site_mode(site_config: SiteRenderConfig) -> bool`: retorna `True` quando `not site_config.animated` ou `site_config.camera_preset in ("static", "flat")`.
* Para toda URL `"website"`:
* Calcula `canon = canonicalize_url(url)`, `(_, highlight_text) = parse_text_fragment(url)`, `anchor_key = normalize_anchor_key(highlight_text) if site_config.enable_highlight else ""`.
* **Caso A — Modo animado (`not is_static_site_mode` ou `anchor_key == ""`):**
* Consulta `repo.find_by_canonical_url(canon, anchor_key=None)` **ANTES** de abrir o navegador!
* Se encontrar → **reutiliza** o asset existente (marca como `reused`, não captura e não renderiza novamente).
* Se não encontrar → captura e renderiza 1 única vez salvando `canonical_url=canon, anchor_key=""`.
* Em um lote com 23 links de `[openai.com/index/meet-skydive/#:~:text=](https://openai.com/index/meet-skydive/#:~:text=)...` no modo animado → captura e gera **apenas 1** B-roll; os outros 22 reutilizam o mesmo asset sem repetir captura nem render!


* **Caso B — Modo estático com âncora (`is_static_site_mode` E `anchor_key != ""`):**
* Consulta `repo.find_by_canonical_url(canon, anchor_key=anchor_key)` **ANTES** de abrir o navegador; se já existe exatamente aquela âncora → reutiliza!
* Caso contrário, captura a página com destaque da passagem:
* Se `result.highlight_found is True`: renderiza estático focado na âncora e salva com `canonical_url=canon, anchor_key=anchor_key` (`max_dhash_distance=None, max_duplicate_sim=None` para permitir múltiplas âncoras distintas da mesma página!).
* Se `result.highlight_found is False` (a tela não mostra exatamente o local da âncora): verifica `repo.find_by_canonical_url(canon, anchor_key=None)`; se já existir um asset daquela página, reutiliza sem repetir; senão renderiza e salva com `canonical_url=canon, anchor_key=""`.






* Para `video` (YouTube/FB) e `tweet`: também salva `canonical_url=canonicalize_url(url)` em `AssetCreate` e, quando não há recorte customizado `start_sec`/`end_sec`, consulta `repo.find_by_canonical_url(canon)` antes de baixar novamente!


* **Agrupamento por tipo (`group_urls_for_ingest`):**
* `UrlPlanAction = Literal["create", "reuse_db", "dedup_batch", "invalid"]`
* `UrlGroupItem(BaseModel)`: `index: int`, `raw_url: str`, `kind: str`, `canonical_url: str = ""`, `highlight_text: str | None = None`, `anchor_key: str = ""`, `host: str = ""`, `action: UrlPlanAction`, `existing_asset_id: int | None = None`, `reason: str = ""`.
* `UrlGroupBucket(BaseModel)`: `kind: str`, `label: str`, `total: int`, `to_create: int`, `to_reuse: int`, `dedup_in_batch: int`, `items: list[UrlGroupItem] = Field(default_factory=list)`.
* `UrlGroupingPlan(BaseModel)`: `total_urls: int`, `to_create: int`, `to_reuse_db: int`, `dedup_in_batch: int`, `invalid_count: int`, `unique_web_pages: int`, `is_static_anchored_mode: bool`, `groups: list[UrlGroupBucket] = Field(default_factory=list)`.
* `group_urls_for_ingest(urls: Sequence[str], repo: AssetRepository | None = None, site_config: SiteRenderConfig | None = None) -> UrlGroupingPlan`:
* Agrupa em ordem fixa de apresentação (`video` "Vídeos (YouTube / Facebook)", `website` "Sites & Artigos", `tweet` "Tweets (X)", `image` "Imagens Diretas", `data_video` "Vídeos Embutidos", `data_image` "Imagens Embutidas", `invalid` "Links Inválidos").
* Calcula exatamente quais URLs serão criadas, reutilizadas do banco ou colapsadas no próprio lote segundo a regra acima.




* `JobManager` (`src/broll_factory/pipeline/jobs.py`):
* `JobStatus = Literal["queued", "running", "cancelling", "cancelled", "completed", "failed"]`
* Novos campos retrocompatíveis em `JobRecord`: `current_item: str = ""`, `current_stage: str = ""`, `reused_ids: list[int] = Field(default_factory=list)`, `skipped_count: int = 0`, `started_at: datetime | None = None`, `elapsed_sec: float = 0.0`, `eta_sec: float | None = None`, `cancel_requested: bool = False`, `group_counts: dict[str, int] = Field(default_factory=dict)`.
* `cancel_job(job_id: str) -> JobRecord`: lança `KeyError`/`LookupError` (ou retorna `None` se inexistente — retornar `JobRecord | None` igual a `get_job` para consistência!). Se `queued`, marca imediatamente `cancelled` e `cancel_event.set()`; se `running`, chama `cancel_event.set()`, marca `cancel_requested=True` e `status="cancelling"`; se já finalizado, retorna snapshot inalterado.
* Em `_run_ingest_urls` e `_run_slice_entity`:
* Verifica `cancel_event` antes de cada passo; propaga `cancel_event` para `pre_capture_websites` e `ingest_url`.
* Ao capturar `OperationCancelledError`: atualiza `current_stage="cancelado"` e chama `_finish(job_id, "cancelled")` registrando `log_event("WARNING", "jobs", "job_cancelled", job_id=job_id)`.
* Calcula `elapsed_sec` dinamicamente em `_snapshot` quando `started_at` definido e `eta_sec = round((elapsed / completed) * (total - completed), 1)` quando `completed > 0` e `status in ("running", "cancelling")`.
* Processa URLs respeitando ordem agrupada/otimizada (ou mantendo dedupe intra-lote de `canonical_url` para que 23 links da mesma página no modo animado sejam 1 geração + 22 `reused_ids` instantâneos!).





**Passos (ordem estrita):**

1. Ler `src/broll_factory/cancellation.py`, `src/broll_factory/logging_utils.py`, `src/broll_factory/db.py`, `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/pipeline/jobs.py` e `src/broll_factory/pipeline/__init__.py`.
2. Atualizar `src/broll_factory/pipeline/ingest.py` com `group_urls_for_ingest`, regra de deduplicação por `canonical_url`/`anchor_key`, rotação de `ELEGANT_SITE_PRESETS` quando `camera_preset == "auto_rotate"`, propagação de `cancel_event` e `log_event`.
3. Atualizar `src/broll_factory/pipeline/jobs.py` e `src/broll_factory/pipeline/__init__.py`.
4. Criar `tests/test_dedupe_grouping_and_cancel_jobs_v9.py` validando:
* 5 links da mesma página (`[openai.com/index/meet-skydive/#:~:text=](https://openai.com/index/meet-skydive/#:~:text=)...`):
* No modo **animado** (`animated=True`, default): `capture_website_passages` captura apenas 1 passagem e gera **1 único asset**, os outros 4 são reutilizados (`reused`).
* No modo **estático** (`animated=False`) com `highlight_found=True` para 3 âncoras distintas e 1 repetida: gera exatamente **3 assets** distintos e reutiliza a 4ª repetida!
* No modo **estático** com `highlight_found=False`: gera apenas **1 asset** (não repete a página sem âncora encontrada).


* `group_urls_for_ingest` nos 54 links de referência: separa corretamente em grupo `video` (3) e `website` (51 → `to_create=8`, `dedup_in_batch=43` em modo animado; `to_create=51` em modo estático com âncora).
* `JobManager.cancel_job` interrompendo job em execução entre itens (marcando `status="cancelled"` e parando antes de processar URLs restantes) + checagem de `elapsed_sec`, `eta_sec`, `current_stage` e logs gravados com `job_id`.



**Edge Cases e Erros Previstos:**

* `cancel_job("inexistente")` → retornar `None`.
* `cancel_job` em job já `completed` → não sobrescrever status para `cancelled`; retornar snapshot `completed`.
* Lote de URLs onde 2 URLs têm o mesmo `canonical_url` mas apenas 1 está no banco em modo animado → 0 novas capturas, ambos retornam em `reused_ids`.
* `IngestPipeline.ingest_url` com `camera_preset="auto_rotate"` → seleciona deterministicamente um dos `ELEGANT_SITE_PRESETS` antes de chamar `render_site_3d`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_dedupe_grouping_and_cancel_jobs_v9.py tests/test_ingest_all_formats_v8.py tests/test_jobs_and_batch_api.py tests/test_search_and_ingest.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 4: API REST v0.9 (`preview-urls`, `jobs/{id}/cancel`, `logs` + Exportação) e WebUI Aprimorada [P1]

### TL;DR

Expõe na API REST os endpoints `POST /api/ingest/preview-urls`, `POST /api/jobs/{job_id}/cancel`, `GET /api/logs`, `GET /api/logs/export` (`jsonl`/`txt`/`zip`) e `DELETE /api/logs`, e aprimora a WebUI com organização visual de links por grupo de tipo, controles elegantes de site (`window_fit`, 5 novos efeitos suaves, defaults bonitos), barras de carregamento detalhadas (etapa, item, ETA, criados/reutilizados + botão **Parar**) e visualizador/exportador de logs em Diagnóstico & Sistema. Validado por `pytest tests/test_api_and_ui_v9.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/logging_utils.py` | Assinaturas de `configure_log_store`, `query`, `export_bytes`, `clear` |
| LER | `src/broll_factory/pipeline/ingest.py` | Assinatura de `group_urls_for_ingest` |
| LER | `src/broll_factory/pipeline/jobs.py` | Assinatura de `cancel_job` e novos campos de `JobRecord` |
| EDITAR | `src/broll_factory/api/server.py` | Configurar `LogStore` em `create_app`, adicionar `/api/ingest/preview-urls`, `/api/jobs/{job_id}/cancel`, `/api/logs`, `/api/logs/export`, `/api/logs` (`DELETE`) |
| EDITAR | `src/broll_factory/api/static/styles.css` | Estilos para grupos de links (`.url-group`), barra de progresso rica (`.progress-meta`, `.progress-indeterminate`), botão `Parar` e painel de logs (`.log-viewer`, `.log-line`, `.lvl-ERROR`/`.lvl-WARNING`) |
| EDITAR | `src/broll_factory/api/static/index.html` | Atualizar presets/defaults de site + `window_fit`, adicionar painel `Organizar por Tipo` na ingestão, botão `Parar` nas barras de progresso e seção `Logs & Debug (Exportar)` na aba Diagnóstico & Sistema |
| EDITAR | `src/broll_factory/api/static/ui_helpers.js` | Aprimorar `JobsDock` com etapa/item atual, ETA, criados/reutilizados, botão `Parar` (`POST /api/jobs/{id}/cancel`) e atalho `Logs` |
| EDITAR | `src/broll_factory/api/static/app.js` | Integrar `POST /api/ingest/preview-urls` (grupos por tipo), novos presets + `window_fit`, cancelamento inline e visualizador/exportador de logs (`JSONL`/`TXT`/`ZIP`) |
| CRIAR | `tests/test_api_and_ui_v9.py` | Testes HTTP de `preview-urls`, `cancel`, `logs`, `logs/export` (`jsonl`/`txt`/`zip` com segredos redigidos), auth `401` e marcadores de UI (zero `innerHTML`, zero CDN) |

**Contratos e Invariantes:**

* Novos endpoints em `src/broll_factory/api/server.py` (todos cobertos pelo middleware `API_TOKEN`):
* `POST /api/ingest/preview-urls` (body: `urls: list[str]`, `site_config: SiteRenderConfig | None = None`) → `200 UrlGroupingPlan` (`400` se `urls` vazia).
* `POST /api/jobs/{job_id}/cancel` → `200 JobRecord` (`404` se inexistente).
* `GET /api/logs?level=&job_id=&q=&limit=200` → `200 list[LogEntry]`.
* `GET /api/logs/export?format=zip|jsonl|txt&job_id=&level=&include_doctor=true` → `200 Response` com `Content-Disposition: attachment; filename="..."`:
* Quando `format == "zip"`: gera ZIP em memória contendo `broll-factory.jsonl`, `broll-factory.txt`, `stats.json`, `jobs.json` e (se `include_doctor=true`) `doctor.json` — tudo passado por `redact_secrets`.


* `DELETE /api/logs` → `200 {"cleared": int}`.


* WebUI (`index.html`, `ui_helpers.js`, `app.js`):
* **Ingestão de URLs:**
* Botão `Organizar links por tipo` (`#ingest-group-btn` → `POST /api/ingest/preview-urls`) renderiza cartões por grupo (`Vídeos`, `Sites & Artigos`, `Tweets`, `Imagens`, `Inválidos`) mostrando contagem `Criar`, `Já existe (reúso)`, `Duplicado no lote` e explicação clara da regra de página única vs âncora estática.
* `#ingest-site-camera` com default `"gentle_orbit"` ("Órbita suave 3D — padrão elegante") + `auto_rotate`, `cinematic_push`, `drift_left`, `drift_right`, `showcase_reveal`, `tilt_left`, `tilt_right`, `zoom_in`, `zoom_out`, `full_turn`, `spin_360`, `static`, `flat`.
* `#ingest-site-scroll` com default `"down"` ("Desce suavemente — padrão") + `none`, `up`, `down_up`, `up_down`.
* `#ingest-site-window-fit` (`adaptive` "Adaptativa ao tamanho da página", `wide` "Ampla", `fullscreen` "Tela quase cheia", `compact` "Compacta").
* `#ingest-site-duration` default `8`.


* **Barras de carregamento + Parar (`ui_helpers.js` + `app.js`):**
* Exibem `%`, `completed/total`, `current_stage`, `current_item` truncado com tooltip do valor completo, `elapsed_sec` + `ETA`, contagem `Criados / Reutilizados / Erros` e botão `Parar` (`#job-cancel-btn` / botão no card do `JobsDock`) chamando `POST /api/jobs/{id}/cancel` com confirmação visual imediata (`Cancelando...` → `Cancelado`).


* **Logs & Debug (aba Diagnóstico & Sistema):**
* Filtros `#logs-level`, `#logs-job-id`, `#logs-q`, botão `Atualizar logs`, botão `Exportar JSONL`, `Exportar TXT`, `Exportar Pacote Debug (.zip)` e `Limpar logs` (com `confirmDialog`), renderizados via `createElement`/`textContent` (zero `innerHTML`).





**Passos (ordem estrita):**

1. Ler `src/broll_factory/logging_utils.py`, `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/pipeline/jobs.py`, `src/broll_factory/api/server.py`, `src/broll_factory/api/static/styles.css`, `src/broll_factory/api/static/index.html`, `src/broll_factory/api/static/ui_helpers.js` e `src/broll_factory/api/static/app.js`.
2. Atualizar `src/broll_factory/api/server.py` integrando `LogStore` e os 5 novos endpoints.
3. Atualizar `styles.css`, `index.html`, `ui_helpers.js` e `app.js` preservando todos os marcadores validados pelos testes de UI existentes (v0.5–v0.8).
4. Criar `tests/test_api_and_ui_v9.py` validando todos os endpoints novos, proteção `API_TOKEN`, integridade do pacote `.zip` de debug (com segredos redigidos), ausência de `innerHTML`/CDN e presença dos controles de agrupamento, `window_fit`, botão `Parar` e exportação de logs.

**Edge Cases e Erros Previstos:**

* `GET /api/logs/export?format=exe` → HTTP `400`.
* `POST /api/jobs/nao-existe/cancel` → HTTP `404`.
* `POST /api/ingest/preview-urls` com `urls=[]` → HTTP `400`.
* `api_token` definido no `Settings` → pacote ZIP de debug nunca pode conter o valor real de `api_token` ou `twitterapi_io_key`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_api_and_ui_v9.py tests/test_api_and_ui_v8.py tests/test_ui_v5.py tests/test_ui_e2e_v6.py tests/test_ui_v7_e2e.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 5: CLI v0.9 (`export-logs`, Opções Elegantes de Site/Agrupamento), MCP v0.9 e Teste E2E Real no Playwright [P1]

### TL;DR

Adiciona `broll-factory export-logs` e novas flags (`--window-fit`, novos presets elegantes, `--group-preview`) na CLI, adiciona tools MCP `group_urls`, `cancel_job` e `export_debug_logs` protegidas por `@tool_guard`, e valida na prática via Playwright E2E o agrupamento de links, o botão `Parar` em job ativo e o visualizador/exportação de logs na WebUI. Validado por `pytest tests/test_cli_mcp_e2e_v9.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/logging_utils.py` | Conectar `export-logs` na CLI e `export_debug_logs` no MCP |
| LER | `tests/test_ui_v7_e2e.py` | Reutilizar padrão de boot efêmero `uvicorn` + Playwright |
| EDITAR | `src/broll_factory/cli.py` | Atualizar `ingest` (novos presets elegantes, default `gentle_orbit`/`down`/`8.0`, `--window-fit`, `--group-preview`), atualizar `verify-urls` (exibir `canonical_url` e grupos por tipo) e adicionar subcomando `export-logs` |
| EDITAR | `src/broll_factory/mcp_server.py` | Adicionar funções puras + tools MCP protegidas por `@tool_guard`: `group_urls` e `export_debug_logs` |
| CRIAR | `tests/test_cli_mcp_e2e_v9.py` | Testes de CLI (`export-logs` `zip`/`jsonl`/`txt`, `ingest --window-fit adaptive --site-camera gentle_orbit`, `verify-urls` agrupado), MCP (`group_urls`, `export_debug_logs`) e E2E real no Playwright (agrupar URLs na UI, clicar `Parar` em job lento e verificar status `cancelled`, abrir Logs na aba Sistema) |

**Contratos e Invariantes:**

* CLI (`src/broll_factory/cli.py`):
* `broll-factory ingest`:
* `--site-camera` aceita todos os 14 valores de `SiteCameraPreset` (default `"gentle_orbit"`).
* `--site-scroll` default `"down"`.
* `--window-fit {adaptive,wide,compact,fullscreen}` (default `"adaptive"`).
* `--group-preview`: exibe o `UrlGroupingPlan` agrupado por tipo (ou JSON com `--json`) e sai com `0` sem iniciar downloads/renders.


* `broll-factory export-logs --out <arquivo> [--format zip|jsonl|txt] [--job-id ID] [--level DEBUG|INFO|WARNING|ERROR] [--no-doctor]`:
* Infere `--format` da extensão de `--out` quando omitido (`zip`, `jsonl`, `txt`; default `zip`).
* Grava atomicamente via `write_bytes_atomic` e retorna `0`.




* MCP (`src/broll_factory/mcp_server.py`):
* `group_urls(urls: list[str], site_config: dict[str, object] | None = None) -> dict[str, object]`: retorna `UrlGroupingPlan.model_dump(mode="json")`.
* `export_debug_logs(output_path: str, fmt: Literal["zip", "jsonl", "txt"] = "zip", job_id: str | None = None, level: str | None = None) -> dict[str, object]`: grava arquivo de debug atomicamente em `output_path` e retorna `{"output_path": str, "format": fmt, "size_bytes": int, "entry_count": int}`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/logging_utils.py`, `src/broll_factory/cli.py`, `src/broll_factory/mcp_server.py` e `tests/test_ui_v7_e2e.py`.
2. Atualizar `src/broll_factory/cli.py` e `src/broll_factory/mcp_server.py`.
3. Criar `tests/test_cli_mcp_e2e_v9.py` cobrindo CLI, MCP e E2E real no Chromium (com pipeline fake lenta usando `time.sleep` controlada por `cancel_event` para testar o clique real no botão `Parar` da UI e validar transição para `cancelled`, além de zero `pageerror` no console).

**Edge Cases e Erros Previstos:**

* `broll-factory export-logs --out debug.exe` com formato não suportado → retornar exit code `2` com erro legível em `stderr`.
* `export_debug_logs` via MCP com `fmt="invalid"` → `@tool_guard` devolve `{"ok": False, "error_code": "validation_error", ...}`.
* Botão `Parar` clicado 2 vezes seguidas na UI → desabilita durante requisição e encerra limpo sem erro JS no console.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_cli_mcp_e2e_v9.py tests/test_cli_mcp_v8.py tests/test_mcp_guard_and_cli_v6.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes (incluindo E2E no Chromium) aprovados.

## Fase 6: Bump `v0.9.0`, Documentação, Auditoria Final, `repomix` e Release [P2]

### TL;DR

Atualiza versão para `0.9.0`, atualiza `README.md` e `repomix.config.json` (incluindo `logging_utils.py` e `cancellation.py` e excluindo `*.jsonl`/`*.log`), executa auditoria final de limpeza/DRY em toda a codebase, atualiza `repomix` e conclui a release `v0.9.0`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `pyproject.toml` | Confirmar versão atual e `package-data` |
| LER | `repomix.config.json` | Confirmar exclusões (`*.jsonl`, `*.log`, `*.zip`, `data/**`) |
| LER | `README.md` | Conferir seções de uso, sites 3D, jobs e debug |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.9.0"` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.9.0"` |
| EDITAR | `src/broll_factory/api/static/index.html` | Atualizar badge de versão na sidebar para `v0.9` |
| EDITAR | `repomix.config.json` | Garantir exclusão de `*.jsonl`, `*.log`, `*.zip`, `data/**`, `.venv/**`, `dist/**` |
| EDITAR | `README.md` | Documentar `v0.9.0`: canonização/deduplicação inteligente por página vs âncora estática, presets elegantes + janela adaptativa, agrupamento de links por tipo, cancelamento de jobs e exportação de logs de debug |

**Contratos e Invariantes:**

* `pyproject.toml` e `src/broll_factory/__init__.py` sincronizados em `"0.9.0"`.
* Wheel `dist/broll_factory-0.9.0-*.whl` deve obrigatoriamente conter `broll_factory/logging_utils.py`, `broll_factory/cancellation.py`, `broll_factory/extractors/web_utils.py`, `broll_factory/render/templates/site_3d.html`, `broll_factory/render/templates/_common.js` e todos os arquivos de `broll_factory/api/static/`.

**Passos (ordem estrita):**

1. Ler `pyproject.toml`, `src/broll_factory/__init__.py`, `src/broll_factory/api/static/index.html`, `repomix.config.json`, `README.md` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Atualizar `pyproject.toml` (`0.9.0`), `src/broll_factory/__init__.py` (`0.9.0`), `src/broll_factory/api/static/index.html` (`v0.9`), `repomix.config.json` e `README.md`.
3. Executar auditoria final de limpeza/DRY em `src/` e `tests/` (zero imports não usados, zero código morto, zero arquivos temporários) e rodar a suíte completa `ruff check . && mypy src tests && pytest -q`.
4. Executar `repomix` (ou `npx -y repomix` se não estiver no `PATH`) confirmando atualização limpa contendo `logging_utils.py` e `cancellation.py` e sem arquivos de log/mídia/caches.
5. Executar o fluxo de release `v0.9.0`:
* Limpar artefatos antigos de `dist/` e rodar `python -m build`.
* Validar via `zipfile` o conteúdo completo da wheel `dist/broll_factory-0.9.0-*.whl`.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.9.0` (`git tag -a v0.9.0 -m "Release v0.9.0"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que build local e tag `v0.9.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* `dist/` contendo wheels antigos (`0.8.0` / `0.7.0`) → limpar `dist/` antes do `python -m build`.
* `repomix` ou `npx` ausente no `PATH` → parar no Circuit Breaker reportando a ausência do binário.
* Arquivos `.jsonl`/`.log` gerados localmente durante testes manuais → garantidos fora do empacotamento via `repomix.config.json`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && npx -y repomix && python -m build && python -c "import glob, zipfile; w = sorted(glob.glob('dist/broll_factory-0.9.0-*.whl'))[-1]; names = set(zipfile.ZipFile(w).namelist()); required = ('broll_factory/logging_utils.py', 'broll_factory/cancellation.py', 'broll_factory/extractors/web_utils.py', 'broll_factory/render/templates/site_3d.html', 'broll_factory/render/templates/_common.js', 'broll_factory/api/static/index.html', 'broll_factory/api/static/styles.css', 'broll_factory/api/static/app.js', 'broll_factory/api/static/ui_helpers.js'); missing = [r for r in required if r not in names]; assert not missing, missing"`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada, `repomix` atualizado sem mídia/logs/caches, wheel `0.9.0` validada e tag `v0.9.0` confirmada via `git tag -l v0.9.0` (quando em repositório Git).
