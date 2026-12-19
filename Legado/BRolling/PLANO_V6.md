## TL;DR

* **Objetivo:** Elevar o `broll-factory` (`v0.5.0` → `v0.6.0`) incorporando as correções de produção validadas no `vf-studio` exclusivamente em mídia, banco, extratores, busca/API e MCP (`blur_bg` sem barras pretas, `exif_transpose`, 5 motions Ken Burns, envelope adaptativo + `peak_offset_sec` + ganho linear sem bombeamento em SFX curtos, escritas atômicas + `utf-8-sig`, retry/circuit-breaker HTTP com limite de 40 MB, metadados de licença/crédito, busca com `exclude_ids`/`orientation`/duração + `POST /api/search/batch` e `@tool_guard` estruturado no MCP), preservando `matcher.py` e `export.py` intocados.
* **Plano:** 5 fases em ordem sequencial (`Fase 1` → `Fase 5`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix` atualizado + release `v0.6.0` concluída com PASS

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; tocar `src/broll_factory/pipeline/matcher.py` ou `src/broll_factory/pipeline/export.py`; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; criar abstrações fora do especificado; implementar provedores de stock online externos.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` / `encoding="utf-8-sig"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Utilitários Atômicos/HTTP (`io_utils.py`, `http_utils.py`) e Migração de Schema v0.6 (`db.py`) [P0]

### TL;DR

Cria utilitários compartilhados de escrita atômica (`utf-8-sig`) e cliente HTTP resiliente (retry `429/5xx`, circuit-breaker 429, `User-Agent` e limite de stream de 40 MB), e migra o SQLite para suportar `peak_offset_sec`, créditos/licença (`creator`, `license`, `license_version`, `attribution_required`) e filtros de `orientation`, faixa de duração e `exclude_ids`. Validado por `pytest tests/test_io_http_and_db_v6.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/__init__.py` | Usar `__version__` no `USER_AGENT` HTTP |
| CRIAR | `src/broll_factory/io_utils.py` | `write_bytes_atomic`, `write_text_atomic`, `read_text_utf8` (`utf-8-sig`) e `move_atomic` |
| CRIAR | `src/broll_factory/http_utils.py` | `USER_AGENT`, `RateLimitBreaker`, `build_http_client`, `request_with_retry`, `download_with_limit` e `clean_source_url` |
| EDITAR | `src/broll_factory/db.py` | Migração idempotente (`peak_offset_sec`, `creator`, `license`, `license_version`, `attribution_required`), atualização de `AssetCreate`/`AssetRecord`/`update_metadata` e filtros `orientation`/`min_duration_sec`/`max_duration_sec`/`exclude_ids` em `list_assets`/`count_assets` |
| CRIAR | `tests/test_io_http_and_db_v6.py` | Testes de escrita atômica, leitura BOM, retry 429/5xx, breaker 3x 429, limite de bytes em stream, migração `v0.5.0` → `v0.6.0` e novos filtros SQL |
| NÃO TOCAR | `src/broll_factory/pipeline/matcher.py` | Escopo congelado nesta versão |
| NÃO TOCAR | `src/broll_factory/pipeline/export.py` | Escopo congelado nesta versão |

**Contratos e Invariantes:**

* `src/broll_factory/io_utils.py`:
* `read_text_utf8(path: Path) -> str`: lê com `encoding="utf-8-sig"`.
* `write_bytes_atomic(path: Path, data: bytes) -> Path`: cria `path.parent`, escreve em `.{path.name}.{uuid4().hex}.tmp` no mesmo diretório e troca via `os.replace(tmp, path)` removendo temporário em `finally`.
* `write_text_atomic(path: Path, text: str) -> Path`: codifica `text.encode("utf-8")` e delega para `write_bytes_atomic`.
* `move_atomic(src: Path, dest: Path) -> Path`: tenta `os.replace(src, dest)`; em `OSError` (ex.: `EXDEV` entre volumes no Windows), copia para `.{dest.name}.{uuid4().hex}.tmp`, troca via `os.replace` e remove `src`, limpando temporário em `finally`.


* `src/broll_factory/http_utils.py`:
* `USER_AGENT = f"BrollFactory/{__version__} (+local) httpx"`
* `HTTP_TIMEOUT_SEC = 20.0`, `MAX_DOWNLOAD_BYTES = 40 * 1024 * 1024`, `RETRY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})`, `RETRY_DELAYS: tuple[float, ...] = (0.4, 1.2)`.
* `DownloadTooLargeError(ValueError)`: lançada quando `Content-Length` ou stream excede `max_bytes`.
* `RateLimitBreaker(threshold: int = 3)`: thread-safe (`threading.Lock`), métodos `is_open(provider: str) -> bool` e `record_rate_limit(provider: str) -> bool` (retorna `True` apenas na transição para aberto).
* `build_http_client(timeout: float = HTTP_TIMEOUT_SEC, transport: httpx.BaseTransport | None = None) -> httpx.Client`: define `headers={"User-Agent": USER_AGENT}`, `follow_redirects=True`.
* `request_with_retry(client: httpx.Client, url: str, *, params: Mapping[str, Any] | None = None, headers: Mapping[str, str] | None = None, retry_delays: Sequence[float] | None = None, timeout: float | None = None) -> httpx.Response`: refaz requisição em `httpx.TimeoutException` ou status em `RETRY_STATUS_CODES`.
* `download_with_limit(client: httpx.Client, url: str, dest: Path, *, max_bytes: int = MAX_DOWNLOAD_BYTES, timeout: float = 60.0) -> int`: faz `HEAD` best-effort checando `Content-Length > max_bytes`, depois `client.stream("GET", ...)` escrevendo em arquivo temporário e abortando com `DownloadTooLargeError` ao ultrapassar `max_bytes`; ao finalizar com sucesso troca via `os.replace` para `dest` (sempre remove temporário em `finally`).
* `clean_source_url(value: object) -> str`: retorna `""` se vazio, contiver espaços, `"..."` ou não começar com `http://` ou `https://`.


* `src/broll_factory/db.py`:
* `OrientationFilter = Literal["landscape", "portrait", "any"]`.
* Migração idempotente em `init_schema()` adicionando colunas ausentes em `assets`:
* `peak_offset_sec REAL`
* `creator TEXT NOT NULL DEFAULT ''`
* `license TEXT NOT NULL DEFAULT 'local_curated'`
* `license_version TEXT NOT NULL DEFAULT ''`
* `attribution_required INTEGER NOT NULL DEFAULT 0`


* Novos campos opcionais retrocompatíveis em `AssetCreate` e `AssetRecord`:
* `peak_offset_sec: float | None = None` (validado `>= 0.0` quando não `None`)
* `creator: str = ""`
* `license: str = "local_curated"`
* `license_version: str = ""`
* `attribution_required: bool = False`


* Atualizar `list_assets(...)` e `count_assets(...)` com parâmetros opcionais retrocompatíveis:
* `orientation: OrientationFilter = "any"` (`"landscape"` → `width >= height AND width > 0`; `"portrait"` → `height > width AND height > 0`; aplicado apenas quando `orientation != "any"`)
* `min_duration_sec: float | None = None`, `max_duration_sec: float | None = None` (validar `min <= max` quando ambos presentes, caso contrário `ValueError`)
* `exclude_ids: Sequence[int] | None = None`


* Atualizar `update_metadata(...)` aceitando também `peak_offset_sec: float | None = None`, `creator: str | None = None`, `license: str | None = None`, `license_version: str | None = None`, `attribution_required: bool | None = None`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/__init__.py` e `src/broll_factory/db.py`.
2. Criar `src/broll_factory/io_utils.py` e `src/broll_factory/http_utils.py`.
3. Atualizar `src/broll_factory/db.py` com migração idempotente das 5 colunas, leitura/escrita em todos os SELECT/INSERT/UPDATE, `update_metadata` estendido e filtros `orientation`/`min_duration_sec`/`max_duration_sec`/`exclude_ids` em `list_assets` e `count_assets`.
4. Criar `tests/test_io_http_and_db_v6.py` cobrindo: `write_bytes_atomic`/`read_text_utf8` (BOM), `move_atomic`, `request_with_retry` (429 + 503 → 200 usando `retry_delays=(0.0, 0.0)`), `RateLimitBreaker` abrindo no 3º `429`, `download_with_limit` abortando por `Content-Length` e por stream real > `max_bytes` sem deixar arquivo parcial, migração de banco `v0.5.0` legado, `update_metadata` de licença/crédito e filtros `orientation`/`min_duration_sec`/`max_duration_sec`/`exclude_ids`.

**Edge Cases e Erros Previstos:**

* `download_with_limit` com servidor omitindo `Content-Length` mas enviando mais que `max_bytes` → interromper stream, apagar `.tmp`, não criar `dest` e lançar `DownloadTooLargeError`.
* `list_assets` com `min_duration_sec=10.0, max_duration_sec=5.0` → lançar `ValueError`.
* `AssetCreate(peak_offset_sec=-0.1)` → lançar `ValidationError`.
* `exclude_ids=[]` → não gerar SQL inválido `NOT IN ()`.
* `clean_source_url("[https://example.com/a...b](https://example.com/a...b)")` ou `"file:///c:/x"` → retornar `""`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_io_http_and_db_v6.py tests/test_db.py tests/test_music_audio_and_db.py tests/test_dhash_persistence.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: Qualidade de Mídia (`blur_bg`, EXIF, 5 Motions Ken Burns, Envelope SFX e Ganho Linear em Curtos) [P0]

### TL;DR

Elimina barras pretas em vídeos verticais adicionando `fit_mode` (`auto`/`cover`/`blur_bg`/`pad`) em `normalize_video`, aplica `ImageOps.exif_transpose` em todo carregamento de imagem, expande `image_to_ken_burns` para 5 movimentos determinísticos e moderniza `audio.py` com análise RMS de envelope (`analyze_sfx_envelope`), ganho linear sem bombeamento para SFX curtos (`< 2.5s`), recorte centrado no pico para SFX longos, persistência de `peak_offset_sec` e filtros de conteúdo de áudio. Validado por `pytest tests/test_media_quality_v6.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/io_utils.py` | Usar escrita atômica / temp + `os.replace` |
| EDITAR | `src/broll_factory/media/ffmpeg.py` | Adicionar `FitMode`, `KenBurnsMotion`, `fit_mode` (`blur_bg`/`cover`/`pad`) em `normalize_video`, 5 motions + `exif_transpose` em `image_to_ken_burns` e saída atômica `.tmp` + `replace` |
| EDITAR | `src/broll_factory/media/audio.py` | Adicionar `peak_offset_sec` em `AudioInfo`, `analyze_sfx_envelope`, `is_speech_blocked`, `is_rejected_sfx`, `is_vocal_title`, trim adaptativo + ganho linear sem bombeamento em SFX curtos (`< 2.5s`) e saída atômica |
| EDITAR | `src/broll_factory/media/quality.py` | Aplicar `ImageOps.exif_transpose` ao abrir imagens em `_load_gray`, `compute_dhash` e `evaluate_frame_quality` |
| CRIAR | `tests/test_media_quality_v6.py` | Testes de `blur_bg` em vídeo vertical (bordas não pretas), EXIF rotacionado 90°, 5 motions Ken Burns, `analyze_sfx_envelope`, SFX curto com ganho linear + `peak_offset_sec`, SFX longo recortado no pico e filtros vocais/fala |
| NÃO TOCAR | `src/broll_factory/pipeline/matcher.py` | Escopo congelado nesta versão |
| NÃO TOCAR | `src/broll_factory/pipeline/export.py` | Escopo congelado nesta versão |

**Contratos e Invariantes:**

* `src/broll_factory/media/ffmpeg.py`:
* `FitMode = Literal["auto", "cover", "blur_bg", "pad"]`
* `KenBurnsMotion = Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "diagonal_kb"]`
* `normalize_video(..., fit_mode: FitMode = "auto") -> MediaInfo`:
* Quando `fit_mode == "auto"`: sonda dimensões de origem via `probe_media(source)`; se `abs((src_w / src_h) - (width / height)) / (width / height) > 0.15`, resolve para `"blur_bg"`; caso contrário resolve para `"cover"`.
* `"cover"`: `fps={fps},scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}`.
* `"blur_bg"`: `-filter_complex "[0:v]fps={fps},split=2[a][b];[a]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},gblur=sigma=20,eq=brightness=-0.3[bg];[b]scale={width}:{height}:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p[v]" -map "[v]"`.
* `"pad"`: mantém comportamento legado `decrease` + `pad=black`.
* Escreve em arquivo temporário no mesmo diretório (`{stem}.tmp.{hex}{suffix}`) e move via `os.replace` somente após sucesso do FFmpeg (remove `.tmp` em falha).


* `image_to_ken_burns(..., motion: KenBurnsMotion = "zoom_in") -> MediaInfo`:
* Abre imagem com `ImageOps.exif_transpose(image)` para medir `(width, height)` reais pós-EXIF; se houver orientação EXIF diferente de `1` (ou formato não-PNG com EXIF), salva PNG temporário já transposto para alimentar o FFmpeg e remove em `finally`.
* Implementa expressões `zoompan` determinísticas para os 5 valores de `KenBurnsMotion` (`zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `diagonal_kb`); lança `ValueError` em `motion` desconhecido.
* Saída atômica via temporário + `os.replace`.


* `encode_png_stream` e `extract_middle_frame`: também escrevem em temporário com mesmo sufixo no diretório destino e promovem via `os.replace` após validação.


* `src/broll_factory/media/audio.py`:
* `AudioInfo`: adicionar campo retrocompatível `peak_offset_sec: float = 0.0`.
* `analyze_sfx_envelope(wav_path: Path) -> tuple[float, float]`:
* Lê WAV PCM16 via `wave` (ou fallback decode mono `f32le` via FFmpeg se não for WAV PCM16), calcula RMS em janelas de `10 ms`, piso = `percentile(db, 10) + 8.0 dB`; se pico `<= -70.0 dBFS`, retorna `(0.0, 0.0)`.
* `leading = active[0] * bin_sec`; `trim_start = max(0.0, leading - 0.015)`; `peak_offset = max(0.0, peak_bin * bin_sec - trim_start)`.
* Retorna `(round(leading, 6), round(peak_offset, 6))`.


* `normalize_sfx(..., burst_trim_sec: float | None = None) -> AudioInfo`:
* Passo 1: decodifica para WAV temporário estéreo 48kHz PCM16 (`-ac 2 -ar {sample_rate} -c:a pcm_s16le -t {max_duration_sec}`).
* Passo 2: calcula `(leading, peak_offset) = analyze_sfx_envelope(raw_wav)`.
* Se `trim_silence` e `leading > 0.02`: define `start_sec = max(0.0, leading - 0.015)`.
* Se `burst_trim_sec is not None` e duração útil exceder `burst_trim_sec`: recorta janela centrada no pico `[max(0.0, peak_abs - 0.35), +burst_trim_sec]` com fade-in `0.02s` e fade-out `0.06s`.


* Passo 3 (evitar bombeamento em transientes curtos):
* Para trechos curtos (`duration < 2.5s`): mede `input_i` e `input_tp` via `loudnorm=print_format=json` em `-f null -`, calcula ganho **linear** seguro `gain_db = max(-18.0, min(18.0, target_lufs - input_i, true_peak_db - input_tp))` (ou `0.0` se silêncio / não finito) e aplica filtro `volume={gain_db:.2f}dB,alimiter=limit={true_peak_linear:.4f}:attack=1:release=20` (zero bombeamento de `loudnorm`!).
* Para trechos longos (`duration >= 2.5s`): aplica `loudnorm=I={target_lufs:g}:TP={true_peak_db:g}:LRA=11:print_format=json`.


* Passo 4: mede `(_, final_peak_offset) = analyze_sfx_envelope(final_tmp)`, promove via `os.replace` para `output_path` e retorna `AudioInfo` com `duration_sec`, `sample_rate`, `channels`, `lufs`, `peak_db` e `peak_offset_sec=final_peak_offset`.


* `normalize_music`: também promove saída `.flac` atomicamente via temporário + `os.replace`.
* Filtros de higiene de conteúdo (puros, sem I/O):
* `is_speech_blocked(*fields: str) -> bool` (detecta `lingua libre`, `pronunciation`, `spoken`, `speech`, `voice`, `vocal`, `saying`, etc.)
* `is_rejected_sfx(*fields: str) -> bool` (detecta `pack`, `collection`, `compilation`, `loop`, `ambience`, `music`, `song`, `melody`, `horror`, `scream`, `siren`, etc.)
* `is_vocal_title(title: str) -> bool` (normaliza NFKD/casefold e detecta `vocal`, `vocals`, `lyrics`, `singing`, `singer`, `choir`, `rap`, `acapella`, `feat.`, `ft.`).




* `src/broll_factory/media/quality.py`:
* Aplicar `ImageOps.exif_transpose` em toda abertura Pillow antes de converter para grayscale/redimensionar.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/io_utils.py`, `src/broll_factory/media/ffmpeg.py`, `src/broll_factory/media/audio.py` e `src/broll_factory/media/quality.py`.
2. Atualizar `src/broll_factory/media/ffmpeg.py` com `FitMode` (`auto`/`cover`/`blur_bg`/`pad`), `KenBurnsMotion` (5 movimentos), `ImageOps.exif_transpose` e escrita atômica. Exportar `FitMode` e `KenBurnsMotion` em `__all__`.
3. Atualizar `src/broll_factory/media/audio.py` com `peak_offset_sec`, `analyze_sfx_envelope`, normalização linear segura para curtos `< 2.5s`, recorte por pico opcional, escrita atômica e os 3 filtros (`is_speech_blocked`, `is_rejected_sfx`, `is_vocal_title`).
4. Atualizar `src/broll_factory/media/quality.py` com `ImageOps.exif_transpose`.
5. Criar `tests/test_media_quality_v6.py` cobrindo: vídeo vertical `360x640` normalizado com `fit_mode="auto"` (verifica que pixel lateral `(10, 540)` NÃO é preto puro `(0,0,0)` por causa do `blur_bg`) vs `fit_mode="pad"` (lateral é preta); imagem com tag EXIF `Orientation=6` (rotacionada 90°) lida com dimensões transpostas corretas em `quality.py` e `image_to_ken_burns`; os 5 `KenBurnsMotion` gerando MP4 válidos; `analyze_sfx_envelope` detectando `leading_silence` de `0.3s` e `peak_offset` em WAV sintético; `normalize_sfx` em clipe curto `0.35s` (retornando `peak_offset_sec >= 0`, `lufs` e `peak_db <= 0`) e em clipe de `8.0s` com `burst_trim_sec=2.5` (encurtando para `<= 2.6s` ao redor do pico); e testes unitários de `is_speech_blocked`, `is_rejected_sfx` e `is_vocal_title`.

**Edge Cases e Erros Previstos:**

* Imagem JPEG/PNG com EXIF `Orientation=6` de `600x1000` (após transposição fica `1000x600`, passando `min_width=800`) → `image_to_ken_burns` deve avaliar largura pós-EXIF.
* `normalize_sfx` recebendo silêncio absoluto (`anullsrc`) → retornar `peak_offset_sec=0.0`, `lufs=None`, `peak_db=None` sem crash nem divisão por zero (mantendo compatibilidade com `test_normalize_sfx_silence_fallback`).
* `test_sfx_audio_and_db.py`: verificar compatibilidade com teste que conta chamadas de `run_ffmpeg` em `normalize_sfx` — se o teste da v0.4 assertar `count == 1`, ler `tests/test_sfx_audio_and_db.py` antes de finalizar e atualizar apenas se houver teste explícito desse contador (sem enfraquecer validação de `lufs`/`peak_db`).
* `normalize_video` com `fit_mode` inválido → lançar `ValueError`.
* Falha no FFmpeg em qualquer função → remover arquivo `.tmp` sem sobrescrever eventual arquivo destino anterior.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_media_quality_v6.py tests/test_ffmpeg.py tests/test_sfx_audio_and_db.py tests/test_quality_and_tweet_video.py tests/test_music_audio_and_db.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: Hardening de Extratores e Pipelines de Ingestão (Retry/Cap 40MB, EXIF, `fit_mode`, `peak_offset_sec` e Créditos) [P1]

### TL;DR

Conecta `http_utils.py`, `io_utils.py`, `blur_bg`, rotação de Ken Burns, `peak_offset_sec` e metadados de licença/crédito em todos os extratores e pipelines (`tweet.py`, `web.py`, `ingest.py`, `sfx.py`, `music.py`), adicionando filtros opcionais anti-fala/anti-vocal na ingestão de áudio. Validado por `pytest tests/test_ingest_hardening_v6.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/http_utils.py` | Reutilizar `build_http_client`, `request_with_retry`, `download_with_limit`, `clean_source_url` |
| LER | `src/broll_factory/io_utils.py` | Reutilizar `read_text_utf8` e `move_atomic` |
| EDITAR | `src/broll_factory/extractors/tweet.py` | Usar `build_http_client` + `request_with_retry`, cap de bytes em `download_image_as_data_uri` e `read_text_utf8` em `ManualTweetProvider` |
| EDITAR | `src/broll_factory/extractors/web.py` | Usar `build_http_client` + `request_with_retry` com limite de bytes por imagem e `ImageOps.exif_transpose` em `_save_image_bytes` |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Suportar `fit_mode: FitMode = "auto"`, rotacionar `KenBurnsMotion` entre imagens extraídas, usar `move_atomic` e preencher `creator`/`license`/`source_url` |
| EDITAR | `src/broll_factory/pipeline/sfx.py` | Persistir `peak_offset_sec`, `creator`/`license`, usar `move_atomic`, suportar `burst_trim_sec` e `reject_noisy: bool = False` (ativo em `ingest_url` por padrão) |
| EDITAR | `src/broll_factory/pipeline/music.py` | Persistir `creator`/`license`, usar `move_atomic` e suportar `allow_vocals: bool = True` (`False` opcional em `ingest_url`/`ingest_folder`) |
| CRIAR | `tests/test_ingest_hardening_v6.py` | Testes de retry em `SyndicationTweetProvider`, `ManualTweetProvider` com UTF-8 BOM, cap de imagem em `web.py`, persistência de `peak_offset_sec` e `creator`/`license` na ingestão e rejeição de fala/vocal quando filtro ativado |
| NÃO TOCAR | `src/broll_factory/pipeline/matcher.py` | Escopo congelado nesta versão |
| NÃO TOCAR | `src/broll_factory/pipeline/export.py` | Escopo congelado nesta versão |

**Contratos e Invariantes:**

* `src/broll_factory/extractors/tweet.py`:
* `SyndicationTweetProvider` e `TwitterApiIoProvider` usam `build_http_client(timeout=15.0, transport=self._transport)` e `request_with_retry`.
* `download_image_as_data_uri(url: str, max_bytes: int = 10 * 1024 * 1024) -> str | None`: usa `build_http_client` + stream com limite `max_bytes` (rejeita payloads maiores sem carregar na RAM).
* `ManualTweetProvider.fetch`: usa `read_text_utf8(Path(url_or_id))` (suporta BOM do Windows).


* `src/broll_factory/extractors/web.py`:
* `extract_large_images(..., max_image_bytes: int = 15 * 1024 * 1024)`: usa `build_http_client`, `request_with_retry`, descarta resposta acima de `max_image_bytes`; `_save_image_bytes` mede largura após `ImageOps.exif_transpose(image)`.


* `src/broll_factory/pipeline/ingest.py`:
* `ingest_url(..., fit_mode: FitMode = "auto")`: passa `fit_mode` ao `normalize_video`; para imagens extraídas com `include_ken_burns=True`, alterna `motion` deterministicamente sobre `("zoom_in", "pan_left", "zoom_out", "pan_right", "diagonal_kb")`; usa `move_atomic` ao mover para `media_dir`; limpa `source_url` via `clean_source_url`; para tweets preenche `creator=f"@{tweet.author_handle}"` e `license="social_embed"`.
* `ingest_entity_video(..., fit_mode: FitMode = "auto")`: repassa `fit_mode` e usa `move_atomic`.


* `src/broll_factory/pipeline/sfx.py`:
* `ingest_file(..., creator: str = "", license: str = "local_curated", attribution_required: bool = False, burst_trim_sec: float | None = None, filter_content: bool = False)`:
* Se `filter_content=True` e `is_speech_blocked(resolved_title, description, str(source))` ou `is_rejected_sfx(resolved_title, description)` → lança `ValueError("sfx_content_filtered")` antes de rodar FFmpeg.
* Salva `peak_offset_sec=info.peak_offset_sec`, `creator`, `license`, `attribution_required` em `AssetCreate`.
* Move arquivo final via `move_atomic`.


* `ingest_url(..., burst_trim_sec: float | None = 3.5, filter_content: bool = True)`: aplica recorte por pico para áudios baixados longos e limpa `source_url` via `clean_source_url`.


* `src/broll_factory/pipeline/music.py`:
* `ingest_file(..., creator: str = "", license: str = "local_curated", attribution_required: bool = False, allow_vocals: bool = True)`:
* Se `allow_vocals=False` e `is_vocal_title(f"{resolved_title} {description}")` → lança `ValueError("music_vocals_filtered")` antes de rodar FFmpeg.
* Persiste `creator`, `license`, `attribution_required` e usa `move_atomic`.


* `ingest_url(..., allow_vocals: bool = False)`: bloqueia títulos vocais por padrão ao baixar de URLs (configurável para `True`).



**Passos (ordem estrita):**

1. Ler `src/broll_factory/http_utils.py`, `src/broll_factory/io_utils.py`, `src/broll_factory/extractors/tweet.py`, `src/broll_factory/extractors/web.py`, `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/pipeline/sfx.py` e `src/broll_factory/pipeline/music.py`.
2. Atualizar `src/broll_factory/extractors/tweet.py` e `src/broll_factory/extractors/web.py`.
3. Atualizar `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/pipeline/sfx.py` e `src/broll_factory/pipeline/music.py`.
4. Criar `tests/test_ingest_hardening_v6.py` cobrindo todos os novos comportamentos com mocks determinísticos (sem acesso à internet).

**Edge Cases e Erros Previstos:**

* `SyndicationTweetProvider` recebendo 1º resposta HTTP `429` e 2ª `200` → retry recupera com sucesso.
* `ManualTweetProvider` lendo JSON salvo com UTF-8 BOM (`\ufeff{...}`) → carrega sem `JSONDecodeError`.
* `SfxIngestPipeline.ingest_file(..., filter_content=True)` com arquivo chamado `"pronunciation-en-us-hello.wav"` → lança `ValueError("sfx_content_filtered")` antes de gravar no banco.
* `MusicIngestPipeline.ingest_file(..., allow_vocals=False)` com título `"Lo-Fi Chill (feat. Vocalist)"` → lança `ValueError("music_vocals_filtered")` antes de gravar no banco.
* `seed_starter_pack` em `SfxIngestPipeline` → deve persistir `peak_offset_sec` não nulo (`>= 0.0`) em todos os 8 presets.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ingest_hardening_v6.py tests/test_extractors.py tests/test_search_and_ingest.py tests/test_sfx_pipeline_and_matcher.py tests/test_music_pipeline_and_export.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 4: Motor de Busca v0.6 (`exclude_ids`, `orientation`, Duração e `search_batch`) e API REST (`POST /api/search/batch`) [P1]

### TL;DR

Adiciona filtros `exclude_ids`, `orientation`, `min_duration_sec` e `max_duration_sec` em todas as buscas do `SemanticSearchEngine` e fallbacks lexicais, implementa `search_batch` com exclusão mútua intra-lote (contrato pronto para o `vf-studio`) e expõe `POST /api/search/batch` + novos campos/filtros na API FastAPI. Validado por `pytest tests/test_search_batch_api_v6.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/db.py` | Conferir `OrientationFilter`, `AssetRecord` e assinaturas de `list_assets`/`update_metadata` |
| EDITAR | `src/broll_factory/search/embedder.py` | Adicionar `exclude_ids`, `orientation`, `min_duration_sec`, `max_duration_sec` nas buscas e implementar `BatchSearchQuery`, `BatchSearchItemResult`, `BatchSearchResponse` e `search_batch` |
| EDITAR | `src/broll_factory/search/__init__.py` | Exportar `BatchSearchQuery`, `BatchSearchItemResult`, `BatchSearchResponse` |
| EDITAR | `src/broll_factory/api/server.py` | Adicionar `POST /api/search/batch`, novos filtros em `/api/search`, `/api/sfx/search`, `/api/music/search`, `/api/assets`, novos campos em `PATCH /api/assets/{id}` e `fit_mode`/`motion` em `POST /api/upload/media` |
| CRIAR | `tests/test_search_batch_api_v6.py` | Testes de `exclude_ids`, `orientation`, faixa de duração, `search_batch` sem repetição entre slots, `/api/search/batch`, `PATCH` de créditos e upload com `fit_mode`/`motion` |
| NÃO TOCAR | `src/broll_factory/pipeline/matcher.py` | Escopo congelado nesta versão |
| NÃO TOCAR | `src/broll_factory/pipeline/export.py` | Escopo congelado nesta versão |

**Contratos e Invariantes:**

* `src/broll_factory/search/embedder.py`:
* Novos parâmetros opcionais retrocompatíveis em `SemanticSearchEngine.search`, `search_sfx`, `search_music`, `search_sfx_lexical` e `search_music_lexical`:
* `exclude_ids: Sequence[int] | None = None`
* `min_duration_sec: float | None = None`
* `max_duration_sec: float | None = None`
* `orientation: OrientationFilter = "any"` (em `search` para `media_type="video"`)


* Validação fail-closed: se `min_duration_sec` e `max_duration_sec` forem ambos informados e `min_duration_sec > max_duration_sec`, lançar `ValueError`.
* Modelos Pydantic de busca em lote:
* `BatchSearchQuery(BaseModel)`: `query: str`, `media_type: MediaType = "video"`, `tags: list[str] | None = None`, `prefer_tags: list[str] | None = None`, `orientation: OrientationFilter = "any"`, `min_duration_sec: float | None = None`, `max_duration_sec: float | None = None`, `min_bpm: float | None = None`, `max_bpm: float | None = None`, `min_score: float | None = None`, `limit: int = 2`.
* `BatchSearchItemResult(BaseModel)`: `query: str`, `media_type: MediaType`, `hits: list[SearchHit]`, `count: int`.
* `BatchSearchResponse(BaseModel)`: `results: list[BatchSearchItemResult]`, `query_count: int`, `claimed_ids: list[int]`.


* `SemanticSearchEngine.search_batch(queries: Sequence[BatchSearchQuery], *, exclude_ids: Sequence[int] = (), deduplicate_across_batch: bool = True, default_min_score: float = 0.0, status: AssetStatus = "approved", now: datetime | None = None) -> BatchSearchResponse`:
* Valida `1 <= len(queries) <= 200` (caso contrário lança `ValueError`).
* Mantém `claimed: set[int] = {int(i) for i in exclude_ids}` e `newly_claimed: list[int] = []`.
* Para cada item em `queries` na ordem recebida: roteia para `search` (`video`), `search_sfx` (`sfx`) ou `search_music` (`music`) passando `exclude_ids=claimed if deduplicate_across_batch else exclude_ids`; se `deduplicate_across_batch` for `True`, adiciona os `hit.asset_id` retornados em `claimed` e `newly_claimed` (garantindo zero repetição intra-lote entre os 150+ slots de um vídeo).




* `src/broll_factory/api/server.py`:
* `POST /api/search/batch` (body: `queries: list[BatchSearchQuery | str]`, `exclude_ids: list[int] = []`, `deduplicate_across_batch: bool = True`, `default_media_type: MediaType = "video"`, `default_orientation: OrientationFilter = "any"`, `default_limit: int = 2`, `default_min_score: float | None = None`):
* Converte strings puras em `BatchSearchQuery(query=s, media_type=default_media_type, orientation=default_orientation, limit=default_limit)`.
* Quando `default_min_score is None`, usa `settings.min_search_score` para `video` e `0.0` para `sfx`/`music`.
* Retorna `200 BatchSearchResponse`; retorna `400` para lista vazia, `> 200` queries ou filtros inválidos.
* Quando `search_engine is None` e todas as queries forem `sfx`/`music`, atende via fallback lexical (`search_sfx_lexical`/`search_music_lexical`) preservando exclusão mútua intra-lote.


* Atualizar `POST /api/search`, `POST /api/sfx/search`, `POST /api/music/search`, `/api/assets`, novos campos em `PATCH /api/assets/{id}` e `fit_mode`/`motion` em `POST /api/upload/media`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/db.py`, `src/broll_factory/search/embedder.py`, `src/broll_factory/search/__init__.py` e `src/broll_factory/api/server.py`.
2. Atualizar `src/broll_factory/search/embedder.py` e `src/broll_factory/search/__init__.py`.
3. Atualizar `src/broll_factory/api/server.py` mantendo 100% da autenticação opcional `API_TOKEN` cobrindo também `/api/search/batch`.
4. Criar `tests/test_search_batch_api_v6.py` cobrindo: `exclude_ids` na busca unitária, filtro `orientation="landscape"` vs `"portrait"`, filtro `min_duration_sec`/`max_duration_sec`, `POST /api/search/batch` com 3 queries iguais e 2 assets disponíveis (slot 1 pega asset A, slot 2 pega asset B, slot 3 retorna vazio `[]` — zero repetição!), erro `400` em lista vazia ou `min_duration > max_duration`, `401` em `/api/search/batch` quando `api_token` ativo, `PATCH /api/assets/{id}` atualizando `creator`/`license`/`attribution_required`, e `POST /api/upload/media` com `motion="pan_left"`.

**Edge Cases e Erros Previstos:**

* `POST /api/search/batch` com `queries=[]` ou mais de 200 itens → HTTP `400`.
* `POST /api/search/batch` com `deduplicate_across_batch=False` → permite que duas queries iguais recebam o mesmo asset (respeitando ainda `exclude_ids` inicial).
* `POST /api/search` com `orientation="portrait"` quando só existem vídeos `1920x1080` → retornar `[]`.
* `POST /api/search/batch` com `min_duration_sec > max_duration_sec` → HTTP `400`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_search_batch_api_v6.py tests/test_api_and_mcp.py tests/test_api_mcp_v2.py tests/test_api_mcp_v3.py tests/test_api_v5.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 5: MCP `@tool_guard` Estruturado, CLI v0.6, Bump `v0.6.0`, `repomix` e Release [P2]

### TL;DR

Aplica `@tool_guard` (envelope estruturado `ok`/`error_code`/`message`/`fix_hint` preservando `inspect.signature`) nos entrypoints `@mcp.tool()` sem quebrar os testes unitários das funções puras, adiciona as tools MCP `search_broll_batch` e `health_check`, atualiza CLI (`utf-8-sig` + novos filtros), promove versão para `0.6.0`, atualiza `README.md` e `repomix` e conclui a release `v0.6.0`. Validado por `pytest tests/test_mcp_guard_and_cli_v6.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/doctor.py` | Integrar `run_doctor` na tool MCP `health_check` |
| LER | `src/broll_factory/search/embedder.py` | Integrar `BatchSearchQuery` e `search_batch` no MCP |
| LER | `repomix.config.json` | Conferir inclusão de `io_utils.py` e `http_utils.py` e exclusões binárias |
| EDITAR | `src/broll_factory/mcp_server.py` | Adicionar `_FIX_HINTS`, `_error_code`, `tool_guard`, `health_check`, `search_broll_batch`, novos filtros (`exclude_ids`, `orientation`, duração) e metadados (`peak_offset_sec`, `creator`, `license`, `attribution_required`, `source_url`) nos retornos |
| EDITAR | `src/broll_factory/cli.py` | Usar `read_text_utf8` (`utf-8-sig`) ao ler JSON/SRT, adicionar `--orientation`, `--min-duration`, `--max-duration`, `--exclude-id` nas buscas e `--fit-mode` em `ingest`/`slice-entity` |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.6.0"` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.6.0"` |
| EDITAR | `README.md` | Documentar `v0.6.0` (contrato HTTP/MCP para integração com buscadores multi-fonte como `vf-studio`, `POST /api/search/batch`, `blur_bg`, `peak_offset_sec` e `@tool_guard`) |
| CRIAR | `tests/test_mcp_guard_and_cli_v6.py` | Testes do `@tool_guard` (assinatura preservada + envelope `ok: False` com `error_code`/`fix_hint`), `search_broll_batch`, `health_check`, retorno de `peak_offset_sec`/`license` e novos argumentos CLI + leitura BOM |
| NÃO TOCAR | `src/broll_factory/pipeline/matcher.py` | Escopo congelado nesta versão |
| NÃO TOCAR | `src/broll_factory/pipeline/export.py` | Escopo congelado nesta versão |

**Contratos e Invariantes:**

* `src/broll_factory/mcp_server.py`:
* `tool_guard(fn)`: preserva `inspect.signature(fn)` via `@wraps(fn)` e `guarded.__signature__ = signature`; em sucesso retorna o payload (ou envelopa em `dict` quando a função já retorna `dict`, e em caso de exceção retorna `{"ok": False, "error_code": code, "message": f"{type(exc).__name__}: {exc}", "fix_hint": hint}`).
* Mapa `_FIX_HINTS` cobrindo explicitamente: `asset_not_found`, `duplicate_asset`, `invalid_media_type`, `validation_error`, `file_not_found`, `media_error`, `embedder_unavailable`, `unexpected_error`.
* **Retrocompatibilidade obrigatória:** manter as funções puras testadas pelos testes v0.1–v0.5 (`search_broll`, `mark_broll_used`, `mark_sfx_used`, `mark_music_used`, `ingest_urls`, `ingest_sfx`, `ingest_music`, `list_entities`, `match_script_brolls`, `export_timeline_fcpxml`, `get_library_stats`) lançando suas exceções de domínio normalmente; aplicar `@tool_guard` nas funções registradas no objeto `FastMCP` (`@mcp.tool()`) e expor helper `call_guarded(fn, *args, **kwargs)` / funções `mcp_*` para testes diretos do envelope de erro.
* Atualizar payloads de `search_broll`, `search_sfx`, `search_music` adicionando `source_url`, `creator`, `license`, `license_version`, `attribution_required` e `peak_offset_sec` (em SFX), e parâmetros opcionais retrocompatíveis `exclude_ids: list[int] | None = None`, `orientation: OrientationFilter = "any"` (em `search_broll`), `min_duration_sec: float | None = None`, `max_duration_sec: float | None = None`.
* Novas funções puras + tools MCP:
* `search_broll_batch(queries: list[dict[str, object] | str], exclude_ids: list[int] | None = None, deduplicate_across_batch: bool = True, default_orientation: OrientationFilter = "any", default_limit: int = 2, min_score: float | None = None) -> dict[str, object]`
* `health_check() -> dict[str, object]`: retorna `{"ok": report.ok, "version": __version__, "checks": [...], "stats": repo.get_stats().model_dump(mode="json")}`.


* `src/broll_factory/cli.py`:
* Substituir leituras diretas `.read_text(encoding="utf-8")` de JSON/SRT de entrada por `read_text_utf8(...)` (`utf-8-sig`).
* Adicionar `--orientation {any,landscape,portrait}`, `--min-duration FLOAT`, `--max-duration FLOAT`, `--exclude-id INT` (repetível) em `search`, `--min-duration`/`--max-duration`/`--exclude-id` em `search-sfx` e `search-music`, e `--fit-mode {auto,cover,blur_bg,pad}` em `ingest` e `slice-entity`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/mcp_server.py`, `src/broll_factory/cli.py`, `src/broll_factory/doctor.py`, `src/broll_factory/search/embedder.py`, `pyproject.toml`, `src/broll_factory/__init__.py`, `README.md`, `repomix.config.json` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Atualizar `src/broll_factory/mcp_server.py` com `_FIX_HINTS`, `_error_code`, `tool_guard`, `search_broll_batch`, `health_check` e os novos parâmetros/campos mantendo 100% dos testes MCP existentes verdes.
3. Atualizar `src/broll_factory/cli.py`, `pyproject.toml` (`0.6.0`), `src/broll_factory/__init__.py` (`0.6.0`) e `README.md`.
4. Criar `tests/test_mcp_guard_and_cli_v6.py` cobrindo: `tool_guard` (preservação de `inspect.signature`, `AssetNotFoundError` → `error_code == "asset_not_found"`, `ValueError` → `validation_error` com `fix_hint` não vazio), `search_broll_batch` (deduplicação intra-lote + metadados de crédito), `health_check`, `search_sfx` expondo `peak_offset_sec` e CLI lendo JSON com UTF-8 BOM + `--orientation`/`--exclude-id`/`--fit-mode`.
5. Executar auditoria final de limpeza/DRY em `src/` e `tests/` e rodar a suíte completa `ruff check . && mypy src tests && pytest -q`.
6. Executar `repomix` (ou `npx -y repomix` se não instalado globalmente) confirmando atualização limpa contendo `io_utils.py` e `http_utils.py`, sem `PLANO*.md`, sem `.venv/` e sem arquivos binários de mídia.
7. Executar o fluxo de release `v0.6.0`:
* Limpar artefatos antigos de `dist/` e rodar `python -m build`.
* Validar via `zipfile` que a wheel `dist/broll_factory-0.6.0-*.whl` inclui `io_utils.py`, `http_utils.py`, `api/static/index.html`, `api/static/styles.css`, `api/static/app.js` e `render/templates/_common.js`.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.6.0` (`git tag -a v0.6.0 -m "Release v0.6.0"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que o build local e a tag `v0.6.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* Tool MCP protegida por `@tool_guard` chamada com `asset_id` inexistente → retornar `{"ok": False, "error_code": "asset_not_found", ...}` sem derrubar o servidor stdio.
* Função pura `mark_broll_used(9999)` ou `mark_sfx_used(video_id)` chamada diretamente nos testes antigos → continuar lançando `AssetNotFoundError` / `ValueError`.
* CLI `render-tweet --json` recebendo JSON com BOM UTF-8 gerado pelo PowerShell → ler normalmente com `read_text_utf8`.
* `repomix` ou `npx` ausente no `PATH` → parar no Circuit Breaker reportando a ausência do binário.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && npx -y repomix && python -m build && python -c "import glob, zipfile; w = glob.glob('dist/broll_factory-0.6.0-*.whl')[0]; names = set(zipfile.ZipFile(w).namelist()); required = ('broll_factory/io_utils.py', 'broll_factory/http_utils.py', 'broll_factory/api/static/index.html', 'broll_factory/api/static/styles.css', 'broll_factory/api/static/app.js', 'broll_factory/static/app.js', 'broll_factory/render/templates/_common.js'); missing = [r for r in required if r not in names]; assert not missing, missing"`
* **PASS:** exit code 0, zero erros de lint/mypy, 100% da suíte `pytest` aprovada, `matcher.py` e `export.py` sem alterações no `git diff`, `repomix` atualizado sem mídia binária/planos antigos, wheel `0.6.0` validada e tag `v0.6.0` confirmada via `git tag -l v0.6.0` (quando em repositório Git). 
