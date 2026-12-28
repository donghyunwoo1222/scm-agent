import type { MetadataRoute } from "next"; // 앱 정보의 모양

// 홈 화면에 추가했을 때 쓰는 앱 정보
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "발주 에이전트", // 설치할 때 보이는 이름
    short_name: "발주 에이전트", // 아이콘 아래 이름
    lang: "ko", // 한국어 앱
    start_url: "/", // 아이콘을 누르면 여는 화면
    display: "standalone", // 주소창 없이 앱처럼 연다. 아이폰은 이래야 알림이 된다
    background_color: "#ffffff", // 여는 동안 보이는 바탕
    theme_color: "#ffffff", // 휴대폰 윗줄 색
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png" }, // 홈 화면
      { src: "/icon-512.png", sizes: "512x512", type: "image/png" }, // 여는 화면
    ],
  };
}
