# GuruPick MCP — 공식 MCP Registry 배포 체크리스트

기준 스키마: `https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json` (2026-12-19 확인)
필수 필드: `name`, `description`(100자 이하), `version`. `name` 은 reverse-DNS 네임스페이스 + `/` + 서버 이름.
패키지 항목 필수 필드: `registryType`, `identifier`, `transport`.

Registry 는 **메타데이터만** 저장합니다. 패키지가 먼저 PyPI 에 올라가 있어야 하고, 한 번 등록한 버전은 바꿀 수 없습니다.
공식 Registry 는 `packages` · `remotes` · HTTPS `websiteUrl` 중 하나 이상을 요구합니다(이 저장소는 `packages` 의 PyPI 항목으로 충족).

## 현재 `server.json` (저장소 루트)

| 항목 | 값 | 비고 |
| --- | --- | --- |
| `name` | `io.github.baebae-creator/gurupick-mcp` | GitHub 네임스페이스 — `mcp-publisher login github` 으로 소유 증명 |
| `title` | `GuruPick — SEC 13F, Form 4, 13D & Macro Research` | 48자 |
| `description` | `SEC 13F guru portfolios, Form 4 insider trades, 13D activists and macro research for AI agents.` | 95자 (≤100) |
| `version` | `1.0.0` | `pyproject.toml` · `src/gurupick_mcp/__init__.py` 와 동일 |
| `repository` | `https://github.com/baebae-creator/gurupick-mcp` · `source: github` · `id: 1503216615` | GitHub 저장소 ID |
| `packages[0]` | `registryType: pypi` · `registryBaseUrl: https://pypi.org` · `identifier: gurupick-mcp` · `version: 1.0.0` · `runtimeHint: uvx` · `transport: stdio` | Python ≥ 3.10, 콘솔 스크립트 `gurupick-mcp` |
| `environmentVariables` | `GURUPICK_DATA_SOURCE`, `GURUPICK_OFFLINE`, `GURUPICK_DATA_DIR`, `GURUPICK_CACHE_DIR`, `GURUPICK_CACHE_TTL`, `GURUPICK_RAW_BASE_URL` | 모두 선택 항목, 비밀값 없음 — `.env.example` 과 일치 |
| `remotes` | 없음 | 공개 HTTPS 엔드포인트가 실제로 생길 때만 추가 |

### 뮤즈 T-54 초안에서 바로잡은 점

- `npm` / `npx` 패키지 → **PyPI `gurupick-mcp`** (`uvx gurupick-mcp` 또는 `gurupick-mcp`)
- `SEC_EDGAR_USER_AGENT`(필수) → **없음**. 이 서버는 SEC EDGAR 를 직접 호출하지 않고, 구루픽(`baebae-creator/Guru`)이 매일 만들어 두는 공개 JSON 을 읽습니다.
- `GURUPICK_PRO_API_KEY` · 유료 Pro 도구 6종 · Congress trades → **실제 구현에 없음**. 도구는 10종, 전부 MIT 오픈소스입니다.
- `_meta` 의 `openCore: true` → `openSource: true`, `language: python`, 태그에 `13g`, `mcp-server` 추가(`congress-trades`, `stock-act` 제거).
- `version` `0.1.0` → 실제 패키지 버전 `1.0.0`.

## 배포 전에 남은 일

- [ ] **PyPI 최초 배포** — `gurupick-mcp` 이름은 2026-12-19 기준 비어 있음 확인.
- [ ] **PyPI 소유권 증명 문구 유지** — 공식 Registry 는 PyPI 패키지 README(PyPI 설명)에 `mcp-name: io.github.baebae-creator/gurupick-mcp` 문자열이 있는지로 소유권을 확인합니다. `README.md` 맨 위 HTML 주석 `<!-- mcp-name: io.github.baebae-creator/gurupick-mcp -->` 을 릴리스마다 그대로 유지하세요. (줄바꿈·공백으로 경계가 있어야 하며 문장 끝에 붙이지 않습니다.)
- [ ] 버전을 올릴 때 `pyproject.toml`, `src/gurupick_mcp/__init__.py`, `server.json` 의 `version` 과 `packages[0].version` 을 함께 올립니다.
- [ ] 공개 HTTPS 엔드포인트(Streamable HTTP)를 운영하게 되면 그때만 `remotes` 를 추가합니다. 자리표시자 URL 은 절대 넣지 않습니다.
- [ ] `mcp-publisher validate` 로 스키마 검증.

## 배포 순서

```bash
# 1. PyPI 에 먼저 배포 (README 의 mcp-name 주석이 그대로 설명에 실려야 함)
pip install build twine
python -m build
twine upload dist/*

# 2. mcp-publisher 설치 (GitHub Releases: modelcontextprotocol/registry)
brew install mcp-publisher   # 또는 릴리스 바이너리

# 3. 검증 → GitHub 네임스페이스 로그인 → 게시
cd gurupick-mcp
mcp-publisher validate
mcp-publisher login github
mcp-publisher publish

# 4. 등록 확인
curl "https://registry.modelcontextprotocol.io/v0.1/servers?search=gurupick"
```

GitHub Actions 에서는 job 권한에 `id-token: write` 를 주고, PyPI 배포 뒤 `mcp-publisher login github-oidc` 로 바꿔 쓸 수 있습니다.

## 등록 후

- [ ] Glama · mcp.so · PulseMCP 등 디렉터리는 `docs/LISTING-COPY.md` 문구를 재사용합니다. 공식 Registry 를 자동으로 읽어 가는 곳이 있으니 중복 등록 전에 확인하세요.
- [ ] Smithery: 2026-10-31 부로 프록시·CLI·계정 서비스가 종료되고 smithery.ai 는 Arcade.dev 산하의 공개 디렉터리(검증 서버 목록)로만 남았습니다. 새 제출 절차가 없으니 별도 연락이 오지 않는 한 건너뜁니다.
- [ ] 새 버전마다 `server.json` 버전과 PyPI 패키지 버전을 함께 올려 다시 게시합니다. 오래된 Registry 메타데이터는 클라이언트를 옛 설치로 보냅니다.
