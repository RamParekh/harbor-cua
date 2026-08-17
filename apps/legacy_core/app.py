"""Harbor / Pioneer vendor core — frames, tables, no test IDs, injectable faults."""

from __future__ import annotations

import asyncio
import time
from typing import Annotated
from urllib.parse import quote

from fastapi import Cookie, FastAPI, Form, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from apps.legacy_core.data import MEMBERS

app = FastAPI(title="Vendor Core (local proxy)", docs_url=None, redoc_url=None)

TENANTS = {
    "harbor": {
        "name": "Harbor Credit Union",
        "short": "HCU Core 4.2",
        "id_label": "Member #",
        "search_button": "Search Member",
        "inquiry_title": "Member Inquiry",
        "detail_title": "Member Profile",
        "open_button": "Open Sub-Account",
        "confirm_open": "Confirm Open Account",
        "home": "/harbor/",
    },
    "pioneer": {
        "name": "Pioneer Community Bank",
        "short": "PCB Host 4.2",
        "id_label": "CIF",
        "search_button": "Find CIF",
        "inquiry_title": "CIF Inquiry",
        "detail_title": "CIF Record",
        "open_button": "New Sub-Account",
        "confirm_open": "Confirm New Account",
        "home": "/pioneer/",
    },
}

SESSION_MAX_AGE_S = 600
_sessions: dict[str, dict] = {}


def _css() -> str:
    return """
    body { margin:0; font-family: Tahoma, Verdana, sans-serif; background:#d4d0c8; color:#000; font-size:13px; }
    a { color:#000080; }
    .top { background:#000080; color:#fff; padding:6px 10px; font-weight:bold; }
    .crumb { background:#c0c0c0; border-bottom:2px solid #808080; padding:4px 8px; font-size:11px; }
    table.layout { width:100%; border-collapse:collapse; background:#d4d0c8; }
    table.grid { border:2px inset #fff; background:#fff; }
    table.grid td, table.grid th { border:1px solid #808080; padding:4px 8px; }
    input.field { font-family: Courier New, monospace; background:#fff; border:2px inset #808080; }
    button, input[type=submit] { font-family: Tahoma; background:#d4d0c8; border:2px outset #fff; padding:2px 10px; }
    .err { color:#800000; font-weight:bold; }
    .notice { background:#ffffcc; border:2px solid #808000; padding:10px; }
    iframe.main { width:100%; height:520px; border:2px inset #808080; background:#fff; }
    """


def _page(tenant: str, title: str, body: str, *, in_frame: bool = False) -> str:
    t = TENANTS[tenant]
    chrome = ""
    if not in_frame:
        chrome = f"""
        <div class="top">{t['name']} — {t['short']}</div>
        <div class="crumb">Back-office &gt; Servicing &gt; {title}</div>
        """
    return f"""<!DOCTYPE html>
<html>
<head><title>{title}</title><style>{_css()}</style></head>
<body>
{chrome}
{body}
</body>
</html>"""


def _shell(tenant: str, src: str) -> str:
    t = TENANTS[tenant]
    body = f"""
    <table class="layout" role="presentation">
      <tr>
        <td style="width:180px; vertical-align:top; background:#c0c0c0; border-right:2px solid #808080; padding:8px;">
          <b>Functions</b>
          <table class="grid" style="width:100%; margin-top:6px;">
            <tr><td><a href="/{tenant}/search" target="work">{t['inquiry_title']}</a></td></tr>
            <tr><td><a href="/{tenant}/open" target="work">{t['open_button']}</a></td></tr>
          </table>
        </td>
        <td style="padding:8px;">
          <iframe class="main" name="work" title="Work area" src="{src}"></iframe>
        </td>
      </tr>
    </table>
    """
    return _page(tenant, t["short"], body)


def _touch_session(sid: str | None, tenant: str) -> str:
    if not sid or sid not in _sessions:
        sid = f"s{int(time.time() * 1000)}"
        _sessions[sid] = {"tenant": tenant, "created": time.time(), "hits": 0, "expired": False}
    _sessions[sid]["hits"] += 1
    return sid


def _expired(sid: str | None) -> bool:
    if not sid or sid not in _sessions:
        return False
    s = _sessions[sid]
    if s.get("expired"):
        return True
    if time.time() - s["created"] > SESSION_MAX_AGE_S:
        s["expired"] = True
        return True
    return False


def _expire_html(tenant: str) -> str:
    body = """
    <table class="grid" role="alert">
      <tr><th>Session</th></tr>
      <tr><td class="err">Your session has expired. Re-authenticate to continue.</td></tr>
    </table>
    """
    return _page(tenant, "Session expired", body, in_frame=True)


@app.get("/")
def root() -> RedirectResponse:
    return RedirectResponse("/harbor/")


@app.get("/health")
def health() -> dict:
    return {"ok": True, "tenants": list(TENANTS)}


@app.get("/harbor/")
def harbor_home() -> HTMLResponse:
    return HTMLResponse(_shell("harbor", "/harbor/search"))


@app.get("/pioneer/")
def pioneer_home() -> HTMLResponse:
    return HTMLResponse(_shell("pioneer", "/pioneer/search"))


@app.get("/{tenant}/search")
async def search_form(
    tenant: str,
    request: Request,
    q: str | None = None,
    delay_ms: int = Query(default=0),
    force_timeout: int = Query(default=0),
    interstitial: int = Query(default=0),
    hc_session: Annotated[str | None, Cookie()] = None,
) -> Response:
    if tenant not in TENANTS:
        return HTMLResponse("unknown tenant", status_code=404)
    if delay_ms:
        await asyncio.sleep(delay_ms / 1000)
    sid = _touch_session(hc_session, tenant)
    if force_timeout:
        _sessions[sid]["expired"] = True
    if _expired(sid):
        resp = HTMLResponse(_expire_html(tenant))
        resp.set_cookie("hc_session", sid)
        return resp

    t = TENANTS[tenant]
    err = ""
    result_rows = ""
    if q is not None:
        raw = q.strip()
        if not raw.isdigit() or len(raw) != 5:
            err = f"<p class='err' role='alert'>Validation error: {t['id_label']} must be a 5-digit identifier.</p>"
        elif raw == "00000" or raw not in MEMBERS:
            err = f"<p class='err' role='alert'>Record not found for {t['id_label']} {raw}.</p>"
        elif MEMBERS[raw].status == "restricted":
            err = "<p class='err' role='alert'>Permission denied: operator is not authorized for this record.</p>"
        else:
            m = MEMBERS[raw]
            href = f"/{tenant}/member/{m.member_id}"
            result_rows = f"""
            <table class="grid" role="table" aria-label="Search results">
              <tr><th>{t['id_label']}</th><th>Name</th><th></th></tr>
              <tr>
                <td>{m.member_id}</td>
                <td>{m.name}</td>
                <td><a href="{href}">Open</a></td>
              </tr>
            </table>
            """

    if interstitial and q:
        body = f"""
        <div class="notice" role="dialog" aria-label="System notice">
          <p><b>System notice</b></p>
          <p>Scheduled maintenance window in effect. Continue to acknowledge.</p>
          <p><a href="/{tenant}/search?q={quote(q or '')}">Continue</a></p>
        </div>
        """
        html = _page(tenant, "Notice", body, in_frame=True)
        resp = HTMLResponse(html)
        resp.set_cookie("hc_session", sid)
        return resp

    body = f"""
    <h1 style="font-size:14px;">{t['inquiry_title']}</h1>
    <form method="get" action="/{tenant}/search" role="search" aria-label="{t['inquiry_title']}">
      <table class="grid" role="presentation">
        <tr>
          <td><label for="q">{t['id_label']}</label></td>
          <td><input class="field" id="q" name="q" value="{q or ''}" aria-label="{t['id_label']}"></td>
          <td><input type="submit" value="{t['search_button']}"></td>
        </tr>
      </table>
    </form>
    {err}
    {result_rows}
    """
    resp = HTMLResponse(_page(tenant, t["inquiry_title"], body, in_frame=True))
    resp.set_cookie("hc_session", sid)
    return resp


@app.get("/{tenant}/member/{member_id}")
async def member_detail(
    tenant: str,
    member_id: str,
    delay_ms: int = 0,
    hc_session: Annotated[str | None, Cookie()] = None,
) -> Response:
    if tenant not in TENANTS:
        return HTMLResponse("unknown tenant", status_code=404)
    if delay_ms:
        await asyncio.sleep(delay_ms / 1000)
    sid = _touch_session(hc_session, tenant)
    if _expired(sid):
        resp = HTMLResponse(_expire_html(tenant))
        resp.set_cookie("hc_session", sid)
        return resp
    t = TENANTS[tenant]
    m = MEMBERS.get(member_id)
    if not m:
        body = f"<p class='err' role='alert'>Record not found for {t['id_label']} {member_id}.</p>"
        return HTMLResponse(_page(tenant, "Not found", body, in_frame=True))
    if m.status == "restricted":
        body = "<p class='err' role='alert'>Permission denied: operator is not authorized for this record.</p>"
        return HTMLResponse(_page(tenant, "Denied", body, in_frame=True))
    body = f"""
    <h1 style="font-size:14px;">{t['detail_title']}</h1>
    <table class="grid" role="table" aria-label="Account summary">
      <tr><th>{t['id_label']}</th><td>{m.member_id}</td></tr>
      <tr><th>Name</th><td>{m.name}</td></tr>
      <tr><th>Savings balance</th><td><span aria-label="Savings balance">{m.savings_balance}</span></td></tr>
      <tr><th>Status</th><td>Active</td></tr>
    </table>
    <p><a href="/{tenant}/open?member_id={m.member_id}">{t['open_button']}</a></p>
    """
    resp = HTMLResponse(_page(tenant, t["detail_title"], body, in_frame=True))
    resp.set_cookie("hc_session", sid)
    return resp


@app.get("/{tenant}/open")
def open_form(
    tenant: str,
    member_id: str = "",
    hc_session: Annotated[str | None, Cookie()] = None,
) -> Response:
    if tenant not in TENANTS:
        return HTMLResponse("unknown tenant", status_code=404)
    sid = _touch_session(hc_session, tenant)
    if _expired(sid):
        resp = HTMLResponse(_expire_html(tenant))
        resp.set_cookie("hc_session", sid)
        return resp
    t = TENANTS[tenant]
    body = f"""
    <h1 style="font-size:14px;">{t['open_button']}</h1>
    <form method="post" action="/{tenant}/open" aria-label="{t['open_button']}">
      <table class="grid" role="presentation">
        <tr>
          <td><label for="member_id">{t['id_label']}</label></td>
          <td><input class="field" id="member_id" name="member_id" value="{member_id}" aria-label="{t['id_label']}"></td>
        </tr>
        <tr>
          <td><label for="product">Product</label></td>
          <td>
            <select id="product" name="product" aria-label="Product">
              <option value="savings">Secondary Savings</option>
              <option value="money_market">Money Market</option>
            </select>
          </td>
        </tr>
        <tr>
          <td><label for="amount">Initial deposit</label></td>
          <td><input class="field" id="amount" name="amount" value="25.00" aria-label="Initial deposit"></td>
        </tr>
        <tr>
          <td colspan="2"><input type="submit" value="{t['confirm_open']}"></td>
        </tr>
      </table>
    </form>
    """
    resp = HTMLResponse(_page(tenant, t["open_button"], body, in_frame=True))
    resp.set_cookie("hc_session", sid)
    return resp


@app.post("/{tenant}/open")
def open_submit(
    tenant: str,
    member_id: Annotated[str, Form()],
    product: Annotated[str, Form()],
    amount: Annotated[str, Form()],
    hc_session: Annotated[str | None, Cookie()] = None,
) -> Response:
    if tenant not in TENANTS:
        return HTMLResponse("unknown tenant", status_code=404)
    sid = _touch_session(hc_session, tenant)
    t = TENANTS[tenant]
    if member_id not in MEMBERS:
        body = f"<p class='err' role='alert'>Record not found for {t['id_label']} {member_id}.</p>"
        resp = HTMLResponse(_page(tenant, "Not found", body, in_frame=True))
        resp.set_cookie("hc_session", sid)
        return resp
    try:
        dollars = float(amount.replace("$", "").replace(",", ""))
    except ValueError:
        body = "<p class='err' role='alert'>Validation error: initial deposit must be a number.</p>"
        resp = HTMLResponse(_page(tenant, "Validation", body, in_frame=True))
        resp.set_cookie("hc_session", sid)
        return resp
    if dollars < 25:
        body = "<p class='err' role='alert'>Validation error: minimum opening deposit is $25.00.</p>"
        resp = HTMLResponse(_page(tenant, "Validation", body, in_frame=True))
        resp.set_cookie("hc_session", sid)
        return resp
    conf = f"OA-{member_id}-{int(time.time()) % 100000}"
    body = f"""
    <h1 style="font-size:14px;">Confirmation</h1>
    <p role="status">Sub-account opened.</p>
    <table class="grid" aria-label="Confirmation">
      <tr><th>Confirmation</th><td><span aria-label="Confirmation number">{conf}</span></td></tr>
      <tr><th>Product</th><td>{product}</td></tr>
      <tr><th>Deposit</th><td>{amount}</td></tr>
    </table>
    """
    resp = HTMLResponse(_page(tenant, "Confirmation", body, in_frame=True))
    resp.set_cookie("hc_session", sid)
    return resp


def run(host: str = "127.0.0.1", port: int = 8765) -> None:
    import uvicorn

    uvicorn.run("apps.legacy_core.app:app", host=host, port=port, reload=False, log_level="warning")
