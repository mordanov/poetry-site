// URL <-> page mapping. Admin poem editing has its own URLs: /admin/poems/new and /admin/poems/{id}.
function parseRoute(path) {
  const parts = (path || '').split('/').filter(Boolean);
  if (parts.length === 0) return { page: 'home', param: null };
  if (parts[0] === 'poems') return parts[1] ? { page: 'poem', param: parts[1] } : { page: 'poems', param: null };
  if (parts[0] === 'about') return { page: 'about', param: null };
  if (parts[0] === 'admin') {
    return parts[1] === 'poems' && parts[2] ? { page: 'admin', param: parts[2] } : { page: 'admin', param: null };
  }
  return { page: 'home', param: null };
}

function routeUrl(page, param = null) {
  if (page === 'poems') return '/poems';
  if (page === 'poem') return `/poems/${param}`;
  if (page === 'about') return '/about';
  if (page === 'admin') return param ? `/admin/poems/${param}` : '/admin';
  return '/';
}

if (typeof module !== 'undefined') module.exports = { parseRoute, routeUrl };
