export type PushState = "unsupported" | "needs-install" | "denied" | "off" | "on"; // 화면에 보일 상태

// 아이폰이나 아이패드인지. 아이패드는 맥이라고 알리므로 손가락으로 누르는 화면인지도 본다
export function isIos(userAgent: string, touchPoints: number): boolean {
  return /iPhone|iPad|iPod/.test(userAgent) || (userAgent.includes("Macintosh") && touchPoints > 1);
}

// 카카오톡 안에서 열었는지
export function isKakaoTalk(userAgent: string): boolean {
  return /KAKAOTALK/i.test(userAgent);
}

// 휴대폰에서 읽은 값으로 지금 상태를 정한다
export function decidePushState(phone: {
  supported: boolean; // 브라우저에 알림 기능이 있는지
  ios: boolean; // 아이폰인지
  installed: boolean; // 홈 화면 아이콘으로 열었는지
  permission: NotificationPermission; // 알림을 허용했는지
  subscribed: boolean; // 알림을 받을 곳을 만들었는지
}): PushState {
  if (phone.ios && !phone.installed) return "needs-install"; // 아이폰은 홈 화면에서 열어야 알림이 된다
  if (!phone.supported) return "unsupported"; // 기능이 없으면 켤 수 없다
  if (phone.permission === "denied") return "denied"; // 거절하면 앱이 다시 물을 수 없다
  return phone.permission === "granted" && phone.subscribed ? "on" : "off"; // 둘 다 있어야 켜진 것이다
}
