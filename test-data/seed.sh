#!/bin/sh
# Fill a copy of an installed database: seed.sh <18|19|20>. See README.md.
set -eu
n=$1
work=${WORK:?the folder with seed.py and seed.json}
db() { docker exec oom-testdata-db "$@"; }
db dropdb -U odoo --if-exists --force "test$n"
db createdb -U odoo -T "ee$n" "test$n"
# No network but the database's: nothing registers with Odoo, no mail goes out.
docker run --rm --name "oom-testdata-seed$n" --network oom-testdata -u 0 -w /src \
  -v "oom-testdata-src$n:/src:ro" -v "oom-testdata-fs$n:/data" -v "$work:/w:ro" \
  -e SEED_JSON=/w/seed.json --entrypoint sh "oom-testdata:$n" -c "
    rm -rf /data/filestore/test$n && mkdir -p /data/filestore &&
    { [ ! -d /data/filestore/ee$n ] || cp -a /data/filestore/ee$n /data/filestore/test$n; } &&
    python3 -m odoo shell --addons-path=/src/odoo/addons -d test$n --db_host=oom-testdata-db -r odoo -w odoo \
      --data-dir=/data --no-http --max-cron-threads=0 --log-level=error < /w/seed.py"
