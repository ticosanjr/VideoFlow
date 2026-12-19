## TL;DR

* **Objetivo:** Construir a plataforma local `broll-factory` a custo 0 para Windows 11 (GPU NVIDIA RTX 3060 + fallback CPU) integrando banco SQLite + busca semântica SigLIP, motor determinístico HTML para vídeo (Tweets e Sites 3D), fatiador de biblioteca de entidades (`yt-dlp` + `PySceneDetect`), UI web de aprovação rápida, API FastAPI e servidor MCP.
* **Plano:** 7 fases em ordem sequencial (`Fase 1` → `Fase 7`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix` atualizado + release `v0.1.0` concluída com PASS

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; criar abstrações fora do especificado.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Bootstrap do Projeto, Configuração Fail-Closed e Banco SQLite [P0]

### TL;DR

Inicializa o pacote Python `broll_factory`, configuração tipada via ambiente e camada SQLite com taxonomia obrigatória de tags (`ent:`, `tipo:`, `tema:`, `uso:`). Validado via `ruff`, `mypy` e `pytest tests/test_db.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `.` | Inspecionar diretório raiz antes de criar estrutura para evitar sobrescrita acidental |
| CRIAR | `pyproject.toml` | Metadados do pacote, dependências custo 0, configuração de `ruff`, `mypy` e `pytest` |
| CRIAR | `.env.example` | Variáveis documentadas com defaults locais e `TWITTERAPI_IO_KEY=` vazio |
| CRIAR | `src/broll_factory/__init__.py` | Exportar `__version__ = "0.1.0"` |
| CRIAR | `src/broll_factory/config.py` | `Settings(BaseSettings)` fail-closed com criação controlada de diretórios |
| CRIAR | `src/broll_factory/db.py` | Schema SQLite WAL, CRUD de assets, validação estrita de tags e registro de uso |
| CRIAR | `tests/test_db.py` | Testes de schema, unicidade, taxonomia de tags, lifecycle `inbox`/`approved`/`rejected` e locks Windows |

**Contratos e Invariantes:**

* `Settings` em `src/broll_factory/config.py`:
* `data_dir: Path = Path("data")`
* `db_path: Path` (default `data_dir / "broll.db"`)
* `media_dir: Path` (default `data_dir / "media"`)
* `thumb_dir: Path` (default `data_dir / "thumbs"`)
* `tmp_dir: Path` (default `data_dir / "tmp"`)
* `video_encoder: Literal["auto", "h264_nvenc", "libx264"] = "auto"`
* `tweet_provider: Literal["auto", "syndication", "twitterapi_io", "manual"] = "auto"`
* `twitterapi_io_key: str | None = None`
* `embed_model_id: str = "google/siglip-base-patch16-256-multilingual"`
* `embed_device: Literal["auto", "cuda", "cpu"] = "auto"`
* `api_host: str = "127.0.0.1"`, `api_port: int = 8765`


* Taxonomia obrigatória de tags (`ALLOWED_TAG_PREFIXES = ("ent", "tipo", "tema", "uso")`):
* `normalize_tag(raw: str) -> str`: exige formato `prefixo:slug` onde `prefixo` pertence a `ALLOWED_TAG_PREFIXES` e `slug` casa com `^[a-z0-9]+(?:-[a-z0-9]+)*$`. Lança `ValueError` em qualquer desvio.


* Schema SQLite em `src/broll_factory/db.py` (sempre abrir com `PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000;` e fechar conexão via context manager):
* `assets(id INTEGER PRIMARY KEY AUTOINCREMENT, file_path TEXT NOT NULL UNIQUE, sha256 TEXT NOT NULL UNIQUE, thumb_path TEXT, source_url TEXT, source_type TEXT NOT NULL, duration_sec REAL NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL, has_alpha INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL CHECK(status IN ('inbox','approved','rejected')) DEFAULT 'inbox', title TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, last_used_at TEXT, use_count INTEGER NOT NULL DEFAULT 0)`
* `tags(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE)`
* `asset_tags(asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE, tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE, PRIMARY KEY (asset_id, tag_id))`
* `embeddings(asset_id INTEGER PRIMARY KEY REFERENCES assets(id) ON DELETE CASCADE, model_id TEXT NOT NULL, dim INTEGER NOT NULL, vector BLOB NOT NULL)`


* `AssetRepository` em `src/broll_factory/db.py`:
* `init_schema() -> None`
* `create_asset(payload: AssetCreate, tags: Sequence[str]) -> AssetRecord`
* `get_asset(asset_id: int) -> AssetRecord | None`
* `get_by_sha256(sha256: str) -> AssetRecord | None`
* `list_assets(status: AssetStatus | None = None, tags: Sequence[str] | None = None, limit: int = 100, offset: int = 0) -> list[AssetRecord]`
* `set_status(asset_id: int, status: AssetStatus) -> AssetRecord`
* `replace_tags(asset_id: int, tags: Sequence[str]) -> AssetRecord`
* `mark_used(asset_id: int, used_at: datetime | None = None) -> AssetRecord`
* `upsert_embedding(asset_id: int, model_id: str, vector: bytes, dim: int) -> None`
* `load_embeddings(status: AssetStatus = "approved", tags: Sequence[str] | None = None) -> list[EmbeddingRow]`
* `delete_asset(asset_id: int) -> bool`



**Passos (ordem estrita):**

1. Inspecionar o diretório `.` para confirmar ausência de conflito de arquivos antes de criar a estrutura.
2. Criar `pyproject.toml` com `requires-python = ">=3.11"`, dependências de runtime (`pydantic`, `pydantic-settings`, `httpx`, `numpy`, `pillow`, `playwright`, `yt-dlp`, `scenedetect[opencv]`, `fastapi`, `uvicorn[standard]`, `mcp`), extra opcional `ai` (`torch`, `transformers`, `sentencepiece`, `protobuf`) e extra `dev` (`pytest`, `pytest-asyncio`, `ruff`, `mypy`, `build`). Configurar `ruff` (`line-length = 100`, `target-version = "py311"`) e `mypy` (`strict = true`, `ignore_missing_imports = true` apenas para módulos sem stubs).
3. Criar `.env.example` e `src/broll_factory/__init__.py`.
4. Implementar `src/broll_factory/config.py` com método `ensure_dirs() -> None` e validação fail-closed para portas inválidas (fora de `1` até `65535`) e `twitterapi_io_key` obrigatório se `tweet_provider == "twitterapi_io"`.
5. Implementar `src/broll_factory/db.py` com modelos Pydantic (`AssetCreate`, `AssetRecord`, `EmbeddingRow`), `AssetNotFoundError`, `DuplicateAssetError`, `normalize_tag` e `AssetRepository`. Garantir fechamento determinístico de conexões SQLite (`with closing(self._connect()) as conn:`) para compatibilidade com deleção de arquivos no Windows.
6. Criar `tests/test_db.py` cobrindo criação, deduplicação por `sha256`, tags válidas/inválidas, atualização de status, `mark_used`, `upsert_embedding`/`load_embeddings` e `delete_asset`.

**Edge Cases e Erros Previstos:**

* `normalize_tag("Sam Altman")` sem prefixo válido → lançar `ValueError` com lista de prefixos aceitos.
* `create_asset` com `sha256` ou `file_path` já existente → lançar `DuplicateAssetError` sem corromper transação.
* `set_status`, `replace_tags` ou `mark_used` para `asset_id` inexistente → lançar `AssetNotFoundError`.
* `Settings(tweet_provider="twitterapi_io", twitterapi_io_key=None)` → lançar `ValidationError` fail-closed.
* `list_assets` com `tags` contendo tag inválida → lançar `ValueError` antes de consultar o banco.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_db.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes de `tests/test_db.py` aprovados.

## Fase 2: Normalizador de Mídia FFmpeg (NVENC/CPU) e Gerador Ken Burns [P0]

### TL;DR

Implementa o wrapper determinístico de `ffmpeg`/`ffprobe` com normalização 1080p/30fps sem áudio (NVENC na RTX 3060 com fallback CPU), extração de thumbnail/keyframe, conversão de imagem estática em clipe Ken Burns e encoding de stream PNG RGBA para MP4 ou WebM com canal alfa. Validado via `pytest tests/test_ffmpeg.py` usando inputs sintéticos do próprio FFmpeg.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/config.py` | Ler `Settings` e `video_encoder` |
| CRIAR | `src/broll_factory/media/__init__.py` | Exportar API pública do módulo de mídia |
| CRIAR | `src/broll_factory/media/ffmpeg.py` | `probe_media`, `resolve_h264_encoder`, `normalize_video`, `extract_middle_frame`, `image_to_ken_burns`, `encode_png_stream` e `compute_sha256` |
| CRIAR | `tests/test_ffmpeg.py` | Testes de integração local gerando vídeo/imagem sintéticos em `tmp_path` |
| NÃO TOCAR | `src/broll_factory/db.py` | Manter camada de persistência isolada nesta fase |

**Contratos e Invariantes:**

* Exceções explícitas em `src/broll_factory/media/ffmpeg.py`:
* `FfmpegNotFoundError(RuntimeError)`
* `EncoderUnavailableError(RuntimeError)`
* `MediaProcessingError(RuntimeError)`


* `MediaInfo(BaseModel)`: `duration_sec: float`, `width: int`, `height: int`, `fps: float`, `has_audio: bool`, `has_alpha: bool`.
* `require_binary(name: Literal["ffmpeg", "ffprobe"]) -> str`: usa `shutil.which`, lança `FfmpegNotFoundError` se ausente.
* `resolve_h264_encoder(preference: Literal["auto", "h264_nvenc", "libx264"]) -> Literal["h264_nvenc", "libx264"]`:
* Executa `ffmpeg -hide_banner -encoders` (cacheado em memória com `functools.lru_cache`).
* Se `preference == "h264_nvenc"` e não disponível → lança `EncoderUnavailableError`.
* Se `preference == "auto"` → testa disponibilidade real de `h264_nvenc` com encode sintético de 1 frame (`color=c=black:s=64x64:d=0.04`) para evitar falso positivo de driver; usa `h264_nvenc` em sucesso ou `libx264` em falha.


* `normalize_video(input_path: Path, output_path: Path, encoder: Literal["auto", "h264_nvenc", "libx264"] = "auto", width: int = 1920, height: int = 1080, fps: int = 30) -> MediaInfo`:
* Sempre remove áudio (`-an`), converte para `fps`, aplica scale + pad centralizado com fundo preto mantendo aspect ratio (`scale=W:H:force_original_aspect_ratio=decrease,pad=W:H:(ow-iw)/2:(oh-ih)/2:black`), `pix_fmt yuv420p`, `+faststart`.


* `extract_middle_frame(video_path: Path, output_png: Path) -> Path`:
* Captura 1 frame PNG no ponto `duration / 2` (fallback `0.0` se duração menor que `0.2`).


* `image_to_ken_burns(image_path: Path, output_path: Path, duration_sec: float = 5.0, fps: int = 30, zoom_end: float = 1.12, min_width: int = 800, encoder: Literal["auto", "h264_nvenc", "libx264"] = "auto") -> MediaInfo`:
* Valida com Pillow que `image_width` é maior ou igual a `min_width`; se menor, lança `ValueError`.
* Aplica filtro `zoompan` determinístico a `1920x1080`, `fps`, `duration_sec`, saída MP4 `yuv420p` sem áudio.


* `encode_png_stream(frames: Iterable[bytes], output_path: Path, fps: int = 30, alpha: bool = False, alpha_format: Literal["webm", "mov"] = "webm", encoder: Literal["auto", "h264_nvenc", "libx264"] = "auto") -> MediaInfo`:
* Alimenta `ffmpeg` via `stdin` com `-f image2pipe -vcodec png -framerate {fps} -i -`.
* Se `alpha=False` → MP4 H.264 (`yuv420p`).
* Se `alpha=True` e `alpha_format="webm"` → `-c:v libvpx-vp9 -pix_fmt yuva420p -auto-alt-ref 0 -b:v 0 -crf 30`.
* Se `alpha=True` e `alpha_format="mov"` → `-c:v prores_ks -profile:v 4444 -pix_fmt yuva444p10le`.
* Se `frames` estiver vazio (0 frames enviados) → lança `ValueError` e remove arquivo parcial se criado.


* `compute_sha256(path: Path) -> str`: leitura em chunks de `65536` bytes.

**Passos (ordem estrita):**

1. Ler `src/broll_factory/config.py`.
2. Criar `src/broll_factory/media/__init__.py` e implementar `src/broll_factory/media/ffmpeg.py` usando exclusivamente `subprocess.run`/`subprocess.Popen` com `list[str]` (sem `shell=True`), escrita atômica ou limpeza de arquivo de saída em falha e `stderr` incluído em `MediaProcessingError`.
3. Criar `tests/test_ffmpeg.py` com testes usando `ffmpeg -f lavfi -i testsrc=duration=1:size=640x360:rate=24` e imagens geradas com `PIL.Image`, cobrindo `probe_media`, `normalize_video`, `extract_middle_frame`, `image_to_ken_burns` (incluindo rejeição de imagem menor que 800px), `encode_png_stream` (MP4 e WebM alpha com verificação `has_alpha=True`), e erro em iterador vazio.

**Edge Cases e Erros Previstos:**

* `ffmpeg` ou `ffprobe` ausente no `PATH` → lançar `FfmpegNotFoundError` com instrução objetiva.
* `input_path` inexistente ou corrompido → lançar `FileNotFoundError` / `MediaProcessingError` sem deixar arquivo de saída parcial.
* `image_to_ken_burns` com imagem de largura menor que `800` px → lançar `ValueError`.
* `encode_png_stream` com `frames` vazio ou erro no processo `ffmpeg` → encerrar `stdin`, coletar `stderr`, apagar saída parcial e lançar `ValueError`/`MediaProcessingError`.
* `resolve_h264_encoder("h264_nvenc")` sem GPU/driver compatível → lançar `EncoderUnavailableError`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ffmpeg.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e todos os testes de `tests/test_ffmpeg.py` aprovados com arquivos normalizados verificados via `probe_media`.

## Fase 3: Motor Determinístico HTML para Vídeo (Playwright + Templates Tweet e Site 3D) [P1]

### TL;DR

Implementa o renderizador frame-a-frame via Playwright Chromium acoplado ao `encode_png_stream` e os dois templates HTML/CSS/JS autocontidos (sem CDN externa) para cards animados de Tweets e páginas web em perspectiva 3D com scroll suave. Validado via `pytest tests/test_renderer.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/media/ffmpeg.py` | Reutilizar `encode_png_stream` e `MediaInfo` |
| CRIAR | `src/broll_factory/render/__init__.py` | Exportar funções de renderização e modelos de input |
| CRIAR | `src/broll_factory/render/renderer.py` | Motor Playwright determinístico `render_html_template`, `render_tweet_card` e `render_site_3d` |
| CRIAR | `src/broll_factory/render/templates/tweet_card.html` | Template animado de Tweet com spring-in, zoom suave, highlight de trecho e suporte a fundo transparente |
| CRIAR | `src/broll_factory/render/templates/site_3d.html` | Template de screenshot web em perspectiva CSS 3D com scroll vertical suave e reflexo de luz |
| CRIAR | `tests/test_renderer.py` | Testes de renderização MP4 e WebM alpha para Tweet e Site 3D (curta duração de teste: 15 frames) |
| NÃO TOCAR | `src/broll_factory/db.py` | Persistência será integrada na Fase 5 |

**Contratos e Invariantes:**

* Contrato JS obrigatório nos templates HTML:
* `window.__initTemplate(payload)` recebe JSON serializado, monta o DOM, aguarda `document.fonts.ready` e carregamento de `<img>` locais/base64, retorna `true`.
* `window.__renderFrame(frameIndex, totalFrames)` posiciona todas as animações deterministicamente no tempo `t = frameIndex / Math.max(1, totalFrames - 1)` (zero dependência de `requestAnimationFrame` ou relógio real).


* Modelos Pydantic em `src/broll_factory/render/renderer.py`:
* `TweetCardPayload`: `author_name: str`, `author_handle: str`, `text: str`, `created_at: str = ""`, `verified: bool = True`, `avatar_data_uri: str | None = None`, `media_data_uri: str | None = None`, `highlight_phrase: str | None = None`, `likes: int | None = None`, `retweets: int | None = None`, `theme: Literal["dark", "light"] = "dark"`, `alpha: bool = False`.
* `Site3DPayload`: `screenshot_path: Path`, `title: str = ""`, `url_label: str = ""`, `scroll_start_pct: float = 0.0`, `scroll_end_pct: float = 0.65`, `tilt_x_deg: float = 6.0`, `tilt_y_deg: float = -12.0`, `alpha: bool = False`.
* `RenderOptions`: `width: int = 1920`, `height: int = 1080`, `fps: int = 30`, `duration_sec: float = 5.0`, `alpha: bool = False`, `alpha_format: Literal["webm", "mov"] = "webm"`, `encoder: Literal["auto", "h264_nvenc", "libx264"] = "auto"`.


* Funções em `src/broll_factory/render/renderer.py`:
* `render_html_template(template_path: Path, payload: dict[str, object], output_path: Path, options: RenderOptions) -> MediaInfo`
* `render_tweet_card(payload: TweetCardPayload, output_path: Path, options: RenderOptions | None = None) -> MediaInfo`
* `render_site_3d(payload: Site3DPayload, output_path: Path, options: RenderOptions | None = None) -> MediaInfo`


* Imagens externas/locais convertidas para `data:image/...;base64,...` em Python antes de injetar no DOM para garantir execução 100% offline sem bloqueio CORS.

**Passos (ordem estrita):**

1. Ler `src/broll_factory/media/ffmpeg.py`.
2. Criar `src/broll_factory/render/templates/tweet_card.html` usando fontes de sistema (`-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif`), zero requisições de rede, cartão centralizado com sombra, badge verificado SVG inline, destaque opcional de `highlight_phrase` animado com `<mark>` progressivo (sem XSS: construir texto via `document.createTextNode` e `<span>`, nunca `innerHTML` com input do tweet), entrada com curva *easeOutBack* nos primeiros 15% dos frames e escala suave `1.00` até `1.04`, fundo transparente quando `payload.alpha === true` ou gradiente escuro estilizado quando `false`.
3. Criar `src/broll_factory/render/templates/site_3d.html` exibindo janela estilo browser minimalista com barra superior exibindo `url_label`, imagem full-page rolando suavemente de `scroll_start_pct` até `scroll_end_pct` dentro de viewport com `perspective: 1200px; transform: rotateY(var(--tilt-y)) rotateX(var(--tilt-x))` e brilho diagonal sutil varrendo a superfície.
4. Implementar `src/broll_factory/render/renderer.py` usando `playwright.sync_api` com `browser.close()` em bloco `finally`, validando existência de `window.__initTemplate` e `window.__renderFrame` (fail-closed com `RenderTemplateError`), gerando frames via generator (evita acumular todos os PNGs em RAM) e enviando diretamente para `encode_png_stream`.
5. Criar `tests/test_renderer.py` testando: renderização de Tweet em MP4 (15 frames / 0.5s), renderização de Tweet em WebM alfa verificando `has_alpha=True`, renderização de Site 3D a partir de imagem PNG sintética `1920x3600`, escape seguro de texto com tags HTML no tweet e erro em `duration_sec <= 0` ou `screenshot_path` inexistente.

**Edge Cases e Erros Previstos:**

* Texto de tweet contendo `<script>` ou HTML arbitrário → renderizar como texto literal seguro sem execução JS.
* `duration_sec <= 0` ou `fps <= 0` → lançar `ValueError` antes de iniciar o Chromium.
* `screenshot_path` ausente ou inválido em `render_site_3d` → lançar `FileNotFoundError` / `ValueError`.
* Chromium do Playwright não instalado → lançar `RenderTemplateError` com mensagem indicando `playwright install chromium`.
* Erro no meio da renderização → garantir fechamento de `page`, `context` e `browser` em `finally` sem deixar processos Chromium órfãos no Windows.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_renderer.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy, vídeos MP4 e WebM alpha gerados e validados por `probe_media`.

## Fase 4: Extratores Custo Zero (Tweets Pluggable, Sites/Imagens e Recorte yt-dlp + PySceneDetect) [P1]

### TL;DR

Implementa os três extratores de entrada: Tweets (syndication gratuito como padrão, JSON manual offline e provider `twitterapi.io` pronto para plugar quando a chave for configurada), captura limpa de sites/imagens via Playwright e download/fatiamento de vídeos via `yt-dlp` + `PySceneDetect`. Validado via `pytest tests/test_extractors.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/config.py` | Ler `Settings` (`tweet_provider`, `twitterapi_io_key`, `video_encoder`) |
| LER | `src/broll_factory/media/ffmpeg.py` | Reutilizar `normalize_video` e `probe_media` |
| CRIAR | `src/broll_factory/extractors/__init__.py` | Exportar extratores e exceções |
| CRIAR | `src/broll_factory/extractors/tweet.py` | `TweetData`, `TweetProvider`, `SyndicationTweetProvider`, `TwitterApiIoProvider`, `ManualTweetProvider` e `resolve_tweet_provider` |
| CRIAR | `src/broll_factory/extractors/web.py` | `capture_website_fullpage` e `extract_large_images` via Playwright |
| CRIAR | `src/broll_factory/extractors/video.py` | `download_video_section` (`yt-dlp`) e `slice_video_into_brolls` (`PySceneDetect` + `normalize_video`) |
| CRIAR | `tests/test_extractors.py` | Testes unitários determinísticos com mocks de HTTP/subprocess/Playwright e teste real de `slice_video_into_brolls` com vídeo sintético |

**Contratos e Invariantes:**

* `src/broll_factory/extractors/tweet.py`:
* `extract_tweet_id(url_or_id: str) -> str`: aceita ID numérico ou URLs `[x.com/.../status/](https://x.com/.../status/){id}` e `[twitter.com/.../status/](https://twitter.com/.../status/){id}`; lança `ValueError` em formato inválido.
* `TweetData(BaseModel)`: `tweet_id: str`, `author_name: str`, `author_handle: str`, `text: str`, `created_at: str`, `verified: bool`, `avatar_url: str | None`, `media_urls: list[str]`, `likes: int | None`, `retweets: int | None`, `source_url: str`.
* `TweetProvider(Protocol)`: `def fetch(self, url_or_id: str) -> TweetData: ...`
* `SyndicationTweetProvider`: usa `httpx.Client(timeout=15.0)` contra `[https://cdn.syndication.twimg.com/tweet-result](https://cdn.syndication.twimg.com/tweet-result)` com cálculo determinístico do `token` (`((int(tweet_id) / 1e15) * math.pi)` em base 36 removendo `0` e `.`). Em HTTP diferente de 200 ou JSON sem `text`/`user`, lança `TweetExtractionError`.
* `TwitterApiIoProvider(api_key: str)`: se `api_key` vazio, lança `ProviderNotConfiguredError`. Implementa chamada preparada contra `[https://api.twitterapi.io/twitter/tweets?tweet_ids=](https://api.twitterapi.io/twitter/tweets?tweet_ids=){tweet_id}` com header `X-API-Key`, mapeando para `TweetData`.
* `ManualTweetProvider`: lê JSON local (`Path`) e valida via `TweetData.model_validate_json`.
* `resolve_tweet_provider(settings: Settings) -> TweetProvider`:
* `syndication` → `SyndicationTweetProvider()`
* `twitterapi_io` → `TwitterApiIoProvider(settings.twitterapi_io_key)` (fail-closed se vazio)
* `auto` → `TwitterApiIoProvider` se `settings.twitterapi_io_key` preenchido; caso contrário `SyndicationTweetProvider()` (custo 0 padrão)
* `manual` → `ManualTweetProvider()`




* `src/broll_factory/extractors/web.py`:
* `WebCaptureResult(BaseModel)`: `url: str`, `title: str`, `screenshot_path: Path`, `extracted_images: list[Path]`.
* `capture_website(url: str, output_dir: Path, extract_images: bool = False, min_image_width: int = 800, max_images: int = 5, timeout_ms: int = 25000) -> WebCaptureResult`:
* Valida esquema `http`/`https` (rejeita `file://`, `javascript:` etc. com `ValueError`).
* Abre em viewport `1920x1080`, injeta CSS para ocultar seletores comuns de consentimento/cookies (`[id*="cookie"]`, `[class*="cookie"]`, `[id*="consent"]`, `[class*="consent"]`, `[aria-label*="cookie" i]`), captura `full_page=True` (altura máxima limitada a `8000px` via clip se exceder para não estourar memória).
* Se `extract_images=True`, coleta URLs de `<img>` com `naturalWidth >= min_image_width`, baixa até `max_images` via `httpx` validando com Pillow.




* `src/broll_factory/extractors/video.py`:
* `download_video_section(url: str, output_dir: Path, start_sec: float | None = None, end_sec: float | None = None, max_height: int = 1080) -> Path`:
* Executa `sys.executable -m yt_dlp` (evita quebra de PATH em virtualenv Windows).
* Quando `start_sec` e `end_sec` informados (validando `0 <= start_sec < end_sec`), passa `--download-sections *{start}-{end}` e `--force-keyframes-at-cuts`.
* Retorna `Path` exato do arquivo baixado (via `--print after_move:filepath`).


* `slice_video_into_brolls(input_video: Path, output_dir: Path, min_sec: float = 4.0, max_sec: float = 8.0, max_clips: int = 40, encoder: Literal["auto", "h264_nvenc", "libx264"] = "auto") -> list[Path]`:
* Detecta cortes com `scenedetect` (`ContentDetector(threshold=27.0)`).
* Se 0 cenas detectadas (vídeo estático/plano único), divide em janelas fixas de `max_sec`.
* Descarta cenas menores que `min_sec`; subdivide cenas maiores que `max_sec` em blocos de `min(max_sec, ...)` até atingir `max_clips`.
* Recorta e normaliza cada trecho via `ffmpeg` (`normalize_video`) para `1920x1080`, `30fps`, sem áudio.





**Passos (ordem estrita):**

1. Ler `src/broll_factory/config.py` e `src/broll_factory/media/ffmpeg.py`.
2. Criar `src/broll_factory/extractors/__init__.py` e implementar `src/broll_factory/extractors/tweet.py` incluindo helper `download_image_as_data_uri(url: str) -> str | None` para converter avatar/mídia em data URI local com timeout estrito.
3. Implementar `src/broll_factory/extractors/web.py` com limpeza garantida do browser Playwright em `finally`.
4. Implementar `src/broll_factory/extractors/video.py` integrando `yt-dlp`, `scenedetect` e `normalize_video`.
5. Criar `tests/test_extractors.py` testando: `extract_tweet_id`, `SyndicationTweetProvider` (200 OK e 404/403 com `httpx.MockTransport`), `TwitterApiIoProvider` sem chave lançando `ProviderNotConfiguredError`, `resolve_tweet_provider` no modo `auto` sem chave escolhendo `SyndicationTweetProvider`, `ManualTweetProvider`, validação de esquema em `capture_website`, `download_video_section` (validação `start_sec >= end_sec` e comando gerado via mock) e `slice_video_into_brolls` em vídeo sintético real de 10 segundos com 2 cortes de cor.

**Edge Cases e Erros Previstos:**

* URL de tweet inválida ou sem ID numérico → lançar `ValueError`.
* `SyndicationTweetProvider` recebe 403/404 ou JSON incompleto → lançar `TweetExtractionError` sugerindo fallback manual JSON.
* `TwitterApiIoProvider` instanciado sem chave → lançar `ProviderNotConfiguredError`.
* `capture_website` com URL `file://` ou timeout de página → lançar `ValueError` / `WebCaptureError` fechando browser.
* `download_video_section` com `start_sec >= end_sec` ou erro do `yt-dlp` → lançar `ValueError` / `VideoExtractionError` com `stderr`.
* `slice_video_into_brolls` com `min_sec <= 0` ou `min_sec > max_sec` → lançar `ValueError`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_extractors.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e todos os testes de `tests/test_extractors.py` aprovados sem acesso à internet.

## Fase 5: Indexação Semântica Local (SigLIP), Busca Anti-Repetição e Orquestrador de Ingestão [P1]

### TL;DR

Implementa o motor de embeddings multimodal local (SigLIP em CUDA RTX 3060 / CPU com busca cosseno vetorizada em NumPy + penalidade anti-repetição por `last_used_at`) e o roteador de ingestão unificado por URL que converte links de X, YouTube/Facebook e Sites em B-rolls normalizados no `inbox`. Validado via `pytest tests/test_search_and_ingest.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/db.py` | Usar `AssetRepository`, `AssetCreate`, `EmbeddingRow` |
| LER | `src/broll_factory/extractors/tweet.py` | Usar `resolve_tweet_provider` e `download_image_as_data_uri` |
| LER | `src/broll_factory/extractors/web.py` | Usar `capture_website` |
| LER | `src/broll_factory/extractors/video.py` | Usar `download_video_section` e `slice_video_into_brolls` |
| LER | `src/broll_factory/render/renderer.py` | Usar `render_tweet_card` e `render_site_3d` |
| CRIAR | `src/broll_factory/search/__init__.py` | Exportar embedder e buscador |
| CRIAR | `src/broll_factory/search/embedder.py` | `Embedder(Protocol)`, `SiglipEmbedder`, `SemanticSearchEngine` com ranking anti-repetição |
| CRIAR | `src/broll_factory/pipeline/__init__.py` | Exportar orquestrador de ingestão |
| CRIAR | `src/broll_factory/pipeline/ingest.py` | `classify_url`, `IngestPipeline` (Tweet, Site 3D, Ken Burns, Vídeo/Entidade) e indexação automática |
| CRIAR | `tests/test_search_and_ingest.py` | Testes de ranking semântico, penalidade `last_used_at`, roteamento de URLs e ingestão end-to-end com `FakeEmbedder` |

**Contratos e Invariantes:**

* `Embedder(Protocol)` em `src/broll_factory/search/embedder.py`:
* `model_id: str`
* `def embed_image(self, image_path: Path) -> np.ndarray:` (vetor 1D `float32`, L2-normalizado)
* `def embed_text(self, text: str) -> np.ndarray:` (vetor 1D `float32`, L2-normalizado)


* `SiglipEmbedder`:
* Carrega `AutoProcessor` e `AutoModel` de `transformers` sob demanda (lazy load no primeiro uso, não no import) usando `device = "cuda"` se `embed_device == "auto"` e `torch.cuda.is_available()`, senão `"cpu"`.
* Se `transformers`/`torch` não estiver instalado, lança `RuntimeError` explícito orientando instalar o extra `.[ai]`.


* `SemanticSearchEngine(repo: AssetRepository, embedder: Embedder)`:
* `index_asset(asset_id: int) -> None`: lê `thumb_path` do asset, gera vetor com `embed_image` e grava `vector.astype(np.float32).tobytes()` em `embeddings`.
* `search(query: str, tags: Sequence[str] | None = None, limit: int = 10, status: AssetStatus = "approved", recency_weight: float = 0.25, cooldown_hours: float = 168.0, now: datetime | None = None) -> list[SearchHit]`:
* `cosine_sim = float(np.dot(query_vec, asset_vec))`
* Se `last_used_at is None`, `penalty = 0.0`; caso contrário `hours = max(0.0, (now - last_used_at).total_seconds() / 3600.0)` e `penalty = recency_weight * math.exp(-hours / cooldown_hours)`.
* `final_score = cosine_sim - penalty`.
* Ordena por `(-final_score, last_used_at is not None, last_used_at or datetime.min, asset_id)`.




* `classify_url(url: str) -> Literal["tweet", "video", "website"]` em `src/broll_factory/pipeline/ingest.py`:
* `x.com`, `twitter.com` com `/status/` → `"tweet"`
* `youtube.com`, `youtu.be`, `facebook.com`, `fb.watch` → `"video"`
* Qualquer outro `http://` ou `https://` válido → `"website"`
* Qualquer outra string → lança `ValueError`.


* `IngestPipeline(settings: Settings, repo: AssetRepository, embedder: Embedder | None = None)`:
* `ingest_url(url: str, extra_tags: Sequence[str] = (), alpha: bool = False, start_sec: float | None = None, end_sec: float | None = None, include_ken_burns: bool = False) -> list[AssetRecord]`
* `ingest_entity_video(url_or_path: str, entity_slug: str, max_clips: int = 30, auto_approve: bool = False) -> list[AssetRecord]`: aplica tags obrigatórias `ent:{entity_slug}`, `tipo:footage`, `uso:fullscreen`; gera thumbnail via `extract_middle_frame`, registra no DB, indexa embedding se `embedder` fornecido.
* `ingest_urls_batch(urls: Sequence[str], ...) -> BatchIngestReport`: captura falhas por URL em `report.errors` sem abortar URLs seguintes válidas, mantendo erro explícito e rastreável (nunca silenciado).



**Passos (ordem estrita):**

1. Ler os arquivos listados em `LER`.
2. Criar `src/broll_factory/search/__init__.py` e implementar `src/broll_factory/search/embedder.py` com serialização `np.frombuffer(..., dtype=np.float32)` segura e `SearchHit(BaseModel)`.
3. Criar `src/broll_factory/pipeline/__init__.py` e implementar `src/broll_factory/pipeline/ingest.py` garantindo:
* Cálculo de `sha256` antes de inserir no banco; se já existir (`get_by_sha256`), reutilizar registro existente removendo temporário duplicado.
* Adição automática de tags obrigatórias coerentes (`tipo:tweet`/`tipo:site3d`/`tipo:footage`/`tipo:kenburns`, `uso:alpha` ou `uso:fullscreen`) mescladas com `extra_tags`.
* Limpeza de arquivos temporários em `settings.tmp_dir` após mover o artefato final para `settings.media_dir`.


4. Criar `tests/test_search_and_ingest.py` com `FakeEmbedder` determinístico testando: `classify_url`, busca cosseno com filtro de tags, rebaixamento determinístico de asset recém-usado via `mark_used`, `ingest_url` para tweet/website/video (com extratores/renderizadores mockados gerando arquivos reais em `tmp_path`), deduplicação por `sha256` e relatório de erro parcial em `ingest_urls_batch`.

**Edge Cases e Erros Previstos:**

* `search` com `query` vazia ou apenas espaços → lançar `ValueError`.
* `search` quando banco não tem embeddings compatíveis com `embedder.model_id` → retornar lista vazia (não comparar vetores de dimensões ou modelos diferentes; filtrar estritamente por `model_id`).
* `ingest_entity_video` com `entity_slug` inválido (espaços/acentos) → falhar na validação `normalize_tag(f"ent:{entity_slug}")` antes de baixar vídeo.
* Asset sem `thumb_path` ou arquivo de thumbnail ausente em `index_asset` → lançar `FileNotFoundError`.
* Falha em 1 URL dentro de `ingest_urls_batch` → registrar `(url, type(exc).__name__, str(exc))` em `BatchIngestReport.errors` e continuar lote.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_search_and_ingest.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes de `tests/test_search_and_ingest.py` aprovados.

## Fase 6: API Local FastAPI, UI de Aprovação Rápida (Inbox) e Servidor MCP [P1]

### TL;DR

Expõe o banco e o pipeline via FastAPI com interface web local de aprovação rápida estilo Tinder (atalhos `A`/`D`/`T` e preview instantâneo sem áudio) e adiciona servidor MCP stdio (`search_broll`, `mark_broll_used`, `ingest_urls`, `list_entities`) para plugar diretamente em editores semi-automáticos. Validado via `pytest tests/test_api_and_mcp.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/db.py` | Assinaturas de `AssetRepository` |
| LER | `src/broll_factory/search/embedder.py` | Assinaturas de `SemanticSearchEngine` |
| LER | `src/broll_factory/pipeline/ingest.py` | Assinaturas de `IngestPipeline` |
| CRIAR | `src/broll_factory/api/__init__.py` | Exportar factory `create_app` |
| CRIAR | `src/broll_factory/api/server.py` | FastAPI app com endpoints REST, streaming de mídia com Range, static UI e binding `127.0.0.1` |
| CRIAR | `src/broll_factory/api/static/index.html` | UI autocontida de aprovação rápida (preview mudo no card/hover, atalhos `A` aprovar, `D` rejeitar/deletar, `T` tags, busca) |
| CRIAR | `src/broll_factory/mcp_server.py` | Servidor MCP stdio com tools `search_broll`, `mark_broll_used`, `ingest_urls` e `list_entities` |
| CRIAR | `tests/test_api_and_mcp.py` | Testes com `fastapi.testclient.TestClient` e chamadas diretas às funções MCP |

**Contratos e Invariantes:**

* Endpoints FastAPI em `src/broll_factory/api/server.py` (criado via `create_app(settings, repo, search_engine, pipeline)` para injeção limpa em testes):
* `GET /` → serve `src/broll_factory/api/static/index.html`
* `GET /api/health` → `{"status": "ok", "version": "0.1.0"}`
* `GET /api/assets?status=inbox&tags=ent:sam-altman&limit=50&offset=0` → `list[AssetRecord]`
* `POST /api/assets/{asset_id}/approve` → `200 AssetRecord` (`status="approved"`)
* `POST /api/assets/{asset_id}/reject` (query `delete_file: bool = False`) → `200` (marca `rejected` ou remove registro + arquivos de mídia/thumb quando `delete_file=True`)
* `PUT /api/assets/{asset_id}/tags` (body `{"tags": list[str]}`) → `200 AssetRecord` (valida taxonomia; `422`/`400` se inválida)
* `POST /api/assets/{asset_id}/mark-used` → `200 AssetRecord`
* `POST /api/search` (body `{"query": str, "tags": list[str] | None, "limit": int = 10}`) → `list[SearchHit]`
* `POST /api/ingest` (body `{"urls": list[str], "extra_tags": list[str], "alpha": bool = False}`) → `BatchIngestReport` (executa `pipeline.ingest_urls_batch` via `asyncio.to_thread` para não bloquear o event loop com Playwright sync)
* `GET /media/{asset_id}` e `GET /thumbs/{asset_id}` → `FileResponse` resolvendo caminho exclusivamente pelo `asset_id` no SQLite (impede path traversal).


* Tools MCP em `src/broll_factory/mcp_server.py` (usando `mcp.server.fastmcp.FastMCP("broll-factory")`):
* `search_broll(query: str, tags: list[str] | None = None, limit: int = 5) -> list[dict[str, object]]`: retorna apenas assets `approved` ordenados por score anti-repetição, com `id`, `file_path`, `duration_sec`, `has_alpha`, `tags`, `score`.
* `mark_broll_used(asset_id: int) -> dict[str, object]`: atualiza `last_used_at` e `use_count`.
* `ingest_urls(urls: list[str], extra_tags: list[str] | None = None, alpha: bool = False) -> dict[str, object]`: delega ao `IngestPipeline` retornando criados e erros.
* `list_entities() -> list[str]`: lista todas as tags iniciadas com `ent:` presentes no banco ordenadas alfabeticamente.



**Passos (ordem estrita):**

1. Ler os arquivos listados em `LER`.
2. Criar `src/broll_factory/api/__init__.py` e implementar `src/broll_factory/api/server.py` mapeando `AssetNotFoundError` → HTTP 404, `ValueError` → HTTP 400 e `DuplicateAssetError` → HTTP 409.
3. Criar `src/broll_factory/api/static/index.html` (zero frameworks externos/CDN) contendo:
* Fila do `inbox` com vídeo `<video muted loop playsinline>` que reproduz ao focar ou passar o mouse.
* Atalhos de teclado quando fora de `<input>`: `A` aprova item ativo e avança, `D` rejeita item ativo e avança, `Shift+D` rejeita e apaga arquivo, `T` foca editor de tags com botões rápidos para `ent:`, `tipo:`, `tema:`, `uso:`.
* Aba lateral simples para testar busca semântica e colar lista de URLs para ingestão.


4. Implementar `src/broll_factory/mcp_server.py` com funções puras testáveis por baixo dos decorators `@mcp.tool()` e função `run_mcp_server(settings: Settings | None = None) -> None`.
5. Criar `tests/test_api_and_mcp.py` cobrindo todos os endpoints HTTP (200/400/404), proteção contra path traversal (ID inexistente retorna 404), deleção de arquivo em `reject?delete_file=true`, execução das 4 tools MCP e confirmação de que `search_broll` nunca retorna assets em `inbox` ou `rejected`.

**Edge Cases e Erros Previstos:**

* `GET /media/9999` ou arquivo removido do disco → retornar HTTP 404 limpo.
* `PUT /api/assets/{id}/tags` com tag sem prefixo válido → retornar HTTP 400 com mensagem do `ValueError`.
* `POST /api/search` sem `query` ou vazia → retornar HTTP 400/422.
* Atalhos `A`/`D` pressionados na UI enquanto usuário digita no campo de tags → ignorar atalho quando `document.activeElement` é `INPUT` ou `TEXTAREA`.
* `mark_broll_used` via MCP com `asset_id` inexistente → propagar `AssetNotFoundError` de forma explícita.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_api_and_mcp.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e todos os testes de API e MCP aprovados.

## Fase 7: CLI Unificado, Auditoria de Limpeza, `repomix` e Release [P2]

### TL;DR

Adiciona a CLI unificada `broll-factory` via `argparse`, registra o console script no `pyproject.toml`, executa auditoria final de limpeza/DRY em toda a codebase, atualiza o empacotamento `repomix` e executa a release `v0.1.0`. Validado por suite completa + `repomix` + build/tag de release.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `pyproject.toml` | Verificar metadados, versão `0.1.0` e seção `[project.scripts]` |
| LER | `src/broll_factory/config.py` | Confirmar inicialização de `Settings` |
| LER | `src/broll_factory/pipeline/ingest.py` | Conectar subcomandos `ingest` e `slice-entity` |
| LER | `src/broll_factory/api/server.py` | Conectar subcomando `serve` |
| LER | `src/broll_factory/mcp_server.py` | Conectar subcomando `mcp` |
| EDITAR | `pyproject.toml` | Adicionar `[project.scripts]` com `broll-factory = "broll_factory.cli:main"` |
| CRIAR | `src/broll_factory/cli.py` | CLI `argparse` com subcomandos `init`, `ingest`, `slice-entity`, `render-tweet`, `render-site`, `search`, `serve`, `mcp` |
| CRIAR | `tests/test_cli.py` | Testes de parsing, exit codes e subcomandos (`init`, `search`, `ingest`, `render-tweet`) |
| CRIAR | `repomix.config.json` | Configuração determinística do `repomix` ignorando `.venv`, `data`, `dist`, `*.mp4`, `*.webm`, `*.db`, `__pycache__` |

**Contratos e Invariantes:**

* Entry point `main(argv: Sequence[str] | None = None) -> int` em `src/broll_factory/cli.py`:
* `broll-factory init`: cria diretórios e inicializa schema SQLite.
* `broll-factory ingest <url ...> [--tag TAG ...] [--alpha] [--ken-burns] [--no-embed]`: ingere 1 ou mais URLs; retorna exit code `0` se todas tiverem sucesso, `2` se houver erro parcial/total exibindo cada erro em `stderr`.
* `broll-factory slice-entity <url_or_path> --entity <slug> [--max-clips N] [--approve] [--no-embed]`: cria biblioteca recorrente da entidade.
* `broll-factory render-tweet --json <file.json> --out <output> [--alpha] [--duration 5.0]`: renderiza tweet offline a partir de JSON local.
* `broll-factory render-site --screenshot <img.png> --out <output> [--title ...] [--url-label ...] [--alpha] [--duration 5.0]`: renderiza Site 3D a partir de print local.
* `broll-factory search "<query>" [--tag TAG ...] [--limit 5] [--json]`: consulta busca semântica + anti-repetição.
* `broll-factory serve [--host 127.0.0.1] [--port 8765]`: sobe API FastAPI + UI de aprovação via `uvicorn`.
* `broll-factory mcp`: inicia servidor MCP em stdio.



**Passos (ordem estrita):**

1. Ler `pyproject.toml` e os módulos listados em `LER`; inspecionar se já existe `repomix.config.*`, `.github/workflows/*` ou scripts de release no repositório antes de criar ou executar comandos de release.
2. Implementar `src/broll_factory/cli.py` com funções curtas por subcomando, saída JSON opcional limpa em `stdout` e erros formatados em `stderr` com exit code diferente de 0.
3. Editar `pyproject.toml` adicionando `[project.scripts]` com `broll-factory = "broll_factory.cli:main"`.
4. Criar `tests/test_cli.py` cobrindo `init`, `render-tweet` offline via JSON, `render-site` via PNG sintético, `ingest` com erro controlado retornando exit code `2` e `--help` de todos os subcomandos.
5. Executar auditoria de limpeza e DRY em `src/` e `tests/`: remover imports não usados, código morto e arquivos temporários residuais; validar com `ruff check .`, `mypy src tests` e `pytest -q`.
6. Criar `repomix.config.json` (caso não exista) e executar `repomix` (ou `npx -y repomix` se não instalado globalmente) confirmando geração limpa do arquivo de saída sem mídia binária nem `.venv`.
7. Executar o fluxo de release do projeto:
* Inspecionar configuração git/CI do repositório.
* Gerar artefatos de distribuição com `python -m build` (verificando criação de `.whl` e `.tar.gz` em `dist/`).
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.1.0` (`git tag -a v0.1.0 -m "Release v0.1.0"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, documentar no output de validação que o build local e a tag `v0.1.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* Subcomando `ingest` chamado sem URLs ou com tag fora da taxonomia → retornar exit code `2` com erro legível em `stderr`.
* `render-tweet --json` com arquivo inexistente ou JSON inválido → retornar exit code `1` sem traceback poluído.
* `repomix` ausente no `PATH` → usar `npx -y repomix`; se `node`/`npx` também ausente, falhar explicitamente no Circuit Breaker reportando a ausência do binário.
* `dist/` contendo artefatos antigos de builds anteriores → limpar `dist/` antes de `python -m build`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && npx -y repomix && python -m build`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada, arquivo de saída do `repomix` gerado/atualizado sem arquivos de `data/` ou `.venv/`, artefatos `dist/broll_factory-0.1.0*.whl` e `.tar.gz` criados e tag de release `v0.1.0` verificada via `git tag -l v0.1.0` (quando em repositório Git).
