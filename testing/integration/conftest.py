"""
Pytest configuration for integration tests
"""

import pytest
import sys
import os

# Add project root to path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
if project_root not in sys.path:
    sys.path.insert(0, project_root)


def pytest_configure(config):
    """Configure pytest"""
    config.addinivalue_line(
        "markers", "slow: marks tests as slow (deselect with '-m \"not slow\"')"
    )
    config.addinivalue_line(
        "markers", "e2e: marks tests as end-to-end (deselect with '-m \"not e2e\"')"
    )
    config.addinivalue_line(
        "markers", "frontend: marks tests as frontend-only"
    )
    config.addinivalue_line(
        "markers", "backend: marks tests as backend-only"
    )


def pytest_collection_modifyitems(config, items):
    """Modify test collection"""
    for item in items:
        # Mark slow tests
        if "e2e" in item.nodeid or "workflow" in item.nodeid:
            item.add_marker(pytest.mark.slow)
            item.add_marker(pytest.mark.e2e)
        
        # Mark frontend/backend tests
        if "frontend" in item.nodeid:
            item.add_marker(pytest.mark.frontend)
        if "backend" in item.nodeid:
            item.add_marker(pytest.mark.backend)

