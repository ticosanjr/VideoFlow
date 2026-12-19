"""Pipeline de ingestão unificado por URL e matcher de roteiro/SRT."""

from vf_vault.cancellation import OperationCancelledError
from vf_vault.pipeline.export_plan import export_match_plan_json
from vf_vault.pipeline.ingest import (
    BatchIngestReport,
    IngestPipeline,
    UrlGroupBucket,
    UrlGroupingPlan,
    UrlGroupItem,
    classify_url,
    group_urls_for_ingest,
    is_static_site_mode,
)
from vf_vault.pipeline.jobs import JobManager, JobRecord, JobStatus
from vf_vault.pipeline.maintenance import DhashBackfillReport, backfill_dhashes
from vf_vault.pipeline.matcher import (
    GapSlot,
    MatchedSlot,
    MatchPlan,
    MusicTrackPlan,
    ScriptCue,
    SfxSuggestion,
    attach_music_tracks,
    attach_sfx_suggestions,
    build_cues_from_srt,
    group_cues_into_windows,
    match_cues,
    parse_srt,
)
from vf_vault.pipeline.music import MusicIngestPipeline, infer_music_tags_from_name
from vf_vault.pipeline.recipes import (
    BUILTIN_RECIPES,
    IngestRecipe,
    list_all_recipes,
    resolve_recipe,
    suggest_recipe_for_url,
)
from vf_vault.pipeline.sfx import SfxIngestPipeline, infer_sfx_tags_from_name
from vf_vault.pipeline.tagging import infer_smart_tags

__all__ = [
    "BUILTIN_RECIPES",
    "BatchIngestReport",
    "DhashBackfillReport",
    "GapSlot",
    "IngestPipeline",
    "IngestRecipe",
    "JobManager",
    "JobRecord",
    "JobStatus",
    "MatchPlan",
    "MatchedSlot",
    "MusicIngestPipeline",
    "MusicTrackPlan",
    "OperationCancelledError",
    "ScriptCue",
    "SfxIngestPipeline",
    "SfxSuggestion",
    "UrlGroupBucket",
    "UrlGroupItem",
    "UrlGroupingPlan",
    "attach_music_tracks",
    "attach_sfx_suggestions",
    "backfill_dhashes",
    "build_cues_from_srt",
    "classify_url",
    "export_match_plan_json",
    "group_cues_into_windows",
    "group_urls_for_ingest",
    "infer_music_tags_from_name",
    "infer_sfx_tags_from_name",
    "infer_smart_tags",
    "is_static_site_mode",
    "list_all_recipes",
    "match_cues",
    "parse_srt",
    "resolve_recipe",
    "suggest_recipe_for_url",
]
