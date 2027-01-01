import { useCallback, useContext, useEffect, useRef, useState } from "react"; // 화면이 기억하는 값과 처음 할 일
import { get } from "./api.ts"; // 서버에서 읽는 함수
import { ListPane, SAVED } from "./pane.ts"; // 왼쪽 목록 안인지

const dayNow = () => new Date().toDateString(); // 지금 날짜

// 화면이 열리거나 주소가 바뀔 때 서버에서 읽는다. path가 null이면 읽지 않는다. follow면 저장할 때마다 다시 읽는다
export function useGet<T>(path: string | null, follow = false) {
  const aside = useContext(ListPane) !== null; // PC 왼쪽 목록은 오른쪽에서 저장한 것을 따라간다
  const [turn, setTurn] = useState(0); // 다시 읽을 때마다 1씩 커진다
  const [got, setGot] = useState<{ path: string; data?: T; error?: unknown }>(); // 마지막으로 받은 답
  const day = useRef(""); // 마지막으로 읽어 온 날. 읽기에 실패하면 바꾸지 않아서 다음에 다시 읽는다
  const reload = useCallback(() => setTurn((n) => n + 1), []); // 다시 읽기

  // 앱을 켜 둔 채 날짜가 바뀌었으면, 다시 보거나 인터넷이 붙을 때 새로 읽는다. 어제 제안을 오늘 것으로 보지 않게 한다
  useEffect(() => {
    const again = () => {
      if (!document.hidden && dayNow() !== day.current) reload(); // 안 보이거나 같은 날이면 그대로 둔다
    };
    document.addEventListener("visibilitychange", again);
    window.addEventListener("online", again);
    return () => {
      document.removeEventListener("visibilitychange", again); // 화면을 떠나면 그만 듣는다
      window.removeEventListener("online", again);
    };
  }, [reload]);

  // 오른쪽에서 승인하거나 재고를 고치면 계속 떠 있는 목록도 새 숫자를 보인다
  useEffect(() => {
    if (!aside && !follow) return; // 휴대폰과 오른쪽 내용은 스스로 다시 읽는다
    window.addEventListener(SAVED, reload);
    return () => window.removeEventListener(SAVED, reload);
  }, [aside, follow, reload]);

  useEffect(() => {
    if (!path) return; // 읽을 것이 없다
    let live = true; // 화면이 바뀌면 늦게 온 답을 버린다
    const asked = dayNow(); // 물어본 날
    get<T>(path).then(
      (data) => {
        if (!live) return;
        day.current = asked;
        setGot({ path, data }); // 받은 답을 보여 준다
      },
      // 다시 읽다가 실패하면 보던 자료는 그대로 두고 오류만 알린다
      (error) => live && setGot((old) => ({ path, data: old?.path === path ? old.data : undefined, error })),
    );
    return () => {
      live = false;
    };
  }, [path, turn]);

  const now = got?.path === path ? got : undefined; // 다른 주소의 답은 쓰지 않는다
  return { data: now?.data, error: now?.error, reload };
}
