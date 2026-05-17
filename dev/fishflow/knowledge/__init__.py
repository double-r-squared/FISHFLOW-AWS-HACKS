"""Knowledge base loaders.

Loads the namespaced knowledge artifacts (base/, templates/, species/,
shared_hydraulics/) from disk into structured Python objects ready for
prompt substitution.

The namespace structure is documented in
project_knowledge_organization.md and visualized in
docs/diagrams/knowledge_base.svg.
"""

from fishflow.knowledge.loader import (
    BaseKnowledge,
    KnowledgeLoader,
    SpeciesKnowledge,
    TemplateKnowledge,
)

__all__ = ["KnowledgeLoader", "BaseKnowledge", "TemplateKnowledge", "SpeciesKnowledge"]
