#
# SPDX-License-Identifier: Apache-2.0
#
"""Read-only queries against Cello's REST API.

The caller supplies the API root and an ``Authorization`` header value, so this
module has no opinion about where the token comes from. The copilot forwards the
end user's JWT; the MCP server in ``src/mcp-server/`` sends a per-user API key.
Both need the same five queries, which is why they live here rather than inside
either caller.

No function raises. Failures come back as ``{"ok": False, "error": ...}`` so an
LLM sees a message it can explain instead of the request aborting. Callers that
want an exception can check the flag.
"""
import requests

TIMEOUT = 30.0
HEALTH_TIMEOUT = 10.0

# common.serializers.PageQuerySerializer rejects a per_page above this.
MAX_PER_PAGE = 100


def error(message, detail="", hint=""):
    payload = {"ok": False, "error": message}
    if detail:
        payload["detail"] = detail
    if hint:
        payload["hint"] = hint
    return payload


def _use_supplied_auth(request):
    # Requests skips implicit .netrc authentication when auth is explicit.
    return request


def _response_detail(response, auth_header):
    detail = response.text
    credential = auth_header.partition(" ")[2].strip()
    if credential:
        detail = detail.replace(credential, "[redacted]")
    return detail[:500]


def get(api_base, auth_header, path, params=None):
    """Authenticated GET against the Cello REST API.

    Returns ``{"ok": True, "data": <parsed body>}`` or an error dict.
    """
    if not auth_header:
        return error(
            "No Authorization header to forward",
            hint=(
                "This client must be called on behalf of an authenticated user."
            ),
        )
    url = "%s/%s" % (api_base.rstrip("/"), path.lstrip("/"))
    try:
        resp = requests.get(
            url,
            headers={"Authorization": auth_header},
            auth=_use_supplied_auth,
            allow_redirects=False,
            params=params,
            timeout=TIMEOUT,
        )
    except requests.exceptions.ConnectionError:
        return error(
            "Cello API is not reachable",
            hint=(
                "Verify the API Engine is running and the API base is correct."
            ),
        )
    except requests.exceptions.Timeout:
        return error("Cello API request timed out")
    except (requests.exceptions.RequestException, ValueError):
        return error("Cello API request failed")

    if resp.status_code == 401:
        return error(
            "Cello rejected the request (HTTP 401)",
            detail=_response_detail(resp, auth_header),
            hint="Check that the credential is valid and has read access.",
        )
    if resp.status_code >= 300:
        return error(
            "Cello API returned HTTP %s" % resp.status_code,
            detail=_response_detail(resp, auth_header),
            hint="Check the API base URL and the Cello server state.",
        )
    try:
        return {"ok": True, "data": resp.json()}
    except ValueError:
        return error(
            "Cello returned a non-JSON response",
            detail=_response_detail(resp, auth_header),
            hint="Check the API base points at the API root.",
        )


# --------------------------------------------------------------------------
# Cello wraps list payloads as
# {"status", "msg", "data": {"total": N, "data": [...]}}.
# ``get`` nests that under body["data"], so unwrapping takes two levels.
# If the upstream shape changes, return an empty list inside the tool call.
# --------------------------------------------------------------------------


def _envelope(body):
    payload = body.get("data", {})
    inner = payload.get("data", payload) if isinstance(payload, dict) else {}
    return inner if isinstance(inner, dict) else {}


def items(body):
    inner = _envelope(body).get("data", [])
    return inner if isinstance(inner, list) else []


def total(body):
    """Total count reported by Cello, falling back to the page length."""
    reported = _envelope(body).get("total")
    return int(reported) if isinstance(reported, int) else len(items(body))


def _listing(api_base, auth_header, key, limit, page, per_page):
    if per_page is None:
        per_page = limit if limit is not None else (
            50 if page is None else MAX_PER_PAGE
        )
    # JSON Schema accepts 1.0 as an integer, but Python slices do not.
    if isinstance(per_page, float) and per_page.is_integer():
        per_page = int(per_page)
    params = {"per_page": min(per_page, MAX_PER_PAGE)}
    if page is not None:
        params["page"] = page
    body = get(api_base, auth_header, key, params=params)
    if not body.get("ok"):
        return body
    rows = items(body)[:params["per_page"]]
    return {"ok": True, "count": len(rows), "total": total(body), key: rows}


def list_nodes(api_base, auth_header, limit=None, page=None, per_page=None):
    return _listing(api_base, auth_header, "nodes", limit, page, per_page)


def list_channels(api_base, auth_header, limit=None, page=None, per_page=None):
    return _listing(api_base, auth_header, "channels", limit, page, per_page)


def list_chaincodes(api_base, auth_header, limit=None, page=None, per_page=None):
    return _listing(api_base, auth_header, "chaincodes", limit, page, per_page)


def list_organizations(
    api_base, auth_header, limit=None, page=None, per_page=None
):
    return _listing(
        api_base, auth_header, "organizations", limit, page, per_page
    )


def check_health(api_base):
    """Check API Engine reachability without authentication."""
    url = "%s/docs" % api_base.rstrip("/")
    try:
        resp = requests.get(
            url, auth=_use_supplied_auth, allow_redirects=False,
            timeout=HEALTH_TIMEOUT,
        )
    except requests.exceptions.Timeout as exc:
        return error(
            "Cello API health check timed out",
            detail=str(exc),
            hint="The API Engine may be starting up or overloaded.",
        )
    except requests.exceptions.RequestException as exc:
        return error(
            "Cello API is not reachable",
            detail=str(exc),
            hint="Start Cello with `make local` and verify the API base.",
        )

    healthy = 200 <= resp.status_code < 400
    payload = {"ok": healthy, "reachable": True, "status": resp.status_code}
    if not healthy:
        payload["hint"] = (
            "Reachable but returning server errors; check the API Engine logs."
            if resp.status_code >= 500
            else "Reachable but returned a client error; verify the API base."
        )
    return payload
