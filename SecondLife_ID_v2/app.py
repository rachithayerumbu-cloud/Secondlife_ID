import calendar, math, os, re, sqlite3, uuid
from datetime import date, datetime, timedelta
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from database import init_db, connect
from recommend import recommendation, score_item, smart_reuse_match

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'replace-this-local-demo-key')
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
init_db()

@app.context_processor
def shared():
    return {'user': session.get('user'), 'recommendation': recommendation}

def rows(sql, args=()):
    db=connect(); data=db.execute(sql,args).fetchall(); db.close(); return data

def one(sql,args=()):
    db=connect(); data=db.execute(sql,args).fetchone(); db.close(); return data

def item_with_history(item):
    if not item:
        return item
    data=dict(item)
    data['repair_count']=one('SELECT COUNT(*) AS count FROM repairs WHERE item_id=?',(item['id'],))['count']
    data['secondlife']=score_item(data)
    try:
        listed_at=datetime.fromisoformat(str(data.get('listed_at') or ''))
        if listed_at.tzinfo:
            listed_at=listed_at.astimezone().replace(tzinfo=None)
        age=datetime.now()-listed_at
        data['days_listed']=max(0,age.days)
        data['second_chance']=data.get('status')=='Available' and age.total_seconds() >= 15*24*60*60
    except ValueError:
        data['days_listed']=0
        data['second_chance']=False
    return data

RENTAL_UNITS = {'day': 'day', 'week': 'week', 'month': 'month'}
RENTAL_RESERVED_STATUSES = (
    'Approved – Awaiting Payment', 'Confirmed', 'Active',
    'Return Due', 'Overdue',
)
RENTAL_ACTIVE_STATUSES = ('Confirmed', 'Active', 'Return Due', 'Overdue')

def add_rental_duration(start, duration, price_type):
    if price_type == 'day':
        return start + timedelta(days=duration)
    if price_type == 'week':
        return start + timedelta(weeks=duration)
    month_index = start.month - 1 + duration
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)

def rental_product_data(product):
    data = dict(product)
    data['price_label'] = {'day': 'per day', 'week': 'per week', 'month': 'per month'}[data['price_type']]
    return data

def rental_status_for_dates(start_date, return_date, today=None):
    today = today or date.today()
    if start_date > today:
        return 'Confirmed'
    if return_date < today:
        return 'Overdue'
    if return_date == today:
        return 'Return Due'
    return 'Active'

def sync_rental_statuses():
    today = date.today().isoformat()
    db = connect()
    try:
        db.execute('''UPDATE rental_records
                      SET status=CASE
                          WHEN start_date>? THEN 'Confirmed'
                          WHEN expected_return_date<? THEN 'Overdue'
                          WHEN expected_return_date=? THEN 'Return Due'
                          ELSE 'Active'
                      END
                      WHERE status IN ('Confirmed','Active','Return Due','Overdue')
                      AND EXISTS (SELECT 1 FROM rental_payments p
                                  WHERE p.rental_id=rental_records.id
                                  AND p.status='Demo payment complete')''',
                   (today, today, today))
        db.commit()
    finally:
        db.close()

def rentals_for_user(user):
    if user['role'] == 'seller':
        where, user_id = 'r.owner_id=?', user['id']
    else:
        where, user_id = 'r.borrower_id=?', user['id']
    data = rows('''SELECT r.*,p.name AS product_name,p.photo AS product_photo,
                          pay.status AS payment_status,pay.total_amount
                   FROM rental_records r
                   JOIN rental_products p ON p.id=r.product_id
                   JOIN rental_payments pay ON pay.rental_id=r.id
                   WHERE ''' + where + ' ORDER BY r.start_date DESC,r.id DESC', (user_id,))
    today = date.today()
    rentals = []
    for row in data:
        item = dict(row)
        remaining = (date.fromisoformat(item['expected_return_date']) - today).days
        item['remaining_days'] = max(0, remaining)
        item['overdue_days'] = max(0, -remaining)
        rentals.append(item)
    return rentals

@app.route('/')
def dashboard():
    if not session.get('user'):
        return redirect(url_for('register'))
    user=session['user']; items=rows('SELECT * FROM items WHERE owner_id=? ORDER BY id DESC',(user['id'],))
    items=[item_with_history(x) for x in items]
    counts={'total':len(items),'reuse':sum(score_item(x)['label']=='VERY GOOD' for x in items),
            'repair':sum(score_item(x)['label']=='REPAIR & REUSE' for x in items),
            'recycle':sum(score_item(x)['label']=='RECYCLE' for x in items)}
    recent=items[:5]
    match_items=[]
    categories=rows("SELECT DISTINCT category FROM items WHERE status='Available' AND category IS NOT NULL AND category<>'' ORDER BY category")
    available=rows("SELECT items.*,users.username seller FROM items JOIN users ON users.id=items.owner_id WHERE items.status='Available'")
    available=[item_with_history(x) for x in available]
    if user['role']=='buyer':
        buyer_items=[product for product in available if product['owner_id']!=user['id']]
        if any(request.args.get(k) for k in ('category','budget','condition')):
            match_items=smart_reuse_match(buyer_items,request.args.get('category',''),request.args.get('budget',''),request.args.get('condition',''))
        else:
            match_items=buyer_items[:6]
            for product in match_items:
                product['match_reason']='Currently available and a practical choice for reuse.'
    second_chance_items=[product for product in available
                         if product['second_chance'] and
                         (product['owner_id']==user['id'] if user['role']=='seller' else product['owner_id']!=user['id'])]
    return render_template('templates.html',page='dashboard',counts=counts,items=items,recent=recent,
                           match_items=match_items,categories=categories,
                           second_chance_items=second_chance_items,
                           selected_category=request.args.get('category',''),
                           selected_budget=request.args.get('budget',''),
                           selected_condition=request.args.get('condition',''))

@app.route('/inventory')
def inventory():
    if not session.get('user'): return redirect(url_for('login'))
    items=[item_with_history(x) for x in rows('SELECT * FROM items WHERE owner_id=? ORDER BY id DESC',(session['user']['id'],))]
    return render_template('templates.html',page='inventory',items=items)

@app.route('/marketplace')
def market():
    q=request.args.get('q','').strip(); cat=request.args.get('category',''); cond=request.args.get('condition',''); sort=request.args.get('sort','new')
    sql="SELECT items.*,users.username seller FROM items JOIN users ON users.id=items.owner_id WHERE items.status='Available' AND items.owner_id != ?"
    args=[session.get('user',{}).get('id',-1)]
    if q: sql+=' AND (items.name LIKE ? OR items.category LIKE ? OR items.description LIKE ?)'; args += [f'%{q}%']*3
    if cat: sql+=' AND items.category=?'; args.append(cat)
    if cond: sql+=' AND items.condition=?'; args.append(cond)
    sql += ' ORDER BY items.id DESC' if sort=='new' else ' ORDER BY items.price ASC' if sort=='low' else ' ORDER BY items.price DESC'
    items=[item_with_history(x) for x in rows(sql,args)]
    cats=rows("SELECT DISTINCT category FROM items WHERE status='Available' ORDER BY category")
    return render_template('templates.html',page='market',items=items,categories=cats,q=q,cat=cat,cond=cond,sort=sort)

@app.route('/item/<int:item_id>')
def item_detail(item_id):
    item=one('SELECT items.*,users.username seller FROM items JOIN users ON users.id=items.owner_id WHERE items.id=?',(item_id,))
    if not item: flash('Item not found.'); return redirect(url_for('market'))
    history=rows('SELECT * FROM repairs WHERE item_id=? ORDER BY id DESC',(item_id,))
    item=item_with_history(item)
    return render_template('templates.html',page='detail',item=item,history=history,score=item['secondlife'])

@app.route('/register',methods=['GET','POST'])
def register():
    if request.method=='POST':
        name=request.form.get('username','').strip(); email=request.form.get('email','').strip().lower(); pw=request.form.get('password',''); role=request.form.get('role','buyer')
        if not name or not email or len(pw)<6 or role not in ('buyer','seller'): flash('Enter all fields. Password must be at least 6 characters.')
        else:
            db=connect()
            try: db.execute('INSERT INTO users(username,email,password,role) VALUES(?,?,?,?)',(name,email,generate_password_hash(pw),role)); db.commit(); flash('Account created. Please sign in.'); return redirect(url_for('login',email=email))
            except sqlite3.IntegrityError: flash('That email is already registered.')
            finally: db.close()
    return render_template('templates.html',page='register')

@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        email=request.form.get('email','').lower().strip()
        u=one('SELECT * FROM users WHERE email=?',(email,))
        if not u:
            flash('No account found with that email. Please register first.')
            return redirect(url_for('register',email=email))
        if check_password_hash(u['password'],request.form.get('password','')):
            session['user']={'id':u['id'],'username':u['username'],'role':u['role']}; flash('Welcome back!'); return redirect(url_for('dashboard'))
        flash('Password was incorrect. Please use the password entered during registration.')
    return render_template('templates.html',page='login')

@app.route('/logout')
def logout(): session.clear(); flash('You have logged out.'); return redirect(url_for('market'))

@app.route('/add',methods=['GET','POST'])
def add():
    if not session.get('user') or session['user']['role']!='seller': flash('Sign in using a seller account to list an item.'); return redirect(url_for('login'))
    if request.method=='POST':
        try: price=float(request.form.get('price','0')); age=int(request.form.get('age','0'))
        except ValueError: flash('Please enter a valid price and age.'); return redirect(url_for('add'))
        if price<0 or age<0:
            flash('Price and age cannot be negative.')
            return redirect(url_for('add'))
        try:
            original_price=float(request.form.get('original_price','0'))
        except ValueError:
            flash('Please enter a valid original price.')
            return redirect(url_for('add'))
        if original_price<=0:
            original_price=price
        if original_price<price:
            flash('Original price cannot be lower than the selling price.')
            return redirect(url_for('add'))
        purchase_year=request.form.get('purchase_year','').strip()
        try:
            purchase_year=int(purchase_year) if purchase_year else None
        except ValueError:
            flash('Please enter a valid purchase year.')
            return redirect(url_for('add'))
        if purchase_year is not None and not 1900<=purchase_year<=date.today().year:
            flash('Purchase year must be between 1900 and the current year.')
            return redirect(url_for('add'))
        photo=request.files.get('photo'); filename=''
        if photo and photo.filename:
            filename=secure_filename(photo.filename); filename=f'{session["user"]["id"]}_{filename}'; photo.save(os.path.join(app.config['UPLOAD_FOLDER'],filename))
        db=connect(); db.execute('INSERT INTO items(name,description,category,condition,age,price,original_price,owner_id,photo,status,purchase_year,previous_usage,selling_reason,listed_at,listed_price) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (request.form.get('name','').strip(),request.form.get('description',''),request.form.get('category',''),request.form.get('condition','Good'),age,price,original_price,session['user']['id'],filename,'Available',purchase_year,request.form.get('previous_usage','').strip(),request.form.get('selling_reason','').strip(),datetime.now().isoformat(timespec='seconds'),price)); db.commit(); db.close()
        flash('Item added to your collection.'); return redirect(url_for('inventory'))
    return render_template('templates.html',page='add')

@app.route('/edit/<int:item_id>',methods=['GET','POST'])
def edit(item_id):
    if not session.get('user') or session['user']['role']!='seller': return redirect(url_for('login'))
    item=one('SELECT * FROM items WHERE id=? AND owner_id=?',(item_id,session['user']['id']))
    if not item: flash('Listing not found.'); return redirect(url_for('inventory'))
    if request.method=='POST':
        try:
            age=int(request.form.get('age','0'))
            price=float(request.form.get('price','0'))
            original_price=float(request.form.get('original_price','0'))
            purchase_year_value=request.form.get('purchase_year','').strip()
            purchase_year=int(purchase_year_value) if purchase_year_value else None
        except (TypeError,ValueError):
            flash('Please enter a valid price and age.')
            return redirect(url_for('edit',item_id=item_id))
        if age<0 or price<0:
            flash('Price and age cannot be negative.')
            return redirect(url_for('edit',item_id=item_id))
        if original_price<=0:
            original_price=price
        if original_price<price:
            flash('Original price cannot be lower than the selling price.')
            return redirect(url_for('edit',item_id=item_id))
        if purchase_year is not None and not 1900<=purchase_year<=date.today().year:
            flash('Purchase year must be between 1900 and the current year.')
            return redirect(url_for('edit',item_id=item_id))
        db=connect(); db.execute('UPDATE items SET name=?,description=?,category=?,condition=?,age=?,price=?,original_price=?,purchase_year=?,previous_usage=?,selling_reason=? WHERE id=? AND owner_id=?',
        (request.form.get('name','').strip(),request.form.get('description',''),request.form.get('category',''),request.form.get('condition','Good'),age,price,original_price,purchase_year,request.form.get('previous_usage','').strip(),request.form.get('selling_reason','').strip(),item_id,session['user']['id'])); db.commit(); db.close(); flash('Item updated.'); return redirect(url_for('inventory'))
    return render_template('templates.html',page='edit',item=item)

@app.route('/repair/<int:item_id>',methods=['POST'])
def repair(item_id):
    if not session.get('user') or session['user']['role']!='seller': return redirect(url_for('login'))
    item=one('SELECT * FROM items WHERE id=? AND owner_id=?',(item_id,session['user']['id']))
    if not item: flash('Item not found.'); return redirect(url_for('inventory'))
    repair_date=request.form.get('date','').strip()
    if not repair_date:
        repair_date=date.today().isoformat()
    try:
        date.fromisoformat(repair_date)
    except ValueError:
        flash('Please enter a valid repair date.')
        return redirect(url_for('item_detail',item_id=item_id))
    try:
        cost_text=request.form.get('cost','').strip()
        cost=float(cost_text) if cost_text else 0.0
    except (TypeError,ValueError):
        flash('Please enter a valid repair cost.')
        return redirect(url_for('item_detail',item_id=item_id))
    if cost<0:
        flash('Repair cost cannot be negative.')
        return redirect(url_for('item_detail',item_id=item_id))
    description=request.form.get('description','').strip()
    if not description:
        flash('Please describe the repair.')
        return redirect(url_for('item_detail',item_id=item_id))
    db=connect(); db.execute('INSERT INTO repairs(item_id,date,description,cost) VALUES(?,?,?,?)',(item_id,repair_date,description,cost)); db.commit(); db.close(); flash('Repair history updated.'); return redirect(url_for('item_detail',item_id=item_id))

@app.route('/buy/<int:item_id>',methods=['POST'])
def buy(item_id):
    if not session.get('user') or session['user']['role']!='buyer': flash('Please sign in with a buyer account.'); return redirect(url_for('login'))
    db=connect(); item=db.execute("SELECT * FROM items WHERE id=? AND status='Available'",(item_id,)).fetchone()
    if not item: db.close(); flash('This item is no longer available.'); return redirect(url_for('market'))
    if item['owner_id']==session['user']['id']: db.close(); flash('You cannot buy your own item.'); return redirect(url_for('item_detail',item_id=item_id))
    if request.form.get('confirm_payment')!='1':
        db.close()
        return render_template('templates.html',page='checkout',item=item)
    cur=db.execute("UPDATE items SET status='Sold',buyer_id=? WHERE id=? AND status='Available'",(session['user']['id'],item_id))
    if cur.rowcount==1: db.execute('INSERT INTO purchases(item_id,buyer_id,seller_id,price) VALUES(?,?,?,?)',(item_id,session['user']['id'],item['owner_id'],item['price'])); db.commit(); flash('Demo payment complete. No real payment was taken.')
    else: db.rollback(); flash('Another buyer has already purchased it.')
    db.close(); return redirect(url_for('orders'))

@app.route('/orders')
def orders():
    if not session.get('user'): return redirect(url_for('login'))
    u=session['user']; sql='SELECT purchases.*,items.name,items.photo FROM purchases JOIN items ON items.id=purchases.item_id WHERE purchases.buyer_id=? ORDER BY purchases.id DESC'
    if u['role']=='seller': sql='SELECT purchases.*,items.name,items.photo FROM purchases JOIN items ON items.id=purchases.item_id WHERE purchases.seller_id=? ORDER BY purchases.id DESC'
    data=rows(sql,(u['id'],)); return render_template('templates.html',page='orders',orders=data)

@app.route('/rent-products')
@app.route('/rent')
def rent_products():
    q=request.args.get('q','').strip()
    sql='SELECT * FROM rental_products WHERE is_available=1'
    args=[]
    if q:
        sql+=' AND (name LIKE ? OR category LIKE ? OR description LIKE ?)'
        args.extend([f'%{q}%']*3)
    sql+=' ORDER BY created_at DESC,id DESC'
    products=[rental_product_data(product) for product in rows(sql,args)]
    user=session.get('user')
    rental_requests=[]
    rentals=[]
    if user:
        sync_rental_statuses()
        if user['role']=='seller':
            rental_requests=rows('''SELECT q.*,p.name AS product_name,p.photo AS product_photo,
                                          p.owner_id,u.username AS borrower_name
                                   FROM rental_requests q
                                   JOIN rental_products p ON p.id=q.product_id
                                   JOIN users u ON u.id=q.borrower_id
                                   WHERE p.owner_id=? ORDER BY q.created_at DESC,q.id DESC''',(user['id'],))
        else:
            rental_requests=rows('''SELECT q.*,p.name AS product_name,p.photo AS product_photo,
                                          p.owner_id,u.username AS owner_name
                                   FROM rental_requests q
                                   JOIN rental_products p ON p.id=q.product_id
                                   JOIN users u ON u.id=p.owner_id
                                   WHERE q.borrower_id=? ORDER BY q.created_at DESC,q.id DESC''',(user['id'],))
        rentals=rentals_for_user(user)
    return render_template('templates.html',page='rent_hub',products=products,q=q,
                           rental_requests=rental_requests,rentals=rentals)

def rental_product_form_values():
    name=request.form.get('name','').strip()
    description=request.form.get('description','').strip()
    category=request.form.get('category','').strip()
    condition=request.form.get('condition','').strip()
    price_type=request.form.get('price_type','').strip()
    try:
        rental_price=float(request.form.get('rental_price',''))
        deposit=float(request.form.get('deposit','0') or 0)
        min_duration=int(request.form.get('min_duration',''))
        max_duration=int(request.form.get('max_duration',''))
    except (TypeError,ValueError):
        return None, 'Enter valid rental prices and duration limits.'
    if not name or not description or not category or not condition:
        return None, 'Complete the product name, description, category, and condition.'
    if not math.isfinite(rental_price) or rental_price <= 0:
        return None, 'Rental price must be greater than zero. Free rentals are not available.'
    if not math.isfinite(deposit) or deposit < 0:
        return None, 'Security deposit cannot be negative.'
    if price_type not in RENTAL_UNITS:
        return None, 'Choose a valid rental price period.'
    if min_duration < 1 or max_duration < min_duration or max_duration > 3650:
        return None, 'Set valid minimum and maximum durations (up to 3650 periods).'
    values={
        'name':name,'description':description,'category':category,'condition':condition,
        'rental_price':round(rental_price,2),'price_type':price_type,
        'min_duration':min_duration,'max_duration':max_duration,
        'is_available':1 if request.form.get('is_available')=='1' else 0,
        'deposit':round(deposit,2),
    }
    return values, None

def store_rental_photo(photo, owner_id):
    if not photo or not photo.filename:
        return ''
    safe_name=secure_filename(photo.filename)
    if not safe_name:
        return ''
    filename=f'{owner_id}_{uuid.uuid4().hex}_{safe_name}'
    photo.save(os.path.join(app.config['UPLOAD_FOLDER'],filename))
    return filename

@app.route('/rent-products/add',methods=['GET','POST'])
def add_rental_product():
    if not session.get('user') or session['user']['role']!='seller':
        flash('Sign in with an owner (seller) account to list an item for rent.')
        return redirect(url_for('login'))
    if request.method=='POST':
        values,error=rental_product_form_values()
        photo=request.files.get('photo')
        if error or not photo or not photo.filename:
            flash(error or 'Choose a product image.')
            return redirect(url_for('add_rental_product'))
        values['photo']=store_rental_photo(photo,session['user']['id'])
        if not values['photo']:
            flash('Choose a valid image filename.')
            return redirect(url_for('add_rental_product'))
        db=connect()
        db.execute('''INSERT INTO rental_products
                      (owner_id,name,photo,description,category,condition,rental_price,price_type,
                       min_duration,max_duration,is_available,deposit)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
                   (session['user']['id'],values['name'],values['photo'],values['description'],
                    values['category'],values['condition'],values['rental_price'],values['price_type'],
                    values['min_duration'],values['max_duration'],values['is_available'],values['deposit']))
        db.commit(); db.close()
        flash('Rental listing added.')
        return redirect(url_for('rental_dashboard'))
    return render_template('templates.html',page='rental_form',product=None)

@app.route('/rent-products/<int:product_id>/edit',methods=['GET','POST'])
def edit_rental_product(product_id):
    if not session.get('user') or session['user']['role']!='seller':
        flash('Sign in with an owner (seller) account to edit rental listings.')
        return redirect(url_for('login'))
    product=one('SELECT * FROM rental_products WHERE id=? AND owner_id=?',
                (product_id,session['user']['id']))
    if not product:
        flash('Rental listing not found.')
        return redirect(url_for('rental_dashboard'))
    if request.method=='POST':
        values,error=rental_product_form_values()
        if error:
            flash(error)
            return redirect(url_for('edit_rental_product',product_id=product_id))
        uploaded=request.files.get('photo')
        photo=store_rental_photo(uploaded,session['user']['id']) if uploaded and uploaded.filename else product['photo']
        db=connect()
        db.execute('''UPDATE rental_products SET name=?,photo=?,description=?,category=?,condition=?,
                      rental_price=?,price_type=?,min_duration=?,max_duration=?,is_available=?,deposit=?,
                      updated_at=CURRENT_TIMESTAMP WHERE id=? AND owner_id=?''',
                   (values['name'],photo,values['description'],values['category'],values['condition'],
                    values['rental_price'],values['price_type'],values['min_duration'],values['max_duration'],
                    values['is_available'],values['deposit'],product_id,session['user']['id']))
        db.commit(); db.close()
        flash('Rental listing updated.')
        return redirect(url_for('rental_dashboard'))
    return render_template('templates.html',page='rental_form',product=rental_product_data(product))

@app.route('/rent-products/<int:product_id>')
def rental_product_detail(product_id):
    product=one('''SELECT p.*,u.username AS owner_name FROM rental_products p
                   JOIN users u ON u.id=p.owner_id WHERE p.id=?''',(product_id,))
    if not product:
        flash('Rental listing not found.')
        return redirect(url_for('rent_products'))
    profile=one('SELECT email FROM users WHERE id=?',(session['user']['id'],)) if session.get('user') else None
    return render_template('templates.html',page='rental_detail',
                           product=rental_product_data(product),today=date.today().isoformat(),
                           borrower_email=profile['email'] if profile else '',
                           borrower_name=session.get('user',{}).get('username',''))

def has_rental_conflict(db, product_id, start_date, return_date):
    placeholders=','.join('?' for _ in RENTAL_RESERVED_STATUSES)
    query='''SELECT 1 FROM rental_records
             WHERE product_id=? AND status IN ('''+placeholders+''')
             AND start_date < ? AND expected_return_date > ? LIMIT 1'''
    args=[product_id,*RENTAL_RESERVED_STATUSES,return_date,start_date]
    return db.execute(query,args).fetchone() is not None

@app.route('/rent-products/<int:product_id>/request',methods=['POST'])
def request_rental(product_id):
    if not session.get('user') or session['user']['role']!='buyer':
        flash('Sign in with a buyer account to request a paid rental.')
        return redirect(url_for('login'))
    product=one('SELECT * FROM rental_products WHERE id=? AND is_available=1',(product_id,))
    if not product:
        flash('This rental listing is unavailable.')
        return redirect(url_for('rent_products'))
    if product['owner_id']==session['user']['id']:
        flash('You cannot request to rent your own item.')
        return redirect(url_for('rental_product_detail',product_id=product_id))
    full_name=request.form.get('full_name','').strip()
    email=request.form.get('email','').strip().lower()
    phone=request.form.get('phone','').strip()
    message=request.form.get('message','').strip()
    try:
        start=date.fromisoformat(request.form.get('start_date','').strip())
        duration=int(request.form.get('duration',''))
    except (TypeError,ValueError):
        flash('Enter a valid start date and whole-number rental duration.')
        return redirect(url_for('rental_product_detail',product_id=product_id))
    digits=re.sub(r'\D','',phone)
    if not full_name or len(full_name)>100:
        flash('Enter your full name (up to 100 characters).')
    elif len(email)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):
        flash('Enter a valid email address.')
    elif not re.fullmatch(r'\+?[0-9][0-9\s().-]{5,24}',phone) or not 7<=len(digits)<=15:
        flash('Enter a valid phone number with 7 to 15 digits.')
    elif len(message)>1000:
        flash('The optional message must be 1000 characters or fewer.')
    elif start<date.today():
        flash('The rental start date cannot be in the past.')
    elif not product['min_duration']<=duration<=product['max_duration']:
        flash(f'Rental duration must be between {product["min_duration"]} and {product["max_duration"]} {product["price_type"]} periods.')
    else:
        expected_return=add_rental_duration(start,duration,product['price_type'])
        rental_amount=round(product['rental_price']*duration,2)
        db=connect()
        db.execute('BEGIN IMMEDIATE')
        current_product=db.execute('SELECT is_available FROM rental_products WHERE id=?',(product_id,)).fetchone()
        if not current_product or not current_product['is_available']:
            db.rollback(); db.close()
            flash('This rental listing is no longer available.')
            return redirect(url_for('rent_products'))
        if has_rental_conflict(db,product_id,start.isoformat(),expected_return.isoformat()):
            db.rollback()
            db.close()
            flash('Those dates overlap an approved rental. Choose different dates.')
            return redirect(url_for('rental_product_detail',product_id=product_id))
        db.execute('''INSERT INTO rental_requests
                      (product_id,borrower_id,full_name,email,phone,start_date,expected_return_date,
                       duration,price_type,unit_price,rental_amount,deposit_amount,message)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                   (product_id,session['user']['id'],full_name,email,phone,start.isoformat(),
                    expected_return.isoformat(),duration,product['price_type'],product['rental_price'],
                    rental_amount,product['deposit'],message))
        db.commit(); db.close()
        flash('Rental request sent. It is not confirmed until the owner approves it.')
        return redirect(url_for('rental_dashboard'))
    return redirect(url_for('rental_product_detail',product_id=product_id))

@app.route('/rentals')
def rental_dashboard():
    if not session.get('user'):
        return redirect(url_for('login'))
    return redirect(url_for('rent_products')+'#rental-dashboard')

@app.route('/rental-requests/<int:request_id>/approve',methods=['POST'])
def approve_rental_request(request_id):
    if not session.get('user') or session['user']['role']!='seller':
        flash('Only the item owner can approve rental requests.')
        return redirect(url_for('rental_dashboard'))
    db=connect()
    db.execute('BEGIN IMMEDIATE')
    rental_request=db.execute('''SELECT q.*,p.owner_id,p.is_available
                                 FROM rental_requests q
                                 JOIN rental_products p ON p.id=q.product_id
                                 WHERE q.id=?''',(request_id,)).fetchone()
    if not rental_request or rental_request['owner_id']!=session['user']['id']:
        db.rollback(); db.close()
        flash('Rental request not found.')
        return redirect(url_for('rental_dashboard'))
    if rental_request['status']!='Pending Approval':
        db.rollback(); db.close()
        flash('This request has already been processed.')
        return redirect(url_for('rental_dashboard'))
    if not rental_request['is_available']:
        db.rollback(); db.close()
        flash('This rental listing is unavailable and cannot be approved.')
        return redirect(url_for('rental_dashboard'))
    if rental_request['start_date']<date.today().isoformat():
        db.rollback(); db.close()
        flash('This request has expired because its start date has passed.')
        return redirect(url_for('rental_dashboard'))
    if has_rental_conflict(db,rental_request['product_id'],
                           rental_request['start_date'],rental_request['expected_return_date']):
        db.rollback(); db.close()
        flash('This request overlaps an approved rental and cannot be accepted.')
        return redirect(url_for('rental_dashboard'))
    db.execute("UPDATE rental_requests SET status='Approved – Awaiting Payment' WHERE id=?",
               (request_id,))
    cursor=db.execute('''INSERT INTO rental_records
                         (request_id,product_id,owner_id,borrower_id,full_name,email,phone,start_date,
                          expected_return_date,duration,price_type,unit_price,rental_amount,deposit_amount,
                          message,status)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'Approved – Awaiting Payment')''',
                      (request_id,rental_request['product_id'],rental_request['owner_id'],
                       rental_request['borrower_id'],rental_request['full_name'],rental_request['email'],
                       rental_request['phone'],rental_request['start_date'],
                       rental_request['expected_return_date'],rental_request['duration'],
                       rental_request['price_type'],rental_request['unit_price'],
                       rental_request['rental_amount'],rental_request['deposit_amount'],
                       rental_request['message']))
    rental_id=cursor.lastrowid
    db.execute('''INSERT INTO rental_payments(rental_id,rental_amount,deposit_amount,total_amount)
                  VALUES(?,?,?,?)''',
               (rental_id,rental_request['rental_amount'],rental_request['deposit_amount'],
                round(rental_request['rental_amount']+rental_request['deposit_amount'],2)))
    db.commit(); db.close()
    flash('Request approved. The borrower must complete the labelled demo payment to confirm.')
    return redirect(url_for('rental_dashboard'))

@app.route('/rental-requests/<int:request_id>/reject',methods=['POST'])
def reject_rental_request(request_id):
    if not session.get('user') or session['user']['role']!='seller':
        flash('Only the item owner can reject rental requests.')
        return redirect(url_for('rental_dashboard'))
    db=connect()
    cursor=db.execute('''UPDATE rental_requests SET status='Rejected'
                         WHERE id=? AND status='Pending Approval'
                         AND product_id IN (SELECT id FROM rental_products WHERE owner_id=?)''',
                      (request_id,session['user']['id']))
    db.commit(); db.close()
    flash('Rental request rejected.' if cursor.rowcount else 'Pending request not found for your listings.')
    return redirect(url_for('rental_dashboard'))

@app.route('/rental-requests/<int:request_id>/cancel',methods=['POST'])
def cancel_rental_request(request_id):
    if not session.get('user') or session['user']['role']!='buyer':
        flash('Sign in with a buyer account to cancel your request.')
        return redirect(url_for('login'))
    db=connect()
    cursor=db.execute("UPDATE rental_requests SET status='Cancelled' WHERE id=? AND borrower_id=? AND status='Pending Approval'",
                      (request_id,session['user']['id']))
    db.commit(); db.close()
    flash('Pending rental request cancelled.' if cursor.rowcount else 'Only your pending requests can be cancelled.')
    return redirect(url_for('rental_dashboard'))

@app.route('/rentals/<int:rental_id>/demo-payment',methods=['POST'])
def demo_rental_payment(rental_id):
    if not session.get('user') or session['user']['role']!='buyer':
        flash('Sign in with the borrower account to complete the demo payment.')
        return redirect(url_for('login'))
    db=connect()
    db.execute('BEGIN IMMEDIATE')
    rental=db.execute('''SELECT r.*,p.status AS payment_status
                         FROM rental_records r JOIN rental_payments p ON p.rental_id=r.id
                         WHERE r.id=? AND r.borrower_id=?''',
                      (rental_id,session['user']['id'])).fetchone()
    if not rental or rental['status']!='Approved – Awaiting Payment' or rental['payment_status']!='Unpaid':
        db.rollback(); db.close()
        flash('This rental is not awaiting your demo payment.')
        return redirect(url_for('rental_dashboard'))
    status=rental_status_for_dates(date.fromisoformat(rental['start_date']),
                                   date.fromisoformat(rental['expected_return_date']))
    db.execute("UPDATE rental_payments SET status='Demo payment complete',completed_at=CURRENT_TIMESTAMP WHERE rental_id=? AND status='Unpaid'",
               (rental_id,))
    db.execute('''UPDATE rental_records SET status=?,confirmed_at=CURRENT_TIMESTAMP WHERE id=?''',
               (status,rental_id))
    db.execute("UPDATE rental_requests SET status='Confirmed' WHERE id=?",(rental['request_id'],))
    db.commit(); db.close()
    flash('Demo payment recorded. No real money was transferred.')
    return redirect(url_for('rental_dashboard'))

@app.route('/rentals/<int:rental_id>/cancel',methods=['POST'])
def cancel_approved_rental(rental_id):
    if not session.get('user') or session['user']['role']!='buyer':
        flash('Sign in with the borrower account to cancel this rental.')
        return redirect(url_for('login'))
    db=connect()
    db.execute('BEGIN IMMEDIATE')
    rental=db.execute('''SELECT r.request_id,p.status AS payment_status
                         FROM rental_records r JOIN rental_payments p ON p.rental_id=r.id
                         WHERE r.id=? AND r.borrower_id=? AND r.status='Approved – Awaiting Payment' ''',
                      (rental_id,session['user']['id'])).fetchone()
    if not rental or rental['payment_status']!='Unpaid':
        db.rollback(); db.close()
        flash('Only your approved, unpaid rentals can be cancelled.')
        return redirect(url_for('rental_dashboard'))
    db.execute("UPDATE rental_records SET status='Cancelled' WHERE id=?",(rental_id,))
    db.execute("UPDATE rental_requests SET status='Cancelled' WHERE id=?",(rental['request_id'],))
    db.commit(); db.close()
    flash('Approved rental cancelled before demo payment.')
    return redirect(url_for('rental_dashboard'))

@app.route('/rentals/<int:rental_id>/returned',methods=['POST'])
def mark_rental_returned(rental_id):
    if not session.get('user') or session['user']['role']!='seller':
        flash('Only the rental owner can mark an item as returned.')
        return redirect(url_for('rental_dashboard'))
    db=connect()
    cursor=db.execute('''UPDATE rental_records SET status='Returned',returned_at=CURRENT_TIMESTAMP
                         WHERE id=? AND owner_id=? AND status IN (?,?,?,?)
                         AND EXISTS (SELECT 1 FROM rental_payments p WHERE p.rental_id=rental_records.id
                                     AND p.status='Demo payment complete')''',
                      (rental_id,session['user']['id'],*RENTAL_ACTIVE_STATUSES))
    db.commit(); db.close()
    flash('Rental marked returned.' if cursor.rowcount else 'No active paid rental was found for your account.')
    return redirect(url_for('rental_dashboard'))

@app.route('/uploads/<filename>')
def uploaded(filename): return send_file(os.path.join(app.config['UPLOAD_FOLDER'],filename))
@app.route('/style.css')
def css(): return send_file(os.path.join(os.path.dirname(os.path.abspath(__file__)),'style.css'),mimetype='text/css')
@app.route('/script.js')
def js(): return send_file(os.path.join(os.path.dirname(os.path.abspath(__file__)),'script.js'),mimetype='text/javascript')
if __name__=='__main__': app.run(debug=True)
