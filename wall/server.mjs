import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { URL } from 'node:url';

const PORT = Number(process.env.PORT || 80);
const ALLOWED_LOCAL = new Set((process.env.ALLOWED_LOCAL_HOSTS || 'dispatcharr').split(',').map(x => x.trim().toLowerCase()).filter(Boolean));
const WALL_DIR = '/app';
const PLAYLISTS_DIR = '/playlists';
const OFFICIAL_FILE = path.join(PLAYLISTS_DIR, 'official_channels.json');
const CUSTOM_FILE = path.join(PLAYLISTS_DIR, 'custom_channels.json');
const TV_UA_RE = /Tizen|SMART-TV|SmartTV|Web0S|webOS|NetCast|VIDAA|BRAVIA|HbbTV|Viera|Philips|Android TV|AFT|SamsungBrowser|Version\/5\.0 Chrome\/108/i;

function loadChannels() {
  let official = [], custom = [];
  try { official = JSON.parse(fs.readFileSync(OFFICIAL_FILE, 'utf8')); } catch {}
  try { custom = JSON.parse(fs.readFileSync(CUSTOM_FILE, 'utf8')); } catch {}
  return { official, custom };
}
function saveCustom(list) { fs.writeFileSync(CUSTOM_FILE, JSON.stringify(list, null, 2), 'utf8'); }
function isAllowedProxyUrl(raw) {
  try {
    const u = new URL(raw);
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return false;
    const h = u.hostname.toLowerCase();
    if (ALLOWED_LOCAL.has(h)) return true;
    if (h === 'localhost' || h === '127.0.0.1' || h === '::1' || h.startsWith('169.254.') || h.startsWith('10.') || h.startsWith('192.168.') || h.startsWith('172.16.')) return false;
    return true;
  } catch { return false; }
}
function rewriteM3u8(text, baseUrl) {
  const wrap = (ref) => {
    try { return `/proxy?url=${encodeURIComponent(new URL(ref, baseUrl).toString())}`; }
    catch { return ref; }
  };
  return text.split(/\r?\n/).map((line) => {
    const t = line.trim();
    if (!t) return line;
    if (t.startsWith('#')) return line.replace(/URI="([^"]+)"/g, (_, uri) => `URI="${wrap(uri)}"`);
    return wrap(t);
  }).join('\n');
}

async function fetchWithRetry(target, rangeHeader, maxAttempts = 3) {
  let lastErr;
  for (let attempt = 1; attempt <= maxAttempts; attempt++) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), attempt === 1 ? 12000 : 18000);
    try {
      const headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0.0.0 Safari/537.36',
        'Accept': '*/*'
      };
      if (rangeHeader) headers['Range'] = rangeHeader;
      const resp = await fetch(target, { signal: ctrl.signal, redirect: 'follow', headers });
      clearTimeout(timer);
      if (resp.status >= 500 && attempt < maxAttempts) {
        await new Promise((r) => setTimeout(r, 350 * attempt));
        continue;
      }
      return resp;
    } catch (err) {
      clearTimeout(timer);
      lastErr = err;
      if (attempt < maxAttempts) await new Promise((r) => setTimeout(r, 350 * attempt));
    }
  }
  throw lastErr || new Error('Upstream fetch failed');
}

const server = http.createServer(async (req, res) => {
  try {
    const reqUrl = new URL(req.url, `http://${req.headers.host || 'localhost'}`);
    const pathname = reqUrl.pathname;
    const ua = req.headers['user-agent'] || '';
    res.setHeader('Access-Control-Allow-Origin', '*');
    res.setHeader('Access-Control-Allow-Methods', 'GET, POST, DELETE, OPTIONS');
    res.setHeader('Access-Control-Allow-Headers', 'Content-Type, Range');
    if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return; }

    if (pathname === '/' || pathname === '/index.html') {
      console.log(`[REQ] ${req.socket.remoteAddress} ${pathname} UA=${ua.slice(0, 90)}`);
      if (TV_UA_RE.test(ua) && reqUrl.searchParams.get('wall') !== '1') {
        res.writeHead(302, { Location: '/tv' }); res.end(); return;
      }
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' });
      res.end(fs.readFileSync(path.join(WALL_DIR, 'index.html'), 'utf8'));
      return;
    }
    if (pathname === '/tv' || pathname === '/tv.html') {
      console.log(`[TV] ${req.socket.remoteAddress} ${pathname} UA=${ua.slice(0, 90)}`);
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' });
      res.end(fs.readFileSync(path.join(WALL_DIR, 'tv.html'), 'utf8'));
      return;
    }
    if (pathname === '/hls.min.js') {
      res.writeHead(200, { 'Content-Type': 'application/javascript; charset=utf-8', 'Cache-Control': 'public, max-age=86400' });
      res.end(fs.readFileSync(path.join(WALL_DIR, 'hls.min.js')));
      return;
    }
    if (pathname === '/api/channels' && req.method === 'GET') {
      res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
      res.end(JSON.stringify(loadChannels()));
      return;
    }
    if (pathname === '/api/channels' && req.method === 'POST') {
      let body = ''; for await (const chunk of req) body += chunk;
      const item = JSON.parse(body || '{}');
      if (!item.name || !item.url) { res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' }); res.end(JSON.stringify({ error: 'Wymagana nazwa i URL' })); return; }
      const { custom } = loadChannels();
      const lang = String(item.lang || 'pl').trim().toLowerCase().slice(0, 5);
      const entry = { id: 'custom_' + Date.now(), cat: 'CUSTOM', name: String(item.name).trim().slice(0, 80), group: String(item.group || 'Własne').trim().slice(0, 40), logo: '', url: String(item.url).trim(), lang, audioLangs: [lang], hasSubs: Boolean(item.hasSubs), subLangs: [] };
      custom.unshift(entry); saveCustom(custom);
      res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' }); res.end(JSON.stringify({ ok: true, channel: entry }));
      return;
    }
    if (pathname.startsWith('/api/channels/') && req.method === 'DELETE') {
      const id = decodeURIComponent(pathname.slice('/api/channels/'.length));
      const { custom } = loadChannels(); saveCustom(custom.filter((c) => c.id !== id));
      res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' }); res.end(JSON.stringify({ ok: true }));
      return;
    }
    if (pathname === '/playlist.m3u') {
      const { official, custom } = loadChannels();
      const lines = ['#EXTM3U'];
      for (const ch of [...custom, ...official]) {
        lines.push(`#EXTINF:-1 tvg-logo="${(ch.logo || '').replace(/"/g, '')}" group-title="${(ch.group || ch.cat || 'General').replace(/"/g, '')}",${ch.name}`);
        lines.push(ch.url);
      }
      res.writeHead(200, { 'Content-Type': 'audio/x-mpegurl; charset=utf-8', 'Cache-Control': 'no-store' }); res.end(lines.join('\n') + '\n');
      return;
    }
    if (pathname === '/proxy') {
      const target = reqUrl.searchParams.get('url') || '';
      if (!isAllowedProxyUrl(target)) { res.writeHead(400, { 'Content-Type': 'text/plain; charset=utf-8' }); res.end('Invalid URL'); return; }
      try {
        const upstream = await fetchWithRetry(target, req.headers['range']);
        const ct = (upstream.headers.get('content-type') || '').toLowerCase();
        const finalUrl = upstream.url || target;
        const isManifest = ct.includes('mpegurl') || finalUrl.toLowerCase().includes('.m3u8') || finalUrl.toLowerCase().includes('.m3u');
        if (isManifest) {
          const text = await upstream.text();
          if (text.trimStart().startsWith('#EXTM3U')) {
            res.writeHead(upstream.status, {
              'Content-Type': 'application/vnd.apple.mpegurl; charset=utf-8',
              'Cache-Control': 'no-store, no-cache, must-revalidate',
              'Pragma': 'no-cache'
            });
            res.end(rewriteM3u8(text, finalUrl)); return;
          }
          res.writeHead(upstream.status, { 'Content-Type': ct || 'text/plain', 'Cache-Control': 'no-store' }); res.end(text); return;
        }
        const outHeaders = {
          'Content-Type': ct || 'application/octet-stream',
          'Cache-Control': 'no-store'
        };
        const cl = upstream.headers.get('content-length');
        const cr = upstream.headers.get('content-range');
        if (cl) outHeaders['Content-Length'] = cl;
        if (cr) outHeaders['Content-Range'] = cr;
        res.writeHead(upstream.status, outHeaders);
        if (upstream.body) {
          for await (const chunk of upstream.body) {
            if (res.writableEnded || res.destroyed) break;
            res.write(chunk);
          }
        }
        if (!res.writableEnded) res.end();
      } catch (err) {
        if (!res.headersSent) res.writeHead(502, { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' });
        if (!res.writableEnded) res.end('Upstream error: ' + (err && err.message ? err.message : 'failed'));
      }
      return;
    }
    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' }); res.end('Not Found');
  } catch (e) {
    if (!res.headersSent) res.writeHead(500, { 'Content-Type': 'text/plain; charset=utf-8' });
    if (!res.writableEnded) res.end('Server error: ' + (e && e.message ? e.message : e));
  }
});
server.listen(PORT, '0.0.0.0', () => console.log(`Homelab TV Hub listening on :${PORT}`));