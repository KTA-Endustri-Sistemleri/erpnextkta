const CACHE_NAME = "kta-pda-{{ build_version }}";

const STATIC_ASSETS = [
  "/assets/erpnextkta/pda-hub/icons/icon-192.png",
  "/assets/erpnextkta/pda-hub/icons/icon-512.png",
  "/assets/erpnextkta/pda-hub/icons/apple-touch-icon.png",
];

const OFFLINE_HTML = [
  "<!DOCTYPE html>",
  '<html lang="tr">',
  "<head>",
  '  <meta charset="utf-8" />',
  '  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />',
  '  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />',
  '  <meta name="theme-color" content="#1e293b" />',
  "  <title>KTA Depo Terminali</title>",
  "  <style>",
  "    * { box-sizing: border-box; margin: 0; padding: 0; }",
  "    body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #f8fafc; color: #1e293b; min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: calc(24px + env(safe-area-inset-top, 0px)) calc(24px + env(safe-area-inset-right, 0px)) calc(24px + env(safe-area-inset-bottom, 0px)) calc(24px + env(safe-area-inset-left, 0px)); }",
  "    body::before { content: ''; position: fixed; top: 0; left: 0; right: 0; height: env(safe-area-inset-top, 0px); background: #1e293b; }",
  "    .card { width: 100%; max-width: 420px; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 16px; padding: 28px 24px; text-align: center; box-shadow: 0 10px 25px rgba(30, 41, 59, 0.08); }",
  "    .badge { display: inline-block; background: #1e293b; color: #f8fafc; font-size: 13px; font-weight: 700; letter-spacing: 0.04em; padding: 6px 12px; border-radius: 999px; margin-bottom: 16px; }",
  "    h1 { font-size: 20px; line-height: 1.35; margin-bottom: 12px; color: #1e293b; }",
  "    p { font-size: 15px; line-height: 1.5; color: #475569; margin-bottom: 24px; }",
  "    button { width: 100%; min-height: 54px; border: none; border-radius: 12px; background: #1e293b; color: #f8fafc; font-size: 17px; font-weight: 700; cursor: pointer; }",
  "    button:active { opacity: 0.9; }",
  "  </style>",
  "</head>",
  "<body>",
  '  <main class="card">',
  '    <span class="badge">KTA PDA</span>',
  "    <h1>KTA Depo Terminali — Ağ Bağlantısı Yok</h1>",
  "    <p>Sunucuya şu anda ulaşılamıyor. Wi-Fi veya ağ bağlantınızı kontrol edip tekrar deneyin.</p>",
  '    <button type="button" onclick="window.location.reload()">Tekrar Dene</button>',
  "  </main>",
  "</body>",
  "</html>",
].join("\n");

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => {
        return Promise.all(
          STATIC_ASSETS.map((url) => {
            return cache.add(url).catch(() => null);
          })
        );
      })
      .then(() => {
        return self.skipWaiting();
      })
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => {
        return Promise.all(
          keys
            .filter((key) => {
              return key.startsWith("kta-pda-") && key !== CACHE_NAME;
            })
            .map((key) => {
              return caches.delete(key);
            })
        );
      })
      .then(() => {
        return self.clients.claim();
      })
  );
});

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") {
    return;
  }

  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) {
    return;
  }

  if (
    url.pathname.startsWith("/api/") ||
    url.pathname.startsWith("/login") ||
    url.pathname.startsWith("/logout")
  ) {
    return;
  }

  if (event.request.mode === "navigate") {
    event.respondWith(
      fetch(event.request).catch(() => {
        return new Response(OFFLINE_HTML, {
          status: 503,
          statusText: "Service Unavailable",
          headers: {
            "Content-Type": "text/html; charset=utf-8",
          },
        });
      })
    );
    return;
  }

  const isStaticPdaAsset =
    url.pathname.startsWith("/assets/erpnextkta/pda-hub/") ||
    (url.pathname.startsWith("/assets/erpnextkta/dist/") &&
      url.pathname.includes("pda-hub.bundle"));

  if (isStaticPdaAsset) {
    event.respondWith(
      caches.open(CACHE_NAME).then((cache) => {
        return cache.match(event.request).then((cachedResponse) => {
          const networkPromise = fetch(event.request)
            .then((networkResponse) => {
              if (networkResponse && networkResponse.status === 200) {
                cache.put(event.request, networkResponse.clone());
              }
              return networkResponse;
            })
            .catch(() => null);

          if (cachedResponse) {
            event.waitUntil(networkPromise);
            return cachedResponse;
          }

          return networkPromise.then((networkResponse) => {
            if (networkResponse) {
              return networkResponse;
            }
            return new Response("", {
              status: 504,
              statusText: "Gateway Timeout",
            });
          });
        });
      })
    );
  }
});
