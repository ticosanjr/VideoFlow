## TL;DR

* **Objetivo:** Corrigir todos os bugs P0/P1 auditados no `vf_decup` (alinhamento `MMS_FA`, sobrescrita de fronteiras fonéticas, `aligned_words.json` com `clip_id=0`, batching real do Whisper, margem de overlap, falsos positivos em `graph.py`, drift acumulado no Kdenlive e normalização PT-BR), adicionar o protocolo de comunicação v2 (`decup_run`, `decup_review`, `decup_apply`) mantendo 100% das interfaces existentes (`cut_*`, CLI e artefatos `vf_core`) para integração no `vf_studio`, e publicar `vf_decup 0.5.0`.
* **Plano:** 5 fases em ordem sequencial (`Fase 1` -> `Fase 5`).
* **Critério global de pronto:** `uv run ruff check src tests`, `uv run pytest -m "not real_media"`, `uv run pytest -m real_media`, versão `0.5.0` confirmada, `repomix` atualizado e release `v0.5.0` concluída com PASS.

## Protocolo de Execução (OpenCode | DeepSeek V4.1 Flash 1017)

* Execute 1 fase por sessão limpa, respeitando estritamente a ordem numérica (`Fase 1`, `Fase 2`, ...).
* Leia SOMENTE os arquivos listados em `LER` e `EDITAR` da fase atual antes de editar.
* **Proibido:** tocar arquivos fora da lista; truncar código (`...`, `TODO`, `pass`, placeholders); silenciar exceções; desativar, pular ou enfraquecer testes/linters; adicionar dependências não listadas; criar abstrações fora do especificado.
* **Qualidade obrigatória no escopo tocado:** funções curtas e coesas, *early returns*, DRY, tipagem estrita, remoção de código morto e imports não usados.
* **Circuit Breaker:** Execute a validação exata ao final da fase. Em falha, faça no máximo 2 tentativas de correção focada. Persistindo o erro, PARE imediatamente e retorne: arquivo, linha, causa provável e output bruto do erro.

## Fase 1: Correções P0 de Acústica, Alinhador `MMS_FA` e Normalização Fonética PT-BR/EN/IT [P0]

### TL;DR

Corrige a corrupção do blank token `'-'` vs `'*'` no `MMS_FA`, ativa `torchaudio.functional.forced_align` acelerado em C++/CUDA, impede `expand_word_acoustic_bounds` de sobrescrever `phonetic_*`, exporta `write_compat_aligned_words` para gravação pós-grafo e corrige decimais/milhares PT-BR e siglas por idioma em `phonetics.py`. Validação via `uv run pytest tests/test_media_acoustic.py tests/test_asr_aligner.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/vf_decup/acoustic.py`, `src/vf_decup/aligner.py`, `src/vf_decup/phonetics.py`, `tests/test_media_acoustic.py`, `tests/test_asr_aligner.py` | Inspecionar implementações e testes existentes antes de editar |
| EDITAR | `src/vf_decup/acoustic.py` | Atualizar apenas `acoustic_start_sample`/`acoustic_end_sample` em `expand_word_acoustic_bounds` (preservando `phonetic_*`) e remover código morto `snap_clip_boundaries` |
| EDITAR | `src/vf_decup/aligner.py` | Corrigir blank token `"-"` (jamais `"*"`), usar `torchaudio.functional.forced_align` quando disponível, parar de chamar `model.to()` por janela e expor `write_compat_aligned_words` |
| EDITAR | `src/vf_decup/phonetics.py` | Suportar separador de milhar PT-BR (`1.500`), decimais com vírgula (`4,5`, `R$ 500,50`, `80,5%`) e `%`/moedas/siglas sensíveis ao parâmetro `language` |
| EDITAR | `tests/test_media_acoustic.py`, `tests/test_asr_aligner.py` | Cobrir preservação de `phonetic_*` vs `acoustic_*`, blank `"-"` vs `"*"`, `forced_align`, `write_compat_aligned_words` e novos casos de `phonetics.py` |
| NÃO TOCAR | `vendor/vf-core/`, `src/vf_decup/mcp_server.py`, `src/vf_decup/planner.py` | Escopo de fases posteriores |

**Contratos e Invariantes:**

* `acoustic.py`:
* `expand_word_acoustic_bounds(...) -> list[WordNode]`: lê `word.phonetic_start_sample`/`word.phonetic_end_sample` como âncoras imutáveis e escreve o resultado expandido EXCLUSIVAMENTE em `acoustic_start_sample` e `acoustic_end_sample` (`phonetic_*` permanece intacto).
* Remover `snap_clip_boundaries` após confirmar zero referências em `src/` e `tests/`.


* `aligner.py`:
* `_resolve_tokenizer`: ordem estrita de detecção de `blank_hint` = `("-", "<blank>", "<pad>", "_")`. PROIBIDO incluir `"*"` como candidato a blank (em `torchaudio.pipelines.MMS_FA`, `"-"` é blank no índice `0` e `"*"` é wildcard no índice `28`).
* `_forced_align_tokens(log_probs, token_ids, blank_id)`: usar `torchaudio.functional.forced_align` (passando tensores `log_probs` float32 `(1, T, V)` e `targets` int32 `(1, L)` com `blank=blank_id`) quando `torchaudio.functional.forced_align` estiver disponível; cair no Viterbi NumPy apenas se `torchaudio` não estiver instalado ou levantar `TypeError`/`RuntimeError` em mocks.
* `_forward_emissions`: NÃO chamar `model.to(target)` em toda janela; mover o modelo apenas no carregamento em `_load_bundle` e no fallback de OOM CUDA -> CPU (onde move explicitamente `bundle.model = bundle.model.to("cpu")` uma única vez).
* `write_compat_aligned_words(path: Path, words: Sequence[WordNode]) -> Path`: função pública que grava `aligned_words.json` atomicamente com `{"version": ALIGNER_CACHE_VERSION, "entries": {str(clip_id): [{"index": int(word.word_id), "text": word.text, "start_sample": int(word.acoustic_start_sample), "end_sample": int(word.acoustic_end_sample)}]}}`.


* `phonetics.py`:
* `normalize_word_for_mms(text, language="pt")`:
* Separador de milhar PT/IT (`\b\d{1,3}(?:\.\d{3})+\b`, ex.: `1.500` -> `1500` -> `"mil e quinhentos"`) processado ANTES de decimais com ponto.
* Decimais com vírgula (`(\d+),(\d+)`, ex.: `4,5` -> `"quatro virgula cinco"` em `pt`, `"quattro virgula cinque"` em `it`, `"four point five"` em `en`).
* `%` por idioma: `pt -> "por cento"`, `en -> "percent"`, `it -> "per cento"`.
* Moedas por idioma (`R$`, `€`, `$`): `pt -> reais/euros/dolares`, `en -> reais/euros/dollars`, `it -> reais/euro/dollari`.
* Siglas soletradas PT-BR (`_ACRONYMS` / `_LETTER_NAMES_PT`) aplicadas quando `language == "pt"`; para `"en"`/`"it"`, manter dígitos expandidos e letras ASCII sem forçar pronúncia PT-BR (`"eme ce pe"`).





**Passos (ordem estrita):**

1. Ler `src/vf_decup/acoustic.py`, `src/vf_decup/aligner.py`, `src/vf_decup/phonetics.py`, `tests/test_media_acoustic.py` e `tests/test_asr_aligner.py`.
2. Corrigir `expand_word_acoustic_bounds` em `src/vf_decup/acoustic.py` para atualizar somente `acoustic_start_sample`/`acoustic_end_sample` e remover `snap_clip_boundaries` (se sem callers).
3. Corrigir `src/vf_decup/aligner.py`: remover `"*"` da lista de blanks, priorizar `"-"`, integrar `torchaudio.functional.forced_align` com fallback seguro para NumPy, evitar `.to()` repetido por janela (movendo o modelo na troca CUDA -> CPU) e expor `write_compat_aligned_words`.
4. Atualizar `src/vf_decup/phonetics.py` com suporte a milhares `1.500`, decimais com vírgula `4,5` / `R$ 500,50` / `80,5%` e regras por idioma (`pt`/`en`/`it`).
5. Atualizar `tests/test_media_acoustic.py` e `tests/test_asr_aligner.py` cobrindo todas as correções e edge cases abaixo.

**Edge Cases e Erros Previstos:**

* Vocabulário `MMS_FA` contendo `"-": 0` e `"*": 28` -> `_choose_blank_id` retorna `0` (nunca `28`).
* `expand_word_acoustic_bounds` com borda esquerda/direita expandida -> `word.phonetic_start_sample` e `word.phonetic_end_sample` permanecem iguais aos originais enquanto `acoustic_*` muda.
* `"R$ 1.500,50"` em `pt` -> `"mil e quinhentos virgula cinco zero reais"` (nunca `"um ponto cinco zero zero"`).
* `"80%"` em `en` -> `"eighty percent"`; `"API"` em `en` -> `"api"` (sem `"a pe i"`).

**Validação (PASS/FAIL):**

* **Comando:** `uv run ruff check src/vf_decup/acoustic.py src/vf_decup/aligner.py src/vf_decup/phonetics.py tests/test_media_acoustic.py tests/test_asr_aligner.py && uv run pytest tests/test_media_acoustic.py tests/test_asr_aligner.py -q`
* **PASS:** exit code `0`, zero erros de lint e 100% dos testes passando.

---

## Fase 2: Correções P0 de ASR Batched Real, Overlap Margin, Mídia Limpa e Camada 1 (`graph.py`) [P0]

### TL;DR

Corrige o batching real do Whisper (`BatchedInferencePipeline` sobre o áudio inteiro com `clip_timestamps` e `vad_filter=False`), corrige a fórmula de margem em `deduplicate_overlap_words`, propaga parâmetros de VAD/não-fala, elimina falsos positivos de alucinação (`"teste"`/`"obrigado"` no meio de frases) e enumeração em `graph.py`, e remove I/O redundante/código morto em `media.py`. Validação via `uv run pytest tests/test_media_acoustic.py tests/test_asr_aligner.py tests/test_graph_planner.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/vf_decup/asr.py`, `src/vf_decup/graph.py`, `src/vf_decup/media.py`, `tests/test_graph_planner.py` | Conferir chamadas atuais e cobertura de testes |
| EDITAR | `src/vf_decup/asr.py` | Ativar batching real via `clip_timestamps` + `vad_filter=False`, corrigir `deduplicate_overlap_words` (distância da borda do chunk), usar `get_cached_model` e aceitar `vad_threshold`/`non_speech_min_sec`/`non_speech_min_db` |
| EDITAR | `src/vf_decup/graph.py` | Preservar `phonetic_*` separado de `acoustic_*`; corrigir clichês apenas em clipes isolados curtos; corrigir `_is_enumeration_pair` (slice com contexto); restringir `INTERNAL_RESTART` ao mesmo clipe e exigir conteúdo em prefixo de 3 tokens |
| EDITAR | `src/vf_decup/media.py` | Calcular `compute_rms_and_hf_10ms` direto em memória sem reler `analysis_16k.wav`, fallback de env `VF_CUT_FFMPEG_TIMEOUT` e remover funções mortas de loudness multi-pass não referenciadas |
| EDITAR | `tests/test_asr_aligner.py`, `tests/test_graph_planner.py`, `tests/test_media_acoustic.py` | Adicionar testes de regressão para cada bug corrigido |
| NÃO TOCAR | `vendor/vf-core/`, `src/vf_decup/mcp_server.py`, `src/vf_decup/cli.py` | Integrados na Fase 4 |

**Contratos e Invariantes:**

* `asr.py`:
* `build_macro_chunks(audio_16k, vad_probs_10ms, rms_db_10ms, *, noise_floor_db, vad_threshold=VAD_THRESHOLD, non_speech_min_sec=NON_SPEECH_MIN_DURATION_SEC, non_speech_min_db=NON_SPEECH_MIN_PEAK_DB)`: respeita os limiares parametrizados.
* `transcribe_audio_batched(..., vad_threshold=VAD_THRESHOLD, non_speech_min_sec=NON_SPEECH_MIN_DURATION_SEC, non_speech_min_db=NON_SPEECH_MIN_PEAK_DB)`:
* Quando `use_pipeline` for `True` e `clip_timestamps` constar em `inspect.signature(transcriber.transcribe).parameters` e todos os chunks forem não-sobrepostos (ou agrupados em 1 chamada batched passando `clip_timestamps=[{"start": c.start_sample_16k / 16000.0, "end": c.end_sample_16k / 16000.0}, ...]`), executa **1 única chamada batched** em `BatchedInferencePipeline.transcribe(audio_16k, batch_size=..., clip_timestamps=..., vad_filter=False, ...)` para aproveitar paralelismo real na GPU; caso contrário (chunks com overlap ou mock), itera por chunk passando `vad_filter=False` quando suportado.
* Carrega modelo real via `get_cached_model` (garantindo que `unload_asr_models()` libera efetivamente a cache).


* `deduplicate_overlap_words`: calcula a distância até a borda mais próxima do próprio chunk:
* `left_margin = min(left_mid - left_start_48k, left_end_48k - left_mid)`
* `right_margin = min(right_mid - right_start_48k, right_end_48k - right_mid)`
* Mantém a ocorrência com maior margem (mais longe da borda do corte).




* `graph.py`:
* Em `build_word_graph`: preserva `word.phonetic_start_sample`/`word.phonetic_end_sample` intactos e usa `word.acoustic_start_sample`/`word.acoustic_end_sample` já expandidos por `expand_word_acoustic_bounds`.
* `_mark_hallucinations`: `CLICHE_TOKENS` só marcam `HALLUCINATION` quando o clipe inteiro possui `<= 2` palavras E (`isolated` em ambos os lados `>= 0.5 s` OU único clipe nas pontas do vídeo OU `asr_prob < 0.5`). Uma palavra como `"teste"` ou `"obrigado"` dentro de uma frase de `>= 3` palavras NUNCA recebe flag `HALLUCINATION`.
* `_mark_retakes`:
* Exige ao menos `1` token de conteúdo (não pertencente a `STOPWORDS`) em `exact_prefix >= 3`.
* Passa janelas com contexto pós-prefixo para `_is_enumeration_pair`: `left_ext = tokens[left_start : min(right_start, left_start + prefix_span + 4)]` e `right_ext = tokens[right_start : min(len(words), right_start + prefix_span + 4)]`.
* Marca `INTERNAL_RESTART` SOMENTE quando todas as palavras envolvidas pertencem ao **mesmo** `clip_id`; retomadas entre clipes distintos recebem apenas `RETAKE_CANDIDATE` (e `retake_group`).




* `media.py`:
* `ensure_analysis_assets`: quantiza `pcm = np.clip(np.round(normalized * 32767.0), -32768.0, 32767.0)` em memória, grava `analysis_16k.wav` e calcula `compute_rms_and_hf_10ms((pcm / 32768.0).astype(np.float64))` sem reler o WAV do disco.
* `_ffmpeg_timeout`: lê `VF_DECUP_FFMPEG_TIMEOUT` com fallback para `VF_CUT_FFMPEG_TIMEOUT`.
* Remover `normalize_analysis_wav_linear`, `normalize_loudness_single_pass`, `normalize_loudness_2pass`, `compute_rms_db_10ms` e `find_rms_valley_between` apenas após verificar zero callers em `src/` e `tests/`.



**Passos (ordem estrita):**

1. Ler `src/vf_decup/asr.py`, `src/vf_decup/graph.py`, `src/vf_decup/media.py` e `tests/test_graph_planner.py`.
2. Atualizar `src/vf_decup/asr.py` com batching real via `clip_timestamps` + `vad_filter=False`, `get_cached_model`, propagação dos limiares de VAD/não-fala e correção de `left_margin`/`right_margin` em `deduplicate_overlap_words`.
3. Atualizar `src/vf_decup/graph.py` corrigindo `phonetic_*` vs `acoustic_*`, regra de clichês isolados, `_is_enumeration_pair` com contexto pós-prefixo, requisito de palavra de conteúdo no prefixo de 3 tokens e `INTERNAL_RESTART` restrito ao mesmo clipe.
4. Atualizar `src/vf_decup/media.py` eliminando leitura redundante do WAV, adicionando fallback `VF_CUT_FFMPEG_TIMEOUT` e removendo funções mortas sem callers.
5. Atualizar `tests/test_asr_aligner.py`, `tests/test_graph_planner.py` e `tests/test_media_acoustic.py` testando explicitamente cada bug corrigido.

**Edge Cases e Erros Previstos:**

* Palavra `"teste"` ou `"obrigado"` em frase normal de 6 palavras -> zero flag `HALLUCINATION`.
* Clipe isolado de 1 palavra `"teste"` cercado de `1.0 s` de silêncio -> recebe `HALLUCINATION`.
* Enumeração `"não tem MP4, não tem arquivo de áudio"` no mesmo ou em clipes vizinhos -> `_is_enumeration_pair` retorna `True` e NÃO marca `RETAKE_CANDIDATE` nem `INTERNAL_RESTART`.
* Retomada entre clipe 1 e clipe 2 -> marca `RETAKE_CANDIDATE` + `retake_group`, SEM `INTERNAL_RESTART`.
* Palavra na zona de overlap a `0.10 s` da borda direita do chunk 0 e `0.40 s` da borda esquerda do chunk 1 -> `deduplicate_overlap_words` mantém a cópia do chunk 1 (maior margem).

**Validação (PASS/FAIL):**

* **Comando:** `uv run ruff check src/vf_decup/asr.py src/vf_decup/graph.py src/vf_decup/media.py tests/test_asr_aligner.py tests/test_graph_planner.py tests/test_media_acoustic.py && uv run pytest tests/test_media_acoustic.py tests/test_asr_aligner.py tests/test_graph_planner.py -q`
* **PASS:** exit code `0`, zero erros de lint e 100% dos testes passando.

---

## Fase 3: Auditoria e Correção de `planner.py`, `reports.py`, `verify.py` e Drift Zero no `nle.py` [P0]

### TL;DR

Audita integralmente o restante de `planner.py`, `reports.py` e `verify.py`; corrige o drift acumulado de frames em `nle.py` usando timeline cumulativa; separa auto-drops de descartes manuais em `update_mode="merge"`; garante precisão do espaçamento `word_gap_ms`/`sentence_gap_ms` e compatibilidade de `PLAN_VERSION = "0.5"` (aceitando `"6.0"`). Validação via `uv run pytest tests/test_models.py tests/test_graph_planner.py tests/test_verify_nle.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/vf_decup/planner.py` (completo), `src/vf_decup/reports.py`, `src/vf_decup/verify.py`, `src/vf_decup/nle.py`, `tests/test_verify_nle.py` | Auditar código completo (incluindo parte não visível no repomix truncado) antes de editar |
| EDITAR | `src/vf_decup/models.py` | Definir `PLAN_VERSION = "0.5"` e aceitar `self.version in {"0.5", "6.0"}` em `CutPlan._check_plan` para retrocompatibilidade de `work_dir`s existentes |
| EDITAR | `src/vf_decup/nle.py` | Eliminar drift cumulativo em `_kdenlive_audio_clips` derivando `timeline_in` e `timeline_out` diretamente dos samples cumulativos (`audio_timeline_in_sample`/`audio_timeline_out_sample`) |
| EDITAR | `src/vf_decup/planner.py` | Corrigir `merge` para não contaminar `manual_drop_ids` com auto-hallucinations; auditar e garantir exatidão de `word_gap_ms`/`sentence_gap_ms` em `_build_spans` sem inflação dupla; propagar qualquer erro auditado no tail do arquivo |
| EDITAR | `src/vf_decup/reports.py`, `src/vf_decup/verify.py` | Corrigir eventuais bugs encontrados na auditoria (ex.: liberação de VRAM garantida, timestamps editados exatos, integridade `vf_core`, sem arquivos temporários órfãos) |
| EDITAR | `tests/test_models.py`, `tests/test_graph_planner.py`, `tests/test_verify_nle.py` | Adicionar testes de drift zero com 300+ segmentos em 29.97 fps, `merge` com auto-hallucination, precisão de `word_gap_ms`/`sentence_gap_ms` e `PLAN_VERSION` |
| NÃO TOCAR | `vendor/vf-core/`, `src/vf_decup/mcp_server.py`, `src/vf_decup/cli.py` | Escopo da Fase 4 |

**Contratos e Invariantes:**

* `models.py`:
* `PLAN_VERSION = "0.5"`, `SUPPORTED_PLAN_VERSIONS = frozenset({"0.5", "6.0"})`.
* `CutPlan._check_plan`: valida `self.version in SUPPORTED_PLAN_VERSIONS`.


* `nle.py`:
* Em `_kdenlive_audio_clips(plan)`:
* `timeline_in = _samples_to_frames(segment.audio_timeline_in_sample, plan)`
* `timeline_out = _samples_to_frames(segment.audio_timeline_out_sample, plan)`
* Para o primeiro segmento `timeline_in = max(0, timeline_in)`; para os seguintes `timeline_in = previous_end` (garantindo continuidade exata) e `duration = max(1, timeline_out - timeline_in)` (corrigindo erro de arredondamento a cada segmento para que `sum(durations) == _samples_to_frames(plan.total_timeline_samples, plan)` com erro máximo de `±0` frames cumulativos mesmo após 500 cortes em `30000/1001` fps).
* `source_in = _samples_to_frames(segment.audio_source_in_sample, plan)`.




* `planner.py`:
* Em `_build_spans`: quando `should_break` for `True`, o gap deixado entre `previous_unit.acoustic_end_sample` e `current_unit.acoustic_start_sample` após o corte deve convergir para `target_gap = sentence_gap_ms` (se `previous_unit.is_sentence_end` ou `is_non_speech`) ou `word_gap_ms` (dividido simetricamente entre o fim do span esquerdo e o início do span direito, respeitando `edge_guard_ms` e sem invadir unidades descartadas). Proibido somar `2 * edge_guard_ms` além de `target_gap` quando `target_gap >= 2 * edge_guard_ms`.
* Em `update_mode == "merge"`: excluir clipes marcados exclusivamente como `HALLUCINATION` (quando `auto_drop_hallucinations=True`) de `manual_drop_ids` ao avaliar `destructive_drop_warnings`, evitando falso bloqueio de exportação após `merge`.
* Inspecionar o restante de `planner.py`, `reports.py` e `verify.py` linha a linha: corrigir qualquer inconsistência de assinatura, validação ou leak de recurso encontrada.

**Passos (ordem estrita):**

1. Ler integralmente `src/vf_decup/planner.py`, `src/vf_decup/reports.py`, `src/vf_decup/verify.py`, `src/vf_decup/nle.py` e `tests/test_verify_nle.py`.
2. Atualizar `PLAN_VERSION = "0.5"` e `SUPPORTED_PLAN_VERSIONS` em `src/vf_decup/models.py`.
3. Corrigir `_kdenlive_audio_clips` em `src/vf_decup/nle.py` para zerar drift cumulativo em taxas fracionárias (`30000/1001` fps).
4. Corrigir `src/vf_decup/planner.py` (separação de auto-hallucinations em `merge`, precisão do cálculo de `target_gap` em `_build_spans` e quaisquer falhas reais encontradas na leitura do passo 1).
5. Corrigir quaisquer falhas reais encontradas na leitura de `src/vf_decup/reports.py` e `src/vf_decup/verify.py` (sem refatorações especulativas).
6. Atualizar `tests/test_models.py`, `tests/test_graph_planner.py` e `tests/test_verify_nle.py` cobrindo drift zero em 300 segmentos 29.97 fps, `word_gap_ms` exato sem inflação dupla, `merge` com alucinações e compatibilidade `"0.5"`/`"6.0"`.

**Edge Cases e Erros Previstos:**

* 300 segmentos consecutivos em `30000/1001` fps (29.97 fps) -> duração total da faixa `A1` igual à duração total da faixa `V1` (`abs(total_a1_frames - total_v1_frames) == 0`).
* `word_gap_ms=40` com `edge_guard_ms=15` e silêncio original de `1000 ms` -> gap final no plano entre `30 ms` e `50 ms` (nunca `70+ ms`).
* `CutPlan` salvo com `version="6.0"` carregado em `update_mode="merge"` -> aceito sem erro e regravado como `version="0.5"`.
* `verify_audio=True` falhando no meio da transcrição -> `unload_asr_models()` executado em `finally`.

**Validação (PASS/FAIL):**

* **Comando:** `uv run ruff check src/vf_decup/models.py src/vf_decup/nle.py src/vf_decup/planner.py src/vf_decup/reports.py src/vf_decup/verify.py tests/test_models.py tests/test_graph_planner.py tests/test_verify_nle.py && uv run pytest tests/test_models.py tests/test_graph_planner.py tests/test_verify_nle.py -q`
* **PASS:** exit code `0`, zero erros de lint e 100% dos testes passando.

---

## Fase 4: Protocolo de Comunicação v2 (`decup_*`) + Compatibilidade Total (`cut_*`, CLI, `vf_core`) [P1]

### TL;DR

Corrige os bugs de integração em `mcp_server.py` (gravação de `aligned_words.json` pós-grafo com `clip_id` real, propagação de parâmetros de VAD/não-fala, remoção da guarda quebrada de `audio_envelope`, `word_id`s no modo `compact=True`) e adiciona o protocolo de comunicação v2 (`decup_run`, `decup_review`, `decup_apply` no MCP e `run`/`review`/`apply` na CLI) preservando 100% das 7 tools `cut_*` e contratos de saída `vf_core`/Kdenlive. Validação via `uv run pytest tests/test_e2e_mcp_cli.py`.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `src/vf_decup/mcp_server.py`, `src/vf_decup/cli.py`, `tests/test_e2e_mcp_cli.py` | Conferir assinaturas existentes, bridge `vf_core` e cobertura E2E |
| EDITAR | `src/vf_decup/mcp_server.py` | Corrigir bugs de `_analyze_impl`/`_bridge_bus_artifacts`/`_compact_transcript_clip`; adicionar `protocol_version="2.0"` e `spacing_applied`; expor novas tools MCP `decup_run`, `decup_review`, `decup_apply` mantendo intactas todas as 7 `cut_*` |
| EDITAR | `src/vf_decup/cli.py` | Adicionar subcomandos `run`, `review`, `apply` mantendo intactos todos os 7 subcomandos existentes |
| EDITAR | `tests/test_e2e_mcp_cli.py` | Cobrir protocolo legado (`cut_*` + CLI antiga) e protocolo v2 (`decup_run`/`decup_review`/`decup_apply` + CLI nova), `aligned_words.json` com `clip_id` real e todos os validadores `vf_core` |
| NÃO TOCAR | `vendor/vf-core/` | Biblioteca compartilhada fora do escopo |

**Contratos e Invariantes:**

* **Retrocompatibilidade inviolável (Protocolo v1 para `vf_studio` e agentes existentes):**
* Manter exatamente as 7 tools MCP: `cut_analyze`, `cut_transcript`, `cut_plan`, `cut_export`, `cut_locate_phrase`, `cut_reuse_or_status`, `cut_health`.
* Manter exatamente os 7 subcomandos CLI: `analyze`, `transcript`, `plan`, `export`, `locate-phrase`, `reuse-or-status`, `health`.
* Manter 100% dos artefatos de saída `vf_core` em `cut_export` e `decup_run`: `canonical_final_kdenlive_path`, `_intermediarios/stages/{stem}_cut.kdenlive`, `_dados/state/{stem}_job_state.json` (`layout_version=2`, `completed_stages=["cut"]`), `{stem}_base_timeline.json`, `{stem}_edited_transcript.json`, `{stem}_source_transcript.json`, `{stem}_audio_envelope.json`, `_relatorios/{stem}_edited_script.txt`, `aligned_words.json` e `_publish_shared_base`.


* **Correções em `mcp_server.py`:**
1. Em `_analyze_impl`: propagar `vad_threshold`, `non_speech_min_sec`, `non_speech_min_db` para `transcribe_audio_batched`; validar `asr_backend` (falhar explicitamente com `error_code="validation_error"` se `asr_backend != "faster_whisper"` em vez de ignorar silenciosamente); após `build_word_graph(...)`, chamar `aligner.write_compat_aligned_words(work / "aligned_words.json", graph.words)` para que `entries` tenha os `clip_id` reais e timestamps ajustados por `av_start_offset_sec` + expansão acústica.
2. Em `_bridge_bus_artifacts`: remover `and graph is not None` da condição de escrita do `audio_envelope` (precisa apenas de `rms is not None and len(rms) > 0`).
3. Em `_compact_transcript_clip`: receber `word_id_lookup` e incluir `"w0"` (primeiro `word_id` global do clipe), `"w1"` (último `word_id` global) e, em clipes com flags, `"word_ids_text"` no formato `"42:palavra 43:outra"` (além de manter `"numbered_words"` legado).
4. Em `_plan_impl_core`: incluir `"protocol_version": "2.0"` e `"spacing_applied": plan.spacing.model_dump(mode="json")` no payload de retorno; atualizar `fix_hint` de `incomplete_transcript_read` para sugerir `cut_transcript(compact=True)` ou `decup_review(work_dir)`.


* **Novas interfaces do Protocolo v2 (aditivas, sem quebrar v1):**
* `decup_review(work_dir: str, include_clean_words: bool = False) -> dict[str, object]` (CLI: `vf_decup review <work_dir> [--include-clean-words]`):
* Lê `word_graph.json` e `transcript.json`, marca `read_state.json` como 100% lido e retorna em 1 única chamada: `{ok, protocol_version: "2.0", work_dir, total_clips, total_words, duration_sec, clips: [{id, kind, t0, t1, w0, w1, text, flags, rg, words?}], editorial_candidates: [{kind, clip_ids, word_ids, snippet, suggested_action}], editorial_counts, read_progress}`.


* `decup_apply(work_dir: str, *, aggressiveness="tight", word_gap_ms=None, sentence_gap_ms=None, min_cut_silence_ms=None, edge_guard_ms=None, crossfade_ms=None, cut_mode="hard", cut_offset_ms=120, drop_word_ids=None, keep_word_ids=None, drop_clip_ids=None, keep_clip_ids=None, confirm_drop_clip_ids=None, confirm_verify_clip_ids=None, trim_clips=None, discard_ranges=None, mode: Literal["merge", "replace"] = "merge", auto_clean: bool = True, verify: bool = True, full_verify: bool = False, dry_run: bool = False) -> dict[str, object]` (CLI: `vf_decup apply <work_dir> ...`):
* Delega internamente para `_plan_impl` traduzindo a interface declarativa limpa (`drop_word_ids`/`keep_word_ids`/`drop_clip_ids`/`keep_clip_ids`/`auto_clean` -> `auto_apply_safe_actions`/`verify` -> `verify_audio`), sem exigir `require_full_read` se `word_graph.json` existir e retornando o payload completo com `spacing_applied` e `protocol_version: "2.0"`.


* `decup_run(video_path: str, work_dir: str = "", output_dir: str = "", *, language="pt", model_size="large-v3", glossary=None, topic="", channel_profile="", aggressiveness="tight", word_gap_ms=None, sentence_gap_ms=None, min_cut_silence_ms=None, edge_guard_ms=None, cut_mode="hard", targets: list[ExportTarget] | None = None, auto_clean: bool = True, verify: bool = True, full_verify: bool = False, force: bool = False, ctx=None) -> dict[str, object]` (CLI: `vf_decup run <video_path> [work_dir] [--output-dir ...] ...`):
* Pipeline 1-shot: executa `_analyze_impl` -> marca leitura concluída -> `_plan_impl(..., auto_apply_safe_actions=auto_clean, verify_audio=verify, full_verify=full_verify, require_full_read=False)` -> se `export_blocked` for `False` e (`not verify` ou `verify_passed`), executa `_export_impl`; se houver pendência editorial (`repetition_gate_blocked` / `verify_issues_pending` / `destructive_drop_unconfirmed`), NÃO falha com exceção — retorna `{ok: True, protocol_version: "2.0", status: "needs_review", stage_stopped: "plan", analyze, plan, review: _review_impl(work_dir), export: None, next_step: "..."}` pronto para 1 rodada de `decup_apply` + `cut_export`.





**Passos (ordem estrita):**

1. Ler `src/vf_decup/mcp_server.py`, `src/vf_decup/cli.py` e `tests/test_e2e_mcp_cli.py`.
2. Aplicar todas as correções em `src/vf_decup/mcp_server.py` (`_analyze_impl`, `_bridge_bus_artifacts`, `_compact_transcript_clip`, `_plan_impl_core`) e implementar `_review_impl`, `_apply_impl`, `_run_impl` + tools MCP `decup_review`, `decup_apply`, `decup_run`.
3. Atualizar `src/vf_decup/cli.py` adicionando os subcomandos `review`, `apply` e `run` com paridade completa de argumentos.
4. Expandir `tests/test_e2e_mcp_cli.py` testando:
* Todos os 7 `cut_*` (v1) + 7 subcomandos CLI legados.
* Novas tools v2 (`decup_run` 1-shot com export completo, `decup_run` parando em `needs_review` quando há repetição pendente, `decup_review`, `decup_apply` com `word_gap_ms`/`sentence_gap_ms`/`drop_word_ids`).
* `aligned_words.json` contendo chaves reais de `clip_id` (não apenas `"0"`) após `cut_analyze`.
* `audio_envelope.json` gravado mesmo sem `word_graph.json`.
* `asr_backend` inválido retornando `ok=False`, `error_code="validation_error"`.

**Edge Cases e Erros Previstos:**

* `decup_apply` com `mode="merge"` e `keep_word_ids=[12]` -> remove `12` de `dropped_word_ids` sem perder os demais descartes.
* `decup_run` recebendo vídeo com `aligner_unavailable` -> aborta imediatamente na etapa `analyze` retornando `ok=False`, `error_code="aligner_unavailable"`.
* `cut_analyze(..., asr_backend="crisper_whisper")` -> retorna `ok=False`, `error_code="validation_error"` (fail-closed explícito, sem degradar silenciosamente).
* `cut_transcript(compact=True)` -> cada clipe contém `w0`/`w1` e clipes flagrados contêm `word_ids_text` com IDs globais válidos para `discard_word_ids`.

**Validação (PASS/FAIL):**

* **Comando:** `uv run ruff check src/vf_decup/mcp_server.py src/vf_decup/cli.py tests/test_e2e_mcp_cli.py && uv run pytest -m "not real_media" -q`
* **PASS:** exit code `0`, zero erros de lint e 100% dos testes unitários e E2E passando.

---

## Fase 5: Versão `vf_decup 0.5.0`, Scripts `vf_studio`, Golden Smoke Real, Docs, Repomix e Release [P2]

### TL;DR

Atualiza a versão oficial para `vf_decup 0.5.0` em todo o pacote/scripts/docs (incluindo aliases de entrada compatíveis com `vf_studio`), executa o golden smoke em mídia real (`pytest -m real_media`), gera o empacotamento `repomix` para `0.5.0` e conclui o fluxo de release do repositório.

**Arquivos:**

| Ação | Caminho | Motivo / Delta |
| --- | --- | --- |
| LER | `pyproject.toml`, `src/vf_decup/setup_local.py`, `instalar_vf_decup.bat`, `preparar_pasta_vf_decup.bat`, `vf_decup.bat`, `README.md`, `AGENTS.md`, `.opencode/commands/testarVFDecup.md`, `tests/test_real_media_golden.py` | Auditar referências a `6.0.0`, entrypoints, scripts Windows e golden test |
| LER | Raiz do repositório (`repomix.config.*`, `Makefile`, scripts de release, `.github/workflows/`, `git tag --sort=-creatordate | head -n 10`) | Identificar comandos exatos de `repomix` e release sem inventar flags |
| EDITAR | `src/vf_decup/__init__.py`, `pyproject.toml` | Atualizar versão para `"0.5.0"`; manter entrypoints `vf_decup`/`vf_decup-mcp` e adicionar aliases `vf-decup`/`vf-decup-mcp` e `vf-cut`/`vf-cut-mcp` apontando para os mesmos handlers para encaixe direto no `vf_studio` |
| EDITAR | `src/vf_decup/setup_local.py`, `instalar_vf_decup.bat`, `preparar_pasta_vf_decup.bat`, `vf_decup.bat` | Alinhar versão `0.5.0`, validar `torchaudio` CUDA + `MMS_FA` e corrigir qualquer referência legada a `6.0.0` ou módulo removido |
| EDITAR | `README.md`, `AGENTS.md`, `.opencode/commands/testarVFDecup.md` | Documentar `vf_decup 0.5.0`, protocolos v2 (`decup_run`, `decup_review`, `decup_apply`) + compatibilidade total `cut_*` para `vf_studio` |
| EDITAR | `tests/test_real_media_golden.py` | Garantir validação de `version == "0.5.0"`, `aligned_words.json` com `clip_id` real, protocolo v2 (`decup_run`/`decup_review`) e VRAM `< 10.5 GiB` |
| NÃO TOCAR | `vendor/vf-core/` | Biblioteca compartilhada fora do escopo |

**Contratos e Invariantes:**

* Versão única em todo o projeto: `0.5.0` (`vf_decup.__version__ == "0.5.0"`, `pyproject.toml` `version = "0.5.0"`, `vf_decup --version` -> `0.5.0`).
* Entrypoints em `[project.scripts]` de `pyproject.toml`:
* `vf_decup = "vf_decup.cli:main"`
* `vf_decup-mcp = "vf_decup.mcp_server:main"`
* `vf-decup = "vf_decup.cli:main"`
* `vf-decup-mcp = "vf_decup.mcp_server:main"`
* `vf-cut = "vf_decup.cli:main"`
* `vf-cut-mcp = "vf_decup.mcp_server:main"`


* `setup_local.py`: valida `torch`, `torchaudio`, `torchaudio.pipelines.MMS_FA` e falha explicitamente se `torch.cuda.is_available()` for `True` mas `torchaudio` não carregar/alinhar com a versão CUDA instalada.

**Passos (ordem estrita):**

1. Ler `pyproject.toml`, `src/vf_decup/setup_local.py`, `instalar_vf_decup.bat`, `preparar_pasta_vf_decup.bat`, `vf_decup.bat`, `README.md`, `AGENTS.md`, `.opencode/commands/testarVFDecup.md` e `tests/test_real_media_golden.py`.
2. Atualizar `src/vf_decup/__init__.py` e `pyproject.toml` para `0.5.0` e registrar os entrypoints de compatibilidade `vf_studio` (`vf_decup`, `vf-decup`, `vf-cut` e respectivos `*-mcp`).
3. Revisar e atualizar `src/vf_decup/setup_local.py` e os arquivos `.bat` garantindo zero referências quebradas a `6.0.0` ou módulos removidos.
4. Atualizar `README.md`, `AGENTS.md` e `.opencode/commands/testarVFDecup.md` refletindo `vf_decup 0.5.0`, os protocolos v2 (`decup_*`) e a compatibilidade total com `cut_*`/`vf_core` para integração no `vf_studio`.
5. Atualizar `tests/test_real_media_golden.py` para cobrir `0.5.0`, `aligned_words.json` multi-clipe e o fluxo `decup_run`.
6. Executar `uv sync --extra align` (se necessário após editar `pyproject.toml`), lint completo (`uv run ruff check src tests`), suíte rápida (`uv run pytest -m "not real_media" -q`) e golden smoke real (`uv run pytest -m real_media -s`).
7. Inspecionar a raiz do repositório (`repomix.config.*`, `Makefile`, scripts `.bat`/`.sh`/`.py`, `.github/workflows/` e `git tag --sort=-creatordate | head -n 10`) para identificar os comandos exatos de `repomix` e do fluxo de release configurados no projeto.
8. Executar o `repomix` conforme a configuração encontrada para gerar/atualizar o empacotamento da versão `0.5.0` (ex.: `repomix-vf_decup-v0.5.0.md` conforme convenção do repositório).
9. Executar o fluxo de release configurado no repositório para `vf_decup` versão `0.5.0` (build, atualização de changelog/artefatos se configurado, commit, tag e publicação conforme definido no repositório; não inventar flags nem pular etapas).

**Edge Cases e Erros Previstos:**

* Referência residual a `"6.0.0"` em `__init__.py`, `pyproject.toml`, `.bat` ou docs -> verificar via busca (`grep`/`rg "6\.0\.0"`) e eliminar antes do release.
* `uv run vf-cut --version` ou `uv run vf_decup --version` divergente de `0.5.0` -> rodar `uv sync` para reinstalar metadados editable.
* `pytest -m real_media` com pico de VRAM `>= 10.5 GiB` ou `dead_silences_count > 0` -> falha imediata e aciona Circuit Breaker.
* Configuração de `repomix` ou release ausente/com erro -> acionar Circuit Breaker reportando arquivo, causa e output bruto.

**Validação (PASS/FAIL):**

* **Comando:** `uv run ruff check src tests && uv run pytest -m "not real_media" -q && uv run pytest -m real_media -q && uv run vf_decup --version && uv run vf-cut --version && uv run vf_decup-mcp --check` + verificação do artefato `repomix` gerado em disco (existente e não vazio) + confirmação de conclusão sem erros do fluxo de release `v0.5.0` do repositório.
* **PASS:** exit code `0` em todos os comandos, versão `0.5.0` confirmada em `vf_decup` e `vf-cut`, 100% dos testes (unitários, E2E e `real_media`) passando, artefato `repomix` atualizado em disco e release `v0.5.0` concluída.
