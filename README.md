# VideoFlow — Legado

Acervo dos projetos legados do VideoFlow, preservados como snapshot:

- `Legado/BRolling/` — broll-factory (v0.14.0)
- `Legado/VF_Decup/` — vf_decup (v6.0.0 e v0.5.0)
- `Legado/VF_Studio/` — vf-studio (v3.7.0)

## Repomix

`repomix-legado.md` é o pacote consolidado em Markdown de todos os arquivos de código, testes e documentação dentro de `Legado/`, comprimido com Tree-sitter (mantendo cabeçalhos de funções, classes e assinaturas).

Gerado com:

```bash
npx repomix Legado --style markdown --compress --output repomix-legado.md \
  --ignore "**/.venv/**,**/.git/**,**/__pycache__/**,**/.mypy_cache/**,**/.ruff_cache/**,**/.pytest_cache/**,**/repomix-*.md,**/repomix-*.xml,**/dist/**,**/releases/**,**/*.whl,**/*.zip,**/*.gz,**/*.pyc" \
  --header-text "# VideoFlow — Legado (repomix consolidado)"
```

## Release v1.0.0

- `Legado.zip` — pasta `Legado/` completa (sem `.git`, `.venv` e caches)
- `repomix-legado.md` — repomix consolidado
