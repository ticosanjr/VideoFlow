## TL;DR

* **Objetivo:** Garantir que todos os formatos de fonte (vídeos YouTube/Facebook, tweets, sites com fragmentos `#:~:text=` — incluindo os 54 links de referência em domínios protegidos como `openai.com`, `help.openai.com`, `learn.chatgpt.com`, `deploymentsafety.openai.com`, `snorkel.ai`, `osworld-v2.xlang.ai` e `[helpx.adobe.com/br/](https://helpx.adobe.com/br/)` — imagens HTTP diretas e mídias embutidas `data:video|image;base64`) gerem B-rolls confiáveis com suporte a sessões/contas reais do navegador (bypass de bloqueios/Cloudflare/login), destaque visual da passagem, agrupamento de captura por `base_url` e renderização de sites totalmente configurável (duração maior, parado ou animado, plano 2D ou 3D, giro completo/360° e scroll para cima/baixo/ida-e-volta/desligado).
* **Plano:** 6 fases em ordem sequencial (`Fase 1` → `Fase 6`)
* **Critério global de pronto:** `ruff check . && mypy src tests && pytest -q` com exit code 0 + `repomix` atualizado + release `v0.8.0` concluída com PASS

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; criar abstrações fora do especificado; salvar telas de bloqueio Cloudflare/CAPTCHA como B-roll.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados, `pathlib.Path` e `encoding="utf-8"` / `encoding="utf-8-sig"` em todo I/O Windows.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Configuração de Sessão Web/Anti-Bloqueio, Parser `#:~:text=`, Locale por URL e `data:` URI [P0]

### TL;DR

Adiciona configurações tipadas de sessão de navegador e padrão de sites em `Settings`, cria `extractors/web_utils.py` (parser WICG `#:~:text=`, inferência de locale por URL, detector de páginas bloqueadas/Cloudflare e decodificador seguro `data:video|image;base64`) e valida todos os 54 links de referência. Validado por `pytest tests/test_web_utils_and_links.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/io_utils.py` | Reutilizar `write_bytes_atomic` |
| EDITAR | `src/broll_factory/config.py` | Adicionar configurações de sessão web (`web_browser_channel`, `web_user_data_dir`, `web_storage_state_path`, `web_cdp_url`, `web_headless`, `web_challenge_wait_sec`, `web_default_locale`) e defaults de render de site (`site_default_duration_sec`) |
| EDITAR | `.env.example` | Documentar as novas variáveis `WEB_*` e `SITE_DEFAULT_DURATION_SEC` |
| CRIAR | `src/broll_factory/extractors/web_utils.py` | `parse_text_fragment`, `infer_locale_from_url`, `detect_block_reason`, `decode_data_uri_to_file` e `DATA_URI_MIME_EXT` |
| EDITAR | `src/broll_factory/extractors/__init__.py` | Exportar símbolos públicos de `web_utils.py` |
| CRIAR | `tests/test_web_utils_and_links.py` | Testes de `Settings`, `parse_text_fragment`, `infer_locale_from_url`, `detect_block_reason`, `decode_data_uri_to_file` e validação dos 54 links de referência |
| NÃO TOCAR | `src/broll_factory/extractors/web.py` | Captura Playwright pertence à Fase 2 |

**Contratos e Invariantes:**

* Novos campos em `Settings` (`src/broll_factory/config.py`):
* `web_browser_channel: Literal["", "chrome", "msedge", "chromium"] = ""` (vazio = Chromium padrão do Playwright; `"chrome"`/`"msedge"` usa navegador real instalado no Windows)
* `web_user_data_dir: Path | None = None` (perfil persistente dedicado onde o usuário mantém sessões logadas; string vazia ou `"."` vira `None`)
* `web_storage_state_path: Path | None = None` (arquivo JSON de cookies/localStorage gerado por `web-login`; string vazia ou `"."` vira `None`)
* `web_cdp_url: str | None = None` (ex.: `"[http://127.0.0.1:9222](http://127.0.0.1:9222)"` para conectar ao Chrome/Edge já aberto do usuário com suas sessões ativas; string vazia vira `None`; se preenchido deve começar com `http://`, `https://`, `ws://` ou `wss://`, caso contrário `ValueError`)
* `web_headless: bool = True`
* `web_challenge_wait_sec: float = Field(default=12.0, ge=0.0, le=120.0)`
* `web_default_locale: str = "auto"` (`"auto"` infere do path da URL; ou locale explícito como `"en-US"`, `"pt-BR"`)
* `site_default_duration_sec: float = Field(default=10.0, gt=0.0, le=60.0)`
* Validação fail-closed: `web_cdp_url` e `web_user_data_dir` são mutuamente exclusivos (`ValueError` se ambos preenchidos).


* `src/broll_factory/extractors/web_utils.py`:
* `parse_text_fragment(url: str) -> tuple[str, str | None]`:
* Remove a diretiva `:~:text=...` do fragmento, retornando `(base_url, highlight_text)`.
* Suporta `#:~:text=...`, `#anchor:~:text=...`, `#:~:text=a&text=b` (usa a primeira diretiva `text=`) e sintaxe `[prefix-,]textStart[,textEnd][,-suffix]`.
* Decodifica percent-encoding UTF-8 (`%20`, `%2C`, `%C3%97` → `×`, `%3A` → `:`, `%2F` → `/`) e normaliza espaços internos (`re.sub(r"\s+", " ", text).strip()`).
* Se `textEnd` presente (parte sem `-` inicial/final após `textStart`), retorna `f"{textStart} ... {textEnd}"` ou retorna `(base_url, textStart)` com `textEnd` separado? Para simplicidade determinística na busca DOM, retornar `textStart` limpo e expor `parse_text_fragment_parts(url: str) -> tuple[str, str | None, str | None]` retornando `(base_url, text_start, text_end)`.


* `infer_locale_from_url(url: str, default_locale: str = "en-US") -> str`:
* Se `default_locale != "auto"`, retorna `default_locale`.
* Inspeciona segmentos do path (case-insensitive): `/br/`, `/pt-br/`, `/pt/` → `"pt-BR"`; `/es/`, `/es-es/`, `/es-mx/` → `"es-ES"`; `/it/`, `/it-it/` → `"it-IT"`; `/fr/`, `/fr-fr/` → `"fr-FR"`; `/de/`, `/de-de/` → `"de-DE"`; qualquer outro (incluindo `/en/`, `openai.com`, `[help.openai.com/en/](https://help.openai.com/en/)`, `learn.chatgpt.com`, `snorkel.ai`, `osworld-v2.xlang.ai`, `deploymentsafety.openai.com`) → `"en-US"`.


* `detect_block_reason(status_code: int | None, title: str, body_text: str) -> str | None`:
* Detecta bloqueios anti-bot/paywall/CAPTCHA reais:
* `status_code in (401, 403, 429, 503)` combinado com página curta (`len(body_text.strip()) < 2500`) ou marcadores de desafio → retorna `"http_{status_code}_blocked"`.
* Marcadores no título/corpo (casefold): `"just a moment..."`, `"checking your browser"`, `"attention required! | cloudflare"`, `"verify you are human"`, `"enable javascript and cookies to continue"`, `"access denied"`, `"pardon our interruption"`, `"sorry, you have been blocked"`, `"cf-chl-widget"`, `"challenges.cloudflare.com"` → retorna `"cloudflare_or_bot_challenge"`.
* Caso contrário retorna `None`.




* `DATA_URI_MIME_EXT: dict[str, str]`: `video/mp4` (`.mp4`), `video/webm` (`.webm`), `video/quicktime` (`.mov`), `image/png` (`.png`), `image/jpeg` (`.jpg`), `image/webp` (`.webp`), `image/gif` (`.gif`).
* `decode_data_uri_to_file(data_uri: str, output_dir: Path, stem: str, *, max_bytes: int = 100 * 1024 * 1024) -> tuple[Path, Literal["video", "image"]]`:
* Valida formato `data:<mime>;base64,<payload>`, MIME em `DATA_URI_MIME_EXT`, tamanho estimado `(len(payload) * 3) // 4 <= max_bytes` antes de decodificar, payload não vazio e tamanho decodificado `<= max_bytes`.
* Grava atomicamente via `write_bytes_atomic` e retorna `(path, "video" | "image")`.





**Passos (ordem estrita):**

1. Ler `src/broll_factory/config.py`, `.env.example`, `src/broll_factory/io_utils.py` e `src/broll_factory/extractors/__init__.py`.
2. Atualizar `src/broll_factory/config.py` e `.env.example` preservando 100% dos defaults e validações existentes.
3. Criar `src/broll_factory/extractors/web_utils.py` e exportar seus símbolos em `src/broll_factory/extractors/__init__.py`.
4. Criar `tests/test_web_utils_and_links.py` contendo a lista constante `REFERENCE_54_LINKS` com todas as 54 URLs exatas da especificação, validando:
* `parse_text_fragment` decodificando corretamente todas as 51 URLs web (`December 14, 2026`, `26× faster`, `17×`, `Pro 100: 5 hours/week`, `10.4.2 System safeguards`, `painel Camadas`, `Task showcase`, `1.6 hours`, etc.) e agrupando em exatamente 8 `base_url` únicos + 3 URLs YouTube (`PTuBIC_1tmc`, `suIHOhNhgao`, `HyCI00V-rDA`).
* `infer_locale_from_url` retornando `"pt-BR"` para `[helpx.adobe.com/br/](https://helpx.adobe.com/br/)...` e `"en-US"` para os demais 50 links web.
* `detect_block_reason` identificando Cloudflare/403 e retornando `None` em página normal de artigo.
* `decode_data_uri_to_file` com MP4/PNG válidos e rejeição fail-closed de MIME inválido / tamanho excedido.
* Validações fail-closed de `Settings` (`web_cdp_url` + `web_user_data_dir` juntos → `ValidationError`, `web_cdp_url` inválido → `ValidationError`).



**Edge Cases e Erros Previstos:**

* `Settings(web_cdp_url="[http://127.0.0.1:9222](http://127.0.0.1:9222)", web_user_data_dir=Path("profile"))` → lançar `ValidationError`.
* `Settings(web_cdp_url="ftp://invalid")` → lançar `ValidationError`.
* `parse_text_fragment` com `%C3%97`, `%3A`, `%2F`, `%2C` → decodificar para `×`, `:`, `/`, `,` sem quebrar a `base_url`.
* `detect_block_reason(200, "Meet Skydive", "This article mentions Cloudflare and access denied in prose..." * 100)` → texto longo de artigo real com HTTP 200 sem título de challenge não deve gerar falso positivo (`None`); checar marcadores de challenge no título OU quando `len(body_text) < 4000`.
* `decode_data_uri_to_file` com `data:text/html;base64,...` ou base64 excedendo `max_bytes` → lançar `ValueError`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_web_utils_and_links.py tests/test_db.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.
## Fase 2: Captura Web com Sessões Reais, Bypass de Bloqueios, Destaque Cross-Node e `capture_website_passages` [P0]

### TL;DR

Evolui `extractors/web.py` com suporte a sessões/contas reais (CDP em Chrome/Edge aberto, `user_data_dir` persistente, `storage_state` JSON e `channel` Chrome/Edge), stealth + espera controlada por challenge Cloudflare + erro fail-closed `WebBlockedError`, login interativo `open_interactive_login_session`, destaque visual cross-node de trechos `#:~:text=` com cálculo de janela de scroll (inclusive páginas > 8000px) e `capture_website_passages` (1 carregamento para N passagens da mesma URL). Validado por `pytest tests/test_web_capture_v8.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/extractors/web_utils.py` | Reutilizar `parse_text_fragment_parts`, `infer_locale_from_url`, `detect_block_reason` |
| LER | `src/broll_factory/config.py` | Ler campos `web_*` de `Settings` |
| EDITAR | `src/broll_factory/extractors/web.py` | Adicionar `WebBlockedError`, `WebSessionConfig`, stealth + sessão persistente/CDP/storage_state, espera de challenge, destaque cross-node de passagem, `capture_website_passages` e `open_interactive_login_session` |
| EDITAR | `src/broll_factory/extractors/__init__.py` | Exportar `WebBlockedError`, `WebSessionConfig`, `capture_website_passages`, `open_interactive_login_session` |
| CRIAR | `tests/test_web_capture_v8.py` | Testes com servidor HTTP local efêmero (página longa multi-seção, trecho dividido entre tags `<span>`/`<b>`, página simulando Cloudflare 403 → `WebBlockedError`, 1 requisição GET para 3 passagens na mesma URL e persistência de `storage_state`) |
| NÃO TOCAR | `src/broll_factory/render/renderer.py` | Alterações de `site_3d` pertencem à Fase 3 |

**Contratos e Invariantes:**

* `WebBlockedError(WebCaptureError)`: lançada quando a página permanece bloqueada por Cloudflare/CAPTCHA/403/401 após `challenge_wait_sec`, contendo `url`, `reason` e instrução acionável (`broll-factory web-login` ou `WEB_CDP_URL`).
* `WebSessionConfig(BaseModel)`:
* `browser_channel: Literal["", "chrome", "msedge", "chromium"] = ""`
* `user_data_dir: Path | None = None`
* `storage_state_path: Path | None = None`
* `cdp_url: str | None = None`
* `headless: bool = True`
* `challenge_wait_sec: float = 12.0`
* `locale: str = "auto"`
* Classmethod `from_settings(settings: Settings) -> WebSessionConfig`.


* `WebCaptureResult` (novos campos opcionais retrocompatíveis):
* `highlight_text: str | None = None`
* `highlight_found: bool = False`
* `recommended_scroll_start_pct: float = 0.0`
* `recommended_scroll_end_pct: float = 0.65`
* `matched_excerpt: str = ""`


* Gestão de sessão Playwright (`_open_web_context(driver, session: WebSessionConfig, locale: str)`):
* Prioridade exata:
1. Se `session.cdp_url` preenchido: `browser = driver.chromium.connect_over_cdp(session.cdp_url)` → usa contexto existente (ou cria nova aba em `browser.contexts[0]`), fechando **somente a `page` criada** em `finally` (nunca fecha o navegador real do usuário!).
2. Se `session.user_data_dir` preenchido: cria diretório e chama `driver.chromium.launch_persistent_context(str(user_data_dir), headless=session.headless, channel=channel_or_none, viewport=..., locale=locale, args=["--disable-blink-features=AutomationControlled"])`.
3. Caso contrário: `driver.chromium.launch(headless=session.headless, channel=channel_or_none, args=["--disable-blink-features=AutomationControlled"])` + `browser.new_context(viewport=..., locale=locale, storage_state=str(storage_state_path) if exists else None, user_agent=_DESKTOP_UA, extra_http_headers={"Accept-Language": f"{locale},en;q=0.9"})`.


* Sempre injeta script de stealth via `context.add_init_script`: remove `navigator.webdriver` (`Object.defineProperty(navigator, 'webdriver', {get: () => undefined})`), define `navigator.languages` coerente com `locale`.


* Navegação + Espera de Challenge (`_navigate_and_verify(page, url, timeout_ms, challenge_wait_sec)`):
* Executa `page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)` seguido de espera best-effort por `networkidle` (timeout curto `4000ms`, não falha se analytics/websocket mantiver rede aberta).
* Avalia `detect_block_reason(status_code, title, body_text)`. Se bloqueado e `challenge_wait_sec > 0`, aguarda em intervalos de `1000ms` até o challenge resolver (ex.: Cloudflare JS challenge resolvido automaticamente em sessão real/headed) ou esgotar `challenge_wait_sec`.
* Se continuar bloqueado após o tempo limite → lança `WebBlockedError` fail-closed.
* Injeta `_HIDE_CSS` expandido ocultando também modais regionais/intercom/banners fixos comuns (`[id*="cookie"]`, `[class*="cookie"]`, `[id*="consent"]`, `[class*="consent"]`, `[aria-label*="cookie" i]`, `[id*="onetrust"]`, `[class*="onetrust"]`, `[id*="didomi"]`, `[class*="didomi"]`, `[id*="cmp"]`, `[class*="modal-backdrop"]`, `[id*="locale-modal"]`, `[class*="region-banner"]`, `.intercom-lightweight-app`, `#intercom-container`).


* Destaque visual de passagem (`_apply_passage_highlight(page, highlight_text)`):
* Limpa qualquer `<mark data-broll-hl="1">` anterior restaurando o texto original (`parent.normalize()`).
* Normaliza busca (`×`↔`x`, aspas curvas→retas, whitespace colapsado, case-insensitive).
* Passo A: busca substring em um único nó de texto (`TreeWalker(SHOW_TEXT)`), envolve a ocorrência exata em `<mark data-broll-hl="1" style="...">`.
* Passo B (cross-node fallback, ex.: `<b>Pro 100:</b> 5 hours/week` ou `<span>26×</span> faster`): percorre blocos semânticos (`p, li, td, th, h1, h2, h3, h4, blockquote, dd, dt, div`) cujo `innerText` normalizado contém o trecho; destaca os nós de texto daquele bloco que compõem a ocorrência via `Range` / `<mark data-broll-hl="1">` (ou aplica borda/fundo de destaque no menor elemento folha que contém o trecho) — zero `innerHTML` com input externo.
* Retorna `{found, top, height, pageHeight, excerpt}` e calcula janela de recorte `clip_y` (para páginas > `_MAX_HEIGHT_PX = 8000`) + `recommended_scroll_start_pct` / `recommended_scroll_end_pct` centrados na passagem.


* `capture_website(url, output_dir, *, extract_images=False, min_image_width=800, max_images=5, timeout_ms=25000, highlight_text: str | None = None, locale: str | None = None, session: WebSessionConfig | None = None) -> WebCaptureResult`:
* Totalmente retrocompatível com chamadas existentes.


* `capture_website_passages(url: str, passages: Sequence[str | None], output_dir: Path, *, timeout_ms: int = 25000, locale: str | None = None, session: WebSessionConfig | None = None) -> list[WebCaptureResult]`:
* Abre a página `base_url` **1 única vez**, executa `_warmup_lazy_images(page)` e gera 1 screenshot distinto por passagem na ordem exata de `passages`.


* `open_interactive_login_session(url: str, *, storage_state_path: Path | None = None, user_data_dir: Path | None = None, browser_channel: Literal["", "chrome", "msedge", "chromium"] = "", wait_for_enter: Callable[[], None] | None = None) -> Path`:
* Valida URL http/https e exige pelo menos um entre `storage_state_path` ou `user_data_dir` (`ValueError` se ambos `None`).
* Abre janela visível (`headless=False`), navega para `url`, aguarda usuário concluir login/Cloudflare (`wait_for_enter()` ou `input(...)`), salva `storage_state` se configurado e fecha limpo em `finally`.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/extractors/web_utils.py`, `src/broll_factory/config.py`, `src/broll_factory/extractors/web.py` e `src/broll_factory/extractors/__init__.py`.
2. Atualizar `src/broll_factory/extractors/web.py` implementando `WebBlockedError`, `WebSessionConfig`, `_open_web_context`, `_navigate_and_verify`, destaque single-node + cross-node, janela `clip` para páginas > 8000px, `capture_website_passages` e `open_interactive_login_session`.
3. Atualizar `src/broll_factory/extractors/__init__.py`.
4. Criar `tests/test_web_capture_v8.py` com servidor HTTP local efêmero validando:
* Destaque de trecho simples (`December 14, 2026`) no topo e trecho cross-node (`<b>26×</b> faster` e `<td>Pro 100:</td><td>5 hours/week</td>`) no rodapé de uma página de ~4500px, verificando `highlight_found=True` e `recommended_scroll_start_pct` diferente entre topo e rodapé.
* `capture_website_passages` com 3 passagens na mesma URL fazendo **exatamente 1** requisição HTTP GET e gerando 3 PNGs distintos.
* Página retornando HTTP `403` com `"Just a moment... Verify you are human"` lançando `WebBlockedError` (fail-closed, sem salvar PNG de erro).
* `storage_state_path` com cookie real enviado automaticamente na requisição HTTP local (comprovando autenticação via sessão salva).



**Edge Cases e Erros Previstos:**

* Página retornando Cloudflare 403 / Turnstile → lançar `WebBlockedError`, não deixar PNG de erro em `output_dir`.
* `storage_state_path` configurado no `Settings`, mas arquivo ainda não existe → abrir contexto limpo sem crashar (fail-soft apenas quando arquivo opcional não foi criado ainda; se existir mas for JSON inválido, lançar `WebCaptureError`).
* `cdp_url` inacessível → lançar `WebCaptureError` claro informando como abrir Chrome/Edge com `--remote-debugging-port=9222`.
* Conexão via `cdp_url` concluída ou com erro → fechar apenas a `page` aberta pelo `broll-factory`, nunca chamar `browser.close()` no Chrome pessoal do usuário.
* `highlight_text` contendo `×` (`26× faster`) quando a página usa `x` ou vice-versa → normalização encontra corretamente.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_web_capture_v8.py tests/test_extractors.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 3: Motor `site_3d.html` e `renderer.py` — Animação, Giro Completo, Scroll Cima/Baixo e Parado Configuráveis [P1]

### TL;DR

Atualiza `site_3d.html` e `renderer.py` para tornar todos os aspectos da renderização de sites 100% opcionais e configuráveis: duração customizável (default `10.0s`), modo estático/plano 2D (`static`, `flat`), oscilações 3D (`tilt_left`, `tilt_right`, `zoom_in`, `zoom_out`), giro completo (`full_turn` e `spin_360` com verso estilizado) e scroll totalmente configurável (`none`, `down`, `up`, `down_up`, `up_down`). Validado por `pytest tests/test_site3d_modes.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/templates/_common.js` | Confirmar funções disponíveis em `window.__BrollCommon` |
| EDITAR | `src/broll_factory/render/templates/site_3d.html` | Suportar `animated`, `enable_3d`, `enable_scroll`, `scroll_mode` (`none`/`down`/`up`/`down_up`/`up_down`), `camera_preset` (`static`/`flat`/`tilt_left`/`tilt_right`/`zoom_in`/`zoom_out`/`full_turn`/`spin_360`) e face traseira para `spin_360` |
| EDITAR | `src/broll_factory/render/renderer.py` | Expandir `SiteCameraPreset`, adicionar `SiteScrollMode`, `SiteRenderConfig` e novos campos retrocompatíveis em `Site3DPayload` + `render_site_3d` |
| EDITAR | `src/broll_factory/render/__init__.py` | Exportar `SiteScrollMode` e `SiteRenderConfig` |
| CRIAR | `tests/test_site3d_modes.py` | Testes de renderização (curta duração em pytest) cobrindo todos os `camera_preset`, todos os `scroll_mode`, modo `animated=False` (primeiro e último frame idênticos), `enable_3d=False`, `enable_scroll=False` e validações fail-closed |

**Contratos e Invariantes:**

* Tipos em `src/broll_factory/render/renderer.py`:
* `SiteCameraPreset = Literal["static", "flat", "tilt_left", "tilt_right", "zoom_in", "zoom_out", "full_turn", "spin_360"]`
* `SiteScrollMode = Literal["none", "down", "up", "down_up", "up_down"]`
* `SiteRenderConfig(BaseModel)` (reutilizado por `ingest.py`, `jobs.py`, API, MCP e CLI — DRY):
* `duration_sec: float = Field(default=10.0, gt=0.0, le=60.0)`
* `camera_preset: SiteCameraPreset = "full_turn"`
* `scroll_mode: SiteScrollMode = "down_up"`
* `animated: bool = True` (quando `False`, trava câmera estática e scroll em `none`)
* `enable_3d: bool = True` (quando `False`, zera `tilt_x`/`tilt_y` e usa plano 2D)
* `enable_scroll: bool = True` (quando `False`, força `scroll_mode="none"`)
* `enable_highlight: bool = True`
* `tilt_x_deg: float = Field(default=6.0, ge=-45.0, le=45.0)`
* `tilt_y_deg: float = Field(default=-12.0, ge=-45.0, le=45.0)`
* `scroll_start_pct: float | None = Field(default=None, ge=0.0, le=1.0)`
* `scroll_end_pct: float | None = Field(default=None, ge=0.0, le=1.0)`


* `Site3DPayload` (retrocompatível com testes da v0.1–v0.7):
* Mantém todos os campos atuais com defaults antigos (`scroll_start_pct=0.0`, `scroll_end_pct=0.65`, `tilt_x_deg=6.0`, `tilt_y_deg=-12.0`, `camera_preset="tilt_left"`, `alpha=False`).
* Adiciona opcionais: `scroll_mode: SiteScrollMode = "down"`, `animated: bool = True`, `enable_3d: bool = True`, `enable_scroll: bool = True`.




* Comportamento determinístico de `src/broll_factory/render/templates/site_3d.html` em `window.__renderFrame(frameIndex, totalFrames)`:
* `t = clamp01(frameIndex / Math.max(1, totalFrames - 1))`.
* **Scroll (`pct`):**
* Se `!state.animated || !state.enable_scroll || scrollMode === "none"`: `pct = startPct` (fixo no ponto focado).
* `"down"`: `pct = startPct + (endPct - startPct) * easeInOut(t)`.
* `"up"`: `pct = endPct - (endPct - startPct) * easeInOut(t)`.
* `"down_up"`: primeira metade `t <= 0.5` desce `startPct → endPct` com `easeInOut(t * 2)`; segunda metade `t > 0.5` sobe `endPct → startPct` com `easeInOut((t - 0.5) * 2)`.
* `"up_down"`: primeira metade sobe `endPct → startPct`, segunda metade desce `startPct → endPct`.


* **Câmera / 3D:**
* Se `!state.enable_3d || cameraPreset === "flat"`: `tiltX = 0`, `tiltY = 0`, `scale = (!state.animated || cameraPreset === "flat" || cameraPreset === "static") ? 1.0 : (cameraPreset === "zoom_in" ? 1.0 + 0.06 * eased : cameraPreset === "zoom_out" ? 1.06 - 0.06 * eased : 1.0)`.
* Se `!state.animated || cameraPreset === "static"`: `tiltX = baseTiltX`, `tiltY = baseTiltY`, `scale = 1.0`, brilho `#shine` fixo.
* `"tilt_left"` / `"tilt_right"` / `"zoom_in"` / `"zoom_out"`: preservam exatamente as fórmulas existentes.
* `"full_turn"`: arco completo elegante ida e volta — `tiltY = Math.sin(t * Math.PI * 2) * 20.0`, `tiltX = baseTiltX + Math.cos(t * Math.PI * 2) * 3.0`, `scale = 0.96 + 0.06 * Math.sin(t * Math.PI)` (mostra o site de ambos os ângulos 3D suavemente e fecha o ciclo sem corte brusco).
* `"spin_360"`: rotação completa de 360° no eixo Y — `tiltY = baseTiltY + 360.0 * easeInOut(t)`, `tiltX = baseTiltX * Math.cos(t * Math.PI * 2)`, com elemento `.card-back` (`transform: rotateY(180deg); backface-visibility: hidden`) exibindo o domínio (`url_label`) estilizado enquanto o cartão passa pela parte de trás.





**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/templates/_common.js`, `src/broll_factory/render/templates/site_3d.html`, `src/broll_factory/render/renderer.py` e `src/broll_factory/render/__init__.py`.
2. Atualizar `src/broll_factory/render/templates/site_3d.html` mantendo zero CDN, zero `innerHTML` e compatibilidade completa com `alpha=True/False` e face traseira `.card-back` apenas visível em rotação 3D (`backface-visibility: hidden`).
3. Atualizar `src/broll_factory/render/renderer.py` e `src/broll_factory/render/__init__.py` adicionando `SiteScrollMode`, `SiteRenderConfig` e os novos campos em `Site3DPayload`.
4. Criar `tests/test_site3d_modes.py` validando:
* Todos os 8 `SiteCameraPreset` (`static`, `flat`, `tilt_left`, `tilt_right`, `zoom_in`, `zoom_out`, `full_turn`, `spin_360`) gerando MP4 válidos.
* Todos os 5 `SiteScrollMode` (`none`, `down`, `up`, `down_up`, `up_down`) sobre screenshot `1920x4000`.
* Modo `animated=False` + `enable_3d=False` produzindo frame inicial e frame final visualmente idênticos via `render_preview_png(sample_t=0.0)` vs `sample_t=1.0`.
* Validações fail-closed em `SiteRenderConfig` (`duration_sec <= 0`, `scroll_end_pct < scroll_start_pct`).



**Edge Cases e Erros Previstos:**

* `SiteRenderConfig(scroll_start_pct=0.8, scroll_end_pct=0.2)` → lançar `ValidationError`.
* `Site3DPayload(screenshot_path=..., animated=False, camera_preset="spin_360", scroll_mode="down_up")` → `animated=False` sobrepõe ambos e mantém vídeo parado.
* `Site3DPayload(screenshot_path=..., enable_3d=False, camera_preset="full_turn")` → mantém janela 2D plana sem rotação 3D.
* `screenshot_path` menor que a altura do viewport (`1920x600`) com `scroll_mode="down_up"` → `scrollable = Math.max(0, imageHeight - viewportHeight) = 0`, sem `NaN` nem deslocamento fora da tela.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_site3d_modes.py tests/test_renderer.py tests/test_templates_and_parallel.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.
## Fase 4: Ingestão Unificada Multi-Formato (`ingest.py`, `jobs.py`) — Batch por `base_url`, Imagens, `data:` URIs e Vídeos Longos [P1]

### TL;DR

Habilita `IngestPipeline` e `JobManager` a processar qualquer combinação dos formatos encontrados nos 54 links (sites agrupados por `base_url` em 1 captura compartilhada com `SiteRenderConfig` completo, vídeos YouTube com fatiamento opcional + cache de download repetido, tweets, imagens HTTP diretas e `data:video|image;base64` URIs), sem colapsar passagens distintas da mesma página por `dHash`. Validado por `pytest tests/test_ingest_all_formats_v8.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/extractors/web.py` | Assinaturas de `capture_website`, `capture_website_passages`, `WebSessionConfig`, `WebBlockedError` |
| LER | `src/broll_factory/extractors/web_utils.py` | Assinaturas de `parse_text_fragment`, `decode_data_uri_to_file` |
| LER | `src/broll_factory/render/renderer.py` | Assinatura de `SiteRenderConfig` e `Site3DPayload` |
| EDITAR | `src/broll_factory/pipeline/ingest.py` | Expandir `classify_url` (`tweet`, `video`, `image`, `website`, `data_video`, `data_image`), integrar `SiteRenderConfig`, `WebSessionConfig`, `slice_long_videos`, `clips_per_video` e agrupamento por `base_url` em `ingest_urls_batch` |
| EDITAR | `src/broll_factory/pipeline/jobs.py` | Repassar `site_config`, `slice_long_videos`, `clips_per_video` e agrupar passagens web por `base_url` em `_run_ingest_urls` mantendo progresso item-a-item |
| CRIAR | `tests/test_ingest_all_formats_v8.py` | Testes end-to-end com os 54 links de referência (validando agrupamento de 51 links web em 8 carregamentos + 3 YouTube fatiados), imagens HTTP diretas, `data:video/mp4;base64`, `data:image/png;base64` e modos de `SiteRenderConfig` |

**Contratos e Invariantes:**

* `UrlKind = Literal["tweet", "video", "image", "website", "data_video", "data_image"]` em `src/broll_factory/pipeline/ingest.py`:
* `data:video/...;base64,...` → `"data_video"`
* `data:image/...;base64,...` → `"data_image"`
* `x.com` / `twitter.com` com `/status/` → `"tweet"`
* `youtube.com` / `youtu.be` / `facebook.com` / `fb.watch` → `"video"`
* URL `http(s)://` cujo path termina em `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif` → `"image"`
* Qualquer outra URL `http(s)://` válida → `"website"`


* `IngestPipeline`:
* Parâmetros opcionais retrocompatíveis em `ingest_url` e `ingest_urls_batch`:
* `site_config: SiteRenderConfig | None = None` (quando `None`, usa `SiteRenderConfig(duration_sec=settings.site_default_duration_sec)` para sites novos com `#:~:text=` ou default `duration_sec=settings.site_default_duration_sec`, mantendo `5.0s` apenas se explicitado)
* `web_session: WebSessionConfig | None = None` (default `WebSessionConfig.from_settings(self.settings)`)
* `slice_long_videos: bool = False`, `long_video_threshold_sec: float = 20.0`, `clips_per_video: int = 5`


* **Comportamento por formato:**
* `website`: extrai `(base_url, highlight_text)` via `parse_text_fragment(url)`. Quando `highlight_text` presente e `site_config.enable_highlight`: usa `max_dhash_distance=None` e `max_duplicate_sim=None` para que múltiplas passagens da mesma página (ex.: 23 links de `[openai.com/index/meet-skydive/](https://openai.com/index/meet-skydive/)`) gerem B-rolls distintos sem serem colapsadas. Aplica `site_config` (`duration_sec`, `camera_preset`, `scroll_mode`, `animated`, `enable_3d`, `enable_scroll`, `tilt_x_deg`, `tilt_y_deg`). Quando `site_config.scroll_start_pct`/`scroll_end_pct` forem `None`, usa `result.recommended_scroll_start_pct`/`recommended_scroll_end_pct` (e quando `scroll_mode in ("down_up", "up_down")` sem destaque específico, usa `[0.0, 0.85]` para percorrer a página de cima a baixo e voltar).
* `video`: se `slice_long_videos=True` e `start_sec is None` e `probe_media(downloaded).duration_sec > long_video_threshold_sec`, chama `slice_video_into_brolls(..., max_clips=clips_per_video, encoder=settings.video_encoder, fit_mode=fit_mode)` registrando cada clipe; caso contrário normaliza em clipe único como antes.
* `image`: baixa com `build_http_client` + `download_with_limit(..., max_bytes=15 * 1024 * 1024)`, converte via `image_to_ken_burns` e registra com `tipo:kenburns`, `uso:fullscreen`.
* `data_video`: decodifica via `decode_data_uri_to_file`, normaliza com `normalize_video(..., fit_mode=fit_mode)` e registra com `tipo:footage`, `uso:fullscreen`.
* `data_image`: decodifica via `decode_data_uri_to_file`, converte via `image_to_ken_burns(..., min_width=320)` e registra com `tipo:kenburns`, `uso:fullscreen`.


* **Agrupamento inteligente em `ingest_urls_batch` e `JobManager._run_ingest_urls`:**
* Helper reutilizável `IngestPipeline.pre_capture_websites(urls: Sequence[str], work_dir: Path, *, site_config: SiteRenderConfig, web_session: WebSessionConfig) -> dict[str, WebCaptureResult | Exception]`:
* Identifica todas as URLs classificadas como `"website"`, agrupa por `base_url`, chama `capture_website_passages(base_url, passages, ...)` **uma única vez por `base_url**` e indexa cada resultado pela URL original completa.
* Se uma `base_url` falhar (ex.: `WebBlockedError`), armazena a exceção para cada URL daquela `base_url` sem abortar os outros domínios!


* Tanto `ingest_urls_batch` quanto `JobManager._run_ingest_urls` usam esse pré-cache compartilhado para que um lote com os 54 links abra apenas **8 páginas web** (e não 51), mantendo progresso item-a-item e erro rastreável por URL.





**Passos (ordem estrita):**

1. Ler `src/broll_factory/extractors/web.py`, `src/broll_factory/extractors/web_utils.py`, `src/broll_factory/render/renderer.py`, `src/broll_factory/pipeline/ingest.py`, `src/broll_factory/pipeline/jobs.py` e `src/broll_factory/pipeline/__init__.py`.
2. Atualizar `src/broll_factory/pipeline/ingest.py` com todos os 6 formatos em `classify_url`, `SiteRenderConfig`, `WebSessionConfig`, `slice_long_videos`, `pre_capture_websites` e renderização respeitando todas as opções.
3. Atualizar `src/broll_factory/pipeline/jobs.py` para aceitar `site_config`, `slice_long_videos`, `clips_per_video` e usar `pre_capture_websites` em `_run_ingest_urls` limpando `work_dir` em `finally`.
4. Criar `tests/test_ingest_all_formats_v8.py` testando:
* Os **54 links de referência** submetidos em lote a `ingest_urls_batch` (mockando apenas `capture_website_passages`, `download_video_section` e `render_site_3d` para rapidez determinística): confirma que `capture_website_passages` foi chamado exatamente **8 vezes** (uma por `base_url` único), `download_video_section` exatamente **3 vezes** (os 3 vídeos YouTube), e todos os 54 links produziram B-rolls com `report.errors == []`.
* Ingestão real (sem mock de FFmpeg) de `data:video/mp4;base64,...`, `data:image/png;base64,...`, imagem HTTP direta (servidor local efêmero) e vídeo longo fatiado (`slice_long_videos=True`).
* Propaga `SiteRenderConfig(duration_sec=12.0, camera_preset="full_turn", scroll_mode="down_up")` e `SiteRenderConfig(duration_sec=4.0, animated=False, enable_3d=False, enable_scroll=False)` até `render_site_3d`.



**Edge Cases e Erros Previstos:**

* 23 links para `[https://openai.com/index/meet-skydive/#:~:text=](https://openai.com/index/meet-skydive/#:~:text=)...` no mesmo lote → 1 única chamada a `capture_website_passages` com 23 passagens e 23 assets criados (nenhum colapsado pelo `dHash`).
* 1 domínio bloqueado (`WebBlockedError`) no meio de um lote de 54 links → os itens daquele domínio entram em `report.errors` com a causa exata (`WebBlockedError`), enquanto todos os outros domínios e vídeos YouTube são concluídos normalmente.
* `data:text/plain;base64,...` passado para `classify_url` → lançar `ValueError` fail-closed.
* `slice_long_videos=True` em um clipe curto de 5s (`< 20s`) → não chama `PySceneDetect`; apenas normaliza como 1 clipe.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_ingest_all_formats_v8.py tests/test_search_and_ingest.py tests/test_quality_and_tweet_video.py tests/test_jobs_and_batch_api.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.

## Fase 5: API REST e WebUI — Controles Completos de Sites, Sessão Web e Vídeos Longos [P1]

### TL;DR

Expõe `SiteRenderConfig` e `slice_long_videos` nos endpoints `/api/ingest`, `/api/jobs/ingest` e `/api/preview/site`, adiciona `/api/web/session-status` para a UI mostrar o status da sessão autenticada e atualiza a sub-aba `URLs em Lote` na WebUI com controles opcionais claros e tooltips (duração, modo 3D/giro completo/parado/plano, scroll cima-baixo/parado, destaque `#:~:text=` e fatiamento de vídeos longos). Validado por `pytest tests/test_api_and_ui_v8.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/broll_factory/render/renderer.py` | Assinatura de `SiteRenderConfig` |
| LER | `src/broll_factory/extractors/web.py` | Assinatura de `WebSessionConfig` |
| EDITAR | `src/broll_factory/api/server.py` | Aceitar `site_config`, `slice_long_videos`, `clips_per_video` em `POST /api/ingest` e `POST /api/jobs/ingest`; adicionar `GET /api/web/session-status` |
| EDITAR | `src/broll_factory/api/static/index.html` | Adicionar painel dobrável/organizado de **Opções de Sites & Vídeos** na sub-aba `URLs em Lote` (duração, animação/giro completo/parado/plano 2D, scroll cima-baixo/parado, destaque de passagem, fatiar vídeos longos + badge de sessão web com tooltip) |
| EDITAR | `src/broll_factory/api/static/app.js` | Enviar `site_config`, `slice_long_videos`, `clips_per_video` em `/api/jobs/ingest` e exibir status da sessão web em Diagnóstico/Ingestão |
| CRIAR | `tests/test_api_and_ui_v8.py` | Testes HTTP (`/api/jobs/ingest` com `site_config` e `slice_long_videos`, `/api/web/session-status`, proteção `API_TOKEN`) e verificação dos novos controles na UI sem `innerHTML` nem CDN |

**Contratos e Invariantes:**

* `src/broll_factory/api/server.py`:
* `POST /api/ingest` e `POST /api/jobs/ingest`: novos campos opcionais retrocompatíveis:
* `site_config: SiteRenderConfig | None = None`
* `slice_long_videos: bool = False`
* `clips_per_video: int = Field(default=5, ge=1, le=40)`


* `GET /api/web/session-status` → `200`:
```json
{
  "browser_channel": "",
  "cdp_configured": false,
  "user_data_dir_exists": false,
  "storage_state_exists": false,
  "headless": true,
  "default_locale": "auto",
  "site_default_duration_sec": 10.0,
  "hint": "..."
}

```


(Nunca expõe o conteúdo de cookies ou tokens do arquivo `storage_state`!)


* WebUI (`index.html` + `app.js`):
* Controles adicionados na seção de ingestão de URLs com `<label>` + `data-tooltip` explicativo:
* `#ingest-site-duration` (`type="number"`, default `10`, min `1`, max `60`) — duração dos B-rolls de site em segundos.
* `#ingest-site-camera` (`<select>`: `full_turn` "Giro completo 3D", `spin_360` "Giro 360°", `tilt_left` "Inclinação esquerda", `tilt_right` "Inclinação direita", `zoom_in` "Zoom in", `zoom_out` "Zoom out", `static` "Parado (3D fixo)", `flat` "Parado (Plano 2D)").
* `#ingest-site-scroll` (`<select>`: `down_up` "Desce e sobe", `up_down` "Sobe e desce", `down` "Só para baixo", `up` "Só para cima", `none` "Sem scroll (parado)").
* Checkboxes: `#ingest-site-animated` (checked), `#ingest-site-3d` (checked), `#ingest-site-highlight` (checked), `#ingest-slice-long` (unchecked) + `#ingest-clips-per-video` (default `5`).


* Zero `innerHTML`, zero CDN externa, preservando todas as marcas dos testes de UI existentes.



**Passos (ordem estrita):**

1. Ler `src/broll_factory/render/renderer.py`, `src/broll_factory/extractors/web.py`, `src/broll_factory/api/server.py`, `src/broll_factory/api/static/index.html` e `src/broll_factory/api/static/app.js`.
2. Atualizar `src/broll_factory/api/server.py` repassando `site_config`, `slice_long_videos` e `clips_per_video` e adicionando `GET /api/web/session-status`.
3. Atualizar `src/broll_factory/api/static/index.html` e `src/broll_factory/api/static/app.js`.
4. Criar `tests/test_api_and_ui_v8.py` cobrindo os novos contratos HTTP e marcadores da UI.

**Edge Cases e Erros Previstos:**

* `POST /api/jobs/ingest` com `site_config={"duration_sec": 0}` ou `clips_per_video=100` → HTTP `400`/`422` sem criar job.
* `GET /api/web/session-status` com `api_token` configurado e sem header → HTTP `401`.
* Desmarcar `#ingest-site-animated` na UI → envia `animated: false` corretamente em `site_config`.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check src tests && mypy src tests && pytest tests/test_api_and_ui_v8.py tests/test_ui_v5.py tests/test_ui_e2e_v6.py tests/test_jobs_and_batch_api.py -q`
* **PASS:** exit code 0, zero erros de lint/mypy e 100% dos testes aprovados.
## Fase 6: CLI (`web-login`, `verify-urls` e Opções de Site), MCP v0.8, Bump `v0.8.0`, `repomix` e Release [P1]

### TL;DR

Atualiza MCP (`ingest_urls` com `site_config` e `slice_long_videos`) e CLI (`ingest` com todas as flags de site/scroll/giro/duração/fatiamento, `web-login` para salvar sessão real em sites com login/Cloudflare e `verify-urls` para auditar listas de links como os 54 de referência), promove versão para `0.8.0`, atualiza `README.md`, executa `repomix` e conclui a release `v0.8.0`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `pyproject.toml` | Conferir versão atual e `package-data` |
| LER | `repomix.config.json` | Conferir inclusão de `src/**/*` e exclusões binárias |
| LER | `README.md` | Conferir seções de CLI, sessão web e B-rolls de site |
| EDITAR | `src/broll_factory/mcp_server.py` | Atualizar `ingest_urls` aceitando `site_config: dict[str, object] |
| EDITAR | `src/broll_factory/cli.py` | Adicionar flags de site/vídeo em `ingest`, subcomando `web-login` (salvar sessão real em Chrome/Edge/Chromium) e subcomando `verify-urls` (testar/auditar acessibilidade e classificação de URLs a partir de argumentos ou `--file`) |
| CRIAR | `tests/test_cli_mcp_v8.py` | Testes de `ingest` com flags de site (`--site-duration`, `--site-camera`, `--site-scroll`, `--site-static`, `--site-flat`, `--slice-long`), `web-login`, `verify-urls` com arquivo contendo os 54 links e MCP `ingest_urls` |
| EDITAR | `pyproject.toml` | Atualizar `version = "0.8.0"` |
| EDITAR | `src/broll_factory/__init__.py` | Atualizar `__version__ = "0.8.0"` |
| EDITAR | `README.md` | Documentar `v0.8.0` (sessões reais com `web-login`/CDP/`WEB_USER_DATA_DIR`, bypass de bloqueios, giro completo/scroll configurável em sites e `verify-urls`) |

**Contratos e Invariantes:**

* Atualizações em `src/broll_factory/cli.py`:
* Em `broll-factory ingest`: aceitar `<url ...>` OU `--urls-file <arquivo.txt>` (1 URL por linha, ignorando linhas vazias e `#` comentários, lido com `read_text_utf8`) + flags opcionais:
* `--site-duration FLOAT` (default `settings.site_default_duration_sec`)
* `--site-camera {static,flat,tilt_left,tilt_right,zoom_in,zoom_out,full_turn,spin_360}` (default `full_turn`)
* `--site-scroll {none,down,up,down_up,up_down}` (default `down_up`)
* `--site-static` (define `animated=False`)
* `--site-flat` (define `enable_3d=False`)
* `--no-site-scroll` (define `enable_scroll=False`)
* `--no-site-highlight` (define `enable_highlight=False`)
* `--slice-long` e `--clips-per-video INT` (default `5`)


* Novo subcomando `broll-factory web-login <url> [--storage-state <path>] [--user-data-dir <dir>] [--channel {chrome,msedge,chromium}]`:
* Default de `--storage-state`: `settings.web_storage_state_path or (settings.data_dir / "web_session.json")`.
* Chama `open_interactive_login_session(...)` e imprime o caminho salvo + dica para configurar no `.env`.


* Novo subcomando `broll-factory verify-urls [url ...] [--urls-file <file.txt>] [--live] [--json]`:
* Modo padrão (offline, rápido): classifica cada URL (`video`/`website`/`tweet`/`image`/`data_*`), extrai `(base_url, highlight_text)` e `locale`, contabiliza páginas únicas e retorna exit code `0` se todas forem válidas ou `2` se houver URLs inválidas.
* Com `--live`: testa realmente cada `base_url` via `capture_website_passages` (usando a sessão web configurada no `.env`, verificando se `highlight_found` bateu e se houve `WebBlockedError`) e cada vídeo via `yt-dlp --simulate --no-warnings`, imprimindo relatório completo por URL (exit code `0` se tudo acessível, `2` se houver bloqueio/erro).




* Versão sincronizada em `pyproject.toml` e `src/broll_factory/__init__.py`: `"0.8.0"`.

**Passos (ordem estrita):**

1. Ler `src/broll_factory/mcp_server.py`, `src/broll_factory/cli.py`, `pyproject.toml`, `src/broll_factory/__init__.py`, `repomix.config.json`, `README.md` e inspecionar `.github/workflows/*` ou scripts de release existentes.
2. Atualizar `src/broll_factory/mcp_server.py` e `src/broll_factory/cli.py`.
3. Criar `tests/test_cli_mcp_v8.py` cobrindo: `broll-factory verify-urls --urls-file` com arquivo contendo todos os 54 links de referência (exit code `0`, 54 links válidos, 8 `base_url` web únicos, 3 vídeos YouTube, `pt-BR` na Adobe e `en-US` na OpenAI), `ingest --site-duration 12 --site-camera full_turn --site-scroll down_up --slice-long` encaminhando `SiteRenderConfig`, `ingest --site-static --site-flat --no-site-scroll`, `web-login` (mockando `open_interactive_login_session`) e MCP `ingest_urls` com `site_config`.
4. Atualizar `pyproject.toml` (`0.8.0`), `src/broll_factory/__init__.py` (`0.8.0`) e `README.md`.
5. Executar auditoria final de limpeza/DRY em `src/` e `tests/` e rodar a suíte completa `ruff check . && mypy src tests && pytest -q`.
6. Executar `repomix` (ou `npx -y repomix` se não estiver no `PATH`) confirmando atualização limpa contendo `extractors/web_utils.py`, `extractors/web.py`, `render/templates/site_3d.html`, `pipeline/ingest.py` e sem binários/caches.
7. Executar o fluxo de release `v0.8.0`:
* Limpar artefatos antigos de `dist/` e rodar `python -m build`.
* Validar via `zipfile` que `dist/broll_factory-0.8.0-*.whl` inclui `extractors/web_utils.py`, `render/templates/site_3d.html`, `render/templates/_common.js` e todos os arquivos de `api/static/`.
* Se o repositório Git estiver inicializado e limpo após commit da release, criar tag anotada `v0.8.0` (`git tag -a v0.8.0 -m "Release v0.8.0"`). Se houver workflow/script de release configurado no repositório, executar o fluxo exato configurado; se não houver remote configurado, reportar no output que build local e tag `v0.8.0` foram concluídos sem push remoto.



**Edge Cases e Erros Previstos:**

* `broll-factory ingest` chamado sem URLs nem `--urls-file` → retornar exit code `2` com mensagem clara em `stderr`.
* `broll-factory verify-urls --urls-file` contendo 1 URL malformada → retornar exit code `2` listando a URL inválida sem abortar a validação das outras.
* `broll-factory web-login` com URL inválida (`ftp://...`) → retornar exit code `1` sem abrir browser.
* `repomix` ou `npx` ausente no `PATH` → parar no Circuit Breaker reportando a ausência do binário.

**Validação (PASS/FAIL):**

* **Comando:** `ruff check . && mypy src tests && pytest -q && npx -y repomix && python -m build && python -c "import glob, zipfile; w = sorted(glob.glob('dist/broll_factory-0.8.0-*.whl'))[-1]; names = set(zipfile.ZipFile(w).namelist()); required = ('broll_factory/extractors/web_utils.py', 'broll_factory/extractors/web.py', 'broll_factory/render/templates/site_3d.html', 'broll_factory/render/templates/_common.js', 'broll_factory/api/static/index.html', 'broll_factory/api/static/styles.css', 'broll_factory/api/static/app.js'); missing = [r for r in required if r not in names]; assert not missing, missing"`
* **PASS:** exit code 0 em todos os comandos, 100% da suíte `pytest` aprovada (incluindo validação dos 54 links em `tests/test_web_utils_and_links.py`, `tests/test_ingest_all_formats_v8.py` e `tests/test_cli_mcp_v8.py`), `repomix` atualizado sem mídia binária/caches, wheel `0.8.0` validada e tag `v0.8.0` confirmada via `git tag -l v0.8.0` (quando em repositório Git).



