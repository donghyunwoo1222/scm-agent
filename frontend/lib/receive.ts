import { count } from "./format.ts"; // "1,200개"
import type { ConflictDetails, Day, Order, ReceivingDraft } from "./types.ts"; // 서버가 주는 값의 모양

// 도착 화면의 규칙. 재고는 서버가 계산하고, 여기서는 센 수량만 다룬다

type Receipt = NonNullable<Order["last_receipt"]>; // 마지막으로 적은 도착
export type Asked = ConflictDetails["ASK_IN_COUNT"]; // 센 재고에 들어 있는지 물을 것
export const draftName = (orderId: number) => `receive:${orderId}`; // 보관함 이름

// 처음 여는 화면. 남은 수량을 채워 두고, 아직 하나도 확인하지 않았다
export const freshDraft = (order: Order, today: Day): ReceivingDraft => ({
  arrived_on: today,
  lines: order.lines
    .filter((l) => l.status === "ordered") // 오는 중인 상품만 센다
    .map((l) => ({ id: l.id, version: l.version, arrived_qty: l.remaining_qty, rejected_qty: 0, checked: false, in_count: null })),
  extras: [],
});

// 세던 것이 지금 주문의 줄과 같은지. 다른 기기에서 바뀌었으면 쓰지 않는다
function fits(draft: ReceivingDraft, order: Order): boolean {
  const now = freshDraft(order, "").lines; // 지금 오는 중인 줄
  return draft.lines.length === now.length && now.every((l) => draft.lines.some((d) => d.id === l.id && d.version === l.version));
}

// 이어서 셀 것을 고른다. 휴대폰에 남은 것(아직 서버에 못 보낸 것), 서버에 저장한 것, 새것 순서
export const openDraft = (order: Order, today: Day, ...saved: (ReceivingDraft | null)[]): ReceivingDraft => saved.find((d) => d && fits(d, order)) ?? freshDraft(order, today);

// 주문이 바뀌었을 때, 내가 확인한 수량은 남기고 줄의 번호만 새것으로 바꾼다
export function rebase(draft: ReceivingDraft, order: Order): ReceivingDraft {
  const lines = freshDraft(order, "").lines.map((l) => {
    const mine = draft.lines.find((d) => d.id === l.id); // 내가 세던 줄
    return mine?.checked ? { ...l, arrived_qty: mine.arrived_qty, rejected_qty: mine.rejected_qty, checked: true } : l;
  });
  return { ...draft, lines };
}

// 되돌린 도착을 다시 고칠 수 있게 그때 적은 수량으로 채운다
export const fromReceipt = (receipt: Receipt, order: Order, arrivedOn: Day): ReceivingDraft =>
  rebase(
    {
      arrived_on: arrivedOn,
      lines: receipt.lines.map((l) => ({ id: l.line_id, version: 0, arrived_qty: l.arrived_qty, rejected_qty: l.rejected_qty, checked: true, in_count: null })),
      extras: receipt.extras.map((e) => ({ product_id: e.product_id, name: [e.name, e.option_name].filter(Boolean).join(" "), qty: e.qty, keep: true })),
    },
    order,
  );

// 주문과 다른 점. 주문한 만큼 왔으면 빈 글자
export function gapText(want: number, arrived: number, rejected: number): string {
  if (!arrived) return "안 왔어요";
  return [
    arrived < want && `${count(want - arrived)} 덜 왔어요`,
    arrived > want && `${count(arrived - want)} 더 왔어요`,
    rejected > 0 && `불량 ${count(rejected)}`,
  ]
    .filter(Boolean) // 해당하는 말만 남긴다
    .join(", ");
}

// "지금 센 재고 50개에 들어 있나요?"의 답을 적는다. 어느 센 기록을 보고 답했는지도 함께 남긴다
export function answer(draft: ReceivingDraft, asked: Asked, inCount: boolean): ReceivingDraft {
  const put = <T extends object>(row: T, a?: Asked[number]): T => (a ? { ...row, in_count: inCount, count_id: a.count_id } : row); // 물은 것만 고친다
  return {
    ...draft,
    lines: draft.lines.map((l) => put(l, asked.find((a) => a.line_id === l.id))),
    extras: draft.extras.map((e) => put(e, asked.find((a) => a.line_id === null && a.product_id === e.product_id))),
  };
}

// 빠르게 여러 번 눌러도 한 번에 하나씩 보내고, 마지막 것까지 저장한다
// 모두 저장했으면 true, 앞의 저장이 이어서 보낼 것이면 false
export function makeSaver<T>(put: (value: T) => Promise<unknown>) {
  let busy = false; // 보내는 중인지
  let next: { value: T } | null = null; // 다음에 보낼 것. 새로 누르면 덮어쓴다
  return async (value: T): Promise<boolean> => {
    next = { value };
    if (busy) return false; // 먼저 보내던 쪽이 이어서 보낸다
    busy = true;
    try {
      while (next) {
        const now: { value: T } = next; // 이번에 보낼 것
        next = null;
        await put(now.value);
      }
      return true;
    } finally {
      busy = false; // 실패해도 다시 보낼 수 있게 푼다
    }
  };
}
