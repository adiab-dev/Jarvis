import { createServer } from "node:http";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const home = process.env.STRATA_HOME || "C:/Users/abdel/AppData/Local/Programs/Strata";
const { createDuckDuckGoSearch } = await import(
  pathToFileURL(join(home, "host", "server", "web-search-ddg.mjs")).href
);
const search = createDuckDuckGoSearch();
const port = Number(process.env.STRATA_SEARCH_PORT || 8793);

createServer(async (req, res) => {
  const url = new URL(req.url || "/", "http://127.0.0.1");
  const reply = (status, body) => {
    res.writeHead(status, { "Content-Type": "application/json" });
    res.end(JSON.stringify(body));
  };
  if (req.method !== "GET") return reply(405, { error: "GET required" });
  if (url.pathname === "/status") return reply(200, { provider: "strata" });
  if (url.pathname !== "/search") return reply(404, { error: "Not found" });
  const query = (url.searchParams.get("q") || "").trim();
  if (!query) return reply(400, { error: "A query is required" });
  const n = Math.max(1, Math.min(10, Number.parseInt(url.searchParams.get("n") || "5", 10) || 5));
  const controller = new AbortController();
  res.on("close", () => controller.abort());
  try {
    const result = await search.search({ query, maxResults: n }, controller.signal);
    reply(200, { results: result.sources });
  } catch (error) {
    if (!res.destroyed) reply(502, { error: error.message });
  }
}).listen(port, "127.0.0.1", () => console.log(`Strata search listening on ${port}`));
