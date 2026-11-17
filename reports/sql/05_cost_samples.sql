/* Cost samples, Co1 to Co7 (Teves). Read only queries. */
USE AdventureWorks2019;
GO

/* Co1 · Planned vs. Actual Production Cost by Year
   Business question: How do planned and actual production costs compare by production year? */
SELECT
    YEAR(wo.StartDate) AS ProductionYear,
    CAST(SUM(wor.PlannedCost) AS DECIMAL(18,2))
        AS PlannedCost_USD,
    CAST(SUM(wor.ActualCost) AS DECIMAL(18,2))
        AS ActualCost_USD,
    CAST(
        SUM(wor.ActualCost - wor.PlannedCost)
        AS DECIMAL(18,2)
    ) AS CostVariance_USD,
    COUNT(*) AS RoutingOperationCount
FROM Production.WorkOrder wo
INNER JOIN Production.WorkOrderRouting wor
    ON wo.WorkOrderID = wor.WorkOrderID
GROUP BY YEAR(wo.StartDate)
ORDER BY ProductionYear;
GO

/* Co2 · Scrap Quantity by Reason and Year
   Business question: How many units were scrapped for each recorded scrap reason? */
SELECT
    YEAR(wo.StartDate) AS ProductionYear,
    COALESCE(sr.Name, '(No reason recorded)') AS ScrapReason,
    COUNT(*) AS WorkOrderCount,
    SUM(wo.ScrappedQty) AS ScrapQuantity_Units
FROM Production.WorkOrder wo
LEFT JOIN Production.ScrapReason sr
    ON wo.ScrapReasonID = sr.ScrapReasonID
WHERE wo.ScrappedQty > 0
GROUP BY
    YEAR(wo.StartDate),
    COALESCE(sr.Name, '(No reason recorded)')
ORDER BY
    ProductionYear,
    ScrapQuantity_Units DESC;
GO

/* Co3 · Vendor Rejection Quantity and Rate
   Business question: Which vendors have the highest rejected quantity and rejection rate? */
SELECT
    v.BusinessEntityID AS VendorID,
    v.Name AS VendorName,
    SUM(pod.ReceivedQty) AS ReceivedQuantity_Units,
    SUM(pod.RejectedQty) AS RejectedQuantity_Units,
    CAST(
        100.0 * SUM(pod.RejectedQty)
        / NULLIF(SUM(pod.ReceivedQty), 0)
        AS DECIMAL(9,2)
    ) AS RejectionRate_Percent
FROM Purchasing.PurchaseOrderHeader poh
INNER JOIN Purchasing.PurchaseOrderDetail pod
    ON poh.PurchaseOrderID = pod.PurchaseOrderID
INNER JOIN Purchasing.Vendor v
    ON poh.VendorID = v.BusinessEntityID
GROUP BY
    v.BusinessEntityID,
    v.Name
ORDER BY
    RejectionRate_Percent DESC,
    RejectedQuantity_Units DESC;
GO

/* Co4 · Historical Standard Cost Records by Product
   Business question: What standard costs were recorded for each product and effective date? */
SELECT
    p.ProductID,
    p.Name AS ProductName,
    pch.StartDate,
    pch.EndDate,
    CAST(pch.StandardCost AS DECIMAL(18,2))
        AS StandardCost_USD
FROM Production.ProductCostHistory pch
INNER JOIN Production.Product p
    ON pch.ProductID = p.ProductID
ORDER BY
    p.ProductID,
    pch.StartDate;
GO

/* Co5 · Purchase Order Freight by Year and Shipping Method
   Business question: How much freight was recorded for purchase orders by year and shipping method? */
SELECT
    YEAR(poh.OrderDate) AS PurchaseYear,
    sm.Name AS ShippingMethod,
    COUNT(*) AS PurchaseOrderCount,
    CAST(SUM(poh.Freight) AS DECIMAL(18,2))
        AS Freight_USD,
    CAST(AVG(poh.Freight) AS DECIMAL(18,2))
        AS AverageFreightPerOrder_USD
FROM Purchasing.PurchaseOrderHeader poh
INNER JOIN Purchasing.ShipMethod sm
    ON poh.ShipMethodID = sm.ShipMethodID
GROUP BY
    YEAR(poh.OrderDate),
    sm.Name
ORDER BY
    PurchaseYear,
    Freight_USD DESC;
GO

/* Co6 · Planned vs. Actual Routing Cost by Production Location
   Business question: Which production locations have the highest planned and actual routing costs? */
SELECT
    l.LocationID,
    l.Name AS ProductionLocation,
    COUNT(*) AS RoutingOperationCount,
    CAST(SUM(wor.PlannedCost) AS DECIMAL(18,2))
        AS PlannedCost_USD,
    CAST(SUM(wor.ActualCost) AS DECIMAL(18,2))
        AS ActualCost_USD,
    CAST(
        SUM(wor.ActualCost - wor.PlannedCost)
        AS DECIMAL(18,2)
    ) AS CostVariance_USD
FROM Production.WorkOrderRouting wor
INNER JOIN Production.Location l
    ON wor.LocationID = l.LocationID
GROUP BY
    l.LocationID,
    l.Name
ORDER BY ActualCost_USD DESC;
GO

/* Co7 · Purchase Order Quantities by Vendor
   Business question: How do ordered, received, rejected, and remaining quantities compare for each vendor? */
SELECT
    v.BusinessEntityID AS VendorID,
    v.Name AS VendorName,
    SUM(pod.OrderQty) AS OrderedQuantity_Units,
    SUM(pod.ReceivedQty) AS ReceivedQuantity_Units,
    SUM(pod.RejectedQty) AS RejectedQuantity_Units,
    SUM(pod.OrderQty - pod.ReceivedQty)
        AS RemainingToReceive_Units
FROM Purchasing.PurchaseOrderHeader poh
INNER JOIN Purchasing.PurchaseOrderDetail pod
    ON poh.PurchaseOrderID = pod.PurchaseOrderID
INNER JOIN Purchasing.Vendor v
    ON poh.VendorID = v.BusinessEntityID
GROUP BY
    v.BusinessEntityID,
    v.Name
ORDER BY RemainingToReceive_Units DESC;
GO
