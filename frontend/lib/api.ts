import { SAVED } from "./pane.ts"; // 왼쪽 목록에 저장을 알리는 이름

// 서버를 부르는 곳. 화면은 get과 send를 쓰고, 파일만 upload로 보낸다

const TOO_OLD = 10 * 60 * 1000; // 요청 번호는 10분 뒤에 버린다
const TOO_LONG = 20 * 1000; // 20초 동안 답이 없으면 끊긴 것으로 본다
const FILE_TOO_LONG = 60 * 1000; // 판매 파일은 보내고 읽는 데 오래 걸려 60초를 기다린다
const BACK = "back"; // 로그인 뒤 돌아갈 주소를 적어 두는 이름

// 서버가 거절했거나 연결이 끊긴 것. message는 화면에 그대로 보여 줄 수 있다
export class ApiError extends Error {
  status: number; // HTTP 상태 번호. 연결이 끊겼으면 0
  code: string; // 화면이 구분할 때 쓰는 코드 (예: PLAN_CHANGED)
  details: unknown; // 덧붙인 내용. 모양은 types.ts의 ConflictDetails

  constructor(status: number, code: string, message: string, details: unknown = null) {
    super(message); // 보여 줄 문장
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

// 이 코드의 오류인지 본다. 맞으면 details를 쓰면 된다
export function isCode(error: unknown, code: string): error is ApiError {
  return error instanceof ApiError && error.code === code;
}

// 화면에 보여 줄 문장. 우리가 모르는 오류면 정해 둔 말을 쓴다
export function errorText(error: unknown): string {
  return error instanceof ApiError ? error.message : "문제가 생겼어요. 화면을 새로 열어 주세요";
}

// 서버의 답을 오류로 바꾼다. 우리 서버의 모양이 아니면 정해 둔 말을 쓴다
export function toError(status: number, text: string): ApiError {
  try {
    const { code, message, details } = JSON.parse(text).error; // 우리 서버의 오류 모양
    return new ApiError(status, code, message, details);
  } catch {
    return new ApiError(status, "SERVER_DOWN", "서버가 잠시 답하지 못했어요. 조금 뒤 다시 눌러 주세요");
  }
}

// 서버에 보내고 답을 읽는다
async function call<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response; // 서버의 답
  let text: string; // 답의 내용
  try {
    response = await fetch(path, { cache: "no-store", signal: AbortSignal.timeout(TOO_LONG), ...init }); // 늘 새로 묻는다
    text = await response.text(); // 읽는 도중에 끊겨도 아래에서 잡는다
  } catch {
    throw new ApiError(0, "OFFLINE", "인터넷이 끊겼어요. 적은 내용은 그대로예요. 연결되면 다시 눌러 주세요");
  }
  if (response.ok) return (text ? JSON.parse(text) : undefined) as T; // 내용이 없는 답(204)도 있다
  if (response.status === 401) goLogin(); // 로그인이 풀렸으면 로그인 화면으로
  const error = toError(response.status, text); // 서버가 알려 준 이유
  if (["ACCOUNT_WITHDRAWN", "TERMS_REQUIRED"].includes(error.code) && location.pathname !== "/") location.replace("/"); // 먼저 답할 화면으로 간다
  throw error; // 화면에도 이유를 보낸다
}

// 보던 주소를 적어 두고 로그인 화면으로 간다
function goLogin(): void {
  sessionStorage.setItem(BACK, location.pathname + location.search); // 이 탭에서만 기억한다
  location.replace("/login"); // 뒤로 가기로 막힌 화면에 돌아오지 않게 바꿔치기한다
}

// 로그인 전에 보던 주소를 한 번만 꺼낸다. 없으면 null
export function takeBack(): string | null {
  const path = sessionStorage.getItem(BACK); // 적어 둔 주소
  sessionStorage.removeItem(BACK); // 두 번 쓰지 않는다
  return path === "/" ? null : path; // 첫 화면이면 갈 곳이 따로 없다
}

// 자료를 읽는다
export function get<T>(path: string): Promise<T> {
  return call<T>(path, {});
}

// 바꾸는 요청을 보낸다. 같은 내용을 다시 누르면 같은 요청 번호를 써서 서버가 한 번만 처리한다
export async function send<T>(method: "POST" | "PATCH" | "PUT", path: string, body?: unknown): Promise<T> {
  const text = JSON.stringify(body); // 보낼 내용. 없으면 undefined
  const slot = `key:${method} ${path}`; // 요청 번호를 두는 자리
  const id = requestId(slot, text ?? "", Date.now()); // 이번에 쓸 번호
  try {
    const answer = await call<T>(path, {
      method,
      body: text,
      headers: { "Content-Type": "application/json", "Idempotency-Key": id }, // 번호를 함께 보낸다
    });
    forget(slot, id); // 끝났으니 번호를 버린다
    if (method !== "PUT") globalThis.dispatchEvent?.(new Event(SAVED)); // 왼쪽 목록이 다시 읽는다. PUT은 적던 내용을 남기는 것이라 목록이 그대로다
    return answer;
  } catch (error) {
    // 서버가 거절했으면(4xx) 저장된 것이 없다. 끊겼거나 5xx면 저장됐을지 몰라 번호를 남긴다
    if (error instanceof ApiError && error.status >= 400 && error.status < 500) forget(slot, id);
    throw error;
  }
}

// 판매나 재고 파일을 보낸다. 구매자 정보가 든 내용이라 send와 달리 이 기기에 아무것도 적지 않는다
// id는 요청 번호다. 화면이 기억했다가, 끊긴 뒤 같은 내용을 다시 보낼 때 같은 번호를 준다
export async function upload<T>(path: string, body: object, id?: string): Promise<T> {
  const answer = await call<T>(path, {
    method: "POST",
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json", ...(id && { "Idempotency-Key": id }) }, // 확인만 할 때는 번호가 없다
    signal: AbortSignal.timeout(FILE_TOO_LONG),
  });
  if (id) globalThis.dispatchEvent?.(new Event(SAVED)); // 넣었으면 왼쪽 목록이 다시 읽는다
  return answer;
}

// 고른 파일을 보낼 수 있는 글자(base64)로 바꾼다
export function encode(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader(); // 브라우저의 파일 읽기 도구
    reader.onload = () => resolve((reader.result as string).split(",")[1] ?? ""); // "data:종류;base64,내용"에서 내용만
    reader.onerror = () => reject(new ApiError(422, "FILE_UNREADABLE", "파일을 읽지 못했어요. 이 기기에 내려받은 뒤 골라 주세요")); // 클라우드에만 있는 파일
    reader.readAsDataURL(file);
  });
}

// 한국 날짜. 직접 적은 주문의 번호를 그날 하루 동안 두고, 판매 파일을 받은 날을 아는 데 쓴다
export const seoulDay = (at: number) => new Date(at).toLocaleDateString("en-CA", { timeZone: "Asia/Seoul" });

// 남겨 둔 번호를 꺼내거나 새로 만든다
export function requestId(slot: string, body: string, now: number): string {
  const saved = JSON.parse(localStorage.getItem(slot) ?? "null"); // 남겨 둔 {번호, 내용, 만든 때}
  // 직접 적은 주문은 다시 적기 쉬워서 하루 동안, 나머지는 10분 동안 둔다
  const fresh = saved && (slot.endsWith("/api/orders/direct") ? seoulDay(saved.at) === seoulDay(now) : now - saved.at < TOO_OLD);
  if (fresh && saved.body === body) return saved.id; // 같은 내용이면 같은 번호를 쓴다
  const id = crypto.randomUUID(); // 겹치지 않는 새 번호
  localStorage.setItem(slot, JSON.stringify({ id, body, at: now })); // 답을 받을 때까지 남긴다
  return id;
}

// 번호를 버린다. 그 사이 다른 요청이 새 번호를 넣었으면 건드리지 않는다
function forget(slot: string, id: string): void {
  if (JSON.parse(localStorage.getItem(slot) ?? "null")?.id === id) localStorage.removeItem(slot);
}
