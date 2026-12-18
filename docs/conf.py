# Configuration file for the Sphinx documentation builder.
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

import pathlib
import sys

# Read the Docs only installs docs/requirements.txt, not the packages: autodoc
# imports them straight from their source directories.
ROOT = pathlib.Path(__file__).resolve().parent.parent
for source in ("packages/gradium-api/src", "packages/gradium/src"):
    sys.path.insert(0, str(ROOT / source))

# -- Project information -----------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#project-information

project = "Gradium"
copyright = "2025, Gradium AI"
author = "Gradium AI"

# Both packages are released at the same version.
from gradium.version import __version__

version = __version__
release = __version__

# -- General configuration ---------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#general-configuration

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "sphinx.ext.intersphinx",
    "myst_parser",
]

# Generate autosummary pages
autosummary_generate = True

# Napoleon settings for Google/NumPy style docstrings
napoleon_google_style = True
napoleon_numpy_style = True
napoleon_include_init_with_doc = True
napoleon_include_private_with_doc = False
napoleon_include_special_with_doc = True
napoleon_use_admonition_for_examples = False
napoleon_use_admonition_for_notes = False
napoleon_use_admonition_for_references = False
napoleon_use_ivar = False
napoleon_use_param = True
napoleon_use_rtype = True
napoleon_preprocess_types = False
napoleon_type_aliases = None
napoleon_attr_annotations = True

# Intersphinx mapping
intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "aiohttp": ("https://docs.aiohttp.org/en/stable/", None),
    "numpy": ("https://numpy.org/doc/stable/", None),
}

# MyST parser settings
myst_enable_extensions = [
    "colon_fence",
    "deflist",
    "substitution",
]

# Configure MyST to use H1 headings as document titles
myst_heading_anchors = 3
myst_title_to_header = False

templates_path = ["_templates"]
exclude_patterns = [
    "_build",
    "Thumbs.db",
    ".DS_Store",
    "websocket_tts_description.md",
    "websocket_stt_description.md",
]

# -- Options for HTML output -------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#options-for-html-output

html_theme = "furo"
html_static_path = ["_static"]
html_title = "Gradium Python Client"

html_theme_options = {
    "light_logo": "logo-large.svg",
    "dark_logo": "logo-large.svg",
    "sidebar_hide_name": True,
    "navigation_with_keys": True,
    # Configure global toctree to show subsections only when page is active
    "globaltoc_collapse": True,
    "globaltoc_includehidden": True,
    "globaltoc_maxdepth": 3,
}

# -- Options for autodoc -----------------------------------------------------

# Each directive lists the members it documents: a `members` default would
# override the list of a directive.
autodoc_default_options = {
    "member-order": "bysource",
    "exclude-members": "__weakref__",
}

autodoc_typehints = "description"
autodoc_typehints_description_target = "documented"
