"""Atomic typed edits for the workstation measurement sheet."""

from .address import AddressError, format_ref, parse_ref
from .editor import GridSession
from .formula import FormulaError, translate_formula


class BatchGridSession(GridSession):
    def set_cells_batch(self, changes, *, remove_rows=(), last_column=None, sheet=None, command_id=None):
        """Compact a column range first, then apply edits in final coordinates."""
        name = self._valid_sheet(sheet)
        book = self.workbook.clone()
        try:
            if remove_rows:
                removed = sorted(set(remove_rows))
                end = parse_ref(last_column + "1")["col"]
                rows = {parse_ref(addr)["row"] for addr in self.workbook.sheets[name]}
                shifts = {}
                delta = 0
                for row in sorted(rows):
                    while delta < len(removed) and removed[delta] < row:
                        delta += 1
                    shifts[row] = delta
                moved = []
                for addr, record in self.workbook.sheets[name].items():
                    ref = parse_ref(addr)
                    row, col = ref["row"], ref["col"]
                    if row < removed[0] or col > end:
                        continue
                    book.set_record(name, addr, None)
                    delta = shifts[row]
                    if delta < len(removed) and removed[delta] == row:
                        continue
                    if record.get("valueType") == "formulaText":
                        record = dict(record, value=translate_formula(record["value"], -delta, 0),
                                      cachedValue=None, cachedType="null")
                    moved.append((format_ref(col, row-delta), record))
                for addr, record in moved:
                    book.set_record(name, addr, record)
            for addr, value, kind in changes:
                book.set_record(name, addr, self._record_from_value(value, kind))
        except (AddressError, FormulaError) as exc:
            return self._err_from_formula(FormulaError(exc.code, exc.message))
        return self._commit_workbook(book, f"batch {name}", command_id=command_id)
