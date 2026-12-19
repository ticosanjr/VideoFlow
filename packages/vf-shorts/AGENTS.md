# vf-shorts v1.18.0 — Shorts 9:16 Kdenlive-first

Você opera o `vf-shorts` via MCP. Trabalhe sobre `job_state.json` +
`edited_transcript.json` (modo `2b`) e **não gere MP4** no fluxo normal.

## Pergunta única no início

Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso, janela do
Short (`start_sec`/`end_sec`), `source_mode` (`from_long_job` padrão ou `standalone_vertical`),
layout (`full_face`, `split_screen`, `screen_speaker_split` ou `broll_with_face_pip`) e `bottom_media_path`.

## Fluxo obrigatório

1. `shorts_health`: confira FFmpeg/ffprobe, `melt_ok`, NVENC e OpenCV.
2. `shorts_suggest_hooks`/`shorts_locate_phrase`: peça 3–5 ganchos virais (25–55 s, frases
   completas, não sobrepostos; CTA no meio penaliza −2,5 e vídeos
   ≥180 s exigem 15 s entre hooks) com `recommended_layout` e score
   (`screen_speaker_split` quando o trecho menciona tela/código;
   `scene_map` expõe `has_face/pip_corner/screen_recording_ratio`,
   PiP de canto penaliza com `pip_corner_risk_...`; `screen_speaker_split` com rosto nos primeiros 2,5 s recebe bônus +0,35).
3. `shorts_create`: crie o projeto 9:16 do Short na própria pasta-envelope (internos em `_dados/`, só `short_XX.kdenlive` na raiz; cover-fill `qtblend` sem `avfilter.crop` no `full_face`):
   - fatia `BaseTimeline` + `EditedTranscript` (tempos de fonte preservados);
   - `layout="full_face"`: apresentador em tela cheia com face tracking
     multi-estágio (CLAHE `alt2`/`default`/`profile`/`upperbody` →
     `motion_centroid` → centrado) por segmentos-fonte, deadzone + EMA,
     ≤25 keyframes `qtblend`; retornos trazem `tracking_method`,
     `speaker_cx_median` e `warnings` (`face_tracking_fallback_centered`
     quando centrado); `speaker_x_hint` força `manual_hint`;
   - `layout="split_screen"` (loop de bottom em vídeo >3x avisa; `max_loop_repeats` trava): apresentador na metade superior e
     `bottom_media_path` preparado uma vez em `_dados/assets/broll/*.mkv` (1080x960) com
     cover + Ken Burns por `motion_index % 4`, `crop=None` e rect estático `0 960 1080 960 1.0`
     (zero tarjas/`avfilter.crop` em V2); sem `bottom_media_paths`, carrega automaticamente os B-rolls aprovados de `broll.json` do job pai (`applied_video_paths`/assets, nunca importa `vf_broll`); `bottom_fit_mode="blur_bg"` compõe fundo desfocado em proxy;
   - `layout="screen_speaker_split"`: close-up fechado no rosto do
     apresentador na metade superior V1 (`qtblend` puro sem crop) e a
     tela em zoom na inferior V2 (clipe pré-cortado 1080x960 longe da
     facecam; ou `bottom_media_path`); só adapta a `full_face` se
     `not is_screen_recording and has_face and not in_corner`, senão `fallback_pip`
     mantém apresentador em V1; retorna `adapted_non_screen_segments_count`/`pip_segments_count`; legenda recomendada `grande`/`lower_third` em todos os layouts;
   - `aligned_words.json` do `vf-cut` é fatiado para a pasta do Short e
     apontado em `JobState.cut_aligned_words_path` (reuso CTC nas legendas);
   - `scene_map.json` do job é reutilizado no tracking (sem re-rodar
     OpenCV) e cada Short ganha `SHORTS_UPLOAD.md` pronto para publicar;
   - `broll_with_face_pip`: B-roll full-screen em V2 + rosto do apresentador em PiP V3 (recorte via `face_tracker`; sem rosto usa fallback central superior `cx=0.5,cy=0.35` com warning `face_not_detected_center_fallback`; 1 único vídeo já basta).
   - `subtitle_ass_path` opcional embute o `.ass` 9:16 no envelope; `standalone_vertical` aceita vídeo 9:16 nativo (720x1280/2160x3840) e escala proporcionalmente para 1080x1920 com `safe_area` `portrait_9_16` sem zoom destrutivo.
   - `faceless_broll` (Dark): sem V1, B-rolls 1080x1920 preparados em `.mkv` com cover + Ken Burns (`crop=None`, rect `0 0 1080 1920 1.0`); `bottom_media_paths` rotativos a cada 4–6 s; auto-descoberta de `broll.json` quando omitido.
4. Confira `kdenlive_path`, `job_state_path`, layout, janela e
   `face_points` no retorno.
5. Só gere MP4 se o usuário pedir: `shorts_render` (`preview`/`final`).

## Regras

- **Nunca** chame `shorts_render` no fluxo normal; `2b` não cria `.mp4`.
- Cada Short vive em `output_dir/<short_name>/` com base/transcript/job
  próprios fatiados — não altere o job original do vídeo longo.
- Rosto ausente mantém o último centro âncora (sem saltos); sem detecção,
  o cover fica centrado.
- Preserve `opencode.json` local; nunca altere o config global.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre o `.kdenlive` do Short, layout, janela fatiada e se
  o render foi opt-in.
