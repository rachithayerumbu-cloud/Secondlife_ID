SecondLife ID - compact Flask project

Main source files:
app.py, database.py, templates\templates.html, style.css, script.js, recommend.py, requirements.txt

To run on Windows in VS Code:
1. Extract the ZIP and open the folder.
2. Open Terminal.
3. python -m venv .venv
4. .venv\Scripts\Activate.ps1
5. pip install -r requirements.txt
6. python app.py
7. Browse to http://127.0.0.1:5000

Register a seller account to add/edit items and record repairs. Register a buyer
account to browse and make demo purchases. Purchases mark the item sold and are
recorded in the database. Demo purchase is not a real payment.
The SQLite database and uploads folder are created during runtime.

Product stories can be added or updated from the seller's Add/Edit item form.
Repair records entered on the item page appear in the public product story
timeline. Available items listed for at least 15 days appear in the Second
Chance section; sellers can choose to discount them by editing the selling
price. The original listing price is retained for comparison, and no automatic
discount is applied. Existing listings begin their 15-day timer when this
database update is first applied because earlier versions did not store listing
dates.

SecondLife Rent
Register/sign in as a seller (the rental owner) and use "Rent an item" to create
a paid rental listing. The rental rate must be greater than zero; choose a
per-day, per-week, or per-month rate, duration limits, availability, and an
optional deposit. Rental listings and requests are stored separately from
products listed for sale.

Sign in as a buyer in a separate browser or private window, open the single
"Rent" tab, and submit a request from "Rent Products". The Rental dashboard is
within that same page. The owner must approve a request before the borrower can
use the demo payment button. The demo payment is only a local
simulation: it records "Demo payment complete" and transfers no money. Approved
date ranges are reserved to prevent overlapping rentals. Owners can mark an
active rental as returned from their dashboard; rental status and overdue days
are calculated from the stored dates.
