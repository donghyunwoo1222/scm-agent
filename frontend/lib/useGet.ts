import { useCallback, useEffect, useState } from "react"; // 화면이 기억하는 값과 처음 할 일
import { get } from "./api.ts"; // 서버에서 읽는 함수

// 화면이 열리거나 주소가 바뀔 때 서버에서 읽는다. path가 null이면 읽지 않는다
export function useGet<T>(path: string | null) {
  const [turn, setTurn] = useState(0); // 다시 읽을 때마다 1씩 커진다
  const [got, setGot] = useState<{ path: string; data?: T; error?: unknown }>(); // 마지막으로 받은 답
  const reload = useCallback(() => setTurn((n) => n + 1), []); // 다시 읽기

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
