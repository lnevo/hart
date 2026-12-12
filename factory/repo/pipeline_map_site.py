from __future__ import annotations

# why: website copy only: the site stylesheet and header, the map filling the space under the header, panels in site tokens.
SITE_HEAD = '\n<link rel="stylesheet" href="../css/ops.css">\n<script src="../js/theme.js"></script>'
SITE_HEADER = '\n<header class="site-header" data-ops-header></header>'
# why: the map sits in the page's <main> (the skip link's target), with the site footer under it.
SITE_MAIN = (
    '\n<main id="main" class="full-bleed">',
    '\n</main>\n<footer class="site-footer" data-ops-footer></footer>',
)
SITE_TITLE = "Pipeline map — HART"
SITE_SCRIPT = (
    '<script src="../js/nav.js"></script>'
    '<script>HARTOps.mountChrome("behind-pipeline-map").catch(function (e) { console.error(e); });</script>'
)
SITE_CSS = """
/* site look: the page is a column of site header and map; the panels float over the map in site tokens */
html,body{height:100%;overflow:hidden}
body{display:flex;flex-direction:column;font:14px/1.4 var(--font-body);background:var(--paper)}
main#main{flex:1;min-height:0;display:flex;flex-direction:column;width:100%}
.site-footer{margin:0;padding:.35rem 1.25rem}
#stage{position:relative;inset:auto;flex:1;min-height:0;background:var(--paper-2)}
.panel{background:var(--card);border:1px solid var(--rule);border-radius:6px;box-shadow:var(--shadow);color:var(--ink)}
#bar h1{font:700 1.35rem/1 var(--font-display);letter-spacing:.04em;color:var(--brand);margin:0 8px 0 0}
#bar input,#bar button,#bar summary{font:inherit;color:var(--ink);background:var(--surface-hover);border:1px solid var(--rule);border-radius:4px}
#bar button{cursor:pointer}
#bar button:hover,.menu>summary:hover{border-color:var(--brand-2)}
#strip2{border-top-color:var(--rule);color:var(--ink-soft)}
#back,#crumbs .crumb,#rail .only,#info a,#tree a{color:var(--brand-2)}
#view,#about{color:var(--ink-soft)}
#info h2{font:700 1.3rem/1.1 var(--font-display);letter-spacing:.03em;color:var(--brand)}
#info .off{color:var(--muted)}
#legend summary{cursor:pointer}
#legend b,#info b{color:var(--ink)}
#nav .vr{fill:color-mix(in srgb,var(--signal) 8%,transparent);stroke:var(--signal)}
#steps{background:color-mix(in srgb,var(--paper-2) 90%,transparent);border-bottom-color:var(--rule)}
#steps span{color:var(--ink-soft);font-family:var(--font-body)}
#lanetags span{background:var(--card);font-family:var(--font-body)}
svg.focus .edge.on{stroke:var(--brand-2)}
svg.focus .node.sel .box,.node.hit .box{stroke:var(--signal)}
.node .t,.node .d{font-family:var(--font-body)}
html.dark #stage{--paper:#0f172a;--paper-2:#0b1220;--card:#1e293b;--ink:#e2e8f0;--ink-soft:#cbd5e1;--rule:#334155;--muted:#94a3b8;
 --brand:#93c5fd;--brand-2:#93c5fd}
"""
