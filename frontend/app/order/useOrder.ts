import { useRouter } from "next/navigation"; // 화면 옮기기
import { useState } from "react"; // 화면이 기억하는 값
import { errorText, isCode, send } from "../../lib/api.ts"; // 서버에 보내기
import { loadDraft, saveDraft } from "../../lib/draft.ts"; // 적던 내용 남기기
import { changeText, fullName } from "../../lib/format.ts"; // 문장
import { approveBody, draftName, EMPTY, forget, nextStep, picksOf, type OrderDraft } from "../../lib/order.ts"; // 제안 화면의 규칙
import type { ConflictDetails, Day, Me, Order, Today } from "../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../lib/useGet.ts"; // 서버에서 읽기

type Router = ReturnType<typeof useRouter>; // 화면을 옮기는 도구
type Going = { router: Router; me: Me; today: Today; supplierId: number; draft: OrderDraft; from: "detail" | "step"; named?: boolean; asks?: boolean }; // asks: 가격 묻는 글인지. 아직 안 골랐으면 없다

// "보낼 글 만들기". 더 물을 것이 있으면 그 화면으로, 없으면 승인하고 글 화면으로 간다
// 수량이 달라졌으면 고친 초안을 돌려준다. 그 밖의 오류는 부른 화면이 보여 준다
export async function goOn({ router, me, today, supplierId, draft, from, named, asks }: Going): Promise<OrderDraft | undefined> {
  const group = today.groups.find((g) => g.supplier?.id === supplierId); // 이 거래처의 제안
  const picks = picksOf(group, draft); // 주문할 상품
  const move = from === "detail" ? router.push : router.replace; // 묻는 화면은 '뒤로'에 남기지 않는다
  const step = nextStep(me.workspace.name, picks, named, asks !== undefined); // 더 물을 것
  if (step) return void move(`/order/${supplierId}/${step}`);
  try {
    const order = await send<Order>("POST", "/api/orders/approve", approveBody(supplierId, picks, asks));
    const zero = group!.items.filter((i) => draft.qty[i.product_id] === 0).map((i) => i.product_id); // 0개로 고친 상품
    // 0개로 고친 것은 '이번만 빼기'로 본다. 이것이 실패해도 글은 이미 만들어졌고, 상품은 오늘 화면에 남는다
    if (zero.length) await send("POST", "/api/holds", { product_ids: zero, reason: "skip_once" }).catch(() => {});
    if (draft.changed.length) saveDraft(me.account_key, draftName(supplierId), { ...draft, changed: [] }, today.today); // 달라진 수량을 보고 승인했으니 그 말은 지운다
    move(`/orders/${order.id}/letter?from=${supplierId}`); // from은 '뒤로'를 눌렀을 때 돌아올 제안이다
  } catch (e) {
    if (isCode(e, "ALREADY_APPROVED")) {
      const [first] = e.details as ConflictDetails["ALREADY_APPROVED"]; // 다른 기기에서 먼저 만든 글
      return void move(`/orders/${first.order_id}/letter`);
    }
    if (!isCode(e, "PLAN_CHANGED")) throw e;
    const rows = e.details as ConflictDetails["PLAN_CHANGED"]; // 달라진 상품들
    const nameOf = (id: number) => fullName(picks.find((p) => p.item.product_id === id)!.item);
    const next = { ...forget(draft, rows.map((r) => r.product_id)), changed: rows.map((r) => ({ name: nameOf(r.product_id), text: changeText(r.before, r.now) })) };
    saveDraft(me.account_key, draftName(supplierId), next, today.today); // 제안 화면이 이어서 보여 준다
    if (from === "step") router.replace(`/order/${supplierId}`); // 수량을 다시 확인받으러 간다
    return next;
  }
}

// 주문까지 끝난 상품은 제안에서 고친 수량을 지운다. 다음 제안에 섞이지 않게 한다
export function forgetSent(account: string, supplierId: number, ids: number[], today: Day): void {
  const draft = loadDraft<OrderDraft>(account, draftName(supplierId), today); // 이 제안에서 고친 것
  if (draft) saveDraft(account, draftName(supplierId), forget(draft, ids, true), today);
}

// 제안, 이름, 가격, 이미 주문했어요 화면이 함께 쓰는 자료
export function useOrder(supplierId: number) {
  const router = useRouter(); // 화면 옮기기
  const mine = useGet<Me>("/api/me"); // 가게 이름과 계정
  const now = useGet<Today>("/api/today"); // 오늘의 제안
  const [edited, setEdited] = useState<{ day: Day; draft: OrderDraft }>(); // 이 화면에서 고친 것과 고친 날
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  const me = mine.data;
  const today = now.data;
  const draft = (edited?.day === today?.today ? edited?.draft : null) ?? (me && today ? loadDraft<OrderDraft>(me.account_key, draftName(supplierId), today.today) : null) ?? EMPTY; // 고친 것, 남겨 둔 것, 빈 것 순서. 어제 고친 수량은 쓰지 않는다
  const group = today?.groups.find((g) => g.supplier?.id === supplierId); // 이 거래처의 제안

  // 고친 것을 이 기기에도 남긴다
  function change(patch: Partial<OrderDraft>): OrderDraft {
    const next = { ...draft, ...patch };
    setEdited({ day: today!.today, draft: next });
    saveDraft(me!.account_key, draftName(supplierId), next, today!.today); // 날짜가 바뀌면 버린다
    return next;
  }

  // 서버에 보내는 일을 하고, 실패하면 이유를 보여 준다
  async function act(work: () => Promise<unknown>) {
    setFailed("");
    try {
      await work();
    } catch (e) {
      setFailed(errorText(e));
      now.reload(); // 다른 기기에서 바뀌었을 수 있어 새로 읽는다
    }
  }

  // "보낼 글 만들기"
  const go = (more: Pick<Going, "from" | "named" | "asks"> & { me?: Me }, last = draft) =>
    act(async () => {
      const next = await goOn({ router, me: me!, today: today!, supplierId, draft: last, ...more });
      if (!next) return; // 다른 화면으로 갔다
      setEdited({ day: today!.today, draft: next }); // 달라진 수량을 보여 준다
      now.reload();
    });

  const reload = () => {
    mine.reload();
    now.reload();
  };
  return { router, me, today, group, draft, picks: picksOf(group, draft), failed, error: mine.error ?? now.error, change, act, go, reload };
}
