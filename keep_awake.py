"""Visite l'application SA-TH comme un vrai navigateur, pour qu'elle ne s'endorme pas (voir .github/workflows/eveil.yml)."""
import os
import re

from playwright.sync_api import sync_playwright

URL = os.environ["APP_URL"]

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=120000)
    page.wait_for_timeout(8000)
    bouton = page.get_by_role("button", name=re.compile("get this app back up", re.I))
    if bouton.count():
        print("L'application dormait : demande de réveil.")
        bouton.first.click()
        page.wait_for_timeout(90000)
    else:
        print("L'application était déjà éveillée.")
    page.wait_for_timeout(30000)  # reste connecté un moment, comme un visiteur
    print("Page :", page.title())
    browser.close()
