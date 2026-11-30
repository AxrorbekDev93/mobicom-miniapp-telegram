from core.currency import default_currency
"""One-sheet monthly sales report using the server's existing XLSX library."""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from math import ceil

from django.utils import timezone
from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

MONTHS = ('Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun',
          'Iyul', 'Avgust', 'Sentabr', 'Oktabr', 'Noyabr', 'Dekabr')
INK = '1D2A3B'
PERCENT = '+0%;-0%;0%'


def put(sheet, row, column, data):
    cell = sheet.cell(row, column, data)
    if isinstance(data, str):
        cell.value = ILLEGAL_CHARACTERS_RE.sub('', data)[:32767]
        cell.data_type = 's'
        cell.number_format = '@'
    cell.font = Font(name='Arial', size=10, color=INK)
    cell.alignment = Alignment(vertical='center', horizontal='left' if isinstance(data, str) else 'right', wrap_text=True)
    return cell


def build_workbook(rows, meta):
    wb = Workbook()
    sheet = wb.active
    sheet.title = 'Mijozlar'
    sheet.sheet_properties.tabColor = '256D52'
    sheet.sheet_view.showGridLines = False
    wb.properties.creator = 'Mobicom Admin'
    wb.properties.title = 'Mijozlarning oyma-oy savdosi'
    mode = meta['options']['currency']
    unit = 'so‘m' if mode == 'uzs' else 'USD'
    money = '#,##0' if mode == 'uzs' else '#,##0.00'
    now = timezone.localtime(meta['now'])
    put(sheet, 2, 1, 'Mijozlarning oyma-oy savdosi').font = Font(name='Arial', size=15, bold=True, color=INK)
    sheet.cell(2, 1).alignment = Alignment(horizontal='left', vertical='center', wrap_text=False)
    sheet.row_dimensions[2].height = 28
    context = f"{meta['kind_name']}. {meta['branch_name']}. {len(rows)} mijoz. Summalar: {unit}. {now:%d.%m.%Y %H:%M}."
    put(sheet, 3, 1, context)
    before = f"{meta['previous']:%d.%m}–{meta['recent'] - timedelta(days=1):%d.%m}"
    recent = f"{meta['recent']:%d.%m}–{meta['end'] - timedelta(days=1):%d.%m}"
    put(sheet, 4, 1, f"Holat va %: {recent} savdosi {before} bilan solishtirilgan. Joriy oy {now:%d.%m} gacha.")
    source = 'Manba: Mini App’dagi bekor qilinmagan buyurtmalar.'
    if meta['fx'] and default_currency() != 'USD':
        source += f" 1 USD = {meta['fx']['rate']} so‘m ({meta['fx']['date']:%d.%m.%Y}, Markaziy bank)."
    put(sheet, 5, 1, source)
    for r in (3, 4, 5):
        sheet.merge_cells(start_row=r, start_column=1, end_row=r, end_column=9)
        sheet.row_dimensions[r].height = 24
        sheet.cell(r, 1).font = Font(name='Arial', size=10, italic=True, color='66758A')
    headers = ['Mijoz', 'Telefon', 'SAP ID', 'Smartup ID', 'Filial', 'Hozirgi holati', 'O‘zgarish']
    headers += [f'{MONTHS[month.month - 1]}\n{month.year}' + (f'\n{now:%d.%m} gacha' if i == 11 else '')
                for i, month in enumerate(meta['months'])]
    widths = [32, 23, 17, 18, 27, 23, 16] + [18] * 12
    for col, (label, width) in enumerate(zip(headers, widths), 1):
        cell = put(sheet, 7, col, label)
        cell.fill = PatternFill('solid', fgColor=INK)
        cell.font = Font(name='Arial', size=10, bold=True, color='FFFFFF')
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = Border(right=Side(style='thin', color='FFFFFF'))
        sheet.column_dimensions[get_column_letter(col)].width = width
    sheet.row_dimensions[7].height = 46
    for rownum, row in enumerate(rows, 8):
        converted = [amount if mode == 'uzs' or default_currency() == 'USD' else (amount / meta['fx']['rate']).quantize(
            Decimal('.01'), rounding=ROUND_HALF_UP) for amount in row['monthly']]
        values = [row['name'], row['phone'], row['sap_id'], row['smartup_id'], row['branch_name'], row['status'], row['change']] + converted
        for col, data in enumerate(values, 1):
            cell = put(sheet, rownum, col, data)
            if rownum % 2 == 0:
                cell.fill = PatternFill('solid', fgColor='F5F7FA')
            if col == 7:
                cell.number_format = '+0.0%;-0.0%;0%' if data and abs(data) < Decimal('.01') else PERCENT
            elif col >= 8:
                cell.number_format = money
        sheet.row_dimensions[rownum].height = max(32, max(
            (ceil(len(str(data)) / max(10, widths[col - 1] - 3)) * 13 + 6
             for col, data in enumerate(values[:6], 1) if data), default=32))
    if not rows:
        put(sheet, 8, 1, 'Tanlangan shartlarda mijoz topilmadi.')
        sheet.row_dimensions[8].height = 32
    end = 7 + len(rows)
    sheet.auto_filter.ref = f'A7:S{max(7, end)}'
    sheet.freeze_panes = 'B8'
    if rows:
        for operator, color, fill in [('lessThan', 'B54735', 'FFF0ED'), ('greaterThan', '21714F', 'EBF7EF')]:
            sheet.conditional_formatting.add(f'G8:G{end}', CellIsRule(
                operator=operator, formula=['0'], fill=PatternFill('solid', fgColor=fill), font=Font(color=color, bold=True)))
        for status, color in [('Savdosi pasaygan', 'B54735'), ('Savdosi oshgan', '21714F'), ('Yangi savdo', '21714F')]:
            sheet.conditional_formatting.add(f'F8:F{end}', FormulaRule(
                formula=[f'F8="{status}"'], font=Font(color=color)))
    sheet.print_title_rows = '7:7'
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A3
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    stream = BytesIO()
    wb.save(stream)
    payload = stream.getvalue()
    check = load_workbook(BytesIO(payload), read_only=True, data_only=True)
    if check.sheetnames != ['Mijozlar'] or check.active.max_row != 7 + max(1, len(rows)):
        raise ValueError('Excel qatorlari soni mos kelmadi.')
    check.close()
    return payload
