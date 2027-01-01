"use client"; // 적는 값을 기억해야 해서 브라우저에서 돈다

import { useParams, useRouter } from "next/navigation"; // 화면 옮기기와 주소의 값
import { use, useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { Filter, LedgerRow } from "../../../components/Ledger"; // 통장 내역처럼 보이는 줄
import { LearnCard } from "../../../components/LearnCard"; // 답한 값이 맞는지 묻는 카드
import { Notice } from "../../../components/Notice"; // 알림 줄
import { NowLine, NumberPad } from "../../../components/NumberPad"; // 숫자판
import { ProductSheet } from "../../../components/ProductSheet"; // 상품 고르기
import { Row } from "../../../components/Row"; // 한 줄
import { Band, Loading, Screen } from "../../../components/Screen"; // 화면 틀
import { Segment } from "../../../components/Segment"; // 여럿 가운데 하나
import { Sheet } from "../../../components/Sheet"; // 아래에서 올라오는 창
import { StockForm } from "../../../components/StockForm"; // 재고 숫자판
import c from "../../../components/stock.module.css"; // 재고 화면들의 모양
import { SupplierSheet } from "../../../components/SupplierSheet"; // 거래처 고르기
import { errorText, get, isCode, send } from "../../../lib/api.ts"; // 서버에 보내기
import { count, fullName, leftText, monthDay, NO_SALES, placeLines, SHOP, sourceText, won } from "../../../lib/format.ts"; // 문장
import { guard } from "../../../lib/guard.ts"; // 두 번 누름 막기
import { setCount } from "../../../lib/setUnits.ts"; // 수량에 현재 단위를 붙인다
import { BLANK, nameOf, STOCK_FILTERS, stockLine } from "../../../lib/stock.ts"; // 재고의 규칙
import type { ConflictDetails, MallName, Product, ProductDetail, Question } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기
import { MoveName } from "./MoveName"; // 쇼핑몰 이름 옮기기
import { SetCorrection, SetUnitChange } from "./SetEditor"; // 세트 구성과 재고 단위 고치기
import s from "../../order/order.module.css"; // 주문 화면들의 모양

const UNITS = [
  { value: 1, label: "하루" },
  { value: 7, label: "일주일" },
  { value: 30, label: "한 달" },
]; // 판매량을 말하는 기간
type Fix = "stock" | "price" | "sales"; // 숫자판으로 고치는 것

// 상품 하나: 지금 예상 재고와 내역. ?fix=stock이면 재고 숫자판을 연 채로 시작한다
export default function ProductPage({ searchParams }: { searchParams: Promise<{ fix?: string }> }) {
  const direct = use(searchParams).fix === "stock"; // 재고를 고치러 왔는지
  const id = Number(useParams().id); // 상품 번호
  const router = useRouter(); // 화면 옮기기
  const { data: p, error, reload } = useGet<ProductDetail>(`/api/products/${id}`);
  const [fix, setFix] = useState<Fix | null>(direct ? "stock" : null); // 고치는 중인 것
  const [typed, setTyped] = useState(BLANK); // 적는 재고
  const [text, setText] = useState(""); // 적는 가격이나 판매량
  const [unit, setUnit] = useState(7); // 판매량의 기간
  const [sheet, setSheet] = useState<"menu" | "supplier" | "set-rule" | "set-unit" | null>(null); // 열려 있는 창
  const [filter, setFilter] = useState<(typeof STOCK_FILTERS)[number]["label"]>("전체"); // 보고 싶은 내역
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  const [counted, setCounted] = useState(0); // 이 화면에서 재고를 고친 횟수. 고친 뒤에만 파는 양을 묻는다
  const [letter, setLetter] = useState(0); // 이 상품이 든, 아직 안 보낸 글의 번호. 0이면 없다
  const [moving, setMoving] = useState<{ item: MallName; to?: Product | null } | null>(null); // 다른 상품으로 옮기는 쇼핑몰 이름. to가 없으면 고르는 중이고, null이면 새 상품이다
  const all = useGet<{ products: Product[] }>(moving && "/api/products"); // 옮길 수 있는 상품
  if (!p) return <Loading error={error} onRetry={reload} />;

  const name = nameOf(p); // 이름과 옵션
  const setRule = p.set_rule?.unit ? { ...p.set_rule, unit: p.set_rule.unit } : null; // 이미 답한 기준
  const quantity = (qty: number) => setCount(qty, setRule?.unit); // 지금 재고의 단위
  const stopped = p.status === "stopped"; // 이제 안 파는 상품인지
  const known = p.daily_text !== NO_SALES; // 하루 판매량을 아는지
  const recorded = p.places.length > 0 && p.places.every((x) => x.basis === "measured" || x.basis === "before_stockout"); // 판매 기록만으로 계산하는지. 직접 적어도 바뀌지 않는다
  const kinds: readonly string[] | null = STOCK_FILTERS.find((f) => f.label === filter)!.kinds; // 보여 줄 종류. null이면 모두
  const rows = p.history.filter((r) => !kinds || kinds.includes(r.kind)); // 보여 줄 내역
  const leave = () => (history.length > 1 ? router.back() : router.replace("/products")); // 보던 화면으로

  // 숫자판을 닫는다. 재고만 고치러 왔으면 보던 화면으로 돌아간다
  function close() {
    if (direct && fix === "stock") return leave();
    setFix(null);
    setTyped(BLANK);
    setFailed("");
  }

  // 숫자판을 연다
  function open(next: Fix) {
    setSheet(null);
    setFailed("");
    setText(String((next === "price" ? p!.unit_price : p!.sales_qty) ?? ""));
    setUnit(p!.sales_days ?? 7);
    setFix(next);
  }

  // 고친 칸만 저장하고 새로 읽는다. 다음 제안부터 이 값으로 계산한다
  async function save(body: object) {
    await send("PATCH", `/api/products/${id}`, body);
    setFix(null);
    setSheet(null);
    reload();
  }

  // 숫자판으로 적은 가격이나 판매량을 저장한다
  async function saveText() {
    setFailed("");
    try {
      await save(fix === "price" ? { unit_price: Number(text) } : { sales_qty: Number(text), sales_days: unit });
    } catch (e) {
      setFailed(errorText(e)); // 적은 것은 그대로 둔다
    }
  }

  // 이제 안 팔거나 다시 판다. 이 화면에 머물러서 바로 되돌릴 수 있다
  async function sell(path: "stop" | "restart") {
    setSheet(null);
    setFailed("");
    setLetter(0);
    try {
      await send("POST", `/api/products/${id}/${path}`);
      reload();
    } catch (e) {
      if (isCode(e, "ALREADY_APPROVED")) setLetter((e.details as ConflictDetails["ALREADY_APPROVED"])[0].order_id); // 글에서 먼저 빼야 한다
      setFailed(errorText(e));
    }
  }

  if (moving?.to !== undefined) {
    // 옮긴 뒤에는 이 상품이 없어졌을 수 있어 합친 상품의 화면으로 바꾼다
    return (
      <MoveName
        product={p}
        item={moving.item}
        to={moving.to}
        onClose={() => setMoving({ item: moving.item })}
        onMoved={(to) => {
          setMoving(null);
          router.replace(`/products/${to}`);
        }}
      />
    );
  }

  const foot =
    fix === "stock" ? (
      <StockForm
        id={id}
        name={name}
        rule={p.set_rule}
        typed={typed}
        onTyped={setTyped}
        onSaved={async () => {
          // 재고만 고치러 왔으면 물을 것이 있을 때만 머문다
          if (direct && !(await get<{ question: Question | null }>(`/api/products/${id}/question`).catch(() => null))?.question) return leave();
          setFix(null);
          setTyped(BLANK);
          setCounted((n) => n + 1);
          reload(); // 새로 센 재고와 내역
        }}
      />
    ) : fix ? (
      <>
        {/* 가격이나 판매량을 고치는 동안 */}
        {fix === "sales" && <Segment label="판매 기간" options={UNITS} value={unit} onChange={setUnit} />}
        <NowLine name={fix === "price" ? "한 개 가격" : p.places.length > 1 ? "모든 곳에서 파는 양" : "파는 양"} text={text === "" ? (fix === "price" ? "얼마" : "몇 개") : fix === "price" ? won(Number(text)) : count(Number(text))} />
        <NumberPad key={fix} value={text} maxLength={fix === "price" ? 7 : 5} onChange={setText} />
        {failed && <Notice tone="hot" text={failed} />}
        <Button disabled={!Number(text)} onClick={saveText}>
          저장
        </Button>
      </>
    ) : stopped ? (
      <Button onClick={() => sell("restart")}>다시 팔기</Button>
    ) : p.due ? (
      <>
        {/* 주문할 때가 됐으면 주문이 먼저다 */}
        <Button onClick={() => router.push(p.supplier ? `/order/${p.supplier.id}` : "/order/new")}>주문 수량 보기</Button>
        <Button kind="quiet" onClick={() => open("stock")}>
          재고 고치기
        </Button>
      </>
    ) : (
      <Button kind={p.stock ? "weak" : "main"} onClick={() => open("stock")}>
        {p.stock ? "재고 고치기" : "재고 세기"}
      </Button>
    );

  return (
    <Screen
      title={name}
      onBack={fix ? close : leave}
      right={fix ? undefined : { label: "상품 고치기", onClick: () => setSheet("menu") }}
      foot={
        <>
          {/* 그만 팔거나 다시 팔지 못한 이유 */}
          {!fix && failed && <Notice tone="hot" text={failed} action={letter ? { label: "글 보기", onClick: () => router.push(`/orders/${letter}/letter`) } : undefined} />}
          {foot}
        </>
      }
    >
      {/* 지금 재고. 센 것이 아니라 계산한 값이라고 먼저 말한다 */}
      <h1 className={s.who}>{p.stock ? "지금 예상 재고" : "재고"}</h1>
      <p className={s.big}>{!p.stock ? (p.set_rule?.pending ? "자료 없음" : "아직 안 셌어요") : p.urgent ? quantity(p.stock.expected) : <em>{quantity(p.stock.expected)}</em>}</p>
      {!stopped && p.stock && <p className={p.urgent ? c.hot : c.left}>{leftText(p.days_left, p.stock.expected)}</p>}
      {/* 무엇으로 계산했는지 */}
      <p className={c.basis}>
        {p.stock && `${monthDay(p.stock.counted_on)}에 센 ${quantity(p.stock.counted)}부터 ${known ? "" : "계산했어요. "}`}
        {known ? `${p.daily_text} 팔리는 것으로 계산해요` : "하루 판매량은 아직 몰라요"}
      </p>
      {/* 판매 파일이 있으면 어디서 온 숫자인지 말한다. 두 곳에서 팔면 곳마다 한 줄이다 */}
      {(p.places.length === 1 && known ? [sourceText(p)] : placeLines(p)).map((line) => (
        <p key={line} className={c.basis}>
          {line}
        </p>
      ))}
      {!fix && !stopped && p.places.some((x) => x.basis === "ask") && <Notice text="품절 전에는 하루 몇 개 팔렸나요?" action={{ label: "적기", onClick: () => open("sales") }} />}
      {!fix && counted > 0 && <LearnCard key={counted} target={{ product_id: id }} onChanged={reload} />}
      {p.incoming_qty > 0 && <p className={c.basis}>{quantity(p.incoming_qty)}가 오고 있어요</p>}
      {stopped && <Notice text="안 파는 상품이에요. 제안과 알림을 멈췄어요" />}
      {!stopped && p.stock?.needs_count && <Notice text={p.stock.mismatch ? "재고가 안 맞아요. 한 번 세어 주세요" : "센 지 오래됐어요. 한 번 세어 주세요"} />}
      <Band />
      {p.history.length > 0 && <Filter title="보고 싶은 내역" options={STOCK_FILTERS.map((f) => f.label)} value={filter} onChange={setFilter} />}
      {rows.map((r, i) => (
        // 도착한 줄을 누르면 그 주문을 본다
        <LedgerRow key={i} on={r.on} before={rows[i - 1]?.on} {...stockLine(r)} onClick={r.order_id ? () => router.push(`/orders/${r.order_id}`) : undefined} />
      ))}
      {!rows.length && <p className={c.empty}>{p.history.length ? "해당하는 내역이 없어요" : "재고를 세면 여기에 내역이 쌓여요"}</p>}

      {/* ---- 창 ---- */}
      <Sheet open={sheet === "menu"} title="무엇을 고칠까요?" onClose={() => setSheet(null)}>
        <Row title={setRule?.unit === "set" ? "한 세트 가격" : "한 개 가격"} note={p.unit_price === null ? "가격 모름" : won(p.unit_price)} onClick={() => open("price")} />
        {setRule?.unit === "piece" && <Row title="한 세트에 든 수" right={quantity(setRule.per_sale!)} onClick={() => setSheet("set-rule")} />}
        {setRule && <Row title="재고를 세는 단위" right={setRule.unit === "set" ? "세트" : "낱개"} onClick={() => setSheet("set-unit")} />}
        <Row title="사는 거래처" note={p.supplier?.name ?? "아직 몰라요"} onClick={() => setSheet("supplier")} />
        <Row title="파는 양" note={`${p.daily_text}, ${sourceText(p)}`} onClick={recorded ? undefined : () => open("sales")} />
        {/* 두 쇼핑몰의 같은 상품이 따로 생겼거나 잘못 이어졌으면 여기서 고친다 */}
        {p.mall_items.map((m) => (
          <Row
            key={m.id}
            title={`${SHOP[m.channel]}에서 쓰는 이름`}
            note={fullName(m)}
            action="바꿔 잇기"
            onClick={() => {
              setSheet(null);
              setMoving({ item: m });
            }}
          />
        ))}
        {!stopped && <Row title="이제 안 팔아요" note={p.incoming_qty ? `오고 있는 ${quantity(p.incoming_qty)}는 그대로 와요` : "제안과 알림을 멈춰요"} onClick={() => guard.run(() => sell("stop"))} />}
      </Sheet>
      {sheet === "set-rule" && setRule && <SetCorrection product={p} rule={setRule} onClose={() => setSheet(null)} onSaved={() => { setSheet(null); reload(); }} />}
      {sheet === "set-unit" && setRule && <SetUnitChange product={p} rule={setRule} onClose={() => setSheet(null)} onSaved={() => { setSheet(null); reload(); }} />}
      {/* 이름이 같은 상품에서는 새 상품으로 뗄 수 없다 */}
      {moving && all.data && (
        <ProductSheet over={`${SHOP[moving.item.channel]} ${fullName(moving.item)}`} products={all.data.products.filter((x) => x.id !== id)} onNew={moving.item.own ? undefined : () => setMoving({ ...moving, to: null })} onPick={(to) => setMoving({ ...moving, to })} onClose={() => setMoving(null)} />
      )}
      {sheet === "supplier" && <SupplierSheet title="어디에서 사요?" onPick={(x) => save({ supplier_id: x.id })} onClose={() => setSheet(null)} />}
    </Screen>
  );
}
