## TL;DR

* **Objetivo:** Expandir o `broll-factory` (`v0.9.0` → `v0.10.0`) com motor unificado de customização visual e efeitos (`CardStyleConfig`, presets de estilo, 9 efeitos de entrada, 4 de saída, 9 de movimento, 4 de destaque, 3 proporções `16:9`/`9:16`/`1:1` e looks/transições FFmpeg em passada única), 6 novos templates offline de B-rolls (`stat`, `comparison`, `chart`, `code`, `list_timeline`, `social_comment`), persistência de presets próprios no SQLite, API/CLI/MCP unificados e uma WebUI profundamente melhorada com Estúdio Visual de Cards (`card_studio.js`), scrubber de preview, swatches de cor, exemplos em 1 clique e paleta de comandos (`Ctrl+K`).
* **Plano:** 6 fases em ordem sequencial (`Fase 1` → `Fase 6`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix` atualizado + release `v0.10.0` concluída com PASS

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; usar CDN externa ou `innerHTML` com dados dinâmicos; quebrar marcadores/IDs validados pelos testes existentes.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` / `encoding="utf-8-sig"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Motor Unificado de Estilo/Efeitos de Cards (`_common.js`, `styles_config.py`) e Novos Efeitos FFmpeg (`ffmpeg.py`) [P0]

### TL;DR

Cria `render/styles_config.py` (`CardStyleConfig`, `CARD_STYLE_PRESETS`, `ASPECT_DIMENSIONS`), evolui `_common.js` e os 3 templates existentes (`tweet_card`, `headline_card`, `quote_card`) para suportar customização visual completa e novos efeitos de entrada/saída/movimento/destaque mantendo 100% de retrocompatibilidade, e adiciona novos movimentos Ken Burns + looks/transições FFmpeg em passada única em `media/ffmpeg.py`. Validado por `pytest tests/test_card_styles_and_ffmpeg_effects_v10.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/renderer.py` | Confirmar payloads atuais de Tweet/Headline/Quote e `RenderOptions` |
| CRIAR | `src/broll_factory/render/styles_config.py` | `CardTheme`, `CardBackgroundStyle`, `CardFontFamily`, `CardCornerRadius`, `CardShadowIntensity`, `CardEntryEffect`, `CardExitEffect`, `CardMotionEffect`, `CardHighlightStyle`, `AspectPreset`, `CardStyleConfig`, `CARD_STYLE_PRESETS` e `resolve_aspect_dimensions` |
| EDITAR | `src/broll_factory/render/templates/_common.js` | Adicionar `applyCardStyle`, `applyCardMotionV2` (9 entradas, 4 saídas, 9 movimentos, 4 highlights), `appendBadgeAndWatermark` e mapeamento retrocompatível de `camera_preset` |
| EDITAR | `src/broll_factory/render/templates/tweet_card.html` | Integrar `Common.applyCardStyle` e `Common.applyCardMotionV2` + `style` opcional sem quebrar payloads legados |
| EDITAR | `src/broll_factory/render/templates/headline_card.html` | Integrar `Common.applyCardStyle` e `Common.applyCardMotionV2` + `style` opcional sem quebrar payloads legados |
| EDITAR | `src/broll_factory/render/templates/quote_card.html` | Integrar `Common.applyCardStyle` e `Common.applyCardMotionV2` + `style` opcional sem quebrar payloads legados |
| EDITAR | `src/broll_factory/media/ffmpeg.py` | Expandir `KenBurnsMotion` (12 movimentos) e adicionar `VideoLookEffect` e `VideoTransitionEffect` em passada única em `normalize_video` e `image_to_ken_burns` |
| EDITAR | `src/broll_factory/media/__init__.py` | Exportar `VideoLookEffect` e `VideoTransitionEffect` |
| CRIAR | `tests/test_card_styles_and_ffmpeg_effects_v10.py` | Testes de validação de `CardStyleConfig`, todos os presets, resolução `16:9`/`9:16`/`1:1`, efeitos em `tweet_card`/`headline_card`/`quote_card` e looks/transições/motions FFmpeg |

**Contratos e Invariantes:**

* `src/broll_factory/render/styles_config.py`:
* `CardTheme = Literal["dark", "light", "midnight", "slate", "paper", "neon", "glass"]`
* `CardBackgroundStyle = Literal["radial", "mesh", "grid", "dots", "solid", "transparent"]`
* `CardFontFamily = Literal["sans", "serif", "mono", "editorial"]`
* `CardCornerRadius = Literal["sharp", "rounded", "pill"]`
* `CardShadowIntensity = Literal["none", "soft", "deep", "glow"]`
* `CardEntryEffect = Literal["pop_back", "slide_up", "slide_left", "slide_right", "fade_scale", "flip_in", "blur_reveal", "typewriter", "none"]`
* `CardExitEffect = Literal["none", "fade_out", "slide_down", "zoom_out"]`
* `CardMotionEffect = Literal["gentle_float", "zoom_in", "zoom_out", "pan_left", "pan_right", "tilt_3d", "breathe", "ken_burns_subtle", "static", "center"]`
* `CardHighlightStyle = Literal["marker", "underline", "box", "glow"]`
* `AspectPreset = Literal["landscape_16_9", "portrait_9_16", "square_1_1"]`
* `ASPECT_DIMENSIONS: dict[AspectPreset, tuple[int, int]] = {"landscape_16_9": (1920, 1080), "portrait_9_16": (1080, 1920), "square_1_1": (1080, 1080)}`
* `CardStyleConfig(BaseModel)`:
* `theme: CardTheme = "dark"`
* `accent_color: str = "#1d9bf0"` (validado por regex `^#[0-9a-fA-F]{6}$`, normalizado para lowercase; `ValueError` em cor inválida)
* `background_style: CardBackgroundStyle = "radial"`
* `font_family: CardFontFamily = "sans"`
* `corner_radius: CardCornerRadius = "rounded"`
* `shadow_intensity: CardShadowIntensity = "deep"`
* `entry_effect: CardEntryEffect = "pop_back"`
* `exit_effect: CardExitEffect = "none"`
* `motion_effect: CardMotionEffect = "gentle_float"`
* `highlight_style: CardHighlightStyle = "marker"`
* `border_glow: bool = False`
* `badge_label: str = ""` (máximo 48 chars)
* `watermark_text: str = ""` (máximo 48 chars)
* `alpha: bool = False`


* `CARD_STYLE_PRESETS: dict[str, CardStyleConfig]`: 7 presets prontos (`tech_dark`, `editorial_light`, `ai_neon`, `minimal_paper`, `cinematic_slate`, `glass_dark`, `alert_amber`).
* `resolve_aspect_dimensions(aspect: AspectPreset) -> tuple[int, int]`: valida e retorna `(width, height)`.


* `src/broll_factory/render/templates/_common.js`:
* Preserva todas as funções existentes (`clamp01`, `easeOutBack`, `easeInOut`, `el`, `waitForImages`, `appendHighlighted`, `resolveCameraPreset`, `applyCardMotion`) sem alterar assinaturas antigas.
* `applyCardStyle(cardEl, styleObj, payload)`:
* Aplica CSS custom properties no `document.documentElement` e no `cardEl` (`--accent`, `--card-bg`, `--card-fg`, `--card-muted`, `--card-border`, `--card-radius`, `--card-shadow`, `--card-font`), aplica classes de tema e fundo (`bg-radial`, `bg-mesh`, `bg-grid`, `bg-dots`, `bg-solid`, `alpha`) usando exclusivamente CSS inline/variáveis offline (zero CDN).
* Se `styleObj.badge_label` preenchido, insere pill `.broll-kicker` no topo do `cardEl` via `el()`.
* Se `styleObj.watermark_text` preenchido, insere `.broll-watermark` discreto no canto do `#stage` via `el()`.


* `applyCardMotionV2(cardEl, markEl, styleObj, frameIndex, totalFrames)`:
* Calcula `t = clamp01(frameIndex / Math.max(1, totalFrames - 1))`.
* Compõe determinísticamente `entry_effect` (`0.0 → 0.16`), `motion_effect` (`0.16 → 0.88`) e `exit_effect` (`0.88 → 1.0`, quando `!= "none"`), aplicando `transform`, `opacity`, `filter: blur(...)` (apenas em `blur_reveal`) e `highlight_style` em `markEl` (`marker` gradiente horizontal, `underline` barra inferior crescente, `box` fundo preenchido, `glow` brilho suave).




* `src/broll_factory/media/ffmpeg.py`:
* `KenBurnsMotion = Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "diagonal_kb", "zoom_in_slow", "zoom_out_slow", "diagonal_tl_br", "diagonal_br_tl", "pan_up", "pan_down", "static"]`
* `VideoLookEffect = Literal["none", "cinematic_warm", "cinematic_cool", "noir_bw", "high_contrast", "vignette", "tech_cyan"]`
* `VideoTransitionEffect = Literal["none", "fade_in", "fade_out", "fade_in_out"]`
* Helper `_video_look_filters(look_effect: VideoLookEffect) -> list[str]` e `_video_transition_filters(transition_effect: VideoTransitionEffect, duration_sec: float | None) -> list[str]` anexados na mesma cadeia `-vf`/`-filter_complex` de `normalize_video` e `image_to_ken_burns` (passada única, zero re-encode extra).
* Validação fail-closed para `look_effect` e `transition_effect` inválidos (`ValueError`).



**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/renderer.py`, `src/broll_factory/render/templates/_common.js`, `src/broll_factory/render/templates/tweet_card.html`, `src/broll_factory/render/templates/headline_card.html`, `src/broll_factory/render/templates/quote_card.html`, `src/broll_factory/media/ffmpeg.py` e `src/broll_factory/media/__init__.py`.
2. Criar `src/broll_factory/render/styles_config.py`.
3. Atualizar `src/broll_factory/render/templates/_common.js` e os 3 templates (`tweet_card.html`, `headline_card.html`, `quote_card.html`) garantindo retrocompatibilidade total quando `payload.style` não for informado.
4. Atualizar `src/broll_factory/media/ffmpeg.py` e `src/broll_factory/media/__init__.py` adicionando os novos `KenBurnsMotion`, `VideoLookEffect` e `VideoTransitionEffect`.
5. Criar `tests/test_card_styles_and_ffmpeg_effects_v10.py` validando `CardStyleConfig` (cores válidas e hex inválido → `ValidationError`), todos os 7 `CARD_STYLE_PRESETS`, `render_preview_png` em `tweet_card`/`headline_card`/`quote_card` com `style` customizado (incluindo `portrait_9_16` e `entry_effect="flip_in"`), e `normalize_video`/`image_to_ken_burns` com novos `motion`, `look_effect` e `transition_effect`.

**Edge Cases e Erros Previstos:**

* `CardStyleConfig(accent_color="red")` ou `"#12345"` → `ValidationError` (exigir `#RRGGBB`).
* `normalize_video(..., look_effect="invalido")` ou `transition_effect="invalido"` → `ValueError`.
* `transition_effect="fade_in_out"` em vídeo curto (`0.4s`) → ajustar duração do fade para `min(0.4, duration_sec / 3)` evitando sobreposição ou `st < 0` no filtro `fade` do FFmpeg.
* Template legado chamado com `theme="light", alpha=True` sem campo `style` → mantém comportamento idêntico à v0.9.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_card_styles_and_ffmpeg_effects_v10.py tests/test_ffmpeg.py tests/test_media_quality_v6.py tests/test_renderer.py tests/test_templates_and_parallel.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 2: 6 Novos Templates HTML de Cards de B-Roll e Registro Unificado (`render/cards.py`, `renderer.py`) [P1]

### TL;DR

Implementa os 6 novos templates offline de B-roll (`stat_card.html`, `comparison_card.html`, `chart_card.html`, `code_card.html`, `list_timeline_card.html`, `social_comment_card.html`) e cria o registro centralizado `render/cards.py` com modelos Pydantic tipados, exemplos prontos (`CARD_EXAMPLES`), funções `render_card`/`preview_card_png` e wrappers dedicados em `renderer.py`. Validado por `pytest tests/test_new_cards_v10.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/styles_config.py` | Reutilizar `CardStyleConfig`, `CARD_STYLE_PRESETS`, `resolve_aspect_dimensions` |
| LER | `src/broll_factory/render/templates/_common.js` | Reutilizar helpers DOM, `applyCardStyle` e `applyCardMotionV2` |
| CRIAR | `src/broll_factory/render/templates/stat_card.html` | Card KPI / Big Number / Benchmark com contador animado, delta badge e barra opcional |
| CRIAR | `src/broll_factory/render/templates/comparison_card.html` | Card Comparação / Versus (`Antes vs Depois`, `A vs B`, `Prós vs Contras`) com destaque de vencedor |
| CRIAR | `src/broll_factory/render/templates/chart_card.html` | Card Gráfico de barras horizontais/verticais SVG puro com crescimento sincronizado por frame |
| CRIAR | `src/broll_factory/render/templates/code_card.html` | Card Código / Terminal / Prompt com janela estilo editor, syntax highlight seguro via DOM, `typewriter` e destaque de linhas |
| CRIAR | `src/broll_factory/render/templates/list_timeline_card.html` | Card Lista / Checklist / Passo-a-passo / Timeline cronológica com revelação sequencial de itens |
| CRIAR | `src/broll_factory/render/templates/social_comment_card.html` | Card Comentário/Post multi-plataforma (`youtube`, `reddit`, `linkedin`, `github`, `callout`, `definition`) |
| CRIAR | `src/broll_factory/render/cards.py` | Modelos Pydantic dos 6 novos cards, `CardKind` (9 tipos), `CARD_REGISTRY`, `CARD_EXAMPLES`, `get_card_catalog`, `render_card`, `preview_card_png` |
| EDITAR | `src/broll_factory/render/renderer.py` | Adicionar campo opcional `style: CardStyleConfig |
| EDITAR | `src/broll_factory/render/__init__.py` | Exportar todos os novos payloads, `CardKind`, `CardStyleConfig`, `CARD_STYLE_PRESETS`, `render_card`, `preview_card_png`, `get_card_catalog` |
| CRIAR | `tests/test_new_cards_v10.py` | Testes de preview PNG + vídeo MP4 curto para todos os 6 novos cards (incluindo `alpha=True`, `portrait_9_16`, `CARD_EXAMPLES`, validações fail-closed e ausência de `innerHTML`/CDN nos 6 HTMLs) |

**Contratos e Invariantes:**

* Todos os 6 novos templates em `src/broll_factory/render/templates/` DEVEM:
* Carregar `<script src="_common.js"></script>` (zero CDN externa, zero `innerHTML`).
* Implementar `window.__initTemplate(payload) -> Promise<true>` e `window.__renderFrame(frameIndex, totalFrames) -> true`.
* Suportar `payload.style` (`CardStyleConfig`), `payload.alpha`, `16:9` / `9:16` / `1:1` (layout responsivo em `%`/`vw`/`vh` que funciona tanto em paisagem quanto em retrato!).


* Modelos Pydantic em `src/broll_factory/render/cards.py`:
* `CardKind = Literal["tweet", "headline", "quote", "stat", "comparison", "chart", "code", "list_timeline", "social_comment"]`
* `StatCardPayload(BaseModel)`: `label: str`, `value: float`, `prefix: str = ""`, `suffix: str = ""`, `decimals: int = Field(default=0, ge=0, le=4)`, `delta_text: str = ""`, `delta_direction: Literal["up", "down", "neutral"] = "up"`, `subtitle: str = ""`, `source_label: str = ""`, `progress_pct: float | None = Field(default=None, ge=0.0, le=100.0)`, `animate_counter: bool = True`, `alpha: bool = False`, `style: CardStyleConfig | None = None`.
* `ComparisonItem(BaseModel)`: `label: str`, `left_value: str`, `right_value: str`, `winner: Literal["none", "left", "right"] = "none"`.
* `ComparisonCardPayload(BaseModel)`: `title: str`, `left_title: str`, `right_title: str`, `items: list[ComparisonItem]` (min 1, max 8), `subtitle: str = ""`, `source_label: str = ""`, `highlight_side: Literal["none", "left", "right"] = "none"`, `alpha: bool = False`, `style: CardStyleConfig | None = None`.
* `ChartBarItem(BaseModel)`: `label: str`, `value: float` (`>= 0`), `display_value: str = ""`, `highlighted: bool = False`, `color: str = ""`.
* `ChartCardPayload(BaseModel)`: `title: str`, `items: list[ChartBarItem]` (min 2, max 10), `chart_orientation: Literal["horizontal", "vertical"] = "horizontal"`, `unit: str = ""`, `subtitle: str = ""`, `source_label: str = ""`, `alpha: bool = False`, `style: CardStyleConfig | None = None`.
* `CodeCardPayload(BaseModel)`: `code: str`, `title: str = "terminal"`, `language: Literal["python", "javascript", "bash", "json", "prompt", "text"] = "python"`, `highlight_lines: list[int] = Field(default_factory=list)` (1-based), `output_text: str = ""`, `typewriter: bool = True`, `show_line_numbers: bool = True`, `alpha: bool = False`, `style: CardStyleConfig | None = None`.
* `ListTimelineItem(BaseModel)`: `title: str`, `detail: str = ""`, `marker: str = ""` (número, data ou emoji/símbolo), `done: bool = False`.
* `ListTimelineCardPayload(BaseModel)`: `title: str`, `items: list[ListTimelineItem]` (min 1, max 8), `layout: Literal["checklist", "numbered", "timeline"] = "numbered"`, `subtitle: str = ""`, `source_label: str = ""`, `stagger_reveal: bool = True`, `alpha: bool = False`, `style: CardStyleConfig | None = None`.
* `SocialCommentCardPayload(BaseModel)`: `platform: Literal["youtube", "reddit", "linkedin", "github", "callout", "definition"] = "youtube"`, `author_name: str`, `author_meta: str = ""` (handle, subreddit, cargo ou termo), `text: str`, `highlight_phrase: str | None = None`, `likes: int | None = None`, `replies_count: int | None = None`, `reply_author: str = ""`, `reply_text: str = ""`, `created_at: str = ""`, `alpha: bool = False`, `style: CardStyleConfig | None = None`.


* `render_card(kind: CardKind, payload: BaseModel | Mapping[str, object], output_path: Path, options: RenderOptions | None = None, *, style_preset: str | None = None, aspect_preset: AspectPreset = "landscape_16_9", cancel_event: threading.Event | None = None) -> MediaInfo`:
* Valida `kind` em `CARD_REGISTRY` (`ValueError` se desconhecido) e valida `payload` contra o modelo Pydantic daquele `kind`.
* Se `style_preset` informado e `payload.style is None`, aplica `CARD_STYLE_PRESETS[style_preset]` (`ValueError` se preset desconhecido).
* Resolve `(width, height)` via `resolve_aspect_dimensions(aspect_preset)` quando `options` não sobrescrever explicitamente.


* `preview_card_png(kind: CardKind, payload: BaseModel | Mapping[str, object], output_png: Path, *, sample_t: float = 0.5, style_preset: str | None = None, aspect_preset: AspectPreset = "landscape_16_9", alpha: bool | None = None) -> Path`.
* `get_card_catalog(custom_presets: Mapping[str, CardStyleConfig] | None = None) -> dict[str, object]`: retorna catálogo estruturado de todos os 9 tipos de cards (com `kind`, `label`, `description`, `default_tag`, `example`), todos os presets de estilo (built-in + custom), efeitos de entrada/saída/movimento/destaque, looks FFmpeg e proporções.

**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/styles_config.py`, `src/broll_factory/render/templates/_common.js`, `src/broll_factory/render/renderer.py` e `src/broll_factory/render/__init__.py`.
2. Criar os 6 templates HTML (`stat_card.html`, `comparison_card.html`, `chart_card.html`, `code_card.html`, `list_timeline_card.html`, `social_comment_card.html`) — todos offline, seguros contra XSS (zero `innerHTML`) e responsivos em `16:9`/`9:16`/`1:1`.
3. Criar `src/broll_factory/render/cards.py` com modelos, `CARD_REGISTRY`, `CARD_EXAMPLES`, `get_card_catalog`, `render_card`, `preview_card_png`.
4. Atualizar `src/broll_factory/render/renderer.py` (adicionar `style: CardStyleConfig | None = None` em `TweetCardPayload`/`HeadlineCardPayload`/`QuoteCardPayload` e exportar wrappers) e `src/broll_factory/render/__init__.py`.
5. Criar `tests/test_new_cards_v10.py` testando:
* Todos os 6 novos cards com `CARD_EXAMPLES[kind]` gerando PNG válido via `preview_card_png` e vídeo MP4 válido (0.3s, 10fps para teste rápido) via `render_card`.
* `stat_card` com `sample_t=0.0` vs `sample_t=1.0` produzindo PNGs distintos (contador animado).
* `chart_card` com `horizontal` e `vertical` + rejeição fail-closed com `< 2` itens ou valor negativo.
* `code_card` com texto contendo `<script>alert(1)</script>` escapado com segurança (zero execução / zero `innerHTML`).
* `render_card("stat", ..., aspect_preset="portrait_9_16")` produzindo vídeo `1080x1920`.
* Varredura estática garantindo zero `innerHTML` e zero URLs externas (`http://`/`https://`) nos 6 novos templates HTML.



**Edge Cases e Erros Previstos:**

* `ChartCardPayload` com `items=[]` ou valor `< 0` → `ValidationError`.
* `ComparisonCardPayload` com `> 8` itens ou `0` itens → `ValidationError`.
* `CodeCardPayload` com código contendo tags HTML/JS maliciosas → renderizar apenas com `createElement`/`textContent`, nunca `innerHTML`.
* `render_card("desconhecido", ...)` ou `style_preset="inexistente"` → `ValueError`.
* `StatCardPayload(value=0)` → nunca dividir por zero no cálculo da barra/contador.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_new_cards_v10.py tests/test_card_styles_and_ffmpeg_effects_v10.py tests/test_renderer.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: Persistência de Presets de Estilo no SQLite (`db.py`), API REST Unificada de Cards/Efeitos (`server.py`) e Efeitos no Pipeline (`ingest.py`, `jobs.py`) [P1]

### TL;DR

Adiciona a tabela `card_presets` no SQLite para salvar e reutilizar estilos customizados de cards, expõe a API REST unificada (`/api/cards/catalog`, `/api/cards/preview`, `/api/cards/generate`, `/api/cards/presets`) e propaga `look_effect` e `transition_effect` no upload de mídia e na ingestão de URLs/jobs. Validado por `pytest tests/test_cards_api_and_presets_v10.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/cards.py` | Assinaturas de `CARD_REGISTRY`, `get_card_catalog`, `render_card`, `preview_card_png` |
| LER | `src/broll_factory/render/styles_config.py` | Assinatura de `CardStyleConfig` e `CARD_STYLE_PRESETS` |
| EDITAR | `src/broll_factory/db.py` | Criar tabela idempotente `card_presets` + `CardPresetRecord` + `list_card_presets`, `save_card_preset`, `delete_card_preset` |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Aceitar `look_effect: VideoLookEffect = "none"` e `transition_effect: VideoTransitionEffect = "none"` opcionais em `ingest_url` / `ingest_urls_batch` (repassados para `normalize_video` e `image_to_ken_burns`) |
| EDITAR | `src/broll_factory/pipeline/jobs.py` | Repassar `look_effect` e `transition_effect` opcionais em `submit_ingest_urls` |
| EDITAR | `src/broll_factory/api/server.py` | Adicionar `GET /api/cards/catalog`, `POST /api/cards/preview`, `POST /api/cards/generate`, `GET/POST/DELETE /api/cards/presets`, e aceitar `look_effect`/`transition_effect` em `/api/upload/media`, `/api/ingest` e `/api/jobs/ingest` |
| CRIAR | `tests/test_cards_api_and_presets_v10.py` | Testes SQLite de `card_presets`, todos os novos endpoints `/api/cards/*`, proteção `API_TOKEN`, validações fail-closed e upload com `look_effect`/`transition_effect` |

**Contratos e Invariantes:**

* `src/broll_factory/db.py`:
* Tabela idempotente em `init_schema()`:
```sql
CREATE TABLE IF NOT EXISTS card_presets (
    name TEXT PRIMARY KEY,
    style_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)

```


* `CardPresetRecord(BaseModel)`: `name: str`, `style: CardStyleConfig`, `builtin: bool = False`, `updated_at: datetime | None = None`.
* `save_card_preset(name: str, style: CardStyleConfig) -> CardPresetRecord`: normaliza/valida `name` via regex `^[a-z0-9][a-z0-9_-]{1,39}$` (`ValueError` se inválido ou se colidir com nome de preset built-in em `CARD_STYLE_PRESETS`); faz upsert atômico.
* `list_card_presets() -> list[CardPresetRecord]`: retorna presets custom ordenados por `name`.
* `delete_card_preset(name: str) -> bool`: retorna `True` se removido, `False` se inexistente.


* `src/broll_factory/api/server.py` (mantendo todas as rotas legadas `/api/preview/tweet`, `/api/ingest/manual-tweet`, `/api/ingest/headline`, `/api/ingest/quote` intactas):
* `GET /api/cards/catalog` → `200` com `get_card_catalog(custom_presets)` + lista de presets custom/built-in + opções de `look_effect`, `transition_effect` e `ken_burns_motion`.
* `POST /api/cards/preview` (body: `kind: CardKind`, `payload: dict[str, object]`, `sample_t: float = 0.5`, `style_preset: str | None = None`, `aspect_preset: AspectPreset = "landscape_16_9"`, `alpha: bool | None = None`):
* Resolve `style_preset` tanto em `CARD_STYLE_PRESETS` quanto em `repo.list_card_presets()`.
* Renderiza via `preview_card_png` em `asyncio.to_thread`, limpa PNG temporário em `finally`, retorna `200 image/png`.


* `POST /api/cards/generate` (body: `kind: CardKind`, `payload: dict[str, object]`, `extra_tags: list[str] = []`, `duration_sec: float = 5.0`, `fps: int = 30`, `style_preset: str | None = None`, `aspect_preset: AspectPreset = "landscape_16_9"`, `auto_approve: bool = False`):
* Valida `extra_tags`, `duration_sec > 0`, `fps in (24, 25, 30, 50, 60)` e `payload` ANTES de renderizar (`400`/`422` em erro).
* Renderiza via `render_card`, registra no `AssetRepository` com tag obrigatória do tipo (`tipo:stat`, `tipo:comparison`, `tipo:chart`, `tipo:code`, `tipo:list`, `tipo:comment`, `tipo:tweet`, `tipo:headline`, `tipo:quote`) + `uso:alpha`/`uso:fullscreen` + `extra_tags`, gera thumbnail, `dhash`, embedding (se ativo), promove para `"approved"` se `auto_approve=True`, retorna `201 AssetRecord`.


* `GET /api/cards/presets` → `200 list[CardPresetRecord]` (built-in + custom).
* `POST /api/cards/presets` (body: `name: str`, `style: CardStyleConfig`) → `201 CardPresetRecord` (`400` se nome inválido ou built-in).
* `DELETE /api/cards/presets/{name}` → `200 {"deleted": True, "name": name}` (`404` se inexistente, `400` se tentar apagar built-in).
* Em `POST /api/upload/media`: aceitar `look_effect: VideoLookEffect = Form("none")` e `transition_effect: VideoTransitionEffect = Form("none")`.
* Em `POST /api/ingest` e `POST /api/jobs/ingest`: aceitar `look_effect: VideoLookEffect = "none"` e `transition_effect: VideoTransitionEffect = "none"`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/cards.py`, `src/broll_factory/render/styles_config.py`, `src/broll_factory/db.py`, `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/pipeline/jobs.py` e `src/broll_factory/api/server.py`.
2. Atualizar `src/broll_factory/db.py` adicionando `card_presets` e seus 3 métodos CRUD.
3. Atualizar `src/broll_factory/pipeline/ingest.py` e `src/broll_factory/pipeline/jobs.py` propagando `look_effect` e `transition_effect`.
4. Atualizar `src/broll_factory/api/server.py` com os endpoints `/api/cards/*` e parâmetros de efeito em upload/ingest.
5. Criar `tests/test_cards_api_and_presets_v10.py` cobrindo: CRUD de `card_presets` (incluindo rejeição de sobrescrita de preset built-in), `GET /api/cards/catalog`, `POST /api/cards/preview` para `stat` e `chart`, `POST /api/cards/generate` para `code` (201 + tag `tipo:code` + `auto_approve=True`), `POST /api/upload/media` com `look_effect="cinematic_warm"` + `transition_effect="fade_in_out"`, e `401` com `API_TOKEN`.

**Edge Cases e Erros Previstos:**

* `POST /api/cards/presets` com `name="tech_dark"` (preset built-in) → HTTP `400`.
* `DELETE /api/cards/presets/tech_dark` → HTTP `400`; `DELETE /api/cards/presets/inexistente` → HTTP `404`.
* `POST /api/cards/generate` com `extra_tags=["tag-sem-prefixo"]` ou `duration_sec=0` → HTTP `400` antes de iniciar Playwright.
* `POST /api/cards/preview` com `kind="invalido"` → HTTP `400`/`422`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_cards_api_and_presets_v10.py tests/test_api_webui_v7.py tests/test_api_and_ui_v9.py tests/test_db.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 4: Reformulação da WebUI — Estúdio Visual de Cards (`card_studio.js`), Customizador de Estilo, Efeitos e Paleta `Ctrl+K` [P1]

### TL;DR

Eleva a WebUI a um estúdio visual completo: cria `card_studio.js` (seletor visual dos 9 tipos de card, formulários dinâmicos limpos, carregador de exemplo em 1 clique, customizador de tema/cor/fundo/fonte/animação/proporção, salvar/aplicar presets próprios e painel sticky de Preview PNG com scrubber de timeline `0%–100%` e grade alpha), adiciona seletores de Look/Cor e Transição no Upload e Ingestão de URLs, e implementa a Paleta de Comandos (`Ctrl+K`) + polimento visual em `styles.css`. Validado por `pytest tests/test_ui_v10_e2e.py tests/test_ui_v5.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/api/static/index.html` | Mapear IDs, sub-abas e marcadores preservados para testes v0.5–v0.9 |
| LER | `src/broll_factory/api/static/ui_helpers.js` | Reutilizar `apiFetch`, `toast`, `withLoading`, `confirmDialog`, `validateTags`, `refreshBadges` |
| LER | `src/broll_factory/api/static/app.js` | Identificar blocos antigos de criação manual a serem delegados para `card_studio.js` |
| CRIAR | `src/broll_factory/api/static/card_studio.js` | Módulo completo do Estúdio de Cards (9 tipos, formulários tipados + editores dinâmicos de linhas para Comparação/Gráfico/Lista, swatches de cor, presets built-in/custom, exemplos 1 clique, scrubber `sample_t` e fundo xadrez alpha) |
| EDITAR | `src/broll_factory/api/static/styles.css` | Novo visual polido: grid de tipos de card (`.card-type-grid`), swatches de cor (`.color-swatches`), preview stage com xadrez alpha (`.preview-stage.checker`), scrubber, seção colapsável `.accordion`, paleta de comandos `.cmd-palette` (`Ctrl+K`) e estados visuais mais limpos |
| EDITAR | `src/broll_factory/api/static/index.html` | Atualizar versão para `v0.10`, incluir `<script src="/static/card_studio.js"></script>`, reformular sub-aba `studio` ("Criar Manual (Tweet / Headline)" + 9 cards + customizador + scrubber), adicionar `look_effect`/`transition_effect` + 12 `motion` em Upload/URLs e adicionar overlay `#cmd-palette` (`Ctrl+K`) |
| EDITAR | `src/broll_factory/api/static/ui_helpers.js` | Adicionar controlador da Paleta de Comandos (`Ctrl+K` / botão na sidebar) |
| EDITAR | `src/broll_factory/api/static/app.js` | Integrar `card_studio.js`, enviar `look_effect`/`transition_effect` em `/api/upload/media` e `/api/jobs/ingest` e remover lógica antiga duplicada de criação manual (mantendo retrocompatibilidade de botões/IDs) |
| CRIAR | `tests/test_ui_v10_e2e.py` | Testes E2E reais em Playwright cobrindo os 9 tipos no Estúdio de Cards, `Carregar Exemplo`, customização de cor/tema/efeito, salvar/excluir preset customizado, scrubber `sample_t`, geração real de card via API, paleta `Ctrl+K` e zero erros JS em todas as abas |

**Contratos e Invariantes:**

* **Segurança & Offline:** ZERO `innerHTML` em `card_studio.js`, `app.js` e `ui_helpers.js`; ZERO CDN externa em `index.html` e `styles.css`.
* **Retrocompatibilidade de testes v0.5–v0.9:** preservar integralmente todos os textos/IDs/atributos verificados pelas suítes anteriores (`tab-inbox`, `tab-gallery`, `tab-ingest`, `tab-entities`, `tab-script`, `tab-system`, `"Criar Manual (Tweet / Headline)"`, `"Preview PNG"`, `"/api/preview/tweet"`, `"/api/ingest/manual-tweet"`, `"/api/ingest/headline"`, `#manual-preview-btn`, `#manual-preview-img`, `#manual-generate-btn`, `#headline-generate-btn`, `#ingest-btn`, `#job-progress-bar`, `#job-cancel-btn`, etc.).
* **Estúdio de Cards (`src/broll_factory/api/static/card_studio.js`):**
* Carrega `GET /api/cards/catalog` na primeira ativação da sub-aba `studio`.
* **Seletor visual de tipo (`.card-type-grid`):** 9 botões com ícone SVG inline, título curto e `data-tooltip` descrevendo o melhor uso editorial (`Tweet / X`, `Manchete`, `Citação`, `Número / KPI`, `Comparação`, `Gráfico`, `Código / Terminal`, `Lista / Timeline`, `Comentário Social`).
* **Formulário contextual limpo** (mostra apenas campos do card selecionado):
* Para `comparison`, `chart` e `list_timeline`: editor interativo de linhas (`+ Adicionar linha`, remover linha, mover ordem), sem exigir que o usuário digite JSON manualmente!
* Botão `Carregar Exemplo` (`#studio-load-example-btn`): preenche os campos do card ativo com `catalog.cards[kind].example` para testar imediatamente.


* **Painel de Customização Visual (organizado em 3 blocos claros com tooltips):**
1. **Preset & Tema:** seletor de presets (built-in + custom salvos) + botão `Salvar estilo atual` (`POST /api/cards/presets`) + botão `Excluir preset` (apenas para presets custom), tema (`dark`/`light`/`midnight`/`slate`/`paper`/`neon`/`glass`), swatches de cor + `<input type="color" id="studio-accent-color">`, fundo (`radial`/`mesh`/`grid`/`dots`/`solid`/`transparent`), fonte (`sans`/`serif`/`mono`/`editorial`), borda (`sharp`/`rounded`/`pill`), sombra (`none`/`soft`/`deep`/`glow`), toggle `Brilho na borda`, `Kicker/Badge` e `Marca d'água`.
2. **Efeitos & Animação:** `Entrada` (`entry_effect`), `Movimento` (`motion_effect`), `Saída` (`exit_effect`), `Estilo de destaque` (`highlight_style`).
3. **Formato & Exportação:** `Proporção` (`16:9` YouTube, `9:16` Shorts/Reels, `1:1` Feed), `Duração (s)`, `FPS`, checkbox `Fundo transparente (Alpha)`, `Tags extras`, checkbox `Aprovar automaticamente`.


* **Painel Sticky de Preview (direita):**
* Moldura que adapta sua proporção visual (`aspect-ratio: 16/9`, `9/16` ou `1/1`) ao `aspect_preset` escolhido.
* Quando `alpha` está marcado, aplica classe `.checker` (grade xadrez CSS puro) para o usuário ver claramente a transparência.
* Slider `#studio-sample-t` (`0` a `100`, default `50`) com rótulo `Quadro do preview: 50%` permitindo inspecionar entrada (`10%`), meio (`50%`) ou saída (`92%`) da animação ao clicar em `Preview PNG` (`POST /api/cards/preview`).
* Botão `Gerar B-roll` (`#studio-generate-btn` → `POST /api/cards/generate`) dentro de `withLoading`, exibindo toast `success` com atalho direto para abrir o Inbox/Acervo.




* **Upload & Ingestão de URLs (`index.html` + `app.js`):**
* Adicionar seletores `#upload-look-effect` e `#upload-transition-effect` (e os 12 `KenBurnsMotion` em `#upload-motion`) + `#ingest-look-effect` e `#ingest-transition-effect` nas opções avançadas de URLs.


* **Paleta de Comandos (`Ctrl+K`) (`ui_helpers.js` + `index.html`):**
* Botão discreto `Busca rápida (Ctrl+K)` no topo da sidebar e atalho global `Ctrl+K` / `Cmd+K`.
* Filtra em tempo real (zero rede) comandos para navegar entre abas, abrir diretamente qualquer um dos 9 cards no Estúdio, ir para `Organizar links por tipo` ou abrir `Exportar Logs`. Fecha em `Escape`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/api/static/index.html`, `src/broll_factory/api/static/styles.css`, `src/broll_factory/api/static/ui_helpers.js` e `src/broll_factory/api/static/app.js`.
2. Criar `src/broll_factory/api/static/card_studio.js` (zero `innerHTML`, modular e limpo).
3. Atualizar `src/broll_factory/api/static/styles.css`, `src/broll_factory/api/static/index.html`, `src/broll_factory/api/static/ui_helpers.js` e `src/broll_factory/api/static/app.js`.
4. Criar `tests/test_ui_v10_e2e.py` executando contra servidor efêmero `uvicorn` + Playwright Chromium:
* Navegar pelas 6 abas e pelas sub-abas de Ingestão verificando zero `pageerror` e zero `console.error`.
* No Estúdio de Cards: selecionar `stat` e `chart`, clicar `Carregar Exemplo`, alterar cor/tema/efeito de entrada, salvar um preset customizado (`meu-estilo-e2e`), confirmar persistência no SQLite, clicar `Preview PNG` com scrubber em `70%` (confirmando imagem carregada), gerar B-roll via `#studio-generate-btn` (confirmando criação no banco) e excluir o preset customizado.
* Pressionar `Control+k`, digitar `"gráfico"` e confirmar abertura/navegação pela paleta de comandos.
* Varredura estática garantindo zero `innerHTML` em `card_studio.js`, `app.js` e `ui_helpers.js` e zero CDN em `index.html` e `styles.css`.



**Edge Cases e Erros Previstos:**

* Usuário tenta gerar card de Gráfico sem preencher nenhum item ou com valor negativo → exibir mensagem inline/toast legível sem travar o botão em `.is-loading`.
* Usuário tenta salvar preset com espaço/maiúscula (`"Meu Estilo"`) → normalizar slug sugerido (`"meu-estilo"`) ou mostrar erro inline claro.
* Alternar entre `16:9` e `9:16` no preview → atualizar `aspect-ratio` da moldura sem estourar a altura da tela (`max-height: 58vh`).
* `Ctrl+K` pressionado dentro de um `<input>` → ainda abre a paleta normalmente; `Escape` fecha sem disparar atalhos do Inbox.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ui_v10_e2e.py tests/test_ui_v5.py tests/test_ui_e2e_v6.py tests/test_ui_v7_e2e.py tests/test_api_and_ui_v8.py tests/test_api_and_ui_v9.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes (incluindo todas as suítes Playwright E2E) aprovados.

## Fase 5: CLI (`card`, `card-catalog`, Efeitos de Mídia) e MCP (`list_card_types_and_effects`, `generate_card_broll`, `preview_card_broll`) [P1]

### TL;DR

Expõe todos os 9 tipos de cards, presets de estilo e novos efeitos FFmpeg na CLI (`card`, `card-catalog`, `--look-effect`, `--transition-effect`) e no servidor MCP (`list_card_types_and_effects`, `generate_card_broll`, `preview_card_broll` protegidos por `@tool_guard`). Validado por `pytest tests/test_cli_mcp_v10.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/cards.py` | Confirmar assinaturas de `get_card_catalog`, `render_card`, `preview_card_png` |
| LER | `src/broll_factory/db.py` | Confirmar `list_card_presets` |
| EDITAR | `src/broll_factory/cli.py` | Adicionar subcomandos `card` e `card-catalog`, e flags `--look-effect` / `--transition-effect` em `ingest` |
| EDITAR | `src/broll_factory/mcp_server.py` | Adicionar funções puras + tools MCP com `@tool_guard`: `list_card_types_and_effects`, `preview_card_broll`, `generate_card_broll` |
| CRIAR | `tests/test_cli_mcp_v10.py` | Testes de `card-catalog --json`, `card stat --payload-json ... --preview-out ...`, `card chart ... --approve`, `ingest --look-effect cinematic_warm`, e as 3 novas tools MCP (incluindo `@tool_guard`) |

**Contratos e Invariantes:**

* CLI (`src/broll_factory/cli.py`):
* `broll-factory card-catalog [--json]`: lista os 9 tipos de cards, presets (built-in + salvos no SQLite), looks FFmpeg, transições e proporções; retorna `0`.
* `broll-factory card <kind> --payload-json <json_ou_caminho> [--preset <nome>] [--aspect landscape_16_9|portrait_9_16|square_1_1] [--duration 5.0] [--fps 30] [--alpha] [--tag TAG ...] [--approve] [--preview-out <arquivo.png>] [--no-embed] [--json]`:
* Se `--payload-json` apontar para arquivo existente, lê com `read_text_utf8`; senão faz `json.loads`.
* Se `--preview-out` informado: gera apenas PNG de preview via `preview_card_png` e sai com `0`.
* Sem `--preview-out`: renderiza vídeo via `render_card`, registra no banco (tag obrigatória do tipo + `extra_tags`, thumbnail, `dhash`, embedding se ativo) e retorna `0` (`2` se JSON/payload/tag/preset inválido).


* Em `broll-factory ingest`: adicionar `--look-effect` (7 opções, default `"none"`) e `--transition-effect` (4 opções, default `"none"`).


* MCP (`src/broll_factory/mcp_server.py`):
* `list_card_types_and_effects() -> dict[str, object]`: retorna catálogo completo (9 cards, presets built-in + custom, efeitos de entrada/saída/movimento/destaque, looks FFmpeg e proporções).
* `preview_card_broll(kind: CardKind, payload: dict[str, object], output_path: str, sample_t: float = 0.5, style_preset: str | None = None, aspect_preset: AspectPreset = "landscape_16_9", alpha: bool | None = None) -> dict[str, object]`: gera PNG de preview e retorna `{"output_path": str, "kind": kind, "aspect_preset": aspect_preset}`.
* `generate_card_broll(kind: CardKind, payload: dict[str, object], extra_tags: list[str] | None = None, duration_sec: float = 5.0, fps: int = 30, style_preset: str | None = None, aspect_preset: AspectPreset = "landscape_16_9", auto_approve: bool = False) -> dict[str, object]`: renderiza, registra no banco e retorna `_asset_to_dict(record)`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/cards.py`, `src/broll_factory/db.py`, `src/broll_factory/cli.py` e `src/broll_factory/mcp_server.py`.
2. Atualizar `src/broll_factory/cli.py` com `card-catalog`, `card` e `--look-effect`/`--transition-effect` em `ingest`.
3. Atualizar `src/broll_factory/mcp_server.py` registrando as 3 novas tools com `@tool_guard` e atualizando `__all__`.
4. Criar `tests/test_cli_mcp_v10.py` testando CLI e MCP (sucesso + falhas fail-closed com exit code `2` na CLI e `error_code="validation_error"` via `call_guarded` no MCP).

**Edge Cases e Erros Previstos:**

* `broll-factory card stat --payload-json "{json invalido"` → exit code `2` sem traceback.
* `generate_card_broll("invalido", {})` via `call_guarded` → `{"ok": False, "error_code": "validation_error", ...}`.
* `generate_card_broll("chart", {"title": "X", "items": [{"label": "A", "value": 1}]})` (< 2 itens) → `{"ok": False, "error_code": "validation_error", ...}`.
* `broll-factory card stat --payload-json ... --preset meu-preset-custom` → resolve preset salvo no SQLite corretamente.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_cli_mcp_v10.py tests/test_cli_mcp_e2e_v9.py tests/test_mcp_guard_and_cli_v6.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 6: Bump `v0.10.0`, Documentação, Auditoria Final, `repomix` e Release [P2]

### TL;DR

Atualiza versão para `0.10.0` e `README.md`, executa auditoria final de limpeza/DRY e a suíte completa de testes, atualiza `repomix` e conclui a release `v0.10.0` validando todos os novos templates HTML e `card_studio.js` dentro da wheel.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `pyproject.toml` | Confirmar versão atual e `[tool.setuptools.package-data]` empacotando `render/templates/*.html` e `api/static/*.js` |
| LER | `repomix.config.json` | Confirmar inclusão de `src/**/*` e exclusões de binários/logs/caches |
| LER | `README.md` | Conferir seções de Estúdio de Cards, Efeitos, CLI e MCP |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.10.0"` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.10.0"` |
| EDITAR | `README.md` | Documentar `v0.10.0`: os 9 tipos de cards de B-roll, `CardStyleConfig` + 7 presets built-in + presets próprios, novos efeitos de câmera/entrada/saída/FFmpeg e o Estúdio Visual de Cards na WebUI + `Ctrl+K` |

**Contratos e Invariantes:**

* `pyproject.toml` e `src/broll_factory/__init__.py` sincronizados em `"0.10.0"`.
* Wheel `dist/broll_factory-0.10.0-*.whl` deve obrigatoriamente conter todos os 6 novos templates (`stat_card.html`, `comparison_card.html`, `chart_card.html`, `code_card.html`, `list_timeline_card.html`, `social_comment_card.html`), `render/styles_config.py`, `render/cards.py`, `api/static/card_studio.js`, `api/static/ui_helpers.js`, `api/static/app.js`, `api/static/index.html`, `api/static/styles.css` e `render/templates/_common.js`.

**Passos (ordem estrita):**

1. Ler `pyproject.toml`, `src/broll_factory/__init__.py`, `repomix.config.json`, `README.md` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Atualizar `pyproject.toml` (`0.10.0`), `src/broll_factory/__init__.py` (`0.10.0`) e `README.md`.
3. Executar auditoria final de limpeza/DRY em `src/` e `tests/` (zero imports não usados, zero código morto, zero arquivos temporários) e rodar a suíte completa `ruff check . && mypy src tests && pytest -q`.
4. Executar `repomix` (ou `npx -y repomix` se não estiver no `PATH`) confirmando atualização limpa contendo `render/styles_config.py`, `render/cards.py`, os 6 novos templates HTML e `api/static/card_studio.js`, sem arquivos binários/logs/caches.
5. Executar o fluxo de release `v0.10.0`:
* Limpar artefatos antigos de `dist/` e rodar `python -m build`.
* Validar via `zipfile` todos os novos módulos, templates e estáticos dentro de `dist/broll_factory-0.10.0-*.whl`.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.10.0` (`git tag -a v0.10.0 -m "Release v0.10.0"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que build local e tag `v0.10.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* `[tool.setuptools.package-data]` não empacotando subdiretórios novos → validar explicitamente via `zipfile` no comando de validação.
* `dist/` contendo wheels antigos (`0.9.0` / `0.8.0`) → limpar `dist/` antes de `python -m build`.
* `repomix` ou `npx` ausente no `PATH` → parar no Circuit Breaker reportando a ausência do binário.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && npx -y repomix && python -m build && python -c "import glob, zipfile; w = sorted(glob.glob('dist/broll_factory-0.10.0-*.whl'))[-1]; names = set(zipfile.ZipFile(w).namelist()); required = ('broll_factory/render/styles_config.py', 'broll_factory/render/cards.py', 'broll_factory/render/templates/_common.js', 'broll_factory/render/templates/stat_card.html', 'broll_factory/render/templates/comparison_card.html', 'broll_factory/render/templates/chart_card.html', 'broll_factory/render/templates/code_card.html', 'broll_factory/render/templates/list_timeline_card.html', 'broll_factory/render/templates/social_comment_card.html', 'broll_factory/api/static/index.html', 'broll_factory/api/static/styles.css', 'broll_factory/api/static/app.js', 'broll_factory/api/static/ui_helpers.js', 'broll_factory/api/static/card_studio.js'); missing = [r for r in required if r not in names]; assert not missing, missing"`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada (incluindo todas as suítes Playwright E2E), `repomix` atualizado sem mídia/logs/caches, wheel `0.10.0` validada com todos os novos templates e `card_studio.js`, e tag `v0.10.0` confirmada via `git tag -l v0.10.0` (quando em repositório Git).
