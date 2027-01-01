"use client"; // 누르는 일을 다뤄서 브라우저에서 돈다

import { usePathname, useRouter } from "next/navigation"; // 지금 주소와 화면 옮기기
import { useContext, type ReactNode } from "react"; // 둘러싼 틀의 값과 화면 조각의 모양
import { errorText } from "../lib/api.ts"; // 오류를 문장으로
import { ListPane } from "../lib/pane.ts"; // 왼쪽 목록 안인지
import { Button } from "./Button"; // 다시 불러오기 버튼
import { Icon } from "./Icon"; // 뒤로 아이콘
import { Notice } from "./Notice"; // 알림 줄
import s from "./ui.module.css"; // 부품의 모양

// 화면 틀: 위 줄, 내용, 아래 버튼. foot에 버튼이나 TabBar를 넣는다
export function Screen({ title, onBack, right, progress, status, foot, compact, raised, children }: { title?: string; onBack?: () => void; right?: { label: string; onClick: () => void }; progress?: number; status?: ReactNode; foot?: ReactNode; compact?: boolean; raised?: boolean; children: ReactNode }) {
  const aside = useContext(ListPane) !== null; // PC 왼쪽 목록이면 윗줄과 방금 한 일은 메뉴와 오른쪽이 맡는다
  if (aside) {
    return (
      <div className={s.screen} data-compact={compact} data-raised={raised} data-aside>
        <div className={s.body}>{children}</div>
        {foot && <div className={s.foot}>{foot}</div>}
      </div>
    );
  }
  return (
    // 글을 보내거나 수량을 적는 화면은 촘촘하게, 긴 목록 아래에는 흰 그라데이션을 둔다
    <div className={s.screen} data-compact={compact} data-raised={raised}>
      {/* 뒤로, 화면 이름, 오른쪽 버튼 */}
      <header className={s.top}>
        {onBack && (
          <button type="button" className={s.back} aria-label="뒤로" onClick={onBack}>
            <Icon name="back" />
          </button>
        )}
        {title && <span className={s.topTitle}>{title}</span>}
        {right && (
          <button type="button" className={s.topRight} onClick={right.onClick}>
            {right.label}
          </button>
        )}
      </header>
      {/* 첫 설정에서만 얼마나 했는지 보여 준다 */}
      {progress !== undefined && (
        <div className={s.progress} role="progressbar" aria-label="첫 설정 진행" aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress}>
          <div style={{ width: `${progress}%` }} />
        </div>
      )}
      {status}
      {/* 내용 */}
      <main className={s.body}>{children}</main>
      {/* 화면 아래에 붙는 버튼 */}
      {foot && <div className={s.foot}>{foot}</div>}
    </div>
  );
}

// 화면의 큰 제목. 줄을 바꾸려면 글자에 \n을 넣는다. 먼저 볼 숫자 하나는 <em>으로 감싸면 파랑이 된다
export function Heading({ title, sub, right, className }: { className?: string; title: ReactNode; sub?: string; right?: { label: string; onClick: () => void } }) {
  return (
    <div className={className}>
      <div className={s.headingRow}>
        <h1 className={s.heading}>{title}</h1>
        {right && (
          <button type="button" className={s.topRight} onClick={right.onClick}>
            {right.label}
          </button>
        )}
      </div>
      {sub && <p className={s.headingSub}>{sub}</p>}
    </div>
  );
}

// 묶음의 작은 제목
export const Section = ({ children }: { children: ReactNode }) => <h2 className={s.section}>{children}</h2>;

// 묶음 사이의 회색 띠
export const Band = () => <div className={s.band} aria-hidden="true" />;

// 처음 읽는 동안과, 읽지 못했을 때의 화면
export function Loading({ error, onRetry }: { error?: unknown; onRetry: () => void }) {
  const router = useRouter(); // 화면 옮기기
  const home = usePathname() === "/"; // 이미 오늘 화면인지
  if (!error) {
    return (
      <Screen>
        {/* 아직 읽는 중 */}
        <p className={s.loading} role="status">
          불러오고 있어요
        </p>
      </Screen>
    );
  }
  return (
    // 읽지 못했으면 이유와 다시 부르는 버튼
    <Screen
      foot={
        <>
          <Button onClick={onRetry}>다시 불러오기</Button>
          {/* 없는 주소를 열었을 때 나갈 길 */}
          {!home && (
            <Button kind="quiet" onClick={() => router.replace("/")}>
              오늘 화면으로
            </Button>
          )}
        </>
      }
    >
      <Notice tone="hot" text={errorText(error)} />
    </Screen>
  );
}
