# broll-factory

Plataforma local, custo 0, para construir, buscar e montar uma biblioteca de
B-rolls, imagens, efeitos sonoros (SFX) e músicas de fundo (BGM) — Windows 11
(RTX 3060 com fallback CPU; também roda em Linux/macOS):

- **Versão atual: `v0.14.0`** — engenharia completa de UI/UX, drag-and-drop e
  MCP/CLI: Curadoria em grade responsiva de 1/2/3 colunas (sem inspetor
  lateral), sidebar com sublinks hierárquicos de Labels/Sublabels aceitando
  drop de cards, Collection com 5 classes (Vídeos, Imagens, Efeitos SFX,
  Músicas BGM e **Templates & Overlays HTML** com thumbnails inline), cópia e
  colagem de tags via clipboard interno + propagação próxima/selecionados,
  drag-and-drop card→card (mesma classe) e card→Label/Sublabel, animação de
  imagem → vídeo com **Ken Burns / 3D Orbit / 3D Tilt / 3D Zoom + alpha +
  wallpaper**, tags correlatas por classe (`list_related_tags`), geração de
  **3 variações de estilo de cards** (`generate-variants`/`--variants`),
  Estúdio com auto-preview imediato, `Gerar 3 Variações`, ícones SVG nos 13
  tipos e tooltips em todos os controles, Templates HTML com `schemaFields`
  corrigido, preview inline e drop de `.html`, Smart Dropzone unificada
  (vídeo/imagem/SFX/música/`.html`), YouTube embed inline no card, Roteiro
  100% Kdenlive + JSON MCP/API com `Baixar JSON`, logs com contadores e
  filtros por categoria, tooltips `?` universais e busca estritamente
  separada por classe (`search_videos` e demais tools MCP); arquitetura
  realinhada por classes de asset (`video`, `image`, `sfx`, `music` e
  templates/overlays HTML), com **Curadoria** (antigo Inbox), **Collection**
  com Sublabels hierárquicas, conversão bidirecional **Imagem ↔ Vídeo**
  (`generate-broll`, `extract-images` e `ingest-image --animation-mode`),
  rejeição com deleção automática e logs verbosos de curadoria (`curation`);
  launcher Windows `broll-factory.bat` com `stop`/menu `[8]` para encerrar
  qualquer servidor que esteja ocupando a porta e iniciar sempre a versão atual
- Quatro tipos de recurso separados (`video`, `image`, `sfx`, `music`) com
  auto-tagging determinístico (`infer_smart_tags`), reutilização de tags já
  existentes no banco por `media_type` (`match_existing_tags`) e taxonomia
  `ent:`, `tipo:`, `tema:`, `uso:`, `sfx:`, `music:`, `mood:`, `fmt:`,
  `orient:`, `src:`, `img:`, `vid:`
- WebUI **v0.14.0** com 7 áreas (`Curadoria`, `Collection`, `Criação & Ingestão`,
  `Entidades & YouTube`, `Roteiro & Sugestões`, `Preferências & Taxonomia` e
  `Diagnóstico & Logs`), redesign visual de alto contraste com cores por classe
  de asset, biblioteca offline de ícones SVG (`icons.js`), componente unificado
  de card (`curation_ui.js`) com ícones/tooltips em todos os botões e badges,
  sublinks hierárquicos de Labels/Sublabels na sidebar, drag-and-drop de cards
  para Labels e entre cards da mesma classe, clipboard interno de tags
  (`Copiar tags`, `Colar: Mesclar/Substituir`) e propagação (`→ Próx. Mesclar/
  Substituir`, `→ Selecionados`), painel clicável de tags correlatas por classe,
  seletor de animação 3D/Ken Burns + alpha no card de imagem, tooltips/ajuda `?`
  universais, acordeão de detalhes e logs expansíveis com contadores por nível/
  categoria
- **Criação & Ingestão multi-estilo/aleatória**: receitas 1-clique, seleção de
  múltiplos estilos (`style_variants`), `randomize_styles` por URL com seed
  determinística, Estúdio de Cards e Templates HTML com auto-preview imediato
  (`AbortController` + debounce), `Estilo Aleatório`, schema dinâmico
  (`/api/cards/{kind}/schema`, `/api/templates/{slug}/schema`) e controles de
  wallpaper/Ken Burns/transparência
- Templates HTML gerenciados como assets (`/api/templates/*`, `templates` na
  CLI, `list_html_templates`/`render_html_template_broll` no MCP): CRUD, preview
  **"Lorem Ipsum"** automático em 1 clique, formulário dinâmico a partir de
  `data-slot`/`{{mustache}}` e render animado de HTML livre ou completo
- Receitas de ingestão 1-clique (11 built-in + customizadas) com barra de
  receitas na Ingestão, preview individual por link (`<select>` de receita por
  URL), `default_recipe`/`url_recipes` e `labels` no job de ingestão
- Imagens e conversão para B-roll: upload preservando a imagem original
  (`POST /api/upload/image`, `POST /api/assets/{id}/generate-broll`,
  `ingest-image` CLI, `ingest_image`/`generate_broll_from_image` MCP), Labels
  (pastas) com filtro em lote e busca exclusiva de imagens (`search_images`)
- Extração social e de sites enriquecida (Tweet/Instagram/Facebook com mídia
  embutida/fetchV, imagem principal e vídeos internos, extensões de navegador
  via `WEB_EXTENSION_DIRS`) e busca unificada separada por tipo
  (`search_all_resources` MCP)
- SQLite (WAL) com taxonomia obrigatória de tags `ent:`, `tipo:`, `tema:`, `uso:`, `sfx:`, `music:`, `mood:`
- Busca semântica local com SigLIP + penalidade anti-repetição e busca híbrida (`min_score`/`prefer_tags`), com filtros `exclude_ids`/`orientation`/duração e `search_batch` com exclusão mútua entre slots (contrato para buscadores multi-fonte como o `vf-studio`)
- Contrato HTTP/MCP endurecido: escritas atômicas + leitura `utf-8-sig`, retry/circuit-breaker HTTP com limite de 40 MB, metadados de licença/crédito, `blur_bg` sem barras pretas, envelope SFX com `peak_offset_sec`/ganho linear e `@tool_guard` estruturado no MCP (`ok`/`error_code`/`fix_hint`)
- Motor determinístico HTML → vídeo (Playwright): Tweet, Site 3D, Headline, Quote e 13 cards (Stat/Comparison/Chart/Code/List/Social/News Brief/Lower Third/Chapter Title/Metric Grid), com alpha, 10 curvas de easing, zoom, viewport mobile/tablet, preenchimento total, wallpapers (presets, gradiente, sólido, imagem e transparente), preview PNG e looks/transições FFmpeg em passada única
- Estúdio Visual de Cards na WebUI: 13 tipos com formulários dinâmicos (incluindo extração automática de metadados de notícia por URL), customizador de estilo/curvas/intensidade/wallpaper (`CardStyleConfig` + presets próprios no SQLite), scrubber de preview, exemplos em 1 clique e paleta de comandos (`Ctrl+K`); API/CLI/MCP unificados (`/api/cards/*`, `card`/`card-catalog`, `generate_card_broll`, `extract_news_brief_metadata`)
- Wallpapers offline + pós-composição alpha: biblioteca de 10 presets e upload seguro (`/api/wallpapers`, `/wallpapers/{name}`), aplicação em sites/cards e composição de vídeos alpha `.mov`/`.webm` sobre wallpaper em novo MP4 opaco (`apply-wallpaper` na CLI, `apply_wallpaper_to_broll` no MCP, botão **Aplicar Wallpaper** no Drawer da WebUI) mantendo o master original intacto
- Inbox com reprodução universal de vídeos: proxy H.264 em cache para `.mov`/ProRes (master original intacto para download/FCPXML), controles inline, Lightbox (`P`) com Aprovar/Rejeitar e fallback headed anti-bloqueio (`WEB_FALLBACK_HEADED`)
- Extratores custo zero: Tweets (syndication/manual/`twitterapi.io` plugável, com vídeo nativo), sites/imagens via Playwright, download e fatiamento `yt-dlp` + PySceneDetect com filtros de qualidade visual e deduplicação por `dHash` persistido no SQLite
- Biblioteca de SFX local: normalização EBU R128, waveform PNG, sintetizador procedural (8 presets), busca semântica/lexical e pareamento automático no plano de roteiro
- Música de fundo (BGM) custo 0: normalização FLAC `-24 LUFS`, detecção de BPM, 4 beds procedurais loopáveis, busca por mood/BPM e faixa de música contínua no plano
- Exportação determinística de timeline **FCPXML 1.9** (B-rolls + lanes de SFX/música + markers de gaps) para DaVinci Resolve/Premiere/Kdenlive
- Collection paginada com Labels (pastas), filtros e edição em lote, fila assíncrona de ingestão com progresso (jobs), UI web modular em 6 abas, API FastAPI, servidor MCP (stdio) e CLI unificada
- Segurança opcional para LAN/Docker: token (`API_TOKEN`) e CORS configurável (`CORS_ORIGINS`), com alerta no `doctor`
- Diagnóstico de ambiente (`doctor`), manutenção do banco (`reindex`, `gc`, `backup`) e launcher único Windows `broll-factory.bat`

## Instalação (Windows 11, 1 clique)

Baixe `broll-factory-0.14.0-windows-installer.zip` da página de releases,
descompacte e execute **`broll-factory.bat`**:

- Menu `[1]` Instalar Completo (com IA SigLIP / GPU NVIDIA CUDA)
- Menu `[2]` Instalar Leve (sem PyTorch / IA)
- Menu `[3]` Abrir Interface Web (UI)
- Menu `[8]` Parar servidor e liberar a porta

O instalador cria `.venv`, instala o pacote, o Chromium do Playwright, copia
`.env.example` para `.env` (se não existir), roda `init` + `seed-sfx` +
`seed-music` e o `doctor`. Alternativamente, os modos diretos funcionam por
linha de comando: `broll-factory.bat install`, `install-lite`, `open`,
`update`, `doctor`, `mcp-config`, `stats` e `stop` (alias `stop-server`).
Todos os modos (exceto `mcp`, que é silencioso para clientes MCP) mantêm
`pause` ao final quando abertos interativamente; no modo CLI o launcher
encerra com o código de saída do comando (`CLI_MODE`).

O modo `open` (menu `[3]`) sempre executa a limpeza da porta configurada em
`API_PORT` (padrão `64011`) antes de subir o servidor: o utilitário
`scripts/free_port.py` identifica qualquer processo ouvindo nessa porta via
`netstat -ano -p tcp` (independente do idioma do Windows), encerra a árvore
com `taskkill /T /F`, aguarda a porta ficar livre e só então inicia a versão
instalada atual — evitando que uma instância antiga (por exemplo, `v0.12.x`)
continue servindo a UI antiga. Há fallback embutido no `.bat` via
`Get-NetTCPConnection`/`netstat` para o caso de o script não existir.

O launcher também valida versões para nunca abrir a UI errada por engano:

- O menu exibe `broll-factory v0.14.0` e a pasta atual (`%CD%`); se você não
  vir o item `[8]` nem a versão nova, está executando o `.bat` de uma pasta
  antiga (extraia/execute o `broll-factory.bat` da pasta do release atual).
- `open` compara a versão do launcher com `broll_factory.__version__` do
  `.venv` atual; se o pacote instalado for antigo (ex.: `0.12.0`), aborta com
  mensagem clara em vez de abrir a UI antiga — rode `broll-factory.bat install`
  (ou `update`) na pasta correta do release.
- Depois da parada, `open` verifica via socket que a porta está realmente
  livre e consulta `GET /api/health`; se um servidor de versão diferente ainda
  responder, aborta com erro em vez de abrir a versão antiga.

O modo `stop` (ou menu `[8]`) executa apenas essa parada/liberação; se a porta
continuar ocupada, o launcher reporta erro e orienta executar como
administrador.

Desde a `v0.6.2` o instalador/atualizador usa **`uv`** (cache e downloads
paralelos mais rápidos) com **fallback automático para `pip`** quando o
`uv` não está disponível (inclusive bootstrap rápido do `uv` dentro do
`.venv`). A instalação é idempotente: pula a criação do `.venv`, o
download do PyTorch CUDA (se `torch.cuda.is_available()`), o download do
Chromium (se já detectado) e os starter packs já populados
(`seed-sfx`/`seed-music` com `--no-embed`, sem baixar o modelo SigLIP na
hora — ele é baixado lazy na primeira busca semântica, ou via
`broll-factory reindex`). O alvo padrão é `.[ai]` (sem `dev`); para
incluir as ferramentas de desenvolvimento use `broll-factory.bat install --dev`.

## Instalação manual

Requer Python ≥ 3.11 e `ffmpeg`/`ffprobe` no PATH (no Windows:
`winget install -e --id Gyan.FFmpeg`).

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate | Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
pip install -e ".[ai]"        # opcional: embeddings SigLIP locais
playwright install chromium   # necessário para renderização HTML → vídeo
cp .env.example .env          # Windows: copy .env.example .env
```

## Uso (CLI)

```bash
broll-factory init
broll-factory doctor
broll-factory ingest "https://x.com/user/status/123" --tag ent:exemplo
broll-factory ingest "https://example.com" --recipe site_elegant_3d --page-zoom 1.12 --window-distance far --label canal-a
broll-factory ingest --urls-file links.txt --site-duration 12 --site-camera gentle_orbit --site-scroll down --dedup-mode per_anchor --slice-long
broll-factory ingest "https://example.com" --scroll-easing slow_fast_slow --camera-easing ease_in_out_cubic --zoom-easing ease_in_out_sine --zoom-start 1.0 --zoom-end 1.06 --viewport-mode mobile --site-aspect portrait_9_16 --no-chrome --wallpaper-preset sunset_warm
broll-factory ingest "https://example.com" --style-variant site_elegant_3d --style-variant site_distant_wallpaper --randomize-styles
broll-factory ingest-image ./foto.png --label canal-a --source-url "https://example.com/foto" --generate-broll --animation-mode 3d_orbit --wallpaper-preset sunset_warm --alpha --approve --json
broll-factory card stat --payload-json '{"label":"Usuários","value":1234}' --variants 3 --duration 1.5 --fps 30 --json
broll-factory extract-images 42 --count 4 --label canal-a --tag tema:frame --auto-approve --json
broll-factory inspect-template stat --json
broll-factory inspect-template meu-template-html --json
broll-factory suggest-script --file roteiro.txt --max-per-class 3 --min-score 0.15 --json
broll-factory labels --create "Canal Paula" --slug canal-paula --json
broll-factory labels --create "IA Notícias" --parent canal-paula --json
broll-factory labels --json
broll-factory recipes --json
broll-factory templates --json
broll-factory apply-wallpaper 42 --preset ocean_deep --dim 0.2 --approve --tag tema:wallpaper --json
broll-factory apply-wallpaper 42 --image fundo.png --blur 4 --dim 0.15
broll-factory web-login "https://example.com/login"   # salva sessão real (cookies) p/ sites com login/Cloudflare
broll-factory verify-urls --urls-file links.txt        # audita classificação/locale (offline); --live testa acesso real
broll-factory export-logs --out debug.zip             # pacote de debug (logs redigidos + stats/doctor); --format jsonl|txt
broll-factory discover "broll cinematic" --max-results 5
broll-factory slice-entity "https://youtube.com/watch?v=..." --entity exemplo
broll-factory render-tweet --json tweet.json --out tweet.mp4
broll-factory render-headline --json headline.json --out headline.mp4
broll-factory render-quote --json quote.json --out quote.mp4
broll-factory render-site --screenshot site.png --out site3d.mp4
broll-factory search "pessoa falando" --prefer-tag ent:exemplo --min-score 0.22 --orientation landscape --exclude-id 42
broll-factory ingest "https://x.com/user/status/123" --fit-mode blur_bg
broll-factory match-script --srt roteiro.srt --out plan.json
broll-factory seed-sfx
broll-factory ingest-sfx ./efeitos
broll-factory search-sfx "whoosh de transição"
broll-factory seed-music
broll-factory ingest-music ./trilhas
broll-factory search-music "tech para fundo" --min-bpm 100 --max-bpm 120
broll-factory stats
broll-factory export-fcpxml --srt roteiro.srt --out timeline.fcpxml --include-music
broll-factory reindex
broll-factory gc            # dry-run seguro; --apply para limpar de verdade
broll-factory backup --out backup.db
broll-factory serve            # UI em http://127.0.0.1:64011 (troque com API_PORT no .env ou --port)
broll-factory mcp              # servidor MCP em stdio
broll-factory mcp-config       # JSON pronto para clientes MCP
```

## API, UI e MCP

- `broll-factory serve` sobe a API FastAPI + WebUI **v0.14.0** em 7 abas:
  **Curadoria** (antigo Inbox) com cards grandes, preview inline, edição rápida
  de título/tags/Labels, acordeão de detalhes, propagação de tags e rejeição
  com deleção automática; **Collection** somente com aprovados, busca livre,
  árvore hierárquica de Labels/Sublabels e abas por classe preservando filtros;
  **Criação & Ingestão** com receitas multi-estilo/aleatórias, upload local,
  Estúdio Visual (auto-preview, `Estilo Aleatório`, schema tooltips) e Templates
  HTML (auto-preview + schema dinâmico); **Entidades & YouTube** com thumbnail e
  embed exclusivo; **Roteiro & Sugestões** com `POST /api/script/suggest-assets`
  para Kdenlive/MCP; **Preferências & Taxonomia** com Tags por tipo,
  Labels/Sublabels e biblioteca de Wallpapers; e **Diagnóstico & Logs** com logs
  filtráveis por categoria e detalhes JSON expansíveis. Tudo offline com ícones
  SVG (`icons.js`), `curation_ui.js`, favicon próprio e ajuda `?` universal.
- Endpoints em destaque: `/api/assets` (paginado/ordenado com `X-Total-Count`,
  filtros `labels`, `include_sublabels`, `media_type` e `status`),
  `/api/assets/batch-status`, `/api/assets/batch-tags`,
  `/api/assets/batch-labels`, `/api/assets/copy-tags`,
  `/api/assets/{id}/tags`, `/api/assets/{id}/labels`,
  `/api/assets/{id}/generate-broll` (com `animation_mode`, `wallpaper`,
  `alpha` e `easing`), `/api/assets/{id}/extract-images`,
  `/api/assets/{id}/apply-wallpaper`, `/api/assets/{id}/approve`,
  `/api/assets/{id}/reject` (deleção automática por padrão),
  `/api/labels` (`GET`/`POST`/`PATCH`/`DELETE`, com `parent_slug`),
  `/api/tags` (`GET`/`DELETE`) e `/api/tags/rename`, `/api/upload/image`,
  `/api/wallpapers` (`GET`/`POST`/`DELETE`), `/wallpapers/{name}`,
  `/api/templates` (`GET`/`POST`/`PUT`/`DELETE`, `/preview`, `/render`),
  `/api/templates/catalog`, `/api/templates/{slug}/schema`,
  `/api/templates/{slug}/thumb`, `/api/tags/related`,
  `/api/cards/{kind}/schema`, `/api/cards/extract-news-meta`,
  `/api/cards/generate-variants`, `/api/cards/*`,
  `/api/recipes` (`GET`/`POST`/`DELETE`), `/api/ingest/preview-urls`,
  `/api/jobs/ingest` (`default_recipe`/`url_recipes`/`labels`/
  `style_variants`/`randomize_styles`), `/api/jobs/slice-entity`,
  `/api/script/suggest-assets`, `/api/sfx/*`, `/api/music/*`,
  `/api/upload/*`, `/api/discover`, `/api/stats`, `/api/match-script`,
  `/api/export/fcpxml`, `/api/doctor`, `/api/logs`, `/api/search/batch`.
- Servidor MCP (stdio) com separação estrita por classe nas buscas:
  `search_broll`/`search_videos` (só `video`), `search_images` (só `image`),
  `search_sfx` (só `sfx`) e `search_music` (só `music`), todas com
  `status="approved"` e filtro `labels` com `include_sublabels=True`; além de
  `search_broll_batch`, `search_all_resources`, `list_related_tags`,
  `health_check`, `mark_broll_used`, `list_entities`,
  `mark_sfx_used`, `ingest_sfx`, `mark_music_used`, `ingest_music`,
  `ingest_image`, `generate_broll_from_image` (com `animation_mode`,
  `wallpaper`, `alpha` e `easing`), `extract_images_from_video`,
  `get_library_stats`, `list_labels`, `create_label` (com `parent_slug`),
  `assign_labels`, `copy_tags_between_assets`, `list_recipes`,
  `list_html_templates`, `list_available_templates`, `inspect_template_schema`,
  `render_html_template_broll`, `match_script_brolls`,
  `suggest_assets_for_script`, `export_timeline_fcpxml`,
  `list_card_types_and_effects`, `preview_card_broll`, `generate_card_broll`,
  `generate_card_variants`, `apply_wallpaper_to_broll`,
  `extract_news_brief_metadata` e `ingest_urls`
  (`recipe`/`url_recipes`/`labels`/`style_variants`/`randomize_styles`). Todas
  registradas com `@tool_guard` (`ok`/`error_code`/`message`/`fix_hint`).
  Gere a configuração com `broll-factory mcp-config` (aponta para
  `broll-factory.bat mcp`) ou `broll-factory.bat mcp-config`.

## Desenvolvimento

```bash
ruff check . && mypy src tests && pytest -q
python scripts/pack_repomix.py   # gera repomix-broll-factory-v<versão>.md
```

Release atual: `v0.14.0` (redesign visual completo da WebUI com cores por
classe, ícones SVG e tooltips `?` universais; Curadoria em grade responsiva de
2–3 colunas sem inspetor lateral; sidebar com sublinks hierárquicos de
Labels/Sublabels e drag-and-drop; clipboard de tags + propagação;
drag-and-drop entre cards da mesma classe; Collection com 5 classes incluindo
Templates & Overlays HTML com thumbnails inline; Estúdio de Cards com
auto-preview imediato, ícones nos 13 tipos, `Estilo Aleatório` e **Gerar 3
Variações**; correção do `schemaFields` em templates HTML; smart dropzone de
vídeo/imagem/SFX/música/`.html`; seletor 3D/Ken Burns + alpha na imagem;
YouTube embed inline; Roteiro Kdenlive/MCP com `Baixar JSON`; logs com
contadores e categorias; MCP/CLI com `search_videos`, `list_related_tags`,
`generate_card_variants`, parâmetros 3D/alpha/wallpaper em
`generate_broll_from_image` e flags `--animation-mode`/`--wallpaper-preset`/
`--alpha`/`--variants`; instalador Windows `0.14.0`).
Antes (`v0.13.3`): correção crítica do launcher Windows nos comandos
`for /f` que chamavam `.venv\Scripts\python.exe`: as aspas externas em volta
do executável relativo faziam o `cmd` remover as aspas erradas e quebrar a
linha com `'.venv\Scripts\python.exe" -c "from' is not recognized`, deixando a
versão detectada como `desconhecida` e quebrando também a leitura do `.env` e
a contagem de SFX/músicas dos starter packs; agora todos os `for /f` usam
`%VENV_PY%` relativo sem aspas externas, com teste estático de regressão;
instalador Windows `0.13.3`).
Antes (`v0.13.2`): endurecimento do launcher Windows para impedir
abertura silenciosa de versão antiga: novo `scripts/free_port.py` com
`netstat -ano -p tcp` + `taskkill /T /F` + espera por socket (independente do
idioma do Windows); menu exibe versão do launcher e pasta `%CD%`;
`open` valida que `broll_factory.__version__` do `.venv` é igual à versão do
launcher, verifica que a porta ficou livre após o `stop` e compara a versão do
`/api/health` antes de abrir o navegador, abortando com mensagens claras em
caso de `.bat`/venv antigos ou servidor de versão diferente; fallbacks
PowerShell/netstat mantidos no `.bat`; instalador Windows `0.13.2`.
Antes (`v0.13.1`): correção do launcher Windows `broll-factory.bat`: novo
modo `stop`/`stop-server` e item de menu `[8]` para encerrar qualquer servidor
ouvindo na `API_PORT` e liberar a porta; modo `open`/menu `[3]` parando
automaticamente a instância anterior; descoberta de PID via
`Get-NetTCPConnection -State Listen` com fallback `netstat -ano -p tcp`,
encerramento com `taskkill /PID /T /F` e espera ativa até a porta ficar livre.
Antes (`v0.13.0`): arquitetura realinhada por classes de asset e
evolução completa da WebUI/API/CLI/MCP: Labels com `parent_slug`/`full_path`,
árvore recursiva com filtro `include_sublabels` e proteção anti-ciclo;
extração de frames **Vídeo → Imagens** (`extract_frames_from_video`/
`extract_images_from_video`/`extract-images`) preservando o original; conversão
**Imagem → Vídeo** já existente integrada ao fluxo bidirecional; rejeição com
deleção automática e logs `curation`; propagação de tags (`copy-tags`); schemas
inteligentes para os 13 cards e templates HTML (`/api/cards/{kind}/schema`,
`/api/templates/{slug}/schema`, `list_available_templates`,
`inspect_template_schema`); estilos aleatórios determinísticos e multi-estilo
(`style_variants`/`randomize_styles` com seed SHA-256 por URL); sugestões de
roteiro separadas por classe (`POST /api/script/suggest-assets`,
`suggest-script`, `suggest_assets_for_script`) para Kdenlive/MCP; auto-tagging
com reaproveitamento de tags existentes por `media_type`; WebUI v0.13.0 com 7
áreas, biblioteca offline `icons.js`, `curation_ui.js`, `card_studio.js` com
auto-preview/`Estilo Aleatório`, `html_templates.js` com schema dinâmico, logs
expansíveis e ajuda `?` universal; MCP com isolamento estrito de `media_type`
nas buscas e novas tools `create_label`, `copy_tags_between_assets`,
`extract_images_from_video`, `list_available_templates`,
`inspect_template_schema` e `suggest_assets_for_script`; CLI com
`extract-images`, `inspect-template`, `suggest-script`, `labels --parent`,
`--style-variant`/`--randomize-styles`; Repomix versionado
`repomix-broll-factory-v0.13.0.md`).
Antes (`v0.12.1`): correções P0 e otimizações sobre a `v0.12.0`:
canonização de `youtube-nocookie.com` e roteamento de embeds para `yt-dlp`,
validação fail-closed de vídeos embutidos/imagem principal em `work_dir`
com `Content-Type`/`probe_media`/PIL sem arquivos HTML órfãos em `data/media`,
deduplicação de mídia secundária por página canônica em lotes e separação
`created_ids`/`reused_ids`, rejeição de SVG, DRY de auto-tagging/wallpapers/
templates/matcher, `GET /api/templates/{slug}` com `html_content`, coerção de
tags nos 12 prefixos no Drawer/Estúdio/Templates, reutilização de um único
Chromium por thread com `reuse_render_browser()` nos jobs e GC de temporários
expirados `> 1h` em `data/tmp/`; Repomix versionado
`repomix-broll-factory-v<versão>.md`.
Antes (`v0.12.0`): separação dos 4 tipos de recurso `video`/`image`/`sfx`/
`music` + Collection aprovada com busca live e Labels (pastas), auto-tagging
inteligente `infer_smart_tags` em todas as ingestões, extração social/FetchV
e de sites com imagem principal/vídeos embutidos, upload e conversão de
imagens em B-roll preservando o original, Templates HTML como assets com
preview **"Lorem Ipsum"** e animação automática de HTML livre, 11 Receitas de
ingestão 1-clique com seleção individual por link, controles `page_zoom`/
`window_distance`/`window_scale`, favicon SVG, MCP inteligente (`search_images`,
`search_all_resources`, `ingest_image`, `generate_broll_from_image`,
`list_labels`, `assign_labels`, `list_recipes`, `list_html_templates`,
`render_html_template_broll`) e CLI v0.12 (`--recipe`/`--page-zoom`/
`--window-distance`/`--label`, `ingest-image`, `labels`, `recipes`, `templates`).
Antes (`v0.11.0`): 10 curvas de easing `EasingCurve`, zoom início/fim,
viewport desktop/mobile/tablet, preenchimento total `window_fit="fill"`,
wallpapers offline com 10 presets + upload/pós-composição alpha em MP4,
13 cards incluindo `news_brief` com extração de metadados de notícia por URL e
WebUI v0.11 com Estúdio completo e botão **Aplicar Wallpaper** no Drawer.
Antes (`v0.10.1`): preview web automático de vídeos `.mov`/ProRes no Inbox via
proxy H.264 em cache + controles inline + Lightbox `P` com Aprovar/Rejeitar,
deduplicação explícita `--dedup-mode`/`SiteDedupMode` (`per_anchor`,
`static_anchors_only`, `per_page`) com logs completos por item, fallback headed
anti-bloqueio via `WEB_FALLBACK_HEADED` e Repomix versionado.
Antes (`v0.10.0`): motor unificado de estilo/efeitos de cards:
`CardStyleConfig` com 7 presets built-in + presets próprios no SQLite, 9
efeitos de entrada / 4 de saída / 9 de movimento / 4 de destaque, proporções
`16:9`/`9:16`/`1:1` e looks/transições FFmpeg em passada única; 6 novos
templates offline — `stat`, `comparison`, `chart`, `code`, `list_timeline`,
`social_comment` — com registro unificado `render/cards.py`; API/CLI/MCP de
cards (`/api/cards/*`, `card`/`card-catalog`, `generate_card_broll`) e o
Estúdio Visual de Cards na WebUI com scrubber, swatches, exemplos em 1 clique
e paleta `Ctrl+K`. Inclui a camada `v0.9.0` abaixo.
Antes (`v0.9.0`): canonização determinística de URLs e deduplicação
estrita por página — página repetida é reutilizada, exceto no modo estático com
âncora `#:~:text=` localizada na tela —, presets de câmera elegantes e janela
adaptativa ao conteúdo nos sites 3D, agrupamento de links por tipo na ingestão,
barras de progresso ricas com cancelamento cooperativo (**Parar**) e sistema de
logs estruturados JSONL com exportação `JSONL`/`TXT`/`ZIP` na API, WebUI, CLI
(`export-logs`) e MCP).
Antes (`v0.8.0`): fontes multi-formato confiáveis com sessões reais de navegador
(`web-login`/CDP/`WEB_USER_DATA_DIR`), destaque `#:~:text=` e agrupamento por
`base_url`. Antes disso, a reformulação completa da WebUI na `v0.7.0`. Porta padrão
da UI web `64011` (configurável via `API_PORT` no `.env` ou `serve --port`). Na
`v0.6.2`, o instalador/atualizador foi acelerado com `uv` + fallback `pip`, skips
idempotentes e `--dev` opcional. Veja `PLANO_V11.md`/`PLANO_V10.md`/`PLANO_V9.md`/`PLANO_V8.md` e `PLANO_V7.md`
para o plano de correções P0/P1 da auditoria da v0.6.0 e o histórico em
`PLANO.md`/`PLANO_V2.md`/`PLANO_V3.md`/`PLANO_V4.md`/`PLANO_V5.md`/`PLANO_V6.md`.
