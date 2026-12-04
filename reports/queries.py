"""Every AdventureWorks query the app runs. Read only: aw_app can't write, and nothing here tries.

S1 to S3 and C1 to C4 are copied from the master doc ("Initial SQL evidence", 02 and 03 sample files).
"""
import re
from pathlib import Path

from django.db import connections


def run(sql, params=()):
    """Run one SELECT on AdventureWorks. Returns (column names, rows)."""
    # With parameters the driver sends a statement before ours, and a CTE must then start with ";WITH".
    if params and sql.lstrip().upper().startswith("WITH"):
        sql = ";" + sql.lstrip()
    with connections["adventureworks"].cursor() as cursor:
        cursor.execute(sql, params)
        return [col[0] for col in cursor.description], cursor.fetchall()


def _sections(queries):
    sections = []
    for code, title, note, sql in queries:
        columns, rows = run(sql)
        sections.append({"code": code, "title": title, "note": note, "columns": columns, "rows": rows})
    return sections


SALES = [
    ("S1", "How do sales trend month by month, online vs reseller?",
     "One row per month and channel. Online = website orders (OnlineOrderFlag 1); Reseller = orders taken by "
     "a salesperson for a store. SalesAmount = SubTotal in USD (after discounts, before tax and freight); "
     "AvgOrderValue = SalesAmount ÷ Orders. 2011 and 2014 are partial years.",
     """SELECT YEAR(h.OrderDate) AS OrderYear,
       MONTH(h.OrderDate) AS OrderMonth,
       CASE h.OnlineOrderFlag WHEN 1 THEN 'Online' ELSE 'Reseller' END AS Channel,
       COUNT(*) AS Orders,
       CAST(SUM(h.SubTotal) AS DECIMAL(18,2)) AS SalesAmount,
       CAST(AVG(h.SubTotal) AS DECIMAL(18,2)) AS AvgOrderValue
FROM Sales.SalesOrderHeader AS h
GROUP BY YEAR(h.OrderDate), MONTH(h.OrderDate), h.OnlineOrderFlag
ORDER BY OrderYear, OrderMonth, Channel"""),
    ("S2", "Which territories and product categories bring in the most sales?",
     "Region and Territory of the order; Category = Bikes, Components, Clothing or Accessories. "
     "Orders = orders containing that category; UnitsSold = quantity sold; SalesAmount = line totals in USD.",
     """SELECT t.[Group] AS Region,
       t.Name AS Territory,
       COALESCE(pc.Name, '(no category)') AS Category,
       COUNT(DISTINCT h.SalesOrderID) AS Orders,
       SUM(sod.OrderQty) AS UnitsSold,
       CAST(SUM(sod.LineTotal) AS DECIMAL(18,2)) AS SalesAmount
FROM Sales.SalesOrderDetail AS sod
JOIN Sales.SalesOrderHeader AS h ON h.SalesOrderID = sod.SalesOrderID
JOIN Sales.SalesTerritory AS t ON t.TerritoryID = h.TerritoryID
JOIN Production.Product AS p ON p.ProductID = sod.ProductID
LEFT JOIN Production.ProductSubcategory AS ps ON ps.ProductSubcategoryID = p.ProductSubcategoryID
LEFT JOIN Production.ProductCategory AS pc ON pc.ProductCategoryID = ps.ProductCategoryID
GROUP BY t.[Group], t.Name, pc.Name
ORDER BY Region, Territory, SalesAmount DESC"""),
    ("S3", "How much does each salesperson sell per year?",
     "Each salesperson's name, assigned territory (blank = none), year, orders and SalesAmount in USD. "
     "Reseller orders only: the 27,659 online orders have no salesperson.",
     """SELECT sp.BusinessEntityID AS SalesPersonID,
       p.FirstName + ' ' + p.LastName AS SalesPerson,
       t.Name AS HomeTerritory,
       YEAR(h.OrderDate) AS OrderYear,
       COUNT(*) AS Orders,
       CAST(SUM(h.SubTotal) AS DECIMAL(18,2)) AS SalesAmount
FROM Sales.SalesOrderHeader AS h
JOIN Sales.SalesPerson AS sp ON sp.BusinessEntityID = h.SalesPersonID
JOIN Person.Person AS p ON p.BusinessEntityID = sp.BusinessEntityID
LEFT JOIN Sales.SalesTerritory AS t ON t.TerritoryID = sp.TerritoryID
GROUP BY sp.BusinessEntityID, p.FirstName, p.LastName, t.Name, YEAR(h.OrderDate)
ORDER BY OrderYear, SalesAmount DESC"""),
]

CUSTOMERS = [
    ("C1", "Individuals vs stores: how many customers, and how much do they spend?",
     "Individual = Sales.Customer.StoreID is empty; Store = StoreID is set. CustomersWithOrders = those who "
     "bought at least once; AvgSpendPerBuyingCustomer = SalesAmount ÷ CustomersWithOrders (USD).",
     """WITH cust AS (
    SELECT c.CustomerID,
           CASE WHEN c.StoreID IS NULL THEN 'Individual' ELSE 'Store' END AS CustomerType
    FROM Sales.Customer AS c
),
spend AS (
    SELECT CustomerID, COUNT(*) AS Orders, SUM(SubTotal) AS Spend
    FROM Sales.SalesOrderHeader
    GROUP BY CustomerID
)
SELECT cust.CustomerType,
       COUNT(*) AS Customers,
       COUNT(s.CustomerID) AS CustomersWithOrders,
       SUM(s.Orders) AS Orders,
       CAST(SUM(s.Spend) AS DECIMAL(18,2)) AS SalesAmount,
       CAST(SUM(s.Spend) / NULLIF(COUNT(s.CustomerID), 0) AS DECIMAL(18,2)) AS AvgSpendPerBuyingCustomer
FROM cust
LEFT JOIN spend AS s ON s.CustomerID = cust.CustomerID
GROUP BY cust.CustomerType
ORDER BY cust.CustomerType"""),
    ("C2", "How many customers are one-time vs repeat buyers?",
     "OrderBucket = how many orders each customer placed (1, 2-3, 4+); Customers = how many customers fall "
     "in that bucket; SalesAmount = their total spend in USD.",
     """WITH per_customer AS (
    SELECT h.CustomerID, COUNT(*) AS Orders, SUM(h.SubTotal) AS Spend
    FROM Sales.SalesOrderHeader AS h
    GROUP BY h.CustomerID
),
bucketed AS (
    SELECT CASE WHEN c.StoreID IS NULL THEN 'Individual' ELSE 'Store' END AS CustomerType,
           CASE WHEN pc.Orders = 1 THEN 1
                WHEN pc.Orders BETWEEN 2 AND 3 THEN 2
                ELSE 3 END AS BucketSort,
           pc.Spend
    FROM per_customer AS pc
    JOIN Sales.Customer AS c ON c.CustomerID = pc.CustomerID
)
SELECT CustomerType,
       CASE BucketSort WHEN 1 THEN '1 order (one-time)'
                       WHEN 2 THEN '2-3 orders'
                       ELSE '4+ orders' END AS OrderBucket,
       COUNT(*) AS Customers,
       CAST(SUM(Spend) AS DECIMAL(18,2)) AS SalesAmount
FROM bucketed
GROUP BY CustomerType, BucketSort
ORDER BY CustomerType, BucketSort"""),
    ("C3", "Does individual customers' spending differ by yearly income?",
     "IncomeBand = yearly income range from the customer survey. Individuals only: demographics exist only "
     "for individual customers. AvgSpendPerCustomer = average total spend per customer (USD).",
     """WITH spend AS (
    SELECT CustomerID, COUNT(*) AS Orders, SUM(SubTotal) AS Spend
    FROM Sales.SalesOrderHeader
    GROUP BY CustomerID
)
SELECT COALESCE(d.YearlyIncome, '(not given)') AS IncomeBand,
       COUNT(*) AS Customers,
       SUM(s.Orders) AS Orders,
       CAST(SUM(s.Spend) AS DECIMAL(18,2)) AS SalesAmount,
       CAST(AVG(s.Spend) AS DECIMAL(18,2)) AS AvgSpendPerCustomer
FROM Sales.Customer AS c
JOIN spend AS s ON s.CustomerID = c.CustomerID
LEFT JOIN Sales.vPersonDemographics AS d ON d.BusinessEntityID = c.PersonID
WHERE c.StoreID IS NULL
GROUP BY COALESCE(d.YearlyIncome, '(not given)')
ORDER BY IncomeBand"""),
    ("C4", "Where are our buying customers?",
     "Country code and Territory of the customer; Customers = how many of that type bought at least once.",
     """SELECT t.CountryRegionCode AS Country,
       t.Name AS Territory,
       CASE WHEN c.StoreID IS NULL THEN 'Individual' ELSE 'Store' END AS CustomerType,
       COUNT(*) AS Customers
FROM Sales.Customer AS c
JOIN Sales.SalesTerritory AS t ON t.TerritoryID = c.TerritoryID
WHERE EXISTS (SELECT 1 FROM Sales.SalesOrderHeader AS h WHERE h.CustomerID = c.CustomerID)
GROUP BY t.CountryRegionCode, t.Name, CASE WHEN c.StoreID IS NULL THEN 'Individual' ELSE 'Store' END
ORDER BY Country, Territory, CustomerType"""),
]


SALES.append(
    ("S4", "Seasonality: which months sell the most in a full year?",
     "Full years only (2012 and 2013), so the part-years 2011 and 2014 don't pull any month down. "
     "AvgSalesPerYear = the month's sales ÷ the number of full years it appears in (USD). "
     "Pick 2011 or 2014 and this table is empty, because neither is a full year.",
     """SELECT MONTH(h.OrderDate) AS OrderMonth,
       DATENAME(MONTH, DATEFROMPARTS(2000, MONTH(h.OrderDate), 1)) AS MonthName,
       COUNT(*) AS Orders,
       CAST(SUM(h.SubTotal) AS DECIMAL(18,2)) AS SalesAmount,
       CAST(SUM(h.SubTotal) / COUNT(DISTINCT YEAR(h.OrderDate)) AS DECIMAL(18,2)) AS AvgSalesPerYear
FROM Sales.SalesOrderHeader AS h
WHERE YEAR(h.OrderDate) BETWEEN 2012 AND 2013
GROUP BY MONTH(h.OrderDate)
ORDER BY OrderMonth"""))


SQL_DIR = Path(__file__).resolve().parent / "sql"
# Each query in Teves' files starts with "/* CODE · Title\n   Business question: ... */" and ends with GO.
_PREPARED = re.compile(r"/\* (\w+) · (.+?)\n\s*Business question: (.+?)\s*\*/\s*(.+?)\s*\nGO", re.S)


def prepared_queries(filename):
    """The Revenue and Loss and Cost queries, read from Teves' SQL files."""
    text = (SQL_DIR / filename).read_text(encoding="utf-8")
    return [{"code": c, "title": t.strip(), "question": q, "sql": s.rstrip(";")}
            for c, t, q, s in _PREPARED.findall(text)]


# What each Revenue and Loss and Cost column means, shown under the question like S1 to C4.
NOTES = {
    "RL1": "One row per month and channel. GrossSales = UnitPrice × OrderQty; Discounts = UnitPrice × "
           "UnitPriceDiscount × OrderQty; NetSales = LineTotal, which is gross sales minus discounts. All in USD.",
    "RL2": "Order lines whose discounted unit price was below the product's standard cost on the order date "
           "(Production.ProductCostHistory). Shortfall = (cost − discounted price) × OrderQty, in USD.",
    "RL3": "HeaderSubtotal = SUM(SubTotal) of the orders; DetailLineTotal = SUM(LineTotal) of their lines; a "
           "difference of 0.00 means they reconcile. MissingHistoricalCostLines = lines with no cost on record "
           "for their order date.",
    "RL4": "The below-cost lines from RL2, added up by product. Shortfall in USD.",
    "RL5": "Order lines by the special offer applied (No Discount = none). Gross, discount and net sales in USD.",
    "Co1": "Work orders by the year production started. Planned and actual cost come from "
           "Production.WorkOrderRouting; variance = actual − planned, in USD.",
    "Co2": "Work orders that scrapped units, by reason and start year. Scrap is recorded in units only.",
    "Co3": "Purchase order lines by vendor. RejectionRate = 100 × rejected ÷ received.",
    "Co4": "Each product's standard cost and the dates it applied (blank EndDate = still current). These are "
           "cost records, not orders, so the Year filter does not apply.",
    "Co5": "Purchase orders by order year and shipping method. Freight in USD.",
    "Co6": "Routing operations by production location, for work orders started in the chosen year. "
           "Planned and actual cost in USD.",
    "Co7": "Ordered, received, rejected and still-to-receive quantities by vendor, in units.",
}


def _from_file(filename):
    return [(q["code"], q["question"], NOTES.get(q["code"], ""), q["sql"]) for q in prepared_queries(filename)]


# The Year filter swaps each dated table for the same table limited to one year. The query text stays as written
# in the reports; only the rows it reads change. Line tables follow their order's date.
_ORDERS = {
    "Sales.SalesOrderHeader": "SELECT * FROM Sales.SalesOrderHeader WHERE YEAR(OrderDate) = %s",
    "Sales.SalesOrderDetail": "SELECT * FROM Sales.SalesOrderDetail WHERE SalesOrderID IN "
                              "(SELECT SalesOrderID FROM Sales.SalesOrderHeader WHERE YEAR(OrderDate) = %s)",
}
_PRODUCTION = {
    "Production.WorkOrder": "SELECT * FROM Production.WorkOrder WHERE YEAR(StartDate) = %s",
    "Production.WorkOrderRouting": "SELECT * FROM Production.WorkOrderRouting WHERE WorkOrderID IN "
                                   "(SELECT WorkOrderID FROM Production.WorkOrder WHERE YEAR(StartDate) = %s)",
    "Purchasing.PurchaseOrderHeader": "SELECT * FROM Purchasing.PurchaseOrderHeader WHERE YEAR(OrderDate) = %s",
    "Purchasing.PurchaseOrderDetail": "SELECT * FROM Purchasing.PurchaseOrderDetail WHERE PurchaseOrderID IN "
                                      "(SELECT PurchaseOrderID FROM Purchasing.PurchaseOrderHeader "
                                      "WHERE YEAR(OrderDate) = %s)",
}
# Words that can follow a table name but are not its alias.
_NOT_ALIAS = {"GROUP", "WHERE", "ORDER", "INNER", "LEFT", "RIGHT", "FULL", "JOIN", "ON", "CROSS", "OUTER",
              "UNION", "HAVING"}


def _table_pattern(rules):
    names = "|".join(re.escape(t) for t in sorted(rules, key=len, reverse=True))
    return re.compile(rf"\b({names})\b(?:\s+AS\s+(\w+)|(\s+)(\w+))?")


def year_filtered(sql, year, rules):
    """(sql, params): the query limited to one year, or unchanged for all years (year None)."""
    if not year:
        return sql, []
    params = []

    def swap(match):
        table, as_alias, space, word = match.groups()
        params.append(year)
        if as_alias:
            return f"({rules[table]}) AS {as_alias}"
        if word and word.upper() not in _NOT_ALIAS:
            return f"({rules[table]}) AS {word}"
        # No alias: SQL Server needs one for a derived table; put back the keyword that followed.
        return f"({rules[table]}) AS {table.split('.')[1]}{space or ''}{word or ''}"

    return _table_pattern(rules).sub(swap, sql), params


MODULES = {
    "sales": {"queries": SALES, "rules": _ORDERS},
    "customers": {"queries": CUSTOMERS, "rules": _ORDERS},
    "revenue_loss": {"queries": _from_file("04_revenue_and_loss_samples.sql"), "rules": _ORDERS},
    "cost": {"queries": _from_file("05_cost_samples.sql"), "rules": _PRODUCTION},
}


def module_report(name, year=None, only=None):
    """Run a module's queries (or just the one coded `only`) for one year or all years (None)."""
    module = MODULES[name]
    pattern = _table_pattern(module["rules"])
    sections = []
    for code, title, note, sql in module["queries"]:
        if only and code != only:
            continue
        query, params = year_filtered(sql, year, module["rules"])
        columns, rows = run(query, params)
        # The SQL shown on the page is the one that ran, with the year written in place of each %s.
        sections.append({"code": code, "title": title, "note": note, "sql": query.replace("%s", str(year)) if params else sql,
                         "columns": columns,
                         "rows": rows, "by_year": bool(pattern.search(sql))})
    return sections


YEARS = (2011, 2012, 2013, 2014)


def parse_year(value):
    """The Year filter. Anything that isn't one of the order years means all years."""
    return int(value) if value in {str(y) for y in YEARS} else None


# Each total is summed once over all rows and rounded once, so it matches the dashboard and SSMS to the cent.
# Adding up the per-month rows instead would round each month first and drift a cent or two.
ORDER_TOTALS = """SELECT (SELECT COUNT(*) FROM Sales.SalesOrderHeader) AS Orders,
       (SELECT CAST(SUM(SubTotal) AS DECIMAL(18,2)) FROM Sales.SalesOrderHeader) AS SalesAmount,
       (SELECT CAST(SUM(UnitPrice * OrderQty) AS DECIMAL(18,2)) FROM Sales.SalesOrderDetail) AS GrossSales,
       (SELECT CAST(SUM(UnitPrice * UnitPriceDiscount * OrderQty) AS DECIMAL(18,2))
          FROM Sales.SalesOrderDetail) AS Discounts,
       (SELECT CAST(SUM(LineTotal) AS DECIMAL(18,2)) FROM Sales.SalesOrderDetail) AS NetSales"""


def order_totals(year=None):
    """Orders, sales, gross sales, discounts and net sales for one year or all years, each rounded once."""
    columns, rows = run(*year_filtered(ORDER_TOTALS, year, _ORDERS))
    return {c: v or 0 for c, v in zip(columns, rows[0])}


def yearly_totals():
    """Orders and sales per order year, plus all years under None: the actuals KPI targets are measured against."""
    _, rows = run("SELECT YEAR(OrderDate), COUNT(*), SUM(SubTotal) FROM Sales.SalesOrderHeader "
                  "GROUP BY YEAR(OrderDate) ORDER BY 1")
    totals = {year: {"orders": orders, "total_sales": float(sales)} for year, orders, sales in rows}
    totals[None] = {"orders": sum(t["orders"] for t in totals.values()),
                    "total_sales": sum(t["total_sales"] for t in totals.values())}
    for t in totals.values():
        t["avg_order_value"] = t["total_sales"] / t["orders"] if t["orders"] else 0.0
    return totals


def dashboard_data(year):
    """The dashboard: totals, the 3 charts (from S1, S2 and C1) and sales by territory, for one year or all years (None)."""
    where, params = ("WHERE YEAR(h.OrderDate) = %s", [year]) if year else ("", [])
    _, totals = run(f"SELECT COUNT(*), SUM(h.SubTotal) FROM Sales.SalesOrderHeader AS h {where}", params)
    _, monthly = run(f"""SELECT YEAR(h.OrderDate), MONTH(h.OrderDate),
       CASE h.OnlineOrderFlag WHEN 1 THEN 'Online' ELSE 'Reseller' END, SUM(h.SubTotal)
FROM Sales.SalesOrderHeader AS h {where}
GROUP BY YEAR(h.OrderDate), MONTH(h.OrderDate), h.OnlineOrderFlag
ORDER BY 1, 2""", params)
    _, categories = run(f"""SELECT COALESCE(pc.Name, '(no category)'), SUM(sod.LineTotal)
FROM Sales.SalesOrderDetail AS sod
JOIN Sales.SalesOrderHeader AS h ON h.SalesOrderID = sod.SalesOrderID
JOIN Production.Product AS p ON p.ProductID = sod.ProductID
LEFT JOIN Production.ProductSubcategory AS ps ON ps.ProductSubcategoryID = p.ProductSubcategoryID
LEFT JOIN Production.ProductCategory AS pc ON pc.ProductCategoryID = ps.ProductCategoryID
{where}
GROUP BY pc.Name
ORDER BY 2 DESC""", params)
    _, types = run(f"""SELECT CASE WHEN c.StoreID IS NULL THEN 'Individual' ELSE 'Store' END, SUM(h.SubTotal)
FROM Sales.SalesOrderHeader AS h
JOIN Sales.Customer AS c ON c.CustomerID = h.CustomerID
{where}
GROUP BY CASE WHEN c.StoreID IS NULL THEN 'Individual' ELSE 'Store' END
ORDER BY 1""", params)
    _, territories = run(f"""SELECT t.Name, t.[Group], COUNT(*), SUM(h.SubTotal)
FROM Sales.SalesOrderHeader AS h
JOIN Sales.SalesTerritory AS t ON t.TerritoryID = h.TerritoryID
{where}
GROUP BY t.Name, t.[Group]
ORDER BY 4 DESC""", params)

    months = {}
    for y, m, channel, sales in monthly:
        months.setdefault(f"{y}-{m:02d}", {"Online": 0.0, "Reseller": 0.0})[channel] = float(sales)
    orders, total = totals[0]
    # Chart.js needs plain floats; SQL Server returns Decimal.
    return {
        "orders": orders,
        "total_sales": float(total or 0),
        "monthly": {"labels": list(months), "online": [v["Online"] for v in months.values()],
                    "reseller": [v["Reseller"] for v in months.values()]},
        "categories": {"labels": [c for c, _ in categories], "sales": [float(s) for _, s in categories]},
        "customer_types": {"labels": [t for t, _ in types], "sales": [float(s) for _, s in types]},
        "territories": {"labels": [t[0] for t in territories], "regions": [t[1] for t in territories],
                        "orders": [t[2] for t in territories], "sales": [float(t[3]) for t in territories]},
    }
