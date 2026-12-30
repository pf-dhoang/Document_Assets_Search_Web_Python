"""Check BOM subassemblies, routing documents and Limble equipment directly from EDWH, MX Global and OEE."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import ExitStack, closing
import csv
from dataclasses import dataclass, field
from datetime import datetime
import json
from pathlib import Path
import re
import sys
import tempfile


BOM = "ADMIN.B50_PRODUCT_FACILITY_BOM_EXPLOSION"
ENV_FILE = Path(__file__).resolve().with_name(".env")
FACILITY = "COALESCE(NULLIF(UPPER(TRIM(r.faci)), ''), NULLIF(UPPER(TRIM(r.source_facility)), ''))"
ACTIVE_STATUS = "COALESCE(TRIM(r.prd_sts), '') NOT IN ('10', '90')"
DOCUMENT_EXCLUSIONS = (
    "01-", "03-", "04-", "08-", "10-", "258-", "58-", "208-",
    "60-", "CSD-", "CSO-", "DOCT-", "EXX-", "PX-",
)
EQUIPMENT_PREFIXES = ("955-", "940-", "923-", "465-", "65-", "15-", "VNT-", "HUT-", "942-", "DP")
LOCATION_NAMES = {
    "BT1": "BINTAN BT",
    "CZ2": "TRUTNOV CZ",
    "H": "VESZPREM HU",
    "MA1": "MANNHEIM MA",
    "MF1": "SINGAPORE SG1",
    "SG1": "SINGAPORE SG1",
    "VN1": "VIETNAM VN",
}
MAX_LEVEL = 5  # First lookup plus four additional levels.
FETCH_SIZE = 400
PAIR_BATCH = 100


def clean(value):
    return str(value).strip().upper() if value is not None else ""


def batches(items, size=PAIR_BATCH):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def load_settings(env_file):
    from dotenv import dotenv_values

    if not env_file.is_file():
        raise ValueError(f"Missing connection file: {env_file}")
    config = dotenv_values(env_file, encoding="utf-8-sig", interpolate=False)
    for prefix in ("ALS_DB", "MX_GLOBAL_DB", "OEE_SMF_DB"):
        database = "SERVICE_NAME" if prefix == "ALS_DB" else "NAME"
        for suffix in ("HOST", "PORT", "USER", "PASSWORD", database):
            key = f"{prefix}_{suffix}"
            if not config.get(key):
                raise ValueError(f"Missing {key} in {env_file.name}.")
        port = config[f"{prefix}_PORT"]
        if not port.isdecimal() or not 1 <= int(port) <= 65535:
            raise ValueError(f"Invalid {prefix}_PORT in {env_file.name}.")
    schema = config.get("MX_ROUTING_SCHEMA", "routing")
    if not schema or not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", schema):
        raise ValueError("Invalid MX_ROUTING_SCHEMA.")
    return config, f"{schema}.routing_final"


def connect_edwh(config):
    import oracledb

    try:
        params = oracledb.ConnectParams(
            host=config["ALS_DB_HOST"], port=int(config["ALS_DB_PORT"]),
            service_name=config["ALS_DB_SERVICE_NAME"], tcp_connect_timeout=15, retry_count=0,
        )
        connection = oracledb.connect(
            user=config["ALS_DB_USER"], password=config["ALS_DB_PASSWORD"], params=params,
        )
    except oracledb.Error as exc:
        code = getattr(exc.args[0], "full_code", type(exc).__name__)
        raise RuntimeError(f"EDWH connection failed ({code}). Check ALS_DB settings and network access.") from None
    try:
        connection.call_timeout = 120000
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
    except Exception:
        connection.close()
        raise
    return connection


def connect_postgres(config, prefix):
    import psycopg2

    try:
        connection = psycopg2.connect(
            host=config[f"{prefix}_HOST"], port=int(config[f"{prefix}_PORT"]),
            dbname=config[f"{prefix}_NAME"], user=config[f"{prefix}_USER"],
            password=config[f"{prefix}_PASSWORD"], connect_timeout=15,
            application_name="check_part_usage",
            options="-c statement_timeout=120000 -c lock_timeout=10000",
        )
    except psycopg2.Error as exc:
        code = exc.pgcode or type(exc).__name__
        raise RuntimeError(f"{prefix} connection failed ({code}). Check .env and network access.") from None
    try:
        connection.set_session(readonly=True, isolation_level="REPEATABLE READ", autocommit=False)
    except Exception:
        connection.close()
        raise
    return connection


def rows(connection, statement, binds=None):
    with connection.cursor() as cursor:
        cursor.arraysize = FETCH_SIZE
        if binds is None:
            cursor.execute(statement)
        else:
            cursor.execute(statement, binds)
        columns = [column[0].lower() for column in cursor.description]
        while batch := cursor.fetchmany(FETCH_SIZE):
            for record in batch:
                yield dict(zip(columns, record))


def oracle_parts(parts):
    binds = {f"p{i}": part for i, part in enumerate(parts)}
    return ", ".join(f":{name}" for name in binds), binds


def edwh_facilities(edwh, parts):
    locations = defaultdict(set)
    for batch in batches(parts):
        placeholders, binds = oracle_parts(batch)
        sql = f"""
            SELECT DISTINCT B50ROOT_PRODUCT_NUMBER AS part, B50ROOT_FACILITY AS facility
            FROM {BOM}
            WHERE B50ROOT_PRODUCT_NUMBER IN ({placeholders}) AND B50ROOT_FACILITY IS NOT NULL
            ORDER BY 1, 2
        """
        for row in rows(edwh, sql, binds):
            locations[clean(row["part"])].add(clean(row["facility"]))
    return locations


class BomIndex:
    def __init__(self, edwh):
        self.edwh = edwh
        self.loaded = set()
        self.children = defaultdict(set)

    def load(self, parts):
        for batch in batches(sorted(set(parts) - self.loaded)):
            placeholders, binds = oracle_parts(batch)
            sql = f"""
                SELECT DISTINCT B50ROOT_PRODUCT_NUMBER AS root_part, B50ROOT_FACILITY AS root_facility,
                       B50ITEM_NUMBER AS item, B50ITEM_MANUFACTURING_FACILITY AS manufacturing_facility,
                       B50ITEM_EXPLOSION_FULL_PATH AS item_path, B50ITEM_LEVEL AS item_level
                FROM {BOM}
                WHERE B50ROOT_PRODUCT_NUMBER IN ({placeholders})
                  AND UPPER(TRIM(B50HAS_BOM)) = 'YES'
                  AND B50ITEM_LEVEL BETWEEN 1 AND {MAX_LEVEL}
                  AND B50ITEM_NUMBER IS NOT NULL AND B50ROOT_FACILITY IS NOT NULL
                ORDER BY 1, 2, 5, 3, 4, 6
            """
            for row in rows(self.edwh, sql, binds):
                root, facility, item = (clean(row[k]) for k in ("root_part", "root_facility", "item"))
                manufacturing = clean(row["manufacturing_facility"])
                path = "/".join(clean(segment) for segment in str(row["item_path"] or "").strip("/").split("/"))
                before, _, _ = path.rpartition("/")
                if int(row["item_level"]) == 1:
                    before = root
                    if not path or "/" not in path:
                        path = f"{root}/{item}"
                if before:
                    self.children[root, facility, before].add((item, manufacturing, path))
            self.loaded.update(batch)


@dataclass
class Node:
    root_part: str
    root_facility: str
    lineage: tuple[tuple[str, str], ...]
    status: str = ""
    references: set[tuple[str, str, str]] = field(default_factory=set)
    bom_manufacturing_facility: str = ""

    @property
    def level(self):
        return len(self.lineage) - 1

    @property
    def part(self):
        return self.lineage[-1][0]

    @property
    def facility(self):
        return self.lineage[-1][1]


def routing_facilities(mx, parts, routing):
    found = defaultdict(set)
    for batch in batches(parts):
        sql = f"""
            SELECT DISTINCT TRIM(r.product) AS part, {FACILITY} AS facility
            FROM {routing} AS r
            JOIN jsonb_array_elements_text(%(parts)s::jsonb) AS requested(part) ON TRIM(r.product) = requested.part
            WHERE {ACTIVE_STATUS} AND {FACILITY} IS NOT NULL
            ORDER BY 1, 2
        """
        for row in rows(mx, sql, {"parts": json.dumps(batch)}):
            found[clean(row["part"])].add(clean(row["facility"]))
    return found


def walk_bom(edwh, mx, parts, facilities, routing):
    edwh_roots = edwh_facilities(edwh, parts)
    mx_roots = routing_facilities(mx, [part for part in parts if not edwh_roots[part]], routing)
    index = BomIndex(edwh)
    nodes = []
    frontier = []
    for part in parts:
        found = edwh_roots[part] or mx_roots[part]
        allowed = found & facilities if facilities else found
        if not allowed:
            nodes.append(Node(part, "", ((part, ""),), "no_bom_or_routing_for_requested_facility"))
        for facility in sorted(allowed):
            node = Node(part, facility, ((part, facility),))
            nodes.append(node)
            if facility in edwh_roots[part]:
                frontier.append(node)
            else:
                node.status = "routing_only"

    for _ in range(MAX_LEVEL):
        if not frontier:
            break
        index.load([node.part for node in frontier])
        following = []
        for parent in frontier:
            candidates = defaultdict(set)
            reported_facilities = {}
            for root, root_facility, parent_path in parent.references | {(parent.part, parent.facility, parent.part)}:
                for item, manufacturing, path in index.children[root, root_facility, parent_path]:
                    coordinate = (item, manufacturing or parent.facility)
                    candidates[coordinate].add((root, root_facility, path))
                    if manufacturing:
                        reported_facilities[coordinate] = manufacturing
            if candidates:
                parent.status = "has_subassemblies"
            else:
                parent.status = "lowest_subassembly" if parent.level else "no_subassemblies"
            for (item, site), references in sorted(candidates.items()):
                lineage = parent.lineage + ((item, site),)
                child = Node(parent.root_part, parent.root_facility, lineage, references=references,
                             bom_manufacturing_facility=reported_facilities.get((item, site), ""))
                nodes.append(child)
                if (item, site) in parent.lineage:
                    child.status = "cycle"
                elif child.level == MAX_LEVEL:
                    child.status = "depth_limit"
                else:
                    following.append(child)
        frontier = following
    return sorted(nodes, key=lambda node: (node.root_part, node.root_facility, node.lineage))


def classify(doc_id):
    if doc_id.startswith(EQUIPMENT_PREFIXES):
        return "equipment"
    if doc_id.startswith(DOCUMENT_EXCLUSIONS) or re.match(r"^E[0-9]{2}-", doc_id):
        return None
    return "document" if doc_id else None


def routing_references(mx, nodes, routing):
    pairs = sorted({(node.part, node.facility) for node in nodes if node.facility})
    found = defaultdict(set)
    for batch in batches(pairs):
        requested = [{"part": part, "facility": facility} for part, facility in batch]
        sql = f"""
            WITH wanted AS (
                SELECT part, facility FROM jsonb_to_recordset(%(pairs)s::jsonb)
                  AS p(part text, facility text)
            )
            SELECT DISTINCT w.part, w.facility, UPPER(TRIM(r.docs_id)) AS doc_id
            FROM wanted AS w
            JOIN {routing} AS r ON TRIM(r.product) = w.part AND {FACILITY} = w.facility
            WHERE {ACTIVE_STATUS} AND NULLIF(TRIM(r.docs_id), '') IS NOT NULL
            ORDER BY 1, 2, 3
        """
        for row in rows(mx, sql, {"pairs": json.dumps(requested)}):
            doc_id = clean(row["doc_id"])
            if kind := classify(doc_id):
                found[row["part"], row["facility"]].add((kind, doc_id))
    return found


def usage_counts(mx, references, inputs, routing):
    pairs = sorted({(doc_id, site) for (_, site), refs in references.items() for _, doc_id in refs})
    counts = {}
    for batch in batches(pairs):
        requested = [{"doc_id": doc_id, "facility": site} for doc_id, site in batch]
        sql = f"""
            WITH wanted AS (
                SELECT doc_id, facility FROM jsonb_to_recordset(%(pairs)s::jsonb)
                  AS p(doc_id text, facility text)
            ),
            input_parts AS (SELECT jsonb_array_elements_text(%(inputs)s::jsonb) AS part)
            SELECT w.doc_id, w.facility, COUNT(DISTINCT TRIM(r.product)) AS active_parts,
                   COUNT(DISTINCT TRIM(r.product)) FILTER (
                       WHERE TRIM(r.product) NOT IN (SELECT part FROM input_parts)
                   ) AS outside_inputs
            FROM wanted AS w
            JOIN {routing} AS r ON UPPER(TRIM(r.docs_id)) = w.doc_id AND {FACILITY} = w.facility
            WHERE {ACTIVE_STATUS} AND NULLIF(TRIM(r.product), '') IS NOT NULL
            GROUP BY w.doc_id, w.facility
            ORDER BY 1, 2
        """
        for row in rows(mx, sql, {"pairs": json.dumps(requested), "inputs": json.dumps(inputs)}):
            counts[row["doc_id"], row["facility"]] = (int(row["active_parts"]), int(row["outside_inputs"]))
    return counts


def limble_asset_code(doc_id):
    # Preserve leading zeros in the routing suffix, e.g. HUT-00485 becomes T00485.
    return "T" + doc_id[4:] if doc_id.startswith("HUT-") else doc_id


def limble_assets(oee, references, overrides):
    pairs = {(doc_id, site) for (_, site), refs in references.items() for kind, doc_id in refs if kind == "equipment"}
    if not pairs:
        return {}, {}
    locations = {
        int(row["location_id"]): str(row["name"] or "")
        for row in rows(oee, """
            SELECT DISTINCT ON (location_id) location_id, name
            FROM bronze.raw_sfm_cmms_location
            WHERE location_id IS NOT NULL
            ORDER BY location_id, snapshot_at DESC NULLS LAST, name
        """)
    }
    by_name = defaultdict(set)
    for location_id, name in locations.items():
        by_name[clean(name)].add(location_id)
    site_ids = {
        site: overrides.get(site, by_name.get(LOCATION_NAMES.get(site), set()))
        for _, site in pairs
    }
    for site, requested in overrides.items():
        unknown = requested - locations.keys()
        if unknown:
            raise ValueError(f"Unknown Limble location ID for {site}: {sorted(unknown)}")

    # An asset can have the routing ID as its name or as the base of an instance such as -001.
    wanted = sorted({
        (doc_id, limble_asset_code(doc_id), location_id)
        for doc_id, site in pairs
        for location_id in site_ids[site]
    })
    matches = defaultdict(set)
    for batch in batches(wanted):
        requested = [
            {"doc_id": doc_id, "asset_code": code, "location_id": location_id}
            for doc_id, code, location_id in batch
        ]
        sql = """
            WITH wanted AS (
                SELECT * FROM jsonb_to_recordset(%(assets)s::jsonb)
                  AS p(doc_id text, asset_code text, location_id bigint)
            )
            SELECT DISTINCT w.doc_id, w.location_id, a.asset_id, a.name AS asset_name,
                            f."Status" AS asset_status
            FROM wanted AS w JOIN bronze.raw_sfm_cmms_asset AS a ON a.location_id = w.location_id
            JOIN gold.dim_sfm_cmms_asset_fields AS f ON f.asset_id = a.asset_id
            WHERE f."Status" = 'Active' AND (
                UPPER(TRIM(a.name)) = w.asset_code
                OR UPPER(SPLIT_PART(TRIM(a.name), ' ', 1)) = w.asset_code
                OR REGEXP_REPLACE(UPPER(SPLIT_PART(TRIM(a.name), ' ', 1)), '-[0-9]{3,}$', '') = w.asset_code
            )
            ORDER BY 1, 2, 3, 4
        """
        for row in rows(oee, sql, {"assets": json.dumps(requested)}):
            location_id = int(row["location_id"])
            matches[row["doc_id"], location_id].add((
                int(row["asset_id"]), row["asset_name"], location_id, locations[location_id], row["asset_status"]
            ))
    asset_rows = {
        (doc_id, site): sorted({
            match for location_id in site_ids[site] for match in matches[doc_id, location_id]
        })
        for doc_id, site in pairs
    }
    results = {
        (doc_id, site): (
            "matched" if asset_rows[doc_id, site] else
            "facility_unmapped" if not site_ids[site] else
            "not_found"
        )
        for doc_id, site in pairs
    }
    return results, asset_rows


BASE_COLUMNS = (
    "input_part", "root_facility", "level", "parent_part", "parent_facility",
    "part", "manufacturing_facility", "bom_path", "facility_path",
)
USAGE_COLUMNS = (
    "doc_id", "facility_usage", "active_part_count",
    "other_active_parts_outside_input_count", "used_outside_input",
)
ASSET_COLUMNS = (
    "limble_status", "asset_count", "limble_asset_ids", "limble_asset_names",
    "limble_location_ids", "limble_location_names", "Status",
)


def report_rows(nodes, references, counts, asset_status, assets, inputs):
    reports = {"bom": [], "documents": [], "equipment": []}
    for node in nodes:
        parent_part, parent_site = node.lineage[-2] if node.level else ("", "")
        base = (node.root_part, node.root_facility, node.level, parent_part, parent_site, node.part,
                node.facility, "/".join(part for part, _ in node.lineage),
                "/".join(site for _, site in node.lineage))
        refs = sorted(references[node.part, node.facility])
        documents = sum(kind == "document" for kind, _ in refs)
        equipment = len(refs) - documents
        reports["bom"].append((*base, node.bom_manufacturing_facility, node.status, documents, equipment))
        for kind, doc_id in refs:
            pair = (doc_id, node.facility)
            active, outside = counts.get(pair, (0, 0))
            other_outside = max(0, outside - (node.part not in inputs))
            usage = "shared" if active > 1 else "unique" if active else "unknown"
            common = (*base, doc_id, usage, active, other_outside, other_outside > 0)
            if kind == "document":
                reports["documents"].append(common)
            else:
                mapped = assets.get(pair, [])
                if mapped:
                    *columns, statuses = zip(*mapped)
                    asset_cols = tuple(" | ".join(map(str, column)) for column in columns)
                    # All matches are Active. Use one value so Excel can filter on Status.
                    status = statuses[0]
                else:
                    asset_cols, status = ("",) * 4, ""
                reports["equipment"].append((*common, asset_status[pair], len(mapped), *asset_cols, status))
    return reports


SHEETS = {
    "bom": ("BOM", "174365", (*BASE_COLUMNS, "bom_manufacturing_facility", "bom_status",
                              "document_count", "equipment_count")),
    "documents": ("Documents", "11655F", (*BASE_COLUMNS, *USAGE_COLUMNS)),
    "equipment": ("Equipment", "48447A", (*BASE_COLUMNS, *USAGE_COLUMNS, *ASSET_COLUMNS)),
}


def save_reports(reports, destination):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    workbook.remove(workbook.active)
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_align = Alignment(vertical="center", wrap_text=True)
    band = PatternFill("solid", fgColor="EFF4F8")
    highlights = {
        "unique": PatternFill("solid", fgColor="D6E9FF"),
        "shared": PatternFill("solid", fgColor="E9E5FA"),
        "matched": PatternFill("solid", fgColor="D5F2E8"),
        "not_found": PatternFill("solid", fgColor="FFE8CC"),
        "facility_unmapped": PatternFill("solid", fgColor="FFD5D5"),
    }
    for name, (title, color, headers) in SHEETS.items():
        records = reports[name]
        if len(records) > 1048575:
            raise ValueError(f"{title} exceeds the Excel row limit. Run smaller batches of part numbers.")
        sheet = workbook.create_sheet(title)
        sheet.sheet_properties.tabColor = color
        sheet.sheet_view.showGridLines = False
        sheet.sheet_view.zoomScale = 90
        sheet.freeze_panes = "C2"
        sheet.append(headers)
        sheet.row_dimensions[1].height = 34
        header_fill = PatternFill("solid", fgColor=color)
        widths = [max(12, len(header) + 5) for header in headers]
        for cell in sheet[1]:
            cell.font = header_font
            cell.alignment = header_align
            cell.fill = header_fill

        for row_number, record in enumerate(records, start=2):
            for index, value in enumerate(record):
                cell = sheet.cell(row_number, index + 1)
                if isinstance(value, str):
                    if len(value) > 32767:
                        raise ValueError(f"{title} {cell.coordinate} exceeds the Excel text limit.")
                    # Keep part numbers, asset IDs and formula-like source strings as literal text.
                    cell.value = value
                    cell.data_type = "s"
                    cell.number_format = "@"
                    widths[index] = max(widths[index], min(56, len(value) + 3))
                else:
                    cell.value = value
                if headers[index] in ("facility_usage", "limble_status") and value in highlights:
                    cell.fill = highlights[value]
                elif row_number % 2 == 0:
                    cell.fill = band
        for index, width in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.auto_filter.ref = sheet.dimensions
        sheet.print_title_rows = "1:1"

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".part-usage-", dir=destination.parent) as workspace:
        ready = Path(workspace) / "report.xlsx"
        workbook.save(ready)
        if destination.exists():
            raise ValueError(f"Excel report already exists: {destination}")
        ready.rename(destination)


def read_part_lines():
    print("Enter part numbers or paste cells from Excel (Ctrl+V).")
    print("Separate codes with spaces, commas, tabs or new lines.")
    print("Press Enter on a blank line to run the report.", flush=True)
    lines = []
    for line in sys.stdin:
        if not line.strip():
            if lines:
                break
            continue
        lines.append(line.strip())
    return lines


def parse_parts(args):
    values = list(args.parts)
    if args.input:
        lines = args.input.read_text(encoding="utf-8-sig").splitlines()
        for row in csv.reader(lines):
            values.extend(row)
    headers = {"PART", "PART_NUMBER", "PART_NUMBERS", "PRODUCT", "PRODUCT_NUMBER"}
    parts = []
    for value in values:
        if "_".join(clean(value).split()) in headers:
            continue
        for part in re.split(r"[,;\s]+", value.strip()):
            part = clean(part)
            if part and part not in headers:
                parts.append(part)
    parts = list(dict.fromkeys(parts))
    if not parts:
        raise ValueError("Enter at least one part number or provide a list via --input.")
    if any(len(part) > 60 or "/" in part for part in parts):
        raise ValueError("Part numbers can have at most 60 characters and cannot include the BOM path separator '/'.")
    return parts


def parse_locations(values):
    overrides = defaultdict(set)
    for value in values:
        site, separator, location = value.partition("=")
        if not separator or not clean(site) or not location.isdecimal() or int(location) < 1:
            raise ValueError("--location must use FACILITY=LOCATION_ID.")
        overrides[clean(site)].add(int(location))
    return overrides


def run(parts, facilities, overrides, env_file):
    import oracledb
    import psycopg2

    config, routing = load_settings(env_file)
    try:
        with ExitStack() as stack:
            edwh = stack.enter_context(closing(connect_edwh(config)))
            mx = stack.enter_context(closing(connect_postgres(config, "MX_GLOBAL_DB")))
            print("Reading EDWH BOM and MX Global routing...", flush=True)
            nodes = walk_bom(edwh, mx, parts, facilities, routing)
            refs = routing_references(mx, nodes, routing)
            counts = usage_counts(mx, refs, parts, routing)
            print("Checking active Limble assets in OEE...", flush=True)
            oee = stack.enter_context(closing(connect_postgres(config, "OEE_SMF_DB")))
            status, assets = limble_assets(oee, refs, overrides)
    except oracledb.Error as exc:
        code = getattr(exc.args[0], "full_code", type(exc).__name__)
        raise RuntimeError(f"EDWH query failed ({code}).") from None
    except psycopg2.Error as exc:
        detail = exc.diag.message_primary or type(exc).__name__
        raise RuntimeError(f"PostgreSQL query failed: {detail}") from None
    return report_rows(nodes, refs, counts, status, assets, set(parts))


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Example: python3 check_part_usage.py 225917 006722 --facility VN1. "
        "With no arguments, paste Excel rows and press Enter on a blank line to finish."
    ))
    parser.add_argument("parts", nargs="*", help="Part numbers separated by spaces or commas.")
    parser.add_argument("--input", type=Path, help="Text or one-column CSV list of part numbers.")
    parser.add_argument("--facility", action="append", default=[], help="Limit root facilities (repeatable).")
    parser.add_argument("--location", action="append", default=[], help="Override Limble location with FACILITY=LOCATION_ID (repeatable).")
    parser.add_argument("--output-dir", type=Path, help="Folder for the timestamped Excel workbook (default: current directory).")
    parser.add_argument("--env", type=Path, default=ENV_FILE, help="Connection file. Defaults to .env beside the script.")
    args = parser.parse_args()

    try:
        if not args.parts and not args.input:
            args.parts = read_part_lines()
        parts = parse_parts(args)
        print(f"Distinct part numbers: {len(parts)}", flush=True)
        overrides = parse_locations(args.location)
        facilities = {clean(value) for value in args.facility}
        output_dir = (args.output_dir or Path.cwd()).resolve()
        destination = output_dir / f"part_usage_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
        if destination.exists():
            raise ValueError(f"Excel report already exists: {destination}")
        reports = run(parts, facilities, overrides, args.env)
        save_reports(reports, destination)
    except ImportError as exc:
        print(f"Missing dependency ({exc.name}). Install oracledb, psycopg2-binary, python-dotenv and openpyxl.", file=sys.stderr)
        return 1
    except (ValueError, RuntimeError, OSError, EOFError) as exc:
        print(f"Part check failed: {exc}", file=sys.stderr)
        return 1
    print(f"Excel report: {destination}")
    for name, rows in reports.items():
        print(f"{SHEETS[name][0]}: {len(rows)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
