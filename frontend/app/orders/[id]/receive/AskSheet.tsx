"use client"; // 고른 값을 기억해야 해서 브라우저에서 돈다

import { useState } from "react"; // 화면이 기억하는 값
import { Row } from "../../../../components/Row"; // 고를 줄
import { Sheet } from "../../../../components/Sheet"; // 아래에서 올라오는 창
import { StockForm } from "../../../../components/StockForm"; // 재고 숫자판
import { count } from "../../../../lib/format.ts"; // "1,200개"
import { guard } from "../../../../lib/guard.ts"; // 두 번 누름 막기
import { andMore } from "../../../../lib/order.ts"; // "텀블러 외 3가지"
import type { Asked } from "../../../../lib/receive.ts"; // 물을 것
import { BLANK } from "../../../../lib/stock.ts"; // 아직 안 적은 재고

// "지금 센 재고에 들어 있나요?" 여러 상품이면 한 번에 답할 수 있고, 다르면 하나씩 답한다
// onAnswer는 답한 상품들과 답을 준다. 모르면 그 자리에서 다시 세고 onCounted를 부른다
export function AskSheet({ asked, nameOf, onAnswer, onCounted, onClose }: { asked: Asked; nameOf: (a: Asked[number]) => string; onAnswer: (asked: Asked, inCount: boolean) => unknown; onCounted: (asked: Asked[number]) => unknown; onClose: () => void }) {
  const [each, setEach] = useState(asked.length === 1); // 하나씩 답하는지
  const [recount, setRecount] = useState(false); // 다시 세는 중인지
  const [typed, setTyped] = useState(BLANK); // 다시 센 수
  const now = asked[0]; // 지금 묻는 상품
  const list = each ? [now] : asked; // 이번 답이 적용될 상품

  // 답을 넘긴다. 남은 상품이 있으면 이어서 묻는다
  const pick = (inCount: boolean) => guard.run(() => onAnswer(list, inCount));

  if (recount) {
    return (
      <Sheet open over={nameOf(now)} title="지금 모두 몇 개 있나요?" sub="방금 온 것까지 합쳐서 세어 주세요" onClose={onClose}>
        <StockForm
          id={now.product_id}
          name={nameOf(now)}
          typed={typed}
          onTyped={setTyped}
          onSaved={() => {
            setRecount(false); // 다음 상품을 물을 수 있게 되돌린다
            setTyped(BLANK);
            return onCounted(now);
          }}
        />
      </Sheet>
    );
  }
  return (
    <Sheet open over={andMore(nameOf(now), list.length)} title={each ? `지금 센 재고 ${count(now.counted, now.stock_unit)}에\n들어 있나요?` : "센 재고에\n이미 들어 있나요?"} sub="두 번 더하지 않게 확인해요" onClose={onClose}>
      <Row title={each ? "아니요, 센 뒤에 왔어요" : "아니요, 모두 센 뒤에 왔어요"} note="온 수량을 재고에 더해요" onClick={() => pick(false)} />
      <Row title={each ? "네, 들어 있어요" : "네, 모두 들어 있어요"} note="재고는 그대로 둬요" onClick={() => pick(true)} />
      {each ? <Row title="모르겠어요" note="지금 다시 세어 볼게요" onClick={() => setRecount(true)} /> : <Row title="상품마다 달라요" note="하나씩 물어볼게요" onClick={() => setEach(true)} />}
    </Sheet>
  );
}
