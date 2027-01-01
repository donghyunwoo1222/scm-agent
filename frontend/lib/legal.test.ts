import assert from "node:assert/strict"; // 값이 같은지 확인하는 도구
import { test } from "node:test"; // Node에 들어 있는 테스트 도구
import { blocks } from "./legal.ts"; // 시험할 함수

test("글을 제목, 문단, 목록, 표로 나눈다", () => {
  const text = "## 1. 제목\n\n문단\n이어서\n\n- 하나\n- 둘\n\n| 정보 | 기간 |\n| --- | --- |\n| 가 | 30일 |";
  assert.deepEqual(blocks(text), [
    { kind: "title", text: "1. 제목" },
    { kind: "text", text: "문단 이어서" },
    { kind: "list", items: ["하나", "둘"] },
    { kind: "table", head: ["정보", "기간"], rows: [["가", "30일"]] },
  ]);
});
