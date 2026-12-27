#!/bin/sh
set -eu
umask 077
# Older .deploy/runtime.env files can still be used without rerunning the installer.
export BLUEKATT_DOMAIN="${BLUEKATT_DOMAIN-${BLUKATT_DOMAIN-}}"
export BLUEKATT_PROXY_TOKEN="${BLUEKATT_PROXY_TOKEN-${BLUKATT_PROXY_TOKEN-}}"
BLUEKATT_CERT_MODE="${BLUEKATT_CERT_MODE-${BLUKATT_CERT_MODE-}}"
case "$BLUEKATT_DOMAIN" in ''|*[!a-z0-9.-]*) exit 1 ;; esac
case "$BLUEKATT_PROXY_TOKEN" in ''|*[!0-9a-f]*) exit 1 ;; esac
test "${#BLUEKATT_PROXY_TOKEN}" -eq 64
case "$BLUEKATT_CERT_MODE" in
    manual) CERT_PATH="/manual/$BLUEKATT_DOMAIN" ;;
    acme) CERT_PATH="/etc/letsencrypt/live/$BLUEKATT_DOMAIN" ;;
    *) exit 1 ;;
esac
export CERT_PATH
templates=$(dirname "$0")
config=/etc/nginx/conf.d/default.conf
envsubst '$BLUEKATT_DOMAIN' < "$templates/http.conf.template" > "$config"
chmod 600 "$config"
if [ -f "$CERT_PATH/fullchain.pem" ]; then
    envsubst '$BLUEKATT_DOMAIN $BLUEKATT_PROXY_TOKEN $CERT_PATH' < "$templates/https.conf.template" >> "$config"
elif [ "$BLUEKATT_CERT_MODE" != acme ]; then
    echo "Missing manual TLS certificate" >&2
    exit 1
fi
unset BLUEKATT_PROXY_TOKEN BLUKATT_PROXY_TOKEN
nginx -t -q
if [ "$BLUEKATT_CERT_MODE" = acme ] && [ -f "$CERT_PATH/fullchain.pem" ]; then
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
