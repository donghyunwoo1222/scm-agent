"use client"; // 브라우저의 인쇄 창을 연다

import { useParams, useRouter } from "next/navigation"; // 주소 읽기와 화면 옮기기
import { Button } from "../../../../components/Button"; // 인쇄와 돌아가기 버튼
import { OrderPrint } from "../../../../components/OrderPrint"; // 종이에 나올 내용
import s from "../../../../components/order-print.module.css"; // 화면과 인쇄의 모양
import { Loading } from "../../../../components/Screen"; // 읽는 중과 오류
import type { PrintOrder } from "../../../../lib/types.ts"; // 인쇄에 쓰는 자료
import { useGet } from "../../../../lib/useGet.ts"; // 승인한 주문의 인쇄 자료를 읽는다

export default function PrintPage() { // 발주서 미리보기
  const { id } = useParams<{ id: string }>(); // 주문 번호
  const router = useRouter(); // 주문 글로 돌아간다
  const read = useGet<PrintOrder>(`/api/orders/${id}/print`); // 서버에서 승인 여부도 확인한다
  if (!read.data || read.error) return <Loading error={read.error} onRetry={read.reload} />; // 자료가 있을 때만 인쇄한다

  return (
    <main className={s.shell}>
      {/* 인쇄하면 안내와 버튼은 숨긴다 */}
      <div className={s.controls}>
        <Button kind="quiet" onClick={() => window.history.length > 1 ? router.back() : router.replace(`/orders/${id}`)}>돌아가기</Button>
        <p>인쇄 화면에서 ‘PDF로 저장’을 골라 주세요. 머리글과 바닥글은 꺼 주세요.</p>
        <Button onClick={() => window.print()}>인쇄하고 PDF로 저장하기</Button>
        <p>휴대폰에서 인쇄가 안 되면 Chrome이나 Safari에서 이 화면을 열어 주세요. 그래도 안 되면 컴퓨터에서 열어 주세요.</p>
      </div>
      <OrderPrint order={read.data} />
    </main>
  );
}
