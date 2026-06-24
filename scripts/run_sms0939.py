"""Subscription-mode full run for SMS-0939.

Claude Code supplied the extractions (read from the vendor PDFs); the
deterministic pipeline does matching, pricing, ledger, finalize, and moves
fully-consumed PDFs into processed/. Runs against the REAL Data folder.
"""
import os, sys
sys.path.insert(0, "/Users/yogi/code/automations/javier")

from invoice_pipeline.models import Charges, LineItem, ExtractedInvoice
from invoice_pipeline.ingest import ingest_folder, SourceDoc
from invoice_pipeline.run import run_pipeline
import openpyxl

DATA = "/Users/yogi/code/automations/javier/Data/SMS-0939-invoice"
SMS_PDF = "SMS-0939.pdf"   # the SMS sheet itself; never treat as a source invoice


def inv(cur, lines, charges):
    return ExtractedInvoice("", "v", cur, lines, charges, 0.0)


# Extractions keyed by exact basename (products only in line_items;
# freight/handling/tariff/tax/discount folded into charges).
EX = {
 "10214602-RS Americas Inc Invoice-9022123765 P5.PDF": inv("USD",
    [LineItem("RW/O-3-1/8","Valve, swivel lever, 3/2 NC or NO, G1/8female, 80L/min, -.95 to 8 bar",1,300.73,300.73,pack_size=1,alt_part_nos=["71145485"])],
    Charges(shipping=41.00)),
 "10214602-RS Americas Inc Invoice-9022123766 P5.PDF": inv("USD",
    [LineItem("ASK-02","Swivel Lever, for mechanical valves",1,57.59,57.59,pack_size=1,alt_part_nos=["71191512"])],
    Charges(shipping=41.00)),
 "MOUSER_Receipt_90487494.pdf": inv("USD",
    [LineItem("3010","Adafruit Adafruit Feather M0 / WiFi Development Tools - 802.11",1,39.95,39.95,pack_size=1,alt_part_nos=["485-3010"])],
    Charges(shipping=8.49)),
 "MOUSER_Receipt_90509606.pdf": inv("USD",
    [LineItem("Q45BB6DQ5","Banner Engineering Q45 Series: Diffuse; / Photoelectric Sensors",1,163.00,163.00,pack_size=1,alt_part_nos=["778-Q45BB6DQ5"])],
    Charges(shipping=9.39)),
 "MOUSER_Receipt_90512711.pdf": inv("USD",
    [LineItem("3010","Adafruit Adafruit Feather M0 / WiFi Development Tools - 802.11",3,39.95,119.85,pack_size=1,alt_part_nos=["485-3010"])],
    Charges(shipping=9.39)),
 "DK_INVOICE_126236986.pdf": inv("USD",
    [LineItem("1528-5130-ND","AC/DC DESKTOP ADAPTER 3-24V",1,17.50,17.50,pack_size=1,alt_part_nos=["5130"])],
    Charges(shipping=8.49)),
 "DK_INVOICE_126591965.pdf": inv("USD",
    [LineItem("SCP484-ND","TAPE ELECTRICAL ORNG 1/2\"X6.7YDS",2,6.03,12.06,pack_size=1,alt_part_nos=["35-ORANGE-1/2"]),
     LineItem("3M157314-ND","TAPE ELECTRICAL BROWN 1/2\"X6.7YD",2,6.03,12.06,pack_size=1,alt_part_nos=["35-BROWN-1/2"])],
    Charges(shipping=8.49)),
 "Controls_Central_Invoice_435136 (1).pdf": inv("USD",
    [LineItem("DV142N","Deep Pump Vacuum 5 CFM",1,690.36,690.36,pack_size=1)],
    Charges()),
 "Invoice 65613846.PDF": inv("USD",
    [LineItem("1421T31","Multipurpose 304 Stainless Steel, 1\" x 36\" Strip, 0.1200\" Thick",12,34.44,413.28,pack_size=1),
     LineItem("1421T91","Multipurpose 304 Stainless Steel, 1\" x 36\" Strip, 0.1870\" Thick",12,48.91,586.92,pack_size=1),
     LineItem("46585K44","Extra-Compact Plastic Float Valve, 1 NPT Female",7,42.84,299.88,pack_size=1)],
    Charges(shipping=44.48)),
 "Ebay_mars.pdf": inv("USD",
    [LineItem("12905","Mars Mars2 Oval Run Capacitor 5 uf MFD 370 Volt VAC 12905 EIA-456-A Fan Motor",2,9.00,18.00,pack_size=1,alt_part_nos=["EIA-456-A","303922132225"])],
    Charges()),
 "Order details _ eBay.pdf": inv("USD",
    [LineItem("3100-20Q628","Products Unlimited 2P Contactor 20 FLA 30 RES 3100-20Q628",1,14.99,14.99,pack_size=1,alt_part_nos=["167652211700"])],
    Charges(shipping=10.01)),
 "Order Details.pdf": inv("USD",
    [LineItem("FSL-5G-20-T-F","Suns FSL-5G-20-T-F 20A Heavy Duty Industrial Foot Switch with Guard Momentary DPDT",1,198.38,198.38,pack_size=1)],
    Charges(other=9.00, tax=16.07)),
 "order-document.pdf": inv("USD",
    [LineItem("","BN-LINK 24 Hour Plug-in Mechanical Timer Grounded for Aquarium, Grow Light, Hydroponics, Indoor Lighting, Home Appliances",3,8.59,25.77,pack_size=1)],
    Charges(shipping=2.99, discount=2.99)),
 "order-document (1).pdf": inv("USD",
    [LineItem("","RACOONA 2 Pcs Oil Can, Oil Can Pump Oiler, Motor Oil Dispenser, Metal Pump Oil Can with Spout, 200ml Gun Oiler",4,9.99,39.96,pack_size=1)],
    Charges()),
 "order-document (2).pdf": inv("USD",
    [LineItem("","Ahmad Tea Black & Green Tea, Fruitytea Assorted Sampler Variety Gift Box, 60 Foil Teabags",2,13.44,26.88,pack_size=1)],
    Charges()),
 "order-document (3).pdf": inv("USD",
    [LineItem("","UGREEN USB to Ethernet Adapter, Plug and Play Ethernet Adapter, 1Gbps Gigabit RJ45 to USB 3.0 Network Dongle",4,9.40,37.60,pack_size=1)],
    Charges(discount=1.88)),
 "order-document (4).pdf": inv("USD",
    [LineItem("JHWO-472","Williams JHWO-472 Adjustable Pin Spanner Wrench with Span Diameter of 1-1/4 to 3-Inch",1,35.37,35.37,pack_size=1)],
    Charges()),
 "order-document (5).pdf": inv("USD",
    [LineItem("","Boxonly C Hook Spanner Wrench Square Hook Wrenches Chuck Multi-Function 90-95mm",1,19.95,19.95,pack_size=1)],
    Charges()),
 "The Home Depot.pdf": inv("USD",
    [LineItem("48-89-2332","Milwaukee Cobalt Red Helix Drill Bit Set for Drill Drivers (29-Piece)",1,164.97,164.97,pack_size=1,alt_part_nos=["1002342688"])],
    Charges(tax=12.79)),
 "invoice_38740093.pdf": inv("USD",
    [LineItem("FIT0365","JUMPER WIRES F/M 30 PACK ARDUINO BOARD; For Use With:Arduino Development Boards",3,4.44,13.32,pack_size=1,alt_part_nos=["87AH5935"])],
    Charges(shipping=9.99)),
 "salesInv21153585.pdf": inv("USD",
    [LineItem("1294C SL005-JVP","CABLE,4C,GRAY,22AWG,SHLD,.195\",PVC,UL2464,100FT,5724-CL-100",2,66.4550,132.91,pack_size=1,alt_part_nos=["2356279"])],
    Charges(shipping=14.79, tax=11.44)),
 "Inv36535340.pdf": inv("USD",
    [LineItem("ASCO 226-749B","SOLENOID COIL, 0.15 AMP, 24 VDC, 100 PERCENT ED",1,117.70,117.70,pack_size=1),
     LineItem("ASCO L23BA452B000061","SOLENOID VALVE, L22 SERIES, 3/8\" PORTS, SINGLE SOLENOID AIR PILOT, SPRING RETURN, 2 POSITION, 4-WAY, 24 V DC",1,182.00,182.00,pack_size=1)],
    Charges(shipping=23.49, other=15.00)),
 "Cash-CC Sales Receipt_31689285_1779840399549.pdf": inv("USD",
    [LineItem("G4550752","6\" Heavy Duty Combination Vise with Swivel Base",1,381.25,381.25,pack_size=1)],
    Charges()),
 "productsforautomation.com_Receipt_PrinterFriendly.asp_OrderID=69333.pdf": inv("USD",
    [LineItem("H508ZRB37030740","HTP Din 43650 Hardwired Form C 8mm, 3 Poles/Ground, PG 7 - NBR Profile",4,1.65,6.60,pack_size=1)],
    Charges(shipping=64.17)),
}


def my_ingest(folder):
    """Force every known source PDF to 'text' so our extractions are used,
    and drop the SMS sheet PDF itself."""
    docs = []
    for d in ingest_folder(folder):
        base = os.path.basename(d.file)
        if base == SMS_PDF:
            continue
        if base in EX:
            docs.append(SourceDoc(d.file, "text", "supplied"))
        else:
            docs.append(d)
    return docs


def my_extract(file, text, client=None):
    base = os.path.basename(file)
    e = EX.get(base)
    if e is None:
        return inv("USD", [], Charges())
    # stamp the real file path onto the extraction
    return ExtractedInvoice(file, e.vendor, e.currency, e.line_items,
                            e.charges, e.invoice_total)


res = run_pipeline(
    sms_path=os.path.join(DATA, "SMS-0939.xlsx"),
    inbox=DATA,
    processed_dir=os.path.join(DATA, "processed"),
    ledger_path=os.path.join(DATA, "ledger.json"),
    pending_path=os.path.join(DATA, "pending.json"),
    out_dir="/Users/yogi/code/automations/javier/out",
    ingest_fn=my_ingest, extract_fn=my_extract,
)

print(f"\nSTATUS: {res.status}   TOTAL: ${res.total:,.2f}")
for f in res.output_files:
    print("  wrote", f)
for f in res.needs_vision:
    print("  NEEDS VISION (skipped):", f)

print("\nPriced sheet:")
ws = openpyxl.load_workbook(res.output_files[0], data_only=True).active
hdr = None
for r in range(1, ws.max_row + 1):
    cells = [str(ws.cell(r, c).value or "").lower() for c in range(1, 6)]
    if any(c == "quantity" for c in cells):
        hdr = r; break
print("%-4s %-16s %-34s %9s %9s %-12s %-22s" %
      ("qty", "part", "desc", "unit", "ext", "status", "source"))
for r in range(hdr + 1, ws.max_row + 1):
    qty = ws.cell(r, 1).value; part = ws.cell(r, 2).value
    desc = ws.cell(r, 3).value; unit = ws.cell(r, 4).value
    ext = ws.cell(r, 5).value; status = ws.cell(r, 6).value
    src = ws.cell(r, 7).value
    if not (part or desc):
        continue
    print("%-4s %-16s %-34s %9s %9s %-12s %-22s" % (
        str(qty)[:4], str(part or "")[:16], str(desc or "")[:34],
        str(unit), str(ext), str(status or "")[:12],
        os.path.basename(str(src or ""))[:22]))
