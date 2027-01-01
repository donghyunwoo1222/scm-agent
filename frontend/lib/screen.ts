export type Section = "/" | "/products" | "/history"; // 메뉴 세 개의 주소

// 주소의 첫 칸이 속한 메뉴
const SECTIONS: Record<string, Section> = { "": "/", order: "/", products: "/products", history: "/history", orders: "/history" };
const MENU_ONLY = ["settings", "suppliers", "sales", "count"]; // 메뉴만 두고 목록은 두지 않는 화면의 첫 칸

// 이 주소가 어느 메뉴의 내용인지. 설정이나 첫 설정처럼 목록이 없는 화면은 null
export function screenSection(path: string): Section | null {
  if (path === "/orders/waiting") return "/"; // 안 보낸 글은 오늘 화면에서 이어 한다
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
  if (screenSection(path)) return "list";
  const fromMenu = (path === "/start/products" && query.has("more")) || (path === "/notify" && query.get("from") === "settings"); // 첫 설정 화면을 다시 쓰는 두 곳
  return fromMenu || MENU_ONLY.includes(path.split("/")[1]) ? "menu" : null;
}

// 지금 연 주소가 이 줄의 내용인지. 예) /orders/9 줄은 /orders/9/receive에서도 고른 줄이다
export function isAt(here: string, at: string): boolean {
  return here === at || here.startsWith(`${at}/`);
}
