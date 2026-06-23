import openpyxl
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill

wb = openpyxl.Workbook()
ws = wb.active
ws.title = "SMS-0938"

bold = Font(bold=True)
thin = Side(style="thin")
border = Border(left=thin, right=thin, top=thin, bottom=thin)
hdr_fill = PatternFill("solid", fgColor="D9D9D9")
money = '$ #,##0.00'

# Invoice header
ws["A1"] = "INVOICE"
ws["A1"].font = Font(bold=True, size=14)
meta = [
    ("Invoice No.", "SMS-0938"),
    ("Date", "June 3, 2026"),
    ("From", "SoCal Manufacturing Solutions LLC, 2285 Michael Faraday Dr. Ste 7, San Diego, CA 92154-7926"),
    ("Phone", "619-3919667"),
    ("Tax ID", "85-1164935"),
    ("Sold to", "JJF INDUSTRIAL, SA DE CV"),
    ("Buyer Tax ID", "JIN-171010-643"),
    ("Buyer Address", "BLVD. FEDERICO BENITEZ # 401-B Col. La Mesa CP 22105, TIJUANA, BAJA CALIFORNIA, MEXICO"),
    ("Buyer Phone", "(664) 6262712"),
    ("Incoterm", "DAP"),
]
r = 3
for k, v in meta:
    ws.cell(row=r, column=1, value=k).font = bold
    ws.cell(row=r, column=2, value=v)
    r += 1

# Table header
r += 1
headers = ["Quantity", "Part No.", "Description", "Unit Price", "Extd PRICE"]
hr = r
for c, h in enumerate(headers, start=1):
    cell = ws.cell(row=hr, column=c, value=h)
    cell.font = bold
    cell.fill = hdr_fill
    cell.border = border

rows = [
    (1, "020.005.723B", "Drive Gear set", 440.21, 440.21),
    (10, "METALUX-LHBS-1330", "Metalux LHBS-1824-UNV-L84050-U Linear Lensed High", 102.69, 1026.89),
    (14, "3842168820", "SWITCH BRACKET PROXIMITY 2/U ELEMENTS", 15.28, 213.99),
    (2, "3842168820", "SWITCH BRACKET PROXIMITY 2/U ELEMENTS", 65.38, 130.76),
    (2, "boquillas", "Copper Glue Gun Nozzle Assortment for Hot Melting Glue", 9.59, 19.18),
    (1, "XS508B1NAL2", "XS508B1NAL2 TELEMECANIQUE", 59.68, 59.68),
    (2, "150102", "Wera 05150102001 9711 Foam Insert VDE Screwdriver", 142.98, 285.96),
    (4, "DPA51CM44", "RELAY MONITOR 3PHASE 208-480", 122.54, 490.18),
    (1, "T4E45OBM81190", "Multifan Circulation fan D45 Assembled 4Pole 115V/60Hz", 700.75, 700.75),
    (140, "1704A0014", "10PCS 1704A0014 Cartridge Style Top Ball Valve", 4.73, 662.75),
    (6, "UTS1JC1412SW", "CONN RCPT HSG FMALE 12POS INLINE", 26.62, 159.71),
    (1, "100-NX209D10", "Allen Bradley 100-nx209d10 Contactor", 459.53, 459.53),
    (1, "810063398682", "Garage Door Hardware Kit for 7ft x 16-18ft Torsion Spring", 187.37, 187.37),
    (1, "GB008", "Glarks 360pcs 22-16/16-14/12-10 Gauge Quick", 15.11, 15.11),
]
r = hr + 1
for row in rows:
    qty, part, desc, up, ext = row
    ws.cell(row=r, column=1, value=qty).border = border
    ws.cell(row=r, column=2, value=part).border = border
    ws.cell(row=r, column=3, value=desc).border = border
    c4 = ws.cell(row=r, column=4, value=up); c4.border = border; c4.number_format = money
    c5 = ws.cell(row=r, column=5, value=ext); c5.border = border; c5.number_format = money
    r += 1

# Total
tot = ws.cell(row=r, column=4, value="TOTAL"); tot.font = bold; tot.alignment = Alignment(horizontal="right")
tc = ws.cell(row=r, column=5, value=f"=SUM(E{hr+1}:E{r-1})"); tc.font = bold; tc.number_format = money; tc.border = border

# Column widths
for col, w in {"A": 10, "B": 20, "C": 55, "D": 12, "E": 14}.items():
    ws.column_dimensions[col].width = w

out = "/Users/yogi/code/automations/javier/Data/SMS-0938-invoice/SMS-0938.xlsx"
wb.save(out)
print("Saved:", out)
