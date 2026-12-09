/**
 * Yazzy TV — Proxy de flux pour Cloudflare Workers (gratuit, sans serveur).
 *
 * Rôle : exactement le même que server.py, mais hébergé en https chez Cloudflare :
 *   GET https://<ton-worker>.workers.dev/stream/<URL encodée>
 *   GET https://<ton-worker>.workers.dev/stream/__health  → « yazzy-proxy: ok »
 *
 * - envoie un User-Agent de navigateur + Referer/Origin de la source (certains
 *   CDN renvoient 403 sans ces en-têtes) ;
 * - ajoute les en-têtes CORS (sinon le navigateur refuse de lire le flux) ;
 * - réécrit les playlists M3U8 en URLs RELATIVES vers le proxy (segments,
 *   sous-playlists, clés, init segments) — indispensable pour le direct.
 *
 * Installation (aucun terminal nécessaire) :
 *   1. https://dash.cloudflare.com → Workers & Pages → Create → Worker
 *   2. Remplace tout le code par celui ci-dessous → Deploy
 *   3. Copie l'URL affichée : https://xxxx-xxxx.workers.dev
 *   4. Sur le site Yazzy TV : panneau « Lecture directe » → colle cette URL → Enregistrer
 *
 * Le plan gratuit Cloudflare Workers autorise 100 000 requêtes/jour : largement
 * suffisant pour un usage personnel et pour tester (un direct consomme une
 * requête par segment, soit ~1 par 4 s par téléspectateur).
 */

const UA =
  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 " +
  "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36";

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET,HEAD,OPTIONS",
  "Access-Control-Allow-Headers": "*",
  "Access-Control-Expose-Headers": "*",
};

// En-têtes « navigateur venu de la source » : Referer et Origin de l'hôte cible.
function sourceHeaders(target) {
  const h = {
    "User-Agent": UA,
    Accept: "*/*",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
    "Accept-Encoding": "identity",
  };
  try {
    const o = new URL(target).origin;
    h.Referer = o + "/";
    h.Origin = o;
  } catch {}
  return h;
}

// Réécrit une playlist HLS : chaque URL devient une URL RELATIVE encodée.
// Relative = fonctionne aussi bien à la racine du Worker que derrière un préfixe.
function rewritePlaylist(text, baseUrl) {
  return text
    .split(/\r?\n/)
    .map((line) => {
      const trimmed = line.trim();
      if (!trimmed) return line;
      if (trimmed.startsWith("#")) {
        return line.replace(/URI="([^"]+)"/g, (_, raw) => {
          try {
            return 'URI="' + encodeURIComponent(new URL(raw, baseUrl).toString()) + '"';
          } catch {
            return `URI="${raw}"`;
          }
        });
      }
      try {
        return encodeURIComponent(new URL(trimmed, baseUrl).toString());
      } catch {
        return line;
      }
    })
    .join("\n");
}

async function handle(request) {
  const url = new URL(request.url);
  const cors = { ...CORS };

  if (request.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: cors });
  }

  // /stream/<url encodée>  (tolère aussi /<url encodée>)
  const raw = decodeURIComponent(url.pathname.replace(/^\/stream\//, "").replace(/^\//, ""));

  // Sonde utilisée par le site pour vérifier que le proxy répond
  if (!raw || raw === "__health") {
    return new Response("yazzy-proxy: ok", {
      status: 200,
      headers: { ...cors, "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" },
    });
  }

  if (!/^https?:\/\//i.test(raw)) {
    return new Response("URL de flux invalide (attendu : /stream/<https%3A%2F%2F…>)", {
      status: 400,
      headers: { ...cors, "Content-Type": "text/plain; charset=utf-8" },
    });
  }

  // Certains flux DASH (et les vidéos à plages d'octets) ne fonctionnent que si
  // la requête Range du navigateur est transmise à la source.
  const reqHeaders = sourceHeaders(raw);
  const range = request.headers.get("Range") || request.headers.get("range");
  if (range) reqHeaders.Range = range;

  let upstream;
  try {
    upstream = await fetch(raw, {
      headers: reqHeaders,
      redirect: "follow",
      cf: { cacheTtl: 0, cacheEverything: false },
    });
  } catch (e) {
    return new Response("Flux injoignable : " + e.message, {
      status: 502,
      headers: { ...cors, "Content-Type": "text/plain; charset=utf-8" },
    });
  }

  const ctype = (upstream.headers.get("content-type") || "").toLowerCase();
  const isHls =
    ctype.includes("mpegurl") ||
    ctype.includes("m3u8") ||
    /\.m3u8(\?|$)/i.test(raw) ||
    /\.m3u8(\?|$)/i.test(upstream.url || "");

  if (isHls) {
    let text = "";
    try {
      text = await upstream.text();
    } catch (e) {
      return new Response("Playlist illisible : " + e.message, {
        status: 502,
        headers: { ...cors, "Content-Type": "text/plain; charset=utf-8" },
      });
    }
    // base = URL finale (après redirections) : les URLs relatives doivent être
    // résolues par rapport à elle, sinon les segments pointent au mauvais endroit.
    const body = text.trimStart().startsWith("#EXTM3U")
      ? rewritePlaylist(text, upstream.url || raw)
      : text;
    return new Response(body, {
      status: upstream.status,
      headers: {
        ...cors,
        "Content-Type": "application/vnd.apple.mpegurl",
        "Cache-Control": "no-store",
      },
    });
  }

  // Segments (.ts, .m4s, .mp4, clés AES…) : on streame tel quel sans bufferiser.
  const headers = { ...cors };
  const passthrough = ["content-type", "content-length", "content-range", "accept-ranges"];
  for (const k of passthrough) {
    const v = upstream.headers.get(k);
    if (v) headers[k] = v;
  }
  headers["Cache-Control"] = "no-store";
  return new Response(upstream.body, { status: upstream.status, headers });
}

export default {
  async fetch(request) {
    try {
      return await handle(request);
    } catch (e) {
      return new Response("Erreur du proxy : " + e.message, {
        status: 500,
        headers: { ...CORS, "Content-Type": "text/plain; charset=utf-8" },
      });
    }
  },
};
