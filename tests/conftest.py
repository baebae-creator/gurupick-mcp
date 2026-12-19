"""pytest 공용 픽스처 — 테스트마다 격리된 캐시 폴더를 쓰고 기본은 bundled(오프라인)로 고정합니다."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from gurupick_mcp import config, datasource  # noqa: E402

SAMPLE_DIR = SRC / "gurupick_mcp" / "sample_data"


@pytest.fixture(autouse=True)
def gp_env(tmp_path, monkeypatch):
    """모든 테스트: GURUPICK_* 환경변수 제거, 임시 캐시, 번들 스냅샷, 오프라인, cwd 임시 폴더."""
    for key in list(os.environ.keys()):
        if key.startswith("GURUPICK_"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GURUPICK_ENV_FILE", str(tmp_path / ".env.test-isolated"))
    monkeypatch.setenv("GURUPICK_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("GURUPICK_DATA_SOURCE", "bundled")
    monkeypatch.setenv("GURUPICK_OFFLINE", "1")
    datasource.clear_memory_cache()
    yield tmp_path
    datasource.clear_memory_cache()


@pytest.fixture
def sample_dir() -> Path:
    return SAMPLE_DIR


@pytest.fixture
def bundle() -> datasource.DataBundle:
    return datasource.load_snapshot(config.get_settings())
