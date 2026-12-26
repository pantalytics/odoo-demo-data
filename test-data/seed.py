"""Fill an Odoo test database: the three demo companies, plus deliberately difficult data.

Runs inside `odoo shell` (Odoo 18, 19 and 20, Enterprise or Community) and expects the
universes as JSON at $SEED_JSON (see README.md). A step that fails is printed and makes the
run fail: this data exists to be hard, so nothing is skipped quietly.
"""

import base64
import io
import json
import os
import random
import sys
import traceback
from datetime import date, datetime, timedelta

from dateutil.relativedelta import relativedelta

from odoo import Command, fields, release

random.seed(20)
SERIES = release.version_info[0]
with open(os.environ["SEED_JSON"]) as f:
    U = json.load(f)
TODAY = date.today()
env = env(context=dict(env.context, tracking_disable=True, mail_notify_force_send=False))  # noqa: F821
K = {}  # what a step leaves for the next ones
BASE = {"languages", "currencies", "companies", "charts", "users_and_employees", "difficult_users", "partners",
        "difficult_partners", "products"}
FAILED, SKIPPED, DROPPED, STEPS = [], [], set(), []


class Skip(Exception):
    pass


def step(fn):
    """Run now and commit; a failure is undone and kept, and the other steps go on."""
    name, before = fn.__name__, dict(K)
    try:
        fn()
        env.flush_all()
        env.cr.commit()
        STEPS.append(name)
    except Skip as e:
        SKIPPED.append(f"{name}: {e}")
    except Exception as e:
        env.cr.rollback()
        env.invalidate_all()
        K.clear()
        K.update(before)
        where = traceback.extract_tb(sys.exc_info()[2])
        own = [t.lineno for t in where if t.name == name]
        path = " > ".join(f"{t.filename.rsplit('/', 1)[-1]}:{t.lineno}" for t in where[-5:])
        FAILED.append(f"{name} (line {own[-1] if own else '?'}): {type(e).__name__}: {str(e)[:300]} [{path}]")
        if name in BASE:  # nothing after it can work
            print("FAILED", FAILED[-1])
            sys.stdout.flush()
            os._exit(1)
    return fn


def has(model):
    return model in env


def need(*models):
    for m in models:
        if m not in env:
            raise Skip(f"{m} is not in this Odoo")


def mk(_model, _env=None, **vals):
    """Create; a field this version does not have is left out and reported at the end."""
    m = (_env or env)[_model]
    for k in [k for k in vals if k not in m._fields]:
        DROPPED.add(f"{_model}.{k}")
        del vals[k]
    return m.create(vals)


def allow(name, model, group, domain=None):
    """An access right, or with a domain a record rule: one model from 20 on."""
    model_id = env["ir.model"]._get(model).id
    if has("ir.access"):
        return mk("ir.access", name=name, model_id=model_id, group_id=group.id, operation="crud", domain=domain)
    if domain:
        return mk("ir.rule", name=name, model_id=model_id, domain_force=domain, groups=[Command.link(group.id)])
    return mk("ir.model.access", name=name, model_id=model_id, group_id=group.id, perm_read=True, perm_write=True,
              perm_create=True, perm_unlink=True)


def ext(record, slug):
    env["ir.model.data"].create(
        {"module": "pan_demo_data", "name": slug, "model": record._name, "res_id": record.id}
    )
    return record


def co(slug):
    """An environment inside one company."""
    c = K["co", slug]
    return env(context=dict(env.context, allowed_company_ids=c.ids))


def fresh():
    """After Odoo installed a module by itself: records of the old models are of no use."""
    env.transaction.reset()
    for k, v in K.items():
        if hasattr(v, "_ids"):
            K[k] = env[v._name].browse(v._ids)


def country(code):
    return env["res.country"].search([("code", "=", code or "")], limit=1)


def image(data):
    """A binary field's value: bytes in base64 up to 19, a value of its own from 20."""
    if SERIES < 20:
        return base64.b64encode(data)
    from odoo.tools.binary import BinaryBytes

    return BinaryBytes(data)


def pdf(text="Contract"):
    """A small PDF that a reader accepts: the table at its end is right."""
    stream = f"BT /F1 24 Tf 72 720 Td ({text}) Tj ET".encode()
    parts = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    out, at = b"%PDF-1.4\n", []
    for i, body in enumerate(parts, 1):
        at.append(len(out))
        out += b"%d 0 obj%s\nendobj\n" % (i, body)
    table = b"".join(b"%010d 00000 n \n" % a for a in at)
    return out + b"xref\n0 6\n0000000000 65535 f \n" + table + (
        b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % len(out))


PDF = pdf()


def picture():
    from PIL import Image

    out = io.BytesIO()
    Image.linear_gradient("L").resize((640, 400)).convert("RGB").save(out, "PNG")
    return out.getvalue()


PNG = picture()
NASTY = [
    "Ünïcödé & Söhne GmbH",
    "O'Brien \"The Bean\" \\ Ltd",
    "شركة القهوة العربية",
    "株式会社コーヒー豆",
    "קפה בע״מ",
    "🦄 Emoji ☕️ BV 👩‍👩‍👧‍👦",
    "<b>Bold</b> <script>alert(1)</script> Inc.",
    "Robert'); DROP TABLE res_partner;--",
    "  Spaces   around  ",
    "Tab\tand\nnewline",
    "%s %(name)s {0} ${x} #{y}",
    "NULL",
    "\\N",
    "0",
    "zero\u200bwidth\u00a0nbsp\u202eRTL override",
    "L" * 1500,
]


# --- the three companies --------------------------------------------------------------------


@step
def languages():
    for code in ("nl_NL", "de_DE", "ar_001"):
        lang = env["res.lang"]._activate_lang(code)
        assert lang, code
    mods = env["ir.module.module"].search([("state", "=", "installed")])
    mods._update_translations(["nl_NL"])


@step
def currencies():
    for code, rate in (("USD", 1.08), ("GBP", 0.85), ("JPY", 161.0), ("KWD", 0.332), ("NOK", 11.5)):
        cur = env["res.currency"].with_context(active_test=False).search([("name", "=", code)])
        cur.active = True
        for months in (0, 1, 6, 18):
            mk("res.currency.rate", currency_id=cur.id, rate=rate * (1 + months / 100), company_id=False,
               name=TODAY.replace(day=1) - relativedelta(months=months))
        K["cur", code] = cur


@step
def companies():
    eur = env["res.currency"].with_context(active_test=False).search([("name", "=", "EUR")])
    eur.active = True
    for slug, name, land, cur, vat in (
        ("bean-forge", "Bean Forge BV", "NL", "EUR", "NL123456782B90"),
        ("unicorn-inc", "Unicorn Inc.", "US", "USD", False),
        ("provisional-bureau", "The Provisional Bureau B.V.", "NL", "EUR", False),
    ):
        vals = {"name": name, "country_id": country(land).id, "street": "Teststraat 1",
                "zip": "3511 AA", "city": "Utrecht", "email": f"info@{slug}.example.com"}
        vals["currency_id"] = env["res.currency"].with_context(active_test=False).search([("name", "=", cur)]).id
        c = env.ref("base.main_company") if slug == "bean-forge" else env["res.company"].create(vals)
        if slug == "bean-forge":
            c.write(vals)
        env.cr.commit()
        K["co", slug] = c
        fresh()  # a country installs its own modules
        c = K["co", slug]
        c.vat = vat
        ext(c, f"company-{slug}")
        env.flush_all()
    for slug in U:
        K["co", slug].logo = image(PNG)
    env.user.write({"company_ids": [Command.set([K["co", s].id for s in U])]})
    # A company below another one: branches share the books of the parent.
    mk("res.company", name="Bean Forge Rotterdam", parent_id=K["co", "bean-forge"].id)
    env.cr.commit()
    fresh()


@step
def charts():
    for slug, chart in (("bean-forge", "nl"), ("unicorn-inc", "generic_coa"), ("provisional-bureau", "nl")):
        env["account.chart.template"].try_loading(chart, K["co", slug], install_demo=False)
        fresh()
        assert K["co", slug].chart_template, slug


@step
def users_and_employees():
    dep, job = {}, {}
    internal = env.ref("base.group_user").id
    groups = "groups_id" if SERIES < 19 else "group_ids"
    for slug, u in U.items():
        c = K["co", slug]
        for i, r in enumerate(u["employees"]):
            d = dep.get((slug, r["department"])) or mk("hr.department", name=r["department"], company_id=c.id)
            dep[slug, r["department"]] = d
            j = job.get((slug, r["role"])) or mk("hr.job", name=r["role"], company_id=c.id, department_id=d.id)
            job[slug, r["role"]] = j
            user = env["res.users"]
            if i < 4:
                user = mk("res.users", name=r["name"], login=r["email"], email=r["email"], company_id=c.id,
                          company_ids=[Command.set(c.ids)], **{groups: [Command.set([internal])]},
                          lang="nl_NL" if r["nationality"] == "NL" else "en_US")
                K["user", r["id"]] = user
            e = mk("hr.employee", _env=co(slug), name=r["name"], work_email=r["email"], department_id=d.id, job_id=j.id,
                   job_title=r["role"], company_id=c.id, user_id=user.id, image_1920=image(PNG))
            K["emp", r["id"]] = ext(e, r["id"])
        for r in u["employees"]:
            if r["manager"]:
                K["emp", r["id"]].parent_id = K["emp", r["manager"]]


@step
def difficult_users():
    groups = "groups_id" if SERIES < 19 else "group_ids"
    portal = mk("res.users", name="Portal Customer", login="portal@example.com", email="portal@example.com",
                **{groups: [Command.set([env.ref("base.group_portal").id])]})
    K["portal"] = portal
    gone = mk("res.users", name="Left The Company", login="gone@example.com", email="gone@example.com",
              **{groups: [Command.set([env.ref("base.group_user").id, env.ref("sales_team.group_sale_manager").id])]})
    gone.active = False
    K["gone"] = gone
    own = mk("res.groups", name="Own group: may see margins", comment="Made by hand")
    if "implied_ids" in own._fields:
        own.implied_ids = [Command.link(env.ref("base.group_user").id)]
    K["user", "teun-boon"].write({groups: [Command.link(own.id)]})
    allow("Own rule: only own leads", "crm.lead", own, "[('user_id','in',[user.id, False])]")
    env["res.users.apikeys"].with_user(env.user).sudo()._generate(
        "rpc", "old key", datetime.now() + timedelta(days=30)) if SERIES >= 18 else None


@step
def partners():
    for slug, u in U.items():
        c = K["co", slug]
        for kind in ("customers", "suppliers"):
            for r in u[kind]:
                p = mk("res.partner", name=r["name"], is_company=True, city=r["city"],
                       country_id=country(r["country"]).id, comment=r["notes"], company_id=c.id,
                       email=f"info@{r['id']}.example.com", website=f"https://{r['id']}.example.com",
                       ref=r["id"], lang=random.choice(["en_US", "nl_NL", "de_DE"]))
                K["partner", r["id"]] = ext(p, f"{slug}-{r['id']}")
                mk("res.partner", name=f"Contact of {r['name']}", parent_id=p.id, email=f"me@{r['id']}.example.com")
                mk("res.partner", name="", parent_id=p.id, type="delivery", street="Dock 4", city=r["city"])


@step
def difficult_partners():
    made = env["res.partner"]
    for i, n in enumerate(NASTY):
        made |= mk("res.partner", name=n, is_company=i % 2 == 0, ref=f"nasty-{i}",
                   comment=f"<p>{n[:80]}</p>" if i % 3 else False)
    K["nasty"] = made
    made[3].lang = "ar_001"
    made[4].active = False
    for _ in range(3):  # three times the same person
        mk("res.partner", name="Double Dutch", email="double@example.com", vat="NL123456782B90")
    parent = env["res.partner"]
    for i in range(8):  # eight deep
        parent = mk("res.partner", name=f"Holding level {i}", is_company=True, parent_id=parent.id)
    tag = env["res.partner.category"]
    for i in range(5):
        tag = mk("res.partner.category", name=f"Tag {i} / {NASTY[i]}", parent_id=tag.id, color=i)
    made.write({"category_id": [Command.link(tag.id)]})
    env["res.partner"].create([
        {"name": f"Bulk contact {i:05d}", "email": f"bulk{i}@example.com", "zip": str(1000 + i % 9000),
         "country_id": country("NL").id, "customer_rank": i % 2}
        for i in range(5000)
    ])


@step
def products():
    if "tracking" not in env["product.template"]._fields:
        raise Skip("no stock")
    unit = env.ref("uom.product_uom_unit")
    uoms = {"Units": unit, "Days": env.ref("uom.product_uom_day"), "Hour": env.ref("uom.product_uom_hour")}
    for slug, u in U.items():
        e, cats = co(slug), {}
        for r in u["products"]:
            cat = cats.get(r["category"]) or mk("product.category", name=f"{slug} / {r['category']}")
            cats[r["category"]] = cat
            goods = r["uom"] not in ("Days", "Hour", "Service", "Months")
            vals = {"name": r["name"], "default_code": r["id"], "list_price": r["sale_price"],
                    "standard_price": r["cost_price"], "description_sale": r["description"], "categ_id": cat.id,
                    "company_id": K["co", slug].id, "uom_id": uoms.get(r["uom"], unit).id,
                    "type": "consu" if goods else "service", "image_1920": image(PNG), "invoice_policy": "order"}
            if goods:
                vals |= {"is_storable": True, "tracking": "serial" if r["sale_price"] > 10000 else ("none" if SERIES < 20 else False)}
            p = mk("product.product", _env=e, **vals)
            p.with_context(lang="nl_NL").name = f"{r['name']} (NL)"
            K["product", slug, r["id"]] = ext(p.product_tmpl_id, f"{slug}-{r['id']}").product_variant_id


@step
def warehouses():
    need("stock.warehouse")
    for slug, code in (("bean-forge", "UTR"), ("unicorn-inc", "SKY"), ("provisional-bureau", "AMS")):
        c, e = K["co", slug], co(slug)
        K["wh", slug] = e["stock.warehouse"].search([("company_id", "=", c.id)], limit=1) or mk(
            "stock.warehouse", _env=e, name=f"Main {code}", code=code, company_id=c.id)


@step
def difficult_products():
    e = co("bean-forge")
    colour = mk("product.attribute", name="Colour")
    size = mk("product.attribute", name="Size", create_variant="dynamic")
    val = lambda a, *n: [mk("product.attribute.value", name=x, attribute_id=a.id).id for x in n]  # noqa: E731
    cs, ss = val(colour, "Rood", "Blau", "Vert é", "黒"), val(size, "S", "M", "L")
    t = mk("product.template", _env=e, name="Mug, many variants", type="consu", is_storable=True, list_price=9.99,
           company_id=K["co", "bean-forge"].id,
           attribute_line_ids=[Command.create({"attribute_id": colour.id, "value_ids": [Command.set(cs)]})])
    t.product_variant_ids[1].active = False
    t.product_variant_ids[0].barcode = "8712345678906"
    mk("product.template", _env=e, name="T-shirt, no variant made yet", type="consu",
       attribute_line_ids=[Command.create({"attribute_id": size.id, "value_ids": [Command.set(ss)]})])
    K["lot"] = mk("product.product", _env=e, name="Green beans, per lot", type="consu", is_storable=True,
                  tracking="lot", uom_id=env.ref("uom.product_uom_kgm").id, list_price=7.123456, standard_price=0.000001,
                  company_id=K["co", "bean-forge"].id)
    K["free"] = mk("product.product", _env=e, name="Free of charge", type="service", list_price=0)
    pl = mk("product.pricelist", _env=e, name="Roasters -12.5%", currency_id=K["cur", "GBP"].id)
    mk("product.pricelist.item", pricelist_id=pl.id, compute_price="discount" if SERIES >= 20 else "formula", base="list_price",
       price_discount=12.5, price_round=0.05, price_surcharge=-0.01, applied_on="3_global")
    K["pricelist"] = pl


@step
def boms():
    need("mrp.bom")
    for slug, u in U.items():
        e, parts = co(slug), {}

        def product(ref):
            """From the catalogue, or a part or a half-made one that only the bills name."""
            p = K.get(("product", slug, ref)) or parts.get(ref)
            if not p:
                p = parts[ref] = mk("product.product", _env=e, name=ref.replace("-", " ").capitalize(), default_code=ref,
                                    type="consu", is_storable=True, standard_price=12.34, company_id=K["co", slug].id)
            return p

        for r in u.get("boms", []):
            lines = []
            for c in r["components"]:
                p = product(c["product_ref"])
                lines.append(Command.create({"product_id": p.id, "product_qty": c["qty"]}))
            top = product(r["product_ref"])
            K["bom", slug, "top", r["id"]] = top
            K["bom", slug, r["id"]] = mk("mrp.bom", _env=e, product_tmpl_id=top.product_tmpl_id.id, product_qty=1,
                                         code=r["id"], bom_line_ids=lines, company_id=K["co", slug].id)
        K["parts", slug] = list(parts.values())


@step
def pipeline():
    stage = {}
    for i, n in enumerate(("new", "qualified", "proposition", "negotiation", "won")):
        stage[n] = env["crm.stage"].search([("name", "ilike", n)], limit=1) or mk(
            "crm.stage", name=n.capitalize(), sequence=i * 10, is_won=n == "won")
    for slug, u in U.items():
        c = K["co", slug]
        for r in u["crm-pipeline"]:
            p = K.get(("partner", r["customer_ref"]))
            lead = mk("crm.lead", _env=co(slug), name=r["title"], type="opportunity", partner_id=p and p.id,
                      expected_revenue=r["amount"], date_deadline=r["expected_close"], description=r["narrative"],
                      user_id=K["user", r["salesperson"]].id if ("user", r["salesperson"]) in K else False,
                      company_id=c.id, team_id=False, stage_id=stage.get(r["stage"], stage["new"]).id)
            if r["stage"] == "lost":
                lost = mk("crm.lost.reason", name=f"Lost: {r['title'][:20]}")
                lead.action_set_lost(lost_reason_id=lost.id)
            K["lead", r["id"]] = lead


# --- the books ------------------------------------------------------------------------------


def invoice(slug, kind, partner, lines, **vals):
    m = mk("account.move", _env=co(slug), move_type=kind, partner_id=partner.id, company_id=K["co", slug].id,
           invoice_line_ids=[Command.create(x) for x in lines], **vals)
    K.setdefault(("moves", slug), env["account.move"])
    K["moves", slug] |= m
    return m


def pay(move, amount=None):
    e = move.env(context=dict(move.env.context, active_model="account.move", active_ids=move.ids))
    w = e["account.payment.register"].create({"amount": amount} if amount else {})
    return w._create_payments()


@step
def invoices():
    for slug, u in U.items():
        prods = [K["product", slug, r["id"]] for r in u["products"]]
        for i, r in enumerate(u["customers"] * 2):
            day = TODAY - timedelta(days=17 * i + 3)
            m = invoice(slug, "out_invoice", K["partner", r["id"]], [
                {"product_id": prods[(i + j) % len(prods)].id, "quantity": j + 1, "discount": 7.5 * (j % 2)}
                for j in range(i % 4 + 1)], invoice_date=day, invoice_date_due=day + timedelta(days=30))
            if i % 7 != 6:
                m.action_post()
            if i % 3 == 0 and m.state == "posted":
                pay(m)
            elif i % 5 == 1 and m.state == "posted":
                pay(m, amount=round(m.amount_total / 3, 2))
        for i, r in enumerate(u["suppliers"]):
            day = TODAY - timedelta(days=11 * i + 1)
            m = invoice(slug, "in_invoice", K["partner", r["id"]], [
                {"name": r["notes"][:60], "quantity": 1, "price_unit": 199.99 * (i + 1)}],
                invoice_date=day, ref=f"BILL/{i}")
            m.action_post()


@step
def difficult_invoices():
    s, p = "bean-forge", K["nasty"]
    line = lambda **k: {"name": "x", "quantity": 1, "price_unit": 1, **k}  # noqa: E731
    big = invoice(s, "out_invoice", p[0], [line(name=f"Line {i}", price_unit=0.335, quantity=i % 7 + 0.333)
                                           for i in range(300)], invoice_date=TODAY)
    big.action_post()
    mk_note = {"display_type": "line_note", "name": NASTY[5] + " note"}
    for code, amount in (("JPY", 123457), ("KWD", 12.345), ("USD", 99.995), ("NOK", 0.01)):
        m = invoice(s, "out_invoice", p[1], [line(price_unit=amount), mk_note,
                                             {"display_type": "line_section", "name": "Section"}],
                    currency_id=K["cur", code].id, invoice_date=TODAY - timedelta(days=40))
        m.action_post()
        pay(m)  # another rate today: an exchange difference
    zero = invoice(s, "out_invoice", p[2], [line(price_unit=0)], invoice_date=TODAY)
    zero.action_post()
    for back in (400, 800, 1500):  # closed years
        invoice(s, "out_invoice", p[5], [line(price_unit=back)], invoice_date=TODAY - timedelta(days=back)).action_post()
    wrong = invoice(s, "out_invoice", p[6], [line(price_unit=500)], invoice_date=TODAY)
    wrong.action_post()
    credit = wrong._reverse_moves([{"invoice_date": TODAY}], cancel=True)
    assert credit.state == "posted"
    draft = invoice(s, "out_invoice", p[7], [line()])
    draft.button_cancel()
    invoice(s, "out_refund", p[8], [line(price_unit=33.33)], invoice_date=TODAY).action_post()
    K["moves", s][0].message_post(body="Where is my invoice? " + NASTY[2], message_type="comment",
                                  attachments=[("faktuur é & co.pdf", PDF)])


@step
def bank():
    for slug in U:
        e = co(slug)
        j = e["account.journal"].search([("type", "=", "bank"), ("company_id", "=", K["co", slug].id)], limit=1)
        assert j, slug
        open_ = K["moves", slug].filtered(lambda m: m.state == "posted" and m.amount_residual)[:4]
        rows = [(f"Payment {m.name}", m.amount_residual, m.partner_id.id) for m in open_]
        rows += [("Unknown sender 🤷", 13.37, False), ("Bank costs", -4.95, False), ("Correction", 0.01, False)]
        for i, (ref, amount, partner) in enumerate(rows):
            mk("account.bank.statement.line", _env=e, journal_id=j.id, payment_ref=ref, amount=amount,
               partner_id=partner, date=TODAY - timedelta(days=i))


@step
def journal_entries():
    e = co("bean-forge")
    c = K["co", "bean-forge"]
    j = e["account.journal"].search([("type", "=", "general"), ("company_id", "=", c.id)], limit=1)
    acc = lambda t: e["account.account"].search([("account_type", "=", t)], limit=1)  # noqa: E731
    plan = mk("account.analytic.plan", name="Region")
    a = [mk("account.analytic.account", name=n, plan_id=plan.id, company_id=c.id) for n in ("North", "South")]
    m = mk("account.move", _env=e, journal_id=j.id, date=TODAY, ref="Accrual", line_ids=[
        Command.create({"account_id": acc("expense").id, "debit": 1000,
                        "analytic_distribution": {str(a[0].id): 33.33, str(a[1].id): 66.67}}),
        Command.create({"account_id": acc("liability_current").id, "credit": 1000})])
    m.action_post()
    m._reverse_moves([{"date": TODAY + timedelta(days=40)}])
    c.fiscalyear_lock_date = date(TODAY.year - 3, 12, 31)


@step
def assets():
    need("account.asset")
    e, c = co("bean-forge"), K["co", "bean-forge"]
    find = lambda t: e["account.account"].search([("account_type", "=", t)], limit=1)  # noqa: E731
    j = e["account.journal"].search([("type", "=", "general"), ("company_id", "=", c.id)], limit=1)
    for i, (name, method) in enumerate((("CNC machine", "linear"), ("Van", "degressive"), ("Old press", "linear"))):
        common = {"name": name, "original_value": 48000.55 / (i + 1), "acquisition_date": TODAY - relativedelta(years=i + 1),
                  "company_id": c.id, "account_asset_id": find("asset_fixed").id}
        how = {"method": method, "method_number": 5, "method_period": "12"}
        books = [find("asset_fixed").id, (find("expense_depreciation") or find("expense")).id]
        if SERIES < 20:
            a = mk("account.asset", _env=e, **common, **how, salvage_value=1000, journal_id=j.id,
                   account_depreciation_id=books[0], account_depreciation_expense_id=books[1])
        else:  # how it is written off is a record of its own
            model = mk("account.depreciation.model", _env=e, name=f"{name}, five years", **how, company_id=c.id, journal_id=j.id,
                       ledger_depreciation_account_id=books[0], ledger_expense_account_id=books[1])
            a = mk("account.asset", _env=e, **common, variant_ids=[Command.create({
                "model_id": model.id, "salvage_value": 1000, "prorata_date": common["acquisition_date"], "journal_id": j.id,
                "account_depreciation_id": books[0], "account_depreciation_expense_id": books[1]})])
            a = a if hasattr(a, "validate") else a.variant_ids
        if i < 2:
            a.validate()


# --- work -----------------------------------------------------------------------------------


@step
def sales():
    for slug, u in U.items():
        e, prods = co(slug), [K["product", slug, r["id"]] for r in u["products"]]
        for i, r in enumerate(u["customers"]):
            o = mk("sale.order", _env=e, partner_id=K["partner", r["id"]].id, company_id=K["co", slug].id,
                   date_order=datetime.now() - timedelta(days=9 * i), client_order_ref=f"PO {i}",
                   order_line=[Command.create({"product_id": prods[(i + j) % len(prods)].id, "product_uom_qty": j + 1})
                               for j in range(i % 3 + 1)])
            if i % 4:
                o.action_confirm()
            if i % 4 == 2:
                o._create_invoices().action_post()
            if i % 9 == 8:
                o._action_cancel()
            K.setdefault(("orders", slug), env["sale.order"])
            K["orders", slug] |= o


@step
def purchases():
    for slug, u in U.items():
        e, parts = co(slug), K.get(("parts", slug)) or [K["product", slug, r["id"]] for r in u["products"]]
        for i, r in enumerate(u["suppliers"]):
            o = mk("purchase.order", _env=e, partner_id=K["partner", r["id"]].id, company_id=K["co", slug].id,
                   order_line=[Command.create({"product_id": parts[(i + j) % len(parts)].id, "product_qty": 10 + j,
                                               "price_unit": 3.33, "name": "x", "date_planned": datetime.now()})
                               for j in range(3)])
            if i % 3:
                o.button_confirm()
            if i % 3 == 2:
                for pick in o.picking_ids.filtered(lambda x: x.state != "done"):
                    for mv in pick.move_ids:
                        mv.quantity = mv.product_uom_qty if i % 2 else mv.product_uom_qty - 4
                        mv.picked = True
                    pick.with_context(skip_backorder=True).button_validate()


@step
def stock():
    e, c = co("bean-forge"), K["co", "bean-forge"]
    wh = K["wh", "bean-forge"]
    second = mk("stock.warehouse", _env=e, name="Rotterdam", code="RDM", company_id=c.id)
    second.write({"reception_steps": "three_steps", "delivery_steps": "pick_pack_ship"})
    shelf = mk("stock.location", name="Shelf A/1 é", location_id=wh.lot_stock_id.id, usage="internal", company_id=c.id)
    Q = e["stock.quant"].with_context(inventory_mode=True)
    for i in range(6):
        lot = mk("stock.lot", _env=e, name=f"LOT-{i:03d}", product_id=K["lot"].id, company_id=c.id)
        Q.create({"product_id": K["lot"].id, "location_id": shelf.id, "lot_id": lot.id,
                  "inventory_quantity": 12.345 * (i + 1)}).action_apply_inventory()
    for p in K["parts", "bean-forge"][:8]:
        Q.create({"product_id": p.id, "location_id": wh.lot_stock_id.id, "inventory_quantity": 40}).action_apply_inventory()
    sold = K["parts", "bean-forge"][9]
    pick = mk("stock.picking", _env=e, picking_type_id=wh.out_type_id.id, location_id=wh.lot_stock_id.id,
              location_dest_id=env.ref("stock.stock_location_customers").id, partner_id=K["nasty"][0].id,
              move_ids=[Command.create({"product_id": sold.id, "product_uom_qty": 7, "name": "x",
                                        "location_id": wh.lot_stock_id.id,
                                        "location_dest_id": env.ref("stock.stock_location_customers").id}
                                       if SERIES < 19 else
                                       {"product_id": sold.id, "product_uom_qty": 7, "location_id": wh.lot_stock_id.id,
                                        "location_dest_id": env.ref("stock.stock_location_customers").id})])
    pick.action_confirm()
    pick.move_ids.write({"quantity": 7, "picked": True})
    pick.button_validate()  # shipped what was not there
    assert e["stock.quant"].search([("product_id", "=", sold.id), ("quantity", "<", 0)]), "no negative stock"
    mk("stock.warehouse.orderpoint", _env=e, product_id=sold.id, product_min_qty=5, product_max_qty=50,
       warehouse_id=wh.id, location_id=wh.lot_stock_id.id)
    broken = {"product_id": K["parts", "bean-forge"][0].id, "company_id": c.id, "location_id": wh.lot_stock_id.id}
    if has("stock.scrap"):
        mk("stock.scrap", _env=e, **broken, scrap_qty=1.5).action_validate()
    else:  # 20: a move to the scrap location
        mv = mk("stock.move", _env=e, **broken, product_uom_qty=1.5, is_scrap=True, location_dest_id=c.scrap_location_id.id)
        mv._action_confirm()
        mv.write({"quantity": 1.5, "picked": True})
        mv._action_done()


@step
def manufacturing():
    need("mrp.production")
    for slug in ("bean-forge", "unicorn-inc"):
        for i, r in enumerate(U[slug]["boms"][:4]):
            top = K["bom", slug, "top", r["id"]]
            mo = mk("mrp.production", _env=co(slug), product_id=top.id, product_qty=1, bom_id=K["bom", slug, r["id"]].id,
                    company_id=K["co", slug].id)
            if i:
                mo.action_confirm()
            if i == 2:
                if top.tracking == "serial":
                    lot = mk("stock.lot", _env=co(slug), name=f"SN-{slug}-1", product_id=top.id, company_id=K["co", slug].id)
                    if "lot_producing_ids" in mo._fields:
                        mo.lot_producing_ids = [Command.set(lot.ids)]
                    else:
                        mo.lot_producing_id = lot
                mo.qty_producing = 1
                mo._set_qty_producing()
                for mv in mo.move_raw_ids.filtered(lambda m: m.product_id.tracking in ("lot", "serial")):
                    lot = mk("stock.lot", _env=co(slug), name=f"SN-part-{mv.id}", product_id=mv.product_id.id,
                             company_id=K["co", slug].id)
                    mv.lot_ids = [Command.set(lot.ids)]
                mo.move_raw_ids.write({"picked": True})
                mo.with_context(skip_consumption=True, skip_backorder=True).button_mark_done()
            if i == 3:
                mo.action_cancel()


@step
def projects():
    for slug, u in U.items():
        e, c = co(slug), K["co", slug]
        stages = [mk("project.task.type", name=n, fold=n == "Done", sequence=i)
                  for i, n in enumerate(("Backlog", "Doing", "Done"))]
        for r in u["projects"]:
            p = K.get(("partner", r.get("customer_ref")))
            proj = mk("project.project", _env=e, name=r["name"], partner_id=p and p.id, company_id=c.id,
                      date_start=r["start"], date=r["end"], description=r.get("narrative"), allow_timesheets=True,
                      type_ids=[Command.set([s.id for s in stages])])
            K["project", r["id"]] = proj
            for t in r["tasks"]:
                user = K.get(("user", t.get("assignee")))
                task = mk("project.task", _env=e, name=t["title"], project_id=proj.id, company_id=c.id,
                          user_ids=[Command.set(user.ids if user else [])],
                          stage_id=stages[2 if t.get("done") else 0].id, allocated_hours=8,
                          state="1_done" if t.get("done") else "01_in_progress")
                emp = K.get(("emp", t.get("assignee")))
                if emp:
                    mk("account.analytic.line", _env=e, name="Hours", project_id=proj.id, task_id=task.id,
                       employee_id=emp.id, unit_amount=2.25, date=TODAY - timedelta(days=random.randint(1, 90)))


@step
def difficult_tasks():
    e, c = co("bean-forge"), K["co", "bean-forge"]
    proj = mk("project.project", _env=e, name="Old project, archived", company_id=c.id, allow_timesheets=True)
    parent = env["project.task"]
    for i in range(6):
        parent = mk("project.task", _env=e, name=f"Depth {i} {NASTY[i]}", project_id=proj.id, parent_id=parent.id)
    a, b = (mk("project.task", _env=e, name=n, project_id=proj.id) for n in ("First", "Then"))
    proj.allow_task_dependencies = True
    b.depend_on_ids = [Command.link(a.id)]
    b.description = "<table><tr><td>cell</td></tr></table><img src='data:image/png;base64," + base64.b64encode(PNG).decode() + "'/>"
    mk("mail.activity", res_model_id=env.ref("project.model_project_task").id, res_id=a.id, user_id=env.user.id,
       activity_type_id=env.ref("mail.mail_activity_data_todo").id, date_deadline=TODAY - timedelta(days=400))
    for i in range(250):
        a.message_post(body=f"Message {i} {NASTY[i % 14]}")
    a.message_subscribe(K["nasty"].filtered("active").ids)
    proj.active = False
    definition = [{"name": "aa11bb22cc33dd44", "type": "selection", "string": "Colour é", "selection": [["r", "Red"], ["b", "Blue"]]},
                  {"name": "ee11bb22cc33dd44", "type": "many2one", "string": "Supplier", "comodel": "res.partner"}]
    live = K["project", U["bean-forge"]["projects"][0]["id"]]
    live.task_properties_definition = definition
    live.task_ids[0].task_properties = {"aa11bb22cc33dd44": "b", "ee11bb22cc33dd44": K["nasty"][0].id}


# --- Enterprise -----------------------------------------------------------------------------


@step
def helpdesk():
    need("helpdesk.ticket")
    e, c = co("bean-forge"), K["co", "bean-forge"]
    stages = [mk("helpdesk.stage", name=n, sequence=i, fold=n == "Solved") for i, n in enumerate(("New", "Waiting", "Solved"))]
    team = mk("helpdesk.team", _env=e, name="Roaster support", company_id=c.id, use_sla=True, use_helpdesk_timesheet=True,
              stage_ids=[Command.set([s.id for s in stages])], member_ids=[Command.set(K["user", "teun-boon"].ids)])
    kinds = [mk("helpdesk.ticket.type", name=n) for n in ("Broken", "Question " + NASTY[2])] if has("helpdesk.ticket.type") else []
    tags = [mk("helpdesk.tag", name=n) for n in ("urgent", "warranty é")]
    mk("helpdesk.sla", _env=e, name="Answer in 8 hours", team_id=team.id, time=8, stage_id=stages[1].id, priority="0")
    customers = U["bean-forge"]["customers"]
    for i in range(40):
        t = mk("helpdesk.ticket", _env=e, name=f"Ticket {i} {NASTY[i % 13]}", team_id=team.id,
               partner_id=K["partner", customers[i % 20]["id"]].id if i % 8 else False,                tag_ids=[Command.set([tags[i % 2].id])], stage_id=stages[i % 3].id, **({"ticket_type_id": kinds[i % 2].id} if kinds else {}),
               priority=str(i % 4),
               description="<p>It does not roast</p>", user_id=K["user", "teun-boon"].id if i % 2 else False)
        if i % 10 == 0:
            t.message_post(body="See the picture", attachments=[("foto.png", PNG)])
            t.active = i != 30
        K.setdefault("tickets", env["helpdesk.ticket"])
        K["tickets"] |= t


@step
def documents():
    need("documents.document")
    e = co("bean-forge")
    D = "documents.document"
    top = mk(D, _env=e, name="Finance é", type="folder", company_id=K["co", "bean-forge"].id)
    parent = top
    for i in range(5):
        parent = mk(D, _env=e, name=f"Level {i}", type="folder", folder_id=parent.id)
    tags = [mk("documents.tag", name=n) for n in ("Contract", "2019 / old")]
    for i, (name, data) in enumerate((("contract.pdf", PDF), ("naam zonder extensie", b"plain text"), ("empty.txt", b""),
                                      ("big.bin", os.urandom(3_000_000)), (NASTY[5] + ".png", PNG), ("same-1.pdf", PDF))):
        d = mk(D, _env=e, name=name, raw=data, folder_id=(parent if i % 2 else top).id,
               tag_ids=[Command.set([tags[i % 2].id])], partner_id=K["nasty"][0].id, owner_id=env.user.id)
        K["doc", i] = d
    mk(D, _env=e, name="A link", type="url", url="https://example.com/?a=1&b=2", folder_id=top.id)
    mk(D, _env=e, name="Asked for, never came", type="request" if SERIES >= 20 else "binary", folder_id=top.id)
    K["doc", 5].active = False
    K["doc", 0].access_via_link = "view"


@step
def signatures():
    need("sign.request")
    role = env["sign.item.role"].search([], limit=1)
    kind = env["sign.item.type"].search([("item_type", "=", "signature")], limit=1)
    text = env["sign.item.type"].search([("item_type", "=", "text")], limit=1)
    K["nasty"][0].email = "sign@example.com"
    att = mk("ir.attachment", name="Contract.pdf", raw=PDF, mimetype="application/pdf")
    item = lambda: [Command.create({"type_id": t.id, "responsible_id": role.id, "page": 1, "posX": 0.1, "posY": y,  # noqa: E731
                                        "width": 0.2, "height": 0.05, "required": True})
                        for t, y in ((kind, 0.5), (text, 0.7))]
    if "sign.document" in env:
        t = mk("sign.template", name="Contract é")
        mk("sign.document", template_id=t.id, attachment_id=att.id, sign_item_ids=item())
    else:
        t = mk("sign.template", attachment_id=att.id, sign_item_ids=item())
    for i, state in enumerate(("sent", "signed", "canceled")):
        r = env["sign.request"].with_context(no_sign_mail=True).create({
            "template_id": t.id, "reference": f"Contract {i} {NASTY[0]}",
            "request_item_ids": [Command.create({"partner_id": K["nasty"][0].id if i else K["portal"].partner_id.id,
                                                 "role_id": role.id})]})
        if state == "canceled":
            r.cancel()
        K["sign", state] = r
    # A signed one, as the database holds it: the drawing itself needs a browser.
    r = K["sign", "signed"]
    env.flush_all()
    env.cr.execute("UPDATE sign_request_item SET state='completed', signing_date=now() WHERE sign_request_id=%s", [r.id])
    env.cr.execute("UPDATE sign_request SET state='signed' WHERE id=%s", [r.id])
    env.invalidate_all()


@step
def knowledge():
    need("knowledge.article")
    parent = env["knowledge.article"]
    for i in range(6):
        parent = mk("knowledge.article", name=f"Article {i} {NASTY[i]}", parent_id=parent.id, icon="☕",
                    body=f"<h1>{i}</h1><p>Text with <a href='/odoo/contacts'>a link</a></p>"
                         f"<ul class='o_checklist'><li class='o_checked'>done</li></ul>",
                    **({} if parent else {"internal_permission": "write"}))
    mk("knowledge.article", name="Private", body="<p>only me</p>", internal_permission="none",
       article_member_ids=[Command.create({"partner_id": env.user.partner_id.id, "permission": "write"})])
    mk("knowledge.article", name="Read only", body="<p>all read</p>", internal_permission="read", is_locked=True,
       article_member_ids=[Command.create({"partner_id": env.user.partner_id.id, "permission": "write"})])


@step
def subscriptions():
    need("sale.subscription.plan")
    e, c = co("provisional-bureau"), K["co", "provisional-bureau"]
    plan = {u: mk("sale.subscription.plan", _env=e, name=f"Per {u}", billing_period_value=1, billing_period_unit=u,
                  company_id=c.id) for u in ("month", "year")}
    p = mk("product.product", _env=e, name="Stewardship retainer", type="service", recurring_invoice=True, list_price=2500,
           company_id=c.id, invoice_policy="order")
    for i, r in enumerate(U["provisional-bureau"]["customers"][:9]):
        o = mk("sale.order", _env=e, partner_id=K["partner", r["id"]].id, company_id=c.id,
               plan_id=plan["year" if i % 3 == 0 else "month"].id, start_date=TODAY - relativedelta(months=i),
               order_line=[Command.create({"product_id": p.id, "product_uom_qty": 1})])
        if i % 4:
            o.action_confirm()
        if i == 5:
            o.set_close()
        if i == 6:
            o._create_recurring_invoice()


@step
def rental():
    e, c = co("bean-forge"), K["co", "bean-forge"]
    fields_ = env["product.template"]._fields
    rent = {"rent_ok": True} if "rent_ok" in fields_ else {"rent_periodicity": "days"} if "rent_periodicity" in fields_ else None
    if not rent:
        raise Skip("no rental")
    p = mk("product.product", _env=e, name="Demo roaster, for rent", type="consu", **rent, list_price=100, company_id=c.id)
    start = datetime.now().replace(microsecond=0) - timedelta(days=2)
    o = mk("sale.order", _env=e.context and e(context=dict(e.context, in_rental_app=True)), partner_id=K["nasty"][1].id,
           company_id=c.id, is_rental_order=True, rental_start_date=start, rental_return_date=start + timedelta(days=5),
           order_line=[Command.create({"product_id": p.id, "product_uom_qty": 1, "is_rental": True})])
    o.action_confirm()


@step
def planning():
    need("planning.slot")
    e = co("bean-forge")
    roles = [mk("planning.role", name=n, color=i) for i, n in enumerate(("Assembly", "Service é"))]
    day = datetime.now().replace(hour=8, minute=0, second=0, microsecond=0)
    for i, r in enumerate(U["bean-forge"]["employees"][:10]):
        who = K["emp", r["id"]].resource_id if i % 5 else env["resource.resource"]
        s = mk("planning.slot", _env=e, **({"resource_ids": [Command.set(who.ids)]} if SERIES >= 20 else {"resource_id": who.id}),
               role_id=roles[i % 2].id, start_datetime=day + timedelta(days=i), company_id=K["co", "bean-forge"].id,
               end_datetime=day + timedelta(days=i, hours=8), name=NASTY[i], allocated_percentage=100 if i % 3 else 50)
        if i % 2:
            s.write({"state": "2_published" if SERIES >= 20 else "published"})


@step
def field_service():
    e, c = co("bean-forge"), K["co", "bean-forge"]
    if "planning.slot" in env and "worksheet_template_id" in env["planning.slot"]._fields:  # 20: a visit is a shift
        for i, r in enumerate(U["bean-forge"]["customers"][:8]):
            at = datetime.now().replace(microsecond=0) + timedelta(days=i)
            mk("planning.slot", _env=e, name=f"Visit {r['name']}", partner_id=K["partner", r["id"]].id, company_id=c.id,
               start_datetime=at, end_datetime=at + timedelta(hours=3))
        return
    if "is_fsm" not in env["project.project"]._fields:
        raise Skip("no Field Service")
    proj = env["project.project"].search([("is_fsm", "=", True), ("company_id", "in", [c.id, False])], limit=1) or mk(
        "project.project", _env=e, name="Field Service", is_fsm=True, company_id=c.id, allow_timesheets=True, allow_billable=True)
    for i, r in enumerate(U["bean-forge"]["customers"][:8]):
        t = mk("project.task", _env=e, name=f"Visit {r['name']}", project_id=proj.id, partner_id=K["partner", r["id"]].id,
               planned_date_begin=datetime.now().replace(microsecond=0) + timedelta(days=i),
               date_deadline=datetime.now().replace(microsecond=0) + timedelta(days=i, hours=3))
        if i % 4 == 3:
            t.with_context(skip_worksheet=True).action_fsm_validate(True)


@step
def quality():
    need("quality.check")
    e, c = co("bean-forge"), K["co", "bean-forge"]
    team = env["quality.alert.team"].search([], limit=1) or mk("quality.alert.team", name="Quality")
    kind = env.ref("quality_control.test_type_passfail")
    op = e["stock.picking.type"].search([("company_id", "=", c.id), ("code", "=", "incoming")], limit=1)
    pt = mk("quality.point", _env=e, title="Look at it é", team_id=team.id, test_type_id=kind.id, company_id=c.id,
            picking_type_ids=[Command.set(op.ids)])
    for i in range(4):
        q = mk("quality.check", _env=e, point_id=pt.id, team_id=team.id, test_type_id=kind.id, company_id=c.id,
               product_id=K["lot"].id)
        q.do_pass() if i % 2 else (i and q.do_fail())
    mk("quality.alert", _env=e, title="Scratched drum", team_id=team.id, company_id=c.id, product_id=K["lot"].id)


@step
def plm():
    need("mrp.eco")
    e, c = co("bean-forge"), K["co", "bean-forge"]
    r = U["bean-forge"]["boms"][0]
    kind = env["mrp.eco.type"].search([], limit=1) or mk("mrp.eco.type", name="Change")
    eco = mk("mrp.eco", _env=e, name="Better burner", type_id=kind.id, type="bom", company_id=c.id,
             product_tmpl_id=K["bom", "bean-forge", "top", r["id"]].product_tmpl_id.id,
             bom_id=K["bom", "bean-forge", r["id"]].id)
    eco.action_new_revision()


@step
def approvals():
    need("approval.request")
    e, c = co("bean-forge"), K["co", "bean-forge"]
    cat = mk("approval.category", _env=e, name="Buy something é", company_id=c.id, approval_minimum=1, has_amount="required",
             approver_ids=[Command.create({"user_id": K["user", "teun-boon"].id, "required": True})])
    for i in range(3):
        a = mk("approval.request", _env=e, name=f"Request {i}", category_id=cat.id, amount=10.5 * i + 1,
               request_owner_id=env.user.id)
        if i:
            a.action_confirm()
        if i == 2:
            a.with_user(K["user", "teun-boon"]).action_approve()


@step
def appointments():
    need("appointment.type")
    t = mk("appointment.type", name="Roastery tour é", appointment_duration=1.5, appointment_tz="Europe/Amsterdam", staff_user_ids=[Command.set(env.user.ids)],
           question_ids=[Command.create({"name": "Milk?", "question_type": "select",
                                         "answer_ids": [Command.create({"name": n}) for n in ("Yes", "No")]})])
    start = datetime.now().replace(microsecond=0) + timedelta(days=3)
    mk("calendar.event", name="Tour with " + NASTY[2], start=start, stop=start + timedelta(hours=1), appointment_type_id=t.id,
       partner_ids=[Command.set(env.user.partner_id.ids)])
    mk("calendar.event", name="Every week", start=start, stop=start + timedelta(hours=1), recurrency=True,
       rrule_type="weekly", interval=1, end_type="count", count=20, **{["sun", "mon", "tue", "wed", "thu", "fri", "sat"][
           (start.weekday() + 1) % 7]: True})


@step
def marketing():
    need("marketing.campaign")
    c = mk("marketing.campaign", name="Win back é", model_id=env.ref("base.model_res_partner").id,
           **{"enroll_domain" if SERIES >= 20 else "domain": "[('ref','like','nasty')]"})
    mail = mk("mailing.mailing", subject="We miss you ${object.name}", body_arch="<p>Hi <t t-out='object.name'/></p>",
              body_html="<p>Hi <t t-out='object.name'/></p>", mailing_model_id=env.ref("base.model_res_partner").id,
              use_in_marketing_automation=True, mailing_type="mail")
    mk("marketing.activity", name="First mail", campaign_id=c.id, activity_type="mail" if SERIES >= 20 else "email", mass_mailing_id=mail.id,
       trigger_type="begin", interval_number=1, interval_type="days")
    lst = mk("mailing.list", name="Newsletter é")
    for i in range(50):
        mk("mailing.contact", name=f"Reader {i}", email=f"reader{i}@example.com", list_ids=[Command.set(lst.ids)])


@step
def spreadsheets():
    need("documents.document")
    data = {"version": 21, "sheets": [{"id": "s1", "name": "Sheet é", "cells": {"A1": {"content": "=1+1"}}}]}
    d = mk("documents.document", name="Budget é", handler="spreadsheet", mimetype="application/o-spreadsheet",
           spreadsheet_data=json.dumps(data))
    assert d.handler == "spreadsheet"
    g = env["spreadsheet.dashboard.group"].search([], limit=1)
    mk("spreadsheet.dashboard", name="Own dashboard é", dashboard_group_id=g.id, spreadsheet_data=json.dumps(data))


# --- made by the customer: Studio, fields, views, automations -------------------------------


@step
def own_fields():
    def field(model, name, label, ttype, **vals):
        return mk("ir.model.fields", model_id=env["ir.model"]._get(model).id, name=name, field_description=label,
                  ttype=ttype, state="manual", **vals)

    field("res.partner", "x_erp_number", "ERP number", "char", index=True)
    field("res.partner", "x_studio_grade", "Grade é", "selection",
          selection_ids=[Command.create({"value": v, "name": v.upper(), "sequence": i}) for i, v in enumerate("abc")])
    field("sale.order", "x_total_twice", "Total twice", "float", compute="for r in self: r['x_total_twice'] = r.amount_total * 2",
          depends="amount_total", readonly=True)
    env["ir.model"].create({"name": "Machine é", "model": "x_machine", "state": "manual", "is_mail_thread": True,
                            "field_id": [Command.create({"name": "x_name", "field_description": "Name", "ttype": "char"}),
                                         Command.create({"name": "x_partner_id", "field_description": "Owner",
                                                         "ttype": "many2one", "relation": "res.partner"})]})
    allow("machine", "x_machine", env.ref("base.group_user"))
    if has("helpdesk.ticket"):  # own field to an Enterprise model, and one on it
        field("x_machine", "x_ticket_id", "Ticket", "many2one", relation="helpdesk.ticket")
        field("helpdesk.ticket", "x_machine_id", "Machine", "many2one", relation="x_machine")


@step
def own_records():
    fresh()  # own_fields made a model
    if "x_machine" not in env:
        raise AssertionError("own_fields did not make the model")
    for i, p in enumerate(K["nasty"]):
        p.write({"x_erp_number": f"ERP-{i}", "x_studio_grade": "abc"[i % 3]})
        m = env["x_machine"].create({"x_name": f"Machine {i}", "x_partner_id": p.id})
        if "x_ticket_id" in m._fields:
            m.x_ticket_id = K["tickets"][i]
            K["tickets"][i].x_machine_id = m


@step
def own_views():
    def view(name, base, arch, studio=False):
        b = env.ref(base)
        v = mk("ir.ui.view", name=name, model=b.model, inherit_id=b.id, arch=arch, type=b.type)
        if studio and env["ir.module.module"].search([("name", "=", "studio_customization")]):
            env["ir.model.data"].create({"module": "studio_customization", "name": name.replace(" ", "_").lower(),
                                         "model": "ir.ui.view", "res_id": v.id, "studio": True})
        return v

    if has("web_studio.export.model") or "studio" in env["ir.model.data"]._fields:
        env["ir.module.module"].get_studio_module()
    view("Own partner fields", "base.view_partner_form", "<data><field name='vat' position='after'>"
         "<field name='x_erp_number'/><field name='x_studio_grade' widget='radio'/></field></data>", studio=True)
    view("Own order total", "sale.view_order_form", "<field name='payment_term_id' position='after'><field name='x_total_twice'/></field>")
    if has("helpdesk.ticket"):
        view("Own ticket field", "helpdesk.helpdesk_ticket_view_form",
             "<field name='partner_id' position='after'><field name='x_machine_id'/></field>", studio=True)
    env.ref("web.external_layout_standard").with_context(lang="en_US")
    tree = "tree" if SERIES < 18 else "list"
    mk("ir.ui.view", name="Machines", model="x_machine", type=tree, arch=f"<{tree}><field name='x_name'/><field name='x_partner_id'/></{tree}>")
    act = mk("ir.actions.act_window", name="Machines é", res_model="x_machine", view_mode=f"{tree},form")
    mk("ir.ui.menu", name="Machines é", action=f"ir.actions.act_window,{act.id}", sequence=99)
    page = env["website.page"].create({"name": "About é", "url": "/about-us-own", "type": "qweb", "is_published": True,
                                       "key": "website.about_own", "arch":
                                       "<t t-name='website.about_own'><t t-call='website.layout'><div id='wrap'><h1>Bean é</h1></div></t></t>"})
    assert page


@step
def own_automations():
    act = lambda model, name, code: mk("ir.actions.server", name=name, model_id=env["ir.model"]._get(model).id,  # noqa: E731
                                       state="code", code=code)
    act("res.partner", "Own action", "for r in records: r['comment'] = r.comment or 'x'")
    for model in ["crm.lead"] + (["helpdesk.ticket"] if has("helpdesk.ticket") else []):
        auto = mk("base.automation", name=f"On new {model} é", model_id=env["ir.model"]._get(model).id, trigger="on_create")
        a = act(model, f"Set priority {model}", "for r in records: r['priority'] = '1'")
        a.write({"usage": "base_automation", "base_automation_id": auto.id})
    mk("ir.cron", name="Own nightly job", model_id=env.ref("base.model_res_partner").id, state="code", code="pass",
       interval_number=1, interval_type="days", active=True)
    mk("mail.template", name="Own mail é", model_id=env.ref("sale.model_sale_order").id, subject="Order {{ object.name }}",
       body_html="<p>Dear <t t-out='object.partner_id.name'/>, <t t-if='object.amount_total &gt; 100'>thanks</t></p>")
    mk("ir.filters", name="Own filter é", model_id="account.move", domain="[('state','=','posted')]",
       context="{'group_by': ['partner_id', 'invoice_date:month']}", **({"user_id": False} if SERIES < 19 else {}))
    seq = mk("ir.sequence", name="Own number", code="own.number", prefix="B%(year)s-", padding=6, use_date_range=True)
    seq.next_by_id()
    params = env["ir.config_parameter"].sudo()
    (params.set_str if SERIES >= 20 else params.set_param)("own.parameter", NASTY[7])


@step
def changed_by_hand():
    """What a person changes in Odoo's own records, that an upgrade may write back."""
    env.ref("sale.email_template_edi_sale").body_html = "<p>Changed by hand é</p>"
    env.ref("sale.menu_sale_order").name = "Offertes en orders"
    env.ref("base.user_admin").signature = "<p>--<br/>Admin é</p>"
    lead = env["crm.stage"].search([], limit=1)
    lead.with_context(lang="nl_NL").name = "Nieuw é"
    lay = env.ref("web.external_layout_standard")
    lay.arch_db = lay.arch_db.replace("</t>", "<!-- changed by hand --></t>", 1)


@step
def attachments():
    p = K["nasty"][0]
    for name, data, mime in ((".hidden", b"x", "text/plain"), ("no extension", b"", "application/octet-stream"),
                             ("ünï 🦄 (1) %20.pdf", PDF, "application/pdf"), ("../../etc/passwd", b"x", "text/plain"),
                             ("n" * 240 + ".txt", b"long", "text/plain")):
        mk("ir.attachment", name=name, raw=data, mimetype=mime, res_model="res.partner", res_id=p.id)
    mk("ir.attachment", name="on a deleted record", raw=b"orphan", res_model="res.partner", res_id=999999999)
    lost = mk("ir.attachment", name="file is gone.bin", raw=os.urandom(5000), res_model="res.partner", res_id=p.id)
    env.flush_all()
    os.unlink(lost._full_path(lost.store_fname))  # the row stays, the file does not


counts = {}
for m in ("res.partner", "account.move", "account.move.line", "sale.order", "purchase.order", "stock.move", "stock.quant",
          "mrp.production", "project.task", "helpdesk.ticket", "documents.document", "sign.request", "knowledge.article",
          "planning.slot", "account.asset", "quality.check", "approval.request", "mail.message", "ir.attachment"):
    if m in env:
        counts[m] = env[m].sudo().with_context(active_test=False).search_count([])
print("SEED", json.dumps({"series": SERIES, "steps": len(STEPS), "counts": counts}))
for line in sorted(DROPPED):
    print("NOT IN THIS VERSION", line)
for line in SKIPPED:
    print("SKIPPED", line)
for line in FAILED:
    print("FAILED", line)
sys.stdout.flush()
os._exit(1 if FAILED else 0)
