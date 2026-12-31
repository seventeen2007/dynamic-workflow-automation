# Dynamic Workflow Automation

[![CI](https://github.com/seventeen2007/dynamic-workflow-automation/actions/workflows/ci.yml/badge.svg)](https://github.com/seventeen2007/dynamic-workflow-automation/actions/workflows/ci.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**[Bahasa Indonesia](#bahasa-indonesia) · [English](#english) · [Quickstart](#quickstart) · [Kustomisasi / Customization](#customization)**

## Bahasa Indonesia

**Dynamic Workflow Automation** adalah paket otomasi berbasis konfigurasi JSON untuk berbagai jenis bisnis. Ubah nama kolom, aturan bisnis, dan tujuan notifikasi tanpa menulis ulang alur dari awal.

- **5 template n8n** yang dapat diimpor, masing-masing dinonaktifkan secara bawaan dan menyediakan mode demo.
- **Python Dynamic Workflow Runner** untuk membersihkan data CSV, menyaring dan mengarahkan data, menghitung KPI, lalu menghasilkan laporan Excel/CSV atau mengirim webhook.
- **Mode simulasi** untuk memeriksa hasil sebelum mengirim notifikasi sungguhan.
- **Contoh data fiktif** dan pengujian otomatis dengan pytest serta GitHub Actions.

## English

**Dynamic Workflow Automation** is a configuration-driven automation toolkit for businesses across industries. Adapt field mappings, business rules, and notification destinations without rebuilding the workflow.

- **5 importable n8n workflow templates**, inactive by default, each with a demo mode.
- **A Python Dynamic Workflow Runner** that cleans, filters, and routes CSV data, calculates KPIs, and exports Excel/CSV reports or sends webhooks.
- **Dry-run mode** to preview results before sending live notifications.
- **Fictional sample data** and automated testing with pytest and GitHub Actions.

The two components work independently: use Python locally without an n8n server, or import any of the n8n templates into your own n8n instance.

## Architecture / Arsitektur

```mermaid
flowchart LR
    C[JSON workflow config] --> E[Python Dynamic Workflow Runner]
    D[CSV data] --> E
    E --> R[Validate and read]
    R --> T[Clean and transform]
    T --> F[Filter and route]
    F --> A[Aggregate KPIs and alerts]
    A --> X[Excel / CSV reports]
    A --> W{Webhook mode}
    W -->|Dry run| P[Local JSON preview]
    W -->|Live| H[HTTPS webhook]

    I[n8n: webhook, form, schedule, email] --> N[n8n Config node]
    N --> L[Normalize, classify, calculate]
    L --> O[Google Sheets, Telegram, email]
```

The diagram shows a typical pipeline; the order and combination of Python steps are defined by each JSON file. Use `save_as` to keep an intermediate dataset and `input` to reuse it later, for example to build a multi-sheet Excel report.

## n8n workflows

| Template | Fungsi / Purpose |
|---|---|
| [`01-dynamic-lead-crm-capture.json`](n8n-workflows/01-dynamic-lead-crm-capture.json) | Menangkap dan mengarahkan prospek dari webhook atau formulir ke CRM. / Captures leads from webhooks or forms and routes them to a CRM. |
| [`02-auto-invoice-payment-reminder.json`](n8n-workflows/02-auto-invoice-payment-reminder.json) | Mengingatkan tagihan yang belum dibayar. / Sends reminders for unpaid invoices. |
| [`03-daily-kpi-report-digest.json`](n8n-workflows/03-daily-kpi-report-digest.json) | Mengirim ringkasan KPI harian. / Delivers a daily KPI digest. |
| [`04-web-rss-keyword-monitor.json`](n8n-workflows/04-web-rss-keyword-monitor.json) | Memantau RSS atau sumber JSON berdasarkan kata kunci. / Monitors RSS or JSON sources for keywords. |
| [`05-smart-ticket-support-router.json`](n8n-workflows/05-smart-ticket-support-router.json) | Mengklasifikasikan tiket pelanggan dan menugaskan penanggung jawab. / Classifies support tickets and assigns owners. |

Header spreadsheets and sample webhook requests are in [`contoh-data-n8n/`](contoh-data-n8n).

## Use across industries / Contoh penggunaan

| Industri / Industry | Contoh penerapan / Example applications |
|---|---|
| **UMKM / Small businesses** | Catat prospek pelanggan, rekap penjualan, dan ingatkan tagihan. / Capture leads, summarize sales, and remind customers about invoices. |
| **F&B** | Rekap penjualan per menu atau cabang dan teruskan keluhan pelanggan. / Summarize sales by menu item or branch and route customer feedback. |
| **Agency** | Arahkan permintaan calon klien dan pantau berita industri. / Route client inquiries and monitor industry news. |
| **E-commerce** | Olah ekspor pesanan, hitung total transaksi, dan klasifikasikan tiket. / Process order exports, calculate totals, and classify support tickets. |
| **Klinik / Clinics** | Arahkan permintaan reservasi administratif dan rekap kunjungan. / Route administrative booking requests and summarize visits. Use administrative data only; avoid sensitive medical information. |
| **Edukasi / Education** | Kelola pendaftaran dan laporan aktivitas belajar. / Manage registrations and activity reports. |

## Quickstart

Requires **Python 3.10+**. The only runtime dependency is `openpyxl`.

```bash
git clone https://github.com/seventeen2007/dynamic-workflow-automation.git
cd dynamic-workflow-automation
python3 -m venv .venv
source .venv/bin/activate
cd python-dynamic-runner
python -m pip install -r requirements.txt

# Run both sample workflows without sending webhooks
python runner.py --all --dry-run

# Run a single workflow
python runner.py workflows/sample_sales_pipeline.json --dry-run
python runner.py workflows/sample_lead_router.json --dry-run
```

On Windows, create the environment with `py -m venv .venv` and activate it with `.venv\Scripts\activate`.

Alternatively, run `bash start-mac-linux.sh` from `python-dynamic-runner`, or double-click `start-windows.bat` on Windows. Without arguments, these launchers run the demo in simulation mode.

Results are written to `python-dynamic-runner/output/`:

- `laporan-penjualan.xlsx`, `ringkasan-penjualan.csv`, and `notifikasi-penjualan.json`
- `routing-leads.xlsx`, `routing-leads.csv`, and `notifikasi-leads.json`

**Dry-run** still writes local reports and notification previews. It only prevents outbound webhook delivery.

### n8n

1. Create a workflow in n8n and use **Import from File** to import one JSON file from `n8n-workflows/`.
2. Run the manual demo trigger.
3. Edit the **Config** node. Do not rename nodes, especially **Config**, because other nodes reference them by name.
4. Create any required Google Sheets using the headers in `contoh-data-n8n/`, and attach your own credentials to the integration nodes.
5. Set `dry_run` to `false`, save, and activate the workflow when ready.

Notes / Catatan:

- In n8n configs, `fields` lists column aliases and supports dotted paths such as `customer.name`. Write numbers as `150000` or `150000.5` and dates as `YYYY-MM-DD`.
- Templates 02 and 03 accept `reference_date` for testing; leave it empty to use today.
- Template 02: `admin_only: true` sends email only to the admin. Mark invoices as `lunas` or `paid` after payment.
- n8n stores reminder and monitoring history during production runs. Each reminder is sent at most once per day. History is recorded before delivery; if delivery fails, check **Executions** before resending.
- Template 03: the live webhook expects a `records` list and still applies `date_filter`.
- Template 04: empty `keywords` accepts every article; `match_mode` is `any` or `all`.
- Template 05: the IMAP trigger is disabled by default. Enable it if you want to receive tickets by email.
- Templates 01 and 05 save records to Google Sheets before sending notifications.
- Protect internal webhooks with Header Auth, and do not send unnecessary personal or medical data.

## Customization

Copy an existing Python workflow, edit the copy, and run it. All input and output paths must stay inside `python-dynamic-runner/`.

```bash
cd python-dynamic-runner   # skip if you are already here
cp data/penjualan.csv data/menu.csv
cp workflows/sample_sales_pipeline.json workflows/fnb_report.json
```

Update `fnb_report.json` to read `data/menu.csv`, adjust its conditions and metrics, and give its output files distinct names. Then run:

```bash
python runner.py workflows/fnb_report.json --dry-run
```

A minimal example, with a CSV in `python-dynamic-runner/data/orders.csv`:

```json
{
  "name": "Laporan Pesanan",
  "steps": [
    {
      "action": "read_csv",
      "path": "data/orders.csv",
      "required_columns": ["kategori", "jumlah", "harga"]
    },
    {
      "action": "transform_fields",
      "changes": [
        {"op": "number", "from": "jumlah", "to": "jumlah", "default": 0},
        {"op": "number", "from": "harga", "to": "harga", "default": 0},
        {"op": "calculate", "to": "total", "left": "jumlah", "operator": "multiply", "right": {"field": "harga"}}
      ],
      "save_as": "pesanan"
    },
    {
      "action": "aggregate_kpi",
      "group_by": ["kategori"],
      "metrics": {
        "jumlah_pesanan": {"op": "count"},
        "total_penjualan": {"op": "sum", "field": "total"}
      },
      "save_as": "ringkasan"
    },
    {
      "action": "export_excel",
      "path": "output/orders.xlsx",
      "sheets": {"Pesanan": "pesanan", "Ringkasan": "ringkasan"}
    }
  ]
}
```

For n8n, change business names, field aliases, thresholds, routing rules, and message templates in the **Config** node of the relevant template.

### Konfigurasi Python / Python configuration reference

### Referensi konfigurasi

Setiap file JSON memiliki name dan daftar steps. Setiap langkah memiliki action. Opsi umum: save_as, input, dan enabled. Nama dataset current merujuk data saat ini. Semua path input/output harus berada dalam folder python-dynamic-runner.

| Action | Parameter utama |
|---|---|
| read_csv | path, delimiter (default koma), required_columns |
| filter_rows | conditions, match: all atau any |
| transform_fields | changes: daftar perubahan berurutan |
| aggregate_kpi | group_by, metrics, alerts (opsional) |
| export_excel | path, sheets: pemetaan nama sheet ke dataset |
| export_csv | path, columns (opsional), delimiter (opsional) |
| send_webhook_or_dry_run | dry_run, url_env, bearer_token_env, preview_path, message_template, skip_empty |

Kondisi menggunakan field, op, dan value. Operator: eq, ne, gt, gte, lt, lte, contains, not_contains, starts_with, in, not_in, empty, not_empty. Perbandingan teks secara bawaan tidak membedakan huruf besar/kecil. Nilai value dapat berupa {"field":"kolom_lain"} atau {"date_offset":-1} untuk tanggal relatif. Gunakan "type": "date" untuk perbandingan tanggal dan "type": "number" untuk angka. Tanggal acuan opsional dapat diisi melalui reference_date di tingkat workflow.

Transformasi yang tersedia:

- rename: from, to.
- select: fields.
- copy, trim, lower, upper, title, number: from, to; mendukung default untuk nilai kosong.
- set: to, value.
- template: to, template, misalnya Halo {nama}.
- map: from, to, mapping, default.
- calculate: to, left, operator (add, subtract, multiply, divide), right (angka atau {"field":"kolom"}).
- route: to, rules berisi conditions, match, dan value; aturan pertama yang cocok digunakan, selain itu default.
- date: from, to, input_format, output_format (format strftime Python).
- today: to; menghasilkan tanggal hari ini menurut WIB atau reference_date.

Agregasi: setiap metrik berisi op (count, sum, avg, min, max) dan field (opsional untuk count). Tambahkan alerts berupa daftar kondisi dengan message untuk membuat kolom peringatan.

Webhook bawaan berada dalam mode simulasi. --live mengirim semua webhook; --dry-run memaksa simulasi. Simpan URL dan token sebagai variabel lingkungan, bukan di file konfigurasi. Webhook langsung memerlukan HTTPS, kecuali pengujian lokal pada localhost.

### Enabling live Python webhooks

```bash
export WORKFLOW_WEBHOOK_URL="https://your-n8n.example.com/webhook/your-path"
python runner.py workflows/sample_sales_pipeline.json --live
```

> `--live` sends **all** webhooks in the selected workflow(s). `--dry-run` forces **all** webhooks to simulation. Without either flag, each step follows its own configuration.

Never commit real data or credentials.

## Tests

From the repository root:

```bash
source .venv/bin/activate   # Windows: .venv\Scripts\activate
cd python-dynamic-runner
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

GitHub Actions runs the same test suite on Python 3.11 for every push and pull request. See [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

## Repository structure

```text
dynamic-workflow-automation/
├── .github/workflows/ci.yml
├── n8n-workflows/                 # 5 importable n8n templates
├── contoh-data-n8n/               # Spreadsheet headers and sample requests
├── python-dynamic-runner/
│   ├── runner.py                  # JSON-driven workflow engine
│   ├── launcher.py                # Cross-platform launcher
│   ├── start-mac-linux.sh
│   ├── start-windows.bat
│   ├── workflows/                 # Sample Python workflow configs
│   ├── data/                      # Fictional sample CSV data
│   ├── tests/test_runner.py
│   ├── requirements.txt
│   └── requirements-dev.txt
├── LICENSE.txt
└── README.md
```

## Author and license

Created by **Alfin Nafiis Nasrullah** — [@seventeen2007](https://github.com/seventeen2007) · [Projects.co.id](https://projects.co.id/public/browse_users/view/Alfinnno).

All bundled sample data is fictional. Licensed under the [MIT License](LICENSE.txt).
