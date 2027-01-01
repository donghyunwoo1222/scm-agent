import { count, monthDay } from "../lib/format.ts"; // 기존 수량과 날짜 표기
import type { PrintOrder } from "../lib/types.ts"; // 발주서에 쓰는 자료
import s from "./order-print.module.css"; // 인쇄할 종이의 모양

const ROWS_PER_PAGE = 22; // 시안의 한 장당 상품 줄 수
const MISSING = "자료 없음"; // 값이 비었을 때 보여 주는 말

export function OrderPrint({ order }: { order: PrintOrder }) { // 화면과 인쇄에 같은 발주서를 쓴다
  const date = order.date ? `${order.date.slice(0, 4)}년 ${monthDay(order.date)}` : MISSING; // 받은 날짜를 한국어로 보여 준다
  const pages = Array.from({ length: Math.ceil(order.lines.length / ROWS_PER_PAGE) }, (_, i) => // 한 장씩 나눈다
    order.lines.slice(i * ROWS_PER_PAGE, (i + 1) * ROWS_PER_PAGE), // 이 장에 들어가는 상품
  );

  return (
    <article className={s.document} aria-labelledby="order-print-title">
      {/* 발주서에는 가게와 날짜, 상품 표를 넣는다 */}
      <h1 id="order-print-title">발주서</h1>
      <dl className={s.meta}>
        {/* 거래처가 받는 종이라 모르는 가게 이름은 줄째 뺀다 */}
        {order.shop_name && <div><dt>가게 이름</dt><dd>{order.shop_name}</dd></div>}
        <div><dt>날짜</dt><dd>{date}</dd></div>
      </dl>
      <table className={s.table}>
        <thead>
          <tr><th scope="col">상품</th><th scope="col">옵션</th><th scope="col">수량</th></tr>
        </thead>
        {/* 종이가 넘어가도 상품 한 줄이 잘리지 않게 한다 */}
        {pages.map((lines, page) => (
          <tbody key={page}>
            {lines.map((line, index) => (
              <tr key={index}><td>{line.name || MISSING}</td><td>{line.option}</td><td>{count(line.qty, line.stock_unit)}</td></tr>
            ))}
          </tbody>
        ))}
      </table>
    </article>
  );
}
