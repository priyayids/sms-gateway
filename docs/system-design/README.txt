SMS Gateway DJP - design mockup, 9 Nov 2026 (update of ems-djp-mockup-2026-11-05)

Changed on 9 Nov (applied to the project the same day):
- Title is "SMS Gateway" (not EMS) in the side menu and on the sign-in page.
- Sign-in: plain white page, gold top line, dashed wave lines flowing slowly at the bottom
  (same motif as the DJP VMS screensaver); still when the OS asks for reduced motion. DJP photo removed.
- Settings: descriptions and hints moved behind a "?" next to each title or label (hover or keyboard focus).
  Field names and form actions unchanged.

The DJP Online look applied to the gateway console. Font and layout are unchanged. Demo data is made up.

screenshots/pages/      Every page and state, full height (23 images)
screenshots/sections/   Each section cropped, per page (52 images)
mockup-html/            Browsable copy: open index.html (or overview.html). Buttons don't save anything
design-reference/       The DJP login page, its logo, and our current design for comparison
mockup-source/          Theme (app/static/djp-theme.css), icons (app/templates/_icons.html) and the scripts behind this

Design taken from djponline.pajak.go.id (login page only; the rest needs a taxpayer account):
  Navy      #212C5F   side menu, headings
  Gold      #FFB822   main buttons, active menu marker
  Text      #02275D on gold, #4F5785 and #6C7293 secondary
  Lines     #E2E5EC, #C5CBE3      Tints #F0F3FF, #F4F6FB
  Corners   8px cards and main buttons, 4px inputs and other buttons
  Icons     Font Awesome Free 5.8.1 solid (the set the site uses; free license)
  Kept      IBM Plex fonts, side menu, all page layouts, red/amber/green alarm colours

To regenerate:
  cd docs/system-design/mockup-source
  /home/p4i/Project/sms-gateway/gateway/.venv/bin/python mock_server.py     (preview on http://127.0.0.1:8765, sign in admin / mockup-preview)
  cd /home/p4i/Project/sms-gateway/gateway && uv run --with playwright python docs/system-design/mockup-source/capture.py

favicon/                Favicon candidates (9 Nov). In use: favicon-sms.ico (Font Awesome Free "sms" icon, navy/gold),
                        copied to gateway/app/static/favicon.ico. Alternative: favicon-djp.ico (the DJP square mark cut from the logo).
