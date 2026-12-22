import os

# The program version: shown in the window title and the report headers, and
# read by pyproject.toml for the package metadata.
__version__ = "1.0"

# Some conda numpy builds use Intel MKL, whose default OpenMP threading layer
# crashes on load on some Windows machines (fatal exception 0xc06d007f inside
# any matrix product, e.g. when matplotlib draws). The sequential layer is
# stable and fast enough here. A value set by the user is kept.
os.environ.setdefault("MKL_THREADING_LAYER", "SEQUENTIAL")
