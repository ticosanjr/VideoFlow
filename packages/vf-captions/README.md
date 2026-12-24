# vf-captions v1.19.0

Legendas karaoke seletivas, nativas do Kdenlive 26.08.2, para projetos
Kdenlive-first (`2b`, sem MP4 intermediário) ou vídeos avulsos (`2C`).

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_videoflow.bat`), que instala `vf-core[asr]`, `vf-cut[align]` e
`vf-captions[asr]`, valida os três e cria `TesteRapido/` com todos os MCPs.
Os bats deste pacote são wrappers de compatibilidade.

1. No Windows, execute `instalar_videoflow.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_videoflow.bat "C:\Edicao\MeuProjeto"
   ```

O instalador unificado roda `uv sync`, valida FFmpeg/ffprobe, executa os
health checks e registra todos os MCPs. O alinhamento CTC é opcional:
`uv sync --extra align`.

## CLI

```bash
vf-captions health
vf-captions presets --orientation 9:16
vf-captions suggest-smart --job-state ./work/job_state.json
vf-captions generate --output-dir ./captions \
  --job-state ./work/job_state.json \
  --mode smart --smart-hook-preset opus_punch --align-words off
vf-captions generate --output-dir ./captions \
  --job-state ./work/job_state.json --range 1.0:3.0
vf-captions render ./captions/projeto.kdenlive ./captions/preview.mp4 --mode preview
```

`generate` **não** gera MP4. `render` é sempre opt-in e usa `melt`.

## MCP (5 tools)

- `captions_health` — FFmpeg, melt, NVENC, fontes, ASR e versões.
- `captions_presets` — 18 estilos elegantes 16:9/9:16 (legados opcionais).
- `captions_suggest_smart` — momentos-chave somente leitura.
- `captions_generate` — gera `.ass`/`.srt`, manifesto e `.kdenlive`.
- `captions_render` — render opt-in via `melt`.

## Estilos

- `editorial_gold`, `opus_punch`, `cyber_neon`, `cinema_pill`,
  `mono_terminal`, `minimal_clean`, `viral_box`, `studio_serif`,
  `bold_impact`, `podcast_warm`, `crimson_alert`, `mint_glass`:
  cada um resolve automaticamente 16:9 ou 9:16.
- Presets modernos WCAG AAA (`>= 7.0:1` em texto base e destaque ativo):
  `obsidian_amber`, `royal_electric`, `emerald_dark`, `sunset_coral`,
  `ivory_editorial` (cartão claro com `BorderStyle=3`) e `lavender_night`.
- `auto`: horizontal → `editorial_gold`; vertical → `opus_punch`.
- Legados `yt_*`/`short_*` continuam aceitos por `preset` e aparecem em
  `captions_presets` com `include_legacy=True`.

## Modos

- `full`: legenda toda a fala.
- `first_30s`: cobre os primeiros 30 s (+ grace de frase).
- `smart`: ganchos dos primeiros 30 s + melhores momentos do corpo,
  respeitando `min_gap_sec` e `max_coverage_ratio`; momentos sem
  pontuação final só entram sem candidato completo por perto, e o
  retorno traz `selection_diff` (remoções `collision_v2`/`collision_v3`)
  + `reused_cut_alignments_unit="sentences"`/`reused_cut_words_count`.
  No modo auto (`smart_max_moments=0`), a meta é `target_coverage=0.16`
  (faixa 12–22%): após colisões com B-roll/Motion (V2/V3), o seletor
  repõe `free_pool` fora das `avoid_windows` relaxando o gap até 6,0 s
  para atingir cobertura >= 0,12 sem nunca invadir as janelas evitadas
  quando `allow_over_broll=False` (limitado a <= 0,22).
- `text_corrections` e `glossary` do `job_state.json` são aplicados com
  `sanitize_transcript_text` no `EditedTranscript` carregado antes dos
  chunks/ASS, tanto em vídeos longos quanto em Shorts.
- Tamanho/posição: `caption_size` (`pequena` 1.0x, `media` 1.3x,
  `grande` 1.6x, com quebra proporcional), `caption_position`
  (`bottom`, `lower_third`, `center`), `size_rotation` por momento e
  herança do `channel_profile`; padrão definitivo: vídeos longos 16:9 usam
  `media` + `bottom` e Shorts 9:16 usam `grande` + `lower_third`
  (overrides explícitos sempre vencem); `vf-captions replay <job_state>`
  recalcula a partir do `replay_spec` gravado no manifesto.
- `ranges`: apenas as faixas informadas (retrocompatível).

## Sincronia

- `tail_linger_sec`: mantém a última palavra visível sem invadir o próximo chunk.
- `min_last_word_sec`: piso de duração da última palavra.
- `timing_offset_ms`: deslocamento global com clamp em `0.0`.
- `align_words`: `off`, `auto` (silencioso sem dependências) ou `ctc`.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
