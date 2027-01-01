"use client"; // 서버 값을 읽고 화면을 옮긴다

import Link from "next/link"; // 앱 안에서 화면을 옮기는 링크
import { useRouter } from "next/navigation"; // 화면을 옮기는 도구
import { blocks, PRIVACY, TERMS, type Block, type LegalDoc } from "../lib/legal.ts"; // 두 문서
import type { Legal } from "../lib/types.ts"; // 서버 답의 모양
import { useGet } from "../lib/useGet.ts"; // 서버에서 읽기
import { Notice } from "./Notice"; // 알림 줄
import { Heading, Loading, Screen } from "./Screen"; // 화면 틀
import s from "./legal.module.css"; // 문서와 링크의 모양. 공통 부품보다 뒤에 둬야 모양이 덮인다

const PATH = "/api/legal"; // 로그인 없이 읽는 주소

// 설정과 로그인 화면 맨 아래의 작은 링크. 공개할 문서가 없으면 아무것도 그리지 않는다
export function LegalLinks() {
  const { data } = useGet<{ legal: Legal | null }>(PATH); // 읽지 못하면 링크만 숨긴다
  if (!data?.legal) return null; // 아직 공개하지 않았다
  return (
    <nav className={s.links} aria-label="약관과 개인정보">
      {[PRIVACY, TERMS].map((doc) => (
        <Link key={doc.path} href={doc.path}>
          {doc.title}
        </Link>
      ))}
    </nav>
  );
}

// 글 속의 **굵은 글자**를 그린다
const bold = (text: string) => text.split("**").map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part));

// 조각 하나. 표는 390px에서 넘치지 않게 한 줄을 한 묶음으로 세운다
function Piece({ block }: { block: Block }) {
  if (block.kind === "title") return <h2>{block.text}</h2>;
  if (block.kind === "text") return <p>{bold(block.text)}</p>;
  if (block.kind === "list") return <ul>{block.items.map((item) => <li key={item}>{bold(item)}</li>)}</ul>;
  return (
    <dl>
      {block.rows.map(([name, ...values]) => (
        <div key={name}>
          <dt>{bold(name)}</dt>
          {/* 칸이 둘뿐이면 이름이 곧 설명이라 머리글을 되풀이하지 않는다 */}
          {values.map((value, i) => (
            <dd key={i}>
              {values.length > 1 && <span>{block.head[i + 1]}</span>}
              {bold(value)}
            </dd>
          ))}
        </div>
      ))}
    </dl>
  );
}

// 문서 한 장
export function LegalPage({ doc }: { doc: LegalDoc }) {
  const router = useRouter();
  const { data, error, reload } = useGet<{ legal: Legal | null }>(PATH); // 공개한 두 글
  if (!data) return <Loading error={error} onRetry={reload} />; // 읽을 때까지 기다린다
  const text = data.legal?.[doc.key]; // 공개하기 전이면 없다
  return (
    <Screen onBack={() => (history.length > 1 ? router.back() : router.replace("/"))}>
      <Heading title={doc.title} />
      {text ? (
        <article className={s.doc}>
          {blocks(text).map((block, i) => (
            <Piece key={i} block={block} />
          ))}
        </article>
      ) : (
        <Notice text="아직 준비하고 있어요" className={s.soon} />
      )}
    </Screen>
  );
}
