"""Intercâmbio local de uma tabela de valores. Não executa fórmulas nem segue links."""
import csv
import io
import re
from datetime import datetime, timedelta
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED
from rota import HEADER, check

NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
FORMAT = 'Confira o XLSX. Use uma aba com os nove campos, sem macros ou fórmulas, ou salve como CSV UTF-8.'


def table(rows):
    buf=io.StringIO(newline='')
    writer=csv.writer(buf)
    writer.writerows(rows)
    return buf.getvalue()


def from_excel(data):
    with ZipFile(io.BytesIO(data)) as book:
        files=book.infolist()
        check(len(files)<=100 and sum(f.file_size for f in files)<=6000000)
        check(len(set(book.namelist()))==len(files))
        check(all(f.compress_type in (ZIP_DEFLATED,ZIP_STORED) and not f.flag_bits & 1
                  and not f.filename.lower().endswith(('.bin','.xlsm')) for f in files))

        def xml(path):
            raw=book.read(path)
            check(b'<!' not in raw and b'\0' not in raw)
            return ET.fromstring(raw.decode('utf-8-sig'))

        workbook=xml('xl/workbook.xml')
        check(len(workbook.findall(NS+'sheets/'+NS+'sheet'))==1)
        props=workbook.find(NS+'workbookPr')
        epoch=datetime(1904,1,1) if props is not None and props.get('date1904') in ('1','true') else datetime(1899,12,30)
        sheets=[n for n in book.namelist() if re.fullmatch(r'xl/worksheets/[^/]+\.xml',n)]
        check(len(sheets)==1)
        sheet=xml(sheets[0])
        check(sheet.find('.//'+NS+'f') is None)
        def words(cell):
            return ''.join(t.text or '' for t in cell.iter(NS+'t'))
        shared=[]
        if 'xl/sharedStrings.xml' in book.namelist():
            shared=[words(si) for si in xml('xl/sharedStrings.xml').findall(NS+'si')]
        size=0
        rows=[]
        for row in sheet.findall(NS+'sheetData/'+NS+'row'):
            check(len(rows)<1001)
            values=['']*9
            used=set()
            for cell in row.findall(NS+'c'):
                addr=cell.get('r','')
                check(re.fullmatch('[A-I][0-9]+',addr))
                col=ord(addr[0])-65
                check(col not in used)
                used.add(col)
                kind=cell.get('t','n')
                value=cell.findtext(NS+'v','')
                if kind=='inlineStr':
                    value=words(cell)
                elif kind=='s':
                    check(value.isdecimal())
                    value=shared[int(value)]
                elif kind=='n' and value and col in (5,8):
                    stamp=epoch+timedelta(days=float(value))
                    value=stamp.strftime('%Y-%m-%d %H:%M' if stamp.time()!=datetime.min.time() else '%Y-%m-%d')
                else:
                    check(kind in ('n','str','d'))
                check(len(value)<=4096)
                size+=len(value)
                check(size<=500000)
                values[col]=value
            if any(values):
                rows.append(values)
        result=table(rows)
        check(len(result.encode())<=500000)
        return result


def decode_file(name,data):
    try:
        if name.lower().endswith('.xlsx'):
            return from_excel(data)
        check(name.lower().endswith('.csv') and not data.startswith(b'PK\x03\x04'))
        try:
            return data.decode('utf-8-sig')
        except UnicodeDecodeError:
            return data.decode('cp1252')
    except Exception as exc:
        raise ValueError(FORMAT if name.lower().endswith('.xlsx') else
                         'Confira o formato. Selecione CSV UTF-8, Windows-1252 ou XLSX.') from exc


def workbook(rows):
    buf=io.BytesIO()
    main=NS[1:-1]
    rel='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    def relationship(kind,target):
        return f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/{kind}" Target="{target}"/></Relationships>'
    with ZipFile(buf,'w',ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','''<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
        <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
        <Default Extension="xml" ContentType="application/xml"/>
        <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
        <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>''')
        z.writestr('_rels/.rels',relationship('officeDocument','xl/workbook.xml'))
        z.writestr('xl/_rels/workbook.xml.rels',relationship('worksheet','worksheets/sheet1.xml'))
        z.writestr('xl/workbook.xml',f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets><sheet name="Carteira" sheetId="1" r:id="rId1"/></sheets></workbook>')
        body=[]
        for n,row in enumerate(rows,1):
            cells=''.join(f'<c r="{chr(65+i)}{n}" t="inlineStr"><is><t xml:space="preserve">{escape(v)}</t></is></c>' for i,v in enumerate(row))
            body.append(f'<row r="{n}">{cells}</row>')
        z.writestr('xl/worksheets/sheet1.xml',f'<worksheet xmlns="{main}"><cols><col min="1" max="9" width="24" customWidth="1"/></cols><sheetData>{"".join(body)}</sheetData></worksheet>')
    return buf.getvalue()


def export(state,fmt):
    check(fmt in ('csv','xlsx'))
    rows=[HEADER.split(',')]
    for lead in state['leads']:
        from rota import restricted
        if restricted(state,lead['id']) or lead['review'] or lead.get('pending'):
            continue
        def stamp(key):
            from rota import shown
            return lead[key][:10] if 'sem hora' in shown(lead,key) else lead[key].replace('T',' ')
        row=[lead['variants'][0]['raw'][0],lead['name'],lead['phone'],lead['mail'],lead['origin'],
             stamp('start'),lead['owner'],lead['stage'],stamp('last')]
        rows.append([re.sub(r'[\x00-\x1f\ufffe\uffff]',' ',v) for v in row])
    if fmt=='xlsx':
        return workbook(rows)
    return table([["'"+v if v.lstrip().startswith(('=','+','-','@')) else v for v in row] for row in rows]).encode('utf-8-sig')
