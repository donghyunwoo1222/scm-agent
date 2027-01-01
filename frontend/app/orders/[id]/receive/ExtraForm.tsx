"use client"; // 적는 값을 기억해야 해서 브라우저에서 돈다

import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../../components/Button"; // 버튼
import { NowLine, NumberPad } from "../../../../components/NumberPad"; // 숫자판
import { Row } from "../../../../components/Row"; // 한 줄
import { Heading, Loading, Screen, Section } from "../../../../components/Screen"; // 화면 틀
import { Search } from "../../../../components/Search"; // 상품 찾기
import { Segment } from "../../../../components/Segment"; // 여럿 가운데 하나
import { count } from "../../../../lib/format.ts"; // "1,200개"
import { nameOf } from "../../../../lib/stock.ts"; // 이름과 옵션
import type { Product, ReceivingDraft } from "../../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../../lib/useGet.ts"; // 서버에서 읽기

export type Extra = ReceivingDraft["extras"][number]; // 주문하지 않았는데 온 상품

// 주문에 없는 상품. 상품을 고르고 수량과 팔지 돌려보낼지를 적는다
// old는 고치는 중인 것(없으면 새로 적는다), taken은 이미 목록에 있는 상품이다
export function ExtraForm({ old, taken, supplierId, onSave, onDrop, onBack }: { old?: Extra; taken: number[]; supplierId?: number; onSave: (extra: Extra) => void; onDrop?: () => void; onBack: () => void }) {
  const { data, error, reload } = useGet<{ products: Product[] }>("/api/products"); // 고를 상품
  const [what, setWhat] = useState<Pick<Extra, "product_id" | "name"> | null>(old ?? null); // 고른 상품
  const [qty, setQty] = useState(old ? String(old.qty) : ""); // 온 수량
  const [keep, setKeep] = useState<boolean | null>(old?.keep ?? null); // 팔지 돌려보낼지. 아직 안 골랐으면 null
  const [find, setFind] = useState(""); // 찾는 이름
  if (!data) return <Loading error={error} onRetry={reload} />;

  if (what) {
    const stuck = !Number(qty) ? "몇 개 왔는지 적어 주세요" : keep === null ? "어떻게 할지 골라 주세요" : ""; // 아직 못 적는 이유
    return (
      <Screen
        title="주문에 없는 상품"
        onBack={old ? onBack : () => setWhat(null)}
        right={onDrop && { label: "빼기", onClick: onDrop }}
        foot={
          <>
            {/* 등록하지 않은 상품은 돌려보내기만 할 수 있다 */}
            {what.product_id !== null && (
              <Segment
                label="어떻게 할까요?"
                value={keep === null ? null : keep ? "keep" : "back"}
                onChange={(v) => setKeep(v === "keep")}
                options={[
                  { value: "keep", label: "팔게요" },
                  { value: "back", label: "돌려보낼게요" },
                ]}
              />
            )}
            <NowLine name={what.name!} text={qty ? count(Number(qty), data.products.find((p) => p.id === what.product_id)?.set_rule?.unit) : "몇 개"} />
            <NumberPad value={qty} maxLength={5} onChange={setQty} />
            <Button disabled={!!stuck} onClick={() => onSave({ product_id: what.product_id, name: what.name, qty: Number(qty), keep: keep! })}>
              {stuck || "확인"}
            </Button>
          </>
        }
      >
        <Heading title={"몇 개 왔고,\n어떻게 할까요?"} sub={what.product_id === null ? "등록하지 않은 상품이라 거래처에 보낼 글에만 적어요" : "팔 것만 재고에 넣고, 돌려보낼 것은 거래처에 보낼 글에 적어요"} />
      </Screen>
    );
  }

  const word = find.trim(); // 찾는 글자
  const rest = data.products.filter((p) => p.status === "active" && !taken.includes(p.id)); // 아직 안 적은 상품
  const shown = rest.filter((p) => (word ? nameOf(p).includes(word) : p.supplier?.id === supplierId)); // 찾기 전에는 이 거래처에서 사던 상품만
  return (
    <Screen title="주문에 없는 상품" onBack={onBack}>
      <Heading title="무엇이 왔나요?" sub="주문하지 않았는데 온 상품을 골라 주세요" />
      <Search value={find} onChange={setFind} />
      {(word || shown.length > 0) && <Section>{word ? `찾은 상품 ${shown.length}개` : "이 거래처에서 사던 상품"}</Section>}
      {shown.map((p) => (
        <Row key={p.id} title={nameOf(p)} onClick={() => setWhat({ product_id: p.id, name: nameOf(p) })} />
      ))}
      {/* 목록에 없는 상품은 찾던 글자를 이름으로 쓴다 */}
      {word && (
        <Row
          title={`목록에 없어요: ${word}`}
          note="돌려보낼 것으로 적어요"
          onClick={() => {
            setWhat({ product_id: null, name: word });
            setKeep(false);
          }}
        />
      )}
    </Screen>
  );
}
