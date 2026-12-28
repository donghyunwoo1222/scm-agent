"use client"; // 적는 값을 기억해야 해서 브라우저에서 돈다

import { useParams } from "next/navigation"; // 주소의 거래처 번호
import { useEffect, useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../../components/Button"; // 버튼
import { Notice } from "../../../../components/Notice"; // 알림 줄
import { Heading, Loading, Screen } from "../../../../components/Screen"; // 화면 틀
import { errorText, send } from "../../../../lib/api.ts"; // 서버에 보내기
import type { Me } from "../../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useOrder } from "../../useOrder.ts"; // 주문 제안 자료
import s from "../../order.module.css"; // 주문 화면들의 모양

// 글에 쓸 이름 적기: 가게 이름과 긴 상품의 짧은 이름. 한 번 적으면 다시 묻지 않는다
export default function NamesPage() {
  const id = Number(useParams().supplierId); // 거래처 번호
  const { router, me, today, picks, failed, error, go, reload } = useOrder(id);
  const [shop, setShop] = useState(""); // 가게 이름
  const [names, setNames] = useState<Record<number, string>>({}); // 묶음 번호 → 짧은 이름
  const [wrong, setWrong] = useState<{ group: number; text: string } | null>(null); // 저장하지 못한 이름과 이유
  const long = picks.filter((p, i) => p.item.needs_short_name && picks.findIndex((x) => x.item.group_id === p.item.group_id) === i); // 옵션이 여럿이어도 한 번만 묻는다
  const askShop = !me?.workspace.name; // 가게 이름을 아직 모른다
  const nothing = !!me && !!today && !askShop && !long.length; // 물을 것이 없다

  useEffect(() => {
    if (nothing || (today && !picks.length)) router.replace(`/order/${id}`); // 주소로 바로 열었거나 이미 끝난 화면이다
  }, [nothing, today, picks.length, router, id]);
  if (!me || !today || nothing || !picks.length) return <Loading error={error} onRetry={reload} />;

  // 이름을 하나씩 저장하고 다음으로 간다. 중간에 실패하면 저장한 것은 그대로 남는다
  async function save() {
    setWrong(null);
    let group = 0; // 지금 저장하는 묶음. 0은 가게 이름이다
    try {
      const mine = askShop ? await send<Me>("PATCH", "/api/workspace", { name: shop.trim() }) : me!; // 가게 이름
      for (const { item } of long) {
        group = item.group_id;
        await send("PATCH", `/api/products/${item.product_id}`, { short_name: names[group]?.trim() || item.name }); // 비우면 원래 이름을 쓴다
      }
      return go({ from: "step", named: true, me: mine });
    } catch (e) {
      setWrong({ group, text: errorText(e) }); // 이름이 겹치면 그 칸 아래에 알린다
    }
  }

  return (
    <Screen
      title="보낼 글"
      onBack={() => router.replace(`/order/${id}`)}
      foot={
        <>
          {(failed || wrong?.group === 0) && <Notice tone="hot" text={failed || wrong!.text} />}
          <Button disabled={askShop && !shop.trim()} onClick={save}>
            {askShop && !shop.trim() ? "가게 이름을 적어 주세요" : "이 이름으로 글 만들기"}
          </Button>
        </>
      }
    >
      <Heading
        title={long.length ? "글에 쓸 이름을\n적어 주세요" : "가게 이름을\n적어 주세요"}
        sub={long.length ? "한 번만 적으면 기억해요. 상품 이름은 비워 두면 그대로 써요" : "거래처가 누구인지 알 수 있게 한 번만 적어요"}
      />
      {askShop && <input className={s.bigField} aria-label="내 가게 이름" placeholder="예: 하루살림" autoComplete="off" maxLength={20} value={shop} onChange={(e) => setShop(e.target.value)} />}
      {/* 이름이 긴 상품 */}
      {long.map(({ item }) => {
        const same = picks.filter((p) => p.item.group_id === item.group_id).length; // 이름을 함께 쓰는 옵션 수
        const bad = wrong?.group === item.group_id; // 이 이름을 저장하지 못했는지
        return (
          <div key={item.group_id} className={s.nameRow}>
            <span className={s.fullName}>{item.name}</span>
            <span className={s.small}>{same > 1 ? `옵션 ${same}개에 함께 써요` : "상품 1개"}</span>
            <input className={s.field} aria-label={`${item.name}의 짧은 이름`} aria-invalid={bad} placeholder="짧은 이름" autoComplete="off" maxLength={20} value={names[item.group_id] ?? ""} onChange={(e) => setNames({ ...names, [item.group_id]: e.target.value })} />
            {bad && (
              <span role="alert" className={s.hot}>
                {wrong.text}
              </span>
            )}
          </div>
        );
      })}
    </Screen>
  );
}
