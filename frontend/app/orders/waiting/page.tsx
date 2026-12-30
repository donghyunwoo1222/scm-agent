"use client"; // 누르는 일을 다뤄서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { Row } from "../../../components/Row"; // 한 줄
import u from "../../../components/ui.module.css"; // 목록의 시안 간격
import { Heading, Loading, Screen } from "../../../components/Screen"; // 화면 틀
import { rowTotal } from "../../../lib/order.ts"; // 금액과 설명
import type { Today } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기

// 아직 안 보낸 글. 만들어 두고 거래처에 보내지 않은 주문을 모두 보여 준다
export default function WaitingPage() {
  const router = useRouter(); // 화면 옮기기
  const { data, error, reload } = useGet<Today>("/api/today");
  if (!data) return <Loading error={error} onRetry={reload} />;
  const many = data.waiting.length; // 안 보낸 글의 수
  const asks = data.waiting.some((w) => w.asks_price); // 가격을 묻는 중인 주문이 있는지
  const what = asks ? "아직 안 끝난 주문" : "아직 안 보낸 글"; // 목록을 부르는 말
  return (
    <Screen title={what} onBack={() => router.push("/")}>
      <Heading title={many ? <>{`${what}이\n`}<em>{many}개</em> 있어요</> : "모두 보냈어요"} sub={many ? asks ? "눌러서 어떻게 됐는지 알려 주세요" : "보냈으면 눌러서 알려 주세요" : undefined} />
      {many > 0 && <div className={u.gap} aria-hidden="true" />}
      {/* 거래처마다 한 줄 */}
      {data.waiting.map((w) => (
        <Row className={u.tallRow} key={w.order_id} title={w.supplier?.name ?? "거래처 모름"} {...rowTotal(w.total, w.asks_price && w.total.unknown_count ? `${w.line_count}가지, 가격 묻는 중` : `${w.line_count}가지`)} onClick={() => router.push(`/orders/${w.order_id}/letter`)} />
      ))}
    </Screen>
  );
}
