/**
 * Tests de la règle « dire ce qui marche » (aucune dépendance) :
 *   node tests/play-rank.test.mjs      (ou : npm test)
 *
 * Ils extraient les fonctions depuis index.html — la page reste un fichier
 * unique, on ne duplique donc pas la logique dans un module séparé.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const js = html.match(/<script>([\s\S]*?)<\/script>/)[1];

let pass = 0, fail = 0;
const t = (name, cond, extra = "") => {
  if (cond) { pass++; console.log(`  ok   ${name}`); }
  else { fail++; console.log(`  FAIL ${name}${extra ? " → " + extra : ""}`); }
};

function grab(name) {
  const start = js.indexOf(`function ${name}(`);
  if (start < 0) throw new Error(`fonction introuvable dans index.html : ${name}`);
  let depth = 0;
  for (let i = js.indexOf("{", start); i < js.length; i++) {
    if (js[i] === "{") depth++;
    else if (js[i] === "}") { depth--; if (!depth) return js.slice(start, i + 1); }
  }
  throw new Error(`accolades non fermées : ${name}`);
}

// Même liste que PROXY_PORTS dans index.html (ports que Cloudflare sait joindre).
const PROXY_PORTS = new Set([80, 8080, 8880, 2052, 2082, 2086, 2095, 443, 8443, 2053, 2083, 2087, 2096]);
function portReachable(url) {
  try {
    const u = new URL(url);
    if (u.protocol !== "http:" && u.protocol !== "https:") return false;
    const p = u.port ? Number(u.port) : (u.protocol === "https:" ? 443 : 80);
    return PROXY_PORTS.has(p);
  } catch { return false; }
}

const state = { q: "", cat: "", country: "", sort: "name", favOnly: false, geoOnly: false,
  showDead: false, channels: [], currentFiltered: [], epg: {}, geoCm: null, localCheck: {} };
const favs = [];
const noopEl = { textContent: "", checked: false, style: {}, hidden: false,
  classList: { toggle() {} }, querySelector: () => null, querySelectorAll: () => [] };
const $ = () => noopEl;

const src = [grab("strictPlayable"), grab("playRank"), grab("playBadge"), grab("localStats"),
  grab("isHttpOnlyChannel"), grab("reachableHere"), grab("applyFilters")].join("\n");
const api = new Function("state", "portReachable", "favs", "$", "renderGrid", src +
  "\nreturn { strictPlayable, playRank, playBadge, localStats, applyFilters };")(
  state, portReachable, favs, $, () => {});

/* ------------------------------------------------------------------ */
console.log("\n— strictPlayable (plafond technique : https + port autorisé)");
t("https + 443 → lisible", api.strictPlayable("https://a.tv/x.m3u8") === true);
t("https + 8080 → lisible", api.strictPlayable("https://a.tv:8080/x.m3u8") === true);
t("https + 8000 → non (port refusé par Cloudflare)", api.strictPlayable("https://a.tv:8000/x.m3u8") === false);
t("http + 80 → non (contenu mixte sur page https)", api.strictPlayable("http://a.tv/x.m3u8") === false);
t("URL invalide → non", api.strictPlayable("pas une url") === false);

console.log("\n— playRank (0 lecture probable · 1 incertaine · 2 ne répond pas)");
state.localCheck = {};
t("https/443 jamais testée → 0", api.playRank({ streams: ["https://a.tv/x.m3u8"] }) === 0);
t("http seul → 1 (incertaine, pas morte)", api.playRank({ streams: ["http://a.tv/x.m3u8"] }) === 1);
t("port exotique 1935 → 1", api.playRank({ streams: ["https://a.tv:1935/x.m3u8"] }) === 1);
t("aucun flux → 2", api.playRank({ streams: [] }) === 2);
state.localCheck = { "https://a.tv/x.m3u8": false };
t("testée muette → 2", api.playRank({ streams: ["https://a.tv/x.m3u8"] }) === 2);
state.localCheck = { "http://b.tv:8000/y.m3u8": true };
t("testée vivante sur port refusé → 0 (la mesure primes sur la théorie)",
  api.playRank({ streams: ["http://b.tv:8000/y.m3u8"] }) === 0);
state.localCheck = { "https://c.tv/z": false, "https://c.tv/w": true };
t("une morte + une vivante → 0", api.playRank({ streams: ["https://c.tv/z", "https://c.tv/w"] }) === 0);

console.log("\n— playBadge (ce que lit l'utilisateur)");
state.localCheck = {};
t("0 → « lecture probable »", /lecture probable/.test(api.playBadge({ streams: ["https://a.tv/x"] })));
state.localCheck = { "https://a.tv/x": true };
t("0 testée → « vérifiée »", /vérifiée/.test(api.playBadge({ streams: ["https://a.tv/x"] })));
state.localCheck = {};
t("1 → « incertaine »", /incertaine/.test(api.playBadge({ streams: ["http://a.tv/x"] })));
state.localCheck = { "https://a.tv/x": false };
t("2 → « ne répond pas »", /ne répond pas/.test(api.playBadge({ streams: ["https://a.tv/x"] })));

console.log("\n— localStats (chiffre du bouton « Vérifier · X/N OK »)");
state.localCheck = {};
state.channels = [{ streams: ["https://a.tv/x"] }, { streams: ["https://b.tv/y"] }];
t("aucune mesure → 0/0", JSON.stringify(api.localStats()) === JSON.stringify({ checked: 0, alive: 0 }));
state.localCheck = { "https://a.tv/x": true, "https://b.tv/y": false };
t("2 testées, 1 vivante", JSON.stringify(api.localStats()) === JSON.stringify({ checked: 2, alive: 1 }));
state.localCheck = { "https://absent.tv/z": true };
t("URL hors catalogue ignorée", api.localStats().checked === 0);

console.log("\n— ranger sans supprimer");
const mk = (id, streams) => ({ id, name: id, country: "CM", cats: ["general"], streams });
state.channels = [mk("bonne", ["https://a.tv/x"]), mk("httpseul", ["http://b.tv/y"]),
  mk("muette", ["https://c.tv/z"]), mk("autre", ["https://d.tv/w"])];
state.localCheck = { "https://c.tv/z": false };
state.showDead = false;
api.applyFilters();
t("la chaîne testée muette est masquée", !state.currentFiltered.some(c => c.id === "muette"));
t("elle reste dans le catalogue", state.channels.length === 4);
t("les incertaines passent après les lisibles",
  state.currentFiltered.at(-1).id === "httpseul", state.currentFiltered.map(c => c.id).join(","));
state.showDead = true;
api.applyFilters();
t("case cochée → elle réapparaît", state.currentFiltered.some(c => c.id === "muette"));
t("…rangée en dernier", state.currentFiltered.at(-1).id === "muette");
state.showDead = false;
for (const sort of ["random", "country", "epg"]) {
  state.sort = sort;
  api.applyFilters();
  t(`tri « ${sort} » : le rangement survit`, state.currentFiltered.at(-1).id === "httpseul",
    state.currentFiltered.map(c => c.id).join(","));
}

console.log(`\n${pass}/${pass + fail} OK\n`);
process.exit(fail ? 1 : 0);
