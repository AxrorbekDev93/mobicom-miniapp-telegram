from core.currency import convert, label
"""Snapshot export only: never save orders, change statuses, or calculate cashback."""
from collections import Counter, defaultdict
from decimal import Decimal
from io import BytesIO
import re
import math
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.formatting.rule import CellIsRule
from openpyxl.utils import get_column_letter
from .kanban_filters import TASHKENT, UNASSIGNED, store_names

STATUS = [
    ('new','Yangi (New)','DBEAFE','1D4ED8'),
    ('confirmed','Tasdiqlangan (Confirmed)','DCFCE7','15803D'),
    ('processing','Jarayonda (Processing)','FFEDD5','C2410C'),
    ('shipped','Yuborilgan (Shipped)','EDE9FE','7C3AED'),
    ('completed','Yakunlangan (Completed)','CCFBF1','047857'),
    ('cancelled','Bekor qilingan (Cancelled)','FEE2E2','DC2626'),
]
HEADERS = ['Buyurtma raqami','Yaratilgan vaqt\n(Toshkent)','Oxirgi yangilanish\n(Toshkent)',
           'Joriy holat','Do‘kon kodi','Do‘kon nomi','Mijoz','Mijoz SAP kodi','Smartup ID',
           'Mijozning savdo nuqtasi','Telefon','Miqdor (birlik)','Jami summa',
           'Buyurtma yoshi (kun)','Yangi holatda kutish (soat)','Arxivlangan vaqt (Toshkent)']
WIDTHS = [25,24,24,31,16,28,34,19,18,34,23,20,25,23,26,25]
MONEY = '#,##0.00'
BLUE = '1E3A5F'


def write(ws,row,col,value):
    cell = ws.cell(row=row,column=col,value=value)
    if isinstance(value,str):
        # Force literal strings: preserve phones/leading zero IDs, neutralize formulas.
        cell.value = ILLEGAL_CHARACTERS_RE.sub('',value)[:32767]
        cell.data_type = 's'
    cell.font = Font(name='Arial',size=10,color='1F2937')
    cell.alignment = Alignment(vertical='center',horizontal='left' if isinstance(value,str) else 'right')
    return cell


def header(ws,row,labels):
    for col,label in enumerate(labels,1):
        c = write(ws,row,col,label)
        c.fill = PatternFill('solid',fgColor=BLUE)
        c.font = Font(name='Arial',size=10,bold=True,color='FFFFFF')
        c.alignment = Alignment(horizontal='center',vertical='center',wrap_text=True)
    ws.row_dimensions[row].height = 32


def local_time(value):
    return timezone.localtime(value,TASHKENT).replace(tzinfo=None) if value else None


def status_rows(orders):
    result = list(STATUS)
    known = {r[0] for r in result}
    result += [(s,'Noma’lum holat: '+s,'F3F4F6','374151') for s in sorted({o.status for o in orders}-known)]
    return result


def totals(orders):
    return len(orders),sum(o.total_qty or 0 for o in orders),sum((convert(o.total_amount or 0,o.currency) for o in orders),Decimal(0))


def intro(ws,title,filters,as_of,store_label):
    ws.sheet_view.showGridLines = False
    for i,width in enumerate(WIDTHS,1):ws.column_dimensions[get_column_letter(i)].width = width
    c = write(ws,2,1,title+' · '+label());c.font = Font(name='Arial',size=15,bold=True,color=BLUE)
    ws.row_dimensions[2].height = 26
    write(ws,3,1,'Yuklab olingan vaqt');write(ws,3,2,local_time(as_of)).number_format = 'dd.mm.yyyy hh:mm:ss'
    write(ws,3,5,'Do‘kon');write(ws,3,6,store_label)
    write(ws,4,1,'Yaratilgan sana oralig‘i')
    for col,key in [(2,'start'),(3,'end')]:
        value = filters.get(key)
        c = write(ws,4,col,value or ('Boshidan' if key=='start' else 'Hozirgacha'))
        if value:c.number_format = 'dd.mm.yyyy'
    write(ws,5,1,'Qidiruv');write(ws,5,2,filters.get('q') or 'Barchasi')
    write(ws,6,1,'Sanalar — yaratilgan kunlar; holat — yuklab olish paytidagi. Do‘kon — mijozning joriy do‘koni. Jami summaga bekor qilinganlar ham kiradi.')
    ws['A6'].font = Font(name='Arial',size=10,italic=True,color='64748B')
    for row in (3,4,5,6):ws.row_dimensions[row].height = 22
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = 'landscape';ws.page_setup.paperSize = ws.PAPERSIZE_A3
    ws.page_setup.fitToWidth = 1;ws.page_setup.fitToHeight = 0


def summary(ws,orders):
    header(ws,8,['Joriy holat','Buyurtmalar soni','Miqdor (birlik)','Jami summa'])
    grouped = defaultdict(list)
    for order in orders:grouped[order.status].append(order)
    statuses = status_rows(orders)
    for index,(key,label,fill,color) in enumerate(statuses,9):
        write(ws,index,1,label).fill = PatternFill('solid',fgColor=fill)
        ws.cell(index,1).font = Font(name='Arial',size=10,bold=True,color=color)
        for col,value in enumerate(totals(grouped[key]),2):write(ws,index,col,value)
        for col in (2,3):ws.cell(index,col).number_format = '#,##0'
        ws.cell(index,4).number_format = MONEY
        ws.row_dimensions[index].height = 22
    last = 9+len(statuses)
    for col,value in enumerate(('JAMI',*totals(orders)),1):
        c = write(ws,last,col,value);c.font = Font(name='Arial',size=10,bold=True,color=BLUE)
        c.border = Border(top=Side(style='thin',color=BLUE))
    ws.cell(last,4).number_format = MONEY;ws.row_dimensions[last].height = 24
    for col in (2,3):ws.cell(last,col).number_format = '#,##0'
    return last+3


def order_sheet(ws,orders,filters,as_of,label,names):
    intro(ws,'Buyurtmalar — joriy holat',filters,as_of,label)
    top = summary(ws,orders)
    header(ws,top,HEADERS)
    statuses = {s[0]:s[1] for s in status_rows(orders)}
    for row,order in enumerate(orders,top+1):
        c = order.customer;code = c.store_code or ''
        age = max(Decimal(0),Decimal(str((as_of-order.created_at).total_seconds())))
        values = [order.order_number,local_time(order.created_at),local_time(order.updated_at),statuses[order.status],
                  code,names.get(code) or ('Do‘kon '+code if code else 'Biriktirilmagan'),c.full_name,c.sap_id,c.smartup_id,
                  c.store_name,c.phone,order.total_qty,convert(order.total_amount,order.currency),
                  (age/Decimal(86400)).quantize(Decimal('0.01')),
                  (age/Decimal(3600)).quantize(Decimal('0.01')) if order.status=='new' else None,
                  local_time(getattr(order,'archived_at',None))]
        for col,value in enumerate(values,1):write(ws,row,col,value)
        for col in (2,3,16):ws.cell(row,col).number_format = 'dd.mm.yyyy hh:mm'
        ws.cell(row,12).number_format = '#,##0'
        for col in (13,14,15):ws.cell(row,col).number_format = MONEY
        for col in (4,6,7,10):ws.cell(row,col).alignment = Alignment(vertical='center',wrap_text=True)
        lines=max(sum(max(1,math.ceil(len(line)/max(10,WIDTHS[col-1]-2))) for line in str(values[col-1] or '').split('\n')) for col in (4,6,7,10))
        ws.row_dimensions[row].height = max(30,lines*14+4)
    bottom = top+len(orders)
    ws.freeze_panes = f'B{top+1}'
    ws.auto_filter.ref = f'A{top}:P{max(top,bottom)}'
    ws.print_title_rows = f'{top}:{top}'
    if orders:
        for _,label,fill,color in status_rows(orders):
            escaped = label.replace('"','""')
            ws.conditional_formatting.add(f'D{top+1}:D{bottom}',CellIsRule(operator='equal',formula=['"'+escaped+'"'],fill=PatternFill('solid',fgColor=fill),font=Font(color=color)))
    else:write(ws,top+1,1,'Tanlangan filtrlarda buyurtmalar topilmadi.')


def sheet_name(code,used):
    base = 'DK-'+code if code else 'Biriktirilmagan'
    base = re.sub(r'[\\/*?:\[\]\x00-\x1f]','-',base).strip("'")[:31] or 'Do‘kon'
    name=base;i=2
    while name.casefold() in used:
        suffix='-'+str(i);name=base[:31-len(suffix)]+suffix;i+=1
    used.add(name.casefold());return name


def build_workbook(orders,filters,as_of=None):
    """One evaluated order list drives details and every summary consistently."""
    orders=list(orders);as_of=as_of or timezone.now();names=store_names()
    selected=filters.get('store') or ''
    label = 'Barcha do‘konlar' if not selected else 'Biriktirilmagan' if selected==UNASSIGNED else f'{names.get(selected) or "Do‘kon"} ({selected})'
    wb=Workbook();wb.remove(wb.active)
    wb.properties.title='Mobicom buyurtmalarining joriy holati'
    wb.properties.creator='Mobicom Admin'
    if filters.get('layout')=='stores':
        overview=wb.create_sheet('Umumiy');overview.sheet_properties.tabColor=BLUE
        intro(overview,'Buyurtmalar — umumiy hisob',filters,as_of,label)
        top=summary(overview,orders)
        statuses=status_rows(orders)
        header(overview,top,['Do‘kon kodi','Do‘kon nomi',*[s[1] for s in statuses],'Jami buyurtmalar','Miqdor (birlik)','Jami summa'])
        groups=defaultdict(list)
        for o in orders:groups[o.customer.store_code or ''].append(o)
        used={'umumiy'}
        for row,(code,group) in enumerate(sorted(groups.items()),top+1):
            counts=Counter(o.status for o in group)
            values=[code,names.get(code) or ('Do‘kon '+code if code else 'Biriktirilmagan'),*[counts[s[0]] for s in statuses],*totals(group)]
            for col,value in enumerate(values,1):write(overview,row,col,value)
            for col in range(3,len(values)):overview.cell(row,col).number_format='#,##0'
            overview.cell(row,len(values)).number_format=MONEY
            overview.row_dimensions[row].height=24
            ws=wb.create_sheet(sheet_name(code,used))
            order_sheet(ws,group,filters,as_of,f'{names.get(code) or "Do‘kon"} ({code})' if code else 'Biriktirilmagan',names)
        end=top+len(groups)+1
        total_values=['JAMI','',*[sum(o.status==s[0] for o in orders) for s in statuses],*totals(orders)]
        for col,value in enumerate(total_values,1):
            c=write(overview,end,col,value);c.font=Font(name='Arial',size=10,bold=True,color=BLUE)
            c.border=Border(top=Side(style='thin',color=BLUE))
        overview.cell(end,len(total_values)).number_format=MONEY
        for col in range(3,len(total_values)):overview.cell(end,col).number_format='#,##0'
        # Summary has different semantic columns than individual order sheets.
        for col in range(3,3+len(statuses)):overview.column_dimensions[get_column_letter(col)].width=22
        overview.column_dimensions['A'].width=33;overview.column_dimensions['B'].width=32
        overview.column_dimensions[get_column_letter(len(total_values))].width=26
        overview.auto_filter.ref=f'A{top}:{get_column_letter(len(total_values))}{max(top,top+len(groups))}'
        overview.freeze_panes=f'C{top+1}'
    else:
        ws=wb.create_sheet('Buyurtmalar');ws.sheet_properties.tabColor=BLUE
        order_sheet(ws,orders,filters,as_of,label,names)
    output=BytesIO();wb.save(output);return output.getvalue()
