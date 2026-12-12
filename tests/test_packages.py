"""
Package-shaped projects: relative imports, public exports, and knowing what
not to walk into.

Every case here came from running Epicenter against a real library rather
than against flat single-directory samples.
"""

import os

import pytest

from epicenter.pipeline import parse_repository
from tests.conftest import call_edges, roles_of


def test_relative_import_resolves(parsed):
    """`from .store import Database` names pkg.store, not "store"."""
    nodes, edges = parsed({
        "pkg/__init__.py": "",
        "pkg/store.py": """
            class Database:
                def save(self, row): ...
        """,
        "pkg/svc.py": """
            from .store import Database

            def work(row):
                db = Database()
                db.save(row)
        """,
    })
    assert ("pkg.svc.work", "pkg.store.Database.save") in call_edges(edges)


def test_parent_relative_import_resolves(parsed):
    """`from ..store import Database`, two levels up."""
    nodes, edges = parsed({
        "pkg/__init__.py": "",
        "pkg/store.py": """
            class Database:
                def save(self, row): ...
        """,
        "pkg/inner/__init__.py": "",
        "pkg/inner/svc.py": """
            from ..store import Database

            def work(row):
                db = Database()
                db.save(row)
        """,
    })
    assert ("pkg.inner.svc.work", "pkg.store.Database.save") in call_edges(edges)


def test_public_exports_are_entrypoints(project):
    """A library's callers live outside the codebase, so its __init__
    re-exports are where execution enters."""
    root = project({
        "pkg/__init__.py": "from .api import public_thing\n",
        "pkg/api.py": """
            def public_thing(): ...

            def _private_helper(): ...
        """,
    })
    nodes, _ = parse_repository(str(root))
    assert "entrypoint" in roles_of(nodes, "pkg.api.public_thing")
    assert "entrypoint" not in roles_of(nodes, "pkg.api._private_helper")


def test_star_export_publishes_the_whole_module(project):
    root = project({
        "pkg/__init__.py": "from .api import *\n",
        "pkg/api.py": "def exported(): ...\n",
    })
    nodes, _ = parse_repository(str(root))
    assert "entrypoint" in roles_of(nodes, "pkg.api.exported")


def test_indexing_a_package_directory_keeps_its_name(project, tmp_path):
    """Pointing at networkx/ or src/mypackage/ must not drop the package's own
    name, or its absolute self-imports match nothing."""
    project({
        "__init__.py": "",
        "core.py": "def work(): ...\n",
    }, name="mypackage")
    nodes, _ = parse_repository(str(tmp_path / "mypackage"))
    titles = {n["title"] for n in nodes}
    assert "mypackage.core.work" in titles


def test_pytest_lifecycle_hooks_count_as_tests(parsed):
    """setup_class is called by the runner, and lives on shared base classes
    that are not named Test* at all."""
    nodes, _ = parsed({
        "tests/base_test.py": """
            class BaseMixingSuite:
                def setup_class(cls): ...
        """,
    })
    assert "test" in roles_of(nodes, "tests.base_test.BaseMixingSuite.setup_class")


def test_environment_directories_are_not_walked(project, tmp_path):
    """A virtualenv named anything at all must be skipped; indexing one
    floods the graph with thousands of third-party symbols."""
    root = project({
        "main.py": "def go(): ...\n",
        "custom-env/pyvenv.cfg": "home = /usr/bin\n",
        "custom-env/lib/site.py": "def library_thing(): ...\n",
        "conda-style/conda-meta/history": "",
        "conda-style/lib/other.py": "def another_thing(): ...\n",
    })
    nodes, _ = parse_repository(str(root))
    titles = {n["title"] for n in nodes}
    assert any("go" in t for t in titles)
    assert not any("library_thing" in t for t in titles)
    assert not any("another_thing" in t for t in titles)


SRC_LAYOUT = {
    "src/mypkg/__init__.py": "",
    "src/mypkg/store.py": "def save(row): ...\n",
    "src/mypkg/app.py": """
        from mypkg.store import save

        def work(row):
            save(row)
    """,
}


@pytest.mark.parametrize("config", [
    '[tool.setuptools]\npackages = ["src/mypkg"]\n',
    '[tool.setuptools]\npackage-dir = {"" = "src"}\n',
    '[tool.setuptools.packages.find]\nwhere = ["src"]\n',
], ids=["packages", "package-dir", "find-where"])
def test_setuptools_src_layout_resolves_absolute_imports(parsed, config):
    """Code under src/ imports itself as `mypkg`, never `src.mypkg`."""
    pytest.importorskip("tomllib")    # stdlib from 3.11; no detection on 3.10
    _, edges = parsed({
        **SRC_LAYOUT,
        "pyproject.toml": config,
    })
    assert ("mypkg.app.work", "mypkg.store.save") in call_edges(edges)


def test_hatch_src_layout_resolves_absolute_imports(parsed):
    pytest.importorskip("tomllib")
    _, edges = parsed({
        **SRC_LAYOUT,
        "pyproject.toml": """
            [tool.hatch.build.targets.wheel]
            packages = ["src/mypkg"]
        """,
    })
    assert ("mypkg.app.work", "mypkg.store.save") in call_edges(edges)


def test_undeclared_src_directory_keeps_its_name(parsed):
    """A directory merely called src may be a real package, so it is only
    stripped when pyproject.toml declares it as a layout."""
    nodes, _ = parsed({
        "src/__init__.py": "",
        "src/app.py": "def work(): ...\n",
        "pyproject.toml": "[project]\nname = 'thing'\n",
    })
    titles = {n["title"] for n in nodes}
    assert "src.app.work" in titles
    assert "app.work" not in titles


@pytest.mark.parametrize("metadata", [
    {"pyproject.toml": '[build-system]\nbuild-backend = "flit_core.buildapi"\n'},
    {"setup.py": 'from setuptools import setup\nsetup(package_dir={"": "src"})\n'},
], ids=["flit", "setup.py"])
def test_src_layout_needs_no_declaration(parsed, metadata):
    """Flit and setuptools find src/ themselves, and setup.py cannot be read
    without running it, so most src projects declare nothing readable."""
    _, edges = parsed({**SRC_LAYOUT, **metadata})
    assert ("mypkg.app.work", "mypkg.store.save") in call_edges(edges)


def test_src_imported_by_name_is_not_a_layout(parsed):
    """Applications do write `from src.store import save`, with no
    src/__init__.py. Dropping the name there would break every import."""
    _, edges = parsed({
        "pyproject.toml": "[project]\nname = 'thing'\n",
        "src/store.py": "def save(row): ...\n",
        "main.py": """
            from src.store import save

            def work(row):
                save(row)
        """,
    })
    assert ("main.work", "src.store.save") in call_edges(edges)


def edge_set(edges):
    return {(e["source"], e["target"], e["edge_type"]) for e in edges}


def test_import_through_package_reaches_the_definition(parsed):
    """`from ..shapes import Tag` names pkg.shapes.Tag, but the class is
    pkg.shapes.tag.Tag. Werkzeug's ETags lost its real users this way."""
    _, edges = parsed({
        "pkg/__init__.py": "",
        "pkg/shapes/__init__.py": "from .tag import Tag as Tag\n",
        "pkg/shapes/tag.py": """
            class Tag:
                @classmethod
                def parse(cls, value): ...
        """,
        "pkg/web/__init__.py": "",
        "pkg/web/direct.py": """
            from ..shapes import Tag

            def read(value):
                return Tag.parse(value)

            def annotated(tag: Tag):
                tag.parse("x")
        """,
        "pkg/web/aliased.py": """
            from .. import shapes as sh

            def read(value):
                return sh.Tag.parse(value)

            class Child(sh.Tag): ...
        """,
    })
    found = edge_set(edges)
    for caller in ("direct.read", "direct.annotated", "aliased.read"):
        assert (f"pkg.web.{caller}", "pkg.shapes.tag.Tag.parse", "calls") in found
    assert ("pkg.web.direct", "pkg.shapes.tag.Tag", "imports") in found
    assert ("pkg.web.aliased.Child", "pkg.shapes.tag.Tag", "inherits") in found


def test_chained_star_reexports_reach_the_definition(parsed):
    """networkx publishes nearly everything through nested star imports."""
    _, edges = parsed({
        "pkg/__init__.py": "from pkg.algos import *\n",
        "pkg/algos/__init__.py": "from pkg.algos.paths import *\n",
        "pkg/algos/paths.py": "def shortest(g): ...\n",
        "use.py": """
            import pkg as p

            def run(g):
                return p.shortest(g)
        """,
    })
    assert ("use.run", "pkg.algos.paths.shortest") in call_edges(edges)


def test_circular_reexports_terminate(parsed):
    _, edges = parsed({
        "a.py": "from b import thing\nfrom b import *\n",
        "b.py": "from a import thing\nfrom a import *\n",
        "use.py": "from a import thing\n\ndef run():\n    thing()\n",
    })
    assert any(source == "use.run" for source, _ in call_edges(edges))


def test_import_at_the_foot_of_a_module_is_seen_by_functions_above(parsed):
    """Where a circular import forces it to the bottom, as in werkzeug.http."""
    _, edges = parsed({
        "store.py": "def save(row): ...\n",
        "app.py": """
            def work(row):
                st.save(row)

            import store as st
        """,
    })
    assert ("app.work", "store.save") in call_edges(edges)
