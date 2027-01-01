"use client"; // 설정을 읽고 고치는 화면

import { useRouter } from "next/navigation"; // 화면 옮기기
import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../components/Button"; // 버튼
import { LegalLinks } from "../../components/Legal"; // 처리방침과 약관 링크
import { Notice } from "../../components/Notice"; // 오류 안내
import { Row } from "../../components/Row"; // 설정 한 줄
import { Heading, Loading, Screen } from "../../components/Screen"; // 화면 틀
import { Sheet } from "../../components/Sheet"; // 이름, 문의, 로그아웃 창
import { errorText, send } from "../../lib/api.ts"; // 서버에 보내기
import { hourText, number } from "../../lib/format.ts"; // 시간과 개수
import type { AccountSummary, Me } from "../../lib/types.ts"; // 서버 답의 모양
import { useGet } from "../../lib/useGet.ts"; // 서버에서 읽기
import { clearDevice, WithdrawalChoice } from "./Withdrawal"; // 기기 정리와 복구 선택
import s from "./page.module.css"; // 설정 버튼 모양

export default function SettingsPage() {
  const router = useRouter(); // 설정 메뉴에서 이동한다
  const me = useGet<Me>("/api/me"); // 지금 쓰는 가게와 알림
  const account = useGet<AccountSummary>(me.data && !me.data.withdrawal ? "/api/account" : null); // 거래처 수와 문의 주소
  const [panel, setPanel] = useState<"name" | "support" | "logout">(); // 열려 있는 창
  const [name, setName] = useState(""); // 이름에 적는 값
  const [failed, setFailed] = useState(""); // 저장하거나 나가지 못한 이유
  if (me.data?.withdrawal) return <WithdrawalChoice withdrawal={me.data.withdrawal} />; // 복구를 먼저 묻는다
  if (!me.data || !account.data) return <Loading error={me.error ?? account.error} onRetry={() => { me.reload(); account.reload(); }} />; // 읽을 때까지 기다린다

  const shop = me.data.workspace.name; // 저장된 이름
  const { on, hour } = me.data.notify; // 알림 상태와 저장 시간
  const { counts, support_url: support } = account.data; // 거래처 수와 문의 주소

  // 가게 이름만 보낸다
  async function saveName() {
    setFailed(""); // 지난 오류를 지운다
    try {
      await send("PATCH", "/api/workspace", { name: name.trim() }); // 보낼 주문 글에 들어갈 이름
      setPanel(undefined); // 창을 닫는다
      me.reload(); // 바뀐 이름을 읽는다
    } catch (e) {
      setFailed(errorText(e)); // 적은 이름을 둔 채 이유를 보여 준다
    }
  }

  // 이 기기나 모든 기기의 로그인을 끊고, 이 기기의 초안을 정리한다
  async function logout(path: string) {
    setFailed(""); // 지난 오류를 지운다
    try {
      await send("POST", path); // 서버에서 먼저 끊는다
      await clearDevice(); // 이 기기에 남은 내용도 정리한다
      router.replace("/login"); // 로그인 화면으로 간다
    } catch (e) {
      setFailed(errorText(e)); // 실패하면 창에 머문다
    }
  }

  return (
    <Screen onBack={() => router.push("/")} foot={
      <>
        <div className={s.actions}>
          {/* 로그아웃은 왼쪽, 탈퇴는 오른쪽 */}
          <Button kind="quiet" onClick={() => { setFailed(""); setPanel("logout"); }}>로그아웃</Button>
          <Button kind="quiet" onClick={() => router.push("/settings/leave")}>탈퇴</Button>
        </div>
        <LegalLinks />
      </>
    }>
      <Heading title="설정" />
      {/* 설정에서 바꿀 수 있는 항목 */}
      <Row title="가게 이름" note="거래처에 보내는 주문 글에 써요" right={<span className={s.shop}>{shop ?? "자료 없음"}</span>} onClick={() => { setName(shop ?? ""); setFailed(""); setPanel("name"); }} />
      <Row title="거래처" right={`${number(counts.suppliers)}곳`} onClick={() => router.push("/settings/suppliers")} />
      <Row title="알림" note={on ? "켜져 있어요" : "꺼져 있어요"} right={hourText(hour).join(" ")} onClick={() => router.push("/notify?from=settings")} />
      <Row title="계산 기본값" onClick={() => router.push("/settings/defaults")} />
      {support && <Row title="문의하기" onClick={() => setPanel("support")} />}
      {failed && !panel && <Notice tone="hot" text={failed} />}
      <Sheet open={panel === "name"} title="가게 이름" sub="거래처에 보내는 주문 글에 써요" onClose={() => { setFailed(""); setPanel(undefined); }}>
        {/* 로그인한 가게에서만 쓰는 이름 */}
        <input className={s.field} aria-label="가게 이름" autoComplete="organization" maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
        {failed && <Notice tone="hot" text={failed} />}
        <Button disabled={!name.trim() || name.trim() === shop} onClick={saveName}>저장하기</Button>
      </Sheet>
      <Sheet open={panel === "logout"} title="로그아웃할까요?" sub="휴대폰을 잃어버렸거나 다른 PC에서 로그인했다면 모든 기기에서 로그아웃해 주세요" onClose={() => { setFailed(""); setPanel(undefined); }}>
        {/* 둘 다 로그인과 알림을 함께 끊는다 */}
        {failed && <Notice tone="hot" text={failed} />}
        <div className={s.choices}>
          <Button onClick={() => logout("/api/auth/logout")}>이 기기에서 로그아웃</Button>
          <Button kind="quiet" onClick={() => logout("/api/account/logout-all")}>모든 기기에서 로그아웃</Button>
        </div>
      </Sheet>
      <Sheet open={panel === "support" && !!support} title="문의하기" sub="구매자 정보가 든 파일은 올리지 말아 주세요" onClose={() => setPanel(undefined)}>
        {/* 안내를 읽은 뒤에만 바깥 주소를 연다 */}
        <Button onClick={() => { if (support) location.assign(support); }}>문의하기 열기</Button>
        <Button kind="quiet" onClick={() => setPanel(undefined)}>닫기</Button>
      </Sheet>
    </Screen>
  );
}
