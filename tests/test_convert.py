from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest

from dkb_to_actual.convert import DateField, Options, to_entries
from dkb_to_actual.reader import parse_text, read_file
from tests.conftest import FIXTURES

if TYPE_CHECKING:
    from pathlib import Path


def test_defaults(giro_csv: Path) -> None:
    entries = to_entries(read_file(giro_csv))
    assert len(entries) == 8  # pending skipped
    assert [e.date for e in entries] == sorted(e.date for e in entries)
    by_payee = {e.payee: e for e in entries}
    assert by_payee["Example Store GmbH"].notes == "PayPal purchase, reference 1000000000001"
    # PayPal without a merchant keeps the PayPal payee
    assert "PayPal Europe S.a.r.l. et Cie S.C.A" in by_payee


def test_ids_are_unique_and_stable(giro_csv: Path) -> None:
    first = to_entries(read_file(giro_csv))
    second = to_entries(read_file(giro_csv))
    assert [e.id for e in first] == [e.id for e in second]
    assert len({e.id for e in first}) == len(first)  # identical bakery rows differ
    assert all(len(e.id) == 32 for e in first)


def test_ids_do_not_depend_on_filters(giro_csv: Path) -> None:
    st = read_file(giro_csv)
    all_ids = {e.id for e in to_entries(st, Options(include_pending=True))}
    filtered = to_entries(st, Options(since=dt.date(2026, 11, 9)))
    assert len(filtered) == 4
    assert {e.id for e in filtered} <= all_ids


def test_include_pending_and_since(giro_csv: Path) -> None:
    st = read_file(giro_csv)
    entries = to_entries(st, Options(include_pending=True, since=dt.date(2026, 11, 10)))
    assert {e.date for e in entries} == {dt.date(2026, 11, 10), dt.date(2026, 11, 11)}
    assert len(entries) == 3


def test_value_date(giro_csv: Path) -> None:
    entries = to_entries(read_file(giro_csv), Options(date_field=DateField.VALUE))
    depot = next(e for e in entries if e.amount == Decimal("-1000"))
    assert depot.date == dt.date(2026, 11, 4)


def test_no_payee_cleanup(giro_csv: Path) -> None:
    entries = to_entries(read_file(giro_csv), Options(payee_cleanup=False))
    paypal = [e for e in entries if e.payee.startswith("PayPal")]
    assert len(paypal) == 2
    assert all("PP.5621.PP" in e.notes for e in paypal)


# Ids are stored in Actual as imported_id. Changing how they are derived would make
# Actual import every transaction of an overlapping export again, so pin known values.
GOLDEN_IDS = {
    "giro.csv": {
        "85dacbf9e7d07664da023b9ec9181a9c",  # salary, booked
        "6a31091742bb7be629dc5c643b7ef12d",  # first of two identical bakery rows
        "90cbc8b28512329b2e2e3d40c4e002af",  # second identical bakery row
        "5bc993815101d867110dd26328272266",  # pending
    },
    "credit.csv": {"cf9fec33f2734d9942a803b0a3ee96fc", "17fbf8d5cc6d0b0fea96ca0e899fdd04"},
    "credit_legacy.csv": {"e2de6f37a32b5c9f409fd3ad9245a70c", "f8bea605652baebe51c48260841fa9b8"},
}


@pytest.mark.parametrize("name", sorted(GOLDEN_IDS))
def test_ids_match_golden_values(name: str) -> None:
    entries = to_entries(read_file(FIXTURES / name), Options(include_pending=True))
    assert GOLDEN_IDS[name] <= {e.id for e in entries}


def test_pending_transaction_gets_new_id_when_booked(giro_csv: Path) -> None:
    """Documented limitation: status and value date are part of the id material."""
    text = giro_csv.read_text(encoding="utf-8-sig")
    booked = text.replace('"11.11.26";"11.11.26";"Vorgemerkt"', '"11.11.26";"11.11.26";"Gebucht"')
    assert booked != text
    pending_ids = {e.id for e in to_entries(parse_text(text), Options(include_pending=True))}
    booked_ids = {e.id for e in to_entries(parse_text(booked))}
    assert "5bc993815101d867110dd26328272266" in pending_ids
    assert "5bc993815101d867110dd26328272266" not in booked_ids
    assert len(booked_ids - pending_ids) == 1
