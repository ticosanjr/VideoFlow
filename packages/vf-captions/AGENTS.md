# vf-captions v1.19.0 — Legendas karaoke Kdenlive-first

Você opera o `vf-captions` via MCP no padrão **modo `2b`**:
`job_state.json` + `edited_transcript.json`, **sem MP4**.

## Pergunta única no início

Confirme: pasta (`job_state.json`) ou vídeo avulso; modo (`full`, `first_30s`,
`smart` ou `ranges`); orientação 16:9/9:16; preset/`auto`; `active_word`
(padrão) ou `karaoke_fill`.

## Fluxo obrigatório

1. `captions_health`: confira FFmpeg/ffprobe, `melt_ok`, fontes e ASR.
2. `captions_presets`: 18 estilos elegantes (`editorial_gold`, `opus_punch`,
   `cyber_neon`, `cinema_pill`, `mono_terminal`, `minimal_clean`, `viral_box`,
   `studio_serif`, `bold_impact`, `podcast_warm`, `crimson_alert`, `mint_glass`,
   `obsidian_amber`, `royal_electric`, `emerald_dark`, `sunset_coral`,
   `ivory_editorial`, `lavender_night`; rotação em `DEFAULT_STYLE_ROTATION`).
   `auto` = `editorial_gold` 16:9 e `opus_punch` 9:16; legados `yt_*`/`short_*` via `include_legacy=True`.
3. `captions_suggest_smart` (somente leitura): peça momentos-chave antes de
   gerar; retorna `moments`, `suggested_ranges`, `hook_count` e cobertura.
4. `captions_generate`:
   - modo `2b`: `job_state_path`; avulso: `video_path` (+ `transcript_path`);
   - `caption_mode="full"|"first_30s"|"smart"|"ranges"` (vazio infere);
   - `smart_*` ajusta gancho/corpo (`smart_max_moments=0` auto-escala);
     `ranges` seletivos com `range_presets` por trecho;
   - `style_rotation` alterna os 18 estilos no corpo (gancho preserva o
     preset; `DEFAULT_STYLE_ROTATION` cobre todos); pop/quique via preset;
   - `theme`/`theme_path` (BrandTheme) recolorem a palavra ativa e
     priorizam a fonte do tema; `channel_profile` (`bernardes_ai`/
     `canal_principal`) preenche tema/preset quando vazios; vazio = padrão;
   - anticolisão reversa: gráficos `screen_zone="bottom"` no manifesto
     de motion sobem as legendas sobrepostas para `\an8` (`collision_shifts`);
   - zero piscar: eventos contíguos em centissegundos (bridge ≤0,40 s
     sem `\fad` nas emendas; densidade `smart_captions_per_min` do perfil);
   - `text_corrections`/`glossary` do job saneiam o `EditedTranscript` via `sanitize_transcript_text` antes dos chunks/ASS (longos e Shorts); `aligned_words.json` do `vf-cut` é reusado antes do CTC (`reused_cut_alignments`, `reuse_reason`); Shorts (`short_XX`) atualizam in-place; smart auto (`smart_max_moments=0`) mira cobertura 12–22% (alvo 0,16), preenchendo `free_pool` fora de V2/V3 com gap relaxado até 6 s sem invadir `avoid_windows`.
   - `tail_linger_sec`/`min_last_word_sec`/`timing_offset_ms` controlam sync;
   - `selection_diff` explica remoções `collision_v2`/`collision_v3` do
     `smart`; reuso CTC é em sentenças (`reused_cut_words_count` em palavras);
   - `caption_size` (`pequena`/`media`/`grande`) e `caption_position`
     (`bottom`/`lower_third`/`center`): padrão `media`+`bottom` 16:9 e
     `grande`+`lower_third` 9:16; `size_rotation`/`replay` via `replay_spec`.
   - Safe areas: `MarginV`/`MarginL`/`MarginR` do `.ass` respeitam `vf_core.safe_area_for` (`9:16` bottom 480/right 160; `16:9` bottom 54).
   - `align_words="off"|"auto"|"ctc"` (CTC exige `vf-captions[align]`);
   - `preset`, `max_words_per_line`, `max_lines` e `uppercase` opcionais.
5. Confira `kdenlive_path`, `ass_path`, `srt_path`, `caption_mode`,
   `selected_moments`, `alignment_applied`, `chunk_count` e `dialogue_count`.
6. Só gere MP4 se o usuário pedir: `captions_render` (`preview`/`final`).

## Regras

- **Nunca** chame `captions_render` no fluxo normal; `2b` não cria `.mp4`.
- `full` cobre toda a fala; `first_30s` corta após 30 s (+ grace de frase);
  `smart` prioriza ganchos dos primeiros 30 s e respeita gap/cobertura.
- Preserve `opencode.json` local; nunca altere o config global.
- `captions_generate` atualiza `job_state.json` adicionando `captions` sem
  remover `cut`/`broll`/outros manifestos.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre paths, preset, modo, ranges, chunks e diálogos.
