import assert from "node:assert/strict"; // 기대한 메뉴인지 확인해요
import { test } from "node:test"; // 기본 시험 도구예요
import { frameOf, isAt, listFor, listWidth, screenSection } from "./screen.ts"; // 주소의 메뉴와 틀을 찾아요

test("오늘과 주문 제안은 오늘 목록에 속해요", () => { // 기존 주소를 그대로 써요
  for (const path of ["/", "/order/new", "/order/12", "/order/12/prices", "/orders/waiting"]) assert.equal(screenSection(path), "/"); // 주문 준비예요
}); // 오늘 시험 끝이에요

test("상품과 재고 상세는 상품 목록에 속해요", () => { // 상품을 골라도 메뉴가 남아요
  for (const path of ["/products", "/products/12", "/sales", "/sales/3", "/sales/todo", "/count", "/count/file", "/start/products"]) assert.equal(screenSection(path), "/products"); // 상품 메뉴예요
}); // 상품 시험 끝이에요

test("기록과 주문 처리 상세는 기록 목록에 속해요", () => { // 직접 연 주소도 같은 틀이에요
  for (const path of ["/history", "/orders/12", "/orders/12/receive", "/orders/direct"]) assert.equal(screenSection(path), "/history"); // 기록 메뉴예요
}); // 기록 시험 끝이에요

test("설정과 첫 설정 등 다른 화면은 기존 틀을 써요", () => { // 맡지 않은 화면을 바꾸지 않아요
  for (const path of ["/settings", "/login", "/start", "/start/result", "/products-other", "/orderly"]) assert.equal(screenSection(path), null); // 목록을 붙이지 않아요
}); // 범위 시험 끝이에요

test("오늘 목록에서 연 도착과 상품은 오늘 목록을 그대로 둬요", () => { // 일하던 자리를 잃지 않아요
  for (const path of ["/orders/9/receive", "/products/3", "/order/1", "/sales", "/count"]) assert.equal(listFor(path, "/"), "/"); // 오늘에서 열었어요
  assert.equal(listFor("/orders/9/receive", null), "/history"); // 주소를 직접 열었어요
  assert.equal(listFor("/orders/9", "/products"), "/history"); // 상품 내역에서 연 주문은 기록이에요
  for (const path of ["/products", "/history"] as const) assert.equal(listFor(path, "/"), path); // 메뉴를 눌렀어요
  assert.equal(listFor("/orders/direct", "/"), "/history"); // 직접 적기는 기록의 일이에요
  assert.equal(listFor("/settings", "/"), null); // 설정에는 목록이 없어요
}); // 목록 유지 시험 끝이에요

test("PC 틀은 화면마다 메뉴와 목록을 정해요", () => { // 첫 설정과 인쇄는 지금 모양이에요
  for (const path of ["/", "/products/1", "/orders/9/receive", "/sales/todo", "/count", "/count/file"]) assert.equal(frameOf(path, ""), "list"); // 메뉴와 목록이에요
  for (const path of ["/settings", "/settings/leave", "/suppliers/1"]) assert.equal(frameOf(path, ""), "menu"); // 메뉴만 있어요
  assert.equal(frameOf("/start/products", "?more=1"), "list"); // 상품 더하기예요
  assert.equal(frameOf("/notify", "?from=settings"), "menu"); // 설정에서 연 알림이에요
  for (const path of ["/login", "/start", "/start/products", "/notify", "/orders/9/print", "/push-test"]) assert.equal(frameOf(path, ""), null); // 메뉴가 없어요
  assert.equal(frameOf("/", "?login=cancelled"), null); // 로그인하지 못했어요
  for (const path of ["/count", "/count/file", "/order/new"]) assert.equal(frameOf(path, "?first=1"), null); // 첫 설정 중이에요
}); // 틀 시험 끝이에요

test("고른 줄은 번호가 똑같을 때만 표시해요", () => { // 1번과 12번을 헷갈리지 않아요
  assert.equal(isAt("/orders/9/receive", "/orders/9"), true); // 같은 주문의 안쪽 화면이에요
  assert.equal(isAt("/products/12", "/products/1"), false); // 다른 상품이에요
  assert.equal(isAt("/sales/3", "/sales"), true); // 올린 파일은 판매 파일 줄이에요
  for (const [here, other] of [["/sales/todo", "/sales"], ["/count/file", "/count"]]) { // 목록에 자기 줄이 따로 있어요
    assert.equal(isAt(here, here), true); // 자기 줄만 칠해요
    assert.equal(isAt(here, other), false); // 두 줄을 함께 칠하지 않아요
  } // 자기 줄 확인 끝이에요
}); // 고른 줄 시험 끝이에요

test("목록 너비는 오른쪽 내용이 좁아지지 않는 만큼만 바꿔요", () => { // 끌어서 정한 너비예요
  assert.equal(listWidth(450.4, 208, 1440), 450); // 정한 대로예요
  assert.equal(listWidth(100, 208, 1440), 320); // 너무 좁으면 이름이 잘려요
  assert.equal(listWidth(900, 208, 1440), 560); // 너무 넓어도 쓸모가 없어요
  assert.equal(listWidth(900, 168, 1024), 376); // 오른쪽에 480px을 남겨요
}); // 너비 시험 끝이에요
