# Patch policy status and VSA X version — design

Status: approved by the product owner 2026-12-02; implemented as PPS-01 and VER-01. The "for which the policy has been in place" clause of At risk was dropped: no data says when a policy was assigned.

## Intent

The product owner asked for "full visibility of the patch policy status" and for the installed VSA X version.
Today the portal answers *which policy does each device have* (Patch policies → Policies & drift), *what is each policy
configured to do* (policy definition view), and *what failed* (Patch failures). It cannot answer, per policy,
**"is this policy actually keeping its devices patched?"** — that needs those facts rolled up per policy.

The VSA X API has no endpoint for a policy's deployment progress, last run or schedule outcome
(`GET /patchmanagement/policies/{id}` returns configuration only). The status is therefore **derived from evidence we
already collect**, and each number says where it comes from. Nothing here is a new vendor write.

## Part 1 — Patch policy status (new tab "Policy status" under Patch policies, first tab)

One row per policy in the current snapshot, plus three rows for devices without one: *No policy (explicit)*,
*No Patch Management entry*, *Not collected*. Columns (all from current-snapshot data of the selected customer):

| Column | Source |
|---|---|
| Devices | applied policies (assigned state) |
| Offline > 7 days | asset `LastSeenOnline` |
| Missing Critical / Important updates (devices) | `AvailableUpdates` rows by severity |
| Up to date (devices) | available section collected and empty |
| Updates not collected (devices) | available status ≠ collected |
| Last OS update installed (newest on any device) and devices with no install in 30 days | `InstalledUpdates.InstalledAt` (vendor value, no timezone) |
| Patch failures 7 / 30 days (count, devices) | existing patch-failure notifications |
| Off baseline (devices) | existing expected-policy drift |
| Configuration | schedule, reboot option, automatic update, OS / software rule counts, *changed since last sync*, *collection failed* |

**Status verdict per policy**, with the reasons listed beside it:
* **At risk** — any device missing a Critical update for which the policy has been in place, *or* failures on ≥ 20 % of
  its devices in 7 days, *or* policy configuration could not be collected.
* **Attention** — any failure in 7 days, any missing Important update, devices with no install in 30 days, devices
  offline > 7 days, configuration changed since the last sync, or devices off baseline.
* **Healthy** — none of the above, with update data collected for the devices.
* **Not enough data** — fewer than half its devices have update data collected.

Thresholds are fixed in v1 (7 / 30 days, 20 %) and stated on the page.

**Drill-down:** clicking a policy opens its devices with per-device: missing Critical / Important, last install,
failures 30 d, last seen, baseline state, and a link to the device. Counts in the summary row link to the same list
pre-filtered. Filters stay in the URL.

**Export:** a new report "Patch policy status" (CSV / Excel / PDF, schedulable) in the existing reports registry: the
summary table plus one device section per policy.

Scoping: every query runs on the selected customer's current generation only (`CustomerScopedMixin`), as the existing
policy pages do. Same permission as the existing Patch policies page.

## Part 2 — Installed VSA X version

* `GET /api/v3/environment` (documented; read-only) is called on **Test connection** and once per sync.
* Stored on the integration: `ProductVersion`, `ServerType`, `Language`, `checked_at`, and the previous version.
* Shown on the integration / connection page; a **"VSA X was updated from X to Y"** notice appears when the version
  changes between syncs (fields may have changed: re-check).
* **Not stored or shown:** `CustomerId`, `CustomerName` and the `License` object. They describe the whole shared tenant
  (user / device / licence counts of all customers).
* A failed environment call never fails the connection test or the sync; the version shows "not available".
* Route is added to the adapter allowlist; fixture added; live status recorded as PENDING in the validation log until
  run against the tenant.

## Approaches considered

1. **Derived rollup from collected data (chosen)** — no new vendor calls except `/environment`; works today; honest
   about what each number means.
2. Advanced Reporting "Patch Summary" export — the product feature exists (VSA 10.25+), but no supported machine
   retrieval is established; one policy at a time. Rejected for v1.
3. Pull per-device notifications more often to approximate "last run" — costs rate budget, still not a run status.

## Non-goals

No patch deployment, no policy edits, no screen-scraping, no third-party applicability claims beyond the existing
software-rule coverage, no licence data.

## Left to the builder

Exact column order, the Tailwind layout, how the verdict reasons are worded, indexes if a query is slow.
