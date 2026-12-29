"use client"; // 누르는 일을 다뤄서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { Row } from "../../../components/Row"; // 한 줄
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
  return (
    <Screen title="아직 안 보낸 글" onBack={() => router.push("/")}>
      <Heading title={many ? <>{"아직 안 보낸 글이\n"}<em>{many}개</em> 있어요</> : "모두 보냈어요"} sub={many ? "보냈으면 눌러서 알려 주세요" : undefined} />
      {/* 거래처마다 한 줄 */}
      {data.waiting.map((w) => (
        <Row key={w.order_id} title={w.supplier?.name ?? "거래처 모름"} {...rowTotal(w.total, `${w.line_count}가지`)} onClick={() => router.push(`/orders/${w.order_id}/letter`)} />
      ))}
    </Screen>
  );
}
