# Temas de marca (`BrandTheme`)

Temas são a identidade visual compartilhada do VideoFlow Studio, consumida
pelo `vf-mograph` (cards e templates HTML) e pelo `vf-captions` (cor ativa e
fonte das legendas). O modelo vive em `vf_core.themes.BrandTheme` e é imutável
(`frozen=True`, `extra="forbid"`).

## Presets built-in

| Tema | Acento principal | Cor ativa da legenda | Uso |
| --- | --- | --- | --- |
| `default` | `#38BDF8` | `#FACC15` | Padrão neutro do VideoFlow Studio |
| `bernardes_ai` | `#38BDF8` | `#22D3EE` | Técnico escuro (Bernardes AI) |
| `canal_principal` | `#F59E0B` | `#EC4899` | Editorial vibrante do canal principal |

Listar via CLI/tool:

```bash
uv run --project packages/vf-core vf-core themes
```

## Campos

| Campo | Default | Significado |
| --- | --- | --- |
| `name` | — | Identificador do tema |
| `description` | `""` | Texto livre |
| `accent_color` | — (`#RRGGBB`) | Cor principal (gráficos, destaques) |
| `secondary_color` | — (`#RRGGBB`) | Cor de apoio (séries, fatias) |
| `bg_rgba` | `rgba(15, 23, 42, 0.90)` | Fundo translúcido dos cards |
| `border_rgba` | `rgba(148, 163, 184, 0.25)` | Borda translúcida |
| `text_color` | `#F8FAFC` | Texto principal |
| `muted_color` | `#94A3B8` | Texto secundário/kickers |
| `font_family` | `Segoe UI, Arial, sans-serif` | Fonte dos templates HTML |
| `caption_font` | `Montserrat` | Fonte preferencial das legendas |
| `caption_active_hex` | `#FACC15` | Cor da palavra ativa na legenda |

`accent_color`, `secondary_color` e `caption_active_hex` exigem
`#RRGGBB` válido. `hex_to_ass_color` converte para o padrão ASS em ordem BGR
(`#38BDF8` → `&H00F8BD38`).

## Resolução

`load_brand_theme(name="default", theme_path=None, search_from=None)`:

1. `theme_path` explícito;
2. `<search_from>/brand_theme.json` (tema local do projeto);
3. `<raiz do repositório>/themes/<name>.json`;
4. preset built-in com esse nome.

Nome desconhecido levanta `ValueError("unknown_brand_theme")`; JSON inválido
levanta `ValueError("invalid_brand_theme: <caminho>")`.

## Temas prontos em `themes/`

- `themes/bernardes_ai.json` — perfil técnico escuro.
- `themes/canal_principal.json` — perfil editorial vibrante.

Copie um deles para a pasta do projeto como `brand_theme.json` para torná-lo o
tema local, ou passe o caminho direto (`--theme-path` nos workers).

## Uso nas ferramentas

```bash
# MoGraph com tema (template HTML recebe o BrandTheme)
uv run --project packages/vf-mograph vf-mograph render-template \
  --template lower_third --params '{"name":"VideoFlow Studio","role":"Showcase"}' \
  --theme bernardes_ai --out out/lower_third.webm

# Cards unificados usam style-preset próprio (ex.: tech_dark, ai_neon, minimal_paper)
uv run --project packages/vf-mograph vf-mograph render-card \
  --kind lower_third --payload-json '{"title":"VideoFlow","subtitle":"Studio"}' \
  --style-preset tech_dark --out out/lower_card.webm

# Legendas com tema herdado pelo perfil de canal
uv run --project packages/vf-captions vf-captions generate \
  --output-dir out --job-state job_state.json --channel-profile bernardes_ai
```

- **MoGraph**: `render-template` e `apply-stage` aceitam `--theme`/`--theme-path`
  (e o `ChannelProfile` herdado via `JobState`); as variáveis CSS `--vf-accent`,
  `--vf-accent-2`, `--vf-bg`, `--vf-border`, `--vf-text`, `--vf-muted` e
  `--vf-font` são injetadas nos templates. Um `accent_color` explícito em
  `params` tem prioridade sobre o tema. Cards unificados (`render-card`)
  aceitam `--style-preset` (estilos próprios dos cards) no lugar do tema.
- **Captions**: `captions_generate` aceita `theme`/`theme_path`; a cor ativa
  vira `hex_to_ass_color(theme.caption_active_hex)` e `caption_font` lidera a
  lista de fontes do preset quando o tema é informado.
