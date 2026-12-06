"""Deterministic fakes of the ports, for tests and for running without GEMINI_API_KEY (SR-06, SR-09).

Every fake records what it receives, failed calls included, and keeps its behavior mutable, so a test can make
it fail and recover between two calls.
"""
