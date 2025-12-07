# app.py - Serveur Flask pour le site Obsidian Flow

from flask import Flask, render_template, redirect, url_for, request, session, flash, g, send_file
from functools import wraps
import sqlite3
import os
import secrets 

# --- 1. Configuration de l'Application ---
app = Flask(__name__)
app.secret_key = secrets.token_hex(16) 
DATABASE = 'users.db'

# CHEMIN CORRIGÉ: Obtient le chemin absolu du répertoire 'files' quel que soit l'emplacement de app.py.
DOWNLOADS_DIR = os.path.join(os.path.abspath(os.path.dirname(__file__)), 'files')

# --- 2. Fonctions de la Base de Données (SQLite) ---

def get_db():
    """Ouvre une connexion à la base de données (SQLite)."""
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row 
    return db

@app.teardown_appcontext
def close_connection(exception):
    """Ferme la connexion à la base de données à la fin de la requête."""
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    """Initialise les tables de la base de données et insère le super-admin."""
    with app.app_context():
        db = get_db()
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS stats (
                name TEXT PRIMARY KEY,
                count INTEGER NOT NULL DEFAULT 0
            );
        """)
        
        # Insertion du super-admin au démarrage si non existant
        cursor = db.execute("SELECT id FROM users WHERE email='huggyjumper@gmail.com'")
        if cursor.fetchone() is None:
            # Mot de passe de démo: 'admin_123'
            db.execute(
                "INSERT INTO users (email, password, is_admin) VALUES (?, ?, ?)",
                ('huggyjumper@gmail.com', 'admin_123', 1) 
            )
        
        # Initialisation des statistiques
        if db.execute("SELECT name FROM stats WHERE name='downloads_windows'").fetchone() is None:
            db.execute("INSERT INTO stats (name, count) VALUES (?, ?)", ('downloads_windows', 0))
            db.execute("INSERT INTO stats (name, count) VALUES (?, ?)", ('downloads_android', 0))
            
        db.commit()

# --- 3. Décorateurs et Logique d'Admin ---

connected_users = set() 

def login_required(f):
    """Décorateur pour exiger qu'un utilisateur soit connecté."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('user_email'):
            flash("Veuillez vous connecter pour télécharger Obsidian Flow.", "danger")
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    """Décorateur pour exiger le statut d'administrateur."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user_email = session.get('user_email')
        db = get_db()
        cursor = db.execute("SELECT is_admin FROM users WHERE email=?", (user_email,))
        user_data = cursor.fetchone()
        
        if not user_email or not user_data or user_data['is_admin'] != 1:
            flash("Accès refusé. Vous devez être administrateur.", "danger")
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

# --- 4. Routes du Site ---

@app.route('/')
def index():
    """Page d'accueil."""
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    """Inscription."""
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        try:
            db = get_db()
            db.execute("INSERT INTO users (email, password) VALUES (?, ?)", (email, password))
            db.commit()
            flash('Compte créé avec succès. Veuillez vous connecter.', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Cet email est déjà utilisé.', 'danger')
        
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    """Connexion."""
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        
        db = get_db()
        cursor = db.execute("SELECT password FROM users WHERE email=?", (email,))
        user_data = cursor.fetchone()
        
        if user_data and user_data['password'] == password: 
            session['user_email'] = email
            connected_users.add(email)
            flash(f'Connexion réussie en tant que {email}!', 'success')
            return redirect(url_for('index'))
        else:
            flash('Email ou mot de passe incorrect.', 'danger')
            
    return render_template('login.html')

@app.route('/logout')
def logout():
    """Déconnexion."""
    user_email = session.pop('user_email', None)
    if user_email:
        connected_users.discard(user_email)
        flash('Vous avez été déconnecté.', 'info')
    return redirect(url_for('index'))

@app.route('/download/windows')
@login_required 
def download_windows():
    """Incrémente le compteur de téléchargement Windows ET sert le fichier."""
    
    # 1. Mise à jour du compteur
    db = get_db()
    db.execute("UPDATE stats SET count = count + 1 WHERE name='downloads_windows'")
    db.commit()
    
    # 2. Servir le fichier
    file_name = 'ObsidianFlow_Setup.exe' 
    file_path = os.path.join(DOWNLOADS_DIR, file_name)
    
    if os.path.exists(file_path):
        flash('Votre téléchargement pour Windows a démarré !', 'success')
        return send_file(
            file_path, 
            as_attachment=True, 
            download_name=file_name
        )
    else:
        flash(f'Erreur: Le fichier d\'installation {file_name} n\'a pas été trouvé sur le serveur. Avez-vous créé le dossier /files ?', 'danger')
        return redirect(url_for('index'))

@app.route('/admin', methods=['GET', 'POST'])
@admin_required
def admin_dashboard():
    """Tableau de bord administrateur (Accès protégé)."""
    db = get_db()
    
    # 1. Logique pour promouvoir/rétrograder un admin
    if request.method == 'POST' and request.form.get('target_email'):
        target_email = request.form.get('target_email')
        action = request.form.get('action') # 'promote' ou 'demote'
        
        new_status = 1 if action == 'promote' else 0
        db.execute("UPDATE users SET is_admin = ? WHERE email = ?", (new_status, target_email))
        db.commit()
        flash(f'Statut de {target_email} mis à jour.', 'success')
        return redirect(url_for('admin_dashboard'))

    # 2. Statistiques et utilisateurs
    all_users = db.execute("SELECT email, is_admin FROM users").fetchall()
    stats = dict(db.execute("SELECT name, count FROM stats").fetchall())
    
    context = {
        'connected_users_count': len(connected_users),
        'connected_users_list': list(connected_users),
        'all_users': all_users,
        'stats': stats,
    }
    return render_template('admin_dashboard.html', **context)

# --- 5. Lancement ---

# Initialisation de la base de données au premier lancement du serveur
with app.app_context():
    init_db()

if __name__ == '__main__':
    app.run(debug=True)