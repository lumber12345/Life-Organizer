const CACHE = 'life-organizer-v10';
const ASSETS = ['./', './index.html', './manifest.json', './icons/icon-192.png', './icons/icon-512.png', './icons/icon-180.png'];
self.addEventListener('install', e => e.waitUntil(caches.open(CACHE).then(c => c.addAll(ASSETS)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET') return;
  const url = new URL(e.request.url);
  if (url.origin !== self.location.origin || url.pathname.includes('/api/')) return;
  if (e.request.mode === 'navigate' && ['share_title','share_text','share_url'].some(k => url.searchParams.has(k))) {
    e.respondWith(caches.match('./index.html').then(cached => cached || fetch(e.request))); return;
  }
  e.respondWith(caches.match(e.request).then(cached => {
    const network = fetch(e.request).then(res => {
      if (res && res.status === 200) caches.open(CACHE).then(c => c.put(e.request, res.clone()));
      return res;
    }).catch(() => cached);
    return cached || network;
  }));
});
self.addEventListener('push', event => {
  let data={}; try { data=event.data ? event.data.json() : {}; } catch (_) {}
  event.waitUntil(self.registration.showNotification(data.title || 'Life Organizer reminders', {
    body:data.body || 'Open Life Organizer to view your reminders.',
    icon:'./icons/icon-192.png', badge:'./icons/icon-192.png', tag:'life-organizer-'+Date.now(), data:{destination:'calendar'}
  }));
});
self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil(self.clients.matchAll({type:'window',includeUncontrolled:true}).then(async windows => {
    const existing=windows.find(c => new URL(c.url).origin===self.location.origin && new URL(c.url).pathname.startsWith(new URL(self.registration.scope).pathname));
    if(existing){ await existing.focus(); existing.postMessage({type:'OPEN_CALENDAR'}); return; }
    return self.clients.openWindow(new URL('./index.html#calendar',self.registration.scope).href);
  }));
});
