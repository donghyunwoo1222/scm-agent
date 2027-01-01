"use client"; // 지금 주소를 읽어야 해서 브라우저에서 돈다

import Link from "next/link"; // 앱 안에서 화면을 옮기는 링크
import { usePathname } from "next/navigation"; // 지금 주소
import { useContext } from "react"; // 둘러싼 틀의 값 읽기
import { ListPane } from "../lib/pane.ts"; // 왼쪽 목록 안인지
import type { Section } from "../lib/screen.ts"; // 메뉴의 주소
import s from "./ui.module.css"; // 부품의 모양
import w from "./wide.module.css"; // PC 메뉴의 모양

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
  const aside = useContext(ListPane) !== null; // PC에서는 왼쪽 메뉴가 대신한다
  if (aside) return null;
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

// PC의 왼쪽 메뉴. here는 왼쪽에 둔 목록, path는 지금 주소다
export function SideMenu({ shop, here, path }: { shop?: string | null; here: Section | null; path: string }) {
  const settings = !here && (path.startsWith("/settings") || path === "/notify"); // 설정 안의 화면인지
  return (
    <nav className={w.menu} aria-label="메뉴" data-aside>
      {shop && <p className={w.shop}>{shop}</p>}
      {TABS.map(({ href, Icon, label }) => (
        <Link key={href} href={href} aria-current={path === href ? "page" : here === href ? "true" : undefined}>
          <Icon />
          {label}
        </Link>
      ))}
      <Link href="/settings" aria-current={path === "/settings" ? "page" : settings ? "true" : undefined}>
        설정
      </Link>
    </nav>
  );
}
