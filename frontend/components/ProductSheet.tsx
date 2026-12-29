"use client"; // 찾는 이름을 기억해야 해서 브라우저에서 돈다

import { useState } from "react"; // 화면이 기억하는 값
import { nameOf } from "../lib/stock.ts"; // 이름과 옵션
import type { Product } from "../lib/types.ts"; // 상품의 모양
import { Row } from "./Row"; // 한 줄
import { Search } from "./Search"; // 상품 찾기
import { Sheet } from "./Sheet"; // 아래에서 올라오는 창

type Props = { over: string; products: Product[]; used?: (p: Product) => string | undefined; onNew?: () => void; newText?: string; onPick: (p: Product) => void; onClose: () => void };

// 파일의 상품이 우리 상품 가운데 무엇인지 고르는 창. used는 이미 이은 상품의 설명이다. 열 때만 그린다
export function ProductSheet({ over, products, used, onNew, newText = "새 상품이에요", onPick, onClose }: Props) {
  const [find, setFind] = useState(""); // 찾는 이름
  return (
    <Sheet open over={over} title="어느 상품이에요?" onClose={onClose}>
      <Search value={find} onChange={setFind} />
      {onNew && !find.trim() && <Row title={newText} onClick={onNew} />}
      {/* 아직 안 이은 상품을 먼저 보여 준다 */}
      {products
        .filter((p) => p.status === "active" && nameOf(p).includes(find.trim()))
        .sort((a, b) => Number(!!used?.(a)) - Number(!!used?.(b)))
        .map((p) => (
          <Row key={p.id} title={nameOf(p)} note={used?.(p)} onClick={() => onPick(p)} />
        ))}
    </Sheet>
  );
}
