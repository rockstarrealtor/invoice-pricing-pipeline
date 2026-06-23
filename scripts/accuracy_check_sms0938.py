"""Option-B live run: Claude Code supplies the extractions (read from the PDFs),
deterministic pipeline does the rest. Run on the /tmp copy; real Data untouched.
"""
import os, sys, shutil, tempfile
sys.path.insert(0, "/Users/yogi/code/automations/javier")

from invoice_pipeline.models import Charges, LineItem, ExtractedInvoice
from invoice_pipeline.ingest import ingest_folder, SourceDoc
from invoice_pipeline.run import run_pipeline
import openpyxl

# Idempotent: copy a fresh working set from the REAL data each run (read-only on
# the source). The pipeline only ever moves files inside this throwaway copy.
SRC = "/Users/yogi/code/automations/javier/Data/SMS-0938-invoice"
RUN = tempfile.mkdtemp(prefix="sms-run-")
DATA = os.path.join(RUN, "data")
shutil.copytree(SRC, DATA)

def inv(file, cur, lines, charges):
    return ExtractedInvoice(file, "v", cur, lines, charges, 0.0)

# Extractions keyed by basename (products only in line_items; freight/handling/
# tariff/tax folded into charges).
EX = {
 "200_300_20007242_BP0004570_13649pm05292026.pdf": lambda f: inv(f,"USD",
    [LineItem("T4E45OBM81190","Multifan Circulation fan D45 Assembled 4Pole",1,562.84,562.84)],
    Charges(shipping=86.00)),
 "872604777.pdf": lambda f: inv(f,"USD",
    [LineItem("020.005.723B","Drive Gear set",1,377.50,377.50)],
    Charges(shipping=30.10)),
 "Amazon_Glarks.pdf": lambda f: inv(f,"USD",
    [LineItem("","Glarks 360pcs 22-16/16-14/12-10 Gauge Quick Disconnect Electrical Insulated Spade Fork Ring Solderless Crimp Terminals Connectors Assortment Kit",1,13.99,13.99)],
    Charges()),
 "DK_INVOICE_126085218.pdf": lambda f: inv(f,"USD",
    [LineItem("DPA51CM44","RELAY MONITOR 3PHASE 208-480",4,93.10,372.40)],
    Charges(other=74.48, shipping=6.99)),
 "DK_INVOICE_126159212.pdf": lambda f: inv(f,"USD",
    [LineItem("UTS1JC1412S","CONN RCPT HSG FMALE 12POS INLINE",6,21.12,126.72)],
    Charges(other=12.67, shipping=8.49)),
 "Electricbargin_Metalux LHBS-1824-UNV-L84050-U Linear Lensed High Bay, 18000.pdf": lambda f: inv(f,"USD",
    [LineItem("Metalux-LHBS-1330","Metalux LHBS-1824-UNV-L84050-U Linear Lensed High Bay",10,85.75,857.50)],
    Charges(tax=68.39, shipping=24.93)),
 "Inv36531239.pdf": lambda f: inv(f,"USD",
    [LineItem("100-NX209D10","ALLEN BRADLEY 100-NX209D10 CONTACTOR",1,387.00,387.00)],
    Charges(other=15.00, shipping=23.49)),
 "Inv36533733.pdf": lambda f: inv(f,"USD",
    [LineItem("3842168820","BOSCH SWITCH BRACKET PROXIMITY 2/U ELEMENTS",2,16.29,32.58)],
    Charges(other=65.00, shipping=23.49)),
 "Inv36544680.pdf": lambda f: inv(f,"USD",
    [LineItem("3842168820","BOSCH SWITCH BRACKET PROXIMITY 2/U ELEMENTS",14,14.00,196.00),
     LineItem("3842168820","BOSCH SWITCH BRACKET PROXIMITY 2/U ELEMENTS",1,16.29,16.29)],
    Charges()),
 "Invoice202606048211019304102220.pdf": lambda f: inv(f,"CNY",
    [LineItem("1704A0014","10PCS 1704A0014 Cartridge Style Top Ball Valve",10,202.97,2029.70,pack_size=10)],
    Charges(tax=157.30)),
 "Invoice202606048211852053612220.pdf": lambda f: inv(f,"CNY",
    [LineItem("1704A0014","10PCS 1704A0014 Cartridge Style Top Ball Valve",4,224.135,896.54,pack_size=10)],
    Charges(tax=69.48)),
 "Order Details.pdf": lambda f: inv(f,"USD",
    [LineItem("05150102001","Wera 05150102001 9711 Foam Insert VDE Screwdriver Set",2,122.87,245.74)],
    Charges(tax=19.04)),
 "Order details _ eBay.pdf": lambda f: inv(f,"USD",
    [LineItem("XS508B1NAL2","XS508B1NAL2 TELEMECANIQUE",1,39.00,39.00)],
    Charges(shipping=16.26)),
 "order-document (1).pdf": lambda f: inv(f,"USD",
    [LineItem("","Garage Door Hardware Kit for 7ft x 16-18ft Torsion Spring Doors Complete Set with 11-Ball Nylon Rollers 16-Gauge Steel Hinges Brackets Fasteners",1,173.49,173.49)],
    Charges()),
 "order-document.pdf": lambda f: inv(f,"USD",
    [LineItem("","Dtacke Copper Glue Gun Nozzle Assortment for Hot Melting Glue Gun Electric Heat Tools",2,6.88,13.76)],
    Charges(shipping=4.00)),
}

def my_ingest(folder):
    # exclude the SMS sheet PDF itself
    return [d for d in ingest_folder(folder)
            if os.path.basename(d.file) != "SMS-0938.pdf"]

def my_extract(file, text, client=None):
    base = os.path.basename(file)
    if base in EX:
        return EX[base](file)
    return inv(file, "USD", [], Charges())   # unknown -> empty

res = run_pipeline(
    sms_path=os.path.join(DATA, "SMS-0938.xlsx"),
    inbox=DATA,
    processed_dir=os.path.join(RUN, "processed"),
    ledger_path=os.path.join(RUN, "ledger.json"),
    pending_path=os.path.join(RUN, "pending.json"),
    out_dir=os.path.join(RUN, "out"),
    ingest_fn=my_ingest, extract_fn=my_extract,
)

EXPECTED = {
 "020.005.723B":440.21, "METALUX-LHBS-1330":102.69, "3842168820":None,
 "boquillas":9.59, "XS508B1NAL2":59.68, "150102":142.98, "DPA51CM44":122.54,
 "T4E45OBM81190":700.75, "1704A0014":4.73, "UTS1JC1412SW":26.62,
 "100-NX209D10":459.53, "810063398682":187.37, "GB008":15.11,
}
# 3842168820 appears twice (qty 14 -> 15.28, qty 2 -> 65.38)
BRACKET = {14:15.28, 2:65.38}

print(f"\nSTATUS: {res.status}   TOTAL: ${res.total:,.2f}")
print(f"output: {res.output_files}")
ws = openpyxl.load_workbook(res.output_files[0]).active
print("\n%-22s %5s %10s %10s  %-14s" % ("part","qty","unit","expected","status"))
ok = True
checked = 0
for r in range(2, ws.max_row+1):
    qty=ws.cell(r,1).value; part=ws.cell(r,2).value
    unit=ws.cell(r,4).value; status=ws.cell(r,6).value
    # only the real line items (part is in our expected set)
    if part == "3842168820":
        exp = BRACKET.get(qty)
    elif part in EXPECTED:
        exp = EXPECTED.get(part)
    else:
        continue
    checked += 1
    mark = "OK" if unit == exp else "MISMATCH"
    if unit != exp: ok = False
    print("%-22s %5s %10s %10s  %-14s %s" % (str(part)[:22],qty,unit,exp,status,mark))
print(f"\nchecked {checked} line items")
print("ALL MATCH SMS-0938.pdf" if (ok and checked == 14) else "DISCREPANCIES PRESENT")
