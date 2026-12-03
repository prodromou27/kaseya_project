# Odyssey VSA portal redesign: design

Status: **approved by the product owner, 2026-12-03** (with customer deletion added). SMTP settings answered in §11.
Approved look: [dashboard mockup](assets/2026-12-03-portal-redesign-dashboard.html) (A = light, B = dark). One change to it: **Sync now** belongs in the header, not in the command bar.

## 1. Why

VSA X technicians use the portal to run the managed service. The portal exists to do what VSA X makes hard: patch status and errors across many devices at once, trends over time, any report, and safe bulk work (group moves, rings). Today it fails at that in three ways:

1. **Wrong numbers.** VSA X has no bulk endpoint for custom fields, applied patch policies, installed updates or notifications. Each is read one device at a time, capped at a per-sync budget (default 100). Pages count only the devices read so far and present that as the total. The patch policy count is lower than in VSA X, and custom-field matching lists "500 of 961 devices".
2. **Too complicated.** There are 26 menu items in 5 folded sections, more than 35 screens, and overlapping pages (Devices, Device health, Device scopes, Servers, Cleanup; three separate group-move flows).
3. **Not modern or professional enough.** The look is plain, the filters are not useful, and the permissions do not fit an internal team.

Success looks like this:
- a technician opens the portal and sees at once what needs attention;
- every number is complete, or says plainly how complete it is;
- every number opens the exact devices behind it;
- patch errors are grouped by cause;
- anyone can build the report they need without asking.

## 2. Users and scope

- **Internal staff only.** Technicians and administrators run the service; customers never log in.
- **One customer today, more later.** The header keeps a customer switch, and the data stays scoped per customer as it is now (records, querysets, exports, jobs, audit). With one customer, the switch shows that customer's name.
- **Priorities, in the product owner's order:**
  1. Patching status: completed, pending, failed, and above all errors.
  2. Reports in any combination.
  3. Filtering that works.
  4. Device comparison to find and assign the correct group and ring.
  5. Identifying issues.
  6. Network subnets.
  7. Clear visibility of sites and groups.

## 3. Goals, non-goals, anti-goals

**Goals**
- Complete data, refreshed automatically 2–3 times a day, plus **Sync now** in the header.
- Data freshness and coverage shown wherever numbers appear (for example "All 961 devices read · 2 h ago", or "812 of 961 read").
- A new frame and look (the approved A/B mockup), with light and dark themes per user.
- A dashboard system: the default Operations dashboard, plus custom dashboards anyone can create, share and pin.
- Patching as a first-class area, with errors grouped by cause.
- One report builder for every data set the portal reads.
- Users created and managed by an administrator, with permissions given per feature.
- A simpler menu: 5 main areas, 3 operations tools and 3 admin pages.

**Non-goals (v1 of the redesign)**
- No customer logins, and no customer-facing portal.
- No AI features or MCP server.
- No new vendor write actions. Moves and ring changes keep today's gated, audited write path.
- No copying of what VSA X already does well; link to VSA X instead.

**Anti-goals: any of these is a failure even if the feature works**
- A number shown as a total when it is partial.
- One area's data visible from another customer's scope.
- Leaked secrets or tokens.
- Inventing vendor endpoints or fields.
- Claiming live API testing that was done on fixtures.
- A screen that is prettier but slower to use than today.

## 4. Approaches considered

1. **Rebuild inside the current app, area by area (chosen).** The new frame and design system come first, then each area is rebuilt and the old pages it replaces are retired. Data fixes land before the screens that show them. Each finished area is usable at once. Old and new screens coexist for a while.
2. **A separate new portal, then switch over (rejected).** It would be cleaner, but nothing is usable until the end, two portals need maintaining meanwhile, and all the risk falls at the switch.
3. **Restyle only (rejected).** It would not fix the complexity or the wrong numbers.

## 5. Navigation (information architecture)

Navy sidebar, the same in both themes:

| Section | Item | Contents (replaces) |
|---|---|---|
| Main | **Dashboards** | Operations (default, pinned), my dashboards, shared dashboards, new dashboard (replaces Dashboard, All customers overview) |
| | **Patching** | Overview · Errors · Pending · Policies · Windows updates · Third-party (replaces Windows updates, Patch policies, Patch failures, Third-party patching, Compliance where patch-related) |
| | **Devices** | All devices (one filter bar) · Issues (low disk, offline, no agent, no group, pending reboot) · Servers · Device details (replaces Devices, Device health, Servers & owners, Cleanup, Notifications, Inventory changes as a tab) |
| | **Sites & groups** | Hierarchy (organisation → site → group with health) · Group details (replaces Groups & network hierarchy) |
| | **Reports** | Report builder · Saved reports · Schedules · Downloads (replaces Reports) |
| Operations | **Group moves** | By list, by name, by custom fields, onboarding destinations, history and jobs (replaces Group moves, Onboarding check) |
| | **Rings** | Ring assignment by name, custom field or list (replaces Custom fields ring tools) |
| | **Networks** | Subnets per site and group, unexpected subnets, expected-subnet review (replaces the subnet parts of Groups & network) |
| Administration | **Users & permissions** | Users, permission sets, audit |
| | **Data & sync** | Integrations, schedule, coverage, quarantine, retention (replaces Admin integration and sync panels) |
| | **Settings** | Thresholds (disk, offline days, compliance target), branding, lifecycle catalogue, software catalogue, custom fields approval, automation collectors |

**Header (every page):**
- breadcrumb;
- freshness/coverage indicator;
- **Sync now**;
- customer switch;
- light/dark toggle;
- notifications bell;
- user menu.

A sidebar "Search everything" box jumps to any device, group, site, KB or error code.

**Each page** has a title, an Intune-style **command bar** (Export, Edit, Share, Filter, time range), and content in **widgets**. Each widget has a title, a "⋯" menu and a "View details" link.

## 6. Look (design system)

Taken from the approved mockup:
- **Typography:** Segoe UI with an Inter fallback, and tabular (aligned) figures.
- **Colour:** Microsoft blue `#0f6cbd` for actions and links. Status colours are used only for meaning: green fine, amber warning, red failing, blue informational, grey unknown. They always come with an icon and a label, never colour alone.
- **Shape:** small radii (4–6 px), thin borders and minimal shadows.
- **Status:** small circular icons (✓ ✕ ! →) rather than coloured squares.
- **Themes:** light and dark, from the same tokens, saved per user.
- **Charts:** follow the dataviz rules (one axis, legends for 2+ series, a table view, hover tooltips, validated palette).
- **Components:** existing Tailwind 4 + React. Introduce design tokens (CSS variables) and shared components:
  - AppShell, Sidebar, Header, CommandBar;
  - Widget, KpiTile, StatusIcon, DataTable (sortable, column chooser, export);
  - FilterBar (the FLT-02 contract);
  - Chart wrappers.

  Old components are removed as their pages are retired.

## 7. Data correctness and sync (foundation, built first)

### 7.1 Collection model
- **Scheduled syncs, 2–3 times a day.** The default times are 06:00, 13:00 and 19:00, editable under Data & sync. **Sync now** starts the same job immediately for the selected customer, if one is not already running.
- **Each sync has two phases:**
  1. The inventory crawl (bulk endpoints, as today).
  2. A **detail pass** that reads the per-device data (custom fields, applied policies, installed updates, notifications) for **every** device that is due. Calls are paced under a configurable share of the VSA X rate limit (default 80% of 3,600 requests an hour), so 961 devices × 4 kinds (about 3,850 calls) finish in about 80 minutes. The per-sync device budgets become a *rate*, not a cap.
- **What is "due":**
  - never read;
  - changed since the last read (LastSeenOnline moved);
  - older than its refresh window (keep today's freshness rules).

  Due devices are read oldest first.
- **If the detail pass cannot finish** (VSA X unavailable, rate-limited), the last known values are carried forward and labelled with their age. The coverage indicator shows the gap.
- **Coverage everywhere.** Every number that depends on per-device detail carries "read X of Y · oldest Z h". A page never shows a partial count as a total: partial numbers say "of N read".

### 7.2 Patch policy assignment
- Keep per-device applied policies as the source of truth.
- **Investigate, do not assume:** the documented global rules + scopes + `devices?scopeId=` routes could give assignments in bulk. They are marked "not live-tested" in `capabilities.json`. Use them only after live validation against the tenant. Until then they are a comparison check at most.

### 7.3 Accuracy checks
- A "numbers check" for Data & sync: for each measure, the count shown, the devices behind it, and the devices excluded with the reason (not read, stale, no data).
- Fix known mismatches: the patch policy device count and custom-field coverage.

## 8. Areas

### 8.1 Dashboards
- **Default "Operations" dashboard**, as in the mockup:
  - KPI tiles: Devices (online/offline), Patch compliance vs target, Failed patches, Onboarded in 30 days;
  - **Alerts** (needs attention, tabs All / Patching / Health / Placement);
  - **Update status** (OS / Third-party switch, donut and table, 30-day compliance trend with target line);
  - **Top patch errors**;
  - **Sites needing attention**.

  Every number links to the exact devices behind it, through the filter contract.
- **Custom dashboards:** anyone with the permission can create one from a widget catalogue (KPI, alerts, chart, table, any saved report), arrange and resize widgets, and set dashboard-wide filters and a time range. A dashboard can be **private**, **shared with the team**, or **pinned** for everyone (pinning needs a permission). Audited.
- **Alerts (computed issues):**
  - patch error groups;
  - low disk (threshold, default 15%);
  - not seen for N days;
  - no agent group;
  - wrong group (placement plan);
  - unexpected subnet;
  - pending reboot;
  - stuck in onboarding.

  Each alert shows its device count, customers, *since* date and one action. Alerts can be acknowledged or snoozed per user.

### 8.2 Patching
- **Overview:** compliance %, up to date / pending / failed / reboot required, with trends. Breakdown by site, group, ring and policy.
- **Errors:** failures (from VSA X notifications, as PFL-01 today) grouped by a **fingerprint**: the error code where one is present (0x8xxxxxxx), otherwise the normalized message (device names, dates and numbers removed). Each group shows:
  - the code and meaning;
  - the likely cause and fix, from a **cause library** (seeded with common Windows Update codes; administrators can edit it);
  - devices, customers, sites and groups;
  - KBs and products;
  - first and last seen;
  - a trend.

  Filter by any device filter plus KB, code, OS/third-party and date. Drill into the device list or a single device's failure history.
- **Pending:** updates waiting per device, with age, severity, KB and reboot pending.
- **Policies:** policy → devices with complete counts (§7), compliance per policy, and devices with no policy.
- **Windows updates / Third-party:** the existing screens moved here and restyled.

### 8.3 Devices
- One device list using the FLT-02 filter bar (site, group, OS, last seen, plus advanced filters), with saved views, a column chooser and export.
- **Issues** tab: low disk, offline, no agent, no group, pending reboot, missing data, each a filter preset.
- **Device page:**
  - summary (status, site/group, ring, policy, disks, network, last seen);
  - patch history and errors;
  - custom fields;
  - changes over time;
  - an "Open in VSA X" link.

### 8.4 Sites & groups
- The hierarchy tree table (UX-14) as the main view, with health columns (compliance, failed, low disk, offline, wrong placement). Counts link to the devices behind them.
- Group detail: devices, subnets, patch status, ring, onboarding flag.

### 8.5 Operations: Group moves, Rings, Networks
- **Group moves:**
  - by list, by name, by custom fields (GMP-01/02), onboarding destinations;
  - the durable jobs from REV-01;
  - one consistent flow: review → Approve → Apply / script / Discard.
- **Device comparison for placement:** a single "Placement" view combines custom fields, subnet and name evidence per device. It shows the suggested group and ring with the reason, and feeds group moves and ring assignment.
- **Rings:** assignment by name, custom field or list (existing CF tools), with Approve.
- **Networks:** subnets per site and group, unexpected subnets, and expected-subnet review.

### 8.6 Reports
- **One report builder for everyone with Reports permission:**
  - choose a data set: devices, patch status, updates, patch errors, policies, software, custom fields, groups/sites, network, alerts, changes;
  - then columns, filters (the same filter bar), grouping, sorting, and an optional chart (bar, line, donut, table).
- **Saved reports:** private or shared. They can be **scheduled** (existing ReportSchedule) and exported (XLSX, CSV, PDF). Any saved report can be added to a dashboard as a widget.
- The 21 existing fixed report types become **templates** in the builder gallery rather than separate code paths, where the builder can express them. Ones it cannot express stay as templates backed by their current code.

### 8.7 Users and permissions
- **Administrator:** can do everything, including creating, editing, disabling and deleting users.
- **Everyone else gets per-feature permissions.** Each area has levels: **View** / **Act** / **Approve**:
  - Dashboards (create, share, pin);
  - Patching;
  - Devices;
  - Sites & groups;
  - Reports (create, schedule);
  - Group moves (propose, approve);
  - Rings (propose, approve);
  - Networks;
  - Data & sync (run Sync now);
  - Settings.

  Users & permissions is admin only.
- **Permission sets** (for example "Technician", "Senior technician", "Read only") can be saved and assigned, then adjusted per user.
- Permissions apply to all customers by default. A per-user customer restriction can be added later; the backend keeps customer scoping, so this stays possible.
- **Mapping from today's model:** super admin → Administrator; customer admin → all features at Approve; engineer → Act; viewer → View. Existing capabilities (`Cap.*`) become the enforcement layer behind the feature permissions, and every endpoint keeps its check.
- **Delete user:** permanent if the user has no history. Otherwise the user's access is removed, they are anonymised ("deleted user #id") and hidden. Their audit events remain. *(Builder's call; product owner may change.)*
- **Delete customer (administrators only; product owner, 2026-12-03):**
  - The customer must be archived first, and the administrator types its code to confirm.
  - All of the customer's data is removed permanently: devices and history, patch and policy data, reports and downloads, dashboards, settings, mappings, schedules and integrations scoped to it.
  - Audit events are kept. They lose the link to the customer but keep its code and name in their metadata, and one `customer.deleted` event records who deleted it and when.
  - Deletion runs as a background job with progress, and cannot be undone. *(Builder's call: archive-first and type-to-confirm.)*

### 8.8 Status updates
- **In-app first:** the notifications bell lists new alerts, finished syncs, failed syncs, finished jobs and approvals waiting. Each user chooses what they follow.
- **Email digests and scheduled report emails** need an SMTP relay, which is not configured today. *Open question for the product owner (§11).*

## 9. Constraints (unchanged project rules)
- Django/DRF, React/TS/Vite/Tailwind 4, Postgres, Celery, Docker. Deployment is compose.prod.yml at /opt/okp.
- VSA X stays read-only except the existing gated writes. Use only documented endpoints and fields. No secrets, tokens or auth headers in logs, files or scripts. TLS is never disabled.
- Customer scoping on every record, queryset, export, job and audit event.
- Fixture-based tests must never be described as live testing.
- Dependencies should be at least two weeks old.
- Every API change regenerates `backend/openapi.yaml`. `ruff check apps tests` must pass before each commit. CHANGELOG, TASKS, USER_GUIDE and ADMIN_GUIDE are updated per slice.
- Migrations stay additive where possible, with rollback noted in ADMIN_GUIDE.

## 10. Build order (each stage ships on its own)
1. **Data & sync foundation** (plus SMTP settings, §11):
   - detail pass under a rate limit;
   - scheduled syncs (2–3 a day) and Sync now;
   - coverage indicators;
   - the numbers check;
   - the patch policy count fix.
2. **New frame and design system:**
   - tokens and themes;
   - AppShell (navy sidebar, header with Sync now, freshness, customer switch, theme toggle, bell);
   - command bar, widgets, status icons, DataTable;
   - new menu, with old pages reachable under it.
3. **Operations dashboard and alerts** (computed issues, links to devices).
4. **Patching area**, including **errors grouped by cause** with the cause library.
5. **Users & permissions** (feature permissions, permission sets, user delete/anonymise, customer delete).
6. **Devices, Sites & groups, Networks, Placement, Rings, Group moves**, restyled and consolidated; old pages retired.
7. **Report builder and custom dashboards** (shared/pinned), with fixed reports moved to templates.
8. **Status updates** (in-app first; email if SMTP is approved).

## 11. Answered questions
1. **Email (product owner, 2026-12-03):** administrators enter the SMTP settings in the portal, under Settings. The fields are:
   - host and port;
   - security: STARTTLS or SSL/TLS (TLS is required, and certificates are always verified);
   - username;
   - password, stored encrypted and never shown again;
   - From address;
   - enabled.

   **Send test email** sends to the administrator's own address. Changes and tests are audited. The settings are built in stage 1, so emails can be used from stage 8 on.

## 12. Left to the builder
- Exact widget catalogue and sizes, chart library choice within the existing dependencies, and the cause-library seed list (common Windows Update error codes with documented meanings).
- How each old URL redirects to its new home.
- Default sync times, rate share and alert thresholds, all editable in Settings.
