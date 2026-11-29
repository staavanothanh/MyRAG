"""Unambiguous workbook and sheet identity."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SheetRef:
    file_id: str
    sheet_name: str
