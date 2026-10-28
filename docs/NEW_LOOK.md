# Mother and child hospital design

The October 2026 redesign follows the ten-section homepage reference in `new look/`: header, photographic hero and quick access, services, delivery philosophy, specialists and care plans, hospital gallery, stories, appointment bar, bottom call to action, and footer. The existing Bengali maternity information and campaign gallery remain available below the main homepage sections in matching cards.

The hero photograph comes from `new look/hero_mother_newborn.png`; the served copy is `care/static/care/images/hero-mother-newborn.png`. Other images remain the hospital's existing photography and Bengali campaigns. Doctor names, specialties, fees, phone, address, appointment categories and announcements continue to come from the existing database. The design does not introduce demonstration doctors, invented prices, opening hours or emergency availability.

## Maintaining the design

- Homepage: `care/templates/care/home.html`.
- Shared navigation, account actions and footer: `care/templates/care/base.html`.
- Local SVG icons: `care/templates/care/icons.html`.
- Public, sign-in and appointment workspace styling: `care/static/care/new-look.css`.
- Appointment calendar styling: `care/static/care/appointment-purple.css` (the existing filename is retained for compatibility; its palette now uses blue).
- Homepage appointment routing and mobile navigation: `care/static/care/new-look.js`.
- Hospital staff workspace styling: `static/css/workspace-new-look.css`, included by `templates/workspace_theme.html` with screen-only media so print templates remain independent.

The homepage appointment bar forwards the selected doctor, visit type and preferred date to the existing doctor booking route. Availability, fees, patient validation, permissions, confirmations and receipt generation remain server controlled. The doctor selector shows the same featured doctors as the homepage; the browse link opens the full directory. Without JavaScript, the form opens the doctor directory.

Care plans introduce the existing maternity care approach; patients discuss services and costs with the hospital. No new package pricing or purchasing workflow is added.

Layouts adapt at desktop, tablet and phone widths. The mobile menu uses native HTML details. Campaign images open in the existing dialog with close and Escape support. Announcements retain administration controls, escape supplied text and respect reduced motion.

## Verification

Use the README's Django checks and regression test commands. JavaScript syntax can be checked with `node --check care/static/care/new-look.js`. A live HTTP smoke check verified the homepage, its twenty referenced assets, section targets, doctor directory, sign-in and hospital workspace sign-in destination. Browser visual inspection was attempted but app access timed out; desktop and mobile visual QA remains outstanding. No deployment was performed.
