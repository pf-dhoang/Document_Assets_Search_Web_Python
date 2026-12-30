"""Document & Assets Search — Streamlit UI around the original MX Global Database logic."""
from __future__ import annotations

import os
from pathlib import Path
from datetime import datetime

import pandas as pd
import streamlit as st

from check_part_usage import SHEETS, clean, run
from excel_export import build_single_excel
from input_utils import parse_part_numbers, parse_location_overrides

ROOT = Path(__file__).resolve().parent
DEFAULT_ENV = ROOT / '.env'

st.set_page_config(page_title='Document & Assets Search | MX', page_icon='🔎', layout='wide')

st.title('Document & Assets Search')
st.caption('MX Global Database · EDWH BOM · Routing documents/equipment · Limble active assets')

with st.expander('How the search works', expanded=False):
    st.markdown('''
    - Enter part numbers (leading zeros are preserved) or upload a UTF-8 CSV/TXT list.
    - Trace the BOM through manufacturing facilities, up to **level 5**.
    - Match **Document IDs** and **Equipment IDs** from `routing.routing_final`.
    - Match equipment against **Active** Limble assets from the OEE database.
    - Download **ONE .xlsx file** with **THREE worksheets: BOM, Documents, Equipment** — exactly like the original script.

    **This searches document IDs and equipment associations, not words inside a PDF.**
    ''')

with st.sidebar:
    st.subheader('Runtime information')
    st.caption('Backend: Python + Streamlit')
    st.caption('Configured database endpoints are not displayed.')
    env_path = Path(os.environ.get('DOCUMENT_ASSETS_ENV_FILE', str(DEFAULT_ENV))).expanduser()
    if env_path.is_file():
        st.success('Database settings file found')
    else:
        st.warning('Database settings file is missing. Configure it before searching.')
    st.caption('Database connections use read-only transactions. Do not upload .env files to GitHub.')

st.subheader('Part number lookup')
with st.form('search_form', clear_on_submit=False):
    parts_text = st.text_area('Part numbers', height=130,
                             placeholder='225917, 006722\n234618\n70140768',
                             help='Separate values with spaces, commas, semicolons, tabs or new lines.')
    uploaded = st.file_uploader('Optional part number list (CSV or TXT, UTF-8)', type=['csv', 'txt'])
    col1, col2 = st.columns([2, 1])
    with col1:
        facilities = st.multiselect('Root facility filter (optional)',
                                    options=['BT1', 'CZ2', 'H', 'MA1', 'MF1', 'VN1'],
                                    help='Only restricts root facilities; child subassemblies can belong to other facilities.')
    with col2:
        st.caption('BOM depth: up to level 5')
    overrides_text = st.text_input('Optional Limble location override(s)',
                                   placeholder='VN1=73013, MF1=12345',
                                   help='Use verified FACILITY=LOCATION_ID values. Multiple values separated by comma or space.')
    submit = st.form_submit_button('Search and prepare Excel', type='primary', use_container_width=True)

if submit:
    st.session_state.pop('document_assets_result', None)
    try:
        upload_bytes = uploaded.getvalue() if uploaded is not None else None
        parts = parse_part_numbers(parts_text,
                                   uploaded_name=uploaded.name if uploaded else None,
                                   uploaded_content=upload_bytes)
        overrides = parse_location_overrides(overrides_text)
        if not env_path.is_file():
            raise ValueError('Database configuration is missing. Copy .env.example to a private .env and fill in the three database connections.')
        with st.spinner(f'Checking {len(parts)} part number(s) against EDWH, MX Global and OEE...'):
            selected_sites = {clean(x) for x in facilities}
            if 'MF1' in selected_sites:
                selected_sites.add('SG1')  # MF1 filter includes SG1 records.
            data = run(parts, selected_sites, overrides, env_path)
            filename = f'Document_Assets_Search_{datetime.now():%Y%m%d_%H%M%S}.xlsx'
            xlsx_bytes = build_single_excel(data)
        st.session_state['document_assets_result'] = {
            'parts': parts, 'rows': data, 'bytes': xlsx_bytes, 'filename': filename,
        }
    except (ValueError, RuntimeError, OSError, ImportError) as exc:
        st.error(str(exc))
    except Exception:
        st.error('The search failed unexpectedly. Contact the application administrator; check server logs.')

result = st.session_state.get('document_assets_result')
if result:
    data = result['rows']
    a, b, c, d = st.columns(4)
    a.metric('Input parts', len(result['parts']))
    b.metric('BOM rows', len(data['bom']))
    c.metric('Document rows', len(data['documents']))
    d.metric('Equipment rows', len(data['equipment']))

    st.success('Report ready: 1 Excel workbook (.xlsx) with 3 worksheets — BOM, Documents, Equipment.')
    st.download_button('Download 1 Excel file — 3 sheets (BOM + Documents + Equipment)',
                       data=result['bytes'], file_name=result['filename'],
                       mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                       type='primary', use_container_width=True)
    st.caption('The three tabs below are previews only. They do not create separate Excel files.')
    for key, panel in zip(('bom', 'documents', 'equipment'), st.tabs(['Preview: BOM', 'Preview: Documents', 'Preview: Equipment'])):
        with panel:
            headers = SHEETS[key][2]
            frame = pd.DataFrame(data[key], columns=headers)
            if not frame.empty:
                if key == 'bom':
                    statuses = sorted(frame['bom_status'].dropna().astype(str).unique())
                    selected = st.multiselect('BOM status', statuses, default=statuses, key='bom_filter')
                    frame = frame[frame['bom_status'].isin(selected)]
                elif key == 'equipment':
                    matched_only = st.checkbox('Show matched Limble assets only', key='asset_filter')
                    if matched_only:
                        frame = frame[frame['limble_status'] == 'matched']
                st.dataframe(frame.head(1000), use_container_width=True, hide_index=True)
                if len(frame) > 1000:
                    st.info('Preview shows the first 1,000 rows; download Excel for the complete report.')
            else:
                st.info('No rows in this sheet for the selected input.')
else:
    st.info('Enter part numbers and click Search to generate a report.')
