"""
mas_legislative package init.

Sets safe environment defaults as early as possible to avoid
OpenMP duplicate-runtime crashes on macOS caused by mixed wheels
loading multiple copies of libomp (e.g., faiss, numpy/scikit-learn).
"""

import os
import platform

# Mitigate macOS OpenMP duplicate runtime crash (OMP Error #15)
# Apply only on Darwin to minimize footprint elsewhere.
if platform.system() == "Darwin":
    # Allow duplicate OpenMP runtime to coexist to prevent abort.
    # This mirrors the official workaround suggested by libomp.
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    # Be conservative with threads unless user overrides.
    os.environ.setdefault("OMP_NUM_THREADS", os.getenv("OMP_NUM_THREADS", "1"))

__version__ = "0.1.0"
