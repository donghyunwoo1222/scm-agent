"use client"; // 지금 주소를 읽어야 해서 브라우저에서 돈다

import Link from "next/link"; // 앱 안에서 화면을 옮기는 링크
import { usePathname } from "next/navigation"; // 지금 주소
import s from "./ui.module.css"; // 부품의 모양

function CalendarIcon() {
  return (
    <svg viewBox="0 0 28 28" aria-hidden="true">
      <g fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round">
        <rect x="4" y="6" width="20" height="19" rx="4" />
        <path d="M4.5 12h19M9 3v5m10-5v5" />
      </g>
      <circle cx="14" cy="18" r="2" fill="currentColor" />
    </svg>
  );
}

function TagIcon() {
  return (
    <svg viewBox="0 0 28 28" aria-hidden="true">
      <path fill="currentColor" fillRule="evenodd" d="M4 13 13 4h10l2 2v10l-9 9h-3l-9-9Zm17.5-3.5a2 2 0 1 0-4 0 2 2 0 0 0 4 0Z" />
    </svg>
  );
}

function NotebookIcon() {
  return (
    <svg viewBox="0 0 28 28" aria-hidden="true">
      <rect x="6" y="3" width="18" height="22" rx="4" fill="currentColor" opacity="0.2" />
      <rect x="6" y="3" width="4" height="22" rx="2" fill="currentColor" />
      <path d="M14 10h6m-6 5h6" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" />
    </svg>
  );
}

// 아래 메뉴 세 개
const TABS = [
  { href: "/", Icon: CalendarIcon, label: "오늘" },
  { href: "/products", Icon: TagIcon, label: "상품" },
  { href: "/history", Icon: NotebookIcon, label: "기록" },
] as const;

// 아래 메뉴. Screen의 foot에 넣는다
export function TabBar() {
  const here = usePathname(); // 지금 주소
  return (
    <nav className={s.tabs} aria-label="메뉴">
      {TABS.map(({ href, Icon, label }) => (
        <Link key={href} href={href} aria-current={here === href ? "page" : undefined}>
          <span className={s.tabItem}>
            <Icon />
            {label}
          </span>
        </Link>
      ))}
    </nav>
  );
}
