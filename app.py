import os
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path

from flask import Flask, abort, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ['ERP_SECRET_KEY']
app.config.update(SESSION_COOKIE_SAMESITE='Lax',
                  SESSION_COOKIE_SECURE=os.getenv('ERP_HTTPS') == '1')
database = Path(os.getenv('ERP_DB', 'erp.sqlite3'))

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    name TEXT PRIMARY KEY, password TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('hospital','distributor','admin'))
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY, owner TEXT NOT NULL REFERENCES accounts(name),
    name TEXT NOT NULL, stock INTEGER NOT NULL CHECK(stock >= 0),
    price INTEGER NOT NULL CHECK(price > 0)
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY, hospital TEXT NOT NULL REFERENCES accounts(name),
    product INTEGER NOT NULL REFERENCES products(id),
    units INTEGER NOT NULL CHECK(units > 0), unit_price INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'Placed' CHECK(status IN ('Placed','Dispatched','Delivered'))
);
"""


def connect():
    db = sqlite3.connect(database, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


@app.cli.command('init-demo')
def init_demo():
    """Create a local sandbox with sample accounts and stock."""
    with closing(connect()) as db, db:
        db.executescript(SCHEMA)
        for role in ('hospital', 'distributor', 'admin'):
            password = secrets.token_urlsafe(16)
            result = db.execute('INSERT OR IGNORE INTO accounts VALUES (?, ?, ?)',
                                (role, generate_password_hash(password), role))
            if result.rowcount:
                print(f'{role}: {password}')
        db.execute("""INSERT INTO products(owner,name,stock,price)
                      SELECT 'distributor','Gloves (box)',60,850
                      WHERE NOT EXISTS(SELECT 1 FROM products)""")


@app.before_request
def check_form():
    if request.method == 'POST':
        token = session.get('csrf')
        if not token or not secrets.compare_digest(token, request.form.get('csrf', '')):
            abort(400, 'Invalid form token')


@app.get('/health')
def health():
    with closing(connect()) as db:
        try:
            db.execute('SELECT name FROM accounts LIMIT 1')
        except sqlite3.Error:
            return {'ready': False}, 503
    return {'ready': True}


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        with closing(connect()) as db:
            row = db.execute('SELECT * FROM accounts WHERE name=?',
                             (request.form.get('name'),)).fetchone()
        if row is None or not check_password_hash(row['password'], request.form.get('password', '')):
            return render_template('home.html', error='Invalid username or password'), 401
        session.clear()
        session.update(name=row['name'], role=row['role'], csrf=secrets.token_urlsafe())
        return redirect(url_for('home'))
    session.setdefault('csrf', secrets.token_urlsafe())
    return render_template('home.html')


@app.post('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.get('/')
def home():
    role, name = session.get('role'), session.get('name')
    if not role:
        return redirect(url_for('login'))
    with closing(connect()) as db:
        products = db.execute('SELECT * FROM products ORDER BY name').fetchall()
        filters = {'admin': '', 'hospital': ' WHERE o.hospital=?', 'distributor': ' WHERE p.owner=?'}
        orders = db.execute('SELECT o.*,p.name AS product_name FROM orders o JOIN products p ON p.id=o.product'
                            + filters[role] + ' ORDER BY o.id DESC',
                            () if role == 'admin' else (name,)).fetchall()
    return render_template('home.html', products=products, orders=orders)


def positive(field, minimum=1):
    try:
        value = int(request.form[field])
    except (ValueError, KeyError):
        abort(400, f'Enter a whole number for {field}')
    if not minimum <= value <= 1_000_000:
        abort(400, f'{field} is out of range')
    return value


@app.post('/products')
def add_product():
    if session.get('role') != 'distributor':
        abort(403)
    name = request.form.get('name', '').strip()
    if not 1 <= len(name) <= 100:
        abort(400, 'Enter a product name up to 100 characters')
    with closing(connect()) as db, db:
        db.execute('INSERT INTO products(owner,name,stock,price) VALUES (?,?,?,?)',
                   (session['name'], name, positive('stock', 0), positive('price')))
    return redirect(url_for('home'))


@app.post('/products/<int:product>/restock')
def restock(product):
    if session.get('role') != 'distributor':
        abort(403)
    with closing(connect()) as db, db:
        result = db.execute('UPDATE products SET stock=stock+? WHERE id=? AND owner=?',
                            (positive('units'), product, session['name']))
        if not result.rowcount:
            abort(404)
    return redirect(url_for('home'))


@app.post('/products/<int:product>/order')
def order(product):
    if session.get('role') != 'hospital':
        abort(403)
    units = positive('units')
    with closing(connect()) as db, db:
        result = db.execute('UPDATE products SET stock=stock-? WHERE id=? AND stock>=?',
                            (units, product, units))
        if not result.rowcount:
            abort(409, 'Product unavailable or insufficient stock')
        db.execute("""INSERT INTO orders(hospital,product,units,unit_price)
                      SELECT ?, id, ?, price FROM products WHERE id=?""",
                   (session['name'], units, product))
    return redirect(url_for('home'))


@app.post('/orders/<int:order_id>/advance')
def advance(order_id):
    if session.get('role') != 'distributor':
        abort(403)
    previous = request.form.get('status')
    next_status = {'Placed': 'Dispatched', 'Dispatched': 'Delivered'}.get(previous)
    if next_status is None:
        abort(400)
    with closing(connect()) as db, db:
        result = db.execute("""UPDATE orders SET status=? WHERE id=? AND status=?
                            AND product IN (SELECT id FROM products WHERE owner=?)""",
                            (next_status, order_id, previous, session['name']))
        if not result.rowcount:
            abort(409, 'Order is unavailable or its status has already changed')
    return redirect(url_for('home'))
