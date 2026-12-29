#!/bin/sh
# Manda o fim do log de avisos do host (/var/log/homelab-avisos.log) para o painel do CT207
# (homepage.home), que mostra os eventos na faixa LOG do topo. Cron em /etc/cron.d/homelab-painel.
# Sem o log (instalação nova) pula só esta parte: a da Oracle, abaixo, roda do mesmo jeito.
# Uma queda de energia pode deixar bytes nulos no log: sem o tr e o -a, o grep acha que é binário, para no meio e
# reclama a cada rodada (vira e-mail do cron).
if [ -f /var/log/homelab-avisos.log ]; then
  tr -d '\000' < /var/log/homelab-avisos.log | grep -aE '^[0-9]{4}-[0-9]{2}-[0-9]{2} ' | tail -n 60 |
    curl -s -m 10 -o /dev/null -H "X-Token: $(cat /etc/homelab-painel.token)" --data-binary @- http://10.0.77.38:8099/avisos
fi

# Caçador da VM ARM da Oracle (CT209): status + tentativas das últimas 24 h, para o quadro ORACLE ARM do painel.
# Desde 02/12/2026 só a cada 6 min (lê 24 h de journal; o quadro não precisa de mais) e com lxc-info/lxc-attach no
# lugar de pct status/pct exec (~0,8 s de CPU a menos por chamada). ORACLE_AGORA=1 força a leitura.
[ "${ORACLE_AGORA:-0}" = 1 ] || [ $(( $(date +%-M) % 6 )) -eq 0 ] || exit 0
if [ "$(lxc-info -n 209 -s -H 2>/dev/null)" = RUNNING ]; then
  lxc-attach -n 209 --clear-env -- sh -c 'cat /root/oracle-arm-status.json 2>/dev/null || echo "{}"; journalctl -u oracle-arm-retry --since "-24 hours" -o short-unix --no-pager 2>/dev/null | grep -E "Tentativa [0-9]+:|VM criada|ERRO:"' |
    curl -s -m 10 -o /dev/null -H "X-Token: $(cat /etc/homelab-painel.token)" --data-binary @- http://10.0.77.38:8099/oracle
fi
