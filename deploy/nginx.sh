#!/bin/sh
set -eu
umask 077
case "$BLUKATT_DOMAIN" in ''|*[!a-z0-9.-]*) exit 1 ;; esac
case "$BLUKATT_PROXY_TOKEN" in ''|*[!0-9a-f]*) exit 1 ;; esac
test "${#BLUKATT_PROXY_TOKEN}" -eq 64
case "$BLUKATT_CERT_MODE" in
    manual) CERT_PATH="/manual/$BLUKATT_DOMAIN" ;;
    acme) CERT_PATH="/etc/letsencrypt/live/$BLUKATT_DOMAIN" ;;
    *) exit 1 ;;
esac
export CERT_PATH
config=/etc/nginx/conf.d/default.conf
envsubst '$BLUKATT_DOMAIN' < /opt/blukatt/http.conf.template > "$config"
chmod 600 "$config"
if [ -f "$CERT_PATH/fullchain.pem" ]; then
    envsubst '$BLUKATT_DOMAIN $BLUKATT_PROXY_TOKEN $CERT_PATH' < /opt/blukatt/https.conf.template >> "$config"
elif [ "$BLUKATT_CERT_MODE" != acme ]; then
    echo "Missing manual TLS certificate" >&2
    exit 1
fi
unset BLUKATT_PROXY_TOKEN
nginx -t -q
if [ "$BLUKATT_CERT_MODE" = acme ] && [ -f "$CERT_PATH/fullchain.pem" ]; then
    # Certbot swaps live symlinks. Reload only after nginx validates the new pair.
    (
        current=$(readlink "$CERT_PATH/fullchain.pem")
        while sleep 60; do
            next=$(readlink "$CERT_PATH/fullchain.pem") || continue
            if [ "$current" != "$next" ] && nginx -t -q && nginx -s reload; then
                current=$next
            fi
        done
    ) &
fi
exec nginx -g 'daemon off;'
