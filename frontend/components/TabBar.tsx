"use client"; // 지금 주소를 읽어야 해서 브라우저에서 돈다

import Link from "next/link"; // 앱 안에서 화면을 옮기는 링크
import { usePathname } from "next/navigation"; // 지금 주소
import { Icon } from "./Icon"; // 메뉴 그림
import s from "./ui.module.css"; // 부품의 모양

// 아래 메뉴 세 개
const TABS = [
  { href: "/", icon: "today", label: "오늘" },
  { href: "/products", icon: "goods", label: "상품" },
  { href: "/history", icon: "history", label: "기록" },
] as const;

// 아래 메뉴. Screen의 foot에 넣는다
export function TabBar() {
  const here = usePathname(); // 지금 주소
  return (
    <nav className={s.tabs} aria-label="메뉴">
      {TABS.map((t) => (
        <Link key={t.href} href={t.href} aria-current={here === t.href ? "page" : undefined}>
          <Icon name={t.icon} />
          {t.label}
        </Link>
      ))}
    </nav>
  );
}
