#!/bin/sh
# An empty database with every app of apps.txt that this Odoo has: install.sh <18|19|20> <archive>
set -eu
n=$1
archive=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
here=$(cd "$(dirname "$0")" && pwd)
printf 'FROM odoo:%s.0\nUSER root\nRUN apt-get update -qq && apt-get install -y -qq python3-xmlsec >/dev/null\n' "$n" |
  docker build -q -t "oom-testdata:$n" -
docker run --rm -u 0 --network none -v "oom-testdata-src$n:/src" -v "$archive:/in.tar.gz:ro" --entrypoint tar \
  "oom-testdata:$n" xzf /in.tar.gz -C /src --strip-components=1
demo=; [ "$n" != 18 ] || demo=--without-demo=all
docker run --rm --name "oom-testdata-i$n" --network oom-testdata -u 0 -w /src -v "oom-testdata-src$n:/src:ro" \
  -v "oom-testdata-fs$n:/data" -v "$here/apps.txt:/apps.txt:ro" --entrypoint sh "oom-testdata:$n" -c "
    apps=; for m in \$(cat /apps.txt); do
      if [ -d odoo/addons/\$m ]; then apps=\$apps,\$m; else echo \"not in $n: \$m\"; fi; done
    python3 -m odoo --addons-path=/src/odoo/addons -d ee$n --db_host=oom-testdata-db -r odoo -w odoo \
      --data-dir=/data -i \${apps#,} $demo --stop-after-init --max-cron-threads=0 --no-http --log-level=warn"
