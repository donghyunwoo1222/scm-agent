import { LegalPage } from "../../components/Legal"; // 문서 화면
import { TERMS } from "../../lib/legal.ts"; // 이용약관의 글

// 이용약관. 로그인하지 않아도 열린다
export default function TermsPage() {
  return <LegalPage doc={TERMS} />;
}
