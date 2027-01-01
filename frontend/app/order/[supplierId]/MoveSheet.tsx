"use client"; // 고른 값을 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { Notice } from "../../../components/Notice"; // 알림 줄
import { Row } from "../../../components/Row"; // 한 줄
import { Sheet } from "../../../components/Sheet"; // 아래에서 올라오는 창
import { errorText, isCode, send } from "../../../lib/api.ts"; // 서버에 보내기
import { changeText, count, fullName, whenText, won } from "../../../lib/format.ts"; // 문장
import { addDays, approveBody } from "../../../lib/order.ts"; // 승인할 때 보낼 내용
import type { ConflictDetails, Item, Me, Order, Plans, Supplier, SupplierRef } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기
import s from "../order.module.css"; // 주문 화면들의 모양

// 이번만 다른 곳에서: 거래처를 고르면 그곳의 걸리는 날로 다시 계산한 수량을 보여 준다. 원래 거래처는 그대로다
// edited는 제안 화면에서 고친 수량이다. 고쳤으면 다시 계산한 값 대신 그 수량으로 주문한다
export function MoveSheet({ item, edited, supplierId, onClose }: { item: Item; edited?: number; supplierId: number; onClose: () => void }) {
  const router = useRouter(); // 화면 옮기기
  const [to, setTo] = useState<SupplierRef | null>(null); // 고른 거래처
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  const [shop, setShop] = useState(""); // 글에 쓸 가게 이름
  const [short, setShort] = useState(""); // 글에 쓸 짧은 상품 이름
  const [price, setPrice] = useState(""); // 이 거래처의 가격
  const me = useGet<Me>("/api/me"); // 가게 이름을 아는지
  const list = useGet<{ suppliers: Supplier[] }>("/api/suppliers"); // 거래처 목록
  const plans = useGet<Plans>(to && `/api/plans?product_ids=${item.product_id}&supplier_id=${to.id}`); // 저장하지 않는 미리 보기
  const others = list.data?.suppliers.filter((x) => x.id !== supplierId); // 다른 거래처
  const plan = plans.data?.items[0]; // 그곳에서 살 때의 제안
  const mine = edited && edited !== item.order_qty ? edited : null; // 내가 정한 수량. 안 고쳤으면 null
  const askShop = !!me.data && !me.data.workspace.name; // 가게 이름을 아직 모른다
  const cost = plan && (plan.unit_price ?? (Number(price) || null)); // 방금 적은 가격. 비우거나 0이면 모르는 것이다
  const qty = plan && (mine ?? plan.order_qty); // 이번에 주문할 수량
  const broken = me.error ?? list.error ?? plans.error; // 읽지 못한 이유
  const error = failed || (broken ? errorText(broken) : ""); // 보여 줄 문제

  // 이 상품 하나만 그 거래처에 보낼 글로 만든다. asks면 가격부터 묻는다
  async function order(asks: boolean) {
    setFailed("");
    try {
      if (askShop) await send("PATCH", "/api/workspace", { name: shop.trim() }); // 한 번 적으면 다시 묻지 않는다
      if (item.needs_short_name) await send("PATCH", `/api/products/${item.product_id}`, { short_name: short.trim() || item.name }); // 비우면 원래 이름을 쓴다
      const made = await send<Order>("POST", "/api/orders/approve", approveBody(to!.id, [{ item: plan!, qty: qty!, price: cost! }], asks));
      router.push(`/orders/${made.id}/letter?from=${supplierId}`);
    } catch (e) {
      const rows = isCode(e, "PLAN_CHANGED") ? (e.details as ConflictDetails["PLAN_CHANGED"]) : null; // 그 사이 수량이 달라졌으면
      setFailed(rows ? `수량이 달라졌어요. ${changeText(rows[0].before, rows[0].now)}` : errorText(e));
      plans.reload(); // 새 수량을 보고 다시 누르게 한다
    }
  }

  if (!to) {
    return (
      <Sheet open over={fullName(item)} title="이번만 어디에서 살까요?" onClose={onClose}>
        {error && <Notice tone="hot" text={error} />}
        {/* 언제 오는지 보고 고른다 */}
        {others?.map((x) => (
          <Row key={x.id} title={x.name} note={`오늘 주문하면 ${whenText(x.arrival_on, addDays(x.arrival_on, -x.wait_days))} 와요`} onClick={() => setTo(x)} />
        ))}
        <Row title="새 거래처 적기" note={others?.length ? "목록에 없으면" : "다른 거래처가 아직 없어요"} onClick={() => router.push("/suppliers/new")} />
      </Sheet>
    );
  }
  return (
    <Sheet open over={to.name} title={plan ? (mine ? `고친 대로\n${count(mine, item.stock_unit)} 주문할게요` : plan.order_qty === item.order_qty ? `${count(plan.order_qty, item.stock_unit)} 그대로예요` : `${count(item.order_qty, item.stock_unit)}에서\n${count(plan.order_qty, item.stock_unit)}로 바뀌어요`) : "계산하고 있어요"} onClose={onClose}>
      {error && <Notice tone="hot" text={error} />}
      {plan && (
        <>
          <Row title={fullName(item)} note={`오늘 주문하면 ${whenText(plan.arrival_on, addDays(plan.arrival_on, -plan.wait_today))} 와요`} right={count(qty!, item.stock_unit)} rightNote={won(cost === null ? null : cost! * qty!)} />
          {mine && <Row title="여기서 살 때의 제안" right={count(plan.order_qty, item.stock_unit)} />}
          {/* 글에 쓸 이름과 가격을 모르면 이 자리에서 묻는다 */}
          {!!plan.order_qty && askShop && (
            <div className={s.nameRow}>
              <span className={s.small}>글에 쓸 가게 이름</span>
              <input className={s.field} aria-label="내 가게 이름" autoComplete="off" maxLength={20} value={shop} onChange={(e) => setShop(e.target.value)} />
            </div>
          )}
          {!!plan.order_qty && item.needs_short_name && (
            <div className={s.nameRow}>
              <span className={s.small}>글에 쓸 짧은 이름 (비우면 그대로 써요)</span>
              <input className={s.field} aria-label={`${item.name}의 짧은 이름`} autoComplete="off" maxLength={20} value={short} onChange={(e) => setShort(e.target.value)} />
            </div>
          )}
          {!!plan.order_qty && plan.unit_price === null && (
            <div className={s.nameRow}>
              <span className={s.small}>한 개 가격 (모르면 비워 두세요)</span>
              <input className={s.field} aria-label="한 개 가격" inputMode="numeric" autoComplete="off" maxLength={7} value={price} onChange={(e) => setPrice(e.target.value.replace(/\D/g, ""))} />
            </div>
          )}
          {/* 0개면 주문할 필요가 없다 */}
          <Button disabled={!plan.order_qty || !me.data || (askShop && !shop.trim())} onClick={() => order(cost === null)}>
            {!plan.order_qty ? "지금은 주문하지 않아도 돼요" : askShop && !shop.trim() ? "가게 이름을 적어 주세요" : cost === null ? "가격 묻는 글 만들기" : "이번만 여기서 주문하기"}
          </Button>
          {/* 가격을 비워 뒀을 때만 고른다 */}
          {cost === null && !!plan.order_qty && !!me.data && !(askShop && !shop.trim()) && (
            <Button kind="quiet" onClick={() => order(false)}>
              가격 없이 주문하기
            </Button>
          )}
        </>
      )}
      <Button kind="quiet" onClick={() => setTo(null)}>
        다른 거래처 고르기
      </Button>
    </Sheet>
  );
}
