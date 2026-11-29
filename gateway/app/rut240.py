"""Teltonika RutOS 7 REST client (verified on RUT240 firmware RUT2_R_00.07.06.15)."""

from datetime import datetime

import httpx


class RouterError(Exception):
    pass


def sms_time(message: dict) -> datetime | None:
    """A received SMS's date, in the router's own clock; None if unreadable."""
    try:
        return datetime.strptime(message.get("date", ""), "%a %b %d %H:%M:%S %Y")
    except ValueError:
        return None


class Rut240:
    def __init__(self, url: str, user: str, password: str, modem: str = "1-1", verify: bool = False):
        self.modem = modem
        self._user, self._password = user, password
        self._token: str | None = None
        self._http = httpx.Client(base_url=url.rstrip("/"), verify=verify, timeout=15)

    def _login(self) -> None:
        r = self._http.post("/api/login", json={"username": self._user, "password": self._password})
        body = r.json()
        if not body.get("success"):
            raise RouterError(f"login failed: {body.get('errors')}")
        self._token = body["data"]["token"]

    def _call(self, method: str, path: str, **kw) -> dict:
        try:
            for attempt in (1, 2):
                if self._token is None:
                    self._login()
                r = self._http.request(method, path, headers={"Authorization": f"Bearer {self._token}"}, **kw)
                if r.status_code == 401 and attempt == 1:  # token expires after ~5 min
                    self._token = None
                    continue
                body = r.json()
                if not body.get("success"):
                    errs = body.get("errors") or []
                    text = "; ".join(e.get("error", str(e)) if isinstance(e, dict) else str(e) for e in errs)
                    raise RouterError(f"Router refused: {text or 'unknown error'}")
                return body
        except httpx.HTTPError as e:
            raise RouterError(f"Router not reachable: {e}") from e
        except ValueError as e:  # an HTML error or busy page instead of JSON: retry with backoff like any router error
            raise RouterError(f"Router sent an unreadable reply: {e}") from e
        raise RouterError("Router refused: login not accepted")

    def send(self, number: str, text: str) -> None:
        self._call(
            "POST",
            "/api/messages/actions/send",
            json={"data": {"number": number, "message": text, "modem": self.modem}},
        )

    def ussd(self, code: str) -> str:
        """Ask the operator something, e.g. the SIM credit. The reply can take up to a minute."""
        return self._call("POST", f"/api/modems/{self.modem}/actions/send_ussd",
                          json={"data": {"ussd": code}}, timeout=70)["data"].get("response", "")

    def inbox(self) -> dict:
        """Messages on the SIM, newest first, and how full its storage is."""
        messages = [m for m in self._call("GET", "/api/messages/status")["data"] if m.get("modem_id") == self.modem]
        for m in messages:  # ids are slots the router reuses, so a page must name exactly what it showed
            m["key"] = f"{m.get('id')}|{m.get('date')}|{m.get('sender')}"
        storage = next((x for x in self._call("GET", "/api/messages/storage/status")["data"]
                        if x.get("modem_id") == self.modem), {})
        return {"messages": sorted(messages, key=lambda m: sms_time(m) or datetime.min, reverse=True),  # unreadable last
                "used": storage.get("used", 0), "total": storage.get("total", 0)}

    def remove_messages(self, ids: list[int]) -> None:
        self._call("POST", "/api/messages/actions/remove_messages", json={"data": {"modem_id": self.modem, "sms_id": ids}})

    def status(self) -> dict:
        """Short modem/SIM summary for the health page."""
        modems = self._call("GET", "/api/modems/status")["data"]
        m = next((x for x in modems if x.get("id", self.modem) == self.modem), modems[0] if modems else {})
        return {
            "sim": m.get("pinstate"),
            "state": m.get("state"),  # the data connection; SMS only needs registration
            "netstate": m.get("netstate"),
            "registered": str(m.get("netstate", "")).lower().startswith("registered"),
            "operator": m.get("oper") or m.get("provider"),
            "network": m.get("conntype"),
            "signal_dbm": m.get("signal"),
            "rsrp_dbm": m.get("rsrp"),
        }
