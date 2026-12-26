# Test data: the demo companies, made difficult

The universes make a **demo**: attractive data for a prospect. This folder makes a **test**: the
same three companies in one Odoo database, plus what breaks software. Use it to test an
upgrade, an import or an app. Never show it to a prospect.

All of it is fictional. It holds no Odoo code; an Enterprise database needs your own copy of
Odoo Enterprise, and neither that nor a backup made with it goes into this repository.

## What is difficult about it

- Names with emoji, Arabic, Hebrew, Japanese, HTML, SQL, 1500 characters, line breaks, look-alikes.
- Three companies and a branch, five foreign currencies (0, 2 and 3 decimals), three languages.
- An invoice of 300 lines, exchange differences, part payments, closed years, bank lines without a sender.
- Negative stock, lots, serial numbers, three-step receipts, a half-received order, bills of materials in bills.
- Tasks six deep in an archived project, 250 messages on one task, own properties.
- 5000 contacts, a user who left, a portal user, an own group with an own record rule.
- Own fields, an own model, own and changed views, automations, a page, a menu, a changed mail template.
- Files without a name, without content, for a record that is gone, and one whose file is gone.
- On Enterprise: tickets, documents, signatures, articles, subscriptions, rental, planning, field
  service, quality, engineering changes, approvals, appointments, campaigns, assets, spreadsheets.

## Make one

Docker, and Odoo's source archive (`odoo_19.0+e.<date>.tar.gz`) for 18, 19 or 20. Everything runs on a
Docker network without internet: nothing registers with Odoo, so no licence is used and no mail is sent.

```bash
n=19; export WORK=$PWD/work; mkdir -p "$WORK"
docker network create --internal oom-testdata
docker run -d --name oom-testdata-db --network oom-testdata -e POSTGRES_USER=odoo \
  -e POSTGRES_PASSWORD=odoo -e POSTGRES_DB=postgres postgres:16 -c max_locks_per_transaction=512
./install.sh $n /path/to/odoo_19.0+e.20261105.tar.gz   # the apps in apps.txt, about 3 minutes
python universes_json.py "$WORK/seed.json" && cp seed.py "$WORK"
./seed.sh $n                                            # about 5 minutes
./pack.sh $n                                            # work/odoo-19-enterprise-test.zip
```

`seed.sh` ends with `FAILED` lines and exit code 1 when a step did not work, and names what a version
does not have. Run it again freely: it fills a fresh copy of the installed database each time.

Afterwards, by name: containers and network `oom-testdata*`, volumes `oom-testdata-src<n>` and
`oom-testdata-fs<n>`.
