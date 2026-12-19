# Perfis de canal (`ChannelProfile`)

Um `ChannelProfile` reúne os defaults editoriais de um canal:
tema visual, preset/modo de legendas, polimento de voz, ducking,
durações mínimas de música/B-roll, hint de posição do apresentador,
pastas locais de mídia e glossário padrão.

## Uso

```python
from vf_core import load_channel_profile

profile = load_channel_profile("bernardes_ai")
# profile.theme -> "bernardes_ai"
# profile.caption_preset -> "editorial_gold"
# profile.voice_polish -> "broadcast"
```

```bash
uv run vf-core profiles   # lista os perfis embutidos
```

## Precedência de carregamento

`load_channel_profile(name, profile_path=None, search_from=None)`:

1. `profile_path` explícito;
2. `<search_from>/channel_profile.json` (perfil do projeto);
3. `<raiz>/channels/<name>.json` (desta pasta);
4. preset embutido (`default`, `bernardes_ai`, `canal_principal`,
   `paula_simples`, `paula_full`, `dark_channel`, `tech_demo`,
   `news_rapido`, `aula_limpa`).

Nome desconhecido levanta `ValueError("unknown_channel_profile")`.
`broll_min_duration_sec > broll_max_duration_sec` levanta
`ValueError("invalid_broll_duration_bounds")`.

## Campos

| Campo | Default | Significado |
| --- | --- | --- |
| `theme` | `"default"` | `BrandTheme` do canal |
| `caption_preset` | `"yt_bold_karaoke"` | preset base de legendas |
| `caption_mode` | `"smart"` | modo de legendas |
| `caption_size` | `"media"` | tamanho da legenda (`pequena`/`media`/`grande`); Shorts 9:16 usam `grande` por padrão |
| `caption_position` | `"bottom"` | posição vertical (`bottom`/`lower_third`/`center`); Shorts 9:16 usam `lower_third` por padrão |
| `voice_polish` | `"clean"` | `"off"`, `"clean"` ou `"broadcast"` |
| `ducking_mode` | `"tight_adaptive"` | `"standard"` ou `"tight_adaptive"` |
| `music_min_duration_sec` | `60.0` | duração mínima preferida da cama |
| `broll_min/max_duration_sec` | `2.5` / `5.5` | pacing do B-roll |
| `speaker_x_hint` | `None` | posição inicial do apresentador (Shorts) |
| `local_music_dir` / `local_sfx_dir` | `""` | pastas locais curadas |
| `local_broll_dir` | `""` | pasta local de B-roll aprovado do canal |
| `smart_captions_per_min` / `_window_sec` | `None` / `60.0` | densidade smart de legendas |
| `captions_allow_over_broll` | `False` | legendas podem ficar sobre o B-roll |
| `camera_fx_enabled` / `_mode` / `_styles` | `True` / `"semantic"` / `[]` | câmera V1 do canal |
| `broll_coverage_mode` / `broll_slots_per_45s` | `"sparse"` / `2` | cobertura e ritmo do B-roll |
| `motion_graphics_enabled` | `True` | cards HTML de motion |
| `music_enabled` / `sfx_enabled` | `True` | cama musical e SFX |
| `hide_v1` | `False` | oculta a filmagem principal (DarkChannel) |
| `default_glossary` | `[]` | glossário padrão do `vf-cut` |

Padrão definitivo v3.5.0: vídeos longos 16:9 usam `caption_size="media"` e
`caption_position="bottom"` (default de todos os perfis); vídeos curtos
9:16 usam `caption_size="grande"` e `caption_position="lower_third"`
(portrait vence o perfil herdado), respeitando overrides explícitos.

## Perfis prontos

- `channels/bernardes_ai.json` — tema `bernardes_ai`, preset
  `editorial_gold`, voz `broadcast`.
- `channels/canal_principal.json` — tema `canal_principal`,
  preset `opus_punch`, voz `clean`, glossário inicial.
- `channels/paula_simples.json` — voz limpa, sem música/SFX,
  câmera híbrida e legendas contidas.
- `channels/paula_full.json` — B-roll denso, câmera híbrida,
  música/SFX e legendas frequentes sobre B-roll.
- `channels/dark_channel.json` — `hide_v1`, B-roll `full_cover`,
  sem câmera/gráficos, legendas a cada 45 s.
- `channels/tech_demo.json` — gráficos técnicos e câmera semântica.
- `channels/news_rapido.json` — ritmo rápido, câmera híbrida e
  cards de identidade.
- `channels/aula_limpa.json` — só voz `broadcast`, sem música/SFX.

Os JSONs são espelhos dos presets embutidos em
`vf_core.profiles` (paridade verificada por teste) e podem ser
copiados para `channel_profile.json` na pasta do projeto.

## Herança via `JobState` (barramento)

Passe `channel_profile` uma única vez (`cut_analyze`/`cut_export`);
ele é gravado em `JobState.channel_profile` e herdado pelos MCPs
seguintes sem repetição: `vf-broll` (durações de slot e
`local_broll_dir`), `vf-audio` (`voice_polish`/`ducking_mode`),
`vf-motion` (tema), `vf-captions` (preset/tema e
`caption_size`/`caption_position` quando não informados) e
`vf-shorts` (`speaker_x_hint`). Valor
explícito na chamada sempre vence o perfil; job antigo sem o
campo mantém os defaults. Após revisão de B-roll,
`broll_apply_review(..., refresh_downstream=True)` recalcula
áudio/legendas via `vf_core.refresh_downstream_stages`
(`vf-core refresh-downstream <job_state>`), sem imports entre
pacotes irmãos.
