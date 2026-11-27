import sqlite3
import os
DB=os.path.join(os.path.dirname(os.path.abspath(__file__)),'secondlife.db')
def connect():
    c=sqlite3.connect(DB, timeout=10); c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c
def init_db():
    c=connect(); c.executescript('''
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT NOT NULL,email TEXT UNIQUE NOT NULL,password TEXT NOT NULL,role TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY,name TEXT NOT NULL,description TEXT,category TEXT,condition TEXT,age INTEGER DEFAULT 0,price REAL DEFAULT 0,owner_id INTEGER,photo TEXT,status TEXT DEFAULT 'Available',buyer_id INTEGER,original_price REAL,purchase_year INTEGER,previous_usage TEXT,selling_reason TEXT,listed_at TEXT,listed_price REAL);
    CREATE TABLE IF NOT EXISTS repairs(id INTEGER PRIMARY KEY,item_id INTEGER,date TEXT,description TEXT,cost REAL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS purchases(id INTEGER PRIMARY KEY,item_id INTEGER,buyer_id INTEGER,seller_id INTEGER,price REAL,purchased_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS rental_products(
        id INTEGER PRIMARY KEY,
        owner_id INTEGER NOT NULL REFERENCES users(id),
        name TEXT NOT NULL,
        photo TEXT NOT NULL DEFAULT '',
        description TEXT NOT NULL,
        category TEXT NOT NULL,
        condition TEXT NOT NULL,
        rental_price REAL NOT NULL CHECK(rental_price > 0),
        price_type TEXT NOT NULL CHECK(price_type IN ('day','week','month')),
        min_duration INTEGER NOT NULL CHECK(min_duration > 0),
        max_duration INTEGER NOT NULL CHECK(max_duration >= min_duration),
        is_available INTEGER NOT NULL DEFAULT 1 CHECK(is_available IN (0,1)),
        deposit REAL NOT NULL DEFAULT 0 CHECK(deposit >= 0),
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS rental_requests(
        id INTEGER PRIMARY KEY,
        product_id INTEGER NOT NULL REFERENCES rental_products(id),
        borrower_id INTEGER NOT NULL REFERENCES users(id),
        full_name TEXT NOT NULL,
        email TEXT NOT NULL,
        phone TEXT NOT NULL,
        start_date TEXT NOT NULL,
        expected_return_date TEXT NOT NULL,
        duration INTEGER NOT NULL CHECK(duration > 0),
        price_type TEXT NOT NULL CHECK(price_type IN ('day','week','month')),
        unit_price REAL NOT NULL CHECK(unit_price > 0),
        rental_amount REAL NOT NULL CHECK(rental_amount > 0),
        deposit_amount REAL NOT NULL DEFAULT 0 CHECK(deposit_amount >= 0),
        message TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'Pending Approval',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS rental_records(
        id INTEGER PRIMARY KEY,
        request_id INTEGER NOT NULL UNIQUE REFERENCES rental_requests(id),
        product_id INTEGER NOT NULL REFERENCES rental_products(id),
        owner_id INTEGER NOT NULL REFERENCES users(id),
        borrower_id INTEGER NOT NULL REFERENCES users(id),
        full_name TEXT NOT NULL,
        email TEXT NOT NULL,
        phone TEXT NOT NULL,
        start_date TEXT NOT NULL,
        expected_return_date TEXT NOT NULL,
        duration INTEGER NOT NULL CHECK(duration > 0),
        price_type TEXT NOT NULL CHECK(price_type IN ('day','week','month')),
        unit_price REAL NOT NULL CHECK(unit_price > 0),
        rental_amount REAL NOT NULL CHECK(rental_amount > 0),
        deposit_amount REAL NOT NULL DEFAULT 0 CHECK(deposit_amount >= 0),
        message TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'Approved – Awaiting Payment',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        confirmed_at TEXT,
        returned_at TEXT
    );
    CREATE TABLE IF NOT EXISTS rental_payments(
        id INTEGER PRIMARY KEY,
        rental_id INTEGER NOT NULL UNIQUE REFERENCES rental_records(id),
        rental_amount REAL NOT NULL CHECK(rental_amount > 0),
        deposit_amount REAL NOT NULL DEFAULT 0 CHECK(deposit_amount >= 0),
        total_amount REAL NOT NULL CHECK(total_amount > 0),
        status TEXT NOT NULL DEFAULT 'Unpaid',
        payment_method TEXT NOT NULL DEFAULT 'DEMO',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        completed_at TEXT,
        gateway_reference TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_rental_products_available ON rental_products(is_available, created_at);
    CREATE INDEX IF NOT EXISTS idx_rental_requests_product_status ON rental_requests(product_id, status);
    CREATE INDEX IF NOT EXISTS idx_rental_records_product_dates ON rental_records(product_id, start_date, expected_return_date, status);
    CREATE INDEX IF NOT EXISTS idx_rental_records_owner ON rental_records(owner_id, status);
    CREATE INDEX IF NOT EXISTS idx_rental_records_borrower ON rental_records(borrower_id, status);
    ''')
    columns={row[1] for row in c.execute('PRAGMA table_info(items)').fetchall()}
    migrations={
        'original_price':'REAL',
        'purchase_year':'INTEGER',
        'previous_usage':'TEXT',
        'selling_reason':'TEXT',
        'listed_at':'TEXT',
        'listed_price':'REAL',
    }
    for column, definition in migrations.items():
        if column not in columns:
            c.execute('ALTER TABLE items ADD COLUMN '+column+' '+definition)
    c.execute('UPDATE items SET original_price=price WHERE original_price IS NULL')
    c.execute('UPDATE items SET listed_price=price WHERE listed_price IS NULL')
    c.execute("UPDATE items SET listed_at=CURRENT_TIMESTAMP WHERE listed_at IS NULL OR listed_at=''")
    c.commit(); c.close()
