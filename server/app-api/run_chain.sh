#!/bin/bash
set -u

services=(
  app-api-binance-updater.service
  app-api-yahoo-updater.service
  app-api-brsapi-updater.service
  app-api-currency-updater.service
  app-api-market-updater.service
  app-api-persian-price-crypto.service
  app-api-smart-updater.service
  bazarban-site-push.service
  app-api-learn-updater.service
)

for service in "${services[@]}"; do
  systemctl start --wait "$service" || exit 1
  while true; do
    state="$(systemctl show -p ActiveState --value "$service")"
    if [ "$state" != "activating" ] && [ "$state" != "active" ]; then
      break
    fi
    sleep 1
  done
  status="$(systemctl show -p ExecMainStatus --value "$service")"
  if [ "$status" != "0" ]; then
    exit 1
  fi
done
