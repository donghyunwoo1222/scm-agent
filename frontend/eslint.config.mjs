import { defineConfig, globalIgnores } from "eslint/config"; // 검사 설정을 만드는 도구
import nextVitals from "eslint-config-next/core-web-vitals"; // Next.js가 권하는 규칙
import nextTs from "eslint-config-next/typescript"; // TypeScript 규칙

export default defineConfig([
  ...nextVitals, // 화면 성능과 접근성 규칙을 켠다
  ...nextTs, // 타입 실수 규칙을 켠다
  globalIgnores([".next/**", "next-env.d.ts"]), // 저절로 만들어진 파일은 보지 않는다
]);
