# Engineer and viewer user guide

## Verified VSA workflows — 2026-11-14

These paths were exercised with synthetic fixtures; live source accuracy remains a separate pilot gate.

1. Select an authorized customer in the header. The scope strip identifies the customer for every view. Navigation is grouped by workflow, and **Find a page** narrows navigation links. Header device search applies only to the selected customer.
2. Select a dashboard metric to open its exact investigation: offline/stale/never-seen health, critical disk, antivirus issues, critical available OS updates or outdated software versions. Source freshness/failures are visible on the dashboard.
3. In **Devices**, use search, group/site/type/OS/online filters and sorting. The URL retains the view and page. **Columns** controls visible columns. Check rows for read-only reporting, then **Export selected devices**; selection is limited to the displayed page and resets when its page/filter view changes. Regular **Export inventory** exports the filtered population, not just one page.
4. Open a device to investigate its grouped overview and existing software, updates, policies, network, hardware/security, notifications, onboarding and history tabs. Tabs survive reload. **Back to devices** restores the originating filtered inventory URL. Wide tables and tab bars scroll within their containers; table headers stay visible.
5. **Software** classifications compare installed/reference versions; they are not pending patch claims. Device links open the investigation workspace. **Windows updates** separates available/installed rows, source severity and uncollected/unsupported populations. Filters and pagination stay in the URL.
6. **Onboarding check** uploads only after a customer is selected. Its progress indicator guides upload, mapping/preview, comparison and review/export. A new preview must finish validating before comparison can start. Ambiguous identities remain review items; no automatic move or merge occurs.
7. **Groups & network** separates source instances even when IDs match. Open a group to inspect reported adapters/addresses and use **Export group network** for CSV/XLSX/PDF. The file pins the source snapshot and retains missing-data states. Derived CIDRs are inventory observations, not physical topology.
8. **Reports → New report** shows every report you may run as a card, grouped by subject (Overview, Devices, Patching, Software), with what it contains and its formats; click a card to fill in the form below. It supports format choice, saved definitions, schedules and paginated history. Downloads show the actual file format and remain protected by current customer permissions.
9. In a current device's **Operations** tab, an engineer with proposal permission can select an active destination in the same source/customer/organization and provide a reason. A different authorized administrator reviews it under **Group move approvals**. Requests expire after 24 hours and cannot be approved against changed or stale inventory. **Approval never executes a VSA change by itself.** Where an administrator has enabled execution (see *Executing an approved group move*), an approved proposal can then be executed in VSA X as a separate step.

Final screens and checks: [CODEX_VERIFICATION.md](CODEX_VERIFICATION.md). Existing design targets below may include future capabilities; the remediation backlog explicitly records remaining refinements and gates.

**Purpose:** Help internal authorized users interpret reports correctly. **Status:** Planned UI workflows, not existing screenshots or deployed instructions.

## 1. Signing in and selecting a customer

Access the Odyssey internal portal using the approved HTTPS URL. Sign in with organizational SSO/MFA when configured. Choose a customer from the selector; only assigned customers should appear. A global aggregated view is available only to explicitly authorized global roles. Always confirm the selected customer before exporting.

**The menu** (FRM-02) has three sections. *Main*: Dashboards, Patching, Devices, Sites & groups, Reports. *Operations*:
Group moves, Rings, Networks, Automation. *Administration*: Customers and, for administrators, Users & permissions,
Data & sync and Settings. An item that gathers several pages has a small arrow next to it: click it to show or hide
those pages (the portal remembers this in your browser). The item of the page you are on is always open. Every
earlier page is still there:

| Earlier menu entry | Now |
| --- | --- |
| Dashboard, All customers | Main → Dashboards → Operations / All customers |
| Windows updates, Patch policies, Software, Compliance, Lifecycle | Main → Patching → (same names) |
| Devices, Device health, Servers & owners, Device scopes, Notifications, Inventory changes, Cleanup | Main → Devices → (same names; *All devices* is the list) |
| Groups & network | Main → Sites & groups; the subnet view is Operations → Networks |
| Custom fields | Operations → Rings |
| Group moves, Onboarding check | Operations → Group moves → (same names) |
| Automation, Reports, Customers | Operations → Automation, Main → Reports, Administration → Customers |
| Settings (Administration page) | Administration → Users & permissions, Data & sync, Settings (by tab) |

**Search everything** at the top of the menu (Ctrl+K) finds pages by name and, from two characters, devices of every
customer you may read. Choosing a device opens it and selects its customer.

**The header** (FRM-03), left to right: where you are (*Main / Patching / Patch policies*; the middle part links to
that menu item), how fresh the selected customer's data is (*All 961 devices read · 2 h ago*, or *812 of 961 read ·
2 h ago* when some device details were not read yet, or *Never synced*; hover it for each kind; super administrators
can click it to open Data & sync → Data coverage), **Sync now** (when you may sync this customer), the customer
selector, the light/dark switch, alerts, and your initials. Click your initials for your name, role and **Sign out**.
Without a selected customer the freshness and Sync now are not shown.

The data-source line under the page title is one row while nothing needs action (an amber dot and *stale* when the
data is past its freshness threshold); when a sync failed, paused, quarantined records or seems stuck, it opens into
the full card with the reason.

**Light or dark:** the moon/sun button at the top switches the portal between a light and a dark theme. Your choice
is saved for your account, so it follows you to other browsers.

## 2. Dashboard

With no customer selected, the dashboard shows totals (customers, devices, customers needing attention, customers with
out-of-date data) and lists **Your customers** with their key measures; amber figures need attention. Click a customer
to open its dashboard.

With a customer selected, the dashboard (OPS-03) reads top to bottom:

1. **Header**: the customer, your role, **Customer details** and **Monthly scorecard (PDF)**.
2. **Data freshness**: one line when the data is up to date; the full sources panel when a sync failed, paused or the
   data is out of date. Syncs also run by themselves three times a day (06:00, 13:00 and 19:00 portal time, unless an
   administrator changed the times); **Sync now** is in the header.
3. **Key figures**: *Devices* (online · offline), *Patch compliance* against its target (devices reporting Windows
   update data with no update missing, of those reporting; *—* when no device reports; "!" when below target),
   *Failed patches* (devices with a patch failure in the last 7 days) and *New in 30 days*. Click a figure for its devices.
4. **Alerts**: what needs attention, with tabs *All*, *Patching*, *Health* and *Placement*. Each alert shows how many
   devices, since when, and one action (for example *Open devices*). The alerts are: OS and third-party patch errors,
   low disk space (below the warning threshold, 15% free by default), devices not seen recently, devices with no
   agent group, devices in the wrong group (when a placement rule is set up), devices on an unexpected subnet (when
   expected subnets are approved) and devices stuck in an onboarding group (more than 14 days by default). Use **⋯** to
   **Acknowledge** an alert (it comes back if more devices are affected) or **Snooze 7 days**; this only hides it for
   you. **Show N hidden** lists them again, and **Show again** brings one back. There is no pending-reboot alert: VSA X
   does not provide that information to the portal.
5. **Update status**: switch between *OS* and *Third-party*. The ring and its table show how many devices (or
   installations) are up to date, missing critical updates, missing others or not reporting; each row opens the list.
   Below, patch compliance for the last 30 days with the target as a dashed line; **Show trend as table** shows the numbers.
6. **Top patch errors** (last 7 days, grouped by message) and **Sites needing attention** (sites with low-disk,
   not-seen or no-group devices; click a site for its devices).
7. **History** and **Recent reports**.

Administrators change the patch compliance target and the onboarding days under Settings → Portal → *Dashboard & alerts*.

### Custom dashboards (DSH-02)

**Dashboards → Custom dashboards** lists the customer's dashboards in three groups: **Pinned** (pinned for everyone),
**My dashboards** and **Shared with the team**. The Operations dashboard above stays on the home page.

- **New dashboard** (needs the *Dashboards* permission at *Act*): give it a name and start with the Operations widgets
  or an empty dashboard. A new dashboard is private.
- **Edit dashboard** (owner only): rename it, choose **Who can see it** (*Only me* or *Everyone on the team*),
  **Add a widget** from the catalogue (the four key figures, Alerts, Update status, Top patch errors, Sites needing
  attention, or one of your saved custom reports), set each widget's size (a third, half or full width), move it up or
  down, or remove it, then **Save dashboard**. Every widget except the key figures can have its own **Title** (leave it
  empty for the default). **Delete dashboard** is in the same bar.
- A **Saved report** widget shows the report's chart (with *Show as table*) or its first 10 rows. A shared dashboard
  can only show shared reports; share the report under Reports → Saved reports first. If the report is deleted or
  no longer shared, the widget says so; remove the widget.
- When a shared dashboard's owner leaves the portal, a user with *Dashboards* at *Approve* can **Delete dashboard**.
- **Dashboard filters** (site, group, time range) apply to report widgets only; the key figures, alerts and other
  Operations widgets always show the whole customer. They narrow a report further and never widen it: a report saved
  for one site shows nothing on a dashboard filtered to another, and the shorter time range wins. When a report has no devices or no dates, the widget says that
  the filter was not applied. Filter changes are saved with the dashboard when you save it in edit mode.
- **Pin for everyone** / **Unpin** (needs *Dashboards* at *Approve*) puts a shared dashboard at the top of everyone's
  list. Making a pinned dashboard private unpins it.

The customer's **Summary** tab (Administration → Customers) keeps the six health figures and the Patching, Compliance, Servers and Network panels, plus **Details from VSA**.

The dashboard summarizes device inventory, installed software, version-compliance classifications, OS update availability and integration health. Each card links to a filtered list. Every metric must display the **data-as-of** timestamp and warn if the source is stale or incomplete. **Unknown** means no justified classification, not automatically compliant.

## 3. Find a workstation or server

**Fastest:** type part of the name, the serial number or the VSA device ID into **Search everything** at the top of the
menu. Matching devices from every customer you may read appear as you type (up to 10, with customer, site, group and OS); choose one (or use
the arrow keys and Enter) to open the device. Its customer becomes the selected customer.

From a device, the link at the top (*Back to ...*) returns to the page you opened it from, with the same filters,
search and page. The browser Back button does the same: lists keep their filters in the address, so a reload or a
shared link shows the same view.

To browse or filter instead:

1. Choose **Devices**, select an authorized customer.
2. Search by exact/partial hostname, VSA asset ID, site or group. Add OS, device type or last-seen filters.
3. Open a device record. Confirm source instance and last collection time.
4. Use tabs: Overview, Hardware, Installed Software, Windows Updates, Documentation (if linked), Tickets (if linked), History.
5. Use `Open in VSA` when supported to investigate directly in the system of record.

**More filters** (Devices, and the device list in Custom fields → Device assignments) adds:

| Group | Filters |
|---|---|
| Hardware & identity | Role (workstations or servers, same rule as *Servers & owners*, including manual marking), manufacturer, model contains, OS version, agent version, domain, VSA tag |
| Software & patching | Program name contains + *installed* / *not installed*, outdated software (has / none), missing OS updates (Critical, Important, any, none missing), patch policy (a policy, *No policy / not reported*, *Not collected*) |
| Custom fields | Up to three rules that must all match, e.g. *Department is TBD* and *Owner is empty* (*Add another custom field rule*) |

All filters combine (every one must match), show as removable chips, and apply to **Export inventory**, saved views and
*Use all devices matching these filters* in Custom fields. A device whose software or OS updates were not collected is
never counted as *not installed*, *nothing outdated* or *none missing*, so these lists never claim more than the data
shows.

**The same device filters on every device list (FLT-02).** *Device health* (Devices list), *Windows updates* (Update
records and Collection coverage), *Software -> Third-party patching* (Outdated installations), *Servers & owners* and
*Patch policies -> Patch failures* have a **Device filters** bar: Site, Group, OS and Last seen in one row, and **More
device filters** for everything in the table above (device scope, role, patch policy, custom fields ...). Each active
filter shows as a chip you can remove; **Clear device filters** removes them all. The filters are in the page address,
so a copied link opens the same devices, and the filters use the same names as on Devices: a link from one list to
another keeps them. The page's own filters (health state, KB, owner, failure type ...) still apply on top. Exports of
Windows update records, collection coverage and patch failures hold the same devices as the list. Summary tiles and
charts at the top of a page still count every device.

On *Device health*, the agent health state (current / old ...) is a health filter; the exact *Agent version* filter is
not offered there.

**Fresh details for one device:** updates, policies, notifications and custom fields are fetched once a day (updates,
notifications) or once a week (policies, custom fields), and only for devices that were online. If you need them now,
for example after patching, open the device and press **Refresh details now** (needs sync permission). The sync starts
straight away and fetches that device's details.

**Do not** treat a device missing from the portal as definitely absent from VSA until the last full sync completed successfully and source mapping is verified.

## 4. Identify out-of-date third-party software

1. Open **Software → Third-Party Compliance**.
2. Select customer, vendor/product (e.g. Chrome, 7-Zip), status `Outdated`, and optional site/group.
3. Review installed version, reference version, catalog revision, reference source, release channel and comparison reason.
4. Use `Unknown` view to investigate unmapped applications, unsupported version schemes or missing catalogs.
5. Export current filtered results for investigation.

`Outdated` means a comparable installed version is below a reviewed catalog reference. It does **not** mean a third-party patch is confirmed applicable/available through VSA, nor does it prove a vulnerability. `Newer than reference` might indicate the catalog is stale. If uncertain, escalate catalog review; do not blindly deploy patches.

## 5. Windows OS updates

Open **Patch Management → Missing Updates** (or Windows Updates). Filter by KB, OS, device, available/installed state and reported severity. The source is VSA X `AvailableUpdates` and `InstalledUpdates` where provided. Some devices may have unsupported or missing update data. Empty data is not equivalent to fully patched.

## 5a. Patching area (PAT-05, PAT-06)

**Patching** in the menu opens the Patching area for the selected customer. The row under the title links its pages: Overview · Status · Errors · Pending · Policies · Windows updates · Third-party. Every page accepts the same device filters as the Devices page.

**Overview** shows:
- **Compliance**: devices that reported OS update data and have nothing available, of those that reported (the same figure as the dashboard), against the target set under Settings.
- **Up to date**, **Pending** (updates available), **Failed** (a patch error in the last 7 days) and **Not reporting** (no OS update data; never counted as up to date). Each device is counted once, in the first of failed, pending, up to date, not reporting that applies.
- **Reboot required**: devices whose Patch state script reported a pending restart (see **Status** below). Without the script it is *—*: VSA X documents no such field.
- **Compliance by** site, group, ring or policy, lowest compliance first. Site and group rows open their pending devices. *Ring* needs a ring custom field, chosen by a super administrator under Settings → Portal → *Dashboard & alerts*.
- **Compliance trend** over 30 days, with *Show trend as table*. It is shown without device filters only.

**Errors** groups patch failures (VSA X notifications) by cause: by the Windows error code in the message (such as 0x80070643), otherwise by the message with device names, dates and numbers removed. Each group shows the code and its documented meaning, the likely cause and a fix from the portal's cause library, how many devices and failures, which sites and groups, the KBs named, first and last seen and a small per-day chart. Filter by type, period, KB, error code or message text. **Show failures** lists the failures behind a group; click a device to see only its errors. **All failures** shows the previous list with charts, saved views and export. Only devices whose notifications were read are counted (shown above the groups). When nothing is found, the page says why: notifications are not read for this customer (an administrator switches them on), none have been read yet, or VSA X sent notifications but none about a failed patch (with how many it sent). In the last case, if VSA X shows failed patches, check the notification settings of the patch policies: patch failures reach the portal only as VSA X notifications.

Super administrators maintain the cause library under **Settings → Catalogs → Patch error causes**: a group whose code has no cause offers **Add a cause**.

**Status** has one row per device. Each row shows:
- pending updates (from VSA X), with critical count and the age of the oldest;
- **Reboot pending**: *Yes, N d* with the reasons under ⓘ;
- **Failing updates**: the newest KB whose last install attempt failed, with its error code, *failed N times* when it failed more than once in 30 days, and the cause and fix under ⓘ;
- the **last install**: from the Windows Update history, or from VSA X when the script has not run;
- when the script last ran. *(stale)* means over 7 days ago.

The tiles at the top count devices with failing updates, reboots pending (and 7+ days), updates pending (and 30+ days), and how many devices the script reported. Use **Show** to list only failing, the same update failed twice or more, reboot pending, pending 30+ days or script data missing. **Export CSV** downloads the rows shown.

Reboots and failures come from the optional **Patch state script**, because VSA X reports neither. To set it up:
1. Download *PatchState.ps1* from the page and follow the steps at its top: create a PowerShell script in VSA X with six Text outputs, and paste VSA X's own *Insert Output Variable Code* where marked.
2. Schedule it daily on the patched devices.
3. Ask a super administrator to add it under Settings → Script collectors with *Patch state script* ticked.

Until it runs, those columns say *Not collected*, never *No*. *Reboot pending since* is when the portal first read it, because Windows does not record when it started. A device's **Patching** tab shows the same values under *Restart and failed installs*.

**History** has two parts. Pick the **Period** (7, 30 or 90 days); the device filters apply to both.
- **Devices with pending updates**: one line per patch policy (or per ring, with **Group pending by**), one point per day with a snapshot. The chart shows the 3 largest groups; the table lists every group with its devices and the pending count on the first and last day. Today's devices are counted, grouped by their current policy or ring.
- **Installed updates**: how many updates were installed each day (*Show installs as a table* for the numbers), and the list with device, KB and title. Search by device, KB or title, and **Export CSV**. Dates are VSA X's *InstalledAt* values as reported (no timezone). VSA X lists what is installed now, so an update removed later is not shown. Installed updates are read only when the source's *Windows update details per hour* is above 0 (an administrator setting on the integration).

**Pending** lists every device with available OS updates: counts by severity, the age of the oldest update (from its release date) and up to 5 KBs, most critical and oldest first. Filter by severity.

## 6. IT Glue reconciliation

Open **IT Glue → Reconciliation**. Filter matched/unmatched/ambiguous configurations. Review source IDs, serial number evidence, and match method. An apparent match is informational until explicitly reviewed. Authorized admins can approve links; ordinary users must not merge or modify IT Glue objects.

## 7. Autotask PSA ticket analysis

Open **Autotask PSA → Tickets**. Filter by customer, status, priority, created/updated period. View ticket details sanitized for the reporting context and follow a source link for full authoritative detail. Device relationships exist only when IDs have been verified or manually approved. Ticket information is read-only.

## 8. Generate and schedule reports

**Reports** has four pages (links under the title and in the menu):

* **Report builder**:
  * *Templates* lists the ready-made reports. Pick one, set its filters and format, and press **Generate**. Templates
    the builder can express also offer **Open in the report builder**, which opens them prefilled so you can change
    them.
  * *Build your own* is the custom builder (below).
* **Saved reports**: your reports and the reports your team shared, marked *Shared* or *Private*. Only the owner can
  share, stop sharing or delete a report, and only custom reports can be shared. When a shared report's owner leaves
  the portal, a user with *Reports* at *Approve* can delete it. Custom reports open in the builder. In grouped reports
  the groups past the first 50 (or past 8 slices in a donut) are counted together as **(others)**.
* **Schedules**: your saved reports with their daily, weekly or monthly schedules and recipients.
* **Downloads**: the reports generated for this customer (download, regenerate from the same snapshot) and the
  scheduled reports delivered to you.

Exports can contain sensitive operational data. Use approved storage and recipients. Download access can expire or be revoked.

### Customize a report, Word format and logos (RPT-02)

Every report can be created as **CSV**, **Excel**, **PDF** or **Word** (an editable .docx with the same parts as the
PDF). Open **Customize** before **Generate** (also on **Patch policies -> Patch report**) to set:

| Option | Effect |
|---|---|
| Title | replaces the report's standard title |
| Introduction | a short note at the start (PDF/Word; Excel shows it on the first sheet) |
| Cover page | a first page with both logos, the title, customer, date and the introduction (PDF/Word) |
| Logos | your company logo and the customer's logo in the page header and on the cover (PDF/Word) |
| Report details page | the page with source, filters, snapshot and limitations (PDF/Word); kept by default |
| Parts of the report | e.g. for the patch status report: Scope, Summary by status, By site, By group, Patch failures, Pending updates, Installed updates |
| Columns | only the columns you tick, in every format (PDF/Word otherwise use a compact standard set) |

**Send this report regularly** saves these choices with the report, so scheduled copies look the same. Scheduled
reports are delivered in the portal (Reports -> Inbox), not by e-mail.

Logos: a super administrator sets your company name, logo, colour and footer line under **Settings -> Reports ->
Report branding**; a customer administrator adds the customer's logo on the customer page -> **Report branding**.

## 8a. Onboarding check (expected device list vs VSA X)

1. Select the customer, open **Onboarding check**, and confirm the snapshot line shows a recent sync.
2. Upload the customer's list (.xlsx or .csv, at most 5 MB). Pick the worksheet and header row, then check the suggested
   column mapping. Map at least one identifier: source device ID, serial, FQDN, hostname, MAC or IP.
3. Review the preview. Malformed values are marked, and formula cells are ignored, never calculated.
4. Start the comparison and open the result. The tiles count each classification. **Not found** means no match in
   this snapshot. It does not prove the agent is missing.
5. Use **Needs review** to resolve ambiguous rows (several devices, or a MAC/IP-only hit) by choosing the right device.
   Your decision is recorded next to the automatic result, which is kept unchanged.
6. Download the workbook (XLSX) or CSV. Wrong-group devices must be moved in VSA X through the approved change process;
   the portal does not move devices.

## 8b. Patch policies

**Are the numbers complete?** If patch policies were not read for every device yet, an amber line at the top says so,
for example *Patch policies read for 940 of 961 devices · 18 not read yet · 3 failed*. Until the next sync finishes,
the totals count only the devices that were read. With sync access you can press **Sync now** in that line. The line
disappears when every device was read. The same line appears on Group moves for custom fields.

**Patch policies** shows which VSA X Patch Management policy each device has. The page keeps these cases apart:

* **assigned**: a policy is assigned to the device.
* **No Policy (explicit)**: someone deliberately configured "No Policy".
* **No Patch Management entry**: VSA X reported nothing for this device. This does not mean "no policy".
* **unknown**: the policy data was not collected.

Devices are counted per policy **ID**. After a policy is renamed in VSA X, devices not read again yet still report
the old name; they are counted under the policy's current name, and filtering devices by either name finds them all.

Policy rules describe configuration, not what was installed. Drift appears only once an administrator-approved
expectation covers the device. Each device's **Policies** tab shows its applied policies and the rules of its patch
policy.

**Policy status** (the first tab) answers "is each policy keeping its devices patched?". One row per policy, plus rows
for *No policy*, *No Patch Management entry* and *Not collected*, so every device is counted once. Each policy shows:
devices, missing Critical and Important OS updates, up to date, no update data, the last update installed on any of its
devices, devices with no update installed in 30 days, devices offline for more than 7 days, patch failures in the last 7
days, devices not on the approved expected policy, and its configuration (schedule, reboot option, number of OS and
software rules, *changed since previous sync*).

The verdict and its reasons (worst first):

| Verdict | When |
|---|---|
| At risk | a device is missing a Critical OS update, patch failures on 20% or more of its devices in 7 days, or its configuration could not be collected |
| Attention | any patch failure in 7 days, missing Important updates, no update installed in 30 days, offline over 7 days, configuration changed since the previous sync, or devices off the baseline |
| Not enough data | none of the above, but update data was collected for fewer than half its devices |
| Healthy | none of the above |

Under each policy name, *Policies read today* or *Policies read N days ago* shows how old the oldest policy read of its
devices is (a device's policy is read again about once a day while it is online). When a row's reads are over a day old,
or were never made, users with the sync permission see **Re-read now**: it reads the policy of every device in that row
again on a sync started straight away (audited). Use it after changing policy assignments in VSA X, for example on a
scope.

Click a policy name, or any number, to list the devices behind it. The same view is a report: **Reports -> Patch policy
status** (CSV, Excel, PDF; can be scheduled). VSA X does not report a policy's deployment runs, so the status is worked
out from what each device reports; it is not a record of what the policy executed.

## 8b2. Lifecycle

**Lifecycle** shows end-of-support dates for operating systems and software, each with its cited source. Click a status tile (End of support, Ends within 180 days, Supported, Unknown) to list all its devices, or click the **Devices** (or **Installations**) number of a release row to list exactly the devices on that release. The list opens below the table and the page scrolls to it; each device name opens the device.

## 8c. Device health

**Device health** groups devices on six dimensions: connectivity, agent installed, agent version, system disk free
space, antivirus and firewall.

* Each dimension covers every device, so its counts add up to the total.
* "Unknown", "not reported" and "not collected" are separate rows. They are neither healthy nor unhealthy.
* Click a row to list those devices.
* All values come from the last VSA X snapshot, not live monitoring.
* The thresholds banner shows whether documented defaults or customer-approved values are in use.

## 8d. Inventory changes

**Inventory changes** compares two complete VSA X snapshots; by default it uses the current one and the one before it.
It lists:

* devices that appeared or disappeared;
* changes to hostname, group, site, OS, agent version, IP addresses and installed software.

The window shown is between the two sync times. It is not when the change happened, and no person is named. If a
section was missing in either snapshot, that device is listed as "not compared" for that section.

## 9. Interpretation reference

| State | Meaning | Appropriate action |
|---|---|---|
| Current | Comparable installed version matches reviewed reference | No version gap detected; not proof of security |
| Outdated | Installed version lower than compatible reviewed reference | Investigate patch applicability using authoritative systems |
| Newer | Installed version higher than catalog reference | Review catalog freshness |
| Unknown | Missing/mismatched reference or comparison failed | Review mapping/source |
| Unsupported | Product/platform not covered by comparison policy | Track as unsupported, not current |
| Excluded | Approved exception recorded with owner/expiry | Review exception at expiry |
| Stale | Source information beyond freshness limit | Re-synchronize or qualify report |
| Data unavailable | API did not provide supported evidence | Do not infer zero findings |

## 9a. Reading the screens

- **ⓘ buttons** open a short explanation (what a column counts, why something is not set up). Click or tap them, or reach them with Tab and press Enter. Escape closes them.
- **How old are these numbers?** Pages built from per-device details (Windows updates, Pending updates, Patch errors, Patch policies, Group moves by custom fields) show a line such as *Windows update details read for all 130 devices · oldest read 2 d ago*. An amber note means some devices have not been read yet, and the totals count only the devices that were. The header shows the last sync for the whole customer. Its ⓘ lists each kind of detail.
- **Many tabs:** when a page has more tabs than fit in one row (for example a device page), they continue on a second row.

## 10. Common questions

**Why doesn't the portal show every workstation?** Check current source mapping, last successful sync, disabled sites, source API permissions, and quarantine errors.

**Why is Chrome marked Unknown?** Product, channel, architecture or version may not map to a reviewed catalog entry.

**Can I deploy patches from this portal?** No; v1 has no vendor write actions.

**Why did this month's historical compliance differ from a new report for the same date?** Historical report uses pinned source and catalog generations; a new run may use a newer catalog unless the user explicitly selects a historical revision.

## Generic installations and group suggestions

On an explicitly marked onboarding group's page, **Suggested destinations for onboarding devices** lists each device and its evidence. Approved subnet matches come first, subnets observed on existing destination devices second, naming-only hints last. Search/paging includes devices with no match. Each hint explains its IP/CIDR or naming token; multiple candidates need review. Click a device to open Operations. Administrators can propose additional destination subnets on the destination group's Network review panel; only approved rules are labelled Approved subnet. See ONBOARDING_SUGGESTIONS.md.

A device may legitimately remain in an onboarding agent group after generic installation. Open its **Operations** tab to see reviewed CIDR-based destination hints, matching reported addresses and any overlapping candidates. A missing match does not indicate incorrect placement. VPNs and shared networks can create misleading matches; check policy inheritance and customer/source identity. Choosing **Use [group]** fills the target only. Portal review records a proposal; an administrator transfers the agent manually in VSA.

## Faster device lists and group navigation

Use Devices search for a hostname, serial, source ID, MAC or IP; typing stays immediate while requests settle. Select a named site or a quick filter, open More filters for group/OS/type/last-seen window, and remove individual active chips. Click Device, Group, OS or Last seen column headers to sort. Columns and Density change presentation; Rows per page, First/Last and Go control paging. Updating rows temporarily stop accepting actions until replacement results arrive.

Open Saved views to name the current filters, visible columns, density and page size. Views are private by default; explicitly share when appropriate. Load a view, Update view to revise your own, or Delete view and confirm. Current presentation also survives a device investigation through its return URL. Exports use the report's defined columns.

Groups & network starts with a searchable group list. Search names, site, organization, source or ID, refine by site/purpose, click a device total for the exact source population, or open a group name for network evidence. The Hierarchy tab retains organization/site/group browsing. Onboarding labels identify legitimate temporary destinations; transfers remain manual.

## Software and Windows-update workspaces

Software opens Overview. Find a product or click a classification/product count to investigate Installations; Exceptions has its own tab and retains administrator controls. Installation search includes name, publisher, version and device hostname. Use Classification and Product to narrow the population, Columns to adjust the table, and Export installations for all matching rows.

**Installed programs** lists everything the source reported as installed, with or without a catalog. **Export
installed programs** (Excel, CSV, PDF or Word) downloads every program with each of its versions: program, publisher,
version, the number of devices with that version and the number of devices with the program. Microsoft and
Windows components (publisher Microsoft, or a name starting with *Microsoft* or *Windows*: Windows parts, Office,
Edge, Teams, Visual C++ runtimes and updates) are left out unless you tick *Include Microsoft and Windows
components*. Choose the **Layout**: *One row per version* (as above), or *One row per program (all versions in one
cell)*, which matches the table on the page (program, publisher, devices and every version written as
*1.0.27.0 · 36*, the version and its device count) for an inventory of the organisation's programs. It uses the search box,
so searching *chrome* exports only matching programs; the table on the page shows the five most common versions,
the export shows all of them. The same report is under **Reports → Software → Installed programs**, where the
device filters (site, group and so on) can narrow it. Versions are shown exactly as reported, without judging whether
they are current; devices whose software list was not collected are not counted.

Windows updates starts with Update records. Search title, KB or device and refine by state/severity. Common updates shows frequent available KBs; click one to open matching records. Collection coverage shows one row per device, including unknown/failed/unsupported evidence. Find device searches hostname/source ID; filter the available-update collection state and page through the complete population. Export device coverage exports these device rows, while Export update records exports device-by-update rows. Summary tiles always describe the full current customer snapshot.

Clicking a device opens its relevant investigation tab. Back to software or Back to Windows updates restores the originating search/page; reload also retains URL filters. Reported zero requires collected evidence; Unknown never means zero. This portal does not deploy patches or establish third-party missing-patch applicability.

## Compliance baselines

**Compliance** (under Overview) checks every device of the selected customer against your own standards. A customer
administrator creates a baseline (for example "Workstation standard") and adds rules: required or forbidden software,
minimum OS version, antivirus and firewall, disk space, days since last seen, agent version, outdated software,
Critical OS updates and patch policy. Each device is *compliant*, *not compliant* (with the failing rules and the
reason) or *unknown* (VSA X did not report the data a rule needs). The score is compliant ÷ (compliant + not
compliant). Select a rule to list only the devices that fail it. Results always reflect the latest snapshot; nothing
is changed in VSA X.

## Third-party patching

**Software → Third-party patching** lists programs with outdated installations (compared with the reviewed software
catalog) and, for each, whether the device's VSA patch policy has a software rule for it. *No rule in policy* and
*No patch policy* are the gaps to act on. *Rule in patch policy* only means the policy is configured to handle the
program: the VSA X API does not report whether the update was actually deployed, so the portal never shows it as
done. Programs without a catalog entry are not compared; a super administrator adds them under Settings → Software catalog, most quickly from the VSA application catalog (the versions VSA's 3rd-Party Patching deploys). Once a program is approved, the portal keeps its version current automatically every day.

## Subnets

**Groups & network → Subnets** lists every subnet seen on the customer's devices (from addresses reported with a
subnet mask): how many devices, which groups and sites they are in, gateway and DHCP use, and whether the subnet is
approved for a site or group. A subnet that spans several groups or has devices *outside* its approved group points
to devices that may be in the wrong group. Customer administrators can propose the main group as the subnet's
approved group with one click; once approved it improves onboarding destination suggestions. Subnets describe what
endpoints report, not the physical network.

## Custom reports

**Reports → Report builder → Build your own** builds any report in four steps:

1. **Data:** devices, device health, patch status, Windows updates, patch errors, patch policies, installed software,
   third-party patching, compliance, device custom fields, sites & groups, subnets, VSA scope fields, alerts,
   inventory changes or script results.
2. **Columns:** tick the columns, in the order you want them.
3. **Filters:**
   * the **Devices** filters (site, group, operating system, and *More device filters*: the same filters as the
     Devices page). Data without devices, such as subnets or alerts, says that device filters do not apply.
   * a **Time range** for data with a date (for example patch errors in the last 7 days).
   * your own conditions, for example *Disk is critical*, *Days since seen ≥ 14* or *Program contains Chrome*.
4. **Sort and output:** sort, **Group by** (counts rows per value) and **Chart** (bar, donut, or line by day for a
   date). The chart has **Show as table** for the exact counts.

**Preview** shows the chart and the first 100 rows; when you change a setting afterwards it says the preview is out of
date. Your unsaved builder work stays when you look at another Reports page or a device and come back (in the same
browser tab); **Start over** clears it. **Generate report** creates the file (Excel, CSV, PDF or Word);
a grouped report exports the value and row-count table. **Save report** keeps the report under *Saved reports*.
Tick **Share with the team** to let everyone with export on this customer use it, and add it to a dashboard.
**Send this report regularly** saves it with a schedule in one step. Every file states its data source, snapshot
time, filters and limitations.

## Monthly customer scorecard

Open the customer and select **Monthly scorecard (PDF)** on the Summary tab, or choose *Customer scorecard
(monthly)* under Reports → Report builder → Templates (also in Excel or CSV) and schedule it monthly under
*Schedules*. It lists the key measures for the customer - devices, health issues, Critical updates, outdated
software and patch-policy gaps, end-of-support systems, compliance scores and network findings - with the value
about 30 days earlier where history exists, and states the date it compares with.

## Cleanup

**Cleanup** (VSA operations) lists housekeeping work for the selected customer: devices sharing a hostname, serial
number or MAC address, agents not seen for a chosen number of days or never, devices in no group or still in an
onboarding group, devices without an agent and devices without a usable serial. Select a category to narrow the
list and download it as a CSV to-do list. Fix the items in VSA X; the list updates after the next sync.

## Status updates and alerts (NTF-03)

The **bell** in the top bar shows how many updates you have not read. Click it for the latest eight: click one to open
its page (it is marked read and its customer selected), **Mark all as read**, **See all updates** or **What I follow**.
Keyboard focus moves into the panel when it opens; Escape, a click elsewhere or tabbing out of it closes it.

**Status updates** (the page behind the bell) has three tabs:

- **Updates**: everything you were told about, newest first, with *Unread only* and *Mark all as read*.
- **What I follow**, for every customer you can see:
  - *New alerts*: a dashboard alert appears for a customer (for example low disk space), after a sync;
  - *Finished syncs* and *Failed syncs* (a failing source is announced once, until it succeeds again; a sync paused
    by a rate limit resumes by itself and is not announced);
  - *My finished jobs*: a report, group move, custom field change or onboarding check you started;
  - *Approvals waiting*: a group move or custom field change waits for you (only if you may approve, and never for
    your own request);
  - *Scheduled reports*: a scheduled report you receive is ready. If a scheduled report fails, only its owner is
    told (under *My finished jobs*); the people it is sent to are not.

  A group-move batch sends one update when it ends (for a batch of suggestions: how many wait for approval; for a
  batch of moves: how many of the devices moved), not one per device. A dashboard alert that disappears and comes
  back within 7 days is not announced again.

  By default you follow failed syncs, your finished jobs, approvals and scheduled reports.
  **Send me a daily email digest** emails you once a day the updates you have not read yet (titles and links only,
  never report data), only for the kinds you still follow. It is available when an administrator has set up email
  under Settings → Portal → Email (SMTP) and your account has an email address.
- **My watches**: choose a customer and what you want to hear about: a new device, a device not seen for a number of
  days, a disk turning critical, a program appearing (for example remote-access tools), a compliance score dropping
  below a percentage, a restart pending for more than a number of days, or the same update failing twice on a device
  (the last two need the Patch state script). After each sync you get one update per watch listing only what is new since the last check.
  Pause or remove a watch at any time.

## All customers

**All customers** (Overview) shows every customer you can access side by side: devices, offline devices, critical
disks, antivirus issues, Critical updates, outdated software, the lowest compliance score and whether the data is
up to date. Click a column to sort, download the table as CSV, or select a customer to open its Summary.

## Automation

**Automation** (VSA operations) shows how VSA X workflows ran on the selected customer's devices: runs, failures and
success rate per workflow, and each failed run with the device and the step that failed. Pick a workflow to see only
its runs. Super administrators also see the catalog of tasks and workflows. VSA X does not report scheduled *task*
results through its API, so those are not shown. Add the alert "An automation workflow fails on a device" under
Alerts → My watches to be told about new failures.

## Script data

VSA scripts can report values the inventory does not have (for example BitLocker state or local administrators). A
super administrator selects such scripts under **Settings → Script collectors** and lists which output variables to
keep. The values appear on the device page (**Script data**), can be used in compliance baselines ("A value collected
by a VSA script matches") and in custom reports ("Script results"). Tick **Patch state script** for the portal's
*PatchState.ps1*: its variables are filled in for you and its values feed Patching → Status (one per source).

## Details from VSA (organisation, site and group custom fields)

Custom fields set on the VSA organisation, its sites and groups (for example contract tier or site contact) appear
on the customer page as **Details from VSA**, and in custom reports ("VSA custom fields (organisation, site, group)"). Only field
names approved for that customer under the custom-field allowlist are read and stored; nothing is requested until a
name is approved.

## Scopes and patch global rules

Super administrators see, under **Automation → Catalog**, every VSA scope with what it matches, how many devices it
covers and which tasks or workflows use it (scopes used by nothing are flagged), plus the tenant's patch global rules.
A global software rule counts as third-party patch coverage ("Global rule") for devices that have a patch policy
assigned. This is configuration only: whether VSA deployed an update is not available from the API.

## One authorization

Administrators do things in one step (since 2026-11-24): what you save takes effect straight away and is recorded in
the audit log as proposed and approved by you. This covers expected subnets, health thresholds, patch policy
expectations, approved custom field names, software lifecycle entries, catalog imports and aliases, custom field changes
and group moves. Buttons therefore say **Add**, **Save** or **Move** rather than **Propose**. Engineers still suggest
changes that need an administrator, and a customer administrator's source mapping waits for a super administrator. If
your server is set to require a second approver, the screens say **Propose** and a different administrator approves.

## Moving devices to another group

**Administrators move in one step** (since 2026-11-24). No proposal, approval or verify step:

- **One device:** open the device → **Operations** → pick the destination (or press a suggested group) → **Move in VSA
  X…** → **Move now**. The result appears right there (*Moved in VSA X*, or why not).
- **Onboarding:** on an onboarding group's *Destinations* view, each destination lists its devices with tick boxes:
  tick **Move N devices to <group> in VSA X now** and press **Move N devices now**. Progress and the result per device are
  shown; if VSA X answers OK but does not apply moves, it stops after the first device.
- **A list of devices:** **Group moves → Move a list**. Paste device names, serial numbers or VSA device IDs (one per
  line) or upload a TXT, CSV or Excel file (a column named Hostname, Serial, FQDN or Device ID is used, otherwise the
  first column), choose **Move to group** and press **Check list**. Each line shows what happens: *move*, or *skipped*
  with the reason - **not in VSA X (not onboarded)**, already in the group, in another VSA organisation, several devices
  match (use the device ID or serial), listed twice, or the inventory is out of date (press **Sync now** first). Nothing
  is recorded or sent by the check. Administrators then press **Approve** and choose one of three: **Apply** moves the
  devices now, **Download python script** gives a script that moves the same devices from a workstation the firewall
  allows (nothing is sent from the portal; it asks for the API token when it runs), **Discard** clears the list without
  moving anything. With **Apply**, each device is moved with the same one-device step (recorded, audited, read back), progress and the
  result per device are shown, **Stop after the current device** is available, and the list stops at the first *answered
  OK but did not apply* result. Engineers (or when moving is switched off) record the moves as suggestions with a reason
  instead.
- **Engineers** cannot move devices; they press **Suggest move** (with a reason). Suggestions wait under **Group moves**,
  where an administrator selects them (header box selects all) and presses **Move in VSA X (N)** or **Reject (N)**, or
  opens one and presses **Move in VSA X…**. A note is optional.

Every step is still recorded in the audit log (proposed, approved with `self_approved`, sent, result). When the server
requires a second approver (`REQUIRE_SECOND_APPROVER=true`) or moving is not switched on for the integration, the
portal falls back to suggestions and approvals and says why.

When execution is enabled for the VSA X integration, an approved proposal shows **Execute move in VSA X…** under
**Group move proposals → Review proposal**. An administrator with approval permission (not the requester when a second approver is required) confirms the
move; the portal sends it to VSA X once and then reads the device back:

- **Moved in VSA X** - VSA X accepted it and the device now reports the destination group.
- **Not confirmed yet** - VSA X accepted it but the device still reported the old group; press **Verify in VSA X** later.
- **Outcome unknown** - VSA X did not answer clearly (the reason is shown). It is not sent again automatically;
  press **Verify in VSA X**.
- **Not moved** - VSA X refused it (propose again if needed), or reading back showed the device still in its old
  group: then **Execute move in VSA X…** is offered again, because sending the same move again is safe.
- To check many sent moves at once: **Group move approvals → Sent, not confirmed**, tick the header box and press
  **Verify in VSA X (N)**. Each device's group is read back; nothing is sent again.
- **Not moved - VSA X answered OK but did not apply the move** - the device is still in its old group although VSA X
  said OK. Usually the API token may not move devices, or a proxy/firewall in front of VSA X answers instead of the API.
  An administrator fixes that, then sends the move again. A bulk move stops at the first such answer.
- **Nothing was sent** - the portal server could not reach VSA X (for example its name could not be looked up). The
  message says why; the move stays approved and can be sent again once the server can reach VSA X.

Execution is refused when the approval is older than 24 hours, the device has changed group since it was proposed,
the destination group is no longer active, or the inventory is stale. When execution is not enabled the page says why,
and the move can still be made manually in VSA X.

## Group moves by custom fields (GMP-01)

When each device carries custom fields that say where it belongs - for example **Ministry** (the VSA X site) and
**Department** (the agent group) - **Group moves -> By custom fields** proposes the right group for every device.

1. **Setup** (administrators, once per customer): choose the *Site field* and the *Group field* from the approved
   custom fields (Customer -> Custom fields) and press **Save**. The group field may be left empty.
2. For each device the portal reads the two values from the last sync and finds the **site** whose name is the same
   text, then the **group of that site** whose name is the same text. Upper/lower case, accents (Greek capitals have
   none), punctuation and extra spaces are ignored; nothing is guessed.
3. Each device shows what would happen:
   - **move** - its values point to another group; ticked by default.
   - **choose group** - it has a site value but **no Department**: choose one of that site's groups in the row.
     *Group not found* and *several groups* also offer the site's groups.
   - **in place** / **right site** - already in the group, or in the right site with no Department (it stays).
   - **site not found** - no site has that name. Map it once under **Mappings** (for example *MoF* -> *Ministry of
     Finance*); the mapping is reused for every device.
   - **no site value**, **not read** (custom fields not collected in the last sync), **out of date** - nothing proposed.
4. **Mappings** (GMP-02) lists every combination of the two values (for example *Ministry* = *MoF*, *Department* =
   *IT*) that does not point to exactly one agent group, most devices first. For each, choose the **agent group** from
   the list (groups are listed under their site) and press **Save**; the combination is used for every device with
   these values from now on. The portal **suggests** a group and preselects it, with a score and the reason: same
   name, an abbreviation of the name's initials (*DRCOR* = *Department of Registrar of Companies and Official
   Receiver*), similar spelling, Greek compared in Latin letters, or *N of M of these devices are in it now*. Check
   the suggestions, then **Save N chosen mappings** saves them all. Saving a mapping moves nothing. **Remember** in a
   device row saves the same mapping. Saved mappings are listed (and deleted) under **Mappings**.
   If the page says custom fields were read for only some devices, the others are read by the next sync (each sync
   now reads every due device, up to the source's *Custom fields per hour* limit; DSF-01).
5. Administrators press **Approve**, then **Apply** (each device is moved with the normal one-device step, recorded and
   read back), **Download python script** (each device to its own group, run from a workstation the firewall allows;
   it asks for the API token) or **Discard**. Engineers suggest the moves with a reason instead.

The list shows **To do** first (moves and rows that need a group); the other views show devices already in place, site
values not matched and devices with nothing proposed. Saving the setup, mappings and script downloads are audited.

## Match by name and Rings by name (NPS-01, NPS-04)

Both compare the **whole name, to the last letter** (upper/lower case and a domain such as `.dmrid.local` are
ignored): each line selects only the device with exactly that name, never other devices that start the same way
(`insrasprou` finds `INSRASPROU`, not `INSRASPROU1`). The one exception is a name VSA X stores cut to the Windows limit
of 15 characters: `MCWDCAL2CKALAPODAS` also finds a device stored as `MCWDCAL2CKALAPO`. In a CSV or Excel file the
names come from the name column (Hostname, Computer name, Name, FQDN…); a line with only a serial number or device ID is
shown as *No name on this line* and is never compared with device names.

- **Group moves -> Match by name**: paste the names (one per line) or upload TXT, CSV or Excel, choose **Move to
  group** and press **Check list**. Each device shows its current group and the result: *move*, already in the group,
  another organisation, not in VSA X, or **not in an onboarding group**: Match by name only moves devices that
  are still in a group marked *Use as an onboarding group* (Groups & network -> the group); when no group is marked, the
  page says so and moves nothing. Untick the devices that should not move. Then move the ticked devices exactly as in
  *Move a list* (engineers suggest them instead).
  **Download python script** (after **Approve**) is offered here too and contains only the ticked devices (the portal
  re-checks the list, including the onboarding rule, when it builds the script).
- **Custom fields -> Rings by name**: choose the **Ring field** (preselected when one
  field with a value list has "ring" in its name) and the **Ring**, paste or upload the names and press **Check list**. Servers are listed as
  *excluded* and never changed. **Prepare ring change for N devices** opens a normal custom field job: it shows each
  device's current ring (Assign / Update / Already correct) before anything is written, an administrator applies it,
  and each value is read back.

The check itself records and sends nothing.

## Custom fields (assign VSA X custom fields to workstations)

**VSA operations → Custom fields** sets an existing VSA X custom field (for example *PatchRing*) on workstations.
Only fields an administrator made editable are offered; the value box matches the field type (text, number, true/false,
date).

1. **Choose the devices.** *Device assignments*: filter and tick devices (the selection stays while you page), or use
   all devices matching the filters. *Import list*: paste names (one per line, or separated by commas or semicolons) or
   upload TXT, CSV or Excel and map the columns (device ID, serial, FQDN, hostname, expected site/group, optionally a
   value per device).
2. **Review the matches.** Matched, not found, several matches (choose the right device), duplicate, invalid, another
   customer, or not a workstation (servers are excluded). Nothing is changed yet. When no line needs a choice, the
   preview starts by itself; otherwise choose the devices and click *Preview changes*.
3. **Preview.** The portal reads the current value from VSA X for every device: *Assign* (no value set on the
   device; an inherited organisation/site/group value is shown and left unchanged), *Update* (a different value is set
   on the device), *Already correct*, *Requires review* (could not be read) or *Blocked*.
4. **Apply (administrators only).** Engineers prepare and preview a job; a customer administrator then opens it under
   from **Waiting for you to apply** at the top of the Custom fields page, checks the preview and applies it with one
   **Approve** (the text above it names how many devices change and how many have a different value that will be
   overwritten). Approve then offers three choices: **Apply** sends the change to VSA X now; **Download python script**
   gives a script with exactly the devices to change, to run from a workstation the firewall allows (it asks for the
   API token when it runs; nothing is sent from the portal and the job stays open); **Discard** cancels the job.
   A preview older than 30 minutes is refreshed automatically when the job is opened. When you are an administrator, **Apply** also approves the job (one step); it only waits for a second administrator when the server requires one (`REQUIRE_SECOND_APPROVER`). Progress is shown; **Stop job** ends the job at once (devices not started are not sent; a device being sent at
   that moment shows *Unknown outcome* until Retry failed reads it). A job for the same field that is still running
   blocks a new one: the message names it, open it from *Assignment history* and press **Stop job**.
   **Discard** removes a prepared job from the list; jobs marked *nothing to apply* (every device already correct) can
   all be closed with **Discard N with nothing to apply**. If 3 updates in a row are answered OK but not applied (a
   firewall in front of VSA X), the remaining updates are not sent and show *Skipped*; use **Retry failed** once the
   firewall is fixed. If VSA X cannot be reached, the job stops as failed instead of staying on *Applying*.
5. **Results.** *Verified success* only when the value was read back from VSA X. *Unknown outcome* means VSA X did not
   answer clearly; the change is never sent twice. Download the results (Excel with Summary, Successful, Skipped, Failed,
   Not found and Ambiguous sheets, or CSV), and *Prepare a new job for the failed devices* if needed.

**Placeholder for all devices (for example "TBD").** Use this to put a custom field on every workstation before the
final values are known:

1. Open the **Placeholder for all devices** tab, choose a text field, keep the value *TBD* (or type another), and
   optionally limit it to one site or group. The page says how many devices will be checked.
2. **Review devices** prepares the usual preview. Only devices with **no value** get the placeholder. A device that
   already has any value, set on the device or inherited from its organisation, site or group, is shown as *Already
   has a value; left unchanged* and is not touched. Servers are never changed.
3. Apply it as usual. A value someone sets in VSA X after the preview is also left alone (the device is re-read just
   before each write).
   If there is no **Approve** button and the job says *Nothing to apply*, every device already shows a value; the list says why.
   *Has a value from the organisation, site or group* means VSA X sets the field above device level (or for the whole
   field), so those devices are left alone. To put the placeholder on them anyway, use *Device assignments* (it sets a
   device value; the inherited value stays in place).

**Find devices by a custom field.** On **Devices → More filters**, and above the device list in *Device assignments*,
**Filter by custom field** with a condition: *is empty*, *is empty or…*, *is…* (for example *TBD*), *has a value other
than…*, *has any value*, or *was not read in the last sync*. To set the final values, filter the field *is… TBD*, tick
*Use all devices matching these filters*, enter the final value and review. The filter uses the values collected by the
latest sync, so it lists only field names a customer administrator approved under **Customer → Custom fields** (only
those values are collected). Devices whose values were not read are never counted as empty. After a job, the devices it
changed are re-read on the next sync.

A job holds at most 5,000 devices (`CUSTOM_FIELD_MAX_JOB_ITEMS`); for a larger customer, run the placeholder per site.

The device page has a **Custom fields** tab with the editable fields' current values and the same reviewed change for that
one device. **Assignment history** lists every job. The portal never removes a custom field or changes organisation,
site or group values.

## Servers & owners

**Servers & owners** (Software & patching) shows the selected customer's servers, who owns them and what each needs:
available OS updates (Critical and Important first), whether a patch policy is assigned, outdated programs, whether the
operating system is out of support or ending soon, and devices not seen for more than 30 days. "Action needed" says it
in words; tick **Needs attention only** to see just those.

- **Which devices are servers:** devices whose operating system name contains "Server" are detected automatically.
  Choose **Show → All devices** to mark others (for example Linux servers) with **Mark as server**, or use
  **Not a server** for a detected device. **Use detection** returns a device to the automatic rule.
- **Owners:** on **Owner groups**, add a group with the owner's name and email, then select servers on the Servers tab
  and **Assign owner**. Customer administrators can change markings and owners; everyone with access can view them.
- **Informing owners:** **Report (PDF)** produces *Server patching - <group>* for that owner (also available under
  Reports as "Server patching by owner", for all owners or servers without an owner). **Email owner** opens your mail
  program with a summary of that owner's servers that need attention; attach the PDF and send it yourself.
- **Every month:** **Schedule monthly** on an owner group produces that owner's PDF on the 1st at 07:00 (your time
  zone); it appears under Reports. Change or stop it under **Reports → Definitions & schedules**. On the Reports page
  the *Server owner group* filter lists the customer's owner groups.
- The customer **Summary** shows a *Servers* card, and the monthly scorecard has a *Servers* section (servers needing
  patching or an upgrade, servers without an owner).

Markings and owners exist only in this portal; nothing is changed in VSA X.

## Applying custom fields from an allowlisted workstation (CFA-12)

If a custom field job finishes with devices that VSA X answered OK for but did not change - usually a proxy or web
application firewall in front of the VSA X API answering instead of the API - the job shows **Download apply script
(Python)** (administrators only). Run that script from a workstation that is allowed through the firewall:

1. Install Python 3 and `requests` (`pip install requests`).
2. Run it: `python3 apply-custom-field-*.py`. The script asks you for the VSA X API token id and secret on your own
   workstation (the secret is hidden as you type). The token is never written into the file and never fetched from the
   portal or any server. (For an unattended run you may instead set `VSA_TOKEN_ID` and `VSA_TOKEN_SECRET` in the
   environment first; the script uses those when present.)

The script uses the documented VSA X API, reads each device's current value first (so it is safe to re-run and skips
devices already correct), writes the new value and reads it back to confirm. It never disables TLS and never tries to
evade the firewall - it simply runs the authorized call from a host the firewall permits. If it still reports "answered
OK but the value is still ...", ask your security team to allowlist the portal's write calls (see the administrator
guide).

## Predefined custom field values (CFV-01)

To avoid typos when assigning a custom field, a super administrator can give a **Text** field a fixed list of values:
**Custom fields -> Field overview -> (the field) -> Add a value list**, one value per line (for example `Ring 1`,
`Ring 2`, `TBD`), then **Save values**. After that, everywhere you set that field - Device assignments, Placeholder for
all devices, and the device page - you pick the value from a **dropdown** instead of typing it, and the portal rejects
any value that is not on the list. Leave the list empty to go back to free text.

## Patch failures (PFL-01)

**Patch policies -> Patch failures** shows OS and third-party patch failures that VSA X reported as device
notifications: how many, on how many devices, per day, per patch policy, the devices with the most failures and the most
common failure messages. Below that, search the failures by type (All / OS / Third-party), period, message text (for
example a KB number, a product such as Chrome, or an error code like 0x80070643) and patch policy; save the search as a
view (it then appears as a quick-view chip), export it, or press **Open these devices in Devices** to combine it with
any other device filter. **Devices -> More filters -> Patch failures** offers the same as a device filter, and
**Reports -> Patch failures (OS and third-party)** produces a CSV, Excel or PDF that can be scheduled.

A notification counts as a patch failure when its text names a patch or update and a failure; it is "OS" when it names
a Windows update (KB number, cumulative/security/feature update, ...), otherwise "third-party". Only devices whose
notifications were collected are covered (see "Notifications collected"), and notifications are kept for the
notification window (14 days by default).

## Device scopes (SCP-01, SCP-02)

**Patching & software -> Device scopes** lists your **VSA X device scopes**, such as **_Ring0** (badge **VSA X**). They
are read from VSA X on every sync, and VSA X itself says which devices each contains, so the devices match VSA X exactly.
A scope appears for a customer when it contains at least one of the customer's devices; its rules are shown read-only -
change them in VSA X. Scopes deleted in VSA X disappear after the next sync.

Select a scope to see its **patch status**: devices Failed / Pending / Up to date / Not reported (same meaning as in the
patch status report below), OS updates pending, patch failures, outdated third-party programs, and the devices that need
attention first. The links open the scope's devices, its patch failures or its full patch report. You can also pick
**Device scope** on Devices (More filters), Patch failures, Patch report and Reports.

For a device set that does not exist in VSA X, engineers and administrators can press **New portal scope** (badge
**Portal**) and use the same kind of rules as VSA X:

| Section | A device matches when |
|---|---|
| Tags | it has any of the tags (**Match all**: every tag) |
| System type | it is one of the chosen types (Windows, Windows workstation / server, Linux, Mac) |
| Name or description contains | its name or description contains any of the words |
| Custom field rules | the rules match (**Match all** by default, otherwise any); only approved custom fields |
| Context | it is in one of the chosen sites or agent groups |

Every section you fill in must match; empty sections do not restrict. The preview shows how many devices match before
you save.

## Patch status report (PRP-01)

**Patch policies -> Patch report**: choose the scope - all devices, a site or a group, and workstations, servers or
both - then the format (Excel, PDF or CSV) and press **Create report**. For any other scope, filter the device list on
**Devices** (any filter or saved view) and press **Patch report** there. To receive it regularly, pick **Patch status by
device** under **Reports** and use **Send this report regularly**.

Each device gets one row: OS updates installed (with the latest install date) and pending (Critical / Important), OS and
third-party patch failures, outdated third-party software, its patch policy and an overall status:

| Status | Meaning |
|---|---|
| Failed | at least one OS or third-party patch failure alert |
| Pending | no failure, but OS updates the device's patch policy approves are waiting (the policy's approve rules by severity; Critical and Important when the policy is not known) |
| Up to date | OS update data collected and no approved update pending or failed - optional updates (drivers, optional, feature) and outdated third-party programs are listed in their own columns but do not count |
| Not reported | OS update data was not collected for the device - never counted as up to date |

The report starts with the scope, a summary by status and totals per site and per group (with a compliance %). The
Excel file also lists every pending update, installed update and patch failure; the PDF lists the failures.

## Users & permissions (USR-05, super administrators)

**Users & permissions** in the side menu opens **Settings → People & access**.

- **Users** lists everyone with their permission set (or *Per-customer roles* when they have none), the customers
  they belong to and whether they are active. **Edit** chooses a permission set and lets you change single
  features for that user; a row that differs from the set says *changed from set*. Choosing *Per-customer roles*
  puts the user back on the role of each customer membership. **Disable**/**Enable** blocks or restores sign-in.
- **Delete** asks you to type the user's email. An account nothing refers to is removed. An account that appears
  in the audit trail or other records is anonymised instead (name and email replaced, sign-in and customer access
  removed) and disappears from the list. You cannot delete yourself or the last super administrator.
- **Permission sets** lists the saved sets and how many users have each. Each set gives View, Act or Approve per
  feature: Patching, Devices, Sites & groups, Networks, Reports, Group moves, Rings, Data & sync and Customer
  settings. Everyone can view every area of their customers; each row lists what Act and Approve add. Built-in sets
  (Read only, Technician, Senior technician, Customer administrator) can be edited but not deleted; a set that users
  still have cannot be deleted.

A set applies to every customer the user is a member of. Which customers a user can see is still set in each
customer's **Members** tab.

## Deleting a customer permanently (USR-06, super administrators)

Open the customer, **Details** tab. First set **Status** to *archived* and **Save changes**. Then **Delete
permanently** appears: type the customer code exactly (for example `ACME`) and choose **Delete customer**. A
progress bar shows the delete running in the background; when it finishes the customer is gone from every list.
All of the customer's data (devices and history, patch and policy data, reports and downloads, schedules, settings,
source mappings and members) is removed and cannot be restored. The audit trail is kept. If the delete stops with
an error, the data already removed stays removed and the customer stays archived; run the delete again.

## Devices area (stage 6)

The Devices pages share one row of links under the title: **All devices**, **Issues**, **Health**, **Servers**,
**Changes**, **Cleanup**, **Notifications** and **Scopes**.

**Issues** counts the devices that need attention: low disk space (below the approved disk warning level),
offline or never seen (choose the number of days), agent not installed, no agent group, and missing data (software
or OS updates not collected). Select a tile to open the device list with that filter; remove the *Issue* chip to
go back to all devices. Pending reboot is not collected from VSA X, so it is shown as not available. A device
that did not report its disks is never counted as low on disk; the *Low disk space* tile says how many devices did
not report disks, so 0 does not mean every disk is fine.

A **device page** opens on **Summary**: status (seen recently, offline, stale or never seen), site and group (each
opens the device list for that site or group), ring (the value of the ring custom field set in Settings), patch
policy, system-disk free space, IPv4 addresses and last seen. Anything VSA X did not report says *Not reported*.
**Open in VSA X** is not available: Kaseya does not document a console address for a device. The **Patching** tab
shows the device's OS updates and its patch errors; **Changes** opens the Changes page searched for this device's
hostname (the Changes page also has a **Device** search box). The old *Overview* tab is now **Details**.

## Sites & groups (stage 6)

**Sites & groups** opens on the organisation → site → group **Hierarchy**. Each row shows devices, compliance (devices
with no OS update available, of those whose updates were read; *Not reported* when none were), failed patches, low
disk, offline (choose the days), no agent and wrong placement (devices whose custom fields point to another group;
*Not set up* until a placement rule is saved under Group moves). Every number opens the devices behind it with the same
rule; compliance opens the devices with missing updates. **Group list** is the searchable list of groups. A group's
page shows its **Patch status**, with a breakdown by ring when a ring field is set, marks onboarding groups, and keeps
its network evidence. Subnets per site and group are under **Networks**.

## Networks (stage 6)

**Networks** (Operations menu) has three tabs. **Subnets** lists the subnets derived from the addresses and masks the
devices report, with the groups and sites using each one. **Unexpected subnets** shows only the subnets that are not in
any approved subnet. **Expected subnets** lists every expected subnet with its state; users with the networks
permission approve, reject or retire them there (proposals are also made from a group's page or the Subnets tab).
Subnets are derived from what devices report; they are not discovered topology or VLAN data.

## Placement (stage 6)

**Placement** (under Group moves) lists every device with its current group and what three kinds of evidence say about
where it belongs, strongest first: **Subnet** (an approved subnet of a group, then a subnet seen on another group's
devices), **Custom fields** (the placement rule, if one is saved) and **Name** (the start of the hostname, compared with
other groups' devices). The **Suggestion** column says *Move to …* only when all the evidence that names a group agrees;
when it disagrees it says *Conflicting evidence* and you decide. *In place* means the evidence agrees with the current
group; *No suggestion* means nothing points anywhere, which is not evidence of a wrong group. When a ring field is set,
the ring most devices of the suggested group use is shown. **Propose move** opens the usual move step; **Assign ring**
opens Rings. Links from the Sites & groups *Wrong placement* column open this page filtered to that group.

## Group moves and Rings (stage 6)

The Group moves pages share one row of links: **By list**, **By name** and **By custom fields** (for users who may
propose moves), **Onboarding destinations** (the onboarding groups, whose pages suggest destinations),
**Placement**, **History & jobs** (suggestions, results and running jobs) and **Onboarding check**.

**Rings** puts devices in patch rings by setting the ring custom field in VSA X, with the same preview, confirmation
and verification as other custom fields: **Rings by name**, **Device assignments**, **Import list** and **History**.
Other custom fields stay on the **Custom fields** page.

In the menu, **Rings** has two pages: **Ring assignments** (the ring tools) and **Custom fields** (every other
editable custom field). Old bookmarks keep working; the old subnets view of Groups opens **Networks**.
