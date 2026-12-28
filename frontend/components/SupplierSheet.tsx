"use client"; // 적는 값을 기억해야 해서 브라우저에서 돈다

import { useState } from "react"; // 화면이 기억하는 값
import { errorText, isCode, send } from "../lib/api.ts"; // 서버에 보내기
import { guard } from "../lib/guard.ts"; // 두 번 누름 막기
import type { Supplier, SupplierRef } from "../lib/types.ts"; // 거래처의 모양
import { useGet } from "../lib/useGet.ts"; // 서버에서 읽기
import { Button } from "./Button"; // 버튼
import { Notice } from "./Notice"; // 알림 줄
import { Row } from "./Row"; // 한 줄
import { Sheet } from "./Sheet"; // 아래에서 올라오는 창
import s from "./stock.module.css"; // 이 부품의 모양

// 거래처를 고르는 창. onPick이 실패하면 이유를 여기서 보여 준다. 없으면 이름만 적어 새로 만든다. 걸리는 날은 평소 값을 쓴다. 열 때만 그린다
export function SupplierSheet({ title, onPick, onClose }: { title: string; onPick: (supplier: SupplierRef) => unknown; onClose: () => void }) {
  const { data, error, reload } = useGet<{ suppliers: Supplier[] }>("/api/suppliers"); // 전에 적은 거래처
  const [name, setName] = useState(""); // 새 거래처 이름
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유

  // 고른 거래처를 넘긴다. 고르지 않고 이름을 적었으면 새로 만들어 넘긴다
  async function pick(old?: Supplier) {
    setFailed("");
    try {
      await onPick(old ?? (await send<Supplier>("POST", "/api/suppliers", { name: name.trim() })));
    } catch (e) {
      if (isCode(e, "DUPLICATE_SUPPLIER")) reload(); // 다른 기기에서 먼저 적었다. 목록에서 고를 수 있다
      setFailed(errorText(e));
    }
  }

  return (
    <Sheet open title={title} onClose={onClose}>
      {data?.suppliers.map((x) => (
        <Row key={x.id} title={x.name} onClick={() => guard.run(() => pick(x))} />
      ))}
      {error !== undefined && <Notice tone="hot" text={errorText(error)} action={{ label: "다시 불러오기", onClick: reload }} />}
      {/* 목록에 없는 곳 */}
      <input className={s.search} aria-label="새 거래처 이름" placeholder="새 거래처 이름" autoComplete="off" maxLength={20} value={name} onChange={(e) => setName(e.target.value)} />
      {failed && <Notice tone="hot" text={failed} />}
      <div className={s.empty}>
        <Button kind="weak" disabled={!name.trim()} onClick={() => pick()}>
          새로 적기
        </Button>
      </div>
    </Sheet>
  );
}
