# `device_sync_logs`

Append-only sync log for kiosks. One row per bidirectional sync action.
Read side (dashboard) lives in backend2 (`GET /sync-logs`, `GET
/devices/{id}/sync-logs`); writes are device-service only.

## `type` vocabulary

The log is labeled by data delivery direction (column `type`; `trigger`
keeps the raw initiator: `kiosk` = bulk sync, `api` = liveness middleware):

| `type` | Meaning | Written by |
| --- | --- | --- |
| `push` | server -> kiosk data delivery | liveness middleware: every successful kiosk GET except `GET /devices/sync/status_trigger` (which never logs); failed GETs log `status = failed` with the same `type` |
| `pull` | kiosk -> server data delivery | `POST /sync/bulk` (one row per batch, `status` success/partial/failed); failed requests to the bulk endpoint log `status = failed` |
| NULL | legacy rows and failed non-GET, non-bulk kiosk requests (error is visible via `status = failed`) | liveness middleware |

The migration that adds the column lives at
`backend2/migrations/versions/f9b0c1d2e3a4_add_type_to_device_sync_logs.py`.

Note: `POST /sync/bulk` is the ack half only — the response carries
`results`, `summary` and `sync_log_id`; the server -> kiosk data the kiosk
missed is fetched via `GET /config`, `GET /devices/me` and `GET /vouchers`.
`GET /config/campaign` and `GET /config/profiles` were removed — kiosks
running old builds stay compatible (they treat the 404 as absent and take
the campaign from `/devices/me`).

## Push row `tables` counts

Push rows carry a per-module "new rows" summary in `tables`, counted against
the device's `last_synced_at` watermark read before the request stamps it
(NULL watermark = epoch, so the first pull after (re)provisioning counts
every live row). The stamp is the request start time, so mutations that land
while a response is being built stay pending for the next poll. `meta.path`
keeps the raw endpoint.

| GET | `tables` shape |
| --- | --- |
| `/config` | `{config: {device, camera_profile, printer_profile, frames, total}}` — profiles count 1 when `updated_at > watermark`, frames count published rows created after the watermark |
| `/devices/me` | `{assignment: {assignment, booth, campaign, total}}` — 1s when the valid assignment's `assigned_from` is new |
| `/vouchers` | `{vouchers: {new, total}}` — the device's campaign vouchers, `new` filtered by `updated_at > watermark` |
| `/templates` | `{templates: {frames_published, total}}` — published frames created after the watermark |
| other GETs | `tables` NULL |

Counts are best-effort observations, not delivered-data guarantees: the GET
itself always ships a full snapshot, and only the first GET of a pull cycle
sees rows changed between stamps.
