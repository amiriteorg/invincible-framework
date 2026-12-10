// Serves the static site in site/, redirects www and retired URLs, and sets security headers.
const SECURITY_HEADERS = {
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
  'Content-Security-Policy': "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
};

// Published URLs that moved; kept so links and scripts already in use keep working.
const MOVED = {
  '/invincible-framework.zip': '/invincible-kit.zip',
};

// Shown inline as text instead of downloaded: the installer, the standard and every kit file.
const isText = (path) => path === '/install' || path === '/llms.txt' || path.endsWith('.md')
  || path.endsWith('.sha256') || path.startsWith('/kit/');

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.hostname === 'www.invincible.run') {
      url.hostname = 'invincible.run';
      return Response.redirect(url.href, 308);
    }
    if (MOVED[url.pathname]) {
      return Response.redirect(new URL(MOVED[url.pathname], url).href, 308);
    }
    const asset = await env.ASSETS.fetch(request);
    const response = new Response(asset.body, asset);
    for (const [k, v] of Object.entries(SECURITY_HEADERS)) response.headers.set(k, v);
    if (asset.ok && isText(url.pathname)) {
      response.headers.set('Content-Type', 'text/plain; charset=utf-8');
    }
    if (url.pathname === '/install' || url.pathname.startsWith('/invincible-kit.')) {
      // The installer and archive must change together; never serve a stale pair from a cache.
      response.headers.set('Cache-Control', 'no-cache');
    }
    return response;
  },
};
