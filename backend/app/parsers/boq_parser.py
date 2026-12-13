from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import openpyxl


@dataclass
class ParsedBOQRow:
    sheet_name: str
    row_number: int
    item_code: Optional[str]
    description: str
    unit: Optional[str]
    quantity: Optional[float]
    rate: Optional[float]
    stated_amount: Optional[float]
    computed_amount: Optional[float]
    is_total_row: bool
    cell_ref: str
    source_snippet: str


def _to_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace(",", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _match_column(header: str) -> Optional[str]:
    h = header.lower().strip()
    if any(k in h for k in ["item no", "item code", "sl", "sr", "code"]):
        return "item_code"
    if any(k in h for k in ["description", "particular", "work item"]):
        return "description"
    if h in {"unit", "uom"} or "unit" in h:
        return "unit"
    if any(k in h for k in ["qty", "quantity"]):
        return "quantity"
    if "rate" in h:
        return "rate"
    if any(k in h for k in ["amount", "total", "cost"]):
        return "amount"
    return None


def _is_col_index_subheader(row_vals: list[Any]) -> bool:
    """Skip NHAI abstract column-numbering subheaders like [1, 2, 3, 4, 5, 6, 7]."""
    nums: list[int] = []
    for v in row_vals:
        if v is None:
            continue
        f = _to_float(v)
        if f is None or not float(f).is_integer() or int(f) < 1 or int(f) > 25:
            return False
        nums.append(int(f))
    if len(nums) < 4:
        return False
    return nums == sorted(nums) and len(set(nums)) == len(nums) and nums[0] == 1


_DIMENSION_TOTAL_KW = ("length", "area", "width", "span", "chainage", "thickness", "height", "dia", "diameter")


def parse_boq_excel(path: Path) -> tuple[list[ParsedBOQRow], int]:
    """Parse an Excel BOQ workbook using openpyxl (data_only=True + formula fallback)."""
    wb_values = openpyxl.load_workbook(path, data_only=True)
    wb_formulas = openpyxl.load_workbook(path, data_only=False)
    items: list[ParsedBOQRow] = []

    try:
        for sheet_name in wb_values.sheetnames:
            if sheet_name.strip().lower() in {"normative", "index", "contents", "toc"}:
                continue
            ws_val = wb_values[sheet_name]
            ws_frm = wb_formulas[sheet_name]

            header_row_idx: Optional[int] = None
            col_map: dict[str, int] = {}

            for r_idx in range(1, min(ws_val.max_row, 25) + 1):
                row_vals = [ws_val.cell(r_idx, c).value for c in range(1, ws_val.max_column + 1)]
                candidate_map: dict[str, int] = {}
                for c_idx, val in enumerate(row_vals, start=1):
                    if val is None:
                        continue
                    mapped = _match_column(str(val))
                    if mapped and mapped not in candidate_map:
                        candidate_map[mapped] = c_idx
                if "description" in candidate_map and ("quantity" in candidate_map or "amount" in candidate_map):
                    header_row_idx = r_idx
                    col_map = candidate_map
                    break

            if header_row_idx is None:
                continue

            for r_idx in range(header_row_idx + 1, ws_val.max_row + 1):
                if r_idx <= header_row_idx + 2:
                    raw_check = [ws_val.cell(r_idx, c).value for c in col_map.values()]
                    if _is_col_index_subheader(raw_check):
                        continue

                desc_col = col_map.get("description")
                desc_val = ws_val.cell(r_idx, desc_col).value if desc_col else None
                code_col = col_map.get("item_code")
                code_val = ws_val.cell(r_idx, code_col).value if code_col else None
                unit_col = col_map.get("unit")
                unit_val = ws_val.cell(r_idx, unit_col).value if unit_col else None
                qty_col = col_map.get("quantity")
                qty_val = _to_float(ws_val.cell(r_idx, qty_col).value) if qty_col else None
                rate_col = col_map.get("rate")
                rate_val = _to_float(ws_val.cell(r_idx, rate_col).value) if rate_col else None
                amt_col = col_map.get("amount")
                amt_raw_val = ws_val.cell(r_idx, amt_col).value if amt_col else None
                amt_val = _to_float(amt_raw_val)
                amt_formula = ws_frm.cell(r_idx, amt_col).value if amt_col else None

                desc_str = str(desc_val).strip() if desc_val is not None else ""
                code_str = str(code_val).strip() if code_val is not None else None
                if not desc_str and amt_val is None and qty_val is None:
                    continue

                desc_l = desc_str.lower()
                is_total = (
                    qty_val is None
                    and rate_val is None
                    and any(
                        kw in desc_l
                        for kw in ["total", "sub-total", "subtotal", "grand total"]
                    )
                    and not any(dk in desc_l for dk in _DIMENSION_TOTAL_KW)
                )

                # If workbook wasn't saved with cached formula results, evaluate simple =A*B or =SUM(A:B)
                if amt_val is None and isinstance(amt_formula, str) and amt_formula.startswith("="):
                    if qty_val is not None and rate_val is not None and "*" in amt_formula:
                        amt_val = round(qty_val * rate_val, 2)

                computed = round(qty_val * rate_val, 2) if (qty_val is not None and rate_val is not None) else None
                col_letter = openpyxl.utils.get_column_letter(amt_col or desc_col or 1)
                cell_ref = f"{sheet_name}!{col_letter}{r_idx}"
                snippet = (
                    f"Row {r_idx}: [{code_str or '-'}] {desc_str} | "
                    f"Unit={unit_val or '-'} | Qty={qty_val} | Rate={rate_val} | Stated={amt_val}"
                )

                items.append(
                    ParsedBOQRow(
                        sheet_name=sheet_name,
                        row_number=r_idx,
                        item_code=code_str,
                        description=desc_str or "(No description)",
                        unit=str(unit_val).strip() if unit_val is not None else None,
                        quantity=qty_val,
                        rate=rate_val,
                        stated_amount=amt_val,
                        computed_amount=computed,
                        is_total_row=is_total,
                        cell_ref=cell_ref,
                        source_snippet=snippet,
                    )
                )

        return items, len(wb_values.sheetnames)
    finally:
        wb_values.close()
        wb_formulas.close()
