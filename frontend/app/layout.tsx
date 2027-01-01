import type { Metadata, Viewport } from "next"; // 화면 정보의 모양
import { Noto_Sans_KR } from "next/font/google"; // 시안의 한글 글꼴
import { Wide } from "../components/Wide"; // PC에서 메뉴와 목록을 두는 틀
import "./globals.css"; // 모든 화면에 쓰는 색과 글자

const notoSansKr = Noto_Sans_KR({ // 본문, 보조 글, 제목에 쓰는 세 가지 굵기
  subsets: ["latin"], // 영문도 같은 글꼴로 표시한다
  weight: ["400", "500", "700"], // 시안에서 쓰는 굵기만 받는다
  variable: "--font-noto-sans-kr", // 공통 글꼴에서 사용한다
  display: "swap", // 글꼴을 받는 동안에도 글을 보여 준다
});

export const metadata: Metadata = {
  title: "발주 에이전트", // 브라우저 탭 이름 (앱 이름은 아직 정하지 않았다)
  description: "주문할 때가 된 상품을 먼저 알려 드려요", // 한 줄 설명
  icons: { apple: "/apple-icon.png" }, // 아이폰 홈 화면 아이콘
};

export const viewport: Viewport = {
  width: "device-width", // 휴대폰 너비에 맞춘다
  initialScale: 1, // 처음 크기. 확대는 막지 않는다
  viewportFit: "cover", // 휴대폰 둥근 모서리까지 채운다
  interactiveWidget: "resizes-content", // 안드로이드에서 자판이 뜨면 아래 버튼이 자판 위로 올라온다
  themeColor: "#ffffff", // 휴대폰 윗줄 색
};

// 모든 화면을 감싸는 틀
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // 화면 읽기 프로그램이 한국어로 읽게 한다
    <html lang="ko" className={notoSansKr.variable}>
      {/* 화면마다 다른 내용이 들어가는 곳 */}
      <body>
        <Wide>{children}</Wide>
      </body>
    </html>
  );
}
