"""Build the sample invoices in samples/ with Microsoft Edge (Windows).

Run:  python scripts/make_samples.py
All companies and numbers in the samples are made up.
"""

import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

STYLE = """
body { font-family: 'Segoe UI', Tahoma, Arial, sans-serif; margin: 40px; color: #222; font-size: 15px; }
h1 { font-size: 26px; margin: 0 0 4px; }
.muted { color: #666; }
table { width: 100%; border-collapse: collapse; margin: 24px 0; }
th, td { padding: 8px; border-bottom: 1px solid #ddd; text-align: start; }
.totals { width: 45%; margin-inline-start: auto; }
.totals td:last-child { text-align: end; }
.grand td { font-weight: bold; font-size: 18px; border-top: 2px solid #222; }
.sample { color: #b00; font-size: 12px; }
"""

ENGLISH = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><style>{STYLE}</style></head><body>
<h1>Blue Harbor Supplies Ltd.</h1>
<div class="muted">12 Example Street, Amman, Jordan</div>
<p class="sample">Sample invoice. Made-up company.</p>
<h2>TAX INVOICE</h2>
<div>Invoice No: INV-2026-0042</div>
<div>Date: 14/03/2026</div>
<table>
<tr><th>Item</th><th>Qty</th><th>Price</th><th>Amount</th></tr>
<tr><td>Printer paper A4</td><td>3</td><td>4.500</td><td>13.500</td></tr>
<tr><td>Toner cartridge</td><td>1</td><td>45.000</td><td>45.000</td></tr>
</table>
<table class="totals">
<tr><td>Subtotal</td><td>58.500 JOD</td></tr>
<tr><td>VAT 16%</td><td>9.360 JOD</td></tr>
<tr class="grand"><td>Total (incl. VAT)</td><td>67.860 JOD</td></tr>
</table>
</body></html>"""

ARABIC = f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><style>{STYLE}</style></head><body>
<h1>شركة الواحة للتوريدات</h1>
<div class="muted">عمّان - شارع المثال</div>
<p class="sample">فاتورة نموذجية. شركة غير حقيقية.</p>
<h2>فاتورة ضريبية</h2>
<div>رقم الفاتورة: 7781</div>
<div>التاريخ: 05/01/2026</div>
<table>
<tr><th>الصنف</th><th>الكمية</th><th>السعر</th><th>المبلغ</th></tr>
<tr><td>قهوة</td><td>2</td><td>3.500</td><td>7.000</td></tr>
<tr><td>سكر</td><td>1</td><td>1.250</td><td>1.250</td></tr>
</table>
<table class="totals">
<tr><td>المجموع الفرعي</td><td>8.250 د.أ</td></tr>
<tr><td>ضريبة المبيعات 16%</td><td>1.320 د.أ</td></tr>
<tr class="grand"><td>الإجمالي</td><td>9.570 د.أ</td></tr>
</table>
</body></html>"""

RECEIPT = """<!doctype html><html lang="en"><head><meta charset="utf-8"><style>
body { font-family: Consolas, 'Courier New', monospace; width: 330px; margin: 30px auto; font-size: 17px; color: #111; }
h1 { text-align: center; font-size: 24px; margin: 0; }
p { margin: 4px 0; display: flex; justify-content: space-between; }
.c { justify-content: center; }
hr { border: none; border-top: 2px dashed #444; }
</style></head><body>
<h1>CITY MART</h1>
<p class="c">Sample receipt</p>
<p class="c">Receipt # 55123</p>
<p class="c">Mar 2, 2026 18:42</p>
<hr>
<p><span>Milk</span><span>1.20</span></p>
<p><span>Bread</span><span>0.80</span></p>
<hr>
<p><b>TOTAL</b><b>2.00</b></p>
<p><span>CASH</span><span>5.00</span></p>
<p><span>CHANGE</span><span>3.00</span></p>
</body></html>"""


def edge(*args: str) -> None:
    subprocess.run([str(EDGE), "--headless=new", "--disable-gpu", *args], check=True, timeout=120)


def photo_look(png: Path, out: Path, angle: float) -> None:
    """Make a screenshot look like a phone photo: slight tilt, warm paper, soft focus."""
    random.seed(7)
    image = Image.open(png).convert("RGB")
    paper = Image.new("RGB", image.size, (246, 240, 228))
    image = Image.blend(image, paper, 0.18)
    image = image.rotate(angle, expand=True, fillcolor=(90, 80, 70))
    image = image.filter(ImageFilter.GaussianBlur(0.6))
    image.save(out, "JPEG", quality=80)


def main() -> None:
    if not EDGE.exists():
        sys.exit("Microsoft Edge was not found.")
    SAMPLES.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for name, html in {"english-invoice": ENGLISH, "arabic-invoice": ARABIC, "receipt": RECEIPT}.items():
            page = tmp / f"{name}.html"
            page.write_text(html, encoding="utf-8")
            url = page.as_uri()
            if name != "receipt":
                edge("--no-pdf-header-footer", f"--print-to-pdf={SAMPLES / (name + '.pdf')}", url)
            shot = tmp / f"{name}.png"
            size = "420,620" if name == "receipt" else "900,1000"
            edge(f"--screenshot={shot}", f"--window-size={size}", "--hide-scrollbars", url)
            if name != "english-invoice":
                photo_look(shot, SAMPLES / f"{name}-photo.jpg", angle=2.0 if name == "receipt" else -1.5)
    for leftover in SAMPLES.glob("*.html"):
        leftover.unlink()
    print("Samples written to", SAMPLES)
    shutil.rmtree(ROOT / "__pycache__", ignore_errors=True)


if __name__ == "__main__":
    main()
