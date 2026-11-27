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
