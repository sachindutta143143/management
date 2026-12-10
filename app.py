import os
from uuid import uuid4
from pathlib import Path

from flask import Flask, request, jsonify, send_from_directory, send_file
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from io import BytesIO
from datetime import datetime
from html.parser import HTMLParser

BASE_DIR = Path(__file__).resolve().parent
TEMPLATE_DIR = BASE_DIR / "templates"

app = Flask(__name__)

# Railway provides DATABASE_URL. Convert it to the Psycopg 3 SQLAlchemy URL.
database_url = os.environ.get("DATABASE_URL", "").strip()
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

# Railway must use the attached PostgreSQL service. Never silently fall back to
# a per-container SQLite file in production, because that would split desktop/mobile data.
is_railway = bool(os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("RAILWAY_PROJECT_ID"))
if is_railway and not database_url:
    raise RuntimeError(
        "DATABASE_URL is missing on Railway. Add the PostgreSQL service DATABASE_URL "
        "reference to this app service's Variables before deploying."
    )

# SQLite is allowed only for local development outside Railway.
app.config["SQLALCHEMY_DATABASE_URI"] = database_url or f"sqlite:///{BASE_DIR / 'local_dev.db'}"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 300}

db = SQLAlchemy(app)


@app.after_request
def prevent_stale_shared_data(response):
    """Always fetch app pages and API data from the server, not an old device cache."""
    if request.path.startswith("/api/") or request.path in {
        "/", "/product", "/credit", "/quotation", "/customers",
        "/installments", "/backup", "/machine-sales", "/credit-analysis", "/machine-analysis", "/health",
        "/api/database/status",
    }:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


class AppData(db.Model):
    __tablename__ = "app_data"
    id = db.Column(db.Integer, primary_key=True)
    data_key = db.Column(db.String(100), unique=True, nullable=False)
    payload = db.Column(db.JSON, nullable=False, default=dict)


# Dedicated PostgreSQL tables. Credit and Supply intentionally share ONE table.
class ProductListData(db.Model):
    __tablename__ = "product_list"
    id = db.Column(db.Integer, primary_key=True)
    payload = db.Column(db.JSON, nullable=False, default=dict)

class CreditSupplyRegisterData(db.Model):
    __tablename__ = "credit_supply_register"
    id = db.Column(db.Integer, primary_key=True)
    # One row stores both lists: {"credit": [...], "supply": [...]}
    payload = db.Column(db.JSON, nullable=False, default=lambda: {"credit": [], "supply": []})

class OthersRegisterData(db.Model):
    __tablename__ = "others_register"
    id = db.Column(db.Integer, primary_key=True)
    payload = db.Column(db.JSON, nullable=False, default=list)

class QuotationData(db.Model):
    __tablename__ = "quotation_data"
    id = db.Column(db.Integer, primary_key=True)
    payload = db.Column(db.JSON, nullable=False, default=dict)

class InstallmentRegisterData(db.Model):
    __tablename__ = "installment_register"
    id = db.Column(db.Integer, primary_key=True)
    payload = db.Column(db.JSON, nullable=False, default=list)

class MachineSalesDetailData(db.Model):
    __tablename__ = "machine_sales_details"
    id = db.Column(db.Integer, primary_key=True)
    payload = db.Column(db.JSON, nullable=False, default=list)

SECTION_MODELS = {
    "product_list": ProductListData,
    "others_register": OthersRegisterData,
    "quotation_data": QuotationData,
    "installment_register": InstallmentRegisterData,
    "machine_sales_details": MachineSalesDetailData,
}


def deduplicate_machine_sales(rows):
    """Remove exact duplicate machine-sale rows while preserving first occurrence order."""
    if not isinstance(rows, list):
        return rows
    import json
    unique, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            unique.append(row)
            continue
        # Compare all business fields, ignoring JSON key order and whitespace-only differences.
        normalized = {str(k): (v.strip() if isinstance(v, str) else v) for k, v in row.items()}
        fingerprint = json.dumps(normalized, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        unique.append(row)
    return unique

class Customer(db.Model):
    __tablename__ = "customers"
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid4()))
    name = db.Column(db.String(250), nullable=False)
    mobile = db.Column(db.String(40))
    email = db.Column(db.String(250))
    gstin = db.Column(db.String(30))
    state = db.Column(db.String(100))
    city = db.Column(db.String(100))
    pincode = db.Column(db.String(15))
    address = db.Column(db.Text)


# Create tables and safely migrate old Credit/Supply data into one combined row.
with app.app_context():
    db.create_all()

    # Migrate the other modules from the legacy key/value table when needed.
    for section_key, model in SECTION_MODELS.items():
        legacy = AppData.query.filter_by(data_key=section_key).first()
        current = db.session.get(model, 1)
        if legacy is not None:
            if current is None:
                db.session.add(model(id=1, payload=legacy.payload))
            # Once a dedicated section row exists, even an empty payload is authoritative.
            # Re-importing legacy data into an empty row resurrects records the user deleted.

    combined = db.session.get(CreditSupplyRegisterData, 1)
    if combined is None:
        # Prefer app_data as the authoritative legacy source. The earlier
        # dedicated tables may be copies of these same values, so do not add
        # both sources and accidentally duplicate records.
        old_credit = AppData.query.filter_by(data_key="credit_register").first()
        old_supply = AppData.query.filter_by(data_key="supply_register").first()

        # If a legacy app_data key is absent, fall back to the previous
        # dedicated table using SQL, without mapping it as an active model.
        from sqlalchemy import inspect
        inspector = inspect(db.engine)
        table_names = set(inspector.get_table_names())
        def legacy_table_payload(table_name):
            if table_name not in table_names:
                return []
            result = db.session.execute(text(f'SELECT payload FROM "{table_name}" WHERE id = 1')).first()
            return (result[0] if result else []) or []

        credit_payload = old_credit.payload if old_credit is not None else legacy_table_payload("credit_register")
        supply_payload = old_supply.payload if old_supply is not None else legacy_table_payload("supply_register")
        combined = CreditSupplyRegisterData(
            id=1,
            payload={
                "credit": credit_payload if isinstance(credit_payload, list) else [],
                "supply": supply_payload if isinstance(supply_payload, list) else [],
            },
        )
        db.session.add(combined)
    # Existing combined row is authoritative, including intentionally empty arrays.
    # Do not restore from legacy app_data on every startup: that revives deleted rows.
    db.session.commit()


# IMPORTANT: Serve these standalone HTML pages as static files.
# Do NOT use render_template() here; Jinja interprets HTML/JS sequences such as {{ ... }}.
def serve_page(filename):
    return send_from_directory(str(TEMPLATE_DIR), filename)


@app.get("/")
def home():
    return serve_page("index.html")


@app.get("/product")
def product():
    return serve_page("product.html")


@app.get("/credit")
def credit():
    return serve_page("credit_register.html")


@app.get("/credit-analysis")
def credit_analysis():
    return serve_page("credit_analysis.html")


@app.get("/quotation")
def quotation():
    return serve_page("quotation.html")


@app.get("/customers")
def customers_page():
    return serve_page("customers.html")


@app.get("/installments")
def installments_page():
    return serve_page("installments.html")


@app.get("/backup")
def backup_page():
    return serve_page("backup.html")


@app.get("/machine-sales")
def machine_sales_page():
    return serve_page("machine_sales_details.html")


@app.get("/machine-analysis")
def machine_analysis_page():
    return serve_page("machine_analysis.html")


@app.get("/manifest.webmanifest")
def pwa_manifest():
    return send_from_directory(str(BASE_DIR / "static"), "manifest.webmanifest", mimetype="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    response = send_from_directory(str(BASE_DIR / "static"), "sw.js", mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


ALLOWED_DATA_KEYS = set(SECTION_MODELS.keys()) | {"credit_register", "supply_register", "credit_supply_register"}

@app.route("/api/data/<key>", methods=["GET", "PUT", "DELETE"])
def app_data(key):
    if key not in ALLOWED_DATA_KEYS:
        return jsonify(error="Unknown data section"), 404

    # Backward-compatible API aliases: both old URLs read/write the same row.
    if key in {"credit_register", "supply_register", "credit_supply_register"}:
        row = db.session.get(CreditSupplyRegisterData, 1)
        if row is None:
            row = CreditSupplyRegisterData(id=1, payload={"credit": [], "supply": []})
            db.session.add(row)
            db.session.commit()

        if request.method == "GET":
            if key == "credit_supply_register":
                return jsonify(row.payload or {"credit": [], "supply": []})
            part = "credit" if key == "credit_register" else "supply"
            return jsonify((row.payload or {}).get(part, []))

        if request.method == "DELETE":
            if key == "credit_supply_register":
                row.payload = {"credit": [], "supply": []}
            else:
                part = "credit" if key == "credit_register" else "supply"
                data = dict(row.payload or {})
                data[part] = []
                row.payload = data
            db.session.commit()
            return jsonify(ok=True)

        payload = request.get_json(silent=True)
        if payload is None:
            return jsonify(error="A valid JSON request body is required"), 400
        if key == "credit_supply_register":
            if not isinstance(payload, dict):
                return jsonify(error="Combined payload must be an object with credit and supply arrays"), 400
            row.payload = {"credit": payload.get("credit", []), "supply": payload.get("supply", [])}
        else:
            if not isinstance(payload, list):
                return jsonify(error="Register data must be a JSON array"), 400
            part = "credit" if key == "credit_register" else "supply"
            data = dict(row.payload or {"credit": [], "supply": []})
            data[part] = payload
            row.payload = data
        db.session.commit()
        return jsonify(ok=True)

    model = SECTION_MODELS[key]
    row = db.session.get(model, 1)
    if request.method == "GET":
        if row is not None:
            if key == "machine_sales_details" and isinstance(row.payload, list):
                cleaned = deduplicate_machine_sales(row.payload)
                if len(cleaned) != len(row.payload):
                    row.payload = cleaned
                    db.session.commit()
                return jsonify(cleaned)
            return jsonify(row.payload)
        return jsonify({} if key in {"product_list", "quotation_data"} else [])
    if request.method == "DELETE":
        # Keep an explicit empty row as a deletion marker. Removing the row would
        # let startup migration import the old legacy snapshot and resurrect data.
        empty_payload = {} if key in {"product_list", "quotation_data"} else []
        if row is None:
            row = model(id=1, payload=empty_payload)
            db.session.add(row)
        else:
            row.payload = empty_payload
        db.session.commit()
        return jsonify(ok=True)
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify(error="A valid JSON request body is required"), 400
    if key == "machine_sales_details":
        if not isinstance(payload, list):
            return jsonify(error="Machine sales data must be a JSON array"), 400
        payload = deduplicate_machine_sales(payload)
    if row is None:
        row = model(id=1, payload=payload)
        db.session.add(row)
    else:
        row.payload = payload
    db.session.commit()
    return jsonify(ok=True)


def customer_json(customer):
    fields = ["id", "name", "mobile", "email", "gstin", "state", "city", "pincode", "address"]
    return {field: getattr(customer, field) for field in fields}


@app.get("/api/customers")
def customer_list():
    customers = Customer.query.order_by(Customer.name).all()
    return jsonify([customer_json(customer) for customer in customers])


@app.post("/api/customers")
def customer_create():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    if not name:
        return jsonify(error="Customer name is required"), 400

    allowed_fields = ["mobile", "email", "gstin", "state", "city", "pincode", "address"]
    customer_id = str(data.get("id") or uuid4())
    existing = db.session.get(Customer, customer_id)
    if existing is not None:
        return jsonify(customer_json(existing)), 200
    customer = Customer(id=customer_id, name=name, **{field: data.get(field) for field in allowed_fields})
    db.session.add(customer)
    db.session.commit()
    return jsonify(customer_json(customer)), 201


@app.put("/api/customers/<customer_id>")
def customer_update(customer_id):
    customer = db.session.get(Customer, customer_id)
    if customer is None:
        return jsonify(error="Customer not found"), 404

    data = request.get_json(silent=True) or {}
    for field in ["name", "mobile", "email", "gstin", "state", "city", "pincode", "address"]:
        if field in data:
            setattr(customer, field, data[field])

    if not str(customer.name or "").strip():
        return jsonify(error="Customer name is required"), 400

    db.session.commit()
    return jsonify(customer_json(customer))


@app.delete("/api/customers/<customer_id>")
def customer_delete(customer_id):
    customer = db.session.get(Customer, customer_id)
    if customer is None:
        return jsonify(error="Customer not found"), 404
    db.session.delete(customer)
    db.session.commit()
    return jsonify(ok=True)



@app.get("/api/backup/export")
def backup_export():
    """Export all server-side app data and customers as a JSON backup."""
    payload = {}
    for section_key, model in SECTION_MODELS.items():
        row = db.session.get(model, 1)
        if row is not None:
            payload[section_key] = row.payload
    combined = db.session.get(CreditSupplyRegisterData, 1)
    if combined is not None:
        payload["credit_supply_register"] = combined.payload
    legacy_rows = [
        {"id": row.id, "data_key": row.data_key, "payload": row.payload}
        for row in AppData.query.order_by(AppData.id).all()
    ]
    return jsonify({
        "created_at": __import__("datetime").datetime.utcnow().isoformat() + "Z",
        "app_data": payload,
        "customers": [customer_json(c) for c in Customer.query.order_by(Customer.name).all()],
        "legacy_app_data_backup": legacy_rows
    })



class ProductTableParser(HTMLParser):
    """Parse product tables while retaining cell classes (especially DP Price)."""
    def __init__(self):
        super().__init__()
        self.tables = []
        self.rows = None
        self.row = None
        self.cell_text = None
        self.cell_class = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            self.rows = []
        elif tag == "tr" and self.rows is not None:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell_text = []
            self.cell_class = " ".join(attrs.get("class", "").split())

    def handle_data(self, data):
        if self.cell_text is not None:
            self.cell_text.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell_text is not None:
            value = " ".join("".join(self.cell_text).split())
            self.row.append({"text": value, "class": self.cell_class})
            self.cell_text = None
            self.cell_class = ""
        elif tag == "tr" and self.row is not None:
            if any(cell.get("text", "").strip() for cell in self.row):
                self.rows.append(self.row)
            self.row = None
        elif tag == "table" and self.rows is not None:
            if self.rows:
                self.tables.append(self.rows)
            self.rows = None


def _product_excel_rows(html):
    """Return flat product rows with a dedicated DP Price column."""
    parser = ProductTableParser()
    parser.feed(str(html or ""))
    headers = ["Product Section", "Model / Company", "Price", "Specification 1",
               "Specification 2", "Print Speed 1", "Print Speed 2", "Other Details", "DP Price"]
    output = []
    for table_no, table in enumerate(parser.tables, 1):
        if not table:
            continue
        header_cells = table[0]
        raw_headers = [c.get("text", "") for c in header_cells]
        # Tables without a clear header are still retained as data.
        has_header = any("model" in h.lower() or "price" in h.lower() for h in raw_headers)
        data_rows = table[1:] if has_header else table
        for row in data_rows:
            values = [c.get("text", "") for c in row]
            dp_index = next((i for i, c in enumerate(row)
                             if "dp-price-cell" in c.get("class", "").split()
                             or (i < len(raw_headers) and "dp price" in raw_headers[i].lower())), None)
            dp_value = values[dp_index] if dp_index is not None and dp_index < len(values) else ""
            normal = [v for i, v in enumerate(values) if i != dp_index]
            if not any(normal) and not dp_value:
                continue
            # Keep the source table's column order and labels, including repeated headings.
            labels = [h or f"Field {i+1}" for i, h in enumerate(raw_headers)]
            if has_header and dp_index is not None and dp_index < len(labels):
                labels.pop(dp_index)
            # Canonical columns make the workbook consistent across product categories.
            row_out = [f"Product Table {table_no}"]
            for i in range(6):
                row_out.append(normal[i] if i < len(normal) else "")
            row_out.append(" | ".join(normal[6:]) if len(normal) > 6 else "")
            row_out.append(dp_value)
            output.append(row_out)
    return headers, output


def _as_list(value):
    return value if isinstance(value, list) else []

def _write_sheet(wb, title, rows, headers=None):
    ws=wb.create_sheet(title[:31])
    if headers:
        ws.append(headers)
        for item in rows:
            if isinstance(item, dict): ws.append([item.get(h, "") for h in headers])
            elif isinstance(item, (list, tuple)): ws.append(list(item))
            else: ws.append([item])
    else:
        if rows and isinstance(rows[0], dict):
            keys=[]
            for item in rows:
                for k in item:
                    if k not in keys: keys.append(k)
            ws.append(keys)
            for item in rows: ws.append([item.get(k, "") for k in keys])
        elif rows and isinstance(rows[0], (list, tuple)):
            max_cols=max((len(item) for item in rows if isinstance(item,(list,tuple))),default=1)
            ws.append([f"Column {i+1}" for i in range(max_cols)])
            for item in rows: ws.append(list(item) if isinstance(item,(list,tuple)) else [item])
        else:
            ws.append(["Data"])
            for item in rows: ws.append([item])
    ws.freeze_panes="A2"; ws.auto_filter.ref=ws.dimensions
    from openpyxl.styles import Font, PatternFill, Alignment
    for cell in ws[1]:
        cell.font=Font(bold=True,color="FFFFFF"); cell.fill=PatternFill("solid",fgColor="245A8D"); cell.alignment=Alignment(wrap_text=True)
    for col in ws.columns:
        letter=col[0].column_letter
        width=min(max(max((len(str(c.value or "")) for c in col),default=10)+2,12),42)
        ws.column_dimensions[letter].width=width
    for row in ws.iter_rows(min_row=2):
        for cell in row: cell.alignment=Alignment(vertical="top",wrap_text=True)
    return ws

@app.post("/api/backup/excel")
def backup_excel():
    """Create a multi-sheet backup from PostgreSQL; include browser copies separately for reference."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    browser=request.get_json(silent=True) or {}
    local=browser.get("browser_local_storage_backup") or {}
    data={}
    for key, model in SECTION_MODELS.items():
        row=db.session.get(model,1)
        data[key]=row.payload if row is not None else ({} if key in ("product_list","quotation_data") else [])
    combined=db.session.get(CreditSupplyRegisterData,1)
    data["credit_supply_register"]=(combined.payload if combined is not None else {"credit":[],"supply":[]}) or {"credit":[],"supply":[]}
    # Browser copies are used only when they contain a value; they never overwrite database data.
    import json
    def local_json(key):
        raw=local.get(key)
        if not raw: return None
        try: return json.loads(raw)
        except Exception: return None
    # Never substitute browser localStorage into authoritative register exports.
    # Stale local copies may contain records already deleted from PostgreSQL.
    product_local=local.get("multiPlazaPriceList")
    product_header=local.get("multiPlazaHeader")
    product_payload=data.get("product_list") or {}
    if isinstance(product_payload,dict):
        product_payload=dict(product_payload)
        # PostgreSQL remains authoritative. Browser copies are preserved separately
        # in the Browser Backup sheet and Full Data Snapshot for manual recovery only.
    else:
        product_payload={"content":"", "header":""}

    # Critical fallback: some older deployments never saved the initial catalogue
    # HTML into PostgreSQL/localStorage. In that case export the bundled live catalogue
    # rather than producing an empty "No product table" row.
    product_html=str(product_payload.get("content") or "")
    if not product_html.strip() or "<table" not in product_html.lower():
        try:
            from pathlib import Path
            bundled=(Path(__file__).resolve().parent / "templates" / "product.html")
            if bundled.exists():
                product_html=bundled.read_text(encoding="utf-8")
        except Exception:
            pass

    wb=Workbook(); summary=wb.active; summary.title="Backup Summary"
    summary.append(["M/S. MULTI PLAZA — COMPLETE EXCEL BACKUP"])
    summary.append(["Created At",datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")])
    summary.append(["Backup format","Excel workbook (.xlsx) — separate sheets per register"])
    summary.append(["Credit + Supply","Same combined database table; exported into two sheets for easy viewing"])
    summary.append(["Source","PostgreSQL authoritative data; browser localStorage exported separately for reference"])
    summary[1][0].font=Font(bold=True,size=15,color="FFFFFF"); summary[1][0].fill=PatternFill("solid",fgColor="173F63")
    summary.column_dimensions["A"].width=34; summary.column_dimensions["B"].width=75

    cs=data.get("credit_supply_register") or {}
    _write_sheet(wb,"Credit Register",_as_list(cs.get("credit",[])))
    _write_sheet(wb,"Supply Register",_as_list(cs.get("supply",[])))
    installments=_as_list(data.get("installment_register"))
    # Keep customer, schedule and all payment history together in ONE worksheet.
    payment_count=max([len(_as_list(c.get("payments"))) for c in installments if isinstance(c,dict)] or [0])
    installment_headers=["Customer","Mobile / WhatsApp","Machine / Item","Total Machine Amount",
        "Total Received","Balance Due","Plan No.","Due Date","Planned Amount","Paid Against Plan","Plan Balance"]
    for pi in range(1,payment_count+1):
        installment_headers += [f"Payment {pi} Amount",f"Payment {pi} Date",f"Payment {pi} Type",f"Payment {pi} Remark"]
    installment_rows=[]
    for c in installments:
        if not isinstance(c,dict): continue
        plans=_as_list(c.get("plan")) or [{}]
        payments=_as_list(c.get("payments"))
        total=float(c.get("total") or 0)
        received=sum(float(p.get("amount") or 0) for p in payments if isinstance(p,dict))
        for plan_no,plan in enumerate(plans,1):
            plan=plan if isinstance(plan,dict) else {}
            row=[c.get("name",""),c.get("mobile",""),c.get("item",""),c.get("total",""),
                received,total-received,plan_no,plan.get("date",""),plan.get("amount",""),
                plan.get("covered",""),float(plan.get("amount") or 0)-float(plan.get("covered") or 0)]
            for pay in payments:
                pay=pay if isinstance(pay,dict) else {}
                row += [pay.get("amount",""),pay.get("date",""),pay.get("kind",""),pay.get("remark","")]
            row += [""]*(len(installment_headers)-len(row))
            installment_rows.append(row)
    _write_sheet(wb,"Installment Register",installment_rows,headers=installment_headers)
    _write_sheet(wb,"Others Register",_as_list(data.get("others_register")))
    customers=[customer_json(c) for c in Customer.query.order_by(Customer.name).all()]
    # Do not replace an empty PostgreSQL customer table with stale browser data.
    _write_sheet(wb,"Customers",customers)

    # Product list: export one product per row and preserve DP Price values separately.
    product_headers, product_rows = _product_excel_rows(product_html)
    _write_sheet(wb,"Product List",product_rows or [["No product table could be parsed","","","","","","","",""]],headers=product_headers)
    html_text="\n--- HEADER HTML ---\n"+str(product_payload.get("header") or "")+"\n--- PRODUCT CONTENT HTML ---\n"+product_html
    chunks=[html_text[i:i+30000] for i in range(0,len(html_text),30000)] or [""]
    _write_sheet(wb,"Product HTML Backup",[{"Part":i+1,"HTML Source":chunk} for i,chunk in enumerate(chunks)])

    quotation=data.get("quotation_data") or {}
    _write_sheet(wb,"Quotation Settings",_as_list(quotation.get("controls",[])))
    _write_sheet(wb,"Quotation Content",_as_list(quotation.get("edits",[])))
    legacy=[{"id":r.id,"data_key":r.data_key,"payload":json.dumps(r.payload,ensure_ascii=False,default=str)} for r in AppData.query.order_by(AppData.id).all()]
    _write_sheet(wb,"Legacy App Data",legacy)
    _write_sheet(wb,"Browser Backup",[{"Key":k,"Value":v} for k,v in local.items()])
    # A lossless readable JSON snapshot is also included in Excel in chunks,
    # so nested fields and future module fields are retained even if not tabular.
    complete_snapshot={"created_at":datetime.utcnow().isoformat()+"Z","app_data":data,"customers":customers,"browser_local_storage_backup":local}
    snapshot_text=json.dumps(complete_snapshot,ensure_ascii=False,default=str,indent=2)
    _write_sheet(wb,"Full Data Snapshot",[{"Part":i+1,"JSON Data":snapshot_text[i:i+30000]} for i in range(0,len(snapshot_text),30000)])

    output=BytesIO(); wb.save(output); output.seek(0)
    filename="Multi-Plaza-Complete-Backup-"+datetime.now().strftime("%Y-%m-%d_%H-%M")+".xlsx"
    return send_file(output,as_attachment=True,download_name=filename,mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.post("/api/backup/csv.zip")
def backup_csv_zip():
    """Download every sheet from the complete backup as a separate CSV in one ZIP."""
    import csv, zipfile
    from io import BytesIO, StringIO
    from openpyxl import load_workbook
    # Reuse the exact same backup builder so CSV and Excel contain identical records.
    excel_response = backup_excel()
    excel_bytes = excel_response.get_data()
    book = load_workbook(BytesIO(excel_bytes), read_only=True, data_only=True)
    archive = BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for sheet in book.worksheets:
            buffer = StringIO()
            writer = csv.writer(buffer)
            for row in sheet.iter_rows(values_only=True):
                writer.writerow(["" if value is None else value for value in row])
            zf.writestr(sheet.title.replace("/", "-") + ".csv", "\\ufeff" + buffer.getvalue())
    archive.seek(0)
    return send_file(archive, as_attachment=True,
        download_name="Multi-Plaza-Complete-Backup-" + datetime.now().strftime("%Y-%m-%d_%H-%M") + ".zip",
        mimetype="application/zip")


@app.get("/api/database/status")
def database_status():
    """Report database connectivity and the expected module tables."""
    from sqlalchemy import inspect
    db.session.execute(text("SELECT 1"))
    inspector = inspect(db.engine)
    existing = set(inspector.get_table_names())
    expected = [
        "product_list",
        "credit_supply_register",
        "installment_register",
        "others_register",
        "quotation_data",
        "customers",
        "app_data",
    ]
    backend = db.engine.url.get_backend_name()
    return jsonify({
        "status": "ok",
        "database": "connected",
        "backend": backend,
        "shared_database_required": bool(is_railway),
        "railway_postgres": (backend == "postgresql") if is_railway else None,
        "tables": {name: name in existing for name in expected},
    })


@app.get("/health")
def health():
    # This checks the actual database connection, not only whether Flask is running.
    db.session.execute(text("SELECT 1"))
    backend = db.engine.url.get_backend_name()
    return jsonify(
        status="ok",
        database="connected",
        backend=backend,
        railway_postgres=(backend == "postgresql") if is_railway else None,
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
