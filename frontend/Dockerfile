# 화면 이미지: 1단계에서 만들고 2단계에는 실행할 파일만 옮긴다
FROM node:24-alpine AS build
WORKDIR /app
# 라이브러리 목록부터 복사한다. 코드만 바뀌면 설치를 건너뛰어 빠르다
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# 서버 주소는 이때 굳는다. 실행할 때 환경 변수를 바꿔도 소용없다
ARG BACKEND_URL
# true로 주면 로그인 화면에 시험용 버튼이 보인다. 배포에서는 주지 않는다
ARG NEXT_PUBLIC_DEV_LOGIN
ENV BACKEND_URL=$BACKEND_URL NEXT_PUBLIC_DEV_LOGIN=$NEXT_PUBLIC_DEV_LOGIN NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:24-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
# 실행에 필요한 파일만 옮긴다
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
# 관리자가 아닌 사용자로 실행한다
USER node
CMD ["node", "server.js"]
