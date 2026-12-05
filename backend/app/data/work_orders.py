"""Cached access to the simulated work-order table."""

from __future__ import annotations

from functools import lru_cache
from typing import TypedDict

from app.data.db import clean_text, query


class WorkOrderRow(TypedDict):
    work_order_id: str
    building_id: str
    date_opened: str | None
    trade: str | None
    priority: str | None
    description: str


@lru_cache(maxsize=1)
def list_work_orders() -> tuple[WorkOrderRow, ...]:
    """Every work order, in stable order. Source rows are immutable."""

    rows = query(
        """
        SELECT WORK_ORDER_ID, BUILDING_ID, DATE_OPENED, TRADE, PRIORITY, DESCRIPTION
        FROM simulated_work_orders
        ORDER BY BUILDING_ID, DATE_OPENED, WORK_ORDER_ID
        """
    )
    return tuple(
        WorkOrderRow(
            work_order_id=str(row["WORK_ORDER_ID"]),
            building_id=str(row["BUILDING_ID"]),
            date_opened=clean_text(row["DATE_OPENED"]),
            trade=clean_text(row["TRADE"]),
            priority=clean_text(row["PRIORITY"]),
            description=clean_text(row["DESCRIPTION"]) or "",
        )
        for row in rows
    )
