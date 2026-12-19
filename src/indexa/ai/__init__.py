"""Connections to AI providers and other keyed services.

Keys are stored in the operating system's credential store (Windows
Credential Manager, macOS Keychain, Secret Service on Linux) through
``keyring``, or read from environment variables. They are never written to
Indexa's own files, never logged and never sent to the browser.
"""
