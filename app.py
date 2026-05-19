from datetime import datetime
from flask import Flask, flash, redirect, render_template, request, session, url_for
from sqlalchemy import text
from flask_login import LoginManager, login_user, logout_user, login_required, current_user

from models import Client, Commande, DetailCommande, Employe, Paiement, Plat, User, db

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///traiteur.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'dev-key-123'

db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = "Veuillez vous connecter pour accéder à cette page."

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- AUTH ---
@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            login_user(user)
            flash('Bienvenue dans votre espace TraiteurPro.')
            return redirect(url_for('index'))
        else:
            flash('Accès refusé : identifiants invalides.')
    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Vous avez été déconnecté avec succès.')
    return redirect(url_for('login'))

STATUTS_COMMANDE = ['En attente', 'Confirmée', 'En préparation', 'Livrée', 'Terminée']
MODES_PAIEMENT = ['Espèces', 'Virement', 'Chèque']
ROLES_EMPLOYES = {
    'Cuisine': ['Chef cuisinier', 'Cuisinier', 'Pâtissier', 'Plongeur'],
    'Service': ["Maître d'hôtel", 'Serveur', 'Barman'],
    'Logistique': ['Livreur', 'Magasinier'],
    'Management': ['Responsable commercial', 'Gestionnaire'],
}


def migrate_database():
    commande_columns = {
        row[1]
        for row in db.session.execute(text("PRAGMA table_info(commande)")).fetchall()
    }
    if 'lieu' not in commande_columns:
        db.session.execute(text("ALTER TABLE commande ADD COLUMN lieu VARCHAR(200) DEFAULT ''"))
    if 'nombre_personnes' not in commande_columns:
        db.session.execute(text("ALTER TABLE commande ADD COLUMN nombre_personnes INTEGER NOT NULL DEFAULT 1"))

    plat_columns = {
        row[1]
        for row in db.session.execute(text("PRAGMA table_info(plat)")).fetchall()
    }
    if 'actif' not in plat_columns:
        db.session.execute(text("ALTER TABLE plat ADD COLUMN actif BOOLEAN NOT NULL DEFAULT 1"))
    db.session.commit()


def parse_payment_date(value):
    if not value:
        return datetime.utcnow()
    return datetime.strptime(value, '%Y-%m-%dT%H:%M')


with app.app_context():
    db.create_all()
    migrate_database()
    
    # Create admin user if not exists
    if not User.query.filter_by(username='admin').first():
        admin = User(username='admin')
        admin.set_password('admin')
        db.session.add(admin)
        db.session.commit()


@app.context_processor
def inject_now():
    return {'now': datetime.utcnow}


@app.route('/')
@login_required
def index():
    all_clients = Client.query.all()
    all_commandes = Commande.query.order_by(Commande.date_evenement.desc()).all()
    all_plats = Plat.query.all()

    # Stats for charts
    stats = {
        'labels': [],
        'orders': [],
        'revenue': [],
        'payment_status': {'Payé': 0, 'Partiel': 0, 'En attente': 0}
    }

    # Group by month for the last 6 months
    from collections import OrderedDict
    from datetime import date, timedelta
    
    months_data = OrderedDict()
    today = date.today()
    for i in range(5, -1, -1):
        d = today - timedelta(days=i*30)
        month_key = d.strftime('%Y-%m')
        months_data[month_key] = {'orders': 0, 'revenue': 0}

    for cmd in all_commandes:
        m_key = cmd.date_evenement.strftime('%Y-%m')
        if m_key in months_data:
            months_data[m_key]['orders'] += 1
            months_data[m_key]['revenue'] += cmd.total
        
        # Payment status distribution
        stats['payment_status'][cmd.statut_paiement] += 1

    stats['labels'] = list(months_data.keys())
    stats['orders'] = [m['orders'] for m in months_data.values()]
    stats['revenue'] = [m['revenue'] for m in months_data.values()]

    return render_template(
        'index.html',
        clients=all_clients,
        commandes=all_commandes,
        plats=all_plats,
        stats=stats
    )


# --- CLIENTS ---
@app.route('/clients')
@login_required
def clients():
    all_clients = Client.query.order_by(Client.nom).all()
    return render_template('clients.html', clients=all_clients)


@app.route('/clients/add', methods=['POST'])
@login_required
def add_client():
    new_client = Client(
        nom=request.form.get('nom'),
        email=request.form.get('email'),
        telephone=request.form.get('telephone'),
        adresse=request.form.get('adresse'),
    )
    db.session.add(new_client)
    db.session.commit()
    return redirect(url_for('clients'))


@app.route('/clients/<int:id>/report')
@login_required
def client_report(id):
    client = Client.query.get_or_404(id)
    return render_template('client_report.html', client=client)


# --- COMMANDES ---
@app.route('/commandes')
@login_required
def commandes():
    all_commandes = Commande.query.order_by(Commande.date_evenement.desc()).all()
    all_clients = Client.query.order_by(Client.nom).all()
    all_employes = Employe.query.order_by(Employe.nom).all()
    return render_template(
        'commandes.html',
        commandes=all_commandes,
        clients=all_clients,
        employes=all_employes,
    )


@app.route('/commandes/add', methods=['POST'])
@login_required
def add_commande():
    client_id = resolve_client_id()
    if not client_id:
        return redirect(url_for('commandes'))

    date_evenement = datetime.strptime(request.form.get('date_evenement'), '%Y-%m-%dT%H:%M')
    nombre_personnes = max(int(request.form.get('nombre_personnes') or 1), 1)
    new_commande = Commande(
        client_id=client_id,
        date_evenement=date_evenement,
        lieu=request.form.get('lieu', '').strip(),
        nombre_personnes=nombre_personnes,
    )

    employe = Employe.query.get(request.form.get('employe_id'))
    if employe:
        if employe_est_occupe(employe, date_evenement):
            flash(f"L'employé {employe.nom} est déjà assigné à un événement le {date_evenement.date()}.")
        else:
            new_commande.employes.append(employe)

    db.session.add(new_commande)
    db.session.commit()
    return redirect(url_for('commande_details', id=new_commande.id))


def resolve_client_id():
    if request.form.get('client_mode') == 'new':
        client = Client(
            nom=request.form.get('new_client_nom', '').strip(),
            telephone=request.form.get('new_client_telephone', '').strip(),
            email=request.form.get('new_client_email', '').strip(),
        )
        if not client.nom or not client.email:
            flash('Nom et email du nouveau client sont obligatoires.')
            return None
        db.session.add(client)
        db.session.flush()
        return client.id
    return request.form.get('client_id')


def employe_est_occupe(employe, date_evenement):
    return any(
        commande.date_evenement.date() == date_evenement.date()
        for commande in employe.commandes
    )


@app.route('/commandes/<int:id>')
@login_required
def commande_details(id):
    commande = Commande.query.get_or_404(id)
    all_plats = Plat.query.filter_by(actif=True).order_by(Plat.categorie, Plat.nom).all()
    return render_template(
        'commande_details.html',
        commande=commande,
        plats=all_plats,
        statuts=STATUTS_COMMANDE,
        modes_paiement=MODES_PAIEMENT,
    )


@app.route('/commandes/<int:id>/add_plat', methods=['POST'])
@login_required
def add_plat_to_commande(id):
    commande = Commande.query.get_or_404(id)
    plat = Plat.query.get_or_404(request.form.get('plat_id'))
    detail = DetailCommande(
        commande_id=commande.id,
        plat_id=plat.id,
        quantite=commande.nombre_personnes,
        prix_unitaire=plat.prix,
    )
    db.session.add(detail)
    db.session.commit()
    return redirect(url_for('commande_details', id=id))


@app.route('/commandes/<int:id>/statut', methods=['POST'])
@login_required
def update_statut(id):
    statut = request.form.get('statut')
    if statut not in STATUTS_COMMANDE:
        flash('Statut invalide.')
        return redirect(url_for('commande_details', id=id))

    commande = Commande.query.get_or_404(id)
    commande.statut = statut
    db.session.commit()
    flash(f"Statut de la commande #{id} mis à jour : {statut}")
    return redirect(url_for('commande_details', id=id))


@app.route('/commandes/<int:id>/paiements/add', methods=['POST'])
@login_required
def add_paiement_commande(id):
    commande = Commande.query.get_or_404(id)
    montant = float(request.form.get('montant') or 0)
    methode = request.form.get('methode')

    if montant <= 0:
        flash('Le montant du paiement doit être positif.')
        return redirect(url_for('commande_details', id=id))
    if methode not in MODES_PAIEMENT:
        flash('Mode de paiement invalide.')
        return redirect(url_for('commande_details', id=id))

    paiement = Paiement(
        commande_id=commande.id,
        montant=montant,
        methode=methode,
        date_paiement=parse_payment_date(request.form.get('date_paiement')),
    )
    db.session.add(paiement)
    db.session.commit()
    flash('Paiement enregistré.')
    return redirect(url_for('commande_details', id=id))


CATALOGUE_PLATS = {
    'Tajines': [
        {'nom': 'Tajine Agneau Pruneaux & Amandes', 'prix': 85},
        {'nom': 'Tajine Poulet Olives & Citron Confit', 'prix': 70},
        {'nom': 'Tajine Kefta Bœuf & Œuf', 'prix': 65},
        {'nom': 'Tajine Agneau Petits Pois & Artichaut', 'prix': 80},
        {'nom': 'Tajine Végétarien Légumes de Saison', 'prix': 50},
    ],
    'Couscous': [
        {'nom': 'Couscous Royal (3 viandes)', 'prix': 95},
        {'nom': 'Couscous Poulet Fermier', 'prix': 70},
        {'nom': 'Couscous Agneau Méchoui', 'prix': 90},
        {'nom': 'Couscous Fassi Sucré-Salé Cannelle', 'prix': 85},
    ],
    'Entrées': [
        {'nom': 'Pastilla Poulet', 'prix': 45},
        {'nom': 'Pastilla Poisson', 'prix': 50},
        {'nom': 'Briouates Viande (6 pièces)', 'prix': 35},
        {'nom': 'Harira (bol)', 'prix': 20},
        {'nom': 'Salade Marocaine Mechouia', 'prix': 25},
    ],
    'Grillades & Rôtis': [
        {'nom': 'Méchoui Agneau (par kg)', 'prix': 120},
        {'nom': 'Brochettes Kefta Bœuf', 'prix': 55},
        {'nom': 'Poulet Fermier Rôti', 'prix': 65},
    ],
    'Desserts': [
        {'nom': 'Cornes de Gazelle (3 pièces)', 'prix': 25},
        {'nom': 'Chebakia au Miel & Sésame', 'prix': 20},
        {'nom': 'Baklawa Amandes', 'prix': 30},
        {'nom': 'Plateau Pâtisseries Orientales', 'prix': 40},
    ],
    'Boissons': [
        {'nom': 'Thé à la Menthe (théière)', 'prix': 15},
        {'nom': "Jus d'Orange Frais", 'prix': 20},
    ],
}


# --- PARAMETRES ---
@app.route('/parametres')
@login_required
def parametres():
    all_plats = Plat.query.filter_by(actif=True).order_by(Plat.categorie, Plat.nom).all()
    all_employes = Employe.query.order_by(Employe.nom).all()
    return render_template(
        'parametres.html',
        plats=all_plats,
        employes=all_employes,
        catalogue=CATALOGUE_PLATS,
        roles=ROLES_EMPLOYES,
    )


@app.route('/plats')
@login_required
def plats():
    return redirect(url_for('parametres'))


@app.route('/employes')
@login_required
def employes():
    return redirect(url_for('parametres'))


@app.route('/plats/add', methods=['POST'])
@login_required
def add_plat():
    nom = request.form.get('nom')
    if nom == 'Autre':
        nom = request.form.get('custom_nom')
    prix = request.form.get('prix')
    description = request.form.get('description')

    categorie = 'Autre'
    for cat, items in CATALOGUE_PLATS.items():
        if any(item['nom'] == nom for item in items):
            categorie = cat
            break

    new_plat = Plat(nom=nom, prix=float(prix), description=description, categorie=categorie)
    db.session.add(new_plat)
    db.session.commit()
    return redirect(url_for('parametres'))


@app.route('/plats/<int:id>/remove', methods=['POST'])
@login_required
def remove_plat(id):
    plat = Plat.query.get_or_404(id)
    plat.actif = False
    db.session.commit()
    flash(f"{plat.nom} a été retiré du menu.")
    return redirect(url_for('parametres'))


@app.route('/employes/add', methods=['POST'])
@login_required
def add_employe():
    new_employe = Employe(
        nom=request.form.get('nom'),
        poste=request.form.get('poste'),
    )
    db.session.add(new_employe)
    db.session.commit()
    return redirect(url_for('parametres'))


# --- PAIEMENTS ---
@app.route('/paiements')
@login_required
def paiements():
    all_paiements = Paiement.query.order_by(Paiement.date_paiement.desc()).all()
    all_commandes = Commande.query.order_by(Commande.date_evenement.desc()).all()
    return render_template(
        'paiements.html',
        paiements=all_paiements,
        commandes=all_commandes,
        modes_paiement=MODES_PAIEMENT,
    )


@app.route('/paiements/add', methods=['POST'])
@login_required
def add_paiement():
    new_paiement = Paiement(
        commande_id=request.form.get('commande_id'),
        montant=float(request.form.get('montant')),
        methode=request.form.get('methode'),
        date_paiement=parse_payment_date(request.form.get('date_paiement')),
    )
    db.session.add(new_paiement)
    db.session.commit()
    return redirect(url_for('paiements'))


@app.route('/paiements/report')
@login_required
def payments_report():
    all_paiements = Paiement.query.order_by(Paiement.date_paiement.desc()).all()
    return render_template('payment_report.html', paiements=all_paiements)


if __name__ == '__main__':
    app.run(debug=True)
