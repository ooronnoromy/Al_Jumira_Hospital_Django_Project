/* Keep all hospital data on the live server; never cache pages or responses.
   Page loads use navigation preload, so the server receives the browser's own navigation
   request (Sec-Fetch-Dest: document / iframe). It needs that header to answer a load or
   reload with the workspace frame shell (navigation.wants_workspace_shell); re-fetching
   event.request from the worker arrives as Sec-Fetch-Dest: empty and returned the bare page.
   The worker only adds an offline page when the network is unavailable. */
'use strict';
const OFFLINE_PAGE =
  '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
  '<title>Al-Jumira Hospital — Connection needed</title><style>body{margin:10vh auto;padding:24px;max-width:440px;font:16px/1.6 system-ui;color:#10386f}button{padding:10px 20px;font:inherit}</style>' +
  '<h1>Connection needed</h1><p>Connect to the internet or your hospital network, then try again.</p><button onclick="location.reload()">Try again</button></html>';
const offline = () => new Response(OFFLINE_PAGE, {
  status: 503,
  headers: {'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store'},
});

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil((async () => {
  if (self.registration.navigationPreload) await self.registration.navigationPreload.enable();
  await self.clients.claim();
})()));
self.addEventListener('fetch', event => {
  if (event.request.mode !== 'navigate' || event.request.method !== 'GET') return;
  event.respondWith((async () => {
    try {
      const preloaded = await event.preloadResponse;
      if (preloaded) return preloaded;
      // Browsers without navigation preload: fetch directly.
      return await fetch(event.request);
    } catch (error) {
      return offline();
    }
  })());
});
