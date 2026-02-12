import argparse
import base64
import json
import os
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


def _config_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "jira-cli" / "config.json"


def _load_config() -> Dict[str, str]:
    path = _config_path()
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _save_config(cfg: Dict[str, str]) -> None:
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, sort_keys=True)
    os.replace(tmp, path)
    os.chmod(path, 0o600)


def _resolve_creds(cfg: Dict[str, str]) -> Dict[str, str]:
    site = os.environ.get("JIRA_SITE") or cfg.get("site")
    email = os.environ.get("JIRA_EMAIL") or cfg.get("email")
    token = os.environ.get("JIRA_TOKEN") or cfg.get("token")
    missing = [k for k, v in [("site", site), ("email", email), ("token", token)] if not v]
    if missing:
        raise SystemExit(
            "Missing credentials: {}. Use `jira-cli auth set` or set env vars.".format(", ".join(missing)
            )
        )
    return {"site": site, "email": email, "token": token}


def _adf_doc(text: str) -> Dict[str, Any]:
    paragraphs = []
    for line in text.splitlines() or [""]:
        paragraphs.append(
            {
                "type": "paragraph",
                "content": [{"type": "text", "text": line}],
            }
        )
    return {"type": "doc", "version": 1, "content": paragraphs}


def _request_url(path: str, creds: Dict[str, str], params: Optional[Dict[str, Any]] = None) -> str:
    url = creds["site"].rstrip("/") + path
    if params:
        query = urlencode(params, doseq=True)
        if query:
            url += ("&" if "?" in url else "?") + query
    return url


def _auth_header(creds: Dict[str, str]) -> str:
    token = f"{creds['email']}:{creds['token']}".encode("utf-8")
    return "Basic " + base64.b64encode(token).decode("ascii")


def _decode_response_body(body: bytes) -> Any:
    if not body:
        return None
    text = body.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except Exception:
        return text


def _raise_http_error(status_code: int, body: bytes) -> None:
    payload = _decode_response_body(body)
    if isinstance(payload, (dict, list)):
        msg = json.dumps(payload, indent=2)
    elif payload is None:
        msg = ""
    else:
        msg = str(payload)
    raise SystemExit(f"HTTP {status_code} from Jira:\n{msg}")


def _http_send(
    method: str,
    url: str,
    creds: Dict[str, str],
    headers: Optional[Dict[str, str]] = None,
    data: Optional[bytes] = None,
) -> bytes:
    req_headers = dict(headers or {})
    req_headers["Authorization"] = _auth_header(creds)
    req = Request(url=url, data=data, headers=req_headers, method=method)
    try:
        with urlopen(req) as resp:
            return resp.read()
    except HTTPError as exc:
        _raise_http_error(exc.code, exc.read())
    except URLError as exc:
        raise SystemExit(f"Network error calling Jira: {exc.reason}") from exc
    return b""


def _request(method: str, path: str, creds: Dict[str, str], **kwargs: Any) -> Any:
    params = kwargs.pop("params", None)
    headers = dict(kwargs.pop("headers", {}))
    data = kwargs.pop("data", None)
    if isinstance(data, str):
        data = data.encode("utf-8")
    elif data is not None and not isinstance(data, (bytes, bytearray)):
        raise SystemExit("Unsupported request body type.")
    url = _request_url(path, creds, params=params)
    headers.setdefault("Accept", "application/json")
    if method in {"POST", "PUT"}:
        headers.setdefault("Content-Type", "application/json")
    if kwargs:
        raise SystemExit(f"Unsupported request options: {', '.join(sorted(kwargs.keys()))}")
    body = _http_send(method, url, creds, headers=headers, data=bytes(data) if data else None)
    return _decode_response_body(body)


def _request_multipart(
    path: str, creds: Dict[str, str], files: List[Tuple[str, Tuple[str, Any]]]
) -> Any:
    url = _request_url(path, creds)
    boundary = f"jira-cli-{uuid.uuid4().hex}"
    body_parts: List[bytes] = []
    for field_name, file_data in files:
        filename, file_handle = file_data
        content = file_handle.read()
        body_parts.extend(
            [
                f"--{boundary}\r\n".encode("utf-8"),
                (
                    f'Content-Disposition: form-data; name="{field_name}"; '
                    f'filename="{filename}"\r\n'
                ).encode("utf-8"),
                b"Content-Type: application/octet-stream\r\n\r\n",
                content,
                b"\r\n",
            ]
        )
    body_parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    headers = {
        "Accept": "application/json",
        "X-Atlassian-Token": "no-check",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
    }
    payload = b"".join(body_parts)
    body = _http_send("POST", url, creds, headers=headers, data=payload)
    return _decode_response_body(body)


def _request_stream(
    path: str, creds: Dict[str, str], params: Optional[Dict[str, Any]] = None
) -> Any:
    url = _request_url(path, creds, params=params)
    headers = {"Accept": "*/*", "Authorization": _auth_header(creds)}
    req = Request(url=url, headers=headers, method="GET")
    try:
        return urlopen(req)
    except HTTPError as exc:
        _raise_http_error(exc.code, exc.read())
    except URLError as exc:
        raise SystemExit(f"Network error calling Jira: {exc.reason}") from exc
    raise SystemExit("Failed to open response stream.")


def _select_avatar_url(avatar_urls: Any) -> str:
    if not isinstance(avatar_urls, dict):
        return ""
    if "48x48" in avatar_urls and avatar_urls["48x48"]:
        return str(avatar_urls["48x48"])
    ranked: List[Tuple[int, str]] = []
    for key, value in avatar_urls.items():
        if not value:
            continue
        try:
            size = int(str(key).split("x", 1)[0])
        except Exception:
            size = 0
        ranked.append((size, str(value)))
    if not ranked:
        return ""
    ranked.sort(reverse=True)
    return ranked[0][1]


def _absolute_jira_url(url: str, creds: Dict[str, str]) -> str:
    if not url:
        return ""
    if url.startswith("http://") or url.startswith("https://"):
        return url
    if url.startswith("/"):
        return creds["site"].rstrip("/") + url
    return creds["site"].rstrip("/") + "/" + url


def _get_project_icon_url(
    project_ref: str,
    creds: Dict[str, str],
    cache: Dict[str, str],
) -> str:
    if project_ref in cache:
        return cache[project_ref]
    icon_url = ""
    try:
        project = _request("GET", f"/rest/api/3/project/{quote(project_ref, safe='')}", creds)
        if isinstance(project, dict):
            icon_url = _select_avatar_url(project.get("avatarUrls"))
    except SystemExit:
        icon_url = ""
    icon_url = _absolute_jira_url(icon_url, creds)
    cache[project_ref] = icon_url
    return icon_url


def _attach_board_icons(values: List[Dict[str, Any]], creds: Dict[str, str]) -> None:
    cache: Dict[str, str] = {}
    for board in values:
        if not isinstance(board, dict):
            continue
        location = board.get("location", {})
        icon_url = ""
        if isinstance(location, dict):
            refs: List[str] = []
            project_key = location.get("projectKey")
            project_id = location.get("projectId")
            if project_key:
                refs.append(str(project_key))
            if project_id is not None:
                refs.append(str(project_id))
            for ref in refs:
                icon_url = _get_project_icon_url(ref, creds, cache)
                if icon_url:
                    break
        board["iconUrl"] = icon_url


def cmd_auth_set(args: argparse.Namespace) -> None:
    cfg = _load_config()
    cfg.update({"site": args.site, "email": args.email, "token": args.token})
    _save_config(cfg)
    if args.json:
        print(json.dumps({"saved": True, "path": str(_config_path())}, indent=2))
    else:
        print("Saved credentials to", _config_path())


def cmd_auth_show(_: argparse.Namespace) -> None:
    cfg = _load_config()
    if not cfg:
        print("No saved config.")
        return
    masked = cfg.copy()
    if "token" in masked:
        masked["token"] = "***" + masked["token"][-4:]
    print(json.dumps(masked, indent=2))


def cmd_auth_whoami(_: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    data = _request("GET", "/rest/api/3/myself", cfg)
    print(json.dumps(data, indent=2))


def cmd_issue_get(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    data = _request("GET", f"/rest/api/3/issue/{args.key}", cfg)
    if isinstance(data, dict):
        fields = data.get("fields")
        has_attachments = isinstance(fields, dict) and "attachment" in fields
        if not has_attachments:
            attachment_payload = _request(
                "GET",
                f"/rest/api/3/issue/{args.key}",
                cfg,
                params={"fields": "attachment"},
            )
            if isinstance(attachment_payload, dict):
                attachment_fields = attachment_payload.get("fields")
                if isinstance(attachment_fields, dict) and "attachment" in attachment_fields:
                    if not isinstance(fields, dict):
                        data["fields"] = {}
                        fields = data["fields"]
                    fields["attachment"] = attachment_fields["attachment"]
    print(json.dumps(data, indent=2))


def cmd_issue_search(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    params: Dict[str, Any] = {"jql": args.jql, "maxResults": args.max_results}
    if args.fields and args.fields.lower() != "all":
        fields = [f.strip() for f in args.fields.split(",") if f.strip()]
        if "attachment" not in fields:
            fields.append("attachment")
        params["fields"] = ",".join(fields)
    data = _request("GET", "/rest/api/3/search/jql", cfg, params=params)
    print(json.dumps(data, indent=2))


def cmd_issue_create(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    fields: Dict[str, Any] = {
        "project": {"key": args.project},
        "summary": args.summary,
        "issuetype": {"name": args.type},
    }
    if args.description is not None:
        fields["description"] = _adf_doc(args.description)
    body = {"fields": fields}
    data = _request("POST", "/rest/api/3/issue", cfg, data=json.dumps(body))
    print(json.dumps(data, indent=2))


def cmd_issue_edit(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    fields: Dict[str, Any] = {}
    if args.summary is not None:
        fields["summary"] = args.summary
    if args.description is not None:
        fields["description"] = _adf_doc(args.description)
    if args.fields_json:
        try:
            payload = json.loads(args.fields_json)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid JSON for --fields-json: {exc}") from exc
        if not isinstance(payload, dict):
            raise SystemExit("--fields-json must be a JSON object.")
        fields.update(payload)
    body: Dict[str, Any] = {}
    if fields:
        body["fields"] = fields
    if args.update_json:
        try:
            update_payload = json.loads(args.update_json)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid JSON for --update-json: {exc}") from exc
        if not isinstance(update_payload, dict):
            raise SystemExit("--update-json must be a JSON object.")
        body["update"] = update_payload
    if not body:
        raise SystemExit("No updates provided. Use --summary, --description, --fields-json, or --update-json.")
    _request("PUT", f"/rest/api/3/issue/{args.key}", cfg, data=json.dumps(body))
    if args.json:
        print(json.dumps({"key": args.key, "updated": True}, indent=2))
    else:
        print(f"Updated {args.key}.")


def cmd_issue_delete(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    params = {"deleteSubtasks": "true"} if args.delete_subtasks else None
    _request("DELETE", f"/rest/api/3/issue/{args.key}", cfg, params=params)
    if args.json:
        print(json.dumps({"key": args.key, "deleted": True}, indent=2))
    else:
        print(f"Deleted {args.key}.")


def cmd_issue_attachment(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    files: List[Tuple[str, Tuple[str, Any]]] = []
    handles: List[Any] = []
    try:
        for item in args.file:
            path = Path(item)
            if not path.exists():
                raise SystemExit(f"File not found: {item}")
            handle = path.open("rb")
            handles.append(handle)
            files.append(("file", (path.name, handle)))
        data = _request_multipart(
            f"/rest/api/3/issue/{args.key}/attachments", cfg, files=files
        )
        print(json.dumps(data, indent=2))
    finally:
        for handle in handles:
            try:
                handle.close()
            except Exception:
                pass


def cmd_issue_attachment_get(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    output = Path(args.output)
    if output.exists() and output.is_dir():
        raise SystemExit(f"Output path is a directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with _request_stream(f"/rest/api/3/attachment/content/{args.id}", cfg) as resp:
        with output.open("wb") as handle:
            while True:
                chunk = resp.read(1024 * 128)
                if not chunk:
                    break
                handle.write(chunk)
    if args.json:
        print(json.dumps({"id": args.id, "saved": True, "path": str(output)}, indent=2))
    else:
        print(f"Saved attachment {args.id} to {output}.")


def cmd_issue_assign(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    if args.self and args.unassign:
        raise SystemExit("Choose either --self or --unassign (not both).")
    if args.account_id and (args.self or args.unassign or args.user_query):
        raise SystemExit("Use only one of --account-id, --user-query, --self, or --unassign.")
    if args.user_query and (args.self or args.unassign):
        raise SystemExit("Use only one of --account-id, --user-query, --self, or --unassign.")

    if args.unassign:
        body = {"accountId": None}
        _request("PUT", f"/rest/api/3/issue/{args.key}/assignee", cfg, data=json.dumps(body))
        if args.json:
            print(json.dumps({"key": args.key, "unassigned": True}, indent=2))
        else:
            print(f"Unassigned {args.key}.")
        return

    account_id = args.account_id
    if args.self:
        me = _request("GET", "/rest/api/3/myself", cfg)
        if not isinstance(me, dict) or "accountId" not in me:
            raise SystemExit("Failed to resolve accountId from /myself.")
        account_id = me["accountId"]
    elif args.user_query:
        matches = _request(
            "GET",
            "/rest/api/3/user/search",
            cfg,
            params={"query": args.user_query, "maxResults": 2},
        )
        if not isinstance(matches, list) or not matches:
            raise SystemExit(f"No users found for query: {args.user_query}")
        if len(matches) > 1:
            raise SystemExit(
                "Multiple users found for query. Use --account-id or refine --user-query."
            )
        first = matches[0]
        if not isinstance(first, dict) or "accountId" not in first:
            raise SystemExit("Failed to resolve accountId from user search result.")
        account_id = first["accountId"]

    if not account_id:
        raise SystemExit("Missing assignee. Use --account-id, --user-query, --self, or --unassign.")

    body = {"accountId": account_id}
    _request("PUT", f"/rest/api/3/issue/{args.key}/assignee", cfg, data=json.dumps(body))
    if args.json:
        print(json.dumps({"key": args.key, "accountId": account_id}, indent=2))
    else:
        print(f"Assigned {args.key} to {account_id}.")


def cmd_user_search(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    params: Dict[str, Any] = {"query": args.query}
    if args.max_results is not None:
        params["maxResults"] = args.max_results
    data = _request("GET", "/rest/api/3/user/search", cfg, params=params)
    print(json.dumps(data, indent=2))


def cmd_issue_comment(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    if args.body_adf:
        try:
            payload = json.loads(args.body)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid JSON for --body-adf: {exc}") from exc
        if isinstance(payload, dict) and "body" in payload:
            body = payload
        elif isinstance(payload, dict) and payload.get("type") == "doc":
            body = {"body": payload}
        else:
            raise SystemExit(
                "Invalid ADF input for --body-adf: expected top-level {\"body\": {...}} or an ADF doc object."
            )
    else:
        body = {"body": _adf_doc(args.body)}
    data = _request(
        "POST", f"/rest/api/3/issue/{args.key}/comment", cfg, data=json.dumps(body)
    )
    print(json.dumps(data, indent=2))


def cmd_issue_comment_list(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    params: Dict[str, Any] = {}
    if args.start_at is not None:
        params["startAt"] = args.start_at
    if args.max_results is not None:
        params["maxResults"] = args.max_results
    data = _request("GET", f"/rest/api/3/issue/{args.key}/comment", cfg, params=params)
    print(json.dumps(data, indent=2))


def cmd_issue_comment_get(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    data = _request(
        "GET", f"/rest/api/3/issue/{args.key}/comment/{args.id}", cfg
    )
    print(json.dumps(data, indent=2))


def cmd_issue_comment_edit(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    if args.body_adf:
        try:
            payload = json.loads(args.body)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid JSON for --body-adf: {exc}") from exc
        if isinstance(payload, dict) and "body" in payload:
            body = payload
        elif isinstance(payload, dict) and payload.get("type") == "doc":
            body = {"body": payload}
        else:
            raise SystemExit(
                "Invalid ADF input for --body-adf: expected top-level {\"body\": {...}} or an ADF doc object."
            )
    else:
        body = {"body": _adf_doc(args.body)}
    data = _request(
        "PUT",
        f"/rest/api/3/issue/{args.key}/comment/{args.id}",
        cfg,
        data=json.dumps(body),
    )
    print(json.dumps(data, indent=2))


def cmd_issue_comment_delete(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    _request("DELETE", f"/rest/api/3/issue/{args.key}/comment/{args.id}", cfg)
    if args.json:
        print(json.dumps({"key": args.key, "commentId": args.id, "deleted": True}, indent=2))
    else:
        print(f"Deleted comment {args.id} on {args.key}.")


def cmd_issue_transitions(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    data = _request("GET", f"/rest/api/3/issue/{args.key}/transitions", cfg)
    print(json.dumps(data, indent=2))


def cmd_issue_transition(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    data = _request("GET", f"/rest/api/3/issue/{args.key}/transitions", cfg)
    transitions = data.get("transitions", []) if isinstance(data, dict) else []
    target_id: Optional[str] = None
    for t in transitions:
        if t.get("name", "").lower() == args.to.lower():
            target_id = t.get("id")
            break
    if not target_id:
        names = ", ".join(t.get("name", "") for t in transitions)
        raise SystemExit(f"Transition '{args.to}' not found. Available: {names}")
    body = {"transition": {"id": target_id}}
    _request("POST", f"/rest/api/3/issue/{args.key}/transitions", cfg, data=json.dumps(body))
    if args.json:
        print(json.dumps({"key": args.key, "transition": args.to}, indent=2))
    else:
        print(f"Transitioned {args.key} to '{args.to}'.")


def cmd_issue_worklog_add(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    if args.time_spent and args.seconds is not None:
        raise SystemExit("Use only one of --time-spent or --seconds.")
    if not args.time_spent and args.seconds is None:
        raise SystemExit("Missing time. Use --time-spent (e.g. 1h 30m) or --seconds.")
    body: Dict[str, Any] = {}
    if args.time_spent:
        body["timeSpent"] = args.time_spent
    if args.seconds is not None:
        body["timeSpentSeconds"] = args.seconds
    if args.started:
        body["started"] = args.started
    if args.comment is not None:
        if args.comment_adf:
            try:
                payload = json.loads(args.comment)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"Invalid JSON for --comment-adf: {exc}") from exc
            if isinstance(payload, dict) and "comment" in payload:
                body["comment"] = payload["comment"]
            elif isinstance(payload, dict) and payload.get("type") == "doc":
                body["comment"] = payload
            else:
                raise SystemExit(
                    "Invalid ADF input for --comment-adf: expected {\"comment\": {...}} or an ADF doc object."
                )
        else:
            body["comment"] = _adf_doc(args.comment)
    data = _request("POST", f"/rest/api/3/issue/{args.key}/worklog", cfg, data=json.dumps(body))
    print(json.dumps(data, indent=2))


def cmd_board_list(args: argparse.Namespace) -> None:
    cfg = _resolve_creds(_load_config())
    params: Dict[str, Any] = {}
    if args.start_at is not None:
        params["startAt"] = args.start_at
    if args.max_results is not None:
        params["maxResults"] = args.max_results
    if args.project:
        params["projectKeyOrId"] = args.project
    if args.type:
        params["type"] = args.type
    if args.name:
        params["name"] = args.name
    if args.all:
        values: List[Dict[str, Any]] = []
        start_at = params.get("startAt", 0)
        max_results = params.get("maxResults", 50)
        while True:
            params["startAt"] = start_at
            params["maxResults"] = max_results
            data = _request("GET", "/rest/agile/1.0/board", cfg, params=params)
            batch = data.get("values", []) if isinstance(data, dict) else []
            values.extend(batch)
            if isinstance(data, dict) and data.get("isLast") is True:
                break
            if len(batch) < max_results:
                break
            start_at += max_results
        if args.with_icons:
            _attach_board_icons(values, cfg)
        if args.json:
            payload = {"values": values, "total": len(values)}
            print(json.dumps(payload, indent=2))
            return
    else:
        data = _request("GET", "/rest/agile/1.0/board", cfg, params=params)
        values = data.get("values", []) if isinstance(data, dict) else []
        if args.with_icons:
            _attach_board_icons(values, cfg)
        if args.json:
            if isinstance(data, dict):
                data = data.copy()
                data["values"] = values
            print(json.dumps(data, indent=2))
            return
    if not values:
        print("No boards found.")
        return
    if args.with_icons:
        print("id\ttype\tname\tprojectKey\tprojectName\ticonUrl")
    else:
        print("id\ttype\tname\tprojectKey\tprojectName")
    for board in values:
        location = board.get("location", {}) if isinstance(board, dict) else {}
        project_key = location.get("projectKey", "")
        project_name = location.get("projectName", "")
        if args.with_icons:
            print(
                "{}\t{}\t{}\t{}\t{}\t{}".format(
                    board.get("id", ""),
                    board.get("type", ""),
                    board.get("name", ""),
                    project_key,
                    project_name,
                    board.get("iconUrl", ""),
                )
            )
        else:
            print(
                "{}\t{}\t{}\t{}\t{}".format(
                    board.get("id", ""),
                    board.get("type", ""),
                    board.get("name", ""),
                    project_key,
                    project_name,
                )
            )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jira-cli")
    parser.add_argument("--json", action="store_true", help="Output JSON when possible")
    sub = parser.add_subparsers(dest="cmd", required=True)

    auth = sub.add_parser("auth", help="Authentication and config")
    auth_sub = auth.add_subparsers(dest="auth_cmd", required=True)

    auth_set = auth_sub.add_parser("set", help="Save credentials")
    auth_set.add_argument("--site", required=True)
    auth_set.add_argument("--email", required=True)
    auth_set.add_argument("--token", required=True)
    auth_set.set_defaults(func=cmd_auth_set)

    auth_show = auth_sub.add_parser("show", help="Show saved config")
    auth_show.set_defaults(func=cmd_auth_show)

    auth_whoami = auth_sub.add_parser("whoami", help="Test auth")
    auth_whoami.set_defaults(func=cmd_auth_whoami)

    issue = sub.add_parser("issue", help="Issue operations")
    issue_sub = issue.add_subparsers(dest="issue_cmd", required=True)

    issue_get = issue_sub.add_parser("get", help="Get an issue")
    issue_get.add_argument("--key", required=True)
    issue_get.set_defaults(func=cmd_issue_get)

    issue_search = issue_sub.add_parser("search", help="Search issues (JQL)")
    issue_search.add_argument("--jql", required=True)
    issue_search.add_argument("--max-results", type=int, default=50)
    issue_search.add_argument(
        "--fields",
        default="key,summary,status",
        help="Comma-separated fields, or 'all' for full payload.",
    )
    issue_search.set_defaults(func=cmd_issue_search)

    issue_create = issue_sub.add_parser("create", help="Create an issue")
    issue_create.add_argument("--project", required=True)
    issue_create.add_argument("--type", required=True, help="Issue type name")
    issue_create.add_argument("--summary", required=True)
    issue_create.add_argument("--description")
    issue_create.set_defaults(func=cmd_issue_create)

    issue_edit = issue_sub.add_parser("edit", help="Edit an issue")
    issue_edit.add_argument("--key", required=True)
    issue_edit.add_argument("--summary")
    issue_edit.add_argument("--description")
    issue_edit.add_argument(
        "--fields-json",
        help="JSON object merged into fields (e.g. '{\"priority\":{\"name\":\"High\"}}').",
    )
    issue_edit.add_argument(
        "--update-json",
        help="JSON object for update section (e.g. '{\"labels\":[{\"add\":\"bug\"}]}').",
    )
    issue_edit.set_defaults(func=cmd_issue_edit)

    issue_delete = issue_sub.add_parser("delete", help="Delete an issue")
    issue_delete.add_argument("--key", required=True)
    issue_delete.add_argument(
        "--delete-subtasks",
        action="store_true",
        help="Delete subtasks if present.",
    )
    issue_delete.set_defaults(func=cmd_issue_delete)

    issue_attachment = issue_sub.add_parser("attach", help="Upload attachment(s)")
    issue_attachment.add_argument("--key", required=True)
    issue_attachment.add_argument("--file", action="append", required=True)
    issue_attachment.set_defaults(func=cmd_issue_attachment)

    issue_attachment_ops = issue_sub.add_parser("attachment", help="Attachment operations")
    issue_attachment_sub = issue_attachment_ops.add_subparsers(
        dest="issue_attachment_cmd", required=True
    )
    issue_attachment_get = issue_attachment_sub.add_parser("get", help="Download attachment")
    issue_attachment_get.add_argument("--id", required=True)
    issue_attachment_get.add_argument(
        "--output", required=True, help="Output file path (will be overwritten)."
    )
    issue_attachment_get.set_defaults(func=cmd_issue_attachment_get)

    issue_assign = issue_sub.add_parser("assign", help="Assign or unassign")
    issue_assign.add_argument("--key", required=True)
    issue_assign.add_argument("--account-id", help="Assign to accountId")
    issue_assign.add_argument("--user-query", help="Assign using user search query")
    issue_assign.add_argument("--self", action="store_true", help="Assign to yourself")
    issue_assign.add_argument("--unassign", action="store_true", help="Unassign")
    issue_assign.set_defaults(func=cmd_issue_assign)

    user = sub.add_parser("user", help="User operations")
    user_sub = user.add_subparsers(dest="user_cmd", required=True)

    user_search = user_sub.add_parser("search", help="Search users (email/name)")
    user_search.add_argument("--query", required=True)
    user_search.add_argument("--max-results", type=int)
    user_search.set_defaults(func=cmd_user_search)

    issue_comment = issue_sub.add_parser("comment", help="Add a comment")
    issue_comment.add_argument("--key", required=True)
    issue_comment.add_argument("--body", required=True)
    issue_comment.add_argument(
        "--body-adf",
        action="store_true",
        help="Treat --body as ADF JSON (either full payload or doc).",
    )
    issue_comment.set_defaults(func=cmd_issue_comment)

    issue_comment_list = issue_sub.add_parser("comments", help="List comments")
    issue_comment_list.add_argument("--key", required=True)
    issue_comment_list.add_argument("--start-at", type=int)
    issue_comment_list.add_argument("--max-results", type=int)
    issue_comment_list.set_defaults(func=cmd_issue_comment_list)

    issue_comment_get = issue_sub.add_parser("comment-get", help="Get a comment")
    issue_comment_get.add_argument("--key", required=True)
    issue_comment_get.add_argument("--id", required=True)
    issue_comment_get.set_defaults(func=cmd_issue_comment_get)

    issue_comment_edit = issue_sub.add_parser("comment-edit", help="Edit a comment")
    issue_comment_edit.add_argument("--key", required=True)
    issue_comment_edit.add_argument("--id", required=True)
    issue_comment_edit.add_argument("--body", required=True)
    issue_comment_edit.add_argument(
        "--body-adf",
        action="store_true",
        help="Treat --body as ADF JSON (either full payload or doc).",
    )
    issue_comment_edit.set_defaults(func=cmd_issue_comment_edit)

    issue_comment_delete = issue_sub.add_parser("comment-delete", help="Delete a comment")
    issue_comment_delete.add_argument("--key", required=True)
    issue_comment_delete.add_argument("--id", required=True)
    issue_comment_delete.set_defaults(func=cmd_issue_comment_delete)

    issue_transitions = issue_sub.add_parser("transitions", help="List transitions")
    issue_transitions.add_argument("--key", required=True)
    issue_transitions.set_defaults(func=cmd_issue_transitions)

    issue_transition = issue_sub.add_parser("transition", help="Transition by name")
    issue_transition.add_argument("--key", required=True)
    issue_transition.add_argument("--to", required=True, help="Transition name")
    issue_transition.set_defaults(func=cmd_issue_transition)

    issue_worklog = issue_sub.add_parser("worklog", help="Worklog operations")
    issue_worklog_sub = issue_worklog.add_subparsers(dest="worklog_cmd", required=True)

    issue_worklog_add = issue_worklog_sub.add_parser("add", help="Add worklog entry")
    issue_worklog_add.add_argument("--key", required=True)
    issue_worklog_add.add_argument(
        "--time-spent",
        help="Time spent (e.g. '1h 30m').",
    )
    issue_worklog_add.add_argument(
        "--seconds",
        type=int,
        help="Time spent in seconds (alternative to --time-spent).",
    )
    issue_worklog_add.add_argument(
        "--started",
        help="Start time (ISO 8601, e.g. 2024-01-02T15:04:05.000+0000).",
    )
    issue_worklog_add.add_argument(
        "--comment",
        help="Optional comment text (or ADF JSON when used with --comment-adf).",
    )
    issue_worklog_add.add_argument(
        "--comment-adf",
        action="store_true",
        help="Treat --comment as ADF JSON (either {\"comment\": {...}} or doc).",
    )
    issue_worklog_add.set_defaults(func=cmd_issue_worklog_add)

    board = sub.add_parser("board", help="Board operations")
    board_sub = board.add_subparsers(dest="board_cmd", required=True)

    board_list = board_sub.add_parser("list", help="List boards")
    board_list.add_argument("--project", help="Filter by project key or id")
    board_list.add_argument("--type", choices=["scrum", "kanban"], help="Filter by board type")
    board_list.add_argument("--name", help="Filter by board name")
    board_list.add_argument(
        "--all",
        action="store_true",
        help="Fetch all boards (paginate until exhausted).",
    )
    board_list.add_argument("--start-at", type=int)
    board_list.add_argument("--max-results", type=int, default=50)
    board_list.add_argument(
        "--with-icons",
        action="store_true",
        help="Include each board's project icon URL (iconUrl).",
    )
    board_list.set_defaults(func=cmd_board_list)

    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
