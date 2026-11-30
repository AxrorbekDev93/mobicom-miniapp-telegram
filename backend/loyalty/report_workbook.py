"""Small, one-sheet ledger exports with real dates and signed amounts."""
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from core.currency import label
from math import ceil
from zoneinfo import ZoneInfo

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

TASHKENT = ZoneInfo('Asia/Tashkent')
MONEY = '#,##0.00;[Red]-#,##0.00;0.00'


def put(sheet, row, col, value):
    if isinstance(value, datetime):
        value = value.astimezone(TASHKENT).replace(tzinfo=None)
    cell = sheet.cell(row, col, value)
    if isinstance(value, str):
        cell.value = ILLEGAL_CHARACTERS_RE.sub('', value)[:32767]
        cell.data_type = 's'
        cell.number_format = '@'
    elif isinstance(value, datetime):
        cell.number_format = 'dd.mm.yyyy hh:mm'
    elif isinstance(value, Decimal):
        cell.number_format = MONEY
    cell.font = Font(name='Arial', size=10, color='1D2A3B')
    cell.alignment = Alignment(horizontal='left' if isinstance(value, str) else 'right', vertical='center', wrap_text=True)
    return cell


def build_workbook(rows, *, report, now, start=None, end=None, filtered=False):
    book = Workbook()
    sheet = book.active
    sheet.title = 'Berilgan' if report == 'given' else 'Ishlatilgan'
    sheet.sheet_properties.tabColor = '256D52'
    sheet.sheet_view.showGridLines = False
    book.properties.creator = 'Mobicom Admin'
    title = 'Berilgan cashback va tuzatishlar' if report == 'given' else 'Ishlatilgan cashback va qaytarishlar'
    put(sheet, 2, 1, title).font = Font(name='Arial', size=15, bold=True, color='1D2A3B')
    sheet.cell(2, 1).alignment = Alignment(horizontal='left', vertical='center', wrap_text=False)
    sheet.row_dimensions[2].height = 28
    span = (start.strftime('%d.%m.%Y') if start else 'Boshlanishidan') + ' — ' + (end.strftime('%d.%m.%Y') if end else 'hozirgacha')
    put(sheet, 3, 1, f'{span}. Toshkent vaqti. {len(rows)} operatsiya. Valyuta: {label()}.')
    put(sheet, 4, 1, 'Sof jami')
    put(sheet, 4, 2, sum((row['amount'] for row in rows), Decimal('0.00')))
    note = ('Manfiy summa — berilgan balansni kamaytirish yoki bekor qilish.' if report == 'given'
            else 'Musbat summa — ishlatilgan cashback. Manfiy summa — mijozga qaytarilgan cashback.')
    put(sheet, 5, 1, note)
    put(sheet, 6, 1, 'Manba: cashback operatsiyalari tarixi. Sana — hisobga yozilgan vaqt.' +
        (' Mijozlar ro‘yxatidagi filtrlar qo‘llangan.' if filtered else ''))
    for row in (3, 5, 6):
        sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=8)
        sheet.row_dimensions[row].height = 24
        sheet.cell(row, 1).font = Font(name='Arial', size=10, italic=True, color='66758A')
    headers = ['Sana va vaqt', 'Mijoz', 'SAP ID', 'Telefon', 'Filial', 'Buyurtma',
               'Buyurtma sanasi', 'Amal', 'Summa', 'Buyurtma holati']
    keys = ['date', 'customer', 'sap_id', 'phone', 'store', 'order', 'order_date', 'operation', 'amount', 'order_status']
    widths = [24, 32, 17, 24, 28, 27, 24, 34, 23, 23]
    for col, (header, width) in enumerate(zip(headers, widths), 1):
        cell = put(sheet, 8, col, header)
        cell.fill = PatternFill('solid', fgColor='1D2A3B')
        cell.font = Font(name='Arial', size=10, bold=True, color='FFFFFF')
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = Border(right=Side(style='thin', color='FFFFFF'))
        sheet.column_dimensions[get_column_letter(col)].width = width
    sheet.row_dimensions[8].height = 36
    for number, row in enumerate(rows, 9):
        height = 32
        for col, key in enumerate(keys, 1):
            cell = put(sheet, number, col, row[key])
            if number % 2:
                cell.fill = PatternFill('solid', fgColor='F5F7FA')
            if isinstance(row[key], str):
                height = max(height, ceil(len(row[key]) / max(10, widths[col-1]-3)) * 13 + 6)
        sheet.row_dimensions[number].height = height
    if not rows:
        put(sheet, 9, 1, 'Bu davrda operatsiya yo‘q.')
        sheet.merge_cells('A9:D9')
        sheet.row_dimensions[9].height = 32
    sheet.freeze_panes = 'C9'
    sheet.auto_filter.ref = f'A8:J{8+len(rows)}'
    if rows:
        sheet.conditional_formatting.add(f'I9:I{8+len(rows)}', CellIsRule(
            operator='lessThan', formula=['0'], fill=PatternFill('solid', fgColor='FFF0ED'), font=Font(color='B54735')))
    sheet.print_title_rows = '8:8'
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    stream = BytesIO()
    book.save(stream)
    data = stream.getvalue()
    check = load_workbook(BytesIO(data), read_only=True)
    if check.active.max_row != 8 + max(1, len(rows)):
        raise ValueError('Excel operatsiyalari soni mos kelmadi.')
    check.close()
    return data
