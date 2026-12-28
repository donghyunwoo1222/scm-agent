// 서비스 워커: 앱을 닫아도 브라우저가 깨워 주는 작은 프로그램. 알림만 맡고 업무 자료는 저장하지 않는다

// 알림 내용을 읽는다. 비었거나 깨졌으면 기본 문구를 쓴다
function readMessage(data) {
  const basic = { title: "발주 에이전트", body: "앱을 열어 확인해 주세요" }; // 기본 문구
  const pick = (value, fallback) => (typeof value === "string" && value.trim() ? value : fallback); // 글자만 쓴다
  try {
    const message = data.json(); // 서버가 보낸 내용을 푼다
    return { title: pick(message.title, basic.title), body: pick(message.body, basic.body) };
  } catch {
    return basic; // 알림을 받고도 안 보여 주면 브라우저가 알림을 끊을 수 있어서 꼭 보여 준다
  }
}

// 알림이 도착했을 때
self.addEventListener("push", (event) => {
  const { title, body } = readMessage(event.data); // 보여 줄 글
  event.waitUntil(self.registration.showNotification(title, { body, icon: "/icon-192.png" })); // 다 띄울 때까지 잠들지 않게 한다
});

// 알림을 눌렀을 때
self.addEventListener("notificationclick", (event) => {
  event.notification.close(); // 누른 알림을 치운다
  event.waitUntil(
    self.clients
      .matchAll({ type: "window", includeUncontrolled: true }) // 이미 열린 우리 화면을 찾는다
      .then((windows) => (windows[0] ? windows[0].focus() : self.clients.openWindow("/"))), // 있으면 앞으로, 없으면 새로 연다
  );
});
