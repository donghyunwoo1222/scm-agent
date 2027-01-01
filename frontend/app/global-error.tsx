"use client"; // 오류 화면은 브라우저에서 돈다

import ErrorPage from "./error"; // 같은 안내
import { notoSansKr } from "./font"; // 한글 글꼴
import "./globals.css"; // 바깥 틀이 없어서 색과 글자를 여기서도 부른다

// PC의 메뉴와 목록처럼 모든 화면을 감싸는 틀에서 오류가 났을 때. 틀을 대신하므로 html부터 적는다
export default function GlobalError({ reset }: { reset: () => void }) {
  return (
    <html lang="ko" className={notoSansKr.variable}>
      <body>
        {/* 탭 이름과 화면 너비 정보도 바깥 틀과 함께 사라져서 다시 적는다. 너비가 없으면 휴대폰에서 글이 작아진다 */}
        <title>발주 에이전트</title>
        <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
        <ErrorPage reset={reset} />
      </body>
    </html>
  );
}
