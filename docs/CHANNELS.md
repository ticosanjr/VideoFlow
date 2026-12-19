# Perfis de canal (`ChannelProfile`)

Um `ChannelProfile` reúne os defaults editoriais de um canal: tema visual,
preset/modo de legendas, polimento de voz, ducking, durações de música/B-roll,
hint de posição do apresentador, pastas locais de mídia, glossário padrão e,
desde a v4, o motor/perfil de decupagem padrão.

## Uso

```python
from vf_core import load_channel_profile

profile = load_channel_profile("bernardes_ai")
# profile.theme -> "bernardes_ai"
# profile.caption_preset -> "editorial_gold"
# profile.decup_engine -> "vf_cut"
# profile.decup_profile -> "balanced"
```

```bash
uv run --project packages/vf-core vf-core profiles   # lista embutidos + JSON
```

No orquestrador:

```bash
uv run --project packages/vf-orchestrator vf-studio run video.mp4 \
  --output-dir out --channel-profile bernardes_ai
```

`--decup-engine` e `--decup-profile` explícitos no CLI vencem o perfil do
canal.

## Precedência de carregamento

`load_channel_profile(name, profile_path=None, search_from=None)`:

1. `profile_path` explícito;
2. `<search_from>/channel_profile.json` (perfil do projeto);
3. subindo diretórios a partir de `search_from`, `<raiz>/channels/<name>.json`;
4. `<raiz do repositório>/channels/<name>.json`;
5. preset embutido (`default`, `bernardes_ai`, `canal_principal`,
   `paula_simples`, `paula_full`, `dark_channel`, `tech_demo`, `news_rapido`,
   `aula_limpa`).

Nome desconhecido levanta `ValueError("unknown_channel_profile")`;
`broll_min_duration_sec > broll_max_duration_sec` levanta
`ValueError("invalid_broll_duration_bounds")`.

## Campos

| Campo | Default | Significado |
| --- | --- | --- |
| `name` / `description` | `"default"` / `""` | Identificação do perfil |
| `theme` | `"default"` | `BrandTheme` do canal |
| `caption_preset` | `"yt_bold_karaoke"` | Preset base de legendas |
| `caption_mode` | `"smart"` | `smart`, `first_seconds`, `full` ou `ranges` |
| `caption_size` | `"media"` | `pequena`, `media` ou `grande` |
| `caption_position` | `"bottom"` | `bottom`, `lower_third` ou `center` |
| `voice_polish` | `"clean"` | `off`, `clean` ou `broadcast` |
| `ducking_mode` | `"tight_adaptive"` | `standard` ou `tight_adaptive` |
| `music_min_duration_sec` | `60.0` | Duração mínima preferida da cama |
| `broll_min/max_duration_sec` | `2.5` / `5.5` | Pacing de B-roll |
| `speaker_x_hint` | `None` | Posição inicial do apresentador (Shorts) |
| `local_music_dir` / `local_sfx_dir` / `local_broll_dir` | `""` | Pastas locais curadas |
| `default_glossary` | `[]` | Glossário padrão do `vf-cut`/`vf-decup` |
| `smart_captions_per_min` / `_window_sec` | `None` / `60.0` | Densidade de legendas smart |
| `captions_allow_over_broll` | `False` | Legendas podem ficar sobre B-roll |
| `camera_fx_enabled` / `_mode` / `_styles` | `True` / `"semantic"` / `[]` | Câmera V1 do canal (`semantic`, `hybrid`, `cadence`) |
| `broll_coverage_mode` / `broll_slots_per_45s` | `"sparse"` / `2` | `off`, `sparse`, `dense` ou `full_cover` |
| `motion_graphics_enabled` | `True` | Cards/templates HTML do MoGraph |
| `music_enabled` / `sfx_enabled` | `True` | Cama musical e SFX |
| `hide_v1` | `False` | Oculta a filmagem principal (DarkChannel) |
| `decup_engine` | `"vf_cut"` | `vf_cut` ou `vf_decup` |
| `decup_profile` | `"balanced"` | `conservative`, `balanced` ou `aggressive` |

Padrão de legendas: vídeos longos `16:9` usam `caption_size="media"` e
`caption_position="bottom"`; Shorts `9:16` usam `grande` e `lower_third`
(portrait vence o perfil herdado quando não há override explícito).

## Perfis em `channels/`

| Arquivo | Tema | Destaques |
| --- | --- | --- |
| `bernardes_ai.json` | `bernardes_ai` | preset `editorial_gold`, voz `broadcast`, glossário técnico |
| `canal_principal.json` | `canal_principal` | preset `opus_punch`, voz `clean`, glossário com "Bernardes AI" |
| `paula_simples.json` | `canal_principal` | sem B-roll/música/SFX/gráficos; câmera `hybrid`; legendas contidas |
| `paula_full.json` | `canal_principal` | B-roll `dense` (3/45 s, 4–8 s), música/SFX, câmera `hybrid`, legendas sobre B-roll |
| `dark_channel.json` | `bernardes_ai` | `hide_v1=true`, B-roll `full_cover` (4–8 s), sem câmera/gráficos, legendas a cada 45 s |
| `tech_demo.json` | `bernardes_ai` | B-roll `sparse`, MoGraph ligado, câmera semântica, música/SFX |
| `news_rapido.json` | `canal_principal` | ritmo rápido (3.5 legendas/min), B-roll `sparse`, câmera `hybrid`, MoGraph ligado |
| `aula_limpa.json` | `bernardes_ai` | só voz `broadcast`, sem B-roll/música/SFX, legendas contidas |

Os JSONs em `channels/` espelham os presets embutidos de
`vf_core.profiles` (paridade verificada por teste) e podem ser copiados para
`channel_profile.json` na pasta do projeto.

## Herança via `JobState`

`channel_profile` é gravado no `JobState` e herdado pelos workers seguintes:
`vf-broll` (durações/cobertura e `local_broll_dir`), `vf-audio`
(`voice_polish`/`ducking_mode`), `vf-mograph` (tema), `vf-captions`
(preset/tema/`caption_size`/`caption_position`), `vf-shorts`
(`speaker_x_hint`) e `vf-orchestrator` (`decup_engine`/`decup_profile`).
Valores explícitos na chamada sempre vencem o perfil herdado.
