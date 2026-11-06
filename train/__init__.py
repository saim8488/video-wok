"""Training scaffolding for the text-only editing policy.

Nothing in this package has been run on real data or a GPU yet. Configuration,
dataset validation, reward wiring and best-of-N selection are CPU-testable;
GRPO/SFT model loading and training require the optional stack in
requirements-train.txt.
"""
