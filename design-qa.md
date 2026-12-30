# Sales & Payments Summary

The reference is the supplied Sales & Payments header and the Sales & Payments tab of `C:/Users/Amit/Downloads/vobiz_analytics_dashboard (7).html`. The screenshot files are under `C:/Users/Amit/AppData/Local/Temp/.playwright-mcp/`.

| Capture | Viewport | Panel in CSS pixels | PNG pixels |
| --- | --- | --- | --- |
| vobiz-ref-sales.png | 1616 x 950 | 1536 x 70 | 1536 x 70 |
| sales-header-daily.png | 1623 x 950 | 1536 x 70 | 1536 x 71 |

Both captures use 1x density. The app panel starts at a fractional vertical coordinate, adding a pixel to the cropped image. No scaling was needed.

The full header in Daily mode matches the source layout, including the white panel, 16 px padding, heading, description, and right-aligned switch. The selected button uses white type on blue and the inactive option sits on the gray track. No other artwork is present in the reference. The full panel crop shows both text and switch at native size. No additional zoom was necessary.

The initial multi-month default had no target. Opening the Sales tab from the default period now selects month to date. A browser check confirmed Daily uses December 1 through 24 and Monthly uses December 1 through 31. The target table, percentage, and chart legend changed together. Returning to Overview restored November 1 through December 24. Returning to Sales opened Daily. No page errors occurred during this test.

At widths 320, 390, 640, 768, and 1280 the panel had no horizontal overflow. At 320 the view mode label wraps to two lines. See sales-header-small.png. No outstanding P0, P1 or P2 issues in the requested header.

final result: passed

## Sales and Payments cards

The reference for this row is the supplied four-card screenshot and the same HTML file, starting at spKpiSales. Captures are in the screenshot folder above.

| Capture | Viewport | Row in CSS pixels | PNG pixels |
| --- | --- | --- | --- |
| sales-reference-cards.png | 1616 x 950 | 1536 x 136 | 1536 x 136 |
| sales-daily-cards.png | 1623 x 950 | 1536 x 136 | 1536 x 137 |
| sales-monthly-cards.png | 1623 x 950 | 1536 x 136 | 1536 x 137 |
| sales-small-cards.png | 320 x 900 | 247 x 592 | 247 x 593 |

The desktop comparison uses native scale at 1x. Fractional crop boundaries add one pixel to the app screenshots. The entire four-card row matches the reference grid with 372 px cards, 16 px gaps and a 136 px height. The displayed amounts reflect actual report values. The reference and app share the same Lucide icon paths. Direct browser style comparisons on all four labels, icon backgrounds, amounts and detail lines agreed on type sizes, weights, line heights, colors, radii and spacing. The visible shadow matches. No further crop was needed at this scale.

The browser verified Daily and Monthly amounts against the report, including target progress and balance, and opened all four card destinations without a page error. Widths from 320 to 1920 showed no horizontal overflow. Raven floats over part of the bottom card in the narrow capture when the page is scrolled to that position. The existing floating chat remains unchanged. No P0, P1 or P2 card findings remained on the first pass.

final result: passed

## Sales and Payments charts

Compared the supplied screenshot and the visual row beginning at spFulfillmentChart in the same reference HTML against the running app. Captures are in the folder above at 1x device scale.

| Capture | Viewport | Row in CSS pixels | PNG pixels |
| --- | --- | --- | --- |
| sales-reference-charts.png | 1616 x 950 | 1536 x 336 | 1536 x 337 |
| sales-app-charts.png | 1623 x 950 | 1536 x 336 | 1536 x 337 |
| sales-charts-small.png | 320 x 940 | 247 x 744 | 247 x 745 |

The Daily view captures show the full chart pair at native scale. The panels measure 499 and 1017 pixels with a 20 pixel gap. The 240 pixel plots, titles, badge, colors and legend positions match the reference. Added counts alongside the values intentionally wrap the legend into two rows at desktop size. The chart uses report data and omits the unassigned group from ranking. The narrow screen capture shows stacked panels with six readable team names. The full captures show all labels at native size, so no additional crop was necessary.

Daily and Monthly checks matched the six highest named teams by actual sales, both target series, status counts and sales values to the report. No browser errors occurred. Layout checks at 320 through 1920 pixels found no overflow. Separate in-memory checks confirmed that a nonzero Lost category appears and a two-team selection renders two teams. No P0, P1 or P2 findings on first comparison.

final result: passed

## Sales targets and payments

The supplied screenshot and the HTML sections containing spTargetsTbody and Payment position are the references. The following crops use the same screenshot directory as above and 1x pixel density. A fractional crop origin adds a pixel to each PNG height.

| Capture | Viewport | Panel in CSS pixels | PNG pixels |
| --- | --- | --- | --- |
| sales-reference-targets.png | 1616 x 950 | 1536 x 365 | 1536 x 366 |
| sales-targets.png | 1623 x 950 | 1536 x 550 | 1536 x 551 |
| sales-reference-payments.png | 1616 x 950 | 1536 x 296 | 1536 x 297 |
| sales-payments.png | 1623 x 950 | 1536 x 354 | 1536 x 355 |

Compared each full section in Daily mode at native scale. The target card preserves the reference row height and control positions. Five more rows add 185 px and green progress bars share the Achieved column with the percentages. The payments row has the two 758 px cards and 20 px gap from the reference. The fourth payment status in this report adds height. The first pass showed a white first cell in the summary and a stronger than intended background on the provider amounts. The updated captures show a continuous tinted row and lighter provider tiles.

Verified Teams and Agents, the team filter, pages of 10/10/10/1 for a 31-agent team, and a total of 223 permitted agents on both Daily and Monthly. Verified percentages, bars above 100%, zero sales and missing percentage for a zero target. The payment counts sum to 4,080 encounters. No page errors during the mode checks. No horizontal overflow from 320 through 1920 px. No outstanding P0, P1 or P2 visual issues.

final result: passed

## Order and appointment sales

The supplied screenshot and the HTML table containing spOrdersTbody are the visual reference. The full-panel captures in the screenshot directory above use a 1x scale.

| Capture | Viewport | CSS panel | PNG pixels |
| --- | --- | --- | --- |
| sales-register-ref.png | 1616 x 950 | 1536 x 365 | 1536 x 366 |
| sales-register-final.png | 1623 x 950 | 1536 x 550 | 1536 x 551 |

The table uses the reference header, search controls, status badges, right-aligned amounts and footer. Ten rows add 185 pixels over the five-row reference. Fractional origins add one pixel to each capture. Both native-size images show the controls and twelve columns clearly. The creator column adjusts to the actual names. Missing verification statuses display a dash. Verified amounts remain available in the detail dialog and export.

The first browser test exposed repeated results when the first page came from an older browser cache without a cursor. The fix stores the cursor and reconstructs it from the last date and ID for older copies. After reload the browser used the older copy and the next page shared zero records with page one. Previous restored the original IDs. Both Daily and Monthly showed ten distinct rows on each page. Draft filtering returned 517 rows and preserved the 4,080 encounter total. Exact ID search, record detail, and clearing filters passed. No page errors appeared. Layout checks passed from 320 through 1920 pixels. No outstanding P0, P1 or P2 issues for this table.

final result: passed

## Shipment summary cards

Compared the supplied screenshot and the Shipments tab of vobiz_analytics_dashboard (7).html with the authenticated Frappe Shipments tab after a reload. Both captures use the resting state with the pointer outside the cards at 1x.

| Capture | Viewport | CSS size | Bitmap |
| --- | --- | --- | --- |
| shipment-reference-cards.png | 1616 x 950 | 1536 x 136 | 1536 x 136 |
| shipment-cards-final.png | 1623 x 950 | 1536 x 136 | 1536 x 137 |

Each card measures 372 x 136 with a 16 px gap. A fractional top offset adds one pixel to the app capture. The first comparison exposed inherited tracking on the captions and amount badges. Resetting it aligned the text. The four icons, label and metric typography, colors, and pill backgrounds match at native size. All four primary figures and sales badges match. The report supplies 559,976 for 128 NDR attempts, so the caption shows 5.60 lakh compared with the 5.99 lakh example. No card overflow at nine viewport widths from 320 through 1920 px. The layout switches between one, two and four columns.

final result: passed

## Shipment breakdown, charts and exception queues

Compared the supplied screenshot and the Shipments tab in vobiz_analytics_dashboard (7).html to the refreshed Frappe dashboard. Both 1x screenshots were captured after animation with the pointer off the charts. The clip includes 10 px on either side and 8 px above and below.

| Capture | Viewport | CSS clip | Bitmap |
| --- | --- | --- | --- |
| shipment-detail-ref.png | 1616 x 950 | 1556 x 641.5 | 1556 x 641 |
| shipment-detail-final.png | 1623 x 950 | 1556 x 641.5 | 1556 x 641 |

The first pass was one pixel short. Matching the inline notes' line height restored the 67.5 px strip, 350 px charts, 168 px queue panel and 20 px gaps. The reference shows Cancelled as a slice although cancellations are excluded from the delivery rate. Missing dispatch and OPD appear only in the queues. The six chart categories and five sales bars matched the reference with the current report. Hovering Delivered returned 4,877 and 200.94 lakh. Checked all three sections at nine widths from 320 to 1920 px with no horizontal overflow.

final result: passed

## Shipment register

Compared the supplied screenshot and the shipment register in vobiz_analytics_dashboard (7).html against the authenticated Frappe page. The reference card holds five rows at 1536 x 365. The requested ten rows add 185 px. The 1623 x 950 desktop capture shipment-register-final.png shows a 1536 x 550 CSS card at 1x with All statuses, no search, page one and the pointer outside the card. The fractional origin adds a pixel to the bitmap. All eleven columns, colored badges, header controls, aligned amounts and footer fit the reference width. Column widths adapt to actual names. Laptop header words now wrap at spaces. Fourteen viewport widths from 320 through 1920 px passed visible overflow checks.

The first reload after a filter test exposed a stale browser result. Retested after limiting the browser fallback to a matching first page. Reload showed 9,980 entries and 998 pages. Interactions used local Frappe report responses replayed in the browser to avoid S3 writes. Next showed ten distinct additional rows, Previous restored the original IDs, In transit matched all displayed statuses, exact ID returned one result, and clicking its link opened the detail dialog. Clearing and reloading restored the unfiltered register.

final result: passed

## Conversion summary

Compared the supplied CRM leads reference with the authenticated local dashboard at 1920 x 950. The selector, information banner and four 142 px cards with inline icons already matched visually. The before and after CRM leads crops were byte-identical. At 1280 px, the Patients reorder caption originally left only 2 px below the text. With flexible height the row grows to 159 px and leaves 19 px below the caption.

After rebuilding and reloading, both Conversion views passed overflow checks at ten widths from 320 to 1920 px. Switching back to CRM leads restored all four report values. All 85 automated tests passed.

final result: passed

## Conversion summary correction

The preceding visual check used the existing CRM leads screenshot as the target. This pass compared both views directly against the Conversion section of vobiz_analytics_dashboard (7).html in a separate browser tab. At the same 1536 px content width the new 38 px toolbar, 20 px gap and 118 px cards match the HTML layout. Computed typography and colors matched across the switch, banner and all card text. Banner widths differed by less than 0.1 px. Report values come from the local fetched data and can differ from the static HTML.

After a rebuild and reload, checked CRM leads, Patients and return navigation. The switch, banner and cards passed overflow tests at 14 viewport widths from 320 to 1920 px. The 85 automated tests passed.

final result: passed

## Conversion chart, coaching and CRM lead follow-ups

Compared the supplied reference and original HTML against the rebuilt local Frappe page. At 1536 px content width both have 320 px panels, a 224 px chart and three 46 px coaching rows. The CRM table uses the established ten-row page size. Its 550 px height includes five additional 37 px rows compared with the reference. The saved QA screenshot masks the lead and owner names.

Checked all ten fields and visible overflow at 16 viewport widths from 320 to 1920 px. Exercised Next, Previous, status selection, clearing filters, exact ID, name prefix, and the detail dialog by replaying local permission-scoped Report.render responses in Playwright. This kept test filter results out of the S3 and browser report caches. The cold database report was slow during call aggregation. Reloading without replay restored the saved report with 94,232 entries and ten rows on page one. The JS syntax check, app build and 85 automated tests passed.

## Activity Overview

Checked the supplied screenshot and original HTML at 1536 px content width against the rebuilt Frappe page. Both headers measure 70 px high, followed by a 20 px gap and four 372 x 134 px cards. Titles, values, icons, and captions match visually. Both modes passed overflow checks at 14 viewport widths from 320 to 1920 px.

The saved report provides daily attempts and totals across the filtered period. Monthly sums those daily attempts by calendar month. The count of unique contacts stays scoped to the whole selection. The browser showed 285,622 attempts in November and 189,921 in December, matching the daily cumulative total of 475,543. Switching modes made no report requests and preserved a draft call-log search. A reload restored Daily. The Sales summary still showed its Daily switch and four linked cards. JS syntax check, build and all 85 automated tests passed.

## Activity charts and coverage

Compared the local Frappe page at 1536 px content width with the supplied screenshot. The doughnut and coverage panels measure 758 x 334 px each, with a 20 px gap above the 1536 x 350 px trend. The saved report shows 475,543 calls across the five outcomes. The CRM and patient counts sum to the same total. The actual data spans the selected Nov 1 to Dec 28 period with no additional attempts after Dec 19. Curve interpolation preserves the flat final segment.

Checked 16 viewport widths from 320 to 1920 px without overflow in the three panels. Verified chart click, keyboard selection and clearing the outcome in an isolated browser test with the report reload stubbed. Daily and Monthly switching made no report requests and preserved the draft search. November and December sum to 475,543. JS syntax check, app build and all 86 automated tests passed.

## Agent activity summary

Compared the reference against the local Frappe Activity report. The table has nine columns, 24 px initials, 45 px desktop rows, and ten rows per page. The header includes search and exact selection. No visible overflow across 18 widths from 320 to 1920 px.

Searched the administrator report of 223 agents by name and ID for an agent on page 13. Verified exact selection, Monthly mode, clearing, no matches, and paginating filtered results. These actions made no analytics requests. A one-agent scope simulated with a subset of the report excluded other agents and profile links. The private snapshot test checks per-agent call categories, talk time and last call. JS syntax check, app build and 86 automated tests passed.

### Search inside the agent dropdown

The Agent activity summary now uses a single dropdown with an internal name or ID search. Verified hidden search when closed, empty results, selection from page 13, arrow keys, Enter, Escape, outside click and All permitted agents. Opening and filtering made no new report requests. Checked the dropdown at 320, 390, 768 and 1623 px viewport widths. Build and all 86 automated tests passed.

## Activity call logs

At 1536 px content width the panel is 550 px high including ten 37 px rows. The status and exact ID filters sit beside the title. Verified ten visible fields without overflow at 18 widths from 320 to 1920 px. The QA screenshot masks log IDs, references and lead names.

Replayed local Report.render responses in the browser to avoid writing test results into report archives. Checked Next and Previous, Connected (145,231), exact log ID (one result), opening the detail dialog and clearing filters (475,543). The restricted view hides the register. The uncached full-period query was slow. JS syntax check, app build and 86 automated tests passed.

## Agent Analytics Summary

Compared the supplied image and HTML with the rebuilt local Frappe dashboard. At 1536 px the header is 70 px high with a 20 px gap above four 372 x 134 px cards. The remaining days use the Frappe site date. Both modes showed the same scoped actual sales from the saved report. Daily pace was 9.42% and monthly achievement was 6.69%.

Switched modes three times without report requests, checked the chart and table headings, and checked both modes at 18 viewport widths from 320 through 1920 px. Verified Sales and Activity still have four cards and Activity switches modes. JS syntax check, app build and 86 tests passed.

## Agent Analytics team comparison

The summary now has a searchable multi-team picker. Compared the local Frappe table with the reference at 1536 px, including 37 px rows and a ten-entry page. The two pages contained 16 distinct rows, including one overall total. Checked 18 viewport widths between 320 and 1920 px.

Selected two teams from different pages. Verified both target amounts, actuals, remaining, combined rates, assignment counts and chart teams in Daily and Monthly mode with no new report requests. Clearing restored all 223 agents. Tested the shared picker in Overview and Encounters, and checked pagination with the fixed toolbar. The build and 86 automated tests passed.

## Agent analytics register

Checked the local Frappe page against the screenshot at a 1536 px card width. Rows are 45 px high and the table shows ten entries per page. Checked 18 widths from 320 to 1920 px for overflow and footer overlap.

The older Administrator report stored only 25 agent rows. Filled the temporary site cache after checking the saved filters, totals, teams and first 25 rows against the local report. Future target summaries include the full permitted list. The existing S3 archive is unchanged.

Verified all 223 distinct entries across 23 pages. Tested team filtering, case-insensitive name search beyond the first 25, no results, resetting filters, record details, and Daily and Monthly modes without new report requests. Read-only details had no edit or mapping link. Build, JS syntax check and 88 automated tests passed.

## SRIAAS Role Permission Settings, Vobiz Analytics matrix

Compared the inline Role Permissions Matrix screenshot supplied on 2026-12-29 with the local implementation. The reference has no separate file path. The Chromium captures at 1x are in C:/Users/Amit/AppData/Local/Temp/.playwright-mcp/va-matrix.png (1240 x 658) and va-matrix-mobile.png (390 x 800).

The test harness loaded Frappe Desk styles, Inter, the actual form script and the local site's editor response for the Administrator view. The form wrapper, session and draft save were simulated. No authenticated ngrok save was attempted. Frappe returned the new code in the form metadata and validated a changed scope in memory. The stored policy remained unchanged.

The first pass exposed Desk's checkbox size override. Scoped sizing restored 40 x 22 px switches. After adjusting the header spacing and final column, the full desktop panel measured 1216 x 626 px at (12, 8), with a 61 px column header and seven 65 px rows. Checked the lock, shield and user icons, two-line note, 144 px menus, switch alignment and policy badges against the reference. Dependent switches are dimmed when disabled. The mobile layout uses labelled cards and aligns the permission badges with the controls.

Checked matrix overflow at widths of 320, 390, 768, 1024, 1107, 1120, 1240 and 1680 px. Verified all 35 switches and seven scope menus were present. Checked administrator locks, tab visibility, keyboard operation, dependent permission resets, scope edits, and 21 managed team rows with assignment, clearing and default restoration in the draft. No browser console errors. JavaScript syntax check and 114 automated tests passed.

final result: passed

## Managed Teams on SRIAAS Role Permission Settings

Compared the inline Managed Teams screenshot supplied on 2026-12-29 to the Vobiz Analytics tab in a local Chromium test harness at 1x. Local captures are C:/Users/Amit/AppData/Local/Temp/.playwright-mcp/va-teams.png at 1296 x 767 and va-teams-mobile.png at 390 x 800. Used Desk CSS, the actual settings JS and local Frappe editor data. The form wrapper, session and save were simulated.

The desktop panel begins at (29, 30) with a width of 1216 px. Column widths are 256, 224 and 734 px. Checked the 45 px table header and 65 px rows against the reference, including team initials, manager control, default lead email, status and search. Adjusted the subtitle wrapping and vertical alignment. Removed excess mobile padding and placed long default emails below the badge. Checked overflow at 12 widths from 320 to 1920 px and tested a long email at six widths.

Verified 21 teams, both assignment fields, case-insensitive name and email searches, combined filters, empty results, status changes while filtering, keyboard selection, unassigning and restoring defaults. Reran matrix tests. No browser console errors. Frappe served the updated form script and validated a draft in memory. Saved policy remained unchanged. No authenticated ngrok save was performed. JS syntax check and 114 automated tests passed.

final result: passed
