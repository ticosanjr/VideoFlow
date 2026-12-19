"""Pipeline de ingestão unificado por URL e matcher de roteiro/SRT."""

from broll_factory.cancellation import OperationCancelledError
from broll_factory.pipeline.export import export_match_plan_fcpxml
from broll_factory.pipeline.ingest import (
    BatchIngestReport,
    IngestPipeline,
    UrlGroupBucket,
    UrlGroupingPlan,
    UrlGroupItem,
    classify_url,
    group_urls_for_ingest,
    is_static_site_mode,
)
from broll_factory.pipeline.jobs import JobManager, JobRecord, JobStatus
from broll_factory.pipeline.maintenance import DhashBackfillReport, backfill_dhashes
from broll_factory.pipeline.matcher import (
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
from broll_factory.pipeline.music import MusicIngestPipeline, infer_music_tags_from_name
from broll_factory.pipeline.recipes import (
    BUILTIN_RECIPES,
    IngestRecipe,
    list_all_recipes,
    resolve_recipe,
    suggest_recipe_for_url,
)
from broll_factory.pipeline.sfx import SfxIngestPipeline, infer_sfx_tags_from_name
from broll_factory.pipeline.tagging import infer_smart_tags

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
    "export_match_plan_fcpxml",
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
