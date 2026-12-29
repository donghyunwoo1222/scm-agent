import { decidePushState, isIos, isKakaoTalk, type PushState } from "../app/push-test/push-state.ts"; // 상태를 정하는 규칙
import { send } from "./api.ts"; // 서버에 보내기
import type { Me, Today } from "./types.ts"; // 서버가 주는 값의 모양

// 이 기기의 알림(웹 푸시)을 다룬다. 알림 화면, 오늘 화면, 알림 시험이 함께 쓴다

const SYNCED = "push-synced"; // 마지막으로 서버에 맞춘 계정과 날짜
const ASKED = "push-asked"; // 이 기기에서 이미 물어본 계정

// 기다리지 않고 바로 알 수 있는 것
function readPhone() {
  const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window; // 알림 기능이 있는지
  return {
    supported,
    ios: isIos(navigator.userAgent, navigator.maxTouchPoints),
    installed: window.matchMedia("(display-mode: standalone)").matches, // 홈 화면 아이콘으로 열었는지
    permission: supported ? Notification.permission : ("default" as const),
  };
}

// 휴대폰에서 지금 상태를 읽는다. 알림을 허용할지 묻지는 않는다
export async function readPushState(): Promise<PushState> {
  const phone = readPhone();
  // 알림을 맡을 서비스 워커를 등록하고, 이미 신청해 둔 것이 있는지 본다
  const worker = phone.supported ? await navigator.serviceWorker.register("/sw.js") : null;
  return decidePushState({ ...phone, subscribed: !!(await worker?.pushManager.getSubscription()) });
}

// 이 기기에서 켤 수 없을 때의 말. 켤 수 있으면 비어 있다
export function cannotText(state: PushState, userAgent: string, ios: boolean): { title: string; sub: string } | undefined {
  if (isKakaoTalk(userAgent)) return { title: "사파리나 크롬에서\n열어 주세요", sub: "카카오톡 안에서는 알림을 켤 수 없어요" };
  if (state === "needs-install") return { title: "홈 화면에\n먼저 넣어 주세요", sub: "아이폰은 홈 화면에 넣은 앱만 알림을 받아요" };
  if (state === "denied") return { title: "설정에서\n알림을 허용해 주세요", sub: "휴대폰이나 브라우저 설정에서 허용한 뒤 이 화면을 다시 열어 주세요" };
  if (state !== "unsupported") return undefined;
  if (ios) return { title: "아이폰을 업데이트하면\n알림을 받을 수 있어요", sub: "iOS 16.4부터 돼요" }; // 홈 화면에 넣었는데도 기능이 없다
  return { title: "이 브라우저에서는\n알림을 받을 수 없어요", sub: "휴대폰의 크롬이나 사파리에서 열어 주세요" };
}

// 알림을 받을 곳을 새로 만든다. 허용을 받은 뒤에 부른다
export async function subscribe(publicKey: string): Promise<PushSubscription> {
  localStorage.removeItem(SYNCED); // 서버에 알리기 전에 끊기면 켜진 것으로 보지 않는다
  const worker = await navigator.serviceWorker.ready; // 서비스 워커가 준비될 때까지 기다린다
  await (await worker.pushManager.getSubscription())?.unsubscribe(); // 서버 키가 바뀌었을 수 있어 새로 만든다
  return worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: publicKey });
}

// 이 기기에 만들어 둔 구독. 없거나 알림을 못 쓰는 브라우저면 비어 있다
async function current(): Promise<PushSubscription | null | undefined> {
  return (await navigator.serviceWorker?.getRegistration())?.pushManager?.getSubscription();
}

// 로그아웃할 때 이 기기의 구독을 끊는다
export async function dropPush(): Promise<void> {
  localStorage.removeItem(SYNCED); // 같은 날 다시 로그인해도 새 로그인에 맞춘다
  await (await current())?.unsubscribe();
}

// 이 기기의 구독을 지금 로그인에 맞춘다. 하루 한 번이면 된다. 보냈으면 true
export async function syncPush({ account_key, today }: Me): Promise<boolean> {
  if (localStorage.getItem(SYNCED) === `${account_key} ${today}`) return false; // 계정이 바뀌면 같은 날에도 다시 맞춘다
  const mine = await current();
  if (!mine) return false;
  await registerPush({ account_key, today }, mine);
  return true;
}

// 이 기기를 서버에 등록하고, 등록했다고 적어 둔다
export async function registerPush({ account_key, today }: Pick<Me, "account_key" | "today">, mine: PushSubscription): Promise<void> {
  await send("PUT", "/api/push", mine.toJSON());
  localStorage.setItem(SYNCED, `${account_key} ${today}`);
}

// 이 기기를 서버에 등록한 적이 있는지
export const isRegistered = (account: string) => !!localStorage.getItem(SYNCED)?.startsWith(`${account} `);

// 첫 주문을 마쳤거나, 센 상품이 있는데 주문할 것이 없는 날에 묻는다. 글만 만들고 아직 안 보냈으면 기다린다
export function isTimeToAsk({ public_key, on }: Me["notify"], { arriving, waiting, count, groups }: Pick<Today, "arriving" | "waiting" | "count" | "groups">): boolean {
  if (!public_key || on !== null || waiting.length) return false; // 서버에 키가 없거나, 이미 답했거나, 주문하는 중이다
  return arriving.length > 0 || (count.counted > 0 && !groups.length);
}

// 이 기기에서 물어도 되는지. 된다고 답하는 것은 계정마다 한 번뿐이다
export async function askOnce(account: string): Promise<boolean> {
  if (localStorage.getItem(ASKED) === account || isKakaoTalk(navigator.userAgent)) return false; // 카카오톡 안에서는 켤 수 없다
  const state = decidePushState({ ...readPhone(), subscribed: false }); // 오늘 화면이 기다리지 않게 바로 알 수 있는 것만 본다
  if (state === "unsupported" || state === "denied") return false;
  localStorage.setItem(ASKED, account); // 답하지 않고 닫아도 다시 옮기지 않는다
  return true;
}

// 주문을 되돌렸으면 다음에 다시 물어도 된다
export const forgetAsked = () => localStorage.removeItem(ASKED);
