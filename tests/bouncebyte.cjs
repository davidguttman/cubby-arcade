'use strict';
// A stand-in for https://bouncebyte.dev on this machine: GET /:channel is an event stream, POST /:channel is
// copied to everyone listening, the sender too. It stores nothing and breaks off a stream without warning.
const http = require('node:http');
async function bouncebyte() {
  const rooms = new Map(), relay = {posts: [], gets: 0, refuse: null, lose: () => false};
  const server = http.createServer((request, response) => {
    const room = request.url.slice(1);
    response.setHeader('Access-Control-Allow-Origin', '*');
    const no = relay.refuse?.(request);
    if (request.method === 'GET') relay.gets++;
    if (no) { request.resume(); response.writeHead(no.status, no.retry ? {'Retry-After': String(no.retry)} : {}); return response.end('no\n'); }
    if (request.method === 'GET') {
      response.writeHead(200, {'Content-Type': 'text/event-stream; charset=utf-8'}); response.write(':ok\n\n');
      if (!rooms.has(room)) rooms.set(room, new Set()); rooms.get(room).add(response);
      response.on('close', () => rooms.get(room).delete(response)); return;
    }
    let body = ''; request.setEncoding('utf8'); request.on('data', chunk => { body += chunk; });
    request.on('end', () => {
      if (Buffer.byteLength(body) > 16384) { response.writeHead(413); return response.end(); }
      relay.posts.push({room, body}); response.writeHead(201); response.end();
      if (!relay.lose(body)) for (const listener of rooms.get(room) || []) listener.write('data: ' + body + '\n\n');
    });
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  return Object.assign(relay, {url: 'http://127.0.0.1:' + server.address().port,
    listeners: room => rooms.get(room)?.size || 0,
    heartbeat() { for (const all of rooms.values()) for (const each of all) each.write(':heartbeat\n\n'); },
    hangUp() { for (const all of rooms.values()) for (const each of all) each.destroy(); },
    close() { server.closeAllConnections(); return new Promise(done => server.close(done)); }});
}
module.exports = {bouncebyte};
