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

// 새로 등록하면 이미 열려 있는 화면도 바로 맡는다. 맡은 화면만 다른 주소로 옮길 수 있다
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

// 알림을 누르면 오늘 화면을 새로 읽어 보여 준다. 열린 화면이 없으면 새로 연다
async function openToday() {
  const [open] = await self.clients.matchAll({ type: "window", includeUncontrolled: true }); // 이미 열린 우리 화면
  if (!open) return self.clients.openWindow("/");
  await open.focus(); // 누른 직후에만 앞으로 가져올 수 있어서 먼저 한다
  if (/\/orders\/\d+\/check$/.test(open.url)) return; // 보낸 뒤 확인은 다시 열 길이 없다. 고치던 도착일과 가격을 지킨다
  try {
    await open.navigate("/"); // 어제 보던 화면이 그대로 남지 않게 한다
  } catch {
    // 우리가 맡지 않은 화면은 옮길 수 없다. 앞으로 가져온 것으로 끝낸다
  }
}

// 알림을 눌렀을 때
self.addEventListener("notificationclick", (event) => {
  event.notification.close(); // 누른 알림을 치운다
  event.waitUntil(openToday());
});
