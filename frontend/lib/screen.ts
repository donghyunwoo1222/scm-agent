export type Section = "/" | "/products" | "/history"; // 메뉴 세 개의 주소

// 주소의 첫 칸이 속한 메뉴
const SECTIONS: Record<string, Section> = { "": "/", order: "/", products: "/products", sales: "/products", count: "/products", history: "/history", orders: "/history" };
const OWN_ROW = ["/sales/todo", "/count/file"]; // 상품 목록에 자기 줄이 따로 있는 안쪽 화면
const MENU_ONLY = ["settings", "suppliers"]; // 메뉴만 두고 목록은 두지 않는 화면의 첫 칸

// 이 주소가 어느 메뉴의 내용인지. 설정이나 첫 설정처럼 목록이 없는 화면은 null
export function screenSection(path: string): Section | null {
  if (path === "/orders/waiting") return "/"; // 안 보낸 글은 오늘 화면에서 이어 한다
  if (path === "/start/products") return "/products"; // 상품 더하기. 첫 설정인지는 frameOf가 가린다
  return SECTIONS[path.split("/")[1]] ?? null; // 첫 칸이 똑같을 때만 맞다
}

// 왼쪽에 둘 목록. 오늘 목록에서 도착이나 상품을 열었으면 보던 오늘 목록을 그대로 둔다
export function listFor(path: string, before: Section | null): Section | null {
  const own = screenSection(path); // 이 주소의 원래 목록
  return before === "/" && own && own !== path && path !== "/orders/direct" ? "/" : own; // 목록 주소나 직접 적기로 갔으면 그 목록으로 바꾼다
}

// PC에서 화면을 감싸는 틀. list: 메뉴와 목록, menu: 메뉴만, null: 휴대폰과 같은 모양
export function frameOf(path: string, search: string): "list" | "menu" | null {
  const query = new URLSearchParams(search); // 주소 뒤에 붙은 값
  if (query.has("first") || query.has("login") || path.endsWith("/print")) return null; // 첫 설정 중이거나, 로그인하지 못했거나, 종이 모양을 보는 화면
  if (path === "/start/products" && !query.has("more")) return null; // 첫 설정에서 상품을 적는 중
  if (screenSection(path)) return "list";
  const fromMenu = path === "/notify" && query.get("from") === "settings"; // 설정에서 연 알림
  return fromMenu || MENU_ONLY.includes(path.split("/")[1]) ? "menu" : null;
}

export const LIST_MIN = 320; // 목록이 가장 좁을 때. 아래 세 값은 wide.module.css와 같다
export const LIST_MAX = 560; // 가장 넓을 때
const CONTENT_MIN = 480; // 오른쪽 내용에 남길 너비

// 끌어서 정한 목록 너비. left는 목록이 시작하는 자리, screen은 창 너비다
export function listWidth(want: number, left: number, screen: number): number {
  return Math.round(Math.max(LIST_MIN, Math.min(want, LIST_MAX, screen - left - CONTENT_MIN)));
}

// 지금 연 주소가 이 줄의 내용인지. 예) /orders/9 줄은 /orders/9/receive에서도 고른 줄이다
export function isAt(here: string, at: string): boolean {
  return here === at || (!OWN_ROW.includes(here) && here.startsWith(`${at}/`));
}
