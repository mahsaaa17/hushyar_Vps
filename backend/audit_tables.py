from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as ET

FOLDER = Path("/opt/hooshyar/data/interviews")
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
NS = {"w": W[1:-1]}

def cell_text(tc):
    return "".join(x.text or "" for x in tc.findall(".//w:t", NS)).strip()

def merge_status(tc):
    pr = tc.find("./w:tcPr", NS)
    if pr is None:
        return "-"
    vm = pr.find("./w:vMerge", NS)
    if vm is None:
        return "-"
    return vm.get(W + "val", "continue")

for path in sorted(FOLDER.glob("*.docx")):
    print("\n" + "=" * 80)
    print("FILE:", path.name)

    with ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))

    body = root.find("./w:body", NS)
    tables = body.findall("./w:tbl", NS)

    candidates = []
    for ti, table in enumerate(tables, 1):
        rows = table.findall("./w:tr", NS)
        if not rows:
            continue
        headers = [cell_text(c) for c in rows[0].findall("./w:tc", NS)]
        if headers == ["متن مصاحبه", "مفاهیم معنادار", "کد"]:
            candidates.append((ti, table, rows))

    if len(candidates) != 1:
        print("MAIN TABLE CANDIDATES:", len(candidates))
        continue

    ti, table, rows = candidates[0]
    print("MAIN TABLE:", ti, "| TOTAL ROWS:", len(rows))
    print("DATA ROWS:", len(rows) - 1)

    counts = [0, 0, 0]
    merges = [{}, {}, {}]
    empty = []
    partial = []

    for rn, row in enumerate(rows[1:], 2):
        cells = row.findall("./w:tc", NS)
        values = [cell_text(c) for c in cells]

        if len(values) != 3:
            partial.append((rn, "COLUMN_COUNT", len(values), values))
            continue

        for i, value in enumerate(values):
            if value:
                counts[i] += 1
            status = merge_status(cells[i])
            if status != "-":
                merges[i][status] = merges[i].get(status, 0) + 1

        if not any(values):
            empty.append(rn)
        elif not all(values):
            partial.append((rn, "EMPTY_CELL", values))

    print("NONEMPTY CELLS:", counts)
    print("VMERGE BY COLUMN:", merges)
    print("FULLY EMPTY ROWS:", empty)
    print("PARTIAL / STRUCTURAL ANOMALIES:", partial[:15])
    if len(partial) > 15:
        print("MORE ANOMALIES:", len(partial) - 15)

print("\nAUDIT FINISHED")
