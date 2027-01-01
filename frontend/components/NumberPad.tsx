"use client"; // 누르는 일을 다뤄서 브라우저에서 돈다

import { useEffect, useEffectEvent, useState } from "react"; // 화면이 기억하는 값
import { guard } from "../lib/guard.ts"; // 두 번 누름 막기
import { Icon } from "./Icon"; // 지우기 아이콘
import s from "./ui.module.css"; // 부품의 모양

// 숫자판. 값은 숫자가 아니라 글자로 주고받는다("" = 아직 안 적음)
// 적는 칸이 바뀌면 key를 바꿔 준다. 그래야 새 칸의 첫 숫자가 전에 있던 값을 덮어쓴다
export function NumberPad({ value, maxLength, onChange, className }: { value: string; maxLength: number; onChange: (value: string) => void; className?: string }) {
  const [fresh, setFresh] = useState(true); // 아직 한 번도 안 눌렀는지

  // 숫자 하나를 누른다
  function press(digit: string) {
    guard.release(); // 숫자를 눌렀으면 바로 '다음'을 누를 수 있다
    setFresh(false);
    onChange(fresh || value === "0" ? digit : (value + digit).slice(0, maxLength)); // 처음이면 덮어쓰고, 아니면 뒤에 붙인다
  }

  // 한 글자 지운다
  function erase() {
    guard.release();
    setFresh(false);
    onChange(value.slice(0, -1));
  }

  // PC에서는 자판의 숫자로도 적는다
  const typed = useEffectEvent((e: KeyboardEvent) => {
    const busy = e.ctrlKey || e.metaKey || e.altKey || (e.target as Element).closest("input, textarea, [data-aside]") || document.querySelector("dialog[open]"); // 다른 것을 하는 중인지
    if (busy) return;
    if (/^[0-9]$/.test(e.key)) press(e.key);
    if (e.key === "Backspace") erase();
  });
  useEffect(() => {
    const listen = (e: KeyboardEvent) => typed(e); // 자판을 누를 때마다 부른다
    window.addEventListener("keydown", listen);
    return () => window.removeEventListener("keydown", listen); // 숫자판이 사라지면 그만 듣는다
  }, []);

  return (
    <div className={className ? `${s.pad} ${className}` : s.pad} role="group" aria-label="숫자판">
      {/* 1부터 9까지, 그 아래 가운데에 0 */}
      {["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"].map((d) => (
        <button key={d} type="button" className={d === "0" ? `${s.key} ${s.zero}` : s.key} onClick={() => press(d)}>
          {d}
        </button>
      ))}
      <button type="button" className={s.key} aria-label="한 글자 지우기" onClick={erase}>
        <Icon name="erase" size={26} />
      </button>
    </div>
  );
}

// 지금 무엇을 몇 개 적는지 숫자판 바로 위에 크게 보여 준다
export function NowLine({ name, text }: { name: string; text: string }) {
  return (
    <div className={s.nowLine} aria-live="polite">
      <span className={s.nowName}>{name}</span>
      <span className={s.nowText}>{text}</span>
    </div>
  );
}
