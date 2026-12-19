## TL;DR

* **Objetivo:** Evoluir o `broll-factory` (`v0.2.0` → `v0.3.0`) adicionando biblioteca e motor local de efeitos sonoros (SFX) custo 0 (normalização EBU R128 + waveform PNG + sintetizador procedural + busca semântica/lexical anti-repetição + pareamento automático no `MatchPlan`), exportação de timeline FCPXML 1.9 (vídeo + SFX sincronizados), upload local via UI/API, tools MCP de SFX/export e scripts `.bat` Windows de 1 clique (`instalar.bat`, `abrir.bat`, `atualizar.bat`, `abrir-mcp.bat`).
* **Plano:** 6 fases em ordem sequencial (`Fase 1` → `Fase 6`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix` atualizado + release `v0.3.0` concluída com PASS

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; criar abstrações fora do especificado; implementar integrações de stock externo.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Schema SFX no SQLite (Migração Idempotente), Normalizador de Áudio FFmpeg e Sintetizador Procedural [P0]

### TL;DR

Estende `Settings` e `AssetRepository` com suporte retrocompatível a `media_type` (`video`/`sfx`), descrição textual, métricas de loudness e prefixo de tag `sfx:`, implementa normalização de áudio FFmpeg com geração de waveform PNG e cria sintetizador procedural de SFX em NumPy puro (custo 0). Validado por `pytest tests/test_sfx_audio_and_db.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/media/ffmpeg.py` | Reutilizar `require_binary`, `compute_sha256` e padrão de exceções |
| EDITAR | `src/broll_factory/config.py` | Adicionar `sfx_dir`, `sfx_target_lufs`, `sfx_true_peak_db` e criar `sfx_dir` em `ensure_dirs()` |
| EDITAR | `src/broll_factory/db.py` | Adicionar prefixo `sfx` em `ALLOWED_TAG_PREFIXES`, migração idempotente de `media_type`/`description`/`lufs`/`peak_db` e filtro `media_type` |
| CRIAR | `src/broll_factory/media/audio.py` | `AudioInfo`, `probe_audio`, `normalize_sfx`, `generate_waveform_png` via FFmpeg/FFprobe |
| CRIAR | `src/broll_factory/media/sfx_synth.py` | Sintetizador procedural offline em NumPy + `wave` gerando 8 presets de SFX prontos para edição |
| CRIAR | `tests/test_sfx_audio_and_db.py` | Testes de migração em banco `v0.2.0` legado, filtro `media_type`, normalização SFX, waveform PNG e síntese procedural |
| NÃO TOCAR | `src/broll_factory/render/renderer.py` | Motor de vídeo HTML não muda nesta fase |

**Contratos e Invariantes:**

* Novos campos em `Settings` (`src/broll_factory/config.py`):
* `sfx_dir: Path` (default `data_dir / "sfx"`)
* `sfx_target_lufs: float = -16.0` (validado entre `-36.0` e `-6.0`, fail-closed com `ValueError`)
* `sfx_true_peak_db: float = -1.5` (validado entre `-6.0` e `0.0`, fail-closed com `ValueError`)


* Atualizações em `src/broll_factory/db.py`:
* `ALLOWED_TAG_PREFIXES = ("ent", "tipo", "tema", "uso", "sfx")`.
* `MediaType = Literal["video", "sfx"]`.
* Migração idempotente dentro de `init_schema()`: inspecionar `PRAGMA table_info(assets)` e executar `ALTER TABLE` apenas para colunas ausentes:
* `media_type TEXT NOT NULL DEFAULT 'video'`
* `description TEXT NOT NULL DEFAULT ''`
* `lufs REAL`
* `peak_db REAL`
* `CREATE INDEX IF NOT EXISTS idx_assets_media_type_status ON assets(media_type, status)`


* Adicionar campos opcionais retrocompatíveis em `AssetCreate` e `AssetRecord`: `media_type: MediaType = "video"`, `description: str = ""`, `lufs: float | None = None`, `peak_db: float | None = None`.
* Atualizar `list_assets(..., media_type: MediaType | None = None)` e `load_embeddings(..., media_type: MediaType | None = None)` com default `None` (mantém retrocompatibilidade total).
* Adicionar `search_assets_by_text(query: str, media_type: MediaType = "sfx", status: AssetStatus = "approved", tags: Sequence[str] | None = None, limit: int = 20) -> list[AssetRecord]` realizando busca case-insensitive em `title`, `description` e nomes de tags associados.


* `src/broll_factory/media/audio.py`:
* `SUPPORTED_AUDIO_EXTENSIONS = (".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac")`
* `AudioInfo(BaseModel)`: `duration_sec: float`, `sample_rate: int`, `channels: int`, `lufs: float | None = None`, `peak_db: float | None = None`.
* `probe_audio(input_path: Path) -> AudioInfo`: usa `ffprobe -v error -select_streams a:0 -show_entries stream=sample_rate,channels,duration:format=duration -of json`; lança `MediaProcessingError` se não houver stream de áudio ou duração menor ou igual a `0`.
* `normalize_sfx(input_path: Path, output_path: Path, target_lufs: float = -16.0, true_peak_db: float = -1.5, sample_rate: int = 48000, trim_silence: bool = True, max_duration_sec: float = 15.0) -> AudioInfo`:
* Converte para WAV estéreo `pcm_s16le`, `sample_rate` Hz (`-ac 2 -ar {sample_rate} -c:a pcm_s16le`), corta até `max_duration_sec`, aplica opcionalmente `silenceremove=start_periods=1:start_silence=0.02:start_threshold=-45dB` e `areverse,silenceremove=start_periods=1:start_silence=0.05:start_threshold=-45dB,areverse` mais `loudnorm=I={target_lufs}:TP={true_peak_db}:LRA=11`.
* Se o trim de silêncio produzir arquivo vazio ou duração menor que `0.05`s, refaz sem `silenceremove` mantendo `loudnorm`.


* `generate_waveform_png(audio_path: Path, output_png: Path, width: int = 640, height: int = 160) -> Path`: gera PNG de forma de onda via FFmpeg (`-filter_complex showwavespic=s={width}x{height}:colors=0x38bdf8 -frames:v 1`).


* `src/broll_factory/media/sfx_synth.py`:
* `SfxPresetSpec(BaseModel)`: `preset: str`, `title: str`, `description: str`, `tags: list[str]`, `duration_sec: float`.
* `SFX_PRESETS: tuple[SfxPresetSpec, ...]` com exatamente 8 presets determinísticos:
1. `pop` (`sfx:pop`, `tipo:sfx`, `uso:overlay` — aparição de tweet/card)
2. `whoosh` (`sfx:whoosh`, `tipo:sfx`, `uso:transition` — movimento de site 3D / transição)
3. `click` (`sfx:click`, `tipo:sfx`, `uso:ui` — clique seco de interface/citação)
4. `riser` (`sfx:riser`, `tipo:sfx`, `uso:transition` — subida de tensão curta)
5. `impact` (`sfx:impact`, `tipo:sfx`, `uso:accent` — batida grave para manchete)
6. `glitch` (`sfx:glitch`, `tipo:sfx`, `uso:accent` — corte digital tech)
7. `typing` (`sfx:typing`, `tipo:sfx`, `uso:ui` — rajada curta de teclas)
8. `notification` (`sfx:notification`, `tipo:sfx`, `uso:overlay` — sino duplo suave de alerta)


* `synthesize_sfx(preset: str, output_wav: Path, sample_rate: int = 48000, seed: int = 42) -> Path`: gera áudio estéreo `int16` 48kHz via `numpy` + `wave` (envelope ADSR sem clipping, pico normalizado a `-1.5` dBFS). Lança `ValueError` para preset desconhecido.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/config.py`, `src/broll_factory/db.py` e `src/broll_factory/media/ffmpeg.py`.
2. Atualizar `src/broll_factory/config.py` adicionando `sfx_dir`, `sfx_target_lufs`, `sfx_true_peak_db` e criação de `sfx_dir` em `ensure_dirs()`.
3. Atualizar `src/broll_factory/db.py` com `ALLOWED_TAG_PREFIXES` expandido, migração idempotente de colunas novas em `init_schema()`, suporte a `media_type`/`description`/`lufs`/`peak_db` e `search_assets_by_text`.
4. Criar `src/broll_factory/media/audio.py` e `src/broll_factory/media/sfx_synth.py` garantindo remoção de arquivos parciais em falha de FFmpeg e ausência de `shell=True`.
5. Criar `tests/test_sfx_audio_and_db.py` testando: migração automática de um banco SQLite criado com o schema antigo `v0.2.0` (sem coluna `media_type`), validação de tags `sfx:whoosh`, isolamento de `list_assets(media_type="video")` vs `list_assets(media_type="sfx")`, síntese dos 8 presets em `sfx_synth.py`, normalização + `probe_audio` + `generate_waveform_png` em `tmp_path` e erro em preset desconhecido ou arquivo sem stream de áudio.

**Edge Cases e Erros Previstos:**

* Banco SQLite existente de `v0.2.0` sem coluna `media_type` → `init_schema()` migra preservando todos os registros existentes como `media_type='video'`.
* `probe_audio` chamado em vídeo mudo (`-an`) ou arquivo corrompido → lançar `MediaProcessingError`.
* `normalize_sfx` em arquivo de silêncio puro → fallback sem `silenceremove` ou erro explícito `MediaProcessingError` sem deixar arquivo vazio em disco.
* `Settings(sfx_target_lufs=-2.0)` → lançar `ValidationError`.
* `synthesize_sfx("desconhecido", ...)` → lançar `ValueError`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_sfx_audio_and_db.py tests/test_db.py tests/test_ffmpeg.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: Pipeline de Ingestão SFX, Busca Híbrida de SFX e Pareamento Automático no `MatchPlan` [P1]

### TL;DR

Implementa `pipeline/sfx.py` (ingestão de arquivo, pasta em lote com auto-tags, extração de áudio por URL via `yt-dlp` e geração do pack inicial de 8 SFX), estende `SemanticSearchEngine` com filtro `media_type` + indexação textual para SFX + fallback lexical sem GPU, e integra sugestões automáticas de SFX por slot no `MatchPlan`. Validado por `pytest tests/test_sfx_pipeline_and_matcher.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/db.py` | Usar `AssetRepository`, `AssetCreate`, `search_assets_by_text`, `media_type` |
| LER | `src/broll_factory/media/audio.py` | Usar `normalize_sfx`, `generate_waveform_png`, `SUPPORTED_AUDIO_EXTENSIONS` |
| LER | `src/broll_factory/media/sfx_synth.py` | Usar `SFX_PRESETS` e `synthesize_sfx` |
| LER | `src/broll_factory/extractors/video.py` | Reutilizar `_build_ytdlp_auth_args` ou helper de auth `yt-dlp` |
| EDITAR | `src/broll_factory/search/embedder.py` | Isolar `search(..., media_type="video")`, indexar `sfx` via `embed_text` e adicionar `search_sfx` com fallback lexical |
| CRIAR | `src/broll_factory/pipeline/sfx.py` | `SfxIngestPipeline`: `ingest_file`, `ingest_folder`, `ingest_url`, `seed_starter_pack` e inferência determinística de tags `sfx:` |
| EDITAR | `src/broll_factory/pipeline/matcher.py` | Adicionar `SfxSuggestion`, `sfx_suggestions: list[SfxSuggestion]` em `MatchPlan` e `attach_sfx_suggestions` |
| CRIAR | `tests/test_sfx_pipeline_and_matcher.py` | Testes de ingestão de arquivo/pasta/seed, busca SFX com e sem embedder, isolamento vídeo vs SFX e pareamento de SFX no `MatchPlan` |

**Contratos e Invariantes:**

* `src/broll_factory/search/embedder.py`:
* `index_asset(asset_id: int) -> None`:
* Se `asset.media_type == "video"` → continua usando `embed_image(thumb_path)`.
* Se `asset.media_type == "sfx"` → gera vetor via `embed_text(f"{asset.title} {asset.description} {' '.join(asset.tags)}".strip())` (lança `ValueError` se texto composto estiver vazio).


* `search(..., media_type: MediaType = "video")` → filtra `load_embeddings(..., media_type=media_type)` para garantir que buscas de vídeo nunca retornem áudio SFX e vice-versa.
* `search_sfx(query: str, tags: Sequence[str] | None = None, prefer_tags: Sequence[str] | None = None, limit: int = 5, status: AssetStatus = "approved", min_score: float = 0.0, recency_weight: float = 0.25, cooldown_hours: float = 168.0, virtual_used_at: Mapping[int, datetime] | None = None, now: datetime | None = None) -> list[SearchHit]`:
* Executa busca semântica com `media_type="sfx"` quando há embeddings compatíveis; se nenhum embedding existir para SFX, faz fallback determinístico sobre `search_assets_by_text` pontuando sobreposição de tokens + `prefer_tags` - penalidade `last_used_at`.


* Função standalone `search_sfx_lexical(repo: AssetRepository, query: str, tags: Sequence[str] | None = None, prefer_tags: Sequence[str] | None = None, limit: int = 5, status: AssetStatus = "approved", virtual_used_at: Mapping[int, datetime] | None = None, now: datetime | None = None) -> list[SearchHit]` para uso quando `embedder is None` (zero dependência de PyTorch).


* `src/broll_factory/pipeline/sfx.py`:
* `infer_sfx_tags_from_name(name: str) -> list[str]`: mapeia palavras-chave normalizadas (`whoosh`/`swoosh`/`swish` → `sfx:whoosh`, `pop`/`bubble` → `sfx:pop`, `click`/`tap` → `sfx:click`, `riser`/`build` → `sfx:riser`, `impact`/`hit`/`boom`/`thud` → `sfx:impact`, `glitch`/`static` → `sfx:glitch`, `type`/`keyboard`/`key` → `sfx:typing`, `notif`/`ding`/`chime`/`bell` → `sfx:notification`), sempre incluindo `tipo:sfx`.
* `SfxIngestPipeline(settings: Settings, repo: AssetRepository, embedder: Embedder | None = None)`:
* `ingest_file(audio_path: Path, title: str | None = None, description: str = "", extra_tags: Sequence[str] = (), auto_approve: bool = False) -> AssetRecord`: normaliza via `normalize_sfx` para `settings.sfx_dir`, gera waveform PNG em `settings.thumb_dir`, deduplica por `sha256`, salva com `media_type="sfx"`, `width=0`, `height=0`, `lufs`, `peak_db`, e indexa se `embedder` fornecido.
* `ingest_folder(folder: Path, extra_tags: Sequence[str] = (), auto_approve: bool = False, recursive: bool = True) -> BatchIngestReport`: percorre extensões em `SUPPORTED_AUDIO_EXTENSIONS`, captura falhas individuais em `report.errors` sem abortar o lote.
* `ingest_url(url: str, start_sec: float | None = None, end_sec: float | None = None, title: str | None = None, extra_tags: Sequence[str] = (), auto_approve: bool = False) -> AssetRecord`: baixa áudio via `yt-dlp` (`-x --audio-format wav` + `--download-sections` se intervalo informado + auth config de `settings`) e delega para `ingest_file`, removendo temporários em `finally`.
* `seed_starter_pack(auto_approve: bool = True) -> list[AssetRecord]`: gera os 8 presets de `SFX_PRESETS` de forma idempotente (reutiliza por `sha256` se já existirem no banco).




* `src/broll_factory/pipeline/matcher.py`:
* `SfxSuggestion(BaseModel)`: `cue_index: int`, `start_sec: float`, `trigger_reason: str`, `asset_id: int`, `file_path: str`, `duration_sec: float`, `tags: list[str]`, `score: float`.
* Adicionar campo retrocompatível `sfx_suggestions: list[SfxSuggestion] = Field(default_factory=list)` em `MatchPlan`.
* Mapeamento determinístico de tags de B-roll para tags de SFX:
* `tipo:tweet` / `tipo:tweet-video` → `("sfx:pop", "sfx:notification")`
* `tipo:site3d` → `("sfx:whoosh",)`
* `tipo:headline` → `("sfx:impact", "sfx:whoosh")`
* `tipo:quote` → `("sfx:click", "sfx:pop")`
* `tipo:kenburns` → `("sfx:whoosh",)`


* `attach_sfx_suggestions(plan: MatchPlan, repo: AssetRepository, search_engine: SemanticSearchEngine | None = None, min_gap_sec: float = 3.0, now: datetime | None = None) -> MatchPlan`:
* Percorre `plan.matched` em ordem cronológica; respeita espaçamento mínimo `min_gap_sec` entre efeitos sonoros para evitar poluição sonora; seleciona SFX aprovado usando busca com `virtual_used_at` (rotação anti-repetição entre slots do mesmo vídeo).





**Passos (ordem estrita):**

1. Ler `src/broll_factory/db.py`, `src/broll_factory/media/audio.py`, `src/broll_factory/media/sfx_synth.py`, `src/broll_factory/extractors/video.py`, `src/broll_factory/search/embedder.py` e `src/broll_factory/pipeline/matcher.py`.
2. Atualizar `src/broll_factory/search/embedder.py` com isolamento `media_type`, `index_asset` multimodal (`video` via imagem, `sfx` via texto), `search_sfx` e `search_sfx_lexical`.
3. Criar `src/broll_factory/pipeline/sfx.py` com limpeza garantida de arquivos temporários em `finally`.
4. Atualizar `src/broll_factory/pipeline/matcher.py` adicionando `SfxSuggestion`, `sfx_suggestions` em `MatchPlan` e `attach_sfx_suggestions`.
5. Criar `tests/test_sfx_pipeline_and_matcher.py` testando: `seed_starter_pack` idempotente (chamar 2x mantém 8 registros), `ingest_folder` com 1 WAV válido e 1 arquivo corrompido (erro reportado sem abortar), busca de vídeo não retornando SFX, `search_sfx` com `FakeEmbedder` e `search_sfx_lexical` sem embedder, e `attach_sfx_suggestions` respeitando `min_gap_sec` e rotacionando SFX sem repetir imediatamente.

**Edge Cases e Erros Previstos:**

* `ingest_folder` com caminho inexistente ou que não é diretório → lançar `FileNotFoundError` / `NotADirectoryError`.
* `ingest_url` com `start_sec` maior ou igual a `end_sec` → lançar `ValueError` antes de chamar `yt-dlp`.
* `attach_sfx_suggestions` quando banco não possui nenhum SFX aprovado → retornar `plan` intacto com `sfx_suggestions=[]` (nunca lançar erro).
* `search_sfx_lexical` com `query` vazia ou espaços → lançar `ValueError`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_sfx_pipeline_and_matcher.py tests/test_matcher.py tests/test_search_and_ingest.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: Exportador Determinístico de Timeline FCPXML 1.9 (B-rolls + SFX) [P1]

### TL;DR

Implementa exportação determinística em FCPXML 1.9 (biblioteca padrão `xml.etree.ElementTree`, zero dependências extras) convertendo um `MatchPlan` em projeto pronto para importar no DaVinci Resolve, Premiere Pro ou Kdenlive com faixa principal de B-rolls, faixa sincronizada de SFX e marcadores de lacunas (`gaps`). Validado por `pytest tests/test_export_fcpxml.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/pipeline/matcher.py` | Ler schemas `MatchPlan`, `MatchedSlot`, `GapSlot`, `SfxSuggestion` |
| CRIAR | `src/broll_factory/pipeline/export.py` | `export_match_plan_fcpxml`, conversão exata para frações racionais FCPXML e escape RFC 3986 de `file://` Windows |
| EDITAR | `src/broll_factory/pipeline/__init__.py` | Exportar `export_match_plan_fcpxml`, `SfxIngestPipeline`, `SfxSuggestion`, `attach_sfx_suggestions` |
| CRIAR | `tests/test_export_fcpxml.py` | Testes de estrutura XML 1.9, offsets/durações racionais, caminhos Windows `file:///C:/...`, SFX anexados e marcadores de gaps |
| NÃO TOCAR | `src/broll_factory/api/server.py` | Exposição HTTP/MCP acontece na Fase 4 |

**Contratos e Invariantes:**

* `src/broll_factory/pipeline/export.py`:
* `to_fcpxml_time(seconds: float, fps: int = 30) -> str`: converte segundos em fração racional alinhada ao frame (`frames = round(seconds * fps)` → `f"{frames}/{fps}s"`, retornando `"0s"` para `frames == 0`). Lança `ValueError` para `seconds` menor que `0` ou `fps` menor ou igual a `0`.
* `path_to_file_uri(path: Path) -> str`: resolve `Path` e gera URI `file:///` válida em Windows (`Path.resolve().as_uri()`) tratando espaços e acentos via percent-encoding padrão.
* `export_match_plan_fcpxml(plan: MatchPlan, output_path: Path, project_name: str = "broll_plan", fps: int = 30, width: int = 1920, height: int = 1080) -> Path`:
* Valida `project_name.strip()` não vazio, `fps in (24, 25, 30, 50, 60)` e `plan.total_cues` maior que `0` (caso contrário lança `ValueError`).
* Estrutura FCPXML 1.9 gerada com declaração `<?xml version="1.0" encoding="UTF-8"?>` e `<!DOCTYPE fcpxml>`:
* `<fcpxml version="1.9">`
* `<resources>` contendo `<format id="r1" frameDuration="1/{fps}s" width="{width}" height="{height}"/>` e um `<asset id="r{n}" src="file:///..." hasVideo="1" ...>` único (deduplicado por `file_path`) para cada B-roll e `<asset id="r{m}" src="file:///..." hasAudio="1" audioSources="1" audioChannels="2" audioRate="48000" ...>` para cada SFX.
* `<library><event name="{project_name}"><project name="{project_name}"><sequence format="r1" duration="{total}"><spine>`:
* Ordena slots (`matched` + `gaps`) cronologicamente; insere `<gap>` entre timestamps quando houver espaço vazio ou em cada `GapSlot`, anexando `<marker start="..." duration="1/{fps}s" value="GAP: {query}"/>` para o editor ver exatamente o que faltou.
* Para cada `MatchedSlot`, insere `<asset-clip ref="r{id}" offset="..." name="..." duration="..." start="0s"/>` truncando duração do clipe ao mínimo entre `slot_duration` e `asset.duration_sec` (ou preenchendo diferença com `<gap>` para não quebrar limites de mídia no DaVinci Resolve).
* Para cada `SfxSuggestion`, anexa `<asset-clip ref="r{sfx_id}" lane="-1" offset="..." name="..." duration="..." start="0s" role="effects"/>` alinhado ao `start_sec` correspondente.




* Escreve em `output_path` com `encoding="utf-8"`.





**Passos (ordem estrita):**

1. Ler `src/broll_factory/pipeline/matcher.py` e `src/broll_factory/pipeline/__init__.py`.
2. Criar `src/broll_factory/pipeline/export.py` usando exclusivamente `xml.etree.ElementTree` e `pathlib.Path`.
3. Atualizar `src/broll_factory/pipeline/__init__.py` exportando os novos símbolos das Fases 2 e 3.
4. Criar `tests/test_export_fcpxml.py` testando: parse bem-sucedido do XML gerado via `ET.fromstring`, presença de `<!DOCTYPE fcpxml>` e `version="1.9"`, deduplicação de `<asset>` em `<resources>` quando o mesmo SFX é usado 2x, cálculo exato de frações `frames/30s`, presença de `<marker>` para cada `GapSlot`, presença de `lane="-1"` e `role="effects"` para cada `SfxSuggestion`, URI com espaços no caminho e erros em `fps` inválido ou `plan` vazio.

**Edge Cases e Erros Previstos:**

* `plan.total_cues == 0` (nenhum matched nem gap) → lançar `ValueError`.
* `fps` fora de `(24, 25, 30, 50, 60)` → lançar `ValueError`.
* `MatchedSlot` com duração de janela maior que `asset.duration_sec` → limitar `asset-clip` a `asset.duration_sec` e preencher o restante com `<gap>` (evita mídia offline/erro de trim no DaVinci Resolve).
* Caminho de arquivo com espaços ou caracteres UTF-8 → gerar `file:///` corretamente escapada via `Path.as_uri()`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_export_fcpxml.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 4: API FastAPI (SFX, Upload Local e Export FCPXML), UI Web com Aba SFX e Tools MCP [P1]

### TL;DR

Adiciona `python-multipart` ao projeto, expõe endpoints HTTP para busca/ingestão/seed/upload de SFX e mídia local + exportação FCPXML, atualiza `index.html` com aba completa de Efeitos Sonoros (player `<audio>` + waveform + upload + gerar pack inicial) e adiciona tools MCP `search_sfx`, `mark_sfx_used`, `ingest_sfx` e `export_timeline_fcpxml`. Validado por `pytest tests/test_api_mcp_v3.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/pipeline/sfx.py` | Assinaturas de `SfxIngestPipeline` |
| LER | `src/broll_factory/pipeline/export.py` | Assinatura de `export_match_plan_fcpxml` |
| EDITAR | `pyproject.toml` | Adicionar dependência de runtime `python-multipart` para `UploadFile` |
| EDITAR | `src/broll_factory/api/server.py` | Adicionar endpoints SFX, upload local (SFX e vídeo/imagem), opção `include_sfx` em `/api/match-script` e `/api/export/fcpxml` |
| EDITAR | `src/broll_factory/api/static/index.html` | Adicionar seletor `Vídeos / SFX`, player de áudio com waveform, upload local drag/file-picker e botão `Gerar Pack SFX Inicial` |
| EDITAR | `src/broll_factory/mcp_server.py` | Adicionar `search_sfx`, `mark_sfx_used`, `ingest_sfx`, `export_timeline_fcpxml` e flag `include_sfx` em `match_script_brolls` |
| CRIAR | `tests/test_api_mcp_v3.py` | Testes HTTP (`TestClient`) e MCP cobrindo SFX, upload multipart, validação de extensão/tamanho e export FCPXML |

**Contratos e Invariantes:**

* `create_app` em `src/broll_factory/api/server.py` aceita parâmetro opcional retrocompatível `sfx_pipeline: SfxIngestPipeline | None = None` (instanciado automaticamente com `settings`, `repo`, `search_engine.embedder if search_engine else None` quando omitido).
* Novos endpoints em `src/broll_factory/api/server.py`:
* `GET /api/assets`: adicionar query param opcional `media_type: MediaType | None = None`.
* `POST /api/sfx/search` (body: `query: str`, `tags: list[str] | None = None`, `prefer_tags: list[str] | None = None`, `limit: int = 10`, `min_score: float = 0.0`) → `list[SearchHit]` (usa `search_engine.search_sfx` se disponível, senão `search_sfx_lexical`).
* `POST /api/sfx/seed` (query `auto_approve: bool = True`) → `list[AssetRecord]` (gera pack inicial de 8 SFX via `asyncio.to_thread`).
* `POST /api/sfx/ingest-folder` (body: `folder_path: str`, `extra_tags: list[str] = []`, `auto_approve: bool = False`, `recursive: bool = True`) → `BatchIngestReport`.
* `POST /api/sfx/ingest-url` (body: `url: str`, `start_sec: float | None = None`, `end_sec: float | None = None`, `title: str | None = None`, `extra_tags: list[str] = []`, `auto_approve: bool = False`) → `201 AssetRecord`.
* `POST /api/upload/sfx` (multipart: `file: UploadFile`, `title: str = ""`, `description: str = ""`, `tags: str = ""` separados por vírgula, `auto_approve: bool = False`): valida extensão em `SUPPORTED_AUDIO_EXTENSIONS` e limite de `50 MB` (`400`/`413` se exceder), salva temporário seguro sem usar path do cliente (apenas `Path(file.filename).suffix.lower()`), delega para `sfx_pipeline.ingest_file` e remove temporário em `finally`.
* `POST /api/upload/media` (multipart: `file: UploadFile`, `tags: str = ""`, `ken_burns: bool = True`, `auto_approve: bool = False`): aceita vídeo (`.mp4`, `.mov`, `.mkv`, `.webm`) ou imagem (`.png`, `.jpg`, `.jpeg`, `.webp`, limite `500 MB`), normaliza via `normalize_video` ou `image_to_ken_burns`, registra no banco (`media_type="video"`), gera thumb, indexa e retorna `201 AssetRecord`.
* `POST /api/match-script`: adicionar flag opcional `include_sfx: bool = True` (quando `True`, executa `attach_sfx_suggestions`).
* `POST /api/export/fcpxml` (body: `plan: MatchPlan`, `project_name: str = "broll_plan"`, `fps: int = 30`) → retorna `Response(content=xml_bytes, media_type="application/xml", headers={"Content-Disposition": ...})` removendo arquivo temporário em `finally`.


* Novas tools em `src/broll_factory/mcp_server.py`:
* `search_sfx(query: str, tags: list[str] | None = None, prefer_tags: list[str] | None = None, limit: int = 5) -> list[dict[str, object]]`
* `mark_sfx_used(asset_id: int) -> dict[str, object]` (valida que asset existe e tem `media_type == "sfx"`, caso contrário lança `ValueError`/`AssetNotFoundError`).
* `ingest_sfx(source: str, extra_tags: list[str] | None = None, auto_approve: bool = False) -> dict[str, object]` (aceita URL `http(s)://`, caminho de arquivo ou pasta local).
* `export_timeline_fcpxml(srt_content: str, output_path: str, project_name: str = "broll_plan", fps: int = 30, include_sfx: bool = True, min_score: float | None = None) -> dict[str, object]` (gera o `MatchPlan`, anexa SFX se `include_sfx=True`, grava `.fcpxml` em `output_path` e retorna caminho + resumo de cobertura e contagem de SFX/gaps).
* Atualizar `match_script_brolls` aceitando `include_sfx: bool = True`.



**Passos (ordem estrita):**

1. Ler `pyproject.toml`, `src/broll_factory/pipeline/sfx.py`, `src/broll_factory/pipeline/export.py`, `src/broll_factory/api/server.py`, `src/broll_factory/api/static/index.html` e `src/broll_factory/mcp_server.py`.
2. Editar `pyproject.toml` adicionando `python-multipart` em `dependencies` (e instalar no ambiente atual se necessário antes de rodar testes).
3. Atualizar `src/broll_factory/api/server.py` com todos os novos endpoints, validações fail-closed de extensão/tamanho e limpeza de arquivos temporários em `finally`.
4. Atualizar `src/broll_factory/api/static/index.html` adicionando:
* Alternador `Vídeos` / `Efeitos Sonoros (SFX)` no Inbox e na Busca.
* Card de SFX exibindo imagem de waveform (`/thumbs/{id}`) + player `<audio controls preload="metadata" src="/media/{id}">` + atalho `Space` para tocar/pausar o áudio ativo quando fora de inputs.
* Painel de Upload Local (aceita áudio para `/api/upload/sfx` ou vídeo/print para `/api/upload/media`) e botão `Gerar Pack SFX Inicial (8 efeitos)`.
* Botões rápidos de tags `sfx:whoosh`, `sfx:pop`, `sfx:click`, `sfx:impact`, `sfx:riser`, `sfx:glitch`, `sfx:typing`, `sfx:notification`.


5. Atualizar `src/broll_factory/mcp_server.py` com funções puras testáveis por baixo de cada `@mcp.tool()`.
6. Criar `tests/test_api_mcp_v3.py` testando: `/api/sfx/seed`, `/api/sfx/search`, `/api/upload/sfx` (WAV válido + extensão `.exe` rejeitada com 400), `/api/upload/media` (PNG `1000x800` convertido para Ken Burns), `/api/match-script` com `include_sfx=True`, `/api/export/fcpxml` retornando XML válido, e todas as novas tools MCP (`search_sfx`, `mark_sfx_used` rejeitando ID de vídeo, `ingest_sfx` e `export_timeline_fcpxml`).

**Edge Cases e Erros Previstos:**

* Upload de arquivo com extensão não permitida (ex.: `.exe`, `.txt`) → retornar HTTP `400` antes de gravar no disco definitivo.
* Upload com `filename` contendo `../../evil.wav` → ignorar nome do caminho e gerar nome seguro com `uuid4().hex + suffix`.
* `mark_sfx_used` via MCP chamado com `asset_id` de um vídeo (`media_type="video"`) → lançar `ValueError` explícito.
* `/api/export/fcpxml` com `plan` vazio → retornar HTTP `400`.
* `POST /api/sfx/ingest-folder` com diretório inexistente → retornar HTTP `400`/`404`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_api_mcp_v3.py tests/test_api_mcp_v2.py tests/test_api_and_mcp.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 5: Manutenção de `sfx_dir` e CLI `v0.3.0` (`seed-sfx`, `ingest-sfx`, `search-sfx`, `export-fcpxml`, `mcp-config`) [P1]

### TL;DR

Estende `garbage_collect` para auditar também `settings.sfx_dir` e adiciona na CLI os subcomandos de efeitos sonoros, exportação FCPXML e gerador de JSON de configuração MCP com caminho absoluto Windows. Validado por `pytest tests/test_cli_v3.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/pipeline/sfx.py` | Conectar subcomandos `seed-sfx` e `ingest-sfx` |
| LER | `src/broll_factory/pipeline/export.py` | Conectar subcomando `export-fcpxml` |
| EDITAR | `src/broll_factory/pipeline/maintenance.py` | Incluir `sfx_dir` na varredura de arquivos órfãos de `garbage_collect` |
| EDITAR | `src/broll_factory/cli.py` | Adicionar `seed-sfx`, `ingest-sfx`, `search-sfx`, `export-fcpxml`, `mcp-config` e flag `--no-sfx` em `match-script` |
| CRIAR | `tests/test_cli_v3.py` | Testes de `gc` em `sfx_dir` e dos 5 novos subcomandos CLI |

**Contratos e Invariantes:**

* `src/broll_factory/pipeline/maintenance.py`:
* `garbage_collect`: além de `settings.media_dir` e `settings.thumb_dir`, varrer `settings.sfx_dir` verificando arquivos não referenciados por `assets.file_path`, listando-os em `orphan_sfx_files: list[str]` em `GcReport` (com default `Field(default_factory=list)` mantendo retrocompatibilidade) e removendo somente quando `dry_run=False`.


* Novos subcomandos em `src/broll_factory/cli.py`:
* `broll-factory seed-sfx [--inbox] [--no-embed] [--json]`: gera pack inicial de 8 SFX (aprovados por padrão, ou `inbox` se `--inbox` passado).
* `broll-factory ingest-sfx <source> [--tag TAG ...] [--start SEC] [--end SEC] [--title TEXT] [--approve] [--no-embed]`: detecta se `<source>` é URL `http(s)://`, arquivo local ou diretório local e aciona `ingest_url`/`ingest_file`/`ingest_folder`.
* `broll-factory search-sfx "<query>" [--tag TAG ...] [--prefer-tag TAG ...] [--limit 5] [--json]`: busca SFX via `search_sfx` ou `search_sfx_lexical` (funciona mesmo sem `.[ai]`).
* `broll-factory export-fcpxml --srt <file.srt> --out <timeline.fcpxml> [--project-name broll_plan] [--fps 30] [--min-score 0.22] [--no-sfx]`: executa `parse_srt` → `group_cues_into_windows` → `match_cues` → `attach_sfx_suggestions` (salvo `--no-sfx`) → `export_match_plan_fcpxml`.
* `broll-factory mcp-config [--project-dir <dir>]`: imprime JSON pronto para colar em clientes MCP apontando `command` para o caminho absoluto de `abrir-mcp.bat` no Windows (ou `sys.executable -m broll_factory.cli mcp` se `--use-python` for passado), com `args: []` e `cwd` resolvido.
* Atualizar `broll-factory match-script` adicionando flag `--no-sfx` (default inclui sugestões de SFX no plano).



**Passos (ordem estrita):**

1. Ler `src/broll_factory/pipeline/maintenance.py`, `src/broll_factory/cli.py`, `src/broll_factory/pipeline/sfx.py` e `src/broll_factory/pipeline/export.py`.
2. Atualizar `src/broll_factory/pipeline/maintenance.py` para cobrir `settings.sfx_dir` em `garbage_collect`.
3. Atualizar `src/broll_factory/cli.py` adicionando os 5 novos subcomandos e `--no-sfx` em `match-script`.
4. Criar `tests/test_cli_v3.py` testando: `garbage_collect` identificando e removendo `.wav` órfão em `sfx_dir` (respeitando `dry_run`), `seed-sfx --no-embed --json`, `ingest-sfx` em arquivo e pasta, `search-sfx` em modo lexical sem embedder, `export-fcpxml` gerando XML válido a partir de `.srt` temporário e `mcp-config` produzindo JSON parseável contendo `broll-factory`.

**Edge Cases e Erros Previstos:**

* `ingest-sfx` com caminho inexistente que não começa com `http://`/`https://` → retornar exit code `1` com mensagem clara em `stderr`.
* `export-fcpxml` com `--fps 45` (inválido) ou `--srt` inexistente → retornar exit code `1` sem traceback poluído.
* `garbage_collect` quando `sfx_dir` ainda não existe em disco → tratar como lista vazia sem lançar `FileNotFoundError`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_cli_v3.py tests/test_maintenance_and_cli_v2.py tests/test_cli.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 6: Scripts `.bat` Windows 1-Clique, Bump `v0.3.0`, Auditoria Final, `repomix` e Release [P2]

### TL;DR

Cria os 4 launchers `.bat` autocontidos para Windows 11 (instalação automática com detecção de GPU NVIDIA CUDA + Playwright + FFmpeg + init + starter SFX, abertura da UI com espera por `/api/health`, atualização rápida do `yt-dlp`/pacote e wrapper limpo para MCP), atualiza versão para `0.3.0`, valida a codebase, gera `repomix` e executa release `v0.3.0`. Validado por `pytest tests/test_bat_scripts.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `pyproject.toml` | Verificar versão atual `0.2.0` e dependências finais |
| LER | `repomix.config.json` | Confirmar exclusões (incluir `*.wav`, `*.mp3`, `*.flac`, `*.fcpxml`) |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.3.0"` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.3.0"` |
| EDITAR | `.env.example` | Documentar `SFX_TARGET_LUFS=-16.0`, `SFX_TRUE_PEAK_DB=-1.5` e `TORCH_CUDA_INDEX_URL` |
| EDITAR | `repomix.config.json` | Garantir exclusão de `*.wav`, `*.mp3`, `*.ogg`, `*.flac`, `*.fcpxml`, `data/**`, `.venv/**`, `dist/**` |
| CRIAR | `instalar.bat` | Instalador 1-clique Windows (venv, PyTorch CUDA se `nvidia-smi` OK, pacote, Chromium, FFmpeg check, `.env`, `init`, `seed-sfx`, `doctor`) |
| CRIAR | `abrir.bat` | Launcher 1-clique que verifica `.venv`, sobe `broll-factory serve` se porta livre, aguarda `/api/health` e abre navegador |
| CRIAR | `atualizar.bat` | Atualiza `yt-dlp`, reinstala pacote editável e executa `broll-factory doctor` |
| CRIAR | `abrir-mcp.bat` | Wrapper silencioso (`@echo off`, zero saída em stdout) executando `.venv\Scripts\broll-factory.exe mcp` |
| CRIAR | `tests/test_bat_scripts.py` | Testes estáticos de integridade dos 4 `.bat` (existência, ASCII puro, `cd /d "%~dp0"`, zero `echo`/`pause` em `abrir-mcp.bat`, checagem de `errorlevel`) |

**Contratos e Invariantes:**

* Regras obrigatórias para TODOS os arquivos `.bat`:
* Somente caracteres ASCII (evita corrupção de acentos em terminais Windows `cp850`/`cp1252`).
* Sempre iniciar com `@echo off`, `setlocal enabledelayedexpansion` e `cd /d "%~dp0"`.
* Nunca assumir que `python` está no diretório atual; validar presença de `py -3.11`, `py -3` ou `python` em `instalar.bat`.


* Comportamento determinístico de cada `.bat`:
* `instalar.bat`:
1. Detecta Python 3.11+ (`py -3.11`, fallback `py -3`, fallback `python`) e valida versão maior ou igual a `3.11` via one-liner Python (`sys.exit(0 if sys.version_info >= (3,11) else 1)`). Em falha, exibe instrução de instalação e sai com `pause` + `exit /b 1`.
2. Cria `.venv` caso não exista e atualiza `pip`.
3. Verifica `where nvidia-smi >nul 2>&1`; se disponível, roda `nvidia-smi >nul 2>&1` e, se exit code `0`, instala PyTorch CUDA (`"%VENV_PY%" -m pip install --upgrade torch --index-url %TORCH_CUDA_INDEX_URL%` com default `[https://download.pytorch.org/whl/cu124](https://download.pytorch.org/whl/cu124)`) antes de instalar o projeto.
4. Instala `pip install -e ".[ai,dev]"` (aceita argumento `--no-ai` para instalar apenas `pip install -e .` sem PyTorch).
5. Executa `"%VENV_PY%" -m playwright install chromium`.
6. Verifica `where ffmpeg >nul 2>&1`; se ausente, tenta `where winget >nul 2>&1` e informa/orienta comando `winget install -e --id Gyan.FFmpeg` sem mascarar falha.
7. Copia `.env.example` para `.env` somente se `.env` não existir.
8. Executa `"%VENV_EXE%" init`, `"%VENV_EXE%" seed-sfx --no-embed` e `"%VENV_EXE%" doctor`.
9. Encerra com mensagem clara e `pause`.


* `abrir.bat`:
1. Valida existência de `.venv\Scripts\broll-factory.exe` (se ausente, orienta executar `instalar.bat`, `pause` e `exit /b 1`).
2. Lê `API_HOST` (default `127.0.0.1`) e `API_PORT` (default `8765`) do `.env` se existir.
3. Testa se `http://%API_HOST%:%API_PORT%/api/health` já responde usando one-liner Python com `urllib.request` (timeout 1s):
* Se já estiver rodando, apenas abre o navegador com `start "" "http://%API_HOST%:%API_PORT%"` e encerra limpo.
* Se não estiver rodando, inicia em segundo plano um waiter Python (aguarda até 20s por `/api/health` e executa `webbrowser.open(...)`) e inicia em primeiro plano `"%VENV_EXE%" serve --host %API_HOST% --port %API_PORT%` (mantendo logs visíveis no console e encerramento limpo via `Ctrl+C`).




* `atualizar.bat`:
1. Valida `.venv\Scripts\python.exe`.
2. Atualiza `yt-dlp` (`pip install --upgrade yt-dlp`) e reinstala o pacote (`pip install -e . --no-deps`), depois executa `broll-factory doctor` e `pause`.


* `abrir-mcp.bat`:
1. `@echo off`, `setlocal`, `cd /d "%~dp0"`.
2. **Proibido** imprimir qualquer texto em `stdout` ou chamar `pause` (protocolo MCP stdio exige `stdout` 100% JSON-RPC).
3. Se `.venv\Scripts\broll-factory.exe` não existir, escreve erro apenas em `stderr` (`1>&2`) e retorna `exit /b 1`.
4. Executa `".venv\Scripts\broll-factory.exe" mcp %*` e propaga `exit /b %errorlevel%`.





**Passos (ordem estrita):**

1. Ler `pyproject.toml`, `src/broll_factory/__init__.py`, `.env.example`, `repomix.config.json` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Atualizar `pyproject.toml` (`0.3.0`), `src/broll_factory/__init__.py` (`0.3.0`), `.env.example` e `repomix.config.json`.
3. Criar `instalar.bat`, `abrir.bat`, `atualizar.bat` e `abrir-mcp.bat` com quebras de linha CRLF e texto estritamente ASCII.
4. Criar `tests/test_bat_scripts.py` validando para os 4 scripts: existência, codificação ASCII estrita, presença de `@echo off` e `cd /d "%~dp0"`, presença de `nvidia-smi` e `playwright install chromium` em `instalar.bat`, ausência de `pause` e de `echo` não redirecionado para `stderr` em `abrir-mcp.bat`, e presença de `/api/health` em `abrir.bat`.
5. Executar auditoria final de limpeza/DRY em `src/` e `tests/` e rodar a suíte completa `ruff check . && mypy src tests && pytest -q`.
6. Executar `repomix` (ou `npx -y repomix` se não estiver no `PATH`) verificando que o empacotamento foi atualizado sem arquivos binários de mídia/áudio nem `.venv`.
7. Executar o fluxo de release `v0.3.0`:
* Limpar artefatos antigos de `dist/` e executar `python -m build`, verificando criação de `dist/broll_factory-0.3.0-py3-none-any.whl` e `dist/broll_factory-0.3.0.tar.gz`.
* Se o repositório Git estiver configurado e limpo após commit da release, criar tag anotada `v0.3.0` (`git tag -a v0.3.0 -m "Release v0.3.0"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que o build local e a tag `v0.3.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* `abrir.bat` clicado duas vezes seguidas → segunda execução detecta `/api/health` ativo e apenas abre a aba no navegador sem erro de porta ocupada (`WinError 10048`).
* `instalar.bat` rodado em máquina sem GPU NVIDIA → pula etapa CUDA de forma explícita e instala dependências padrão sem falhar.
* `abrir-mcp.bat` emitindo qualquer banner em `stdout` → quebraria handshake JSON-RPC; validado por teste automatizado em `tests/test_bat_scripts.py`.
* `repomix` ou `npx` indisponível → parar no Circuit Breaker reportando a ausência do binário.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && npx -y repomix && python -m build`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada, arquivo do `repomix` atualizado sem `data/` nem `.venv/` nem arquivos de áudio/vídeo, artefatos `dist/broll_factory-0.3.0*.whl` e `.tar.gz` criados e tag `v0.3.0` confirmada via `git tag -l v0.3.0` (quando em repositório Git). 
