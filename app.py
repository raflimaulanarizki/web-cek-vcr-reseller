from __future__ import annotations

import os
import re
import secrets
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from dotenv import load_dotenv


load_dotenv()


MONTHS_ID = {
    1: "Januari",
    2: "Februari",
    3: "Maret",
    4: "April",
    5: "Mei",
    6: "Juni",
    7: "Juli",
    8: "Agustus",
    9: "September",
    10: "Oktober",
    11: "November",
    12: "Desember",
}

V6_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}

STATUS_LABELS = {
    "active": "Sedang Aktif",
    "offline_valid": "Offline (Sudah Dipakai)",
    "offline_unused": "Offline (Belum Dipakai)",
    "expired": "Kedaluwarsa",
    "not_found": "Tidak Ditemukan",
}


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


def _fmt_bytes(raw: Any) -> str:
    try:
        return f"{int(raw or 0) / 1048576:.2f} MB"
    except (TypeError, ValueError):
        return "0.00 MB"


def _is_used(user: dict[str, Any]) -> bool:
    uptime = str(user.get("uptime", "0s"))
    try:
        bytes_in = int(user.get("bytes-in", 0) or 0)
        bytes_out = int(user.get("bytes-out", 0) or 0)
    except (TypeError, ValueError):
        bytes_in = 0
        bytes_out = 0
    return uptime not in {"", "0s", "0"} or bytes_in > 0 or bytes_out > 0


def _format_uptime(uptime: str | None) -> str:
    if not uptime or uptime in {"0", "0s", "-"}:
        return "0 Menit (Belum pernah login)"
    units = {"w": "Minggu", "d": "Hari", "h": "Jam", "m": "Menit"}
    parts = [
        f"{value} {units[unit]}"
        for value, unit in re.findall(r"(\d+)([wdhms])", uptime)
        if unit in units
    ]
    return " ".join(parts) if parts else uptime


def _format_date(date_str: str, time_str: str) -> str:
    parsed = _parse_log_datetime(date_str, time_str)
    if not parsed:
        return f"{date_str} {time_str}".strip()
    return f"{parsed.day} {MONTHS_ID[parsed.month]} {parsed.year} - {parsed:%H:%M:%S}"


def _parse_log_datetime(date_str: str, time_str: str) -> datetime | None:
    v7 = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", date_str)
    if v7:
        try:
            day = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M:%S")
            return day
        except ValueError:
            return None

    v6 = re.match(r"^([a-zA-Z]{3})/(\d{2})/(\d{4})$", date_str)
    if v6:
        month = V6_MONTHS.get(v6.group(1).lower())
        if month:
            try:
                return datetime.strptime(
                    f"{v6.group(3)}-{month:02d}-{v6.group(2)} {time_str}",
                    "%Y-%m-%d %H:%M:%S",
                )
            except ValueError:
                return None
    return None


def _parse_duration(value: str) -> timedelta:
    total = timedelta()
    for amount, unit in re.findall(r"(\d+)([wdhms])", value or ""):
        number = int(amount)
        if unit == "w":
            total += timedelta(weeks=number)
        elif unit == "d":
            total += timedelta(days=number)
        elif unit == "h":
            total += timedelta(hours=number)
        elif unit == "m":
            total += timedelta(minutes=number)
        else:
            total += timedelta(seconds=number)
    return total


def _expired_from_log(log_entry: dict[str, str]) -> str:
    started = _parse_log_datetime(log_entry["date"], log_entry["time"])
    duration = _parse_duration(log_entry.get("duration", ""))
    if not started or not duration.total_seconds():
        return "-"
    expired = started + duration
    return f"{expired.day} {MONTHS_ID[expired.month]} {expired.year} - {expired:%H:%M:%S}"


def _parse_script_log(scripts: list[dict[str, Any]], query: str) -> dict[str, str] | None:
    matches: list[dict[str, str]] = []
    for script in scripts:
        if "mikhmon" not in str(script.get("comment", "")).lower():
            continue
        parts = str(script.get("name", "")).split("-|-")
        if len(parts) < 9 or parts[2].strip().lower() != query.lower():
            continue
        matches.append(
            {
                "date": parts[0].strip(),
                "time": parts[1].strip(),
                "user": parts[2].strip(),
                "price": parts[3].strip(),
                "ip": parts[4].strip(),
                "mac": parts[5].strip(),
                "duration": parts[6].strip(),
                "profile": parts[7].strip(),
                "comment": parts[8].strip(),
            }
        )
    matches.sort(key=lambda item: f"{item['date']} {item['time']}", reverse=True)
    return matches[0] if matches else None


class RouterClient:
    def __init__(self) -> None:
        self.demo_mode = _env_bool("DEMO_MODE", True)
        self.host = os.getenv("ROUTER_HOST", "")
        self.username = os.getenv("ROUTER_USERNAME", "")
        self.password = os.getenv("ROUTER_PASSWORD", "")
        self.port = int(os.getenv("ROUTER_PORT", "8728"))
        self._demo_active = True

    def _connect(self):
        if not self.host or not self.username or not self.password:
            raise RuntimeError("Konfigurasi RouterOS belum lengkap.")
        try:
            import librouteros
        except ImportError as exc:
            raise RuntimeError("Dependency librouteros belum terpasang.") from exc
        return librouteros.connect(
            host=self.host,
            username=self.username,
            password=self.password,
            port=self.port,
        )

    def _active_session(self, api, query: str) -> dict[str, Any] | None:
        for session_item in list(api("/ip/hotspot/active/print")):
            if str(session_item.get("user", "")).lower() == query.lower():
                return session_item
        return None

    def _user_entry(self, api, query: str) -> dict[str, Any] | None:
        for user in list(api("/ip/hotspot/user/print")):
            if str(user.get("name", "")).lower() == query.lower():
                return user
        return None

    def _scripts(self, api) -> list[dict[str, Any]]:
        return list(api("/system/script/print"))

    def check(self, voucher: str) -> dict[str, Any]:
        if self.demo_mode:
            return self._demo_check(voucher)

        api = self._connect()
        try:
            active = self._active_session(api, voucher)
            user_entry = self._user_entry(api, str(active.get("user", voucher)) if active else voucher)
            log_entry = _parse_script_log(self._scripts(api), voucher)
            return self._build_result(voucher, active, user_entry, log_entry)
        finally:
            api.close()

    def kick(self, voucher: str) -> dict[str, Any]:
        if self.demo_mode:
            return self._demo_kick(voucher)

        api = self._connect()
        try:
            active = self._active_session(api, voucher)
            if not active:
                return {"status": "not_found", "voucher": voucher}
            active_id = active.get(".id")
            if not active_id:
                return {"status": "error", "message": "Session tidak memiliki .id RouterOS."}
            tuple(api("/ip/hotspot/active/remove", **{".id": active_id}))
            return {"status": "ok", "voucher": voucher, "session": self._session_details(active)}
        finally:
            api.close()

    def _build_result(
        self,
        voucher: str,
        active: dict[str, Any] | None,
        user_entry: dict[str, Any] | None,
        log_entry: dict[str, str] | None,
    ) -> dict[str, Any]:
        if active:
            session = self._session_details(active)
            return {
                "status": "active",
                "status_label": STATUS_LABELS["active"],
                "voucher": voucher,
                "profile": str(active.get("profile") or (user_entry or {}).get("profile") or "-"),
                "uptime": _format_uptime(str(active.get("uptime", "0s"))),
                "data_in": _fmt_bytes(active.get("bytes-in", 0)),
                "data_out": _fmt_bytes(active.get("bytes-out", 0)),
                "ip": session["ip"],
                "mac": session["mac"],
                "expired": _expired_from_log(log_entry) if log_entry else str((user_entry or {}).get("comment") or "-"),
                "can_kick": True,
            }

        if user_entry:
            used = _is_used(user_entry)
            status = "offline_valid" if used else "offline_unused"
            return {
                "status": status,
                "status_label": STATUS_LABELS[status],
                "voucher": str(user_entry.get("name", voucher)),
                "profile": str(user_entry.get("profile", "-")),
                "uptime": _format_uptime(str(user_entry.get("uptime", "0s"))),
                "data_in": _fmt_bytes(user_entry.get("bytes-in", 0)),
                "data_out": _fmt_bytes(user_entry.get("bytes-out", 0)),
                "ip": "-",
                "mac": "-",
                "expired": _expired_from_log(log_entry) if log_entry else str(user_entry.get("comment") or "-"),
                "can_kick": False,
            }

        if log_entry:
            return {
                "status": "expired",
                "status_label": STATUS_LABELS["expired"],
                "voucher": log_entry["user"],
                "profile": log_entry["profile"],
                "uptime": "-",
                "data_in": "-",
                "data_out": "-",
                "ip": log_entry["ip"],
                "mac": log_entry["mac"],
                "active_at": _format_date(log_entry["date"], log_entry["time"]),
                "expired": _expired_from_log(log_entry),
                "can_kick": False,
            }

        return {
            "status": "not_found",
            "status_label": STATUS_LABELS["not_found"],
            "voucher": voucher,
            "can_kick": False,
        }

    @staticmethod
    def _session_details(active: dict[str, Any]) -> dict[str, str]:
        return {
            "ip": str(active.get("address", "-")),
            "mac": str(active.get("mac-address", "-")),
            "uptime": _format_uptime(str(active.get("uptime", "-"))),
        }

    def _demo_check(self, voucher: str) -> dict[str, Any]:
        demo_users = {
            "DEMO_ACTIVE": {
                "name": "DEMO_ACTIVE",
                "profile": "2H",
                "uptime": "1h12m",
                "bytes-in": 4_500_000,
                "bytes-out": 12_000_000,
                "comment": "may/07/2026 16:42:17",
            },
            "DEMO_OFFLINE": {
                "name": "DEMO_OFFLINE",
                "profile": "5H",
                "uptime": "2h31m",
                "bytes-in": 8_000_000,
                "bytes-out": 22_000_000,
                "comment": "Batch Mei",
            },
            "DEMO_NEW": {
                "name": "DEMO_NEW",
                "profile": "1H",
                "uptime": "0s",
                "bytes-in": 0,
                "bytes-out": 0,
                "comment": "Batch Juni",
            },
        }
        if voucher == "DEMO_EXPIRED":
            return self._build_result(
                voucher,
                None,
                None,
                {
                    "date": "2026-05-07",
                    "time": "16:42:17",
                    "user": voucher,
                    "price": "5000",
                    "ip": "10.10.10.31",
                    "mac": "AA:BB:CC:DD:EE:FF",
                    "duration": "2h",
                    "profile": "2H",
                    "comment": "Batch Mei",
                },
            )
        user = demo_users.get(voucher)
        if voucher == "DEMO_ACTIVE" and self._demo_active:
            return self._build_result(
                voucher,
                {**user, "address": "10.10.10.20", "mac-address": "AA:BB:CC:DD:EE:20"},
                user,
                None,
            )
        if user:
            return self._build_result(voucher, None, user, None)
        return self._build_result(voucher, None, None, None)

    def _demo_kick(self, voucher: str) -> dict[str, Any]:
        if voucher != "DEMO_ACTIVE" or not self._demo_active:
            return {"status": "not_found", "voucher": voucher}
        self._demo_active = False
        return {
            "status": "ok",
            "voucher": voucher,
            "session": {"ip": "10.10.10.20", "mac": "AA:BB:CC:DD:EE:20", "uptime": "1 Jam 12 Menit"},
        }


app = Flask(__name__)
app.secret_key = os.getenv("WEB_SECRET_KEY", secrets.token_hex(32))
router = RouterClient()


def _configured_credentials() -> tuple[str, str]:
    if router.demo_mode:
        return os.getenv("WEB_USERNAME", "reseller"), os.getenv("WEB_PASSWORD", "demo123")
    username = os.getenv("WEB_USERNAME")
    password = os.getenv("WEB_PASSWORD")
    if not username or not password:
        raise RuntimeError("WEB_USERNAME dan WEB_PASSWORD wajib diatur saat DEMO_MODE=false.")
    return username, password


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("authenticated"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "not_authenticated"}), 401
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def csrf_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        token = request.headers.get("X-CSRF-Token")
        if not token or not secrets.compare_digest(token, session.get("csrf_token", "")):
            return jsonify({"error": "csrf_invalid"}), 403
        return view(*args, **kwargs)

    return wrapped


@app.get("/login")
def login():
    if session.get("authenticated"):
        return redirect(url_for("dashboard"))
    return render_template("login.html", demo_mode=router.demo_mode)


@app.post("/login")
def login_submit():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    try:
        configured_username, configured_password = _configured_credentials()
    except RuntimeError as exc:
        return render_template("login.html", error=str(exc), demo_mode=router.demo_mode), 500
    if secrets.compare_digest(username, configured_username) and secrets.compare_digest(password, configured_password):
        session.clear()
        session["authenticated"] = True
        session["username"] = username
        session["csrf_token"] = secrets.token_urlsafe(32)
        return redirect(url_for("dashboard"))
    return render_template("login.html", error="Username atau password salah.", demo_mode=router.demo_mode), 401


@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/")
@login_required
def dashboard():
    return render_template(
        "index.html",
        username=session.get("username", "reseller"),
        csrf_token=session.get("csrf_token", ""),
        demo_mode=router.demo_mode,
        inline_script=Path(__file__).with_name("static").joinpath("voucher-ui.js").read_text(),
    )


@app.post("/api/vouchers/check")
@login_required
def check_voucher():
    payload = request.get_json(silent=True) or {}
    voucher = str(payload.get("voucher", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{2,64}", voucher):
        return jsonify({"error": "voucher_invalid", "message": "Kode voucher hanya boleh berisi huruf, angka, titik, strip, atau underscore."}), 400
    try:
        return jsonify(router.check(voucher))
    except Exception as exc:
        return jsonify({"error": "router_error", "message": str(exc)}), 502


@app.post("/api/vouchers/<voucher>/kick")
@login_required
@csrf_required
def kick_voucher(voucher: str):
    payload = request.get_json(silent=True) or {}
    if payload.get("confirm") is not True:
        return jsonify({"error": "confirmation_required"}), 400
    if not re.fullmatch(r"[A-Za-z0-9._-]{2,64}", voucher):
        return jsonify({"error": "voucher_invalid"}), 400
    try:
        result = router.kick(voucher)
    except Exception as exc:
        return jsonify({"error": "router_error", "message": str(exc)}), 502
    return jsonify(result)


@app.get("/health")
def health():
    return jsonify({"status": "ok", "demo_mode": router.demo_mode})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("WEB_PORT", "5050")), debug=_env_bool("WEB_DEBUG", False))
