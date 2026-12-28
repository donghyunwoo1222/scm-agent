import assert from "node:assert/strict"; // 값이 같은지 확인하는 도구
import { readFileSync } from "node:fs"; // 파일을 읽는 도구
import { test } from "node:test"; // Node에 들어 있는 테스트 도구
import { runInNewContext } from "node:vm"; // 따로 떨어진 곳에서 코드를 돌리는 도구

type Handler = (event: object) => void; // 일이 생겼을 때 불리는 함수

// 브라우저인 척하며 서비스 워커를 돌리고, 무엇을 했는지 모은다
function load(openWindows: { focus: () => void }[] = []) {
  const handlers: Record<string, Handler> = {}; // 서비스 워커가 맡겨 둔 함수들
  const shown: { title: string; body: string }[] = []; // 띄운 알림
  const opened: string[] = []; // 새로 연 화면
  const self = {
    addEventListener: (name: string, handler: Handler) => (handlers[name] = handler),
    registration: {
      showNotification: (title: string, options: { body: string }) => shown.push({ title, body: options.body }),
    },
    clients: { matchAll: async () => openWindows, openWindow: (url: string) => opened.push(url) },
  };
  runInNewContext(readFileSync("public/sw.js", "utf8"), { self }); // 진짜 파일을 그대로 시험한다
  return { handlers, shown, opened };
}

// 알림 하나를 받게 하고 화면에 뜬 글을 돌려준다
function receive(data: unknown) {
  const { handlers, shown } = load();
  handlers.push({ data, waitUntil: () => {} });
  return shown;
}

const basic = [{ title: "발주 에이전트", body: "앱을 열어 확인해 주세요" }]; // 기본 문구

test("서버가 보낸 제목과 내용을 보여 준다", () => {
  assert.deepEqual(receive({ json: () => ({ title: "제목", body: "내용" }) }), [{ title: "제목", body: "내용" }]);
});

test("내용이 비었거나 깨져도 기본 문구를 보여 준다", () => {
  assert.deepEqual(receive(null), basic); // 내용이 없는 알림
  assert.deepEqual(receive({ json: () => JSON.parse("{깨짐") }), basic); // 풀 수 없는 내용
  assert.deepEqual(receive({ json: () => null }), basic); // 빈 값
  assert.deepEqual(receive({ json: () => ({ title: 1, body: " " }) }), basic); // 글자가 아니거나 빈칸
});

// 알림을 누르고 끝날 때까지 기다린다
async function click(openWindows: { focus: () => void }[]) {
  const { handlers, opened } = load(openWindows);
  let closed = false; // 알림을 치웠는지
  let done: unknown; // 끝날 때까지 기다릴 일
  handlers.notificationclick({ notification: { close: () => (closed = true) }, waitUntil: (work: unknown) => (done = work) });
  await done;
  assert.ok(closed);
  return opened;
}

test("알림을 누르면 열린 앱을 앞으로 가져오고, 없으면 새로 연다", async () => {
  let focused = 0; // 앞으로 가져온 횟수
  assert.deepEqual(await click([{ focus: () => focused++ }]), []); // 이미 열려 있으면 새로 열지 않는다
  assert.equal(focused, 1);
  assert.deepEqual(await click([]), ["/"]); // 닫혀 있으면 첫 화면을 연다
});

test("보낸 뒤 확인을 고치던 중이면 앞으로만 가져온다", async () => {
  const went: string[] = []; // 한 일의 순서
  await click([{ url: "http://a/orders/12/check", focus: () => went.push("앞으로"), navigate: async (url: string) => went.push(url) } as { focus: () => void }]);
  assert.deepEqual(went, ["앞으로"]);
});

test("알림을 누르면 열린 화면을 오늘 화면으로 옮긴다", async () => {
  const went: string[] = []; // 한 일의 순서
  const open = { focus: () => went.push("앞으로"), navigate: async (url: string) => went.push(url) }; // 열려 있는 화면
  assert.deepEqual(await click([open]), []); // 새로 열지 않는다
  assert.deepEqual(went, ["앞으로", "/"]);
});
