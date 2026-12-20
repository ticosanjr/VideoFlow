# vf-cut v5.5.0

Motor standalone de decupagem **Clipe-Primeiro / Silêncio-Primeiro** para
vídeos falados. Detecta fala com gate dual-band, transcreve apenas os clipes,
planeja cortes determinísticos, aplica guardas editoriais, exporta o
projeto Kdenlive e, opt-in, MP4 `preview`/`final` renderizado via melt.

## Instalação em 2 passos

O fluxo oficial é o instalador unificado da raiz
(`instalar_videoflow.bat`), que instala `vf-core[asr]`, `vf-cut[align]` e
`vf-captions[asr]`, valida os três e configura `TesteRapido/` com todos os
MCPs. Os bats deste pacote são wrappers de compatibilidade.

1. **Instalar o motor (uma única vez):**
   dê duplo clique em `instalar_vf_cut.bat`.
   O script instala/valida `uv`, roda `uv sync --extra align`, verifica
   FFmpeg/ffprobe e executa `vf-cut health`. O health agora prova um forward
   real do CTC e mostra `aligner.probe.ok`/`device_used`; ele **não** pergunta
   pasta de projeto e **não** instala Qwen.

2. **Preparar cada pasta de edição:**
   execute:
   ```bat
   preparar_pasta_vf_cut.bat "C:\Edicao\Meu Video"
   ```
   Sem argumento, o script pede o caminho. Ele registra o MCP apenas em
   `<pasta>\opencode.json`, copia o `AGENTS.md` e preserva configurações
   existentes.

Requisitos: Windows 11 x64 ou Linux, Python >= 3.11, `uv`, FFmpeg/ffprobe no
PATH e internet na primeira execução. O modelo Whisper `large-v3` é baixado no
primeiro `cut_analyze`.

No Windows, o instalador encerra `vf-cut-mcp.exe`, seta `PYTHONUTF8=1` e
`PYTHONIOENCODING=utf-8` e grava essas variáveis no `opencode.json`; o
`setup_local.py` preserva outras configurações existentes.

## Arquitetura real v5.5.0

1. **Gate dual-band** (`clips.py`): RMS + fricativas `2,5–7,5 kHz`,
   snap acústico, proteção de `/s/` final, offset A/V OBS clampado em
   `[-0,5, 0,5] s` e preservação de blocos `non_speech_audio`.
2. **Auto-Glossário** (`asr.py`): com `sample_only=True`, transcreve até
   três fatias reais de ~30 s (`<= 90 s`), devolve `sample_text` e reutiliza
   WAV/RMS. No modo amostra (`sample_only=True`), não grava
   `transcript.json`; a análise completa reutiliza WAV/RMS e `raw_clips.json`.
3. **Whisper `large-v3` + alinhador CTC** (`asr.py`/`aligner.py`):
   transcrição isolada por clipe (`isolate_clips=True`, 1 chamada por clipe,
   pad de `0,25 s`), split de clipe `> 25 s` no vale RMS, resgate de clipes
   subtranscritos, alucinações isoladas (`Tchau`, `Aham`, `Ahem, ahem`,
   `Cof, cof`, `Teste`, `E aí` isolado, créditos), pontuação isolada,
   sussurros e timestamps absolutos. Nos clipes aparados, `aligner.py`
   realinha fonemas com wav2vec2 CTC: monta `Wav2Vec2Processor` com
   `Wav2Vec2FeatureExtractor` + `Wav2Vec2CTCTokenizer` (sem `AutoProcessor`,
   `pyctcdecode` ou `kenlm`), move os inputs para o device real do modelo,
   usa Viterbi vetorizado, separador `|` e acentos nativos PT-BR, cache em
   memória + `aligned_words.json`, fallback único CUDA → CPU e
   `aligner_error` explícito. Em clipes alinhados, o corte de cauda nunca
   recua antes de `lower`; a extensão pós-spike vai até `+60 ms` e para no 1º
   mínimo local.
4. **Planner modular + Gate Triplo** (`planner.py`, `planner_trims.py`,
   `planner_gates.py`, `planner_reports.py` e `planner_build.py`): retakes,
   `short_boundary_echo` com offsets `0..2`, `destructive_drop_warnings`
   fail-closed e `broken_continuity_warnings`. Inversão de take (inclusive via
   `trim_start`) é inviolável; conteúdo editorial único exige `>= 5` palavras
   para confirmação de descarte; eco de 1 palavra após `.!?` é bloqueante.
   Cobertura de descarte usa janelas locais de clipes mantidos
   (`max_adjacent=2` para clipe único e `3` para grupos); `ABORTED` longo é
   inviolável; sujeito antes de pronome anafórico, eco com `, tá?`/`, né?`,
   prefixo exato `2..4` e overlap `14/24` também bloqueiam.
5. **`trim_clips` + `excise_ranges`**: corte no início, fim, ambos ou no
   meio do clipe; validação fail-closed de `expected_start_word`/
   `expected_end_before_word`; `_tail_protected_cut` usa vale físico
   pico-a-pico entre a palavra mantida e a descartada, preserva decaimento
   RMS/HF, adiciona cushion de até `+35 ms` na cauda e `15 ms` no ataque, sem
   invadir a palavra vizinha; fade normal `5 ms` e fade forçado `6 ms` no
   `tight`; padding nunca re-invade a borda aparada. Em fala colada sem vale
   seguro, `suggested_action` inclui `force: True`; preposição suspensa
   (`no...`, `do...`) sugere `trim_end` apenas da última palavra.
6. **Silêncios longos**: gaps `>= 30 s` recebem probe visual
   `static_pause` / `active_visual_broll` fora de `dry_run`.
7. **Verificação read-only** (`verify.py`): `cut_plan(..., verify_audio=True)`
   costura o áudio editado em RAM só em fronteiras de segmento, mede
   silêncios mortos `>= 0,45 s`, roda Whisper sem cortar nada e grava
   `verify_report.json` + `verify_script.md` com problemas ouvidos, emendas e
   o roteiro contínuo para a 2ª passada da LLM. As emendas fatiam o texto em
   48 kHz, sem `[sem texto]` falso. A checagem textual de junção detecta
   ecos/retakes mesmo quando o Whisper deduplica (`junction_echo`/
   `junction_retake`). `plan_signature` detecta plano alterado depois do
   verify; pendências de repetição trazem `numbered_words`, `fuzzy_restart` e
   `discard_range_suggestion` em `source_sec`. A checagem de junção também
   cobre prefixo curto `2..4` e overlap `14/24`. Autocorreção com troca de
   palavra (`autocorrection: true`) é inviolável e não pode ser liberada por
   `confirm_verify_clip_ids`.
8. **Gate de exportação**: `cut_plan` retorna `verify_passed`; a tool pública
   `cut_export` usa `require_verify=True` e bloqueia com `verify_not_run` ou
   `verify_issues_pending` até o verify passar limpo. `confirm_verify_clip_ids`
   é separado de `confirmed_keep_clip_ids`, só deve ser usado em ênfase
   retórica idêntica e nunca em autocorreção; liste no relatório final.
   Guardas adicionais: retake curto, conteúdo único/data exclusiva,
   `excise_ranges`/`discard_ranges` e CTA editorial único.
9. **Exportação** (`nle.py` + `vf_core.melt`): `kdenlive` (default) e
   `preview`/`final` MP4 opt-in renderizando o `.kdenlive` gerado via
   melt — fail-closed `melt_missing` sem melt — com validação de
   frames/duração; exports concorrentes são serializados por lock de
   `work_dir`. Targets legados retornam `unsupported_export_target`.
10. **Autonomia**: `AGENTS.md` define um único bloco inicial com
    `tight` + `hard` + `kdenlive` (`preview`/`final` são opt-in via melt); depois disso, zero perguntas até
    o export.

### Planner modular v4.3.0

`planner.py` ficou como orquestrador (<= 650 linhas) e delega para módulos sem
import circular: `planner_trims.py` (cortes acústicos e trims),
`planner_gates.py` (gate triplo, guardas e cobertura), `planner_reports.py`
(auditoria, review script e CSV) e `planner_build.py` (quantização, grupos,
J/L-cut e montagem do `CutPlan`). Todos os símbolos continuam re-exportados
por `vf_cut.planner`.

Ajustes editoriais/acústicos da v4.3.0:

1. Vale CTC ampliado até 300 ms em pausas reais.
2. Eco discursivo de 1 conteúdo + tag não bloqueia `trim_start`.
3. `ABORTED` é removido após `trim_end` que deixa a frase limpa.
4. Split VAD colado em preposição não dispara `trailing_preposition`.
5. Match contíguo de 2 tokens só bloqueia quando está na borda real.
6. Cobertura local por clipes adjacentes + guarda para clipe único com 0% de
   cobertura.
7. `prefer_trim_tail` orienta o corte de cauda em clipes longos com `...`.

### Correções v4.4.0

1. Exports concorrentes usam lock por `work_dir`, blocos atômicos e temporários
   com UUID; o MP4 final não colide no mesmo `output_dir`.
2. `cut_plan(verify_audio=True)` faz auto-merge do plano salvo e preserva
   `discard_ranges` com `reason="range"` no `update_mode="merge"`.
3. Reinício interno fuzzy sem pontuação (`C81`) e
   `discard_range_suggestion` preservam integralmente o 2º take.
4. `verify._junction_text_repetitions` fecha os escapes `C56→C57`,
   `C88→C90` e `C98→C101`.
5. Vale alinhado aceita queda menor que 3 dB e não avança sobre RMS crescente.
6. `planner_gates` blinda `C56`, `C88`, `C90`, `C98`, `C61`, `C89`, `C34`,
   `C69`, `C10`, `C58` e `C120→C124`.

### Instaladores separados v5.5.0

O core e o cut têm instaladores e pastas independentes:

- **vf-core:** `instalar_vf_core.bat` e `preparar_pasta_vf_core.bat`
  instalam/validam o `vf-core` e criam `work/`, `output/`, `vf_core.json` e
  `VF_CORE_GUIDE.md`, sem registrar MCP e sem tocar no `opencode.json` global.
- **vf-cut:** `instalar_vf_cut.bat` e `preparar_pasta_vf_cut.bat` continuam
  responsáveis pelo motor de decupagem, MCP local e projeto de edição.

A ponte entre os dois é feita pelos arquivos `edited_transcript.json` e
`job_state.json` gerados no `cut_plan`/`cut_export`.

**Aplicando o preset v5.5.0:** rode `instalar_vf_cut.bat` e
`preparar_pasta_vf_cut.bat` uma vez; depois rode
`cut_health(work_dir, probe_aligner=True)` e confirme `aligner.probe.ok: true`.
O `opencode.json` deve conter `PYTHONUTF8=1` e `PYTHONIOENCODING=utf-8`.
Use `cut_analyze(..., force=True)` se o extra `align` tiver mudado; nas
próximas execuções o cache do ASR é reutilizado.

### Correções v5.5.0

1. `verify` ignora decimais quebrados (`"1 .1"`/`"2."` + `"2"`) em
   `consecutive_word` sem deixar de bloquear `"1 1"`/`"um um"`.
2. `_phonetic_stumble` e `_short_boundary_echo_residuals` não tratam
   `começo?` -> `Como...` como gagueira (pergunta/função interrogativa),
   preservando `tecto.` -> `Técnico, tá?`.
3. `_internal_restart_residuals` consolida reinícios encadeados na cauda em
   um único `trim_end_before_word_index`; `_annotate_destructive_trim`
   rejeita `trim_start` que causaria inversão de take e prefere cortar a
   cauda do clipe anterior.
4. Rode `auto_apply_safe_actions=True` primeiro sem listas manuais e depois
   refine com `update_mode="merge"` + `add_discard_clip_ids`/`add_trim_clips`;
   `_plan_impl` avisa `auto_apply_replaced_saved_plan` quando um `replace`
   com listas manuais sobrescreve um plano salvo.
5. O glossário pós-transcrição filtra palavras comuns PT (`Esse`, `modelo`,
   `Neve` etc.) e siglas isoladas de 1 ocorrência (`SWI`, `BENT`), mantendo
   marcas recorrentes (`DeepSWE`, `AgentTab`).

### Correções v5.4.0

1. `cut_plan(update_mode="merge", remove_discard_clip_ids=[...])` realinha automaticamente clipes restaurados (inclusive `HALLUCINATION`), refletindo em `aligned_clip_ids` e `aligned_words.json`.
2. `add_trim_clips` conflitante retorna erro estruturado com `fix_hint` (`trim_bounds_conflict`, `trim_word_mismatch`, `trim_index_out_of_range`, `overlapping_excisions`), nunca `internal_error`.
3. `cut_plan(update_mode="replace", dry_run=True)` com `trim_clips` explícito avisa `replace_dropped_previous_trims` e orienta `update_mode="merge"` + `add_trim_clips`.
4. No verify, eco de cauda em clipe anterior com `>= 5` palavras sugere `trim_end_before_word_index` em vez de `drop_clip_ids`; clipes curtos (`<= 4`) mantêm o drop.
5. O gate numérico trata `4`↔`quatro` (e demais números PT 0–20, dezenas 30–90, `cem`/`cento`, `mil`) como equivalentes; o pós-glossário filtra ruído coloquial e exige recorrência para termos comuns.
6. `cut_export(..., text_corrections={...})` corrige grafias pontuais no transcript+roteiro sem re-rodar ASR.

## Tools MCP

| Tool | Função |
| --- | --- |
| `cut_health` | FFmpeg, CUDA/NVENC, disco, Silero VAD, `code_mtime` e probe real do alinhador CTC (`aligner.probe.ok`/`device_used`). |
| `cut_analyze` | Detecta clipes e transcreve fala; aceita `sample_only`. |
| `cut_transcript` | Lista clipes com `start_sec`/`end_sec`, flags e palavras. |
| `cut_plan` | Gate Triplo, `excise_ranges`, gaps visuais, `verify_audio`, `verify_passed`, `confirm_verify_clip_ids`, `aligned_clip_ids`, `aligner_error` e `dry_run`. |
| `cut_export` | Kdenlive (default) e MP4 `preview`/`final` opt-in via melt; `require_verify=True` bloqueia gates pendentes; aceita `text_corrections` (dict `grafia -> correção`) para corrigir transcript+roteiro sem 3ª passada de ASR. |
| `cut_reuse_or_status` | Reusa a base verificada do `_vf_cache/` (clone) ou diagnostica cache miss sem rodar Whisper. |
| `cut_locate_phrase` | Localiza palavra/frase no transcript pré-corte com `clip_id`, índices de palavra e `numbered_words` exatos. |

O playbook operacional está em `AGENTS.md`.

## CLI

```bash
vf-cut health
vf-cut analyze video.mp4 ./work --language pt --model-size large-v3
vf-cut analyze video.mp4 ./work --sample-only
vf-cut analyze video.mp4 ./work --glossary "Sam Altman" --glossary "Anthropic"
vf-cut plan ./work --dry-run
vf-cut plan ./work --verify-audio
vf-cut plan ./work --discard-clip-id 3
vf-cut plan ./work --update-mode merge --add-discard-clip-id 7
vf-cut plan ./work --confirm-verify-clip-id 12
vf-cut export ./work --output-dir ./exports
```

### Benchmark

```bash
uv run python -m vf_cut.benchmark \
  --video video.mp4 \
  --golden tests/fixtures/golden.json \
  --aggressiveness balanced
```

O comando grava `benchmark_report.json` e `benchmark_report.md`.

## Instalação manual

```bash
uv sync --extra align
uv run vf-cut health
```

O alinhador CTC usa o extra `align` (PyTorch + transformers) e monta o
processor com `Wav2Vec2FeatureExtractor` + `Wav2Vec2CTCTokenizer`; não usa
`pyctcdecode` nem `kenlm`. Há fallback CPU, mas CUDA é recomendado para os
clipes aparados. O backend opcional `crisper_whisper` usa:

```bash
uv sync --extra crisper
```

## Validação

```bash
uv run ruff check src tests
uv run pytest -q
uv run vf-cut health
uv sync --dry-run --extra align --python-platform x86_64-pc-windows-msvc
```
