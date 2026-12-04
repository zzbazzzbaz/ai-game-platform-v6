(() => {
  const m = location.pathname.match(/^(\/sandbox\/sbx-[^/]+)/);
  if (!m) return;
  const prefix = m[1];
  const fix = (u) => {
    if (typeof u !== "string") return u;
    if (u.startsWith("/") && !u.startsWith("//") && !u.startsWith(prefix + "/")) {
      return prefix + u;
    }
    return u;
  };
  const origFetch = window.fetch.bind(window);
  window.fetch = (input, init) => {
    if (typeof input === "string") return origFetch(fix(input), init);
    if (input instanceof URL && input.origin === location.origin) {
      return origFetch(fix(input.pathname) + input.search + input.hash, init);
    }
    return origFetch(input, init);
  };
  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    return origOpen.call(this, method, typeof url === "string" ? fix(url) : url, ...rest);
  };
  if (window.EventSource) {
    const OrigES = window.EventSource;
    window.EventSource = class extends OrigES {
      constructor(url, cfg) { super(typeof url === "string" ? fix(url) : url, cfg); }
    };
  }
  const OrigWS = window.WebSocket;
  window.WebSocket = class extends OrigWS {
    constructor(url, protocols) {
      let next = url;
      try {
        const parsed = new URL(String(url), location.href);
        if (parsed.origin === location.origin && !parsed.pathname.startsWith(prefix + "/")) {
          parsed.pathname = prefix + parsed.pathname;
          next = parsed.toString();
        }
      } catch {}
      if (protocols === undefined) super(next);
      else super(next, protocols);
    }
  };
})();
