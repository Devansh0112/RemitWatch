"""Versioned reference tables (CARC, RARC, group codes, payers) shipped as package data."""
from __future__ import annotations

import json
from datetime import date
from importlib import resources
from typing import Literal

from pydantic import Field, model_validator

from remitwatch.models import DenialCategory, _Strict

_VERSION_PATTERN = r"^\d{4}-\d{2}-\d{2}$"


class UnknownCode(LookupError):
    """Raised when a code or payer is not in the table, or is outside its date window."""


def _fold(name: str) -> str:
    return " ".join(name.split()).casefold()


class CarcInfo(_Strict):
    code: str
    label: str
    category: DenialCategory | None
    valid_from: date | None = None
    valid_to: date | None = None


class RarcInfo(_Strict):
    code: str
    kind: Literal["alert", "supplemental"]
    label: str
    valid_from: date | None = None
    valid_to: date | None = None


class GroupCodeInfo(_Strict):
    code: str
    label: str
    valid_from: date | None = None
    valid_to: date | None = None


class PayerInfo(_Strict):
    payer_id: str
    names: list[str] = Field(min_length=1)
    appeal_window_days: int = Field(ge=1)
    timely_filing_days: int = Field(ge=1)


def _reject_duplicates(values: list[str], what: str) -> None:
    seen: set[str] = set()
    for v in values:
        if v in seen:
            raise ValueError(f"duplicate {what}: {v}")
        seen.add(v)


class CarcTable(_Strict):
    version: str = Field(pattern=_VERSION_PATTERN)
    rows: list[CarcInfo]

    @model_validator(mode="after")
    def _unique_codes(self) -> CarcTable:
        _reject_duplicates([r.code for r in self.rows], "code")
        return self


class RarcTable(_Strict):
    version: str = Field(pattern=_VERSION_PATTERN)
    rows: list[RarcInfo]

    @model_validator(mode="after")
    def _unique_codes(self) -> RarcTable:
        _reject_duplicates([r.code for r in self.rows], "code")
        return self


class GroupCodeTable(_Strict):
    version: str = Field(pattern=_VERSION_PATTERN)
    rows: list[GroupCodeInfo]

    @model_validator(mode="after")
    def _unique_codes(self) -> GroupCodeTable:
        _reject_duplicates([r.code for r in self.rows], "code")
        return self


class PayerTable(_Strict):
    version: str = Field(pattern=_VERSION_PATTERN)
    rows: list[PayerInfo]

    @model_validator(mode="after")
    def _unique_ids_and_names(self) -> PayerTable:
        _reject_duplicates([r.payer_id for r in self.rows], "payer_id")
        owner: dict[str, str] = {}
        for row in self.rows:
            for name in row.names:
                folded = _fold(name)
                if owner.setdefault(folded, row.payer_id) != row.payer_id:
                    raise ValueError(f"payer name {name!r} is listed under two payers")
        return self


def _in_window(row: CarcInfo | RarcInfo | GroupCodeInfo, on: date) -> bool:
    return (row.valid_from is None or row.valid_from <= on) and (
        row.valid_to is None or on <= row.valid_to
    )


class ReferenceData:
    def __init__(self, *, carc: CarcTable, rarc: RarcTable, payers: PayerTable,
                 group_codes: GroupCodeTable | None = None) -> None:
        # No group table means no known group code: every lookup raises (fail closed), never a pass.
        self._group_table = group_codes
        self._group = {} if group_codes is None else {r.code: r for r in group_codes.rows}
        self._carc_table = carc
        self._rarc_table = rarc
        self._payer_table = payers
        self._carc = {r.code: r for r in carc.rows}
        self._rarc = {r.code: r for r in rarc.rows}
        self._payers = {r.payer_id: r for r in payers.rows}
        self._payer_names = {_fold(n): r for r in payers.rows for n in r.names}

    def carc(self, code: str, *, on: date) -> CarcInfo:
        row = self._carc.get(code)
        if row is None or not _in_window(row, on):
            raise UnknownCode(f"CARC {code} is not valid on {on}")
        return row

    def rarc(self, code: str, *, on: date) -> RarcInfo:
        row = self._rarc.get(code)
        if row is None or not _in_window(row, on):
            raise UnknownCode(f"RARC {code} is not valid on {on}")
        return row

    def payer(self, payer_id: str) -> PayerInfo:
        try:
            return self._payers[payer_id]
        except KeyError:
            raise UnknownCode(f"unknown payer_id {payer_id}") from None

    def payer_by_name(self, name: str) -> PayerInfo:
        try:
            return self._payer_names[_fold(name)]
        except KeyError:
            raise UnknownCode(f"unknown payer name {name!r}") from None

    def group_code(self, code: str, *, on: date) -> GroupCodeInfo:
        """Exact lookup (no case folding, no trimming): an unknown code is reported, never guessed."""
        row = self._group.get(code)
        if row is None or not _in_window(row, on):
            raise UnknownCode(f"group code {code} is not valid on {on}")
        return row

    def knows(self, table: str, code: str) -> bool:
        """Is code a row of the carc, rarc or group_codes table on ANY date (exact, no window).

        For when the remit date is unreadable: a code absent from every row is unknown whatever the date.
        """
        rows = {"carc": self._carc, "rarc": self._rarc, "group_codes": self._group}[table]
        return code in rows

    @property
    def group_codes_version(self) -> str:  # separate from `versions` on purpose (see versions below)
        return "none" if self._group_table is None else self._group_table.version

    @property
    def versions(self) -> dict[str, str]:  # unchanged: feeds MatchResult.table_versions (recorded explain requests)
        return {
            "carc": self._carc_table.version,
            "rarc": self._rarc_table.version,
            "payers": self._payer_table.version,
        }


def load_reference_data() -> ReferenceData:
    base = resources.files("remitwatch") / "refdata"

    def read(name: str) -> dict:
        return json.loads((base / name).read_text(encoding="utf-8"))

    return ReferenceData(
        carc=CarcTable.model_validate(read("carc.json")),
        rarc=RarcTable.model_validate(read("rarc.json")),
        payers=PayerTable.model_validate(read("payers.json")),
        group_codes=GroupCodeTable.model_validate(read("group_codes.json")),
    )
