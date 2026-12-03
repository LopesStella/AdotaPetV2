#!/usr/bin/env bash
# Finaliza a migração: exclui as VMs clássicas do Compute Engine
# (vm-adotai e vm-adocao) e a regra de firewall da porta 8000.
# ATENÇÃO: a exclusão é definitiva. O script pede confirmação.
set -euo pipefail
source "$(dirname "$0")/config.sh"

echo ">> VMs existentes no projeto ${PROJECT_ID}:"
gcloud compute instances list --format="table(name,zone.basename(),status)"

read -r -p "Excluir as VMs [${OLD_VMS}]? Digite 'sim' para confirmar: " ok
[[ "$ok" == "sim" ]] || { echo "Cancelado."; exit 0; }

for vm in $OLD_VMS; do
  zone="$(gcloud compute instances list --filter="name=${vm}" --format='value(zone.basename())')"
  if [[ -n "$zone" ]]; then
    echo ">> Excluindo ${vm} (${zone})"
    gcloud compute instances delete "$vm" --zone "$zone" --quiet
  else
    echo ">> ${vm} não encontrada (já removida)."
  fi
done

# Regras de firewall que liberavam o Gateway na porta 8000 (se existirem)
for rule in $(gcloud compute firewall-rules list --format='value(name)' \
              --filter="allowed[].ports:8000" 2>/dev/null); do
  echo ">> Removendo regra de firewall ${rule}"
  gcloud compute firewall-rules delete "$rule" --quiet
done

echo ">> Situação final (deve estar vazio):"
gcloud compute instances list

# Sobras que continuam cobrando mesmo sem VM (só lista; não apaga nada).
echo ">> Discos sem VM e IPs estáticos reservados (o ideal é não haver nenhum):"
gcloud compute disks list --filter="-users:*" --format="table(name,zone.basename(),sizeGb)" 2>/dev/null || true
gcloud compute addresses list --format="table(name,address,status,region.basename())" 2>/dev/null || true
echo "   Se aparecer algo da V2, apague com: gcloud compute disks delete NOME --zone ZONA"
echo "   ou: gcloud compute addresses delete NOME --region REGIAO"
