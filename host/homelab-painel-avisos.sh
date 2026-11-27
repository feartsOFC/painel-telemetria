#!/bin/sh
# Manda o fim do log de avisos do host (/var/log/homelab-avisos.log) para o painel do CT207
# (homepage.home), que mostra os eventos na faixa LOG do topo. Cron em /etc/cron.d/homelab-painel.
[ -f /var/log/homelab-avisos.log ] || exit 0
grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2} ' /var/log/homelab-avisos.log | tail -n 60 |
  curl -s -m 10 -o /dev/null -H "X-Token: $(cat /etc/homelab-painel.token)" --data-binary @- http://10.0.77.38:8099/avisos

# Caçador da VM ARM da Oracle (CT209): status + tentativas das últimas 24 h, para o quadro ORACLE ARM do painel
if pct status 209 2>/dev/null | grep -q running; then
  pct exec 209 -- sh -c 'cat /root/oracle-arm-status.json 2>/dev/null || echo "{}"; journalctl -u oracle-arm-retry --since "-24 hours" -o short-unix --no-pager 2>/dev/null | grep -E "Tentativa [0-9]+:|VM criada|ERRO:"' |
    curl -s -m 10 -o /dev/null -H "X-Token: $(cat /etc/homelab-painel.token)" --data-binary @- http://10.0.77.38:8099/oracle
fi
