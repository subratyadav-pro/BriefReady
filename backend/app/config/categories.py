from dataclasses import dataclass
from enum import StrEnum


class Category(StrEnum):
    OBJECTIVE_SCOPE = "objective_scope"
    DELIVERABLES = "deliverables"
    FUNCTIONAL_FEATURES = "functional_features"
    DESIGN_UX = "design_ux"
    CONSTRAINTS_INTEGRATIONS = "constraints_integrations"
    TIMELINE = "timeline"
    BUDGET = "budget"
    RESPONSIBILITIES_CONTENT = "responsibilities_content"
    ACCEPTANCE_CRITERIA = "acceptance_criteria"


@dataclass(frozen=True)
class ProjectContext:
    has_user_interface: bool = False
    has_constraints_or_integrations: bool = False
    is_commerce: bool = False
    budget_relevant: bool = False
    needs_content: bool = False
    needs_page_list: bool = False


@dataclass(frozen=True)
class CategoryRule:
    category: Category
    required_decisions: tuple[str, ...]
    reason: str

    @property
    def applicable(self) -> bool:
        return bool(self.required_decisions)


def category_rules(context: ProjectContext) -> tuple[CategoryRule, ...]:
    features = ("core_functionality",)
    if context.is_commerce:
        features += ("payment_functionality",)

    integrations = ()
    if context.has_constraints_or_integrations:
        integrations += ("constraints_or_integrations",)
    if context.is_commerce:
        integrations += ("payment_provider",)

    deliverables = ("deliverables", "required_pages") if context.needs_page_list else ("deliverables",)

    responsibilities = ("responsibility_owner",)
    if context.needs_content:
        responsibilities += ("content_owner",)

    return (
        CategoryRule(Category.OBJECTIVE_SCOPE, ("project_objective", "scope"), "Define the project objective and boundaries."),
        CategoryRule(Category.DELIVERABLES, deliverables, "Define the work to hand over."),
        CategoryRule(Category.FUNCTIONAL_FEATURES, features, "Define what the deliverable needs to do."),
        CategoryRule(Category.DESIGN_UX, ("design_expectations",) if context.has_user_interface else (),
                     "The project has a user interface." if context.has_user_interface else "No user interface is in scope."),
        CategoryRule(Category.CONSTRAINTS_INTEGRATIONS, integrations,
                     "The project has constraints or integrations to specify." if integrations else "No constraints or integrations were identified."),
        CategoryRule(Category.TIMELINE, ("delivery_deadline",), "Define when delivery is due."),
        CategoryRule(Category.BUDGET, ("budget",) if context.budget_relevant else (),
                     "Budget is relevant to this project." if context.budget_relevant else "Budget was not identified as relevant."),
        CategoryRule(Category.RESPONSIBILITIES_CONTENT, responsibilities, "Assign responsibility for project inputs and work."),
        CategoryRule(Category.ACCEPTANCE_CRITERIA, ("acceptance_criteria",), "Define how completion will be accepted."),
    )
