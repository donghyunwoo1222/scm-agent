"use client"; // 적는 값을 기억해야 해서 브라우저에서 돈다

import { useParams, useRouter } from "next/navigation"; // 화면 옮기기와 주소의 값
import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { DaysSheet, useArrival, type Days } from "../../../components/DaysSheet"; // 며칠 만에 오는지
import { Notice } from "../../../components/Notice"; // 알림 줄
import { Row } from "../../../components/Row"; // 한 줄
import { Loading, Screen, Section } from "../../../components/Screen"; // 화면 틀
import { Segment } from "../../../components/Segment"; // 여럿 가운데 하나
import { errorText, send } from "../../../lib/api.ts"; // 서버에 보내기
import { arrive, SPAN_TEXT } from "../../../lib/format.ts"; // 문장
import type { Me, Supplier } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기
import s from "../../order/order.module.css"; // 주문 화면들의 모양
import { SupplierClosures } from "./SupplierClosures"; // 거래처의 쉬는 날

type Edit = Partial<Pick<Supplier, "name" | "span_days" | "min_order_amount"> & Days>; // 고친 칸만 담는다

// 거래처 고치기. 주소가 /suppliers/new면 새로 적는다
export default function SupplierPage() {
  const id = useParams().id; // 거래처 번호 또는 new
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>("/api/me"); // 사업장 기본값
  const list = useGet<{ suppliers: Supplier[] }>("/api/suppliers"); // 거래처 목록
  const [edit, setEdit] = useState<Edit>({}); // 고친 칸
  const [open, setOpen] = useState(false); // 걸리는 날을 고치는 창
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유

  const old = list.data?.suppliers.find((x) => String(x.id) === id); // 고칠 거래처
  const usual = me.data?.workspace; // 거래처 칸이 비어 있으면 쓰는 값
  const now = { ...old, ...edit }; // 고친 칸을 덮어쓴 지금 모습
  const lead: Days = {
    lead_days: now.lead_days ?? usual?.lead_days ?? 0, // 거래처 값, 없으면 사업장 값
    count_weekends: (now.lead_days == null ? usual?.count_weekends : now.count_weekends) ?? null, // 날수를 가져온 곳에서 함께 가져온다
    delivers_weekend: now.delivers_weekend ?? usual?.delivers_weekend ?? null,
  };
  const arrival = useArrival(lead, old?.id); // 오늘 주문하면 오는 날을 쉬는 날까지 반영해 미리 본다
  const changedLead = "lead_days" in edit; // 배송 설정을 고르는 중에는 미리 볼 날짜를 쓴다
  const arrivalOn = old && !changedLead ? old.arrival_on : arrival.data?.arrival_on; // 저장된 날짜에는 쉬는 날도 반영된다
  if (!me.data || !list.data) {
    return (
      <Loading
        error={me.error ?? list.error}
        onRetry={() => {
          me.reload(); // 둘 다 다시 읽는다
          list.reload();
        }}
      />
    );
  }

  const leave = () => (history.length > 1 ? router.back() : router.replace("/")); // 보던 화면으로 돌아간다
  if (!old && id !== "new") {
    return (
      // 없는 번호다
      <Screen title="거래처" onBack={leave}>
        <Notice text="거래처를 찾을 수 없어요" />
      </Screen>
    );
  }
  const stuck = !now.name?.trim() ? "거래처 이름을 적어 주세요" : !Object.keys(edit).length ? "고친 것이 없어요" : ""; // 저장할 수 없는 이유

  // 고친 칸만 저장한다. 수량은 제안 화면을 열 때 다시 계산된다
  async function save() {
    setFailed("");
    try {
      await send(old ? "PATCH" : "POST", old ? `/api/suppliers/${old.id}` : "/api/suppliers", edit);
      leave();
    } catch (e) {
      setFailed(errorText(e)); // 적은 것은 그대로 둔다
    }
  }

  return (
    <Screen
      title={old ? "거래처" : "새 거래처"}
      onBack={leave}
      foot={
        <>
          {failed && <Notice tone="hot" text={failed} />}
          <Button disabled={!!stuck} onClick={save}>
            {stuck || "저장"}
          </Button>
        </>
      }
    >
      <Section>거래처 이름</Section>
      <input className={s.field} aria-label="거래처 이름" placeholder="예: 2층 그릇집" autoComplete="off" maxLength={20} value={now.name ?? ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
      <Section>도착까지 걸리는 날</Section>
      <Row title={`${lead.lead_days}일 만에 와요${lead.delivers_weekend ? ", 주말에도 와요" : ""}`} note={arrivalOn ? arrive(arrivalOn, me.data.today) : " "} action="바꾸기" onClick={() => setOpen(true)} />{/* 쉬는 날을 반영한 도착일 */}
      {old && <SupplierClosures key={old.id} supplierId={old.id} onChange={() => { list.reload(); arrival.reload(); }} />}{/* 저장한 도착일과 미리 보기를 함께 갱신한다 */}
      <Section>한 번에 사는 양</Section>
      {/* 아무 데도 고르지 않았으면 서버는 2주로 계산한다 */}
      <Segment label="한 번에 사는 양" value={now.span_days ?? usual!.span_days ?? 14} onChange={(span_days) => setEdit({ ...edit, span_days })} options={[7, 14, 30].map((value) => ({ value, label: SPAN_TEXT[value] }))} />
      <Section>최소 주문 금액</Section>
      <label className={s.money}>
        {/* 비우면 최소 주문 금액이 없는 것이다 */}
        <input
          className={s.field}
          aria-label="최소 주문 금액"
          inputMode="numeric"
          autoComplete="off"
          placeholder="없으면 비워 두세요"
          value={now.min_order_amount?.toLocaleString("ko-KR") ?? ""}
          onChange={(e) => setEdit({ ...edit, min_order_amount: Number(e.target.value.replace(/\D/g, "").slice(0, 9)) || null })}
        />
        {now.min_order_amount != null && <span>원</span>}
      </label>
      {open && (
        // 걸리는 날과 주말을 고치는 창에도 쉬는 날을 반영한다
        <DaysSheet
          supplierId={old?.id}
          leadDays={lead.lead_days}
          countWeekends={lead.count_weekends}
          deliversWeekend={lead.delivers_weekend}
          onClose={() => setOpen(false)}
          onSave={(days) => {
            setEdit({ ...edit, ...days });
            setOpen(false);
          }}
        />
      )}
    </Screen>
  );
}
