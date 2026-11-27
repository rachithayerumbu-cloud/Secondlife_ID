import os, csv, io, sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from database import init_db, connect
from recommend import recommendation, score_item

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

@app.route('/')
def dashboard():
    if not session.get('user'):
        return redirect(url_for('register'))
    user=session['user']; items=rows('SELECT * FROM items WHERE owner_id=? ORDER BY id DESC',(user['id'],))
    counts={'total':len(items),'reuse':sum(score_item(x)['label']=='READY TO REUSE' for x in items),
            'repair':sum(score_item(x)['label']=='REPAIR & REUSE' for x in items),
            'recycle':sum(score_item(x)['label']=='RECYCLE' for x in items)}
    recent=items[:5]
    return render_template('templates.html',page='dashboard',counts=counts,items=items,recent=recent)

@app.route('/inventory')
def inventory():
    if not session.get('user'): return redirect(url_for('login'))
    items=rows('SELECT * FROM items WHERE owner_id=? ORDER BY id DESC',(session['user']['id'],))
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
    items=rows(sql,args); cats=rows("SELECT DISTINCT category FROM items WHERE status='Available' ORDER BY category")
    return render_template('templates.html',page='market',items=items,categories=cats,q=q,cat=cat,cond=cond,sort=sort)

@app.route('/item/<int:item_id>')
def item_detail(item_id):
    item=one('SELECT items.*,users.username seller FROM items JOIN users ON users.id=items.owner_id WHERE items.id=?',(item_id,))
    if not item: flash('Item not found.'); return redirect(url_for('market'))
    history=rows('SELECT * FROM repairs WHERE item_id=? ORDER BY id DESC',(item_id,))
    return render_template('templates.html',page='detail',item=item,history=history,score=score_item(item))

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
        photo=request.files.get('photo'); filename=''
        if photo and photo.filename:
            filename=secure_filename(photo.filename); filename=f'{session["user"]["id"]}_{filename}'; photo.save(os.path.join(app.config['UPLOAD_FOLDER'],filename))
        db=connect(); db.execute('INSERT INTO items(name,description,category,condition,age,price,owner_id,photo,status) VALUES(?,?,?,?,?,?,?,?,?)',
        (request.form.get('name','').strip(),request.form.get('description',''),request.form.get('category',''),request.form.get('condition','Good'),age,price,session['user']['id'],filename,'Available')); db.commit(); db.close()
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
        except (TypeError,ValueError):
            flash('Please enter a valid price and age.')
            return redirect(url_for('edit',item_id=item_id))
        if age<0 or price<0:
            flash('Price and age cannot be negative.')
            return redirect(url_for('edit',item_id=item_id))
        db=connect(); db.execute('UPDATE items SET name=?,description=?,category=?,condition=?,age=?,price=? WHERE id=? AND owner_id=?',
        (request.form.get('name','').strip(),request.form.get('description',''),request.form.get('category',''),request.form.get('condition','Good'),age,price,item_id,session['user']['id'])); db.commit(); db.close(); flash('Item updated.'); return redirect(url_for('inventory'))
    return render_template('templates.html',page='edit',item=item)

@app.route('/repair/<int:item_id>',methods=['POST'])
def repair(item_id):
    if not session.get('user') or session['user']['role']!='seller': return redirect(url_for('login'))
    item=one('SELECT * FROM items WHERE id=? AND owner_id=?',(item_id,session['user']['id']))
    if not item: flash('Item not found.'); return redirect(url_for('inventory'))
    try:
        cost=float(request.form.get('cost','0'))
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
    db=connect(); db.execute('INSERT INTO repairs(item_id,date,description,cost) VALUES(?,?,?,?)',(item_id,request.form.get('date',''),description,cost)); db.commit(); db.close(); flash('Repair history updated.'); return redirect(url_for('item_detail',item_id=item_id))

@app.route('/buy/<int:item_id>',methods=['POST'])
def buy(item_id):
    if not session.get('user') or session['user']['role']!='buyer': flash('Please sign in with a buyer account.'); return redirect(url_for('login'))
    db=connect(); item=db.execute("SELECT * FROM items WHERE id=? AND status='Available'",(item_id,)).fetchone()
    if not item: db.close(); flash('This item is no longer available.'); return redirect(url_for('market'))
    if item['owner_id']==session['user']['id']: db.close(); flash('You cannot buy your own item.'); return redirect(url_for('item_detail',item_id=item_id))
    cur=db.execute("UPDATE items SET status='Sold',buyer_id=? WHERE id=? AND status='Available'",(session['user']['id'],item_id))
    if cur.rowcount==1: db.execute('INSERT INTO purchases(item_id,buyer_id,seller_id,price) VALUES(?,?,?,?)',(item_id,session['user']['id'],item['owner_id'],item['price'])); db.commit(); flash('Demo purchase complete. No real payment was taken.')
    else: db.rollback(); flash('Another buyer has already purchased it.')
    db.close(); return redirect(url_for('orders'))

@app.route('/orders')
def orders():
    if not session.get('user'): return redirect(url_for('login'))
    u=session['user']; sql='SELECT purchases.*,items.name,items.photo FROM purchases JOIN items ON items.id=purchases.item_id WHERE buyer_id=? ORDER BY purchases.id DESC'
    if u['role']=='seller': sql='SELECT purchases.*,items.name,items.photo FROM purchases JOIN items ON items.id=purchases.item_id WHERE seller_id=? ORDER BY purchases.id DESC'
    data=rows(sql,(u['id'],)); return render_template('templates.html',page='orders',orders=data)

@app.route('/export')
def export():
    if not session.get('user'): return redirect(url_for('login'))
    items=rows('SELECT * FROM items WHERE owner_id=?',(session['user']['id'],)); out=io.StringIO(); w=csv.writer(out); w.writerow(['Item','Category','Condition','Age (years)','Price','Status','Recommendation'])
    for i in items: w.writerow([i['name'],i['category'],i['condition'],i['age'],i['price'],i['status'],recommendation(i)])
    b=io.BytesIO(out.getvalue().encode('utf-8')); b.seek(0); return send_file(b,mimetype='text/csv',as_attachment=True,download_name='secondlife_items.csv')

@app.route('/uploads/<filename>')
def uploaded(filename): return send_file(os.path.join(app.config['UPLOAD_FOLDER'],filename))
@app.route('/style.css')
def css(): return send_file(os.path.join(os.path.dirname(os.path.abspath(__file__)),'style.css'),mimetype='text/css')
@app.route('/script.js')
def js(): return send_file(os.path.join(os.path.dirname(os.path.abspath(__file__)),'script.js'),mimetype='text/javascript')
if __name__=='__main__': app.run(debug=True)
