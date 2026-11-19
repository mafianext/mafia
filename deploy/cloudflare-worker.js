// MafiaNext — a second address for the website, for networks that block duckdns.org
// (for example, a school filter). Runs on Cloudflare Workers (free) and forwards every
// request — pages, logins and the game's live WebSocket connection — to the real server.
//
// Settings (Cloudflare → your worker → Settings → Variables and Secrets):
//   PROXY_SECRET  (type: Secret)  the same value as PROXY_SECRET in the server's .env.
//                 It lets the server see each player's real IP for login protection.
//   ORIGIN        (optional)      the real server, default https://mafianext.duckdns.org

export default {
  async fetch(request, env) {
    const origin = (env.ORIGIN || "https://mafianext.duckdns.org").replace(/\/+$/, "");
    const url = new URL(request.url);
    const headers = new Headers(request.headers);
    headers.delete("X-Proxy-Secret");          // never trust these from the outside
    headers.delete("X-Client-IP");
    if (env.PROXY_SECRET) {
      headers.set("X-Proxy-Secret", env.PROXY_SECRET);
      headers.set("X-Client-IP", request.headers.get("CF-Connecting-IP") || "");
    }
    const init = { method: request.method, headers, redirect: "manual" };
    if (request.method !== "GET" && request.method !== "HEAD") init.body = request.body;
    // A WebSocket upgrade passes through fetch() and the 101 response is returned as is.
    return fetch(origin + url.pathname + url.search, init);
  },
};
