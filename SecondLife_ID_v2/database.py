import sqlite3
import os
DB=os.path.join(os.path.dirname(os.path.abspath(__file__)),'secondlife.db')
def connect():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
def init_db():
    c=connect(); c.executescript('''
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT NOT NULL,email TEXT UNIQUE NOT NULL,password TEXT NOT NULL,role TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY,name TEXT NOT NULL,description TEXT,category TEXT,condition TEXT,age INTEGER DEFAULT 0,price REAL DEFAULT 0,owner_id INTEGER,photo TEXT,status TEXT DEFAULT 'Available',buyer_id INTEGER);
    CREATE TABLE IF NOT EXISTS repairs(id INTEGER PRIMARY KEY,item_id INTEGER,date TEXT,description TEXT,cost REAL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS purchases(id INTEGER PRIMARY KEY,item_id INTEGER,buyer_id INTEGER,seller_id INTEGER,price REAL,purchased_at TEXT DEFAULT CURRENT_TIMESTAMP);
    '''); c.commit(); c.close()
