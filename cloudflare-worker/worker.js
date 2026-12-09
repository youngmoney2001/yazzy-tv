/**
 * Yazzy TV — source-agnostic public video relay.
 *
 * Accepts public HTTP(S) media URLs without a per-provider hostname allowlist.
 * Blocks local/private/reserved literal destinations, credentials and unusual
 * ports; manually validates every redirect. Do not use this as a general-purpose
 * web proxy. Configure Cloudflare rate limits and protect the Worker URL.
 */
const UA = "YazzyTV-Video-Relay/1.1";
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET,HEAD,OPTIONS",
  "Access-Control-Allow-Headers": "Range,Accept,Content-Type",
  "Access-Control-Expose-Headers": "Content-Length,Content-Range,Accept-Ranges,Content-Type",
  "Vary": "Origin",
};
const MAX_REDIRECTS = 5;
const MAX_PLAYLIST_BYTES = 1024 * 1024;
const REDIRECTS = new Set([301, 302, 303, 307, 308]);

function jsonError(message, status) {
  return new Response(JSON.stringify({ error: message }), {
    status,
    headers: { ...CORS, "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}

function isBlockedIPv4(host) {
  const parts = host.split(".");
  if (parts.length !== 4 || parts.some((part) => !/^\d{1,3}$/.test(part))) return false;
  const octets = parts.map(Number);
  if (octets.some((n) => n > 255)) return true;
  const [a, b] = octets;
  return a === 0 || a === 10 || a === 127 || a >= 224 ||
    (a === 100 && b >= 64 && b <= 127) ||
    (a === 169 && b === 254) ||
    (a === 172 && b >= 16 && b <= 31) ||
    (a === 192 && (b === 0 || b === 168)) ||
    (a === 198 && (b === 18 || b === 19)) ||
    (a === 203 && b === 0);
}

function isSafePublicTarget(raw) {
  let target;
  try { target = new URL(raw); } catch { return null; }
  if (!["http:", "https:"].includes(target.protocol)) return null;
  if (target.username || target.password) return null;
  if (target.port && !["80", "443"].includes(target.port)) return null;

  const host = target.hostname.toLowerCase().replace(/^\[|\]$/g, "");
  if (!host || host === "localhost" || host.endsWith(".localhost") ||
      host.endsWith(".local") || host.endsWith(".internal") ||
      host.endsWith(".lan") || host === "metadata.google.internal" ||
      host === "metadata") return null;

  // IPv6 literals are rejected rather than risking access to local/link-local ranges.
  if (host.includes(":")) return null;
  if (isBlockedIPv4(host)) return null;
  return target;
}

function upstreamHeaders(request) {
  const headers = new Headers({
    "User-Agent": UA,
    "Accept": request.headers.get("Accept") || "*/*",
    "Accept-Encoding": "identity",
  });
  const range = request.headers.get("Range");
  if (range) headers.set("Range", range);
  return headers;
}

async function fetchPublic(raw, request) {
  let target = isSafePublicTarget(raw);
  if (!target) throw new Error("invalid_or_non_public_destination");

  for (let hop = 0; hop <= MAX_REDIRECTS; hop++) {
    const response = await fetch(target.toString(), {
      method: request.method,
      headers: upstreamHeaders(request),
      redirect: "manual",
      cf: { cacheTtl: 0, cacheEverything: false },
    });

    if (!REDIRECTS.has(response.status)) {
      return { response, finalUrl: target.toString() };
    }
    const location = response.headers.get("Location");
    if (!location || hop === MAX_REDIRECTS) throw new Error("redirect_limit_or_missing_location");
    const next = isSafePublicTarget(new URL(location, target).toString());
    if (!next) throw new Error("redirect_to_non_public_destination");
    target = next;
  }
  throw new Error("redirect_limit_exceeded");
}

function proxiedUrl(raw, baseUrl) {
  const absolute = new URL(raw, baseUrl).toString();
  return "/stream/" + encodeURIComponent(absolute);
}

function rewritePlaylist(text, baseUrl) {
  return text.split(/\r?\n/).map((line) => {
    const trimmed = line.trim();
    if (!trimmed) return line;
    if (trimmed.startsWith("#")) {
      return line.replace(/URI="([^"]+)"/g, (_, raw) => {
        try { return 'URI="' + proxiedUrl(raw, baseUrl) + '"'; }
        catch { return 'URI="' + raw + '"'; }
      });
    }
    try { return proxiedUrl(trimmed, baseUrl); }
    catch { return line; }
  }).join("\n");
}

async function readBoundedText(response, maxBytes) {
  const reader = response.body?.getReader();
  if (!reader) return "";
  const chunks = [];
  let total = 0;
  const decoder = new TextDecoder();
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > maxBytes) {
        await reader.cancel();
        throw new Error("playlist_too_large");
      }
      chunks.push(decoder.decode(value, { stream: true }));
    }
    chunks.push(decoder.decode());
    return chunks.join("");
  } finally {
    reader.releaseLock();
  }
}

async function handle(request) {
  const url = new URL(request.url);
  if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
  if (!["GET", "HEAD"].includes(request.method)) return jsonError("method_not_allowed", 405);

  if (url.pathname === "/stream/__health") {
    return new Response(JSON.stringify({
      service: "yazzy-video-relay",
      deployed: true,
      proxy_enabled: true,
      source_mode: "public-http-https-with-private-destination-protection",
      features: ["hls", "ts", "m4s", "mp4", "range", "redirects"],
    }), {
      status: 200,
      headers: { ...CORS, "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
    });
  }

  const prefix = "/stream/";
  if (!url.pathname.startsWith(prefix)) return jsonError("not_found", 404);

  let raw;
  try { raw = decodeURIComponent(url.pathname.slice(prefix.length)); }
  catch { return jsonError("malformed_stream_url", 400); }
  if (!raw) return jsonError("missing_stream_url", 400);
  if (!isSafePublicTarget(raw)) return jsonError("invalid_or_non_public_destination", 403);

  let upstream;
  let finalUrl;
  try {
    ({ response: upstream, finalUrl } = await fetchPublic(raw, request));
  } catch (error) {
    const reason = String(error?.message || "");
    const denied = reason.includes("invalid") || reason.includes("non_public");
    return jsonError(denied ? reason : "upstream_unavailable", denied ? 403 : 502);
  }

  const contentType = (upstream.headers.get("Content-Type") || "").toLowerCase();
  const isHls = contentType.includes("mpegurl") || /\.m3u8(?:$|[?#])/i.test(finalUrl);
  const headers = new Headers(CORS);
  headers.set("Cache-Control", "no-store");
  headers.set("X-Content-Type-Options", "nosniff");

  if (isHls && request.method === "GET" && upstream.ok) {
    try {
      const playlist = await readBoundedText(upstream, MAX_PLAYLIST_BYTES);
      if (!playlist.trimStart().startsWith("#EXTM3U")) return jsonError("invalid_hls_playlist", 502);
      headers.set("Content-Type", "application/vnd.apple.mpegurl; charset=utf-8");
      return new Response(rewritePlaylist(playlist, finalUrl), { status: upstream.status, headers });
    } catch (error) {
      return jsonError(String(error?.message || "").includes("too_large") ? "playlist_too_large" : "playlist_read_failed", 502);
    }
  }

  for (const key of ["Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"]) {
    const value = upstream.headers.get(key);
    if (value) headers.set(key, value);
  }
  return new Response(request.method === "HEAD" ? null : upstream.body, {
    status: upstream.status,
    headers,
  });
}

export default {
  async fetch(request) {
    try { return await handle(request); }
    catch { return jsonError("internal_proxy_error", 500); }
  },
};
