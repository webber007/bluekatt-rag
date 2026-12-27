#!/bin/sh
set -eu
BLUEKATT_DOMAIN="${BLUEKATT_DOMAIN-${BLUKATT_DOMAIN-}}"
test -n "$BLUEKATT_DOMAIN"
trap 'exit 0' TERM INT
while :; do
    sleep 43200 &
    wait "$!"
    certbot renew --non-interactive --cert-name "$BLUEKATT_DOMAIN" --webroot -w /var/www/acme ||
        echo "Certificate renewal failed. Check DNS and TCP port 80." >&2
done
