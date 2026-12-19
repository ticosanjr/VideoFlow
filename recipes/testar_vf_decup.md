<!-- recipe_spec:json
{
  "schema_version": 1,
  "slug": "testar_vf_decup",
  "name": "Testar vf-decupp",
  "video_kind": "tutorial",
  "aspect_preset": "landscape_16_9",
  "decup_profile": "balanced",
  "hide_v1": false,
  "broll_enabled": false,
  "broll_coverage_target": [0.0, 0.0],
  "allow_pip_narrator": false,
  "mograph_enabled": false,
  "allowed_mograph_templates": [],
  "allow_site_3d": false,
  "camera_fx_enabled": false,
  "allowed_camera_fx": [],
  "sfx_enabled": false,
  "sfx_allowed_tags": [],
  "music_enabled": false,
  "music_allowed_tags": [],
  "captions_mode": "off"
}
-->

# /testar-vf-decup — teste completo do motor `vf-decupp`

Execute um teste ponta a ponta da decupagem com o motor `vf-decupp`
nesta pasta e mostre um relatório PASS/FAIL claro ao final.

1. **Mídia**: procure vídeo/áudio na pasta atual (`*.mp4`, `*.mkv`,
   `*.mov`, `*.webm`, `*.wav`, `*.mp3`, `*.m4a`). Se não houver, gere
   um MP4 sintético curto (4 s, `testsrc2` + `sine`) dentro de
   `.vf_decup_test/` e informe o caminho usado.
2. **Saúde**: rode `vf-decupp health --json` (ou a tool MCP
   equivalente) e confirme o estado do motor, VAD e aligner. Se o
   aligner MMS não estiver instalado, registre `aligner_unavailable`
   explicitamente e não mascare a falha.
3. **Decupagem**: execute o fluxo com `vf-decupp` e perfil `balanced`
   via `vf-studio`/MCP/CLI, usando o vídeo encontrado e uma pasta de
   saída própria em `.vf_decup_test/output`. Não execute `melt`.
4. **Artefatos**: confirme o `.kdenlive` final e os JSONs em
   `_dados/state/` (`job_state`, `base_timeline`, `edited_transcript`,
   `source_transcript`, `audio_envelope`) e valide o projeto Kdenlive.
5. **Transcrição/plano**: confira o transcript editado, o plano de
   cortes e `verify_passed`; relate avisos e contagens relevantes.
6. **Relatório final**: mostre uma tabela PASS/FAIL por etapa, o
   perfil usado, os caminhos gerados e o comando exato para repetir.
   Não apague `.vf_decup_test/` sem pedido explícito.
