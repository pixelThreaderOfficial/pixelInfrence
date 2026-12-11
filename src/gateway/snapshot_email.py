"""HTML email template and CSV attachment builders for /snapshot reports."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import html as html_lib
import io
from typing import Any

_PROVIDER_LABELS: dict[str, str] = {
    "groq": "Groq",
    "gemini": "Google Gemini",
    "nvidia": "NVIDIA Nemotron",
    "supabase": "Supabase",
    "resend": "Resend",
}


def _provider_label(name: str) -> str:
    return _PROVIDER_LABELS.get(name, name)


def _format_utc(iso_str: str) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    except ValueError:
        return iso_str


def _format_duration(seconds: Any) -> str:
    total = max(0, int(seconds or 0))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes}m {secs}s"
    if minutes > 0:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def _csv_bytes(headers: list[str], rows: list[list[Any]]) -> list[int]:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return list(buf.getvalue().encode("utf-8"))


def build_snapshot_csv_attachments(
    snapshot: dict[str, Any], timestamp_slug: str
) -> list[dict[str, Any]]:
    """Build organized CSV attachments for a snapshot report."""
    usage = snapshot.get("usage", {})
    totals = usage.get("totals", {})
    by_model = usage.get("by_model", [])
    history = usage.get("history", [])
    cache = snapshot.get("cache", {})
    cache_summary = cache.get("summary", {})
    key_pool = cache.get("key_pool", {})
    connections = snapshot.get("connections", [])
    user = snapshot.get("user", {})

    active_keys = 0
    cooldown_keys = 0
    pool_rows: list[list[Any]] = []
    for provider, slots in key_pool.items():
        if not isinstance(slots, list):
            continue
        for slot in slots:
            status = str(slot.get("status") or "unknown")
            if status == "active":
                active_keys += 1
            else:
                cooldown_keys += 1
            models = slot.get("models") or {}
            active_models: list[str] = []
            cd_models: list[str] = []
            if isinstance(models, dict):
                for model_name, model_info in models.items():
                    if isinstance(model_info, dict) and model_info.get("status") != "active":
                        cd_models.append(
                            f"{model_name} ({model_info.get('cooldown_remaining_seconds', 0)}s)"
                        )
                    else:
                        active_models.append(str(model_name))
            elif isinstance(models, list):
                for m in models:
                    if isinstance(m, dict):
                        if m.get("status") == "active":
                            active_models.append(str(m.get("model") or ""))
                        else:
                            cd_models.append(
                                f"{m.get('model')} ({m.get('cooldown_remaining_seconds', 0)}s)"
                            )
            pool_rows.append(
                [
                    _provider_label(str(provider)),
                    slot.get("index", slot.get("slot_index", "")),
                    status,
                    ", ".join(active_models) if active_models else "—",
                    ", ".join(cd_models) if cd_models else "—",
                    slot.get("cooldown_remaining_seconds", 0),
                ]
            )

    summary_rows: list[list[Any]] = [
        ["Generated At (UTC)", _format_utc(str(snapshot.get("generated_at") or ""))],
        ["Recipient Email", user.get("email") or "—"],
        ["Total Requests", int(totals.get("requests") or 0)],
        ["Prompt Tokens", int(totals.get("prompt_tokens") or 0)],
        ["Completion Tokens", int(totals.get("completion_tokens") or 0)],
        ["Total Tokens", int(totals.get("total_tokens") or 0)],
        ["Usage Errors", int(totals.get("errors") or 0)],
        ["Uptime", _format_duration(cache_summary.get("uptime_seconds"))],
        ["Buffered Logs", int(cache_summary.get("log_count") or 0)],
        ["Cached Errors", int(cache_summary.get("error_count") or 0)],
        ["Active Provider Keys", active_keys],
        ["Cooldown Provider Keys", cooldown_keys],
    ]
    for conn in connections:
        summary_rows.append(
            [
                f"Connection: {conn.get('label') or conn.get('name') or 'unknown'}",
                f"{conn.get('status', 'unknown')} ({conn.get('detail', '')})",
            ]
        )

    model_rows = [
        [
            _provider_label(str(row.get("provider") or "")),
            str(row.get("model") or ""),
            int(row.get("requests") or 0),
            int(row.get("prompt_tokens") or 0),
            int(row.get("completion_tokens") or 0),
            int(row.get("total_tokens") or 0),
            int(row.get("errors") or 0),
        ]
        for row in by_model
    ]

    history_rows = [
        [
            _format_utc(str(row.get("created_at") or "")),
            _provider_label(str(row.get("provider") or "")),
            str(row.get("model") or ""),
            int(row.get("prompt_tokens") or 0),
            int(row.get("completion_tokens") or 0),
            int(row.get("total_tokens") or 0),
            int(row.get("status_code") or 0),
        ]
        for row in history
    ]

    return [
        {
            "filename": f"pixelinfrence-summary-{timestamp_slug}.csv",
            "content": _csv_bytes(["Metric", "Value"], summary_rows),
            "content_type": "text/csv",
        },
        {
            "filename": f"pixelinfrence-usage-by-model-{timestamp_slug}.csv",
            "content": _csv_bytes(
                [
                    "Provider",
                    "Model",
                    "Requests",
                    "Prompt Tokens",
                    "Completion Tokens",
                    "Total Tokens",
                    "Errors",
                ],
                model_rows,
            ),
            "content_type": "text/csv",
        },
        {
            "filename": f"pixelinfrence-usage-history-{timestamp_slug}.csv",
            "content": _csv_bytes(
                [
                    "Timestamp (UTC)",
                    "Provider",
                    "Model",
                    "Prompt Tokens",
                    "Completion Tokens",
                    "Total Tokens",
                    "Status Code",
                ],
                history_rows,
            ),
            "content_type": "text/csv",
        },
        {
            "filename": f"pixelinfrence-key-pool-{timestamp_slug}.csv",
            "content": _csv_bytes(
                [
                    "Provider",
                    "Key Slot",
                    "Status",
                    "Active Models",
                    "Cooldown Models",
                    "Cooldown Remaining (s)",
                ],
                pool_rows,
            ),
            "content_type": "text/csv",
        },
    ]


def render_snapshot_email_html(
    snapshot: dict[str, Any], attachment_names: list[str]
) -> str:
    """Render a clean, email-client-safe HTML report for the current snapshot."""
    esc = lambda v: html_lib.escape(str(v), quote=True)  # noqa: E731

    usage = snapshot.get("usage", {})
    totals = usage.get("totals", {})
    by_model = usage.get("by_model", [])
    history = usage.get("history", [])
    cache = snapshot.get("cache", {})
    cache_summary = cache.get("summary", {})
    key_pool = cache.get("key_pool", {})
    connections = snapshot.get("connections", [])
    user = snapshot.get("user", {})

    total_requests = int(totals.get("requests") or 0)
    prompt_tokens = int(totals.get("prompt_tokens") or 0)
    completion_tokens = int(totals.get("completion_tokens") or 0)
    total_tokens = int(totals.get("total_tokens") or 0)
    cached_errors = int(cache_summary.get("error_count") or 0)
    uptime_str = _format_duration(cache_summary.get("uptime_seconds"))
    generated_str = _format_utc(str(snapshot.get("generated_at") or ""))
    recipient = esc(user.get("email") or "Authenticated User")

    active_keys = 0
    total_keys = 0
    for slots in key_pool.values():
        if isinstance(slots, list):
            for slot in slots:
                total_keys += 1
                if slot.get("status") == "active":
                    active_keys += 1

    if by_model:
        model_rows_html = "".join(
            f"""
            <tr>
              <td style="padding:10px 12px;border-bottom:1px solid #e2e8f0;font-size:13px;color:#0f172a;font-weight:500;">{esc(_provider_label(str(row.get('provider') or '')))}</td>
              <td style="padding:10px 12px;border-bottom:1px solid #e2e8f0;font-size:12px;">
                <span style="display:inline-block;padding:2px 7px;border-radius:5px;background:#f1f5f9;border:1px solid #e2e8f0;color:#334155;font-family:'Cascadia Code',Consolas,monospace;">{esc(row.get('model') or '')}</span>
              </td>
              <td style="padding:10px 12px;border-bottom:1px solid #e2e8f0;font-size:13px;color:#0f172a;text-align:right;">{int(row.get('requests') or 0):,}</td>
              <td style="padding:10px 12px;border-bottom:1px solid #e2e8f0;font-size:13px;color:#475569;text-align:right;">{int(row.get('prompt_tokens') or 0):,}</td>
              <td style="padding:10px 12px;border-bottom:1px solid #e2e8f0;font-size:13px;color:#475569;text-align:right;">{int(row.get('completion_tokens') or 0):,}</td>
              <td style="padding:10px 12px;border-bottom:1px solid #e2e8f0;font-size:13px;color:#0f172a;font-weight:600;text-align:right;">{int(row.get('total_tokens') or 0):,}</td>
              <td style="padding:10px 12px;border-bottom:1px solid #e2e8f0;font-size:13px;text-align:right;color:{'#dc2626' if int(row.get('errors') or 0) > 0 else '#64748b'};">{int(row.get('errors') or 0):,}</td>
            </tr>
            """
            for row in by_model[:15]
        )
    else:
        model_rows_html = (
            '<tr><td colspan="7" style="padding:18px 12px;text-align:center;'
            'font-size:13px;color:#64748b;">No model usage recorded yet.</td></tr>'
        )

    conn_rows_html = "".join(
        f"""
        <tr>
          <td style="padding:8px 12px;border-bottom:1px solid #e2e8f0;font-size:13px;color:#0f172a;font-weight:500;">{esc(conn.get('label') or conn.get('name') or '')}</td>
          <td style="padding:8px 12px;border-bottom:1px solid #e2e8f0;font-size:12px;">
            <span style="display:inline-block;padding:2px 8px;border-radius:999px;font-weight:600;background:{'#ecfdf5' if conn.get('status') in ('healthy', 'configured') else '#fef2f2'};color:{'#047857' if conn.get('status') in ('healthy', 'configured') else '#b91c1c'};border:1px solid {'#a7f3d0' if conn.get('status') in ('healthy', 'configured') else '#fecaca'};">{esc(conn.get('status') or 'unknown')}</span>
          </td>
          <td style="padding:8px 12px;border-bottom:1px solid #e2e8f0;font-size:12px;color:#64748b;">{esc(conn.get('detail') or '')}</td>
        </tr>
        """
        for conn in connections
    )

    if history:
        history_rows_html = "".join(
            f"""
            <tr>
              <td style="padding:8px 12px;border-bottom:1px solid #e2e8f0;font-size:12px;color:#64748b;white-space:nowrap;">{esc(_format_utc(str(row.get('created_at') or '')))}</td>
              <td style="padding:8px 12px;border-bottom:1px solid #e2e8f0;font-size:12px;color:#0f172a;">{esc(_provider_label(str(row.get('provider') or '')))}</td>
              <td style="padding:8px 12px;border-bottom:1px solid #e2e8f0;font-size:12px;font-family:'Cascadia Code',Consolas,monospace;color:#334155;">{esc(row.get('model') or '')}</td>
              <td style="padding:8px 12px;border-bottom:1px solid #e2e8f0;font-size:12px;color:#0f172a;text-align:right;">{int(row.get('total_tokens') or 0):,}</td>
              <td style="padding:8px 12px;border-bottom:1px solid #e2e8f0;font-size:12px;text-align:right;font-weight:600;color:{'#047857' if int(row.get('status_code') or 0) < 400 else '#dc2626'};">{int(row.get('status_code') or 0)}</td>
            </tr>
            """
            for row in history[:10]
        )
    else:
        history_rows_html = (
            '<tr><td colspan="5" style="padding:16px 12px;text-align:center;'
            'font-size:13px;color:#64748b;">No recent requests recorded.</td></tr>'
        )

    attachment_items_html = "".join(
        f'<li style="margin:4px 0;font-family:\'Cascadia Code\',Consolas,monospace;font-size:12px;color:#334155;">{esc(name)}</li>'
        for name in attachment_names
    )

    error_color = "#dc2626" if cached_errors > 0 else "#047857"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width,initial-scale=1.0">
  <title>pixelInfrence Snapshot Report</title>
</head>
<body style="margin:0;padding:0;background-color:#f8fafc;font-family:'Plus Jakarta Sans',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#0f172a;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#f8fafc;padding:28px 12px;">
    <tr>
      <td align="center">
        <table role="presentation" width="640" cellspacing="0" cellpadding="0" style="max-width:640px;width:100%;background-color:#ffffff;border:1px solid #e2e8f0;border-radius:12px;overflow:hidden;">
          <!-- Header -->
          <tr>
            <td style="padding:24px 28px;border-bottom:1px solid #e2e8f0;background-color:#0f172a;color:#f8fafc;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td>
                    <span style="display:inline-block;padding:3px 9px;border-radius:6px;background-color:#4f46e5;color:#ffffff;font-size:11px;font-weight:700;letter-spacing:0.04em;text-transform:uppercase;">pixelInfrence</span>
                    <span style="display:inline-block;margin-left:6px;padding:3px 8px;border-radius:6px;background-color:#1e293b;color:#cbd5e1;font-size:11px;font-weight:600;border:1px solid #334155;">AAL2</span>
                    <h1 style="margin:12px 0 4px 0;font-size:20px;font-weight:700;color:#ffffff;letter-spacing:-0.01em;">Usage &amp; System Snapshot</h1>
                    <p style="margin:0;font-size:13px;color:#94a3b8;">Generated {esc(generated_str)} · Uptime {esc(uptime_str)}</p>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- KPI Strip -->
          <tr>
            <td style="padding:22px 28px 10px 28px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td width="25%" style="padding:12px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;vertical-align:top;">
                    <div style="font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;letter-spacing:0.04em;">Requests</div>
                    <div style="margin-top:6px;font-size:20px;font-weight:700;color:#0f172a;">{total_requests:,}</div>
                  </td>
                  <td width="8"></td>
                  <td width="25%" style="padding:12px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;vertical-align:top;">
                    <div style="font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;letter-spacing:0.04em;">Total Tokens</div>
                    <div style="margin-top:6px;font-size:20px;font-weight:700;color:#0f172a;">{total_tokens:,}</div>
                    <div style="margin-top:2px;font-size:11px;color:#64748b;">{prompt_tokens:,} in · {completion_tokens:,} out</div>
                  </td>
                  <td width="8"></td>
                  <td width="25%" style="padding:12px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;vertical-align:top;">
                    <div style="font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;letter-spacing:0.04em;">Cached Errors</div>
                    <div style="margin-top:6px;font-size:20px;font-weight:700;color:{error_color};">{cached_errors:,}</div>
                  </td>
                  <td width="8"></td>
                  <td width="25%" style="padding:12px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;vertical-align:top;">
                    <div style="font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;letter-spacing:0.04em;">Active Keys</div>
                    <div style="margin-top:6px;font-size:20px;font-weight:700;color:#0f172a;">{active_keys} <span style="font-size:13px;font-weight:500;color:#64748b;">/ {total_keys}</span></div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Usage by Model -->
          <tr>
            <td style="padding:18px 28px 8px 28px;">
              <h2 style="margin:0 0 10px 0;font-size:15px;font-weight:700;color:#0f172a;">Usage by Model &amp; Provider</h2>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border:1px solid #e2e8f0;border-radius:8px;border-collapse:separate;overflow:hidden;">
                <thead>
                  <tr style="background-color:#f8fafc;">
                    <th align="left" style="padding:9px 12px;border-bottom:1px solid #e2e8f0;font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;">Provider</th>
                    <th align="left" style="padding:9px 12px;border-bottom:1px solid #e2e8f0;font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;">Model</th>
                    <th align="right" style="padding:9px 12px;border-bottom:1px solid #e2e8f0;font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;">Req</th>
                    <th align="right" style="padding:9px 12px;border-bottom:1px solid #e2e8f0;font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;">Prompt</th>
                    <th align="right" style="padding:9px 12px;border-bottom:1px solid #e2e8f0;font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;">Comp</th>
                    <th align="right" style="padding:9px 12px;border-bottom:1px solid #e2e8f0;font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;">Total</th>
                    <th align="right" style="padding:9px 12px;border-bottom:1px solid #e2e8f0;font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;">Err</th>
                  </tr>
                </thead>
                <tbody>
                  {model_rows_html}
                </tbody>
              </table>
            </td>
          </tr>

          <!-- Connections -->
          <tr>
            <td style="padding:18px 28px 8px 28px;">
              <h2 style="margin:0 0 10px 0;font-size:15px;font-weight:700;color:#0f172a;">Providers &amp; Integrations</h2>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border:1px solid #e2e8f0;border-radius:8px;border-collapse:separate;overflow:hidden;">
                <tbody>
                  {conn_rows_html}
                </tbody>
              </table>
            </td>
          </tr>

          <!-- Recent Usage History -->
          <tr>
            <td style="padding:18px 28px 8px 28px;">
              <h2 style="margin:0 0 10px 0;font-size:15px;font-weight:700;color:#0f172a;">Recent Usage History (Latest 10)</h2>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border:1px solid #e2e8f0;border-radius:8px;border-collapse:separate;overflow:hidden;">
                <thead>
                  <tr style="background-color:#f8fafc;">
                    <th align="left" style="padding:8px 12px;border-bottom:1px solid #e2e8f0;font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;">Time</th>
                    <th align="left" style="padding:8px 12px;border-bottom:1px solid #e2e8f0;font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;">Provider</th>
                    <th align="left" style="padding:8px 12px;border-bottom:1px solid #e2e8f0;font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;">Model</th>
                    <th align="right" style="padding:8px 12px;border-bottom:1px solid #e2e8f0;font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;">Tokens</th>
                    <th align="right" style="padding:8px 12px;border-bottom:1px solid #e2e8f0;font-size:11px;font-weight:600;color:#64748b;text-transform:uppercase;">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {history_rows_html}
                </tbody>
              </table>
            </td>
          </tr>

          <!-- CSV Attachments Callout -->
          <tr>
            <td style="padding:18px 28px 24px 28px;">
              <div style="padding:14px 16px;background-color:#eef2ff;border:1px solid #c7d2fe;border-radius:8px;">
                <div style="font-size:13px;font-weight:700;color:#312e81;">Attached CSV Exports ({len(attachment_names)})</div>
                <ul style="margin:8px 0 0 0;padding-left:18px;">
                  {attachment_items_html}
                </ul>
              </div>
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="padding:16px 28px;border-top:1px solid #e2e8f0;background-color:#f8fafc;font-size:12px;color:#64748b;">
              Sent to {recipient} from <strong>pixelInfrence</strong> · Self-hosted LLM Inference Gateway
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""
