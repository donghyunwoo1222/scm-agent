import { answered } from "./setUnits.ts"; // 세트 답이 다 적혔는지 확인한다
import type { Day, Product, SetAnswer, StockCheck, StockColumns, StockFileRow } from "./types.ts"; // 서버가 주는 값의 모양

// 쓰던 재고 파일로 재고를 적는 화면의 규칙

export type Step = "pick" | "columns" | "links" | "when" | "unsent" | "ready" | "unusual" | "done"; // 고르기 → 칸 확인 → 잇기 → 언제 셌는지 → 안 보낸 주문 → 넣기 전 → 너무 많은 재고 → 넣은 뒤

// 고른 파일과 지금까지의 답
export type StockWork = {
  data: string; // 글자로 바꾼 파일
  names: StockCheck["columns"]; // 파일의 칸
  columns: StockColumns; // 재고를 읽을 칸
  askColumns: boolean; // 칸을 물어야 하는지
  check: StockCheck | null; // 읽은 결과. 칸이 틀렸으면 null
  links: Record<number, number | null>; // 줄마다 고른 상품. null이면 넣지 않고, 없으면 아직 안 골랐다
  on: Day | null; // 센 날
  hasUnsent: boolean | null; // 안 보낸 주문도 들어 있는지
  out: Record<number, string>; // 상품마다 안 보낸 주문 수
  setAnswers: Record<number, SetAnswer>; // 상품마다 파일에서 센 단위
  odd: { product_id: number; days: number }[]; // 90일치가 넘어 다시 물은 상품
  sure: number[]; // 많아도 맞다고 한 상품
  drop: number[]; // 빼기로 한 상품
  later: number[]; // 그 뒤에 센 기록이 있다고 서버가 알려 준 상품
};

export const FIELDS: { key: keyof StockColumns; label: string; must: boolean }[] = [
  { key: "product", label: "상품 이름", must: true },
  { key: "option", label: "옵션", must: false },
  { key: "stock", label: "재고", must: true },
]; // 고를 칸

// 읽을 칸을 바꾼다. 재고 칸이 바뀌면 다른 숫자라서, 언제 셌는지와 안 보낸 주문을 다시 묻는다
export const setColumn = (work: StockWork, key: keyof StockColumns, name: string | null): StockWork => ({ ...work, columns: { ...work.columns, [key]: name }, ...(key === "stock" && name !== work.columns.stock ? { on: null, hasUnsent: null } : {}) });

// 파일을 읽은 뒤의 첫 모습. 언제 셌는지는 짐작하지 않는다
export const begin = (data: string, names: StockWork["names"], columns: StockColumns, check: StockCheck | null): StockWork => ({ data, names, columns, check, askColumns: !check?.rows, links: {}, on: null, hasUnsent: null, out: {}, setAnswers: {}, odd: [], sure: [], drop: [], later: [] });

// 이름이 같은 상품을 못 찾아 골라야 하는 줄. 앱이 권할 상품이 있는 것이 먼저다
export const toLink = (work: StockWork) => (work.check?.rows ?? []).filter((r) => r.product_id === null).sort((a, b) => Number(b.like_id !== null) - Number(a.like_id !== null));

// 이 줄이 어느 상품인지. 모르거나 넣지 않으면 null
export const linkOf = (work: StockWork, row: StockFileRow) => row.product_id ?? work.links[row.key] ?? null;

// 줄 하나를 상품에 잇는다. 그 상품을 고른 다른 줄이 있으면 뺀다. 한 상품에 재고가 둘일 수는 없다
export function link(work: StockWork, key: number, id: number | null): StockWork {
  const links = { ...work.links };
  for (const other of Object.keys(links)) if (id !== null && links[Number(other)] === id) links[Number(other)] = null;
  return { ...work, links: { ...links, [key]: id } };
}

// 넣을 줄과, 고른 날보다 뒤에 다시 세어 그대로 둘 상품
export function putRows(work: StockWork, products: Product[]): { put: { product: Product; qty: number; out: number }[]; kept: Product[] } {
  const put = []; // 넣을 줄
  const kept = []; // 그대로 둘 상품
  for (const row of work.check?.rows ?? []) {
    const id = linkOf(work, row); // 이은 상품
    const product = products.find((p) => p.id === id && p.status === "active");
    if (!product || work.drop.includes(product.id)) continue;
    if (work.later.includes(product.id) || (work.on && product.stock && product.stock.counted_on > work.on)) kept.push(product);
    else put.push({ product, qty: row.qty, out: work.hasUnsent ? Number(work.out[product.id] ?? 0) : 0 });
  }
  return { put, kept };
}

// 이 파일에서 거칠 순서. 물을 것이 없는 단계는 건너뛴다
export function stepsOf(work: StockWork): Step[] {
  return ["pick", ...(work.askColumns ? (["columns"] as const) : []), ...(toLink(work).length ? (["links"] as const) : []), "when", ...(work.hasUnsent ? (["unsent"] as const) : []), "ready", ...(work.odd.length ? (["unusual"] as const) : [])];
}

// 넣는 줄 가운데 실제로 센 단위에 아직 답하지 않은 상품
export function unansweredSets(work: StockWork, products: Product[]): number[] {
  return putRows(work, products).put.flatMap(({ product }) => {
    const rule = product.set_rule; // 이 상품의 세트 질문
    return rule?.pending && !answered(rule.hint, work.setAnswers[product.id]) ? [product.id] : []; // 답이 필요한 번호
  });
}

// 서버에 보낼 내용
export const stockBody = (work: StockWork, products: Product[]) => ({
  counted_on: work.on, // 파일의 재고를 센 날
  items: putRows(work, products).put.map(({ product, qty, out }) => ({
    product_id: product.id, // 재고를 적을 상품
    shelf_qty: qty, // 파일에 적힌 재고
    unshipped_qty: out, // 팔고 아직 보내지 않은 수
    confirm_unusual: work.sure.includes(product.id), // 많아도 맞다고 확인했는지
    ...(product.set_rule?.pending ? { set_answer: work.setAnswers[product.id] } : {}), // 첫 답을 같이 저장한다
    ...(product.set_rule?.unit ? { seen_unit: product.set_rule.unit } : {}), // 파일을 보는 동안 단위가 바뀌었는지 확인한다
  })),
});
