#!/usr/bin/env bash
# Copyright 2026 Genesis Corporation. Licensed under the Apache License, Version 2.0.
set -euo pipefail

dir=${RUSTFS_TLS_PATH:-}
[[ -n $dir ]] || exit 0
name=${EXORDOS_S3_TLS_NAME:?Missing TLS server name}
[[ $name =~ ^rustfs-[0-9a-f-]{36}\.internal$ ]]
[[ $(realpath -m -- "$dir") == "$dir" ]]
umask 077
if [[ ! -e $dir ]]; then
    tmp=$(mktemp -d "$dir.XXXXXXXX")
    trap 'rm -f -- "$tmp/rustfs_key.pem" "$tmp/rustfs_cert.pem"; rmdir -- "$tmp"' EXIT
    openssl req -x509 -newkey rsa:3072 -nodes -days 365 -subj "/CN=$name" \
        -addext "subjectAltName=DNS:$name,IP:127.0.0.1" \
        -addext 'basicConstraints=critical,CA:FALSE' -addext 'extendedKeyUsage=serverAuth' \
        -keyout "$tmp/rustfs_key.pem" -out "$tmp/rustfs_cert.pem"
    mv -T -- "$tmp" "$dir"
    trap - EXIT
fi

cert=$dir/rustfs_cert.pem
key=$dir/rustfs_key.pem
[[ -f $cert && ! -L $cert && -f $key && ! -L $key ]]
openssl verify -check_ss_sig -purpose sslserver -verify_hostname "$name" -trusted "$cert" "$cert"
openssl verify -verify_ip 127.0.0.1 -trusted "$cert" "$cert"
cmp <(openssl x509 -in "$cert" -pubkey -noout) <(openssl pkey -in "$key" -pubout)
