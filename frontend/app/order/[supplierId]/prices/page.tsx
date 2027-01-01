"use client"; // 적는 값을 기억해야 해서 브라우저에서 돈다

import { useParams } from "next/navigation"; // 주소의 거래처 번호
import { useEffect, useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../../components/Button"; // 버튼
import { Notice } from "../../../../components/Notice"; // 알림 줄
import { NowLine, NumberPad } from "../../../../components/NumberPad"; // 숫자판
import { EntryRow } from "../../../../components/Row"; // 적는 줄
import { Heading, Loading, Screen } from "../../../../components/Screen"; // 화면 틀
import { Sheet } from "../../../../components/Sheet"; // 아래에서 올라오는 창
import { fullName, won } from "../../../../lib/format.ts"; // 문장
import { setCount } from "../../../../lib/setUnits.ts"; // 단가와 같은 수량 단위
import ui from "../../../../components/ui.module.css"; // 부품의 모양
import { useOrder } from "../../useOrder.ts"; // 주문 제안 자료

// 가격 적기. 모르면 건너뛰고, 거래처에 가격부터 물을지 고른다
export default function PricesPage() {
  const id = Number(useParams().supplierId); // 거래처 번호
  const { router, me, today, picks, draft, failed, error, change, go, reload } = useOrder(id);
  const [at, setAt] = useState<number | null>(null); // 지금 적는 상품
  const [asking, setAsking] = useState(false); // 가격을 모르는 채 다 적어서 어떤 글을 만들지 묻는 중인지
  const rows = picks.filter((p) => p.item.unit_price === null); // 가격을 모르는 상품
  const empty = (id: number) => !(id in draft.price); // 아직 안 물은 상품
  const now = rows.find((p) => p.item.product_id === at) ?? rows.find((p) => empty(p.item.product_id)) ?? rows[0]; // 고른 상품, 없으면 덜 적은 첫 상품
  const nothing = !!me && !!today && !rows.length; // 물을 것이 없다

  useEffect(() => {
    if (nothing) router.replace(`/order/${id}`); // 주소로 바로 열었거나 이미 끝난 화면이다
  }, [nothing, router, id]);
  if (!me || !today || !now) return <Loading error={error} onRetry={reload} />;

  const here = now.item.product_id; // 지금 적는 상품 번호
  const left = rows.filter((p) => p.item.product_id !== here && empty(p.item.product_id)); // 이것 말고 덜 적은 상품

  // 숫자판으로 적는다. 0원은 적지 않은 것으로 본다
  function type(text: string) {
    setAt(here); // 적기 시작해도 다음 상품으로 넘어가지 않게 붙잡는다
    change({ price: { ...draft.price, [here]: Number(text) || null } });
  }

  // 적은 가격을 남기고 다음 상품으로, 다 적었으면 글을 만든다
  function next(skipAll = false) {
    const skipped = skipAll ? Object.fromEntries(left.map((p) => [p.item.product_id, null])) : {}; // 나머지는 모르는 것으로 둔다
    const saved = change({ price: { ...draft.price, [here]: now.price, ...skipped } }); // 비웠으면 null
    if (!skipAll && left.length) return setAt(left[0].item.product_id);
    if (rows.some((p) => !saved.price[p.item.product_id])) return setAsking(true); // 아직 모르는 가격이 있다
    return go({ from: "step", named: true, asks: false }, saved);
  }

  // 고른 글을 만든다. 실패하면 이유가 보이게 창부터 닫는다
  function make(asks: boolean) {
    setAsking(false);
    return go({ from: "step", named: true, asks });
  }

  return (
    <Screen
      title="보낼 글"
      onBack={() => router.replace(`/order/${id}`)}
      foot={
        <>
          {failed && <Notice tone="hot" text={failed} />}
          <NowLine name={fullName(now.item)} text={now.price === null ? "얼마" : won(now.price)} />
          <NumberPad key={here} value={now.price === null ? "" : String(now.price)} maxLength={7} onChange={type} />
          <Button onClick={() => next()}>{now.price === null ? "건너뛰기" : "다음"}</Button>
          {left.length > 1 && (
            <Button kind="quiet" onClick={() => next(true)}>
              나머지는 몰라요
            </Button>
          )}
        </>
      }
    >
      <Heading title={now.item.stock_unit === "set" ? "한 세트에 얼마예요?" : "한 개에 얼마예요?"} sub="배송비는 빼고 실제로 내는 값이에요. 모르면 비워 두세요" />
      {/* 가격을 모르는 상품 */}
      {rows.map(({ item, qty, price }) => (
        <EntryRow
          key={item.product_id}
          id={`p${item.product_id}`}
          selected={item.product_id === here}
          title={fullName(item)}
          note={price === null ? setCount(qty, item.stock_unit) : `${setCount(qty, item.stock_unit)}, 모두 ${won(qty * price)}`}
          right={price === null ? "얼마" : won(price)}
          rightTone={price === null ? "sub" : "ink"}
          label={`${fullName(item)} ${item.stock_unit === "set" ? "한 세트" : "한 개"} 가격, ${price === null ? "아직 안 적음" : won(price)}`}
          onClick={() => setAt(item.product_id)}
        />
      ))}
      {/* 가격을 모두 알면 나오지 않는다 */}
      {asking && (
        <Sheet open title={"가격을 모르는 상품이\n있어요"} sub="거래처에 먼저 물어볼 수 있어요" onClose={() => setAsking(false)}>
          <div className={ui.sheetGap} />
          <Button onClick={() => make(true)}>가격 묻는 글 만들기</Button>
          <Button kind="quiet" onClick={() => make(false)}>
            가격 없이 주문하기
          </Button>
        </Sheet>
      )}
    </Screen>
  );
}
