# Motores de decupagem: `vf-cut` vs `vf-decup`

O VideoFlow 1.0.14 traz dois motores intercambiáveis atrás do mesmo
protocolo (`vf_core.decup_protocol`). Ambos recebem `DecupRequest`, produzem
`DecupResult` e exportam para Kdenlive por padrão (`targets=["kdenlive"]`).
MP4 `preview`/`final` são opt-in via `melt`.

## Perfis de decupagem

`DecupProfile = conservative | balanced | aggressive`. O protocolo traduz o
perfil para o vocabulário de cada motor (sempre `cut_mode="hard"`):

| Perfil | `aggressiveness` no motor | Comportamento editorial |
| --- | --- | --- |
| `conservative` | `relaxed` | Preserva mais pausas/fala; cortes menos agressivos |
| `balanced` | `balanced` | Equilíbrio entre ritmo e preservação |
| `aggressive` | `tight` | Remove mais silêncios/pausas; ritmo mais denso |

O perfil pode vir do `ChannelProfile` (`decup_engine`, `decup_profile`) ou ser
sobrescrito no CLI (`--decup-engine`, `--decup-profile`).

### Matriz exata do protocolo

| `request.profile` | `aggressiveness` enviado ao motor | `cut_mode` | Uso editorial |
| --- | --- | --- | --- |
| `conservative` | `relaxed` | `hard` | Longos com preservação máxima de fala |
| `balanced` | `balanced` | `hard` | Padrão geral equilibrado |
| `aggressive` | `tight` | `hard` | Shorts/ritmo máximo com cortes secos |

O `DecupRequest.profile` é obrigatoriamente um desses três valores
(`DecupProfile`); o mesmo preset é aplicado por `vf-cut` e `vf-decup` via
`DECUP_PROFILE_PRESETS`. `glossary`, `aspect_preset`, `targets` e
`auto_approve_clean` são aplicados por ambos os CLIs sem branch específico nos
workers downstream. O protocolo rejeita vídeo inexistente antes do subprocesso
(`file_not_found`) e resultado `ok=true` com artefato obrigatório ausente ou
quebrado (`job_state_path`, `base_timeline_path`, `edited_transcript_path`,
`audio_envelope_path`, `kdenlive_path`; `aligned_words_path` quando preenchido)
com `decup_artifact_missing`.

## Protocolo unificado

Contrato em `packages/vf-core/src/vf_core/decup_protocol.py`:

```json
{
  "engine": "vf_cut",
  "video_path": "/caminho/video.mp4",
  "work_dir": "/caminho/work",
  "output_dir": "/caminho/out",
  "profile": "balanced",
  "aspect_preset": "landscape_16_9",
  "glossary": [],
  "targets": ["kdenlive"],
  "auto_approve_clean": false,
  "update_mode": "merge"
}
```

`update_mode` (`merge` padrão | `replace`) controla o reuso de um
`cut_plan.json` já existente no `work_dir` durante o `protocol-run`: com
`merge`, decisões/confirmações manuais (`drop`, `trim`,
`confirm_drop_clip_ids`, `confirm_verify_clip_ids`) são preservadas somente
quando o fingerprint do vídeo confere; fingerprint divergente ou `replace`
reconstrói o plano do zero. No `vf-decup`, o `protocol-run` usa
`update_mode="auto"` (vira `merge` quando o plano anterior pertence ao mesmo
vídeo).

Resposta (`DecupResult`, `extra="forbid"`):

```json
{
  "ok": true,
  "engine": "vf_cut",
  "status": "completed",
  "job_state_path": ".../state/video_job_state.json",
  "base_timeline_path": ".../state/video_base_timeline.json",
  "edited_transcript_path": ".../state/video_edited_transcript.json",
  "aligned_words_path": ".../work/aligned_words.json",
  "audio_envelope_path": ".../state/video_audio_envelope.json",
  "kdenlive_path": ".../video_final.kdenlive",
  "metrics": {
    "edited_duration_sec": 42.1,
    "segment_count": 8,
    "kept_word_count": 120,
    "kdenlive_valid": 1,
    "elapsed_sec": 35.2
  },
  "error_code": "",
  "blocking_reasons": [],
  "plan_path": ".../cut_plan.json",
  "verify_report_path": ".../verify_report.json",
  "review_summary": {}
}
```

`status` pode ser `completed`, `needs_review` (gates editoriais/verify
pendentes, com `job_state_path`, `blocking_reasons`, `plan_path`,
`verify_report_path` e `review_summary` acionável para revisão) ou `failed`.
No `vf-decup`, o plano distingue `ok` (limpo), `ok_with_advisories` (sem
bloqueios, mas com `review_flags`/`risky_cuts` consultivos — exporta e conclui
com `ok=true, status="completed"`) e `needs_review` (`export_blocked` ou
`blocking_reasons` não vazios). No `vf-cut`, `resolve_plan_status` promove
planos revisados limpos (`export_blocked=false`, `verify_passed=true`, zero
residuais e zero avisos destrutivos) para `ok`.

`review_summary` (quando `needs_review`) traz contagens
(`residual_repetitions_count`, `heard_repetitions_count`,
`destructive_warnings_count`, `dead_silences_count`), `blocking_reasons`
(sempre não vazio em `needs_review`/`export_blocked=True`), `top_pending_clips`
(até 5), `review_patch_path`, `review_patch_sha256`, `revision_origin`,
`applied_discard_ranges` e os caminhos `cut_plan_path`, `verify_report_path`,
`verify_script_path` e `review_checklist_path`. O `JobState` exportado registra
explicitamente `decup_engine` (`vf_cut` ou `vf_decup`).

Todo `cut_plan.json` salvo por `vf-cut` e `vf-decup` persiste os campos de gate
`verify_passed`, `export_blocked`, `blocking_reasons` e `profile_used`, com os
mesmos valores da resposta JSON do CLI (exemplos de bloqueio:
`residual_repetitions=55`, `heard_repetitions=42`, `dead_silences=2`,
`verify_not_passed`). Também persiste a trilha de revisão:
`review_patch_path` (cópia imutável em `review_patches/`),
`review_patch_sha256` (SHA-256 do patch aplicado), `revision_origin`
(`review_patch`, `auto_dead_silence_trim`, `auto_consecutive_word_trim` ou
`manual_discard_ranges`) e `applied_discard_ranges` (cada item com
`start_sample`/`end_sample`, `start_sec`/`end_sec`,
`source_start_sample`/`source_end_sample` e `reason`, cobrindo ranges manuais e
dead silences/consecutive word aplicados automaticamente). Em
`update_mode="merge"` com plano compatível, `applied_discard_ranges` do plano
anterior é carregado, fundido com os novos ranges e deduplicado por
`(start_sample, end_sample)` — nunca desaparece ao replanejar. O default de
perfil é `balanced`; em `merge` o CLI herda `profile_used`/`aggressiveness` do
plano existente quando o perfil não foi passado explicitamente, sem drift
silencioso para `tight`.

Invocação direta pelos workers:

```bash
uv run --project packages/vf-cut vf-cut protocol-run --request-json request.json
uv run --project packages/vf-decup vf-decup protocol-run --request-json request.json
```

Em Python (`vf-core`):

```python
from vf_core.decup_protocol import DecupRequest, dispatch_decup_cli

result = dispatch_decup_cli(
    DecupRequest(
        engine="vf_cut",  # ou "vf_decup"
        video_path="video.mp4",
        work_dir="work",
        output_dir="out",
        profile="balanced",
    ),
    workspace_root=workspace,
)
```

`dispatch_decup_cli` chama o worker via `vf_core.cli_bridge.run_worker_json`
com `uv run --project packages/<pacote> <binário> protocol-run`, sem shell, e
valida o JSON de resposta. O alias `run_decup_engine` aponta para o mesmo
dispatcher.

Métricas obrigatórias no `DecupResult.metrics` (mesmo contrato para os dois
motores e consumidas pelo `golden_benchmark`):

- `source_duration_sec` — duração real do vídeo fonte;
- `edited_duration_sec` — duração da timeline editada;
- `removed_sec` — diferença `max(0, source_duration_sec - edited_duration_sec)`;
- `cut_count` — quantidade de cortes/segmentos removidos;
- `speech_ratio` — proporção de fala preservada (`0..1`).

O CLI de cada motor também expõe `health` com saída validável por
`DecupHealth` (`ok`, `engine`, `version`, `protocol_version`, `details`).

Comandos de teste A/B e benchmark:

```bash
uv run --project packages/vf-cut pytest -q packages/vf-cut/tests/test_smoke.py \
  packages/vf-cut/tests/test_v45_cli_parity_health_and_gates.py
uv run --project packages/vf-decup pytest -q packages/vf-decup/tests/test_e2e_mcp_cli.py
uv run --project packages/vf-core pytest -q packages/vf-core/tests/test_decup_protocol.py \
  packages/vf-core/tests/test_golden_benchmark_and_html.py
```

## `vf-cut` — Clip-first / Silence-first

- Binários: `vf-cut`, `vf-cut-mcp`.
- Etapas CLI: `health`, `analyze`, `transcript`, `plan`, `export`,
  `protocol-run`, `reuse-or-status`, `locate-phrase`.
- Fluxo: detecção de fala/clipes, transcrição por clipes (Whisper
  `faster_whisper` ou `crisper_whisper`), alinhamento opcional (`align`),
  planejamento determinístico com gates de repetição/continuidade/retake,
  verificação cirúrgica (`verify_audio=True`) e exportação Kdenlive.
- O `build_cut_plan` lê `media.json`, `transcript.json`, `rms_10ms.npy` e
  produz `cut_plan.json` + auditoria/review; o export valida o plano e publica
  a base verificada no `_vf_cache` para reuso.
- **Loop de convergência pós-verify:** com `auto_approve_clean=True` ou
  `--auto-apply-safe-actions`/`--auto-drop-retakes`, após o `verify` inicial o
  planner aplica sugestões seguras nascidas do próprio verify (repetições
  ouvidas, ranges seguros) e re-verifica por até 3 iterações
  (`max_iterations=3`), parando quando não há ação segura nova, o verify fica
  limpo, o hash do plano repete (oscilação) ou o limite é atingido. Avisos
  destrutivos (`destructive_drop_warnings`) continuam fail-closed e nunca são
  auto-confirmados.
- **Cache compartilhado `cut_work` reutilizável pós-`NEEDS_REVIEW`:** durante
  `analyze`, o `vf-cut` grava atomicamente em `<video_cache>/cut_work` (slug do
  `video_fingerprint` + nome do vídeo) `transcript.json`, `media.json`,
  `analysis_16k.wav`, `rms_10ms.npy`, `aligned_words.json` e `asr_shared/`,
  além de `cut_cache_meta.json` com fingerprint, idioma, modelo e backend ASR.
  Um plano que termina em `needs_review` já materializa esse cache; a próxima
  execução hidrata o `work_dir` a partir dele e reporta `analysis_cache_hit`,
  `asr_cache_hit` e `decup_cache_hit` no plano/resumo sem re-rodar análise/ASR.
  Fingerprint, idioma, modelo ou backend divergentes invalidam o reuso;
  `VF_STUDIO_DISABLE_SHARED_CACHE=1` desliga leitura e gravação.
- `verify_report.json` registra cada repetição ouvida com
  `discard_range_suggestion` (`{"start_sec", "end_sec", "reason"}`), fixado nas
  bordas exatas das palavras (sondagem local de ASR quando necessário); eco
  ASR de baixa confiança/sem energia vocal duplicada é filtrado como falso
  positivo.
- **Cache por janela do `verify_audio`:** `work_dir/verify_window_cache.json`
  é gravado atomicamente e chaveado por hash dos bytes PCM da janela +
  intervalo de samples + `model_id`; após um patch manual, apenas as janelas
  alteradas são re-transcritas e as inalteradas reutilizam o resultado.
  Arquivo de cache corrompido é ignorado e regravado (nunca falha a verificação).
- **Flags de revisão/execução:** `vf-cut plan` aceita `--aggressiveness`
  (default `balanced`; alias `--profile`), `--align-scope {all_kept,risky,none}`
  (default `all_kept`) e `--review-patch '@arquivo.json'` com `--dry-run`.
- **`--review-patch` atômico e imutável:** aceita `drop_clip_ids`,
  `trim_clips`, `discard_ranges`, `confirm_drop_clip_ids`,
  `confirm_verify_clip_ids` e `confirm_keep_clip_ids` em um passo; o arquivo é
  lido via `vf_core.env.load_json_arg` (UTF-8/UTF-16 PowerShell-safe). Com
  `--dry-run` imprime o diff JSON sem modificar `cut_plan.json`; em erro de
  validação (ex.: `invalid_clip_id:9999`), restaura o `cut_plan.json` intacto e
  falha com código estruturado. Ao aplicar de fato, o patch original nunca é
  apagado/sobrescrito: uma cópia atômica é gravada em
  `<work_dir>/review_patches/review_patch_<utc>_<sha8>.applied.json`, e o
  plano/JSON registram esse caminho imutável em `review_patch_path` e o digest
  em `review_patch_sha256`. `review_patch_template.json` contém apenas ações
  ativas de clipes `kept`, no máximo 1 ação não-conflitante por `clip_id` (drop
  vence trim) e zero sugestões herdadas/conflitantes.
- `EditedTranscript.origin = "vf_cut"` e `JobState.decup_engine = "vf_cut"`.

## `vf-decup` — Word-Atomic

- Binários: `vf-decup`, `vf-decup-mcp` (alias `vf_decup`).
- Etapas CLI: `health`, `analyze`, `plan`, `apply`, `review`, `export`,
  `protocol-run`, `run`, `reuse-or-status`, etc.
- Fluxo: VAD Silero + Whisper em macro-chunks com overlap, alinhamento global
  MMS-300M (`torchaudio.pipelines.MMS_FA`, extra `[align]`) para 100% das
  palavras, `word_graph.json`, espaçamento por palavra/frase
  (`word_gap_ms`, `sentence_gap_ms`, `min_cut_silence_ms`, `edge_guard_ms`),
  gates editoriais (retakes, filler, hesitações) e verificação cirúrgica.
- Se o extra `align` não estiver instalado, `analyze` falha explicitamente com
  `aligner_unavailable` (não há fallback silencioso).
- **Status tripartido:** `ok` quando limpo; `ok_with_advisories` quando não há
  bloqueios mas existem `review_flags`/`risky_cuts` consultivos; `needs_review`
  apenas quando `export_blocked=True` ou `blocking_reasons` não está vazio.
- **`dead_silences` alinhado ao Golden, com sugestão e auto-convergência:**
  o detector usa o mesmo piso adaptativo RMS do Golden,
  `threshold_db = max(-55.0, min(-35.0, noise_floor_db + 6.0))`, e detecta
  silêncios internos/de emenda `>= 0.70 s`, incluindo em `verify_report.json`
  `edited_start_sec`, `edited_end_sec`, `duration_sec`, `segment_id`,
  `source_start_sec`, `source_end_sec`, `source_start_sample`,
  `source_end_sample` e `discard_range_suggestion:
  [source_start_sec, source_end_sec]`. Um silêncio morto que cruza segmentos
  adjacentes é mapeado para os intervalos exatos de origem, sem extrapolar
  fronteiras. Na montagem do plano, vales silenciosos internos `>= 0.75 s`
  dentro de segmentos mantidos são fatiados automaticamente (com 60 ms de
  borda) para não sobrar pausa longa invisível ao `verify`. Com
  `auto_approve_clean=True`, o loop pós-verify (até 3 iterações, parando em
  convergência/estabilização) aplica em conjunto: (a) `dead_silences` seguros
  com margem de **60 ms** das palavras ativas, duração mínima de **0.25 s**,
  RMS `<= noise_floor + 6 dB` em toda a janela e fade de **15 ms**; e (b)
  `consecutive_word` estritamente iguais e adjacentes (distância `<= 0.60 s`,
  ex.: `"no... no"`) cujo `discard_range_suggestion` cobre apenas a 1ª
  ocorrência sem remover palavra única adjacente. Só então o range entra em
  `applied_discard_ranges`; casos dúbios ficam pendentes para revisão humana
  (fail-closed) e `blocking_reasons` registra `dead_silences=<n>`/
  `heard_repetitions=<n>`.
- **Proteção de glossário e conteúdo:** tokens do glossário/hotwords do
  `analyze` (lidos de `manifest.json`/`transcript.json`/`analysis.json`) e
  palavras de conteúdo com `>= 3` caracteres cujo pico RMS esteja acima de
  `noise_floor + 4 dB` não são removidos pelo auto-drop de alucinações/retakes
  (desde que o clipe não tenha `no_speech_prob >= 0.75` nem pertençam a um
  retake comprovado). No perfil `balanced`, qualquer nó com `>= 2` palavras de
  conteúdo ou termo do glossário só é descartado quando o
  `content_overlap_ratio` com o segmento mantido adjacente é `>= 0.65`; ecos de
  hotword no grafo respeitam o glossário explícito. Clipes curtos só recebem
  `ABORTED` quando a repetição/continuação sobreposta é comprovada, evitando
  descarte silencioso de fala válida.
- **Persistência de review patch/discard ranges:** `vf-decup plan` aceita
  `--review-patch`/`--discard-ranges @arquivo.json` e grava em
  `cut_plan.json` (e na resposta JSON/`review_summary`) `review_patch_path`,
  `review_patch_sha256`, `revision_origin` e `applied_discard_ranges`,
  incluindo os ranges automáticos de `dead_silence`
  (`reason="auto_dead_silence_trim"`) e `consecutive_word`
  (`reason="consecutive_word"`, `revision_origin="auto_consecutive_word_trim"`).
  Ao aplicar um patch, o original é preservado e uma cópia atômica é gravada
  em `<work_dir>/review_patches/review_discard_<utc>_<sha8>.applied.json`,
  apontada por `review_patch_path`. Em `update_mode="merge"` o metadata de
  revisão anterior (incluindo `applied_discard_ranges` fundido/deduplicado) é
  preservado.
- **Flags/merge:** `vf-decup plan` aceita `--aggressiveness` (default
  `balanced`), `--crossfade-ms` (0..50 ms no espaçamento) e `--align-scope`
  (repassado ao alinhador, sem descarte silencioso); em `merge` com plano
  compatível, o perfil existente é preservado quando não informado. O
  `review_discard_template.json` contém apenas `discard_ranges` ativos e
  deduplicados do plano atual.
- `EditedTranscript.origin = "vf_decup"` e
  `JobState.decup_engine = "vf_decup"`.

## Comparação lado a lado

```bash
uv run --project packages/vf-orchestrator vf-studio compare-decup video.mp4 \
  --output-dir comparacao --decup-profile balanced
```

Saídas:

```text
comparacao/
  cut/                  # execução vf-cut (JobState, base, .kdenlive base)
  decup/                # execução vf-decup
  decup_comparison.json # métricas lado a lado
```

`decup_comparison.json` contém `engines` (`vf_cut`, `vf_decup`), campos
consolidados `cut`/`decup`, `comparison` (`edited_duration_sec`, `clip_count`,
`words_kept`, `elapsed_sec`, `kdenlive_valid`) e `results`. O contrato Golden
expõe `pipeline_ok`, `all_gates_passed`, `ok = pipeline_ok and all_gates_passed`,
`ok_with_golden_alert = pipeline_ok and not all_gates_passed` e
`composite_status` (`PASS`, `PASS_COM_ALERTA_GOLDEN`, `NEEDS_REVIEW` ou `FAIL`).
Os campos `effective_silence_gate_ms` e `recipe_strict_silence_ms` separam o
gate efetivo do limite estrito da receita (default `600 ms`): no
`golden_file`, o gate efetivo é o limite estrito; no `auto_baseline`, o gate
sobe para `max(strict, 850 ms)`, ignorando pausas naturais `<= 850 ms` e tokens
de retakes descartados/abortados sem esconder a contagem estrita. Em
`thresholds_used` (por motor e no HTML), `residual_silences_gt_600ms` continua
contando silêncios `> 600 ms` na referência estrita enquanto
`residual_silences_above_gate` mede o gate efetivo, acompanhados de
`silence_gate_threshold_ms`, `silence_gate_passed` e `max_residual_silence_ms`.

## Cache e escolha no orquestrador

- `--decup-engine vf_cut|vf_decup` e `--decup-profile conservative|balanced|aggressive`.
- Cache por vídeo em `engine_<engine>/profile_<profile>/cache_entry.json`;
  trocar motor ou perfil nunca reutiliza cache do outro slot.
- `batch` isola falhas por vídeo; `multi_source` aplica papéis
  (`a_roll`, `b_roll_source`, `audio_narrator`, `screen`) sobre a base
  decupada e suporta PiP do narrador em V3.
- Vários `b_roll_source` são probeados por duração real e distribuídos em
  round-robin nos slots `source="b_roll_source"`, com `source_in_sec` distintos
  dentro de `[start_sec, end_sec]` (passo determinístico com clamp seguro).
- B-rolls com `pip_narrator=True` geram automaticamente clipes V3 sincronizados
  no envelope, com `source_in_frame` mapeado pela decupagem (inclusive cortes no
  meio do B-roll) e supressão quando `hide_v1=True`.
- `--auto-approve-clean` aplica ações seguras durante o planejamento (no
  showcase é o padrão para vídeos reais; desative com
  `--no-auto-approve-clean`); `--no-cache` desabilita reuso.
- O padrão nunca gera `.mp4`; `--render-melt` é o único gatilho de render no
  orquestrador.

## Showcase dual e transparência de execução

No comparativo `vf-cut` vs `vf-decup`, o showcase tenta `vf-decup`
nativamente primeiro. Se o motor retornar `aligner_unavailable` (ambiente
`--lite` sem MMS-300M), o runner deriva o cache de análise do `vf-cut` e
reexecuta planner/export reais do `vf-decup`, marcando `execution_mode` como
`seeded_fallback_aligner_unavailable`. Em sucesso nativo, o modo é `native`.
Outros erros (ex.: `validation_error`, `media_error`) falham fechados sem seed.
O modo é gravado em `showcase_report.json`, `decup_comparison.json` e exibido
no cabeçalho de `decup_comparison.html` via `execution_notes` (com destaque de
aviso para fallback). O showcase também audita explicitamente
`pip_v3_synthesized` no `.kdenlive` final, além dos demais efeitos (Camera FX,
B-roll/Ken Burns, MoGraph alpha/cards/site 3D, áudio e legendas).

**Revisão unificada e patches imutáveis:** na primeira rodada em que há
pendências, o showcase executa `vf_cut` e `vf_decup` e coleta ambos os
`review_summary`/checklists (`pending_engines`, `review_checklists`,
`review_summaries`) antes de abortar em `decup_needs_review`, evitando uma
segunda parada para revisar o outro motor. Em `--resume-review`, cada motor é
avaliado de forma idempotente: se o `cut_plan.json`/`JobState` exportado já
está aprovado (`verify_passed=True`, `export_blocked=False`, duração compatível)
ou já contém o patch pelo SHA-256, o motor é pulado com
`revision_action="already_applied_skipped"`; se a aplicação do patch falhar,
cópia atômica de backup restaura `cut_plan.json`/`edited_transcript.json` do
`decup_work`. Patches aplicados são arquivados em
`<work_dir>/review_patches/` (`review_patch_<utc>_<sha8>.applied.json` no
`vf-cut`, `review_discard_<utc>_<sha8>.applied.json` no `vf-decup`), o arquivo
original permanece intacto e `manual_decisions.<engine>` registra
`review_patch_path` (cópia imutável existente), `review_patch_sha256`,
`origin`, contagens e `applied_discard_ranges` lidos do snapshot efetivamente
exportado.

**Alta Retenção YouTube:** o plano explícito
(`build_high_retention_showcase_plan`) usa o `EditedTranscript` para alternar
eventos visuais não-sobrepostos em cadência variável determinística
`4.0..8.0 s`: B-rolls vídeo/foto (10 movimentos Ken Burns, PiP em cantos
seguros, `>= 1` vídeo + `1` imagem por janela elegível de `45 s` fora de
`screen_recording`), `>= 8` templates MoGraph contextualizados (com
`lower_third` em `screen_zone="bottom"` e `\an8`/`caption_collisions_avoided
>= 1`) e 100% dos 15 estilos de `camera_fx` da receita em vídeos `>= 90 s`.
Com chaves `PEXELS_API_KEY`/`PIXABAY_API_KEY`/`UNSPLASH_ACCESS_KEY`/
`COVERR_API_KEY` e sem `--offline`/`--synthetic-only`, roda
`vf-broll search-batch` com queries do transcript, cache compartilhado
`~/.vf-studio/pool/broll`, `source_mode="vault_first"` e fallback externo,
registrando `broll_sources_used` (`api`/`vault`); offline/sem chave/falha de
rede cai suavemente para o Vault. As legendas usam rotação dos 5 estilos
elegantes + 3 tamanhos, `voice_polish` alinhado ao perfil (`broadcast` em
`bernardes_ai`) e o bloco `retention_pacing` aparece no topo do
`showcase_report.json` e do dashboard. `--allow-golden-alert` retorna exit code
`0` em `PASS_COM_ALERTA_GOLDEN` mantendo `ok_with_golden_alert=True`,
`all_gates_passed=False` e banner de alerta no topo dos dashboards.

## Cache compartilhado, áudio deduplicado e flags de retomada

- `VF_STUDIO_VIDEO_CACHE_DIR` define a raiz explícita do cache por vídeo
  (fingerprint SHA-256 + nome do arquivo), usada por `vf-cut`, `vf-decup` e
  pelo orquestrador. Quando não definida, o cache fica em
  `<pasta_do_video>/_vf_cache/`. Trocar motor ou perfil continua isolando o
  slot `engine_<engine>/profile_<profile>/cache_entry.json`; `--no-cache` ou
  `VF_STUDIO_DISABLE_SHARED_CACHE=1` desabilitam o reuso. No showcase, o cache
  fica ativo por padrão em `<showcase_out>/_decup_cache` (ou
  `--decup-cache-dir <dir>` / `VF_STUDIO_VIDEO_CACHE_DIR`).
- **Cache ASR compartilhado entre motores:**
  `<video_cache>/asr_shared/asr_<model>_<lang>.json` é lido/gravado pelos dois
  motores (JSON neutro com `words`/`segments` e `video_fingerprint`), chaveado
  por fingerprint SHA-256 do vídeo + `model_name` + `language` +
  `glossary_hash` (quando há glossário). Assim o segundo motor reutiliza a
  transcrição do primeiro sem carregar o Whisper de novo (tipicamente <1 s).
  Cache corrompido ou com fingerprint/glossário divergente é tratado como miss
  limpo e sobrescrito atomicamente; `VF_STUDIO_DISABLE_SHARED_CACHE=1` desliga
  leitura e gravação.
- Áudio normalizado do diálogo em cache usa deduplicação por hardlink
  (`vf_core.video_cache.link_or_copy_file`, com fallback `shutil.copy2`): o
  arquivo `dialogue_a1_norm.wav` pode apontar para o mesmo inode do cache sem
  duplicar mídia em disco.
- `--auto-approve-clean` promove decupagem limpa para `ok` sem revisão manual,
  nos dois motores e no estágio `plan` do orquestrador.
- `--cut-job-state <job_state.json>` e `--decup-job-state <job_state.json>`
  aceitam um `JobState` pré-revisado e pulam a decupagem/ASR usando o fluxo
  oficial (`source_job_state`/`resolve_or_copy_job_state`); caminho inexistente
  falha imediatamente com `file_not_found` antes de qualquer worker.
- **Retomada automática do showcase:** sem flags manuais, o showcase procura e
  retoma um `JobState` revisado válido em `<showcase_out>` ou
  `<decup_cache_dir>` (incluindo snapshots com `base_timeline.json` e
  `edited_transcript.json` irmãos no slot de cache), registrando
  `decup_origin="pre_revised"`. `--resume-review` detecta e aplica
  automaticamente `review_patch_template.json`/`review_discard_template.json`
  pendentes (ou os patches explícitos `--cut-review-patch` e
  `--decup-review-patch`) antes de rodar, pulando com
  `revision_action="already_applied_skipped"` qualquer motor cujo plano
  exportado já esteja aprovado ou cujo `review_patch_sha256` já confira com o
  patch atual; `_prepare_showcase_out` nunca apaga diretórios que contenham ou
  sejam ancestrais de `--cut-job-state`, `--decup-job-state`,
  `<decup_cache_dir>`, `decup_work` ou arquivos `job_state*.json`; o restante
  dos alvos transitórios é limpo.
- **Parada limpa em `decup_needs_review`:** o showcase aborta a fase de
  decupagem imediatamente com exit code 1, `stage_aborted="decup"`,
  `composite_status="NEEDS_REVIEW"`, `ok=false`, `review_summary` detalhado,
  `blocking_reasons`, `review_checklist_path`, `pending_engines` e
  `review_checklists`/`review_summaries` dos dois motores, sem gerar erros
  sintéticos em cascata (`shorts:vf_cut_job_missing`, `kdenlive_missing`,
  `review_artifact_missing` ou validações vazias).
- **Trilha de decisões manuais:** `showcase_report.json["manual_decisions"]`
  registra por motor `origin`, `dropped_clips_count`, `trimmed_clips_count`,
  `confirmed_drop_count`, `confirmed_verify_count`, `discard_ranges_count`,
  `review_patch_path`, `review_patch_sha256` e `applied_discard_ranges`
  (quando aplicado), lidos do snapshot/plano revisado efetivamente exportado,
  com o patch original preservado em `review_patches/`.
- `--keep-out` preserva artefatos existentes de `<showcase_out>` fora dos
  alvos da rodada atual; o cache padrão `<showcase_out>/_decup_cache` também é
  preservado entre execuções. Combinado com `--decup-cache-dir`, evita apagar
  o cache e publica os 7 `.kdenlive` + `.ass` em `<showcase_out>/kdenlive/`
  (`01`..`04` atuais + `05_short_01_full_face_9x16`,
  `06_short_02_split_screen_9x16` e
  `07_short_03_screen_speaker_split_9x16` legados).
- Em CLIs que aceitam JSON inline (`--request-json`, `--params`,
  `--payload-json`, `--text-corrections`, `--items`, etc.), `@arquivo.json`
  lê o JSON de um arquivo UTF-8 (inclusive com BOM). No PowerShell, proteja o
  `@` com aspas simples: `--request-json '@request.json'` (ou
  `--text-corrections '@correcoes.json'`).
- No Windows, os três `.bat` (`videoflow.bat`, `instalar_videoflow.bat` e
  `preparar_pasta_videoflow.bat`) definem no topo `chcp 65001 >nul`,
  `PYTHONUTF8=1` e `PYTHONIOENCODING=utf-8:replace` (CRLF preservado),
  evitando mojibake em acentos PT-BR no console. Os três aceitam `--no-pause`
  (ou `VF_NO_PAUSE=1`); o `videoflow.bat` remove a flag de qualquer posição
  antes de repassar argumentos ao Python e nunca pausa em subcomandos CLI. O
  `instalar_videoflow.bat` faz self-test integrado (`vf-studio doctor` +
  `scripts/run_tests.py smoke`, com mini-showcase opcional via
  `--with-showcase`) e propaga o exit code real. Exporte também
  `HF_HUB_DISABLE_SYMLINKS_WARNING=1` e `UV_LINK_MODE=copy` (os `.bat` já
  definem quando ausentes) para evitar avisos de symlink do cache
  Hugging Face/uv.
