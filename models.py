from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

# Association table for Many-to-Many relationship between Commande and Employe
commande_employes = db.Table('commande_employes',
    db.Column('commande_id', db.Integer, db.ForeignKey('commande.id'), primary_key=True),
    db.Column('employe_id', db.Integer, db.ForeignKey('employe.id'), primary_key=True)
)

class User(db.Model, UserMixin):
    __tablename__ = 'user'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(120), nullable=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Client(db.Model):
    __tablename__ = 'client'
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    telephone = db.Column(db.String(20))
    adresse = db.Column(db.Text)
    commandes = db.relationship('Commande', backref='client', lazy=True)

class Employe(db.Model):
    __tablename__ = 'employe'
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(100), nullable=False)
    poste = db.Column(db.String(100)) # e.g., Chef, Serveur, Livreur
    # many-to-many relationship
    commandes = db.relationship('Commande', secondary=commande_employes, back_populates='employes')

class Plat(db.Model):
    __tablename__ = 'plat'
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(100), nullable=False)
    categorie = db.Column(db.String(100)) # e.g., Tajines, Couscous
    description = db.Column(db.Text)
    prix = db.Column(db.Float, nullable=False)
    actif = db.Column(db.Boolean, nullable=False, default=True)
    details = db.relationship('DetailCommande', backref='plat', lazy=True)

class Commande(db.Model):
    __tablename__ = 'commande'
    id = db.Column(db.Integer, primary_key=True)
    date_commande = db.Column(db.DateTime, default=datetime.utcnow)
    date_evenement = db.Column(db.DateTime, nullable=False)
    lieu = db.Column(db.String(200), default='')
    nombre_personnes = db.Column(db.Integer, nullable=False, default=1)
    statut = db.Column(db.String(20), default='En attente')
    client_id = db.Column(db.Integer, db.ForeignKey('client.id'), nullable=False)
    # many-to-many relationship
    employes = db.relationship('Employe', secondary=commande_employes, back_populates='commandes')
    details = db.relationship('DetailCommande', backref='commande', cascade="all, delete-orphan", lazy=True)
    paiements = db.relationship('Paiement', backref='commande', cascade="all, delete-orphan", lazy=True)

    @property
    def total(self):
        return sum(detail.quantite * detail.prix_unitaire for detail in self.details)

    @property
    def total_paye(self):
        return sum(paiement.montant for paiement in self.paiements)

    @property
    def reste_a_payer(self):
        return self.total - self.total_paye

    @property
    def statut_paiement(self):
        if self.total <= 0 or self.total_paye <= 0:
            return 'En attente'
        if self.total_paye < self.total:
            return 'Partiel'
        return 'Payé'

class DetailCommande(db.Model):
    __tablename__ = 'detail_commande'
    id = db.Column(db.Integer, primary_key=True)
    commande_id = db.Column(db.Integer, db.ForeignKey('commande.id'), nullable=False)
    plat_id = db.Column(db.Integer, db.ForeignKey('plat.id'), nullable=False)
    quantite = db.Column(db.Integer, nullable=False)
    prix_unitaire = db.Column(db.Float, nullable=False)

class Paiement(db.Model):
    __tablename__ = 'paiement'
    id = db.Column(db.Integer, primary_key=True)
    commande_id = db.Column(db.Integer, db.ForeignKey('commande.id'), nullable=False)
    montant = db.Column(db.Float, nullable=False)
    date_paiement = db.Column(db.DateTime, default=datetime.utcnow)
    methode = db.Column(db.String(50))
