"use client"; // 고른 상품과 적은 재고를 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { Notice } from "../../../components/Notice"; // 알림 줄
import { Row } from "../../../components/Row"; // 한 줄
import { Heading, Screen } from "../../../components/Screen"; // 화면 틀
import { StockForm } from "../../../components/StockForm"; // 재고 숫자판
import { errorText, isCode, send } from "../../../lib/api.ts"; // 서버에 보내기
import { fullName, SHOP } from "../../../lib/format.ts"; // 문장
import { BLANK, nameOf, type Typed } from "../../../lib/stock.ts"; // 재고의 규칙
import type { ConflictDetails, MallName, Product, ProductDetail } from "../../../lib/types.ts"; // 서버가 주는 값의 모양

type Left = ConflictDetails["ORDER_LEFT"][number]; // 먼저 끝내야 할 주문

// 쇼핑몰 이름을 to에 합치거나, to가 null이면 따로 뗀다. 저장은 마지막에 한 번만 해서, 중간에 그만두면 아무것도 안 바뀐다
export function MoveName({ product, item, to, onClose, onMoved }: { product: ProductDetail; item: MallName; to: Product | null; onClose: () => void; onMoved: (id: number) => void }) {
  const router = useRouter(); // 화면 옮기기
  const [asked, setAsked] = useState<ConflictDetails["COUNT_NEEDED"]>([]); // 다시 세야 할 상품
  const [turn, setTurn] = useState(0); // 그 가운데 지금 세는 것
  const [typed, setTyped] = useState<Record<number, Typed>>({}); // 세는 순서마다 적은 재고. 새 상품은 아직 번호가 없다
  const [sure, setSure] = useState<number[]>([]); // "며칠치예요. 맞나요?"에 "네"라고 한 순서
  const [doubt, setDoubt] = useState<{ turn: number; days: number; times: number } | null>(null); // 너무 많아 보여 다시 묻는 순서, 며칠치인지, 몇 번째 묻는지
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  const [left, setLeft] = useState<Left | null>(null); // 먼저 끝내야 할 주문
  const mall = `${SHOP[item.channel]} ${fullName(item)}`; // "쿠팡 보온 텀블러"
  const now = asked[turn]; // 지금 세는 상품
  const more = turn + 1 < asked.length && (!doubt || !typed[turn + 1]?.shelf); // 아직 셀 상품이 더 있는지. 다시 묻는 중이면 나머지는 이미 적었다

  // 서버에 옮겨 달라고 한다. 다시 세야 하면 셀 상품을 받아 묻는다
  async function save(sure: number[]) {
    setFailed("");
    setLeft(null);
    const counts = asked.map(({ product_id }, i) => ({ product_id, shelf_qty: Number(typed[i].shelf), unshipped_qty: Number(typed[i].unsent), confirm_unusual: sure.includes(i) }));
    try {
      onMoved((await send<{ product_id: number }>("POST", `/api/sales/items/${item.id}/move`, { from_id: product.id, to_id: to && to.id, counts })).product_id);
    } catch (e) {
      if (isCode(e, "COUNT_NEEDED")) {
        setAsked(e.details as ConflictDetails["COUNT_NEEDED"]);
        setDoubt(null);
        return setTurn(0);
      }
      if (isCode(e, "UNUSUAL_STOCK")) {
        const { product_id, days } = (e.details as ConflictDetails["UNUSUAL_STOCK"])[0]; // 잘못 적은 것 같은 상품
        const at = asked.findIndex((a) => a.product_id === product_id); // 그 상품을 센 순서
        setDoubt((old) => ({ turn: at, days, times: (old?.times ?? 0) + 1 })); // 같은 상품을 또 물어도 경고를 새로 띄운다
        return setTurn(at);
      }
      if (isCode(e, "ORDER_LEFT")) setLeft((e.details as Left[])[0]);
      setFailed(errorText(e));
    }
  }

  // 하나를 적었다. 남은 상품이 있으면 이어서 세고, 없으면 저장한다. yes면 "며칠치예요. 맞나요?"에 "네"라고 한 것이다
  const next = (yes: boolean) => {
    const all = [...sure.filter((i) => i !== turn), ...(yes ? [turn] : [])]; // 고쳤으면 다시 확인받는다
    setSure(all);
    if (more) return setTurn(turn + 1);
    return save(all);
  };

  const notice = failed && <Notice tone="hot" text={failed} action={left ? { label: "주문 보기", onClick: () => router.push(`/orders/${left.order_id}${left.approved ? "/letter" : ""}`) } : undefined} />;

  if (now) {
    const name = fullName(now); // 지금 세는 상품의 이름
    return (
      <Screen
        key={turn}
        title={name}
        onBack={() => (turn ? setTurn(turn - 1) : setAsked([]))}
        foot={
          <>
            {notice}
            <StockForm key={`${turn}-${doubt?.times}`} id={product.id} name={name} typed={typed[turn] ?? BLANK} startDays={doubt?.turn === turn ? doubt.days : 0} more={more} onTyped={(t) => setTyped({ ...typed, [turn]: t })} onSave={next} />
          </>
        }
      >
        <Heading title={asked.length > 1 ? "지금 몇 개 있나요?" : "지금 모두 몇 개 있나요?"} sub={asked.length > 1 ? `나눈 뒤에는 따로 세요. ${asked.length}개 중 ${turn + 1}번째예요` : "두 곳에 나눠 두었으면 더해서 적어 주세요"} />
      </Screen>
    );
  }

  return (
    <Screen
      title={mall}
      onBack={onClose}
      foot={
        <>
          {notice}
          <Button onClick={() => save([])}>{to ? "합치기" : "따로 세기"}</Button>
        </>
      }
    >
      <Heading title={to ? "하나로 합칠까요?" : "따로 셀까요?"} sub={to ? "재고는 하나로 세고, 판매는 더해서 계산해요" : "재고와 판매를 따로 계산해요"} />
      <Row title={fullName(item)} right={SHOP[item.channel]} rightTone="sub" />
      <Row title={to ? nameOf(to) : "새 상품"} right={to ? "합칠 상품" : "따로 세요"} rightTone="ac" />
      {item.leaves && <Notice text={`${nameOf(product)}: 합치면 상품 목록에서 빠져요`} />}
    </Screen>
  );
}
