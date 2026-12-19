# Migração vf-cut → vf-studio

## Origem

| Item | Valor |
| --- | --- |
| Repositório de origem | [`ticosanjr/vf-cut`](https://github.com/ticosanjr/vf-cut) |
| Commit | [`f02a7e0`](https://github.com/ticosanjr/vf-cut/commit/f02a7e0) |
| Mensagem | `docs: clarify v4.4.1 core extraction layout` |
| Data do commit | 2026-12-08 22:40:47 +0100 |
| Tag de origem | `v4.4.1` |
| Versões | vf-cut **4.4.1** + vf-core **1.0.0** |

## Estratégia

- Repositório Git novo, branch `main`, com **um único commit inicial**.
- Snapshot dos diretórios `vf-core/` e `vf-cut/` no estado de `f02a7e0`,
  sem histórico, tags ou releases anteriores.
- Release inicial do `vf-studio` como `v1.0.0`, reutilizando as notas,
  checksums e assets já validados do vf-cut v4.4.1.
- Nenhuma tag ou release antiga do `vf-cut` (`v1.0.0`…`v4.4.0`) foi
  transportada.

## O que veio

- `vf-core/` completo (código, testes, instaladores, `pyproject.toml`,
  `uv.lock` e README).
- `vf-cut/` completo (código, testes, instaladores, `AGENTS.md`,
  `pyproject.toml`, `uv.lock` e README).
- `.gitignore` do workspace.
- `releases/` com apenas o release atual: notas, `SHA256SUMS-v4.4.1.txt` e
  os seis assets (wheels, source distributions e zips Windows).

## O que não veio

- Histórico Git, tags e releases antigos do `vf-cut`.
- `repomix-vf-cut-*.md` das versões anteriores.
- Artefatos locais ignorados: `.venv/`, `dist/`, `__pycache__/`,
  `.pytest_cache/`, `.ruff_cache/` e saídas de runtime.

## Mapa de versões

| vf-studio | vf-cut | vf-core |
| --- | --- | --- |
| `v1.0.0` | `4.4.1` | `1.0.0` |

Os pacotes mantêm seus próprios nomes e versões (`vf_cut` 4.4.1 e
`vf_core` 1.0.0); `v1.0.0` identifica o snapshot do workspace.

## Verificação

- A árvore de `vf-core/` e `vf-cut/` é idêntica ao commit `f02a7e0` do
  `vf-cut`, desconsiderando artefatos ignorados.
- Os checksums dos assets foram validados com
  `sha256sum -c SHA256SUMS-v4.4.1.txt` antes da publicação.

## Pós-migração

- `releases/repomix-vf-studio-v1.0.0.md` — pacote de contexto Repomix do
  workspace completo (README, MIGRATION, vf-core e vf-cut), gerado após a
  criação do repositório.
