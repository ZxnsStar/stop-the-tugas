/* Service Worker (sw.js) untuk Web Push dengan validasi URL tujuan internal */

const DEFAULT_TARGET_PATH = "/pengingat";
const ALLOWED_PATH_PREFIXES = [
  "/pengingat",
  "/reminder",
  "/kalender",
  "/calendar",
  "/materi",
  "/materials",
];

function sanitizeInternalPath(rawUrl) {
  if (typeof rawUrl !== "string") {
    return DEFAULT_TARGET_PATH;
  }

  const trimmed = rawUrl.trim();
  if (!trimmed) {
    return DEFAULT_TARGET_PATH;
  }

  try {
    const parsed = new URL(trimmed, self.location.origin);

    // Tolak origin eksternal maupun skema non-http(s) seperti javascript: atau data:
    if (parsed.origin !== self.location.origin) {
      return DEFAULT_TARGET_PATH;
    }

    const normalizedPath = parsed.pathname || "/";
    const isAllowed = ALLOWED_PATH_PREFIXES.some(
      (prefix) => normalizedPath === prefix || normalizedPath.startsWith(prefix + "/")
    );

    if (!isAllowed) {
      return DEFAULT_TARGET_PATH;
    }

    return normalizedPath + parsed.search + parsed.hash;
  } catch (_) {
    return DEFAULT_TARGET_PATH;
  }
}

function parsePushData(eventData, fallback) {
  if (!eventData) {
    return { ...fallback };
  }

  try {
    const parsed = eventData.json();
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      return {
        title:
          typeof parsed.title === "string" && parsed.title.trim()
            ? parsed.title.trim()
            : fallback.title,
        body:
          typeof parsed.body === "string" && parsed.body.trim()
            ? parsed.body.trim()
            : fallback.body,
        url: sanitizeInternalPath(parsed.url),
        tag:
          typeof parsed.tag === "string" && parsed.tag.trim()
            ? parsed.tag.trim()
            : fallback.tag,
      };
    }
  } catch (_) {
    // Fallback ke teks biasa jika payload bukan JSON object
  }

  const next = { ...fallback };
  try {
    const txt = eventData.text();
    if (typeof txt === "string" && txt.trim()) {
      next.body = txt.trim();
    }
  } catch (_) {
    // Abaikan jika body tidak bisa dibaca sebagai teks
  }
  return next;
}

self.addEventListener("push", (event) => {
  const fallback = {
    title: "Stop The Tugas",
    body: "Ada pengingat tugas atau jadwal kuliah.",
    url: DEFAULT_TARGET_PATH,
    tag: "stop-the-tugas-reminder",
  };

  const payload = parsePushData(event.data, fallback);

  event.waitUntil(
    self.registration.showNotification(payload.title, {
      body: payload.body,
      tag: payload.tag,
      renotify: true,
      data: {
        url: payload.url,
      },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();

  const rawData = event.notification.data;
  const rawUrl =
    typeof rawData === "string"
      ? rawData
      : rawData && typeof rawData === "object"
        ? rawData.url
        : "";
  const safeTargetUrl = sanitizeInternalPath(rawUrl);

  event.waitUntil(
    self.clients
      .matchAll({ type: "window", includeUncontrolled: true })
      .then(async (clientList) => {
        for (const client of clientList) {
          if ("focus" in client) {
            await client.focus();
            if ("navigate" in client) {
              try {
                await client.navigate(safeTargetUrl);
              } catch (_) {
                // Abaikan jika browser membatasi navigate pada tab aktif
              }
            }
            return client;
          }
        }
        if (self.clients.openWindow) {
          return self.clients.openWindow(safeTargetUrl);
        }
        return null;
      })
  );
});