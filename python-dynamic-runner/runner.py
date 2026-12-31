#!/usr/bin/env python3
"""Dynamic Workflow Automation Pro — mesin otomasi JSON tanpa perlu mengubah kode."""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

BASE = Path(__file__).resolve().parent
WIB = timezone(timedelta(hours=7))


class WorkflowError(ValueError):
    """Kesalahan konfigurasi atau data yang dapat diperbaiki pengguna."""


def number(value):
    if isinstance(value, bool) or value is None or str(value).strip() == "":
        raise WorkflowError(f"Nilai bukan angka: {value!r}")
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise WorkflowError(f"Nilai bukan angka: {value!r}") from None
    if not d.is_finite():
        raise WorkflowError(f"Nilai bukan angka terbatas: {value!r}")
    result = float(d)
    if not math.isfinite(result):
        raise WorkflowError(f"Nilai angka terlalu besar: {value!r}")
    return int(d) if d == d.to_integral_value() else result


def normalized(value, case_sensitive=False):
    if isinstance(value, str):
        value = value.strip()
        return value if case_sensitive else value.casefold()
    return value


def today(options=None):
    value = options or None
    if value:
        try:
            return date.fromisoformat(value)
        except (TypeError, ValueError):
            raise WorkflowError("reference_date harus berformat YYYY-MM-DD.") from None
    return datetime.now(WIB).date()


def resolve_value(value, row, reference):
    if isinstance(value, dict):
        if "field" in value:
            return get_field(row, value["field"])
        if "date_offset" in value:
            return (reference + timedelta(days=int(value["date_offset"]))).isoformat()
    return value


def get_field(row, field):
    if field in row:
        return row[field]
    raise WorkflowError(f"Kolom '{field}' tidak ditemukan. Kolom tersedia: {', '.join(map(str, row.keys()))}")


def render(template, row):
    def replace(match):
        value = get_field(row, match.group(1))
        return "" if value is None else str(value)
    return re.sub(r"\{([^{}]+)\}", replace, str(template))


def compare(row, condition, reference):
    op = condition.get("op", "eq")
    field = condition["field"]
    a = get_field(row, field)
    sensitive = condition.get("case_sensitive", False)
    b = resolve_value(condition.get("value"), row, reference)
    empty = a is None or (isinstance(a, str) and not a.strip())
    if op == "empty":
        return empty
    if op == "not_empty":
        return not empty
    kind = condition.get("type", "auto")
    if kind == "number" or (kind == "auto" and isinstance(b, (int, float)) and not isinstance(b, bool) and op in {"eq", "ne", "gt", "gte", "lt", "lte"}):
        if empty:
            return op == "ne"
        a, b = number(a), number(b)
    elif kind == "date":
        if empty:
            return False
        try:
            a, b = date.fromisoformat(str(a)), date.fromisoformat(str(b))
        except ValueError:
            raise WorkflowError(f"Tanggal tidak valid pada kolom '{field}': gunakan YYYY-MM-DD.") from None
    else:
        a = normalized(a, sensitive)
        if isinstance(b, list):
            b = [normalized(x, sensitive) for x in b]
        else:
            b = normalized(b, sensitive)
    if op == "eq":
        return a == b
    if op == "ne":
        return a != b
    if op in {"contains", "not_contains"}:
        found = str(b if b is not None else "") in str(a if a is not None else "")
        return found if op == "contains" else not found
    if op == "starts_with":
        return str(a if a is not None else "").startswith(str(b))
    if op in {"in", "not_in"}:
        if not isinstance(b, list):
            raise WorkflowError(f"Operator '{op}' membutuhkan value berupa daftar.")
        found = a in b
        return found if op == "in" else not found
    if op in {"gt", "gte", "lt", "lte"}:
        if empty:
            return False
        try:
            return {"gt": lambda: a > b, "gte": lambda: a >= b,
                    "lt": lambda: a < b, "lte": lambda: a <= b}[op]()
        except TypeError:
            raise WorkflowError(f"Tipe data tidak dapat dibandingkan pada kolom '{field}'.") from None
    raise WorkflowError(f"Operator filter tidak dikenal: {op}")


def matches(row, conditions, mode, reference):
    if mode not in {"all", "any"}:
        raise WorkflowError("match harus bernilai 'all' atau 'any'.")
    if not conditions:
        return True
    results = [compare(row, c, reference) for c in conditions]
    return all(results) if mode == "all" else any(results)


def safe_cell(value):
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    if isinstance(value, str):
        # Cegah data teks ditafsirkan sebagai formula oleh aplikasi spreadsheet.
        if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
            return "'" + value
    return value


def columns_for(rows, fallback=None):
    cols = list(fallback or [])
    for row in rows:
        for key in row:
            if key not in cols:
                cols.append(key)
    return cols


class Engine:
    def __init__(self, base_dir=BASE, mode="config"):
        self.base = Path(base_dir).resolve()
        if mode not in {"config", "dry-run", "live"}:
            raise WorkflowError("Mode eksekusi tidak dikenal.")
        self.mode = mode

    def path(self, value):
        if not isinstance(value, str) or not value.strip():
            raise WorkflowError("Path file harus berupa teks yang tidak kosong.")
        p = Path(value)
        resolved = (self.base / p).resolve() if not p.is_absolute() else p.resolve()
        if not resolved.is_relative_to(self.base):
            raise WorkflowError(f"Path harus berada di dalam folder python-dynamic-runner: {value}")
        return resolved

    def read_csv(self, rows, s):
        path = self.path(s["path"])
        delimiter = s.get("delimiter", ",")
        if not isinstance(delimiter, str) or len(delimiter) != 1:
            raise WorkflowError("delimiter harus terdiri dari satu karakter.")
        with path.open("r", encoding=s.get("encoding", "utf-8-sig"), newline="") as f:
            reader = csv.DictReader(f, delimiter=delimiter)
            headers = reader.fieldnames
            if not headers:
                raise WorkflowError(f"CSV kosong atau tidak memiliki header: {path.name}")
            headers = [h.strip() for h in headers]
            if any(not h for h in headers) or len(set(headers)) != len(headers):
                raise WorkflowError(f"Header CSV kosong atau duplikat: {path.name}")
            reader.fieldnames = headers
            result = []
            for line, row in enumerate(reader, start=2):
                if None in row or any(v is None for v in row.values()):
                    raise WorkflowError(f"Jumlah kolom tidak sesuai pada {path.name}, baris {line}.")
                result.append(dict(row))
        missing = set(s.get("required_columns", [])) - set(headers)
        if missing:
            raise WorkflowError("Kolom wajib tidak ditemukan: " + ", ".join(sorted(missing)))
        self.headers = headers[:]
        return result

    def filter_rows(self, rows, s):
        conditions = s.get("conditions", [])
        if not rows:
            return []
        return [dict(r) for r in rows if matches(r, conditions, s.get("match", "all"), self.reference)]

    def transform_fields(self, rows, s):
        result = []
        for original in rows:
            row = dict(original)
            for change in s.get("changes", []):
                op = change.get("op")
                if op == "rename":
                    old, new = change["from"], change["to"]
                    value = get_field(row, old)
                    if new != old:
                        del row[old]
                    row[new] = value
                    continue
                if op == "select":
                    row = {k: get_field(row, k) for k in change["fields"]}
                    continue
                target = change.get("to")
                if not target:
                    raise WorkflowError("Setiap transformasi membutuhkan 'to'.")
                if op == "set":
                    value = change.get("value")
                elif op == "template":
                    value = render(change["template"], row)
                elif op == "calculate":
                    a = number(get_field(row, change["left"]))
                    right = change["right"]
                    b = number(resolve_value(right, row, self.reference))
                    operator = change.get("operator", "add")
                    if operator == "add":
                        value = a + b
                    elif operator == "subtract":
                        value = a - b
                    elif operator == "multiply":
                        value = a * b
                    elif operator == "divide":
                        if b == 0:
                            raise WorkflowError("Tidak dapat membagi dengan nol.")
                        value = a / b
                    else:
                        raise WorkflowError(f"Operator kalkulasi tidak dikenal: {operator}")
                    value = number(value)
                    if "round" in change:
                        value = round(value, int(change["round"]))
                elif op == "route":
                    value = change.get("default", "")
                    for rule in change.get("rules", []):
                        if matches(row, rule.get("conditions", []), rule.get("match", "all"), self.reference):
                            value = rule["value"]
                            break
                elif op == "today":
                    value = self.reference.isoformat()
                elif op in {"trim", "lower", "upper", "title", "number", "copy", "map", "date"}:
                    source = change.get("from", target)
                    value = get_field(row, source)
                    if (value is None or value == "") and "default" in change:
                        value = change["default"]
                    if op == "number":
                        try:
                            value = number(value)
                        except WorkflowError as e:
                            raise WorkflowError(f"Kolom '{source}': {e}") from None
                    elif op == "date":
                        try:
                            parsed = datetime.strptime(str(value), change.get("input_format", "%Y-%m-%d"))
                            value = parsed.strftime(change.get("output_format", "%Y-%m-%d"))
                        except ValueError:
                            raise WorkflowError(f"Tanggal tidak valid pada kolom '{source}': {value}") from None
                    elif op == "map":
                        mapping = change.get("mapping", {})
                        sensitive = change.get("case_sensitive", False)
                        found = False
                        for k, v in mapping.items():
                            if normalized(k, sensitive) == normalized(value, sensitive):
                                value = v
                                found = True
                                break
                        if not found:
                            value = change.get("default", value)
                    elif op != "copy":
                        text = "" if value is None else str(value)
                        value = {"trim": text.strip, "lower": text.lower, "upper": text.upper, "title": text.title}[op]()
                else:
                    raise WorkflowError(f"Transformasi tidak dikenal: {op}")
                row[target] = value
            result.append(row)
        return result

    def aggregate_kpi(self, rows, s):
        group_by = s.get("group_by", [])
        metrics = s.get("metrics", {"jumlah_data": {"op": "count"}})
        if not isinstance(metrics, dict) or not metrics:
            raise WorkflowError("metrics harus berupa objek dan tidak boleh kosong.")
        overlap = set(group_by) & set(metrics)
        if overlap:
            raise WorkflowError("Nama metrik sama dengan kolom pengelompokan: " + ", ".join(sorted(overlap)))
        for m in metrics.values():
            if m.get("op") not in {"count", "sum", "avg", "min", "max"}:
                raise WorkflowError(f"Agregasi tidak dikenal: {m.get('op')}")
        groups = {}
        for row in rows:
            key = tuple(get_field(row, g) for g in group_by)
            groups.setdefault(key, []).append(row)
        if not groups and not group_by:
            groups[()] = []
        result = []
        for key, items in groups.items():
            out = dict(zip(group_by, key))
            for name, m in metrics.items():
                op = m["op"]
                if op == "count":
                    value = len(items) if "field" not in m else sum(get_field(r, m["field"]) not in (None, "") for r in items)
                else:
                    values = [number(get_field(r, m["field"])) for r in items if get_field(r, m["field"]) not in (None, "")]
                    if op == "sum":
                        value = sum(values)
                    elif not values:
                        value = 0
                    elif op == "avg":
                        value = round(sum(values) / len(values), int(m.get("round", 2)))
                    elif op == "min":
                        value = min(values)
                    else:
                        value = max(values)
                out[name] = value
            if "alerts" in s:
                warnings = [a["message"] for a in s["alerts"] if compare(out, a, self.reference)]
                out[s.get("alert_field", "peringatan")] = "; ".join(warnings)
            result.append(out)
        self.headers = list(group_by) + list(metrics) + ([s.get("alert_field", "peringatan")] if "alerts" in s else [])
        return result

    def output_path(self, value, suffix):
        p = self.path(value)
        if p.suffix.lower() != suffix:
            raise WorkflowError(f"File output harus berekstensi {suffix}: {p.name}")
        if p in self.inputs:
            raise WorkflowError(f"Output tidak boleh menimpa file input: {p.name}")
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def columns(self, rows):
        return columns_for(rows, getattr(self, "headers", []) if not rows else [])

    def export_csv(self, rows, s):
        p = self.output_path(s["path"], ".csv")
        cols = s.get("columns") or self.columns(rows)
        with p.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=s.get("delimiter", ","))
            if cols:
                writer.writerow([safe_cell(c) for c in cols])
            for row in rows:
                writer.writerow([safe_cell(get_field(row, c) if "columns" in s else row.get(c, "")) for c in cols])
        self.outputs.append(str(p))
        return rows

    def dataset(self, name, rows):
        if name == "current":
            return rows
        if name not in self.datasets:
            raise WorkflowError(f"Dataset '{name}' belum disimpan. Gunakan save_as pada langkah sebelumnya.")
        return self.datasets[name]

    def export_excel(self, rows, s):
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Alignment, Font, PatternFill
            from openpyxl.utils import get_column_letter
        except ImportError:
            raise WorkflowError("openpyxl belum terpasang. Jalankan: python -m pip install -r requirements.txt") from None
        p = self.output_path(s["path"], ".xlsx")
        sheets = s.get("sheets", {"Data": "current"})
        if not isinstance(sheets, dict) or not sheets:
            raise WorkflowError("sheets harus berisi minimal satu nama sheet.")
        wb = Workbook()
        wb.remove(wb.active)
        for title, spec in sheets.items():
            if not isinstance(title, str) or not title or len(title) > 31 or re.search(r"[\\/*?:\[\]]", title):
                raise WorkflowError(f"Nama sheet Excel tidak valid: {title!r}")
            if isinstance(spec, str):
                spec = {"data": spec}
            data = self.dataset(spec.get("data", "current"), rows)
            cols = spec.get("columns") or columns_for(data, [] if data else (
                getattr(self, "headers", []) if spec.get("data", "current") == "current"
                else self.saved_headers.get(spec.get("data"), [])))
            ws = wb.create_sheet(title)
            if cols:
                ws.append([safe_cell(c) for c in cols])
                for cell in ws[1]:
                    cell.fill = PatternFill("solid", fgColor="0F172A")
                    cell.font = Font(color="FFFFFF", bold=True)
                    cell.alignment = Alignment(vertical="center", wrap_text=True)
                ws.row_dimensions[1].height = 25
            for row in data:
                ws.append([safe_cell(get_field(row, c) if "columns" in spec else row.get(c, "")) for c in cols])
            ws.freeze_panes = "A2"
            if cols:
                ws.auto_filter.ref = ws.dimensions
            for i, col in enumerate(cols, 1):
                lengths = [len(str(ws.cell(r, i).value or "")) for r in range(1, min(ws.max_row, 200) + 1)]
                ws.column_dimensions[get_column_letter(i)].width = min(max(max(lengths, default=0) + 3, 12), 55)
                for cells in ws.iter_rows(min_row=2, min_col=i, max_col=i):
                    cell = cells[0]
                    if isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool):
                        cell.number_format = "#,##0" if isinstance(cell.value, int) else "#,##0.00"
        wb.save(p)
        self.outputs.append(str(p))
        return rows

    def send_webhook_or_dry_run(self, rows, s):
        dry = s.get("dry_run", True)
        if not isinstance(dry, bool):
            raise WorkflowError("dry_run harus true atau false.")
        if self.mode == "dry-run":
            dry = True
        elif self.mode == "live":
            dry = False
        text = s.get("message_template")
        payload = {
            "workflow": self.name,
            "generated_at": datetime.now(WIB).isoformat(timespec="seconds"),
            "count": len(rows),
            "records": rows,
        }
        if text:
            payload["messages"] = [render(text, r) for r in rows]
        if s.get("skip_empty", False) and not rows:
            self.deliveries.append({"status": "skipped", "count": 0})
            return rows
        if dry:
            event = {"status": "dry_run", "count": len(rows), "payload": payload}
            if s.get("preview_path"):
                p = self.output_path(s["preview_path"], ".json")
                p.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                self.outputs.append(str(p))
            self.deliveries.append(event)
            return rows
        env = s.get("url_env", "WORKFLOW_WEBHOOK_URL")
        url = os.environ.get(env, "") if not s.get("url") else s["url"]
        parsed = urllib.parse.urlparse(url)
        local = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if not parsed.hostname or not (parsed.scheme == "https" or local):
            raise WorkflowError(f"URL webhook tidak valid atau kosong. Isi variabel lingkungan {env} dengan URL HTTPS.")
        headers = {"Content-Type": "application/json", "User-Agent": "Dynamic-Workflow-Automation/1.0"}
        token_env = s.get("bearer_token_env")
        if token_env:
            token = os.environ.get(token_env)
            if not token:
                raise WorkflowError(f"Variabel lingkungan {token_env} belum diisi.")
            headers["Authorization"] = "Bearer " + token
        timeout = float(s.get("timeout", 15))
        if timeout <= 0 or timeout > 120:
            raise WorkflowError("timeout harus lebih dari 0 dan maksimal 120 detik.")
        request = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                status = response.status
                if not 200 <= status < 300:
                    raise WorkflowError(f"Webhook mengembalikan HTTP {status}.")
        except urllib.error.HTTPError as e:
            raise WorkflowError(f"Pengiriman webhook gagal: HTTP {e.code}.") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise WorkflowError("Pengiriman webhook gagal: koneksi tidak tersedia atau waktu habis.") from None
        self.deliveries.append({"status": "sent", "count": len(rows), "http_status": status})
        return rows

    ACTIONS = ("read_csv", "filter_rows", "transform_fields", "aggregate_kpi", "export_excel", "export_csv", "send_webhook_or_dry_run")

    def run(self, config):
        if not isinstance(config, dict):
            raise WorkflowError("Konfigurasi workflow harus berupa objek JSON.")
        steps = config.get("steps")
        if not isinstance(steps, list) or not steps:
            raise WorkflowError("Workflow harus memiliki daftar 'steps' yang tidak kosong.")
        for i, s in enumerate(steps, 1):
            if not isinstance(s, dict) or s.get("action") not in self.ACTIONS:
                raise WorkflowError(f"Langkah {i}: action tidak dikenal atau tidak ada.")
        self.name = config.get("name", "Workflow tanpa nama")
        self.reference = today(config.get("reference_date"))
        self.datasets, self.saved_headers = {}, {}
        self.inputs, self.outputs, self.deliveries = set(), [], []
        self.headers = []
        rows, trace = [], []
        loaded = False
        # Catat semua input terlebih dahulu untuk mencegah file sumber tertimpa.
        for i, s in enumerate(steps, 1):
            if s["action"] == "read_csv" and s.get("enabled", True):
                try:
                    self.inputs.add(self.path(s["path"]))
                except (KeyError, WorkflowError) as e:
                    raise WorkflowError(f"Langkah {i} (read_csv): {e}") from None
        for i, s in enumerate(steps, 1):
            if s.get("enabled", True) is False:
                continue
            action = s["action"]
            try:
                if "input" in s:
                    name = s["input"]
                    rows = [dict(r) for r in self.dataset(name, rows)]
                    if name != "current":
                        self.headers = self.saved_headers.get(name, [])
                if action != "read_csv" and not loaded:
                    raise WorkflowError("Workflow harus membaca CSV sebelum menjalankan langkah ini.")
                rows = getattr(self, action)(rows, s)
                if action == "read_csv":
                    loaded = True
                if s.get("save_as"):
                    name = s["save_as"]
                    if not isinstance(name, str) or name == "current":
                        raise WorkflowError("save_as harus berupa nama selain 'current'.")
                    self.datasets[name] = [dict(r) for r in rows]
                    self.saved_headers[name] = self.columns(rows)
                trace.append({"step": i, "action": action, "rows": len(rows)})
            except (WorkflowError, OSError, KeyError, TypeError, ValueError, csv.Error) as e:
                raise WorkflowError(f"Langkah {i} ({action}): {e}") from None
        return {"name": self.name, "rows": rows, "trace": trace, "outputs": self.outputs, "deliveries": self.deliveries}


def load_config(path):
    try:
        with Path(path).open("r", encoding="utf-8-sig") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        raise WorkflowError(f"JSON tidak valid pada {Path(path).name}, baris {e.lineno}, kolom {e.colno}: {e.msg}") from None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Jalankan otomasi dari konfigurasi JSON.")
    parser.add_argument("workflow", nargs="?", default="workflows/sample_sales_pipeline.json",
                        help="Nama file workflow atau path lengkap. Gunakan --all untuk menjalankan semua contoh.")
    parser.add_argument("--all", action="store_true", help="Jalankan semua workflow dalam folder workflows.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="Paksa semua webhook menjadi simulasi.")
    group.add_argument("--live", action="store_true", help="Kirim webhook sungguhan ke layanan penerima.")
    args = parser.parse_args(argv)
    try:
        if args.all:
            paths = sorted((BASE / "workflows").glob("*.json"))
        else:
            p = Path(args.workflow)
            if not p.is_absolute():
                p = Path.cwd() / p if (Path.cwd() / p).is_file() else BASE / p
            paths = [p]
        if not paths:
            raise WorkflowError("Tidak ada workflow yang dapat dijalankan.")
        mode = "live" if args.live else "dry-run" if args.dry_run else "config"
        for p in paths:
            result = Engine(mode=mode).run(load_config(p))
            print(f"\nSELESAI: {result['name']}")
            for t in result["trace"]:
                print(f"  {t['step']}. {t['action']}: {t['rows']} baris")
            for out in result["outputs"]:
                print("  Output:", os.path.relpath(out, BASE))
            for d in result["deliveries"]:
                print(f"  Webhook: {d['status']} ({d['count']} baris)")
        return 0
    except (WorkflowError, OSError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
