#!/bin/bash
# Traz para este repositório a versão EM PRODUÇÃO do painel (CT207 /opt/homepage/sp) e dos scripts do host que o
# alimentam. Só lê: nunca envia nada para o CT nem para o host. Depois: revisar `git diff` e commitar.
# Uso (no host Proxmox): bash sincronizar.sh
set -eu
cd "$(dirname "$0")"
pct exec 207 -- tar -C /opt/homepage/sp -cf - --exclude=pve-root-ca.pem --exclude='*.bak' --exclude=__pycache__ . | tar -xf - -C app
cp -p /usr/local/bin/homelab-painel-avisos.sh /usr/local/bin/homelab-painel-extras.py host/
cp -p /etc/cron.d/homelab-painel host/homelab-painel.cron
bash /opt/homelab-memory/scripts/checar-segredos.sh . || { echo "PAROU: revise os achados antes de commitar"; exit 1; }
git status --short
