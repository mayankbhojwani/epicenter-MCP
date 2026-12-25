"""
Django names models in strings: `ForeignKey("db.Issue")`, or
`settings.AUTH_USER_MODEL`. Nothing in the syntax links the two ends, so
without reading Django's own rule for them every such dependent is lost.

Every case here came from running Epicenter against Plane's backend.
"""

import pytest

# The shape Plane uses: an app package, its config, and a models package.
APP = {
    "shop/__init__.py": "",
    "shop/apps.py": """
        from django.apps import AppConfig

        class ShopConfig(AppConfig):
            name = "shop"
    """,
    "shop/models/__init__.py": "from .item import Item\n",
    "shop/models/item.py": """
        from django.db import models

        class Item(models.Model):
            pass
    """,
}


def app(**extra):
    """APP plus more model files, given as name=source."""
    return {**APP, **{f"shop/models/{name}.py": src for name, src in extra.items()}}


def references(edges):
    return {(e["source"], e["target"]) for e in edges if e["edge_type"] == "references"}


def references_from(edges, source):
    return {target for src, target in references(edges) if src == source}


@pytest.mark.parametrize("field", ["ForeignKey", "OneToOneField", "ManyToManyField"])
def test_model_named_by_string(parsed, field):
    _, edges = parsed(app(order=f"""
        from django.db import models

        class Order(models.Model):
            item = models.{field}("shop.Item")
    """))
    assert ("shop.models.order.Order", "shop.models.item.Item") in references(edges)


def test_model_named_by_to_keyword(parsed):
    _, edges = parsed(app(order="""
        from django.db import models

        class Order(models.Model):
            item = models.ForeignKey(on_delete=models.CASCADE, to="shop.Item")
    """))
    assert ("shop.models.order.Order", "shop.models.item.Item") in references(edges)


def test_field_imported_by_name(parsed):
    _, edges = parsed(app(order="""
        from django.db.models import ForeignKey, Model

        class Order(Model):
            item = ForeignKey("shop.Item")
    """))
    assert ("shop.models.order.Order", "shop.models.item.Item") in references(edges)


def test_model_name_ignores_case(parsed):
    """Plane writes "db.WorkSpace" for Workspace, and Django accepts it."""
    _, edges = parsed(app(order="""
        from django.db import models

        class Order(models.Model):
            item = models.ForeignKey("shop.ITEM")
    """))
    assert ("shop.models.order.Order", "shop.models.item.Item") in references(edges)


def test_bare_model_name_means_the_same_app(parsed):
    """Two apps each have an Item; a name with no dot means the nearer one."""
    files = app(order="""
        from django.db import models

        class Order(models.Model):
            item = models.ForeignKey("Item")
    """)
    files["other/__init__.py"] = ""
    files["other/models.py"] = """
        from django.db import models

        class Item(models.Model):
            pass
    """
    _, edges = parsed(files)
    assert references_from(edges, "shop.models.order.Order") == {"shop.models.item.Item"}


def test_through_model(parsed):
    _, edges = parsed(app(order="""
        from django.db import models

        class Line(models.Model):
            pass

        class Order(models.Model):
            items = models.ManyToManyField("shop.Item", through="Line")
    """))
    assert references_from(edges, "shop.models.order.Order") == {
        "shop.models.item.Item", "shop.models.order.Line",
    }


def test_app_label_override(parsed):
    """AppConfig.label replaces the package name as the app's label."""
    files = app(order="""
        from django.db import models

        class Order(models.Model):
            by_label = models.ForeignKey("store.Item")

        class Stale(models.Model):
            by_package = models.ForeignKey("shop.Item")
    """)
    files["shop/apps.py"] = """
        from django.apps import AppConfig

        class ShopConfig(AppConfig):
            name = "shop"
            label = "store"
    """
    _, edges = parsed(files)
    assert references_from(edges, "shop.models.order.Order") == {"shop.models.item.Item"}
    assert references_from(edges, "shop.models.order.Stale") == set()


def test_nested_app_without_a_config(parsed):
    """An app needs no apps.py; its label is then the package's last name."""
    _, edges = parsed({
        "site/shop/models.py": """
            from django.db import models

            class Item(models.Model):
                pass
        """,
        "site/billing/models.py": """
            from django.db import models

            class Invoice(models.Model):
                item = models.ForeignKey("shop.Item")
        """,
    })
    assert ("site.billing.models.Invoice", "site.shop.models.Item") in references(edges)


USER = """
    from django.db import models

    class User(models.Model):
        pass
"""

ORDER_WITH_BUYER = """
    from django.conf import settings
    from django.db import models

    class Order(models.Model):
        buyer = models.ForeignKey(settings.AUTH_USER_MODEL)
"""


def test_auth_user_model(parsed):
    files = app(user=USER, order=ORDER_WITH_BUYER)
    files["config/settings.py"] = 'AUTH_USER_MODEL = "shop.User"\n'
    _, edges = parsed(files)
    assert references_from(edges, "shop.models.order.Order") == {"shop.models.user.User"}


def test_auth_user_model_left_at_its_default(parsed):
    """Django's own auth.User is outside the codebase, and a local class that
    happens to be called User is not it."""
    _, edges = parsed(app(user=USER, order=ORDER_WITH_BUYER))
    assert references_from(edges, "shop.models.order.Order") == set()


def test_conflicting_user_models_are_not_guessed_between(parsed):
    files = app(user=USER, order=ORDER_WITH_BUYER)
    files["config/a.py"] = 'AUTH_USER_MODEL = "shop.User"\n'
    files["config/b.py"] = 'AUTH_USER_MODEL = "shop.Item"\n'
    _, edges = parsed(files)
    assert references_from(edges, "shop.models.order.Order") == set()


@pytest.mark.parametrize("target", ["self", "shop.Missing", "auth.Group", "Missing", ""])
def test_no_edge_without_a_known_model(parsed, target):
    _, edges = parsed(app(order=f"""
        from django.db import models

        class Order(models.Model):
            other = models.ForeignKey("{target}")
    """))
    assert references_from(edges, "shop.models.order.Order") == set()


def test_same_string_outside_a_field_is_only_text(parsed):
    _, edges = parsed(app(order="""
        def describe():
            return print("shop.Item")
    """))
    assert references_from(edges, "shop.models.order.describe") == set()


def test_migrations_do_not_count(parsed):
    """Migrations repeat every field, as a record of what the models were."""
    files = dict(APP)
    files["shop/migrations/0001_initial.py"] = """
        from django.db import migrations, models

        class Migration(migrations.Migration):
            operations = [
                migrations.AddField("order", "item", models.ForeignKey(to="shop.item")),
            ]
    """
    _, edges = parsed(files)
    assert not any(t == "shop.models.item.Item" and "migrations" in s
                   for s, t in references(edges))


def test_impact_continues_past_the_model_holding_the_field(graph):
    """The edge must start at the class. Credited to the module, as other
    class-body code is, the chain would stop at order.py and never reach the
    code using Order."""
    files = app(order="""
        from django.db import models

        class Order(models.Model):
            item = models.ForeignKey("shop.Item")
    """)
    files["shop/views.py"] = """
        from shop.models.order import Order

        def list_orders():
            return Order()
    """
    reached = {i.symbol: i.distance for i in graph(files).impact_of("shop.models.item.Item")}
    assert reached["shop.models.order.Order"] == 1
    assert reached["shop.views.list_orders"] == 2
