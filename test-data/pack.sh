#!/bin/sh
# The filled database as Odoo's own backup zip: pack.sh <18|19|20>. See README.md.
set -eu
n=$1
work=${WORK:?the folder the zip goes to}
docker run --rm --name "oom-testdata-pack$n" --network oom-testdata -u 0 -w /src \
  -v "oom-testdata-src$n:/src:ro" -v "oom-testdata-fs$n:/data" -v "$work:/w" --entrypoint sh "oom-testdata:$n" -c "
    { echo 'try: from odoo.service.db import dump_db as dump'
      echo 'except ImportError: from odoo.modules.db import dump  # 20'
      echo
      echo 'f = open(\"/w/odoo-$n-enterprise-test.zip.part\", \"wb\")'
      echo 'dump(\"test$n\", f, \"zip\")'
      echo 'f.close()'; } |
    python3 -m odoo shell --addons-path=/src/odoo/addons -d test$n --db_host=oom-testdata-db -r odoo -w odoo \
      --data-dir=/data --no-http --max-cron-threads=0 --log-level=error"
mv "$work/odoo-$n-enterprise-test.zip.part" "$work/odoo-$n-enterprise-test.zip"
