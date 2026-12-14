"""Decision wording and conservative source cues for the SRS category registry."""

import re
from dataclasses import dataclass
from .feature_rules import CAPABILITY_CUE, IMPLEMENTATION_CUE

CONTENT_MATERIAL = (
    r"(?:(?:all|the|our|product|brand|website|launch|marketing)\s+)*"
    r"(?:copy|content|text|images|photos|photographs|graphics|logos|assets)\b"
)


@dataclass(frozen=True)
class DecisionRule:
    title: str
    question: str
    conflict_question: str
    cue: re.Pattern[str]
    critical: bool = False


def rule(title: str, question: str, conflict: str, cue: str, *, critical: bool = False) -> DecisionRule:
    return DecisionRule(title, question, conflict, re.compile(cue, re.IGNORECASE), critical)


DECISIONS = {
    "project_objective": rule(
        "Project objective", "What outcome should this project achieve?",
        "Which project objective should take precedence?",
        r"\b(?:goal|objective|purpose|aim|build|create|develop)\b",
    ),
    "scope": rule(
        "Scope boundaries", "What is in scope for the first release, and what should be excluded?",
        "Which scope boundaries should apply to the first release?",
        r"\b(?:in scope|out of scope|scope|project includes|first release|phase one|MVP|exclude|only include)\b",
        critical=True,
    ),
    "deliverables": rule(
        "Deliverables", "What deliverables should be handed over at completion?",
        "Which deliverables should be included in the handover?",
        r"\b(?:deliverables?|handover|hand over|source code|documentation|deliver (?:a|an|the)\b|"
        r"build (?:a|an|the)\b|CSV report|website|portal|mobile app|application)\b",
    ),
    "required_pages": rule(
        "Required pages", "Which pages should the website include?",
        "Which page list should the website use?",
        r"\b(?:page list|site map|sitemap|pages|home page|contact page|about page|navigation bar containing)\b",
    ),
    "core_functionality": rule(
        "Core functionality", "What must users be able to do in the first release?",
        "Which behavior should the feature support?",
        r"\b(?:features?|functionality|users? (?:can|must|should)|log in|filter|search|export|"
        r"approve|track|manage|generate|book|upload|download|register|reporting|sign in)\b"
        rf"|{CAPABILITY_CUE}",
    ),
    "payment_functionality": rule(
        "Payment functionality", "Which payment methods and checkout behavior are required?",
        "Which payment methods and checkout behavior should apply?",
        r"\b(?:online payments?|accept payments?|payment methods?|card payments?|"
        r"pay online|pay by card|checkout)\b",
    ),
    "payment_provider": rule(
        "Payment provider", "Which payment provider should the checkout use?",
        "Which payment provider should be used?",
        r"\b(?:payment (?:provider|gateway|processor|service)|checkout (?:provider|gateway)|Stripe|PayPal|Razorpay|Adyen|Braintree|Square)\b",
        critical=True,
    ),
    "design_expectations": rule(
        "Design expectations", "What design reference, style, or accessibility target should the interface follow?",
        "Which design direction or accessibility target should apply?",
        r"\b(?:design|style|modern|responsive|accessible|accessibility|WCAG|layout|branding|"
        r"color|colour|wireframe|mockup)\b",
    ),
    "constraints_or_integrations": rule(
        "Technical constraints and integrations", "Which systems or technical constraints must the project support?",
        "Which integration or technical constraint should apply?",
        r"\b(?:integrat\w*|API|SSO|single sign-on|hosting|compliance|ERP|CRM|"
        r"data residency|technology stack|database|platform constraint)\b"
        rf"|{IMPLEMENTATION_CUE}",
        critical=True,
    ),
    "delivery_deadline": rule(
        "Delivery deadline", "What is the required delivery date?",
        "What delivery date should take precedence over the earlier dates?",
        r"\b(?:deadline|due|deliver(?:y)? (?:by|on|before)|launch (?:by|on|before)|ASAP|go live|ship by)\b",
        critical=True,
    ),
    "budget": rule(
        "Project budget", "What budget amount or range and currency should we plan for?",
        "Which budget amount or range and currency should replace the earlier figures?",
        r"\b(?:budget|spending cap|cost cap|funding limit|cost limit|USD|INR|EUR|GBP|CAD|AUD)\b|"
        r"[$\u20b9\u20ac\u00a3]\s*\d",
    ),
    "responsibility_owner": rule(
        "Project responsibilities", "Who will handle the work and give final approval?",
        "Who should own the responsibility in question?",
        r"\b(?:responsib\w*|approval|approves?|sign[s ]?off|owner|point of contact|"
        r"(?:client|team) (?:will|must) (?:provide|supply|review))\b",
    ),
    "content_owner": rule(
        "Content ownership", "Who will supply the text, images, and other content needed for launch?",
        "Who should supply and approve the launch content?",
        rf"\b(?:content owner|(?:supply|provide|providing|write|approve)\s+{CONTENT_MATERIAL}|"
        rf"{CONTENT_MATERIAL}\s+(?:(?:will|must) be )?(?:provided|supplied|written) by\b)",
    ),
    "acceptance_criteria": rule(
        "Acceptance criteria", "What checks or outcomes should determine acceptance?",
        "Which acceptance criteria should be used for sign-off?",
        r"\b(?:acceptance criteria|acceptance test|considered complete|success criteria|"
        r"accept(?:ed)? (?:when|if|once)|completion criteria|definition of done)\b",
        critical=True,
    ),
}
