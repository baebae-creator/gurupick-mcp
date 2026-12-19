"""설정(.env)·데이터 로더 — bundled / local / live / cache / stale / 오프라인 폴백."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from gurupick_mcp import config, datasource

FILES = config.DATA_FILES


def _copy_sample(sample_dir: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        (dest / name).write_bytes((sample_dir / name).read_bytes())
    return dest


def _fake_fetch_factory(sample_dir: Path, calls: list[str], fail: set[str] | None = None):
    fail = fail or set()

    def _fetch(url: str, timeout: int, user_agent: str) -> bytes:
        name = url.rsplit("/", 1)[-1]
        calls.append(name)
        if name in fail:
            raise ConnectionError(f"boom {name}")
        return (sample_dir / name).read_bytes()

    return _fetch


# ---------------------------------------------------------------------------
# .env 파서 · 설정
# ---------------------------------------------------------------------------
def test_parse_env_file_and_load_env_priority(tmp_path, monkeypatch):
    env_file = tmp_path / "my.env"
    env_file.write_text(
        "# 주석\n"
        "GURUPICK_TEST_A=hello\n"
        "export GURUPICK_TEST_B='quoted value'\n"
        "GURUPICK_TEST_C=value # inline comment\n"
        "EMPTY=\n"
        "not_a_line\n",
        encoding="utf-8",
    )
    parsed = config.parse_env_file(env_file)
    assert parsed["GURUPICK_TEST_A"] == "hello"
    assert parsed["GURUPICK_TEST_B"] == "quoted value"
    assert parsed["GURUPICK_TEST_C"] == "value"
    assert parsed["EMPTY"] == ""

    monkeypatch.setenv("GURUPICK_ENV_FILE", str(env_file))
    monkeypatch.setenv("GURUPICK_TEST_A", "from-process")  # 프로세스 환경변수가 우선
    env = config.load_env()
    assert env["GURUPICK_TEST_A"] == "from-process"
    assert env["GURUPICK_TEST_B"] == "quoted value"


def test_get_settings_defaults_and_overrides(monkeypatch):
    env = {"HOME": "/home/tester"}
    s = config.get_settings(env=env)
    assert s.data_source == "auto"
    assert s.data_dir is None
    assert s.cache_ttl == config.DEFAULT_CACHE_TTL
    assert s.offline is False
    assert s.raw_base_url == config.DEFAULT_RAW_BASE_URL
    assert s.http_timeout == config.DEFAULT_HTTP_TIMEOUT
    assert str(s.cache_dir).endswith("gurupick-mcp")

    env2 = {
        "GURUPICK_DATA_SOURCE": "LIVE",
        "GURUPICK_DATA_DIR": "/data/guru",
        "GURUPICK_CACHE_DIR": "/tmp/gp-cache",
        "GURUPICK_CACHE_TTL": "60",
        "GURUPICK_OFFLINE": "yes",
        "GURUPICK_RAW_BASE_URL": "https://example.com/data/",
        "GURUPICK_HTTP_TIMEOUT": "3",
        "GURUPICK_USER_AGENT": "ua-test",
    }
    s2 = config.get_settings(env=env2)
    assert s2.data_source == "live"
    assert str(s2.data_dir) == "/data/guru"
    assert str(s2.cache_dir) == "/tmp/gp-cache"
    assert s2.cache_ttl == 60
    assert s2.offline is True
    assert s2.raw_base_url == "https://example.com/data"
    assert s2.http_timeout == 3
    assert s2.user_agent == "ua-test"
    # public_view 에 비밀 값(없음) 외에는 모두 문자열화 가능
    assert isinstance(json.dumps(s2.public_view()), str)

    # 잘못된 값은 안전한 기본값으로
    s3 = config.get_settings(env={"GURUPICK_DATA_SOURCE": "bogus", "GURUPICK_CACHE_TTL": "abc", "GURUPICK_HTTP_TIMEOUT": "0"})
    assert s3.data_source == "auto"
    assert s3.cache_ttl == config.DEFAULT_CACHE_TTL
    assert s3.http_timeout == 1


# ---------------------------------------------------------------------------
# bundled / local
# ---------------------------------------------------------------------------
def test_bundled_snapshot_loads_real_data(bundle):
    assert bundle.source_label == "bundled"
    assert set(bundle.origins.values()) == {"bundled"}
    status = datasource.bundle_status(bundle)["data"]
    counts = status["counts"]
    assert counts["gurus13f"] == 83
    assert counts["gurusWithHoldings"] == 81
    assert counts["form4Gurus"] == 40
    assert counts["insiderTransactions"] > 300
    assert counts["stocks"] == 700
    assert counts["overlap"] == 60
    assert counts["fresh13d"] == 80
    assert counts["fresh13dActivist"] == 25
    assert status["latestReportDate"] == "2026-09-30"
    assert status["generatedAt"]["gurus13f"]
    assert bundle.warnings == []
    # 인덱스 헬퍼
    assert bundle.guru13_by_id["buffett"]["nameKo"] == "워런 버핏"
    assert bundle.stocks_by_ticker["NVDA"]["ticker"] == "NVDA"
    assert bundle.ko_by_ticker["NVDA"]["ko"][0] == "엔비디아"
    assert bundle.overlap_by_ticker["AMZN"]["holderCount"] == 43
    assert bundle.consensus_by_ticker["AMZN"]["buyerCount"] > 0


def test_local_data_dir_is_used_first(tmp_path, sample_dir, monkeypatch):
    local_dir = _copy_sample(sample_dir, tmp_path / "guru-data")
    g13 = json.loads((local_dir / "gurus_13f.json").read_text(encoding="utf-8"))
    g13["_marker"] = "local-test-marker"
    (local_dir / "gurus_13f.json").write_text(json.dumps(g13, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setenv("GURUPICK_DATA_SOURCE", "local")
    monkeypatch.setenv("GURUPICK_DATA_DIR", str(local_dir))
    datasource.clear_memory_cache()
    b = datasource.load_snapshot(config.get_settings())
    assert b.source_label == "local"
    assert set(b.origins.values()) == {"local"}
    assert b.gurus13f.get("_marker") == "local-test-marker"
    assert b.warnings == []


def test_local_missing_falls_back_to_bundled_with_warning(tmp_path, monkeypatch):
    monkeypatch.setenv("GURUPICK_DATA_SOURCE", "local")
    monkeypatch.setenv("GURUPICK_DATA_DIR", str(tmp_path / "does-not-exist"))
    datasource.clear_memory_cache()
    b = datasource.load_snapshot(config.get_settings())
    assert b.source_label == "bundled"
    assert any("로컬 데이터 폴더" in w for w in b.warnings)


def test_local_corrupt_file_falls_back(tmp_path, sample_dir, monkeypatch):
    local_dir = _copy_sample(sample_dir, tmp_path / "guru-data")
    (local_dir / "macro.json").write_text("{broken json", encoding="utf-8")
    monkeypatch.setenv("GURUPICK_DATA_SOURCE", "local")
    monkeypatch.setenv("GURUPICK_DATA_DIR", str(local_dir))
    datasource.clear_memory_cache()
    b = datasource.load_snapshot(config.get_settings())
    assert b.source_label == "bundled"
    assert any("macro.json" in w for w in b.warnings)


# ---------------------------------------------------------------------------
# live · cache · stale · offline
# ---------------------------------------------------------------------------
def test_live_fetch_writes_cache_and_then_uses_cache(tmp_path, sample_dir, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(datasource, "_fetch_bytes", _fake_fetch_factory(sample_dir, calls))
    monkeypatch.setenv("GURUPICK_DATA_SOURCE", "auto")
    monkeypatch.setenv("GURUPICK_OFFLINE", "0")
    settings = config.get_settings()

    b = datasource.load_snapshot(settings)
    assert b.source_label == "live"
    assert sorted(calls) == sorted(FILES)
    for name in FILES:
        assert (settings.cache_dir / name).is_file()
    assert b.warnings == []

    # 메모리 캐시를 비워도 신선한 디스크 캐시가 있으면 네트워크를 다시 쓰지 않는다
    datasource.clear_memory_cache()
    calls.clear()
    b2 = datasource.load_snapshot(settings)
    assert b2.source_label == "cache"
    assert calls == []


def test_stale_cache_triggers_refetch(tmp_path, sample_dir, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(datasource, "_fetch_bytes", _fake_fetch_factory(sample_dir, calls))
    monkeypatch.setenv("GURUPICK_DATA_SOURCE", "auto")
    monkeypatch.setenv("GURUPICK_OFFLINE", "0")
    settings = config.get_settings()
    datasource.load_snapshot(settings)
    old = time.time() - settings.cache_ttl - 100
    for name in FILES:
        os.utime(settings.cache_dir / name, (old, old))
    datasource.clear_memory_cache()
    calls.clear()
    b = datasource.load_snapshot(settings)
    assert b.source_label == "live"
    assert len(calls) == len(FILES)


def test_refresh_forces_network_even_when_cache_fresh(sample_dir, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(datasource, "_fetch_bytes", _fake_fetch_factory(sample_dir, calls))
    monkeypatch.setenv("GURUPICK_DATA_SOURCE", "auto")
    monkeypatch.setenv("GURUPICK_OFFLINE", "0")
    settings = config.get_settings()
    datasource.load_snapshot(settings)
    calls.clear()
    b = datasource.refresh_snapshot(settings)
    assert b.source_label == "live"
    assert len(calls) == len(FILES)


def test_live_failure_falls_back_to_stale_cache_then_bundled(tmp_path, sample_dir, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(datasource, "_fetch_bytes", _fake_fetch_factory(sample_dir, calls))
    monkeypatch.setenv("GURUPICK_DATA_SOURCE", "live")
    monkeypatch.setenv("GURUPICK_OFFLINE", "0")
    settings = config.get_settings()
    # 1차: 정상 다운로드로 캐시 확보
    b = datasource.load_snapshot(settings)
    assert b.source_label == "live"
    # 오래된 캐시로 만들고, 이번엔 모두 실패
    old = time.time() - 10_000
    for name in FILES:
        os.utime(settings.cache_dir / name, (old, old))
    calls.clear()
    monkeypatch.setattr(datasource, "_fetch_bytes", _fake_fetch_factory(sample_dir, calls, fail=set(FILES)))
    datasource.clear_memory_cache()
    b2 = datasource.load_snapshot(settings)
    assert b2.source_label == "cache-stale"
    assert len(b2.warnings) == len(FILES)
    assert all("live 다운로드 실패" in w for w in b2.warnings)

    # 캐시도 지우면 내장 스냅샷으로 폴백
    for name in FILES:
        (settings.cache_dir / name).unlink()
    datasource.clear_memory_cache()
    b3 = datasource.load_snapshot(settings)
    assert b3.source_label == "bundled"
    assert b3.guru13_by_id["simons"]["id"] == "simons"


def test_partial_live_failure_uses_bundled_for_missing_file(sample_dir, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(datasource, "_fetch_bytes", _fake_fetch_factory(sample_dir, calls, fail={"macro.json"}))
    monkeypatch.setenv("GURUPICK_DATA_SOURCE", "live")
    monkeypatch.setenv("GURUPICK_OFFLINE", "0")
    settings = config.get_settings()
    b = datasource.load_snapshot(settings)
    assert b.origins["gurus_13f.json"] == "live"
    assert b.origins["macro.json"] == "bundled"
    assert "bundled+live" == b.source_label
    assert any("macro.json" in w for w in b.warnings)
    assert b.macro.get("fedFunds")


def test_offline_never_calls_network(sample_dir, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(datasource, "_fetch_bytes", _fake_fetch_factory(sample_dir, calls))
    monkeypatch.setenv("GURUPICK_DATA_SOURCE", "auto")
    monkeypatch.setenv("GURUPICK_OFFLINE", "1")
    settings = config.get_settings()
    b = datasource.load_snapshot(settings)
    assert b.source_label == "bundled"
    assert calls == []

    # network=False 인자도 오프라인으로 본다
    monkeypatch.setenv("GURUPICK_OFFLINE", "0")
    settings2 = config.get_settings()
    b2 = datasource.load_snapshot(settings2, network=False)
    assert b2.source_label == "bundled"
    assert calls == []


def test_corrupt_cache_in_auto_refetches_and_in_offline_falls_back(tmp_path, sample_dir, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(datasource, "_fetch_bytes", _fake_fetch_factory(sample_dir, calls))
    monkeypatch.setenv("GURUPICK_DATA_SOURCE", "auto")
    monkeypatch.setenv("GURUPICK_OFFLINE", "0")
    settings = config.get_settings()
    settings.cache_dir.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        (settings.cache_dir / name).write_text("{broken", encoding="utf-8")
    b = datasource.load_snapshot(settings)
    assert b.origins["gurus_13f.json"] == "live"
    assert b.warnings  # 캐시 읽기 실패 경고

    # 오프라인 + 깨진 캐시 → 내장 스냅샷
    for name in FILES:
        (settings.cache_dir / name).write_text("{broken", encoding="utf-8")
    monkeypatch.setenv("GURUPICK_OFFLINE", "1")
    datasource.clear_memory_cache()
    b2 = datasource.load_snapshot(config.get_settings())
    assert b2.source_label == "bundled"
    assert b2.gurus13f


def test_memory_memo_avoids_reloading(sample_dir, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(datasource, "_fetch_bytes", _fake_fetch_factory(sample_dir, calls))
    monkeypatch.setenv("GURUPICK_DATA_SOURCE", "live")
    monkeypatch.setenv("GURUPICK_OFFLINE", "0")
    settings = config.get_settings()
    b1 = datasource.load_snapshot(settings)
    b2 = datasource.load_snapshot(settings)
    assert b1 is b2
    assert len(calls) == len(FILES)
