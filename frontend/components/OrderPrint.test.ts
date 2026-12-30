import assert from "node:assert/strict"; // 기대한 값과 비교한다
import { readFileSync } from "node:fs"; // 화면 소스를 읽는다
import { registerHooks } from "node:module"; // 시험에서 JSX와 모양 파일을 읽는다
import { test } from "node:test"; // 기본 시험 도구
import { createElement } from "react"; // 화면 부품을 만든다
import { renderToStaticMarkup } from "react-dom/server"; // 실제 HTML을 확인한다
import ts from "typescript"; // 이미 설치한 도구로 JSX만 바꾼다
import type { PrintOrder } from "../lib/types.ts"; // 인쇄에 허용한 자료

registerHooks({ // 새 라이브러리 없이 화면 부품을 시험한다
  load(url, context, nextLoad) { // JSX와 CSS만 처리한다
    if (url.endsWith(".module.css")) return { format: "module", source: "export default new Proxy({}, {get: (_, key) => key});", shortCircuit: true }; // 모양 이름만 쓴다
    if (!url.endsWith(".tsx")) return nextLoad(url, context); // 나머지는 원래대로 읽는다
    const source = ts.transpileModule(readFileSync(new URL(url), "utf8"), { compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.ESNext } }).outputText; // JSX를 바꾼다
    return { format: "module", source, shortCircuit: true }; // 바꾼 화면을 읽는다
  }, // 파일 읽기 끝
}); // 시험 준비 끝

const { OrderPrint } = await import("./OrderPrint.tsx"); // 시험할 실제 인쇄 부품
const order: PrintOrder = { shop_name: "시험 가게", date: "2026-02-04", lines: [{ name: "텀블러", option: "검정", qty: 170 }] }; // N1의 수량
const render = (data: PrintOrder) => renderToStaticMarkup(createElement(OrderPrint, { order: data })); // HTML로 확인한다

test("발주서는 가게·날짜·상품·옵션·수량만 보여 준다", () => { // 돈이 섞여 들어와도 화면에는 없다
  const html = render({ ...order, amount: 510000, unit_price: 3000, supplier: "숨길 거래처" } as PrintOrder); // 허용하지 않은 값도 넣어 본다
  for (const text of ["시험 가게", "2026년 2월 4일", "텀블러", "검정", "170개"]) assert.ok(html.includes(text)); // 정해진 정보
  assert.doesNotMatch(html, /510[,.]?000|3[,.]?000|금액|단가|거래처|<button/); // 돈과 버튼은 인쇄하지 않는다
}); // 허용한 정보 시험 끝

test("모르는 날짜만 자료 없음이고 가게 이름과 옵션은 비운다", () => { // 없는 값을 지어내지 않는다
  const html = render({ shop_name: null, date: null, lines: [{ name: "행주", option: null, qty: 3 }] }); // 빈 자료
  assert.equal(html.match(/자료 없음/g)?.length, 1); // 거래처가 받는 종이라 날짜만 알린다
  assert.ok(html.includes("3개")); // 아는 수량은 그대로
}); // 빈 자료 시험 끝

test("상품 64개도 빠짐없이 한 줄씩 인쇄한다", () => { // 시안의 한 장을 넘겨도 빠뜨리지 않는다
  const html = render({ ...order, lines: Array.from({ length: 64 }, (_, i) => ({ name: `상품 ${i + 1}`, option: "검정", qty: 170 })) }); // 입력은 자동으로 채운다
  assert.equal(html.match(/<tr>/g)?.length, 65); // 제목 한 줄과 상품 64줄
  assert.ok(html.includes("상품 64")); // 마지막 줄도 남는다
}); // 여러 장 시험 끝

test("상품에 HTML이 있어도 글자로만 보여 준다", () => { // 저장된 이름으로 코드가 실행되면 안 된다
  const html = render({ ...order, lines: [{ name: "<script>상품</script>", option: "<b>검정</b>", qty: 2 }] }); // 특수 문자가 든 이름
  assert.doesNotMatch(html, /<script>|<b>/); // 태그로 만들지 않는다
  assert.ok(html.includes("&lt;script&gt;상품")); // 글자는 사라지지 않는다
}); // 이름 시험 끝
