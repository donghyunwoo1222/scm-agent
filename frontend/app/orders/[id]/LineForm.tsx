"use client"; // 적는 값을 기억해야 해서 브라우저에서 돈다

import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { NowLine, NumberPad } from "../../../components/NumberPad"; // 숫자판
import { Segment } from "../../../components/Segment"; // 여럿 가운데 하나
import c from "../../../components/stock.module.css"; // 재고 화면들의 모양
import { one, count, fullName, won } from "../../../lib/format.ts"; // 문장
import { editOf } from "../../../lib/order.ts"; // 보낼 칸과 버튼 글
import type { OrderLine, ProductDetail } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기

type Field = "qty" | "price"; // 고치는 칸
const fields = (line: OrderLine): { value: Field; label: string }[] => [
  { value: "qty", label: "수량" },
  { value: "price", label: `${one(line.stock_unit)} 가격` }, // 세트로 주문했으면 한 세트 가격이다
];

// 달라진 수량이나 가격을 적는 숫자판. 상품이 바뀌면 key를 바꾼다. start는 먼저 고칠 칸이다
export function LineForm({ line, supplierId, start = "qty", onSave }: { line: OrderLine; supplierId?: number; start?: Field; onSave: (body: object, done: string) => Promise<void> }) {
  const [field, setField] = useState<Field>(start); // 지금 고치는 칸
  const [typed, setTyped] = useState<Record<Field, string | null>>({ qty: null, price: null }); // 누른 글자. null이면 아직 손대지 않았다
  const { data: product } = useGet<ProductDetail>(`/api/products/${line.product_id}`); // 늘 사는 거래처를 본다
  const before = { qty: String(line.qty), price: String(line.unit_price ?? "") }; // 지금 저장된 값
  const value = typed[field] ?? before[field]; // 화면에 보일 글자
  const text = field === "qty" ? (value === "" ? "몇 개" : count(Number(value), line.stock_unit)) : value === "" ? "얼마" : won(Number(value)); // 숫자판 위에 보일 말
  const { body, label, done } = editOf(line, typed);
  const kept = product && (!product.supplier || product.supplier.id === supplierId); // 이번만 다른 곳에서 산 가격은 서버가 기억하지 않는다
  return (
    <>
      <Segment label="고칠 것" options={fields(line)} value={field} onChange={setField} />
      {field === "price" && kept && <p className={c.basis}>다음 제안에도 이 가격을 써요</p>}
      <NowLine name={fullName(line)} text={text} />
      <NumberPad key={field} value={value} maxLength={field === "qty" ? 5 : 7} onChange={(v) => setTyped({ ...typed, [field]: v })} />
      <Button disabled={!body} onClick={() => onSave(body!, done)}>
        {label}
      </Button>
    </>
  );
}
