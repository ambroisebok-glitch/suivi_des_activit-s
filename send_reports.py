"""Envoie les rapports automatiques dus. À lancer chaque jour (voir .github/workflows/rapports.yml)."""
import sys

import core as C

if not C.use_pg():
    print("DATABASE_URL est absent : ce script a besoin de la base partagée (PostgreSQL) de l'application.")
    sys.exit(1)
C.ensure_db()
for line in C.send_due_reports():
    print(line)
