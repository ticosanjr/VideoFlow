# VideoFlow Studio — guia para agentes OpenCode

Você opera o monorepo VideoFlow 1.0.17. Trabalhe preferencialmente
dentro da pasta de projeto do usuário (`TesteRapido/` ou pasta preparada por
`videoflow.bat prepare`), não na raiz do monorepo, e preserve `Legado/` como
somente leitura.

## Mapa mental

- `packages/vf-core`: contratos e utilitários compartilhados. **Único import
  interno permitido** entre pacotes.
- `packages/vf-cut` e `packages/vf-decup`: motores de decupagem
  intercambiáveis; mesmo contrato `DecupRequest`/`DecupResult` via
  `protocol-run`.
- `packages/vf-vault`: Asset Vault local + Enum fechado (`catalog-enum`,
  `query-json`, `record-use`).
- `packages/vf-mograph`: cards/templates/site 3D em WebM VP9 Alpha +
  `camera_fx` V1.
- `packages/vf-broll`, `packages/vf-audio`, `packages/vf-captions`,
  `packages/vf-shorts`: produtores de assets por faixa (V2/A1-A3/V5/9:16).
- `packages/vf-orchestrator`: `vf-studio`/`vf-studio-mcp`, estágios
  `decup -> broll -> mograph -> audio -> captions -> finalize` (+ `shorts`),
  CLI `vf-studio resultados` e tool MCP `studio_resultados`.
- `recipes/`, `channels/`, `themes/`, `docs/`: receitas, perfis, temas e
  documentação técnica.

- `packages/vf-vault`: templates/schemas de cards vêm do `vf-mograph` via
  `render_bridge` (alpha padrão `webm`; exportação `export-plan-json`, sem
  FCPXML local).
- `vf-core` compila PiP automático por slot (`pip_narrator` em B-roll gera V3
  sincronizado, mesmo com corte no meio do B-roll) e o orquestrador fatia
  `b_roll_source` multi-vídeo em `source_in_sec` distintos.
- B-roll usa `vault_first` com fallback automático para APIs configuradas em
  `~/.vf-studio/.env`/`.env`; `vault_only`/`--no-external-fallback` nunca fazem
  HTTP. `vf-audio` permanece `vault_only` por padrão (fallback só opt-in via
  `--audio-allow-external-fallback`). O `vf-planner` mescla shortlist
  `video`+`image` por score; `configure_apis.py --import-legacy` importa chaves
  legadas sem sobrescrever nem imprimir segredos.
- Auditoria de resultados: `/resultados <pasta>` no OpenCode
  (`.opencode/commands/resultados.md`), tool `studio_resultados`,
  `vf-studio resultados <pasta>`, `tools/audit_results.py` e
  `videoflow.bat resultados <pasta>` cruzam os artefatos dos 10 MCPs e geram
  JSON estruturado + `RESULTADOS_AUDITORIA.md` com referências exatas
  (`arquivo:campo=valor`) e melhorias `P0`/`P1`/`P2`.

## Regras invioláveis

1. **Nunca importe pacotes irmãos dentro de `packages/`.** Use
   `vf_core.cli_bridge.run_worker_json` e artefatos JSON em disco. O teste
   `tests/test_import_boundaries.py` bloqueia violações.
2. **Nunca modifique nem apague `Legado/`.** É referência histórica local e
   fica fora de Git, Repomix e release.
3. **Kdenlive-first (`2b`)**: não gere `.mp4` automático; render via `melt` só
   quando explicitamente pedido (`--render-melt` ou comando de render).
4. **Validação fail-closed**: trate `ok: false`, `error_code`, `verify_passed`,
   `has_alpha`, `export_blocked` e `missing_effects` como bloqueantes; não
   silencie exceções nem invente IDs/tags fora do `VaultEnumCatalog`.
5. **Chaves de API** nunca são impressas por completo nem escritas em
   `opencode.json`; use `videoflow.bat apis` ou `tools/configure_apis.py`.
6. **Sem HTML/CSS externo no MoGraph**: cards e site 3D devem funcionar
   offline; WebM precisa de alpha VP9 real (`probe_webm_has_alpha`).
7. **Patches de revisão imutáveis**: toda aplicação via `--review-patch` /
   `--discard-ranges` / `--resume-review` arquiva cópia atômica em
   `<work_dir>/review_patches/` (`review_patch_<utc>_<sha8>.applied.json` ou
   `review_discard_<utc>_<sha8>.applied.json`), preserva o arquivo original e
   registra `review_patch_path` + `review_patch_sha256`; nunca apague nem
   sobrescreva um patch referenciado por `manual_decisions`.

## Fluxos comuns

### Preparar / diagnosticar

```bat
videoflow.bat install-lite
videoflow.bat prepare "C:\Edicao\MeuProjeto" --profile all
videoflow.bat test-quick
videoflow.bat doctor
```

### Decupar e montar o longo

```bash
# CLI direto (single, lote ou multi-source)
uv run --project packages/vf-orchestrator vf-studio run video.mp4 --output-dir saida \
  --channel-profile bernardes_ai --decup-engine vf_cut --decup-profile balanced

# Comparação dos motores (gera out/cut, out/decup e decup_comparison.json)
uv run --project packages/vf-orchestrator vf-studio compare-decup video.mp4 \
  --output-dir cmp --decup-profile balanced
```

Para receitas editoriais completas, siga a receita escolhida em `recipes/`
(por exemplo `recipes/teste_completo.md`; o teste de motor é
`recipes/testar_vf_decup.md`, comando `/testar-vf-decup`). No OpenCode, use `/teste-completo`
ou peça o fluxo desejado. Se houver um `job_state.json` em andamento, reutilize
os estágios concluídos (`completed_stages`) antes de repetir trabalho.

### Auditar resultados (`/resultados`)

Use `/resultados <pasta>` (OpenCode), `studio_resultados` (MCP do
`vf-orchestrator`), `vf-studio resultados <pasta>` ou
`videoflow.bat resultados <pasta>` para auditar `showcase_out`, projeto
individual ou pasta de job. O comando grava `RESULTADOS_AUDITORIA.md` na pasta
auditada (use `--no-write-markdown` para não gravar) e imprime JSON com
`summary`, `blocking_errors`, `problems_and_warnings`,
`inconsistencies_and_frictions` e `improvements` priorizados, sempre com
referência exata de arquivo/campo. Reporte todos os achados sem inventar ou
omitir itens; arquivos JSON ausentes/corrompidos viram achado e a auditoria
continua.

```bash
uv run --project packages/vf-orchestrator vf-studio resultados "<pasta>"
uv run --project packages/vf-core python tools/audit_results.py "<pasta>" --format both
videoflow.bat resultados "<pasta>"
```

### Vault e Enum fechado

```bash
uv run --project packages/vf-vault vf-vault catalog-enum --data-dir data
uv run --project packages/vf-vault vf-vault query-json --data-dir data \
  --request-json request.json --no-embed
uv run --project packages/vf-vault vf-vault record-use --data-dir data --asset-id 12
```

Consulte `docs/VAULT_E_ENUM.md` antes de montar requisições. `required_tags`
precisa existir em `tags_by_type[media_type]`; IDs de áudio vêm de
`audio_ids` (`id:título`). Respeite `recent_used_ids`/`cooldown_window`.

### Decupagem

Consulte `docs/DECUP_ENGINES.md`. Use `vf-studio compare-decup` para comparar
`vf-cut` e `vf-decup` no mesmo vídeo. No showcase dual, `vf-decup` roda
nativamente primeiro; o seed derivado do `vf-cut` só ocorre em
`aligner_unavailable` e aparece como `seeded_fallback_aligner_unavailable` em
`execution_mode`/`execution_notes` do relatório e do HTML. Perfis: `conservative` (`relaxed`),
`balanced`, `aggressive` (`tight`), todos com `cut_mode="hard"` no protocolo.
Na rodada `decup_needs_review`, o showcase executa e coleta os dois motores na
mesma rodada (`pending_engines`/`review_checklists`) antes de abortar; os
patches aplicados são arquivados em `review_patches/` com
`review_patch_sha256`, `applied_discard_ranges` é preservado/fundido em
`update_mode="merge"` e `--resume-review` pula motor já aprovado com
`revision_action="already_applied_skipped"` (rollback atômico em falha de
patch). O `vf-decup` alinha `dead_silences` ao limiar adaptativo do Golden
(`max(-55.0, min(-35.0, noise_floor_db + 6.0))`), auto-converge
`dead_silences`/`consecutive_word` sob `--auto-approve-clean` e o Golden expõe
`effective_silence_gate_ms` vs `recipe_strict_silence_ms`.

Para o teste completo em modo Alta Retenção YouTube, use
`videoflow.bat test-showcase --synthetic` (ou `/teste-completo`): o plano
`build_high_retention_showcase_plan` gera troca visual variável `4.0..8.0 s`,
B-rolls via `vf-broll search-batch` quando há chaves de API (fallback limpo
para Vault; `--offline`/`--synthetic-only` nunca chamam API), 15 estilos de
`camera_fx`, MoGraphs variados, `lower_third` bottom com
`caption_collisions_avoided >= 1` (`\an8`) e `retention_pacing` no relatório e
dashboard. `--allow-golden-alert` retorna exit code 0 em
`PASS_COM_ALERTA_GOLDEN` mantendo `ok_with_golden_alert=true` e
`all_gates_passed=false`.

### MoGraph e Shorts

- `vf-mograph render-card`, `render-site3d` e `render-template` retornam JSON
  com `path`, `has_alpha` e `peak_frame_ms`; confira `has_alpha == true`.
- `vf-shorts create` gera `9:16` com layouts `full_face`, `split_screen`,
  `screen_speaker_split`, `faceless_broll` e `broll_with_face_pip` (fonte
  `from_long_job` ou `standalone_vertical`).

## Documentação de referência

- `README.md` — instalação, comandos e operação diária.
- `ARCHITECTURE.md` — fronteiras, contratos, envelope e layout `_dados`.
- `docs/APIS_E_CHAVES.md` — provedores e chaves de API.
- `docs/CHANNELS.md` / `docs/THEMES.md` — perfis e temas.
- `docs/VAULT_E_ENUM.md` — catálogo fechado e cooldown.
- `docs/DECUP_ENGINES.md` — arquitetura e protocolo dos motores de decupagem.
- `docs/MIDIA_APROVADA.md` — biblioteca local aprovada e prioridade do `vf-vault`.
- `packages/vf-planner/README.md` — CLI, MCP, `VF_LLM_*` e `PlannerBrief`.

## Qualidade e entrega

Antes de concluir tarefas no monorepo:

```bash
uv run --project packages/vf-core ruff check packages tools scripts tests
uv run --project packages/vf-core pytest tests/ -q
```

Para atualizar os pacotes de contexto:
`videoflow.bat repomix` (gera todos os repomix versionados em `releases/`:
consolidados, Interfaces/APIs/MCPs e um por subprojeto, sem `Legado/`).
Para publicar um **release completo** quando o usuário pedir release:

```bash
uv run --project packages/vf-core python scripts/build_release.py --verify-zip
# ou: videoflow.bat release --verify-zip
# opcional: --bump minor|major (default: patch)
```

O fluxo é obrigatório e automático: incrementa a versão (patch por padrão),
sincroniza `pyproject.toml`, `mcp_registry.json`, `.bat`, docs, tools e configs
`repomix`, executa os Repomixes (consolidados + um por subprojeto), valida
lint/testes, gera ZIP + `SHA256SUMS.txt`, faz commit, cria tag anotada
`v<versão>`, envia branch e tag para `origin` e publica um **novo** GitHub
Release `v<versão>` (ZIP + Repomixes consolidados e um por subprojeto em
`packages/*` + `SHA256SUMS.txt`, marcado como Latest). **Nunca reutilize tag/release
existente**: cada release deve ter versão/tag maior que a anterior. Ao final,
confirme com `gh release view v<versão>` e `git ls-remote --tags origin` que o
release novo aparece. Garanta que os `.bat` preservem CRLF e que `Legado/` e
`.env` reais nunca entrem no ZIP. Para build local sem publicar/push, use
`--no-publish-github --no-git-push --bump none`.
