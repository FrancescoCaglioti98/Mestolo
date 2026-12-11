"""Startup hooks that do not belong to an API module.

Every module in this package is imported by ``app.main.create_app`` so that the
hooks it registers with ``app.lifecycle.startup_hook`` take part in startup.
Modules in ``app.api`` may register hooks as well.
"""
