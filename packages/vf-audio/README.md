# vf-audio v1.19.0

Música e SFX free, ganho de diálogo `-16 LUFS`, ducking e compilação
Kdenlive-first (`2b`, sem MP4 intermediário) para o VF Studio.

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core`, `vf-cut`, `vf-captions`,
`vf-broll` e `vf-audio`, valida os pacotes e registra todos os MCPs.

1. No Windows, execute `instalar_vf_studio.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Edicao\MeuProjeto"
   ```

## Chaves opcionais

- `FREESOUND_API_KEY` habilita o Freesound (usa `preview-hq-mp3`).
- `COVERR_API_KEY` habilita a música do Coverr (instrumental filtrado
  por `allow_vocals=False` por padrão).
- `JAMENDO_CLIENT_ID` habilita o Jamendo para música.
- Sem chaves, a cascata usa `openverse` e `wikimedia` (keyless) e depois a
  pasta local curada (`local_audio_dir`, com licença `local_curated`).
- Nenhuma chave é gravada em `opencode.json` nem impressa em erros/logs.
- Use `providers_status()` ou `audio_health` para ver o que está disponível.

## Licenças

- Padrão (`allow_attribution=False`): só `CC0`, `PDM`, `Public Domain` e
  `local_curated`.
- Com `allow_attribution=True`: também `CC-BY`/`CC-BY-SA`, com crédito/URL no
  candidato (`attribution_required=True`) — preserve o crédito no relatório.
- Licenças `NC`/`ND` ou desconhecidas são rejeitadas nas buscas online.

## CLI

```bash
vf-audio health
vf-audio suggest-cues --job-state ./work/job_state.json --max-sfx 4
vf-audio search --query "corporate ambient" --output-dir ./audio \
  --kind music --limit 3
vf-audio search --query "whoosh" --output-dir ./audio \
  --kind sfx --local-audio-dir ./media
vf-audio search-batch --queries-file ./queries.json --output-dir ./audio \
  --local-audio-dir ./media --max-workers 4
vf-audio apply --output-dir ./audio \
  --job-state ./work/job_state.json \
  --music ./music.json --sfx ./sfx.json
vf-audio render ./audio/projeto_audio.kdenlive ./audio/preview.mp4 --mode preview
```

`apply` **não** gera MP4. `render` é sempre opt-in e usa `melt`.

## MCP (7 tools)

- `audio_health` — FFmpeg, melt, NVENC, provedores, versões e
  `capability_summary` (avisa sem chaves FREESOUND/JAMENDO/COVERR).
- `audio_suggest_cues` — cama musical + SFX básicos (`whoosh`/`click`/
  `pop`/`hit`) só em mudanças reais na tela; com manifestos visuais,
  zero cue inventado em midpoint (`basic_only` desliga o filtro).
- `audio_search` — `source_mode="vault_only"` (default) consulta
  `vf-vault query-json` (`sfx`/`music`) + `catalog-enum` via CLI JSON
  (≤20 SFX/≤10 músicas curadas, cooldown); Vault vazio falha com
  `vault_empty_no_fallback` e nunca baixa externo sem
  `allow_external_fallback=True` explícito (`vault_first`); modos legados
  `online_only`/`auto`/`approved_only` usam aprovados locais e cascata
  free/keyless/local com download validado (SFX longos ≤ 12 s são
  resgatados com trim ao pico no apply);
  `min_duration_sec=None` resolve 60 s (música) / 0 s (SFX), SFX com
  fonte > 3.5 s ou termos estranhos são rejeitados e
  `shared_cache_dir` compartilha o cache de buscas **e** de downloads
  (`<shared>/downloads/` reusado entre vídeos, sem re-baixar).
- `audio_search_batch` — busca música + categorias SFX em paralelo
  (`ThreadPoolExecutor`, `max_workers=4`) via `httpx` compartilhado e
  consolida um único `audio_catalog.json` deduplicado; Coverr 404/410
  fica indisponível na sessão e o fallback keyless (`wikimedia`/`archive`)
  cobre `kind="music"` quando as fontes com chave retornam menos que `limit`.
- Ducking `tight_adaptive` sem pumping: só volta à base após pausa
  ≥ 0,55 s e os breaths usam envelope suave (rampas de 0,35 s +
  platô de 0,40 s a `duck+4,5 dB`, longe de transições de pausa).
- `audio_apply` — ganho A1, ducking A2 (anti-pumping unificado), SFX A3,
  manifesto e `.kdenlive` (diálogo normalizado com cache em `_vf_cache/`)
  (grava `replay_spec`; `vf-audio replay` realinha os SFX);
  `MusicPlacement.asset_id` é opcional (deriva de `candidate_id`/stem).
- `audio_render` — render opt-in via `melt`.
- `audio_cleanup_unused` — remove downloads não referenciados de `audio_pool/`.

## Áudio

- Diálogo (A1): medição 2b para `-16 LUFS` com teto de true peak, sem render.
- Música (A2): loop + ducking determinístico sob intervalos de fala;
  preparada em WAV PCM 48 kHz estéreo normalizada para `-16 LUFS`.
- SFX (A3): schema `at_sec`/`max_duration_sec`/`category`/`gain_db` sutil
  (`-20` a `-14 dB`; categorias whoosh/riser/hit/click/pop/typewriter/
  shutter/sub_drop/ding/glitch/ambience com queries curtas testadas).
  Manifestos `motion`/`broll` alinham o pico do SFX pelo `peak_frame_ms`
  (`event_start + (event_peak_ms - sfx_peak_ms)/1000`, clamp 0 com
  `source_in_sec`), com microvariação determinística ±1.5 dB por
  ocorrência e `vf-vault record-use` alimentando o cooldown entre vídeos.
- `review_audio.html` lista contexto, licença e provedor de cada item.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
