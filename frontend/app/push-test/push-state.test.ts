import assert from "node:assert/strict"; // 값이 같은지 확인하는 도구
import { test } from "node:test"; // Node에 들어 있는 테스트 도구
import { decidePushState, isIos, isKakaoTalk } from "./push-state.ts"; // 시험할 함수

// 알림이 켜진 안드로이드. 시험마다 다른 점만 바꾼다
const android = { supported: true, ios: false, installed: false, permission: "granted", subscribed: true } as const;

test("휴대폰에서 읽은 값으로 상태를 정한다", () => {
  assert.equal(decidePushState(android), "on"); // 안드로이드는 설치하지 않아도 된다
  assert.equal(decidePushState({ ...android, subscribed: false }), "off"); // 허용만 하고 신청은 안 했다
  assert.equal(decidePushState({ ...android, permission: "default" }), "off"); // 아직 묻지 않았다
  assert.equal(decidePushState({ ...android, permission: "denied" }), "denied"); // 거절했다
  assert.equal(decidePushState({ ...android, supported: false }), "unsupported"); // 기능이 없다
});

test("아이폰은 홈 화면에서 열어야 켤 수 있다", () => {
  const iphone = { ...android, ios: true }; // 같은 값에 아이폰만 바꾼다
  assert.equal(decidePushState({ ...iphone, supported: false }), "needs-install"); // 사파리로 열었다
  assert.equal(decidePushState({ ...iphone, installed: true }), "on"); // 홈 화면에서 열었다
  assert.equal(decidePushState({ ...iphone, installed: true, supported: false }), "unsupported"); // iOS가 오래됐다
});

test("아이폰과 카카오톡을 알아본다", () => {
  assert.equal(isIos("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", 5), true);
  assert.equal(isIos("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 5), true); // 아이패드
  assert.equal(isIos("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 0), false); // 진짜 맥
  assert.equal(isKakaoTalk("Mozilla/5.0 (Linux; Android 15) KAKAOTALK/25.1.0"), true);
  assert.equal(isKakaoTalk("Mozilla/5.0 (Linux; Android 15) Chrome/140"), false);
});
