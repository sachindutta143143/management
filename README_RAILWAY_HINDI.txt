MULTI PLAZA BILLING - v3.8
MULTI PLAZA - FLASK + POSTGRESQL

1) GitHub par is folder ke andar ke sab files upload karein.
2) Railway par New Project > Deploy from GitHub Repo.
3) Railway project mein PostgreSQL service add karein.
4) Flask app service > Variables > New Variable:
   Name: DATABASE_URL
   Value: ${{Postgres.DATABASE_URL}}
   NOTE: Postgres ko apne actual PostgreSQL service name se replace karein.
5) Flask app service > Settings > Networking > Generate Domain.
6) Deploy ke baad /health open karein. Expected: {"ok":true,"database":"connected"}.

IMPORTANT:
- Railway app service mein DATABASE_URL ko PostgreSQL service reference se link karna zaroori hai.
- SQLite local testing ke liye hi hai; Railway par DATABASE_URL missing ho toh data persistent nahi rahega.
- Invoice numbering is unique per financial year. Blank manual number = next serial number.
- Reference invoice layout is recreated in HTML/CSS; check a test print at 100% scale on A4 before live billing.


DATABASE MIGRATION NOTE (v3.4):
- Existing PostgreSQL tables are upgraded by adding any missing columns from the current SQLAlchemy models.
- Legacy invoice rows get financial year, series, and sequential bill numbers if those fields were absent.
- Existing invoice_no values and business data are retained. Do not reset/delete the Railway database.


V3.6 PRINT/PREVIEW FIX:
- Invoice item table now has visible black horizontal and vertical cell borders.
- HSN/SAC summary now uses the same 8-column widths as the item table.
- Print CSS forces black borders to print clearly on A4.
- Existing PostgreSQL data is not reset or deleted.


V3.8 INVENTORY + PRINT UPDATE
- Item master now stores Opening Stock, Available Stock and Minimum Stock Alert.
- Use Items -> Stock In to record purchases/received stock.
- Select a saved inventory item in an invoice line to link it to stock tracking. Saving the invoice reduces stock.
- Editing a linked invoice restores its previous stock movement and applies the edited quantities. Deleting a linked invoice restores stock.
- Dashboard shows items at or below their minimum stock.
- Existing items from older databases are assigned 0 available stock because older versions did not store stock quantities. Enter the actual available quantities using Stock In before issuing stock-linked invoices.
- Database migration adds new columns/tables without dropping existing customer, invoice, payment or item records. Do NOT reset the Railway database.
- Print copy selection now adds page breaks only between visible copies, avoiding an unwanted trailing blank page when printing one copy. All 3 copies remain 3 A4 pages by design.

MULTI PLAZA v3.8 - INVENTORY + PRINT RELIABILITY
================================================

Inventory workflow:
1. Open Items and create each stock item with Opening Stock and Minimum Stock Alert.
2. For an existing item, use Stock In to enter the actual quantity currently available after upgrading. Earlier versions did not record inventory quantity, so legacy items are initialized at zero rather than guessing stock.
3. On a new invoice, choose the saved inventory item from the item selector. Name, HSN/SAC, unit, rate and GST are filled from the item master.
4. Saving the invoice deducts the selected quantity from stock. The dashboard Low Stock Alerts section updates on the next page load whenever available stock is at or below the minimum.
5. Editing an invoice restores its previously linked item quantities, then applies the edited quantities. Deleting an invoice restores its linked stock.
6. Stock In entries are recorded in the stock movement history.

Important:
- Only invoice lines linked by selecting an inventory item affect stock. Manually typed service/description rows do not affect inventory.
- Set a minimum stock greater than zero to enable low-stock alerting for that item.
- Existing customer, invoice, payment and item data is retained. Migration is additive and uses a PostgreSQL advisory lock so simultaneous Gunicorn workers do not race during schema creation/upgrades.
- Do NOT delete, reset, or recreate the Railway PostgreSQL database.

Invoice/printing:
- Keeps the v3.7 Multi Plaza reference invoice layout and the Original/Duplicate/Triplicate copies.
- Print page breaks are inserted only between selected copies; selecting one copy will not leave a trailing blank page.
- Print dialog should use A4, Portrait, Scale 100% (or Default), and disable browser headers/footers.
- Three selected copies intentionally print as three A4 pages; each copy is one page.

Deployment:
- Replace repository project files with this ZIP's project contents, commit and push.
- Railway redeploys from GitHub. Keep the existing DATABASE_URL variable and existing PostgreSQL service.
- Syntax and Jinja template parsing were checked locally. A live Railway deployment and physical printer output have not been verified from this environment.


VERSION 3.9 FIXES
- A4 invoice preview and print now use a fixed 210mm x 297mm page with zero browser page margins.
- One invoice copy is designed to print on exactly one A4 sheet; all three copies print as three separate A4 sheets.
- Invoice columns now use the full 190mm printable width; long customer addresses and descriptions wrap inside their cells.
- Inventory list has a Delete action. Items with invoice or stock movement history are protected to preserve old records.
- Purchase Entry has a top search field for item name and HSN; type to filter the item selector.
- No database reset is required.


VERSION 4.0 CHANGES
- Live item search on every invoice line: type any letters (for example "t") to filter all matching item names/HSN codes.
- Customer search on invoice form.
- Purchase Entry item search rebuilt to filter by item name and HSN.
- Invoice list search by invoice number, customer or date.
- Invoice inclusive-rate rounding now follows the supplied Multi Plaza paper example:
  Rs 2,500 at 18% -> taxable Rs 2,119; CGST Rs 190.50; SGST Rs 190.50; total Rs 2,500.
- Print page breaks now occur only between selected copies, preventing an unwanted trailing blank page.
- Invoice item table vertical space increased to better match the supplied A4 reference layout.

IMPORTANT: Keep the existing Railway PostgreSQL database. Do not reset or delete it.


v4.6: Invoice preview/print alignment update. Database reset ki zaroorat nahi.

v4.8 PRINT FIX:
- GitHub me ZIP ke project files replace karke commit/push karein.
- Railway redeploy hone dein.
- Database reset/delete na karein.
- Chrome print dialog: Paper A4, Portrait, Scale 100%/Default, Margins Default, Headers/Footers OFF.
- Pehle Original only print karke test karein.


V4.11 UPDATE:
- Stock In ke baad Business Analysis menu add hua hai.
- Analysis live PostgreSQL records se calculate hota hai; demo figures nahi.
- Mobile-friendly layout aur PWA Install App support add hai.
- Android Chrome mein website open karke menu se Install app / Add to Home screen karein.
- Database ya Railway volume reset/delete NA karein.
- Profit report abhi nahi dikhaya gaya kyunki Stock In mein purchase cost save nahi hota.


V4.12 UPDATE:
- Invoice list mein har invoice ke saamne Record payment aur WhatsApp Share.
- Invoice Preview ke neeche payment history aur Record New Payment form.
- WhatsApp share mein invoice number, customer, total, paid, balance aur invoice link jayega.
- Database schema change nahi hai. Existing Railway database ko reset nahi karna.
