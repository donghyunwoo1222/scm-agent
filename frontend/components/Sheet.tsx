"use client"; // 창을 여는 브라우저 기능을 쓴다

import { useLayoutEffect, useRef, type ReactNode } from "react"; // 화면이 그려진 뒤 할 일
import s from "./ui.module.css"; // 부품의 모양

type Props = { title: string; sub?: string; over?: string; onClose: () => void; children: ReactNode }; // over는 제목 위 작은 글자

// 아래에서 올라오는 창. 바깥을 누르거나 Esc를 누르면 닫힌다. 닫히면 안에서 고르던 값도 사라진다
export function Sheet({ open, ...props }: Props & { open: boolean }) {
  return open ? <Opened {...props} /> : null;
}

// 열려 있는 창
function Opened({ title, sub, over, onClose, children }: Props) {
  const box = useRef<HTMLDialogElement>(null); // 창
  const heading = useRef<HTMLHeadingElement>(null); // 제목
  useLayoutEffect(() => {
    const dialog = box.current!; // 정리할 때도 같은 창을 쓴다
    dialog.showModal(); // 뒤 화면을 누르거나 읽지 못하게 막고 연다
    heading.current!.focus(); // 화면 읽기 프로그램이 제목부터 읽는다
    return () => dialog.close(); // 닫으면 초점이 눌렀던 버튼으로 돌아간다
  }, []);
  return (
    <dialog
      ref={box}
      className={s.sheet}
      aria-label={title}
      onCancel={(e) => {
        if (e.target !== e.currentTarget) return; // 안쪽 달력을 닫을 때 바깥 창은 그대로 둔다
        e.preventDefault(); // 닫는 일은 화면이 한다
        onClose();
      }}
      onClick={(e) => e.target === e.currentTarget && onClose()} // 안쪽 상자가 아닌 바깥을 눌렀을 때만
    >
      <div className={s.sheetIn}>
        {over && <p className={s.sheetOver}>{over}</p>}
        <h2 ref={heading} tabIndex={-1} className={s.heading}>
          {title}
        </h2>
        {sub && <p className={s.headingSub}>{sub}</p>}
        {children}
      </div>
    </dialog>
  );
}
