## TL;DR

* **Objetivo:** Completar a versão `v0.2.0` do `broll-factory` (sobre as Fases 1–7 já implementadas) adicionando diagnóstico Windows/CUDA (`doctor`), cookies e descoberta YouTube no `yt-dlp`, filtros de qualidade visual e deduplicação near-duplicate, vídeos embutidos em Tweets, renderização paralela com previews PNG e templates `headline`/`quote`, busca híbrida com `min_score` + matcher de roteiro/SRT em lote para integração com buscador multi-fonte externo (sem fallback stock interno) e manutenção do banco (`reindex`, `gc`, `backup`).
* **Plano:** 6 fases em ordem sequencial (`Fase 1` → `Fase 6`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix` atualizado + release `v0.2.0` concluída com PASS

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; criar abstrações fora do especificado; implementar integrações de stock externo (Pexels, Unsplash, Pixabay).
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Diagnóstico Windows/CUDA (`doctor`), Cookies `yt-dlp` e Descoberta YouTube [P0]

### TL;DR

Adiciona configurações operacionais Windows (`cookies_file`, `js_runtime`, `default_alpha_format`, `min_search_score`), comando de diagnóstico de ambiente `run_doctor` (FFmpeg/NVENC, alpha encoders, Chromium, PyTorch CUDA vs `nvidia-smi`, SQLite) e descoberta de URLs via `yt-dlp ytsearch`. Validado por `pytest tests/test_doctor_and_video.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/media/ffmpeg.py` | Reutilizar `require_binary` e `resolve_h264_encoder` |
| LER | `src/broll_factory/db.py` | Verificar inicialização/caminho do banco SQLite |
| EDITAR | `src/broll_factory/config.py` | Adicionar `ytdlp_cookies_file`, `ytdlp_cookies_from_browser`, `ytdlp_js_runtime`, `default_alpha_format` e `min_search_score` |
| EDITAR | `.env.example` | Documentar as novas variáveis de ambiente com valores default vazios/seguros |
| EDITAR | `src/broll_factory/extractors/video.py` | Suportar cookies/JS runtime em `download_video_section` e adicionar `search_youtube_urls` |
| CRIAR | `src/broll_factory/doctor.py` | Diagnóstico estruturado de ambiente Windows/GPU/FFmpeg/Playwright/yt-dlp/SQLite |
| CRIAR | `tests/test_doctor_and_video.py` | Testes unitários determinísticos de config, `run_doctor`, cookies `yt-dlp` e `search_youtube_urls` |
| NÃO TOCAR | `src/broll_factory/render/renderer.py` | Alterações de renderização pertencem à Fase 3 |

**Contratos e Invariantes:**

* Novos campos em `Settings` (`src/broll_factory/config.py`):
* `ytdlp_cookies_file: Path | None = None`
* `ytdlp_cookies_from_browser: str | None = None`
* `ytdlp_js_runtime: str | None = None` (ex.: `"deno"`, `"node"`)
* `default_alpha_format: Literal["mov", "webm"] = "mov"`
* `min_search_score: float = 0.22` (validado entre `0.0` e `1.0`, fail-closed com `ValueError`)
* Validação fail-closed: se `ytdlp_cookies_file` e `ytdlp_cookies_from_browser` forem ambos preenchidos simultaneamente, lançar `ValueError`.


* `src/broll_factory/doctor.py`:
* `CheckResult(BaseModel)`: `name: str`, `status: Literal["ok", "warn", "fail"]`, `detail: str`, `fix_hint: str = ""`.
* `DoctorReport(BaseModel)`: `ok: bool` (`True` somente se nenhum item tiver `status == "fail"`), `checks: list[CheckResult]`.
* `run_doctor(settings: Settings) -> DoctorReport`: executa verificações isoladas sem abortar em falha parcial:
1. `python_version`: valida Python maior ou igual a 3.11.
2. `ffmpeg_and_ffprobe`: verifica ambos no `PATH`.
3. `h264_nvenc`: testa encode real de 1 frame (`ok` se NVENC ativo, `warn` se apenas `libx264` disponível, `fail` se `settings.video_encoder == "h264_nvenc"` e indisponível).
4. `alpha_encoders`: checa `prores_ks` e `libvpx-vp9` em `ffmpeg -hide_banner -encoders`.
5. `playwright_chromium`: verifica existência do executável Chromium sem abrir janela.
6. `yt_dlp`: verifica `sys.executable -m yt_dlp --version` e, se `ytdlp_cookies_file` configurado, verifica existência/leitura do arquivo (`fail` se apontar para arquivo ausente).
7. `torch_cuda`: verifica import de `torch` e `torch.cuda.is_available()`; se `torch` ausente retorna `warn` (extra `.[ai]` não instalado); se `torch` instalado em CPU-only mas `shutil.which("nvidia-smi")` existe e retorna exit code 0, retorna `warn` com `fix_hint` instruindo instalar wheel PyTorch CUDA.
8. `sqlite_db`: se `settings.db_path` existe, executa `PRAGMA integrity_check` e valida `"ok"`; se ainda não existe, retorna `warn` orientando rodar `broll-factory init`.




* `src/broll_factory/extractors/video.py`:
* Atualizar `download_video_section` adicionando parâmetros opcionais retrocompatíveis: `cookies_file: Path | None = None`, `cookies_from_browser: str | None = None`, `js_runtime: str | None = None`.
* Se `cookies_file` fornecido e não existir em disco → lançar `FileNotFoundError` antes de invocar `yt-dlp`.
* `DiscoveredVideo(BaseModel)`: `url: str`, `title: str`, `duration_sec: float | None`, `channel: str = ""`.
* `search_youtube_urls(query: str, max_results: int = 5, min_duration_sec: float | None = 120.0, max_duration_sec: float | None = 7200.0, cookies_file: Path | None = None, js_runtime: str | None = None) -> list[DiscoveredVideo]`:
* Valida `query.strip()` não vazio e `1 <= max_results <= 25` (caso contrário `ValueError`).
* Executa `sys.executable -m yt_dlp --flat-playlist --dump-json f"ytsearch{max_results}:{query}"` (com flags de cookies/js_runtime quando configurados), parseia JSON linha a linha e filtra por `min_duration_sec`/`max_duration_sec` quando `duration` estiver presente.





**Passos (ordem estrita):**

1. Ler `src/broll_factory/config.py`, `.env.example`, `src/broll_factory/extractors/video.py`, `src/broll_factory/media/ffmpeg.py` e `src/broll_factory/db.py`.
2. Atualizar `src/broll_factory/config.py` e `.env.example` preservando compatibilidade total com testes existentes.
3. Atualizar `src/broll_factory/extractors/video.py` adicionando helper privado `_build_ytdlp_auth_args(cookies_file, cookies_from_browser, js_runtime) -> list[str]` (DRY entre `download_video_section` e `search_youtube_urls`) e implementar `search_youtube_urls`.
4. Criar `src/broll_factory/doctor.py` implementando `run_doctor` com funções curtas por check e timeouts curtos (`10s`) em subprocessos.
5. Criar `tests/test_doctor_and_video.py` testando: validações de `Settings`, `run_doctor` com mocks de subprocesso/torch (incluindo cenário GPU `nvidia-smi` + PyTorch CPU-only retornando `warn`, cookies ausente retornando `fail`), montagem de argumentos `--cookies`/`--cookies-from-browser`/`--js-runtimes` em `download_video_section` e parsing/filtro de duração em `search_youtube_urls`.

**Edge Cases e Erros Previstos:**

* `Settings(ytdlp_cookies_file=Path("a.txt"), ytdlp_cookies_from_browser="firefox")` → lançar `ValidationError`.
* `Settings(min_search_score=1.5)` ou valor negativo → lançar `ValidationError`.
* `download_video_section` com `cookies_file` inexistente → lançar `FileNotFoundError` sem executar `yt-dlp`.
* `search_youtube_urls` com `query=""` ou `max_results=0` ou `max_results=50` → lançar `ValueError`.
* Linha malformada no stdout do `yt-dlp --dump-json` → lançar `VideoExtractionError` explícito (nunca ignorar silenciosamente).

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_doctor_and_video.py tests/test_db.py tests/test_extractors.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: Filtros de Qualidade Visual, Deduplicação Near-Duplicate e Vídeos em Tweets [P1]

### TL;DR

Implementa análise pura em NumPy/Pillow de luminância, nitidez (variância Laplaciana) e dHash 64-bit para descartar clipes escuros, borrados ou repetitivos no `PySceneDetect`, adiciona detecção de near-duplicate visual via embedding na ingestão e habilita extração de vídeos nativos anexados em Tweets. Validado por `pytest tests/test_quality_and_tweet_video.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/media/ffmpeg.py` | Reutilizar `extract_middle_frame`, `normalize_video`, `probe_media` |
| LER | `src/broll_factory/db.py` | Reutilizar `load_embeddings` e `AssetRepository` |
| CRIAR | `src/broll_factory/media/quality.py` | `FrameQuality`, `evaluate_frame_quality`, `compute_dhash`, `hamming_distance`, `is_visual_duplicate` |
| EDITAR | `src/broll_factory/extractors/video.py` | Integrar filtro de qualidade e deduplicação intra-vídeo por dHash em `slice_video_into_brolls` |
| EDITAR | `src/broll_factory/extractors/tweet.py` | Adicionar `has_video: bool = False` e `video_url: str |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Passar cookies/js_runtime da config, suportar `prefer_tweet_video` e descartar near-duplicates visuais (`max_duplicate_sim`) |
| CRIAR | `tests/test_quality_and_tweet_video.py` | Testes de frame preto/branco/borrado/nítido, dHash, slicing filtrado, tweet com vídeo e bloqueio de near-duplicate |

**Contratos e Invariantes:**

* `src/broll_factory/media/quality.py` (somente `Pillow` + `numpy`, zero dependência direta de `cv2`):
* `FrameQuality(BaseModel)`: `mean_luma: float`, `sharpness: float`, `dhash: int`, `accepted: bool`, `reject_reason: str | None = None`.
* `evaluate_frame_quality(image_path: Path, min_luma: float = 18.0, max_luma: float = 240.0, min_sharpness: float = 35.0) -> FrameQuality`:
* Converte imagem para grayscale `float32` via `Image.open(image_path).convert("L")`.
* `mean_luma = float(gray.mean())`.
* `sharpness`: variância do operador Laplaciano 3x3 vetorizado em NumPy (`center * -4 + up + down + left + right` no interior `gray[1:-1, 1:-1]`).
* Rejeita com `reject_reason="too_dark"` se `mean_luma` menor que `min_luma`, `"too_bright"` se maior que `max_luma`, `"too_blurry"` se `sharpness` menor que `min_sharpness`.


* `compute_dhash(image_path: Path, hash_size: int = 8) -> int`: redimensiona para `(hash_size + 1, hash_size)` em grayscale e codifica 64 bits de comparação horizontal `col[x+1] > col[x]`.
* `hamming_distance(a: int, b: int) -> int`: `(a ^ b).bit_count()`.
* `is_visual_duplicate(candidate_hash: int, existing_hashes: Sequence[int], max_hamming: int = 6) -> bool`.


* `slice_video_into_brolls` em `src/broll_factory/extractors/video.py`:
* Novos parâmetros opcionais retrocompatíveis: `filter_quality: bool = True`, `min_luma: float = 18.0`, `max_luma: float = 240.0`, `min_sharpness: float = 35.0`, `max_dhash_distance: int = 6`.
* Para cada trecho normalizado, extrai frame central temporário, avalia qualidade e compara `dhash` contra clipes já aceitos no lote; se rejeitado ou duplicado, remove o arquivo temporário e o clipe rejeitado imediatamente (sem vazar arquivos no disco).


* `TweetData` em `src/broll_factory/extractors/tweet.py`:
* Adicionar `has_video: bool = False` e `video_url: str | None = None`.
* `SyndicationTweetProvider`: detecta `payload.get("video")` ou `mediaDetails` com `type in ("video", "animated_gif")`, selecionando variante `video/mp4` de maior `bitrate` quando presente.
* `TwitterApiIoProvider`: detecta mídia de vídeo em `extendedEntities.media` quando `type in ("video", "animated_gif")`.


* `IngestPipeline` em `src/broll_factory/pipeline/ingest.py`:
* Repassar `settings.ytdlp_cookies_file`, `settings.ytdlp_cookies_from_browser` e `settings.ytdlp_js_runtime` nas chamadas a `download_video_section`.
* Novo parâmetro em `ingest_url`: `prefer_tweet_video: bool = True` e `max_duplicate_sim: float | None = 0.95`.
* Quando URL for `"tweet"`, `tweet.has_video` for `True` e `prefer_tweet_video` for `True`: baixar vídeo do tweet via `download_video_section(url, ...)`, normalizar com tag `tipo:tweet-video`, e também gerar o card animado somente se `alpha=True` ou se explicitamente solicitado; se o download do vídeo falhar, propagar `VideoExtractionError` (nunca silenciar).
* Deduplicação visual por embedding (`_find_visual_duplicate`): quando `embedder` estiver ativo e `max_duplicate_sim is not None`, gera embedding da thumbnail candidata e compara produto escalar contra embeddings existentes do mesmo `model_id` (em `inbox` e `approved`); se maior ou igual a `max_duplicate_sim`, descarta o novo arquivo temporário e retorna o `AssetRecord` existente (evitando clones da mesma câmera).



**Passos (ordem estrita):**

1. Ler `src/broll_factory/media/ffmpeg.py`, `src/broll_factory/db.py`, `src/broll_factory/extractors/video.py`, `src/broll_factory/extractors/tweet.py` e `src/broll_factory/pipeline/ingest.py`.
2. Criar `src/broll_factory/media/quality.py` e exportar funções em `src/broll_factory/media/__init__.py` se o `__init__.py` reexportar a API pública (verificar antes de tocar; se necessário, manter import direto de `broll_factory.media.quality` sem tocar `__init__.py`).
3. Atualizar `src/broll_factory/extractors/video.py` integrando `evaluate_frame_quality` e `is_visual_duplicate` em `slice_video_into_brolls` mantendo `filter_quality=True` como padrão e garantindo que testes existentes da Fase 4 continuem passando (verificar se vídeo sintético da Fase 4 tem padrão nítido; caso use cor sólida no teste antigo, garantir compatibilidade ou ajustar parâmetros onde apropriado sem enfraquecer testes).
4. Atualizar `src/broll_factory/extractors/tweet.py` para popular `has_video` e `video_url`.
5. Atualizar `src/broll_factory/pipeline/ingest.py` com suporte a vídeo nativo de tweet, repasse de cookies/js_runtime e deduplicação por similaridade de embedding.
6. Criar `tests/test_quality_and_tweet_video.py` testando: frame totalmente preto (`too_dark`), totalmente branco (`too_bright`), gradiente suave borrado (`too_blurry`), padrão xadrez nítido (`accepted=True`), `compute_dhash`/`hamming_distance`, `slice_video_into_brolls` descartando segmento preto e segmento duplicado, parsing de tweet com vídeo e bloqueio de near-duplicate em `IngestPipeline` usando `FakeEmbedder`.

**Edge Cases e Erros Previstos:**

* Imagem menor que `3x3` px em `evaluate_frame_quality` → lançar `ValueError` antes de aplicar Laplaciano.
* `max_duplicate_sim` fora do intervalo `(0.0, 1.0]` → lançar `ValueError`.
* Clipe rejeitado por qualidade ou dHash em `slice_video_into_brolls` → deletar arquivo `.mp4` e `.png` temporário imediatamente sem deixar lixo em `output_dir`.
* Tweet com `animated_gif` ou vídeo sem variante MP4 direta → marcar `has_video=True` e deixar `download_video_section` resolver via `yt-dlp` usando a URL do tweet.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_quality_and_tweet_video.py tests/test_extractors.py tests/test_search_and_ingest.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: Renderização Paralela, Preview PNG, Presets de Câmera e Templates `headline`/`quote` [P1]

### TL;DR

Evolui o motor HTML para vídeo com geração instantânea de preview PNG (para aprovar antes de renderizar vídeo), pool paralelo isolado por processo (`ProcessPoolExecutor`), presets de movimento/ângulo nos templates existentes e 2 novos templates autocontidos (`headline_card.html` e `quote_card.html`). Validado por `pytest tests/test_templates_and_parallel.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| EDITAR | `src/broll_factory/render/templates/tweet_card.html` | Suportar `camera_preset` (`center`, `pan_left`, `pan_right`, `zoom_in`, `zoom_out`) |
| EDITAR | `src/broll_factory/render/templates/site_3d.html` | Suportar `camera_preset` (`tilt_left`, `tilt_right`, `zoom_in`, `zoom_out`) |
| CRIAR | `src/broll_factory/render/templates/headline_card.html` | Template animado de manchete/artigo com fonte, título, subtítulo, highlight e imagem opcional |
| CRIAR | `src/broll_factory/render/templates/quote_card.html` | Template animado de citação/comentário (estilo editorial ou Reddit/fórum) com autor e contexto |
| EDITAR | `src/broll_factory/render/renderer.py` | Adicionar `HeadlineCardPayload`, `QuoteCardPayload`, `render_headline_card`, `render_quote_card`, `render_preview_png` e `render_batch_parallel` |
| CRIAR | `tests/test_templates_and_parallel.py` | Testes de preview PNG, novos templates (MP4 e MOV/WebM alpha), escape XSS e execução paralela |
| NÃO TOCAR | `src/broll_factory/media/ffmpeg.py` | Já suporta `webm` e `mov` alpha |

**Contratos e Invariantes:**

* Presets determinísticos de câmera:
* `TweetCameraPreset = Literal["center", "pan_left", "pan_right", "zoom_in", "zoom_out"]` (default `"zoom_in"`).
* `SiteCameraPreset = Literal["tilt_left", "tilt_right", "zoom_in", "zoom_out"]` (default `"tilt_left"`).
* Todos os templates continuam 100% offline (zero CDN, zero fontes externas, zero `innerHTML` com input do usuário) e implementam `window.__initTemplate(payload)` e `window.__renderFrame(frameIndex, totalFrames)`.


* Novos payloads em `src/broll_factory/render/renderer.py`:
* `HeadlineCardPayload(BaseModel)`: `source_name: str`, `headline: str`, `subtitle: str = ""`, `published_at: str = ""`, `highlight_phrase: str | None = None`, `image_data_uri: str | None = None`, `theme: Literal["dark", "light"] = "dark"`, `camera_preset: TweetCameraPreset = "zoom_in"`, `alpha: bool = False`.
* `QuoteCardPayload(BaseModel)`: `quote: str`, `author: str`, `context: str = ""`, `source_label: str = ""`, `highlight_phrase: str | None = None`, `theme: Literal["dark", "light"] = "dark"`, `camera_preset: TweetCameraPreset = "zoom_in"`, `alpha: bool = False`.
* Adicionar campo opcional retrocompatível `camera_preset` em `TweetCardPayload` e `Site3DPayload`.


* Novas funções em `src/broll_factory/render/renderer.py`:
* `render_preview_png(template_path: Path, payload: dict[str, object], output_png: Path, width: int = 1920, height: int = 1080, sample_t: float = 0.5, alpha: bool = False) -> Path`: abre Playwright, executa `__initTemplate(payload)`, chama `__renderFrame(int(sample_t * 100), 101)` e salva PNG único (custo ~0.3s–1s em vez de renderizar 150 frames).
* `render_headline_card(payload: HeadlineCardPayload, output_path: Path, options: RenderOptions | None = None) -> MediaInfo`
* `render_quote_card(payload: QuoteCardPayload, output_path: Path, options: RenderOptions | None = None) -> MediaInfo`
* `RenderJob(BaseModel)`: `job_id: str`, `template_path: Path`, `payload: dict[str, object]`, `output_path: Path`, `options: RenderOptions`.
* `RenderJobResult(BaseModel)`: `job_id: str`, `output_path: Path`, `info: MediaInfo | None = None`, `error: str | None = None`.
* `render_batch_parallel(jobs: Sequence[RenderJob], max_workers: int = 2) -> list[RenderJobResult]`:
* Valida `1 <= max_workers <= 4` (`ValueError` fora da faixa).
* Se `max_workers == 1` ou `len(jobs) <= 1`, executa sequencialmente no processo atual; caso contrário, usa `concurrent.futures.ProcessPoolExecutor(max_workers=max_workers)` com função top-level picklable `_run_render_job(job_json: str) -> str` (compatível com `spawn` no Windows e isolamento completo de RAM do Chromium).
* Captura falhas por job em `RenderJobResult.error` sem derrubar os demais jobs do lote, preservando ordem original dos `jobs`.





**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/renderer.py`, `src/broll_factory/render/templates/tweet_card.html` e `src/broll_factory/render/templates/site_3d.html`.
2. Atualizar `tweet_card.html` e `site_3d.html` para respeitar `payload.camera_preset` mantendo comportamento padrão anterior quando ausente.
3. Criar `src/broll_factory/render/templates/headline_card.html` e `src/broll_factory/render/templates/quote_card.html` seguindo estritamente construção segura via DOM (`createTextNode`) e suporte completo a `alpha: true/false` e `highlight_phrase`.
4. Atualizar `src/broll_factory/render/renderer.py` adicionando os novos payloads, `render_preview_png`, `render_headline_card`, `render_quote_card` e `render_batch_parallel` (atualizando também `src/broll_factory/render/__init__.py` somente se reexportar símbolos individuais — ler primeiro se necessário, mas priorizar manter os novos símbolos em `renderer.py` e atualizar `__init__.py` apenas se for parte do contrato já existente).
5. Criar `tests/test_templates_and_parallel.py` testando: `render_preview_png` gerando PNG válido `1920x1080`, `render_headline_card` e `render_quote_card` (10 frames), escape de `<script>` nos dois templates novos, `render_batch_parallel` com 2 jobs (1 válido + 1 inválido comprovando isolamento de erro) e rejeição de `max_workers=0` ou `max_workers=5`.

**Edge Cases e Erros Previstos:**

* `sample_t` fora de `[0.0, 1.0]` em `render_preview_png` → lançar `ValueError`.
* `max_workers` menor que `1` ou maior que `4` em `render_batch_parallel` → lançar `ValueError`.
* Job com `template_path` inexistente dentro de `render_batch_parallel` → retornar `RenderJobResult(error=...)` para esse job sem abortar os outros.
* Input com HTML/JS malicioso em `headline`, `quote` ou `author` → renderizar como texto literal sem execução.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_templates_and_parallel.py tests/test_renderer.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 4: Busca Híbrida (`min_score` + `prefer_tags`) e Matcher de Roteiro/SRT em Lote [P1]

### TL;DR

Atualiza `SemanticSearchEngine` com limiar mínimo `min_score` (para o buscador multi-fonte externo saber exatamente quando o banco local não tem match) e boost suave por `prefer_tags`, e implementa `pipeline/matcher.py` para ler `.srt` ou lista de cenas e gerar um plano determinístico de B-rolls sem repetição intra-vídeo + lista explícita de lacunas (`gaps`). Validado por `pytest tests/test_matcher.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/db.py` | Conferir `AssetRecord`, `EmbeddingRow` e `normalize_tag` |
| LER | `src/broll_factory/config.py` | Conferir `min_search_score` |
| EDITAR | `src/broll_factory/search/embedder.py` | Adicionar `min_score`, `prefer_tags` e `tag_boost` em `SemanticSearchEngine.search` |
| CRIAR | `src/broll_factory/pipeline/matcher.py` | Parser `.srt`, agrupador de janelas (`2s`–`8s`), matcher sequencial com anti-repetição intra-vídeo e `MatchPlan` |
| EDITAR | `src/broll_factory/pipeline/__init__.py` | Exportar `ScriptCue`, `MatchedSlot`, `GapSlot`, `MatchPlan`, `parse_srt`, `build_cues_from_srt`, `match_cues` |
| CRIAR | `tests/test_matcher.py` | Testes de busca híbrida (`min_score`, `prefer_tags`), parser `.srt` com BOM, janelamento e anti-repetição intra-vídeo |
| NÃO TOCAR | `src/broll_factory/api/server.py` | Integração HTTP e MCP acontece na Fase 5 |

**Contratos e Invariantes:**

* `SemanticSearchEngine.search` em `src/broll_factory/search/embedder.py`:
* Novos parâmetros opcionais retrocompatíveis: `prefer_tags: Sequence[str] | None = None`, `tag_boost: float = 0.12`, `min_score: float = 0.0`, `virtual_used_at: Mapping[int, datetime] | None = None`.
* Validações fail-closed: `prefer_tags` passa por `normalize_tag`; `tag_boost` deve estar em `[0.0, 0.5]`; `min_score` deve estar em `[-1.0, 1.0]`.
* Cálculo determinístico:
* `base_sim = float(np.dot(query_vec, asset_vec))`
* Se `base_sim` menor que `min_score` → descartar candidato antes do boost (evita que um match irrelevante passe apenas por causa de tag).
* `boost`: se `prefer_tags` fornecido, `matched_ratio = len(preferred_set & asset_tags_set) / len(preferred_set)`, `boost = tag_boost * matched_ratio`; senão `0.0`.
* `effective_last_used`: o mais recente entre `asset.last_used_at` e `virtual_used_at.get(asset.id)`.
* `final_score = base_sim + boost - penalty`.


* Adicionar `base_similarity: float` em `SearchHit` (com default `0.0` ou preenchido sempre) preservando campos existentes.


* `src/broll_factory/pipeline/matcher.py`:
* `ScriptCue(BaseModel)`: `index: int`, `start_sec: float`, `end_sec: float`, `text: str`, `required_tags: list[str] = Field(default_factory=list)`, `prefer_tags: list[str] = Field(default_factory=list)`. Validado `0.0 <= start_sec < end_sec` e `text.strip()` não vazio.
* `MatchedSlot(BaseModel)`: `cue_index: int`, `start_sec: float`, `end_sec: float`, `query: str`, `asset_id: int`, `file_path: str`, `duration_sec: float`, `has_alpha: bool`, `tags: list[str]`, `score: float`, `base_similarity: float`.
* `GapSlot(BaseModel)`: `cue_index: int`, `start_sec: float`, `end_sec: float`, `query: str`, `reason: Literal["no_match_above_threshold", "no_candidates"]`, `best_similarity: float | None = None`.
* `MatchPlan(BaseModel)`: `total_cues: int`, `matched_count: int`, `gap_count: int`, `coverage_ratio: float`, `matched: list[MatchedSlot]`, `gaps: list[GapSlot]`.
* `parse_srt(content: str) -> list[ScriptCue]`: suporta `\r\n`, `\n`, BOM UTF-8, separador `,` ou `.` nos milissegundos, remove tags HTML simples de legenda (`<i>`, `<b>`) e lança `ValueError` se nenhum bloco válido for encontrado.
* `group_cues_into_windows(cues: Sequence[ScriptCue], min_window_sec: float = 2.0, max_window_sec: float = 8.0) -> list[ScriptCue]`: agrupa legendas curtas consecutivas até atingir janela entre `min_window_sec` e `max_window_sec` concatenando textos com espaço, sem ultrapassar `max_window_sec` (exceto quando uma única legenda já for maior que `max_window_sec`).
* `match_cues(cues: Sequence[ScriptCue], search_engine: SemanticSearchEngine, min_score: float = 0.22, allow_intra_video_reuse: bool = False, now: datetime | None = None) -> MatchPlan`:
* Mantém `used_in_video: dict[int, datetime]` e `used_ids: set[int]`.
* Para cada cue, busca candidatos via `search_engine.search(..., tags=cue.required_tags or None, prefer_tags=cue.prefer_tags or None, min_score=min_score, limit=max(10, len(used_ids) + 5), virtual_used_at=used_in_video, now=now)`.
* Se `allow_intra_video_reuse is False`, escolhe o primeiro candidato cujo `asset_id` ainda não esteja em `used_ids`; se todos já foram usados ou lista vazia, registra em `gaps`.
* Se encontrado, adiciona em `matched` e marca `used_in_video[asset_id] = ref_now` + `used_ids.add(asset_id)` (não grava `mark_used` no banco durante planejamento; gravação ocorre apenas quando o consumidor confirmar uso).





**Passos (ordem estrita):**

1. Ler `src/broll_factory/search/embedder.py`, `src/broll_factory/db.py`, `src/broll_factory/config.py` e `src/broll_factory/pipeline/__init__.py`.
2. Atualizar `src/broll_factory/search/embedder.py` com `min_score`, `prefer_tags`, `tag_boost`, `virtual_used_at` e `base_similarity`.
3. Criar `src/broll_factory/pipeline/matcher.py` e atualizar `src/broll_factory/pipeline/__init__.py`.
4. Criar `tests/test_matcher.py` cobrindo: descarte de candidato abaixo de `min_score` mesmo com `prefer_tags` batendo, boost correto de `prefer_tags` quando acima de `min_score`, parsing de `.srt` (UTF-8 BOM, CRLF, múltiplas linhas, erro em SRT vazio/inválido), `group_cues_into_windows`, anti-repetição intra-vídeo em `match_cues` com 2 cues iguais (1 match + 1 gap quando há apenas 1 asset compatível e `allow_intra_video_reuse=False`) e cálculo exato de `coverage_ratio`.

**Edge Cases e Erros Previstos:**

* `parse_srt` com conteúdo vazio ou timestamps inválidos (`end <= start`) → lançar `ValueError`.
* `group_cues_into_windows` com `min_window_sec <= 0` ou `min_window_sec > max_window_sec` → lançar `ValueError`.
* `match_cues` com lista vazia `[]` → retornar `MatchPlan(total_cues=0, matched_count=0, gap_count=0, coverage_ratio=0.0, matched=[], gaps=[])`.
* `prefer_tags` contendo tag sem prefixo válido → lançar `ValueError` via `normalize_tag`.


**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_matcher.py tests/test_search_and_ingest.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 5: Novos Endpoints FastAPI, Fluxo Manual/Preview na UI e Atualização do MCP [P1]

### TL;DR

Expõe na API REST e no servidor MCP a busca híbrida (`min_score`, `prefer_tags`), o matcher de roteiro/SRT em lote (`match_script_brolls`), o diagnóstico `doctor`, geração de preview PNG antes do render e ingestão manual de tweet/screenshot na UI web. Validado por `pytest tests/test_api_mcp_v2.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/__init__.py` | Importar `__version__` dinamicamente em `/api/health` |
| LER | `src/broll_factory/pipeline/matcher.py` | Integrar `parse_srt`, `group_cues_into_windows` e `match_cues` |
| LER | `src/broll_factory/render/renderer.py` | Integrar `render_preview_png`, `render_tweet_card`, `render_headline_card`, `render_quote_card` |
| LER | `src/broll_factory/doctor.py` | Integrar `run_doctor` em `/api/doctor` |
| EDITAR | `src/broll_factory/api/server.py` | Atualizar `/api/health` e `/api/search`; adicionar `/api/doctor`, `/api/match-script`, `/api/preview/tweet`, `/api/ingest/manual-tweet` e `/api/ingest/headline` |
| EDITAR | `src/broll_factory/api/static/index.html` | Adicionar painel rápido de criação manual de Tweet/Headline com botão de Preview PNG antes de renderizar vídeo |
| EDITAR | `src/broll_factory/mcp_server.py` | Atualizar `search_broll` (`min_score`, `prefer_tags`) e adicionar tool `match_script_brolls` |
| CRIAR | `tests/test_api_mcp_v2.py` | Testes HTTP e MCP para todos os novos endpoints, validações e retornos de gaps |

**Contratos e Invariantes:**

* Atualizações em `src/broll_factory/api/server.py`:
* `GET /api/health` → `{"status": "ok", "version": __version__}`.
* `GET /api/doctor` → `DoctorReport` (executado via `asyncio.to_thread`).
* `POST /api/search`: adicionar campos opcionais retrocompatíveis `prefer_tags: list[str] | None = None`, `min_score: float | None = None` (quando `None`, usar `settings.min_search_score`).
* `POST /api/match-script` (body: `srt_content: str | None = None`, `cues: list[ScriptCue] | None = None`, `min_score: float | None = None`, `min_window_sec: float = 2.0`, `max_window_sec: float = 8.0`, `allow_intra_video_reuse: bool = False`):
* Exige exatamente um entre `srt_content` ou `cues` (se ambos ausentes ou ambos preenchidos → HTTP `400`).
* Retorna `MatchPlan`.


* `POST /api/preview/tweet` (body: `TweetCardPayload`) → gera PNG temporário via `render_preview_png` (em `asyncio.to_thread`), retorna `Response(content=png_bytes, media_type="image/png")` e remove arquivo temporário imediatamente em `finally`.
* `POST /api/ingest/manual-tweet` (body: `payload: TweetCardPayload`, `extra_tags: list[str] = []`, `duration_sec: float = 5.0`) → renderiza vídeo do tweet (usando `settings.default_alpha_format` quando `payload.alpha=True`), registra no `AssetRepository` (`inbox`, tags `tipo:tweet`, `uso:alpha`/`uso:fullscreen` + `extra_tags`), extrai thumbnail, indexa embedding se `embedder` disponível e retorna `201 AssetRecord`.
* `POST /api/ingest/headline` (body: `payload: HeadlineCardPayload`, `extra_tags: list[str] = []`, `duration_sec: float = 5.0`) → mesmo fluxo com tag `tipo:headline`.


* Atualizações em `src/broll_factory/mcp_server.py`:
* `search_broll(query: str, tags: list[str] | None = None, prefer_tags: list[str] | None = None, min_score: float | None = None, limit: int = 5) -> list[dict[str, object]]`: retorna lista vazia quando nada atingir `min_score` (contrato limpo para o orquestrador multi-fonte acionar outros bancos automaticamente).
* `match_script_brolls(srt_content: str, min_score: float | None = None, min_window_sec: float = 2.0, max_window_sec: float = 8.0, allow_intra_video_reuse: bool = False) -> dict[str, object]`: retorna `MatchPlan.model_dump(mode="json")`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/__init__.py`, `src/broll_factory/pipeline/matcher.py`, `src/broll_factory/render/renderer.py`, `src/broll_factory/doctor.py`, `src/broll_factory/api/server.py`, `src/broll_factory/api/static/index.html` e `src/broll_factory/mcp_server.py`.
2. Atualizar `src/broll_factory/api/server.py` mantendo os contratos existentes da Fase 6 intactos e usando `asyncio.to_thread` em toda operação síncrona de Playwright/FFmpeg.
3. Atualizar `src/broll_factory/api/static/index.html` adicionando aba/seção "Criar Manual (Tweet / Headline)" com campos de autor/handle/texto/highlight/tags, botão "Preview PNG" (renderiza imagem via `/api/preview/tweet` em `<img>` antes de gastar tempo no vídeo) e botão "Gerar B-roll" (chama `/api/ingest/manual-tweet` e recarrega fila do Inbox). Manter regra de ignorar atalhos `A`/`D`/`T` quando o foco estiver em `INPUT`, `TEXTAREA` ou `SELECT`.
4. Atualizar `src/broll_factory/mcp_server.py` com as funções puras testáveis e decorators `@mcp.tool()`.
5. Criar `tests/test_api_mcp_v2.py` cobrindo `/api/doctor`, `/api/search` com `min_score` e `prefer_tags`, `/api/match-script` (via `srt_content`, via `cues` e erro 400 quando ambos ou nenhum), `/api/preview/tweet`, `/api/ingest/manual-tweet`, `/api/ingest/headline`, e tools MCP `search_broll` (incluindo retorno `[]` abaixo de `min_score`) e `match_script_brolls`.

**Edge Cases e Erros Previstos:**

* `POST /api/match-script` com `srt_content` e `cues` ambos preenchidos ou ambos `None` → HTTP `400`.
* `POST /api/match-script` com SRT inválido → HTTP `400` com detalhe legível.
* `POST /api/ingest/manual-tweet` com `extra_tags` fora da taxonomia → HTTP `400` antes de disparar renderização Playwright.
* `POST /api/preview/tweet` falhando no render → HTTP `500`/`400` limpando arquivo temporário em `finally`.
* MCP `search_broll` quando nenhum asset atinge `min_score` → retornar `[]` (sem erro, permitindo fallback externo).

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_api_mcp_v2.py tests/test_api_and_mcp.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 6: Manutenção do Banco (`reindex`, `gc`, `backup`), CLI v0.2.0, `repomix` e Release [P2]

### TL;DR

Implementa utilitários de manutenção do banco (`reindex_embeddings`, `garbage_collect`, `backup_database`), expõe todos os novos comandos na CLI (`doctor`, `discover`, `match-script`, `render-headline`, `render-quote`, `reindex`, `gc`, `backup`), promove a versão para `0.2.0`, executa auditoria final, atualiza `repomix` e conclui a release `v0.2.0`. Validado pela suíte completa + `repomix` + build/tag.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/db.py` | Conferir métodos de listagem/deleção e acesso ao arquivo SQLite |
| LER | `src/broll_factory/search/embedder.py` | Conferir `SemanticSearchEngine.index_asset` e `model_id` |
| LER | `src/broll_factory/doctor.py` | Conectar subcomando `doctor` |
| LER | `src/broll_factory/extractors/video.py` | Conectar subcomando `discover` |
| LER | `src/broll_factory/pipeline/matcher.py` | Conectar subcomando `match-script` |
| LER | `repomix.config.json` | Confirmar exclusões antes de executar `repomix` |
| CRIAR | `src/broll_factory/pipeline/maintenance.py` | `reindex_embeddings`, `garbage_collect` (`dry_run`) e `backup_database` (online SQLite backup) |
| EDITAR | `src/broll_factory/cli.py` | Adicionar subcomandos `doctor`, `discover`, `match-script`, `render-headline`, `render-quote`, `reindex`, `gc` e `backup` |
| EDITAR | `pyproject.toml` | Atualizar versão de `0.1.0` para `0.2.0` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.2.0"` |
| CRIAR | `tests/test_maintenance_and_cli_v2.py` | Testes de `reindex`, `gc` (dry-run e real), `backup` e novos subcomandos CLI |

**Contratos e Invariantes:**

* `src/broll_factory/pipeline/maintenance.py`:
* `ReindexReport(BaseModel)`: `indexed: int`, `skipped: int`, `errors: list[tuple[int, str]]`.
* `reindex_embeddings(repo: AssetRepository, search_engine: SemanticSearchEngine, force: bool = False) -> ReindexReport`: reindexa todos os assets com `status in ("inbox", "approved")` cujo embedding esteja ausente ou com `model_id != search_engine.embedder.model_id` (ou todos quando `force=True`); registra erros por `asset_id` sem abortar o lote.
* `GcReport(BaseModel)`: `dry_run: bool`, `orphan_db_rows: list[int]`, `orphan_media_files: list[str]`, `orphan_thumb_files: list[str]`, `tmp_files_removed: int`.
* `garbage_collect(settings: Settings, repo: AssetRepository, dry_run: bool = True) -> GcReport`: identifica registros cujo `file_path` não existe no disco, arquivos em `media_dir`/`thumb_dir` não referenciados no banco e resíduos em `tmp_dir`; somente remove quando `dry_run=False`.
* `backup_database(db_path: Path, dest_path: Path) -> Path`: valida `db_path.exists()` e `dest_path.resolve() != db_path.resolve()`, cria diretórios pais se necessário e executa `sqlite3.Connection.backup` fechando ambas conexões em `closing(...)`.


* Novos subcomandos em `src/broll_factory/cli.py`:
* `broll-factory doctor [--json]` (exit code `0` se `report.ok`, `1` se houver algum check `fail`).
* `broll-factory discover "<query>" [--max-results 5] [--min-sec 120] [--max-sec 7200] [--json]`.
* `broll-factory match-script --srt <file.srt> [--min-score 0.22] [--min-window 2.0] [--max-window 8.0] [--allow-reuse] [--out <plan.json>]`.
* `broll-factory render-headline --json <file.json> --out <output> [--alpha] [--duration 5.0]`.
* `broll-factory render-quote --json <file.json> --out <output> [--alpha] [--duration 5.0]`.
* `broll-factory reindex [--force]`.
* `broll-factory gc [--apply]` (default seguro é `dry_run=True`; somente apaga quando `--apply` for passado).
* `broll-factory backup --out <backup.db>`.
* Atualizar `broll-factory search` para aceitar `--prefer-tag TAG` (repetível) e `--min-score FLOAT`.



**Passos (ordem estrita):**

1. Ler todos os arquivos listados em `LER` e `EDITAR`, além de inspecionar `.github/workflows/*` ou scripts de release existentes no repositório antes de rodar o fluxo de release.
2. Criar `src/broll_factory/pipeline/maintenance.py`.
3. Atualizar `src/broll_factory/cli.py`, `pyproject.toml` (`version = "0.2.0"`) e `src/broll_factory/__init__.py` (`__version__ = "0.2.0"`).
4. Criar `tests/test_maintenance_and_cli_v2.py` cobrindo `reindex_embeddings` (incremental e `force=True`), `garbage_collect` (`dry_run=True` preservando arquivos e `dry_run=False` limpando órfãos), `backup_database` (verificando integridade do backup e bloqueio de destino igual à origem) e subcomandos CLI (`doctor --json`, `match-script`, `render-headline`, `render-quote`, `gc`, `backup`).
5. Executar auditoria final de limpeza/DRY em `src/` e `tests/` (sem código morto, imports não usados ou arquivos temporários), rodar a suíte completa `ruff check . && mypy src tests && pytest -q`.
6. Executar `repomix` (ou `npx -y repomix` se não estiver no `PATH`) validando que `repomix.config.json` exclui `.venv`, `data`, `dist`, `*.db`, `*.mp4`, `*.webm`, `*.mov`.
7. Executar o fluxo de release `v0.2.0`:
* Limpar artefatos antigos de `dist/` e rodar `python -m build`, confirmando geração de `dist/broll_factory-0.2.0-py3-none-any.whl` e `dist/broll_factory-0.2.0.tar.gz`.
* Se o repositório Git estiver configurado e limpo após commit da release, criar tag anotada `v0.2.0` (`git tag -a v0.2.0 -m "Release v0.2.0"`). Se houver script/workflow de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, registrar que build local e tag `v0.2.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* `backup_database` com `dest_path` apontando para o mesmo arquivo que `db_path` → lançar `ValueError` antes de abrir destino.
* `garbage_collect` sem `--apply` na CLI → nunca deletar registros nem arquivos (somente reportar).
* `match-script --srt` com arquivo inexistente → retornar exit code `1` com mensagem limpa em `stderr`.
* `doctor` com check em `fail` → imprimir relatório completo e retornar exit code `1`.
* `repomix` ou `npx` indisponível → parar no Circuit Breaker reportando a ausência do binário.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && npx -y repomix && python -m build`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada, arquivo do `repomix` atualizado sem mídia binária nem `.venv`, artefatos `dist/broll_factory-0.2.0*.whl` e `.tar.gz` criados e tag `v0.2.0` confirmada via `git tag -l v0.2.0` (quando em repositório Git). 
