# vf-orchestrator — operação por agentes

Orquestrador unificado do VideoFlow Studio. Ele **não** importa pacotes irmãos:
toda chamada a worker acontece via subprocesso CLI JSON
(`vf_core.cli_bridge.run_worker_json`).

## Comandos

```bash
# Um vídeo (pipeline fixo decup -> broll -> mograph -> audio -> captions -> finalize)
vf-studio run video.mp4 --output-dir saida --channel-profile bernardes_ai

# Troca de motor/perfil de decupagem
vf-studio run video.mp4 --output-dir saida --decup-engine vf_decup --decup-profile aggressive

# Lote independente: cada vídeo em saida/<stem>/, falha não aborta os demais
vf-studio batch a.mp4 b.mp4 c.mp4 --output-dir lote

# Multi-fonte (papéis: a_roll, b_roll_source, audio_narrator, screen)
vf-studio run alvo.mp4 --mode multi_source \
  --a-roll host.mp4 --b-roll-source pool.mp4 --audio-narrator voz.wav \
  --narrator-pip --narrator-pip-corner top_right --output-dir multi

# Comparação de motores no mesmo vídeo (out/cut/ e out/decup/)
vf-studio compare-decup video.mp4 --output-dir comparacao --decup-profile balanced

# Saúde e catálogo fechado do Vault
vf-studio health
vf-studio catalog-enum --data-dir data
```

Todas as saídas são JSON estrito em `stdout`; logs vão para `stderr`.
Estágios opcionais: adicione `shorts` em `--stages` (ou `render_melt` com
`--render-melt`). O padrão é
`decup,broll,mograph,audio,captions,finalize`.

## Contratos e retomada

- `StudioRunSpec` (`models.py`): `mode` (`single`, `batch_independent`,
  `multi_source`), `decup_engine` (`vf_cut`/`vf_decup`), `decup_profile`
  (`conservative`/`balanced`/`aggressive`), `inputs`, `channel_profile`,
  `stages`, `render_melt`.
- `StudioRunReport`: `ok`, `errors[]`, estágios concluídos/pulados/falhos,
  `final_kdenlive_path`, `dashboard_path`, `youtube_upload_path`,
  `qa_sheet_path`, `validation`, `items[]` (lote).
- Retomada idempotente: cada estágio concluído é registrado em
  `JobState.completed_stages`; repetir o comando na mesma pasta pula os
  estágios já concluídos (ex.: falha em `audio` retoma direto em `audio`).
- Cache `_vf_cache/`: a chave/slot inclui `decup_engine` + `decup_profile`
  (`engine_<engine>/profile_<profile>/cache_entry.json`), evitando misturar
  cache de `vf-cut` com pedido `vf_decup`.
- `batch_independent`: item com vídeo corrompido falha isoladamente
  (`items[i].errors` detalhado), os demais completam e `ok=False` no topo.
- `multi_source`: monta `BaseTimeline` com `vf_core.multi_source`, usa
  `b_roll_source` como pool local prioritário e injeta PiP do narrador
  (V3, `qtblend`, safe area) quando `narrator_pip=True`.
- `finalize`: compila `<stem>_final.kdenlive`, valida com
  `vf_core.validator.validate_final_project`, gera `dashboard.html`,
  `YOUTUBE_UPLOAD.md`, `qa_sheet` e, só com `render_melt=True`, renderiza
  MP4 via `melt`.

## Regras

- Não importe `vf_cut`, `vf_decup`, `vf_vault`, `vf_mograph`, `vf_broll`,
  `vf_audio`, `vf_captions` ou `vf_shorts` dentro de `vf-orchestrator`.
- Preserve `Legado/` como somente leitura.
- MCP unificado: `vf-studio-mcp` expõe `studio_run`, `studio_batch`,
  `studio_compare_decup`, `studio_health`, `studio_catalog_enum` e
  `studio_capabilities`; os MCPs individuais continuam compatíveis e podem
  ser usados em paralelo pelo mesmo `JobState`.
- `--check` em `vf-studio-mcp` imprime o autocheck JSON e sai sem iniciar o
  servidor.
