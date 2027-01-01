"use client"; // 누르는 일을 다뤄서 브라우저에서 돈다

import c from "../../../components/stock.module.css"; // 목록 간격
import { useRouter } from "next/navigation"; // 화면 옮기기
import { use } from "react"; // 주소의 값 읽기
import { Button } from "../../../components/Button"; // 버튼
import { Row } from "../../../components/Row"; // 한 줄
import { Heading, Loading, Screen } from "../../../components/Screen"; // 화면 틀
import { count } from "../../../lib/format.ts"; // 문장
import { dueIn, nameOf, uncounted } from "../../../lib/stock.ts"; // 재고의 규칙
import type { Me, Product } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기

// 다 센 뒤. 주소의 ids에 방금 센 상품 번호가 들어 있다
export default function CountDonePage({ searchParams }: { searchParams: Promise<{ ids?: string }> }) {
  const ids = (use(searchParams).ids ?? "").split(",").map(Number); // 방금 센 상품
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>("/api/me"); // 오늘 날짜
  const goods = useGet<{ products: Product[] }>("/api/products"); // 센 뒤의 상품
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
  const { today } = me.data;
  const rows = goods.data.products.filter((p) => ids.includes(p.id) && p.stock); // 방금 센 상품
  const due = rows.filter((p) => p.due).length; // 주문할 때가 된 상품 수
  return (
    <Screen
      compact
      title="재고 세기"
      foot={
        <>
          <Button onClick={() => router.replace("/")}>오늘 화면으로</Button>
          {uncounted(goods.data.products).length > 0 && (
            <Button kind="quiet" onClick={() => router.replace("/count")}>
              더 셀래요
            </Button>
          )}
        </>
      }
    >
      <Heading className={c.listHeading} title={<><em>{rows.length}개</em> 세었어요</>} sub={due ? `주문할 때가 된 ${due}개는 오늘 화면에 넣었어요` : "아직 주문할 때가 된 상품은 없어요"} />
      {/* 상품마다 지금 재고와 다음에 주문할 때 */}
      {rows.map((p) => (
        <Row className={c.compactNotes} key={p.id} title={nameOf(p)} note={`지금 ${count(p.stock!.expected, p.set_rule?.unit)}`} right={p.due ? "주문할 때예요" : dueIn(p, today)} rightTone={p.due ? "ac" : "ink"} />
      ))}
    </Screen>
  );
}
