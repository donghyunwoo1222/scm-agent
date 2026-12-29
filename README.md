# 소상공인용 모바일 발주 에이전트

직접 사입해 온라인에서 파는 1~5인 셀러에게, 주문할 때가 된 상품을 먼저 제안하고 승인 한 번으로 발주서를 만들어 주는 PWA(홈 화면에 추가하면 앱처럼 열리는 웹)입니다. 아직 만드는 중입니다.

- [제품 정의와 계산 규칙](docs/01-product-definition.md)
- [기존 SCM AX에서 가져올 것](docs/02-reuse-from-scm-ax.md)
- [기술 스택](docs/03-tech-stack.md)
- [휴대폰 알림 시험 순서](docs/05-phone-push-test.md)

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

## 매일 알림

`docker compose up`을 하면 `jobs`가 함께 켜져 5분마다 할 일이 있는지 봅니다. 고른 시간이 된 가게만 다시 계산해 알림을 보냅니다. 아래 표의 `VAPID_PRIVATE_KEY`와 `VAPID_SUBJECT`를 채워야 알림을 보냅니다. 비워 두면 계산만 하고, 화면에 알림 설정이 나오지 않습니다.

- 결과 보기: `docker compose logs jobs`. "계산 1곳, 보냄 1건, 실패 0건"처럼 개수만 나옵니다.
- 지금 한 번 돌리기: `docker compose exec backend python -m app.jobs`. 보낼 시간이 아니거나 오늘 이미 보냈으면 "계산 0곳"이 정상입니다.

## 알림 시험

웹 푸시(앱을 닫아도 휴대폰에 뜨는 알림)가 되는지 보는 화면입니다. 기본은 꺼져 있고, 끄면 주소가 404로 답합니다.

1. 비밀 키를 만듭니다. 나온 글자는 남에게 보여 주지 않습니다.

   ```powershell
   py -3.14 -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

2. `.env.example`을 `.env`로 복사하고 아래 값을 채웁니다. `.env`는 저장소에 올라가지 않습니다.

   | 이름 | 넣을 값 |
   | --- | --- |
   | `APP_ORIGIN` | 브라우저에서 여는 주소. PC에서만 볼 때는 `http://localhost:3010` |
   | `PUSH_TEST_ENABLED` | `true` |
   | `VAPID_PRIVATE_KEY` | 1번에서 만든 키 |
   | `VAPID_SUBJECT` | 푸시 서버가 문제를 알릴 연락처. 예) `mailto:me@example.com` |

3. `docker compose up --build`로 켜고 http://localhost:3010/push-test 를 엽니다. 키나 연락처가 없거나 틀리면 서버가 켜지지 않습니다.
4. 보낸 결과는 `docker compose logs backend`에서 "시험 알림"으로 찾습니다. 구독 주소와 키는 남기지 않습니다.

키를 바꾸면 전에 켠 알림은 오지 않습니다. 화면에서 "알림 다시 켜기"를 누릅니다. 실제 휴대폰에서 시험하는 순서는 [설명서](docs/05-phone-push-test.md)에 있습니다.
