/* Revenue and Loss samples, RL1 to RL5 (Teves). Read only queries. */
USE AdventureWorks2019;
GO

/* RL1 · Monthly Sales Revenue, Discounts, and Net Sales by Channel
   Business question: How do monthly sales, discounts, and net sales compare between Online and Reseller orders? */
SELECT
    YEAR(h.OrderDate) AS SalesYear,
    MONTH(h.OrderDate) AS SalesMonth,
    CASE
        WHEN h.OnlineOrderFlag = 1 THEN 'Online'
        ELSE 'Reseller'
    END AS SalesChannel,
    COUNT(DISTINCT h.SalesOrderID) AS OrderCount,
    CAST(SUM(d.UnitPrice * d.OrderQty) AS DECIMAL(18,2))
        AS GrossSales_USD,
    CAST(SUM(d.UnitPrice * d.UnitPriceDiscount * d.OrderQty) AS DECIMAL(18,2))
        AS Discounts_USD,
    CAST(SUM(d.LineTotal) AS DECIMAL(18,2))
        AS NetSales_USD
FROM Sales.SalesOrderHeader h
INNER JOIN Sales.SalesOrderDetail d
    ON h.SalesOrderID = d.SalesOrderID
GROUP BY
    YEAR(h.OrderDate),
    MONTH(h.OrderDate),
    h.OnlineOrderFlag
ORDER BY
    SalesYear,
    SalesMonth,
    SalesChannel;
GO

/* RL2 · Sales Sold Below Historical Standard Cost
   Business question: Which products were sold below their historical standard cost on the date the order was placed? */
WITH SalesLinesWithCost AS
(
    SELECT
        h.SalesOrderID,
        h.OrderDate,
        d.SalesOrderDetailID,
        d.ProductID,
        p.Name AS ProductName,
        d.OrderQty,
        CAST(
            d.UnitPrice * (1 - d.UnitPriceDiscount)
            AS DECIMAL(18,4)
        ) AS DiscountedUnitSellingPrice_USD,
        c.StandardCost AS HistoricalStandardCost_USD
    FROM Sales.SalesOrderHeader h
    INNER JOIN Sales.SalesOrderDetail d
        ON h.SalesOrderID = d.SalesOrderID
    INNER JOIN Production.Product p
        ON d.ProductID = p.ProductID
    OUTER APPLY
    (
        SELECT TOP (1)
            pch.StandardCost
        FROM Production.ProductCostHistory pch
        WHERE pch.ProductID = d.ProductID
          AND h.OrderDate >= pch.StartDate
          AND (
              pch.EndDate IS NULL
              OR h.OrderDate <= pch.EndDate
          )
        ORDER BY pch.StartDate DESC
    ) c
)
SELECT
    SalesOrderID,
    OrderDate,
    SalesOrderDetailID,
    ProductID,
    ProductName,
    OrderQty,
    DiscountedUnitSellingPrice_USD,
    HistoricalStandardCost_USD,
    CAST(
        (HistoricalStandardCost_USD - DiscountedUnitSellingPrice_USD)
        * OrderQty AS DECIMAL(18,2)
    ) AS BelowCostShortfall_USD
FROM SalesLinesWithCost
WHERE HistoricalStandardCost_USD IS NOT NULL
  AND DiscountedUnitSellingPrice_USD < HistoricalStandardCost_USD
ORDER BY
    OrderDate,
    SalesOrderID;
GO

/* RL3 · Revenue Reconciliation and Missing Historical Costs
   Business question: Do sales order subtotals reconcile with the detail line totals, and how many sales lines have no historical product cost? */
WITH DetailTotals AS
(
    SELECT
        SalesOrderID,
        SUM(LineTotal) AS DetailLineTotal
    FROM Sales.SalesOrderDetail
    GROUP BY SalesOrderID
),
CostCoverage AS
(
    SELECT
        d.SalesOrderDetailID,
        c.StandardCost
    FROM Sales.SalesOrderHeader h
    INNER JOIN Sales.SalesOrderDetail d
        ON h.SalesOrderID = d.SalesOrderID
    OUTER APPLY
    (
        SELECT TOP (1)
            pch.StandardCost
        FROM Production.ProductCostHistory pch
        WHERE pch.ProductID = d.ProductID
          AND h.OrderDate >= pch.StartDate
          AND (
              pch.EndDate IS NULL
              OR h.OrderDate <= pch.EndDate
          )
        ORDER BY pch.StartDate DESC
    ) c
)
SELECT
    CAST(SUM(h.SubTotal) AS DECIMAL(18,2))
        AS HeaderSubtotal_USD,
    CAST(SUM(dt.DetailLineTotal) AS DECIMAL(18,2))
        AS DetailLineTotal_USD,
    CAST(
        SUM(h.SubTotal) - SUM(dt.DetailLineTotal)
        AS DECIMAL(18,2)
    ) AS ReconciliationDifference_USD,
    (SELECT COUNT(*) FROM Sales.SalesOrderHeader)
        AS SalesOrderCount,
    (SELECT COUNT(*) FROM Sales.SalesOrderDetail)
        AS SalesDetailLineCount,
    (
        SELECT COUNT(*)
        FROM CostCoverage
        WHERE StandardCost IS NULL
    ) AS MissingHistoricalCostLines
FROM Sales.SalesOrderHeader h
INNER JOIN DetailTotals dt
    ON h.SalesOrderID = dt.SalesOrderID;
GO

/* RL4 · Below-Cost Shortfall by Product
   Business question: Which products contribute the largest below-cost shortfall? */
WITH CostedSalesLines AS
(
    SELECT
        d.ProductID,
        p.Name AS ProductName,
        d.OrderQty,
        CAST(
            d.UnitPrice * (1 - d.UnitPriceDiscount)
            AS DECIMAL(18,4)
        ) AS DiscountedUnitSellingPrice_USD,
        c.StandardCost AS HistoricalStandardCost_USD
    FROM Sales.SalesOrderHeader h
    INNER JOIN Sales.SalesOrderDetail d
        ON h.SalesOrderID = d.SalesOrderID
    INNER JOIN Production.Product p
        ON d.ProductID = p.ProductID
    OUTER APPLY
    (
        SELECT TOP (1)
            pch.StandardCost
        FROM Production.ProductCostHistory pch
        WHERE pch.ProductID = d.ProductID
          AND h.OrderDate >= pch.StartDate
          AND (
              pch.EndDate IS NULL
              OR h.OrderDate <= pch.EndDate
          )
        ORDER BY pch.StartDate DESC
    ) c
)
SELECT
    ProductID,
    ProductName,
    COUNT(*) AS BelowCostLineCount,
    SUM(OrderQty) AS UnitsSoldBelowCost,
    CAST(
        SUM(
            (HistoricalStandardCost_USD - DiscountedUnitSellingPrice_USD)
            * OrderQty
        ) AS DECIMAL(18,2)
    ) AS BelowCostShortfall_USD
FROM CostedSalesLines
WHERE HistoricalStandardCost_USD IS NOT NULL
  AND DiscountedUnitSellingPrice_USD < HistoricalStandardCost_USD
GROUP BY
    ProductID,
    ProductName
ORDER BY BelowCostShortfall_USD DESC;
GO

/* RL5 · Sales by Special Offer / Promotion
   Business question: How much sales revenue and discount value are associated with each special offer? */
SELECT
    so.SpecialOfferID,
    so.Description AS SpecialOfferDescription,
    so.Type AS OfferType,
    so.Category AS OfferCategory,
    COUNT(DISTINCT d.SalesOrderID) AS OrderCount,
    SUM(d.OrderQty) AS UnitsSold,
    CAST(
        SUM(d.UnitPrice * d.OrderQty)
        AS DECIMAL(18,2)
    ) AS GrossSales_USD,
    CAST(
        SUM(d.UnitPrice * d.UnitPriceDiscount * d.OrderQty)
        AS DECIMAL(18,2)
    ) AS Discounts_USD,
    CAST(
        SUM(d.LineTotal)
        AS DECIMAL(18,2)
    ) AS NetSales_USD
FROM Sales.SalesOrderDetail d
INNER JOIN Sales.SpecialOffer so
    ON d.SpecialOfferID = so.SpecialOfferID
GROUP BY
    so.SpecialOfferID,
    so.Description,
    so.Type,
    so.Category
ORDER BY NetSales_USD DESC;
GO
