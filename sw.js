// Keep the existing /german-cards/ scope. Only manage our own app shell.
const EXPECT='12a3e4a7b0fb02ca2e70a6cd18c33a89532563081ea053cb7dd8c3546deb86a1', NAME='gc-shell-v13-'+EXPECT.slice(0,12);
const root=self.registration.scope, home=new URL('index.html',root).href;
self.addEventListener('install',event=>event.waitUntil((async()=>{
 const r=await fetch(home,{cache:'reload'});
 if(!r.ok)throw Error('index unavailable');
 const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await r.clone().arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join('');
 if(hash!==EXPECT)throw Error('release incomplete');
 const cache=await caches.open(NAME);
 await cache.put(home,r);
 await self.skipWaiting();
})()));
self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()));
self.addEventListener('fetch',event=>{
 const req=event.request, url=new URL(req.url);url.search='';url.hash='';
 if(req.method!=='GET'||req.mode!=='navigate'||(url.href!==root&&url.href!==home))return;
 event.respondWith((async()=>{
  try { const r=await fetch(req,{cache:'no-cache'});if(r.ok)return r }catch{}
  const local=await (await caches.open(NAME)).match(home);
  return local||new Response('Offline',{status:503});
 })());
});
