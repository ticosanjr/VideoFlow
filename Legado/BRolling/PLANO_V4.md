## TL;DR

* **Objetivo:** Consolidar a versão `v0.4.0` do `broll-factory` corrigindo bugs reais (FCPXML 1.9 `<media-rep>` e offsets órfãos, qualidade H.264 NVENC, `audio.py` em passada única, GDPR/lazy-load web), implementando `dHash` persistido no SQLite (deduplicação visual offline), fila assíncrona de ingestão com progresso + aprovação em lote na API/UI, refatoração DRY (`_common.js`, `tests/conftest.py`, helpers internos públicos) e substituição dos 4 `.bat` por um único launcher/instalador interativo `broll-factory.bat`.
* **Plano:** 6 fases em ordem sequencial (`Fase 1` → `Fase 6`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix` atualizado sem truncamento dos módulos `src/` + release `v0.4.0` concluída com PASS

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; criar abstrações fora do especificado; implementar integrações de stock externo.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Otimização de Mídia (`ffmpeg.py`, `audio.py`, `quality.py`) e APIs Internas Públicas [P0]

### TL;DR

Aplica flags de qualidade H.264 NVENC/CPU sem compressão destrutiva em textos, elimina o 2º processo FFmpeg de medição em `normalize_sfx`, elimina leitura dupla de imagem em `quality.py` com dHash vetorizado em NumPy e promove helpers privados usados entre módulos (`run_ffmpeg`, `remove_partial`, `stderr_tail`, `list_ffmpeg_encoders`). Validado por `pytest tests/test_ffmpeg.py tests/test_sfx_audio_and_db.py tests/test_quality_and_tweet_video.py tests/test_doctor_and_video.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| EDITAR | `src/broll_factory/media/ffmpeg.py` | Promover helpers públicos, adicionar `_h264_encode_args` (NVENC `-rc vbr -cq 19 -b:v 0 -preset p4` / `libx264` `-crf 18 -preset veryfast`) e `duration_sec` opcional em `extract_middle_frame` |
| EDITAR | `src/broll_factory/media/audio.py` | Usar helpers públicos de `ffmpeg.py` e extrair `output_i`/`output_tp` do `stderr` da própria passada de `loudnorm` (sem `_measure_loudness`) |
| EDITAR | `src/broll_factory/media/quality.py` | Abrir PNG uma única vez em `evaluate_frame_quality` e vetorizar `compute_dhash` em NumPy |
| EDITAR | `src/broll_factory/doctor.py` | Reutilizar `list_ffmpeg_encoders()` de `media/ffmpeg.py` removendo parsing duplicado |
| EDITAR | `tests/test_ffmpeg.py` | Cobrir `extract_middle_frame(..., duration_sec=...)` e `list_ffmpeg_encoders` |
| EDITAR | `tests/test_sfx_audio_and_db.py` | Validar que `normalize_sfx` não executa chamada extra de medição `loudnorm` |
| NÃO TOCAR | `src/broll_factory/db.py` | Persistência de `dHash` pertence à Fase 3 |

**Contratos e Invariantes:**

* `src/broll_factory/media/ffmpeg.py`:
* Promover e incluir em `__all__`:
* `stderr_tail(text: str, limit: int = 4000) -> str`
* `remove_partial(path: Path) -> None`
* `run_ffmpeg(cmd: list[str], *, cleanup: Path | None = None) -> subprocess.CompletedProcess[str]` (retorna o `CompletedProcess` para callers que precisam ler `stderr`, como `audio.py`)
* `list_ffmpeg_encoders() -> frozenset[str]` (com `@cache`)


* Helper `_h264_encode_args(resolved: ResolvedEncoder) -> list[str]`:
* `"h264_nvenc"` → `["-c:v", "h264_nvenc", "-rc", "vbr", "-cq", "19", "-b:v", "0", "-preset", "p4"]`
* `"libx264"` → `["-c:v", "libx264", "-crf", "18", "-preset", "veryfast"]`
* Reutilizar em `normalize_video`, `image_to_ken_burns` e `encode_png_stream` (quando `alpha=False`).


* `extract_middle_frame(video_path: Path, output_png: Path, duration_sec: float | None = None) -> Path`: quando `duration_sec` fornecido e maior que `0`, pula `probe_media(source)` e calcula `seek_sec = duration_sec / 2 if duration_sec >= 0.2 else 0.0`.


* `src/broll_factory/media/audio.py`:
* Remover imports privados de `ffmpeg.py` e remover `_measure_loudness`.
* `_normalize_pass` usa `loudnorm=I={target_lufs:g}:TP={true_peak_db:g}:LRA=11:print_format=json`, captura `CompletedProcess` retornado por `run_ffmpeg` e retorna `tuple[float | None, float | None]` parseando `output_i` e `output_tp` do bloco JSON no `stderr` (retornando `None` se valor for `"-inf"`, `"inf"`, `"nan"` ou não numérico).


* `src/broll_factory/media/quality.py`:
* Helper `_dhash_from_gray_image(gray_image: Image.Image, hash_size: int = 8) -> int`: redimensiona para `(hash_size + 1, hash_size)`, converte para `np.ndarray` `float32`, calcula `diff = (arr[:, 1:] > arr[:, :-1]).reshape(-1)` e empacota bits sem loops aninhados (mesma ordem de bits MSB-first do algoritmo anterior, preservando compatibilidade total de valores).
* `evaluate_frame_quality` abre `Image.open(path)` uma única vez, converte para `"L"`, calcula `mean_luma`, `sharpness` e chama `_dhash_from_gray_image(gray_img)`.


* `src/broll_factory/doctor.py`:
* `_check_alpha_encoders` usa `list_ffmpeg_encoders()` de `broll_factory.media.ffmpeg`, removendo `_ENCODER_LINE_RE` duplicado.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/media/ffmpeg.py`, `src/broll_factory/media/audio.py`, `src/broll_factory/media/quality.py`, `src/broll_factory/doctor.py`, `tests/test_ffmpeg.py` e `tests/test_sfx_audio_and_db.py`.
2. Atualizar `src/broll_factory/media/ffmpeg.py` promovendo `stderr_tail`, `remove_partial`, `run_ffmpeg`, `list_ffmpeg_encoders`, aplicando `_h264_encode_args` e adicionando `duration_sec` opcional em `extract_middle_frame`.
3. Refatorar `src/broll_factory/media/audio.py` para usar `run_ffmpeg` em passada única de `loudnorm` com `print_format=json`, parseando `output_i`/`output_tp` do `stderr` e removendo `_measure_loudness`.
4. Otimizar `src/broll_factory/media/quality.py` (single open + dHash vetorizado em NumPy).
5. Refatorar `src/broll_factory/doctor.py` para reutilizar `list_ffmpeg_encoders()`.
6. Adicionar testes em `tests/test_ffmpeg.py` (verificando que `extract_middle_frame(..., duration_sec=2.0)` não chama `probe_media`) e em `tests/test_sfx_audio_and_db.py` (contando execuções de `run_ffmpeg` em `normalize_sfx` == 1 em caso normal, e verificando `lufs`/`peak_db` finitos ou `None` em silêncio).

**Edge Cases e Erros Previstos:**

* `loudnorm` em silêncio absoluto emite `"output_i": "-inf"` ou `"output_tp": "-inf"` → `_parse_loudnorm_metrics` deve converter valores não finitos (`math.isfinite` falso) para `None`, nunca `float("-inf")`.
* `extract_middle_frame` com `duration_sec` negativo → lançar `ValueError`.
* `list_ffmpeg_encoders()` em teste com `ffmpeg` ausente → propagar `FfmpegNotFoundError` (em `doctor._check_alpha_encoders`, capturar `FfmpegNotFoundError` e `MediaProcessingError` retornando `CheckResult(status="fail")`).
* `compute_dhash` vetorizado deve produzir exatamente o mesmo inteiro de 64 bits que a implementação anterior para qualquer imagem (garantido pelos testes existentes em `tests/test_quality_and_tweet_video.py`).

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ffmpeg.py tests/test_sfx_audio_and_db.py tests/test_quality_and_tweet_video.py tests/test_doctor_and_video.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: FCPXML 1.9 Compatível com DaVinci Resolve, Hardening Web GDPR/Pool e Exports Públicos [P0]

### TL;DR

Corrige a conformidade FCPXML 1.9 (`<media-rep kind="original-media" src="..."/>`, remoção de `format="r1"` em assets de áudio e sincronização exata de SFX órfãos) decompondo `export.py` em helpers coesos, reforça captura web contra modais GDPR/lazy-load com `httpx.Client` reaproveitado e limpa exports/imports privados em `extractors` e `search`. Validado por `pytest tests/test_export_fcpxml.py tests/test_extractors.py tests/test_sfx_pipeline_and_matcher.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/extractors/video.py` | Inspecionar `_build_ytdlp_auth_args`, `DiscoveredVideo` e `search_youtube_urls` |
| LER | `src/broll_factory/search/embedder.py` | Inspecionar `search_sfx_lexical` para export em `search/__init__.py` |
| EDITAR | `src/broll_factory/pipeline/export.py` | Emitir `<media-rep>` FCPXML 1.9, corrigir asset de áudio e offset de SFX órfão, extrair `_build_resources`, `_build_spine`, `_attach_orphan_sfx` |
| EDITAR | `src/broll_factory/extractors/web.py` | Expandir `_HIDE_CSS` para banners GDPR/overflow lock, adicionar scroll de warm-up para `loading="lazy"` e pooling `httpx.Client` em `extract_large_images` |
| EDITAR | `src/broll_factory/extractors/video.py` | Promover `_build_ytdlp_auth_args` para `build_ytdlp_auth_args` |
| EDITAR | `src/broll_factory/pipeline/sfx.py` | Importar `build_ytdlp_auth_args` público e remover wrappers redundantes de diretório |
| EDITAR | `src/broll_factory/extractors/__init__.py` | Exportar `DiscoveredVideo`, `search_youtube_urls` e `build_ytdlp_auth_args` |
| EDITAR | `src/broll_factory/search/__init__.py` | Exportar `search_sfx_lexical` |
| EDITAR | `tests/test_export_fcpxml.py` | Validar `<media-rep kind="original-media" src="..."/>`, ausência de `format` em SFX e offset exato de SFX órfão após gap inicial |
| EDITAR | `tests/test_extractors.py` | Testar pooling `httpx.Client` e CSS GDPR em `web.py` |

**Contratos e Invariantes:**

* `src/broll_factory/pipeline/export.py` (FCPXML 1.9 estrito):
* `<asset>` de vídeo: `id`, `name`, `start="0s"`, `duration`, `hasVideo="1"`, `hasAudio="0"`, `format="r1"`, contendo filho obrigatório `<media-rep kind="original-media" src="file:///..."/>` (sem atributo `src` direto no `<asset>`).
* `<asset>` de SFX: `id`, `name`, `start="0s"`, `duration`, `hasVideo="0"`, `hasAudio="1"`, `audioSources="1"`, `audioChannels="2"`, `audioRate="48000"` (SEM atributo `format="r1"`), contendo filho obrigatório `<media-rep kind="original-media" src="file:///..."/>`.
* `_SpineEntry(NamedTuple)`: `element: Element`, `start_frames: int`, `end_frames: int`.
* `_attach_orphan_sfx(entries, orphan_suggestions, asset_refs, fps_value)`: localiza a entrada do spine onde `start_frames <= sfx_start_frames < end_frames` (ou última entrada se após o fim), e anexa `<asset-clip lane="-1" role="effects">` com `offset = _frames_to_time(max(0, sfx_start_frames - entry.start_frames), fps_value)` — garantindo sincronização exata mesmo quando o vídeo começa com `<gap>`.


* `src/broll_factory/extractors/web.py`:
* `_HIDE_CSS` inclui desbloqueio de scroll (`html, body { overflow: auto !important; overflow-y: auto !important; height: auto !important; }`) e ocultação de overlays GDPR comuns (`[id*="cookie"]`, `[class*="cookie"]`, `[id*="consent"]`, `[class*="consent"]`, `[aria-label*="cookie" i]`, `[id*="onetrust"]`, `[class*="onetrust"]`, `[id*="didomi"]`, `[class*="didomi"]`, `[id*="cmp"]`, `[class*="modal-backdrop"]`).
* Helper `_warmup_lazy_images(page)` executa scroll incremental em até 4 passos até `min(scrollHeight, _MAX_HEIGHT_PX)`, retorna a `(0, 0)` e aguarda até `1500ms` para imagens visíveis completarem carregamento (sem falhar o capture se uma imagem remota não responder).
* `extract_large_images` usa uma única instância `with httpx.Client(timeout=15.0, follow_redirects=True) as client:` para todos os downloads HTTP.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/pipeline/export.py`, `src/broll_factory/extractors/web.py`, `src/broll_factory/extractors/video.py`, `src/broll_factory/pipeline/sfx.py`, `src/broll_factory/extractors/__init__.py`, `src/broll_factory/search/__init__.py`, `src/broll_factory/search/embedder.py`, `tests/test_export_fcpxml.py` e `tests/test_extractors.py`.
2. Refatorar `src/broll_factory/pipeline/export.py` em `_build_resources`, `_build_spine` e `_attach_orphan_sfx` corrigindo `<media-rep>`, áudio sem `format="r1"` e offsets de órfãos.
3. Atualizar `src/broll_factory/extractors/web.py` com `_HIDE_CSS` GDPR, `_warmup_lazy_images` e `httpx.Client` reaproveitado.
4. Promover `build_ytdlp_auth_args` em `src/broll_factory/extractors/video.py`, atualizar `src/broll_factory/pipeline/sfx.py` (simplificando uso direto de `settings.sfx_dir`/`thumb_dir`/`tmp_dir` após `ensure_dirs()`) e atualizar `extractors/__init__.py` e `search/__init__.py`.
5. Atualizar `tests/test_export_fcpxml.py` (incluindo teste dedicado de SFX órfão em plano cujo primeiro elemento é `<gap>` de 2s) e `tests/test_extractors.py`.

**Edge Cases e Erros Previstos:**

* Plano FCPXML onde `matched[0]` começa em `2.0s` (gerando `<gap offset="0s" duration="60/30s">`) e há um `SfxSuggestion` órfão em `1.0s` → SFX órfão deve ser anexado ao `<gap>` inicial com `offset="30/30s"`, nunca ao clipe das `2.0s`.
* `<asset>` de SFX não pode conter `format="r1"` nem `src="..."` no elemento pai; `<media-rep kind="original-media" src="file:///..."/>` deve estar presente em todos os assets.
* `extract_large_images` recebendo 0 URLs HTTP (apenas `data:` URIs ou lista vazia) → não abrir conexões externas desnecessárias.
* Página com erro de JS durante `_warmup_lazy_images` → encerrar warm-up de forma controlada e prosseguir com screenshot sem derrubar `capture_website`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_export_fcpxml.py tests/test_extractors.py tests/test_sfx_pipeline_and_matcher.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: Persistência de `dHash` no SQLite e Deduplicação Visual Offline [P1]

### TL;DR

Persiste o `dHash` 64-bit como hexadecimal (`16` chars, imune a overflow de inteiro assinado no SQLite) na tabela `assets`, ativa deduplicação visual cross-ingestão independente de PyTorch/GPU em `IngestPipeline` e adiciona backfill de `dHash` para assets antigos na manutenção. Validado por `pytest tests/test_dhash_persistence.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/media/quality.py` | Usar `compute_dhash` e `hamming_distance` |
| EDITAR | `src/broll_factory/db.py` | Migração idempotente da coluna `dhash TEXT`, índice `idx_assets_media_type_dhash`, campo `dhash` em `AssetCreate`/`AssetRecord`, métodos `list_dhashes` e `update_dhash` |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Calcular `dhash` da thumbnail, bloquear near-duplicates por Hamming (`max_dhash_distance`) mesmo sem embedder e gravar `dhash` em todo vídeo criado |
| EDITAR | `src/broll_factory/pipeline/maintenance.py` | Adicionar `backfill_dhashes(repo)` e invocar preenchimento de `dhash` ausente durante manutenção |
| CRIAR | `tests/test_dhash_persistence.py` | Testes de migração `v0.3.0` → `v0.4.0`, `0xffffffffffffffff` sem overflow, dedupe offline sem embedder e `backfill_dhashes` |

**Contratos e Invariantes:**

* Representação canônica em `src/broll_factory/db.py`:
* `format_dhash(value: int) -> str`: valida `0 <= value < (1 << 64)` e retorna `f"{value:016x}"` (lança `ValueError` fora do intervalo).
* `parse_dhash(raw: str) -> int`: valida regex `^[0-9a-f]{16}$` (case-insensitive normalizado para lowercase) e retorna `int(raw, 16)` (lança `ValueError` se inválido).
* Migração idempotente em `init_schema()`:
* `ALTER TABLE assets ADD COLUMN dhash TEXT` (se ausente em `PRAGMA table_info(assets)`)
* `CREATE INDEX IF NOT EXISTS idx_assets_media_type_dhash ON assets(media_type, dhash)`


* `AssetCreate` e `AssetRecord`: novo campo opcional `dhash: str | None = None` (validado via `parse_dhash` quando não `None`).
* `AssetRepository.list_dhashes(media_type: MediaType = "video", statuses: Sequence[AssetStatus] = ("inbox", "approved")) -> list[tuple[int, int]]`: retorna pares `(asset_id, int_dhash)` de registros com `dhash IS NOT NULL`.
* `AssetRepository.update_dhash(asset_id: int, dhash_hex: str) -> AssetRecord`: valida `parse_dhash(dhash_hex)`, atualiza coluna e lança `AssetNotFoundError` se `asset_id` não existir.


* `src/broll_factory/pipeline/ingest.py`:
* Parâmetro opcional retrocompatível em `ingest_url` e `_register_video`: `max_dhash_distance: int | None = 6` (validado `>= 0` quando não `None`).
* Ao registrar um vídeo novo (após checagem de `sha256` e geração de `thumb_path`), calcular `candidate_dhash = compute_dhash(thumb_path)`:
1. Se `max_dhash_distance is not None`, consultar `repo.list_dhashes(media_type="video", statuses=("inbox", "approved"))` e verificar se existe `(existing_id, existing_hash)` com `hamming_distance(candidate_dhash, existing_hash) <= max_dhash_distance`. Se sim, descartar arquivos temporários e retornar o `AssetRecord` existente.
2. Caso contrário, prosseguir com verificação opcional de `max_duplicate_sim` (embedding) e salvar o novo asset com `dhash=format_dhash(candidate_dhash)`.




* `src/broll_factory/pipeline/maintenance.py`:
* `DhashBackfillReport(BaseModel)`: `updated: int`, `skipped: int`, `errors: list[tuple[int, str]]`.
* `backfill_dhashes(repo: AssetRepository) -> DhashBackfillReport`: percorre todos os vídeos em `inbox`/`approved` com `dhash is None`, calcula `compute_dhash(thumb_path)` e grava via `repo.update_dhash`; registra erro por `asset_id` se `thumb_path` estiver ausente ou corrompido sem abortar o lote.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/db.py`, `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/pipeline/maintenance.py` e `src/broll_factory/media/quality.py`.
2. Atualizar `src/broll_factory/db.py` adicionando `format_dhash`, `parse_dhash`, migração da coluna `dhash`, campo em `AssetCreate`/`AssetRecord`, `list_dhashes` e `update_dhash`.
3. Atualizar `src/broll_factory/pipeline/ingest.py` integrando cálculo, persistência e deduplicação por `dHash` (garantindo que testes existentes da Fase 2 v0.2 continuem passando, inclusive cenário com `max_duplicate_sim=None` onde `max_dhash_distance` pode precisar ser tratado coerentemente quando explicitamente desativado).
4. Implementar `DhashBackfillReport` e `backfill_dhashes` em `src/broll_factory/pipeline/maintenance.py`.
5. Criar `tests/test_dhash_persistence.py` testando: migração de banco `v0.3.0` sem coluna `dhash`, gravação e leitura de `0xffffffffffffffff`, rejeição de hex inválido, deduplicação de dois vídeos com `sha256` distintos mas mesma imagem visual usando `IngestPipeline(settings, repo, embedder=None)` e execução de `backfill_dhashes`.

**Edge Cases e Erros Previstos:**

* Hash 64-bit com bit 63 ligado (`0xffffffffffffffff`, maior que `2**63 - 1`) → armazenado em `TEXT` (`"ffffffffffffffff"`), evitando `OverflowError: Python int too large to convert to SQLite INTEGER`.
* `max_dhash_distance < 0` → lançar `ValueError` fail-closed.
* `AssetCreate(dhash="xyz")` → lançar `ValidationError`.
* Asset em status `"rejected"` no banco → ignorado na deduplicação `list_dhashes` padrão (`statuses=("inbox", "approved")`) para não bloquear re-ingestão após correção.
* `test_pipeline_blocks_embedding_near_duplicate` existente em `tests/test_quality_and_tweet_video.py`: se o teste desliga `max_duplicate_sim=None` esperando permitir novo asset, garantir que o comportamento existente de teste não regrida (ex.: naquele teste o asset seed criado manualmente tem `dhash=None`, logo `list_dhashes` não bloqueia e o teste continua verde; confirmar rodando a suíte!).

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_dhash_persistence.py tests/test_db.py tests/test_quality_and_tweet_video.py tests/test_search_and_ingest.py tests/test_maintenance_and_cli_v2.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 4: Refatoração DRY de Templates HTML (`_common.js`) e `tests/conftest.py` [P1]

### TL;DR

Extrai o runtime JS compartilhado pelos 4 templates de vídeo para `render/templates/_common.js` (eliminando ~270 linhas duplicadas mantendo segurança contra XSS e 100% offline) e centraliza `FakeEmbedder`/`FakePipeline` em `tests/conftest.py` removendo cópias espalhadas em 8 arquivos de teste. Validado pela suíte de render e testes consolidados.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/renderer.py` | Confirmar como templates são carregados no Playwright (`file://` URI vs `set_content`) |
| LER | `src/broll_factory/render/templates/tweet_card.html` | Mapear helpers duplicados antes da extração |
| LER | `src/broll_factory/render/templates/site_3d.html` | Mapear helpers matemáticos duplicados |
| CRIAR | `src/broll_factory/render/templates/_common.js` | Helpers compartilhados `window.__BrollCommon` (`clamp01`, `easeOutBack`, `easeInOut`, `el`, `waitForImages`, `appendHighlighted`, `applyCardMotion`, `resolveCameraPreset`) |
| EDITAR | `src/broll_factory/render/templates/tweet_card.html` | Consumir `_common.js` removendo duplicação |
| EDITAR | `src/broll_factory/render/templates/headline_card.html` | Consumir `_common.js` removendo duplicação |
| EDITAR | `src/broll_factory/render/templates/quote_card.html` | Consumir `_common.js` removendo duplicação |
| EDITAR | `src/broll_factory/render/templates/site_3d.html` | Consumir `clamp01`/`easeInOut`/`waitForImages` de `_common.js` |
| CRIAR | `tests/conftest.py` | Centralizar `FakeEmbedder` e `FakePipeline` compartilhados |
| EDITAR | `tests/test_api_mcp_v2.py` | Importar `FakeEmbedder`/`FakePipeline` de `conftest` removendo duplicação |
| EDITAR | `tests/test_api_mcp_v3.py` | Importar `FakeEmbedder`/`FakePipeline` de `conftest` removendo duplicação |
| EDITAR | `tests/test_cli.py` | Importar `FakeEmbedder` de `conftest` removendo duplicação |
| EDITAR | `tests/test_cli_v3.py` | Importar `FakeEmbedder` de `conftest` removendo duplicação |
| EDITAR | `tests/test_maintenance_and_cli_v2.py` | Importar `FakeEmbedder` de `conftest` removendo duplicação |
| EDITAR | `tests/test_matcher.py` | Importar `FakeEmbedder` de `conftest` removendo duplicação |
| EDITAR | `tests/test_quality_and_tweet_video.py` | Importar `FakeEmbedder` de `conftest` removendo duplicação |
| EDITAR | `tests/test_sfx_pipeline_and_matcher.py` | Importar `FakeEmbedder` de `conftest` removendo duplicação |

**Contratos e Invariantes:**

* `src/broll_factory/render/templates/_common.js`:
* Expõe `window.__BrollCommon` com:
* `clamp01(value)`, `easeOutBack(x)`, `easeInOut(x)`
* `el(tag, className, text)` (sempre usa `textContent`, nunca `innerHTML`)
* `waitForImages(root)`
* `appendHighlighted(container, text, phrase)` (retorna o `<mark>` criado ou `null`, usando exclusivamente `document.createTextNode` + `el("mark", ...)`)
* `resolveCameraPreset(value, allowed, fallback)`
* `applyCardMotion(cardEl, markEl, cameraPreset, frameIndex, totalFrames)`


* Verificação obrigatória no passo 1: confirmar em `renderer.py` que templates são carregados via `page.goto(template_path.resolve().as_uri())` para que `<script src="_common.js"></script>` resolva localmente no mesmo diretório; se `renderer.py` usar `set_content`, ajustar carregamento ou injetar `_common.js` de forma limpa sem quebrar testes de template customizado fora de `templates/`.


* `tests/conftest.py`:
* `FakeEmbedder`: unifica os keywords de cor (`red`, `green`, `blue`) e SFX (`pop`, `whoosh`, `click`, `impact`, `riser`, `glitch`, `typing`, `notification`) exatamente como em `test_api_mcp_v3.py`/`test_sfx_pipeline_and_matcher.py`, mantendo `model_id = "fake-model-v1"` e normalização L2 em `float32`.
* Verificar também `tests/test_api_and_mcp.py` e `tests/test_search_and_ingest.py` somente se necessário — respeitar rigorosamente a tabela de arquivos acima sem tocar arquivos não listados.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/renderer.py`, os 4 templates HTML e os arquivos de teste listados na tabela.
2. Criar `src/broll_factory/render/templates/_common.js` e refatorar `tweet_card.html`, `headline_card.html` e `quote_card.html` para consumir `window.__BrollCommon`.
3. Garantir em `pyproject.toml` (apenas inspeção; `setuptools` package-data já deve empacotar `*.html` — se houver `package-data` listando apenas `*.html`, registrar para incluir `*.js` na Fase 6 ou verificar se usa `include-package-data` / `render/templates/*`).
4. Criar `tests/conftest.py` com `FakeEmbedder` e `FakePipeline` e atualizar os 8 arquivos de teste listados para reutilizá-los (importando via `from conftest import FakeEmbedder` ou fixture injetada compatível com `mypy tests`).
5. Rodar `ruff check src tests`, `mypy src tests` e toda a suíte `pytest -q` para comprovar zero regressão.

**Edge Cases e Erros Previstos:**

* Template HTML customizado criado em `tmp_path` nos testes (ex.: `test_render_html_template_missing_contract`) não inclui `_common.js` → não deve quebrar nem depender de `_common.js` no `renderer.py`.
* `mypy` reclamando de `import conftest` → configurar `tests/conftest.py` com tipos estritos e testar `mypy src tests` antes de finalizar a fase.
* Input com `<script>` em `tweet_card`, `headline_card` e `quote_card` → `appendHighlighted` em `_common.js` usa exclusivamente `document.createTextNode`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% da suíte `pytest` aprovada.

## Fase 5: Fila Assíncrona de Ingestão com Progresso e Aprovação em Lote na API/UI [P1]

### TL;DR

Implementa `pipeline/jobs.py` (`JobManager` thread-safe com progresso em tempo real para lotes de URLs, slicing de entidades e pastas SFX), expõe endpoints `/api/jobs/*` e `/api/assets/batch-status` no FastAPI e adiciona barra de progresso + seleção/aprovação em lote na UI web `index.html`. Validado por `pytest tests/test_jobs_and_batch_api.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/pipeline/ingest.py` | Assinaturas de `ingest_url` e `ingest_entity_video` |
| LER | `src/broll_factory/pipeline/sfx.py` | Assinatura de `ingest_folder` |
| LER | `src/broll_factory/db.py` | Assinaturas de `set_status`, `delete_asset`, `get_asset` |
| CRIAR | `src/broll_factory/pipeline/jobs.py` | `JobRecord`, `JobManager` (`ThreadPoolExecutor(max_workers=2)` com rastreamento de progresso por item e shutdown limpo) |
| EDITAR | `src/broll_factory/pipeline/__init__.py` | Exportar `JobManager`, `JobRecord`, `JobStatus`, `DhashBackfillReport`, `backfill_dhashes` |
| EDITAR | `src/broll_factory/api/server.py` | Integrar `JobManager`, adicionar `/api/jobs/ingest`, `/api/jobs/slice-entity`, `/api/jobs`, `/api/jobs/{job_id}` e `/api/assets/batch-status` |
| EDITAR | `src/broll_factory/api/static/index.html` | Ligar ingestão em lote a `/api/jobs/ingest` com barra de progresso via polling e adicionar seleção múltipla + botões `Aprovar Selecionados` / `Rejeitar Selecionados` |
| CRIAR | `tests/test_jobs_and_batch_api.py` | Testes de ciclo de vida de jobs (sucesso e erro parcial), `404` em job inexistente, batch status com `delete_files=True` e checagem da UI |

**Contratos e Invariantes:**

* `src/broll_factory/pipeline/jobs.py`:
* `JobStatus = Literal["queued", "running", "completed", "failed"]`
* `JobKind = Literal["ingest_urls", "slice_entity", "ingest_sfx_folder"]`
* `JobRecord(BaseModel)`: `job_id: str`, `kind: JobKind`, `status: JobStatus`, `total: int`, `completed: int`, `progress_pct: float`, `created_ids: list[int] = Field(default_factory=list)`, `errors: list[tuple[str, str, str]] = Field(default_factory=list)`, `created_at: datetime`, `finished_at: datetime | None = None`.
* `JobManager(pipeline: IngestPipeline, sfx_pipeline: SfxIngestPipeline | None = None, max_workers: int = 2)`:
* Valida `1 <= max_workers <= 4` (`ValueError` fora da faixa).
* `submit_ingest_urls(urls: Sequence[str], extra_tags: Sequence[str] = (), alpha: bool = False, include_ken_burns: bool = False) -> JobRecord`: exige `len(urls) >= 1` (`ValueError` se vazio); valida `extra_tags` via `normalize_tag` ANTES de enfileirar; executa cada URL incrementando `completed` e recalculando `progress_pct = round((completed / total) * 100.0, 1)`, registrando falhas individuais em `errors` sem abortar o lote; marca `status="completed"` ao finalizar todos os itens (ou `"failed"` se nenhum item foi processado por erro fatal de inicialização).
* `submit_slice_entity(url_or_path: str, entity_slug: str, max_clips: int = 30, auto_approve: bool = False) -> JobRecord`: valida `normalize_tag(f"ent:{entity_slug}")` antes de enfileirar.
* `get_job(job_id: str) -> JobRecord | None` e `list_jobs(limit: int = 20) -> list[JobRecord]` (mais recentes primeiro, retornando cópias imutáveis sob `self._lock`).
* `shutdown(wait: bool = False) -> None`.




* Novos endpoints em `src/broll_factory/api/server.py`:
* `POST /api/jobs/ingest` (body: `urls: list[str]`, `extra_tags: list[str] = []`, `alpha: bool = False`, `include_ken_burns: bool = False`) → `202 Accepted` com `JobRecord` (`400` se `urls` vazia ou tag inválida).
* `POST /api/jobs/slice-entity` (body: `url_or_path: str`, `entity_slug: str`, `max_clips: int = 30`, `auto_approve: bool = False`) → `202 Accepted` com `JobRecord` (`400` se slug inválido).
* `GET /api/jobs?limit=20` → `list[JobRecord]`.
* `GET /api/jobs/{job_id}` → `JobRecord` (`404` se inexistente).
* `POST /api/assets/batch-status` (body: `asset_ids: list[int]`, `status: Literal["approved", "rejected"]`, `delete_files: bool = False`) → `{"updated": list[int], "missing": list[int]}` (`400` se `asset_ids` vazia). Quando `status == "rejected"` e `delete_files == True`, remove arquivos de mídia/thumb e deleta registro do banco.
* Manter `POST /api/ingest` síncrono intacto para retrocompatibilidade.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/pipeline/sfx.py`, `src/broll_factory/db.py`, `src/broll_factory/pipeline/__init__.py`, `src/broll_factory/api/server.py` e `src/broll_factory/api/static/index.html`.
2. Criar `src/broll_factory/pipeline/jobs.py` e exportar os novos símbolos em `src/broll_factory/pipeline/__init__.py`.
3. Atualizar `src/broll_factory/api/server.py` conectando `JobManager` (com shutdown no lifespan ou cleanup limpo), os endpoints `/api/jobs/*` e `/api/assets/batch-status`.
4. Atualizar `src/broll_factory/api/static/index.html` com barra de progresso de ingestão via polling de `/api/jobs/{id}` (auto-atualizando Inbox ao completar) e seleção múltipla com botões `Aprovar Selecionados` / `Rejeitar Selecionados` chamando `/api/assets/batch-status`.
5. Criar `tests/test_jobs_and_batch_api.py` cobrindo: `POST /api/jobs/ingest` retornando `202` e evoluindo para `completed` com erro parcial capturado, `400` em lista vazia/tag inválida, `404` em `GET /api/jobs/nao-existe`, `POST /api/jobs/slice-entity` rejeitando slug inválido com `400`, `POST /api/assets/batch-status` (aprovação em lote + rejeição com `delete_files=True` + IDs inexistentes reportados em `missing`) e verificação de presença dos elementos de progresso/lote em `GET /`.

**Edge Cases e Erros Previstos:**

* `POST /api/jobs/ingest` com `urls=[]` ou `extra_tags=["invalida"]` → retornar HTTP `400` sem criar job.
* `POST /api/assets/batch-status` com `asset_ids=[]` → retornar HTTP `400`.
* `POST /api/assets/batch-status` com mix de IDs válidos e inexistentes → atualizar os válidos e listar os ausentes em `missing` (sem abortar o lote).
* Thread de worker falhando ao processar 1 URL → registrar `(url, type(exc).__name__, str(exc))` em `errors`, avançar `completed` e finalizar job sem travar em `"running"`.
* Concorrência SQLite entre workers do `ThreadPoolExecutor` e API → cada chamada no `AssetRepository` abre conexão própria com `WAL` e `busy_timeout=5000`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_jobs_and_batch_api.py tests/test_api_and_mcp.py tests/test_api_mcp_v2.py tests/test_api_mcp_v3.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 6: Launcher Único `broll-factory.bat` com Menu Interno, Atualização de Docs/Repomix, Bump `v0.4.0` e Release [P2]

### TL;DR

Substitui os 4 scripts `.bat` por um único `broll-factory.bat` com menu interativo interno (e passagem silenciosa `broll-factory.bat mcp` para clientes MCP), corrige todos os bugs de instalação/atualização Windows, atualiza `mcp-config`, `README.md`, `repomix.config.json` (sem truncar `src/`), promove versão para `0.4.0`, executa `repomix` e conclui release `v0.4.0`. Validado por `pytest tests/test_bat_scripts.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `pyproject.toml` | Conferir `package-data` (garantir inclusão de `render/templates/*.js` e `*.html`) e versão atual |
| LER | `src/broll_factory/cli.py` | Inspecionar `mcp-config` e comando `reindex` (adicionar backfill de `dhash`) |
| LER | `repomix.config.json` | Inspecionar `include`/`ignore` atuais |
| REMOVER | `instalar.bat` | Consolidado no launcher único `broll-factory.bat` |
| REMOVER | `abrir.bat` | Consolidado no launcher único `broll-factory.bat` |
| REMOVER | `atualizar.bat` | Consolidado no launcher único `broll-factory.bat` |
| REMOVER | `abrir-mcp.bat` | Consolidado no launcher único `broll-factory.bat` (modo `mcp` silencioso) |
| CRIAR | `broll-factory.bat` | Único script Windows (ASCII/CRLF) com menu interno `[1..6,0]` + modos diretos (`mcp`, `install`, `install-lite`, `open`, `update`, `doctor`, `mcp-config`) |
| EDITAR | `src/broll_factory/cli.py` | Atualizar `mcp-config` para apontar `command` → `broll-factory.bat` com `args: ["mcp"]` e rodar `backfill_dhashes` em `reindex` |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.4.0"` e garantir empacotamento de `render/templates/*.js` na wheel |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.4.0"` |
| EDITAR | `README.md` | Atualizar documentação completa para `v0.4.0` (`broll-factory.bat`, SFX, FCPXML 1.9, `dHash`, fila assíncrona, MCP) |
| EDITAR | `repomix.config.json` | Remover `PLANO.md`, `PLANO_V2.md`, `PLANO_V3.md` do `include` e garantir inclusão explícita de `broll-factory.bat` e `src/**/*` |
| EDITAR | `tests/test_bat_scripts.py` | Validar exclusivamente o arquivo único `broll-factory.bat`, ausência dos 4 `.bat` antigos e todas as correções de bugs |
| EDITAR | `tests/test_cli_v3.py` | Atualizar asserção de `mcp-config` para `broll-factory.bat` + `args == ["mcp"]` |

**Contratos e Invariantes:**

* `broll-factory.bat` (ÚNICO `.bat` na raiz do repositório; ASCII estrito; CRLF):
* Cabeçalho obrigatório nas 3 primeiras linhas:
```bat
@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

```


* Despacho imediato antes de qualquer saída em `stdout`:
* `if /I "%~1"=="mcp" goto :mode_mcp`
* `if /I "%~1"=="install" goto :mode_install_full`
* `if /I "%~1"=="install-lite" goto :mode_install_lite`
* `if /I "%~1"=="open" goto :mode_open`
* `if /I "%~1"=="update" goto :mode_update`
* `if /I "%~1"=="doctor" goto :mode_doctor`
* `if /I "%~1"=="mcp-config" goto :mode_mcp_config`
* Se `%~1` não vazio e desconhecido → imprimir uso em `stderr` (`1>&2`) e `exit /b 2`.
* Se sem argumentos → exibir `:menu` interativo com escolhas:
* `[1] Instalar Completo (com IA SigLIP / GPU NVIDIA CUDA)`
* `[2] Instalar Leve (sem PyTorch / IA)`
* `[3] Abrir Interface Web (UI)`
* `[4] Atualizar (yt-dlp + dependencias + pacote)`
* `[5] Diagnostico do Ambiente (doctor)`
* `[6] Gerar Configuracao MCP (JSON)`
* `[0] Sair`




* Regras críticas de cada modo:
* `:mode_mcp`: **ZERO** `echo` para `stdout`, **ZERO** `pause`. Se `.venv\Scripts\broll-factory.exe` ausente, escreve erro apenas em `stderr` (`1>&2`) e `exit /b 1`. Executa `shift` e `".venv\Scripts\broll-factory.exe" mcp` propagando `exit /b %errorlevel%`.
* `:mode_install_full` (`NO_AI=`): detecta Python 3.11+ (`py -3.11`, `py -3`, `python`), cria `.venv`, atualiza `pip`, lê `TORCH_CUDA_INDEX_URL` do `.env` (via Python ou parsing limpo sem comentários `#`), checa `nvidia-smi` **SOMENTE** no modo full para instalar PyTorch CUDA (`[https://download.pytorch.org/whl/cu124](https://download.pytorch.org/whl/cu124)`) antes de instalar o projeto.
* `:mode_install_lite` (`NO_AI=1`): pula completamente `nvidia-smi` e `torch`, instala `pip install -e .`, `playwright install chromium`, `init`, `seed-sfx --no-embed` e `doctor`.

* `:mode_open`: lê `API_HOST` e `API_PORT` do `.env` via one-liner Python (strip de espaços, aspas e comentários `#`), checa `%URL%/api/health`, se já ativo abre `%URL%`; caso contrário inicia waiter em segundo plano consultando **`%URL%/api/health`** (e abrindo `%URL%` quando `200`) e sobe `serve --host %API_HOST% --port %API_PORT%`.
* `:mode_update`: atualiza `yt-dlp`, detecta se `torch` já está instalado em `.venv` para rodar `pip install -e ".[ai]"` ou `pip install -e .` (**SEM `--no-deps**`), e executa `doctor`.




* `src/broll_factory/cli.py`:
* `mcp-config` (sem `--use-python`): retorna `{"mcpServers": {"broll-factory": {"command": str(root / "broll-factory.bat"), "args": ["mcp"], "cwd": str(root)}}}`.
* `reindex`: executa `backfill_dhashes(repo)` antes de `reindex_embeddings(repo, engine, force=...)`, reportando também `dhashes_updated`.



**Passos (ordem estrita):**

1. Ler `pyproject.toml`, `src/broll_factory/__init__.py`, `src/broll_factory/cli.py`, `repomix.config.json`, `README.md`, `tests/test_bat_scripts.py`, `tests/test_cli_v3.py` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Remover `instalar.bat`, `abrir.bat`, `atualizar.bat` e `abrir-mcp.bat`.
3. Criar `broll-factory.bat` (ASCII puro, CRLF) implementando o menu interativo e todos os modos diretos listados nos contratos.
4. Atualizar `src/broll_factory/cli.py`, `pyproject.toml` (`version = "0.4.0"` + verificar inclusão de `render/templates/*.js` no build), `src/broll_factory/__init__.py` (`__version__ = "0.4.0"`), `README.md` e `repomix.config.json`.
5. Atualizar `tests/test_bat_scripts.py` (verificando: existência única de `broll-factory.bat` como `.bat` na raiz, inexistência dos 4 `.bat` antigos, ASCII/CRLF, modo `mcp` sem `stdout`/`pause`, modo `install-lite` pulando `nvidia-smi`/`torch`, modo `update` sem `--no-deps`, waiter consultando `/api/health`) e `tests/test_cli_v3.py`.
6. Executar auditoria final de limpeza/DRY e rodar a suíte completa: `ruff check . && mypy src tests && pytest -q`.
7. Executar `repomix` (ou `npx -y repomix` se ausente no `PATH`) confirmando que o empacotamento foi atualizado sem `PLANO*.md`, sem mídia binária e contendo todos os módulos `src/` e `broll-factory.bat`.
8. Executar o fluxo de release `v0.4.0`:
* Limpar artefatos antigos de `dist/` e executar `python -m build`, validando que `dist/broll_factory-0.4.0-py3-none-any.whl` contém `broll_factory/render/templates/_common.js` e que `dist/broll_factory-0.4.0.tar.gz` foi gerado.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.4.0` (`git tag -a v0.4.0 -m "Release v0.4.0"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que o build local e a tag `v0.4.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* `broll-factory.bat install-lite` em máquina com RTX 3060 → nunca executar `nvidia-smi` nem baixar `torch` CUDA.
* `broll-factory.bat mcp` chamado por cliente MCP stdio → zero caracteres em `stdout` antes do JSON-RPC e zero `pause` em qualquer caminho (sucesso ou erro).
* `.env` contendo `API_PORT=8765 # comentario` ou espaços em volta de `=` → parsing em Python no `:mode_open` deve extrair `8765` limpo sem quebrar a URL.
* `dist/broll_factory-0.4.0-py3-none-any.whl` sem `_common.js` empacotado → quebraria renderização fora do modo editable; verificar conteúdo do `.whl` via `python -c "import zipfile; ..."`.
* `repomix` ou `npx` ausente no `PATH` → parar no Circuit Breaker reportando a ausência do binário.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && npx -y repomix && python -m build && python -c "import glob, zipfile; w = glob.glob('dist/broll_factory-0.4.0-*.whl')[0]; names = zipfile.ZipFile(w).namelist(); assert any(n.endswith('render/templates/_common.js') for n in names), names"`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada, apenas `broll-factory.bat` existindo como `.bat` na raiz, `repomix` atualizado sem `PLANO*.md`/`data/`/`.venv/`, wheel `0.4.0` contendo `_common.js` e tag `v0.4.0` verificada via `git tag -l v0.4.0` (quando em repositório Git). 
