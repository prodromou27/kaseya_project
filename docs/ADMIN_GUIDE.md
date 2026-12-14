# Administrator guide — intended workflows

## Remediation rollout notes — 2026-11-14

The internal group-move workflow adds `customer.group_move.propose` (engineer/admin/global admin) and `customer.group_move.approve` (customer/global admin). A reviewer must differ from the proposer even when legacy single-admin catalog approval is enabled. Proposed content and final decisions are database-immutable and audited. There is no execute action or vendor write credential in this implementation.

Device syncs read an organisation's devices page by page. When VSA X reports a different total part-way through (devices added or removed meanwhile), the sync now starts the read over with a fresh staged snapshot, up to two more times (`CRAWL_RESTARTS` in `apps/integrations/sync.py`); each restart is audited as `sync.crawl_restarted` and costs one more read of the organisation's device pages. Only if the total keeps changing does the run fail with `source_changed_during_crawl`; published data is untouched in every case. No migration.

FIX-01 adds `integrations 0021_sync_run_started_index` (one index on sync runs by integration and start time; additive, built during `migrate`). Rollback: `manage.py migrate integrations 0020` drops it, or the old code simply ignores it. **Send test email** is now limited to 5 per minute per administrator (`SMTP_TEST_THROTTLE_RATE`, default `5/min`), and a server that refuses, times out or cannot be reached always gives the same message. On start-up the portal checks `PORTAL_TIME_ZONE`: an unknown name (for example a typo) stops `migrate` and the server with error `core.E001` instead of failing later in the scheduler.

GMP-01 adds the additive migration `inventory 0020_placement_rules` (placement rule and mapping tables); run `migrate` with the release. Rolling back the application leaves the tables unused.
GMP-02 adds `inventory 0021_placement_pairs` (adds a text column that is blank by default; additive). Proposals only cover devices whose custom fields were read.
PAT-03 adds `core 0003_portal_ring_field` (one blank text column, additive): **Ring custom field** under Settings → Portal → *Dashboard & alerts*, the custom field whose value is a device's patch ring (for example *Patch Ring*). The field must be on the customer's custom-field allowlist, otherwise its values are not read and every device shows *(no value)*. Rollback: `manage.py migrate core 0002`. DEV-03 also shows this value as **Ring** on each device page's Summary (*Not reported* when no ring field is set or custom fields were not collected for the device).
PAT-01 adds `patching 0005_patch_error_cause` (one new table, additive): the **patch error cause library**, seeded with 30 common Windows Update and system error codes (meaning from Microsoft's published references, each with its reference link; likely cause and fix are general guidance). Every signed-in user can read it; super administrators add, edit and delete rows under Settings → Patch error causes (`/api/v1/patch-error-causes/`), audited as `patch_cause.created|updated|deleted` (the code; an edit also lists the changed field names, never the texts). Only failure codes (`0x8…`) can be added. **Restore deleted built-in causes** (`POST /api/v1/patch-error-causes/restore-built-in/`, audited `patch_cause.restored` with the count) adds back deleted seed rows and never changes existing rows. The seed runs once and never overwrites an edit. Rollback: the old code ignores the table; `manage.py migrate patching 0004` removes it.
OPS-02 adds `core 0002_portal_settings` (one settings row; additive): **patch compliance target** (default 95%, 50–100) and **days before a device counts as stuck in onboarding** (default 14, 1–365), via `GET/PATCH /api/v1/system/portal-settings/` (super administrators; saving is audited as `system.portal_settings_saved`) and Settings → Portal → *Dashboard & alerts*. Rollback: the old code ignores the table; `manage.py migrate core 0001` removes it.
OPS-01 adds `alerts 0003_issue_state_ack` (two new tables: when each dashboard alert was first seen per customer, and each user's acknowledge/snooze; additive). Acknowledge, snooze and restore are audited (`issue.acknowledged`, `issue.snoozed`, `issue.restored`). Any member who can read the customer, viewers included, may acknowledge or snooze: it only hides the alert for that person (approved 2026-12-04; the permission sweep lists `/issues/` as a personal route). Rollback: the old code ignores the tables; `manage.py migrate alerts 0002` removes them.
FRM-01 adds `accounts 0003_user_preferences` (a per-user preferences column, empty by default; additive). Rollback: the old code ignores it.
DSF-05 adds `core 0001_smtp_settings` (one new table, additive). **Email (SMTP)** is under Settings → **Portal** → *Email (SMTP)* (super administrators): server, port, security (**STARTTLS** or **SSL/TLS** only; plain SMTP is refused and certificates are always verified), username, password, From address and on/off. The password is encrypted with `CONNECTOR_ENCRYPTION_KEY`, is never shown again (leave it empty to keep it; tick *Remove the saved password* and save to delete it, for a relay that needs no sign-in) and never appears in the audit log. **Send test email** sends to your own address; saving and testing are audited (`system.smtp_saved`, `system.smtp_tested`, only the changed field names and the error type). The firewall must allow the API and worker containers to reach the relay on its port. Rollback: the old code ignores the table.
DSF-02 adds `integrations 0020_sync_schedule_times`: every existing sync schedule gets the daily times 06:00, 13:00 and 19:00 in the portal time zone (`PORTAL_TIME_ZONE` in `.env.prod`, default `Asia/Nicosia`; storage stays UTC). Its current next run is kept, then the times apply. Change or clear the times under Settings → Sync schedules (an empty list returns to the hourly interval). Rollback: the old code ignores the column and keeps the interval.
DSF-01 adds `integrations 0019_hourly_detail_allowance`: the four per-device limits on an integration are now **per hour per VSA X endpoint**, shared by all syncs (scheduled and Sync now). The migration raises every existing limit between 1 and 2,999 to 3,000, so the next sync reads every due device; 0 stays off. Lower a limit only if other tools share the API token. Rollback: the old code reads the same columns as per-sync caps of 3,000, which is still within VSA X's documented 3,600/hour.

Apply additive inventory migrations `0009_group_move_proposals` and `0010_guard_group_moves` with the API/worker release. The preferred application rollback retains these tables to preserve proposal/audit history. Review [deployment and rollback](CODEX_DEPLOYMENT_AND_ROLLBACK.md), [security gates](CODEX_SECURITY_REVIEW.md) and [actual verification](CODEX_VERIFICATION.md) before an approved staging rollout.

`benchmark_inventory` (add `--related` for software/patch/server data, see `CODEX_PERFORMANCE.md`) is a development-only synthetic tool, restricted to a new `bench_*` database and explicit acknowledgement. Never run it against the application database. The QA-only login throttle override used in browser tests is not a production recommendation.

**Status:** Functional specification for the portal administration UI and runbooks. Screen labels/routes are targets until implemented. Do not use this as a claim of deployed functionality.

## 1. Responsibilities and roles

- **Super administrator:** instance settings, identity and security policy, integration credential references, global customer mappings, audit access.
- **Administrator:** scoped customer setup, engineer memberships, source-to-customer mapping review, schedules/catalog approvals within delegated rights.
- **Engineer:** authorized customer read/search/report and manual read-only sync if permitted.
- **Viewer:** assigned customer read access; exports only with explicit permission.

Every administrative change must produce an audit event with actor, target, timestamp, before/after-safe summary, and outcome.

## 2. Initial application provisioning

1. Verify infrastructure/TLS/backup prerequisites from `DEPLOYMENT.md`.
2. Complete migrations and create the **one-time local bootstrap administrator** on the management network.
3. Register Microsoft Entra OIDC client; configure redirect/logout URLs, issuer, audience, trusted certs, MFA policy.
4. Test SSO with a nonadmin user and audit events. Disable/restrict local auth and revoke/rotate bootstrap credentials.
5. Set approved retention policy, report artifact storage, SMTP (optional), timezone, source freshness thresholds and alert channels.
6. Validate each role against access matrix in `SECURITY.md` before onboarding real data.

## 3. Onboard a new customer

1. Open **Administration → Customers → Add customer**.
2. Record customer code, name, status, data-processing approval reference, permitted retention and hosting classification.
3. Assign engineers/viewers with minimum required permissions.
4. Select integration instance(s) and retrieve available source organizations **without importing customer data**.
5. Map exact source organization IDs. Record reviewer and approval. Never map only on fuzzy name similarity.
6. Run a **preview/dry-run** that estimates asset count, API request budget and excluded/missing mappings.
7. Authorize an initial **read-only** sync and verify asset counts directly against source UI; mark customer active only when validation succeeds.
8. Generate first inventory report, review source timestamp and document acceptance.

Government/CYTA and other restricted customers require specific approval, potentially a separate instance. Never assume the central Odyssey portal is an approved data destination.

## 4. Configure VSA X integration

1. Generate a vendor API token under a dedicated service identity using applicable minimum permissions.
2. In **Integrations → Add VSA X**, choose supported HTTPS base URL, credentials reference, trust chain, and approved egress range.
3. Test authentication using a harmless documented GET with bounded requests.
4. Check accessible organization IDs, review allowed customer mappings, select data sections (`InstalledSoftware`, `AvailableUpdates`, etc.) and max concurrent requests.
5. Define sync frequency from the observed request budget; monitor 429 and latency.
6. Test one pilot customer against VSA UI results and confirm installed software/version consistency.
7. Enable the schedule only after signed-off validation.

**Device scopes (SCP-02).** Each sync also reads the VSA X scopes (`GET /api/v3/scopes`) and, for at most
`SCOPE_MEMBERS_BUDGET` scopes (default 25, oldest first), the customer's devices in each (`GET /api/v3/devices?scopeId=`
with the customer's organisation filter). The token needs read access to scopes. Lower the budget if the device
endpoint's 3600 requests/hour limit is tight; set it to 0 to stop refreshing members.

**Checking patch status and scope import.** `python manage.py patch_status_check --customer CODE [--scope NAME]
[--probe-scopes]` explains why devices are Failed / Pending / Up to date / Not reported (the pending OS updates,
outdated third-party programs and failure messages behind the counts) and whether VSA X scopes were imported;
`--probe-scopes` makes read-only GET calls to test the scope import. Only counts, titles and redacted messages are
printed. Its **Patch policy assignment** section explains a policy showing fewer devices than VSA X: devices per
policy, how many devices' policies were read, carried forward, failed or never read (*Not collected*), the
"Applied policies per hour" allowance and what the last hour used. Many *Not collected* devices with the allowance
used up means the allowance is too low for the tenant (it is shared by every customer synced from the same
integration); raise it in Administration → Integrations (at most 3,000).

If a connector reports unauthorized or TLS failures: suspend only that integration, preserve last published data, and show stale status. Do not disable TLS verification.

## 5. IT Glue integration

Choose the **actual account region**: US/EU/AU official endpoint. Configure `x-api-key` through vault reference. Restrict dataset to organizations and explicitly approved configuration fields. **Passwords and secret resources remain excluded.** Review source org mappings and run a preview before importing.

## 6. Autotask PSA integration

Configure API-only resource credentials and integration code; discover correct zone as documented. Confirm that API security level is copied and restricted, not an unrestricted default unless there is a documented approved exception. Restrict to company and ticket metadata. Reconcile company IDs to customer mappings and sample-compare counts with PSA UI.

## 7. Software catalog review

1. Import a catalog spreadsheet with `vendor`, `product`, `edition`, `channel`, `architecture`, `reference_version`, `source_url`, `verified_at`.
2. Review proposed aliases and collision warnings.
3. Verify the reference source and release channel. Make a revision immutable once approved.
4. Preview impact: which existing installations change classification, how many become unknown/newer/outdated.
5. Approve/reject and publish with named reviewer and audit record.
6. Re-run compliance calculations asynchronously for affected approved customers only; preserve older reports and catalog revision links.

**Automatic daily update (CAT-02).** The worker reads the VSA 10 application catalog page once a day (beat job `vsa-application-catalog`, `maintenance` queue). A higher catalog version for a program that already has an approved reference is applied automatically (approved import by "VSA catalog (automatic)", audited as `catalog.vsa_auto_update`, compliance re-evaluated). New programs, lower versions, version-format warnings and new installed names wait as one pending import / proposed aliases in the lists below; a later check replaces an unapproved automatic import. Settings → Software catalog shows the last check and has **Check now**. Needs outbound HTTPS from the worker to `help.vsa10.kaseya.com`; failures (unreachable, page layout changed) are shown there and audited, and nothing is changed. Switch off with `VSA_APP_CATALOG_AUTO_UPDATE=false`. So the first time, approve the pending import once; after that it stays current by itself. The status also shows how many catalog programs are installed on your devices, which are not installed anywhere (only those are left out, by design) and which could not be used automatically and why (32/64-bit lines with different versions, Office update channels, installed names that do not tell catalog lines apart). Product lines with a version in the name (e.g. *.NET Desktop Runtime 8.0*) and editions in brackets (e.g. *Microsoft Teams (work or school)*) are matched separately.

**Paste instead (CAT-01).** Settings → Software catalog → *Import from the VSA application catalog*: open the [VSA 10 application catalog](https://help.vsa10.kaseya.com/help/Content/1-Modules/patch-management/application-catalog.htm), select and copy the whole table, paste it and choose *Match installed programs*. The portal keeps only catalog programs installed on monitored devices (names matched after removing editions such as "(64-bit)"/"x64"), skips discontinued entries, non-numeric versions and programs whose 32-bit and 64-bit catalog versions differ, and leaves out programs whose published reference is already that version. Check *Installed versions* against the catalog version (a warning appears when most installs report a higher version, which usually means a different version format), submit, and have a **different** administrator approve. The evidence link is the catalog page and the source type `vsa_application_catalog`. Re-paste after the catalog's monthly update to move references forward. The catalog version is what VSA's 3rd-Party Patching deploys, which can trail the vendor's newest release. The VSA X API offers no catalog endpoint, so nothing is fetched automatically.

A catalog update never means the portal is deploying a patch.

## 8. Manage schedules and reports

- Define schedules per customer and dataset, with timezone and rate-budget estimates.
- Require completed source snapshot for formal reports; if stale datasets are permitted for investigative reports, watermark them.
- Confirm recipient/customer authorization, report retention and export policies.
- Review failed runs and retry under idempotency control; do not create unbounded duplicate schedules.

## 9. Troubleshooting quick table

| Symptom | Investigation | Safe action |
|---|---|---|
| VSA 401 | Token/permissions/endpoint | Review identity/secret ref; stop retries |
| VSA 429 | API budget and `Retry-After` | Throttle or defer; preserve last snapshot |
| Missing customer assets | Source mapping, rejected/quarantined rows, pagination | Correct mapping and rerun approved preview |
| Wrong software comparison | Alias/channel/architecture/catalog revision | Mark unknown, review reference, reclassify |
| Empty PSA tickets | API user rights, zone and mapping | Verify permissions in test scope |
| Report download denied | Customer membership/retention expiry | Reauthorize, do not bypass RBAC |
| Update stops at "waiting for the portal to become ready"; proxy log shows 502 `connect() failed (111: Connection refused)` to the backend | Backend healthy (`/health/live/` 200) but the proxy kept the old backend address | `docker compose -f compose.prod.yml --env-file .env.prod restart proxy` (fixed in OPS-05: the proxy re-resolves the backend) |
| Group move says "Nothing was sent ... could not reach <host> (DNS resolution failed)" | The backend container cannot resolve the VSA X host name (internal DNS not used by Docker, or blocked by the firewall) | On the server: `getent hosts <host>`; in the container: `docker compose -f compose.prod.yml --env-file .env.prod exec -T backend getent hosts <host>`. Fix DNS for Docker (`"dns": ["<internal DNS IP>"]` in `/etc/docker/daemon.json`, restart Docker), then send the move again |
| A custom field job stopped with *vsa unreachable* (worker log: `VendorUnavailable('DNS resolution failed.')`) | The worker container could not resolve the VSA X host name | Same fix as the DNS row: check `getent hosts <host>` in the worker container and give Docker the internal DNS (`/etc/docker/daemon.json`). Then **Retry failed** on the job |
| A group move or custom field **update** reports *not applied* although VSA X answered OK (a first **assign** works, only updates fail; often 8 s apart in the worker log) | A proxy or web application firewall in front of the VSA X API is answering `200` for the `PUT` write instead of the API, so nothing changes. The job note / move reason shows **Answered by:** a page title ("Request Rejected"), a `Server`/`Via`/`CF-Ray`/`X-Iinfo`/`X-Sucuri-ID` header, or cookies like `TS…`/`f5avr…_session_`/`incap_ses…` (`TS`/`f5avr` = F5 BIG-IP Advanced WAF/ASM), and the block page's **support ID** when it has one — give that ID to the firewall administrator: it identifies the exact violation in the F5 event log. Logs: `docker compose -f compose.prod.yml --env-file .env.prod logs backend worker \| grep -E "custom_field_write_not_confirmed\|group_move_answer_not_json"` (fields include `answered_by`, `content_type`, `http_status`; never values or tokens) | Do **not** try to evade the firewall. Make the real API answer: on the WAF/proxy, **allowlist** the portal server's PUT calls to `/api/v3/.../customfields/{id}/updateAssigned` and `/api/v3/devices/{id}/move` (by source IP and path); or point `VSA X base URL` at an API address that does not pass through the interfering proxy (confirm it still resolves to an allowed, TLS-verified host). Confirm with VSA X support that the API token may write custom fields and move devices. Then re-run the job / send the move again — the portal reads the device first and never sends twice if the value is already set |
| PostgreSQL unavailable | DB health, storage, migrations | Follow restore/incident runbook |

## 10. Operational governance

Weekly: failed sync review, quarantine mappings, stale dataset queue. Monthly: role membership and customer mapping review, catalog source review, backup health and report-retention audit. Quarterly: access review, restore exercise, vulnerability/dependency scans, least privilege validation and capacity trends (frequency subject to internal policy).


## Implemented operations (P0–P1, 2026-11-12)

1. **Bootstrap:** `python manage.py bootstrap_admin --email <you>` (one-time; the password comes from `BOOTSTRAP_ADMIN_PASSWORD`).
2. **Connector:** Administration → Integrations. Set the host in `CONNECTOR_ALLOWED_HOSTS_VSA_X` first, then add the instance
   with `credential_ref = env:VSA_TOKEN_<NAME>` (the environment or secret file holds `TOKEN_ID:TOKEN_SECRET`), then enable it.
   TLS verification cannot be disabled.
3. **Mapping:** use "Discover orgs" to list source organisations. A customer admin proposes a mapping using the **organisation ID**,
   and a super admin approves it under Administration → Mapping review. Unmapped organisations are never collected.
4. **Sync:** Assets → "Sync now (read-only)". Check freshness under Data sources. Investigate quarantined records under
   Administration → Sync quarantine.
5. **Catalog:** Administration → Software catalog. Paste the VSA application catalog table and match installed programs (section 7), or paste JSON rows under *advanced*; run the preview, then submit. A **different**
   administrator approves. Published revisions are immutable.
6. **Exceptions:** customer admins add time-limited, justified exceptions on the Software versions page.

### Added in P2

7. **Installed updates:** set "Windows update details per hour" on an integration (per-device calls per hour, shared by all syncs; DSF-01). Leave it at 0 until
   the API budget has been measured in a pilot. Devices outside the budget show *carried forward* or *not requested*.
7a. **Details only when needed (PERF-01):** every sync reads the whole device list (100 devices per VSA X call), but
   the per-device detail calls are made only for devices that need them: new devices; devices where someone pressed
   **Refresh details now**; and devices seen online since their last fetch once it is older than 24 hours (installed
   updates, notifications, applied policies) or 7 days (custom fields). A patch policy applied or changed in VSA X
   (for example on a scope) therefore shows within a day for devices that are online. Offline devices wait, but never more than 7 days.
   Skipped devices keep their last values (updates, policies, notifications, approved custom fields).
   The limits above remain an hourly ceiling per endpoint. Change the intervals in `.env.prod` with
   `DETAIL_REFRESH_HOURS_INSTALLED_UPDATES`, `DETAIL_REFRESH_HOURS_NOTIFICATIONS`, `DETAIL_REFRESH_HOURS_APPLIED_POLICIES`,
   `DETAIL_REFRESH_HOURS_CUSTOM_FIELDS` and `DETAIL_REFRESH_MAX_HOURS` (hours). **Pace:** an integration makes at most
   *max requests per second* calls (default 5; VSA X documents about 3,000 per 5 minutes per token). Lower it if other
   tools share the token; a 429 from VSA X pauses the sync and it resumes later.
8. **Scheduled syncs:** Administration → Sync schedules (approved mappings only). Requires the `beat` service in Compose.
8a. **Data coverage (numbers check, DSF-04):** Administration → Connections & sync → *Data coverage* shows, for the selected customer, how many devices each kind of per-device data was read for (read, carried forward, failed, never read, oldest read) and whether reading is switched on. A kind that is switched off shows — instead of counts. When a customer has more than one source and a kind is switched off for one of them, only the devices of the sources that read it are expected, so the kind can still be *complete*. Use it when a total looks too low; *Sync now* is there too.
9. **Report schedules:** Reports → Definitions & schedules. Delivery is in-portal only (DEC-09). Recipients must currently have
   export access. Anyone who loses access is removed at the next run, and this is audited.
10. **Retention:** report files are deleted after `REPORT_ARTIFACT_TTL_HOURS` (hourly purge job). Dataset generations are kept
    until a retention policy is approved.

### Added in VSA Phase 1 (fixture-tested)

11. **Onboarding uploads:** files live on the private `onboarding` volume (`ONBOARDING_STORAGE_DIR`). They are purged
    after `ONBOARDING_UPLOAD_TTL_HOURS` (default 72) by the hourly `purge-expired-onboarding-uploads` beat job.
    `ONBOARDING_MAX_UPLOAD_BYTES` (default 5 MB) must stay below the proxy's per-route limit (6 MB on the upload route
    only; every other route keeps the 1 MB limit). `ONBOARDING_MAX_ROWS` defaults to 20,000. Comparisons run on the
    `reports` queue.
12. **Snapshot requirement:** a comparison needs a current sync with a complete site/group crawl. If the hierarchy step
    failed, re-run the sync. The previous good generation stays current meanwhile, but it cannot be compared until the
    hierarchy is complete.
13. **Applied policies budget:** Administration → Integrations, "Applied policies per hour". Each unit is one
    `GET /devices/:id/appliedpolicies` call (documented limit 3600 per hour). Start at 0 until the pilot has measured
    the API budget. Devices outside the budget carry forward their last response, or stay *unknown*. **With the
    budget at 0 no device's patch policy is ever read**: Device scopes, the patch report and Policy status then show
    *Not collected* for every device. Devices whose call fails, and every device when VSA X stops answering during
    the sync, also keep their last known policy and policy configuration (POL-05); a device never read successfully
    shows *Not collected* until a sync reads it.
14. **Expected patch policies:** Patch policies → *Expected policies*. A customer administrator proposes an
    expectation for an organisation, site or group, and a **different** administrator approves it. Retire an
    expectation to stop it driving drift. Every step is audited.
15. **Health thresholds:** Device health → *Thresholds*. A customer administrator proposes the offline hours, stale
    days, disk warning and critical percentages, and an optional minimum agent version; a **different** administrator
    approves. The documented defaults (24 h, 7 days, 15 %, 5 %, no minimum) apply until then and are labelled as
    defaults. Approving a new proposal supersedes the previous thresholds, and the history is kept. Without an approved
    minimum version, agent age is *not evaluated*.
16. **Connection test:** Administration → Integrations → *Test connection*. It makes one read-only
    `GET /api/v3/ratelimits` call, then shows the outcome, latency and per-endpoint remaining/limit values; use these
    to size the per-sync budgets. An invalid token shows `auth_failed` and is never retried. Fixture instances show
    the documented example. The last result is stored on the integration, without credentials. The test (and each
    sync) also reads the installed **VSA X version** (`GET /api/v3/environment`), shown in the *VSA X version* column;
    after an upgrade it shows *updated from ...* for 14 days: re-check the fields you rely on. Only the version, server
    type and language are stored; the tenant name and licence counts in that response are dropped. If the token may not
    read it, the column shows *not available* and nothing else is affected.
17. **Expected subnets:** Groups & network → a group → *Network review*. A customer administrator proposes a subnet for
    the group or its site, and a **different** administrator approves it. Addresses outside approved subnets are
    review flags, not proof of misconfiguration. Addresses of an IP version with no expectation are *not evaluated*.
18. **Notifications and custom fields:** set "Notifications per hour" (and "Custom fields per hour") on the
    integration. Notifications older than `NOTIFICATION_WINDOW_DAYS` (14) are not stored, and message text is redacted
    before storage. Custom fields are read **only** for names approved on Customer → *Custom fields* (customer admin
    proposes, a different admin approves). Names that look like credentials are refused and never stored.
19. **Integrations (all settings in the portal):** Admin → Integrations lists every integration with its status
    (available or planned) and what it needs. For VSA X: (1) *Allowed API hosts* → add your VSA hostname, e.g.
    `yourcompany.vsax.net` (DNS names only; private/internal names and IPs are refused); (2) add the integration with
    base URL `https://<that host>`; (3) *Set credentials*: token ID and secret of a **read-only** VSA X API token;
    (4) *Test connection*; (5) *Discover orgs* and map them; (6) *Enable*. *Edit* changes the name, base URL, request
    rate and budgets; a new base URL removes the stored credentials. Credentials are encrypted, can never be displayed
    again and can only be replaced or removed. Only super admins can do this; every change is audited (never values).
    *Remove credentials* asks you to type the integration's name, and *Revoke* on a mapping the customer code, before
    it goes ahead (other removals and deletions ask in a confirmation window).
20. **Lifecycle (end of support):** Admin → *Lifecycle catalog* → propose an entry per OS release or software
    version line, citing the vendor's official lifecycle page (https) and the date you checked it. A different super
    admin approves it. Approved entries cannot be edited: retire and propose a corrected one. Use *secondary*
    confidence for anything not from the vendor; such entries never classify devices. Engineers see the result under
    *Lifecycle (end of support)* and in report R17; devices without an approved official entry show as **unknown**.
21. **Connect VSA (recommended setup):** Dashboard → *Connect VSA* (or Settings → Integrations → *Connect VSA*):
    enter the VSA X address and a read-only API token ID and secret, then tick the organisations to bring in, each as
    a new customer or into an existing one. The portal allows the host, stores the token encrypted, tests the
    connection, approves the mappings, enables the integration and starts the first sync. Approved mappings sync
    daily at 06:00, 13:00 and 19:00 portal time (DSF-02; `PORTAL_TIME_ZONE`, default `Asia/Nicosia`); change this under Settings → Sync schedules (**Edit**: up to six daily times, or every 1–168 hours, or turn it off). **Run now** makes a schedule due at once; the worker starts it within a minute.
22. **One administrator:** by default an administrator may approve their own catalog, lifecycle, threshold, subnet,
    baseline and custom-field changes (audited). Set `REQUIRE_SECOND_APPROVER=true` in `.env.prod` to require a
    second administrator.
23. **Sync troubleshooting:** `docker compose -f compose.prod.yml --env-file .env.prod exec backend python manage.py
    sync_status` lists integrations, mappings, schedules, recent runs and the worker, and ends with findings. A run
    that stays *queued* more than 10 minutes without starting is re-sent automatically on the next Sync now or
    schedule tick.
24. **Which data does VSA X return?** `... exec backend python manage.py vsa_probe` (optional `--integration NAME`,
    `--org ID`, `--devices N`) makes about five read-only GET calls with the sync's own request and lists, for a few
    devices, which sections came back (InstalledSoftware, AvailableUpdates, Disks, Security, …) with their field
    names and item counts, plus the per-device detail calls. It never prints values or credentials and is audited
    (`integration.probe`). An empty page in the portal plus "missing on every sampled device" here means VSA X did
    not return that data (agent setting or token permission), not a portal fault.
25. **System status:** Settings → System status (super admin) shows whether the background worker and queue are
    healthy, syncs in the last 24 h and their failure causes, customers whose data is out of date, export volume
    and failed sign-ins. It refreshes every minute; a red banner appears on the dashboard when something is broken.
    It reads only the portal's own database and makes no VSA X calls.

## Onboarding agent groups and CIDR suggestions

CIDR-02 adds a paginated suggestion list directly to marked onboarding groups. Explicit approved destination CIDRs outrank networks observed on destination peers; naming tokens are weaker evidence. Review the labelled basis and competing candidates before manually transferring an agent. Observed networks are not an approved policy. No additional migration is needed; ONBOARDING_SUGGESTIONS.md records the behavior and verification.

Open Groups & network, choose the source-qualified group and enable **Use as an onboarding group** to identify a generic installation destination. This audited setting needs Sites at Act (customer.sites.manage) and does not change VSA. A temporary onboarding assignment is valid; the administrator decides when to transfer the agent manually.

On each eventual destination group, use **Propose subnet** to add one or more strict IPv4/IPv6 CIDRs with a reason. A different administrator approves each rule under the existing review policy. New rules carry the group's VSA instance identity. Retire outdated rules. Device Operations shows matching approved group rules, addresses and ambiguity; selecting a suggestion only fills the proposal target. Site expectations and unqualified legacy rules do not generate destination suggestions. See ONBOARDING_GROUPS.md for rollout/rollback limits.

## Saved device layouts (LIST-01)

Apply reporting migration 0003_saved_view_layout before the new backend. Existing filter-only views remain valid. Any authorized customer reader can save a private personal view; sharing is explicit, and only its owner may update/delete it. Layout changes are validated and CRUD audited. Normal reports retain their defined columns and existing export capabilities. Prefer application rollback retaining the additive layout field; see LIST_USABILITY.md for the tested migration path and remaining deployment gates.

## Investigation lists and coverage exports (LIST-02)

No additional migration is required. The new os_update_coverage report uses existing read/export capabilities, protected artifacts, audit and retention; its rows distinguish collection evidence from update records. Pinned source identity/timestamps are included. Before application rollback to an older report registry, pause coverage schedules and archive/manage coverage definitions while retaining artifacts and audit. See INTELLIGENCE_LISTS.md for verified scope and evidence. Named saved layouts remain a Devices feature.

## Report branding (RPT-02)

**Settings -> Reports -> Report branding** (super administrators): company name, logo, accent colour and footer line
used on every PDF and Word report (Excel shows the company name; CSV stays plain data). Customer administrators add
their customer's logo on the customer page -> **Report branding**; it appears next to yours on that customer's reports.
Logos must be PNG or JPEG (at most 2 MB); the portal re-encodes them to a small PNG without metadata and never stores
the uploaded file. Changes are audited (`report_branding.*`, `customer.report_logo_*`). Word export uses
`python-docx` 1.2 (lxml 6.1, held below 6.2 until that release has aged).

## Enabling custom field assignment (CFA)

Everything is done in the portal by a **super admin**; nothing is written to VSA X until all steps are complete.
Engineers can prepare and preview jobs; only customer administrators (and super admins) apply them.

1. **Token**: changes are made with the integration's API token (Settings → Integrations → Credentials); its VSA X
   permissions must allow assigning custom fields. One token is enough. *Optional:* under **Settings → Integrations →
   Edit → Separate write token** you can enter a second VSA X API token used only for changes (stored encrypted, never
   shown again, replaceable or removable; shared with group moves), or keep it as a server secret in
   `/opt/okp/secrets/vsa_write_token` referenced as `env:VSA_WRITE_TOKEN`.
2. **Custom fields → Field overview → Read fields from VSA X** to see the field IDs.
3. Back in **Settings → Integrations → Edit** → **Validate on a test workstation**: enter the test workstation
   (hostname or VSA X device ID), the custom field ID and a test value, tick *This is an authorised test workstation*
   and click *Write test value and verify*. The portal writes that value once, reads it back and records the route that
   worked (the VSA X documentation gives two route forms). Until then live writes are refused with "route has not been
   validated". The same check exists as `manage.py vsa_custom_field_validate` for operators.
4. Same form, **Assign custom fields in VSA X**: tick the switch and *Save*; optionally set *Second approval above
   (devices)*.
5. **Custom fields → Field overview**: tick *Editable in the portal* for each field the portal may change (only device
   fields that are not read-only or expired; credential-like names never). *Always needs approval* makes every job for
   that field wait for a second administrator.

Emergency stop: `VSA_CUSTOM_FIELD_WRITES_ENABLED=false` in `/opt/okp/.env.prod` followed by `sudo ./install.sh -y`
blocks every custom field write on the server (default `true`, so the portal settings above decide).

Limits: engineers prepare and preview but cannot apply; administrators apply jobs of up to `CUSTOM_FIELD_MAX_JOB_ITEMS`
(5000) devices. A preview must be confirmed within
`CUSTOM_FIELD_PREVIEW_VALID_MINUTES` (30). Changing an integration's base URL clears the switch, the validated route and the portal write token.
Integration audit events: `integration.write_credential_set|write_credential_cleared`.
Audit events: `custom_field.job_created|previewed|confirmed|approved|rejected|cancel_requested|execution_started|
assignment|execution_finished|report_exported|settings_changed|definitions_refreshed|route_validated`.
Plan and API findings: `CUSTOM_FIELD_ASSIGNMENT_IMPLEMENTATION.md`.

## Enabling execution of approved group moves (VSA5-EXEC)

Off by default: the per-integration switch below is off until a super admin ticks it. The server variable
`VSA_GROUP_MOVE_EXECUTION_ENABLED` defaults to `true` (since 2026-11-23) and is only an emergency stop; if an older
`.env.prod` still says `false`, change it to `true` (or delete the line) and redeploy.

1. Token: moves use the integration's API token (its VSA X permissions must allow moving devices). Optionally enter a
   separate write token under **Settings → Integrations → Edit → Separate write token** (or as the server secret
   `env:VSA_WRITE_<NAME>`); when set, it is used instead.
2. Make sure `.env.prod` does not set `VSA_GROUP_MOVE_EXECUTION_ENABLED=false` (the emergency stop).
3. In **Settings → Integrations → Edit**, tick *Allow approved moves to be executed for this integration*. The change is
   audited. Changing the integration's base URL clears the
   switch.

Who approves: with `REQUIRE_SECOND_APPROVER` off (the default) an administrator may approve and move their own
proposals (audited); set it to `true` to require a different administrator.

Optional: `GROUP_MOVE_EXECUTION_WINDOW_HOURS` (default 24) limits how old an approval may be when executed. Audit
events: `group_move.execute_started`, `group_move.execute_succeeded|unverified|unknown|failed`, `group_move.verified`.
Validate on one test device first (live behaviour has not been verified yet).

## Feature permissions and permission sets (USR-02)

Access to a customer still comes from membership: a user sees only the customers they are an active member of.
What they can *do* there comes from feature levels — View, Act or Approve for Patching, Devices, Sites & groups,
Networks, Reports, Group moves, Rings, Data & sync and Customer settings. View is the floor; every level includes
the ones below it. Each level maps to fixed server-side capabilities (`apps/accounts/features.py`).

A user with a **permission set** gets the set's levels (plus any per-user overrides) on every customer they are a
member of. A user without one keeps the role on each membership, as before. Built-in sets: **Read only** (= viewer),
**Technician** (= engineer), **Customer administrator** (= customer administrator role) and **Senior technician**
(technician who can also approve group moves and ring changes).

Migration `accounts 0004_permission_sets` seeds the built-in sets and gives a set only to users whose memberships
all carry one role (viewers also need the same export flag everywhere; a viewer who may export gets Read only plus
Reports = Act). Everyone else stays on per-membership roles, so nobody's capabilities change. Rollback:
`manage.py migrate accounts 0003` removes the sets and the two user columns; users go back to their membership roles.

### Users & permissions API and deleting users (USR-03)

Super administrators manage sets at `/api/v1/permission-sets/` (built-in sets can be edited, not deleted; a set
in use cannot be deleted) and give a user a set and per-feature overrides with `PATCH /api/v1/users/{id}/`
(`permission_set`, `permission_overrides`). Clearing the set puts the user back on their per-customer roles and
clears their overrides. A set's `users` counts active accounts; `inactive_users` counts disabled ones, which still
block deleting the set (the refusal names both).

`POST /api/v1/users/{id}/delete/` removes an account that nothing refers to. When history refers to it (audit
events, approvals, memberships), the account is **anonymised** instead: email `deleted-<id>@deleted.invalid`,
name `Deleted user #<id>`, no password, no SSO link, no role or set, memberships revoked; it disappears from the
user list. Audit events keep the email that was recorded at the time (the audit trail is append-only). You cannot
delete yourself or the last active super administrator; deleting, disabling or demoting a super administrator
locks the active super administrators first, so two requests at the same moment cannot remove the last one. Every change is audited (`permission_set.*`,
`user.updated`, `user.deleted`). Migration `accounts 0005_user_deleted_at` adds one nullable column; rollback
`manage.py migrate accounts 0004`.

## Deleting a customer permanently (USR-04)

Archive the customer first. Then a super administrator chooses **Delete customer** and types the customer code
exactly (`POST /api/v1/customers/{id}/delete/` with `confirm_code`). A background job removes every row that
belongs to the customer (devices, observations, syncs and source mappings, group moves, reports and their stored
files, schedules, exceptions, memberships and settings). Progress: `GET /api/v1/customers/{id}/deletion/`; the
customer page reads it when opened, so a running delete shows its progress again, and a delete that stopped offers
**Try again** (a new request with the code).

What stays: the audit trail (append-only) and a hidden tombstone row with the code, name, who deleted it and when,
so audit events keep their link. The tombstone is never shown and returns 404 for everyone; its code stays
reserved. Audited: `customer.delete_requested`, `customer.deleted` (`code`, `name`) or `customer.delete_failed`.

The group-move guard (proposals are retained records) allows deletes only inside the purge, only for that
customer: the job sets the transaction-local setting `okp.purge_customer` for each step. If the job fails, data
it already removed stays removed and the customer stays archived; request the delete again to finish.

Migrations `customers 0002_customer_delete` (status `deleted`, `deleted_at`, `deleted_by`, deletion jobs) and
`inventory 0023_purge_guard_exception` (guard function replaced). Rollback: `manage.py migrate inventory 0022`
restores the original guard; `manage.py migrate customers 0001` removes the columns and jobs (only before any
customer has been deleted — a tombstone row would no longer be valid).

### Feature → capability map (USR-02)

| Feature | Act adds | Approve adds |
|---|---|---|
| Patching | `customer.patching.manage` | — |
| Devices | `customer.devices.manage` | — |
| Sites & groups | `customer.sites.manage` | — |
| Networks | `customer.networks.manage` | — |
| Reports | `customer.export` | `customer.audit.read` |
| Group moves | `customer.group_move.propose` | `customer.group_move.approve` |
| Rings | `customer.custom_field.assign` | `customer.custom_field.bulk_assign`, `customer.custom_field.approve` |
| Data & sync | `customer.sync` | `customer.propose_mappings` |
| Customer settings | — | `customer.manage_members` |

View of any feature grants `customer.read`. Users & permissions and customer delete stay super-administrator only.

### Stage 5 safeguards (USR-07)

- A customer administrator cannot add, change or revoke the membership of a user whose permission set gives more
  than an engineer or viewer could have (for example Customer administrator or Senior technician). Ask a super
  administrator.
- While a customer delete is queued or running, the customer's status cannot be changed. The job itself checks again
  that the customer is still archived, and waits (fails with `SyncInProgress`) while a sync for it is running —
  request the delete again once the sync has finished. After the last step it re-checks that no rows are left.
- Only one worker can run a delete job. A job that never started (10 minutes) or stopped making progress (1 hour)
  can be requested again from the same screen; it continues where it left off. Migration
  `customers 0003_deletion_updated_at` adds the progress timestamp (rollback: `manage.py migrate customers 0002`).

## Stage 6 areas (DEV, SIT, NET, PLC, OPS, RET)

No migrations. New read-only endpoints: `GET /customers/{id}/assets/issues/`, the `issue` device filter, health counts in
`GET /customers/{id}/hierarchy/`, `ring` in `GET /assets/{id}/`, and `GET /customers/{id}/group-placement/compare/`
(device filters, paginated; customer-read permission). New pages: `/devices/issues`, `/networks`, `/placement`, `/rings`.
Old URLs keep working: `/groups?view=subnets` redirects to `/networks`, `/custom-fields` stays (menu: Rings → Custom
fields), the Group moves tabs are `?tab=list|prefix|placement|results` links. Hierarchy *wrong placement* runs the
placement plan for the customer when a placement rule is saved; the result is cached for 5 minutes per customer (keyed on the current snapshot, rule, mappings and latest custom-field collection), so the first load after a change pays that cost.
Expected subnets are reviewed on Networks → Expected subnets by users with the networks permission.

## Stage 7 reports and dashboards (RPB, DSH)

- **Report builder (RPB-01/02):** no migration. The custom report builder covers every data set the portal reads
  (devices, health, patch status, Windows updates, patch errors, patch policies, software, third-party, compliance,
  device custom fields, sites & groups, subnets, VSA scope fields, alerts, inventory changes, script results). A
  specification may add the Devices page filters (`device_filters`), a time range (`days`), `group_by` and `chart`.
- **Saved reports (RPB-03):** migration `reporting 0007_report_definition_shared` adds `ReportDefinition.shared`
  (default false, so every existing definition stays private). A shared definition is listed for everyone with export
  on the customer; only its owner can change or delete it, and schedules still use only the owner's definitions.
  Sharing and unsharing are audited (`report_definition.shared` / `.unshared`). `GET
  /customers/{id}/report-definitions/{id}/data/` returns up to 100 rows and the groups of a saved *custom* report for
  dashboard widgets; it needs only read access, stores nothing and accepts the dashboard filters. Rollback:
  `manage.py migrate reporting 0006`.
- **Templates:** `GET /report-templates/` entries carry `builder_preset` (a builder specification) for the fixed
  reports the builder can express. The fixed reports remain available because saved definitions and schedules use them.
- **Dashboards (DSH-01):** new app `dashboards` (migration `dashboards 0001_dashboards`) and permission feature
  **Dashboards** (capabilities `customer.dashboards.manage` at *Act*, `customer.dashboards.pin` at *Approve*). Data
  migration `accounts 0006_dashboards_feature` gives the built-in Technician and Senior technician sets *Act* and
  Customer administrator *Approve*; custom permission sets start without it (View). Dashboards are customer-owned
  (removed with the customer), private by default; only the owner edits them, a shared dashboard may be pinned, and
  making it private unpins it. A report widget may only use a saved custom report of the same customer that the owner
  owns or that is shared (a shared dashboard needs a shared report). Audit events: `dashboard.created`, `.updated`,
  `.deleted`, `.pinned`, `.unpinned`. Rollback: `manage.py migrate dashboards zero` and `manage.py migrate accounts
  0005`.
- **Review follow-ups (DSH-03):** data migration `reporting 0008_unshare_fixed_reports` makes every shared non-custom
  report definition private (only custom reports can be shared; the API now rejects `shared` on other types). It is
  one-way: rollback with `manage.py migrate reporting 0007` keeps the definitions private. A *departed* owner is a
  deactivated or deleted user. Their shared dashboard can be deleted by a user with `customer.dashboards.pin`
  (*Dashboards* at *Approve*) and their saved report by a user with `customer.audit.read` (*Reports* at *Approve*);
  both are audited (`dashboard.deleted`; the new `report_definition.deleted` records `owner_departed`, and every
  report definition delete is now audited). Dashboards and report definitions
  carry `can_delete` in the API. Saving a dashboard keeps an unchanged report widget even when its report is no longer
  available, so the owner can still edit the rest. Grouped report data names the remainder group `(others)`.

## Stage 8 status updates (NTF)

- **Status updates (NTF-01):** migration `alerts 0004_notifications` adds `Alert.emailed_at`, `NotificationPreference`
  (per user: followed kinds, email digest) and `SyncFailureLatch` (one failed-sync update per customer until a sync
  succeeds). Updates are created from audit events (`sync.completed`, `sync.failed`, `sync.paused`,
  `report.generated`, `custom_field.execution_finished`, `custom_field.confirmed` waiting for approval,
  `group_move.proposed`, `group_move.execute_*`, `onboarding.run_completed`) and from dashboard alerts that appear after
  a sync. Only users with read access to the customer receive them; approvals only users who may approve, never the
  requester. A failure while creating updates is logged (`notification_failed`) and never stops the audited action.
  Saving preferences is audited (`notification.preferences_saved`). Migration `alerts 0005_notification_review_fixes`
  keys the failed-sync latch per source mapping (a customer with several VSA X sources is told about each failing
  source once) and adds `IssueState.notified_at` (existing alerts are marked as already announced, so the release does
  not announce them all). A paused sync (rate limit, resumes by itself) is not announced; *Move now* does not ask
  anyone to approve. Rollback: `manage.py migrate alerts 0003`.
- **Email digest (NTF-02):** Celery beat task `send-notification-digests` (hourly, queue `maintenance`) emails each
  user who chose the digest at most once a day: their unread updates not emailed before, for customers they can still
  read, as titles and links (never report data). Needs SMTP (Settings → Portal → Email (SMTP)); while it is off nothing is sent or
  marked. Links start with `PORTAL_PUBLIC_URL` (environment; default the first `DJANGO_CSRF_TRUSTED_ORIGINS` entry).
  A send error is logged as `notification_digest_failed` (no message body) and retried next hour. Each digest is
  audited as `notification.digest_sent` (count only). No migration.
- **NTF-06 (no migration):** group-move batches run their per-device events quietly and send one update when the
  batch ends (`group_move.batch_completed` / `_failed` / `_cancelled`). A dashboard alert announced in the last 7 days
  is not announced again when it returns. Each user's digest is sent under a row lock (`SELECT ... FOR UPDATE SKIP
  LOCKED`), so overlapping runs or a redelivered task cannot email the same updates twice; accounts without an email
  address are skipped.

## Patch state script (PST-01, PST-02)

Pending reboots and failing installs are not in the VSA X API. The portal provides a read-only PowerShell script,
*PatchState.ps1* (Patching → Status, Settings → Script collectors, or `GET /api/v1/patch-state-script/`). The script
reads:
- the Component Based Servicing and Windows Update restart flags;
- *PendingFileRenameOperations*;
- the local Windows Update history.

It changes nothing on the device, makes no network calls and does not search for updates.

1. In VSA X, create a PowerShell script. Under Outputs, add six **Text** variables: `PatchStateVersion`,
   `RebootPending`, `RebootReasons`, `LastInstallAt`, `FailedAttempts30d`, `FailingUpdates`.
2. Paste the script. In `Set-PortalOutput`, replace the marked line with the code from **Insert Output Variable Code**.
   VSA X does not publish that code, so the portal does not guess it.
3. Test it on one device. The execution's output variables should show values like `RebootPending = No`.
4. Schedule it daily, for example as a Task on the ring scopes.
5. After the next sync, the script catalog lists it. Add it under Settings → Script collectors with **Patch state
   script** ticked (one per VSA X source).

Format 2 (PST-02) adds the number of failed attempts to each `FailingUpdates` entry (`at|KB|code|attempts`). The
portal still reads format 1, but the alert "The same update fails twice on a device" needs format 2: replace the script
in VSA X with the current download (keep your pasted output-variable line).

Values are read within the existing `SCRIPT_RESULTS_BUDGET`: 2 API calls per device and collector, oldest first. With
900 devices and the default budget of 200, a full pass takes about 5 syncs. Raise the budget if reboots must be fresher.
