"""The domain-independent runtime core: it knows Factories, Lines, Stages, Skills and Artifacts and nothing about any domain.

It depends on the Python standard library only. Everything specific to a Factory lives in an adapter, and the
composition root is the only place that imports both. A test keeps these rules.
"""

CORE_VERSION = "0.7.19"
