import { fullName } from "./format.ts"; // 이름과 옵션을 이은 말
import { nameSetHint } from "./setUnits.ts"; // 이름에서 세트 표시 찾기
import type { Day, Product, SetAnswer, SetUnit } from "./types.ts"; // 서버가 주는 값의 모양

// 첫 설정의 규칙. 화면 없이 시험할 수 있게 따로 둔다

export type Field = "name" | "sold" | "stock"; // 지금 적는 칸
export type Spot = { at: number; f: Field }; // 몇 번째 줄의 어느 칸인지
// 적는 중인 상품 한 줄. 숫자는 숫자판에서 누른 글자 그대로 둔다
export type DraftRow = {
  id?: number; // 서버에 저장한 상품이면 그 번호
  name: string; // 상품 이름
  sold: string; // 파는 양
  unit: 1 | 7 | 30; // 며칠 동안 파는 양인지
  stock: string; // 재고. 비우면 아직 안 센 것이다
  sure?: string; // 90일치가 넘지만 맞다고 답한 재고
  setAnswer?: SetAnswer; // 처음 재고를 셀 때 고른 단위
};

const blank = (unit: DraftRow["unit"] = 7): DraftRow => ({ name: "", sold: "", unit, stock: "" }); // 빈 줄

// 첫 화면에서 갈 곳. null이면 첫 설정이 끝난 사람이다
export function nextStep(leadDays: number | null, products: Pick<Product, "status">[]): string | null {
  if (!products.some((p) => p.status === "active")) return "/start"; // 파는 상품이 없다
  return leadDays === null ? "/start/lead" : null; // 며칠 만에 오는지 아직 모른다
}

// 오늘 센 수량. 어제 센 수량은 그 뒤 팔린 만큼 줄었으므로 오늘 센 것으로 보지 않는다
const countedToday = (p: Product, today: Day) => (p.stock?.counted_on === today ? p.stock.counted : null);

// 저장한 상품을 고칠 수 있는 줄로 바꾼다. 재고는 오늘 센 것만 채운다
export function toRows(products: Product[], today: Day): DraftRow[] {
  const rows = products
    .filter((p) => p.status === "active" && p.sales_qty !== null && !p.option_name) // 직접 적은 상품만
    .map((p) => ({ id: p.id, name: p.name, sold: String(p.sales_qty), unit: p.sales_days ?? 7, stock: String(countedToday(p, today) ?? "") }));
  return withBlank(rows);
}

// 마지막 줄에 이름이 있으면 빈 줄을 하나 더한다. 줄을 더하는 버튼이 필요 없다
export function withBlank(rows: DraftRow[]): DraftRow[] {
  const last = rows.at(-1); // 마지막 줄
  return last && !last.name.trim() ? rows : [...rows, blank(last?.unit)]; // 새 줄은 앞줄의 기간을 따른다
}

// 앞에 같은 이름이 있는지
export function isTwin(rows: DraftRow[], at: number): boolean {
  const name = rows[at].name.trim(); // 이 줄의 이름
  return !!name && rows.some((r, i) => i < at && r.name.trim() === name);
}

// 이 줄에서 꼭 적어야 하는데 빠진 칸. 재고는 나중에 세도 되므로 넣지 않는다
export function missing(rows: DraftRow[], at: number): Field | null {
  const r = rows[at]; // 이 줄
  if (!r.name.trim()) return r.id || r.sold || r.stock ? "name" : null; // 아무것도 없는 줄은 괜찮다
  if (isTwin(rows, at)) return "name"; // 같은 이름이면 다시 적는다
  return Number(r.sold) > 0 ? null : "sold";
}

// '다음'을 누르면 갈 칸: 이름 → 파는 양 → 재고 → 덜 적은 줄 → 새 줄의 이름
export function nextSpot(rows: DraftRow[], { at, f }: Spot): Spot {
  if (f === "name" && rows[at].name.trim() && !isTwin(rows, at)) return { at, f: "sold" };
  if (f === "sold" && Number(rows[at].sold) > 0) return { at, f: "stock" };
  return openSpot(rows);
}

// 덜 적은 첫 칸. 없으면 맨 아래 빈 줄의 이름
export function openSpot(rows: DraftRow[]): Spot {
  const at = rows.findIndex((_, i) => missing(rows, i)); // 덜 적은 첫 줄
  return at < 0 ? { at: rows.length - 1, f: "name" } : { at, f: missing(rows, at)! };
}

// 다시 열었을 때 이어서 적을 칸. 마지막에 적던 상품의 재고가 비었으면 거기부터
export function resumeSpot(rows: DraftRow[]): Spot {
  const spot = openSpot(rows); // 꼭 적어야 하는데 빠진 칸
  const last = rows[spot.at - 1]; // 빈 줄 바로 앞의 상품
  return spot.f === "name" && !rows[spot.at].name && last && !last.id && last.stock === "" ? { at: spot.at - 1, f: "stock" } : spot;
}

// 번호로 찾고, 저장은 됐는데 답을 못 받았으면 이름으로 찾는다.
export function savedFor(row: DraftRow, products: Product[]) {
  return products.find((p) => p.id === row.id) ?? products.find((p) => p.name === row.name.trim() && !p.option_name);
}

// 아직 답하지 않은 상품은 이름으로 확인한다.
export function draftSetHint(row: DraftRow, old?: Product) {
  if (old?.set_rule?.unit) return undefined; // 이미 정한 단위로 센다
  if (old?.set_rule?.pending && old.name === row.name.trim()) return old.set_rule.hint; // 서버가 본 이름과 같다
  return nameSetHint(row.name); // 새 이름부터 확인한다
}

// 적은 것과 저장된 것을 견줘 서버에 보낼 것만 고른다. 중간에 끊겨도 다시 견주면 남은 것만 보낸다
export function changes(rows: DraftRow[], products: Product[], today: Day) {
  const again: number[] = []; // 지웠다가 다시 적어서 다시 팔기로 돌릴 상품
  const edits: { id: number; body: { name?: string; sales_qty?: number; sales_days?: number } }[] = []; // 이름이나 판매량을 고친 것
  const counts: { product_id: number; shelf_qty: number; unshipped_qty: number; confirm_unusual?: true; set_answer?: SetAnswer; seen_unit?: SetUnit }[] = []; // 재고를 고친 것
  const adds: { name: string; sales_qty: number; sales_days: number; shelf_qty?: number; confirm_unusual?: true; set_answer?: SetAnswer }[] = []; // 새 상품
  for (const r of rows) {
    const name = r.name.trim(); // 앞뒤 빈칸은 버린다
    if (!name) continue; // 맨 아래 빈 줄
    const sales = { sales_qty: Number(r.sold), sales_days: r.unit }; // 파는 양과 기간
    const sure = r.sure && r.sure === r.stock ? { confirm_unusual: true as const } : {}; // 맞다고 답한 재고
    const old = savedFor(r, products); // 서버에 이미 있는 상품
    const unit = old?.set_rule?.unit; // 전에 고른 단위
    const answer = unit ? { seen_unit: unit } : r.setAnswer ? { set_answer: r.setAnswer } : {}; // 센 단위를 함께 보낸다
    if (!old) {
      adds.push({ name, ...sales, ...(r.stock === "" ? {} : { shelf_qty: Number(r.stock), ...answer }), ...sure }); // 재고를 비우면 보내지 않는다
      continue;
    }
    if (old.status === "stopped") again.push(old.id); // 새로 넣으면 이름이 겹쳐 막힌다
    const body = { ...(old.name === name ? {} : { name }), ...(old.sales_qty === sales.sales_qty && old.sales_days === sales.sales_days ? {} : sales) };
    if (Object.keys(body).length) edits.push({ id: old.id, body }); // 달라진 칸만 보낸다
    if (r.stock !== "" && countedToday(old, today) !== Number(r.stock)) counts.push({ product_id: old.id, shelf_qty: Number(r.stock), unshipped_qty: 0, ...sure, ...answer }); // 오늘 새로 센 재고
  }
  return { again, edits, counts, adds };
}

const shown = (p: Product) => [fullName(p), fullName({ name: p.display_name, option_name: p.option_name })]; // 화면에 보이는 이름들. "텀블러"의 "검정"은 "텀블러 검정"으로, 짧은 이름이 있으면 그 이름으로 보인다

// 판매 파일로 넣은 상품과 이름이 같은지. 그대로 저장하면 적은 숫자가 파일의 판매량을 바꾼다
export const isFromFile = (row: DraftRow, products: Product[]) => products.some((p) => p.status === "active" && p.sales_qty === null && shown(p).includes(row.name.trim()));

// 새 상품으로 적은 줄이 이미 파는 상품인지. 그대로 저장하면 그 상품의 파는 양과 재고를 덮어쓴다
// 저장은 됐는데 답을 못 받아 다시 누른 것이면 값이 모두 같아 고칠 것이 없으므로 막지 않는다
export function clashes(row: DraftRow, products: Product[], today: Day): boolean {
  const active = products.filter((p) => p.status === "active"); // 파는 중인 상품만
  const { edits, counts } = changes([row], active, today); // 저장하면 고치게 될 것
  return edits.length + counts.length > 0 || active.some((p) => shown(p).some((n) => n !== p.name && n === row.name.trim()));
}
