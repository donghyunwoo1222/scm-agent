# 소상공인용 모바일 발주 에이전트

직접 사입해 온라인에서 파는 1~5인 셀러에게, 주문할 때가 된 상품을 먼저 제안하고 승인 한 번으로 발주서를 만들어 주는 PWA(홈 화면에 추가하면 앱처럼 열리는 웹)입니다. 아직 만드는 중입니다.

- [제품 정의와 계산 규칙](docs/01-product-definition.md)
- [기존 SCM AX에서 가져올 것](docs/02-reuse-from-scm-ax.md)
- [기술 스택](docs/03-tech-stack.md)

## 켜기

[Docker](https://www.docker.com/)가 켜져 있어야 합니다. 저장소를 내려받은 폴더에서 실행합니다.

```powershell
docker compose up --build
```

- 화면: http://localhost:3010
- 서버와 DB가 살아 있는지: http://localhost:3010/health (`{"status":"ok"}`가 나오면 정상)
- API 설명: http://localhost:8011/docs

끌 때는 `Ctrl+C`를 누르거나 아래 명령을 씁니다. 자료는 남습니다.

```powershell
docker compose down
```

## 테스트

처음 한 번만 준비합니다. Python 3.14와 Node.js 24가 필요합니다.

```powershell
docker compose up -d db
cd backend
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
cd ..\frontend
npm ci
```

서버 테스트는 `backend` 폴더에서 돌립니다. 자료가 섞이지 않게 `scm_agent_test`라는 DB를 따로 만들어 씁니다.

```powershell
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m pytest
```

화면 검사는 `frontend` 폴더에서 돌립니다.

```powershell
npm run lint
npm run typecheck
npm test
npm run build
```

코드를 올리면 GitHub Actions가 같은 검사를 돌립니다.
