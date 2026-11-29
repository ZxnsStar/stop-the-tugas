self.addEventListener("push", (event) => {
  const fallback = {
    title: "Stop The Tugas",
    body: "Ada pengingat tugas atau jadwal kuliah.",
  };

  let payload = fallback;
  if (event.data) {
    try {
      payload = event.data.json();
    } catch (error) {
      payload = { ...fallback, body: event.data.text() };
    }
  }

  event.waitUntil(
    self.registration.showNotification(payload.title || fallback.title, {
      body: payload.body || fallback.body,
      data: payload.url || "/pengingat",
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((clients) => {
      const url = event.notification.data || "/pengingat";
      for (const client of clients) {
        if ("focus" in client) {
          return client.navigate(url).then((matched) => matched.focus());
        }
      }
      return self.clients.openWindow(url);
    }),
  );
});
