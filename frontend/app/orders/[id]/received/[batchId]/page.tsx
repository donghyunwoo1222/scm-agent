"use client"; // 글을 복사할 때 브라우저를 쓴다

import { useParams, useRouter } from "next/navigation"; // 주소 읽기와 화면 옮기기
import { useState } from "react"; // 복사 결과를 기억한다
import { Button } from "../../../../../components/Button"; // 복사 버튼
import { copyText, LetterBox } from "../../../../../components/LetterBox"; // 글과 복사 방법
import { Notice } from "../../../../../components/Notice"; // 글이 없을 때 알린다
import { Heading, Loading, Screen } from "../../../../../components/Screen"; // 화면 틀
import type { Order } from "../../../../../lib/types.ts"; // 주문에 보관한 글의 모양
import { useGet } from "../../../../../lib/useGet.ts"; // 서버에서 주문을 읽는다

export default function ReceiptLetterPage() { // 주문 내역에서 누른 글
  const { id, batchId } = useParams<{ id: string; batchId: string }>(); // 주문과 도착 묶음 번호
  const router = useRouter(); // 주문 내역으로 돌아간다
  const read = useGet<Order>(`/api/orders/${id}`); // 로그인한 가게의 주문을 읽는다
  const [copied, setCopied] = useState<boolean | null>(null); // 복사 성공 여부
  if (!read.data || read.error) return <Loading error={read.error} onRetry={read.reload} />; // 기다리거나 다시 읽는다
  const letter = read.data.receipt_letters.find((item) => item.batch_id === batchId); // 누른 묶음의 원문
  const back = () => router.replace(`/orders/${id}`); // 내역으로 돌아간다

  if (!letter) return <Screen title="보낼 글" onBack={back}><Notice text="보낼 글이 없어요" /></Screen>; // 되돌린 도착도 여기로 온다
  return (
    <Screen
      title="보낼 글"
      onBack={back}
      foot={<Button onClick={async () => setCopied(await copyText(letter.message))}>{copied ? "복사했어요" : "글 복사하기"}</Button>}
    >
      {/* 받은 날 적은 글을 그대로 보여 준다 */}
      <Heading title={"이 글을 보내\n거래처에 알리세요"} sub="문자나 카카오톡으로 보내면 돼요" />
      <LetterBox text={letter.message} failed={copied === false} />
    </Screen>
  );
}
