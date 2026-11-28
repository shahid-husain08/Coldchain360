from fastapi import APIRouter
from app.api.v1.endpoints import (
    health,
    auth,
    warehouses,
    chambers,
    floors,
    slots,
    customers,
    bookings,
    goods_receipts,
    inventory,
    outward,
    dashboard,
    reports,
    organization,
    tariffs,
    contracts,
    customer_tariff_assignments,
    billing_events,
    billing_snapshots,
    billing_runs,
    invoices,
    payments,
    financial_reports,
    temperature,
    users,
)

api_router = APIRouter()
api_router.include_router(health.router, tags=["Health"])
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(users.router, prefix="/users", tags=["User Management"])
api_router.include_router(organization.router, prefix="/organization", tags=["Organization"])
api_router.include_router(warehouses.router, prefix="/warehouses", tags=["Warehouses"])
api_router.include_router(chambers.router, prefix="/chambers", tags=["Chambers"])
api_router.include_router(floors.router, prefix="/floors", tags=["Floors"])
api_router.include_router(slots.router, prefix="/slots", tags=["Storage Slots"])
api_router.include_router(customers.router, prefix="/customers", tags=["Customers"])
api_router.include_router(bookings.router, prefix="/bookings", tags=["Bookings"])
api_router.include_router(goods_receipts.router, prefix="/goods-receipts", tags=["Goods Receipts"])
api_router.include_router(inventory.router, prefix="/inventory", tags=["Inventory"])
api_router.include_router(outward.orders_router, prefix="/outward-orders", tags=["Outward Orders"])
api_router.include_router(outward.dispatches_router, prefix="/dispatches", tags=["Outward Dispatches"])
api_router.include_router(outward.gate_passes_router, prefix="/gate-passes", tags=["Gate Passes"])
api_router.include_router(tariffs.router, prefix="/tariffs", tags=["Tariff Plans"])
api_router.include_router(contracts.router, prefix="/contracts", tags=["Customer Contracts"])
api_router.include_router(customer_tariff_assignments.router, prefix="/customer-tariff-assignments", tags=["Customer Tariff Assignments"])
api_router.include_router(billing_events.router, prefix="/billing-events", tags=["Billable Events"])
api_router.include_router(billing_snapshots.router, prefix="/billing-snapshots", tags=["Daily Storage Snapshots"])
api_router.include_router(billing_runs.router, prefix="/billing-runs", tags=["Billing Runs"])
api_router.include_router(invoices.router, prefix="/invoices", tags=["Invoices"])
api_router.include_router(payments.router, prefix="/payments", tags=["Payments"])
api_router.include_router(financial_reports.router, prefix="/financial-reports", tags=["Financial Reports"])
api_router.include_router(temperature.router, prefix="/temperature", tags=["Temperature Monitoring"])
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["Dashboard"])
api_router.include_router(reports.router, prefix="/reports", tags=["Reports"])
