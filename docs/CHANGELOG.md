# Changelog

## PST-02 - 2026-12-14 - Patch history, repeated failures and patch alerts

- **Patching → History** (new page):
  - **Devices with pending updates** per day, one line per patch policy or ring (`GET /customers/{id}/patch-pending-trend/?days=7|30|90&by=policy|ring`). Counted from the retained daily snapshots (latest per day and source; no point on days without one). Today's devices are grouped by their current policy or ring, so each line follows the same devices. The chart shows the 3 largest groups; a table lists all, with the pending count on the first and last day and the change.
  - **Installed updates** per day and as a list (`GET /customers/{id}/patch-installs/`, search by device, KB or title, CSV with `type=csv`, export audited as `patch_installs.exported`). Dates are VSA X `InstalledAt` values as reported (documented without a timezone); VSA X lists only what is installed now.
- **Device page:** the Patching tab shows *Restart and failed installs* from the Patch state script (restart pending, failing updates, failed attempts, last install, when the script ran). `patch-status/` takes `asset=` for one device.
- **Repeated failures:** Patch state script format 2 adds the failed attempts of each failing update (`at|KB|code|attempts`); format 1 output is still read, with the count unknown. Patching → Status shows *failed N times*, counts *failing repeatedly* and has *Show: Same update failed twice or more*. The script was re-run on Windows 11 for its output format; it has not been run in VSA X yet.
- **Watches** (Status updates → My watches, migration `alerts 0006`): *Restart pending for more than N days* (1 to 90) and *The same update fails twice on a device* (one update per device and KB, so a second update failing on the same device is announced too). Both need the Patch state script; without it they never match.
- **Security:** Django 5.2.19 → 5.2.20. pip-audit failed the Security workflow with 7 Django CVEs fixed in 5.2.20 (released 2026-12-02, 12 days old: under the two-week preference, taken because it is a security release).

## PST-01 - 2026-12-14 - Pending reboots and failing updates per device (Patching → Status)

- **Why:** VSA X's API gives pending updates but no reboot-required field and no per-attempt install result (failures reach the portal only as notifications, and GV1 gets none). Windows keeps both itself.
- **Patch state script:** `PatchState.ps1` (download from Patching → Status, Settings → Script collectors, or `GET /api/v1/patch-state-script/`). It is a read-only PowerShell script that VSA X runs on each device; it changes nothing, makes no network calls and does not search for updates. It reports six Text outputs:
  - `RebootPending`, from the Component Based Servicing and Windows Update restart flags (*FileRename* is reported but not counted on its own);
  - `RebootReasons`;
  - `LastInstallAt`;
  - `FailedAttempts30d`;
  - `FailingUpdates`: updates whose latest attempt in 30 days failed, with KB and error code;
  - `PatchStateVersion`.

  VSA X does not publish the code that sets an output variable. The script has one marked line where you paste the code from VSA X's *Insert Output Variable Code*. Tested locally on Windows 11 for its output format; not yet run in VSA X.
- **Collector:** Settings → Script collectors has a **Patch state script** option (`ScriptCollector.purpose = patch_state`, `automation.0004`). Its variable list is fixed, and each source can have only one. Values are parsed into `DevicePatchState` (`patching.0006`), which has a database trigger keeping each row's customer equal to its device's. "Reboot pending since" is the first time the portal read it as pending: Windows does not record when it started.
- **Patching → Status** (`GET /customers/{id}/patch-status/`, CSV with `type=csv`, export audited as `patch_status.exported`) shows one row per device:
  - pending updates (from VSA X), with critical count and oldest-pending age;
  - reboot pending, with reasons and days;
  - failing updates, with the error code and the cause library's meaning, likely cause and fix;
  - failed attempts in 30 days;
  - the last install (Windows history, else VSA X);
  - when the script last ran (marked stale after 7 days).

  Totals sit at the top. *Show* picks failing, reboot pending, pending 30+ days, or script data missing. Device filters apply.
- **Reboot counts elsewhere:** Patching overview *Reboot required* and Devices → Issues *Pending reboot* now count from the script when it is set up. Without the script they still show *Not collected*, never 0.

## HINT-01, AGE-01 and page fixes - 2026-12-10 - Hints without a mouse, data age next to the numbers

- **Hints (HINT-01):** explanations that appeared only when you held the mouse over something now have an **ⓘ** button. It opens on click, tap or keyboard, and Escape or a click elsewhere closes it. Covered: the header's per-kind read counts, the All customers and Sites & groups column explanations, "Not set up" for wrong placement, the third-party patch status note, and the full evidence list on a group-move destination. "Run now" on a disabled sync schedule now says *Enable the schedule first.* as visible text. Short notes under summary figures (Patch failures, Device scopes) wrap instead of being cut off.
- **Data age (AGE-01):** Windows updates, Pending updates, Patch errors, Patch policies and Group moves by custom fields always show how old the reads behind their numbers are: a quiet line *... read for all N devices · oldest read 3 d ago*, or the amber note (now also with the oldest read) when not every device was read.
- **Tabs:** a row of tabs that is too wide now wraps onto a second line instead of hiding the last tabs. On a device page, *Custom fields*, *Changes* and *Observation history* were off screen at 1440 px.
- **Menu and breadcrumb:** links to a page tab (for example Reports → Downloads) only match their own tab. Reports showed *Downloads* in the breadcrumb while the Report builder was open.
- **Reports:** choosing a template card brings the report form into view and puts the cursor in its Report field. The form was about 1,000 px below the cards.
- **Placement:** without a saved placement rule the Custom fields column is left out (the note above the table says why once, instead of on every row), and the reason under *No suggestion* no longer repeats "No suggestion".
- Found by screenshotting every page with the fixture demo data before changing layouts. Most long pages are long because of 50-row tables, which stay as they are.

## CONFIRM-01 - 2026-12-10 - Confirmations in the portal instead of browser boxes

- The 15 actions that asked through the browser's own grey confirm box (remove credentials, approve or revoke a mapping, stop allowing a connector host, change an integration's base URL, retire a lifecycle entry, delete a patch-error cause, remove a script collector, remove the write token, delete a compliance baseline, revoke a member, delete a dashboard, delete a device scope, delete a server owner group) now ask in a portal window: it follows the theme, says what will happen, uses a red button for destructive actions, closes with Escape or Cancel, keeps the keyboard inside and returns focus to the button that opened it.
- **Remove credentials** and **Revoke mapping** also ask you to type the integration name or customer code, like permanent customer delete.

## NOT-EMPTY - 2026-12-10 - Empty and out-of-date results explain themselves

- **Patch errors** no longer just says "No patch errors match." when nothing was found. It says whether device notifications are read at all, whether any were read yet, or that VSA X sent N notifications in the period and none were about a failed patch, with a pointer to the patch policies' notification settings. The groups API gains `coverage.notifications` and `coverage.notifications_enabled`.
- **Policy status** shows, under each policy, how old the oldest policy read of its devices is (`oldest_read_at`). For rows over a day old or never read, users with the sync permission get **Re-read now** (`POST /customers/{id}/patch-policies/re-read/`): the devices of that row are read again on a sync started immediately; audited as `patch_policy.re_read_requested`.

## POL-FRESH - 2026-12-07 - Patch policy changes show within a day

- Policy status and the Policies overview showed too few devices on a policy: a device's patch policy was read again only once a week, so devices still showed *No Patch Management entry reported* for up to 7 days after a policy was applied to their scope in VSA X (GV1: _Ring 1 and _Ring 2). Devices seen online are now re-read after 24 hours, like Windows updates (`DETAIL_REFRESH_HOURS_APPLIED_POLICIES`, default 24). Offline devices are still re-read at least weekly. About one call per device per day, well inside the "Applied policies per hour" allowance.

## POL-DIAG - 2026-12-07 - Why a patch policy shows fewer devices than VSA X

- `manage.py patch_status_check --customer CODE` has a **Patch policy assignment** section: devices per policy (as on Policy status), how many devices' policies were read, carried forward, failed or never read, the "Applied policies per hour" allowance and how much of it the last hour used. Read-only; prints counts only.

## SW-RPT-01 - 2026-12-07 - Installed programs report

- New report **Installed programs** (Reports → Software, and **Export installed programs** on Software → Installed programs): every program reported on the customer's devices, one row per version, with the devices that have that version and the devices that have the program. Microsoft and Windows components (publisher Microsoft, or a name starting with Microsoft or Windows) are left out unless *Include Microsoft and Windows components* is ticked. A second layout, **one row per program**, puts every version and its device count in one cell (*1.0.27.0 · 36; 1.0.30.0 · 32*), like the table on the page, for an inventory of installed programs (report `installed_programs_summary`). Excel, CSV, PDF or Word. It follows the page's search and, from Reports, the device filters. Needs the export permission, like other reports; only the selected customer's devices are included.

## SYNC-FIX - 2026-12-07 - Device sync starts over when devices change while being read

- When devices are added to or removed from a VSA X organisation while the portal reads its device pages, the sync now reads them again from the first page (up to two more times) instead of failing straight away with `source_changed_during_crawl`. Published data is never touched while this happens; the run fails, keeping the previous data, only if the devices keep changing. Each restart is audited (`sync.crawl_restarted`).
- Data sources explain this failure and `count_mismatch` in plain language instead of showing the code.

## FIX-01 - 2026-12-06 - Review follow-ups: data coverage, email settings, start-up check

- **Data coverage:** a kind of data that is switched off shows — instead of counts. A customer with two sources, where one source does not read a kind, can now reach *complete* for that kind (only the devices of the sources that read it are expected).
- **Email (SMTP):** a saved password can be removed (*Remove the saved password*), for relays that need no sign-in. **Send test email** is limited to 5 per minute (`SMTP_TEST_THROTTLE_RATE`), and a server that refuses, times out or cannot be reached gives one message, so the test cannot be used to probe other hosts or ports.
- Messages that point to email settings now name the right place: Settings → Portal → Email (SMTP).
- An unknown `PORTAL_TIME_ZONE` now stops start-up with a clear error (`core.E001`).
- Sync run history loads faster for integrations with many runs (new index, migration `integrations 0021`).
- **Sync now** offers itself again once the sync it started has finished (it used to stay on *Sync started* until you changed customer). While a sync runs, the header checks every 15 seconds and updates when it ends. A customer with no devices yet reads *No devices yet* instead of *All 0 devices read*.
- The account menu shows your role on the selected customer (for example *Viewer*), not always *Engineer*. The account menu and the ⋯ widget menus can be used with the keyboard: opening moves to the first item, and the arrow keys, Home and End move between items.
- **Search everything:** pressing Enter right after typing no longer opens a device found for the earlier text.
- **Match by name / Rings by name:** a file line that has only a serial number or device ID (no name) is marked *No name on this line* instead of being compared with device names. Large lists are matched faster.
- **Dark theme:** trend and report charts use colours chosen for the dark background, and their grid lines and labels follow the theme. The device page's refresh error is readable in the dark theme.
- **Operations dashboard:** the OS update ring's parts always add up to the device count; a ring with one part is closed. The 30-day compliance trend no longer draws across days without data and names its first and last day. The *(no site)* row opens exactly the devices without a site (the device list shows the filter as *Site: (no site)*). When a customer has more than one source, sites with the same ID are listed apart and their links open that source's devices. The alert tabs work with the arrow keys.
- **Alerts:** *Devices stuck in onboarding* counts from when a device came into the onboarding group, not from when the portal first saw it. *Devices outside their expected subnet* counts a device with two network adapters once.
- **Patching → Errors:** the period list offers only what the notification window holds (no *Last 30 days* when only 14 days are kept), and a device link in a group's failures keeps the chosen period. The KB and error code filters match the whole number (*KB509912* no longer finds *KB5099123*). A group's trend starts on the day the period starts, so failures early in the period are in it (*Last day* shows yesterday and today). With one device selected, the coverage line counts that device only.
- **Patching overview:** a note under the tiles says how they relate to the compliance figure. **Pending updates** sorts a release from today before devices whose release date is unknown.
- **Patch error causes** (Settings → Catalogs): only failure codes (starting with *0x8*) can be added, since only those are grouped. **Restore deleted built-in causes** brings back built-in causes that were deleted, leaving edited and added ones as they are. A delete that fails now says so. Editing starts in the *Meaning* field and returns to the row's *Edit* button. The audit log records which parts of a cause changed (`patch_cause.updated` → `fields`; new action `patch_cause.restored`).
- **Users and permission sets** (Settings → People & access): the user list shows every account, also beyond the first 200. A set's user count no longer includes disabled accounts; they are shown apart, for example *2 (+1 inactive)*, and the message when a set in use cannot be deleted says the same. Removing a user's permission set also clears their per-feature adjustments. Two administrators can no longer, at the same moment, delete, disable or demote the last two active super administrators (the portal always keeps one).
- **Delete a customer permanently:** leaving the page while a delete runs and coming back shows its progress again (it used to show the form, which then said a delete was already running). A delete that stopped offers **Try again**. When the progress cannot be read, the page shows the error and stops asking every second.
- **Devices → Issues:** when some devices did not report their disks, the *Low disk space* tile says so (for example *3 devices did not report disks*) instead of *Nothing to do*. On a device's **Patching** tab, a device whose notifications were not collected says its patch errors are *Not reported* instead of *No patch errors*.
- **Device page:** the Site and Group links open only that device's source when a customer has more than one source; so does a site link under Networks → Expected subnets.
- **Alerts:** *Devices on an unexpected subnet* opens the subnets that hold those devices (Networks → Subnets, *outside approved scope*) instead of the Networks start page. Device lists opened with *Offline* and a day count (for example 30 days) keep that day count when the filter is passed on to Changes, Patch failures or a report.
- **Placement:** *Assign ring* shows only to users who may assign rings. Without the permission to propose moves, every Group moves page marks *History & jobs* as the current page. The subnet evidence uses the same networks for the current group as for other groups, and a subnet used only by other devices of the current group supports where the device is. The device's current group and site names count as name evidence like other groups' names, so *FINPC1* in *Finance* is not pointed at *Finland*.

## NAV-02 - 2026-12-06 - More lists keep their view on Back

- These now keep their filters, search, sort and page in the address, so the browser Back button and a reload return to the same view: **Customers** (search and page), **All customers** (sort), **Lifecycle** (operating systems or software, and the opened device list), **Device health** trend period, **Onboarding** previous comparisons and comparison results filter, **Software → Installed programs** (search and page), **Software → Third-party patching** (search, *only outdated*, coverage card, opened program and its page) and **Networks → Subnets** (search, filters and the opened subnet).
- The Customers search no longer sends a request per letter.

## SEC-FIX - 2026-12-06 - Security scan fix

- Patch error groups without an error code are now identified with SHA-256 instead of SHA-1 (the security scan blocks SHA-1). Groups are worked out each time, so nothing stored changes; an old bookmarked link to such a group opens empty.

## NAV-01 - 2026-12-06 - Going back and forth: filters kept, Back to where you came from, report builder

- **Back from a device** returns to the page you opened it from, with its filters: the link on the device page now says, for example, *Back to Patching: Errors* or *Back to Devices: Inventory changes* (it used to always go to the device list).
- These lists now keep their filters and page in the address, so the browser Back button and a reload show the same view: **Changes** (snapshot pair, kind, device search), **Compliance** results, **Device notifications**, **Patch policies** devices, **Policy status** devices, **Servers** and **Placement**.
- Typing in a search box (Patch errors KB / error code / message, Changes, Device notifications) no longer adds one browser history step per letter, and no longer sends a request per letter.
- **Report builder:** unsaved work is kept when you look at another Reports page or a device and come back; **Start over** clears it. *Open in builder* always starts from the chosen report. The preview says when the settings changed since it was made. Grouping by a non-date field switches a line chart to bars. A number filter can be cleared (it used to turn into 0).
- Reports and dashboard widgets no longer fail when a sort column holds values of different kinds (for example text and numbers, or dates with and without a time zone).

## DSH-03 - 2026-12-05 - Dashboards and saved reports: review follow-ups

- Dashboard widgets (except key figures) can have their own **title**, set in edit mode.
- A report widget whose saved report was deleted or unshared says *This saved report is no longer available. Remove the widget.* The owner can still save the dashboard while such a widget is unchanged.
- A shared dashboard or saved report whose owner has left the portal can be deleted: dashboards by users with *Dashboards* at *Approve*, reports by users with *Reports* at *Approve*.
- Only custom reports can be shared with the team; fixed reports that were shared become private again.
- Grouped reports name the remainder **(others)**, so a real value called "Other" is never merged with it.
- An unknown Reports page link opens the Report builder and marks it as the current page.
- Deleting a saved report is now recorded in the audit log.

## NTF-06 - 2026-12-04 - Status updates: quieter batches and alerts, safer digest, bell keyboard use

- A group-move batch sends one summary update when it ends instead of one per device (approvers: "N group moves wait for approval"; requester: "N of M moved").
- A dashboard alert that disappears and comes back within 7 days is not announced again.
- The daily digest only lists kinds you still follow, skips accounts without an email address, and two overlapping digest runs can no longer email the same updates twice.
- Bell panel: focus moves into it when it opens, tabbing out closes it, and focus returns to the bell after *Mark all as read*.

## NTF-05 - 2026-12-04 - Status updates scale with large tenants

- Working out who receives a status update now takes a fixed number of database queries, however many users a customer has (it was one query per user). Who receives what is unchanged.

## NTF-04 - 2026-12-04 - Status updates: review fixes

- *Move now* (and batches in move mode) no longer tell approvers that a move waits for approval.
- A failing VSA X source is announced once even when another source of the same customer succeeds; a paused sync (rate limit) is not announced as failed.
- A new dashboard alert is announced even if someone opened the dashboard right after the sync. Existing alerts are not announced when this release is installed.
- A custom field change is never sent for approval to the person who created it.

## NTF-03 - 2026-12-04 - Status updates bell and follow settings

- The **bell** opens a panel with the latest updates (open one, mark all as read, see all, what I follow).
- **Status updates** page (formerly Alerts): tabs **Updates**, **What I follow** (choose kinds and the daily email digest) and **My watches**.

## NTF-02 - 2026-12-04 - Daily email digest of status updates

- Users who choose the **daily email digest** get one email a day listing their new, unread status updates (customer code, title and a link), when email is set up under Settings → Email. No report data is ever emailed.

## NTF-01 - 2026-12-04 - Status updates from syncs, jobs and approvals

- The bell's list now also receives **status updates**: new dashboard alerts, finished syncs, failed syncs (once until a sync succeeds again), your finished jobs (reports, group moves, custom field changes, onboarding checks), approvals waiting for you, and scheduled reports you receive.
- New `GET/PATCH /api/v1/notification-preferences/`: what you follow (defaults: failed syncs, your finished jobs, approvals, scheduled reports) and the email digest choice. Updates are only created for people who may see the customer; approvals only for people who may approve, never the requester.

## DSH-02 - 2026-12-04 - Custom dashboards

- **Dashboards → Custom dashboards**: pinned, own and shared dashboards; **New dashboard** starts from the Operations widgets or empty.
- A dashboard shows its widgets in a grid (a third, half or full width). Its owner edits the name, who can see it, and the widgets (add from the catalogue, resize, move, remove). Saved custom reports can be widgets, with their chart and a table view.
- Dashboard filters (site, group, time range) narrow report widgets. **Pin for everyone** with the *Dashboards* permission at *Approve*.
- Dashboard filters narrow a saved-report widget further (after the report's own filters; the shorter time range wins); they never replace them. Line charts over more than 50 days show the latest 50 days.
- The menu marks the current page also on sub-pages (for example a dashboard or a site's network page).

## DSH-01 - 2026-12-04 - Custom dashboards (API) and the Dashboards permission

- New per-customer **dashboards** (`/customers/{id}/dashboards/`): a name, private or shared with the team, up to 24 widgets (KPI, alerts, saved report, update status, top patch errors, sites) and dashboard filters (site, group, OS, time range). Only the owner edits or deletes a dashboard; a shared dashboard can be **pinned** for everyone. All changes are audited.
- New permission feature **Dashboards**: *Act* creates, edits and shares one's own dashboards; *Approve* also pins dashboards. Technician and Senior technician get *Act*, Customer administrator *Approve*.

## RPB-04 - 2026-12-04 - Reports area: builder with filters, grouping and charts; saved reports

- **Reports** has four pages: **Report builder** (*Templates* and *Build your own*), **Saved reports**, **Schedules** and **Downloads** (generated reports and those delivered to you). Old links (`?tab=new|custom|history|scheduled|inbox`) open the matching page.
- The builder adds device filters (site, group, OS and the Devices page's other filters), a time range for data with a date, **Group by** and a **Chart** (bar, donut, line by day) with a *Show as table* view. **Save report** with *Share with the team*.
- Templates the builder can express offer **Open in the report builder**.

## RPB-03 - 2026-12-04 - Shared saved reports, widget data and builder templates

- Saved reports can be **shared with the team** (`shared` on report definitions): everyone with export on the customer sees them; only the owner edits or deletes them. Sharing is audited.
- New `GET /customers/{id}/report-definitions/{id}/data/`: the first 100 rows, total and groups of a saved custom report, for dashboard widgets. Read access is enough; owner-private reports stay private. Dashboard filters (device filters, `days`) apply where the data set has devices or a date (`filters_applied` says which).
- Fixed reports the builder can express carry a `builder_preset` in `GET /report-templates/` (device inventory, stale devices, missing Windows updates, patch status, patch errors, devices per patch policy, policy status, inventory changes, device health, installed programs).
- Fixed: changing only some fields of a saved report (for example its name) validated it as if it had no filters.

## RPB-02 - 2026-12-04 - Report builder: device filters, time range, grouping and charts

- A custom report specification accepts `device_filters` (the Devices page filters, same names and checks; only for data sets with one row per device or per device item; 400 otherwise), `days` (1-365, only for data sets with a date such as Patch errors), `group_by` (any field) and `chart` (`table`, `bar`, `line` by day, or `donut`; a chart needs a group).
- Grouped reports count rows per value (empty values as "(empty)", at most 50 groups, the rest as "Other"). The preview returns `groups`, `chart` and `group_label`; a grouped export contains the value and row count table, titled "... — grouped by <field>".

## RPB-01 - 2026-12-04 - Report builder: every data set

- The custom report builder gains seven data sets: **Patch status** (per device), **Patch errors** (per failure, with error code, documented meaning and KB), **Patch policies** (per policy), **Device custom fields**, **Sites & groups** (health counts per group), **Alerts** and **Inventory changes**. Each reads the same stored data as its page, scoped to the customer; no new VSA X calls. Fixture-based tests only.
- `GET /report-sources/` entries now say whether a data set is per device (`device_based`) and which date field a time range would use (`time_field`).

## POL-06 - 2026-12-04 - Devices per patch policy counted by policy ID

- Fixed: a patch policy's device count could be too low. Counts were keyed on the policy ID *and* name, so when a policy was renamed in VSA X, devices not re-read in that sync (they keep their last response, with the old name) were counted under a second entry, and the *Patch policies in use* card showed only one of the two numbers. Counts are now one per policy ID, shown under the collected configuration's name (otherwise the name most devices report).
- The **Patch policy** device filter (Devices and every list that takes the device filters) and the patch-errors policy filter now match the policy's ID, so choosing either the current or an old name returns every device on that policy. Patch errors *by policy* no longer splits a renamed policy. Customer-scoped; fixture-based tests only (no live VSA X check).

## STG6-FIX - 2026-12-04 - Stage 6 review fixes

- Sites & groups *Wrong placement* now opens Placement with only the devices it counted (`placement=wrong` filter on `GET /customers/{id}/group-placement/compare/`; 400 without a placement rule).
- The placement plan behind *Wrong placement* is cached for a few minutes per customer (keyed on the current snapshot, the rule, the mappings and the latest custom-field collection), so changing the offline days or reloading Sites & groups no longer re-runs it.
- Placement's ring hint no longer depends on which devices are on the page.
- A group's patch status says "N failed in the last 7 days" without linking to the any-time failure list it did not match.

## RET-01 - 2026-12-04 - Stage 6 menu and old URLs

- Menu: Devices gains **Issues**; Group moves lists **Group moves**, **Placement** and **Onboarding check**; **Rings** opens the ring tools with **Custom fields** as its second page; **Networks** opens `/networks`. Every menu URL from before this stage still opens a page under the right menu item.
- Fixed: on a page below another menu page's path (for example Patching → Errors), the menu marked the parent page (Overview) as current instead of the page you are on.

## OPS-01 - 2026-12-04 - Group moves and Rings areas

- Group moves, Placement and Onboarding check share one row of links: **By list**, **By name**, **By custom fields** (with the propose permission), **Onboarding destinations**, **Placement**, **History & jobs** and **Onboarding check**. The Group moves tabs became these links (`/group-moves?tab=list|prefix|placement|results`), so each can be bookmarked.
- New **Rings** page (`/rings`): the ring tools of the custom-field workflow (Rings by name, Device assignments, Import list, History). `/rings?tab=assignments&search=<hostname>` opens a device search (used by Placement's *Assign ring*). The general **Custom fields** page stays.

## PLC-01 - 2026-12-04 - Placement evidence

- New `GET /customers/{id}/group-placement/compare/` (accepts the device filters, paginated): for each current device its group and the evidence about where it belongs, strongest first: subnet (approved, then observed on other groups' devices), the custom-field placement rule, and the hostname prefix. A group is suggested only when all definite evidence agrees; conflicting evidence is reported and never picked. When a ring field is set, the ring most devices of the suggested group use is shown. Read-only; customer-scoped. Fixture-based tests only.
- New **Placement** page (`/placement`): one row per device with the three kinds of evidence, the suggestion and its reason, **Propose move** (the existing move step) and **Assign ring**.

## NET-01 - 2026-12-04 - Networks area

- New **Networks** page (`/networks`, menu Operations → Networks) with three tabs: **Subnets** (observed subnets per site and group), **Unexpected subnets** (only subnets not in any approved subnet) and **Expected subnets** (every expected subnet of the customer with Approve, Reject and Retire for users with the networks permission).
- Old links to `/groups?view=subnets` open Networks; the customer page's network figures link there too.

## SIT-02 - 2026-12-04 - Sites & groups area

- **Groups & network** is now **Sites & groups** and opens on the hierarchy. Its columns are compliance, failed, low disk, offline, no agent and wrong placement; each number opens the devices behind it (compliance opens the devices with missing updates). No update data shows *Not reported*; wrong placement shows *Not set up* until a placement rule is saved. The *Subnets* tab moves to Networks.
- A group's page gains **Patch status** (compliance, up to date, pending, failed, not reporting, and a breakdown by ring) and an *Onboarding group* badge; *Open in Assets* is renamed **Open devices**.

## SIT-01 - 2026-12-04 - Hierarchy health counts

- `GET /customers/{id}/hierarchy/` counts per group, site, organisation and *unassigned* now include `offline`, `low_disk`, `patch_known`, `patch_compliant`, `patch_failed` and `wrong_placement` (null until a placement rule is saved). Each uses the device-list filter definition (`offline=true`, `issue=low_disk`, `missing_updates=none`, `patch_failure=any`), so a count always equals the device list it links to. Fixture-based tests only.

## DEV-03 - 2026-12-04 - Device page summary, patching and changes

- The device page opens on a new **Summary** tab (status, site and group links, ring, patch policy, disk, network, last seen; *Not reported* when missing). Open in VSA X is shown as not available (no documented console address).
- New **Patching** tab (OS updates and this device's patch errors) replaces *OS updates*; old `?tab=os-updates` links still open it. New **Changes** tab links to the Changes page, which gains a **Device** search (`?q=`). *Overview* is renamed **Details**.
- The device detail API returns `ring` (`{field, value, status}` or null) from the portal ring field. Fixture-based tests only.

## DEV-02 - 2026-12-04 - Devices area and Issues

- Every device page (All devices, Issues, Health, Servers, Changes, Cleanup, Notifications, Scopes) has the same row of area links under its title.
- New **Devices → Issues**: one tile per issue (low disk, offline, no agent, no group, missing data) with its count; each opens the device list with that filter, shown as a removable *Issue* chip. Pending reboot is shown as not collected.

## DEV-01 - 2026-12-04 - Device issue filters and counts

- The device list accepts `issue=low_disk|offline|no_agent|no_group|missing_data`, and `GET /customers/{id}/assets/issues/` counts each one with the same rules. Low disk uses the approved health thresholds (system disks, or all disks when none is flagged); a device with no disk data is never counted as low disk. Pending reboot is not collected from VSA X and is reported as not available.
- Fixture-based tests only.

## USR-07 - 2026-12-04 - Stage 5 review fixes

- Customer administrators can no longer give customer access to (or change) a user whose permission set exceeds what they may grant.
- Customer delete: the status is frozen while a delete is pending, the job re-checks that the customer is archived and that no sync is running, verifies nothing is left before marking it deleted, runs on one worker only, and a stuck job can be requested again.

## USR-06 - 2026-12-04 - Customer delete screen

- An archived customer's **Details** tab offers **Delete permanently** to super administrators: type the code to confirm, then a progress bar follows the background job until the customer is deleted (or shows why it stopped).

## USR-05 - 2026-12-04 - Users & permissions screens

- **Settings → People & access → Users** shows each user's permission set, customers and status, and lets super administrators change the set, adjust single features (marked *changed from set*), disable, enable and delete users (type the email to confirm; the result says whether the account was removed or anonymised).
- New **Permission sets** tab: list, create, edit (feature matrix with what each level allows) and delete sets.

## USR-04 - 2026-12-04 - Permanent customer delete

- Super administrators can permanently delete an archived customer after typing its code. A background job removes all of the customer's data and stored report files; progress is available while it runs.
- The audit trail is kept, linked to a hidden record of the deleted customer (code, name, who and when). The deleted customer is never shown again.

## USR-03 - 2026-12-04 - Users & permissions API and user delete

- New `/api/v1/permission-sets/` (super administrators): create, edit and delete sets; built-in sets and sets in use cannot be deleted. All changes audited.
- Users now carry a permission set, per-feature overrides, their effective levels and the customers they belong to.
- Deleting a user removes the account, or anonymises it when the audit trail or other records refer to it. You cannot delete yourself or the last active super administrator.

## USR-02 - 2026-12-04 - Feature permission sets

- Permissions are now feature levels (View, Act, Approve) for Patching, Devices, Sites & groups, Networks, Reports, Group moves, Rings, Data & sync and Customer settings, saved as permission sets. Built-in sets: Read only, Technician, Senior technician and Customer administrator.
- A user with a set gets it on every customer they are a member of; per-user overrides can raise or lower single features. Users are moved onto a set only where it gives exactly the access they had; everyone else keeps their per-customer role.

## USR-01 - 2026-12-04 - Per-area settings capabilities

- The single "manage exceptions" capability is split into four: `customer.patching.manage` (compliance baselines, expected patch policies), `customer.devices.manage` (health thresholds, custom-field allowlist, servers, software exceptions), `customer.sites.manage` (group settings such as the onboarding group) and `customer.networks.manage` (expected subnets).
- Super administrators and customer administrators hold all four, so nobody gains or loses access.

## PAT-07 - 2026-12-04 - Stage 4 review fixes

- **Show failures** on an error group uses the same filters as the groups (device filters, type, KB, code, period) and pages through all of the group's failures.
- Grouping by message now removes the device's own name (quoted or not) and keeps other quoted text such as the product name, so failures of different products are no longer merged and the same error on different devices is no longer split.
- A notification whose only code is 0x80070bc2 (ERROR_SUCCESS_REBOOT_REQUIRED) no longer counts as a patch failure.
- The old *Patch policies → Patch failures* links open **Patching → Errors → All failures**, so saved views and policy filters keep working.
- Fixture-based tests only.

## PAT-06 - 2026-12-04 - Patching → Errors by cause and the cause library editor

- **Patching → Errors** groups patch failures by cause: each group shows the error code and its meaning, the likely cause and fix (with the Microsoft reference link), devices, failures, sites, groups, KBs named, first and last seen and a per-day bar chart. Filters: type (OS/third-party), period (1, 7, 14 or 30 days), KB, error code, message text and the device filters. **Show failures** lists the group's failures; a device name shows that device's own errors. **All failures** keeps the previous failure list, charts, saved views and export.
- A code without a cause says so; super administrators get **Add a cause**, which opens the new **Settings → Catalogs → Patch error causes** with the code filled in. There they add, edit and delete causes (audited).
- Fixture-based tests only.

## PAT-05 - 2026-12-04 - Patching area: Overview and Pending

- **Patching** in the menu now opens the new Patching area, with a page row: Overview · Errors · Pending · Policies · Windows updates · Third-party (the last three are the existing screens).
- **Overview**: compliance against target, up to date, pending, failed, not reporting and reboot required (shown as not available from VSA X); compliance by site, group, ring or policy with links to the pending devices; 30-day trend with a table view. All accept the device filters.
- **Pending**: devices with available OS updates, with counts by severity, age of the oldest update and KBs; severity filter.
- The old *Patch policies → Patch failures* tab opens **Patching → Errors** with the same filters; dashboard and alert links go there too (last 7 days).
- Settings → Portal → *Dashboard & alerts* gains **Ring custom field**.
- Fixture-based tests only.

## PAT-04 - 2026-12-04 - Pending updates per device (backend)

- New `GET /api/v1/customers/{id}/os-updates/pending/` (customer read; paginated; Devices page filters and `severity`): one row per device with available OS updates: available, critical and important counts, the oldest release date and its age in days, and up to 5 KBs (newest first); most critical and oldest first. Reboot pending is not included: VSA X documents no such field that the portal collects.
- Fixture-based tests only.

## PAT-03 - 2026-12-04 - Patching overview (backend)

- New `GET /api/v1/customers/{id}/patching-overview/` (customer read; accepts the Devices page filters): each device is *failed* (patch failure in the last 7 days), *pending* (updates available), *up to date* (OS update data read, nothing available) or *not reporting* (never counted as up to date); patch compliance uses the dashboard formula; 30-day trend (unfiltered view only); breakdown by site, group, patch policy and ring. *Reboot required* is shown as not available: VSA X documents no such field that the portal collects.
- Portal settings gain **Ring custom field** (`ring_field_name`): the custom field whose value is a device's patch ring. Database: migration `core 0003_portal_ring_field` (additive).
- Fixture-based tests only.

## PAT-02 - 2026-12-04 - Patch errors grouped by cause (backend)

- New `GET /api/v1/customers/{id}/patch-failures/groups/` (customer read): patch failures of the last 1–30 days (default 14) grouped by a **fingerprint**: the Windows error code when the message names one (0x8xxxxxxx, any letter case), otherwise the message with device names, KB numbers, dates, times and other numbers removed. Each group has the code with its meaning, likely cause and fix from the cause library, failures, devices, sites, groups, KBs named, first and last seen, and a per-day trend. Filters: kind, KB, code, text, device, device scope and the Devices page filters.
- `GET …/patch-failures/` also filters by `kb`, `code` and `fingerprint` (the failures of one group).
- Fixture-based tests only.

## PAT-01 - 2026-12-04 - Patch error cause library (backend)

- New `GET /api/v1/patch-error-causes/` (every signed-in user) and `POST`, `PATCH /{code}/`, `DELETE /{code}/` (super administrators, audited): one row per error code with its documented meaning, likely cause, fix and reference link.
- Seeded with 30 common Windows Update and system error codes (for example 0x80070643, 0x800f0922, 0x800f081f, 0x80070070, 0x8024402c). Codes are stored as `0x` + 8 lowercase hex digits; `80070643` and `0X80070643` are accepted.
- Database: migration `patching 0005_patch_error_cause` (additive). Fixture-based tests only.

## OPS-04 - 2026-12-03 - Stage 3 review fixes

- Two dashboard loads at the same moment no longer fail: alert first-seen dates are written one request per customer at a time and tolerate a row the other request already wrote.
- Dashboard figures and alert counts are computed once per sync snapshot and reused for 5 minutes (a new sync shows at once; settings, placement rules and subnet approvals within 5 minutes); the page refreshes them at most once a minute.
- The 30-day compliance trend has one point per day (sources of the same day are added up) and never drops below 0%.
- Third-party *Unknown* counts only installations without a justified classification (excluded and unsupported are no longer included).
- *Up to date* and *Not reporting* in Update status are no longer links (they opened the list of available updates); a snoozed alert shows the correct end date.

## OPS-03 - 2026-12-03 - Operations dashboard with alerts and update status

- The dashboard of a selected customer is now the **Operations dashboard** (spec §8.1): key figures (devices online/offline, patch compliance against target, failed patches, new in 30 days), **Alerts** with All / Patching / Health / Placement tabs and per-user **Acknowledge** / **Snooze 7 days**, **Update status** (OS / Third-party ring with a table, 30-day compliance trend with a dashed target line and a table view), **Top patch errors** and **Sites needing attention**. Every number links to its devices.
- The six health figure tiles and the four panels moved to the customer's **Summary** tab only.
- New Settings → Portal → **Dashboard & alerts** (super administrators): patch compliance target and onboarding days.
- Verification: fixture-based tests only (frontend 239, new backend tests 16); not tested against a live VSA X tenant.

## OPS-02 - 2026-12-03 - Operations summary and portal settings (backend)

- New `GET /api/v1/customers/{id}/operations-summary/` (customer read) for the Operations dashboard: devices (online/offline), patch compliance against the target, devices with failed patches (7 days), new devices (30 days); OS and third-party update status; 30-day patch compliance trend; top 5 patch error messages; up to 10 sites needing attention (low disk, not seen, no group).
- Patch compliance = devices reporting OS update data with no available update, of those reporting; shown as *—* when no device reports.
- New `GET/PATCH /api/v1/system/portal-settings/` (super administrators, audited): patch compliance target (95%) and onboarding days (14). Database: migration `core 0002_portal_settings` (additive).

## OPS-01 - 2026-12-03 - Computed alerts with acknowledge and snooze (backend)

- New `GET /api/v1/customers/{id}/issues/` (customer read): the customer's current alerts, computed from data the portal already holds: OS and third-party patch errors (last 7 days), low disk (below the warning threshold, default 15% free), devices not seen recently, devices with no agent group, devices in the wrong group (placement plan), devices on an unexpected subnet and devices stuck in an onboarding group (more than 14 days). Each has a device count, a *since* date (restarts when an alert clears and comes back), a link to the devices and one action. Pending reboot is not built: VSA X documents no such field that the portal collects.
- `POST …/issues/acknowledge/`, `…/snooze/` (1–30 days) and `…/restore/`: per user and customer, audited. An acknowledged alert returns when its device count grows.
- Database: migration `alerts 0003_issue_state_ack` (additive).

## FRM-05 - 2026-12-03 - Stage 2 review fixes

- Header freshness no longer says the data is fresh after a failed sync: it shows *Last sync failed · 6 min ago* (red dot) or *Syncing now* while a sync runs.
- Collapsed menu: opening an item's pages, or Ctrl+K, expands the menu, so every page and Search everything stay reachable (Ctrl+K also opens the mobile menu).
- Only the page you are on is marked as current in the menu (screen readers announced several before). The item of the current page always stays open.
- A theme whose save failed is kept after reloading and saved again; signing out returns the login page to the default theme.

## FRM-04 - 2026-12-03 - Shared command bar, widgets, KPI tiles and status icons

- New shared pieces (spec §6) in `components/frame.tsx`: **StatusIcon** (✓ ! ✕ i ? with a text label, never colour alone), **CommandBar** (the page's command row), **Widget** (card with title, ⋯ options and *View details*) and **KpiTile** (one figure, a link when it has a target).
- Adopted where pages were already restyled: the coverage line on pages, Data & sync → Data coverage (Result column), the dashboard's figure status marks and its command row. The stage 3 dashboard is built from Widget and KpiTile.
- Frontend only; no API change. Stage 2 (frame and design system) is complete.

## FRM-03 - 2026-12-03 - Header with freshness, Sync now, theme and account menu

- New header (spec §5): breadcrumb (*Main / Patching / Patch policies*), the selected customer's freshness (*All 961 devices read · 2 h ago*, *812 of 961 read · 2 h ago* or *Never synced*, from the data-coverage API), **Sync now** for users with `customer.sync`, customer selector, light/dark switch, alerts and an **Account** menu (name, role, **Sign out**).
- Page titles no longer repeat the menu section above them; the breadcrumb shows it.
- Frontend only; no API change.

## FRM-02 - 2026-12-03 - New menu and Search everything

- The menu has three sections (spec §5): *Main* (Dashboards, Patching, Devices, Sites & groups, Reports), *Operations* (Group moves, Rings, Networks, Automation) and *Administration* (Customers; Users & permissions, Data & sync and Settings for administrators). Every earlier page sits under one of these items; an arrow beside an item shows or hides its pages, and the item of the current page is always open. The User guide has an old → new table.
- **Search everything** replaces *Find a page* and *Find a device*: one box (Ctrl+K) that finds pages and, from two characters, devices of every customer you may read.
- Frontend only; no API change.

## FRM-01 - 2026-12-03 - Design tokens and a dark theme per user

- New design tokens (spec §6): action blue `#0f6cbd`, canvas, surface, line and navy sidebar colours, tabular figures in tables.
- **Light and dark theme**: a moon/sun button in the header switches it. The choice is saved for your account (new `PATCH /api/v1/auth/me/preferences/`, `preferences.theme` in `/auth/me/`) and remembered in the browser if saving fails. Existing pages follow the theme; the navy sidebar looks the same in both.
- Database: migration `accounts 0003_user_preferences` (one column with an empty default, additive).

## DSF-07 - 2026-12-03 - Stage 1 review fixes

- Sync: each per-device loop re-checks the shared hourly allowance every 25 calls, so two runs of the same integration starting together (two customers, parallel workers) stop once the hour's allowance is used.
- Email: changing the server, port or username now requires entering the password again, so a saved password is never sent to a different server. Passwords must be ASCII (SMTP sign-in cannot send other characters). Any unexpected test-send error now returns a plain 400 and is audited instead of a server error.

## DSF-06 - 2026-12-03 - Settings → Portal → Email (SMTP)

- Verification: full backend suite 972 passed, full frontend suite 196 passed (fixtures and stubs only; no real mail server or VSA X).
- New **Portal** area in Settings with the **Email (SMTP)** tab (super administrators): switch email on, server, port, STARTTLS or SSL/TLS, username, password (shown as *Saved – leave empty to keep*), From address, **Save** and **Send test email** (to your own address, using the saved settings). Errors say why, for example *SMTPAuthenticationError (server code 535)*.

## DSF-05 - 2026-12-03 - SMTP settings (backend)

- New super-admin API `GET`/`PATCH /api/v1/system/smtp/` and `POST /api/v1/system/smtp/test/`: server, port, STARTTLS or SSL/TLS (required; certificates verified), username, write-only password, From address, on/off. The password is Fernet-encrypted (`CONNECTOR_ENCRYPTION_KEY`), bound to its purpose, never returned (`has_password` instead) and never audited; an empty password keeps the stored one, `clear_password` removes it.
- The test sends *Odyssey VSA test email* to the signed-in administrator's own address; a failure returns only the error type and server code. Both actions are audited.
- `send_portal_email()` is the helper later status updates will use. Database: migration `core 0001_smtp_settings` (additive). Tested with a stub mail connection only.

## DSF-04 - 2026-12-03 - Coverage shown on pages and in Administration

- **Patch policies** (all tabs) and **Group moves → by custom fields** show one amber line when their data was not read for every device: *Patch policies read for 940 of 961 devices · 18 not read yet · 3 failed*, with **Sync now** for users who may sync. It disappears when the data is complete. It replaces the old custom-field banner, whose "about N more syncs" was no longer true.
- **Administration → Connections & sync → Data coverage**: the numbers check per customer, with read, carried forward, failed and never-read counts, the oldest read, on/off, last and next sync, and Sync now.
- Fix: the Sync schedules screen showed garbled characters (…, ·, ×) after DSF-02.

## DSF-03 - 2026-12-03 - Data coverage per detail kind

- New read-only API `GET /api/v1/customers/{id}/data-coverage/` (customer read access, customer-scoped). For Windows update details, applied patch policies, notifications and custom fields it reports how many of the customer's current devices were **read**, **carried forward** from an earlier sync, **failed** or **never read**, the oldest read time, and whether the kind is switched on. It also gives the last sync (state, trigger, times) and the next scheduled sync.
- This is the basis of the *numbers check*: totals on the patch policy, update and placement pages only count read devices, and the pages can now say so.
- No database change. Fixture-tested only.

## DSF-02 - 2026-12-03 - Syncs at fixed times of day

- Sync schedules run at **fixed local times**, by default **06:00, 13:00 and 19:00** (portal time zone, `PORTAL_TIME_ZONE`, default `Asia/Nicosia`; daylight saving is followed). **Run now** / **Sync now** still sync at once.
- Settings → Sync schedules shows *Daily at …* per schedule; **Edit** sets up to six times, or every 1–168 hours, or turns the schedule off. New and newly approved schedules start with the default times.
- Database: migration `integrations 0020_sync_schedule_times` gives every existing schedule the default times. API: `times` (list of `HH:MM`) and read-only `time_zone` on `/sync-schedules/`. Saving is audited with the times.

## DSF-01 - 2026-12-03 - Every sync reads all due devices (hourly allowance per VSA X endpoint)

- The per-device detail limits (Windows update details, applied policies, notifications, custom fields) are now **per hour per VSA X endpoint**, shared by every sync of the integration, instead of per sync. A sync followed by **Sync now** within the hour shares one allowance.
- New integrations start at **3,000 per hour** for each kind (VSA X documents 3,600 an hour per token and endpoint), so an estate of ~961 devices is read in full by one sync. Before, each sync read only 100 devices per kind, which left patch policy and custom field totals incomplete for many syncs.
- Database: migration `integrations 0019_hourly_detail_allowance` raises existing limits between 1 and 2,999 to 3,000; 0 (off) stays 0. Help texts and the Administration labels now say *per hour*.
- Fixture-tested only (no live VSA X calls).

## REV-01 - 2026-12-03 - Move safety, durable bulk jobs and list correctness

- Check the current VSA source group before a portal move; prevent overlapping unresolved sends for a device. Reject stale or undated custom-field evidence and report source-specific write availability.
- Mapping suggestions now require explicit selection; bulk save includes only visible chosen mappings. This supersedes GMP-02's preselected-suggestion behavior below.
- Bulk move, suggestion, approval, rejection and verification actions run as persistent customer-scoped Celery jobs with cancellation and paginated per-device results after navigation/reload. Add migration `inventory 0022_durable_move_batches`.
- Keep software tabs in `view` and saved layouts in `saved_view`. Hide old report downloads when their population, format, customer or options change, including late responses.
- Correct accessible sidebar/dashboard/shortcut contrast and the mobile customer selector name. Keep synthetic demo notification examples inside their rolling retention window; the deliberately old notification remains old. Update browser assertions for current navigation and controls.
- Fixture-only validation and rollout/backout details: [REVIEW_FIXES.md](REVIEW_FIXES.md). No live vendor calls or deployment.

## GMP-02 - 2026-12-03 - Group moves by custom fields: map combinations to agent groups, with suggestions

- **Mappings** now lists every combination of the site value and the group value (e.g. *Ministry* + *Department*) that does not point to exactly one agent group, with its number of devices. Each combination is mapped once straight to an **agent group**, chosen from a list grouped by site, instead of only to a site.
- The portal **suggests** the group for each combination: same name, an abbreviation of the initials (*DRCOR*, *PWD*), similar spelling, Greek compared in Latin letters too, and where most devices with these values already are. The suggestion is preselected with its score and reason; **Save N chosen mappings** saves them all at once. Nothing is moved by saving a mapping.
- **Remember** in a device row saves the same combination mapping. Devices with only a Department (no Ministry) can be mapped too.
- The page now says how many devices have had their custom fields read (for example *12 of 40*). Only those can be proposed; the rest follow over the next syncs, up to the **Custom fields budget / sync** of the VSA X source.
- Database: migration `inventory 0021_placement_pairs` (one column added to the mapping table, additive). API: the mapping kind `pair` with `group_value`; the OpenAPI enum for mapping kinds is now `PlacementAliasKindEnum`.

## SEC - 2026-12-03 - ws pinned to 8.23.0

- The Security workflow's `npm audit` failed on GHSA-37g9-w4hg-h9qr (ws < 8.23.0, memory exhaustion via automatic pong replies). `ws` is only used by jsdom in the frontend tests, not shipped to the browser or the server. Pinned to 8.23.0 (released 2026-11-12) with an npm override; remove the override once jsdom requires a fixed version.

## UX-14 - 2026-12-03 - Groups & network -> Hierarchy as a tree table

- The Hierarchy view is now one table: organisation -> site -> group rows with the same aligned columns (Devices, Not seen recently, Never seen, No agent, No network data, No update data). Zero is shown as a dash, so problems stand out.
- Organisations and sites fold (**Expand all**, **Collapse to sites**); **Only groups that need attention** hides groups with nothing not seen, never seen or without an agent.
- Device and *Not seen recently* counts open the matching devices on the Devices page; group names open the group. Devices outside the listed groups are a footer row.

## GMP-01 - 2026-12-03 - Group moves by custom fields

- New **Group moves -> By custom fields**: administrators choose which approved device custom field names the VSA X site (e.g. *Ministry*) and which names the agent group (e.g. *Department*). Every device whose values point to another group is proposed for a move.
- Names are matched exactly, ignoring upper/lower case, accents, punctuation and extra spaces. Values written differently (abbreviations) are mapped once to a site or group (**Mappings**, or **Remember** in a row) and reused.
- Devices without a Department get their site's groups to choose from. Devices already in place, without a site value, or whose custom fields were not read are listed but not moved.
- Moves use **Approve** -> **Apply** / **Download python script** / **Discard**; the script now supports a different group per device. Engineers suggest the moves instead.
- Database: migration `inventory 0020_placement_rules` (two new tables, additive).

## FLT-02 - 2026-12-03 - One device filter bar on every device list

- **Device health**, **Windows updates** (Update records and Collection coverage), **Software -> Third-party patching**, **Servers & owners** and **Patch failures** now have the same **Device filters** bar: Site, Group, OS and Last seen, plus **More device filters** (device scope, role, manufacturer, model, OS and agent version, domain, VSA tag, program installed / not installed, outdated software, missing updates, patch policy, patch failures, up to three custom field rules). Before, most of these lists could only be filtered by their own fields.
- Active filters show as removable chips; **Clear device filters** removes them all. Filters live in the page address with the Devices page names, so links and bookmarks carry them between lists.
- The server applies exactly the Devices page rules and checks (a value it does not know returns an error naming the field; another customer's device scope or an unapproved custom field is refused).
- Exports of Windows update records, collection coverage and patch failures now hold the same devices as the filtered list.
- On Patch failures, *Device scope* moved into the device filter bar. *Open these devices in Devices* keeps every device filter.

## POL-05 - 2026-12-03 - Patch policy kept when VSA X does not answer during a sync

- **Device scopes** (Needs attention -> Patch policy), the **patch report** and **Policy status** showed *Not collected* for devices whose patch policy the portal already knew. Two sync paths dropped it: a device whose `appliedpolicies` call failed lost its last known policy, and when VSA X stopped answering (three timeouts or 5xx in a row) the sync skipped the step that keeps every other device's last known policy and the policies' configuration. Both now keep the last collected values (shown as *carried forward*). The same applies to installed updates and to per-device notifications and custom fields.
- A device whose policy was never read still shows *Not collected*. If **every** device shows it, check *Settings -> Integrations -> Applied policies budget / sync*: at 0 the portal never reads patch policies.

## UX-13 - 2026-12-03 - App review, pass 2: reports, downloads, badges

- **Reports -> New report** starts with a gallery: every report you may run as a card, grouped by subject (Overview, Devices, Patching, Software), with what it contains and its formats, without internal codes such as *(R09)*. Clicking a card fills in the form below (the format moves to one the report offers).
- **Devices**: *Export inventory* and *Patch report* sit together on the right as *Download the filtered devices*; each format list and its button read as one control.
- **Badges** (*Up to date*, *Supported*, *offline* ...) never break across two lines, which kept table rows tall (for example on Servers & owners).

## UX-12 - 2026-12-03 - App review, pass 1: charts, dashboard, menu, tables

- **Charts** (Dashboard history, Device health over time, Patch failures) are drawn at their real width: text stays readable on a phone, the plot fills the card, the axis rounds just above the largest value (130 devices -> 0-160, not 0-200), the bottom axis shows up to six dates (*24 Nov*), and the hover readout follows the cursor. End-of-line labels are shown only where there is room; the legend and *Show table* are always there.
- **Dashboard tiles** are coloured by how serious they are: red when a quarter of the devices or more are affected, amber below that, green at zero. Before, every non-zero tile was amber. Long titles wrap instead of being cut (*Outdated software*).
- **Patch policies -> Policy status**: the verdict, configuration and reasons ("Why") sit under the policy name, so rows are short and the reasons read as sentences. The verdict totals are coloured.
- **Tables**: sortable column headers look like the others (same capitals); the sort arrow is grey until the column is sorted.
- **Menu**: regrouped into *Overview*, *Devices & inventory*, *Patching & software*, *Changes in VSA X* and *Administration*, and every group is open by default (a group you fold stays folded). The customer selector is wider so long names are not cut.

## APR-01 - 2026-12-03 - Approve before pushing ring or group changes

- **Custom fields (Rings by name, Device assignments, Placeholder)** and **Group moves (Move a list, Match by name)**: nothing is sent to VSA X until an administrator presses **Approve**. Approve then offers three choices: **Apply** (send the change now through the API), **Download python script** (a stand-alone script with exactly the devices to change, to run from a workstation the firewall allows; nothing is sent from the portal) or **Discard** (custom field job cancelled; group move list cleared). This replaces the *I confirm* tick box and the *Apply changes* / *Move N devices* buttons.
- The custom field script can now be downloaded from a previewed job, before it is applied. It lists only devices the preview marks *Assign* or *Update* and still included; *Already correct*, *Blocked* and *Requires review* devices are never in a script (after a run, too). Downloading is audited (`custom_field.script_exported`) and leaves the job open. The token is never written into the script.

## LCY-02 - 2026-12-02 - Lifecycle: device counts open their devices

- **Lifecycle**: the **Devices** / **Installations** number of each release row is now a link that lists exactly the devices of that release (before, only the four status tiles opened a list). The list scrolls into view. API: `GET /customers/{id}/lifecycle/devices/?group=<key>`; summary groups carry `key`.

## FIX - 2026-12-02 - Broken characters on the Custom fields page

- **Custom fields** showed `â€¦` instead of `…` (for example *Choose a text field…*), `Â·` instead of `·`, and similar, in 15 places. The page file had been re-saved with the wrong encoding in CFA-14; the characters are restored. A frontend test now fails if any source file contains such double-encoded characters.

## NPS-04 - 2026-12-02 - Match by name and Rings by name compare the whole name

- **Group moves -> Match by name** and **Custom fields -> Rings by name** now compare each line's **whole name, to the last letter** (case and domain ignored). A line selects only the device with exactly that name; devices that merely start the same way (`INSRASPROU1` for the line `insrasprou`, `MCWDCAL2CKALB012` for `MCWDCAL2CKALB01`) are no longer listed or ticked. A device VSA X stores cut to the Windows limit of 15 characters still matches its full name.
- *Characters to compare* is removed from both pages. The API still accepts `prefix_length` (group moves use it to select Match by name) but ignores the number; Rings by name answers `match: "whole_name"`. The move script re-checks the ticked devices by whole name.

## PPS-01 / VER-01 - 2026-12-02 - Patch policy status and installed VSA X version

- **Patch policies -> Policy status** (new first tab): one row per VSA X patch policy, plus *No policy*, *No Patch Management entry* and *Not collected*, so every device is counted. Per policy: devices, missing Critical / Important OS updates, up to date, no update data, last update installed, no install in 30 days, offline over 7 days, patch failures in 7 days, devices off the approved baseline and the configuration (schedule, reboot option, rule counts, *changed since previous sync*).
- Each policy gets a verdict with its reasons: **At risk** (a device missing a Critical update, failures on 20% or more of its devices in 7 days, or configuration not collected), **Attention** (any failure, missing Important updates, no install in 30 days, offline over 7 days, configuration changed, devices off baseline), **Healthy**, or **Not enough data** (update data for fewer than half its devices). Worst first.
- Clicking a policy or a count lists the devices behind it (missing updates, last install, last seen, failures, baseline), with links to each device.
- New report **Patch policy status** (CSV, Excel, PDF, schedulable): the policy table, then every device with its policy's verdict.
- The status is derived from data already collected; VSA X has no API for a policy's deployment runs. No new per-device calls.
- **Installed VSA X version**: read with the documented `GET /api/v3/environment` on *Test connection* and once per sync, shown in Administration -> Integrations (*VSA X version*), with *updated from ...* for 14 days after a change (audit event `integration.vsa_version_changed`). Only the version, server type and language are kept; the tenant name and licence counts in the same response are never stored or shown (shared tenant). A failed call never fails the test or the sync.
- API: `GET /customers/{id}/patch-policies/status/`, `GET /customers/{id}/patch-policies/status-devices/?policy=&issue=`; integrations expose `vsa_version`, `vsa_server_type`, `vsa_language`, `vsa_version_checked_at`, `vsa_previous_version`, `vsa_version_changed_at` (read-only). Migration `integrations.0018`.

## CFA-14 - 2026-12-02 - Custom field jobs never stay on "Applying"

- A job no longer stays on **Applying** for good when VSA X cannot be reached (live: DNS for the VSA X host failed inside the write and the task stopped). Nothing was sent, so the job ends as **failed** (`vsa unreachable`) with the remaining devices *Not run*. Any other unexpected error also ends the job (`internal error`); the device being sent then shows *Unknown outcome* and **Retry failed** reads it before sending anything.
- After **3 updates in a row** are answered OK but not applied (a firewall such as the F5 block page), the remaining **updates** are not sent: they show *Skipped - not sent: the previous updates were answered OK but not applied*. First-time assigns still go on. Before, each blocked update cost about 7.5 s of read-backs.
- **Stop job** (replaces *Cancel remaining devices*) ends a queued or running job at once, also when the worker running it has died: devices not started are *Cancelled*, a device being sent shows *Unknown outcome* (Retry failed reads it first). A worker still running the job stops before the next device.
- *Another job for this field is waiting or running* now names that job (field = value, when prepared) and points to **Stop job**.
- **Match by name / Rings by name**: a name shorter than *Characters to compare* is now compared by all its characters (`MCWDCAL2CKALB01` with 20 also finds `MCWDCAL2CKALB012`). Below 5 characters a line still only matches a device with exactly that name.
- **Waiting for you to apply**: each prepared job has a **Discard** button, prepared jobs where no device needs a change are marked *nothing to apply*, and **Discard N with nothing to apply** closes them all at once.

## NPS-01 - 2026-12-01 - Match by name (groups) and Rings by name

- **Group moves -> Match by name**: paste or upload device names and choose the group from the dropdown. Each line lists **every** VSA X device whose name starts with the same first characters (13 by default, 5-63), with its current group and what would happen (move, already in the group, other organisation, not in VSA X). Tick the devices to move; a line matching more than 10 devices starts unticked. The ticked devices are moved (administrators) or suggested (engineers) with the same steps as Move a list, including the stop on "answered OK but did not apply".
- **Custom fields -> Rings by name**: the same list check for a ring custom field (for example *PatchRing*) and a ring chosen from the field's value list. Servers are listed as excluded. **Prepare ring change** creates a normal custom field job for the ticked workstations: preview (Assign / Update / Already correct), apply by an administrator, read back. The job's audit event records `origin: name_prefix`.
- **Download move script (Python)** is available on Match by name too: the script holds only the ticked devices, re-checked on the server with the same rules (name start, onboarding group). API: `list-script` accepts `prefix_length` and `assets`.
- Match by name only moves devices that are **still in an onboarding group** (a group marked *Use as an onboarding group*); others are skipped as "not in an onboarding group (now in ...)". With no onboarding group marked, the page warns and moves nothing. Move a list (exact names) is unchanged.
- Lines shorter than the compared characters only match a device with exactly that name, so a short line cannot select many devices.
- API: `POST /customers/{id}/group-moves/check-prefix/` and `POST /customers/{id}/custom-field-jobs/check-prefix/` (record nothing); job create accepts `origin: "name_prefix"`.

## MOV-05 - 2026-12-01 - firewall support ID in "Answered by"

- When a firewall block page answers a VSA X write (F5 BIG-IP "Request Rejected": "Your support ID is: ..."), the move reason / job note now shows **support ID ...** next to the page title and cookie names. The firewall administrator looks the ID up to see which rule rejected the request. Only the digits are kept, never the rest of the page.

## SYN-02 - 2026-12-01 - edit sync schedules

- **Settings -> Sync schedules**: each schedule now has **Edit** (interval 1-168 hours, enabled on/off) and **Run now** (due at once; the worker starts it within a minute). Before, the page could only enable or disable a schedule.
- Changing the interval moves the next run to the last run plus the new interval (never in the past). A schedule's mapping cannot be changed after it is created.
- API: `POST /sync-schedules/{id}/run-now/` (super admin, audited `sync.schedule_run_now`; refused while the schedule is disabled).

## RPT-02 - 2026-12-01 - customizable reports, Word export, logos

- **Word (.docx)** is a format of every report (editable; same parts as the PDF: cover, introduction, details, sections, tables with a repeated header row).
- **Customize** (Reports -> New report, Patch policies -> Patch report): title, introduction, cover page, logos on/off, report-details page on/off, which parts (sections) and which columns. Saved with "Send this report regularly", so scheduled reports keep them; regenerating a report keeps them too.
- **Branding**: Settings -> Reports -> Report branding (super administrators) sets the company name, logo, accent colour and footer line of PDF and Word reports; each customer's administrators can add the customer's logo (customer page -> Report branding). Logos are PNG/JPEG up to 2 MB, re-encoded to PNG without metadata; SVG and other files are refused.
- Scheduled delivery stays in the portal inbox (DEC-09 unchanged, product owner 2026-12-01).
- Patch status report: the printed limitations now describe the policy-based Pending rule (PRP-02).
- API: `options` on report requests, runs and definitions; `GET/PATCH /report-branding/`, `/report-branding/logo/`, `/customers/{id}/report-logo/`; templates list `sections` and `pdf_columns`. Migration `reporting 0006`. New dependency `python-docx` 1.2.0 (+ `lxml` 6.1.3).

## MOV-04 - 2026-12-01 - group move list: filters; readable "answered by"

- **Group moves -> Move a list**: the checked devices can be filtered by result - All, Will be moved, Skipped, or one skip reason (not in VSA X, already in the group, other organisation, ...) with counts - and searched by name, serial, group or site; **Download shown (CSV)** exports the filtered rows. Replaces the single "Show skipped only" box.
- "Answered by" listed the cookie names as `[, R, E, D, A, C, T, E, D, ]`: the stored answer fingerprint used the key `cookie_names`, which the secret redactor blanks. Renamed to `jar_names` (names only, never values); older records now simply omit the cookies.

## PRP-02 - 2026-11-30 - patch status follows the patch policy

- **Pending** now means: OS updates that the device's VSA X patch policy approves are waiting (the policy's `OsRules` with `Field=SEVERITY` and an `APPROVE...` action; Critical and Important when the policy is unknown). Before, any available update - drivers, optional and feature updates included - or any program the portal catalog considers outdated made a device Pending, so almost every device was Pending.
- Optional OS updates (new column `os_updates_optional`) and outdated third-party programs are still reported, but no longer change the status. Applies to the patch status report, Device scopes and the scope patch status.
- `manage.py patch_status_check --customer CODE [--scope NAME] [--probe-scopes]` explains the counts (why each device has its status, top pending updates and outdated programs, failure patterns) and tests the VSA X scope import.

## SCP-02 - 2026-11-30 - VSA X device scopes imported with their exact devices

- The VSA X API does document scopes (https://api.vsax.net/#scopes): `GET /api/v3/scopes`, `/scopes/{id}` (rules) and `GET /api/v3/devices?scopeId=` ("devices only from the specified Scope"). SCP-01 wrongly assumed there was no API.
- Every sync now reads the VSA X scopes and asks VSA X which of the customer's devices each contains (`scopeId` plus `OrganizationId` filter: nothing of another customer is read). **Device scopes** lists them with a **VSA X** badge, their VSA X rules and exact members; they are read-only (change them in VSA X). `_Ring0` appears by itself after the next sync.
- Shared tenant: a scope is shown to a customer only when it contains at least one of that customer's devices; rules are shown without other customers' organisation/site/group IDs or custom-field values. Scopes removed in VSA X, or no longer holding any of the customer's devices, disappear on the next sync.
- Patch status, and the Device scope filter on Devices, Patch failures, Patch report and Reports, work the same for VSA X scopes. Portal-defined scopes remain for sets that do not exist in VSA X.
- Cost: one `GET /devices?scopeId=` per scope per sync, at most `SCOPE_MEMBERS_BUDGET` (default 25) per sync, oldest first. Migration `inventory 0019`.

## SCP-01 - 2026-11-30 - device scopes (e.g. _Ring0) with patch status

- **Patching & software -> Device scopes**: re-create a VSA X device scope (VSA X has no API for scopes) with the same sections - **Tags** (any / match all), **System type** (Windows, Windows workstation, Windows server, Linux, Mac), **Name or description contains**, **Custom field rules** (any / match all; approved fields only) and **Context** (sites, agent groups). A live preview shows how many devices match. Scopes update themselves after every sync. Every filled-in section must match (VSA X does not document how sections combine).
- Each scope shows its **patch status** now: devices Failed / Pending / Up to date / Not reported, compliance %, OS updates pending (critical), patch failures, outdated third-party programs and the devices that need attention, with links to the devices, the patch failures and the full patch report filtered by the scope.
- **Device scope** filter on Devices (More filters, saved views, exports, "all matching" jobs), Patch policies -> Patch failures (list, charts, export, saved views), Patch report, and Reports (Patch status by device, Patch failures, device reports).
- Engineers and administrators create and edit scopes; viewers use them. Create / edit / delete are audited.
- API: `/customers/{id}/device-scopes/` (+ `preview/`, `{id}/patch-status/`), `device_scope` filter on assets, patch failures and reports (migration `inventory 0018`).

## PRP-01 - 2026-11-30 - full patch status report per device scope

- **Patch policies -> Patch report**: pick a scope (whole customer, a site, a group; workstations, servers or both) and create **Patch status by device** in Excel, PDF or CSV. **Devices -> Patch report** does the same for whatever the device list is filtered to (any filter or saved view). Also under **Reports** (with site and group pickers) and schedulable with "Send this report regularly".
- One row per device: OS updates installed (and the latest install date) and pending (Critical / Important), OS and third-party patch failures, outdated third-party software, patch policy and an overall status - **Failed**, **Pending**, **Up to date** or **Not reported** (update data not collected; never counted as up to date).
- The report opens with the scope, a summary by status and totals per site and per group (with a compliance %). Excel adds sheets listing every pending update, installed update and patch failure; PDF adds the failures and uses a compact device table.
- Report infrastructure: report types can add sections (Excel sheets / PDF sections) and offer a curated filter list; Reports page site/group filters are chosen from lists for every device-scoped report; PDF column headers wrap at word boundaries.

## PFL-01 - 2026-11-30 - patch failures (OS and third-party): status, charts, search, reports

- **Patch policies -> Patch failures** tab: OS and third-party patch failures reported by VSA X notifications (the vendor confirmed patch failure alerts are notifications). Shows totals, devices affected, OS vs third-party, notification coverage, a failures-per-day chart, affected devices by patch policy, the devices with the most failures and the most common failure messages; a searchable list (type, period, message text, patch policy) with export, saved views and quick-view chips, and a link to the same devices in Devices.
- **Devices -> More filters -> Patch failures** (any / OS / third-party / none), combinable with every other filter and saved views.
- **Reports -> Patch failures (OS and third-party)**: CSV/Excel/PDF, schedulable, with the device's patch policy.
- The portal keeps reading notifications **per device** (`/api/v3/devices/{id}/notifications`) - the same records as `/api/v3/notifications`, which stays unused because it cannot be limited to one organisation on a shared tenant. A notification is a patch failure when its (redacted) text names a patch/update and a failure; OS when it names a Windows update (KB, cumulative/security/feature update, ...). The exact VSA X wording must be confirmed on the live tenant.
- Charts: end-of-line labels no longer overlap when lines end at the same value.
- API: `/customers/{id}/patch-failures/` (+ `summary/`), `patch_failure` device filter, saved-view type `patch_failures` (migration `reporting 0005`), report type `patch_failures`.

## RET-01 - 2026-11-30 - data retention

- **Settings -> Monitoring & data -> Data retention**: a super admin sets how long old inventory snapshots keep their full per-device detail (default 90 days; 0 = keep everything). A daily job removes the device observations of snapshots older than the window to save space; the snapshot and its summary stay, and the **current** snapshot and any snapshot a report pinned are never touched. History and trends older than the window disappear. "Prune now" runs it on demand.
- Pruned snapshots are excluded from history/trends. Deletion is PROTECT-safe across observations, software, compliance, patch and OS-update rows. New endpoint `/retention/` (super admin, audited); migration `0017`; Celery beat task `prune_old_snapshots`.

## 2026-11-30 - simpler Settings

- Settings grouped into four areas — **Connections & sync**, **Catalogs**, **People & access**, **Monitoring** — instead of one long row of ten tabs. Each area shows its own sub-tabs with a one-line description. Deep links (`?tab=…`) and every panel are unchanged.

## CFV-01 - 2026-11-30 - predefined custom field values (dropdown)

- A super administrator can give a **Text** custom field a list of **allowed values** in **Custom fields -> Field overview** (one per line; empty = free text).
- When a field has allowed values, every value picker (Device assignments, Placeholder for all devices, the device page) shows a **dropdown** of those values instead of a free-text box, so a value such as "Ring 1" cannot be mistyped.
- The server also enforces the list: a job whose value is not one of the allowed values is rejected. Fields without a list keep free text as before.
- Audited with the settings change. Migration `0003_customfielddefinition_allowed_values`.

## 2026-11-30 - exported scripts ignore the machine's proxy

- The apply scripts (custom field CFA-12 and group move MOV-03) now use a `requests` session with `trust_env = False` and no proxies, so they connect straight to the VSA X API host and ignore any HTTP proxy configured on the workstation (system or environment). Helpful when a client-side proxy, not the server, is intercepting the write. TLS stays on; nothing else changes.

## 2026-11-29 - group-move script, quick views, health trends

**MOV-03 - apply a device-list move from an allowlisted workstation.** On **Group moves -> Move a list**, after a check an administrator can **Download move script (Python)** to run the documented `PUT /api/v3/devices/{id}/move` writes from a workstation the proxy/WAF allows (the WAF-blocked case). Same safety as the custom field script: the token is prompted at run time (or from `VSA_TOKEN_ID`/`VSA_TOKEN_SECRET`), never written to the file; TLS on; reads the current group first (idempotent) and reads back to confirm. Needs the move-apply permission; audited.

**Quick views - saved filters as one-click chips.** Saved views now show as a row of **Quick views** chips above the Devices, Software (Installations) and Windows updates (Update records) lists; clicking one applies it, and the active chip is highlighted. Software and Windows-updates lists also gain the full saved-views editor (the backend already supported those view types).

**HLT-TREND - device health over time.** Each history point now carries per-day attention counts for the three dashboard health dimensions (offline/stale, disk critical, antivirus issues). A new **Device health over time** chart on the Device health page plots them (30 days / 90 days / 1 year). Computed in one scalar pass per generation, capped to the most recent 180 points for very long histories.

## VP-01 - 2026-11-29 - visual polish (Gentelella-inspired)

- Collapsible **icon-rail sidebar**: a Collapse/Expand control shrinks the menu to a 64px icon rail with hover tooltips; the choice is remembered per browser. The active page keeps its accent bar and highlight.
- **⌘K / Ctrl-K** jumps to the device search, with a small ⌘K hint shown in the field.
- **Cards** gain a faint layered shadow (hairline border + soft drop) so panels read as gently raised.
- **KPI tiles** get tinted icon squares (sky for neutral, amber when attention is needed).
- **Table headers** are now uppercase, tracked and muted on a faint header row.
- **Segmented control** for the dashboard History range (30 days / 90 days / 1 year).
- Accent stays sky blue; no structural or data changes.

## CFA-12 - 2026-11-27 - export a script to apply custom field writes from an allowlisted workstation

- When a custom field job has devices VSA X did not apply (a proxy/WAF answering OK), an administrator can **Download apply script (Python)** from the job. The script applies the remaining writes with the documented VSA X API (`assign` / `updateAssigned`), reads each device's value first (idempotent, safe to re-run) and reads it back to confirm.
- Run it from a workstation the proxy/WAF allows. It is not a firewall bypass: it makes the authorized call from a permitted host.
- The API token is never written into the file - the script reads `VSA_TOKEN_ID` / `VSA_TOKEN_SECRET` from the environment and refuses to run without them; TLS verification is always on; only the documented endpoints are used.
- New endpoint `GET /customers/{id}/custom-field-jobs/{job}/script/` (apply permission; audited as `custom_field.script_exported` with a device count, no values).

## DIAG-01 - 2026-11-27 - identify a WAF or proxy that answers a VSA X write

- When VSA X answers 2xx to a group move or custom field update but the change is not applied, the portal now keeps a safe *fingerprint* of who answered - the HTML `<title>` (block pages say "Request Rejected", "Access Denied", a support ID), named proxy/CDN/WAF headers (`Server`, `Via`, `CF-Ray`, `X-Iinfo`, `X-Sucuri-ID`, ...) and the *names* of cookies the answer sets (F5 `TS...`, Imperva `incap_ses...`). Never the body, header values beyond 120 chars, or cookie values.
- Shown in the job item note ("Answered by: page title \"Request Rejected\"; Server: BigIP") and on a blocked move's reason line, and logged (`custom_field_write_not_confirmed`, `group_move_answer_not_json`) with `answered_by`. This tells an API answer apart from a WAF/proxy page without reading response bodies.
- Worker logging fixed: `CELERY_WORKER_HIJACK_ROOT_LOGGER = False` so the worker keeps the portal's JSON format (structured fields and redaction) instead of Celery's plain format.

## MOV-02 - 2026-11-27 - move a list of devices to a group

- **Group moves → Move a list**: paste device names, serials or VSA device IDs, or upload TXT/CSV/XLSX; choose the destination group; **Check list** shows per line *move* or *skipped* (not in VSA X / not onboarded, already in the group, another organisation, several matches, listed twice, invalid, inventory out of date). Servers may be moved too.
- Administrators move the listed devices one by one with the existing one-step move (same checks, audit events and read-back; stops at the first *accepted, not applied*; can be stopped). Engineers, or when moving is off, record suggestions with a reason.
- API: `GET /customers/{id}/group-moves/destinations/`, `POST /customers/{id}/group-moves/check-list/` (JSON `text` + `target_group`, or multipart `file` + `target_group`; propose permission; records and sends nothing).
- Device matching shared with custom field lists (`customfields.matching.match(..., workstations_only=False)`).
- A move that VSA X answered OK but did not apply now shows the shape of VSA X's answer (HTTP status, content type, size, documented API answer or not; never the body), from the audit event, so a proxy or login page can be told apart from the API without server logs (`execution.answer`).

## UX-11 - 2026-11-26 - app frame redesign

- One-row top bar: customer selector, *Find a device*, alerts, initials and role, sign-out icon button (accessible name "Sign out"). The breadcrumb / scope strip is gone; every page title shows its menu section above it (from the same navigation definition, `src/app/nav.tsx`).
- Sidebar: icons for every page, quieter group headings, accent bar on the current page.
- Data sources: a single line on every page (green up to date, amber *stale*, sync in progress, fixture marker) unless a sync failed or paused, quarantined records, a stuck queue or a missing dataset; then the full card with the reason, as before.
- Device detail: health dimensions as coloured states (good / warning / bad; unknown and not collected stay neutral).
- Content width capped at 1600 px on very wide screens.

## FLT-01 - 2026-11-26 - more device filters

- **Devices → More filters** and **Custom fields → Device assignments → More filters**: role (workstations / servers, SRV-01 rule with manual marking), manufacturer, model contains, OS version, agent version, domain, VSA tag; program name contains + installed / not installed; outdated software; missing OS updates (Critical, Important, any, none); patch policy (name, none / not reported, not collected); up to three custom field rules, all of which must match.
- Every filter works for the list, *Use all devices matching these filters*, **Export inventory** and saved views. Devices whose software or updates were not collected are never counted as "not installed", "nothing outdated" or "none missing".
- API: new `/customers/{id}/assets/` parameters `role`, `manufacturer`, `model`, `os_version`, `agent_version`, `domain`, `tag`, `software`, `software_presence`, `software_outdated`, `missing_updates`, `patch_policy`, `custom_field_2`/`_3` (+ state/value); `assets/facets/` lists manufacturer, model, OS and agent versions, domains, tags and patch policies.

## CFA-10 - 2026-11-25 - placeholder custom field values and custom field filter

- **Custom fields → Placeholder for all devices**: put a value such as *TBD* on every workstation that has no value for a text field (optionally one site or group). Devices that already have a value (on the device or inherited) are skipped and never changed; a value set after the preview is detected just before the write and left alone. Same preview, confirmation, read-back and audit as other jobs (`only_if_empty` on the job and in the `custom_field.job_created` audit event).
- Filling an empty device-level value no longer asks to confirm an overwrite.
- **Filter by custom field** (Devices → More filters, Device assignments, inventory export, saved views): *is empty*, *is empty or…*, *is…*, *has a value other than…*, *has any value*, *was not read*. Uses values collected by the latest sync for approved names; devices not read are never reported as empty. API: `custom_field`, `custom_field_state`, `custom_field_value` on `/customers/{id}/assets/`.
- Devices a custom field job wrote to are re-read on the next sync.
- When **Apply changes** is unavailable the job says why: nothing to change (with the reasons devices are left unchanged, e.g. a value inherited from the organisation, site or group), writes off, or the confirmation not ticked. API: `counts.not_changed`.
- Fixture-tested only; live VSA X custom field writes are still unvalidated on the tenant.

## UX-10 - 2026-11-25 - dashboard redesign

- Customer dashboard fits one screen: the customer, your role and **Monthly scorecard (PDF)** in the header; a one-line data-freshness bar (the full sources panel appears only when something is wrong); six compact figures (devices, offline/stale, disk critical, antivirus, critical updates, outdated software) each with its share of devices; four equal panels (Patching, Compliance, Servers, Network) with an **Open →** link; history beside recent reports. Every figure appears once (the separate device-health, data-sources and customer cards are gone).
- History with only one day of data shows the values in one line instead of an empty chart; the table view stays.
- The customer's **Summary** tab uses the same blocks; long **Details from VSA** lists fold after six sites/groups.
- No customer selected / **All customers**: totals strip (customers, devices, needing attention, out-of-date data) and highlighted attention figures.
- **Device health**: each card has a distribution bar and an attention count; categories with no devices fold away (one click shows them); device rows are one line; the *By group* heading is no longer clipped.

## PERF-03 - 2026-11-25 - faster dashboard and fewer database queries per sync

- All-customers overview (dashboard): each customer's row is cached and reused until that customer's data changes (new sync, software evaluation, compliance baseline, approved thresholds, name/status), at most 10 minutes; the *stale* flag is always computed fresh. Second load: less than half the queries.
- Sync: Windows updates are resolved once per device in bulk (was one lookup per update), and installed updates and patch policies of skipped devices are carried forward in bulk. Measured on a synthetic 1,000-device customer: first sync 40,368 → 20,261 queries, a sync with nothing due 18,150 → 11,166.

## UX-09 - 2026-11-24 - one authorization everywhere for administrators

- Product owner: no multiple authorizations. With `REQUIRE_SECOND_APPROVER` off (the default), what an administrator saves takes effect at once and both steps are audited (proposed + approved, `self_approved`): expected subnets, health thresholds (previous ones superseded), patch policy expectations, approved custom field names, software lifecycle entries, catalog imports and aliases, and source mappings added by a super admin (a customer admin's mapping still waits for a super admin). Buttons say **Add / Save** instead of **Propose**; `/auth/me` returns `one_step_approval`. With `REQUIRE_SECOND_APPROVER=true` everything waits for a different administrator as before.
- Custom fields: an administrator's **Apply changes** also approves a job above the approval threshold (audited `self_approved`); jobs already waiting can be applied by the same administrator.

## PERF-02 - 2026-11-24 - fix: skipped devices kept no notifications or custom fields

- Regression from PERF-01 (found by the browser tests): devices skipped because their details were recent lost their notifications and approved custom-field values in the new sync. They are now copied forward like installed updates and policies (status *carried forward*, original collection time kept); notifications outside the 14-day window and custom fields whose name is no longer approved are not copied. Migration `inventory.0017` (status choice only). Device pages show *from an earlier sync*.

## UX-08 - 2026-11-24 - group moves in one step for administrators

- Product owner: no multiple authorizations. An administrator moves a device with one confirmation: device page **Operations → Move in VSA X… → Move now**, or an onboarding destination's **Move N devices now**. The portal records, approves, sends and reads back in one call (`POST /api/v1/customers/{id}/group-moves/move-now/`, administrators only; refused without recording anything when moving is off or a second approver is required). Every step stays in the audit log.
- Engineers **Suggest move**; administrators act on suggestions with **Move in VSA X (N)** / **Reject (N)** (the review note is optional). An engineer's open suggestion for the same device and destination is reused; a different one is closed as superseded.
- Menu entry renamed **Group moves**; move options and the onboarding plan return `move_now_allowed` and `execution_unavailable_reason`.

## OPS-08 - 2026-11-23 - "VSA X answered OK but did not apply the move"

- Live tenant: `PUT /devices/{id}/move` answers HTTP 200 without the documented JSON and the device stays in its group (read-back: still in the source group). Such a move is now **Not moved** with `accepted_not_applied` and the likely causes (API token without permission to move devices, or a proxy/firewall answering instead of the API), instead of *Not confirmed yet*. It can be sent again once the cause is fixed.
- Bulk **Approve and move** stops after the first such answer instead of sending every selected move.
- The audit event of each attempt records the answer's shape (`documented_answer`, content type, length; never the body), and the recorded HTTP status is the real one.

## OPS-07 - 2026-11-23 - group moves confirmed on the live tenant's answer

- Fix (live tenant): VSA X answers a move with HTTP 200 but not the documented JSON body, so every accepted move showed *Outcome unknown*. A 2xx now counts as accepted whatever the body; the portal reads the device back straight away and shows **Moved in VSA X** or **Not confirmed yet**. The answer's content type and length (never the body) are logged as `group_move_answer_not_json`.
- New view **Sent, not confirmed** (`view=to_verify`) and bulk **Verify in VSA X (N)** to resolve many moves at once (read-back only, nothing is sent again).

## OPS-06 - 2026-11-23 - group moves: "nothing was sent" instead of "outcome unknown"

- Fix (live incident): when the portal server could not look up the VSA X host before sending, the move was recorded as *Outcome unknown* and could not be sent again. A failure before sending (DNS or egress check) now says **Nothing was sent** with the reason, keeps the move approved and records `group_move.execute_not_sent`.
- A move that **Verify in VSA X** shows is still in its old group can be sent again (audited `retry_of` on `group_move.execute_started`); it also appears under *Approved, not moved yet* and in **Approve and move (N)**. Moves VSA X refused still need a new proposal.
- Group move approvals explain the outcome in plain words (timeout, unreadable answer, HTTP status, refused).

## PERF-01 - 2026-11-23 - faster syncs: details only when needed

- Each sync still reads the whole device list, but per-device detail calls (installed updates, applied policies, notifications, custom fields) are made only for devices that need them: new devices, a **Refresh details now** request, or details older than 24 hours (updates, notifications) / 7 days (policies, custom fields) for devices seen online since. Offline devices wait, at most 7 days. Skipped devices keep their last values (carried forward). Intervals: `DETAIL_REFRESH_HOURS_*`, `DETAIL_REFRESH_MAX_HOURS`.
- Default pace raised from 0.5 to 5 VSA X calls per second. **Migration `integrations.0016`** raises integrations still on 0.5 to 5 and records `integration.pace_raised` in the audit log; other values are kept.
- Device page: **Refresh details now** (`POST /api/v1/assets/{id}/refresh-details/`, sync permission on the device's customer, audited `asset.details_refresh_requested`); starts the customer's sync. Migration `inventory.0016` adds `Asset.details_refresh_requested_at`.
- A customer's sync waiting for another customer's run on the same integration retries after 15 seconds instead of 60 (`SYNC_BUSY_RETRY_SECONDS`).

## OPS-05 - 2026-11-23 - updates no longer stop at "waiting for the portal to become ready"

- Fix: after an update recreated the backend container, the proxy kept the backend's old IP address and every request failed with 502 (`connect() failed (111: Connection refused)`), so `install.sh` gave up after 5 minutes. The proxy now re-resolves `backend` through Docker's DNS (`resolver 127.0.0.11 valid=10s`), and `install.sh` restarts the proxy after starting the stack. **Existing stuck install:** `sudo docker compose -f compose.prod.yml --env-file .env.prod restart proxy`.

## UX-07 - 2026-11-23 - switch group moves on in the portal

- `VSA_GROUP_MOVE_EXECUTION_ENABLED` now defaults to `true` and is only a server-wide emergency stop; moves are switched on per integration in Settings → Integrations → Edit (still off until a super admin ticks it), as for custom field writes. **Existing installs:** an `.env.prod` created from the old example still contains `VSA_GROUP_MOVE_EXECUTION_ENABLED=false`; change it to `true` (or remove the line) and redeploy.
- Group move approvals show the exact reason moving is unavailable (server stop with the variable and file to change, integration switch or missing token). API: proposals include `execution_unavailable_reason`.

## UX-06 - 2026-11-22 - approve all suggested moves as a single administrator

- Fix: moves proposed by an administrator stayed pending because the requester could never approve them, even with single-administrator approvals. Group moves now follow `REQUIRE_SECOND_APPROVER` like every other approval: off (default) lets an administrator approve and move their own proposals; on requires a different administrator. Audit: `group_move.approved` records `self_approved`, `group_move.execute_started` records `by_requester`. Migration `inventory.0015` removes the database constraint that forbade requester = reviewer.
- Group move proposals opens on **Waiting for decision** (also *Approved, not moved yet* and *All proposals*), 200 per page; the header checkbox selects all for **Approve and move (N)**. When moving is not switched on for the integration, the page says that approving only records the decision.
- API: proposals include `self_approval_allowed`; the list accepts `view=waiting|to_move`.

## UX-05 - 2026-11-22 - shorter menu

- The side menu shows 6 entries instead of about 20: *Daily work* (Dashboard, Devices, Device health, Reports) and *Changes in VSA X* (Custom fields, Group move approvals). *Patching & software*, *Inventory & network* and *Administration* are folded groups; the one containing the current page opens by itself, opened groups are remembered per browser, and **Find a page** searches and opens every group. All page URLs are unchanged.

## UX-04 - 2026-11-20 - find a device and check a customer's health faster

- Header **Find a device** works on every screen size and without choosing a customer first: as you type (2+ characters) it lists up to 10 matches by hostname, serial or VSA device ID from every customer you may read; choosing one selects its customer and opens the device.
- API: `GET /api/v1/assets/lookup/?q=` (current published inventory of approved mappings only, scoped to customers with `customer.read`; revoked mappings hide data).
- Dashboard: with no customer selected it shows **Your customers** (the all-customers health table; a click opens that customer's dashboard). With a customer selected it shows the full customer summary under the tiles (compliance, patching, servers, network, VSA details, recent reports, scorecard).
- The monthly scorecard offers its download in place when ready.

## UX-03 - 2026-11-20 - fewer clicks for reports

- New report and Custom report: after **Generate**, the page waits for the file and shows **Download** right there (History still lists every run).
- **Send this report regularly** on both forms: name, frequency, day, time (browser time zone) and recipients; saves the definition and the schedule in one step, or *Save without schedule*. Replaces the browser prompt of *Save as definition* / *Save for reuse*. Same APIs and authorisation checks.

## UX-02 - 2026-11-20 - fewer clicks for group moves

- Onboarding destinations: tick devices and **Propose moving N devices** (one normal proposal per device, prefilled reason).
- Group move proposals: select several and **Approve and move (N)**, **Approve only** or **Reject** with one reason; the requester's own, expired and decided proposals are skipped; results per device.
- Single proposal: **Approve and move in VSA X** reviews and executes in one step (the requester still cannot approve or execute; every server check is unchanged and each move is still sent once).
- API: proposals include `execution_available`; destination plan entries include the group `id`.

## UX-01 - 2026-11-19 - fewer clicks for custom field changes

- The preview starts by itself when no line needs a device choice.
- One confirmation checkbox replaces the separate overwrite checkbox (it states how many devices are overwritten; the API still requires `acknowledge_overwrite`).
- An out-of-date preview is refreshed automatically when the job is opened.
- Administrators see a *Waiting for you to apply* list at the top of the Custom fields page (prepared jobs and jobs waiting for a second approval), so they no longer search the history.
- API: jobs include `preview_expires_at`; `?state=` accepts several comma-separated states.

## CFA-11 - 2026-11-18 - one VSA X token is enough

- Group moves and custom field changes now use the integration's API token; a separate write token is optional (Settings → Integrations → Edit → *Separate write token*, or `env:VSA_WRITE_*`) and is used instead when set. The rule that the write token must differ from the read token is removed. Availability message is now "No VSA X API token is configured for this integration." when neither exists.

## CFA-10 - 2026-11-18 - custom field writes set up in the portal; only administrators apply

- **Settings → Integrations → Edit** (super admin) now has *Write token* (a separate VSA X API token entered in the portal, Fernet-encrypted, bound to the integration and the purpose "write", never shown again, refused if it is the read token, cleared when the base URL changes; audited `integration.write_credential_set|cleared`) and *Validate on a test workstation* (writes one value to one confirmed test device, reads it back, records the route; same logic as `manage.py vsa_custom_field_validate`, which now also accepts a hostname). New endpoints `POST|DELETE /integrations/{id}/write-credential/`, `POST /integrations/{id}/validate-custom-field-route/`; migration `integrations.0015`. Group moves use the portal write token too.
- `VSA_CUSTOM_FIELD_WRITES_ENABLED` now defaults to **true** and is only a server emergency stop; nothing is written until the portal setup (token, validation, switch, editable fields) is complete.
- **Only administrators apply**: confirming and retrying a custom field job needs `customer.custom_field.approve` (customer administrators, super admins). Engineers still read fields, prepare, import and preview; the job panel tells them an administrator applies it.

## FIX-COMPOSE - 2026-11-18 - write switches and write token reach the containers

- `compose.prod.yml` passed only a fixed list of settings into backend/worker/beat, so `VSA_GROUP_MOVE_EXECUTION_ENABLED`, `VSA_CUSTOM_FIELD_WRITES_ENABLED`, `VSA_APP_CATALOG_AUTO_UPDATE` and any `VSA_WRITE_*` token set in `.env.prod` never took effect. They are now passed through (writes still default to off), and the write token is a Docker secret file `secrets/vsa_write_token` (`VSA_WRITE_TOKEN_FILE`), created empty by `prepare-secrets.sh`; reference it as `env:VSA_WRITE_TOKEN`.

## CFA - 2026-11-18 - VSA X custom field assignment

- **VSA operations → Custom fields** (new): assign or update existing VSA X custom fields (e.g. *PatchRing*) on workstations. Tabs: *Device assignments* (filters, selection across pages, all matching devices as a fixed list), *Import list* (paste, or TXT/CSV/XLSX with column mapping and optional per-device values), *Assignment history*, *Field overview*. Device page: new *Custom fields* tab. Both input methods use one engine.
- Flow: exact matching (device ID → serial → FQDN → hostname; not found / multiple / duplicate / invalid / other customer / not a workstation), live **preview** (device-level vs inherited value via the documented `/customfields/{id}/usage`), explicit **confirmation** (overwrites acknowledged), optional second approval, **execution** in Celery one device at a time (re-read before each write, committed *sending* first, never resent, 429 backoff), **read-back verification** with bounded retries, per-device results, cancellation, resume after a worker stop, CSV/XLSX report (Summary, Successful, Skipped, Failed, Not found, Ambiguous; formula-neutralised), retry of failed devices.
- **Second gated vendor write (ADR-031)**: documented `POST …/assign` and `PUT …/updateAssigned` only, `ContextType: Device`; unassign never called. Off unless `VSA_CUSTOM_FIELD_WRITES_ENABLED`, the integration switch, a route confirmed on a test workstation (`manage.py vsa_custom_field_validate` - the documentation gives `/api/v3/customfields/…` and `/api/v3/automation/customfields/…`) and the separate `VSA_WRITE_*` token. Super admins choose editable fields; credential-like, read-only, expired and non-device fields can never be edited.
- RBAC (existing roles): view = customer.read; assign/import = engineers and above (`customer.custom_field.assign`, max 10 devices per job); bulk = customer administrators (`customer.custom_field.bulk_assign`); approve = customer administrators, not the requester (`customer.custom_field.approve`); field settings = super admin. New migrations `integrations.0014`, `customfields.0001`.
- Verified: 17 backend tests (discovery/eligibility, assign/update/skip with read-back, overwrite acknowledgement, matching classes, ambiguity, XLSX/CSV/TXT import incl. formula and macro refusal, gates, routes/body, 429/400/timeout, concurrent change and interrupted run never resent, cancel/duplicate delivery/retry, bulk limit/approval/tenant isolation, report sheets and neutralisation, typed values, device page, select-all), 4 frontend tests, a browser scenario and the accessibility sweep. **Fixture only - no live VSA X call was made; the route, Boolean/Date value formats and inheritance behaviour must be confirmed with `vsa_custom_field_validate` on a test workstation.**

## CAT-03 - 2026-11-17 - more catalog programs matched; coverage shown

- Operator report: only 33 rows appeared although the catalog lists many more. Two causes: (1) name matching ignores versions and words in brackets, so catalog lines such as *.NET Desktop Runtime 5.0 ... 10.0*, *ASP.NET Core Runtime*, *.NET SDK*, *PowerShell 7.4/7.5* and *Microsoft Teams / Teams (work or school)* collapsed into one name with several versions and were all skipped - 127 of the 303 live entries; (2) catalog programs not installed on any device are left out by design, and the screen did not say so.
- Lines sharing a base name are now separated by **version series** (installed version or the version in the installed name must start with the series, e.g. 8.0.11 → *8.0*) or by **edition in brackets** (exact name). An installed name that would fit two lines is refused rather than matched to both. Still not automatic, with the reason shown: 32/64-bit lines with different versions (VSA X does not report architecture) and Office update channels (VSA X does not report the channel).
- Settings → Software catalog shows the coverage of the last check: catalog programs, how many are installed and used, how many are not on any device (list), and which could not be used automatically (list with reasons).
- Verified: 2 new backend tests (series and edition splitting, unresolvable cases), updated frontend test; simulated against the live page (303 entries): ASP.NET 6.0/8.0, PowerShell 7.4 and both Teams editions now match separately. Not yet run against the operator's installed software.

## CAT-02 - 2026-11-17 - the VSA application catalog updates automatically

- Product owner: the catalog import must be automatic. A daily worker job (`apps.software.tasks.update_vsa_catalog`, beat `vsa-application-catalog`) reads the public [VSA 10 application catalog](https://help.vsa10.kaseya.com/help/Content/1-Modules/patch-management/application-catalog.htm) page (fixed URL; HTTPS, verified TLS, no redirects, 5 MB cap, public destination only, no credentials), parses its table and matches it to installed programs exactly like the paste import.
- **Applied automatically:** a higher version for a product that already has an approved reference and no warning - published as an approved import by the inactive "VSA catalog (automatic)" account, audited (`catalog.vsa_auto_update`), compliance re-evaluated (ADR-030). **Waits for approval:** new products, lower versions, version-format warnings (one pending import, replaced by the next check rather than duplicated) and new installed-name aliases (proposed).
- New `software.0006` (`VsaCatalogCheck`: when, trigger, outcome, error, catalog "Last updated" date, counts). `GET/POST /api/v1/catalog/imports/vsa-catalog-status/` (system admins): last checks / check now. Settings → Software catalog shows the status and **Check now**; pasting stays available as a fallback.
- `VSA_APP_CATALOG_AUTO_UPDATE` (default true). **Operator action:** allow outbound HTTPS from the worker to `help.vsa10.kaseya.com`, then approve the first pending import once.
- Verified: 9 new backend tests (auto-apply only after one human approval, decreases/warnings wait, supersede, proposed aliases, HTTP/format failures recorded, private destination refused, switch off, admin-only status), 1 new frontend test; the parser was run against the live public page on 2026-11-17 (303 programs, 17 discontinued skipped, "Last updated" read).

## CAT-01 - 2026-11-17 - reference versions from the VSA application catalog

- Operator request: use the VSA software catalog to judge installed versions. The [VSA 10 application catalog](https://help.vsa10.kaseya.com/help/Content/1-Modules/patch-management/application-catalog.htm) lists, per program, vendor, tier and the version VSA's 3rd-Party Patching deploys. The VSA X API documents no endpoint for it (checked api.vsax.net), so it is pasted, not fetched.
- **Settings → Software catalog → Import from the VSA application catalog:** paste the copied table (tab-separated, CSV or pipe table) → `POST /api/v1/catalog/imports/from-vsa-catalog/` (system administrators, dry run) matches catalog names to installed programs across current snapshots after removing editions/architecture markers, builds one import row per installed program (architecture "any", exact aliases for the installed names, evidence = catalog page, new source type `vsa_application_catalog`) and shows installed versions with older/newer counts. Skipped: discontinued entries, non-numeric versions, programs whose 32/64-bit catalog versions differ; unchanged references are left out. Submission and approval use the existing catalog import (different reviewer, immutable revisions, compliance re-evaluation). The JSON form is kept under *advanced*.
- Software page hint now points to this import.
- Verified: 9 backend tests (name matching, parsing, end-to-end import → approval → Chrome outdated count, version-format warning, admin-only), 1 frontend test; browser catalog scenario updated. Catalog sample read from the public page on 2026-11-17; not validated against the live tenant's installed software.

## P5-06 - 2026-11-16 - performance at 100k devices with related data

- `benchmark_inventory --related` now also generates installed software, OS update rows, patch status, applied patch policy and a server population (100k devices → 2.3 M observation rows) and measures the Servers page, patch-policy, software and OS-update summaries, the scorecard and large report exports (`--skip-reports` for API paths only). Development-only, `bench_*` databases only, as before.
- Faster at 100k devices (same results): **Servers & owners** list 49.6 s → 1.9 s (database pre-filter, needed columns only, lifecycle check for servers only); **patch-policy summary** 39.5 s → 4.0 s (value rows instead of full objects); **monthly scorecard** 141 s → 14 s (third-party exposure evaluates only outdated installations for the scorecard, cached name normalisation and memoised rule coverage); server-owner report 26 s → 2.5 s. Second pass: lifecycle verdicts cached per OS name/version, value rows for servers, one aggregate query for OS-update severity counts - Servers "all devices" ~6 s, scorecard ~10.5 s.
- Verified: new equivalence test (outdated-only third-party totals equal the full evaluation); backend suite passed. Measurements, proposed SLOs and limits: `CODEX_PERFORMANCE.md`. Synthetic fixture on a workstation; not a concurrency or target-host result.

## SRV-02 - 2026-11-16 - server owner follow-ups

- **Monthly report per owner:** on **Servers & owners → Owner groups**, *Schedule monthly* creates a "Server patching - <group>" PDF definition and a monthly schedule (day 1, 07:00 in the user's time zone, in-portal delivery, DEC-09); groups already scheduled show "Monthly on day N". Uses the existing definitions/schedules API, so the owner group is validated against the customer and changes/stops happen under Reports → Definitions & schedules.
- **Reports page:** the *Server owner group* filter is a pick-list (all owners, servers without an owner, each group) instead of a raw ID; "Only servers needing attention" label.
- **Customer summary:** new *Servers* card (servers, needing patching or an upgrade, without an owner) linking to the filtered Servers page.
- **Monthly scorecard:** new *Servers* section - servers needing patching or an upgrade (with counts of Critical updates, out-of-support OS and no patch policy in the notes) and servers without an owner. Shared `servers.status.summary()` also feeds the Servers page totals (adds `no_policy`).
- E2E: the sync scenario's waits were raised (60 s / 150 s test) because a demo sync now also collects automation, scopes and global rules (~500 fixture calls, ~20 s inline under eager Celery).
- Verified: 2 new backend tests (scorecard and summary figures; owner report definition + monthly schedule, foreign owner group refused), backend suite 721 passed, 113 frontend tests (new: monthly scheduling per owner), browser suite 51/51 on a fresh database. Fixture data only.

## P5-07 - 2026-11-16 - focused security review of recent features

- Fixed (low): VSA connector credential references could name any server environment variable (e.g. `env:DJANGO_SECRET_KEY`), which would have been sent to the VSA host as credentials. The API now accepts only `env:VSA_|ITGLUE_|AUTOTASK_<NAME>` (or a not-yet-resolvable `vault:` reference) for read tokens (never `VSA_WRITE_*`) and `env:VSA_WRITE_<NAME>` for the write token, and resolution refuses other names. **Operator action:** rename a server credential variable that does not start with `VSA_`; portal-entered credentials are unaffected.
- Renamed `move_execution.execute` to `execute_move` (semgrep raw-SQL false positive that would fail the CI security job).
- Reviewed with no further findings: tenant isolation of all new routes (resolver-driven IDOR sweep), group-move execution gates, secrets/logging, frontend sinks. Scans clean: pip-audit, bandit, npm audit, semgrep (CI rule packs), git-history pattern scan. Details: `CODEX_SECURITY_REVIEW.md`.

## FIX-BADRESP - 2026-11-16 - a non-JSON answer from VSA X no longer fails the whole sync

- Operator report: "1 sync(s) in the last 24 h: bad_response". A 2xx answer that is not JSON (empty body, HTML from a proxy) raised `bad_response`, which the per-device detail collectors did not catch, contrary to their documented behaviour - so one device's odd answer failed the run.
- Per-device detail calls (installed updates, applied policies, patch policy definitions, notifications, custom fields) now treat it like an unanswered call: that device's section is `failed`, the run continues, and three in a row mark the section incomplete. Core calls (asset pages, sites/groups/devices) still fail the run, as publishing incomplete inventory would be wrong.
- Diagnostics: the connector logs `vendor_bad_response` with the endpoint (identifiers masked), status, content type and size, never the body; the `sync.failed` audit event and **System status** now name the endpoint.
- Verified: 4 new tests; backend suite 718 passed. Fixture only; the live cause is still to be identified from the endpoint shown.

## SRV-01 - 2026-11-16 - servers & owners

- New `servers` app (`servers.0001`), portal-only (nothing read from or written to VSA X beyond the existing snapshot): **owner groups** per customer (name, owner, owner email, notes; unique name; deleting a group unassigns its servers) and a per-device **server marking**. A device is a server when marked, or when its reported OS name contains "Server" unless marked "not a server".
- `GET /customers/{id}/servers/` (customer.read; `scope=all`, `owner_group=<id>|none`, `attention=true`, `search`): per server the owner, available OS updates (Critical/Important/other; "not collected" is never "up to date"), patch policy, outdated programs, OS support (reviewed lifecycle catalog), last seen, and the action needed in words. `POST .../servers/designate/` (customer administrators): bulk mark as server / not a server / use detection, assign or clear owner group, note. `/customers/{id}/server-owner-groups/` CRUD (read: customer.read; change: administrators). Audited; owner contact details are kept out of audit metadata.
- New report type **Server patching by owner** (`server_owner_patching`, CSV/XLSX/PDF): all owners grouped, one owner group, or servers without an owner; optional attention-only; titled with the group name; evaluated when generated and kept with the run.
- **Servers & owners** page (Software & patching): totals, filters, table with selection and bulk actions; **Owner groups** tab with add/edit/delete, *Report (PDF)* per owner, report for all owners / without owner, and *Email owner* (opens the user's own mail program with that owner's servers needing attention; the portal sends no email, DEC-09).
- Verified: 4 backend tests (detection, marking/assignment/permissions/cross-customer refusal/unique names/delete/audit, patching reasons, report per owner incl. title, grouping and foreign-group refusal), backend suite 714 passed, 112 frontend tests, browser suite 50/51 with the sync scenario passing on rerun (it had run alongside the backend suite on the same database server); accessibility covers /servers. Fixture data only.

## VSA5-EXEC - 2026-11-16 - approved group moves executed in VSA X (gated, off by default)

- First and only vendor write (ADR-029): `PUT /api/v3/devices/{id}/move` with `{"GroupId"}` in a separate module (`apps/integrations/vsa/writer.py`); the read client stays GET-only and `/move` is still refused by the read allowlist. Same egress policy (shared `check_egress`), TLS always verified, no redirects, error bodies never read.
- Off unless all three are set: server `VSA_GROUP_MOVE_EXECUTION_ENABLED=true`, the integration's *execute approved moves* switch (super admin, audited, cleared when the base URL changes; `integrations.0013`) and a separate write token referenced as `env:VSA_WRITE_<NAME>` (refused if it is the read token).
- `POST /customers/{id}/group-moves/{id}/execute/` (approve capability; not the requester; approval at most `GROUP_MOVE_EXECUTION_WINDOW_HOURS` old, default 24; device still in its source group; destination active; inventory fresh). The attempt (`GroupMoveExecution`, `inventory.0014`) is committed before sending, so a proposal is sent at most once. No retries: timeout/5xx = *outcome unknown*; 2xx is confirmed by reading the device back (`GET /devices/{id}`, now allowlisted) = *moved* or *not confirmed yet*; 4xx = *not moved*. `POST .../verify/` resolves unknown/unconfirmed by read-back only. Audit: `group_move.execute_started`, `execute_<state>`, `verified`.
- UI: **Group move proposals** shows an *In VSA X* column and, on approved proposals, **Execute move in VSA X…** with a confirmation naming device, source and destination, or the reason execution is unavailable; **Verify in VSA X** for unknown/unconfirmed. Integration edit form: the switch and the write token reference. Fixture integrations use an in-process write transport so demos and tests never touch a network.
- Verified: 9 new backend tests (off by default and nothing sent, integration switch, executed once and confirmed + next sync shows the new group, who may execute incl. cross-customer 404, changed inventory blocks, timeout -> unknown -> verify without resending, accepted-but-unconfirmed -> verify, 4xx -> failed, separate write token rules), full backend suite 710 passed, 110 frontend tests, browser suite 50/51 on a fresh database with the remaining scorecard scenario passing on rerun (its status wait was raised to 30 s because eager Celery renders the PDF inside the request). **Fixture only: no live VSA X write has been made or validated.**

## CF-02 + GR-01 - 2026-11-16 - VSA custom fields on organisation/site/group, scopes and patch global rules

- **CF-02** (`inventory.0013`): during each sync, for customers with at least one approved custom-field name, the portal reads `organizations|sites|groups/{id}/customfields` (max 300 calls per run; one failing scope is skipped and logged) and stores only approved names, per inventory generation. No call is made while nothing is approved. `GET /customers/{id}/scope-custom-fields/` (customer.read; organisation, then sites, then groups, with names resolved from the hierarchy); **Details from VSA** card on the customer page; new custom report source "VSA custom fields (organisation, site, group)" pinned to the report's generations.
- **GR-01** (`automation.0003`): with the automation collection, the portal reads `patchmanagement/globalrules` and `scopes`, `scopes/{id}` and `scopes/{id}/usage` (max 100 scopes; each part optional). Criteria keep type and identifier only; identifiers of custom-field criteria are dropped. **Automation → Catalog** (super admin) lists scopes with criteria, device count and the named tasks/workflows using them ("Not used" flagged), and the OS/software global rules. A global SoftwareRule now counts as third-party coverage ("Global rule") for devices with a patch policy assigned; devices with no or unknown patch state are never marked covered. Configuration only; deployment is not implied.
- New allowlisted GET routes only: `organizations|sites|groups/{id}/customfields`, `patchmanagement/globalrules`, `scopes`, `scopes/{id}`, `scopes/{id}/usage`.
- Verified: 6 new backend tests (no calls without approvals, approved-only storage and credential-like field never stored, cross-customer 404, report source, catalog scopes/rules and super-admin only, custom-field criterion redaction, global-rule coverage only for patch-managed devices), 108 frontend tests at the time. Fixture data only; live fields to confirm with `vsa_probe`.

## AUT-01 + SCR-01 - 2026-11-16 - automation health and script data

- Full VSA X API reference re-read (https://api.vsax.net/); routes, query parameters and documented response fields recorded in `capabilities.json` (docs-verified, not live-tested). Finding: VSA X has no read-only route that lists scheduled *task* executions; workflow executions and per-device script executions are listable.
- **AUT-01** new `automation` app (migrations `automation.0001`): after a successful sync (throttled to every 30 min per integration, never affects the sync) the portal reads workflows, tasks, the script catalog and the last 30 days of workflow executions (failed-step outcome for recent failures; step output items never stored). Executions are attributed to a customer only through their target device. `GET /customers/{id}/automation/` (per-workflow runs/failures/success, failed runs with device and failed step) and `GET /automation/catalog/` (super admin: tasks and workflow definitions). **Automation** page; new alert kind "An automation workflow fails on a device" (`alerts.0002`). A token without automation permission shows "not permitted"; nothing else changes.
- **SCR-01** script collectors (`automation.0002`): a super admin picks a VSA script and the output variable names to keep (credential-like names refused). After each sync, within `SCRIPT_RESULTS_BUDGET` (default 200 device x collector pairs, oldest first, 2 GET calls each) the latest *successful* run per device is read; only allowlisted `VariableOutputs` are stored, free-text Output never. Values appear on the device **Script data** tab, drive the new compliance rule "A value collected by a VSA script matches" (is / is not / contains / at least; `compliance.0002`) and the new custom report source "Script results" (kept with the run for regeneration). Settings → **Script collectors**; demo seed adds a DEMO BitLocker collector.
- New allowlisted GET routes only: automation/workflows, workflows/executions(/{id}), automation/tasks, automation/scripts, scripts/{id}/device/{id}/executions(/{id}). No run/cancel/write route.
- Verified: 7 new backend tests (attribution and scoping, throttling and missing permission, workflow-failure alert, allowlisted variables only, compliance and report integration, customer collector list), full backend suite 695 passed, 107 frontend tests, 51/51 browser scenarios (accessibility covers /automation). Fixture data only; live permission and fields to confirm with `vsa_probe`.

## CRM-05 - 2026-11-15 - all-customers overview

- `GET /customers/overview/`: one row per customer the user may read (super admins: all; members: their own) with devices, offline/not seen, disk critical, antivirus issues, devices with Critical OS updates, devices with outdated software, lowest compliance baseline score, data as-of and stale flag. Figures come from each customer's own read models.
- **All customers** page (Overview): sortable side-by-side table, amber attention values, fresh/out-of-date badges, CSV download (formula-safe) and drill-down to the customer's Summary.
- Verified: 2 backend tests (super admin sees all with matching figures; members see only their customers), IDOR sweep, backend suite 688 passed, 104 frontend tests, 51/51 browser scenarios (accessibility covers /all-customers). Fixture data only.

## OPS-04 - 2026-11-15 - alerts & watchlists

- New `alerts` app (migration `alerts.0001`): per-user watches per customer - new device appears, device not seen for more than N days, system disk becomes critical, a program (name contains) appears, compliance score below a threshold. Evaluated after every successful sync in the worker (best-effort; never affects the published inventory). Only *newly* matching devices raise an alert, one summarised alert per watch per sync; a new or edited watch is primed with the current state, so it never floods. Access is re-checked at evaluation and when listing; users who lost access receive and see nothing. Identical duplicate watches are refused.
- API (own rows only): `/alert-subscriptions/` (create/pause/resume/delete, audited on create) and `/alerts/` (`unread`, `unread-count/`, `{id}/read/`, `read-all/`).
- UI: bell with unread count in the header; **Alerts** page with the alert list (open the related page for that customer, mark read, mark all read) and **My watches**. In-portal only; email remains disabled (DEC-09).
- Verified: 4 backend tests (one alert per sync and only once, forbidden software, scoping/validation/lost access, pause/resume/duplicate), backend suite 686 passed, 103 frontend tests, 51/51 browser scenarios (new watches flow; accessibility now covers /alerts). Fixture data only.

## OPS-03 - 2026-11-15 - cleanup centre

- New **Cleanup** page (VSA operations) and `GET /customers/{id}/cleanup/?days=&category=` (customer.read): duplicate hostnames, serial numbers (case/space-insensitive; placeholder serials such as "To be filled by O.E.M." ignored) and MAC addresses (locally administered/virtual MACs ignored); agents not seen for more than N days (30-365) or never; devices in no group or still in an onboarding group; agent not installed; missing serial. Each finding names the other devices involved. Category chips with counts, findings table, **Download to-do list (CSV)** (formula-safe). Read-only: nothing is changed in VSA X.
- Verified: 2 backend tests (all categories incl. placeholder exclusion and duplicate details; scoping and validation), backend suite 682 passed, 103 frontend tests, 50/50 browser scenarios (accessibility spec now covers /cleanup). Fixture data only.

## CIDR-03 - 2026-11-15 - destination plan and leading-letter naming (operator feedback)

- Naming evidence now compares the **leading letters** of the hostname, so names without separators work (e.g. `DEPARTMENTUSERSX`). A destination "owns" a prefix (3-12 letters) shared by at least half of its devices; a device also matches when its name starts with the first 3+ letters of a group or site name word (e.g. `FIN…` → *Finance*). Generic names (DESKTOP-, LAPTOP-, …) and stopwords give no evidence. Within the naming rank a longer shared prefix ranks first. Network evidence still outranks naming.
- New `GET /customers/{id}/groups/{group}/suggestions/plan/?instance=` groups the onboarding group's devices by their clearly best destination (group + site); evidence ties are listed as *needs a decision*, devices without evidence separately (max 2,000 devices). Hints only; nothing is moved.
- Onboarding group page: **By destination** view (default) with "Move N device(s) to <group> · Site <site>" cards and **Download move list (CSV)** for the administrator who transfers agents in VSA; the per-device view remains.
- Product owner decision: **Entra ID is not required** (DEC-03 closed, ADR-007, VSAP-01/P5-01 updated); local portal accounts are the production sign-in.
- Verified: 4 new backend tests (DEPARTMENTUSERSX prefix, group-name abbreviation, longer prefix wins and plans, scoping/onboarding-only), full backend suite 680 passed, 102 frontend tests, 50/50 browser scenarios. Fixture data only.

## CRM-03 - 2026-11-15 - reproducible live-evaluated reports

- Reports whose figures are evaluated at generation time (custom reports on compliance, third-party patching or subnets, and the customer scorecard) now keep their rows with the run (`reporting.FrozenReportRows`, migration `reporting.0004`, customer-scoped, deleted with the run). Regenerating such a report re-renders the kept figures, following the regeneration chain, instead of re-evaluating against newer data; the file's provenance says "Reproduced from the figures evaluated for run …". New reports still evaluate the current data. Snapshot-table reports are unchanged (they already re-pin their generations).
- Above 50,000 rows nothing is kept and the provenance says so.
- Verified: 2 new backend tests (baseline changed after generation: regeneration identical, fresh report differs; snapshot reports not frozen; scorecard frozen), full backend suite 676 passed, migration check clean, 8 report browser scenarios. Fixture data only.

## CRM-02 - 2026-11-15 - monthly customer scorecard

- New report type `customer_scorecard` (CSV/XLSX/PDF): one row per measure - inventory, health (offline, disk, antivirus, firewall), patching (Critical OS updates, outdated third-party and policy gaps), software (outdated devices, version compliance), lifecycle (end-of-support OS/software), compliance (score per enabled baseline) and network (unapproved subnets, devices outside scope).
- "30 days ago" comes from retained published snapshots (latest on or before 30 days ago, else the oldest in a 45-day window), with the date stated; measures without history show no comparison. Changes are written as words ("up 2", "down 3", "no change") so spreadsheets do not treat them as formulas.
- Customer → Summary: **Monthly scorecard (PDF)** button; recent reports link to their download and refresh while generating. Scheduling uses the existing Definitions & schedules.
- Verified: 3 backend tests (all areas, honest history comparison, scoping/export permission/no filters), full backend suite 674 passed, 101 frontend tests, 50/50 browser scenarios (new scorecard flow). Fixture data only.

## UX-07 - 2026-11-15 - catalog quick-add and stale-suggestion guidance (operator feedback)

- Software → Installed programs: super admins can **Add to catalog** from any row. Vendor, product, an exact-name alias and the newest version seen in the estate are pre-filled; the current version and an https evidence link must be confirmed (same import + approval path and audit as Settings → Software catalog; with a second approver required the entry waits for approval). The empty-catalog message now points to this.
- Onboarding destination suggestions: when the customer's last successful sync is older than the freshness limit the backend still refuses (deliberate fail-closed rule), but the page now explains why, shows the data source with **Sync now**, and points to Settings → System status instead of a generic "Could not load data".
- Verified: 101 frontend tests (stale-state test added), 49/49 browser scenarios on a fresh fixture database (new catalog quick-add flow). No backend change.

## CRM-01 - 2026-11-15 - customer workspace

- Customer page opens on a new **Summary** tab: device health issues, compliance scores per baseline, Critical OS updates and third-party patch gaps, subnet issues, data-source freshness and the five most recent reports. Every number links to the matching filtered investigation and selects that customer first. Values show "…" while loading and "—" only when there is no data. The former Overview tab is now **Details**.
- Frontend only; uses existing customer-scoped endpoints (reports card only with export permission). Verified: 100 frontend tests (new workspace test), 48/48 browser scenarios. Fixture data only.

## RPT-07 - 2026-11-15 - custom report builder

- New `custom` report type: choose a data source (devices, device health, installed software, Windows updates, compliance, third-party patching, subnets), columns in order, up to 20 filter conditions (text, number, enum, yes/no and date operators; match all or any), sort and title. Sources, fields, operators and value types are allowlisted (`apps/reporting/custom.py`); nothing user-supplied reaches SQL.
- Generated through the existing pipeline: pinned snapshot, CSV/XLSX/PDF with provenance and limitations, history, regeneration, saved definitions and in-portal schedules (columns and title follow the specification).
- `GET /report-sources/` (catalog) and `POST /customers/{id}/custom-reports/preview/` (first 100 rows + total; requires customer.export, nothing stored).
- Reports → Custom report tab: data cards, column picker, filter rows with type-aware inputs, preview table, Generate and Save for reuse.
- Verified: 13 backend tests (catalog, filters/sort/any-all, enum/number, 8 rejected specifications, CSV generation with chosen columns, scoping incl. viewer without export), IDOR sweep, 99 frontend tests, 48/48 browser scenarios (new builder flow). Fixture data only.

## NET-03 - 2026-11-15 - subnet identification

- Customer-wide subnet inventory from addresses VSA X reported with a mask (`IpAddressObservation.network_cidr`, derived only; link-local/loopback excluded): devices, groups (with the dominant group and its share), sites, gateways, DHCP vs static, and the match against approved expected subnets: approved subnet / inside an approved range / not in any approved subnet. Devices whose address is in a subnet approved for another group or site are flagged *outside* (review signal; nothing is moved).
- API (customer.read): `GET /customers/{id}/subnets/` (`status`, `mixed`, `outside`, `search`) and `…/subnets/devices/?cidr=`. Pending proposals are shown per subnet.
- Groups & network → Subnets tab; customer admins can propose the dominant group as the expected subnet in one click (existing expected-subnet proposal + approval workflow and audit). Approved subnets drive the onboarding destination suggestions (CIDR-02).
- Verified: 5 backend tests (spread, assigned/contained/unassigned, outside devices, retired ignored, pending proposals, scoping), 99 frontend tests, 47 browser scenarios (new subnet flow). Fixture data only; not network topology.

## TPP-01 - 2026-11-15 - third-party patch exposure report

- VSA X exposes no third-party patch deployment state. The new report states what the collected evidence supports: for each installed program on each device, the catalog version state (outdated/current/…) and whether the device's assigned VSA patch policy contains a SoftwareRule for that program (normalised name match). Coverage: rule in policy / no rule in policy / no patch policy / policy not collected.
- "Outdated and no rule in policy" and "outdated and no patch policy" are the actionable gaps; "rule in policy" is configuration only and is labelled "deployment not reported". The disclaimer is part of every response.
- API (customer.read, customer-scoped): `GET /customers/{id}/software/third-party/` (per program; `search`, `outdated=true`) and `…/third-party/devices/` (`program`, `coverage`, `version_state`, `search`; paged). No schema change.
- UI: Software → Third-party patching tab with gap counters (click to list devices), per-program coverage badges, rule actions, and the outdated-installation drilldown.
- Verified: 10 backend tests (name normalisation, coverage split, uncatalogued never outdated, missing policy = unknown, explicit no policy, cross-customer 404), 99 frontend tests, 46/46 browser scenarios. Fixture data only.

## CMP-01 - 2026-11-15 - compliance baselines

- New `compliance` app (migration `compliance.0001`): customer-owned baselines with up to 30 rules each — required software (optionally a minimum version), forbidden software, minimum OS version, antivirus healthy, firewall enabled, minimum disk free %, maximum days since seen, agent at approved minimum, no outdated catalogued software, no available Critical OS updates, patch policy assigned. Optional scope by device type, site or group; severity per rule.
- Evaluated live against the current snapshot (still-approved mappings only); every rule answers pass / fail / unknown with a reason. Missing source data is unknown, never a pass or failure. Score = compliant ÷ (compliant + not compliant).
- API: `/customers/{id}/compliance-baselines/` (read: customer.read; create/edit/delete: customer.manage_exceptions, audited), `…/{id}/results/` (status, rule, site, group, search filters; paged; group breakdown), `…/overview/`. Rule parameters are allowlisted per kind.
- UI: Compliance page (navigation under Overview) with score cards, per-rule failing counts that filter the device list, per-device findings with reasons, weakest groups, and a baseline editor for customer admins. Demo seed adds one illustrative baseline for DEMO-A.
- Nothing is written to VSA X. Verified: 10 backend tests (evaluation, unknown handling, scoping/IDOR, permissions, validation, audit), 98 frontend tests, 46/46 browser scenarios (new end-to-end baseline flow; accessibility spec now covers /compliance). Fixture data only.

## UX-06 - 2026-11-15 - accessibility (WCAG 2.1 AA automated checks)

- axe-core audit of 18 pages at desktop and 390 px widths found one class of issue: secondary text in `text-slate-400` (2.6:1 on white, below 4.5:1). It now uses `text-slate-500` (4.8:1); the dark sidebar, disabled controls and placeholders are unchanged.
- New browser test `z-accessibility.spec.ts` runs the WCAG 2.1 A/AA rule set on the main pages at both widths and fails on any violation. `axe-core` 4.14.0 is now an explicit dev dependency (it was already installed through eslint-plugin-jsx-a11y).
- Automated rules cover contrast, names, roles and labels only; keyboard and screen-reader review remain manual.
- Verified: 96 frontend tests, 45/45 browser scenarios on a fresh fixture database.

## UX-05 - 2026-11-15 - readable patch policies, upload control, memory

- Patch policies: general settings and rule actions read as words ("Reboot option: Do not reboot", "Create restore point: Yes"); object settings such as the schedule show their text parts ("Type: Schedule · Frequency interval: Weekly") instead of raw JSON. The exact reported value stays in the tooltip.
- Onboarding check: styled file-upload button.
- Device detail: memory keeps the raw value (unit undocumented) and adds an explicitly conditional "≈ 16 GiB if bytes".
- Verified: 96 frontend tests (policy settings assertion added), 43/43 browser scenarios on a fresh fixture database. No backend change.

## OPS-02 - 2026-11-15 - system status (P5-05, in-portal part)

- `GET /api/v1/system/status/` (super admin only, no vendor calls) and Settings → System status: worker/broker reachability (bounded ~2 s when Redis is down; skipped in eager mode), queue lag and runs stuck >15 min or running >2 h, 24 h sync outcomes and failure causes (incl. rate limiting), stale or never-synced sources, exports per user per hour, failed sign-ins. Each signal is a finding with level, code and plain message.
- Dashboard shows a red banner to super admins only when a finding is an error.
- Verified: 6 backend tests (permission, stale, stuck queue + failure, worker down, eager skip), 96 frontend tests, 43/43 browser scenarios, OpenAPI regenerated. External alerting and audit forwarding remain open (P5-05).

## OPS-01 - 2026-11-15 - read-only VSA X data probe

- `manage.py vsa_probe`: one small asset page with the sync's exact `include`, plus the four per-device detail calls, through the same allowlisted read-only client. Prints section presence, item counts and field names only (no hostnames, software, versions, IPs or secrets); audited as `integration.probe`. Ends with plain findings such as "InstalledSoftware is missing on every sampled device".
- Supports VSAP-04 (live field validation) once run on the live host; fixture output is not live evidence.
- Verified: 3 new tests (sections without values, ambiguous integration/org refused, missing-section finding); full backend suite.

## UX-04 - 2026-11-15 - device health and Windows updates layout

- Device health: summary cards first, then the device list (picking a cohort filters and scrolls to it), then "By group". Thresholds fold into a section whose summary always shows approved/defaults; it opens by itself when a change awaits approval.
- Windows updates: the installed-update collection counts fold into one line.
- Verified: 95 frontend tests, 43/43 browser scenarios on a fresh fixture database (one health scenario updated to open Thresholds). No backend change.

## UX-03 - 2026-11-15 - software page works without a catalog

- New read-only `GET /customers/{id}/software/installed/` (customer-scoped, current inventory only): installed programs grouped by name and publisher, with device counts and the top versions as reported. No catalog or version judgement needed.
- Software page: new "Installed programs" tab. With no catalogued products the Overview now explains that versions are not compared yet, links to the installed programs and (super admin) to Settings → Software catalog, instead of the bare "No catalogued products".
- Third-party patch status is a known VSA X API limit, not an error: shown as a one-line note instead of a yellow warning (wording kept; evidence in the tooltip).
- Verified: 625 backend tests (new scoping/no-catalog test), 95 frontend tests, 43/43 browser scenarios, OpenAPI regenerated. Fixture data only; live VSA X software collection not re-validated.

## UX-02 - 2026-11-15 - lists, reports and settings clean-up

- Tables: one header style (sentence case; sortable headers had escaped the uppercase rule), device links and release dates no longer break at hyphens.
- Data-source strip on list pages is a single line (green dot, devices, as-of, Sync now); full detail stays on the dashboard.
- Reports: readable filter labels (e.g. "Operating system", "Device IDs (comma separated)") in a collapsed "Filters (optional)" group.
- Settings → Integrations: Connect VSA, then "Your integrations"; allowed hosts, manual add and provider list moved under "Manual setup".
- Verified: typecheck, lint, 94 frontend tests, 43/43 browser scenarios on a freshly seeded fixture database. No backend change.

## UX-01 - 2026-11-15 - dashboard redesign

- Overview tiles now carry an icon and a text status (Review / OK / No data, never colour alone); a one-line summary states how many checks need review. Two tiles per row on phones, three on desktop.
- History moved into a card beside a side column with Data sources and a compact Customer card; the counting method folds into "How these figures are counted".
- Same queries, links and filters; no backend change. Verified: typecheck, lint, 94 frontend tests, the two dashboard browser scenarios, desktop/390px screenshots with no horizontal overflow (fixture data only).

## CIDR-02 - 2026-11-15 - onboarding destination suggestions

- Added paginated, searchable device suggestions directly to marked onboarding groups.
- Ranked approved subnet matches before subnets observed on destination devices, with naming-only hints last. Every hint explains its basis; competing candidates remain ambiguous and manual transfer is unchanged.
- Reused the same scoped engine in Device Operations; rejected stale/revoked evidence and excluded foreign, inactive and onboarding destinations. No migration or vendor API change. Actual validation: ONBOARDING_SUGGESTIONS.md.

## LIST-02 - 2026-11-14

- Split software into Overview/Installations/Exceptions and Windows updates into Update records/Collection coverage/Common updates; retain source and evidence limitations.
- Added debounced device/version/title/KB search with matching pinned exports, device investigation return links and consistent paging/recovery.
- Fixed the 200-device coverage truncation; added protected CSV/XLSX/PDF coverage exports with explicit collection states, unknown counts and source provenance. Preserved raw device type alongside OS.
- Verified 614 backend tests plus final 11-case feature rerun, 89 frontend tests, 43 full browser scenarios and clean lint/types/build/schema/migration checks. No schema change, vendor write or live validation. Evidence: INTELLIGENCE_LISTS.md.

## LIST-01 - 2026-11-14

- Simplified Devices controls, added filter chips/quick filters, debounced keyboard-safe search and source-qualified named facets.
- Added server-persisted private/shared device layouts with validated columns, density/page size; inline create/update/delete and audit. Duplicate names return validation errors.
- Added sortable headers, page sizes/direct paging, empty-page recovery and protection against stale-row actions.
- Added searchable group directory with site/purpose filters and scoped device links while retaining Hierarchy.
- Added reporting migration 0003, compatibility proof and before/after evidence. Final validation is recorded in LIST_USABILITY.md; live/deployment gates remain open.

All implementation claims require linked evidence. Use semantic versions for application releases once a working application exists.

## [Unreleased] - 2026-11-14 - VSA application remediation

- Added the independent application audit, UI plan, gap analysis, remediation register, browser evidence, security review and deployment/rollback instructions.
- Reorganized navigation around operations, software/patching, reconciliation, reporting and administration; added active scope, device/page search, responsive tabs/forms, table scrolling/sticky headers and recovery UI.
- Fixed current dashboard aggregation and exact attention drilldowns; made failed/unknown source evidence visible.
- Unified list/report inventory filtering, pinned offline cutoff, added current-page read-only selection/export, persistent filters/tabs/pages and column selection.
- Fixed multi-instance hierarchy identity and ambiguous group access; added pinned, customer/source-scoped group-network CSV/XLSX/PDF exports (R10), including missing network sections.
- Improved software/Windows investigation, reconciliation progress and report-history pagination/format labels.
- Added internal immutable group-change proposal/review with separate permissions, expiry, independent approval and audit. Vendor execution remains disabled and unimplemented.
- Added a safe isolated 100k fixture benchmark; optimized health summary from 16.3327s to 1.2915s (9 queries). Split routes reduced initial JavaScript from about 576KB to 342KB.
- Validation: 585 PostgreSQL tests, 74 frontend tests, full 36-test browser pass including network export; 34 screenshots without overflow/JS errors; lint/types/schema/build and dependency/SAST checks passed. Fixture-only; production/live gates remain open. See CODEX_VERIFICATION.md for failures corrected and precise limits.

## [Docs 0.1.0] — 2026-11-12

### Added
- Full project README and scope restrictions.
- Architecture and multi-customer database model.
- Verified public-documentation-based vendor API capability register and limitations.
- Security, AlmaLinux/Docker deployment, admin and engineer workflows.
- Reporting metric definitions, QA test matrix and production readiness gates.
- Implementation roadmap, task checklist, Codex/Claude agent instructions and decision log.

### Not implemented
- No source code for the Django/React application in this package.
- No deployed portal, working vendor connector, live customer data, tests, or production sign-off.

## [0.4.0-dev] — 2026-11-13 (unreleased; VSA Phase 1, commits `ea26682`, `dcecf60`)

Evidence: [IMPLEMENTATION_EVIDENCE.md](IMPLEMENTATION_EVIDENCE.md). **Fixture-tested only; no live VSA validation.**

### Added (deployment)
- Simplified UI: *Connect VSA* wizard (address + token, tick organisations; replaces eight manual steps), a short main menu (Dashboard, Devices, Device health, Windows updates, Software, Reports) with specialist pages under *More*, *Settings* instead of Administration (opens on Integrations), explanatory notes folded into "About this view", calmer dashboard tiles.
- Single-administrator approvals by default (`REQUIRE_SECOND_APPROVER` restores two-person approval).
- Fixes from the first host deployment: Redis protected mode blocked the worker; approved mappings never got a sync schedule; queued runs that never reached a worker blocked *Sync now*; accepted counts were always 0. `manage.py sync_status` diagnoses sync problems.
- VSA4-05: **Lifecycle (end of support)** for OS releases and software version lines from a reviewed, cited catalog (two-person approval, immutable once approved); Lifecycle page, dashboard tile, admin catalog tab, report R17. Unverified or missing entries are shown as unknown. The software state previously labelled "Unsupported (not catalogued)" is now labelled **Not catalogued**.
- UI: dashboard summary tiles, setup checklist, in-place customer picker, grouped and responsive navigation.
- `install.sh`: one-command, idempotent AlmaLinux installer/updater (packages, Docker, firewall 80/443, settings, secrets, TLS, build, health wait, first admin, optional backups, preflight). Not yet run on a host.
- The VSA X API token can be entered in the portal by a super admin (Admin → Integrations → *Set API token*). Encrypted at rest with a host-held key, write-only, audited, cleared when the base URL changes.
- **Integrations page holds every API setting:** a provider catalog (VSA X available; IT Glue, Autotask, Tenable planned), allowed API hosts managed in the portal (audited, re-checked per request), editing of base URL, rate and budgets, and provider-defined credential fields stored together as one encrypted blob.
- Deployment fixes from the first AlmaLinux boot: Redis user, backend health-check host, access by server IP, installer defaults on hosts named `localhost`, visible API errors instead of an endless session check.
- CI and security workflows run on GitHub (first run fixed: stale OpenAPI schema, pip-audit Python version, check --deploy env, reviewed gitleaks test fixtures).

### Added
- VSA1: org > site > group explorer from `/sites`, `/groups` and `/devices`. Devices also gain NIC/IP/MAC, disk and security observations, a group network view (derived CIDRs, duplicate-IP/MAC-reuse review flags) and MAC/IP search. The UI states explicitly that third-party patch status is *unavailable*.
- VSA2: an **Onboarding check**. Upload an expected device list (.xlsx/.csv) and match it deterministically against the customer's latest complete VSA snapshot. Results come out in eight classifications plus secondary flags and an unexpected-device set. Uncertain matches get a review queue, and the run exports as a 10-tab XLSX or as CSV. Runs are immutable and pinned to a generation.
- `defusedxml` dependency (hardens workbook XML parsing).
- VSA3-04: **Patch policies**, covering budgeted per-device applied policies, policy definitions (configuration only) and an explicit No Policy state that is kept distinct from unknown. Also a two-person-approved expected-policy baseline with drift, a device Policies tab and report R08. The onboarding `NO_PATCH_POLICY` flag is now evaluated (commit `ff7a956`).
- VSA4: **Device health** covers connectivity, agent installed, agent version (against an approved minimum), system disk free space, antivirus and firewall. Each is a complete partition with explicit unknown buckets, under two-person-approved thresholds. The documented CPU, memory and aggregate security fields are kept verbatim. Adds reports R09, R13 and R14; the onboarding `OLD_AGENT` flag is now evaluated (commit `b345b8f`).
- VSA1-01: an administrator **connection test** (`GET /api/v3/ratelimits`) reports an explicit outcome, latency and the reported per-endpoint rate limits. VSA2-05: **expected subnets** per site/group, two-person approved, flag addresses outside them, and addresses that changed since the previous snapshot are flagged too. Both are review observations only (commit `5dbb567`).
- VSA4-04: **Inventory changes** shows the differences between two complete snapshots and adds report R16. No change time or person is invented. A device **Onboarding** tab lists the onboarding checks that involved the device (commit `136ddb6`).
- AlmaLinux deployment: an as-implemented runbook, `.env.prod.example`, a host preflight script and a secrets preparation script (owners, modes, SELinux labels), and SELinux-aware Compose binds. Docker-published ports bypass firewalld, so the runbook adds `PORTAL_BIND_ADDRESS` and DOCKER-USER guidance. Not yet executed on a host.
- VSAP-02: **encrypted backups**: `pg_dump` inside the db container is encrypted with GnuPG to a public key, with a checksum, manifest, off-host copy, retention and a systemd timer. Also an **isolated restore drill** with `manage.py restore_check` and a JSON drill record. Drill-tested locally; not yet run on the host.
- VSA4-03: **Notifications** (redacted, recurring patterns, R15) and a customer-approved **custom field allowlist**; credential-like fields can never be stored.
- VSAP-03: a threat model, SAST in CI, and a generic IDOR route sweep. **Security fix:** customer-scoped routes now authorise the customer before validating input; they previously returned 400 instead of 404 for a customer outside the caller's access. Dev-tooling advisories fixed (vitest 4.1.12, minimatch override).

### Not changed
- VSA X stays read-only. Device moves remain disabled (VSA5 BLOCKED_APPROVAL).

## [0.3.0-dev] — 2026-11-13 (unreleased; P2 Windows updates, reports, history, commit `c483a8f`)

Evidence: [PHASE_ACCEPTANCE_P2.md](PHASE_ACCEPTANCE_P2.md). **Fixture-tested only.**

### Added
- VSA X OS update sections: available updates (list endpoint) and installed updates (per-device, budgeted), with an explicit status for each device.
- Windows updates view, an OS-update tab on each asset, and the RPT-04 report.
- XLSX and PDF output for every report, plus RPT-05 (version distribution) and RPT-06 (stale devices).
- Report templates endpoint, saved views and report definitions.
- Timezone-aware schedules with in-portal delivery, scheduled read-only syncs and an expired-artifact purge.
- Regeneration of a report from its original pinned snapshot, a history/trend endpoint and a dashboard chart.

### Security
- XLSX cells are string-typed (no formulas). PDF text is escaped. Filters cannot reference another customer's records. Schedule recipients are re-authorised on every run.

## [0.2.0-dev] — 2026-11-12 (unreleased; P1 VSA X + software versions, commit `23550d1`)

Evidence: [PHASE_ACCEPTANCE_P1.md](PHASE_ACCEPTANCE_P1.md). **Fixture-tested only. No live VSA X validation.**

### Added
- A read-only VSA X adapter based on the documentation at https://api.vsax.net/ (assets, organizations), with a capability record.
- A sync engine with checkpoints, quarantine, consistency checks and atomic publication of generations.
- Inventory and installed-software views with freshness and fixture labelling.
- A reviewed software catalog: import preview, separate-reviewer approval and immutable revisions.
- A version comparator (current / outdated / newer / unknown / unsupported / excluded, each with a reason code) and approved exceptions.
- Software version compliance view and RPT-01/RPT-03 CSV exports with a provenance block.
- Admin tools: organisation discovery, sync quarantine and the catalog workflow.

### Not claimed
- Third-party patch applicability or vulnerability state. Classification is version comparison only.

## [0.1.0-dev] — 2026-11-12 (unreleased; P0 foundation, commit `d799241`)

Evidence: [PHASE_ACCEPTANCE_P0.md](PHASE_ACCEPTANCE_P0.md).

### Added
- Django 5.2 LTS / DRF API on PostgreSQL 16 with customers, memberships, seeded roles and capabilities, integration instances and reviewed source mappings.
- Central customer-scope policy. Cross-customer access returns an audited 404.
- Local bootstrap admin, OIDC relying party (tested against a mock IdP), secure server-side sessions, CSRF protection and login throttling.
- Append-only audit trail (including a DB trigger), redacted JSON logging, request IDs and a standard error envelope.
- Customer-scoped async report jobs with private artifacts, CSV formula-injection defence and re-authorised downloads. The first report type is the audit-log CSV.
- React 19 / TypeScript SPA: login, customer selector, dashboard, customer administration, system administration, reports.
- Dockerfiles, Compose dev/prod files, nginx proxy, CI and security workflows.

### Security
- Upgraded djangorestframework 3.16.1 → 3.18.3 after pip-audit reported CVE-2026-114136/7/8.

### Not yet verified
- Docker Compose boot, CI execution, Entra ID SSO, and every vendor connector (none implemented yet).

## [App release] — Not yet released

Coding agent must add actual commits, passing test evidence, migrations, deployment/validation results and limitations before publishing an application version.

## CIDR-01 - 2026-11-14

- Added administrator-managed onboarding-group purpose, preserving temporary installation placement as valid.
- Qualified new expected subnet rules by VSA instance and reused independent subnet approval for destination suggestions.
- Device Operations explains matching IP/CIDR evidence and overlapping candidates; no automatic selection, submission or vendor transfer.
- Additive inventory migrations 0011/0012 preserve legacy rules and their uniqueness. Full PostgreSQL suite 589 passed, frontend 78 passed, dedicated browser workflow passed.
