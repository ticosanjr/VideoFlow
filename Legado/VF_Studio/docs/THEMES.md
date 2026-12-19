# Temas de marca (`BrandTheme`)

Os temas são a identidade visual compartilhada do VF Studio,
consumida pelo `vf-motion` (templates HTML) e pelo `vf-captions`
(cor ativa e fonte das legendas). O modelo vive em
`vf_core.themes.BrandTheme` e é imutável (`frozen=True`).

## Presets built-in

| Tema | Acento principal | Cor ativa da legenda | Uso |
| --- | --- | --- | --- |
| `default` | `#38BDF8` | `#FACC15` | Padrão neutro do VF Studio |
| `bernardes_ai` | `#38BDF8` | `#22D3EE` | Técnico escuro (Bernardes AI) |
| `canal_principal` | `#F59E0B` | `#EC4899` | Editorial vibrante do canal |

Listar via CLI/tool: `vf-core themes`.

## Campos do `BrandTheme`

| Campo | Default | Significado |
| --- | --- | --- |
| `name` | — | Identificador do tema |
| `description` | `""` | Texto livre |
| `accent_color` | — (`#RRGGBB`) | Cor principal (gráficos, destaques) |
| `secondary_color` | — (`#RRGGBB`) | Segunda cor de apoio (séries, fatias) |
| `bg_rgba` | `rgba(15, 23, 42, 0.90)` | Fundo translúcido dos cards |
| `border_rgba` | `rgba(148, 163, 184, 0.25)` | Borda translúcida |
| `text_color` | `#F8FAFC` | Texto principal |
| `muted_color` | `#94A3B8` | Texto secundário/kickers |
| `font_family` | `Segoe UI, Arial, sans-serif` | Fonte dos templates HTML |
| `caption_font` | `Montserrat` | Fonte preferencial das legendas |
| `caption_active_hex` | `#FACC15` (`#RRGGBB`) | Cor da palavra ativa na legenda |

## Como um tema é resolvido

`load_brand_theme(name, theme_path=None, search_from=None)` aplica
esta precedência:

1. `theme_path` explícito (arquivo JSON);
2. `<search_from>/brand_theme.json` (tema local do projeto);
3. `<raiz do repositório>/themes/<name>.json`;
4. preset built-in com esse nome.

Nome desconhecido levanta `ValueError("unknown_brand_theme")`;
JSON inválido levanta `ValueError("invalid_brand_theme: …")`.

## Perfis prontos

- `themes/bernardes_ai.json` — perfil `bernardes_ai` completo.
- `themes/canal_principal.json` — perfil `canal_principal` completo.

Copie um deles para a pasta do projeto como `brand_theme.json` para
torná-lo o tema local, ou passe o caminho direto
(`theme_path=".../meu-tema.json"`).

## Uso nas ferramentas

- **Motion**: `motion_apply`/`motion_render_graphic` aceitam
  `theme`/`theme_path`; as variáveis CSS `--vf-accent`,
  `--vf-accent-2`, `--vf-bg`, `--vf-border`, `--vf-text`,
  `--vf-muted` e `--vf-font` são injetadas nos templates. Um
  `accent_color` explícito em `params` tem prioridade sobre o tema.
- **Captions**: `captions_generate` aceita `theme`/`theme_path`;
  a cor ativa vira `hex_to_ass_color(theme.caption_active_hex)`
  (ordem BGR do ASS, ex.: `#38BDF8` → `&H00F8BD38`) e
  `theme.caption_font` lidera a lista de fontes do preset, só
  quando um tema é informado (sem tema, comportamento inalterado).

## Exemplo de tema customizado

```json
{
  "name": "meu_canal",
  "description": "Tema do meu canal",
  "accent_color": "#F59E0B",
  "secondary_color": "#EC4899",
  "caption_active_hex": "#FACC15"
}
```

Campos omitidos usam os defaults do modelo.
