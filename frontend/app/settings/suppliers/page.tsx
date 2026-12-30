"use client"; // 거래처를 고르는 화면

import { useRouter } from "next/navigation"; // 화면 옮기기
import { Notice } from "../../../components/Notice"; // 비어 있을 때 안내
import { Row } from "../../../components/Row"; // 거래처 한 줄
import { Heading, Loading, Screen } from "../../../components/Screen"; // 화면 틀
import type { Supplier } from "../../../lib/types.ts"; // 거래처 응답의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기

export default function SettingsSuppliers() {
  const router = useRouter(); // 설정과 거래처 상세로 이동한다
  const { data, error, reload } = useGet<{ suppliers: Supplier[] }>("/api/suppliers"); // 로그인한 가게의 거래처
  if (!data) return <Loading error={error} onRetry={reload} />; // 불러오기와 재시도
  return (
    <Screen onBack={() => router.push("/settings")} right={{ label: "더하기", onClick: () => router.push("/suppliers/new") }}>
      <Heading title="거래처" />
      {/* 상세에서 기존 거래처를 고친다 */}
      {data.suppliers.map((supplier) => <Row key={supplier.id} title={supplier.name} onClick={() => router.push(`/suppliers/${supplier.id}`)} />)}
      {!data.suppliers.length && <Notice text="자료 없음" />}
    </Screen>
  );
}
