import assert from "node:assert/strict"; // 값이 같은지 확인하는 도구
import { test } from "node:test"; // Node에 들어 있는 테스트 도구
import { hourText } from "./format.ts"; // 시각을 말로
import { isTimeToAsk } from "./push.ts"; // 시험할 함수

type Asked = Parameters<typeof isTimeToAsk>; // 넣는 값의 모양
const unasked = { public_key: "키", on: null, hour: 9, devices: 0 }; // 아직 안 물은 사람
const calm = { arriving: [], waiting: [], groups: [], count: { total: 1, counted: 1, next: [] } }; // 센 상품이 있고 주문할 것이 없는 날
const ask = (notify: Partial<Asked[0]>, day: object) => isTimeToAsk({ ...unasked, ...notify }, { ...calm, ...day } as Asked[1]);

test("첫 주문을 마쳤거나 주문할 것이 없는 날에 한 번 묻는다", () => {
  assert.equal(ask({}, {}), true);
  assert.equal(ask({}, { arriving: [{}], groups: [{}] }), true); // 오는 물건이 있으면 첫 주문을 마친 것이다
  assert.equal(ask({}, { groups: [{}] }), false); // 주문할 것이 있으면 주문이 먼저다
  assert.equal(ask({}, { waiting: [{}] }), false); // 만든 글을 아직 안 보냈다
  assert.equal(ask({}, { count: { total: 1, counted: 0, next: [] } }), false); // 아직 하나도 안 셌다
});

test("이미 답했거나 서버에 키가 없으면 묻지 않는다", () => {
  assert.equal(ask({ on: false }, {}), false);
  assert.equal(ask({ on: true }, {}), false);
  assert.equal(ask({ public_key: null }, {}), false);
});

test("시각을 말로 바꾼다", () => {
  assert.deepEqual([7, 10, 11, 12, 13, 18, 20].map((h) => hourText(h).join(" ")), ["아침 7시", "아침 10시", "오전 11시", "낮 12시", "오후 1시", "저녁 6시", "저녁 8시"]);
});
