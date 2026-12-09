/**
 * Yazzy TV — Cloud Function : proxy de streaming /stream/<url>
 * Rejoue les flux directs (HLS/DASH) vers le client, en évitant les blocages
 * CORS / referer des sources externes (même logique que server.py local).
 */
const functions = require("firebase-functions");
const https = require("https");
const { URL } = require("url");

function fetchStream(targetUrl, redirects = 0) {
  return new Promise((resolve, reject) => {
    if (redirects > 4) return reject(new Error("Trop de redirections"));
    let u;
    try {
      u = new URL(targetUrl);
    } catch (e) {
      return reject(e);
    }
    const req = https.request(
      {
        hostname: u.hostname,
        path: u.pathname + u.search,
        port: u.port || 443,
        method: "GET",
        headers: {
          "User-Agent": "YazzyTV/1.0 (proxy de streaming)",
          "Referer": "https://yazzy-tv.web.app/",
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

exports.streamProxy = functions.https.onRequest((req, res) => {
  // /stream/<urlencoded target>
  const target = decodeURIComponent(
    req.path.replace(/^\/stream\//, "") || ""
  );
  if (!target || !/^https?:\/\//.test(target)) {
    res.status(400).send("URL de flux invalide");
    return;
  }
  fetchStream(target)
    .then((upstream) => {
      res.status(upstream.statusCode || 200);
      const ct = upstream.headers["content-type"];
      if (ct) res.set("Content-Type", ct);
      const cl = upstream.headers["content-length"];
      if (cl) res.set("Content-Length", cl);
      upstream.pipe(res);
    })
    .catch((err) => {
      functions.logger.warn("streamProxy erreur :", err.message, target);
      res.status(502).send("Flux non accessible : " + err.message);
    });
});
