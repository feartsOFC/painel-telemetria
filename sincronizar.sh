#!/bin/bash
# Traz para este repositório a versão EM PRODUÇÃO do painel (CT207 /opt/homepage/sp) e dos scripts do host que o
# alimentam. Só lê: nunca envia nada para o CT nem para o host. Depois: revisar `git diff` e commitar.
# Uso (no host Proxmox): bash sincronizar.sh
set -eu
cd "$(dirname "$0")"
pct exec 207 -- tar -C /opt/homepage/sp -cf - --exclude=pve-root-ca.pem --exclude='*.bak' --exclude='*.bak-*' --exclude=__pycache__ . | tar -xf - -C app
cp -p /usr/local/bin/homelab-painel-avisos.sh /usr/local/bin/homelab-painel-extras.py host/
cp -p /etc/cron.d/homelab-painel host/homelab-painel.cron
# Claudinho avulso (servido em assets.home para o Wake Center). Nomes das pessoas → exemplos: a lista
# "real=exemplo" fica em .nomes-locais (fora do git), como no wake-center.
python3 - <<'PY'
import os
t = open("/root/claudinho.js", encoding="utf-8").read()
if os.path.exists(".nomes-locais"):
    for l in open(".nomes-locais", encoding="utf-8"):
        if "=" in l:
            real, ex = l.strip().split("=", 1)
            t = t.replace(real.upper(), ex.upper()).replace(real, ex)
open("claudinho/claudinho.js", "w", encoding="utf-8").write(t)
PY
bash /opt/homelab-memory/scripts/checar-segredos.sh . || { echo "PAROU: revise os achados antes de commitar"; exit 1; }
git status --short
