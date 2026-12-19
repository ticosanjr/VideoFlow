## TL;DR

* **Objetivo:** Evoluir o `broll-factory` (`v0.4.0` → `v0.5.0`) corrigindo as limitações identificadas (acervo/galeria paginada com edição de metadados e tags em lote, fluxo de descoberta YouTube e fatiamento de entidades na UI, segurança opcional por token/CORS para uso em LAN/Docker) e adicionando suporte completo a **Música de Fundo (BGM)** custo 0 (normalização `-24 LUFS` FLAC, detecção de BPM em NumPy, 4 beds procedurais loopáveis, busca semântica/lexical, pareamento no `MatchPlan` e faixa `lane="-2"` `role="music"` no FCPXML 1.9), com interface web modular e elegante (`index.html` + `styles.css` + `app.js`).
* **Plano:** 6 fases em ordem sequencial (`Fase 1` → `Fase 6`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix` atualizado + release `v0.5.0` concluída com PASS

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; criar abstrações fora do especificado; implementar integrações de stock externo.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Schema de Música/Metadados no SQLite, Configurações LAN/BGM, Normalizador BGM e Sintetizador Procedural [P0]

### TL;DR

Estende `Settings` (diretório e loudness de música, `api_token` e `cors_origins`) e `AssetRepository` (`media_type="music"`, colunas `bpm`/`musical_key`, prefixos `music:`/`mood:`, `update_metadata`, `batch_update_tags`, `get_stats` e ordenação em `list_assets`), implementa `normalize_music` (FLAC `-24 LUFS`) + `estimate_bpm` em NumPy e cria 4 beds musicais loopáveis em `media/music_synth.py`. Validado por `pytest tests/test_music_audio_and_db.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/media/ffmpeg.py` | Reutilizar `run_ffmpeg`, `remove_partial`, `require_binary` |
| EDITAR | `src/broll_factory/config.py` | Adicionar `music_dir`, `music_target_lufs`, `music_true_peak_db`, `music_max_duration_sec`, `api_token` e `cors_origins` |
| EDITAR | `.env.example` | Documentar variáveis de música, `API_TOKEN` e `CORS_ORIGINS` |
| EDITAR | `src/broll_factory/db.py` | Expandir `MediaType` e `ALLOWED_TAG_PREFIXES`, migrar `bpm`/`musical_key`, adicionar `update_metadata`, `batch_update_tags`, `get_stats` e ordenação/busca em `list_assets` |
| EDITAR | `src/broll_factory/media/audio.py` | Adicionar `normalize_music` (FLAC 48kHz estéreo `-24 LUFS`) e `estimate_bpm` (autocorrelação de envelope em NumPy) |
| CRIAR | `src/broll_factory/media/music_synth.py` | Sintetizador procedural offline de 4 trilhas/beds loopáveis (`tech-pulse`, `calm-ambient`, `dark-tension`, `upbeat-minimal`) |
| CRIAR | `tests/test_music_audio_and_db.py` | Testes de migração `v0.4.0` → `v0.5.0`, `update_metadata`, `batch_update_tags`, `get_stats`, `normalize_music`, `estimate_bpm` e síntese dos 4 beds |
| NÃO TOCAR | `src/broll_factory/api/server.py` | Endpoints HTTP e autenticação pertencem à Fase 3 |

**Contratos e Invariantes:**

* Novos campos em `Settings` (`src/broll_factory/config.py`):
* `music_dir: Path | None = None` (default `data_dir / "music"`, criado em `ensure_dirs()`)
* `music_target_lufs: float = -24.0` (validado em `[-36.0, -12.0]`, fail-closed com `ValueError`)
* `music_true_peak_db: float = -2.0` (validado em `[-6.0, 0.0]`, fail-closed com `ValueError`)
* `music_max_duration_sec: float = 600.0` (validado `> 0.0`)
* `api_token: str | None = None` (string vazia ou só espaços normalizada para `None`)
* `cors_origins: str = ""` (lista separada por vírgula; helper `parsed_cors_origins() -> list[str]` retorna origens limpas não vazias)


* Atualizações em `src/broll_factory/db.py`:
* `ALLOWED_TAG_PREFIXES = ("ent", "tipo", "tema", "uso", "sfx", "music", "mood")`.
* `MediaType = Literal["video", "sfx", "music"]`.
* `AssetSortBy = Literal["newest", "oldest", "least_used", "most_used", "duration_asc", "duration_desc", "bpm_asc", "bpm_desc"]`.
* Migração idempotente em `init_schema()`: adicionar colunas ausentes em `assets`:
* `bpm REAL`
* `musical_key TEXT NOT NULL DEFAULT ''`


* Novos campos opcionais retrocompatíveis em `AssetCreate` e `AssetRecord`: `bpm: float | None = None` (se não `None`, validado em `[30.0, 300.0]`), `musical_key: str = ""`.
* `list_assets(..., search_text: str | None = None, sort_by: AssetSortBy = "newest", min_bpm: float | None = None, max_bpm: float | None = None)`: filtros retrocompatíveis usando mapeamento fixo `dict[AssetSortBy, str]` (nunca interpolar input do usuário em `ORDER BY`).
* `count_assets(status: AssetStatus | None = None, media_type: MediaType | None = None, tags: Sequence[str] | None = None, search_text: str | None = None) -> int`: permite paginação real na galeria.
* `update_metadata(asset_id: int, *, title: str | None = None, description: str | None = None, bpm: float | None = None, musical_key: str | None = None) -> AssetRecord`: atualiza somente campos informados (não `None`); lança `AssetNotFoundError` se ausente e `ValueError` se `bpm` fora de `[30.0, 300.0]`.
* `batch_update_tags(asset_ids: Sequence[int], add_tags: Sequence[str] = (), remove_tags: Sequence[str] = ()) -> dict[str, list[int]]`: valida todas as tags via `normalize_tag` antes de abrir transação; aplica adições/remoções em lote retornando `{"updated": [...], "missing": [...]}`.
* `LibraryStats(BaseModel)`: `total_assets: int`, `by_media_type: dict[str, int]`, `by_status: dict[str, int]`, `top_entities: list[tuple[str, int]]`, `top_moods: list[tuple[str, int]]`, `top_sfx_tags: list[tuple[str, int]]`.
* `get_stats(top_n: int = 15) -> LibraryStats`.


* `src/broll_factory/media/audio.py`:
* `normalize_music(input_path: Path, output_path: Path, target_lufs: float = -24.0, true_peak_db: float = -2.0, sample_rate: int = 48000, max_duration_sec: float = 600.0) -> AudioInfo`:
* Normaliza para FLAC lossless estéreo 48kHz (`-ac 2 -ar {sample_rate} -c:a flac`), sem `silenceremove` (preserva intros/outros musicais), usando passada única `loudnorm=I={target_lufs:g}:TP={true_peak_db:g}:LRA=11:print_format=json`, extraindo `output_i`/`output_tp` do `stderr` e `duration_sec` via `probe_audio`.


* `estimate_bpm(audio_path: Path, min_bpm: float = 60.0, max_bpm: float = 180.0) -> float | None`:
* Decodifica até os primeiros 45 segundos em mono 8000Hz `f32le` via pipe `ffmpeg` (evita carregar arquivo inteiro em RAM), calcula envelope de energia em janelas de 20ms, aplica diferença positiva (onset strength) e autocorrelação normalizada em NumPy no intervalo `[min_bpm, max_bpm]`. Retorna `round(bpm, 1)` quando pico de autocorrelação for maior ou igual a `0.15`, caso contrário `None` (ex.: pad ambiente sem percussão).




* `src/broll_factory/media/music_synth.py`:
* `MusicPresetSpec(BaseModel)`: `preset: str`, `title: str`, `description: str`, `tags: list[str]`, `duration_sec: float`, `bpm: float`, `musical_key: str`.
* `MUSIC_PRESETS: tuple[MusicPresetSpec, ...]` com exatamente 4 presets loopáveis determinísticos (duração padrão `16.0s`, fade-in/out de 50ms nas bordas para loop limpo):
1. `tech-pulse` (`music:tech`, `mood:focused`, `tipo:music`, `uso:bgm`, `112.0` BPM, `"Am"`)
2. `calm-ambient` (`music:ambient`, `mood:calm`, `tipo:music`, `uso:bgm`, `80.0` BPM, `"C"`)
3. `dark-tension` (`music:cinematic`, `mood:tense`, `tipo:music`, `uso:bgm`, `95.0` BPM, `"Dm"`)
4. `upbeat-minimal` (`music:lofi`, `mood:upbeat`, `tipo:music`, `uso:bgm`, `120.0` BPM, `"G"`)


* `synthesize_music(preset: str, output_wav: Path, duration_sec: float | None = None, sample_rate: int = 48000, seed: int = 42) -> Path`: gera WAV estéreo int16 (normalizado a `-2.0 dBFS`, sem clipping); lança `ValueError` para preset inválido ou `duration_sec <= 0`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/config.py`, `.env.example`, `src/broll_factory/db.py`, `src/broll_factory/media/audio.py` e `src/broll_factory/media/ffmpeg.py`.
2. Atualizar `src/broll_factory/config.py` e `.env.example`.
3. Atualizar `src/broll_factory/db.py` com migração idempotente de `bpm`/`musical_key`, prefixos `music:`/`mood:`, `list_assets` estendido, `count_assets`, `update_metadata`, `batch_update_tags` e `get_stats`.
4. Atualizar `src/broll_factory/media/audio.py` com `normalize_music` e `estimate_bpm`.
5. Criar `src/broll_factory/media/music_synth.py`.
6. Criar `tests/test_music_audio_and_db.py` cobrindo: migração de banco `v0.4.0` sem `bpm`/`musical_key`, isolamento entre `video`/`sfx`/`music`, ordenação `least_used`/`bpm_asc`, `count_assets`, `update_metadata`, `batch_update_tags`, `get_stats`, síntese dos 4 presets, `normalize_music` gerando `.flac` válido e `estimate_bpm` em pulso sintético de 120 BPM (tolerância `+-5 BPM`) + retorno `None` em silêncio.

**Edge Cases e Erros Previstos:**

* Banco legado `v0.4.0` sem `bpm` e `musical_key` → `init_schema()` migra preservando todos os dados existentes.
* `Settings(music_target_lufs=-5.0)` ou `Settings(music_max_duration_sec=0)` → lançar `ValidationError`.
* `update_metadata` com `bpm=500.0` ou `asset_id` inexistente → lançar `ValueError` / `AssetNotFoundError`.
* `batch_update_tags` com qualquer tag inválida em `add_tags`/`remove_tags` → falhar antes de alterar qualquer registro.
* `estimate_bpm` em arquivo muito curto (< 2s) ou silêncio → retornar `None` sem divisão por zero nem exceção.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_music_audio_and_db.py tests/test_db.py tests/test_sfx_audio_and_db.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: Pipeline de Música, Busca Híbrida de Música, Pareamento no `MatchPlan` e Faixa `lane="-2"` no FCPXML 1.9 [P1]

### TL;DR

Implementa `pipeline/music.py` (`MusicIngestPipeline` para arquivo, pasta, URL e pack inicial de 4 beds), adiciona busca semântica/lexical de música com filtro de BPM em `search/embedder.py`, integra `MusicTrackPlan` + `attach_music_tracks` no `MatchPlan` e exporta a faixa de música em `lane="-2"` (`role="music"`) no FCPXML 1.9. Validado por `pytest tests/test_music_pipeline_and_export.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/pipeline/sfx.py` | Reutilizar padrão enxuto de ingestão/download de áudio |
| LER | `src/broll_factory/media/audio.py` | Usar `normalize_music`, `estimate_bpm`, `generate_waveform_png`, `SUPPORTED_AUDIO_EXTENSIONS` |
| LER | `src/broll_factory/media/music_synth.py` | Usar `MUSIC_PRESETS` e `synthesize_music` |
| CRIAR | `src/broll_factory/pipeline/music.py` | `MusicIngestPipeline` (`ingest_file`, `ingest_folder`, `ingest_url`, `seed_starter_pack`) e `infer_music_tags_from_name` |
| EDITAR | `src/broll_factory/search/embedder.py` | Indexar `music` via texto, adicionar `search_music` e `search_music_lexical` (com filtro `min_bpm`/`max_bpm`) |
| EDITAR | `src/broll_factory/search/__init__.py` | Exportar `search_music_lexical` |
| EDITAR | `src/broll_factory/pipeline/matcher.py` | Adicionar `MusicTrackPlan`, campo `music_tracks` em `MatchPlan` e `attach_music_tracks` |
| EDITAR | `src/broll_factory/pipeline/export.py` | Exportar `plan.music_tracks` como `<asset>` de áudio e `<asset-clip lane="-2" role="music">` no FCPXML 1.9 |
| EDITAR | `src/broll_factory/pipeline/__init__.py` | Exportar `MusicIngestPipeline`, `MusicTrackPlan`, `attach_music_tracks` |
| CRIAR | `tests/test_music_pipeline_and_export.py` | Testes de ingestão/seed de música, busca por mood/BPM, isolamento vídeo/SFX/música, looping em `attach_music_tracks` e FCPXML `lane="-2"` |

**Contratos e Invariantes:**

* `src/broll_factory/pipeline/music.py`:
* `infer_music_tags_from_name(name: str) -> list[str]`: sempre inclui `tipo:music` e `uso:bgm`; mapeia palavras-chave (`ambient`/`pad`/`drone` → `music:ambient`, `mood:calm`; `lofi`/`chill` → `music:lofi`, `mood:calm`; `tech`/`cyber`/`synth`/`pulse` → `music:tech`, `mood:focused`; `tense`/`dark`/`suspense`/`thriller` → `music:cinematic`, `mood:tense`; `epic`/`cinematic`/`orchestral` → `music:cinematic`, `mood:epic`; `upbeat`/`happy`/`energetic`/`corporate` → `mood:upbeat`).
* `MusicIngestPipeline(settings: Settings, repo: AssetRepository, embedder: Embedder | None = None)`:
* `ingest_file(audio_path: Path, title: str | None = None, description: str = "", bpm: float | None = None, musical_key: str = "", extra_tags: Sequence[str] = (), auto_approve: bool = False) -> AssetRecord`: normaliza via `normalize_music` para `.flac` em `settings.music_dir`, calcula `bpm = bpm if bpm is not None else estimate_bpm(final_path)`, gera waveform PNG em `settings.thumb_dir`, deduplica por `sha256`, salva com `media_type="music"` e indexa via `embedder` quando presente.
* `ingest_folder(...) -> BatchIngestReport` e `ingest_url(...) -> AssetRecord` (mesmo padrão fail-closed e limpeza em `finally` de `SfxIngestPipeline`).
* `seed_starter_pack(auto_approve: bool = True) -> list[AssetRecord]`: gera os 4 beds de `MUSIC_PRESETS` de forma idempotente (reutiliza por `sha256`).




* `src/broll_factory/search/embedder.py`:
* `index_asset`: para `asset.media_type in ("sfx", "music")`, usa `embed_text(f"{asset.title} {asset.description} {asset.musical_key} {' '.join(asset.tags)}".strip())`.
* `search_music(query, tags=None, prefer_tags=None, min_bpm=None, max_bpm=None, limit=5, status="approved", min_score=0.0, recency_weight=0.25, cooldown_hours=168.0, virtual_used_at=None, now=None) -> list[SearchHit]` e função standalone `search_music_lexical(...)` (filtra candidatos fora de `[min_bpm, max_bpm]` quando especificado).


* `src/broll_factory/pipeline/matcher.py`:
* `MusicTrackPlan(BaseModel)`: `asset_id: int`, `file_path: str`, `title: str`, `start_sec: float`, `end_sec: float`, `duration_sec: float`, `bpm: float | None = None`, `tags: list[str] = Field(default_factory=list)`, `score: float = 0.0`.
* Adicionar `music_tracks: list[MusicTrackPlan] = Field(default_factory=list)` em `MatchPlan`.
* `attach_music_tracks(plan: MatchPlan, repo: AssetRepository, search_engine: SemanticSearchEngine | None = None, music_query: str = "ambient tech background", prefer_tags: Sequence[str] | None = None, min_bpm: float | None = None, max_bpm: float | None = None, loop_to_fit: bool = True, now: datetime | None = None) -> MatchPlan`:
* Calcula `total_end_sec = max((slot.end_sec for slot in [*plan.matched, *plan.gaps]), default=0.0)`. Se `total_end_sec <= 0` ou não houver música aprovada, retorna `plan` intacto com `music_tracks=[]`.
* Seleciona a melhor música aprovada via `search_engine.search_music` (ou `search_music_lexical` se `search_engine is None`, fallback para `repo.list_assets(status="approved", media_type="music", sort_by="least_used", limit=1)` se query lexical retornar vazio).
* Se `loop_to_fit=True` e `track.duration_sec < total_end_sec`, gera segmentos consecutivos cobrindo `[0.0, total_end_sec]` truncando o último segmento exatamente em `total_end_sec`.




* `src/broll_factory/pipeline/export.py`:
* Adicionar `<asset>` de cada música em `plan.music_tracks` (deduplicado, `hasVideo="0"`, `hasAudio="1"`, `audioChannels="2"`, `audioRate="48000"`, `<media-rep kind="original-media" src="file:///..."/>`, sem `format="r1"`).
* Anexar cada segmento de `plan.music_tracks` ao spine entry que contém seu `start_sec` como `<asset-clip ref="r{id}" lane="-2" offset="..." name="..." duration="..." start="0s" role="music"/>`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/pipeline/sfx.py`, `src/broll_factory/media/audio.py`, `src/broll_factory/media/music_synth.py`, `src/broll_factory/search/embedder.py`, `src/broll_factory/search/__init__.py`, `src/broll_factory/pipeline/matcher.py`, `src/broll_factory/pipeline/export.py` e `src/broll_factory/pipeline/__init__.py`.
2. Criar `src/broll_factory/pipeline/music.py`.
3. Atualizar `src/broll_factory/search/embedder.py` e `src/broll_factory/search/__init__.py` para suportar `music` (isolando rigorosamente `video`, `sfx` e `music`).
4. Atualizar `src/broll_factory/pipeline/matcher.py`, `src/broll_factory/pipeline/export.py` e `src/broll_factory/pipeline/__init__.py`.
5. Criar `tests/test_music_pipeline_and_export.py` testando: `seed_starter_pack` idempotente (4 `.flac`), `ingest_folder` com erro parcial, filtro `min_bpm`/`max_bpm`, isolamento total entre buscas de `video`/`sfx`/`music`, `attach_music_tracks` fazendo loop de uma trilha de 16s para cobrir 40s (3 segmentos: `0-16`, `16-32`, `32-40`) e validação do FCPXML contendo `lane="-2"`, `role="music"` e `<media-rep>`.

**Edge Cases e Erros Previstos:**

* `min_bpm > max_bpm` em `search_music` / `search_music_lexical` → lançar `ValueError`.
* `attach_music_tracks` com banco sem músicas aprovadas → retornar `plan` sem erro e com `music_tracks=[]`.
* Música com `duration_sec <= 0` → ignorada/rejeitada antes de loop para evitar loop infinito.
* Buscas de `video` e `sfx` nunca podem retornar registros `media_type="music"`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_music_pipeline_and_export.py tests/test_export_fcpxml.py tests/test_sfx_pipeline_and_matcher.py tests/test_matcher.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: API REST v0.5 (Segurança LAN/Token, Galeria/Edição em Lote, Música, Descoberta YouTube e Stats) [P0]

### TL;DR

Adiciona autenticação opcional por token (`API_TOKEN`) + CORS configurável para uso seguro em LAN/Docker, check de segurança em `doctor.py`, endpoints de descoberta YouTube (`/api/discover`), estatísticas (`/api/stats`), edição de metadados (`PATCH /api/assets/{id}`), tags em lote (`/api/assets/batch-tags`), consulta paginada/ordenada na galeria e endpoints completos de música + `include_music` em `/api/match-script`. Validado por `pytest tests/test_api_v5.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/config.py` | Ler `api_token`, `cors_origins`, `music_dir` |
| LER | `src/broll_factory/pipeline/music.py` | Assinaturas de `MusicIngestPipeline` |
| LER | `src/broll_factory/extractors/video.py` | Assinatura de `search_youtube_urls` |
| EDITAR | `src/broll_factory/doctor.py` | Adicionar check `network_security` alertando `warn` quando `api_host == "0.0.0.0"` sem `api_token` |
| EDITAR | `src/broll_factory/api/server.py` | Middleware de auth opcional + CORS, static mount `/static`, endpoints de música, `/api/discover`, `/api/stats`, `PATCH /api/assets/{id}`, `POST /api/assets/batch-tags`, paginação/ordenação em `/api/assets` e `include_music` em `/api/match-script` |
| CRIAR | `tests/test_api_v5.py` | Testes de auth (`401` sem token, `200` com Bearer/X-API-Key, `/api/health` público), música HTTP, `/api/discover`, `/api/stats`, `PATCH`, `batch-tags` e `doctor` segurança |
| NÃO TOCAR | `src/broll_factory/api/static/index.html` | Reescrita modular da UI acontece na Fase 4 |

**Contratos e Invariantes:**

* Segurança em `src/broll_factory/api/server.py`:
* Se `settings.parsed_cors_origins()` não vazio → adicionar `CORSMiddleware` com essas origens exatas.
* Se `settings.api_token` configurado (não `None`):
* Rotas públicas liberadas sem token: `GET /`, `GET /static/*`, `GET /api/health`, `GET /docs`, `GET /openapi.json`.
* Todas as demais rotas (`/api/*`, `/media/*`, `/thumbs/*`) exigem correspondência em tempo constante (`hmac.compare_digest`) via header `Authorization: Bearer <token>`, header `X-API-Key: <token>` ou query param `?token=<token>` (necessário para tags `<video>`/`<audio>`/`<img>` no navegador). Em ausência ou divergência → retornar HTTP `401 {"detail": "token inválido ou ausente"}`.


* Atualizações e novos endpoints em `src/broll_factory/api/server.py` (`create_app` aceita `music_pipeline: MusicIngestPipeline | None = None` retrocompatível):
* `GET /static/{filename}` (ou `StaticFiles` em `src/broll_factory/api/static`) para servir `styles.css` e `app.js` sem path traversal.
* `GET /api/assets`: adicionar query params opcionais retrocompatíveis `q: str | None = None`, `sort_by: AssetSortBy = "newest"`, `min_bpm: float | None = None`, `max_bpm: float | None = None`; adicionar header `X-Total-Count` com resultado de `repo.count_assets(...)`.
* `PATCH /api/assets/{asset_id}` (body: `title: str | None = None`, `description: str | None = None`, `bpm: float | None = None`, `musical_key: str | None = None`) → `200 AssetRecord` (`404` se inexistente, `400` se `bpm` inválido).
* `POST /api/assets/batch-tags` (body: `asset_ids: list[int]`, `add_tags: list[str] = []`, `remove_tags: list[str] = []`) → `200 {"updated": list[int], "missing": list[int]}` (`400` se `asset_ids` vazio ou ambos `add_tags`/`remove_tags` vazios ou tag inválida).
* `GET /api/stats` → `LibraryStats` + `disk_usage_mb: dict[str, float]` (`media`, `sfx`, `music`, `thumbs`, `db`, `total`).
* `GET /api/discover?query=...&max_results=5&min_sec=120&max_sec=7200` → `list[DiscoveredVideo]` (via `asyncio.to_thread` repassando `cookies_file`/`js_runtime` de `settings`).
* `POST /api/music/search` (body: `query`, `tags`, `prefer_tags`, `min_bpm`, `max_bpm`, `limit=10`, `min_score=0.0`) → `list[SearchHit]`.
* `POST /api/music/seed?auto_approve=true` → `list[AssetRecord]`.
* `POST /api/music/ingest-folder` e `POST /api/music/ingest-url` → contratos simétricos aos de SFX.
* `POST /api/upload/music` (multipart: `file`, `title=""`, `description=""`, `tags=""`, `bpm: float | None = None`, `musical_key=""`, `auto_approve=False`, limite `150 MB`, extensões em `SUPPORTED_AUDIO_EXTENSIONS`) → `201 AssetRecord`.
* `POST /api/match-script`: adicionar `include_music: bool = False` (default `False` mantém compatibilidade de testes antigos; quando `True`, chama `attach_music_tracks` com `music_query: str = ""` e `music_prefer_tags: list[str] | None = None`).


* `src/broll_factory/doctor.py`:
* Adicionar check `network_security` ao final de `_CHECKS` (ou atualizar teste existente em `tests/test_doctor_and_video.py` — se `test_doctor_and_video.py` asserta a lista exata de nomes em `names == [...]`, ler `tests/test_doctor_and_video.py` e atualizar o teste para incluir `"network_security"`!).



**Passos (ordem estrita):**

1. Ler `src/broll_factory/config.py`, `src/broll_factory/pipeline/music.py`, `src/broll_factory/extractors/video.py`, `src/broll_factory/doctor.py`, `src/broll_factory/api/server.py` e `tests/test_doctor_and_video.py`.
2. Atualizar `src/broll_factory/doctor.py` adicionando `_check_network_security` (`ok` em `127.0.0.1` ou quando `api_token` definido; `warn` em `0.0.0.0` sem `api_token`) e atualizar a asserção da lista de checks em `tests/test_doctor_and_video.py`.
3. Atualizar `src/broll_factory/api/server.py` com middleware de autenticação opcional, CORS, `/static`, endpoints de música, `/api/discover`, `/api/stats`, `PATCH /api/assets/{id}`, `POST /api/assets/batch-tags`, `X-Total-Count` em `/api/assets` e `include_music` em `/api/match-script`.
4. Criar `tests/test_api_v5.py` cobrindo: auth com e sem token (`401`/`200`, `?token=` em `/media/{id}`, `/api/health` sempre `200`), `PATCH /api/assets/{id}`, `POST /api/assets/batch-tags`, `GET /api/stats`, `GET /api/discover` (mockando `search_youtube_urls`), `POST /api/music/seed`, `POST /api/music/search`, `POST /api/upload/music` (rejeitando `.exe` e path traversal), `POST /api/match-script` com `include_music=True` e `doctor` check `network_security`.

**Edge Cases e Erros Previstos:**

* `api_token` configurado e cliente chama `GET /api/assets` sem header → HTTP `401`.
* `POST /api/assets/batch-tags` com `add_tags=[]` e `remove_tags=[]` → HTTP `400`.
* `POST /api/upload/music` com extensão não suportada ou `bpm` inválido → HTTP `400` sem gravar arquivo definitivo.
* `GET /api/discover` com `query=""` ou `max_results=50` → HTTP `400`.
* `GET /api/stats` quando diretórios ainda estão vazios → retorna `0.0` MB sem erro.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_api_v5.py tests/test_api_and_mcp.py tests/test_api_mcp_v2.py tests/test_api_mcp_v3.py tests/test_jobs_and_batch_api.py tests/test_doctor_and_video.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 4: Interface Web Modular e Elegante (`index.html`, `styles.css`, `app.js`) [P1]

### TL;DR

Substitui o HTML monolítico por uma interface modular limpa (`index.html`, `styles.css`, `app.js` — zero CDN externa, dark theme profissional) com 6 abas operacionais: Inbox (Vídeos/SFX/Música), Acervo/Galeria completa com edição inline e em lote, Ingestão & Criação Manual (com preview PNG), Entidades & Descoberta YouTube, Roteiro SRT & Export FCPXML e Diagnóstico/Stats, preservando todas as marcas esperadas pelos testes existentes. Validado por `pytest tests/test_ui_v5.py` + suíte de API.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/static/index.html` | Preservar todos os textos/endpoints validados em `test_api_mcp_v2.py`, `test_api_mcp_v3.py` e `test_jobs_and_batch_api.py` |
| LER | `tests/test_api_mcp_v2.py` | Conferir strings verificadas em `GET /` |
| LER | `tests/test_api_mcp_v3.py` | Conferir strings verificadas em `GET /` |
| LER | `tests/test_jobs_and_batch_api.py` | Conferir strings verificadas em `GET /` |
| CRIAR | `src/broll_factory/api/static/styles.css` | Design system dark refinado (sidebar fixa, grid responsivo, cards com preview/waveform, badges de BPM/LUFS/tags, barra de progresso) |
| CRIAR | `src/broll_factory/api/static/app.js` | Lógica modular vanilla ES6 (zero `innerHTML` com dados de usuário, auth token opcional, polling de jobs, 6 abas completas, atalhos de teclado) |
| EDITAR | `src/broll_factory/api/static/index.html` | Shell semântico limpo carregando `/static/styles.css` e `/static/app.js` com os 6 painéis e suporte a Vídeo/SFX/Música |
| CRIAR | `tests/test_ui_v5.py` | Testes verificando `GET /`, `GET /static/styles.css`, `GET /static/app.js`, ausência de CDN externa e presença dos fluxos das 6 abas |

**Contratos e Invariantes:**

* Zero dependências de rede externa (nenhum `<link>` ou `<script>` apontando para `http://` ou `https://`).
* Segurança DOM: nunca montar `innerHTML` com `title`, `description`, `tags` ou `query` vindos da API; usar exclusivamente `document.createElement` e `textContent`.
* Compatibilidade com testes existentes de `GET /` (`test_api_mcp_v2.py`, `test_api_mcp_v3.py`, `test_jobs_and_batch_api.py`): garantir que `index.html` mantenha os labels/referências esperados (inspecionar nos passos de leitura antes de editar!).
* As 6 abas da sidebar:
1. **Inbox (Curadoria):** alternador `Vídeos` / `Efeitos Sonoros (SFX)` / `Músicas (BGM)`, preview `<video muted loop>` ou waveform + `<audio controls>`, badges de duração/BPM/LUFS, seleção múltipla + `Aprovar Selecionados` / `Rejeitar Selecionados`, atalhos de teclado (`A`, `D`, `Shift+D`, `T`, `Space`, `?` ajuda; ignorados em `INPUT`/`TEXTAREA`/`SELECT`).
2. **Acervo (Galeria):** filtros por tipo (`video`/`sfx`/`music`), status (`approved`/`inbox`/`rejected`), tag, busca textual ou semântica, ordenação (`newest`, `least_used`, `duration_desc`, `bpm_asc`), paginação (`Anterior`/`Próxima` usando `X-Total-Count`), edição inline de título/descrição/BPM/tom (`PATCH /api/assets/{id}`), edição de tags em lote (`POST /api/assets/batch-tags`), botões rápidos para copiar caminho local ou baixar.
3. **Ingestão & Criação:**
* Lote de URLs (via `POST /api/jobs/ingest` com barra de progresso persistente via polling `/api/jobs/{id}`).
* Upload local unificado (Vídeo/Imagem → `/api/upload/media`, SFX → `/api/upload/sfx`, Música → `/api/upload/music`).
* Criar Manual (Tweet / Headline) com botão **Preview PNG** (`/api/preview/tweet`) e **Gerar B-roll** (`/api/ingest/manual-tweet` e `/api/ingest/headline`).
* Botões de seed inicial: `Gerar Pack SFX Inicial (8 efeitos)` (`/api/sfx/seed`) e `Gerar Pack Músicas Inicial (4 beds)` (`/api/music/seed`).


4. **Entidades & YouTube:** campo de busca `GET /api/discover`, lista de vídeos encontrados com duração/canal e botão `Fatiar para Entidade`, além de formulário direto (`url_or_path`, `entity_slug`, `max_clips`, `auto_approve`) disparando `POST /api/jobs/slice-entity` acompanhado na barra de progresso.
5. **Roteiro & FCPXML:** área para colar ou carregar arquivo `.srt`, controles de `min_score`, checkboxes `Incluir SFX` e `Incluir Música` + `music_query`, botão `Planejar B-rolls` (`POST /api/match-script`) exibindo resumo visual de cobertura (`matched`, `gaps`, `sfx_suggestions`, `music_tracks`) e botão `Exportar FCPXML 1.9` (`POST /api/export/fcpxml` baixando `.fcpxml`).
6. **Diagnóstico & Sistema:** carrega `GET /api/stats` (cards de resumo + uso de disco + top entidades/moods) e `GET /api/doctor` (status `ok`/`warn`/`fail` com `fix_hint`), mais campo opcional para salvar `API Token` em `localStorage` (enviado como `X-API-Key` nas chamadas `fetch` e `?token=` em URLs `/media/` e `/thumbs/`).



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/static/index.html`, `tests/test_api_mcp_v2.py`, `tests/test_api_mcp_v3.py` e `tests/test_jobs_and_batch_api.py` para mapear exatamente todas as asserções existentes sobre `GET /`.
2. Criar `src/broll_factory/api/static/styles.css` com tema dark elegante, tipografia limpa de sistema, layout sidebar + conteúdo responsivo e estados visuais claros (`ok`/`warn`/`fail`, selecionado, carregando).
3. Criar `src/broll_factory/api/static/app.js` implementando helper central `apiFetch(path, options)` (com suporte automático a token e exibição amigável de erros em toast) e a lógica das 6 abas.
4. Reescrever `src/broll_factory/api/static/index.html` conectando `/static/styles.css` e `/static/app.js` e preservando todas as marcas/textos validados pelos testes existentes.
5. Criar `tests/test_ui_v5.py` validando HTTP `200` e `content-type` corretos de `/`, `/static/styles.css`, `/static/app.js`, rejeição de path traversal em `/static/../server.py` (`404`), ausência de links CDN (`https://cdn`, `unpkg`, `jsdelivr`, `fonts.googleapis`) e presença dos 6 módulos na UI.

**Edge Cases e Erros Previstos:**

* Tentativa de acessar `/static/../server.py` → retornar HTTP `404`.
* Erro `401` retornado pela API quando `API_TOKEN` está ativo → `app.js` exibe aviso claro apontando para o campo de token na aba Diagnóstico & Sistema sem loop infinito de polling.
* Arquivo `.srt` inválido colado na aba Roteiro → exibir mensagem de erro no toast sem quebrar o estado da tela.
* Atalho `Space`, `A`, `D`, `T` pressionado dentro de qualquer `<input>`, `<textarea>` ou `<select>` → ignorar atalho.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ui_v5.py tests/test_api_mcp_v2.py tests/test_api_mcp_v3.py tests/test_jobs_and_batch_api.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 5: Servidor MCP v0.5 (Música + Stats), Manutenção de `music_dir` e CLI v0.5 [P1]

### TL;DR

Adiciona as tools MCP de música e estatísticas (`search_music`, `mark_music_used`, `ingest_music`, `get_library_stats`) e suporte a `include_music` em `match_script_brolls`/`export_timeline_fcpxml`, inclui `music_dir` em `garbage_collect` e adiciona os subcomandos CLI `seed-music`, `ingest-music`, `search-music` e `stats`. Validado por `pytest tests/test_mcp_and_cli_v5.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/pipeline/music.py` | Assinaturas de `MusicIngestPipeline` |
| LER | `src/broll_factory/pipeline/matcher.py` | Assinatura de `attach_music_tracks` |
| EDITAR | `src/broll_factory/pipeline/maintenance.py` | Incluir `music_dir` em `garbage_collect` (`orphan_music_files`) |
| EDITAR | `src/broll_factory/mcp_server.py` | Adicionar `search_music`, `mark_music_used`, `ingest_music`, `get_library_stats` e `include_music`/`music_query` em `match_script_brolls` e `export_timeline_fcpxml` |
| EDITAR | `src/broll_factory/cli.py` | Adicionar subcomandos `seed-music`, `ingest-music`, `search-music`, `stats` e flags `--include-music`/`--music-query` em `match-script` e `export-fcpxml` |
| CRIAR | `tests/test_mcp_and_cli_v5.py` | Testes de `gc` em `music_dir`, novas tools MCP e novos subcomandos CLI |

**Contratos e Invariantes:**

* `src/broll_factory/pipeline/maintenance.py`:
* `GcReport`: adicionar `orphan_music_files: list[str] = Field(default_factory=list)`.
* `garbage_collect`: varrer `settings.music_dir` (se existir) identificando e removendo arquivos não referenciados em `assets.file_path` quando `dry_run=False`.


* `src/broll_factory/mcp_server.py`:
* `configure_mcp` aceita `music_pipeline: MusicIngestPipeline | None = None` retrocompatível.
* `search_music(query: str, tags: list[str] | None = None, prefer_tags: list[str] | None = None, min_bpm: float | None = None, max_bpm: float | None = None, limit: int = 5) -> list[dict[str, object]]`
* `mark_music_used(asset_id: int) -> dict[str, object]` (valida `asset.media_type == "music"`, lançando `ValueError` para vídeo/SFX).
* `ingest_music(source: str, extra_tags: list[str] | None = None, auto_approve: bool = False) -> dict[str, object]` (URL, arquivo ou pasta).
* `get_library_stats() -> dict[str, object]` (retorna `repo.get_stats().model_dump(mode="json")`).
* Atualizar `match_script_brolls` e `export_timeline_fcpxml` aceitando `include_music: bool = False` (retrocompatível) e `music_query: str = ""` (em `export_timeline_fcpxml`, retornar também `"music_count"` no resumo).


* `src/broll_factory/cli.py`:
* `broll-factory seed-music [--inbox] [--no-embed] [--json]`
* `broll-factory ingest-music <source> [--tag TAG ...] [--bpm FLOAT] [--key TEXT] [--title TEXT] [--approve] [--no-embed]`
* `broll-factory search-music "<query>" [--tag TAG ...] [--prefer-tag TAG ...] [--min-bpm FLOAT] [--max-bpm FLOAT] [--limit 5] [--no-embed] [--json]`
* `broll-factory stats [--json]`
* Em `match-script` e `export-fcpxml`: adicionar `--include-music` e `--music-query TEXT`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/pipeline/music.py`, `src/broll_factory/pipeline/matcher.py`, `src/broll_factory/pipeline/maintenance.py`, `src/broll_factory/mcp_server.py` e `src/broll_factory/cli.py`.
2. Atualizar `src/broll_factory/pipeline/maintenance.py` para incluir `orphan_music_files`.
3. Atualizar `src/broll_factory/mcp_server.py` com funções puras testáveis e decorators `@mcp.tool()`.
4. Atualizar `src/broll_factory/cli.py` com os 4 novos subcomandos e flags de música.
5. Criar `tests/test_mcp_and_cli_v5.py` cobrindo `garbage_collect` em `music_dir`, todas as 4 novas tools MCP (`mark_music_used` rejeitando vídeo/SFX), `export_timeline_fcpxml(..., include_music=True)` contendo `lane="-2"`, e os subcomandos CLI `seed-music`, `ingest-music`, `search-music`, `stats` e `export-fcpxml --include-music`.

**Edge Cases e Erros Previstos:**

* `mark_music_used` chamado com ID de SFX ou vídeo → lançar `ValueError`.
* `ingest-music` com caminho local inexistente → exit code `1` com mensagem clara em `stderr` sem traceback.
* `garbage_collect` quando `music_dir` não existe → `orphan_music_files=[]` sem erro.
* `search-music` com `--min-bpm 140 --max-bpm 100` → retornar exit code `2` com erro de validação.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_mcp_and_cli_v5.py tests/test_api_mcp_v3.py tests/test_cli_v3.py tests/test_maintenance_and_cli_v2.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 6: Launcher `broll-factory.bat` v0.5, Empacotamento Static/Wheel, Docs, `repomix` e Release `v0.5.0` [P2]

### TL;DR

Atualiza `broll-factory.bat` (seed de músicas na instalação, opção de estatísticas e abertura LAN opcional), garante inclusão de `api/static/*.css` e `*.js` na wheel, promove versão para `0.5.0`, atualiza `README.md`, executa auditoria final, gera `repomix` e conclui a release `v0.5.0`. Validado por `pytest tests/test_bat_scripts.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `pyproject.toml` | Verificar `package-data` para `api/static/*` e `render/templates/*` |
| LER | `repomix.config.json` | Confirmar exclusões de `data/**`, `*.flac`, `*.wav`, `PLANO*.md` |
| EDITAR | `broll-factory.bat` | Adicionar `seed-music` nos modos install (`install` com embed / `install-lite` com `--no-embed`), opção `[7] Estatisticas da Biblioteca (stats)` e modo direto `stats` |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.5.0"` e garantir empacotamento de `api/static/*.html`, `*.css`, `*.js` e `render/templates/*.html`, `*.js` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.5.0"` |
| EDITAR | `README.md` | Documentar `v0.5.0` (Música BGM, Galeria/Acervo, Entidades na UI, Segurança LAN `API_TOKEN`/CORS, `broll-factory.bat` e MCP) |
| EDITAR | `tests/test_bat_scripts.py` | Validar `seed-music`, opção `stats` e todas as invariantes ASCII/CRLF/MCP silencioso em `broll-factory.bat` |

**Contratos e Invariantes:**

* `broll-factory.bat`:
* Mantém-se como o **único** `.bat` na raiz do repositório, ASCII puro, CRLF, cabeçalho `@echo off` / `setlocal enabledelayedexpansion` / `cd /d "%~dp0"`.
* Modo `mcp` permanece 100% silencioso em `stdout` e sem `pause`.
* `:mode_install_full` executa `init`, `seed-sfx`, `seed-music`, `doctor`.
* `:mode_install_lite` executa `init`, `seed-sfx --no-embed`, `seed-music --no-embed`, `doctor` (continuando sem tocar `nvidia-smi`/`torch`).
* Menu interativo inclui `[7] Estatisticas da Biblioteca (stats)` e despacho direto `if /I "%~1"=="stats" goto :mode_stats`.


* Empacotamento wheel (`dist/broll_factory-0.5.0-*.whl`):
* Deve obrigatoriamente conter `broll_factory/api/static/index.html`, `broll_factory/api/static/styles.css`, `broll_factory/api/static/app.js` e `broll_factory/render/templates/_common.js`.



**Passos (ordem estrita):**

1. Ler `pyproject.toml`, `src/broll_factory/__init__.py`, `broll-factory.bat`, `README.md`, `repomix.config.json`, `tests/test_bat_scripts.py` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Atualizar `broll-factory.bat` (preservando ASCII puro e CRLF) com `seed-music` nos modos de instalação e opção `stats`.
3. Atualizar `pyproject.toml` (`version = "0.5.0"` e `package-data` para `*.html`, `*.css`, `*.js`), `src/broll_factory/__init__.py` (`0.5.0`), `README.md` e `tests/test_bat_scripts.py`.
4. Executar auditoria final de limpeza/DRY em `src/` e `tests/` (zero imports não usados, zero código morto, zero temporários), rodando `ruff check . && mypy src tests && pytest -q`.
5. Executar `repomix` (ou `npx -y repomix` se não estiver no `PATH`) confirmando geração limpa do arquivo de saída sem `PLANO*.md`, sem `.venv/` e sem mídia binária.
6. Executar o fluxo de release `v0.5.0`:
* Limpar artefatos antigos de `dist/` e rodar `python -m build`.
* Validar via `zipfile` que a wheel `dist/broll_factory-0.5.0-*.whl` contém `styles.css`, `app.js`, `index.html` e `_common.js`.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.5.0` (`git tag -a v0.5.0 -m "Release v0.5.0"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que o build local e a tag `v0.5.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* Wheel gerada sem `styles.css` ou `app.js` → falhar na etapa de validação do `zipfile` e corrigir `[tool.setuptools.package-data]` em `pyproject.toml`.
* `broll-factory.bat` salvo com LF ou acentos UTF-8 → falhar em `tests/test_bat_scripts.py` (corrigir para ASCII + CRLF).
* `repomix` ou `npx` ausente no `PATH` → parar no Circuit Breaker reportando a ausência do binário.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && npx -y repomix && python -m build && python -c "import glob, zipfile; w = glob.glob('dist/broll_factory-0.5.0-*.whl')[0]; names = set(zipfile.ZipFile(w).namelist()); required = ('broll_factory/api/static/index.html', 'broll_factory/api/static/styles.css', 'broll_factory/api/static/app.js', 'broll_factory/render/templates/_common.js'); missing = [r for r in required if r not in names]; assert not missing, missing"`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada, apenas `broll-factory.bat` existindo como `.bat` na raiz, `repomix` atualizado sem mídia binária/planos antigos, wheel `0.5.0` contendo todos os arquivos estáticos/templates e tag `v0.5.0` verificada via `git tag -l v0.5.0` (quando em repositório Git). 
