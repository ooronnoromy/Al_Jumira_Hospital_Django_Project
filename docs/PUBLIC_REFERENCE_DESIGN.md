# Public website reference analysis

Reference: the locally supplied `aronno2romy/` project. Its entry point loads a compiled React application from `assets/index.js` and Tailwind/custom styles from `assets/index.css`. Most of the large JavaScript file is bundled library code; the presentation is assembled in the `VC` component, with separate menu, rail, clock, motion and footer components.

The reference is a graphic portfolio rather than a conventional navigation-bar website. Its defining features are:

- A viewport-sized, nine-column hero. Large stencil letters sit inside individual pale panels; a central dark panel carries a red character. Letters become stronger on hover, with staggered entry animation.
- A logo and small action controls positioned over the hero. Navigation lives in a full-screen menu rather than a persistent horizontal list.
- Inter body text, JetBrains Mono labels and Big Shoulders Stencil Display for large type. Strong monochrome contrast, pure red accents, square corners, thin grids and hard dividing lines.
- A red left rail revealed by scrolling. The source threshold is 80% of viewport height on desktop and 130% on smaller screens. The rail contains vertically oriented time/identity text, branding, theme and navigation controls.
- A full-screen, two-part menu: a dark numbered navigation grid and a contrasting side panel. Large low-opacity lettering forms the backdrop.
- An identity section split between dark imagery and a light framed dossier. Subsequent sections alternate image-led showcases and dense bordered grids.
- Image movement, hover feedback and entry reveals. Decorative motion is distinct from the actual page navigation.
- Contact panels followed by compact branding, contact/action content and site metadata.

## Hospital adaptation

| Reference composition | Hospital implementation |
| --- | --- |
| `hero` letter panels | Nine `AL+JUMIRA` panels, hospital logo, booking/Workspace controls and Bangladesh clock |
| `identity` photo and dossier | Supplied maternity photograph, normal-delivery philosophy and reception photo |
| `tech` image-led showcase | Mother-and-baby support photograph and care conversations |
| `ledger` bordered methodology cells | Listening, normal delivery when safe, intervention when needed and mother/baby wellbeing |
| `code` and runtime grids | Dynamic doctor profile, consultation fee and real appointment links |
| `archive` project imagery | Hospital spaces and supplied campaign stories with full-image viewing |
| `clients`, labs and materiality panels | Hospital facilities, care stories and the booking steps, using the same grid language |
| `contact` split panels | Actual configured phone/address, booking and staff sign-in links |
| Menu, rail and footer | Shared full-screen menu, matching scroll rail and graphic footer with monumental hospital wordmark |

The reference's developer biography, project metrics, external wallpaper videos, AI features, newsletter, payment links and social accounts are unrelated to the hospital. The implementation uses hospital content and working Django routes in their place. Patient booking, staff authentication and PostgreSQL models remain the application backend.

The stencil font is served locally from `care/static/care/fonts/stencil.woff2`. Photos remain the supplied files, including the existing obscuring of the newborn's face. The clock explicitly uses `Asia/Dhaka`, and the animations respect reduced-motion preferences.

Implementation: `care/templates/care/base.html`, `care/templates/care/home.html`, `care/static/care/public.css`, and `care/static/care/public.js`. The source reference is excluded from deployment bundles.

Verification: 73 PostgreSQL tests passed. HTTP checks verified the new compositions, section targets, doctor/login routes and all local images, scripts, styles and stencil font. Interaction checks verified both scroll thresholds, clock updates, menu state/focus, section navigation and the campaign viewer. Interactive visual browser comparison was unavailable in this session.
