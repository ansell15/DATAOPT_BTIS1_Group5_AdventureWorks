"""What each report page shows besides its tables: a chart per query, the key figures and plain column names.
The SQL itself is in queries.py; everything here works on the rows it returns."""
import re
from datetime import date, datetime
from decimal import Decimal

PAGES = {
    "sales": {"heading": "Sales", "perm": "reports.view_sales",
              "sub": "Sales trend, territories, salespeople and seasonality"},
    "customers": {"heading": "Customer Profile", "perm": "reports.view_customers",
                  "sub": "Who buys, how often, and where"},
    "revenue_loss": {"heading": "Revenue and Loss", "perm": "reports.view_revenue_loss",
                     "sub": "Gross and net sales, discounts and sales below cost"},
    "cost": {"heading": "Cost", "perm": "reports.view_cost",
             "sub": "Production cost, scrap, vendor quality and freight"},
}

# From the limitations log in the master doc.
FINANCE_LIMITS = [
    "No returns, refunds or cancellations exist in the data, so loss covers discounts, sales below cost and scrap only.",
    "No operating expenses (salaries, rent), so net profit is not calculated.",
    "Across all years, 64 of 121,317 sold lines have no product cost for their order date; they are left out of cost and margin figures.",
    "Scrap is recorded in units only; any money value would be an estimate at standard cost, so none is shown.",
    "Planned cost equals actual cost on all 67,131 WorkOrderRouting records, so cost variance is 0.00 everywhere.",
]

# One chart per query. x: the label column(s); y: the value column (or a list, one bar each); series: the column
# that splits y into coloured groups. unit: usd, count or percent. top: keep the largest N labels.
CHARTS = {
    "S1": {"title": "Monthly sales by channel", "type": "line", "x": ("OrderYear", "OrderMonth"),
           "series": "Channel", "y": "SalesAmount"},
    "S2": {"title": "Sales by territory and product category", "type": "bar", "x": "Territory",
           "series": "Category", "y": "SalesAmount", "stacked": True, "horizontal": True, "sort": True},
    "S3": {"title": "Top 10 salespeople by sales", "type": "bar", "x": "SalesPerson", "y": "SalesAmount",
           "horizontal": True, "top": 10},
    "S4": {"title": "Average sales by calendar month (full years)", "type": "bar", "x": "MonthName",
           "y": "AvgSalesPerYear", "x_title": "Month"},
    # Two parts of one whole: a segmented bar, not a 2-slice pie (dataviz anti-pattern).
    "C1": {"title": "Share of sales by customer type", "type": "segmented", "x": "CustomerType", "y": "SalesAmount", "sort": True},
    # Individuals and stores differ 30-fold in count, so each type is shown as its own 100% bar.
    "C2": {"title": "How often each customer type orders", "type": "bar",
           "x": "CustomerType", "series": "OrderBucket", "y": "Customers", "stacked": True, "horizontal": True,
           "normalize": True, "y_title": "Share of customers (%)"},
    # Horizontal so the long band names fit; the bands keep their low-to-high order.
    "C3": {"title": "Average spend per individual by income", "type": "bar", "x": "IncomeBand",
           "y": "AvgSpendPerCustomer", "horizontal": True},
    "C4": {"title": "Buying customers by territory", "type": "bar", "x": "Territory", "series": "CustomerType",
           "y": "Customers", "unit": "count", "stacked": True, "horizontal": True, "sort": True},
    # Online orders never get a discount, so a channel split would add a flat line at 0.
    "RL1": {"title": "Monthly discounts given (all on reseller orders)", "type": "line",
            "x": ("SalesYear", "SalesMonth"), "y": "Discounts_USD"},
    "RL2": {"title": "Below-cost shortfall by month", "type": "line", "x": "OrderDate", "month": True,
            "y": "BelowCostShortfall_USD", "fill_months": True},
    "RL4": {"title": "Top 10 products by below-cost shortfall", "type": "bar", "x": "ProductName",
            "y": "BelowCostShortfall_USD", "horizontal": True, "top": 10},
    # top drops offers with no discount (No Discount itself).
    "RL5": {"title": "Discounts by special offer", "type": "bar", "x": "SpecialOfferDescription",
            "y": "Discounts_USD", "horizontal": True, "top": 20, "x_title": "Special offer"},
    "Co1": {"title": "Planned vs actual production cost by year", "type": "bar",
            "x": "ProductionYear", "y": ["PlannedCost_USD", "ActualCost_USD"], "y_title": "Cost (USD)",
            "note": "The two bars are the same height every year: AdventureWorks2019 records the same planned and actual "
                    "routing cost on every work order, so the variance is $0.00. That is what the data says, not a chart error."},
    "Co2": {"title": "Scrapped units by reason", "type": "bar", "x": "ScrapReason", "y": "ScrapQuantity_Units",
            "unit": "count", "horizontal": True, "sort": True},
    # By rejected units, not rate: a vendor with 9 rejects out of 153 would otherwise top the list.
    "Co3": {"title": "Top 10 vendors by rejected units", "type": "bar", "x": "VendorName",
            "y": "RejectedQuantity_Units", "unit": "count", "horizontal": True, "top": 10},
    "Co5": {"title": "Purchase order freight by year and shipping method", "type": "bar", "x": "PurchaseYear",
            "series": "ShippingMethod", "y": "Freight_USD", "stacked": True},
    "Co6": {"title": "Actual routing cost by production location", "type": "bar", "x": "ProductionLocation",
            "y": "ActualCost_USD", "horizontal": True, "sort": True},
    "Co7": {"title": "Top 10 vendors by quantity still to receive", "type": "bar", "x": "VendorName",
            "y": "RemainingToReceive_Units", "unit": "count", "horizontal": True, "top": 10},
}

# Amount columns whose names don't end in _USD.
_MONEY = {"SalesAmount", "AvgOrderValue", "AvgSpendPerBuyingCustomer", "AvgSpendPerCustomer", "AvgSalesPerYear"}
_UNITS = (("_USD", "USD"), ("_Percent", "%"), ("_Units", "units"))


def column_label(name, unit=True):
    """GrossSales_USD → "Gross sales (USD)": the same wording and units on every table and chart."""
    suffix = "USD" if name in _MONEY else ""
    for end, text in _UNITS:
        if name.endswith(end):
            name, suffix = name[: -len(end)], text
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name).split()
    label = " ".join([words[0]] + [w if w.isupper() else w.lower() for w in words[1:]])
    return f"{label} ({suffix})" if unit and suffix else label


def _number(value):
    return float(value) if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool) else 0.0


def _label(values, month=False):
    if month and isinstance(values[0], (date, datetime)):
        return values[0].strftime("%Y-%m")
    if len(values) == 2 and all(isinstance(v, int) for v in values):
        return f"{values[0]}-{values[1]:02d}"  # (year, month)
    return " ".join(str(v) for v in values)


def build_chart(spec, columns, rows):
    """Add up a query's rows into chart data: labels, and one dataset per series. Plain floats, ready for JSON."""
    index = {c: i for i, c in enumerate(columns)}
    xs = spec["x"] if isinstance(spec["x"], tuple) else (spec["x"],)
    ys = spec["y"] if isinstance(spec["y"], list) else [spec["y"]]
    totals, names = {}, []
    for row in rows:
        label = _label([row[index[c]] for c in xs], spec.get("month", False))
        cells = totals.setdefault(label, {})
        if spec.get("series"):
            pairs = [(str(row[index[spec["series"]]]), ys[0])]
        else:
            pairs = [(column_label(y, unit=False), y) for y in ys]
        for name, y in pairs:
            if name not in names:
                names.append(name)
            cells[name] = cells.get(name, 0.0) + _number(row[index[y]])
    if spec.get("fill_months") and totals:
        # A month with no rows is a real 0, so a line doesn't join straight across it.
        first, last = min(totals), max(totals)
        year, month, filled = int(first[:4]), int(first[5:7]), {}
        while True:
            key = f"{year}-{month:02d}"
            filled[key] = totals.get(key, {})
            if key == last:
                break
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        totals = filled
    if spec.get("normalize"):
        # Each label's series as a percentage of that label's total (a 100% stacked bar).
        for cells in totals.values():
            whole = sum(cells.values())
            for name in cells:
                cells[name] = cells[name] / whole * 100 if whole else 0.0
    labels = list(totals)
    if spec.get("sort") or spec.get("top"):
        labels.sort(key=lambda label: -sum(totals[label].values()))
    if spec.get("top"):
        labels = [label for label in labels if sum(totals[label].values()) > 0][: spec["top"]]
    grand = sum(sum(cells.values()) for cells in totals.values())
    if len(ys) == 1 and not spec.get("normalize"):
        y_title = column_label(ys[0])
    else:
        y_title = {"usd": "Amount (USD)", "count": "Count", "percent": "Percent (%)"}[spec.get("unit", "usd")]
    month = spec.get("month") or isinstance(spec["x"], tuple)
    return {
        "title": spec["title"], "type": spec["type"],
        "unit": "percent" if spec.get("normalize") else spec.get("unit", "usd"),
        "y_title": spec.get("y_title", y_title), "x_title": spec.get("x_title") or ("Month" if month else column_label(xs[0])),
        "horizontal": spec.get("horizontal", False), "stacked": spec.get("stacked", False), "note": spec.get("note", ""),
        # Columns keep their own height instead of stretching to a taller chart beside them.
        "fixed": spec["type"] == "bar" and not spec.get("horizontal"),
        "labels": labels,
        "datasets": [{"label": n, "data": [round(totals[label].get(n, 0.0), 2) for label in labels]} for n in names],
        # The parts with their figures, listed under a segmented bar.
        "parts": ([{"label": label, "amount": usd_compact(sum(totals[label].values())) if spec.get("unit", "usd") == "usd"
                    else f"{sum(totals[label].values()):,.0f}",
                    "share": f"{sum(totals[label].values()) / grand * 100:.1f}%" if grand else "—"}
                   for label in labels] if spec["type"] == "segmented" else []),
        # Horizontal bars get a row each, so long names stay readable.
        "height": (150 if spec["type"] == "segmented" else
                   max(260, 34 * len(labels) + 90) if spec.get("horizontal") else 320),
    }


def _col(section, name):
    i = section["columns"].index(name)
    return [r[i] for r in section["rows"]]


def total(section, name):
    return sum(_number(v) for v in _col(section, name))


def usd_compact(value):
    """$109.85M style, for the KPI cards and chart legends."""
    value = float(value)
    # Move up a unit only when the smaller unit would print 1,000: 999,950 reads $1.00M, 996,000 stays $996.0K.
    # The last number is the smaller unit's precision as round() digits (M shows 0.01M = 10^4, K shows 0.1K = 10^2).
    for size, suffix, digits, smaller in ((1e9, "B", 2, -4), (1e6, "M", 2, -2), (1e3, "K", 1, 0)):
        if round(value, smaller) >= size:
            return f"${value / size:,.{digits}f}{suffix}"
    return f"${value:,.0f}"


def _pct(part, whole):
    return f"{part / whole * 100:.1f}%" if whole else "—"


def _kpi(label, value, sub=""):
    return {"label": label, "value": value, "sub": sub}


def _rows_where(section, column, value):
    i = section["columns"].index(column)
    return {**section, "rows": [r for r in section["rows"] if r[i] == value]}


def sales_kpis(s, totals):
    sales, orders = float(totals["SalesAmount"]), totals["Orders"]
    best = max(s["S4"]["rows"], key=lambda r: r[4], default=None)
    return [
        _kpi("Total sales", usd_compact(sales), f"{sales:,.2f} USD"),
        _kpi("Orders", f"{orders:,.0f}", "Sales orders placed"),
        _kpi("Average order value", f"${sales / orders:,.2f}" if orders else "—", "Total sales ÷ orders"),
        _kpi("Best month (full years)", best[1] if best else "—",
             f"{usd_compact(best[4])} a year on average" if best else "Pick All years, 2012 or 2013"),
    ]


def customer_kpis(s, totals=None):
    c1 = s["C1"]
    buyers, on_file, sales = total(c1, "CustomersWithOrders"), total(c1, "Customers"), total(c1, "SalesAmount")
    store_sales = total(_rows_where(c1, "CustomerType", "Store"), "SalesAmount")
    individuals = _rows_where(s["C2"], "CustomerType", "Individual")
    once = total(_rows_where(individuals, "OrderBucket", "1 order (one-time)"), "Customers")
    return [
        _kpi("Buying customers", f"{buyers:,.0f}", f"of {on_file:,.0f} customers on file"),
        _kpi("Spend per buying customer", f"${sales / buyers:,.2f}" if buyers else "—", "Sales ÷ buying customers"),
        _kpi("Stores' share of sales", _pct(store_sales, sales), f"{usd_compact(store_sales)} from stores"),
        _kpi("One-time individual buyers", _pct(once, total(individuals, "Customers")),
             f"{once:,.0f} individuals bought once"),
    ]


def revenue_loss_kpis(s, totals):
    gross, discounts, net = (float(totals[c]) for c in ("GrossSales", "Discounts", "NetSales"))
    shortfall, lines = total(s["RL4"], "BelowCostShortfall_USD"), total(s["RL4"], "BelowCostLineCount")
    return [
        _kpi("Gross sales", usd_compact(gross), f"{gross:,.2f} USD"),
        _kpi("Discounts given", usd_compact(discounts), f"{_pct(discounts, gross)} of gross sales"),
        _kpi("Net sales", usd_compact(net), f"{net:,.2f} USD, the same as total sales"),
        _kpi("Below-cost shortfall", usd_compact(shortfall), f"{lines:,.0f} lines sold below cost"),
    ]


def cost_kpis(s, totals=None):
    actual, variance = total(s["Co1"], "ActualCost_USD"), total(s["Co1"], "CostVariance_USD")
    received, rejected = total(s["Co3"], "ReceivedQuantity_Units"), total(s["Co3"], "RejectedQuantity_Units")
    freight, pos = total(s["Co5"], "Freight_USD"), total(s["Co5"], "PurchaseOrderCount")
    return [
        _kpi("Actual production cost", usd_compact(actual), f"Variance against plan: ${variance:,.2f}"),
        _kpi("Scrapped units", f"{total(s['Co2'], 'ScrapQuantity_Units'):,.0f}",
             f"in {total(s['Co2'], 'WorkOrderCount'):,.0f} work orders"),
        _kpi("Vendor rejection rate", _pct(rejected, received), f"{rejected:,.0f} of {received:,.0f} units received"),
        _kpi("Purchase order freight", usd_compact(freight), f"{pos:,.0f} purchase orders"),
    ]


# Sales and Revenue and Loss take their totals from queries.order_totals, summed once, so they match the
# dashboard and SSMS to the cent.
KPIS = {"sales": sales_kpis, "customers": customer_kpis, "revenue_loss": revenue_loss_kpis, "cost": cost_kpis}
# Tables this long show their largest rows; the CSV download has every row.
TABLE_LIMIT = 500
LARGEST_FIRST = {"RL2": "BelowCostShortfall_USD"}
