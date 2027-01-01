"use client"; // 누르는 일을 다뤄서 브라우저에서 돈다

import { useParams } from "next/navigation"; // 주소의 거래처 번호
import { useEffect } from "react"; // 화면이 그려진 뒤 할 일
import { Loading } from "../../../../components/Screen"; // 읽는 동안의 화면
import { WroteForm } from "../../../../components/WroteForm"; // 주문 적기 화면
import { forget, nextPlace, seenLines } from "../../../../lib/order.ts"; // 다음에 갈 곳
import { keepTold } from "../../Told"; // 다음 화면에 넘길 말
import { useOrder } from "../../useOrder.ts"; // 주문 제안 자료

// 이미 주문했어요. 제안한 상품과, 이번 주문에 넣은 곧 주문할 상품을 보여 준다
export default function WrotePage() {
  const id = Number(useParams().supplierId); // 거래처 번호
  const { router, me, today, group, draft, picks, error, change, reload } = useOrder(id);
  const none = !!today && !group; // 적을 상품이 없다

  useEffect(() => {
    if (none) router.replace(`/order/${id}`); // 주소로 바로 열었거나 이미 적었다
  }, [none, router, id]);
  if (!me || !today || !group) return <Loading error={error} onRetry={reload} />;

  return (
    <WroteForm
      key={today.today} // 날짜가 바뀌면 새로 시작한다. "오늘"로 고른 주문한 날이 하루 밀리지 않게 한다
      title="이미 주문했어요"
      items={picks.map(({ item, qty }) => ({ product_id: item.product_id, name: item.name, option_name: item.option_name, qty, stock_unit: item.stock_unit }))}
      supplierId={id}
      fromSuggestion
      account={me.account_key}
      slot={`wrote:${id}`}
      today={today.today}
      onBack={() => router.replace(`/order/${id}`)}
      onDone={(order) => {
        change(forget(draft, order.lines.map((l) => l.product_id), true)); // 고친 수량이 다음 제안에 섞이지 않게 지운다
        keepTold({ text: `주문 ${order.lines.length}가지를 적었어요`, path: `/api/orders/${order.id}/cancel`, body: seenLines(order.lines), back: `/order/${id}` }); // 잘못 적었으면 되돌린다
        router.replace(nextPlace(today, id)); // 다음 거래처나 오늘 화면으로
      }}
    />
  );
}
