"use client"; // 화면 너비와 주소를 읽어야 해서 브라우저에서 돈다

import { usePathname, useSearchParams } from "next/navigation"; // 지금 주소와 주소 뒤의 값
import { lazy, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode } from "react"; // 화면 도구
import { ToldLine } from "../app/order/Told"; // 방금 한 일
import { ListPane } from "../lib/pane.ts"; // 왼쪽 목록 안인지
import { frameOf, LIST_MAX, LIST_MIN, listFor, listWidth, type Section } from "../lib/screen.ts"; // 주소마다 쓸 틀
import type { Me } from "../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../lib/useGet.ts"; // 서버에서 읽기
import { SideMenu } from "./TabBar"; // 왼쪽 메뉴
import s from "./wide.module.css"; // PC 틀의 모양

const Today = lazy(() => import("../app/page")); // 목록은 PC에서만 더 받는다
const Products = lazy(() => import("../app/products/page"));
const History = lazy(() => import("../app/history/page"));

const WIDE = "(min-width: 1024px)"; // 이 너비부터 PC 모양. wide.module.css와 ui.module.css의 값과 같다
const isWide = () => window.matchMedia(WIDE).matches; // 지금 넓은지
// 창 너비가 바뀌면 알려 준다
function watchWidth(tell: () => void) {
  const width = window.matchMedia(WIDE); // 너비 조건
  width.addEventListener("change", tell);
  return () => width.removeEventListener("change", tell);
}

const WIDTH = "list-width"; // 정한 목록 너비를 이 컴퓨터에 적어 두는 이름
// 적어 둔 목록 너비. 모든 화면을 감싸는 틀이라, 저장소를 막은 브라우저에서도 멈추지 않게 한다
function savedWidth(): number {
  try {
    return Number(localStorage.getItem(WIDTH)) || 0;
  } catch {
    return 0; // 서버에서 그리는 중이거나 저장소를 쓸 수 없다
  }
}

type Place = { path: string; search: string; list: Section | null }; // 지금 주소와 왼쪽에 둔 목록

// 넓은 화면에서는 왼쪽에 메뉴와 목록을, 오른쪽에 고른 내용을 둔다. 좁으면 화면을 그대로 보여 준다
export function Wide({ children }: { children: ReactNode }) {
  const path = usePathname(); // 지금 주소
  const wide = useSyncExternalStore(watchWidth, isWide, () => false); // 서버는 너비를 몰라 좁은 모양으로 그린다
  const [seen, setSeen] = useState<Place>({ path: "", search: "", list: null }); // 마지막으로 확인한 자리
  const at = seen.path === path ? seen : { path, search: seen.list ? "?more" : "", list: listFor(path, seen.list) }; // 방금 옮겼으면 먼저 짐작한다. 목록에서 상품 더하기를 열 때 목록이 새로 열리지 않게 한다
  const pane = useRef<HTMLDivElement>(null); // 오른쪽 내용
  const aside = useRef<HTMLElement>(null); // 왼쪽 목록
  const [width, setWidth] = useState(savedWidth); // 정한 목록 너비. 0이면 처음 너비

  // 주소 뒤의 값과, 뒤로 가기로 왔으면 그때 보던 목록을 읽는다
  useLayoutEffect(() => {
    const kept: Section | null | undefined = window.history.state?.list; // 이 자리에 적어 둔 목록
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 브라우저 기록은 주소가 바뀐 뒤에만 읽을 수 있다
    setSeen((before) => ({ path, search: location.search, list: kept ?? listFor(path, before.list) }));
  }, [path]);

  const wanted = wide ? frameOf(path, at.search) : null; // 이 주소에 맞는 틀
  const { data: me } = useGet<Me>(wanted ? "/api/me" : null, true); // 가게 이름과 탈퇴했는지
  const frame = me?.setup_done && !me.withdrawal && !me.needs_terms ? wanted : null; // 첫 설정 중이거나 복구를 고르기 전, 약관에 동의하기 전에는 메뉴를 보이지 않는다
  const list = frame === "list" ? at.list : null; // 왼쪽에 둘 목록

  // 뒤로 가기와 새로 고침에서도 같은 목록을 보이게 브라우저 기록에 적는다
  useEffect(() => {
    if (list && seen.path === path && window.history.state?.list !== list) window.history.replaceState({ ...window.history.state, list }, "");
  }, [list, path, seen]);

  // 목록에서 골랐으면 초점을 오른쪽으로 옮긴다. 자판으로 64줄을 다 지나가지 않게 한다
  useEffect(() => {
    if (aside.current?.contains(document.activeElement)) pane.current?.focus({ preventScroll: true });
  }, [path]);

  return (
    <div className={frame ? s.wide : undefined} style={frame && width ? ({ "--picked": `${width}px` } as CSSProperties) : undefined} data-frame={frame ?? undefined}>
      {frame && <SideMenu shop={me?.workspace.name} here={at.list} path={path} />}
      {list && (
        <section key={list} ref={aside} className={s.list} aria-label="목록" data-aside>
          <ListPane value={path}>
            <Suspense>{list === "/" ? <TodayList root={path === "/"} /> : list === "/products" ? <Products /> : <History />}</Suspense>
          </ListPane>
          <Divider width={width} onChange={setWidth} />
        </section>
      )}
      {/* 너비가 바뀌어도 적던 내용이 남게 화면은 늘 이 자리에 둔다 */}
      <div ref={pane} className={frame ? s.pane : undefined} tabIndex={frame ? -1 : undefined} role={list ? "region" : undefined} aria-label={list ? "고른 내용" : undefined}>
        {list === path ? <Empty key={path} /> : children}
      </div>
    </div>
  );
}

// 목록과 내용 사이의 경계선. 끌거나 화살표 키로 목록 너비를 바꾸고, 두 번 누르면 처음 너비로 돌아간다
function Divider({ width, onChange }: { width: number; onChange: (width: number) => void }) {
  const grab = useRef(0); // 잡은 곳과 목록 끝 사이의 거리
  const edges = (at: HTMLElement) => at.parentElement!.getBoundingClientRect(); // 목록의 자리

  // 너비를 바꾸고 이 컴퓨터에 적어 둔다. 0이면 처음 너비
  function keep(now: number) {
    onChange(now);
    localStorage.setItem(WIDTH, String(now));
  }

  // 잡은 채로 움직이면 따라간다
  function drag(e: PointerEvent<HTMLDivElement>) {
    if (!e.currentTarget.hasPointerCapture(e.pointerId)) return; // 지나가기만 했다
    const { left } = edges(e.currentTarget);
    keep(listWidth(e.clientX - grab.current - left, left, window.innerWidth));
  }

  // 화살표는 16px씩, Home과 End는 끝까지, Enter는 처음 너비로
  function press(e: KeyboardEvent<HTMLDivElement>) {
    const { left, width: now } = edges(e.currentTarget); // 지금 보이는 너비에서 바꾼다
    const want = { ArrowLeft: now - 16, ArrowRight: now + 16, Home: LIST_MIN, End: LIST_MAX }[e.key];
    if (want === undefined && e.key !== "Enter") return;
    e.preventDefault(); // 목록이 함께 움직이지 않게 한다
    keep(want === undefined ? 0 : listWidth(want, left, window.innerWidth));
  }

  return (
    <div
      className={s.divider}
      role="separator"
      tabIndex={0}
      aria-orientation="vertical"
      aria-label="목록 너비"
      aria-valuemin={LIST_MIN}
      aria-valuemax={LIST_MAX}
      aria-valuenow={width || (window.innerWidth < 1200 ? 360 : 400)}
      title="끌어서 너비 바꾸기, 두 번 누르면 처음 너비로"
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId); // 빨리 움직여 경계선을 벗어나도 놓치지 않는다
        grab.current = e.clientX - edges(e.currentTarget).right;
      }}
      onPointerMove={drag}
      onDoubleClick={() => keep(0)}
      onKeyDown={press}
    />
  );
}

// 오늘 목록. 오늘 화면의 주소일 때만 뒤에 붙은 값을 넘긴다
function TodayList({ root }: { root: boolean }) {
  const params = useSearchParams().toString(); // 주소 뒤의 값
  const search = root ? params : ""; // 오른쪽 내용의 값은 쓰지 않는다
  const query = useMemo(() => Promise.resolve(Object.fromEntries(new URLSearchParams(search))), [search]); // 오늘 화면이 받는 모양
  return <Today searchParams={query} />;
}

// 아직 아무것도 안 골랐을 때의 오른쪽. 방금 한 일이 있으면 여기에서 알린다
const Empty = () => (
  <div className={s.empty}>
    <ToldLine onUndone={() => {}} />
    <p>왼쪽에서 고르면 여기에 보여 드려요</p>
  </div>
);
