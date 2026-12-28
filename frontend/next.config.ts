import type { NextConfig } from "next"; // 설정의 모양

// 서버 주소. 화면을 만들 때(build) 굳는다. 적지 않으면 내 컴퓨터의 서버를 쓴다
const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8011";

const nextConfig: NextConfig = {
  output: "standalone", // 실행에 필요한 파일만 모아 이미지를 작게 만든다
  poweredByHeader: false, // 어떤 도구로 만들었는지 알리지 않는다
  async rewrites() {
    // 화면과 서버를 한 주소로 보이게 한다. 그래야 로그인 쿠키가 따로 설정 없이 오간다
    return [
      { source: "/api/:path*", destination: `${backendUrl}/api/:path*` }, // 업무 요청
      { source: "/health", destination: `${backendUrl}/health` }, // 살아 있는지 확인
    ];
  },
  async headers() {
    // 모든 화면에 붙이는 기본 보안 표시
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" }, // 파일 종류를 멋대로 추측하지 않게 한다
          { key: "X-Frame-Options", value: "DENY" }, // 다른 사이트가 우리 화면을 몰래 끼워 넣지 못하게 한다
          { key: "Referrer-Policy", value: "same-origin" }, // 다른 사이트에 보던 주소를 알리지 않는다
        ],
      },
    ];
  },
};

export default nextConfig; // Next.js가 이 설정을 읽는다
