# 서버 이미지: 파이썬 위에 라이브러리를 깔고 FastAPI를 띄운다
FROM python:3.14-slim
# 기록이 쌓이지 않고 바로 보이게 한다
ENV PYTHONUNBUFFERED=1
# 이 폴더에서 일한다
WORKDIR /app
# 라이브러리 목록부터 복사한다. 코드만 바뀌면 설치를 건너뛰어 빠르다
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# 나머지 코드를 복사한다
COPY . .
# 앱이 뚫려도 피해가 작게 관리자가 아닌 사용자로 실행한다
RUN useradd --system --no-create-home app
USER app
# 표를 최신으로 맞춘 뒤 서버를 켠다. 접속 기록에는 카카오 로그인 코드가 남아서 끈다
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --no-proxy-headers --no-access-log --host 0.0.0.0 --port 8000"]
