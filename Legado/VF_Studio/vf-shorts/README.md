# vf-shorts v1.18.0

Projetos `.kdenlive` verticais 9:16 (Shorts) a partir do envelope do vídeo
longo, em modo Kdenlive-first (`2b`, sem MP4 intermediário).

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core`, `vf-cut`, `vf-captions`,
`vf-broll`, `vf-audio` e `vf-shorts`, valida os pacotes e registra os MCPs.

1. No Windows, execute `instalar_vf_studio.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Edicao\MeuProjeto"
   ```

## CLI

```bash
vf-shorts health
vf-shorts suggest-hooks --job-state ./work/job_state.json --max-hooks 5
vf-shorts create --output-dir ./shorts \
  --job-state ./work/job_state.json \
  --start 12 --end 52 --layout full_face --short-name short_01
vf-shorts create --output-dir ./shorts \
  --job-state ./work/job_state.json \
  --start 70 --end 110 --layout split_screen \
  --bottom-media ./broll/clipe.mp4 --subtitle ./shorts/short_02.ass \
  --short-name short_02
vf-shorts render ./shorts/short_01/short_01.kdenlive ./short_01.mp4 --mode preview
```

`create` **não** gera MP4. `render` é sempre opt-in e usa `melt`.
Em `split_screen`/`faceless_broll`, se `bottom_media_path`/`bottom_media_paths`
forem omitidos, os B-rolls aprovados são descobertos automaticamente no
`broll.json` do job pai (`meta.applied_video_paths` e assets aprovados,
lidos via `StageManifest` sem importar `vf_broll`).

## MCP (4 tools)

- `shorts_health` — FFmpeg, melt, NVENC, OpenCV e versões.
- `shorts_suggest_hooks` — ganchos virais com layout recomendado
  (`screen_speaker_split` quando o trecho menciona tela/código);
  trechos com CTA ("deixa o like", "seja membro"…) penalizam −2,5,
  vídeos ≥180 s mantêm ≥15 s entre hooks selecionados e hooks
  `screen_speaker_split` com rosto nos primeiros 2,5 s recebem +0,35.
- `shorts_create` — fatia timeline/transcript e compila o Short 9:16
  (cover-fill qtblend por segmento sem duplo-crop, envelope de áudio fatiado
  do job pai e internos em `_dados/`, só o `.kdenlive` na raiz)
  (avisa/trava loop excessivo de bottom em vídeo e recomenda
  `caption_size="grande"`/`caption_position="lower_third"` em todos os layouts).
- `shorts_render` — render opt-in via `melt`.

## Modos

- `full_face`: apresentador em tela cheia 9:16 seguindo o rosto rastreado
  (Haar OpenCV, deadzone + EMA, ≤25 keyframes `qtblend`).
- `split_screen`: apresentador recortado na metade superior; metade
  inferior com `bottom_media_path`/`bottom_media_paths` preparados uma
  vez em `_dados/assets/broll/*.mkv` (1080×960) com cover total + Ken
  Burns suave (`motion_index % 4`), `crop=None` e rect estático
  `0 960 1080 960 1.0` (zero tarjas pretas e zero `avfilter.crop` em V2).
  `bottom_fit_mode="blur_bg"` compõe fundo desfocado em proxy.
- `faceless_broll`: sem V1, B-rolls 1080×1920 preparados em `.mkv` com
  cover + Ken Burns, `crop=None` e rect estático `0 0 1080 1920 1.0`.
- `screen_speaker_split`: close-up fechado no rosto do apresentador na
  metade superior V1 (`qtblend` puro, sem `avfilter.crop`) e a tela em
  zoom na metade inferior V2 — clipes `.mkv` 1080×960 pré-cortados longe
  da facecam do canto (zero vazamento do apresentador), ou
  `bottom_media_path` explícito. Só segmentos genuinamente de câmera
  cheia (`not is_screen_recording and has_face and not in_corner`) viram
  `full_face`; os demais usam o `fallback_pip` mediano para manter o
  apresentador em V1 e a tela em V2. O retorno traz
  `adapted_non_screen_segments_count` (segmentos de câmera cheia
  adaptados) e `pip_segments_count` (segmentos espelhados em PiP/V2).
- Rosto nunca cortado na borda: nos layouts com `avfilter.crop`
  (`full_face`/`split_screen`), `compute_safe_face_crop` garante 100%
  da caixa facial (`bw`/`bh` do tracker) dentro do crop; no
  `screen_speaker_split` o close-up `qtblend` de V1 centraliza a caixa
  facial. `aligned_words.json` do `vf-cut` é propagado ao Short para
  reuso CTC nas legendas.
- Cada Short grava `<nome>_base_timeline.json`,
  `<nome>_edited_transcript.json`, `<nome>_job_state.json` e
  `<nome>.kdenlive` em `output_dir/<nome>/`.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
