(() => {
  const m = location.pathname.match(/^(\/sandbox\/sbx-[^/]+)/);
  if (!m) return;
  const prefix = m[1];
  const isSameOrigin = (parsed) =>
    parsed.origin === location.origin ||
    (parsed.host === location.host &&
      ((location.protocol === "https:" && parsed.protocol === "wss:") ||
        (location.protocol === "http:" && parsed.protocol === "ws:")));
  const fix = (u) => {
    if (typeof u !== "string" && !(u instanceof URL)) return u;
    try {
      const parsed = new URL(String(u), location.href);
      if (
        isSameOrigin(parsed) &&
        parsed.pathname !== prefix &&
        !parsed.pathname.startsWith(prefix + "/")
      ) {
        parsed.pathname = prefix + parsed.pathname;
        return parsed.toString();
      }
    } catch {}
    return u;
  };
  const origFetch = window.fetch.bind(window);
  window.fetch = (input, init) => {
    if (typeof input === "string" || input instanceof URL) {
      return origFetch(fix(input), init);
    }
    if (typeof Request !== "undefined" && input instanceof Request) {
      const nextUrl = fix(input.url);
      if (nextUrl !== input.url) {
        return origFetch(new Request(nextUrl, input), init);
      }
    }
    return origFetch(input, init);
  };
  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    return origOpen.call(this, method, fix(url), ...rest);
  };
  if (window.EventSource) {
    const OrigES = window.EventSource;
    window.EventSource = class extends OrigES {
      constructor(url, cfg) {
        super(fix(url), cfg);
      }
    };
  }
  const OrigWS = window.WebSocket;
  window.WebSocket = class extends OrigWS {
    constructor(url, protocols) {
      const next = fix(url);
      if (protocols === undefined) super(next);
      else super(next, protocols);
    }
  };
})();
