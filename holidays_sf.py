"""Read SFMTA's dated holiday enforcement table alongside recurring schedules."""

import json
import tempfile
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

import requests

URL = "https://www.sfmta.com/getting-around/drive-park/holiday-enforcement-schedule"
FILE = Path(__file__).resolve().parent / "data" / "holidays.json"


class HolidayTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = {}
        self.row = []
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        if tag in ("td", "th"):
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        if (
            tag == "tr"
            and len(self.row) == 5
            and self.row[2] in {"Enforced", "Not Enforced"}
        ):
            day, name, meters, night, other = self.row
            self.rows[datetime.strptime(day, "%m/%d/%Y").date().isoformat()] = {
                "name": name,
                "meters": meters,
                "night": night,
                "other": other,
            }


def refresh():
    response = requests.get(URL, timeout=30)
    response.raise_for_status()
    parser = HolidayTable()
    parser.feed(response.text)
    if not parser.rows:
        raise ValueError("The SFMTA holiday schedule table could not be read")
    FILE.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=FILE.parent, delete=False) as out:
        json.dump(parser.rows, out)
    Path(out.name).replace(FILE)


def read():
    return json.loads(FILE.read_text()) if FILE.exists() else {}


if __name__ == "__main__":
    refresh()
