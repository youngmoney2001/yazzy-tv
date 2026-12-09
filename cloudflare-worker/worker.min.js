/**
 * Yazzy TV — Cloudflare Worker proxy for explicitly authorized media streams.
 *
 * Configure ALLOWED_STREAM_HOSTS in Worker Settings > Variables as a comma-
 * separated list of exact hostnames. Empty/missing means deny all upstreams.
 * This is deliberately not an open proxy: HTTPS + exact host allowlist only.
 */
const UA = "YazzyTV-Authorized-Stream-Proxy/1.0";
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET,HEAD,OPTIONS",
  "Access-Control-Allow-Headers": "Range,Accept,Content-Type",
  "Access-Control-Expose-Headers": "Content-Length,Content-Range,Accept-Ranges,Content-Type",
  "Vary": "Origin",
};
const MAX_REDIRECTS = 4;
const MAX_PLAYLIST_BYTES = 1024 * 1024;

function jsonError(message, status) {
  return new Response(JSON.stringify({ error: message }), {
    status,
    headers: { ...CORS, "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}

function allowedHosts(env) {
  return new Set(String(env.ALLOWED_STREAM_HOSTS || "")
    .split(",").map((host) => host.trim().toLowerCase()).filter(Boolean));
}

function validateTarget(raw, hosts) {
  let target;
  try { target = new URL(raw); } catch { return null; }
  if (target.protocol !== "https:" || target.username || target.password) return null;
  if (target.port && target.port !== "443") return null;
  if (!target.hostname || !hosts.has(target.hostname.toLowerCase())) return null;
  return target;
}

function upstreamHeaders(target, request) {
  const headers = new Headers({
    "User-Agent": UA,
    "Accept": request.headers.get("Accept") || "*/*",
    "Accept-Encoding": "identity",
  });
  const range = request.headers.get("Range");
  if (range) headers.set("Range", range);
  return headers;
}

async function fetchAllowlisted(raw, request, hosts) {
  let target = validateTarget(raw, hosts);
  if (!target) throw new Error("host_not_allowlisted_or_invalid_url");
  for (let hop = 0; hop <= MAX_REDIRECTS; hop++) {
    const response = await fetch(target.toString(), {
      method: request.method,
      headers: upstreamHeaders(target, request),
      redirect: "manual",
      cf: { cacheTtl: 0, cacheEverything: false },
    });
    if (![301, 302, 303, 307, 308].includes(response.status)) {
      return { response, finalUrl: target.toString() };
    }
    const location = response.headers.get("Location");
    if (!location || hop === MAX_REDIRECTS) throw new Error("redirect_limit_or_missing_location");
    const next = new URL(location, target);
    const checked = validateTarget(next.toString(), hosts);
    if (!checked) throw new Error("redirect_host_not_allowlisted");
    target = checked;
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

async function handle(request, env) {
  const url = new URL(request.url);
  if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
  if (!["GET", "HEAD"].includes(request.method)) return jsonError("method_not_allowed", 405);

  let raw = "";
  try {
    const prefix = "/stream/";
    if (url.pathname.startsWith(prefix)) raw = decodeURIComponent(url.pathname.slice(prefix.length));
  } catch { return jsonError("malformed_stream_url", 400); }

  const hosts = allowedHosts(env);
  if (url.pathname === "/stream/__health") {
    const configured = hosts.size > 0;
    return new Response(JSON.stringify({
      service: "yazzy-authorized-stream-proxy",
      deployed: true,
      proxy_enabled: configured,
      allowlisted_host_count: hosts.size,
      note: configured
        ? "Proxy configured; each requested stream must still be authorized and reachable."
        : "Proxy disabled: ALLOWED_STREAM_HOSTS is empty."
    }), {
      status: configured ? 200 : 503,
      headers: { ...CORS, "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
    });
  }

  if (!url.pathname.startsWith("/stream/") || !raw) {
    return jsonError("not_found", 404);
  }
  if (!hosts.size) return jsonError("proxy_disabled_no_allowlisted_hosts", 503);
  if (!validateTarget(raw, hosts)) return jsonError("upstream_host_not_allowlisted_https_required", 403);

  let upstream;
  let finalUrl;
  try {
    ({ response: upstream, finalUrl } = await fetchAllowlisted(raw, request, hosts));
  } catch (error) {
    const reason = String(error?.message || "upstream_error");
    const denied = reason.includes("allowlist") || reason.includes("invalid_url");
    return jsonError(denied ? reason : "upstream_unavailable", denied ? 403 : 502);
  }

  const contentType = (upstream.headers.get("Content-Type") || "").toLowerCase();
  const isHls = contentType.includes("mpegurl") || /\.m3u8(?:$|[?#])/i.test(finalUrl);
  const headers = new Headers(CORS);
  headers.set("Cache-Control", "no-store");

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
  async fetch(request, env) {
    try { return await handle(request, env || {}); }
    catch { return jsonError("internal_proxy_error", 500); }
  },
};
