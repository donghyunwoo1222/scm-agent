import { Noto_Sans_KR } from "next/font/google"; // 시안의 한글 글꼴

// 모든 화면과, 바깥 틀이 멈췄을 때의 오류 화면이 함께 쓴다
export const notoSansKr = Noto_Sans_KR({ // 본문, 보조 글, 제목에 쓰는 세 가지 굵기
  subsets: ["latin"], // 영문도 같은 글꼴로 표시한다
  weight: ["400", "500", "700"], // 시안에서 쓰는 굵기만 받는다
  variable: "--font-noto-sans-kr", // 공통 글꼴에서 사용한다
  display: "swap", // 글꼴을 받는 동안에도 글을 보여 준다
});
