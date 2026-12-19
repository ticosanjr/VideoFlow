# Releases — vf-studio

Política: cada release exige um repomix novo antes da publicação, mantém
instaladores e assets completos em `releases/<tag>/` e preserva no máximo
**3 versões**.

## v2.8.0 — 100% Kdenlive com acabamento de canal: micro-clipes zerados, guias nativos, ChannelProfile, B-roll na palavra-chave e anticolisão legenda↔motion (atual)

- Notas completas: [`v2.8.0/RELEASE_NOTES_v2.8.0.md`](v2.8.0/RELEASE_NOTES_v2.8.0.md)
- Assets: [`v2.8.0/`](v2.8.0/)
- Repomix: [`v2.8.0/repomix-vf-studio-v2.8.0.md`](v2.8.0/repomix-vf-studio-v2.8.0.md)
- Bundle Windows único: `vf-studio-v2.8.0-windows.zip`
- Pacotes: `vf-core` 1.6.0 + `vf-cut` 4.4.1 + `vf-captions` 1.7.0 +
  `vf-broll` 1.7.0 + `vf-audio` 1.7.0 + `vf-shorts` 1.4.0 + `vf-motion` 1.6.0.

### Windows

1. Extraia `vf-studio-v2.8.0-windows.zip`.
2. Execute `instalar_vf_studio.bat` uma única vez.
3. O instalador cria `TesteRapido/` já com os 6 MCPs e as 4 receitas.
4. Para outra pasta (perfil opcional):
   ```bat
   preparar_pasta_vf_studio.bat "C:\Caminho\Da\Pasta"
   preparar_pasta_vf_studio.bat "C:\Caminho\Da\Pasta" --profile youtube
   ```

### Python wheels

```bash
uv pip install vf_core-1.6.0-py3-none-any.whl
uv pip install vf_cut-4.4.1-py3-none-any.whl
uv pip install vf_captions-1.7.0-py3-none-any.whl
uv pip install vf_broll-1.7.0-py3-none-any.whl
uv pip install vf_audio-1.7.0-py3-none-any.whl
uv pip install vf_shorts-1.4.0-py3-none-any.whl
uv pip install vf_motion-1.6.0-py3-none-any.whl
vf-core health
vf-cut health
vf-captions health
vf-broll health
vf-audio health
vf-shorts health
vf-motion health
```

### Checksums

```bash
cd releases/v2.8.0
sha256sum -c SHA256SUMS-v2.8.0.txt
```

## v2.7.0 — Otimização sem funcionalidades novas: thread-safety, paralelismo limitado e fim dos gargalos N+1

- Notas completas: [`v2.7.0/RELEASE_NOTES_v2.7.0.md`](v2.7.0/RELEASE_NOTES_v2.7.0.md)
- Assets: [`v2.7.0/`](v2.7.0/)
- Repomix: [`v2.7.0/repomix-vf-studio-v2.7.0.md`](v2.7.0/repomix-vf-studio-v2.7.0.md)
- Bundle Windows único: `vf-studio-v2.7.0-windows.zip`
- Pacotes: `vf-core` 1.5.0 + `vf-cut` 4.4.1 + `vf-captions` 1.6.0 +
  `vf-broll` 1.6.0 + `vf-audio` 1.6.0 + `vf-shorts` 1.4.0 + `vf-motion` 1.5.0.

### Windows

1. Extraia `vf-studio-v2.7.0-windows.zip`.
2. Execute `instalar_vf_studio.bat` uma única vez.
3. O instalador cria `TesteRapido/` já com os 6 MCPs e as 4 receitas.
4. Para outra pasta (perfil opcional):
   ```bat
   preparar_pasta_vf_studio.bat "C:\Caminho\Da\Pasta"
   preparar_pasta_vf_studio.bat "C:\Caminho\Da\Pasta" --profile youtube
   ```

### Python wheels

```bash
uv pip install vf_core-1.5.0-py3-none-any.whl
uv pip install vf_cut-4.4.1-py3-none-any.whl
uv pip install vf_captions-1.6.0-py3-none-any.whl
uv pip install vf_broll-1.6.0-py3-none-any.whl
uv pip install vf_audio-1.6.0-py3-none-any.whl
uv pip install vf_shorts-1.4.0-py3-none-any.whl
uv pip install vf_motion-1.5.0-py3-none-any.whl
vf-core health
vf-cut health
vf-captions health
vf-broll health
vf-audio health
vf-shorts health
vf-motion health
```

### Checksums

```bash
cd releases/v2.7.0
sha256sum -c SHA256SUMS-v2.7.0.txt
```

## v2.6.0 — Produção sem travamentos: motion isolado, legendas com clamp acústico, B-roll na palavra-chave, SFX sutis e correções em shorts/cut

- Notas completas: [`v2.6.0/RELEASE_NOTES_v2.6.0.md`](v2.6.0/RELEASE_NOTES_v2.6.0.md)
- Assets: [`v2.6.0/`](v2.6.0/)
- Repomix: [`v2.6.0/repomix-vf-studio-v2.6.0.md`](v2.6.0/repomix-vf-studio-v2.6.0.md)
- Bundle Windows único: `vf-studio-v2.6.0-windows.zip`
- Pacotes: `vf-core` 1.5.0 + `vf-cut` 4.4.1 + `vf-captions` 1.6.0 +
  `vf-broll` 1.6.0 + `vf-audio` 1.6.0 + `vf-shorts` 1.4.0 + `vf-motion` 1.5.0.

### Windows

1. Extraia `vf-studio-v2.6.0-windows.zip`.
2. Execute `instalar_vf_studio.bat` uma única vez.
3. O instalador cria `TesteRapido/` já com os 6 MCPs e as 4 receitas.
4. Para outra pasta (perfil opcional):
   ```bat
   preparar_pasta_vf_studio.bat "C:\Caminho\Da\Pasta"
   preparar_pasta_vf_studio.bat "C:\Caminho\Da\Pasta" --profile youtube
   ```

### Python wheels

```bash
uv pip install vf_core-1.5.0-py3-none-any.whl
uv pip install vf_cut-4.4.1-py3-none-any.whl
uv pip install vf_captions-1.6.0-py3-none-any.whl
uv pip install vf_broll-1.6.0-py3-none-any.whl
uv pip install vf_audio-1.6.0-py3-none-any.whl
uv pip install vf_shorts-1.4.0-py3-none-any.whl
uv pip install vf_motion-1.5.0-py3-none-any.whl
vf-core health
vf-cut health
vf-captions health
vf-broll health
vf-audio health
vf-shorts health
vf-motion health
```

### Checksums

```bash
cd releases/v2.6.0
sha256sum -c SHA256SUMS-v2.6.0.txt
```
