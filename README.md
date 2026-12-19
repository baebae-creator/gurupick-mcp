# gurupick-mcp — 구루픽(GuruPick) 공시·매크로 리서치 MCP 서버

<!-- mcp-name: io.github.baebae-creator/gurupick-mcp -->

SEC **13F**(구루 헤지펀드 보유종목·비중·이동·겹침·예상 평단가), **Form 4**(내부자 매매),
**FRESH 13D**(행동주의 공시), **매크로 펄스**를 MCP 도구로 노출합니다.
구루픽 앱(`baebae-creator/Guru`)이 매일 만들어 두는 공개 JSON을 그대로 읽습니다.

- API 키 필요 없음 — 공개 SEC EDGAR·공개 지표(FRED·연준)에서 만든 데이터
- 오프라인에서도 100% 동작 — 패키지 내장 스냅샷(`sample_data/`)으로 폴백
- stdio(기본) + 원격 HTTP(SSE / Streamable HTTP, Bearer 인증, `/healthz`)

---

## 빠른 시작

```bash
cd gurupick-mcp
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

gurupick-mcp --check        # 기동·도구 등록·데이터 스냅샷 스모크 테스트(JSON, exit 0)
gurupick-mcp --list-tools   # 등록된 도구 이름
gurupick-mcp                # MCP stdio 서버 (기본)
pytest                      # 단위·통합 테스트
```

`--check` 는 네트워크를 쓰지 않습니다(신선한 캐시 → 오래된 캐시 → 내장 스냅샷).

### MCP 클라이언트 연결 (stdio)

`claude_desktop_config.json` · `~/.cursor/mcp.json` · Claude Code `.mcp.json`:

```json
{
  "mcpServers": {
    "gurupick": {
      "command": "gurupick-mcp",
      "args": [],
      "env": {
        "GURUPICK_DATA_SOURCE": "auto",
        "GURUPICK_OFFLINE": "0"
      }
    }
  }
}
```

설치 없이 소스로 바로 실행하려면:

```json
{
  "mcpServers": {
    "gurupick": {
      "command": "python3",
      "args": ["-m", "gurupick_mcp.server"],
      "env": { "PYTHONPATH": "/path/to/gurupick-mcp/src" }
    }
  }
}
```

### 원격 HTTP 모드

```bash
gurupick-mcp --transport streamable-http --host 0.0.0.0 --port 8000   # 엔드포인트 /mcp
gurupick-mcp --transport sse --host 0.0.0.0 --port 8000               # 엔드포인트 /sse
```

- `GURUPICK_AUTH_TOKEN` 이 있으면 `/healthz` 를 제외한 모든 요청에 `Authorization: Bearer <토큰>` 이 필요합니다.
- `GET /healthz` → 서버·데이터 스냅샷 상태 JSON(인증 없음).
- 공인 IP에 열기 전에 토큰을 설정하고, 필요하면 `GURUPICK_ALLOWED_HOSTS` 로 Host 를 제한하세요.

---

## MCP Registry · PyPI

공식 [Model Context Protocol Registry](https://registry.modelcontextprotocol.io) 메타데이터 `server.json` 이 저장소 루트에 있습니다.

- 레지스트리 이름: `io.github.baebae-creator/gurupick-mcp`
- 패키지: PyPI `gurupick-mcp` 1.0.0 (Python ≥ 3.10, 콘솔 스크립트 `gurupick-mcp`)
- 전송: `stdio` (`uvx gurupick-mcp` 또는 `gurupick-mcp`) — 환경변수는 모두 선택 사항이고 API 키가 필요 없습니다.

PyPI 배포 후에는 `uvx` 로 바로 연결할 수 있습니다:

```json
{
  "mcpServers": {
    "gurupick": {
      "command": "uvx",
      "args": ["gurupick-mcp"],
      "env": {
        "GURUPICK_DATA_SOURCE": "auto",
        "GURUPICK_OFFLINE": "0"
      }
    }
  }
}
```

> **현재 상태 (2026-12-19):** PyPI 배포 전입니다. 배포 전까지는 위 "빠른 시작"의 소스 설치(`pip install -e ".[dev]"`)로 실행하세요. 배포·Registry 등록 절차는 [`docs/PUBLISHING.md`](docs/PUBLISHING.md), 디렉터리용 소개 문구는 [`docs/LISTING-COPY.md`](docs/LISTING-COPY.md)에 정리해 두었습니다.

---

## MCP 도구 (10종)

| 도구 | 하는 일 | 주요 파라미터 |
|---|---|---|
| `list_gurus` | 구루 목록(13F 펀드 83 + Form 4 내부자 40) — 순위·수익률·자산·이름 검색 | `query`, `sort`(rank/cagr/totalValue/return13f/positions/name), `limit`, `kind`(all/13f/form4) |
| `get_guru_portfolio` | 구루의 최신 13F 보유종목·비중·예상 평단가·프리미엄·전량 매도 목록 (Form 4 인물이면 지분·거래) | `guru_id`(id/이름/펀드명), `limit`, `sort`(weight/value/change/estAvg/premium), `change`, `ticker`, `include_sold_out` |
| `get_guru_moves` | 신규 매수(new)·비중 확대(increase)·축소(decrease)·전량 매도(sold_out) — 구루별 또는 시장 리더보드 | `guru_id`(선택), `move_type`(all/new/increase/decrease/sold_out/buy), `limit`, `sort`(value/delta) |
| `search_ticker_gurus` | 특정 종목을 보유한 구루 목록·겹침(Overlap) 순위·가액 가중 예상 평단가·내부자 요약·13D 공시 | `query`(티커/CUSIP/한글 이름/발행사명), `limit`, `include_insiders`, `include_filings`, `insider_days` |
| `get_insider_trades` | Form 4 내부자 매매 필터 — 장내 매수(P)·매도(S)·보상·세금·증여·옵션·처분 | `ticker`, `guru_id`, `side`, `days`, `limit`, `include_derivative` |
| `get_activist_filings` | FRESH 13D 행동주의(SC 13D/13D/A) 공시 피드 — 지분율·취득 사유·원문 링크 | `stance`(activist/passive/all), `days`, `ticker`, `guru_id`, `limit` |
| `get_macro_pulse` | 연방기금 목표금리·미국 CPI·2년물 금리·FOMC 일정·실질 정책금리 요약 | `include_fomc`, `fomc_limit` |
| `screen_conviction_picks` | 복수 구루 중복 보유 + 내부자 장내 매수 결합 스크리닝(점수·근거 포함) | `min_gurus`, `require_insider_buy`, `insider_days`, `change`(buy/new/any), `limit` |
| `get_data_status` | 데이터 출처(local/live/cache/cache-stale/bundled)·기준일·건수·경고 | — |
| `refresh_data` | 데이터 강제 재적재(auto/live 면 GitHub raw 재다운로드) | — |

모든 도구는 JSON 문자열을 돌려주며, 실패 시에도 예외 대신 `{"ok": false, "error": ..., "message": ...}` 를 돌려줍니다.

### 용어·계산

- **estimate average price (estAvg)** — 최근 6분기 13F 보고 가액 ÷ 주식수로 추정한 예상 평균 매입단가(분할 보정, **추정치**). `premiumPct` = 현재가 ÷ 예상 평단가 − 1(%).
- **가액 가중 예상 평단가** (`weightedEstAvg`) — 종목을 보유한 구루들의 `estAvg` 를 보유 금액 비중으로 가중 평균.
- **change** — `new`(신규) · `increase`(비중 확대) · `decrease`(축소) · `unchanged`(유지), `sold_out` 은 전량 매도(직전 분기 보유 → 이번 분기 0).
- **sharesDeltaPct** — 직전 분기 대비 주식수 변화율(%).
- **Overlap** — 여러 구루가 함께 보유한 종목(상위 60종목). `search_ticker_gurus.overlap.rank` 가 겹침 순위.
- **Form 4 category** — `buy`=장내 매수(P), `sell`=장내 매도(S), `award`(보상), `tax`(세금 원천징수), `gift`(증여), `option`(옵션 행사·전환), `disposal`(처분).
- **컨빅션 점수** — `buyerCount×2 + newBuyerCount×3 + min(holderCount,50)×1 + insiderBonus`. 내부자 장내 매수가 있으면 `insiderBonus = 8 + min(매수금액/$1M, 20)×0.5`.
- 모든 기간 필터(`days`)는 오늘 날짜가 아니라 **데이터의 최신 기준일**(`asOf` — 13F 보고일·Form 4 최신 거래일·13D 최신 공시일)에서 거슬러 계산합니다. 오프라인 스냅샷에서도 결과가 일정합니다.

---

## 데이터 소스·로딩 순서

`GURUPICK_DATA_SOURCE=auto` 기본:

1. `GURUPICK_DATA_DIR` — Guru 저장소를 클론했다면 그 `app/src/data` 폴더
2. `GURUPICK_CACHE_DIR` 의 **신선한 캐시** (`GURUPICK_CACHE_TTL`, 기본 6시간)
3. **GitHub raw 다운로드** — `GURUPICK_RAW_BASE_URL`(기본 `https://raw.githubusercontent.com/baebae-creator/Guru/main/app/src/data`)에서 파일별로 받아 검증 후 원자적으로 캐시 저장
4. 오래된 캐시(cache-stale)
5. 패키지 내장 **스냅샷**(`src/gurupick_mcp/sample_data/`) — 오프라인·테스트에서도 100% 동작

파일 4종:

| 파일 | 내용 |
|---|---|
| `gurus_13f.json` | 13F 구루 83명(보유종목 30개·6분기 비중 추이·예상 평단가·수익률·히스토리), `consensus`, `overlap`, `stocks`(종목별 보유 구루 700), `fresh13d`(13D/13G 80) |
| `form4_gurus.json` | Form 4 내부자 40명(창업자·CEO·이사)의 지분과 거래 378건 |
| `macro.json` | 연방기금 목표금리, CPI, 미국 2년물 금리, FOMC 일정 |
| `koSymbols.json` | 종목 티커 ↔ 한글·영문 이름·섹터(174) |

내장 스냅샷은 Guru 저장소의 공개 데이터(생성 시각은 `get_data_status` 의 `generatedAt`)를 그대로 담은 것입니다.
어떤 단계가 실패해도 다음 단계로 폴백하고, 경고는 응답의 `dataSource`·`warnings` 에 남습니다.

### 환경변수

전체 목록과 설명은 `.env.example` 참고. 자주 쓰는 것:

| 변수 | 기본값 | 설명 |
|---|---|---|
| `GURUPICK_DATA_SOURCE` | `auto` | `auto` / `live` / `bundled` / `local` |
| `GURUPICK_DATA_DIR` | (없음) | 로컬 데이터 폴더(최우선) |
| `GURUPICK_CACHE_DIR` | `~/.cache/gurupick-mcp` | 다운로드 캐시 폴더 |
| `GURUPICK_CACHE_TTL` | `21600` | 캐시 신선도(초) |
| `GURUPICK_OFFLINE` | `0` | `1` 이면 네트워크 금지 |
| `GURUPICK_RAW_BASE_URL` | Guru raw 주소 | live 원본 주소 |
| `GURUPICK_TRANSPORT` | `stdio` | `stdio` / `sse` / `streamable-http` |
| `GURUPICK_HOST` / `GURUPICK_PORT` | `127.0.0.1` / `8000` | 원격 바인딩 |
| `GURUPICK_AUTH_TOKEN` | (없음) | 원격 Bearer 인증 토큰 |

`.env` 탐색 순서: `GURUPICK_ENV_FILE` → 현재 폴더 `.env` → 프로젝트 루트 `.env` (프로세스 환경변수가 항상 우선).

---

## 테스트

```bash
pytest -q
```

- `tests/test_config_datasource.py` — 설정·.env 파서, bundled/local/live/cache/stale/오프라인 폴백 (네트워크 없이 `_fetch_bytes` 모킹)
- `tests/test_gurus.py` — `list_gurus`, `get_guru_portfolio` (정렬·필터·Form 4 인물·13F-NT 안내)
- `tests/test_moves.py` — `get_guru_moves` (구루별·시장 리더보드·전량 매도)
- `tests/test_ticker_search.py` — `search_ticker_gurus` (티커·한글명·CUSIP·겹침·예상 평단가·내부자·13D)
- `tests/test_insider.py` — `get_insider_trades` (매수/매도·기간·거래코드·파생 포함)
- `tests/test_activists.py` — `get_activist_filings` (13D/13G·기간·티커·구루)
- `tests/test_macro.py` — `get_macro_pulse`
- `tests/test_conviction.py` — `screen_conviction_picks` (점수 공식·내부자 보너스·필터)
- `tests/test_server.py` — MCP 등록·도구 호출·`--check`·`--list-tools` (서브프로세스)
- `tests/test_remote_server.py` — transport 설정·`/healthz`·Bearer 인증·SSE/Streamable HTTP·실제 HTTP 기동

---

## 구성

```
gurupick-mcp/
├── pyproject.toml
├── server.json         # 공식 MCP Registry 메타데이터 (PyPI 패키지 기준)
├── .env.example
├── docs/
│   ├── PUBLISHING.md   # Registry 배포 체크리스트
│   └── LISTING-COPY.md # 디렉터리용 소개 문구
├── src/gurupick_mcp/
│   ├── server.py       # MCP 서버(도구 등록)·--check·main
│   ├── analytics.py    # 포트폴리오·이동·겹침·내부자·13D·매크로·스크리닝 로직
│   ├── datasource.py   # 데이터 로더(local/cache/live/stale/bundled) + 상태 요약
│   ├── remote.py       # 원격 HTTP(SSE/Streamable)·Bearer 인증·/healthz
│   ├── config.py       # .env·환경변수 설정
│   ├── util.py         # KST 시간·JSON·금액 라벨
│   └── sample_data/    # 내장 스냅샷 (Guru 공개 데이터)
└── tests/              # pytest
```

## 주의

- 모든 수치는 공개 공시 기반이며 **투자 조언이 아닙니다**. 예상 평단가·프리미엄은 추정치입니다.
- 13F 는 분기말 기준·최대 45일 지연 공시이며, 구루픽 데이터는 펀드당 상위 30종목과 상위 60개 겹침 종목만 담습니다.
- Form 4 의 `award`·`tax`·`gift`·`option` 은 시장에서 사고판 것이 아닙니다. `buy`(P)·`sell`(S)만 장내 매매입니다.
- 데이터 출처·기준일·경고는 `get_data_status` 또는 `--check` 출력의 `dataset` 을 확인하세요.

MIT License.
