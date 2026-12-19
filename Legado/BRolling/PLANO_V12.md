## TL;DR

* **Objetivo:** Corrigir os 4 problemas auditados na `v0.10.0` (`v0.10.0` → `v0.10.1`): (1) tornar todos os vídeos (inclusive `.mov` ProRes 4444 com alpha) reproduzíveis no navegador antes de aprovar via proxy H.264 MP4 em cache + controles/modal de preview no Inbox; (2) eliminar o colapso silencioso de 51 links com âncoras `#:~:text=` em apenas 8 páginas via `SiteDedupMode` explícito (`per_anchor` como padrão) + logs detalhados de cada item/YouTube/erro + fallback anti-bot em `web.py`; (3) corrigir leaks/chamada quebrada em `card_studio.js` e exibir lista completa de erros/reúso na WebUI; (4) nomear todos os arquivos Repomix com a versão (`repomix-broll-factory-v<VERSAO>.md`).
* **Plano:** 4 fases em ordem sequencial (`Fase 1` → `Fase 4`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix-broll-factory-v0.10.1.md` gerado + release `v0.10.1` concluída com PASS

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; usar CDN externa ou `innerHTML` com dados dinâmicos; quebrar marcadores/IDs validados pelos testes existentes.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` / `encoding="utf-8-sig"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Proxy de Preview Web para Vídeos `.mov`/ProRes (`ffmpeg.py`, `server.py`, `maintenance.py`) [P0]

### TL;DR

Implementa geração atômica e cacheada de proxy MP4 H.264 (`build_web_preview_mp4`) para vídeos em containers/codecs não suportados pelo `<video>` do Chrome/Edge (como `.mov` ProRes 4444 com alpha), expõe `?web_preview=1` em `GET /media/{asset_id}` mantendo o arquivo master intocado para download/FCPXML e integra a limpeza do cache ao `DELETE`/`reject` e `garbage_collect`. Validado por `pytest tests/test_web_video_preview_v101.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/media/ffmpeg.py` | Confirmar `run_ffmpeg`, `_tmp_output_path`, `remove_partial` e `resolve_h264_encoder` |
| LER | `src/broll_factory/api/server.py` | Inspecionar `GET /media/{asset_id}`, `POST /api/assets/{asset_id}/reject` e `DELETE /api/assets/{asset_id}` |
| LER | `src/broll_factory/pipeline/maintenance.py` | Confirmar lógica de `orphan_thumb_files` em `garbage_collect` |
| EDITAR | `src/broll_factory/media/ffmpeg.py` | Adicionar `WEB_NATIVE_VIDEO_SUFFIXES` e `build_web_preview_mp4` (saída atômica H.264 `yuv420p` `+faststart` com fundo xadrez escuro quando `has_alpha=True`) |
| EDITAR | `src/broll_factory/media/__init__.py` | Exportar `WEB_NATIVE_VIDEO_SUFFIXES` e `build_web_preview_mp4` |
| EDITAR | `src/broll_factory/api/server.py` | Suportar `web_preview: bool = False` em `GET /media/{asset_id}` com cache por `(asset_id, sha256[:12])` + lock por asset, `media_type` explícito e remoção do proxy em `reject(delete_file=True)` / `DELETE` |
| EDITAR | `src/broll_factory/pipeline/maintenance.py` | Considerar proxies `preview_{id}_{sha12}.mp4` de assets ativos como referenciados em `garbage_collect` (e limpar proxies órfãos de assets removidos) |
| CRIAR | `tests/test_web_video_preview_v101.py` | Testes de `build_web_preview_mp4` sobre `.mov` ProRes 4444 real, `GET /media/{id}?web_preview=1` retornando `video/mp4` reproduzível + `GET /media/{id}` preservando `.mov` master, cache idempotente e GC preservando/limpando proxies |

**Contratos e Invariantes:**

* `src/broll_factory/media/ffmpeg.py`:
* `WEB_NATIVE_VIDEO_SUFFIXES: frozenset[str] = frozenset({".mp4", ".webm"})`.
* `build_web_preview_mp4(input_path: Path, output_path: Path, *, has_alpha: bool = False, max_width: int = 1280, max_height: int = 720, encoder: VideoEncoder = "auto") -> Path`:
* Valida `input_path.exists()` (`FileNotFoundError`), `max_width > 0` e `max_height > 0` (`ValueError`).
* Escreve em `_tmp_output_path(destination)` e move atomicamente via `os.replace` em `try/finally: remove_partial(tmp_path)`.
* Usa `scale` mantendo proporção sem upscale com dimensões pares (`scale='min(iw,{max_width})':'min(ih,{max_height})':force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2`).
* Quando `has_alpha=True`: compõe o vídeo sobre um fundo escuro `#0f172a` (ou padrão xadrez sutil via `geq`/cor sólida `#0f172a` + `overlay=shortest=1`) via `-filter_complex` para que elementos claros/escuros com transparência fiquem nítidos no navegador sem artefatos pretos; sempre converte para `-pix_fmt yuv420p -c:v libx264 -preset ultrafast -crf 23 -movflags +faststart -an` (usar `libx264` `ultrafast` no proxy garante máxima compatibilidade H.264 Baseline/Main em todos os navegadores sem risco de falha NVENC em perfis estranhos).




* `src/broll_factory/api/server.py`:
* Helper `_preview_proxy_path(settings: Settings, asset: AssetRecord) -> Path`: retorna `Path(settings.thumb_dir or (settings.data_dir / "thumbs")) / f"preview_{asset.id}_{asset.sha256[:12]}.mp4"`.
* `GET /media/{asset_id}` aceita query `web_preview: bool = False`:
* Quando `web_preview=False` (download / master): retorna `FileResponse(file_path, media_type=...)` com o arquivo original intacto (suporte nativo a HTTP `Range`).
* Quando `web_preview=True` e `asset.media_type == "video"` e `file_path.suffix.lower() not in WEB_NATIVE_VIDEO_SUFFIXES`:
* Verifica se `proxy_path.exists()` (retorna imediatamente se já em cache).
* Se não existe, adquire lock por `asset.id` (`dict[int, threading.Lock]` protegido por lock global) e gera via `await asyncio.to_thread(build_web_preview_mp4, file_path, proxy_path, has_alpha=bool(asset.has_alpha))`.
* Retorna `FileResponse(proxy_path, media_type="video/mp4")`.


* Quando `web_preview=True` e `file_path.suffix.lower() in WEB_NATIVE_VIDEO_SUFFIXES` (ou `media_type != "video"`): retorna diretamente `file_path` sem custo de transcode.


* Em `DELETE /api/assets/{asset_id}` (`delete_file=True`), `POST /api/assets/{asset_id}/reject` (`delete_file=True`) e `POST /api/assets/batch-status` (`delete_files=True`): remover também `_preview_proxy_path(settings, asset)` com `unlink(missing_ok=True)`.


* `src/broll_factory/pipeline/maintenance.py`:
* Em `garbage_collect`: adicionar `thumb_dir / f"preview_{asset.id}_{asset.sha256[:12]}.mp4"` ao conjunto `referenced_thumbs` para assets existentes; arquivos `preview_*.mp4` de assets excluídos continuam sendo detectados e removidos como `orphan_thumb_files`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/media/ffmpeg.py`, `src/broll_factory/media/__init__.py`, `src/broll_factory/api/server.py` e `src/broll_factory/pipeline/maintenance.py`.
2. Implementar `WEB_NATIVE_VIDEO_SUFFIXES` e `build_web_preview_mp4` em `src/broll_factory/media/ffmpeg.py` e exportar em `src/broll_factory/media/__init__.py`.
3. Atualizar `src/broll_factory/api/server.py` com `?web_preview=1`, lock por asset, `media_type` correto e limpeza de proxy em deleções.
4. Atualizar `src/broll_factory/pipeline/maintenance.py` para preservar proxies de assets ativos e limpar órfãos.
5. Criar `tests/test_web_video_preview_v101.py` gerando um clipe `.mov` ProRes 4444 (`yuva444p10le`) real via `encode_png_stream(..., alpha=True, alpha_format="mov")`, registrando no banco e validando:
* `GET /media/{id}` retorna o `.mov` original intacto (`video/quicktime`).
* `GET /media/{id}?web_preview=1` retorna HTTP `200` `video/mp4`, cria o arquivo em cache `preview_{id}_{sha12}.mp4` (validado com `probe_media` como H.264 `yuv420p` reproduzível), e uma 2ª requisição reutiliza o cache sem re-executar `build_web_preview_mp4`.
* `GET /media/{id}?web_preview=1` com header `Range: bytes=0-1023` retorna HTTP `206`.
* `garbage_collect(dry_run=True)` NÃO marca o proxy do asset ativo como órfão; após `DELETE /api/assets/{id}?delete_file=true`, o proxy é removido do disco.



**Edge Cases e Erros Previstos:**

* Duas requisições simultâneas a `GET /media/{id}?web_preview=1` para um `.mov` ainda sem cache → o lock por `asset.id` garante que apenas 1 transcode ocorra e a 2ª requisição leia o arquivo já pronto.
* Arquivo `.mov` ausente no disco → retornar HTTP `404` antes de tentar transcodificar.
* Asset `.mp4` ou `.webm` pedido com `?web_preview=1` → fast-path direto sem chamar FFmpeg nem criar proxy duplicado.
* Vídeo de dimensão ímpar ou retrato (`1080x1920`) → `trunc(iw/2)*2:trunc(ih/2)*2` garante dimensões pares obrigatórias para `yuv420p`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_web_video_preview_v101.py tests/test_ffmpeg.py tests/test_api_webui_v7.py tests/test_maintenance_and_cli_v2.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: Deduplicação Explícita por Âncora (`SiteDedupMode`), Logs Completos por Item e Anti-Bot Fallback (`config.py`, `web.py`, `ingest.py`, `jobs.py`) [P0]

### TL;DR

Adiciona `SiteDedupMode = Literal["per_anchor", "static_anchors_only", "per_page"]` com padrão `"per_anchor"` (gerando B-roll para cada passagem `#:~:text=` distinta nos 54 links enquanto continua canonizando URLs, abrindo cada domínio 1 única vez e deduplicando URL+âncora iguais), registra logs estruturados para cada item/reúso/erro/YouTube em `jobs.py`/`ingest.py` e adiciona fallback headed/real-browser anti-bloqueio em `web.py` (para casos como `helpx.adobe.com`). Validado por `pytest tests/test_dedup_mode_logs_and_antibot_v101.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/extractors/web.py` | Inspecionar `_open_web_context`, `_navigate_and_verify` e `capture_website_passages` |
| LER | `src/broll_factory/pipeline/ingest.py` | Inspecionar `is_static_site_mode`, `group_urls_for_ingest`, `pre_capture_websites`, `_ingest_website` e `_ingest_video` |
| LER | `src/broll_factory/pipeline/jobs.py` | Inspecionar `_run_ingest_urls` e `_item_dedup_key` |
| EDITAR | `src/broll_factory/config.py` | Adicionar `web_fallback_headed: bool = True` em `Settings` |
| EDITAR | `.env.example` | Documentar `WEB_FALLBACK_HEADED=true` |
| EDITAR | `src/broll_factory/render/renderer.py` | Adicionar `SiteDedupMode = Literal["per_anchor", "static_anchors_only", "per_page"]` e campo `dedup_mode: SiteDedupMode = "per_anchor"` em `SiteRenderConfig` |
| EDITAR | `src/broll_factory/render/__init__.py` | Exportar `SiteDedupMode` |
| EDITAR | `src/broll_factory/extractors/web.py` | Adicionar `fallback_headed: bool = True` em `WebSessionConfig`, usar User-Agent Chrome real (sem `HeadlessChrome`), retry automático em modo visível/canal real (`chrome`/`msedge`) quando `headless=True` recebe `WebBlockedError`, e logar `status_code`/`title`/`body_snippet` no evento `web_capture_blocked` |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Aplicar `site_config.dedup_mode` em `group_urls_for_ingest`, `pre_capture_websites` e `_ingest_website`; registrar `log_event` detalhados em `_ingest_video`, `_ingest_website` e `_ingest_tweet` |
| EDITAR | `src/broll_factory/pipeline/jobs.py` | Respeitar `site_config.dedup_mode` em `_item_dedup_key` e registrar `log_event` para cada item (`job_item_created`, `job_item_reused`, `job_item_deduped`, `job_item_error`) incluindo o motivo e erro exato |
| CRIAR | `tests/test_dedup_mode_logs_and_antibot_v101.py` | Testes dos 3 modos de `SiteDedupMode` sobre os 54 links de referência (confirmando 54/54 itens criados em `per_anchor` com apenas 8 carregamentos web vs 11 em `per_page`), logs completos por item no `LogStore` e fallback `fallback_headed` em `web.py` |

**Contratos e Invariantes:**

* `SiteDedupMode = Literal["per_anchor", "static_anchors_only", "per_page"]` em `src/broll_factory/render/renderer.py`:
* Campo em `SiteRenderConfig`: `dedup_mode: SiteDedupMode = "per_anchor"`.
* Helper `should_dedup_by_anchor(site_config: SiteRenderConfig) -> bool` em `src/broll_factory/pipeline/ingest.py`:
* `"per_anchor"` → `True` (cada âncora `#:~:text=` distinta gera 1 B-roll focado na passagem mesmo em modo animado; página + âncora repetidas ou página sem âncora repetida são deduplicadas/reutilizadas).
* `"static_anchors_only"` → `is_static_site_mode(site_config)` (somente separa âncoras quando estático).
* `"per_page"` → `False` (sempre gera no máximo 1 B-roll por página canônica, ignorando âncoras).


* Em `_ingest_website`:
* Quando `should_dedup_by_anchor(site_config)` e `anchor_key != ""`:
* Busca no banco por `find_by_canonical_url(canon, anchor_key=anchor_key)`.
* Se `result.highlight_found is True`: renderiza e salva com `canonical_url=canon, anchor_key=anchor_key`, `max_dhash_distance=None`, `max_duplicate_sim=None` (para nunca colapsar passagens distintas do mesmo artigo!).
* Se `result.highlight_found is False`: consulta `find_by_canonical_url(canon, anchor_key=None)` para não repetir páginas cuja âncora não foi encontrada na tela.


* Quando `not should_dedup_by_anchor(site_config)` ou `anchor_key == ""`:
* Consulta `find_by_canonical_url(canon, anchor_key=None)` antes de capturar e salva `anchor_key=""`.






* Logs estruturados obrigatórios (para nunca mais haver "silêncio" no `broll-factory.txt`):
* Em `src/broll_factory/pipeline/ingest.py`:
* `_ingest_video`: `log_event("INFO", "ingest", "video_download_start", ...)` → `video_download_ok` (com `duration_ms`, `sliced`, `clips_count`) ou `video_download_error`.
* `_ingest_website`: `log_event("INFO", "ingest", "website_reused", ...)` quando reutilizado do banco.


* Em `src/broll_factory/pipeline/jobs.py`:
* Para cada URL no loop `_run_ingest_urls`: emitir `log_event`:
* `job_item_reused` (`INFO`, `details={"asset_id": ..., "reason": "reuse_db"}`)
* `job_item_deduped` (`INFO`, `details={"asset_id": ..., "reason": "dedup_batch", "dedup_mode": ...}`)
* `job_item_created` (`INFO`, `details={"created_ids": ..., "reused_ids": ..., "kind": ...}`)
* `job_item_error` (`ERROR`, `details={"error_type": ..., "error": ...}`)


* Em `job_completed`: incluir `details={"created": len(...), "reused": len(...), "skipped": ..., "errors": len(...), "dedup_mode": ...}`.




* Anti-bot / fallback em `src/broll_factory/extractors/web.py`:
* `WebSessionConfig`: adicionar `fallback_headed: bool = True` (carregado de `Settings.web_fallback_headed`).
* `_DESKTOP_USER_AGENT`: garantir string moderna realista de Chrome Windows sem `"HeadlessChrome"`.
* `_capture_passages_once(...)`: extrair lógica interna de `capture_website_passages`; se levantar `WebBlockedError` E `resolved_session.headless is True` E `resolved_session.fallback_headed is True` E `resolved_session.cdp_url is None`:
* Loga `log_event("WARNING", "web", "web_capture_retry_headed", ...)` e tenta 1 única vez com `headless=False` (preferindo `channel="chrome"` ou `"msedge"` se configurado/disponível, com fallback para Chromium do Playwright).
* Se o retry também falhar ou não conseguir abrir janela (ex.: ambiente headless sem display), propaga o `WebBlockedError` original intacto (fail-closed!).


* No evento `web_capture_blocked`: gravar `details={"reason": reason, "status_code": status_code, "title": title[:160], "body_snippet": body_text.strip()[:300]}`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/config.py`, `.env.example`, `src/broll_factory/render/renderer.py`, `src/broll_factory/render/__init__.py`, `src/broll_factory/extractors/web.py`, `src/broll_factory/pipeline/ingest.py` e `src/broll_factory/pipeline/jobs.py`.
2. Atualizar `src/broll_factory/config.py` e `.env.example` com `web_fallback_headed`.
3. Atualizar `src/broll_factory/render/renderer.py` e `src/broll_factory/render/__init__.py` com `SiteDedupMode` e `dedup_mode="per_anchor"`.
4. Atualizar `src/broll_factory/extractors/web.py` com `fallback_headed`, retry único em `WebBlockedError` e detalhes de diagnóstico no log.
5. Atualizar `src/broll_factory/pipeline/ingest.py` e `src/broll_factory/pipeline/jobs.py` com `should_dedup_by_anchor` e logs detalhados por item.
6. Atualizar testes existentes em `tests/test_dedupe_grouping_and_cancel_jobs_v9.py` (se algum teste assumia `dedup_mode="static_anchors_only"` como default implícito, passar explicitamente `dedup_mode="static_anchors_only"` nesse caso específico) e criar `tests/test_dedup_mode_logs_and_antibot_v101.py` validando:
* Os 54 links de referência em `group_urls_for_ingest`:
* `dedup_mode="per_anchor"` (default) → `to_create == 54`, `unique_web_pages == 8`, `dedup_in_batch == 0`; adicionando 1 link repetido (`December%2014%2C%202026` duplicado com `?utm_source=x`) → `dedup_in_batch == 1`.
* `dedup_mode="static_anchors_only"` com `animated=True` → `to_create == 11` (8 sites + 3 vídeos), `dedup_in_batch == 43`.
* `dedup_mode="per_page"` → `to_create == 11`, `dedup_in_batch == 43`.


* `JobManager` gravando `job_item_created`, `job_item_deduped` e `job_item_error` no `LogStore` com `job_id` e `url`.
* `capture_website_passages` acionando retry `headless=False` quando `fallback_headed=True` e o 1º intento lança `WebBlockedError`, e NÃO retentando quando `fallback_headed=False`.



**Edge Cases e Erros Previstos:**

* `dedup_mode="per_anchor"` com 2 links para a mesma página SEM `#:~:text=` → ambos têm `anchor_key=""`, então o 2º é deduplicado normalmente (`dedup_batch` / `reuse_db`).
* `dedup_mode="per_anchor"` quando `highlight_found=False` em 2 links da mesma página → o 1º gera com `anchor_key=""` e o 2º reutiliza sem duplicar a página.
* Retry `fallback_headed=True` em servidor sem display (Linux CI/headless) onde `launch(headless=False)` levanta erro do Playwright → capturar erro do retry e relançar o `WebBlockedError` original sem mascarar a causa.
* Testes anteriores da v0.9 que validavam o modo `static_anchors_only` → revisar e manter toda a cobertura v0.9 verde passando `dedup_mode="static_anchors_only"` onde o teste visa explicitamente aquele modo.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_dedup_mode_logs_and_antibot_v101.py tests/test_dedupe_grouping_and_cancel_jobs_v9.py tests/test_ingest_all_formats_v8.py tests/test_web_capture_v8.py tests/test_jobs_and_batch_api.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: Visualização Completa de Vídeos no Inbox (Controles + Proxy Web + Modal Lightbox) e Melhorias na WebUI (`index.html`, `styles.css`, `app.js`, `ui_helpers.js`, `card_studio.js`) [P0]

### TL;DR

Garante visualização imediata e fluida de todos os vídeos antes de aprovar no Inbox (usando `/media/{id}?web_preview=1`, `controls = true`, `preload = "metadata"`, feedback de erro explícito e Modal Lightbox `#video-preview-modal` com atalho `P` e botões `Aprovar`/`Rejeitar`), adiciona seletor `dedup_mode` e relatório completo de erros/itens na Ingestão, e corrige o leak de ObjectURL + atualização do Inbox em `card_studio.js`. Validado por teste E2E real no Playwright (`tests/test_inbox_video_preview_e2e_v101.py`).

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/static/index.html` | Mapear estrutura de `tab-inbox`, `tab-ingest` e overlays |
| LER | `src/broll_factory/api/static/app.js` | Mapear `cardFor`, `galleryCard`, `buildSiteConfigFromUi`, `#ingest-report` e atalhos de teclado |
| LER | `src/broll_factory/api/static/ui_helpers.js` | Mapear `mediaUrl` e `openAssetDrawer` |
| LER | `src/broll_factory/api/static/card_studio.js` | Corrigir vazamento de `URL.createObjectURL` e refresh da fila após gerar card |
| EDITAR | `src/broll_factory/api/static/styles.css` | Estilos do Modal Lightbox `#video-preview-modal`, badge de erro de player `.video-error-box` e lista detalhada de resultado de ingestão `.ingest-details` |
| EDITAR | `src/broll_factory/api/static/index.html` | Adicionar seletor `#ingest-site-dedup-mode` com tooltip explicativo, modal `#video-preview-modal` (player grande + metadados + `Aprovar`/`Rejeitar`/`Fechar`), atualizar atalho `<kbd>P</kbd> Visualizar` na sidebar e bump badge `v0.10.1` |
| EDITAR | `src/broll_factory/api/static/ui_helpers.js` | Estender `mediaUrl(kind, assetId, params)` para suportar `?web_preview=1` (preservando `?token=...`), usar `web_preview: 1` no `<video>` do Drawer e adicionar helper `openVideoModal` / `closeVideoModal` |
| EDITAR | `src/broll_factory/api/static/app.js` | Adicionar `controls = true`, `preload = "metadata"`, `web_preview: 1`, fallback visual em `error` e botão `Visualizar (P)` em `cardFor` (Inbox) + `web_preview: 1` em `galleryCard` + envio de `dedup_mode` em `buildSiteConfigFromUi` + lista completa de erros em `#ingest-report` + expor `window.__BrollApp = { loadQueue, activateTab }` |
| EDITAR | `src/broll_factory/api/static/card_studio.js` | Revogar ObjectURL anterior em `#studio-preview-btn` e chamar `window.__BrollApp.loadQueue()` após gerar B-roll |
| CRIAR | `tests/test_inbox_video_preview_e2e_v101.py` | Teste E2E real no Playwright com um vídeo `.mov` ProRes 4444 no Inbox validando: `<video>` possui `controls`, `src` aponta para `?web_preview=1`, `readyState >= 1` e `videoWidth > 0` (reproduzível de verdade no Chromium!), clique em `Visualizar (P)` abre `#video-preview-modal`, clique em `Aprovar` dentro do modal aprova no banco e seletor `dedup_mode` atualiza `Organizar links por tipo` |

**Contratos e Invariantes:**

* `mediaUrl(kind, assetId, extraParams)` em `src/broll_factory/api/static/ui_helpers.js`:
* Monta query string segura com `URLSearchParams`: inclui `token` (se configurado) e quaisquer `extraParams` (ex.: `{ web_preview: "1" }`).
* Todas as tags `<video>` (Inbox `cardFor`, Galeria `galleryCard`, Drawer `openAssetDrawer` e Lightbox `openVideoModal`) usam `mediaUrl("media", asset.id, { web_preview: "1" })`.
* Todos os botões `Baixar` continuam usando `mediaUrl("media", asset.id)` (sem `web_preview`, baixando o arquivo master original!).


* `cardFor(asset, index)` no Inbox (`src/broll_factory/api/static/app.js`):
* Para vídeos:
* `video.controls = true`
* `video.preload = "metadata"`
* `video.muted = true`, `video.loop = true`, `video.playsInline = true`
* `video.src = mediaUrl("media", asset.id, { web_preview: "1" })`
* Listener `video.addEventListener("error", ...)`: exibe caixa `.video-error-box` legível dentro do card (`"Não foi possível carregar o preview deste vídeo."`) com botão `Tentar novamente` (sem falhar silenciosamente).
* Badge informativo `ALPHA (master .mov)` quando `asset.has_alpha` e `String(asset.file_path || "").toLowerCase().endsWith(".mov")`.
* Botão `Visualizar (P)` na barra `.actions` do card que abre `#video-preview-modal` com player grande (`controls = true`, `autoplay = true`, `muted = true`, `loop = true`), informações do asset (título, duração, resolução, `source_url`, tags) e botões diretos `Aprovar`, `Rejeitar`, `Rejeitar e apagar` e `Fechar (Esc)`.


* Atalho de teclado `p` / `P` no Inbox (fora de inputs): abre `#video-preview-modal` para o item ativo; `Escape` fecha `#video-preview-modal` antes de qualquer outra ação.


* Seletor `#ingest-site-dedup-mode` em `index.html` e `buildSiteConfigFromUi()` em `app.js`:
* Opções claras com tooltip:
* `per_anchor` (padrão selecionado): `"1 B-roll por passagem (#:~:text=)"`
* `static_anchors_only`: `"1 por página se animado; por passagem se estático"`
* `per_page`: `"1 B-roll por página única (ignora âncoras)"`


* Em `#ingest-report`: além da linha resumo (`Criados · Reutilizados · Erros`), renderizar lista `.ingest-details` com **todos** os erros (URL + tipo + mensagem) via `createElement`/`textContent` (zero `innerHTML`) para que nenhum link falho fique oculto.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/static/index.html`, `src/broll_factory/api/static/styles.css`, `src/broll_factory/api/static/ui_helpers.js`, `src/broll_factory/api/static/app.js` e `src/broll_factory/api/static/card_studio.js`.
2. Atualizar `src/broll_factory/api/static/styles.css` e `src/broll_factory/api/static/index.html` (preservando todos os marcadores esperados pelas suítes v0.5–v0.10).
3. Atualizar `src/broll_factory/api/static/ui_helpers.js`, `src/broll_factory/api/static/app.js` e `src/broll_factory/api/static/card_studio.js` (zero `innerHTML`, zero CDN).
4. Criar `tests/test_inbox_video_preview_e2e_v101.py` executando Playwright real contra servidor efêmero `uvicorn` com um `.mov` ProRes 4444 no Inbox e comprovando:
* `video.controls === true` e `video.src` contém `web_preview=1`.
* O vídeo carrega de verdade no Chromium (`await page.wait_for_function("() => { const v = document.querySelector('#queue video'); return v && v.readyState >= 1 && v.videoWidth > 0; }")`).
* Clicar no botão `Visualizar (P)` abre `#video-preview-modal` com vídeo reproduzível e clicar em `Aprovar` dentro do modal muda o status para `"approved"` no SQLite.
* Alterar `#ingest-site-dedup-mode` entre `per_anchor` e `per_page` e clicar `Organizar links por tipo` atualiza a contagem `Criar` corretamente na UI.
* Zero `pageerror` / `console.error` durante todo o fluxo.



**Edge Cases e Erros Previstos:**

* Clicar nos controles nativos do `<video>` (play/pause/timeline/volume) dentro de um card do Inbox → `card.click` não rouba foco nem desmarca checkboxes nem dispara aprovação acidental.
* Modal `#video-preview-modal` fechado em `Escape` ou no botão `×` → pausar `<video>` interno e limpar `src` para não continuar consumindo CPU/áudio em background.
* `api_token` configurado no `localStorage` → `mediaUrl("media", id, { web_preview: "1" })` gera `/media/{id}?token=...&web_preview=1` (query válida com `&`, nunca dois `?`!).

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_inbox_video_preview_e2e_v101.py tests/test_ui_v10_e2e.py tests/test_ui_v7_e2e.py tests/test_ui_e2e_v6.py tests/test_ui_v5.py tests/test_api_and_ui_v9.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes (incluindo prova real no Chromium de reprodução de vídeo `.mov` ProRes no Inbox) aprovados.

## Fase 4: CLI/MCP (`--dedup-mode`), Repomix Versionado (`repomix-broll-factory-v<VERSAO>.md`), Bump `v0.10.1` e Release [P1]

### TL;DR

Expõe `--dedup-mode` na CLI e `dedup_mode` no MCP, cria mecanismo determinístico para que todos os arquivos Repomix incluam a versão no nome (`repomix-broll-factory-v<VERSAO>.md`) sem empacotar repomixes antigos recursivamente, promove a versão para `0.10.1`, atualiza `README.md`, executa a suíte completa, gera `repomix-broll-factory-v0.10.1.md` e conclui a release `v0.10.1`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `repomix.config.json` | Conferir configuração atual de `include`, `ignore` e `output` |
| LER | `.gitignore` | Conferir padrões ignorados para adicionar `repomix-*.md` / `repomix-*.xml` |
| LER | `pyproject.toml` | Confirmar versão atual e `package-data` |
| LER | `README.md` | Conferir documentação de uso/versão |
| EDITAR | `src/broll_factory/cli.py` | Adicionar `--dedup-mode {per_anchor,static_anchors_only,per_page}` (default `per_anchor`) em `ingest` |
| EDITAR | `src/broll_factory/mcp_server.py` | Garantir `dedup_mode` aceito dentro de `site_config` em `ingest_urls` e `group_urls` |
| CRIAR | `scripts/pack_repomix.py` | Script determinístico que lê `broll_factory.__version__`, atualiza `repomix.config.json` (`output.filePath = f"repomix-broll-factory-v{version}.md"`), remove repomix genérico antigo sem versão e executa `repomix` gerando `repomix-broll-factory-v<VERSAO>.md` |
| EDITAR | `repomix.config.json` | Definir `output.filePath = "repomix-broll-factory-v0.10.1.md"` e excluir `repomix-*.md`, `repomix-*.xml`, `repomix-output*` em `ignore.customPatterns` |
| EDITAR | `.gitignore` | Adicionar `repomix-*.md`, `repomix-*.xml` e `repomix-output*` |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.10.1"` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.10.1"` |
| EDITAR | `README.md` | Documentar `v0.10.1`: preview web automático de `.mov`/ProRes no Inbox + Lightbox `P`, `--dedup-mode` (`per_anchor`/`static_anchors_only`/`per_page`), `WEB_FALLBACK_HEADED` e empacotamento Repomix versionado (`python scripts/pack_repomix.py`) |
| CRIAR | `tests/test_cli_dedup_and_repomix_v101.py` | Testes de `--dedup-mode` na CLI, consistência de `repomix.config.json` com `__version__` e exclusão de `repomix-*.md` em `repomix.config.json`/`.gitignore` |

**Contratos e Invariantes:**

* `scripts/pack_repomix.py`:
* Lê `version` de `broll_factory.__version__` (ou `pyproject.toml`), monta `target_name = f"repomix-broll-factory-v{version}.md"`.
* Sincroniza `repomix.config.json` `"output": {"filePath": target_name, "style": "markdown"}` preservando todas as demais chaves com `encoding="utf-8"`.
* Executa `repomix` (ou `npx -y repomix` se `repomix` não estiver no `PATH`) passando `--output target_name`, valida que `target_name` foi criado e não está vazio, e imprime o caminho gerado.


* `repomix.config.json`:
* `"output": {"filePath": "repomix-broll-factory-v0.10.1.md", "style": "markdown"}` (nome sempre referenciando a versão exata).
* `"ignore.customPatterns"` inclui `"repomix-*.md"`, `"repomix-*.xml"`, `"repomix-output*"` (além de mídia binária, `.venv/**`, `data/**`, `dist/**`, logs e caches).


* `pyproject.toml` e `src/broll_factory/__init__.py` sincronizados em `"0.10.1"`.

**Passos (ordem estrita):**

1. Ler `src/broll_factory/cli.py`, `src/broll_factory/mcp_server.py`, `repomix.config.json`, `.gitignore`, `pyproject.toml`, `src/broll_factory/__init__.py`, `README.md` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Atualizar `src/broll_factory/cli.py` adicionando `--dedup-mode` em `ingest` e confirmar repasse em `src/broll_factory/mcp_server.py`.
3. Criar `scripts/pack_repomix.py` e atualizar `repomix.config.json` e `.gitignore`.
4. Atualizar `pyproject.toml` (`0.10.1`), `src/broll_factory/__init__.py` (`0.10.1`) e `README.md`.
5. Criar `tests/test_cli_dedup_and_repomix_v101.py` validando `--dedup-mode` na CLI e validando que `repomix.config.json` aponta exatamente para `f"repomix-broll-factory-v{__version__}.md"` e exclui `repomix-*.md`.
6. Executar auditoria final de limpeza/DRY em `src/` e `tests/` e rodar a suíte completa `ruff check . && mypy src tests && pytest -q`.
7. Executar `python scripts/pack_repomix.py` confirmando geração de `repomix-broll-factory-v0.10.1.md` completo e livre de binários/logs/repomixes antigos.
8. Executar o fluxo de release `v0.10.1`:
* Limpar artefatos antigos de `dist/` e rodar `python -m build`.
* Validar via `zipfile` o conteúdo completo da wheel `dist/broll_factory-0.10.1-*.whl`.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.10.1` (`git tag -a v0.10.1 -m "Release v0.10.1"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que build local e tag `v0.10.1` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* `repomix` ou `npx` ausente no `PATH` → `scripts/pack_repomix.py` sai com exit code != 0 e mensagem clara em `stderr`; parar no Circuit Breaker.
* `repomix-broll-factory-v0.10.0.md` antigo presente na raiz do diretório ao rodar `pack_repomix.py` → garantidamente ignorado por `repomix-*.md` em `repomix.config.json` para não duplicar o tamanho do output.
* `dist/` contendo wheels antigos (`0.10.0`) → limpar `dist/` antes de `python -m build`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && python scripts/pack_repomix.py && python -m build && python -c "import glob, pathlib, zipfile; from broll_factory import __version__; rp = pathlib.Path(f'repomix-broll-factory-v{__version__}.md'); assert rp.exists() and rp.stat().st_size > 10000, rp; w = sorted(glob.glob(f'dist/broll_factory-{__version__}-*.whl'))[-1]; names = set(zipfile.ZipFile(w).namelist()); required = ('broll_factory/media/ffmpeg.py', 'broll_factory/api/server.py', 'broll_factory/api/static/index.html', 'broll_factory/api/static/styles.css', 'broll_factory/api/static/app.js', 'broll_factory/api/static/ui_helpers.js', 'broll_factory/api/static/card_studio.js'); missing = [r for r in required if r not in names]; assert not missing, missing"`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada (incluindo `tests/test_inbox_video_preview_e2e_v101.py`), `repomix-broll-factory-v0.10.1.md` gerado na raiz sem mídia/logs/repomixes antigos, wheel `0.10.1` validada e tag `v0.10.1` confirmada via `git tag -l v0.10.1` (quando em repositório Git).
