from django.db import connections
from django.shortcuts import render


def connection_check(request):
    """Proof for PR1/PR2: Django reads real AdventureWorks rows through the read only aw_app login."""
    with connections["adventureworks"].cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM Sales.SalesOrderHeader")
        total_orders = cursor.fetchone()[0]
        cursor.execute(
            "SELECT TOP 10 SalesOrderID, OrderDate, TotalDue "
            "FROM Sales.SalesOrderHeader ORDER BY SalesOrderID"
        )
        rows = cursor.fetchall()
    return render(request, "reports/connection_check.html", {"total_orders": total_orders, "rows": rows})
