// 두 번 눌러도 한 번만 하게 막는다. 시험할 때는 시계를 바꿔 끼운다
export function makeGuard(now: () => number = Date.now) {
  let busy = false; // 지금 하는 일이 있는지
  let until = 0; // 이때까지는 새로 누른 것을 받지 않는다
  return {
    // 중요한 버튼이 할 일을 맡긴다. 하는 중이거나 끝난 지 0.5초가 안 됐으면 버린다
    async run(work: () => unknown): Promise<void> {
      if (busy || now() < until) return; // 겹친 누름은 버린다
      busy = true; // 이제부터 잠근다
      try {
        await work(); // 서버의 답까지 기다린다
      } finally {
        busy = false; // 실패해도 잠금은 푼다
        until = now() + 500; // 바뀐 화면의 버튼이 잘못 눌리지 않게 0.5초 더 막는다
      }
    },
    // 숫자판을 누르면 일부러 누른 것이므로 0.5초를 기다리지 않는다
    release() {
      until = 0;
    },
  };
}

export const guard = makeGuard(); // 앱 전체가 하나를 함께 쓴다. 화면이 바뀌어도 이어진다
