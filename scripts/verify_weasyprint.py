#!/usr/bin/env python3
"""Render synthetic Japanese invoices to check the image's PDF stack and fonts."""

from __future__ import annotations

import argparse
import subprocess
import sys
from html import escape
from pathlib import Path

from weasyprint import HTML, __version__


ROW_COUNT = 42


def invoice_html(title: str, invoice_no: str, qualified: bool) -> str:
    rows = []
    subtotal = sum(2 * (1_200 + index * 37) for index in range(1, ROW_COUNT + 1))
    tax = (subtotal + 5) // 10
    total = subtotal + tax
    for index in range(1, ROW_COUNT + 1):
        description = "検証用案件の作業内容：漢字・ひらがな・カタカナ・記号を含むサンプル明細です。"
        if index % 7 == 0:
            description += " 長い明細の折返し確認用として、全角文字列と英数字 abc-123 を繰り返します。"
        rows.append(
            "<tr>"
            f"<td>{index:02d}</td>"
            f"<td>{escape(description)}</td>"
            "<td>２．００</td>"
            f"<td>¥{1_200 + index * 37:,}</td>"
            f"<td>¥{(1_200 + index * 37) * 2:,}</td>"
            "</tr>"
        )

    registration = (
        '<p class="registration">登録番号：T-EXAMPLE-ONLY（検証用）</p>'
        if qualified
        else ""
    )
    return f"""\
<section class="invoice{' qualified' if qualified else ''}">
  <header>
    <p class="eyebrow">PDF RENDER CHECK / SAMPLE DATA ONLY</p>
    <h1>{escape(title)}</h1>
    <p class="invoice-no">請求番号：{escape(invoice_no)}</p>
    <div class="meta">
      <div><strong>宛先</strong><br>検証用サンプル 利用者 様</div>
      <div><strong>発行日</strong><br>2026年12月1日</div>
      <div><strong>対象期間</strong><br>2026年11月分</div>
    </div>
    {registration}
  </header>
  <p class="total-label">ご請求金額 <strong>¥{total:,}</strong>（税込）</p>
  <p class="amount-summary">小計 ¥{subtotal:,}　消費税（10%） ¥{tax:,}</p>
  <table>
    <thead><tr><th>No.</th><th>作業内容</th><th>時間</th><th>単価</th><th>金額</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
  <footer>
    <span>文字見本：日本語／カタカナ／ひらがな／記号 ￥・〜（）</span>
    <span>半角 1234567890 ・ 全角 １２３４５６７８９０</span>
  </footer>
</section>
"""


def build_html() -> str:
    invoices = invoice_html("標準請求書（検証用）", "SAMPLE-2026-001", False)
    invoices += invoice_html("適格請求書（検証用）", "SAMPLE-2026-002", True)
    return f"""\
<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <style>
    @page {{
      size: A4;
      margin: 16mm 14mm 20mm;
      @bottom-right {{
        content: "ページ " counter(page) " / " counter(pages);
        color: #586174;
        font-size: 8pt;
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      color: #172033;
      font-family: "Noto Sans CJK JP", "Noto Sans JP", sans-serif;
      font-size: 9pt;
    }}
    .invoice {{ page-break-after: always; }}
    .invoice:last-child {{ page-break-after: auto; }}
    .eyebrow {{ color: #53627b; font-size: 8pt; letter-spacing: .08em; }}
    h1 {{ margin: 3mm 0; font-size: 22pt; }}
    .invoice-no {{ color: #394760; }}
    .meta {{ display: flex; gap: 12mm; margin: 7mm 0; }}
    .meta > div {{ flex: 1; line-height: 1.6; }}
    .registration {{ margin: 2mm 0; font-weight: bold; }}
    .total-label {{ padding: 4mm; border: 1px solid #8794a8; font-size: 12pt; }}
    .total-label strong {{ margin-left: 4mm; font-size: 16pt; }}
    .amount-summary {{ margin: -2mm 0 4mm; text-align: right; color: #394760; }}
    table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
    thead {{ display: table-header-group; }}
    th, td {{ padding: 2mm; border: 1px solid #aeb8c7; text-align: left; }}
    th {{ background: #eaf0f8; }}
    th:first-child {{ width: 10mm; }}
    th:nth-child(2) {{ width: 82mm; }}
    th:nth-child(3) {{ width: 18mm; }}
    th:nth-child(4), th:nth-child(5) {{ width: 25mm; }}
    td {{ overflow-wrap: anywhere; }}
    tbody tr {{ break-inside: avoid; }}
    td:nth-child(n+3) {{ text-align: right; white-space: nowrap; }}
    footer {{ display: flex; justify-content: space-between; gap: 4mm; margin-top: 4mm; color: #53627b; font-size: 7pt; }}
  </style>
</head>
<body>{invoices}</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        default="-",
        help="PDF destination (default: write binary PDF to stdout)",
    )
    args = parser.parse_args()

    font_match = subprocess.run(
        ["fc-match", "--format", "%{family}\n", "Noto Sans CJK JP"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if not font_match.startswith("Noto Sans CJK JP"):
        raise SystemExit(f"Noto Sans CJK JP is not available (fc-match: {font_match})")

    document = HTML(string=build_html()).render()
    if len(document.pages) < 4:
        raise SystemExit(
            f"Expected at least 4 pages for the long-detail sample; got {len(document.pages)}"
        )
    pdf = document.write_pdf()
    if not pdf.startswith(b"%PDF-"):
        raise SystemExit("WeasyPrint did not return a valid PDF header")
    if args.output == "-":
        sys.stdout.buffer.write(pdf)
        destination = "stdout"
    else:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(pdf)
        destination = str(output)

    print(
        f"Font: {font_match}; WeasyPrint {__version__}: rendered "
        f"{len(document.pages)} pages to {destination}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
