import { LegalPage } from "../../components/Legal"; // 문서 화면
import { PRIVACY } from "../../lib/legal.ts"; // 처리방침의 글

// 개인정보 처리방침. 로그인하지 않아도 열린다
export default function PrivacyPage() {
  return <LegalPage doc={PRIVACY} />;
}
