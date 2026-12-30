"""Scheduled analytics snapshot metadata and private local/S3 cache storage."""
import gzip
import hashlib
import json
import os
import re
import tempfile
from datetime import date, timedelta
from pathlib import Path

import frappe
from frappe.utils import add_months, getdate, now_datetime, today

SETTINGS = "Vobiz Analytics Settings"
SNAPSHOT_DIR = "private/vobiz_analytics"
SNAPSHOT_FILE = "analytics_snapshot.json.gz"
REPORT_DIR = "private/vobiz_analytics/reports"
REPORT_BUNDLE_PREFIX = "reports/analytics_reports_"
UPLOAD_LOG_FILE = "upload_history.json.gz"
LOCAL_UPLOAD_LOG = "private/vobiz_analytics/upload_history.json"
MAX_UPLOAD_LOG_ENTRIES = 200


def _s3_settings():
    """Return S3 connection settings from Frappe site configuration.

    Credentials and the bucket belong in site configuration or environment
    variables.  The Analytics Settings DocType intentionally stores only the
    per-site folder prefix.
    """
    return {
        "access_key": frappe.conf.get("aws_s3_access_key_id"),
        "secret_key": frappe.conf.get("aws_s3_secret_access_key"),
        "region": frappe.conf.get("aws_s3_region"),
        "bucket": frappe.conf.get("aws_s3_bucket"),
        "endpoint": frappe.conf.get("aws_s3_endpoint"),
    }


def _s3_enabled():
    config = _s3_settings()
    return all(config.get(key) for key in ("access_key", "secret_key", "region", "bucket"))


def _s3_client():
    try:
        import boto3
    except ImportError:
        frappe.throw("boto3 is required for Vobiz Analytics S3 storage.")
    config = _s3_settings()
    kwargs = {
        "aws_access_key_id": config["access_key"],
        "aws_secret_access_key": config["secret_key"],
        "region_name": config["region"],
    }
    if config.get("endpoint"):
        kwargs["endpoint_url"] = config["endpoint"]
    return boto3.client("s3", **kwargs)


def _s3_max_bytes():
    value = frappe.conf.get("aws_s3_max_mb")
    try:
        megabytes = float(value)
    except (TypeError, ValueError):
        return None
    return int(megabytes * 1024 * 1024) if megabytes > 0 else None


def _s3_prefix():
    configured = (
        settings().get("s3_prefix")
        or frappe.conf.get("aws_s3_prefix")
        or ""
    ).strip().strip("/")
    return configured or f"vobiz-analytics/{frappe.local.site}"


def _s3_key(name):
    return f"{_s3_prefix()}/{name.lstrip('/')}"


def _snapshot_object_name(started=None):
    """Create a readable, collision-resistant archive name for one run."""
    stamp = started or now_datetime()
    return f"analytics_snapshot_{stamp.strftime('%Y-%m-%d_%H-%M-%S-%f')}.json.gz"


def _read_s3_bytes(name):
    config = _s3_settings()
    response = _s3_client().get_object(Bucket=config["bucket"], Key=_s3_key(name))
    return response["Body"].read()


def _write_s3_bytes(name, content, content_type="application/json", content_encoding="gzip"):
    maximum = _s3_max_bytes()
    if maximum and len(content) > maximum:
        frappe.throw(
            f"Analytics snapshot object exceeds the configured S3 limit of {maximum // (1024 * 1024)} MB."
        )
    config = _s3_settings()
    kwargs = {
        "Bucket": config["bucket"],
        "Key": _s3_key(name),
        "Body": content,
        "ContentType": content_type,
    }
    if content_encoding:
        kwargs["ContentEncoding"] = content_encoding
    _s3_client().put_object(**kwargs)


def _local_upload_log_path():
    return Path(frappe.get_site_path(LOCAL_UPLOAD_LOG))


def _read_local_upload_log():
    target = _local_upload_log_path()
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
        return payload if isinstance(payload, list) else []
    except (OSError, ValueError, TypeError):
        return []


def _write_local_upload_log(entries):
    target = _local_upload_log_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".part")
    temporary.write_text(json.dumps(entries[-MAX_UPLOAD_LOG_ENTRIES:], ensure_ascii=False), encoding="utf-8")
    os.chmod(temporary, 0o600)
    os.replace(temporary, target)


def _read_s3_upload_log():
    if not _s3_enabled():
        return []
    try:
        payload = gzip.decompress(_read_s3_bytes(UPLOAD_LOG_FILE))
        entries = json.loads(payload.decode("utf-8"))
        return entries if isinstance(entries, list) else []
    except Exception:
        return []


def _record_upload_event(status_value, object_name, size_bytes=0, error="", details=None, batch_id=None):
    """Record an S3 snapshot event without allowing logging to break a fetch."""
    entry = {
        "timestamp": str(now_datetime()),
        "status": status_value,
        "object": object_name,
        "size_bytes": int(size_bytes or 0),
        "error": str(error or "")[:2000],
    }
    if details:
        reserved = {"timestamp", "status", "object", "size_bytes", "error"}
        entry.update({key: value for key, value in details.items() if key not in reserved})
    if batch_id:
        entry["batch_id"] = str(batch_id)
    try:
        local = _read_local_upload_log()
        local.append(entry)
        _write_local_upload_log(local)
    except Exception:
        pass
    if not _s3_enabled():
        return entry
    try:
        entries = _read_s3_upload_log()
        entries.append(entry)
        payload = gzip.compress(json.dumps(entries[-MAX_UPLOAD_LOG_ENTRIES:], ensure_ascii=False).encode("utf-8"))
        config = _s3_settings()
        _s3_client().put_object(
            Bucket=config["bucket"],
            Key=_s3_key(UPLOAD_LOG_FILE),
            Body=payload,
            ContentType="application/json",
            ContentEncoding="gzip",
        )
    except Exception:
        # The local copy still exposes failures when S3 is unavailable.
        pass
    return entry


def _delete_s3_key(key):
    config = _s3_settings()
    _s3_client().delete_object(Bucket=config["bucket"], Key=key)


def _list_s3_objects(name_prefix):
    config = _s3_settings()
    paginator = _s3_client().get_paginator("list_objects_v2")
    prefix = _s3_key(name_prefix)
    for page in paginator.paginate(Bucket=config["bucket"], Prefix=prefix):
        yield from page.get("Contents", [])


def settings():
    # Single DocTypes do not have a normal tabDocType row.  Checking
    # ``db.exists(SETTINGS)`` therefore returns false on every request and
    # would recreate the settings document with its defaults.  Read one
    # stored field instead and create the document only once.
    if frappe.db.get_single_value(SETTINGS, "enabled") is None:
        doc = frappe.get_doc({"doctype": SETTINGS})
        doc.insert(ignore_permissions=True)
    return frappe.get_single(SETTINGS)


def path():
    return Path(frappe.get_site_path(SNAPSHOT_DIR, SNAPSHOT_FILE))


def report_path(key):
    return Path(frappe.get_site_path(REPORT_DIR, f"{key}.json.gz"))


def _dated_report_name(key, stamped=None):
    """Return a unique report-cache name for one write."""
    stamp = stamped or now_datetime()
    return f"reports/{key}_{stamp.strftime('%Y-%m-%d_%H-%M-%S-%f')}.json.gz"


def _report_bundle_name(stamped=None):
    """Return the one report-cache object written for a fetch run."""
    stamp = stamped or now_datetime()
    return f"{REPORT_BUNDLE_PREFIX}{stamp.strftime('%Y-%m-%d_%H-%M-%S-%f')}.json.gz"


def _report_key_from_name(name):
    """Extract the 64-character report key from an old or dated filename."""
    filename = str(name or "").rsplit("/", 1)[-1]
    stem = filename.removesuffix(".json.gz")
    candidate = stem.split("_", 1)[0]
    return candidate if re.fullmatch(r"[0-9a-f]{64}", candidate) else ""


def _read_report_payload(raw):
    try:
        payload = frappe.parse_json(gzip.decompress(raw).decode("utf-8"))
        return payload.get("result", payload) if isinstance(payload, dict) else None
    except (EOFError, OSError, ValueError, TypeError, UnicodeDecodeError):
        return None


def _read_report_envelope(raw):
    try:
        payload = frappe.parse_json(gzip.decompress(raw).decode("utf-8"))
        return payload if isinstance(payload, dict) else None
    except (EOFError, OSError, ValueError, TypeError, UnicodeDecodeError):
        return None


def _published_bundle(*, strict=False):
    """Only publish v2 bundles with their matching, last-written snapshot."""
    try:
        remote = _s3_enabled()
        if remote:
            candidates = sorted(
                _list_s3_objects(REPORT_BUNDLE_PREFIX),
                key=lambda item: (str(item.get("LastModified")), item["Key"]),
                reverse=True,
            )
        else:
            root = Path(frappe.get_site_path(REPORT_DIR))
            candidates = sorted(
                root.glob("analytics_reports_*.json.gz"), key=lambda f: f.stat().st_mtime, reverse=True
            )
        for candidate in candidates:
            try:
                name = "reports/" + (candidate["Key"].split("/")[-1] if remote else candidate.name)
                data = _read_s3_bytes(name) if remote else candidate.read_bytes()
                bundle = _read_report_envelope(data)
                if not bundle or not isinstance(bundle.get("reports"), dict):
                    raise ValueError("Invalid analytics report archive")
                if bundle.get("version", 1) >= 2:
                    manifest = name.replace(REPORT_BUNDLE_PREFIX, "analytics_snapshot_", 1)
                    raw = _read_s3_bytes(manifest) if remote else path().read_bytes()
                    metadata = _read_report_envelope(raw) or {}
                    if metadata.get("reports_object") != name or metadata.get("status") != "ready":
                        continue
                return bundle
            except Exception as exc:
                # An interrupted upload can leave a bundle without a commit marker.
                missing = getattr(exc, "response", {}).get("Error", {}).get("Code") in (
                    "404",
                    "NoSuchKey",
                )
                if strict and not (missing or isinstance(exc, FileNotFoundError)):
                    raise
        # An interrupted first-ever fetch may have only an orphan report.
        if strict and candidates and _has_snapshot():
            raise RuntimeError("No readable, committed analytics archive.")
    except Exception:
        if strict:
            raise
    return {}


@frappe.request_cache
def _latest_report_bundle():
    """Share the last compressed archive across tabs until a new fetch commits."""
    doc = settings()
    generation = str(doc.last_completed or "")
    if not generation:
        return _published_bundle().get("reports")
    location = _s3_prefix() if _s3_enabled() else "local"
    key = f"vobiz:analytics:archive:{location}:{generation}"
    raw = frappe.cache.get_value(key, expires=True)
    if raw:
        bundle = _read_report_envelope(raw)
        if bundle and isinstance(bundle.get("reports"), dict):
            return bundle["reports"]
    bundle = _published_bundle()
    if bundle.get("reports"):
        encoded = frappe.as_json(bundle, indent=None, separators=(",", ":")).encode()
        frappe.cache.set_value(key, gzip.compress(encoded, compresslevel=1), expires_in_sec=900)
    return bundle.get("reports")


def report_key(view, filters, offset, scope_users, selected_role="", access_version=None):
    """Return a permission-bound cache key for one report response.

    The signed-in user and the resolved user grant set are part of the key so a
    response cannot be reused after a role or assignment change.
    """
    payload = {
        "user": frappe.session.user,
        "role": selected_role or "",
        "view": view,
        "filters": filters or {},
        "offset": int(offset or 0),
        "scope": sorted(scope_users) if scope_users is not None else None,
    }
    if access_version:
        payload["access_version"] = access_version
    raw = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def read_report(key):
    # New fetches store all permission-bound responses in one dated bundle.
    # The key is still checked by the API before this lookup, so combining the
    # objects does not widen a user's access.
    bundle = _latest_report_bundle()
    if bundle and key in bundle:
        envelope = bundle.get(key)
        bundled = envelope.get("result", envelope) if isinstance(envelope, dict) else None
        # A scheduled run can contain an older empty response for the same
        # key while a manual refresh has already written the populated dated
        # object. Keep looking for that newer object before returning empty
        # data to the dashboard.
        if isinstance(bundled, dict):
            groups = bundled.get("groups") or {}
            stats = bundled.get("stats") or {}
            if envelope.get("input_version") or groups.get("team_summary") or stats.get("encounters"):
                return bundled
    if _s3_enabled():
        # Keep reading caches written before dated archive names were enabled.
        try:
            return _read_report_payload(_read_s3_bytes(f"reports/{key}.json.gz"))
        except Exception:
            pass
        # Dated report archives are immutable. Find the newest one for this
        # cache key without touching any source DocType.
        try:
            logged = _read_local_upload_log()
            if not logged:
                logged = _read_s3_upload_log()
            candidates = [
                entry for entry in logged
                if entry.get("status") == "Success"
                and entry.get("report_key") == key
                and str(entry.get("object", "")).endswith(".json.gz")
            ]
            if candidates:
                latest = max(candidates, key=lambda item: item.get("timestamp") or "")
                raw = _s3_client().get_object(
                    Bucket=_s3_settings()["bucket"], Key=latest["object"]
                )["Body"].read()
                return _read_report_payload(raw)
            candidates = [
                item for item in _list_s3_objects(f"reports/{key}_")
                if _report_key_from_name(item.get("Key")) == key
            ]
            if candidates:
                latest = max(candidates, key=lambda item: item.get("LastModified") or "")
                raw = _s3_client().get_object(
                    Bucket=_s3_settings()["bucket"], Key=latest["Key"]
                )["Body"].read()
                return _read_report_payload(raw)
        except Exception:
            pass
    target = report_path(key)
    if target.is_file():
        try:
            return _read_report_payload(target.read_bytes())
        except OSError:
            return None
    candidates = sorted(
        target.parent.glob(f"{key}_*.json.gz"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    ) if target.parent.is_dir() else []
    try:
        return _read_report_payload(candidates[0].read_bytes()) if candidates else None
    except OSError:
        return None


def read_latest_report(user, view, scope_users=None, fallback_users=None, allow_unscoped=False, filters=None):
    """Return the newest permitted cache for a user and view.

    This is a fallback for a newly opened browser whose default date range does
    not yet have an exact cache key. It reads only report envelopes and never
    queries the source DocTypes.
    """
    candidates = []
    permitted_users = {user, *(fallback_users or [])}
    bundle = _latest_report_bundle()
    requested = filters or {}
    if bundle:
        best = None
        best_score = -1
        for envelope in bundle.values():
            if not isinstance(envelope, dict):
                continue
            meta = envelope.get("meta", {})
            if meta.get("user") not in permitted_users or meta.get("view") != view:
                continue
            saved_scope = meta.get("scope_users")
            if saved_scope is not None and scope_users is not None and sorted(saved_scope) != sorted(scope_users):
                continue
            if saved_scope is None and scope_users not in (None, set()) and not allow_unscoped:
                continue
            saved_filters = meta.get("filters") or {}
            score = 0
            for field in ("company", "from_date", "to_date", "motion", "team", "agent", "department", "source", "pipeline"):
                wanted = requested.get(field, "")
                saved = saved_filters.get(field, "")
                if wanted and wanted == saved:
                    score += 3 if field in ("from_date", "to_date", "motion") else 1
                elif not wanted and not saved:
                    score += 1
            if (envelope.get("result") or {}).get("groups", {}).get("call_query_unavailable"):
                score -= 20
            if best is None or score > best_score:
                best = envelope
                best_score = score
        if best:
            return best.get("result", best)
    if _s3_enabled():
        try:
            candidates = sorted(
                list(_list_s3_objects("reports/")),
                key=lambda item: item.get("LastModified") or "",
                reverse=True,
            )
            for item in candidates:
                try:
                    raw = _s3_client().get_object(
                        Bucket=_s3_settings()["bucket"], Key=item["Key"]
                    )["Body"].read()
                    envelope = frappe.parse_json(gzip.decompress(raw).decode("utf-8"))
                    meta = envelope.get("meta", {}) if isinstance(envelope, dict) else {}
                    if meta.get("user") not in permitted_users or meta.get("view") != view:
                        continue
                    saved_scope = meta.get("scope_users")
                    if saved_scope is not None and scope_users is not None and sorted(saved_scope) != sorted(scope_users):
                        continue
                    if saved_scope is None and scope_users not in (None, set()) and not allow_unscoped:
                        # Old caches did not record their permission scope. Do
                        # not reuse them for restricted users.
                        continue
                    return envelope.get("result", envelope) if isinstance(envelope, dict) else None
                except Exception:
                    continue
        except Exception:
            pass
        return None
    root = Path(frappe.get_site_path(REPORT_DIR))
    if not root.is_dir():
        return None
    candidates = sorted(root.glob("*.json.gz"), key=lambda item: item.stat().st_mtime, reverse=True)
    for item in candidates:
        try:
            with gzip.open(item, "rt", encoding="utf-8") as stream:
                envelope = frappe.parse_json(stream.read())
            meta = envelope.get("meta", {}) if isinstance(envelope, dict) else {}
            if meta.get("user") not in permitted_users or meta.get("view") != view:
                continue
            saved_scope = meta.get("scope_users")
            if saved_scope is not None and scope_users is not None and sorted(saved_scope) != sorted(scope_users):
                continue
            if saved_scope is None and scope_users not in (None, set()) and not allow_unscoped:
                continue
            return envelope.get("result", envelope) if isinstance(envelope, dict) else None
        except Exception:
            continue
    return None


def _normalized_filters(filters):
    """Match older reports that omitted empty filters and default options."""
    result = {k: v for k, v in filters.items() if v not in ("", None)}
    for key, default in (("comparison", "none"), ("target_period", "Daily"), ("motion", "All")):
        if result.get(key) == default:
            result.pop(key)
    return result


def read_matching_report(user, view, filters=None, scope_users=None, fallback_users=None,
                         *, offset=0, allow_earlier=False, cache_key=None):
    """Match the selected role and filters even when the saved date is behind today."""
    requested = filters or {}
    permitted_users = {user, *(fallback_users or [])}
    wanted_scope = sorted(scope_users) if scope_users is not None else None
    requested = _normalized_filters(requested)

    def candidate(envelope):
        if not isinstance(envelope, dict) or not isinstance(envelope.get("result"), dict):
            return None
        meta = envelope.get("meta") or {}
        if meta.get("user") not in permitted_users or meta.get("view") != view:
            return None
        if (meta.get("offset") or 0) != offset:
            return None
        saved_scope = meta.get("scope_users")
        if (sorted(saved_scope) if saved_scope is not None else None) != wanted_scope:
            return None
        saved = _normalized_filters(meta.get("filters") or {})
        result = envelope["result"]
        if view in ("overview", "sales") or allow_earlier:
            if saved != requested:
                # Only rolling periods may end earlier. Never borrow
                # another role, team, company, sales type or comparison period.
                if not allow_earlier or offset or not saved.get("to_date"):
                    return None
                through = saved["to_date"]
                if not (requested.get("from_date", "") <= through < requested.get("to_date", "")):
                    return None
                if dict(saved, to_date=requested["to_date"]) != requested:
                    return None
                result = dict(result, report_through=through)
        elif any(saved.get(k, "") != requested.get(k, "") for k in set(saved) | set(requested)):
            return None
        return (saved.get("to_date") or "", str(result.get("timestamp") or "")), result

    bundle = _latest_report_bundle() or {}
    matches = filter(None, (candidate(envelope) for envelope in bundle.values()))
    best = max(matches, key=lambda match: match[0], default=None)
    if best and (view != "sales" or not best[1].get("report_through")):
        return best[1]

    # Legacy individual reports use the same permission and date checks.
    try:
        logged = _read_local_upload_log() or _read_s3_upload_log()
        entries = [entry for entry in reversed(logged)
                   if entry.get("status") == "Success" and entry.get("report_key")]
        # Try the indexed key before downloading unrelated per-report objects.
        entries.sort(key=lambda entry: entry["report_key"] != cache_key)
        client = _s3_client() if entries and _s3_enabled() else None
        for entry in entries:
            if not client:
                break
            try:
                raw = client.get_object(
                    Bucket=_s3_settings()["bucket"], Key=entry["object"]
                )["Body"].read()
            except Exception:
                continue
            match = candidate(_read_report_envelope(raw))
            if match and (not best or match[0] > best[0]):
                best = match
                if not best[1].get("report_through"):
                    break
    except Exception:
        pass
    return best[1] if best else None


def write_report(key, result, meta=None, batch_id=None):
    payload = frappe.as_json({"meta": meta or {}, "result": result}).encode("utf-8")
    if _s3_enabled():
        object_name = _dated_report_name(key)
        compressed = gzip.compress(payload)
        try:
            _write_s3_bytes(object_name, compressed)
        except Exception as exc:
            _record_upload_event(
                "Failed",
                _s3_key(object_name),
                len(compressed),
                error=exc,
                details={"report_key": key},
                batch_id=batch_id,
            )
            raise
        _record_upload_event(
            "Success",
            _s3_key(object_name),
            len(compressed),
            details={"details": "Report cache uploaded", "report_key": key},
            batch_id=batch_id,
        )
        return
    target = Path(frappe.get_site_path(REPORT_DIR, _dated_report_name(key).removeprefix("reports/")))
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="report.", suffix=".part", dir=str(target.parent))
    os.close(fd)
    try:
        with gzip.open(temporary, "wt", encoding="utf-8") as stream:
            stream.write(frappe.as_json({"meta": meta or {}, "result": result}))
        os.chmod(temporary, 0o600)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _write_report_bundle(reports, stamped=None, batch_id=None, *, checkpoint=None):
    """Write one aggregate report object for a scheduled or manual fetch."""
    payload = {
        "version": 2 if checkpoint is not None else 1,
        "checkpoint": checkpoint,
        "created_at": str(stamped or now_datetime()),
        "reports": reports,
    }
    encoded = frappe.as_json(payload, indent=None, separators=(",", ":")).encode("utf-8")
    compressed = gzip.compress(encoded)
    object_name = _report_bundle_name(stamped)
    if _s3_enabled():
        try:
            _write_s3_bytes(object_name, compressed)
        except Exception as exc:
            _record_upload_event(
                "Failed",
                _s3_key(object_name),
                len(compressed),
                error=exc,
                details={"details": "Report cache bundle upload failed", "reports_count": len(reports)},
                batch_id=batch_id,
            )
            raise
        _record_upload_event(
            "Success",
            _s3_key(object_name),
            len(compressed),
            details={"details": "Report cache bundle uploaded", "reports_count": len(reports)},
            batch_id=batch_id,
        )
        return object_name
    target = Path(frappe.get_site_path(REPORT_DIR, object_name.removeprefix("reports/")))
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="report-bundle.", suffix=".part", dir=str(target.parent))
    os.close(fd)
    try:
        with open(temporary, "wb") as stream:
            stream.write(compressed)
        os.chmod(temporary, 0o600)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return object_name


def status():
    doc = settings()
    through = getdate(doc.last_completed or today())
    return {
        "enabled": bool(doc.enabled),
        "analytics_enabled": bool(getattr(doc, "analytics_enabled", 1)),
        "fetch_time": str(doc.fetch_time or "00:00:00"),
        "from_date": str(max(getdate(doc.from_date), through - timedelta(days=365))) if doc.from_date else "",
        "to_date": str(through),
        "retention_months": int(doc.retention_months or 12),
        "last_started": str(doc.last_started or ""),
        "last_completed": str(doc.last_completed or ""),
        "last_status": doc.last_status or "Never",
        "has_snapshot": _has_snapshot(),
        "storage_backend": "S3" if _s3_enabled() else "Local",
        "s3_prefix": _s3_prefix(),
    }


def _has_snapshot():
    if _s3_enabled():
        try:
            config = _s3_settings()
            client = _s3_client()
            # Keep recognizing the original fixed-name object for sites that
            # were uploaded before dated archives were introduced.
            try:
                client.head_object(Bucket=config["bucket"], Key=_s3_key(SNAPSHOT_FILE))
                return True
            except Exception:
                return next(_list_s3_objects("analytics_snapshot_"), None) is not None
        except Exception:
            return False
    return path().exists()


def _write_manifest(payload, object_name=None, batch_id=None):
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if _s3_enabled():
        object_name = object_name or _snapshot_object_name()
        compressed = gzip.compress(encoded)
        _write_s3_bytes(object_name, compressed)
        _record_upload_event(
            "Success",
            _s3_key(object_name),
            len(compressed),
            details={
                "details": "Snapshot uploaded",
                "from_date": payload.get("from_date"),
                "to_date": payload.get("to_date"),
                "reports_refreshed": payload.get("reports_refreshed", 0),
                "reports_reused": payload.get("reports_reused", 0),
            },
            batch_id=batch_id,
        )
        return
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="analytics_snapshot.", suffix=".part", dir=str(target.parent))
    os.close(fd)
    try:
        with gzip.open(temporary, "wt", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, separators=(",", ":"))
        os.chmod(temporary, 0o600)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _prune_reports(months):
    """Keep the private report cache bounded without touching source tables."""
    cutoff = now_datetime() - timedelta(days=max(1, int(months or 12)) * 31)
    if _s3_enabled():
        for item in _list_s3_objects("reports/"):
            modified = item.get("LastModified")
            if modified and modified.replace(tzinfo=None) < cutoff:
                try:
                    _delete_s3_key(item["Key"])
                except Exception:
                    continue
        return
    root = Path(frappe.get_site_path(REPORT_DIR))
    if not root.is_dir():
        return
    for item in root.glob("*.json.gz"):
        try:
            if date.fromtimestamp(item.stat().st_mtime) < getdate(cutoff):
                item.unlink()
        except OSError:
            continue


def _prune_snapshots(months):
    """Remove dated snapshot archives older than the configured retention."""
    cutoff = now_datetime() - timedelta(days=max(1, int(months or 12)) * 31)
    if not _s3_enabled():
        return
    for item in _list_s3_objects("analytics_snapshot_"):
        modified = item.get("LastModified")
        if modified and modified.replace(tzinfo=None) < cutoff:
            try:
                _delete_s3_key(item["Key"])
            except Exception:
                continue


def _overview_for_refresh(meta, start, end, previous_end):
    """Advance rolling Overview windows without changing fixed date ranges."""
    if meta.get("view") != "overview" or meta.get("offset"):
        return meta
    filters = meta.get("filters") or {}
    if meta.get("period") == "Month to date" and not filters.get("after"):
        return dict(meta, filters=dict(filters, from_date=end[:7] + "-01", to_date=end))
    # Pre-period bundles do not distinguish custom dates. Recognize only
    # the unfiltered default covering the previous successful snapshot.
    legacy_default = (
        "period" not in meta and previous_end
        and filters.get("from_date") == start and filters.get("to_date") == previous_end
        and not set(_normalized_filters(filters)) - {"company", "from_date", "to_date", "role"}
    )
    if not legacy_default and meta.get("period") != "Available":
        return meta
    return dict(meta, period="Available", filters=dict(filters, from_date=start, to_date=end))


def _sales_for_refresh(meta, end, previous_end):
    """Advance the daily sales dashboard, preserving custom periods and register cursors."""
    if meta.get("view") != "sales" or meta.get("offset"):
        return meta
    filters = meta.get("filters") or {}
    if filters.get("target_period") == "Monthly" or filters.get("after"):
        return meta
    legacy_default = (
        "period" not in meta and previous_end
        and filters.get("from_date") == previous_end[:7] + "-01"
        and filters.get("to_date") == previous_end
        and not set(_normalized_filters(filters)) - {"company", "from_date", "to_date", "role"}
    )
    if not legacy_default and meta.get("period") != "Month to date":
        return meta
    return dict(meta, period="Month to date", filters=dict(filters, from_date=end[:7] + "-01", to_date=end))


def _refresh_cached_reports(start, end, previous_end, batch_id=None, *, started=None):
    """Refresh known permission-bound responses into one report object.

    The cache can contain many view/filter responses, but one fetch now writes
    them as a single aggregate object. It does not enumerate every patient,
    user or role and creates no reporting table.
    """
    started = started or now_datetime()
    previous_bundle = _published_bundle(strict=True)
    envelopes = dict(previous_bundle.get("reports", {}))
    if _s3_enabled():
        latest_by_key = {}
        for item in _list_s3_objects("reports/"):
            if (item.get("Key") or "").rsplit("/", 1)[-1].startswith("analytics_reports_"):
                continue
            key = _report_key_from_name(item.get("Key"))
            if not key or key in envelopes:
                continue
            previous = latest_by_key.get(key)
            if not previous or (item.get("LastModified") or "") > (previous.get("LastModified") or ""):
                latest_by_key[key] = item
        for item in list(latest_by_key.values())[:500]:
            try:
                raw = _s3_client().get_object(
                    Bucket=_s3_settings()["bucket"], Key=item["Key"]
                )["Body"].read()
                envelope = _read_report_envelope(raw)
                if envelope:
                    envelopes[_report_key_from_name(item.get("Key"))] = envelope
            except Exception:
                continue
    else:
        root = Path(frappe.get_site_path(REPORT_DIR))
        if root.is_dir():
            latest_by_key = {}
            for item in root.glob("*.json.gz"):
                if item.name.startswith("analytics_reports_"):
                    continue
                key = _report_key_from_name(item.name)
                if not key or key in envelopes:
                    continue
                previous = latest_by_key.get(key)
                if not previous or item.stat().st_mtime > previous.stat().st_mtime:
                    latest_by_key[key] = item
            for item in list(latest_by_key.values())[:500]:
                try:
                    envelope = _read_report_envelope(item.read_bytes())
                    if envelope:
                        envelopes[_report_key_from_name(item.name)] = envelope
                except OSError:
                    continue
    _ensure_defaults(envelopes, start, end)
    return _merge_reports(envelopes, start, end, previous_end, started, batch_id)


def _ensure_defaults(envelopes, start, end):
    """Seed rolling dashboard tabs independently of old fixed-date filter requests."""
    from . import api

    previous = frappe.session.user
    try:
        frappe.set_user("Administrator")
        companies = [row.name for row in api.companies()]
        company = frappe.defaults.get_user_default("Company") or frappe.defaults.get_global_default(
            "company"
        )
        if company not in companies:
            company = companies[0] if companies else ""
    finally:
        frappe.set_user(previous)
    for view in (
        "overview",
        "encounters",
        "sales",
        "shipping",
        "leads",
        "patients",
        "activity",
        "targets",
    ):
        filters = dict(
            company=company,
            from_date=end[:7] + "-01",
            to_date=end,
            motion="All",
            comparison="none",
            target_period="Daily",
            team="",
            agent="",
        )
        envelopes["default-" + view] = {
            "meta": {
                "user": "Administrator",
                "view": view,
                "filters": filters,
                "offset": 0,
                "period": "Month to date",
            }
        }


def _merge_reports(envelopes, start, end, previous_end, started, batch_id):
    from . import api, incremental

    previous = frappe.session.user
    versions = incremental.source_versions()
    refreshed = reused = 0
    rendered = {}
    access = {}
    try:
        for old_key, envelope in envelopes.items():
            meta = envelope.get("meta", {}) if isinstance(envelope, dict) else {}
            user, view = meta.get("user"), meta.get("view")
            if not user or view not in incremental.DEPENDENCIES:
                continue
            try:
                if user != frappe.session.user:
                    frappe.set_user(user)
                if user not in access:
                    if not frappe.db.get_value("User", user, "enabled"):
                        continue
                    api.check_session()
                    permissions = api.scope()
                    with api.visibility.reporting(permissions):
                        access[user] = (permissions, incremental.access_version(permissions))
                permissions, grant = access[user]
                meta = _overview_for_refresh(meta, start, end, previous_end)
                meta = _sales_for_refresh(meta, end, previous_end)
                meta = _rolling_period(meta, start, end)
                filters = meta.get("filters") or {}
                report = api.Report(filters, meta.get("offset", 0), 0, permissions=permissions)
                users = report.permissions.users
                meta = dict(meta, scope_users=sorted(users) if users is not None else None)
                token = grant if user != "Administrator" else None
                if token:
                    meta["access_version"] = token
                key = report_key(view, filters, meta.get("offset"), users, filters.get("role"), token)
                if key in rendered:
                    continue
                version = incremental.signature(view, report, versions, grant, getdate(end))
                saved = envelope.get("result")
                if old_key == key and saved and envelope.get("input_version") == version:
                    result = dict(saved)
                    reused += 1
                else:
                    if not getattr(report.permissions, "dimensions", None):
                        report.daily_cache = incremental.DailyCache(versions, grant)
                    result = report.render(view)
                    refreshed += 1
                result["timestamp"] = str(started)[:19]
                rendered[key] = {"meta": meta, "result": result, "input_version": version}
            except frappe.PermissionError:
                # A revoked role must never reappear from the previous bundle.
                continue
    finally:
        frappe.set_user(previous)
    if not rendered:
        raise RuntimeError("No permitted reports could be refreshed.")
    checkpoint = {"refreshed": refreshed, "reused": reused}
    name = _write_report_bundle(rendered, stamped=started, batch_id=batch_id, checkpoint=checkpoint)
    return {"reports_object": name, "reports_refreshed": refreshed, "reports_reused": reused}


def _rolling_period(meta, start, end):
    """Only move known rolling periods. Preserve explicitly selected historical windows."""
    if meta.get("offset") or meta.get("view") in ("overview", "sales"):
        return meta
    filters = meta.get("filters") or {}
    if filters.get("after"):
        return meta
    if meta.get("view") == "targets" and (
        meta.get("period") != "Month to date" or filters.get("target_period") == "Monthly"
    ):
        return meta
    if meta.get("period") == "Available":
        return dict(meta, filters=dict(filters, from_date=start, to_date=end))
    if meta.get("period") == "Month to date":
        return dict(meta, filters=dict(filters, from_date=end[:7] + "-01", to_date=end))
    return meta


def validate_settings(doc, method=None):
    """Validate the per-site storage mapping before saving."""
    prefix = (doc.get("s3_prefix") or "").strip().strip("/")
    if not prefix:
        prefix = f"vobiz-analytics/{frappe.local.site}"
        doc.s3_prefix = prefix
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", prefix):
        frappe.throw("S3 folder prefix contains unsupported characters.")


def sync_schedule(doc=None, method=None):
    """Keep one native Frappe cron job aligned with Analytics Settings."""
    if doc is None:
        doc = settings()
    value = str(doc.fetch_time or "00:00:00")
    try:
        hour, minute = [int(x) for x in value[:5].split(":")]
        if not 0 <= hour <= 23 or not 0 <= minute <= 59:
            raise ValueError
    except (TypeError, ValueError):
        frappe.throw("Choose a valid fetch time.")
    method_name = "vobiz_analytics.snapshot.run_scheduled"
    values = {
        "method": method_name,
        "frequency": "Cron",
        "cron_format": f"{minute} {hour} * * *",
        "stopped": int(not bool(doc.enabled)),
    }
    job_name = frappe.db.get_value("Scheduled Job Type", {"method": method_name}, "name")
    if job_name:
        frappe.db.set_value("Scheduled Job Type", job_name, values, update_modified=False)
    else:
        frappe.get_doc(
            {"doctype": "Scheduled Job Type", "name": method_name, **values}
        ).insert(ignore_permissions=True)
    frappe.clear_cache()
    return values


def run_scheduled():
    doc = settings()
    if not doc.enabled:
        return {"status": "disabled"}
    return build(refresh_reports=True)


def build(refresh_reports=False):
    # MariaDB named locks are connection scoped. They survive commits and
    # Redis flushes during asset builds and release if the worker disconnects.
    name = "vobiz-analytics:" + hashlib.sha256(frappe.local.site.encode()).hexdigest()[:32]
    acquired = frappe.db.sql("select get_lock(%s, 0)", (name,))[0][0]
    if acquired is None:
        raise RuntimeError("Unable to acquire the analytics refresh lock.")
    if not acquired:
        return {"status": "running"}
    try:
        return _build_locked(refresh_reports)
    finally:
        frappe.db.sql("select release_lock(%s)", (name,))


def _build_locked(refresh_reports):
    doc = settings()
    started = now_datetime()
    object_name = _snapshot_object_name(started)
    batch_id = f"fetch-{started.strftime('%Y%m%dT%H%M%S-%f')}"
    doc.db_set(
        {"last_started": started, "last_status": "Running", "last_error": ""}, update_modified=False
    )
    frappe.db.commit()
    try:
        end = getdate(today())
        start = max(getdate(doc.from_date or add_months(end, -1)), end - timedelta(days=365))
        payload = {
            "version": 1,
            "created_at": str(started),
            "from_date": str(start),
            "to_date": str(end),
            "source": "local_frappe",
            "status": "ready",
        }
        if refresh_reports:
            payload.update(
                _refresh_cached_reports(
                    str(start),
                    str(end),
                    str(doc.last_completed or "")[:10],
                    batch_id=batch_id,
                    started=started,
                )
            )
        # This manifest is intentionally separate from live permissions. The report API
        # only serves a response after the signed-in user's normal scope has been checked.
        payload["snapshot_object"] = object_name
        _write_manifest(payload, object_name, batch_id=batch_id)
        try:
            _prune_reports(doc.retention_months)
            _prune_snapshots(doc.retention_months)
        except Exception:
            frappe.log_error(title="Analytics archive retention cleanup failed")
        doc.db_set(
            {"last_completed": now_datetime(), "last_status": "Ready", "last_error": ""},
            update_modified=False,
        )
        frappe.db.commit()
        return {
            "status": "ready",
            "from_date": str(start),
            "to_date": str(end),
            "refreshed": payload.get("reports_refreshed"),
            "reused": payload.get("reports_reused"),
        }
    except Exception as exc:
        frappe.db.rollback()
        _record_upload_event("Failed", _s3_key(object_name), error=exc, batch_id=batch_id)
        doc.db_set({"last_status": "Failed", "last_error": str(exc)[:2000]}, update_modified=False)
        # RQ rolls back failed jobs, so save the failure separately.
        frappe.db.commit()
        raise


@frappe.whitelist()
def fetch_progress():
    if frappe.session.user == "Guest":
        frappe.throw("Not permitted", frappe.PermissionError)
    doc = settings()
    return {"last_status": doc.last_status, "last_completed": str(doc.last_completed or "")}


@frappe.whitelist()
def get_status():
    if frappe.session.user == "Guest":
        frappe.throw("Not permitted", frappe.PermissionError)
    return status()


@frappe.whitelist()
def get_upload_history(limit=50):
    """Return recent snapshot upload events for the protected settings page."""
    if frappe.session.user == "Guest" or not ({"Administrator", "System Manager"} & set(frappe.get_roles())):
        frappe.throw("Only Administrator and System Manager may view S3 upload history.", frappe.PermissionError)
    try:
        limit = max(1, min(int(limit or 50), MAX_UPLOAD_LOG_ENTRIES))
    except (TypeError, ValueError):
        limit = 50
    combined = _read_local_upload_log() + _read_s3_upload_log()
    if _s3_enabled():
        known_objects = {str(entry.get("object")) for entry in combined if isinstance(entry, dict)}
        for prefix, detail in (
            ("analytics_snapshot_", "Snapshot uploaded"),
            (SNAPSHOT_FILE, "Snapshot uploaded"),
            ("reports/", "Report cache uploaded"),
        ):
            try:
                for item in _list_s3_objects(prefix):
                    object_name = item.get("Key")
                    if not object_name or object_name in known_objects:
                        continue
                    modified = item.get("LastModified")
                    combined.append(
                        {
                            "timestamp": modified.isoformat() if modified else str(now_datetime()),
                            "status": "Success",
                            "object": object_name,
                            "size_bytes": int(item.get("Size") or 0),
                            "error": "",
                            "details": detail,
                        }
                    )
                    known_objects.add(object_name)
            except Exception:
                continue
    unique = {}
    for entry in combined:
        if not isinstance(entry, dict):
            continue
        entry = dict(entry)
        if str(entry.get("status", "")).lower() in {"ready", "success"}:
            entry["status"] = "Success"
        key = (
            entry.get("timestamp", ""),
            entry.get("status", ""),
            entry.get("object", ""),
            entry.get("error", ""),
        )
        unique[key] = entry
    entries = list(unique.values())
    if _s3_enabled():
        snapshots = sorted(list(_list_s3_objects("analytics_snapshot_")), key=lambda row: row.get("LastModified") or "")
        reports = sorted(list(_list_s3_objects("reports/")), key=lambda row: row.get("LastModified") or "")
        event_by_object = {}
        for entry in entries:
            event_by_object.setdefault(entry.get("object"), entry)
        paired = []
        paired_objects = set()
        for index, snapshot_item in enumerate(snapshots):
            snapshot_time = snapshot_item.get("LastModified")
            previous_time = snapshots[index - 1].get("LastModified") if index else None
            batch_reports = [
                item for item in reports
                if (not snapshot_time or item.get("LastModified") <= snapshot_time)
                and (not previous_time or item.get("LastModified") > previous_time)
            ]
            snapshot_key = snapshot_item.get("Key", "")
            snapshot_event = event_by_object.get(snapshot_key, {})
            report_events = [event_by_object.get(item.get("Key", ""), {}) for item in batch_reports]
            failed = snapshot_event.get("status") == "Failed" or any(event.get("status") == "Failed" for event in report_events)
            object_names = [snapshot_key] + [item.get("Key", "") for item in batch_reports]
            object_names = [name for name in object_names if name]
            errors = [event.get("error", "") for event in [snapshot_event] + report_events if event.get("error")]
            paired.append(
                {
                    "timestamp": snapshot_time.isoformat() if snapshot_time else snapshot_event.get("timestamp", ""),
                    "status": "Failed" if failed else "Success",
                    "object": " + ".join(object_names),
                    "size_bytes": int(snapshot_item.get("Size") or 0) + sum(int(item.get("Size") or 0) for item in batch_reports),
                    "error": "; ".join(errors),
                    "details": "Snapshot + report caches uploaded" if not failed else "Snapshot/report upload failed",
                }
            )
            paired_objects.update(object_names)
        # A manual report refresh can finish after the last snapshot. Keep it
        # visible by attaching those archives to the latest snapshot row.
        if snapshots:
            last_snapshot_time = snapshots[-1].get("LastModified")
            trailing = [item for item in reports if item.get("Key") not in paired_objects and (not last_snapshot_time or item.get("LastModified") > last_snapshot_time)]
            if trailing:
                row = paired[-1]
                names = [item.get("Key", "") for item in trailing if item.get("Key")]
                row["object"] = " + ".join([row.get("object", "")] + names)
                row["size_bytes"] += sum(int(item.get("Size") or 0) for item in trailing)
                row["timestamp"] = max(row.get("timestamp", ""), *(item.get("LastModified").isoformat() for item in trailing if item.get("LastModified")))
                paired_objects.update(names)
        failures = [entry for entry in entries if entry.get("status") == "Failed" and entry.get("object") not in paired_objects]
        entries = sorted(paired + failures, key=lambda value: value.get("timestamp", ""), reverse=True)
    else:
        entries = sorted(entries, key=lambda value: value.get("timestamp", ""), reverse=True)
    return {
        "storage": "S3" if _s3_enabled() else "Local fallback",
        "prefix": _s3_prefix(),
        "entries": entries[:limit],
    }


@frappe.whitelist(methods=["POST"])
def fetch_now():
    if frappe.session.user == "Guest" or not ({"Administrator", "System Manager"} & set(frappe.get_roles())):
        frappe.throw("Only Administrator and System Manager may fetch analytics data.", frappe.PermissionError)
    doc = settings()
    if doc.last_status in ("Queued", "Running"):
        return {"status": str(doc.last_status).lower(), "started": str(doc.last_started or "")}
    started = now_datetime()
    doc.db_set({"last_started": started, "last_status": "Queued", "last_error": ""}, update_modified=False)
    frappe.enqueue(
        "vobiz_analytics.snapshot.run_manual_fetch",
        queue="long",
        timeout=3600,
        job_name="vobiz-analytics-manual-fetch",
        enqueue_after_commit=True,
    )
    return {"status": "queued", "started": str(started)}


def run_manual_fetch():
    """Run a manual refresh in a worker so the Desk request stays responsive."""
    return build(refresh_reports=True)
