"use client"; // 고른 값을 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { useState } from "react"; // 화면이 기억하는 값
import { Filter, LedgerRow } from "../../components/Ledger"; // 통장 내역처럼 보이는 줄
import { Heading, Loading, Screen } from "../../components/Screen"; // 화면 틀
import c from "../../components/stock.module.css"; // 재고 화면들의 모양
import { TabBar } from "../../components/TabBar"; // 아래 메뉴
import { monthDay } from "../../lib/format.ts"; // 날짜 문장
import { andMore, rowTotal } from "../../lib/order.ts"; // 이름과 금액
import { ORDER_FILTERS, orderState, type OrderFilter } from "../../lib/stock.ts"; // 주문 상태
import type { OrderSummary } from "../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../lib/useGet.ts"; // 서버에서 읽기

// 주문 기록. 통장 내역처럼 최근 날짜부터 보여 준다
export default function HistoryPage() {
  const router = useRouter(); // 화면 옮기기
  const { data, error, reload } = useGet<{ orders: OrderSummary[] }>("/api/orders");
  const [filter, setFilter] = useState<OrderFilter>("전체"); // 보고 싶은 주문
  if (!data) return <Loading error={error} onRetry={reload} />;
  const rows = data.orders.filter((o) => filter === "전체" || orderState(o).filter === filter); // 보여 줄 주문
  return (
    // 전화로 한 주문은 오른쪽 위에서 적는다
    <Screen foot={<TabBar />}>
      <Heading title="주문 기록" right={{ label: "직접 적기", onClick: () => router.push("/orders/direct") }} />
      <Filter title="보고 싶은 주문" options={ORDER_FILTERS} value={filter} onChange={setFilter} />
      {rows.map((o, i) => {
        const state = orderState(o); // "오는 중"
        const name = o.supplier?.name ?? "거래처 모름"; // 거래처 이름
        const money = rowTotal(o.total, andMore(o.first_item, o.line_count)); // 금액과 첫 상품
        if (o.status === "cancelled") money.right = ""; // 산 것이 없으니 금액도 없다
        return <LedgerRow tall key={o.id} at={`/orders/${o.id}`} on={o.on} before={rows[i - 1]?.on} title={name} {...money} rightNote={state.text} rightNoteTone={state.tone} label={`${monthDay(o.on)} ${name} ${money.note} ${money.right} ${state.text}`} onClick={() => router.push(`/orders/${o.id}`)} />;
      })}
      {!rows.length && <p className={c.ledgerEmpty}>{data.orders.length ? "해당하는 주문이 없어요" : "아직 주문한 적이 없어요"}</p>}
    </Screen>
  );
}
