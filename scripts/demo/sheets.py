"""Small local implementation of the gspread operations used by app.gsheet."""

import csv
from pathlib import Path

import gspread
from google.oauth2.credentials import Credentials
from sqlalchemy import JSON, Column, Integer, String

from app.database import GoogleSheetsConnection, db
from app.services.google_credentials import GoogleConnectionRequiredError

SHEET_ID = "langtut-local-portuguese"


class Worksheet(db.Model):
    __tablename__ = "demo_worksheets"
    id = Column(Integer, primary_key=True)
    title = Column(String, unique=True, nullable=False)
    rows = Column(JSON, nullable=False)

    def get_all_values(self) -> list[list[str]]:
        return self.rows

    def batch_update(self, updates: list[dict]) -> dict[str, int]:
        rows = [row.copy() for row in self.rows]
        for update in updates:
            cell = update["range"]
            column = "GHIJ".index(cell[0]) + 6
            rows[int(cell[1:]) - 1][column] = str(update["values"][0][0])
        self.rows = rows
        db.session.commit()
        return {"totalUpdatedCells": len(updates)}


class Spreadsheet:
    title = "Português · Demo"

    def worksheets(self) -> list[Worksheet]:
        return Worksheet.query.order_by(Worksheet.id).all()

    def worksheet(self, name: str) -> Worksheet:
        sheet = Worksheet.query.filter_by(title=name).first()
        if sheet is None:
            raise gspread.WorksheetNotFound(name)
        return sheet


def seed_worksheets() -> None:
    if Worksheet.query.first():
        return
    with Path(__file__).with_name("cards.csv").open(encoding="utf-8", newline="") as source:
        reader = csv.reader(source)
        header = next(reader)[1:]
        tabs: dict[str, list[list[str]]] = {}
        for title, *row in reader:
            tabs.setdefault(title, [header]).append(row)
    db.session.add_all(Worksheet(title=title, rows=rows) for title, rows in tabs.items())
    db.session.commit()


def credentials(user_id: int, *, force_refresh: bool = False) -> Credentials:
    if db.session.get(GoogleSheetsConnection, user_id) is None:
        raise GoogleConnectionRequiredError()
    return Credentials(token="demo")


def open_spreadsheet(credentials: Credentials, spreadsheet_id: str) -> Spreadsheet:
    if spreadsheet_id != SHEET_ID:
        raise gspread.SpreadsheetNotFound(None)
    return Spreadsheet()
