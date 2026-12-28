import { useCallback, useEffect, useState } from "react"; // 화면이 기억하는 값과 처음 할 일
import { get } from "./api.ts"; // 서버에서 읽는 함수

// 화면이 열리거나 주소가 바뀔 때 서버에서 읽는다. path가 null이면 읽지 않는다
export function useGet<T>(path: string | null) {
  const [turn, setTurn] = useState(0); // 다시 읽을 때마다 1씩 커진다
  const [got, setGot] = useState<{ path: string; data?: T; error?: unknown }>(); // 마지막으로 받은 답
  const reload = useCallback(() => setTurn((n) => n + 1), []); // 다시 읽기

  // 앱을 켜 둔 채 날짜가 바뀌었으면, 다시 볼 때 새로 읽는다. 어제 제안을 오늘 것으로 보지 않게 한다
  useEffect(() => {
    let day = new Date().toDateString(); // 마지막으로 읽은 날
    const again = () => {
      const now = new Date().toDateString(); // 지금 날짜
      if (document.hidden || now === day) return; // 안 보이거나 같은 날이면 그대로 둔다
      day = now;
      reload();
    };
    document.addEventListener("visibilitychange", again);
    return () => document.removeEventListener("visibilitychange", again); // 화면을 떠나면 그만 듣는다
  }, [reload]);

  useEffect(() => {
    if (!path) return; // 읽을 것이 없다
    let live = true; // 화면이 바뀌면 늦게 온 답을 버린다
    get<T>(path).then(
      (data) => live && setGot({ path, data }), // 받은 답을 보여 준다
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
