# SA-TH · Suivi agricole (gombo et patate douce)

Application Streamlit pour suivre budgets, dépenses, activités, dates de semis et de récolte, imprévus,
avec rapports PDF (jour, semaine, mois), discussion et notifications.

## Lancer en local
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Héberger sur GitHub
```bash
git init
git add .
git commit -m "SA-TH : première version"
git branch -M main
git remote add origin https://github.com/VOTRE-COMPTE/sa-th.git
git push -u origin main
```
(Créez d'abord un dépôt vide « sa-th » sur github.com.)

## Déployer sur Streamlit Community Cloud
1. Allez sur https://share.streamlit.io et connectez votre compte GitHub.
2. Cliquez sur **Create app**, choisissez le dépôt `sa-th`, la branche `main` et le fichier principal `app.py`.
3. Cliquez sur **Deploy**.

## Important : conservation des données
Les données sont dans le fichier `sath.db`. Sur Streamlit Community Cloud, ce fichier peut être effacé
quand l'application redémarre. Utilisez régulièrement **Sauvegarde des données** (menu de gauche) pour
télécharger `sath.db`, et **Restaurer** pour le recharger. Pour une conservation automatique, il faudra
brancher une base externe (par exemple Supabase).
