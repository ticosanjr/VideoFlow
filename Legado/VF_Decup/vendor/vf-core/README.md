# vf-core v1.20.0

Biblioteca compartilhada de primitivas de mídia, contratos de transcrição e
revisão para as ferramentas VF.

## Instalação e preparação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que sincroniza `vf-core[asr]`, `vf_decup[align]` e
`vf-captions[asr]`, valida os três e cria `TesteRapido/` com todos os MCPs.
Os bats deste pacote são wrappers de compatibilidade.

O `vf-core` é instalado e preparado separadamente do `vf_decup`.

1. **Instalar o core (uma única vez):**
   dê duplo clique em `instalar_vf_core.bat`.
   O script instala/valida `uv`, roda `uv sync --extra asr`, verifica
   FFmpeg/ffprobe e executa `vf-core health`.

2. **Preparar uma pasta de trabalho:**
   ```bat
   preparar_pasta_vf_core.bat "C:\Edicao\MeuProjetoCore"
   ```
   A pasta recebe `work/`, `output/`, `vf_core.json` e
   `VF_CORE_GUIDE.md`. O script não registra MCP e não altera
   `~/.config/opencode/`.

## Escopo

- Contratos Pydantic universais (`EditedTranscript`, `StageManifest`, `JobState`)
- FFmpeg/ffprobe seguros, NVENC, fontes isoladas, loudness e leitura WAV
- Transcrição dual `2C`, `review.html` e verificador visual de sincronia
- Temas de marca (`BrandTheme`), cache de busca 24 h, `dashboard.html`
  do projeto e limpeza de caches não referenciados
- CLI `vf-core`

## Comandos

```bash
vf-core health
vf-core check-transcript video.mp4 --transcript edited_transcript.json
vf-core themes
vf-core dashboard ./saida --job-state ./work/job_state.json
vf-core clean-cache ./saida --dry-run
vf-core validate-project ./saida/video_final.kdenlive --job-state ./work/job_state.json
vf-core qa-sheet ./saida/video_final.kdenlive --output-dir ./saida --job-state ./work/job_state.json --timeout 0
```

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
