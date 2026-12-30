# Check Part Usage — BOM, documents, and equipment

Enter one or more part numbers to trace each product's bill of materials (BOM) by facility. The Excel report lists the documents and equipment used by each product and its subassemblies, shows which IDs other parts share, and identifies equipment with matching assets in Limble.

**To find the lowest subassemblies, filter the BOM sheet by `bom_status = lowest_subassembly`. Review `depth_limit` rows separately.** The script records each level 5 part and stops before checking its children. To continue a branch, run the report again using that row's `part` as the input and `manufacturing_facility` as the facility.

## 1. Run the report on Windows

1. Open `D:\Global\Codex\MX_Global_Database` and double-click [check_part_usage.bat](check_part_usage.bat).
2. Type the part numbers or copy a column from Excel and paste it with **Ctrl+V**. You can mix spaces, commas, semicolons, tabs, and line breaks.
3. **Press Enter on a blank line** to start the report. The first blank line after the first part number ends the list, so remove empty rows before pasting from Excel.
4. Check the `Distinct part numbers` count, then open `part_usage_YYYYMMDD_HHMMSS.xlsx` in the same folder as the batch file.

The following input contains three distinct part numbers.

```text
225917, 006722
234618
225917
```

The script trims surrounding whitespace, converts part numbers to uppercase, removes duplicates, and preserves leading zeros. If Excel has already converted `006722` to `6722`, check the original value before pasting. Each part number can contain up to 60 characters. The script reserves `/` for separating BOM levels.

### Run from Command Prompt

Open Command Prompt in the folder containing the batch file. Each line below runs a separate report.

```bat
check_part_usage.bat 225917 006722
check_part_usage.bat --input parts.csv --facility VN1 --facility MA1
check_part_usage.bat 70140768 --facility H
check_part_usage.bat 225917 --location VN1=73013 --output-dir "D:\Reports\Part Usage"
```

| Option | How to use it |
|---|---|
| `--input` | Read a UTF-8 TXT or CSV file with one part number per line. The `Part Number` header is optional. The script combines file and command-line inputs and removes duplicates. |
| `--facility` | Filter by **root facility**. Repeat the option to include multiple facilities. The report still includes subassemblies made at other facilities. |
| `--location` | Specify a Limble location using `FACILITY=LOCATION_ID`. This overrides the default mapping for that facility for the current run. Repeat the option to specify multiple locations. |
| `--output-dir` | Choose where to save the workbook. The batch file resolves relative paths from its own folder. |
| `--env` | Choose a connection settings file. The default is `.env` in the same folder as [check_part_usage.py](check_part_usage.py). |

## 2. Find answers in the Excel workbook

| What to find | Sheet | Filters and columns |
|---|---|---|
| The main product | All three | Select the desired `input_part` and set `level = 0`. |
| All subassemblies for one root facility | BOM | Filter by `root_facility` and `level > 0`, then follow `bom_path`. |
| The lowest subassemblies found in the available data | BOM | `bom_status = lowest_subassembly` |
| Branches that stopped at the depth limit or a repeated part | BOM | `bom_status = depth_limit` or `cycle` |
| Documents used by only one part at a facility | Documents | `facility_usage = unique` |
| Equipment also used by parts outside the input list | Equipment | `used_outside_input = TRUE` |
| Equipment with an active Limble asset | Equipment | Filter by `Status = Active` and check `limble_asset_names`. |

Each BOM row represents one position along a BOM path. Each Documents or Equipment row represents one `doc_id` at that position. A subassembly can appear on several branches or under multiple root products. To count distinct document or equipment IDs by facility, filter the relevant sheet first, then count each `manufacturing_facility` and `doc_id` pair once.

## 3. How the script follows the BOM

The script reads the Oracle table `ADMIN.B50_PRODUCT_FACILITY_BOM_EXPLOSION` in EDWH.

1. **Find the root facilities.** The script matches each input against `B50ROOT_PRODUCT_NUMBER` and collects the corresponding `B50ROOT_FACILITY` values. If EDWH returns no facilities for that part, the script looks for facilities in the eligible routing records described in section 4. It then applies `--facility`.
2. **Select subassemblies.** For each root product and facility, the script selects rows where `UPPER(TRIM(B50HAS_BOM)) = 'YES'` and reads the child part number from `B50ITEM_NUMBER`. It skips raw materials and components marked `B50HAS_BOM = No`.
3. **Follow each branch.** The script uses `B50ITEM_EXPLOSION_FULL_PATH` and `B50ITEM_LEVEL` to identify the branch. At each step, it combines children already listed in the original BOM with those found by looking up the subassembly as a new root at its manufacturing facility. Under the same parent, it keeps each child part and facility pair once.
4. **Choose the manufacturing facility.** The script uses `B50ITEM_MANUFACTURING_FACILITY` for the next BOM lookup and the routing search. If the field is blank, the child inherits its parent's facility.
5. **Apply the depth limit.** The root product is level 0. The first lookup finds level 1. Up to four more lookups reach levels 2, 3, 4, and 5. The Python constant `MAX_LEVEL = 5` sets the limit for each branch.

### What `bom_status` means

| Status | Meaning |
|---|---|
| `has_subassemblies` | The script found at least one qualifying child. Follow `bom_path` to see the next level. |
| `no_subassemblies` | EDWH lists the root product at this facility, but the script found no qualifying subassemblies. The BOM may still contain individual components. |
| `lowest_subassembly` | The script checked this subassembly for children and found no deeper qualifying subassemblies in the available data. |
| `depth_limit` | The branch reached level 5. The script still looks up documents and equipment for this part. Level 6 remains unchecked, so the branch may continue. |
| `cycle` | The same `part` and `manufacturing_facility` pair appeared earlier on this path. The script keeps the repeated row and stops this branch to avoid a loop. |
| `routing_only` | EDWH returned no facilities for the root part. The script found a facility in routing and looked up documents and equipment at level 0. |
| `no_bom_or_routing_for_requested_facility` | No root facility remained after facility selection and filtering. Check the part number and any leading zeros, then try running without `--facility`. |

### Two sample branches for `225917` at `VN1`

These rows come from a sample run on 25 December 2026. Results may change as the source data changes.

| `bom_path` | `level` | `manufacturing_facility` | `bom_status` |
|---|---:|---|---|
| `225917/234618/810546/253012` | 3 | H | `lowest_subassembly` |
| `225917/234618/810627/811008/70140768` | 4 | H | `lowest_subassembly` |

The two branches end at different levels. The script found no qualifying children for `253012` at level 3 or `70140768` at level 4. The extra lookup checked for level 5 children under `70140768`, so the report marks it as `lowest_subassembly`. It has three documents and three equipment IDs.

### Continue a branch beyond level 5

For a row marked `depth_limit`, run `check_part_usage.bat <part> --facility <manufacturing_facility>`, replacing both placeholders (including the angle brackets) with the values from that row. The level 5 part becomes the new root at level 0. Its immediate children appear at level 1, which corresponds to level 6 in the original tree. **The new run has a different input list.** Use the original report to assess `used_outside_input` for the original list.

### BOM columns

| Column | Meaning |
|---|---|
| `input_part`, `root_facility` | The part number you entered and the facility where the branch starts. |
| `level`, `part` | The depth and part number of the current row. |
| `parent_part`, `parent_facility` | The immediate parent's part number and facility. Both fields are blank at level 0. |
| `manufacturing_facility` | The facility the script uses for routing and Limble lookups on this row. |
| `bom_manufacturing_facility` | The manufacturing facility EDWH lists for this subassembly. This column appears only on the BOM sheet. It is blank at level 0 and when the child inherits the parent's facility. |
| `bom_path`, `facility_path` | Part numbers and facilities in matching order from the root to the current row. For example, `225917/234618/810546/253012` follows `VN1/VN1/H/H`. |
| `document_count`, `equipment_count` | Distinct document and equipment IDs for this `part` at this facility. Each child has its own counts. |

## 4. How MX Global routing classifies documents and equipment

For both root products and subassemblies, the script matches `part` against `TRIM(product)` in `routing.routing_final`. It takes the facility from `faci` and falls back to `source_facility` when `faci` is blank. Both the part number and the facility must match.

The script trims `prd_sts` and excludes rows with status `10` or `90`. All other statuses, including blanks and NULL values, count toward both the ID lookup and the usage counts.

The script trims `docs_id`, converts it to uppercase, and writes it to `doc_id`. It skips empty IDs and applies the following rules in order.

| Classification | Prefixes or rule |
|---|---|
| Equipment | `955-`, `940-`, `923-`, `465-`, `65-`, `15-`, `VNT-`, `HUT-`, `942-`, `DP` |
| Excluded from the report | `01-`, `03-`, `04-`, `08-`, `10-`, `258-`, `58-`, `208-`, `60-`, `CSD-`, `CSO-`, `DOCT-`, `PX-`, `EXX-`, or `E` followed by two digits and a hyphen, such as `E33-` |
| Documents | All remaining IDs. |

### How to interpret `unique`, `shared`, and `used_outside_input`

For each `doc_id` and facility, the script counts distinct `product` values across **all eligible routing records at that facility**. A part counts once even if several operations use the same ID.

| Column | Calculation |
|---|---|
| `active_part_count` | Number of distinct parts using the ID, including the current part. |
| `facility_usage` | `unique` for exactly one part, `shared` for two or more parts, and `unknown` for a zero or missing count. |
| `other_active_parts_outside_input_count` | Number of parts using the ID after excluding the current part and every part in the original input list. |
| `used_outside_input` | `TRUE` when `other_active_parts_outside_input_count` is greater than zero. |

Suppose you enter `A` and `B`. If only those two parts use the same ID at a facility, the report shows `shared`, `active_part_count = 2`, `other_active_parts_outside_input_count = 0`, and `used_outside_input = FALSE`. If `C` also uses it there, the outside count rises to 1 and the flag changes to `TRUE`. A subassembly discovered during the BOM search belongs to the input list only if you explicitly entered its part number.

## 5. How the script matches equipment to active Limble assets through OEE

For each `location_id` in `bronze.raw_sfm_cmms_location`, the script uses the location name from the latest `snapshot_at`. It then searches `bronze.raw_sfm_cmms_asset` for assets at that `location_id`.

The script joins each asset to `gold.dim_sfm_cmms_asset_fields` on `asset_id` and keeps only records where `"Status" = 'Active'`. This comparison is case-sensitive. Lowercase `active`, other statuses, missing values, and assets without a matching row in the gold table are excluded.

The Equipment sheet shows `Status` as `Active` once per equipment row, even when several assets match. If no active asset matches, the routing ID stays in the report with a blank `Status`, empty asset details, and `asset_count = 0`. Filter by `Status = Active` to see only rows with active assets. The BOM column `equipment_count` still counts distinct equipment IDs from routing.

| Facility | Default Limble location name |
|---|---|
| BT1 | BINTAN BT |
| CZ2 | TRUTNOV CZ |
| H | VESZPREM HU |
| MA1 | MANNHEIM MA |
| MF1, SG1 | SINGAPORE SG1 |
| VN1 | VIETNAM VN |

The script compares the equipment ID with the full asset name and the text before the first space. It also tries removing a trailing hyphen followed by at least three digits from the first word. For example, `923-AAP5` matches both `923-AAP5-001` and `923-AAP5-002`.

At every facility, the script replaces a leading `HUT-` with `T` before searching Limble. It preserves the rest of the ID, including leading zeros. For example, the Equipment sheet keeps `HUT-00485` in `doc_id` and the script searches only for `T00485` at the mapped location.

| `limble_status` | Meaning |
|---|---|
| `matched` | At least one active asset matches both the name and the location. |
| `not_found` | The script identified the location but found no matching active asset in OEE. Check the asset name, its exact status, and the last synchronization time. |
| `facility_unmapped` | The script could not identify a location for this facility. Check the location name or supply a verified ID with `--location`. |

`asset_count` gives the number of matching asset records for the row. When several assets match, `limble_asset_ids`, `limble_asset_names`, `limble_location_ids`, and `limble_location_names` list the values in the same order, separated by `|`. An equipment ID can be `unique` in routing and still correspond to several physical assets at one facility.

## 6. Setup and troubleshooting

The script runs independently on Windows without MCP. It connects directly to all three databases using read-only transactions. The computer needs network access to all three sources.

The batch file uses `PYTHON_EXE` if set. Otherwise, it checks these paths in order.

1. `C:\Program Files\Python313\python.exe`
2. `C:\FWTools\WinPython-202103\python-3.9.5.amd64\python.exe`

If a package is missing, use Command Prompt to install it with the same Python interpreter that runs the batch file. The following example uses WinPython.

```bat
set "PYTHON_EXE=C:\FWTools\WinPython-202103\python-3.9.5.amd64\python.exe"
"%PYTHON_EXE%" -m pip install oracledb psycopg2-binary python-dotenv openpyxl
```

**Keep `.env` private.** It contains database credentials. Leave it out when sharing reports. Each source requires the following settings.

| Source | Variables in `.env` |
|---|---|
| EDWH (Oracle) | `ALS_DB_HOST`, `ALS_DB_PORT`, `ALS_DB_SERVICE_NAME`, `ALS_DB_USER`, `ALS_DB_PASSWORD` |
| MX Global (PostgreSQL) | `MX_GLOBAL_DB_HOST`, `MX_GLOBAL_DB_PORT`, `MX_GLOBAL_DB_NAME`, `MX_GLOBAL_DB_USER`, `MX_GLOBAL_DB_PASSWORD` |
| OEE (PostgreSQL) | `OEE_SMF_DB_HOST`, `OEE_SMF_DB_PORT`, `OEE_SMF_DB_NAME`, `OEE_SMF_DB_USER`, `OEE_SMF_DB_PASSWORD` |

The optional `MX_ROUTING_SCHEMA` setting defaults to `routing`.

| Issue | What to check |
|---|---|
| `connection failed` | Check network connectivity, access permissions, and the settings for the database named in the error. |
| `Unknown Limble location ID` | Verify the ID supplied with `--location`. |
| The result exceeds Excel's row limit | Split the input list into smaller batches. Each run recalculates `used_outside_input` for its own list. The scope of `facility_usage` remains all eligible routing records at the facility. |
