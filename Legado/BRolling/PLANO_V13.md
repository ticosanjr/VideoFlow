## TL;DR

* **Objetivo:** Corrigir na raiz os bugs P0 observados na `v0.10.1` (preview de vídeos `.mov`/ProRes que some após o 1º frame, B-rolls que não aparecem em tempo real no Inbox durante jobs longos e falhas de download YouTube no Windows por JS challenge/nome de arquivo) e evoluir o `broll-factory` (`v0.10.1` → `v0.11.0`) com curvas de easing configuráveis em todos os movimentos, controle de zoom, visão Mobile/Tablet, preenchimento total da página sem bordas, sistema de Wallpapers (aplicáveis no render ou posteriormente em vídeos com transparência) e 4 novos tipos de cards (total de 13, incluindo `news_brief` com extração dos dados base de notícias).
* **Plano:** 6 fases em ordem sequencial (`Fase 1` → `Fase 6`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix-broll-factory-v0.11.0.md` gerado + release `v0.11.0` concluída com PASS



## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; usar CDN externa ou `innerHTML` com dados dinâmicos; quebrar marcadores/IDs validados pelos testes existentes.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` / `encoding="utf-8-sig"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Correções P0 — Preview Real de Vídeos `.mov`/ProRes, Inbox ao Vivo Durante Jobs e Estabilidade YouTube Windows [P0]

### TL;DR

Corrige definitivamente o preview de vídeos (proxy H.264 `yuv420p` validado com duração real + versão `preview_v2_*` invalidando proxies corrompidos + `aspect-ratio` mínimo e retry visual no player), faz os B-rolls aparecerem imediatamente no Inbox/Acervo enquanto o job roda e corrige as duas falhas reais de YouTube no Windows (`--remote-components ejs:github` + autodetecção de JS runtime + nomes de arquivo seguros `%(id)s.%(ext)s`). Validado por `pytest tests/test_p0_preview_live_and_ytdlp_v11.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/media/ffmpeg.py` | Inspecionar implementação atual de `build_web_preview_mp4` e `encode_png_stream` |
| LER | `src/broll_factory/api/server.py` | Inspecionar `GET /media/{asset_id}` e `_preview_proxy_path` |
| LER | `src/broll_factory/extractors/video.py` | Inspecionar `build_ytdlp_auth_args` e `download_video_section` / `download_audio_section` |
| LER | `src/broll_factory/render/templates/site_3d.html` | Auditar se algum transform/opacity/backface oculta o vídeo após o frame 0 |
| EDITAR | `src/broll_factory/media/ffmpeg.py` | Corrigir `build_web_preview_mp4` para sempre gerar H.264 `high`/`yuv420p` com FPS sincronizado ao vídeo de origem quando `has_alpha=True` e validar `duration_sec`/`width`/`height` com `probe_media` antes do `os.replace` |
| EDITAR | `src/broll_factory/api/server.py` | Versionar nome do cache proxy (`preview_v2_{id}_{sha12}.mp4`) invalidando caches quebrados antigos, gerar proxy sob lock com validação e retornar `Cache-Control: no-store` quando erro |
| EDITAR | `src/broll_factory/config.py` | Adicionar `ytdlp_remote_components: str = "ejs:github"` em `Settings` |
| EDITAR | `.env.example` | Documentar `YTDLP_REMOTE_COMPONENTS=ejs:github` |
| EDITAR | `src/broll_factory/extractors/video.py` | Passar `--remote-components` + autodetectar `deno`/`node` quando `js_runtime` vazio, usar template ASCII seguro `%(id)s.%(ext)s` + `PYTHONIOENCODING=utf-8` e fallback de varredura em `destination_dir` se `after_move:filepath` divergir no Windows |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Repassar `remote_components=self.settings.ytdlp_remote_components` nas chamadas `download_video_section` |
| EDITAR | `src/broll_factory/api/static/styles.css` | Garantir `aspect-ratio: 16 / 9; min-height: 180px; object-fit: contain; background: #000` em `.card video` e `.gallery-card video` (impede colapso visual quando poster some) |
| EDITAR | `src/broll_factory/api/static/ui_helpers.js` | Adicionar callback `onProgress(current)` em `JobsDock.track` disparado sempre que `created_ids.length` ou `reused_ids.length` aumentar durante o polling |
| EDITAR | `src/broll_factory/api/static/app.js` | Recarregar fila ao clicar na aba `Inbox` (`activateTab("inbox")`), atualizar Inbox/Acervo em tempo real via `onProgress` preservando checkboxes marcados e item ativo, e mostrar status de carregamento do preview no card |
| CRIAR | `tests/test_p0_preview_live_and_ytdlp_v11.py` | Testes de `build_web_preview_mp4` sobre `.mov` ProRes 4444 (validando duração >= 80% da origem + `yuv420p` + frame do meio não-preto), Playwright E2E provando `video.currentTime > 0.25` e pixels não-pretos no `<canvas>`, `download_video_section` com fallback de filename Windows + `--remote-components`, e atualização ao vivo do Inbox durante job ativo |

**Contratos e Invariantes:**

* `build_web_preview_mp4(input_path, output_path, *, has_alpha=False, max_width=1280, max_height=720, encoder="auto") -> Path` em `src/broll_factory/media/ffmpeg.py`:
* Executa `src_info = probe_media(source)` antes de montar o comando FFmpeg para obter `src_fps = round(src_info.fps, 3) if src_info.fps > 0 else 30.0` e `src_dur = float(src_info.duration_sec)`.
* Calcula dimensões pares respeitando proporção sem upscale: `scale_factor = min(1.0, max_width / src_info.width, max_height / src_info.height)`, `out_w = max(2, int(src_info.width * scale_factor) // 2 * 2)`, `out_h = max(2, int(src_info.height * scale_factor) // 2 * 2)`.
* Quando `has_alpha=True`: usa `-f lavfi -i color=c=0x111827:s={out_w}x{out_h}:r={src_fps}` como entrada `[0]` e `-i {source}` como entrada `[1]`, com `-filter_complex "[1:v]scale={out_w}:{out_h}:flags=lanczos,format=rgba[fg];[0:v][fg]overlay=shortest=1:eof_action=endall,format=yuv420p[v]"` + `-map "[v]"` (elimina o bug clássico de `shortest=1` com `color` em FPS divergente ou stream de 1 frame!).
* Quando `has_alpha=False`: usa `-vf "scale={out_w}:{out_h}:flags=lanczos,format=yuv420p"`.
* Sempre codifica com `-an -c:v libx264 -profile:v high -level:v 4.1 -pix_fmt yuv420p -preset ultrafast -crf 22 -movflags +faststart`.
* Antes de `os.replace(tmp_path, destination)`: sonda `out_info = probe_media(tmp_path)` e exige `out_info.width == out_w and out_info.height == out_h and out_info.duration_sec >= min(0.2, src_dur * 0.5)` (`MediaProcessingError` caso contrário, apagando `tmp_path`).


* `src/broll_factory/extractors/video.py`:
* `build_ytdlp_auth_args(..., remote_components: str | None = None) -> list[str]`:
* Se `js_runtime` não foi configurado explicitamente, autodetecta com `shutil.which("deno")` → `"deno"` ou `shutil.which("node")` → `"node"` e adiciona `--js-runtimes <runtime>`.
* Se `remote_components` preenchido (ex.: `"ejs:github"`), adiciona `["--remote-components", remote_components.strip()]`.


* `download_video_section` e `download_audio_section`:
* Usam `-o str(destination_dir / "%(id)s.%(ext)s")` (evita `:` e caracteres inválidos/longos no Windows que causaram `FileNotFoundError` em `suIHOhNhgao`).
* Executam `subprocess.run(..., env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"})`.
* Se o caminho impresso em `stdout` não existir, procuram em `destination_dir` o maior arquivo de mídia criado (ignorando `.part`, `.ytdl`, `.tmp`) antes de lançar `VideoExtractionError`.




* Atualização ao vivo na WebUI (`ui_helpers.js` + `app.js`):
* `JobsDock.track(jobId, label, inlineUi, onDone, onProgress)`: guarda `lastCreatedCount = 0`; a cada poll em que `(current.created_ids || []).length > lastCreatedCount`, atualiza `lastCreatedCount` e chama `onProgress(current)`.
* Em `app.js`:
* `activateTab("inbox")` chama `loadQueue()` automaticamente (nunca mais deixa Inbox stale).
* `pollJob` aceita `onProgress` opcional e em `#ingest-btn` / `#slice-submit-btn` chama `loadQueuePreservingSelection()` quando novos itens são criados (preserva checkboxes `.batch-select:checked` e o `asset.id` ativo, adicionando apenas novos cards sem interromper a reprodução do vídeo atualmente aberto!).
* Na aba `Acervo`, se um job criar itens `approved`, `onProgress` também atualiza `UI.refreshBadges()`.





**Passos (ordem estrita):**

1. Ler `src/broll_factory/media/ffmpeg.py`, `src/broll_factory/api/server.py`, `src/broll_factory/extractors/video.py`, `src/broll_factory/render/templates/site_3d.html`, `src/broll_factory/config.py`, `.env.example`, `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/api/static/styles.css`, `src/broll_factory/api/static/ui_helpers.js` e `src/broll_factory/api/static/app.js`.
2. Corrigir `build_web_preview_mp4` em `src/broll_factory/media/ffmpeg.py` e `_preview_proxy_path` (`preview_v2_...`) em `src/broll_factory/api/server.py` (atualizando também `garbage_collect` em `src/broll_factory/pipeline/maintenance.py` se o prefixo `preview_` mudar — ler e manter compatível com `preview_v2_`!).
3. Corrigir `src/broll_factory/config.py`, `.env.example`, `src/broll_factory/extractors/video.py` e `src/broll_factory/pipeline/ingest.py` para `yt-dlp` no Windows (`--remote-components`, autodetecção JS runtime, `%(id)s.%(ext)s`, `PYTHONUTF8=1` e fallback de busca do arquivo baixado).
4. Corrigir `styles.css`, `ui_helpers.js` e `app.js` (recarregamento ao vivo no Inbox via `onProgress`, `activateTab("inbox")`, `aspect-ratio` no `<video>` e preservação de seleção).
5. Criar `tests/test_p0_preview_live_and_ytdlp_v11.py` validando:
* Vídeo `.mov` ProRes 4444 com alpha de 1.0s (30 frames coloridos em movimento) → `GET /media/{id}?web_preview=1` gera MP4 `yuv420p` com duração `>= 0.8s`; no Playwright Chromium o `<video>` avança `currentTime > 0.25` após `play()` e um `canvas.drawImage(video)` em `t > 0.25s` confirma pixels visíveis (não todo preto nem branco vazio).
* Durante um job em execução que cria 2 itens com intervalo de `0.8s`, o 1º item aparece no `#queue` e no `#badge-inbox-count` **antes** do job encerrar.
* `download_video_section` inclui `--remote-components ejs:github`, usa `%(id)s.%(ext)s` e localiza corretamente o arquivo no diretório mesmo quando `stdout` do `yt-dlp` traz caminho divergente.



**Edge Cases e Erros Previstos:**

* Proxy antigo quebrado `preview_{id}_{sha12}.mp4` já existente em `data/thumbs/` do usuário → prefixo `preview_v2_{id}_{sha12}.mp4` força geração limpa automática na próxima visualização, e `garbage_collect` limpa os `preview_*` antigos sem quebrar nada.
* Vídeo `.mov` alpha de 1080x1920 (retrato) → `build_web_preview_mp4` preserva aspecto `9:16` com dimensões pares (`<= 1280x720`).
* `loadQueuePreservingSelection()` rodando enquanto o usuário está assistindo ao vídeo do card `#13` → não destrói o `<video>` do card `#13` já montado; apenas anexa/atualiza os cards novos na lista.
* `yt-dlp` com `YTDLP_REMOTE_COMPONENTS=` vazio no `.env` → não passa `--remote-components` (opt-out limpo).

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_p0_preview_live_and_ytdlp_v11.py tests/test_web_video_preview_v101.py tests/test_inbox_video_preview_e2e_v101.py tests/test_extractors.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes (incluindo prova real de reprodução contínua no Chromium) aprovados.

## Fase 2: Catálogo de Curvas de Easing (`EasingCurve`) e Sistema de Wallpapers + Pós-Composição sobre Alpha (`wallpapers.py`, `ffmpeg.py`) [P1]

### TL;DR

Cria o catálogo unificado de 10 curvas de easing (`EasingCurve`) em `styles_config.py` e `_common.js`, cria `render/wallpapers.py` com `WallpaperConfig` e 10 presets offline + gerenciamento de imagens em `data/wallpapers`, e implementa `compose_video_over_wallpaper` em `media/ffmpeg.py` para aplicar qualquer wallpaper atrás de vídeos com transparência (`.mov`/`.webm`) em segundos sem re-renderizar. Validado por `pytest tests/test_easing_and_wallpapers_v11.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/styles_config.py` | Confirmar campos atuais de `CardStyleConfig` |
| LER | `src/broll_factory/render/templates/_common.js` | Confirmar funções de easing existentes |
| LER | `src/broll_factory/config.py` | Adicionar `wallpapers_dir: Path |
| CRIAR | `src/broll_factory/render/wallpapers.py` | `WallpaperMode`, `WallpaperPreset`, `WallpaperConfig`, `WALLPAPER_PRESETS`, `render_wallpaper_png`, `list_saved_wallpapers`, `save_wallpaper_image`, `delete_wallpaper_image` e `resolve_wallpaper_css` |
| EDITAR | `src/broll_factory/config.py` | Adicionar `wallpapers_dir` em `Settings` e incluir em `all_dirs()` |
| EDITAR | `.env.example` | Documentar `WALLPAPERS_DIR` |
| EDITAR | `src/broll_factory/render/styles_config.py` | Adicionar `EasingCurve`, `EASING_CATALOG`, `entry_easing`, `motion_easing`, `exit_easing`, `motion_intensity` e `wallpaper: WallpaperConfig |
| EDITAR | `src/broll_factory/render/templates/_common.js` | Implementar `applyEasing(name, x)` para todas as 10 curvas, `applyWallpaper(stageEl, wallpaperObj)` e integrar curvas/intensidade em `applyCardMotionV2` |
| EDITAR | `src/broll_factory/media/ffmpeg.py` | Adicionar `compose_video_over_wallpaper` (sobrepõe vídeo alpha `.mov`/`.webm` sobre PNG/MP4 de wallpaper em saída MP4 atômica) |
| EDITAR | `src/broll_factory/media/__init__.py` | Exportar `compose_video_over_wallpaper` |
| EDITAR | `src/broll_factory/render/__init__.py` | Exportar `EasingCurve`, `EASING_CATALOG`, `WallpaperConfig`, `WallpaperMode`, `WallpaperPreset`, `WALLPAPER_PRESETS` |
| CRIAR | `tests/test_easing_and_wallpapers_v11.py` | Testes de todas as 10 curvas (monotonia/bordas `0→0`, `1→1` em Python/JS), `WallpaperConfig` + presets + upload/list/delete em `data/wallpapers`, e `compose_video_over_wallpaper` compondo um `.mov` alpha real sobre wallpaper gradiente e sobre imagem PNG |

**Contratos e Invariantes:**

* `EasingCurve` em `src/broll_factory/render/styles_config.py` e `_common.js` (mesmos nomes exatos em Python e JS):
* `EasingCurve = Literal["linear", "slow_fast_slow", "ease_in_out_cubic", "ease_in_out_quint", "ease_in_out_sine", "ease_in_cubic", "ease_out_cubic", "ease_out_expo", "ease_out_back", "spring_soft"]`
* Comportamento exato em `window.__BrollCommon.applyEasing(name, x)` (`x` clampado em `[0, 1]`):
* `"linear"`: `x`
* `"slow_fast_slow"` (padrão ideal para scroll/giro cinematográfico — *easeInOutQuart*): `x < 0.5 ? 8*x^4 : 1 - (-2*x+2)^4 / 2` (começa bem devagar, acelera forte no meio e desacelera suavemente até parar)
* `"ease_in_out_cubic"`: `x < 0.5 ? 4*x^3 : 1 - (-2*x+2)^3 / 2`
* `"ease_in_out_quint"`: `x < 0.5 ? 16*x^5 : 1 - (-2*x+2)^5 / 2`
* `"ease_in_out_sine"`: `-(Math.cos(Math.PI * x) - 1) / 2`
* `"ease_in_cubic"`: `x^3`
* `"ease_out_cubic"`: `1 - (1 - x)^3`
* `"ease_out_expo"`: `x === 1 ? 1 : 1 - Math.pow(2, -10 * x)`
* `"ease_out_back"`: `easeOutBack(x)`
* `"spring_soft"`: `x === 0 || x === 1 ? x : 1 - Math.exp(-6 * x) * Math.cos(Math.PI * 2.5 * x)`


* Todos retornam `0` em `x=0` e `1` em `x=1` (nunca `NaN`/`Infinity`).


* `WallpaperConfig` em `src/broll_factory/render/wallpapers.py`:
* `WallpaperMode = Literal["preset", "solid", "gradient", "image", "transparent"]`
* `WallpaperPreset = Literal["studio_dark", "midnight_mesh", "ocean_deep", "sunset_warm", "emerald_dark", "slate_grid", "paper_clean", "cyber_purple", "minimal_black", "minimal_white"]`
* Campos:
* `mode: WallpaperMode = "preset"`
* `preset: WallpaperPreset = "studio_dark"`
* `color_a: str = "#0b1220"`, `color_b: str = "#1e293b"` (validados `#RRGGBB`)
* `angle_deg: float = Field(default=135.0, ge=0.0, le=360.0)`
* `image_name: str | None = None` (nome de arquivo seguro em `settings.wallpapers_dir`, sem `..`/`/`/`\`)
* `image_data_uri: str | None = None` (resolvido internamente na hora do render)
* `blur_px: float = Field(default=0.0, ge=0.0, le=40.0)`
* `dim_opacity: float = Field(default=0.0, ge=0.0, le=0.85)`
* `scale: float = Field(default=1.0, ge=1.0, le=1.5)`


* `render_wallpaper_png(wallpaper: WallpaperConfig, output_png: Path, width: int, height: int, *, wallpapers_dir: Path | None = None) -> Path`: gera PNG estático via PIL/NumPy (100% offline, < 80ms, suportando `preset`, `solid`, `gradient` com `angle_deg` e `image` com `cover` + `GaussianBlur(blur_px)` + escurecimento `dim_opacity`).
* `save_wallpaper_image(wallpapers_dir: Path, filename: str, data: bytes, *, max_bytes: int = 20 * 1024 * 1024) -> Path`: valida imagem real via `PIL.Image.open` + extensões `.png/.jpg/.jpeg/.webp`, sanitiza nome e salva atomicamente com `write_bytes_atomic`.


* `compose_video_over_wallpaper(alpha_video: Path, wallpaper_image: Path, output_path: Path, *, encoder: VideoEncoder = "auto", width: int | None = None, height: int | None = None) -> MediaInfo` em `src/broll_factory/media/ffmpeg.py`:
* Valida existência de ambos os arquivos (`FileNotFoundError`), sonda `alpha_video` (`probe_media`), compõe em passada única FFmpeg (`-loop 1 -i wallpaper_image -i alpha_video -filter_complex "[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}[bg];[1:v]scale={w}:{h}:force_original_aspect_ratio=decrease,format=rgba[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1,format=yuv420p[v]"`) para saída MP4 H.264 `+faststart` atômica e retorna `probe_media(destination)`.


* `CardStyleConfig` em `src/broll_factory/render/styles_config.py` (novos campos opcionais retrocompatíveis):
* `entry_easing: EasingCurve = "ease_out_back"`
* `motion_easing: EasingCurve = "ease_in_out_sine"`
* `exit_easing: EasingCurve = "ease_in_cubic"`
* `motion_intensity: float = Field(default=1.0, ge=0.0, le=2.0)`
* `wallpaper: WallpaperConfig | None = None`



**Passos (ordem estrita):**

1. Ler `src/broll_factory/config.py`, `.env.example`, `src/broll_factory/render/styles_config.py`, `src/broll_factory/render/templates/_common.js`, `src/broll_factory/media/ffmpeg.py`, `src/broll_factory/media/__init__.py` e `src/broll_factory/render/__init__.py`.
2. Atualizar `src/broll_factory/config.py` e `.env.example` adicionando `wallpapers_dir`.
3. Criar `src/broll_factory/render/wallpapers.py`.
4. Atualizar `src/broll_factory/render/styles_config.py`, `src/broll_factory/render/templates/_common.js` e `src/broll_factory/render/__init__.py`.
5. Implementar `compose_video_over_wallpaper` em `src/broll_factory/media/ffmpeg.py` e exportar em `src/broll_factory/media/__init__.py`.
6. Criar `tests/test_easing_and_wallpapers_v11.py` validando todas as curvas, upload/list/delete de wallpapers, proteção contra path traversal (`../../evil.png` → `ValueError`), geração de PNG de wallpaper em todos os modos e `compose_video_over_wallpaper` sobre um `.mov` alpha real (confirmando saída MP4 sem alpha com dimensões e duração preservadas).

**Edge Cases e Erros Previstos:**

* `WallpaperConfig(image_name="../../etc/passwd")` → rejeitar com `ValueError` fail-closed.
* `WallpaperConfig(mode="transparent")` passado para `render_wallpaper_png` → lançar `ValueError` (modo transparente não gera wallpaper opaco).
* `save_wallpaper_image` com bytes corrompidos (`.png` falso) ou > 20 MB → lançar `ValueError` sem gravar arquivo.
* `CardStyleConfig(motion_intensity=0.0)` → movimento nulo sem `NaN`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_easing_and_wallpapers_v11.py tests/test_card_styles_and_ffmpeg_effects_v10.py tests/test_ffmpeg.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: Sites Avançados — Curvas por Canal, Zoom, Visão Mobile/Tablet, Preenchimento Total e Wallpaper (`web.py`, `site_3d.html`, `renderer.py`, `ingest.py`) [P1]

### TL;DR

Atualiza captura e renderização de sites para suportar curvas de easing independentes no scroll, câmera e zoom, controle explícito de `zoom_start`/`zoom_end`, visão real `desktop`/`mobile`/`tablet` em `web.py`, preenchimento total da área útil sem bordas vazias (`window_fit="fill"` + `show_chrome`), e aplicação de `WallpaperConfig` ou transparência alpha no `site_3d.html`. Validado por `pytest tests/test_site3d_curves_mobile_wallpaper_v11.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/wallpapers.py` | Reutilizar `WallpaperConfig` e resolução de imagem para data URI |
| LER | `src/broll_factory/extractors/web.py` | Conferir `_VIEWPORT_WIDTH`, `_VIEWPORT_HEIGHT` e `_open_web_context` |
| LER | `src/broll_factory/render/templates/site_3d.html` | Conferir layout atual da janela e `__renderFrame` |
| EDITAR | `src/broll_factory/extractors/web.py` | Adicionar `ViewportMode = Literal["desktop", "mobile", "tablet"]` em `capture_website` e `capture_website_passages` (configurando viewport, `device_scale_factor`, `is_mobile`, `has_touch` e User-Agent mobile realista no modo `"mobile"`) |
| EDITAR | `src/broll_factory/extractors/__init__.py` | Exportar `ViewportMode` |
| EDITAR | `src/broll_factory/render/templates/site_3d.html` | Integrar `Common.applyEasing` separado para scroll (`scroll_easing`), câmera (`camera_easing`) e zoom (`zoom_easing`), `zoom_start`/`zoom_end`, `window_fit="fill"` + `show_chrome`, layout mobile sem bordas excessivas e `Common.applyWallpaper` (ou `alpha=true`) |
| EDITAR | `src/broll_factory/render/renderer.py` | Expandir `SiteWindowFit` com `"fill"`, adicionar `scroll_easing`, `camera_easing`, `zoom_easing`, `zoom_start`, `zoom_end`, `viewport_mode`, `show_chrome`, `aspect_preset` e `wallpaper` em `SiteRenderConfig` e `Site3DPayload`, resolvendo `wallpaper.image_name` para data URI em `render_site_3d` |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Propagar `viewport_mode`, `aspect_preset`, `wallpaper`, `show_chrome`, `zoom_*` e `*_easing` de `SiteRenderConfig` para `capture_website_passages` e `render_site_3d`, e usar `canonical_url` com sufixo de viewport apenas se necessário ou respeitar `dedup_mode` |
| CRIAR | `tests/test_site3d_curves_mobile_wallpaper_v11.py` | Testes de curvas de scroll (`slow_fast_slow` vs `linear` comparando deslocamento em `t=0.1` vs `t=0.5`), zoom customizado, `viewport_mode="mobile"` capturando media query mobile real no servidor HTTP local, `window_fit="fill"` + `show_chrome=False` ocupando toda a área e renderização com `WallpaperConfig` (preset + imagem + transparent) |

**Contratos e Invariantes:**

* `ViewportMode = Literal["desktop", "mobile", "tablet"]` em `src/broll_factory/extractors/web.py`:
* `"desktop"`: `width=1920, height=1080, dsf=1, is_mobile=False`
* `"mobile"`: `width=430, height=932, dsf=2, is_mobile=True, has_touch=True` (User-Agent mobile Chrome moderno; captura real de layout mobile do site!)
* `"tablet"`: `width=1024, height=1366, dsf=1, is_mobile=True, has_touch=True`


* `SiteWindowFit = Literal["fill", "adaptive", "wide", "compact", "fullscreen"]` em `src/broll_factory/render/renderer.py`.
* Novos campos opcionais retrocompatíveis em `SiteRenderConfig` e `Site3DPayload`:
* `scroll_easing: EasingCurve = "slow_fast_slow"`
* `camera_easing: EasingCurve = "ease_in_out_cubic"`
* `zoom_easing: EasingCurve = "ease_in_out_sine"`
* `zoom_start: float = Field(default=1.0, ge=0.8, le=1.6)`
* `zoom_end: float = Field(default=1.06, ge=0.8, le=1.6)`
* `viewport_mode: ViewportMode = "desktop"`
* `aspect_preset: AspectPreset = "landscape_16_9"` (se `viewport_mode == "mobile"` e usuário escolher `portrait_9_16`, gera vídeo `1080x1920` preenchendo a tela!)
* `show_chrome: bool = True` (`False` oculta a barra de janela para ocupar 100% da área com a página)
* `wallpaper: WallpaperConfig | None = None` (quando `wallpaper.mode == "transparent"` ou `alpha=True`, gera com canal alpha)
* Default de `window_fit`: `"fill"` (página sempre preenche o espaço da janela sem bordas mortas internas; imagem `#shot` usa `width: 100%; min-height: 100%; object-fit: cover; object-position: top center` quando a altura do screenshot for menor que o viewport!).


* Comportamento em `src/broll_factory/render/templates/site_3d.html`:
* `scrollEased = Common.applyEasing(state.scroll_easing || "slow_fast_slow", t)` controla o deslocamento de `shotEl` (nos modos `down_up` e `up_down`, aplica `applyEasing` separadamente na descida `0→0.5` e na subida `0.5→1`, garantindo aceleração e desaceleração suaves em ambos os sentidos!).
* `camEased = Common.applyEasing(state.camera_easing || "ease_in_out_cubic", t)` controla `tiltY`/`tiltX`/`translateX`.
* `zoomEased = Common.applyEasing(state.zoom_easing || "ease_in_out_sine", t)` interpola `zoom_start → zoom_end` e multiplica a escala base do preset (permitindo zoom suave em qualquer preset, ou zoom travado quando `zoom_start === zoom_end`).
* Quando `window_fit === "fill"`: `#window` ocupa `100vw x 100vh` (com `border-radius: 0` quando `!show_chrome` e `10px` sutis quando `show_chrome` ou `enable_3d` ativo — em 3D aplica margem mínima `96vw x 95vh` apenas para não cortar os cantos ao inclinar).
* Quando `viewport_mode === "mobile"` em tela `16:9`: apresenta frame mobile alto (`height: 94vh; aspect-ratio: 9 / 19.5; border-radius: 36px`) centralizado sobre o `wallpaper` configurado (ou transparente com alpha); em tela `9:16` (`portrait_9_16`), preenche `100%` da tela!
* Se `state.wallpaper` estiver presente (e `!alpha`), chama `Common.applyWallpaper(document.getElementById("scene"), state.wallpaper)`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/wallpapers.py`, `src/broll_factory/extractors/web.py`, `src/broll_factory/extractors/__init__.py`, `src/broll_factory/render/templates/site_3d.html`, `src/broll_factory/render/renderer.py` e `src/broll_factory/pipeline/ingest.py`.
2. Atualizar `src/broll_factory/extractors/web.py` e `src/broll_factory/extractors/__init__.py` com `ViewportMode` (`desktop`/`mobile`/`tablet`).
3. Atualizar `src/broll_factory/render/templates/site_3d.html` com curvas separadas (`scroll_easing`, `camera_easing`, `zoom_easing`), `zoom_start`/`zoom_end`, `window_fit="fill"`, `show_chrome`, layout mobile e `Common.applyWallpaper`.
4. Atualizar `src/broll_factory/render/renderer.py` e `src/broll_factory/pipeline/ingest.py` repassando todos os novos parâmetros e resolvendo `wallpaper.image_name` (a partir de `settings.wallpapers_dir`) para data URI antes de invocar o template.
5. Criar `tests/test_site3d_curves_mobile_wallpaper_v11.py` validando:
* `capture_website(..., viewport_mode="mobile")` contra servidor HTTP local com `@media (max-width: 600px)` comprova captura do layout mobile com largura `860px` (`430 * dsf 2`).
* `site_3d.html` com `scroll_easing="slow_fast_slow"` vs `"linear"` em `sample_t=0.1` produz deslocamentos diferentes (curva lenta no início!).
* `window_fit="fill"` + `show_chrome=False` produz imagem ocupando toda a largura do frame.
* `render_site_3d` com `WallpaperConfig(mode="gradient", color_a="#ff0000", color_b="#0000ff")` e com `WallpaperConfig(mode="transparent")` (`alpha=True`) gera vídeos válidos.



**Edge Cases e Erros Previstos:**

* Screenshot mais baixo que o viewport no modo `fill` → `min-height: 100%; object-fit: cover` evita barras brancas/pretas dentro da janela.
* `zoom_start > zoom_end` (ex.: `1.12 → 1.0`) → permitido! Realiza zoom-out cinematográfico suave.
* `wallpaper.mode == "image"` referenciando imagem inexistente em `wallpapers_dir` → lançar `FileNotFoundError` fail-closed antes de renderizar.
* `animated=False` com `zoom_start=1.0, zoom_end=1.2` → congela no estado inicial (`zoom_start`) sem animar.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_site3d_curves_mobile_wallpaper_v11.py tests/test_site3d_modes.py tests/test_elegant_site3d_and_cancel_v9.py tests/test_web_capture_v8.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 4: 4 Novos Cards (`news_brief`, `lower_third`, `chapter_title`, `metric_grid`), Extrator de Metadados de Notícia e Customização Completa [P1]

### TL;DR

Adiciona 4 novos templates offline (`news_brief_card.html`, `lower_third_card.html`, `chapter_title_card.html`, `metric_grid_card.html`) elevando o catálogo para 13 cards, implementa extração automática de metadados base de notícias (`extract_news_metadata_from_url` — veículo, título, data, resumo, imagem OG sem baixar a matéria completa) e integra curvas/wallpaper/intensidade em todos os 13 cards. Validado por `pytest tests/test_new_cards_v11.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/cards.py` | Inspecionar `CardKind`, `CARD_REGISTRY`, `render_card`, `preview_card_png` e `get_card_catalog` |
| LER | `src/broll_factory/render/wallpapers.py` | Resolver `wallpaper` em `render_card` / `preview_card_png` |
| LER | `src/broll_factory/http_utils.py` | Reutilizar `build_http_client` e `request_with_retry` na extração de metadados de notícia |
| CRIAR | `src/broll_factory/extractors/news_meta.py` | `NewsMetadata` e `extract_news_metadata_from_url` (HTML stdlib parser lendo `<title>`, `og:title`, `og:site_name`, `og:description`, `og:image`, `article:published_time`, JSON-LD `NewsArticle` — retorna apenas dados base da notícia!) |
| EDITAR | `src/broll_factory/extractors/__init__.py` | Exportar `NewsMetadata` e `extract_news_metadata_from_url` |
| CRIAR | `src/broll_factory/render/templates/news_brief_card.html` | Card de Notícia Resumida (dados base: veículo, categoria, data, manchete, 1–3 pontos-chave curtos, domínio/URL e thumbnail opcional — sem corpo da matéria) |
| CRIAR | `src/broll_factory/render/templates/lower_third_card.html` | Tarja inferior animada (nome/título + subtítulo/cargo + barra de acento, perfeita em alpha) |
| CRIAR | `src/broll_factory/render/templates/chapter_title_card.html` | Tela de abertura de capítulo (número, título, subtítulo e linha animada) |
| CRIAR | `src/broll_factory/render/templates/metric_grid_card.html` | Grade 2–6 métricas/specs lado a lado com revelação sequencial em cascata |
| EDITAR | `src/broll_factory/render/cards.py` | Expandir `CardKind` para 13 tipos, adicionar payloads + `CARD_REGISTRY` + exemplos dos 4 novos cards, resolver `style.wallpaper` em `render_card`/`preview_card_png` e expor `easings` e `wallpapers` em `get_card_catalog` |
| EDITAR | `src/broll_factory/render/__init__.py` | Exportar `NewsBriefCardPayload`, `LowerThirdCardPayload`, `ChapterTitleCardPayload`, `MetricGridItem`, `MetricGridCardPayload` |
| CRIAR | `tests/test_new_cards_v11.py` | Testes dos 4 novos cards (PNG + MP4 curto em `16:9` e `9:16`, `alpha=True` e `wallpaper`), `extract_news_metadata_from_url` contra servidor HTTP local (OG + JSON-LD + truncamento seguro) e varredura estática sem `innerHTML`/CDN |

**Contratos e Invariantes:**

* `src/broll_factory/extractors/news_meta.py`:
* `NewsMetadata(BaseModel)`: `url: str`, `domain: str`, `source_name: str`, `headline: str`, `summary: str = ""`, `published_at: str = ""`, `category: str = ""`, `image_url: str | None = None`, `key_points: list[str] = Field(default_factory=list)`.
* `extract_news_metadata_from_url(url: str, *, timeout: float = 15.0, client: httpx.Client | None = None) -> NewsMetadata`:
* Valida `http://`/`https://` (`ValueError` caso contrário).
* Faz GET via `build_http_client` + `request_with_retry` lendo no máximo `2 MB` de HTML.
* Extrai via `html.parser.HTMLParser` (stdlib, zero dependência nova): `<meta property="og:...">`, `<meta name="description">`, `<meta property="article:published_time">`, `<meta property="article:section">`, `<title>` e primeiro bloco `<script type="application/ld+json">` com `headline`/`datePublished`/`publisher`/`description`.
* Nunca copia a matéria completa: limita `headline` a 180 chars e `summary` a 260 chars; quando `summary` tem frases curtas, extrai até 2 `key_points` objetivos.




* 4 novos payloads em `src/broll_factory/render/cards.py`:
* `NewsBriefCardPayload(BaseModel)`: `source_name: str`, `headline: str`, `category: str = ""`, `published_at: str = ""`, `summary: str = ""`, `key_points: list[str] = Field(default_factory=list, max_length=4)`, `source_domain: str = ""`, `image_data_uri: str | None = None`, `highlight_phrase: str | None = None`, `alpha: bool = False`, `style: CardStyleConfig | None = None` (`default_tag="tipo:news"`).
* `LowerThirdCardPayload(BaseModel)`: `title: str`, `subtitle: str = ""`, `kicker: str = ""`, `position: Literal["bottom_left", "bottom_center", "bottom_right", "top_left"] = "bottom_left"`, `alpha: bool = True`, `style: CardStyleConfig | None = None` (`default_tag="tipo:lower-third"`).
* `ChapterTitleCardPayload(BaseModel)`: `chapter_number: str = "01"`, `title: str`, `subtitle: str = ""`, `align: Literal["left", "center"] = "center"`, `alpha: bool = False`, `style: CardStyleConfig | None = None` (`default_tag="tipo:chapter"`).
* `MetricGridItem(BaseModel)`: `label: str`, `value: str`, `detail: str = ""`, `highlighted: bool = False`.
* `MetricGridCardPayload(BaseModel)`: `title: str`, `items: list[MetricGridItem]` (`min_length=2, max_length=6`), `columns: Literal[2, 3] = 2`, `subtitle: str = ""`, `source_label: str = ""`, `stagger_reveal: bool = True`, `alpha: bool = False`, `style: CardStyleConfig | None = None` (`default_tag="tipo:metrics"`).


* `render_card` / `preview_card_png`: aceitam `wallpapers_dir: Path | None = None` opcional; se `style.wallpaper` tiver `mode="image"` e `image_name`, resolve para `image_data_uri` antes de enviar ao template HTML; se `style.wallpaper.mode == "transparent"`, força `alpha=True`.
* `get_card_catalog`: retorna também `easings` (lista de `{id, label, description}`), `wallpaper_presets` (lista de `{id, label, preview_css}`) e `viewport_modes` (`desktop`/`mobile`/`tablet`).

**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/cards.py`, `src/broll_factory/render/wallpapers.py`, `src/broll_factory/http_utils.py`, `src/broll_factory/extractors/__init__.py` e `src/broll_factory/render/__init__.py`.
2. Criar `src/broll_factory/extractors/news_meta.py` e exportar em `src/broll_factory/extractors/__init__.py`.
3. Criar os 4 templates HTML (`news_brief_card.html`, `lower_third_card.html`, `chapter_title_card.html`, `metric_grid_card.html`), todos usando `_common.js`, `Common.applyCardStyle`, `Common.applyWallpaper` e `Common.applyCardMotionV2`, responsivos em `16:9`/`9:16`/`1:1`, sem `innerHTML` nem CDN.
4. Atualizar `src/broll_factory/render/cards.py` e `src/broll_factory/render/__init__.py`.
5. Criar `tests/test_new_cards_v11.py` cobrindo todos os 4 novos cards, `extract_news_metadata_from_url`, curvas customizadas e varredura estática sem `innerHTML`/CDN.

**Edge Cases e Erros Previstos:**

* `extract_news_metadata_from_url("ftp://x")` → `ValueError`.
* Página de notícia com JSON-LD malformado e sem tags `og:*` → fallback limpo para `<title>` e `hostname` sem lançar exceção.
* `NewsBriefCardPayload` com `key_points` acima de 4 itens → `ValidationError`.
* `LowerThirdCardPayload` com `alpha=True` (padrão) → preserva fundo transparente mesmo se `style.wallpaper` estiver ausente.
* `MetricGridCardPayload` com `< 2` ou `> 6` itens → `ValidationError`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_new_cards_v11.py tests/test_new_cards_v10.py tests/test_easing_and_wallpapers_v11.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 5: API REST e WebUI v0.11 — Curvas, Zoom, Mobile, Wallpapers, Pós-Composição e Estúdio com 13 Cards [P1]

### TL;DR

Expõe os novos recursos na API REST (`GET/POST/DELETE /api/wallpapers`, `POST /api/assets/{id}/apply-wallpaper`, `POST /api/cards/extract-news-meta`) e integra toda a experiência na WebUI: controles de curvas/zoom/mobile/preenchimento/wallpaper na Ingestão de URLs, 13 cards + auto-preencher notícia por URL + curvas/intensidade/wallpaper no Estúdio de Cards (`card_studio.js`), biblioteca de Wallpapers e botão **Aplicar Wallpaper** no Drawer para vídeos com transparência. Validado por `pytest tests/test_api_and_ui_v11.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/wallpapers.py` | Assinaturas de `WALLPAPER_PRESETS`, `list_saved_wallpapers`, `save_wallpaper_image`, `delete_wallpaper_image`, `render_wallpaper_png` |
| LER | `src/broll_factory/extractors/news_meta.py` | Assinatura de `extract_news_metadata_from_url` |
| LER | `src/broll_factory/api/server.py` | Mapear endpoints `/api/cards/*` e `/api/assets/*` |
| EDITAR | `src/broll_factory/api/server.py` | Adicionar `GET /api/wallpapers`, `POST /api/wallpapers`, `DELETE /api/wallpapers/{name}`, `GET /wallpapers/{name}`, `POST /api/assets/{asset_id}/apply-wallpaper` e `POST /api/cards/extract-news-meta`; repassar `wallpapers_dir` em `/api/cards/preview` e `/api/cards/generate` |
| EDITAR | `src/broll_factory/api/static/index.html` | Adicionar controles de curvas (`#ingest-scroll-easing`, `#ingest-camera-easing`, `#ingest-zoom-easing`), zoom (`#ingest-zoom-start`, `#ingest-zoom-end`), formato/visão (`#ingest-viewport-mode`, `#ingest-site-aspect`, `#ingest-show-chrome`), wallpaper (`#ingest-wallpaper-mode`, `#ingest-wallpaper-preset`, `#ingest-wallpaper-image`, `#ingest-wallpaper-color-a`, `#ingest-wallpaper-color-b`), seção de aplicar wallpaper no `#asset-drawer`, controles de curvas/intensidade/wallpaper/extrair notícia no Estúdio e badge `v0.11` |
| EDITAR | `src/broll_factory/api/static/styles.css` | Estilos para seletor de wallpapers (`.wallpaper-grid`, `.wallpaper-thumb`), controles compactos de curvas/zoom e bloco de pós-composição no Drawer |
| EDITAR | `src/broll_factory/api/static/ui_helpers.js` | Carregar lista de wallpapers no Drawer quando `asset.has_alpha === true` e ligar botão `#drawer-apply-wallpaper-btn` → `POST /api/assets/{id}/apply-wallpaper` + atualizar Paleta `Ctrl+K` com os 4 novos cards |
| EDITAR | `src/broll_factory/api/static/app.js` | Enviar novos campos de `SiteRenderConfig` (curvas, zoom, mobile, `show_chrome`, `aspect_preset`, `wallpaper`) em `/api/jobs/ingest` e gerenciar upload/remoção de wallpapers |
| EDITAR | `src/broll_factory/api/static/card_studio.js` | Suportar os 13 cards (incluindo `FIELD_SPECS`/`ROW_SPECS` dos 4 novos), adicionar botão `Puxar dados da URL` em `news_brief` (`/api/cards/extract-news-meta`), curvas de entrada/movimento/saída, `motion_intensity` e seletor/upload de `wallpaper` |
| CRIAR | `tests/test_api_and_ui_v11.py` | Testes HTTP de `/api/wallpapers` (upload/list/get/delete + 400 path traversal), `POST /api/assets/{id}/apply-wallpaper` (com `.mov` alpha real gerando novo MP4 com wallpaper), `POST /api/cards/extract-news-meta`, auth `401` e verificação dos marcadores da UI sem `innerHTML` nem CDN |

**Contratos e Invariantes:**

* Novos endpoints em `src/broll_factory/api/server.py` (todos cobertos por `API_TOKEN`):
* `GET /api/wallpapers` → `200 {"presets": [...], "images": [{"name": str, "size_bytes": int, "url": str}]}`.
* `POST /api/wallpapers` (multipart `file: UploadFile`) → valida imagem real via `save_wallpaper_image` → `201 {"name": str, "size_bytes": int, "url": str}`.
* `GET /wallpapers/{name}` → serve imagem segura em `settings.wallpapers_dir` (`400` se nome contiver `/` ou `..`, `404` se inexistente).
* `DELETE /api/wallpapers/{name}` → `200 {"deleted": True, "name": name}` (`404` se inexistente).
* `POST /api/assets/{asset_id}/apply-wallpaper` (body: `wallpaper: WallpaperConfig`, `extra_tags: list[str] = []`, `auto_approve: bool = False`):
* Valida que asset existe (`404`), é vídeo (`400`) e tem `has_alpha=True` (`400` se não tiver transparência) e `wallpaper.mode != "transparent"` (`400`).
* Gera imagem do wallpaper via `render_wallpaper_png`, compõe sobre o vídeo alpha via `compose_video_over_wallpaper` em `asyncio.to_thread`, registra como novo asset MP4 (`uso:fullscreen`, mantendo o master alpha intacto!), gera thumbnail + `dhash` + embedding e retorna `201 AssetRecord`.


* `POST /api/cards/extract-news-meta` (body: `{"url": str}`) → executa `extract_news_metadata_from_url` em `asyncio.to_thread` e retorna `200 NewsMetadata` (`400` se URL inválida).


* WebUI (`index.html`, `app.js`, `ui_helpers.js`, `card_studio.js`):
* Zero `innerHTML` em todos os arquivos JS; zero CDN externa em `index.html` e `styles.css`.
* Preservar 100% dos IDs/marcadores testados nas suítes v0.5–v0.10.1.
* Em `tab-ingest` (`subtab-urls`): opções claras com tooltips para `Curva do scroll` (default `slow_fast_slow`), `Curva da câmera` (`ease_in_out_cubic`), `Curva do zoom` (`ease_in_out_sine`), `Zoom inicial/final`, `Visão` (`desktop`/`mobile`/`tablet`), `Preenchimento` (`fill` default / `adaptive` / `wide` / `fullscreen` / `compact`), checkbox `Mostrar barra do navegador`, `Wallpaper` (`preset`/`gradient`/`solid`/`image`/`transparent`) + botão de upload de imagem de wallpaper.
* Em `card_studio.js`: 13 cards clicáveis no grid, botão `Puxar dados da URL` visível no modo `news_brief`, seletores de curvas/intensidade/wallpaper no customizador.
* No `#asset-drawer`: quando o asset aberto tem `has_alpha === true`, exibe bloco `Aplicar Wallpaper (criar versão opaca MP4)` permitindo escolher preset/gradiente/imagem e gerar nova versão composta com 1 clique.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/wallpapers.py`, `src/broll_factory/extractors/news_meta.py`, `src/broll_factory/api/server.py`, `src/broll_factory/api/static/index.html`, `src/broll_factory/api/static/styles.css`, `src/broll_factory/api/static/ui_helpers.js`, `src/broll_factory/api/static/app.js` e `src/broll_factory/api/static/card_studio.js`.
2. Atualizar `src/broll_factory/api/server.py` com os 6 endpoints novos e repasse de `wallpapers_dir`.
3. Atualizar `index.html`, `styles.css`, `ui_helpers.js`, `app.js` e `card_studio.js`.
4. Criar `tests/test_api_and_ui_v11.py` validando todos os novos endpoints, pós-composição real de `.mov` alpha sobre wallpaper via API, extração de metadados de notícia, auth `401` e ausência de `innerHTML`/CDN em todos os estáticos.

**Edge Cases e Erros Previstos:**

* `POST /api/assets/{id}/apply-wallpaper` em vídeo sem alpha (`has_alpha=False`) → HTTP `400` com mensagem clara.
* `GET /wallpapers/..%2F..%2Fsecret.txt` → HTTP `400`/`404` (nunca escapar de `wallpapers_dir`).
* `POST /api/wallpapers` com arquivo `.exe` ou texto renomeado para `.png` → HTTP `400`.
* `POST /api/cards/extract-news-meta` com URL sem `http(s)` → HTTP `400`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_api_and_ui_v11.py tests/test_cards_api_and_presets_v10.py tests/test_ui_v5.py tests/test_ui_e2e_v6.py tests/test_ui_v7_e2e.py tests/test_ui_v10_e2e.py tests/test_inbox_video_preview_e2e_v101.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes (incluindo todas as suítes Playwright E2E) aprovados.

## Fase 6: CLI/MCP v0.11, E2E Final no Playwright, Bump `v0.11.0`, `repomix-broll-factory-v0.11.0.md` e Release [P2]

### TL;DR

Expõe as novas flags de curvas/zoom/mobile/wallpaper na CLI (`ingest`, `apply-wallpaper`, `card` para os 13 tipos) e no MCP (`apply_wallpaper_to_broll`, `extract_news_brief_metadata`), adiciona teste E2E completo da `v0.11.0` no Playwright, promove a versão para `0.11.0`, gera `repomix-broll-factory-v0.11.0.md` e conclui a release `v0.11.0`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `pyproject.toml` | Confirmar versão atual e `[tool.setuptools.package-data]` |
| LER | `scripts/pack_repomix.py` | Confirmar sincronização automática de `repomix-broll-factory-v<VERSAO>.md` |
| LER | `README.md` | Conferir documentação atual |
| EDITAR | `src/broll_factory/cli.py` | Adicionar `--scroll-easing`, `--camera-easing`, `--zoom-easing`, `--zoom-start`, `--zoom-end`, `--viewport-mode`, `--site-aspect`, `--no-chrome`, `--wallpaper-preset`, `--wallpaper-image` em `ingest` e novo subcomando `apply-wallpaper <asset_id>` |
| EDITAR | `src/broll_factory/mcp_server.py` | Adicionar funções puras + tools MCP com `@tool_guard`: `apply_wallpaper_to_broll` e `extract_news_brief_metadata` |
| CRIAR | `tests/test_cli_mcp_e2e_v11.py` | Testes de CLI (`ingest` com novas flags + `apply-wallpaper`), MCP (`apply_wallpaper_to_broll`, `extract_news_brief_metadata`) e Playwright E2E da `v0.11.0` (13 cards no Estúdio, `news_brief` + extração de metadados, seletor de curvas/mobile/wallpaper em Ingestão e `Aplicar Wallpaper` no Drawer de asset alpha, zero `pageerror`) |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.11.0"` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.11.0"` |
| EDITAR | `README.md` | Documentar `v0.11.0`: curvas de easing, zoom, modo mobile, preenchimento total, wallpapers + pós-composição sobre alpha e os 13 tipos de cards (incluindo `news_brief`) |

**Contratos e Invariantes:**

* CLI (`src/broll_factory/cli.py`):
* `broll-factory apply-wallpaper <asset_id> [--preset studio_dark|...] [--image <nome_ou_caminho>] [--color-a #RRGGBB] [--color-b #RRGGBB] [--blur 0] [--dim 0] [--approve] [--tag TAG ...] [--json]` → compõe novo MP4 a partir do asset alpha sem destruir o original (`exit 0`, ou `1`/`2` em erro sem traceback).


* MCP (`src/broll_factory/mcp_server.py`):
* `apply_wallpaper_to_broll(asset_id: int, wallpaper: dict[str, object], extra_tags: list[str] | None = None, auto_approve: bool = False) -> dict[str, object]`.
* `extract_news_brief_metadata(url: str) -> dict[str, object]`.


* Versão sincronizada em `pyproject.toml` e `src/broll_factory/__init__.py`: `"0.11.0"`.
* Arquivo Repomix gerado obrigatoriamente com versão no nome: `repomix-broll-factory-v0.11.0.md`.

**Passos (ordem estrita):**

1. Ler `src/broll_factory/cli.py`, `src/broll_factory/mcp_server.py`, `pyproject.toml`, `src/broll_factory/__init__.py`, `scripts/pack_repomix.py`, `repomix.config.json`, `README.md` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Atualizar `src/broll_factory/cli.py` e `src/broll_factory/mcp_server.py`.
3. Criar `tests/test_cli_mcp_e2e_v11.py` validando CLI, MCP e E2E real no Chromium.
4. Atualizar `pyproject.toml` (`0.11.0`), `src/broll_factory/__init__.py` (`0.11.0`) e `README.md`.
5. Executar auditoria final de limpeza/DRY em `src/` e `tests/` e rodar a suíte completa `ruff check . && mypy src tests && pytest -q`.
6. Executar `python scripts/pack_repomix.py` confirmando geração de `repomix-broll-factory-v0.11.0.md` e sincronização de `repomix.config.json` sem binários/logs/repomixes antigos.
7. Executar o fluxo de release `v0.11.0`:
* Limpar artefatos antigos de `dist/` e rodar `python -m build`.
* Validar via `zipfile` todos os módulos novos (`render/wallpapers.py`, `extractors/news_meta.py`), os 4 novos templates HTML (`news_brief_card.html`, `lower_third_card.html`, `chapter_title_card.html`, `metric_grid_card.html`) e todos os arquivos de `api/static/` dentro de `dist/broll_factory-0.11.0-*.whl`.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.11.0` (`git tag -a v0.11.0 -m "Release v0.11.0"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que build local e tag `v0.11.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* `broll-factory apply-wallpaper 9999` → exit code `1` com mensagem clara em `stderr`.
* `apply_wallpaper_to_broll` via MCP em asset sem alpha → `@tool_guard` retorna `{"ok": False, "error_code": "validation_error", ...}`.
* `dist/` contendo wheels antigos (`0.10.1`) → limpar `dist/` antes de `python -m build`.
* `repomix` ou `npx` ausente no `PATH` → parar no Circuit Breaker reportando ausência do binário.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && python scripts/pack_repomix.py && python -m build && python -c "import glob, pathlib, zipfile; from broll_factory import __version__; assert __version__ == '0.11.0'; rp = pathlib.Path(f'repomix-broll-factory-v{__version__}.md'); assert rp.exists() and rp.stat().st_size > 10000, rp; w = sorted(glob.glob(f'dist/broll_factory-{__version__}-*.whl'))[-1]; names = set(zipfile.ZipFile(w).namelist()); required = ('broll_factory/render/wallpapers.py', 'broll_factory/extractors/news_meta.py', 'broll_factory/render/templates/news_brief_card.html', 'broll_factory/render/templates/lower_third_card.html', 'broll_factory/render/templates/chapter_title_card.html', 'broll_factory/render/templates/metric_grid_card.html', 'broll_factory/render/templates/site_3d.html', 'broll_factory/render/templates/_common.js', 'broll_factory/api/static/index.html', 'broll_factory/api/static/styles.css', 'broll_factory/api/static/app.js', 'broll_factory/api/static/ui_helpers.js', 'broll_factory/api/static/card_studio.js'); missing = [r for r in required if r not in names]; assert not missing, missing"`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada (incluindo `tests/test_p0_preview_live_and_ytdlp_v11.py` e `tests/test_cli_mcp_e2e_v11.py`), `repomix-broll-factory-v0.11.0.md` gerado sem binários/logs/repomixes antigos, wheel `0.11.0` validada e tag `v0.11.0` confirmada via `git tag -l v0.11.0` (quando em repositório Git).
