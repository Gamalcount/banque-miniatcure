"""banque-miniature : une petite application bancaire pour apprendre Kubernetes.

Une image, deux rôles. ROLE=ecrans sert une page web. ROLE=batch traite les
opérations saisies. Les deux utilisent une table SQL Server et un dossier partagé.
"""
import html, json, os, signal, socket, sys, threading
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import pymssql

ROLE = os.environ.get("ROLE", "ecrans")
PAYS = os.environ.get("PAYS", "ci")
VERSION = os.environ.get("VERSION", "dev")
PORT = int(os.environ.get("PORT", "8080"))
DOSSIER = os.environ.get("DOSSIER_PARTAGE", "/partage")
INTERVALLE = int(os.environ.get("INTERVALLE_BATCH", "30"))
BOUCHON_URL = os.environ.get("BOUCHON_URL", "")
POD = socket.gethostname()
RAPPORT = os.path.join(DOSSIER, "rapport.txt")
SAISIES = os.path.join(DOSSIER, "saisies.log")
ARRET = threading.Event()

TABLE = """IF OBJECT_ID('operations') IS NULL CREATE TABLE operations (
  id INT IDENTITY PRIMARY KEY, compte NVARCHAR(40) NOT NULL, montant INT NOT NULL,
  etat NVARCHAR(10) NOT NULL DEFAULT 'saisie', cree_le DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME())"""


def journal(message):
    print(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} {ROLE} {message}", flush=True)


def base():
    return pymssql.connect(
        server=os.environ.get("DB_HOST", "mssql"), port=os.environ.get("DB_PORT", "1433"),
        database=os.environ.get("DB_NAME", "banque"), user=os.environ.get("DB_USER", "sa"),
        password=os.environ.get("DB_PASSWORD", ""), login_timeout=5, autocommit=True)


def sql(requete, parametres=None, lire=False):
    with base() as connexion:
        curseur = connexion.cursor()
        curseur.execute(requete, parametres)
        return curseur.fetchall() if lire else curseur.rowcount


def lire_fichier(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as fichier:
            return fichier.read()
    except OSError:
        return defaut


def page():
    lignes = sql("SELECT TOP 10 id, compte, montant, etat FROM operations ORDER BY id DESC", lire=True)
    rangs = "".join(f"<tr><td>{i}</td><td>{html.escape(c)}</td><td>{m}</td><td>{e}</td></tr>" for i, c, m, e in lignes)
    rapport = html.escape(lire_fichier(RAPPORT, "Aucun rapport du batch pour le moment."))
    return f"""<!doctype html><meta charset="utf-8"><title>Banque miniature {PAYS}</title>
<h1>Banque miniature, pays {html.escape(PAYS)}</h1>
<p>Version {html.escape(VERSION)}, servie par {POD}</p>
<form method="post" action="/operations">Compte <input name="compte" required>
Montant <input name="montant" type="number" required> <button>Saisir</button></form>
<h2>Dernières opérations</h2>
<table border="1"><tr><th>N°</th><th>Compte</th><th>Montant</th><th>État</th></tr>{rangs}</table>
<h2>Dernier rapport du batch</h2><pre>{rapport}</pre>"""


class Ecrans(BaseHTTPRequestHandler):
    def repondre(self, code, corps, type_contenu="text/plain; charset=utf-8", entetes=()):
        donnees = corps.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", type_contenu)
        self.send_header("Content-Length", str(len(donnees)))
        for nom, valeur in entetes:
            self.send_header(nom, valeur)
        self.end_headers()
        self.wfile.write(donnees)

    def do_GET(self):
        try:
            if self.path == "/vivant":
                self.repondre(200, "vivant\n")
            elif self.path == "/pret":
                sql("SELECT 1", lire=True)
                self.repondre(200, "pret\n")
            elif self.path == "/rapport":
                self.repondre(200, lire_fichier(RAPPORT, "Aucun rapport.\n"))
            elif self.path == "/" and ROLE == "ecrans":
                self.repondre(200, page(), "text/html; charset=utf-8")
            else:
                self.repondre(404, "inconnu\n")
        except pymssql.Error as erreur:
            self.repondre(503, f"base injoignable : {erreur}\n")

    def do_POST(self):
        if self.path != "/operations" or ROLE != "ecrans":
            return self.repondre(404, "inconnu\n")
        champs = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
        try:
            compte, montant = champs["compte"][0][:40], int(champs["montant"][0])
            sql("INSERT INTO operations (compte, montant) VALUES (%s, %s)", (compte, montant))
        except (KeyError, ValueError):
            return self.repondre(400, "il faut un compte et un montant entier\n")
        except pymssql.Error as erreur:
            return self.repondre(503, f"base injoignable : {erreur}\n")
        with open(SAISIES, "a", encoding="utf-8") as fichier:
            fichier.write(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} {POD} {compte} {montant}\n")
        journal(f"operation saisie compte={compte} montant={montant}")
        self.repondre(303, "", entetes=[("Location", "/")])

    def log_message(self, *args):
        pass


def traiter():
    nombre = sql("UPDATE operations SET etat = 'traitee' WHERE etat = 'saisie'")
    total = sql("SELECT COUNT(*), COALESCE(SUM(montant), 0) FROM operations", lire=True)[0]
    saisies = len(lire_fichier(SAISIES, "").splitlines())
    with open(RAPPORT, "w", encoding="utf-8") as fichier:
        fichier.write(f"Rapport du {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} UTC, pays {PAYS}\n"
                      f"Écrit par {POD}, version {VERSION}\n"
                      f"Opérations traitées à ce passage : {nombre}\n"
                      f"Opérations en base : {total[0]}, pour un total de {total[1]}\n"
                      f"Lignes dans le journal des saisies : {saisies}\n")
    journal(f"passage termine traitees={nombre} en_base={total[0]}")
    if BOUCHON_URL and nombre:
        message = json.dumps({"pays": PAYS, "traitees": nombre}).encode("utf-8")
        try:
            urllib.request.urlopen(urllib.request.Request(BOUCHON_URL, data=message), timeout=5)
            journal(f"notification envoyee a {BOUCHON_URL}")
        except OSError as erreur:
            journal(f"notification en echec vers {BOUCHON_URL} : {erreur}")


def attendre_la_base():
    while not ARRET.is_set():
        try:
            sql(TABLE)
            return journal("base prete, table operations presente")
        except pymssql.Error as erreur:
            journal(f"base pas encore prete : {str(erreur)[:120]}")
            ARRET.wait(5)


def main():
    if ROLE not in ("ecrans", "batch"):
        sys.exit(f"ROLE inconnu : {ROLE}. Valeurs possibles : ecrans, batch.")
    journal(f"demarrage version={VERSION} pays={PAYS} pod={POD}")
    # Kubernetes envoie SIGTERM pour arrêter un pod : on finit le passage en cours, puis on sort.
    signal.signal(signal.SIGTERM, lambda *_: ARRET.set())
    if "--une-fois" in sys.argv:
        attendre_la_base()
        return None if ARRET.is_set() else traiter()
    serveur = ThreadingHTTPServer(("", PORT), Ecrans)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    journal(f"ecoute sur le port {PORT}")
    attendre_la_base()
    while not ARRET.is_set():
        if ROLE == "batch":
            traiter()
        ARRET.wait(INTERVALLE)
    journal("arret demande, fin du programme")


if __name__ == "__main__":
    main()
