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
import type { ConflictDetails, Item, Order, Plans, Supplier, SupplierRef } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기

// 이번만 다른 곳에서: 거래처를 고르면 그곳의 걸리는 날로 다시 계산한 수량을 보여 준다. 원래 거래처는 그대로다
// edited는 제안 화면에서 고친 수량이다. 고쳤으면 다시 계산한 값 대신 그 수량으로 주문한다
export function MoveSheet({ item, edited, supplierId, onClose }: { item: Item; edited?: number; supplierId: number; onClose: () => void }) {
  const router = useRouter(); // 화면 옮기기
  const [to, setTo] = useState<SupplierRef | null>(null); // 고른 거래처
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  const list = useGet<{ suppliers: Supplier[] }>("/api/suppliers"); // 거래처 목록
  const plans = useGet<Plans>(to && `/api/plans?product_ids=${item.product_id}&supplier_id=${to.id}`); // 저장하지 않는 미리 보기
  const others = list.data?.suppliers.filter((x) => x.id !== supplierId); // 다른 거래처
  const plan = plans.data?.items[0]; // 그곳에서 살 때의 제안
  const mine = edited && edited !== item.order_qty ? edited : null; // 내가 정한 수량. 안 고쳤으면 null
  const qty = plan && (mine ?? plan.order_qty); // 이번에 주문할 수량
  const error = failed || (list.error ?? plans.error ? errorText(list.error ?? plans.error) : ""); // 보여 줄 문제

  // 이 상품 하나만 그 거래처에 보낼 글로 만든다
  async function order() {
    setFailed("");
    try {
      const made = await send<Order>("POST", "/api/orders/approve", approveBody(to!.id, [{ item: plan!, qty: qty!, price: plan!.unit_price }]));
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
    <Sheet open over={to.name} title={plan ? (mine ? `고친 대로\n${count(mine)} 주문할게요` : plan.order_qty === item.order_qty ? `${count(plan.order_qty)} 그대로예요` : `${count(item.order_qty)}에서\n${count(plan.order_qty)}로 바뀌어요`) : "계산하고 있어요"} onClose={onClose}>
      {error && <Notice tone="hot" text={error} />}
      {plan && (
        <>
          <Row title={fullName(item)} note={`오늘 주문하면 ${whenText(plan.arrival_on, addDays(plan.arrival_on, -plan.wait_today))} 와요`} right={count(qty!)} rightNote={won(plan.unit_price === null ? null : plan.unit_price * qty!)} />
          {mine && <Row title="여기서 살 때의 제안" right={count(plan.order_qty)} />}
          {/* 0개면 주문할 필요가 없다 */}
          <Button disabled={!plan.order_qty} onClick={order}>
            {plan.order_qty ? "이번만 여기서 주문하기" : "지금은 주문하지 않아도 돼요"}
          </Button>
        </>
      )}
      <Button kind="quiet" onClick={() => setTo(null)}>
        다른 거래처 고르기
      </Button>
    </Sheet>
  );
}
