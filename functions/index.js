/**
 * Yazzy TV — Cloud Function : proxy de streaming /stream/<url>
 * Rejoue les flux directs (HLS/DASH) vers le client, en évitant les blocages
 * CORS / referer des sources externes (même logique que server.py local).
 *
 * ⚠️ Nécessite le plan Blaze (pay-as-you-go) : le plan gratuit Spark ne peut pas
 * déployer de Cloud Functions. Sur Firebase Hosting gratuit, index.html détecte
 * l'absence de proxy (sonde /stream/__health) et lit les flux en direct, ou
 * utilise un proxy externe (server.py / Docker / Cloud Run) configuré dans l'interface.
 *
 * Les playlists M3U8 sont réécrites avec des URLs RELATIVES : elles fonctionnent
 * donc aussi bien derrière le rewrite Hosting que sur une URL directe de fonction.
 */
const functions = require("firebase-functions");
const https = require("https");
const http = require("http");
const { URL } = require("url");

const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36";
const HEALTH = "yazzy-proxy: ok";

function fetchStream(targetUrl, redirects = 0) {
  return new Promise((resolve, reject) => {
    if (redirects > 4) return reject(new Error("Trop de redirections"));
    let u;
    try {
      u = new URL(targetUrl);
    } catch (e) {
      return reject(e);
    }
    if (u.protocol !== "https:" && u.protocol !== "http:") {
      return reject(new Error("Protocole non supporté"));
    }
    const lib = u.protocol === "https:" ? https : http;
    const req = lib.request(
      {
        hostname: u.hostname,
        path: u.pathname + u.search,
        port: u.port || (u.protocol === "https:" ? 443 : 80),
        method: "GET",
        headers: {
          "User-Agent": UA,
          Referer: u.origin + "/",
          Accept: "*/*",
        },
        timeout: 20000,
      },
      (res) => {
        if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) {
          res.resume();
          const next = new URL(res.headers.location, targetUrl).toString();
          return resolve(fetchStream(next, redirects + 1));
        }
        resolve(res);
      }
    );
    req.on("error", reject);
    req.on("timeout", () => req.destroy(new Error("timeout")));
    req.end();
  });
}

// Réécrit les URLs d'une playlist HLS en URLs relatives (compatibles proxy externe)
function rewritePlaylist(text, baseUrl) {
  return text
    .split(/\r?\n/)
    .map((line) => {
      const trimmed = line.trim();
      if (!trimmed) return line;
      if (trimmed.startsWith("#")) {
        return line.replace(/URI="([^"]+)"/g, (_, raw) => {
          let resolved;
          try {
            resolved = new URL(raw, baseUrl).toString();
          } catch {
            return `URI="${raw}"`;
          }
          return `URI="${encodeURIComponent(resolved)}"`;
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

exports.streamProxy = functions.https.onRequest((req, res) => {
  // Chemins possibles : /stream/<url encodée> ou /<url encodée> (rewrite Hosting)
  const rawPath = req.path || req.url || "";
  const target = decodeURIComponent(rawPath.replace(/^\/stream\//, "").replace(/^\//, "") || "");

  // Sonde de disponibilité utilisée par le site
  if (!target || target === "__health") {
    res.set("Content-Type", "text/plain; charset=utf-8");
    res.set("Access-Control-Allow-Origin", "*");
    res.status(200).send(HEALTH);
    return;
  }
  if (!/^https?:\/\//i.test(target)) {
    res.status(400).send("URL de flux invalide");
    return;
  }
  // Le navigateur d'une autre origine (proxy externe) doit pouvoir lire la réponse
  res.set("Access-Control-Allow-Origin", "*");

  fetchStream(target)
    .then((upstream) => {
      const ct = (upstream.headers["content-type"] || "").toLowerCase();
      const isHls =
        ct.includes("mpegurl") ||
        ct.includes("m3u8") ||
        /\.m3u8(\?|$)/i.test(target);

      if (isHls) {
        const chunks = [];
        upstream.on("data", (c) => chunks.push(c));
        upstream.on("end", () => {
          const text = Buffer.concat(chunks).toString("utf8");
          res.status(upstream.statusCode || 200);
          res.set("Content-Type", "application/vnd.apple.mpegurl");
          res.set("Cache-Control", "no-store");
          res.set("Access-Control-Allow-Origin", "*");
          res.send(rewritePlaylist(text, target));
        });
        upstream.on("error", () => res.status(502).send("Flux interrompu"));
        return;
      }

      res.status(upstream.statusCode || 200);
      const contentType = upstream.headers["content-type"];
      if (contentType) res.set("Content-Type", contentType);
      const contentLength = upstream.headers["content-length"];
      if (contentLength) res.set("Content-Length", contentLength);
      res.set("Cache-Control", "no-store");
      upstream.pipe(res);
      upstream.on("error", () => {
        try {
          res.end();
        } catch {}
      });
    })
    .catch((err) => {
      functions.logger.warn("streamProxy erreur :", err.message, target);
      res.status(502).send("Flux non accessible : " + err.message);
    });
});
