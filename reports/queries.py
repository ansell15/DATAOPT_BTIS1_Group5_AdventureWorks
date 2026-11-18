"""Every AdventureWorks query the app runs. Read only: aw_app can't write, and nothing here tries.

S1 to S3 and C1 to C4 are copied from the master doc ("Initial SQL evidence", 02 and 03 sample files).
"""
import re
from pathlib import Path

from django.db import connections


def run(sql, params=()):
    """Run one SELECT on AdventureWorks. Returns (column names, rows)."""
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


SQL_DIR = Path(__file__).resolve().parent / "sql"
# Each query in Teves' files starts with "/* CODE · Title\n   Business question: ... */" and ends with GO.
_PREPARED = re.compile(r"/\* (\w+) · (.+?)\n\s*Business question: (.+?)\s*\*/\s*(.+?)\s*\nGO", re.S)


def prepared_queries(filename):
    """Queries ready for Revenue and Loss and Cost, read from the SQL files (shown, not run, in PR2)."""
    text = (SQL_DIR / filename).read_text(encoding="utf-8")
    return [{"code": c, "title": t.strip(), "question": q, "sql": s.rstrip(";")}
            for c, t, q, s in _PREPARED.findall(text)]


YEARS = (2011, 2012, 2013, 2014)


def parse_year(value):
    """The dashboard filter. Anything that isn't one of the order years means all years."""
    return int(value) if value in {str(y) for y in YEARS} else None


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


def sales_report():
    return _sections(SALES)


def customer_report():
    return _sections(CUSTOMERS)
