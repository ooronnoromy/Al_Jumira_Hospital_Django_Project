# Consistent hospital navigation and production loading

All hospital screens now include `templates/workspace_sidebar.html`. Its menu order and appearance follow the dashboard sidebar. `hospital/navigation.py` defines the main entries and maps related screens to their parent active item. Staff see only permitted links, including extra granted pages that are not in the administrator's main menu.

Registration's Daily Patients, All Patients and Patients Info controls remain in Page options. Other modules keep their own controls there as well. The shared sidebar does not change its list when opening a patient page. `static/workspace-sidebar.js` preserves the menu's scroll position for the browser tab.

Navigation remains server rendered: pages still load through normal Django requests. In browsers supporting cross-document view transitions, only the content transitions while the matching sidebar stays visually stationary. Other browsers receive the same consistent sidebar through normal page navigation. This does not add client-side page swapping or change form submission, receipt printing or authentication.

## Loading changes

- Account rows and page grants are reused within each request. Nothing is cached across users or requests; permission revocations take effect on the next request. Updating grants clears the current request's grant cache.
- The existing Inter font and Font Awesome 6.5.0 icons are served locally. Workspace pages no longer block on Google Fonts or the icon CDN. Font Awesome's license attribution remains in its vendored stylesheet.
- Production uses WhiteNoise's compressed manifest storage. Content hashes allow immutable caching, and changed assets receive new URLs. Development retains ordinary static URLs.
- The Docker build generates the production asset manifest with debug disabled. Source-only Tailwind inputs are excluded from collection through `pulse_hms.staticfiles.HospitalStaticFilesConfig`.
- HTML compression uses Django's GZip middleware. Static asset responses are handled first by WhiteNoise. No shared cache of patient pages or appointment availability is introduced.
- PostgreSQL's existing persistent connections now also use health checks in the local connection configuration.

The production asset build was verified with a gzip response and an immutable cache header. Regression tests cover matching menus across modules, active links, restricted staff navigation and permission revocation. All 124 hospital and appointment tests passed. No Railway deployment or live Railway latency measurement was performed; actual loading time also depends on the deployed resources and network.

Reference documentation: [WhiteNoise compression and caching](https://whitenoise.readthedocs.io/en/stable/django.html#add-compression-and-caching-support), [cross-document view transitions](https://developer.chrome.com/docs/web-platform/view-transitions/cross-document).
