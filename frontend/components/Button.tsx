"use client"; // 누르는 일을 다뤄서 브라우저에서 돈다

import { useState, type ReactNode } from "react"; // 화면이 기억하는 값
import { guard } from "../lib/guard.ts"; // 두 번 누름 막기
import s from "./ui.module.css"; // 부품의 모양

// 글자 버튼. main은 화면에 하나뿐인 중요한 일, quiet은 글자만, weak은 연한 파랑
// onClick이 약속(Promise)을 돌려주면 끝날 때까지 잠그고, 끝난 뒤에도 0.5초 동안 다른 Button까지 막는다
export function Button({ kind = "main", busy = false, disabled = false, onClick, children }: { kind?: "main" | "quiet" | "weak"; busy?: boolean; disabled?: boolean; onClick: () => unknown; children: ReactNode }) {
  const [running, setRunning] = useState(false); // 서버의 답을 기다리는 중인지
  // 누르면 할 일
  const press = () =>
    guard.run(async () => {
      const work = onClick(); // 자판을 여는 일처럼 바로 해야 하는 것이 있어 기다리지 않고 시작한다
      if (!(work instanceof Promise)) return; // 바로 끝나는 일이다
      setRunning(true); // 흐리게 보인다
      try {
        await work; // 서버의 답을 기다린다
      } finally {
        setRunning(false); // 실패해도 되돌린다
      }
    });
  return (
    // 기다리는 동안에도 초점을 잃지 않게 disabled 대신 aria-busy로 알린다
    <button type="button" className={s[kind]} disabled={disabled} aria-busy={busy || running} onClick={busy ? undefined : press}>
      {children}
    </button>
  );
}
