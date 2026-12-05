"""Data, evidence, and governance endpoints owned by Person 1."""

from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["data"])
