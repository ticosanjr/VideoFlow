from collections.abc import Callable
from pathlib import Path

import vf_cut


def test_version() -> None:
    assert vf_cut.__version__ == "5.5.0"


def test_ffmpeg_is_available(ffmpeg: str) -> None:
    assert Path(ffmpeg).is_file()


def test_make_mp4_fixture(make_mp4: Callable[..., Path]) -> None:
    media = make_mp4(seconds=1.0)
    assert media.is_file()
    assert media.stat().st_size > 0
