#!/bin/sh
set -eu
trap 'exit 0' TERM INT
while :; do
    sleep 43200 &
    wait "$!"
    certbot renew --non-interactive --cert-name "$BLUKATT_DOMAIN" --webroot -w /var/www/acme ||
        echo "Certificate renewal failed. Check DNS and TCP port 80." >&2
done
