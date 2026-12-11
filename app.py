import os
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from flask import Flask, render_template, request, redirect, url_for, flash, abort, jsonify, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func, text
from sqlalchemy.engine import make_url

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-secret-in-railway")
raw_db = os.getenv("DATABASE_URL", "").strip().strip('"').strip("'")
if raw_db.startswith("postgres://"):
    raw_db = "postgresql+psycopg://" + raw_db[len("postgres://"):]
elif raw_db.startswith("postgresql://"):
    raw_db = "postgresql+psycopg://" + raw_db[len("postgresql://"):]
elif raw_db.startswith("postgresql+psycopg2://"):
    raw_db = "postgresql+psycopg://" + raw_db[len("postgresql+psycopg2://"):]
if raw_db and (raw_db.startswith("${{") or "}}" in raw_db):
    raise RuntimeError("DATABASE_URL contains an unresolved Railway reference. Set it as a Railway variable reference, not plain text.")
if not raw_db:
    if os.getenv("RAILWAY_ENVIRONMENT") or os.getenv("RAILWAY_PROJECT_ID"):
        # App starts to display a useful setup page; DB-backed pages will explain the missing variable.
        raw_db = "sqlite:////tmp/multi_plaza_setup_only.db"
        app.config["DB_SETUP_MISSING"] = True
    else:
        raw_db = "sqlite:///multi_plaza_local.db"
        app.config["DB_SETUP_MISSING"] = False
else:
    parsed = make_url(raw_db)
    if parsed.drivername not in ("postgresql+psycopg", "sqlite"):
        raise RuntimeError("Unsupported DATABASE_URL. Use the PostgreSQL service DATABASE_URL reference.")
    app.config["DB_SETUP_MISSING"] = False
app.config["SQLALCHEMY_DATABASE_URI"] = raw_db
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 280}
db = SQLAlchemy(app)

def D(v=0):
    try: return Decimal(str(v if v not in (None, "") else 0))
    except Exception: return Decimal("0")
def M(v=0): return D(v).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
def fmt_date(v):
    return v.strftime("%d-%b-%Y") if v else ""
def financial_year(d):
    y=d.year if d.month>=4 else d.year-1
    return f"{str(y)[-2:]}-{str(y+1)[-2:]}"
def amount_words(n):
    # Indian numbering words for invoice printout
    n=int(M(n)); ones=["","One","Two","Three","Four","Five","Six","Seven","Eight","Nine","Ten","Eleven","Twelve","Thirteen","Fourteen","Fifteen","Sixteen","Seventeen","Eighteen","Nineteen"]
    tens=["","","Twenty","Thirty","Forty","Fifty","Sixty","Seventy","Eighty","Ninety"]
    def under(x):
        if x<20:return ones[x]
        if x<100:return tens[x//10]+(" "+ones[x%10] if x%10 else "")
        return ones[x//100]+" Hundred"+(" "+under(x%100) if x%100 else "")
    if n==0: return "Amount in words: Zero Rupees Only"
    parts=[]
    for unit,div in [("Crore",10000000),("Lakh",100000),("Thousand",1000),("",1)]:
        q,n=divmod(n,div)
        if q: parts.append((under(q)+" "+unit).strip())
    return "Amount in words: "+" ".join(parts)+" Rupees Only"

class Company(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    name=db.Column(db.String(160),default="MULTI PLAZA")
    address=db.Column(db.Text,default="")
    city=db.Column(db.String(80),default="Aizawl")
    state=db.Column(db.String(80),default="Mizoram")
    state_code=db.Column(db.String(5),default="15")
    pincode=db.Column(db.String(12),default="")
    phone=db.Column(db.String(30),default="")
    email=db.Column(db.String(120),default="")
    gstin=db.Column(db.String(30),default="")
    bank_holder=db.Column(db.String(120),default="")
    bank_name=db.Column(db.String(120),default="")
    bank_account=db.Column(db.String(50),default="")
    bank_branch=db.Column(db.String(100),default="")
    bank_ifsc=db.Column(db.String(20),default="")
    declaration=db.Column(db.Text,default="")
    invoice_series=db.Column(db.String(30),default="MP/B")

class Party(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    name=db.Column(db.String(160),nullable=False)
    phone=db.Column(db.String(30),default="")
    address=db.Column(db.Text,default="")
    gstin=db.Column(db.String(30),default="")
    state=db.Column(db.String(80),default="Mizoram")
    state_code=db.Column(db.String(5),default="15")

class Item(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    name=db.Column(db.String(180),nullable=False)
    hsn=db.Column(db.String(20),default="")
    unit=db.Column(db.String(20),default="Pcs")
    price=db.Column(db.Numeric(12,2),default=0)
    gst_rate=db.Column(db.Numeric(5,2),default=18)
    stock_qty=db.Column(db.Numeric(12,2),default=0,nullable=False)
    min_stock=db.Column(db.Numeric(12,2),default=0,nullable=False)

class StockMovement(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    item_id=db.Column(db.Integer,db.ForeignKey("item.id"),nullable=False,index=True)
    movement_type=db.Column(db.String(24),nullable=False)
    quantity=db.Column(db.Numeric(12,2),nullable=False)
    reference=db.Column(db.String(100),default="")
    note=db.Column(db.String(240),default="")
    created_at=db.Column(db.DateTime,default=datetime.utcnow,nullable=False)

class Invoice(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    series=db.Column(db.String(30),default="MP/B")
    fy=db.Column(db.String(8),nullable=False)
    bill_no=db.Column(db.Integer,nullable=False)
    invoice_no=db.Column(db.String(60),unique=True,nullable=False)
    invoice_date=db.Column(db.Date,default=date.today)
    party_id=db.Column(db.Integer,db.ForeignKey("party.id"))
    party_name=db.Column(db.String(160),nullable=False)
    party_address=db.Column(db.Text,default="")
    party_phone=db.Column(db.String(30),default="")
    party_gstin=db.Column(db.String(30),default="")
    party_state=db.Column(db.String(80),default="")
    party_state_code=db.Column(db.String(5),default="")
    buyer_order_no=db.Column(db.String(80),default="")
    buyer_order_date=db.Column(db.Date)
    delivery_note_no=db.Column(db.String(80),default="")
    delivery_note_date=db.Column(db.Date)
    destination=db.Column(db.String(160),default="")
    delivery_remark=db.Column(db.String(160),default="")
    narration=db.Column(db.Text,default="")
    inter_state=db.Column(db.Boolean,default=False)
    discount_total=db.Column(db.Numeric(12,2),default=0)
    taxable=db.Column(db.Numeric(12,2),default=0)
    cgst=db.Column(db.Numeric(12,2),default=0)
    sgst=db.Column(db.Numeric(12,2),default=0)
    igst=db.Column(db.Numeric(12,2),default=0)
    other_charges=db.Column(db.Numeric(12,2),default=0)
    round_off=db.Column(db.Numeric(12,2),default=0)
    total=db.Column(db.Numeric(12,2),default=0)
    paid=db.Column(db.Numeric(12,2),default=0)
    lines=db.relationship("InvoiceLine",cascade="all, delete-orphan",lazy=True)
    payments=db.relationship("Payment",cascade="all, delete-orphan",lazy=True)

class InvoiceLine(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    invoice_id=db.Column(db.Integer,db.ForeignKey("invoice.id"),nullable=False)
    sr_no=db.Column(db.Integer,default=1)
    item_id=db.Column(db.Integer,db.ForeignKey("item.id"),nullable=True,index=True)
    name=db.Column(db.String(180),nullable=False)
    hsn=db.Column(db.String(20),default="")
    qty=db.Column(db.Numeric(12,3),default=1)
    unit=db.Column(db.String(20),default="Pcs")
    price=db.Column(db.Numeric(12,2),default=0)
    tax_rate=db.Column(db.Numeric(5,2),default=18)
    basic=db.Column(db.Numeric(12,2),default=0)
    discount_amt=db.Column(db.Numeric(12,2),default=0)
    tax_amt=db.Column(db.Numeric(12,2),default=0)

class Payment(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    invoice_id=db.Column(db.Integer,db.ForeignKey("invoice.id"),nullable=False)
    amount=db.Column(db.Numeric(12,2),nullable=False)
    paid_on=db.Column(db.Date,default=date.today)
    mode=db.Column(db.String(30),default="Cash")
    reference=db.Column(db.String(100),default="")

def company_row():
    c=Company.query.first()
    if not c:
        c=Company(); db.session.add(c); db.session.commit()
    return c
def clean_series(value):
    # Prevent accidental doubled separators such as MP/B//26-27/0001.
    parts = [part.strip() for part in str(value or "MP/B").strip().split("/") if part.strip()]
    return "/".join(parts) or "MP/B"
def invoice_number(series, fy, no):
    return f"{clean_series(series)}/{fy}/{no:04d}"
def next_no(series, fy, exclude_id=None):
    q=db.session.query(func.max(Invoice.bill_no)).filter_by(series=series,fy=fy)
    if exclude_id: q=q.filter(Invoice.id!=exclude_id)
    return int(q.scalar() or 0)+1
def parse_optional_date(v):
    return date.fromisoformat(v) if v else None

@app.context_processor
def helpers():
    return {"today":date.today(),"inr":lambda n:f"{float(n or 0):,.2f}","fmt_date":fmt_date,"amount_words":amount_words}
def pct_text(value):
    """Format a GST percentage without unnecessary trailing zeroes."""
    value = M(value)
    return f"{value:.2f}".rstrip("0").rstrip(".") + "%"


def invoice_print_summaries(inv, lines):
    """Build rate-wise tax rows and HSN/rate-wise summary for the invoice print."""
    by_rate = {}
    by_hsn_rate = {}
    for line in lines:
        rate = M(line.tax_rate)
        tax = M(line.tax_amt)
        by_rate[rate] = M(by_rate.get(rate, Decimal("0.00")) + tax)

        key = (line.hsn or "", rate)
        if key not in by_hsn_rate:
            by_hsn_rate[key] = {"hsn": line.hsn or "", "rate": rate,
                                "taxable": Decimal("0.00"), "tax": Decimal("0.00")}
        by_hsn_rate[key]["taxable"] = M(
            by_hsn_rate[key]["taxable"] + M(M(line.basic) - M(line.discount_amt))
        )
        by_hsn_rate[key]["tax"] = M(by_hsn_rate[key]["tax"] + tax)

    rates = sorted(by_rate.items(), key=lambda pair: pair[0])
    tax_rows = []
    if inv.inter_state:
        for rate, tax in rates:
            tax_rows.append({"label": "IGST", "rate": pct_text(rate), "amount": tax})
        tax_rows.extend([
            {"label": "CGST", "rate": "0%", "amount": Decimal("0.00")},
            {"label": "SGST", "rate": "0%", "amount": Decimal("0.00")},
        ])
    else:
        tax_rows.append({"label": "IGST", "rate": "0%", "amount": Decimal("0.00")})
        halves = []
        for rate, tax in rates:
            cgst = M(tax / Decimal("2"))
            sgst = M(tax - cgst)
            halves.append({"rate": rate, "cgst": cgst, "sgst": sgst})
        if halves:
            cgst_delta = M(M(inv.cgst) - sum((r["cgst"] for r in halves), Decimal("0.00")))
            sgst_delta = M(M(inv.sgst) - sum((r["sgst"] for r in halves), Decimal("0.00")))
            halves[-1]["cgst"] = M(halves[-1]["cgst"] + cgst_delta)
            halves[-1]["sgst"] = M(halves[-1]["sgst"] + sgst_delta)
        for row in halves:
            tax_rows.append({"label": "CGST", "rate": pct_text(row["rate"] / Decimal("2")), "amount": row["cgst"]})
        for row in halves:
            tax_rows.append({"label": "SGST", "rate": pct_text(row["rate"] / Decimal("2")), "amount": row["sgst"]})

    hsn_rows = []
    for (hsn, rate), values in sorted(by_hsn_rate.items(), key=lambda pair: (pair[0][0], pair[0][1])):
        tax = M(values["tax"])
        cgst = M(tax / Decimal("2"))
        sgst = M(tax - cgst)
        hsn_rows.append({"hsn": hsn, "rate_text": pct_text(rate),
                         "taxable": M(values["taxable"]), "tax": tax,
                         "cgst": cgst, "sgst": sgst})

    hsn_total = {
        "taxable": M(sum((r["taxable"] for r in hsn_rows), Decimal("0.00"))),
        "tax": M(sum((r["tax"] for r in hsn_rows), Decimal("0.00"))),
        "cgst": M(sum((r["cgst"] for r in hsn_rows), Decimal("0.00"))),
        "sgst": M(sum((r["sgst"] for r in hsn_rows), Decimal("0.00"))),
    }
    return tax_rows, hsn_rows, hsn_total



@app.get("/manifest.webmanifest")
def pwa_manifest():
    return send_from_directory(app.root_path, "manifest.webmanifest", mimetype="application/manifest+json")

@app.get("/service-worker.js")
def pwa_service_worker():
    response = send_from_directory(app.root_path, "service-worker.js", mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response

@app.get("/health")
def health():
    try:
        if app.config.get("DB_SETUP_MISSING"): return jsonify(ok=False,database="DATABASE_URL missing"),503
        db.session.execute(text("SELECT 1"))
        return jsonify(ok=True,database="connected")
    except Exception as e:
        return jsonify(ok=False,database="not connected",error=str(e)[:180]),503

@app.before_request
def require_database():
    if app.config.get("DB_SETUP_MISSING") and request.endpoint not in ("health","static"):
        return render_template("db_setup.html"),503

@app.get("/")
def dashboard():
    c=company_row()
    recent=Invoice.query.order_by(Invoice.id.desc()).limit(8).all()
    sales=db.session.query(func.coalesce(func.sum(Invoice.total),0)).scalar() or 0
    due=sum((M(i.total)-M(i.paid) for i in Invoice.query.all()),Decimal("0"))
    low_stock=Item.query.filter(Item.min_stock>0, Item.stock_qty<=Item.min_stock).order_by(Item.name).all()
    return render_template("dashboard.html",company=c,recent=recent,sales=sales,due=due,party_count=Party.query.count(),item_count=Item.query.count(),low_stock=low_stock)

@app.route("/settings",methods=["GET","POST"])
def settings():
    c=company_row()
    if request.method=="POST":
        for f in ["name","address","city","state","state_code","pincode","phone","email","gstin","bank_holder","bank_name","bank_account","bank_branch","bank_ifsc","declaration","invoice_series"]:
            setattr(c,f,request.form.get(f,"").strip())
        c.invoice_series = clean_series(c.invoice_series)
        db.session.commit(); flash("Business settings saved.","success"); return redirect(url_for("settings"))
    return render_template("settings.html",company=c)

@app.route("/parties",methods=["GET","POST"])
def parties():
    if request.method=="POST":
        p=Party(name=request.form.get("name","").strip(),phone=request.form.get("phone",""),address=request.form.get("address",""),gstin=request.form.get("gstin",""),state=request.form.get("state","Mizoram"),state_code=request.form.get("state_code","15"))
        if not p.name: flash("Customer name required.","error")
        else: db.session.add(p); db.session.commit(); flash("Customer saved.","success")
        return redirect(url_for("parties"))
    return render_template("parties.html",parties=Party.query.order_by(Party.name).all())

@app.route("/items",methods=["GET","POST"])
def items():
    if request.method=="POST":
        opening=M(request.form.get("opening_stock")); minimum=M(request.form.get("min_stock"))
        if opening<0 or minimum<0 or opening!=opening.to_integral_value() or minimum!=minimum.to_integral_value():
            flash("Opening stock and minimum stock must be whole numbers (0, 1, 2...).","error")
            return redirect(url_for("items"))
        it=Item(name=request.form.get("name","").strip(),hsn=request.form.get("hsn",""),unit=request.form.get("unit","Pcs"),price=M(request.form.get("price")),gst_rate=M(request.form.get("gst_rate",18)),stock_qty=opening,min_stock=minimum)
        if it.name:
            db.session.add(it); db.session.flush()
            if it.stock_qty>0: db.session.add(StockMovement(item_id=it.id,movement_type="OPENING",quantity=it.stock_qty,reference="Opening stock"))
            db.session.commit(); flash("Item saved with opening stock.","success")
        return redirect(url_for("items"))
    return render_template("items.html",items=Item.query.order_by(Item.name).all())

@app.post("/items/<int:item_id>/delete")
def delete_item(item_id):
    item=db.get_or_404(Item,item_id)
    used_in_invoice=InvoiceLine.query.filter_by(item_id=item.id).first()
    has_stock_history=StockMovement.query.filter_by(item_id=item.id).first()
    if used_in_invoice or has_stock_history:
        flash(f"{item.name} cannot be permanently deleted because it has invoice or stock history. Keep it for accurate old records.", "error")
    else:
        db.session.delete(item)
        db.session.commit()
        flash(f"{item.name} deleted.", "success")
    return redirect(url_for("items"))

@app.post("/items/<int:item_id>/stock-settings")
def update_stock_settings(item_id):
    item=db.get_or_404(Item,item_id)
    minimum=M(request.form.get("min_stock"))
    if minimum<0 or minimum!=minimum.to_integral_value():
        flash("Minimum stock must be a whole number (0, 1, 2...).","error")
    else:
        item.min_stock=minimum
        db.session.commit()
        flash(f"Minimum stock alert updated for {item.name}.","success")
    return redirect(url_for("items"))

@app.route("/stock-in",methods=["GET","POST"])
def stock_in():
    if request.method=="POST":
        item=db.get_or_404(Item,int(request.form.get("item_id") or 0))
        qty=M(request.form.get("quantity"))
        if qty<=0 or qty!=qty.to_integral_value(): flash("Stock quantity must be a whole number greater than zero.","error")
        else:
            item.stock_qty=M(item.stock_qty+qty)
            db.session.add(StockMovement(item_id=item.id,movement_type="PURCHASE",quantity=qty,reference=request.form.get("reference",""),note=request.form.get("note","")))
            db.session.commit(); flash(f"{item.name}: {qty} units added. Available stock: {item.stock_qty}.","success")
        return redirect(url_for("stock_in"))
    movements=StockMovement.query.order_by(StockMovement.id.desc()).limit(30).all()
    movement_items={i.id:i for i in Item.query.all()}
    return render_template("stock_in.html",items=Item.query.order_by(Item.name).all(),movements=movements,movement_items=movement_items)


@app.get("/analysis")
def business_analysis():
    """Live business analysis computed from the existing billing database."""
    today = date.today()
    period = request.args.get("period", "month")
    if period == "quarter":
        start_date = today - timedelta(days=90)
        period_label = "Last 90 days"
    elif period == "year":
        fy_start_year = today.year if today.month >= 4 else today.year - 1
        start_date = date(fy_start_year, 4, 1)
        period_label = "This financial year"
    elif period == "all":
        start_date = None
        period_label = "All time"
    else:
        period = "month"
        start_date = today.replace(day=1)
        period_label = "This month"

    invoice_q = Invoice.query
    if start_date:
        invoice_q = invoice_q.filter(Invoice.invoice_date >= start_date)
    period_invoices = invoice_q.order_by(Invoice.invoice_date.asc(), Invoice.id.asc()).all()

    sales_total = sum((M(i.total) for i in period_invoices), Decimal("0.00"))
    collected_total = sum((M(i.paid) for i in period_invoices), Decimal("0.00"))
    outstanding_total = sum((max(Decimal("0.00"), M(i.total) - M(i.paid)) for i in period_invoices), Decimal("0.00"))
    invoice_count = len(period_invoices)
    collection_rate = (float(collected_total / sales_total * 100) if sales_total else 0)

    # Monthly sales and collection chart for the most recent six months,
    # independent of the selected KPI period.
    month_starts = []
    cursor = today.replace(day=1)
    for _ in range(5, -1, -1):
        y, m = cursor.year, cursor.month
        month_starts.append(date(y, m, 1))
        cursor = date(y - 1, 12, 1) if m == 1 else date(y, m - 1, 1)
    chart_start = month_starts[0]
    chart_invoices = Invoice.query.filter(Invoice.invoice_date >= chart_start).all()
    chart = []
    for month_start in month_starts:
        next_month = date(month_start.year + (1 if month_start.month == 12 else 0),
                          1 if month_start.month == 12 else month_start.month + 1, 1)
        rows = [i for i in chart_invoices if i.invoice_date and month_start <= i.invoice_date < next_month]
        chart.append({
            "label": month_start.strftime("%b"),
            "sales": float(sum((M(i.total) for i in rows), Decimal("0.00"))),
            "collected": float(sum((M(i.paid) for i in rows), Decimal("0.00"))),
        })
    max_chart = max([max(x["sales"], x["collected"]) for x in chart] or [0]) or 1
    for point in chart:
        point["sales_pct"] = max(2, point["sales"] / max_chart * 100)
        point["collected_pct"] = max(2, point["collected"] / max_chart * 100)

    # Outstanding customers from invoice balances, not sample/demo rows.
    due_by_customer = {}
    for inv in period_invoices:
        due = max(Decimal("0.00"), M(inv.total) - M(inv.paid))
        if due:
            due_by_customer[inv.party_name] = M(due_by_customer.get(inv.party_name, 0) + due)
    top_due = sorted(due_by_customer.items(), key=lambda x: x[1], reverse=True)[:8]

    # Best-selling products from actual invoice lines.
    line_q = db.session.query(
        InvoiceLine.name,
        func.coalesce(func.sum(InvoiceLine.qty), 0),
        func.coalesce(func.sum(InvoiceLine.basic - InvoiceLine.discount_amt + InvoiceLine.tax_amt), 0)
    ).join(Invoice, Invoice.id == InvoiceLine.invoice_id)
    if start_date:
        line_q = line_q.filter(Invoice.invoice_date >= start_date)
    best_products = [
        {"name": name, "qty": float(qty or 0), "value": M(value or 0)}
        for name, qty, value in line_q.group_by(InvoiceLine.name).order_by(
            func.sum(InvoiceLine.basic - InvoiceLine.discount_amt + InvoiceLine.tax_amt).desc()
        ).limit(8).all()
    ]

    items = Item.query.order_by(Item.name).all()
    low_stock = [i for i in items if M(i.min_stock) > 0 and M(i.stock_qty) <= M(i.min_stock)]
    total_stock_units = sum((M(i.stock_qty) for i in items), Decimal("0.00"))
    stock_in_q = StockMovement.query.filter(StockMovement.movement_type == "PURCHASE")
    if start_date:
        stock_in_q = stock_in_q.filter(StockMovement.created_at >= datetime.combine(start_date, datetime.min.time()))
    stock_in_movements = stock_in_q.order_by(StockMovement.created_at.desc()).all()
    stock_in_units = sum((M(m.quantity) for m in stock_in_movements), Decimal("0.00"))

    # GST values are read from saved invoice tax columns.
    gst_cgst = sum((M(i.cgst) for i in period_invoices), Decimal("0.00"))
    gst_sgst = sum((M(i.sgst) for i in period_invoices), Decimal("0.00"))
    gst_igst = sum((M(i.igst) for i in period_invoices), Decimal("0.00"))
    gst_total = gst_cgst + gst_sgst + gst_igst

    # Payment mode split uses actual payment transactions.
    payment_q = Payment.query.join(Invoice, Invoice.id == Payment.invoice_id)
    if start_date:
        payment_q = payment_q.filter(Payment.paid_on >= start_date)
    mode_totals = {}
    for payment in payment_q.all():
        mode = (payment.mode or "Other").strip() or "Other"
        mode_totals[mode] = M(mode_totals.get(mode, 0) + M(payment.amount))
    payment_modes = sorted(mode_totals.items(), key=lambda x: x[1], reverse=True)

    return render_template(
        "analysis.html", period=period, period_label=period_label,
        sales_total=sales_total, collected_total=collected_total,
        outstanding_total=outstanding_total, invoice_count=invoice_count,
        collection_rate=collection_rate, chart=chart, top_due=top_due,
        best_products=best_products, low_stock=low_stock,
        total_stock_units=total_stock_units, stock_in_units=stock_in_units,
        stock_in_count=len(stock_in_movements), gst_cgst=gst_cgst,
        gst_sgst=gst_sgst, gst_igst=gst_igst, gst_total=gst_total,
        payment_modes=payment_modes, customer_count=Party.query.count(),
        item_count=len(items), all_time_invoice_count=Invoice.query.count()
    )

def invoice_form_data(inv=None):
    return render_template("invoice_form.html",inv=inv,parties=Party.query.order_by(Party.name).all(),items=Item.query.order_by(Item.name).all(),company=company_row(),
        next_bill_no=(inv.bill_no if inv else next_no(company_row().invoice_series,financial_year(date.today()))),
        series=(inv.series if inv else company_row().invoice_series),fy=(inv.fy if inv else financial_year(date.today())))
def save_invoice(inv=None):
    c=company_row()
    d=parse_optional_date(request.form.get("invoice_date")) or date.today()
    fy=financial_year(d); series=clean_series(request.form.get("series") or c.invoice_series or "MP/B")
    manual=(request.form.get("bill_no") or "").strip()
    bill=int(manual) if manual else (inv.bill_no if inv and inv.fy==fy else next_no(series,fy,inv.id if inv else None))
    if bill<1: raise ValueError("Invoice number must be greater than zero.")
    duplicate=Invoice.query.filter_by(series=series,fy=fy,bill_no=bill).filter(Invoice.id!=inv.id if inv else True).first()
    if duplicate: raise ValueError(f"Invoice number {invoice_number(series,fy,bill)} already exists.")
    party=Party.query.get(int(request.form.get("party_id"))) if request.form.get("party_id") else None
    pname=(party.name if party else request.form.get("party_name","").strip())
    if not pname: raise ValueError("Customer name is required.")
    old_lines = list(inv.lines) if inv else []
    # Reverse stock deducted by the previous saved version before applying edits.
    for old_line in old_lines:
        if old_line.item_id:
            old_item = db.session.get(Item, old_line.item_id)
            if old_item:
                old_item.stock_qty = M(old_item.stock_qty + M(old_line.qty))
                db.session.add(StockMovement(item_id=old_item.id,movement_type="INVOICE_EDIT_REVERSAL",quantity=M(old_line.qty),reference=(inv.invoice_no if inv else ""),note="Stock restored before invoice edit"))
    if inv:
        inv.lines.clear()
        inv.payments[:] = inv.payments[:]
    else:
        inv=Invoice()
    inv.series=series; inv.fy=fy; inv.bill_no=bill; inv.invoice_no=invoice_number(series,fy,bill); inv.invoice_date=d
    inv.party_id=party.id if party else None; inv.party_name=pname
    inv.party_address=party.address if party else request.form.get("party_address","")
    inv.party_phone=party.phone if party else request.form.get("party_phone","")
    inv.party_gstin=party.gstin if party else request.form.get("party_gstin","")
    inv.party_state=party.state if party else request.form.get("party_state","Mizoram")
    inv.party_state_code=party.state_code if party else request.form.get("party_state_code","15")
    inv.buyer_order_no=request.form.get("buyer_order_no",""); inv.buyer_order_date=parse_optional_date(request.form.get("buyer_order_date"))
    inv.delivery_note_no=request.form.get("delivery_note_no",""); inv.delivery_note_date=parse_optional_date(request.form.get("delivery_note_date"))
    inv.destination=request.form.get("destination",""); inv.delivery_remark=request.form.get("delivery_remark","")
    inv.narration=request.form.get("narration","")
    inv.inter_state=(inv.party_state_code or "15") != (c.state_code or "15")
    inv.other_charges=M(request.form.get("other_charges"))
    inv.discount_total=Decimal("0"); inv.taxable=Decimal("0"); inv.cgst=Decimal("0"); inv.sgst=Decimal("0"); inv.igst=Decimal("0")
    names=request.form.getlist("line_name[]"); hsns=request.form.getlist("line_hsn[]"); qtys=request.form.getlist("line_qty[]")
    units=request.form.getlist("line_unit[]"); prices=request.form.getlist("line_price[]"); rates=request.form.getlist("line_gst[]"); discounts=request.form.getlist("line_discount[]"); item_ids=request.form.getlist("line_item_id[]")
    for idx,name in enumerate(names):
        if not name.strip(): continue
        qty=D(qtys[idx]); price=M(prices[idx]); rate=M(rates[idx]); disc=M(discounts[idx] if idx<len(discounts) else 0)
        if qty != qty.to_integral_value():
            raise ValueError(f"Quantity for {name.strip()} must be a whole number (1, 2, 3...).")
        if qty<=0: continue
        # Entered rate is GST-inclusive. The printed Multi Plaza reference
        # rounds the taxable value to a whole rupee and balances GST against
        # the inclusive line total (e.g. ₹2,500 @18% -> taxable ₹2,119,
        # CGST ₹190.50 + SGST ₹190.50).
        divisor = Decimal("1") + (rate / Decimal("100"))
        raw_basic = (qty*price)/divisor if divisor else qty*price
        basic = raw_basic.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        discount=M(basic*disc/100)
        taxable=M(basic-discount)
        discounted_gross=M((qty*price) - (discount * divisor))
        tax=M(discounted_gross-taxable)
        selected_item_id = int(item_ids[idx]) if idx < len(item_ids) and item_ids[idx].strip().isdigit() else None
        selected_item = db.session.get(Item, selected_item_id) if selected_item_id else None
        if selected_item:
            if M(selected_item.stock_qty) < qty:
                raise ValueError(f"Insufficient stock for {selected_item.name}. Available: {selected_item.stock_qty}, required: {qty}.")
            selected_item.stock_qty = M(selected_item.stock_qty - qty)
            db.session.add(StockMovement(item_id=selected_item.id,movement_type="INVOICE_OUT",quantity=-qty,reference=inv.invoice_no,note="Invoice stock issue"))
        inv.lines.append(InvoiceLine(sr_no=len(inv.lines)+1,item_id=(selected_item.id if selected_item else None),name=name.strip(),hsn=hsns[idx] if idx<len(hsns) else "",qty=qty,unit=units[idx] if idx<len(units) else "Pcs",price=price,tax_rate=rate,basic=basic,discount_amt=discount,tax_amt=tax))
        inv.discount_total+=discount; inv.taxable+=taxable
        if inv.inter_state: inv.igst+=tax
        else:
            half=M(tax/2); inv.cgst+=half; inv.sgst+=tax-half
    raw_total=M(inv.taxable+inv.cgst+inv.sgst+inv.igst+inv.other_charges)
    rounded=raw_total.quantize(Decimal("1"),rounding=ROUND_HALF_UP)
    inv.round_off=M(rounded-raw_total); inv.total=rounded
    if inv.id is None: db.session.add(inv)
    db.session.flush()
    if not inv.payments: inv.paid=Decimal("0")
    db.session.commit()
    return inv

@app.route("/invoices/new",methods=["GET","POST"])
def new_invoice():
    if request.method=="POST":
        try:
            inv=save_invoice(); flash("Invoice created successfully.","success"); return redirect(url_for("invoice_view",invoice_id=inv.id))
        except Exception as e: db.session.rollback(); flash(str(e),"error")
    return invoice_form_data()
@app.get("/invoices")
def invoices():
    return render_template("invoices.html",invoices=Invoice.query.order_by(Invoice.id.desc()).all())
@app.route("/invoices/<int:invoice_id>/edit",methods=["GET","POST"])
def edit_invoice(invoice_id):
    inv=db.get_or_404(Invoice,invoice_id)
    if request.method=="POST":
        try:
            save_invoice(inv); flash("Invoice updated.","success"); return redirect(url_for("invoice_view",invoice_id=inv.id))
        except Exception as e: db.session.rollback(); flash(str(e),"error")
    return invoice_form_data(inv)
@app.get("/invoices/<int:invoice_id>")
def invoice_view(invoice_id):
    inv = db.get_or_404(Invoice, invoice_id)
    lines = list(inv.lines)
    tax_rows, hsn_rows, hsn_total = invoice_print_summaries(inv, lines)
    # Recalculate the displayed grand total from the saved invoice components.
    # This prevents older records with a stale `total` field from showing a
    # total that disagrees with the taxable value and GST summary.
    display_total = M(M(inv.taxable) + M(inv.cgst) + M(inv.sgst) +
                      M(inv.igst) + M(inv.other_charges) + M(inv.round_off))
    return render_template(
        "invoice_preview.html", inv=inv, company=company_row(), lines=lines,
        tax_rows=tax_rows, hsn_rows=hsn_rows, hsn_total=hsn_total,
        display_total=display_total,
    )
@app.post("/invoices/<int:invoice_id>/delete")
def delete_invoice(invoice_id):
    inv=db.get_or_404(Invoice,invoice_id)
    for line in inv.lines:
        if line.item_id:
            item=db.session.get(Item,line.item_id)
            if item:
                item.stock_qty=M(item.stock_qty+M(line.qty))
                db.session.add(StockMovement(item_id=item.id,movement_type="INVOICE_DELETE_REVERSAL",quantity=M(line.qty),reference=inv.invoice_no,note="Stock restored after invoice deletion"))
    db.session.delete(inv); db.session.commit(); flash("Invoice deleted and linked stock restored.","success"); return redirect(url_for("invoices"))
@app.post("/invoices/<int:invoice_id>/payments")
def add_payment(invoice_id):
    inv=db.get_or_404(Invoice,invoice_id); amount=M(request.form.get("amount"))
    if amount<=0: flash("Enter a valid payment.","error")
    elif amount>M(inv.total)-M(inv.paid): flash("Payment cannot exceed outstanding balance.","error")
    else:
        inv.payments.append(Payment(amount=amount,paid_on=parse_optional_date(request.form.get("paid_on")) or date.today(),mode=request.form.get("mode","Cash"),reference=request.form.get("reference","")))
        inv.paid=M(inv.paid+amount); db.session.commit(); flash("Payment recorded.","success")
    return redirect(url_for("invoice_view",invoice_id=invoice_id))

def run_schema_migrations():
    """Serialize and apply additive, idempotent schema upgrades safely."""
    from sqlalchemy import inspect
    from sqlalchemy.sql.sqltypes import NullType

    engine = db.engine
    dialect = engine.dialect
    preparer = dialect.identifier_preparer
    # A transaction-scoped advisory lock prevents multiple Gunicorn workers
    # from trying to create/alter the same schema at the same time.
    with engine.begin() as conn:
        if dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(7412058301)"))
        db.metadata.create_all(bind=conn)
        inspector = inspect(conn)
        existing_tables = set(inspector.get_table_names())
        for table in db.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            existing_columns = {col["name"] for col in inspect(conn).get_columns(table.name)}
            for column in table.columns:
                if column.name in existing_columns or isinstance(column.type, NullType):
                    continue
                table_sql = preparer.quote(table.name)
                column_sql = preparer.quote(column.name)
                type_sql = column.type.compile(dialect=dialect)
                if dialect.name == "postgresql":
                    sql = f"ALTER TABLE {table_sql} ADD COLUMN IF NOT EXISTS {column_sql} {type_sql}"
                else:
                    sql = f"ALTER TABLE {table_sql} ADD COLUMN {column_sql} {type_sql}"
                conn.execute(text(sql))
                existing_columns.add(column.name)

        # Backfill fields introduced after older invoices were already stored.
        if "invoice" in existing_tables:
            cols = {col["name"] for col in inspect(conn).get_columns("invoice")}
            required = {"id", "invoice_date", "series", "fy", "bill_no"}
            if required.issubset(cols):
                rows = conn.execute(text(
                    "SELECT id, invoice_date, series, fy, bill_no FROM invoice ORDER BY id"
                )).mappings().all()
                normalized = []
                counters = {}
                for row in rows:
                    inv_date = row["invoice_date"] or date.today()
                    year = inv_date.year if inv_date.month >= 4 else inv_date.year - 1
                    fy_value = f"{str(year)[-2:]}-{str(year + 1)[-2:]}"
                    series_value = clean_series(row["series"] or "MP/B")
                    fy_value = row["fy"] or fy_value
                    key = (series_value, fy_value)
                    current = int(row["bill_no"]) if row["bill_no"] is not None else 0
                    if current > 0:
                        counters[key] = max(counters.get(key, 0), current)
                    normalized.append((row, key, current))
                for row, key, current in normalized:
                    if current < 1:
                        counters[key] = counters.get(key, 0) + 1
                        current = counters[key]
                    conn.execute(text(
                        "UPDATE invoice SET series=:series, fy=:fy, bill_no=:bill_no WHERE id=:id"
                    ), {"series": key[0], "fy": key[1], "bill_no": current, "id": row["id"]})

        if "item" in existing_tables:
            item_cols = {col["name"] for col in inspect(conn).get_columns("item")}
            if {"stock_qty", "min_stock"}.issubset(item_cols):
                conn.execute(text("UPDATE item SET stock_qty=0 WHERE stock_qty IS NULL"))
                conn.execute(text("UPDATE item SET min_stock=0 WHERE min_stock IS NULL"))
        if "company" in existing_tables:
            cols = {col["name"] for col in inspect(conn).get_columns("company")}
            if "invoice_series" in cols:
                conn.execute(text(
                    "UPDATE company SET invoice_series='MP/B' "
                    "WHERE invoice_series IS NULL OR invoice_series=''"
                ))

with app.app_context():
    if not app.config.get("DB_SETUP_MISSING"):
        run_schema_migrations()
        company_row()

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.getenv("PORT",5000)))
