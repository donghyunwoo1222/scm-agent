"use client"; // 적은 재고를 기억해야 해서 브라우저에서 돈다

import { Facts } from "../../../components/Facts"; // 곳마다 한 줄
import { useRouter } from "next/navigation"; // 화면 옮기기
import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { Notice } from "../../../components/Notice"; // 알림 줄
import { Row } from "../../../components/Row"; // 한 줄
import { Band, Heading, Screen } from "../../../components/Screen"; // 화면 틀
import c from "../../../components/stock.module.css"; // 재고 화면들의 모양
import { StockForm } from "../../../components/StockForm"; // 재고 숫자판
import { errorText, isCode, send } from "../../../lib/api.ts"; // 서버에 보내기
import { fullName, salesRows, SHOP } from "../../../lib/format.ts"; // 문장
import { BLANK, nameOf } from "../../../lib/stock.ts"; // 재고의 규칙
import type { ConflictDetails, MallName, Product, ProductDetail } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기
import s from "../../order/order.module.css"; // 주문 화면들의 모양

type Left = ConflictDetails["ORDER_LEFT"][number]; // 먼저 끝내야 할 주문

// 쇼핑몰 이름을 to에 합치거나, to가 null이면 따로 뗀다. 합칠 때는 다시 센 재고까지 한 번에 저장해서, 중간에 그만두면 아무것도 안 바뀐다
export function MoveName({ product, item, to, onClose, onMoved }: { product: ProductDetail; item: MallName; to: Product | null; onClose: () => void; onMoved: (id: number) => void }) {
  const router = useRouter(); // 화면 옮기기
  const { data: after, error, reload } = useGet<Product>(to && `/api/sales/items/${item.id}/move?to_id=${to.id}`); // 합친 뒤의 모습. 서버가 계산한다
  const [counting, setCounting] = useState(false); // 합친 재고를 세는 중인지
  const [typed, setTyped] = useState(BLANK); // 적은 재고
  const [doubt, setDoubt] = useState({ days: 0, times: 0 }); // 너무 많아 보이면 며칠치인지, 몇 번째 묻는지
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  const [left, setLeft] = useState<Left | null>(null); // 먼저 끝내야 할 주문

  // 서버에 옮겨 달라고 한다. 합친 재고를 세야 한다고 하면 묻는다. sure면 "며칠치예요. 맞나요?"에 "네"라고 한 것이다
  async function save(sure = false) {
    setFailed("");
    setLeft(null);
    const counts = counting ? [{ product_id: to!.id, shelf_qty: Number(typed.shelf), unshipped_qty: Number(typed.unsent), confirm_unusual: sure }] : []; // 합친 뒤 센 재고
    try {
      onMoved((await send<{ product_id: number }>("POST", `/api/sales/items/${item.id}/move`, { from_id: product.id, to_id: to && to.id, counts })).product_id);
    } catch (e) {
      if (isCode(e, "COUNT_NEEDED")) return setCounting(true);
      if (isCode(e, "UNUSUAL_STOCK")) return setDoubt({ days: (e.details as ConflictDetails["UNUSUAL_STOCK"])[0].days, times: doubt.times + 1 }); // 또 물어도 경고를 새로 띄운다
      if (isCode(e, "ORDER_LEFT")) setLeft((e.details as Left[])[0]);
      setFailed(errorText(e));
    }
  }

  const notice = failed && <Notice tone="hot" text={failed} action={left ? { label: "주문 보기", onClick: () => router.push(`/orders/${left.order_id}${left.approved ? "/letter" : ""}`) } : undefined} />;

  if (to && counting) {
    return (
      <Screen
        key="count" // 앞 화면과 다른 화면이라 새로 그린다
        title={nameOf(to)}
        onBack={() => setCounting(false)}
        foot={
          <>
            {notice}
            <StockForm key={doubt.times} id={to.id} name={nameOf(to)} rule={to.set_rule?.pending ? null : to.set_rule} typed={typed} startDays={doubt.days} onTyped={setTyped} onSave={save} />
          </>
        }
      >
        <Heading title="지금 모두 몇 개 있나요?" sub="두 곳에 나눠 두었으면 더해서 적어 주세요" />
      </Screen>
    );
  }

  return (
    <Screen
      title={`${SHOP[item.channel]} ${fullName(item)}`}
      onBack={onClose}
      foot={
        <>
          {notice}
          <Button onClick={() => save()}>{to ? "합치기" : "따로 세기"}</Button>
        </>
      }
    >
      <Heading title={to ? "하나로 합칠까요?" : "따로 셀까요?"} sub={to ? "재고는 하나로 세고, 판매는 더해서 계산해요" : "재고와 판매를 따로 계산해요"} />
      {/* 이 이름만 팔던 상품이면 하루 판매량도 보여 준다. 다른 곳에서도 팔면 이 이름만의 수는 모른다 */}
      <Row title={fullName(item)} note={SHOP[item.channel]} right={item.leaves ? product.daily_text : undefined} />
      <Row title={to ? nameOf(to) : "새 상품"} note={to ? "내 상품" : "따로 세요"} right={to?.daily_text} />
      {to && (
        <>
          <Band />
          {error !== undefined && <Notice tone="hot" text={errorText(error)} action={{ label: "다시 불러오기", onClick: reload }} />}
          {after && (
            <div className={c.merged}>
              <p className={s.who}>합치면</p>
              <p className={s.big}>
                <em>{after.daily_text}</em>
              </p>
              {salesRows(after).length > 1 && <Facts rows={salesRows(after).slice(1)} />}
            </div>
          )}
        </>
      )}
      <div className={c.choose}>
        {item.leaves && <Notice text={`${nameOf(product)}: 합치면 상품 목록에서 빠져요`} />}
        {!item.leaves && product.stock && <Notice text="전에 센 재고는 쓰지 않아요. 두 상품을 각각 다시 세어 주세요" />}
      </div>
    </Screen>
  );
}
