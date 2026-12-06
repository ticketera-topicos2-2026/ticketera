"""Errors raised when a value object would break an invariant of the domain model (design, Domain Model).

No message carries the rejected value: a preference text may hold whatever a CLIENT wrote (RL-08).
"""


class DomainError(Exception):
    """Base error for every recommendation domain rule violation."""


class InvalidPreferenceText(DomainError):
    """Raised for a preference text with no characters, or more than 200, after trimming."""


class InvalidRecommendationList(DomainError):
    """Raised for a recommendation list with more than 5 recommendations or an event more than once."""


class InvalidCatalogEvent(DomainError):
    """Raised for a catalog event whose start time has no time zone."""
