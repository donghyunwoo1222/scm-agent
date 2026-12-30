"use client"; // 탈퇴와 복구 선택을 기억한다

import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../components/Button"; // 버튼
import { Notice } from "../../components/Notice"; // 안내
import { Row } from "../../components/Row"; // 이름과 수량
import { Heading, Loading, Screen } from "../../components/Screen"; // 화면 틀
import { Sheet } from "../../components/Sheet"; // 마지막 확인
import { errorText, send, takeBack } from "../../lib/api.ts"; // 요청과 로그인 전에 보던 주소
import { clearAllDrafts } from "../../lib/draft.ts"; // 기기에 남긴 초안 정리
import { monthDay, number } from "../../lib/format.ts"; // 날짜와 수량
import { dropPush } from "../../lib/push.ts"; // 이 기기의 구독 정리
import type { AccountSummary, Me } from "../../lib/types.ts"; // 서버 답의 모양
import { useGet } from "../../lib/useGet.ts"; // 서버에서 읽기

// 두 화면에서 같은 자료 수를 보여 준다
export function DataCounts({ counts }: { counts: AccountSummary["counts"] }) {
  return (
    <>
      {/* 자료 이름은 왼쪽, 저장된 개수는 오른쪽 */}
      <Row title="상품과 재고" right={`${number(counts.products)}개`} />
      <Row title="거래처" right={`${number(counts.suppliers)}곳`} />
      <Row title="주문 기록" right={`${number(counts.orders)}건`} />
    </>
  );
}

// 로그아웃이 끝난 기기에 남은 내용을 정리한다
export async function clearDevice() {
  takeBack(); // 다시 로그인해도 옛 주소로 가지 않는다
  clearAllDrafts(); // 이 기기에 적던 내용을 비운다
  await dropPush().catch(() => {}); // 서버에서 끊은 구독도 기기에서 정리한다
}

// 로그인 뒤 복구 여부를 먼저 묻는다
export function WithdrawalChoice({ withdrawal }: { withdrawal: NonNullable<Me["withdrawal"]> }) {
  const { data, error, reload } = useGet<AccountSummary>("/api/account"); // 보관 중인 자료
  const [confirm, setConfirm] = useState(false); // 지금 지우기 전 마지막 확인
  const [failed, setFailed] = useState(""); // 선택을 저장하지 못한 이유
  const deadline = monthDay(withdrawal.delete_on); // 화면에서 읽을 날짜

  // 서버가 선택을 처리한 뒤에만 오늘 화면으로 간다
  async function choose(reset: boolean) {
    setFailed(""); // 지난 오류를 지운다
    try {
      if (reset) {
        await send("POST", "/api/account/reset", { confirm: true }); // 두 번째 확인을 보낸다
        await clearDevice(); // 처음 시작할 때 지난 초안을 정리한다
      } else {
        await send("POST", "/api/account/restore"); // 가게 자료를 다시 연다
        takeBack(); // 복구 안내가 있는 오늘 화면을 먼저 연다
      }
      location.replace(reset ? "/" : "/?restored=1"); // 저장된 상태를 다시 읽는다
    } catch (e) {
      setFailed(errorText(e)); // 같은 선택을 다시 할 수 있다
    }
  }

  if (!data) return <Loading error={error} onRetry={reload} />; // 자료를 읽고 나서 묻는다
  return (
    <Screen title="다시 로그인했어요" foot={withdrawal.can_restore && (
      <>
        {/* 복구를 먼저 고를 수 있어요 */}
        <Button onClick={() => choose(false)}>자료 되살리기</Button>
        <Button kind="quiet" onClick={() => { setFailed(""); setConfirm(true); }}>지우고 새로 시작하기</Button>
      </>
    )}>
      {/* 선택하는 날짜가 지났으면 삭제 날짜만 안내한다 */}
      <Heading title={withdrawal.can_restore ? "남겨 둔 자료를 되살릴까요?" : "자료를 되살릴 수 있는 때가 지났어요"} sub={`${deadline}에 자료를 지워요`} />
      {withdrawal.can_restore && <DataCounts counts={data.counts} />}
      {failed && !confirm && <Notice tone="hot" text={failed} />}
      <Sheet open={confirm} title="가게 자료를 지금 지울까요?" sub="상품, 거래처, 주문 기록을 지워요. 지운 자료는 다시 되살릴 수 없어요" onClose={() => setConfirm(false)}>
        {/* 한 번 더 눌렀을 때만 바로 지운다 */}
        {failed && <Notice tone="hot" text={failed} />}
        <Button onClick={() => choose(true)}>지우고 새로 시작하기</Button>
        <Button kind="quiet" onClick={() => setConfirm(false)}>취소</Button>
      </Sheet>
    </Screen>
  );
}
