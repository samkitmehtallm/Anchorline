// Where the dashboard reads state from. Two deployment shapes are supported:
//
// 1. The whole repo is served together (e.g. GitHub Pages from the repo root,
//    or Vercel with no root directory override) -> "../data/" works as-is.
// 2. Only dashboard/ is deployed as its own site (e.g. Vercel with root
//    directory "dashboard") -> point this at the raw GitHub content for the
//    data/ folder, e.g.:
//    window.ANCHORLINE_DATA_BASE = "https://raw.githubusercontent.com/<user>/<repo>/main/data/";
window.ANCHORLINE_DATA_BASE = window.ANCHORLINE_DATA_BASE || "../data/";
