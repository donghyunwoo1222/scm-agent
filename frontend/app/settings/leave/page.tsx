"use client"; // 탈퇴 확인 화면을 바꾼다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 아래 버튼
import { Notice } from "../../../components/Notice"; // 안내와 오류
import { Heading, Loading, Screen } from "../../../components/Screen"; // 화면 틀
import { errorText, send } from "../../../lib/api.ts"; // 탈퇴 요청
import { monthDay } from "../../../lib/format.ts"; // 날짜 읽기
import type { AccountSummary, Me } from "../../../lib/types.ts"; // 서버 답의 모양
import { useGet } from "../../../lib/useGet.ts"; // 요약 읽기
import { clearDevice, DataCounts, WithdrawalChoice } from "../Withdrawal"; // 이 기기 정리와 자료 개수

// 탈퇴한 뒤에는 로그인 없이 끝 화면을 보여 준다
export default function LeavePage() {
  const [deletedOn, setDeletedOn] = useState<string>(); // 서버가 확정한 삭제 날짜
  if (!deletedOn) return <LeavePreview onDone={setDeletedOn} />; // 요청하기 전 화면
  return (
    <Screen title="탈퇴" foot={<Button onClick={() => location.replace("/login")}>확인</Button>}>
      {/* 로그아웃 뒤에도 이 안내는 남긴다 */}
      <Heading title="탈퇴했어요" sub="모든 기기에서 로그아웃했어요" />
      <Notice text={`${monthDay(deletedOn)} 전에 다시 로그인하면 자료를 되살릴 수 있어요`} />
    </Screen>
  );
}

// 지워질 내용과 날짜를 확인한다
function LeavePreview({ onDone }: { onDone: (day: string) => void }) {
  const router = useRouter(); // 설정으로 돌아가기
  const me = useGet<Me>("/api/me"); // 탈퇴한 가게인지 확인한다
  const { data, error, reload } = useGet<AccountSummary>(me.data && !me.data.withdrawal ? "/api/account" : null); // 우리 가게의 자료 요약
  const [failed, setFailed] = useState(""); // 탈퇴 요청 오류

  // 서버에서 모든 기기의 로그인을 끊는다
  async function leave() {
    setFailed(""); // 지난 오류를 지운다
    try {
      const result = await send<{ delete_on: string }>("POST", "/api/account/leave"); // 확정한 날짜
      await clearDevice(); // 이 기기에 남은 내용을 지운다
      onDone(result.delete_on); // 서버 조회 화면을 닫는다
    } catch (e) {
      setFailed(errorText(e)); // 실패하면 다시 시도할 수 있다
    }
  }

  if (me.data?.withdrawal) return <WithdrawalChoice withdrawal={me.data.withdrawal} />; // 이미 탈퇴했으면 다시 묻는다
  if (!data) return <Loading error={me.error ?? error} onRetry={() => { me.reload(); reload(); }} />; // 저장된 자료를 먼저 읽는다
  return (
    <Screen title="탈퇴" onBack={() => router.push("/settings")} foot={<Button onClick={leave}>탈퇴하기</Button>}>
      {/* 지워질 날짜와 개수를 먼저 보여 준다 */}
      <Heading title="탈퇴할까요?" sub={`가게 자료는 ${monthDay(data.delete_on)}에 지워요`} />
      <DataCounts counts={data.counts} />
      {data.counts.incoming > 0 && <Notice tone="hot" text={`오는 물건이 ${data.counts.incoming}건 있어요. 거래처에 직접 확인해 주세요`} />}
      <Notice text="모든 기기에서 로그아웃하고 알림과 계산을 멈춰요" />
      {failed && <Notice tone="hot" text={failed} />}
    </Screen>
  );
}
