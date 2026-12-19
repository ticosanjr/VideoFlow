# vf-audio v1.19.0 — Áudio free Kdenlive-first

Você opera o `vf-audio` via MCP. O padrão é **modo `2b`**: trabalhe sobre `job_state.json` + `edited_transcript.json` e **não gere MP4**.

## Pergunta única no início

Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso, se quer cama
musical e/ou SFX, pasta local curada (se houver) e se aceita crédito (`allow_attribution`) em faixas CC-BY.

## Fluxo obrigatório

1. `audio_health`: confira FFmpeg/ffprobe, `melt_ok`, NVENC e provedores.
2. `audio_suggest_cues`: 1 cama musical + SFX básicos sutis (`whoosh`,
   `click`, `pop`, `hit`) só em mudanças reais na tela (B-roll →
   `whoosh`, gráfico/card/tabela → `click`, callout/bullet/quote →
   `pop`, KPI → `hit`); com manifestos visuais, zero cue em midpoint.
3. `audio_search`: busque música/SFX free em cascata e baixe só o validado; `audio_search_batch`
   roda música + categorias SFX em paralelo (`max_workers`) com um único `audio_catalog.json`
   deduplicado e Coverr 404/410 marca `_COVERR_MUSIC_UNAVAILABLE` (pula Coverr e usa
   fallback keyless `wikimedia`/`archive` quando faltar música).
   - `FREESOUND_API_KEY`/`JAMENDO_CLIENT_ID`/`COVERR_API_KEY` são opcionais; sem chaves, usa `openverse`/`wikimedia` (keyless) e `local_audio_dir`;
   - zero síntese procedural; se nada for válido, retorne `warnings`.
   - licença: sem atribuição só `CC0`/`PDM`/`Public Domain`/`local_curated`;
     `CC-BY` exige `allow_attribution=True`; `NC`/`ND` são rejeitadas;
   - música: `allow_vocals=False` (default) rejeita faixas com voz/letra.
   - Vault-only por padrão: `source_mode="vault_only"` consulta `vf-vault query-json` (`sfx`/`music`) + `catalog-enum` via CLI JSON (≤20 SFX/≤10 músicas curadas, cooldown); Vault vazio/indisponível falha com `vault_empty_no_fallback`; `vault_first` só cai para externo com `allow_external_fallback=True`; `online_only`/legado `auto`/`approved_only` mantêm `~/.vf-studio/approved` e cascata online; `min_duration_sec=None` resolve 60 s/0 s; `shared_cache_dir` compartilha cache de buscas e downloads;
   - resultados persistem `audio_catalog.json` (`candidate_id` reutilizável no apply).
4. `audio_apply` (respeita `music_enabled`/`sfx_enabled` do perfil: `False` = só voz tratada): envie `music`/`sfx` aprovados por `local_path` ou `candidate_id`
   do catálogo (ou só `normalize_dialogue`); `MusicPlacement.asset_id` é
   opcional (deriva de `candidate_id`/stem/`music_XX`).
   - A1: ganho de diálogo para `-16 LUFS` (com teto de true peak);
     confira `true_peak_dbtp`/`effective_lufs`/`target_reached`;
     `voice_polish` (`clean`/`broadcast`) limpa a voz antes do loudnorm;
   - A2: música em loop preparada em WAV 48 kHz, normalizada e com
     ducking (`base_gain_db`/`duck_gain_db`, rampas suaves sob a fala);
     `music_tracks` alterna trilhas com crossfade e
     `ducking_mode="tight_adaptive"` faz a cama respirar nos cortes
     (sem pumping unificado (envelope ou sentenças): só sobe à base após pausa ≥ 0,90 s e nunca nos últimos 0,50 s; breaths com
     envelope suave de 1,1 s);
   - A3: SFX com schema `at_sec`/`max_duration_sec`/`category`/`gain_db`
     sutil (`-20` a `-14 dB`; aliases `start_sec`/`duration_sec` aceitos);
     `align_peak` apara o silêncio inicial e alinha o pico ao corte; com manifestos `motion`/`broll`, `peak_frame_ms` sincroniza `at_sec = event_start + (event_peak_ms - sfx_peak_ms)/1000` com clamp em `0.0` + `source_in_sec`, jitter determinístico ±1.5 dB e `vf-vault record-use`; reutilizar o mesmo arquivo ≥3× emite `audio_sfx_repeated_same_file`.
5. Confira `kdenlive_path`, `manifest_path`, `review_html_path`,
   `job_state_path`, `music_count`, `sfx_count` e `dialogue_gain_db` (`vf-audio replay <job_state>` recalcula SFX pelo `replay_spec`).
6. `audio_cleanup_unused` (opcional): remove downloads não usados do
   `audio_pool/` após o apply (exige `manifests/audio.json`).
7. Só gere MP4 se o usuário pedir: `audio_render` (`preview`/`final`).

## Regras

- **Nunca** chame `audio_render` no fluxo normal; `2b` não cria `.mp4`.
- `audio_apply` valida `100%` dos `local_path` antes de gravar e preserva
  `cut`/`captions`/`broll`/outros manifestos no `job_state.json`.
- `review_audio.html` lista contexto, licença e provedor; `approved=False`
  aparece na revisão mas não entra no `.kdenlive`.
- preserve créditos de faixas com atribuição no relatório final.
- Preserve `opencode.json` local; nunca altere o config global nem grave
  chaves de API em texto ou logs.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre paths gerados, contagens, ganho aplicado e licenças.
