import assert from "node:assert/strict"; // 값이 같은지 확인하는 도구
import { test } from "node:test"; // Node에 들어 있는 테스트 도구
import nextConfig from "./next.config.ts"; // 시험할 설정

test("업무 요청과 확인 주소를 서버로 넘긴다", async () => {
  const rules = await nextConfig.rewrites!(); // 넘기는 규칙을 읽는다
  assert.ok(Array.isArray(rules)); // 목록이어야 한다
  assert.deepEqual(
    rules.map((rule) => rule.source), // 받는 주소만 모은다
    ["/api/:path*", "/health"], // 이 두 가지만 넘긴다
  );
});
