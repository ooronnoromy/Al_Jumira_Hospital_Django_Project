/* Keep all hospital data on the live server; never cache pages or responses. */
'use strict';
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', event => {
  if (event.request.mode !== 'navigate' || event.request.method !== 'GET') return;
  event.respondWith(fetch(event.request).catch(() => new Response(
    '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>Al-Jumira Hospital — Connection needed</title><style>body{margin:10vh auto;padding:24px;max-width:440px;font:16px/1.6 system-ui;color:#10386f}button{padding:10px 20px;font:inherit}</style>' +
    '<h1>Connection needed</h1><p>Connect to the internet or your hospital network, then try again.</p><button onclick="location.reload()">Try again</button></html>',
    {status: 503, headers: {'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store'}}
  )));
});
