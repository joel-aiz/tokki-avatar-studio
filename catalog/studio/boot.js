// Avatar Studio: puts the page's scripts in (catalog/viewer.html loads viewer-data.js, then this).
// With a catalog (window.AVATAR_CATALOG), catalogs.js (the header's catalog menu) and the studio's scripts
// (STUDIO_SCRIPTS), as <script>s with async off: they run one after another in this order once the page is read, and
// share one scope as the tags of the page did (each uses what the ones before it declared). With none (no version
// loaded, or the page opened without the studio server), catalogs.js alone: the whole page becomes 「카탈로그 없음」
// with its 카탈로그 불러오기 (every studio script takes the catalog as given, so none is loaded then).
"use strict";

  const STUDIO_SCRIPTS = ["rig_engine.js", "studio/avatar-core.js", "studio/avatar.js", "studio/motion.js", "studio/checks.js",
    "studio/acting.js", "studio/rig.js", "studio/chat.js", "studio/jobs.js", "studio/settings.js", "studio/create.js",
    "studio/plan.js", "studio/brief.js", "studio/history.js", "studio/package.js", "studio/items.js",
    "studio/itemedit.js", "studio/drafts.js", "studio/work.js", "studio/main.js"];

  (() => {
    const put = (src, onload) => {
      const script = document.createElement("script");
      script.src = src;
      script.async = false;
      if (onload) script.onload = onload;
      document.body.appendChild(script);
    };
    if (window.AVATAR_CATALOG) {
      put("studio/catalogs.js", () => renderCatalogMenu());
      STUDIO_SCRIPTS.forEach((src) => put(src));
    } else {
      put("studio/catalogs.js", () => showNoCatalog());
    }
  })();
