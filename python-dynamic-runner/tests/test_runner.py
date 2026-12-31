import copy
import csv
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from runner import Engine, WorkflowError, load_config


@pytest.fixture
def engine(tmp_path):
    return Engine(base_dir=tmp_path)


def pipeline(tmp_path, steps, content="nama,nilai,kategori\n Ani ,100,A\nBudi,250,B\nCici,50,A\n"):
    (tmp_path / "input.csv").write_text(content, encoding="utf-8")
    return {"name": "Tes", "steps": [{"action": "read_csv", "path": "input.csv"}, *steps]}


@pytest.mark.parametrize("filename", ["sample_sales_pipeline.json", "sample_lead_router.json"])
def test_sample_workflows(filename, tmp_path):
    import shutil
    shutil.copytree(ROOT / "data", tmp_path / "data")
    config = load_config(ROOT / "workflows" / filename)
    result = Engine(tmp_path).run(config)
    assert result["rows"]
    assert result["deliveries"][0]["status"] == "dry_run"
    for output in result["outputs"]:
        assert Path(output).is_file()
    if "sales" in filename:
        assert sum(r["total_penjualan"] for r in result["rows"]) == 817000
        wb = load_workbook(tmp_path / "output/laporan-penjualan.xlsx")
        assert wb.sheetnames == ["Transaksi", "Per_Kategori", "Total"]
        assert wb["Transaksi"].max_row == 5
        assert wb["Total"]["B2"].value == 817000
    else:
        assert [r["pic"] for r in result["rows"]] == ["Penjualan", "Keuangan", "Penjualan", "Layanan Pelanggan"]
        assert result["rows"][0]["email"] == "budi@example.com"
        assert result["rows"][0]["prioritas"] == "Tinggi"


def test_numeric_filter_and_any(engine, tmp_path):
    cfg = pipeline(tmp_path, [{"action": "filter_rows", "match": "any", "conditions": [
        {"field": "nilai", "op": "gt", "value": 200},
        {"field": "nama", "op": "eq", "value": "Ani"}]}])
    assert [r["nilai"] for r in engine.run(cfg)["rows"]] == ["100", "250"]


@pytest.mark.parametrize("op,value,expected", [
    ("eq", "A", 2), ("ne", "A", 1), ("in", ["a"], 2),
    ("not_in", ["A"], 1), ("contains", "a", 2),
    ("not_contains", "A", 1), ("starts_with", "B", 1),
])
def test_filter_operators(engine, tmp_path, op, value, expected):
    cfg = pipeline(tmp_path, [{"action": "filter_rows", "conditions": [{"field": "kategori", "op": op, "value": value}]}])
    assert len(engine.run(cfg)["rows"]) == expected


def test_transform_and_save(engine, tmp_path):
    changes = [
        {"op": "trim", "from": "nama", "to": "nama"},
        {"op": "rename", "from": "nilai", "to": "jumlah"},
        {"op": "number", "from": "jumlah", "to": "jumlah"},
        {"op": "map", "from": "kategori", "to": "label", "mapping": {"A": "Utama"}, "default": "Lainnya"},
        {"op": "calculate", "left": "jumlah", "right": 2, "operator": "divide", "to": "setengah"},
        {"op": "template", "to": "teks", "template": "{nama}: {label}"},
        {"op": "select", "fields": ["nama", "jumlah", "setengah", "teks"]},
    ]
    r = engine.run(pipeline(tmp_path, [{"action": "transform_fields", "changes": changes, "save_as": "bersih"},
                                      {"action": "aggregate_kpi", "metrics": {"total": {"op": "sum", "field": "jumlah"}}},
                                      {"action": "export_csv", "input": "bersih", "path": "out.csv"}]))
    assert r["rows"][0] == {"nama": "Ani", "jumlah": 100, "setengah": 50, "teks": "Ani: Utama"}


def test_aggregate_metrics_alerts(engine, tmp_path):
    cfg = pipeline(tmp_path, [{"action": "aggregate_kpi", "metrics": {
        "n": {"op": "count"}, "sum": {"op": "sum", "field": "nilai"},
        "avg": {"op": "avg", "field": "nilai"}, "min": {"op": "min", "field": "nilai"},
        "max": {"op": "max", "field": "nilai"}},
        "alerts": [{"field": "sum", "op": "lt", "value": 500, "message": "Di bawah target"}]}])
    assert engine.run(cfg)["rows"] == [{"n": 3, "sum": 400, "avg": 133.33, "min": 50, "max": 250, "peringatan": "Di bawah target"}]


def test_empty_result_exports(engine, tmp_path):
    cfg = pipeline(tmp_path, [
        {"action": "filter_rows", "conditions": [{"field": "kategori", "op": "eq", "value": "tidak ada"}]},
        {"action": "export_csv", "path": "empty.csv"},
        {"action": "export_excel", "path": "empty.xlsx"},
        {"action": "aggregate_kpi", "metrics": {"total": {"op": "sum", "field": "nilai"}}}])
    r = engine.run(cfg)
    assert r["rows"] == [{"total": 0}]
    with (tmp_path / "empty.csv").open(encoding="utf-8-sig") as f:
        assert list(csv.reader(f)) == [["nama", "nilai", "kategori"]]


def test_dates_for_hr_or_clinic(engine, tmp_path):
    cfg = pipeline(tmp_path, [
        {"action": "filter_rows", "conditions": [{"field": "tanggal", "type": "date", "op": "lt", "value": {"date_offset": 0}}]},
        {"action": "transform_fields", "changes": [{"op": "date", "from": "tanggal", "to": "tanggal", "output_format": "%d/%m/%Y"}]}],
        content="pasien,tanggal\nPasien A,2026-01-01\nPasien B,2026-01-05\n")
    cfg["reference_date"] = "2026-01-03"
    assert engine.run(cfg)["rows"] == [{"pasien": "Pasien A", "tanggal": "01/01/2026"}]


def test_exports_prevent_formula_injection(engine, tmp_path):
    cfg = pipeline(tmp_path, [{"action": "export_csv", "path": "out.csv"}, {"action": "export_excel", "path": "out.xlsx"}],
                   content='nama,nilai\n=1+1,3\n@SUM(A1),4\n-5,5\n')
    engine.run(cfg)
    wb = load_workbook(tmp_path / "out.xlsx", data_only=False)
    assert wb.active["A2"].value == "'=1+1"
    assert wb.active["A2"].data_type == "s"
    with (tmp_path / "out.csv").open(encoding="utf-8-sig") as f:
        assert [r[0] for r in list(csv.reader(f))[1:]] == ["'=1+1", "'@SUM(A1)", "'-5"]


def test_semicolon_bom(engine, tmp_path):
    cfg = pipeline(tmp_path, [], content="\ufeffnama;nilai\nAni;2\n")
    cfg["steps"][0]["delimiter"] = ";"
    assert engine.run(cfg)["rows"] == [{"nama": "Ani", "nilai": "2"}]


@pytest.mark.parametrize("step,message", [
    ({"action": "unknown"}, "action tidak dikenal"),
    ({"action": "filter_rows", "conditions": [{"field": "hilang", "op": "eq", "value": 1}]}, "Kolom 'hilang'"),
    ({"action": "filter_rows", "conditions": [{"field": "nama", "op": "regex", "value": "x"}]}, "Operator filter"),
    ({"action": "transform_fields", "changes": [{"op": "number", "from": "nama", "to": "nama"}]}, "bukan angka"),
    ({"action": "export_csv", "path": "../escape.csv"}, "Path harus"),
    ({"action": "export_csv", "path": "input.csv"}, "menimpa"),
    ({"action": "export_excel", "path": "a.xlsx", "sheets": {"X": "hilang"}}, "belum disimpan"),
    ({"action": "transform_fields", "changes": [{"op": "calculate", "left": "nilai", "right": 0, "operator": "divide", "to": "x"}]}, "nol"),
])
def test_errors_are_actionable(engine, tmp_path, step, message):
    with pytest.raises(WorkflowError, match=message):
        engine.run(pipeline(tmp_path, [step]))


@pytest.mark.parametrize("content", ["a,a\n1,2\n", "a,b\n1\n", "a,b\n1,2,3\n", ""])
def test_bad_csv(engine, tmp_path, content):
    with pytest.raises(WorkflowError):
        engine.run(pipeline(tmp_path, [], content=content))


@pytest.fixture
def webhook():
    received = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received.append({"body": json.loads(body), "auth": self.headers.get("Authorization")})
            self.send_response(500 if self.path == "/fail" else 200)
            self.end_headers()
            self.wfile.write(b"ok")
        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", received
    server.shutdown()
    server.server_close()
    thread.join()


def test_webhook_dry_run_and_live(engine, tmp_path, webhook, monkeypatch):
    url, received = webhook
    monkeypatch.setenv("WORKFLOW_WEBHOOK_URL", url)
    monkeypatch.setenv("WORKFLOW_TEST_TOKEN", "test-only-value")
    cfg = pipeline(tmp_path, [{"action": "send_webhook_or_dry_run", "url_env": "WORKFLOW_WEBHOOK_URL",
                              "bearer_token_env": "WORKFLOW_TEST_TOKEN", "preview_path": "preview.json"}])
    assert engine.run(cfg)["deliveries"][0]["status"] == "dry_run"
    assert received == []
    assert (tmp_path / "preview.json").exists()
    assert Engine(tmp_path, mode="live").run(cfg)["deliveries"][0]["status"] == "sent"
    assert received[0]["body"]["count"] == 3
    assert received[0]["auth"] == "Bearer test-only-value"
    cfg["steps"][-1]["dry_run"] = False
    Engine(tmp_path, mode="dry-run").run(cfg)
    assert len(received) == 1
    monkeypatch.setenv("WORKFLOW_WEBHOOK_URL", url + "/fail")
    with pytest.raises(WorkflowError, match="HTTP 500"):
        Engine(tmp_path, mode="live").run(cfg)


def test_missing_webhook_url(engine, tmp_path, monkeypatch):
    monkeypatch.delenv("WORKFLOW_WEBHOOK_URL", raising=False)
    cfg = pipeline(tmp_path, [{"action": "send_webhook_or_dry_run", "dry_run": False}])
    with pytest.raises(WorkflowError, match="URL webhook"):
        engine.run(cfg)


def test_invalid_json_and_disabled_step(engine, tmp_path):
    p = tmp_path / "bad.json"
    p.write_text('{"steps": [}', encoding="utf-8")
    with pytest.raises(WorkflowError, match="JSON tidak valid"):
        load_config(p)
    cfg = pipeline(tmp_path, [{"action": "export_csv", "path": "disabled.csv", "enabled": False}])
    original = copy.deepcopy(cfg)
    assert len(engine.run(cfg)["rows"]) == 3
    assert cfg == original
    assert not (tmp_path / "disabled.csv").exists()


def test_cli_error(tmp_path):
    p = tmp_path / "invalid.json"
    p.write_text("{}", encoding="utf-8")
    result = subprocess.run([sys.executable, str(ROOT / "runner.py"), str(p)], capture_output=True, text=True)
    assert result.returncode == 1
    assert "ERROR:" in result.stderr
