# vf-orchestrator

Unified VideoFlow Studio orchestrator. It coordinates every isolated worker
through strict CLI JSON (`vf_core.cli_bridge.run_worker_json`), supports single,
batch-independent and multi-source runs, cache-aware decup engine selection and
an MCP facade with `vf-studio` / `vf-studio-mcp` entrypoints.

```bash
uv run --project packages/vf-orchestrator vf-studio run video.mp4 --output-dir out
uv run --project packages/vf-orchestrator vf-studio batch a.mp4 b.mp4 --output-dir batch_out
uv run --project packages/vf-orchestrator vf-studio compare-decup video.mp4 --output-dir cmp_out
```

See `AGENTS.md` for the operational guide.
