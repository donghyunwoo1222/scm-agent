"use client"; // 고른 값을 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { useState } from "react"; // 화면이 기억하는 값
import { Row } from "../../../components/Row"; // 한 줄
import { Loading } from "../../../components/Screen"; // 읽는 동안의 화면
import { Search } from "../../../components/Search"; // 상품 찾기
import { SupplierSheet } from "../../../components/SupplierSheet"; // 거래처 고르기
import { WroteForm } from "../../../components/WroteForm"; // 주문 적기 화면
import { clearDraft, loadDraft, saveDraft } from "../../../lib/draft.ts"; // 적던 내용 보관
import type { Me, Product, SupplierRef } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기

// 직접 주문 적기. 전화로 한 주문처럼 앱이 제안하지 않은 주문을 적는다
export default function DirectPage() {
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>("/api/me"); // 오늘 날짜
  const goods = useGet<{ products: Product[] }>("/api/products"); // 고를 상품
  const [chosen, setChosen] = useState<SupplierRef | null>(null); // 이 화면에서 고른 거래처
  const [open, setOpen] = useState(false); // 거래처를 고르는 창
  const [find, setFind] = useState(""); // 찾는 이름
  if (!me.data || !goods.data) {
    return (
      <Loading
        error={me.error ?? goods.error}
        onRetry={() => {
          me.reload(); // 둘 다 다시 읽는다
          goods.reload();
        }}
      />
    );
  }
  const { account_key, today } = me.data;
  const supplier = chosen ?? loadDraft<SupplierRef>(account_key, "direct-to", today); // 고른 곳, 없으면 적다 만 곳
  return (
    <WroteForm
      key={today} // 날짜가 바뀌면 새로 시작한다. "오늘"로 고른 주문한 날이 하루 밀리지 않게 한다
      title="직접 주문 적기"
      // 상품이 많으면 목록이 길어진다. 이 거래처에서 사던 상품만 먼저 보이고, 나머지는 찾으면 나온다
      items={goods.data.products
        .filter((p) => p.status === "active")
        .map((p) => ({ product_id: p.id, name: p.display_name, option_name: p.option_name, qty: null, stock_unit: p.set_rule?.unit, hidden: !supplier || p.supplier?.id !== supplier.id }))}
      supplierId={supplier?.id ?? null}
      fromSuggestion={false}
      account={account_key}
      slot="direct"
      today={today}
      find={find}
      head={
        <>
          {/* 어디에 주문했는지 먼저 고른다 */}
          <Row title={supplier?.name ?? "어디에 주문했어요?"} note={supplier ? "주문한 거래처" : "거래처를 고르면 사던 상품이 나와요"} action={supplier ? "바꾸기" : "고르기"} onClick={() => setOpen(true)} />
          <Search value={find} onChange={setFind} />
          {open && (
            <SupplierSheet
              title="어디에 주문했어요?"
              onClose={() => setOpen(false)}
              onPick={(x) => {
                setChosen(x);
                saveDraft(account_key, "direct-to", x, today);
                setOpen(false);
              }}
            />
          )}
        </>
      }
      onBack={() => router.push("/history")}
      onDone={(order) => {
        clearDraft(account_key, "direct-to");
        router.replace(`/orders/${order.id}`); // 잘못 적었으면 거기서 취소한다
      }}
    />
  );
}
