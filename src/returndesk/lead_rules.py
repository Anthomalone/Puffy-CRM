"""Lead scoring rules L1, L2 and L5 (data/lead-rules.md). Plain code: the model never sets a score.

score_lead() adds up the points from the source (L1) and the visitor's actions (L2), adds the chat points
(L3 and L4, given by code from F12 onwards; 0 until then), limits the total to 1 to 10 and gives the tier (L5).
"""
from dataclasses import dataclass, field

from .leads import Lead

# L1: where the lead came from. Weights live here and nowhere else.
SOURCE_POINTS = {"google_ads": 2, "affiliate": 2, "meta_ads": 1, "email": 1, "organic": 1, "direct": 1,
                 "referral": 1, "unknown": 0}
SOURCE_LABEL = {"google_ads": "Google Ads", "affiliate": "Affiliate", "meta_ads": "Meta ads", "email": "Email",
                "organic": "Organic search", "direct": "Direct", "referral": "Referral", "unknown": "Unknown source"}

# L2: what the visitor did.
ACTION_POINTS = [("cart_added", "Added a mattress to the cart", 3),
                 ("quiz_completed", "Completed the quiz", 2),
                 ("checkout_started", "Started checkout", 2),
                 ("callback_requested", "Asked for a call-back", 2),
                 ("comparison_viewed", "Viewed the comparison page", 1),
                 ("financing_viewed", "Viewed the financing page", 1)]
VIEWS_SOME, VIEWS_MANY = 2, 5  # 1 point at 2 or more product pages, 1 more at 5 or more

# L5: the score and the tiers.
MIN_SCORE, MAX_SCORE = 1, 10
TIERS = [(7, "hot"), (4, "warm"), (MIN_SCORE, "cold")]  # lowest score for each tier


@dataclass(frozen=True)
class Points:
    rule: str  # "L1", "L2", "L3"
    label: str
    points: int


@dataclass
class LeadScore:
    submission_id: str
    lead_id: str
    score: int
    tier: str
    points: list = field(default_factory=list)
    flags: list = field(default_factory=list)  # for example "review" (from F12)

    @property
    def reasons(self) -> list:
        given = sorted((p for p in self.points if p.points), key=lambda p: -p.points)
        return [f"{p.label} +{p.points}" for p in given]


def l1_source(lead: Lead) -> Points:
    """L1: points for the traffic source; an unknown or unexpected source gives 0."""
    source = lead.source if lead.source in SOURCE_POINTS else "unknown"
    return Points("L1", SOURCE_LABEL[source], SOURCE_POINTS[source])


def l2_actions(lead: Lead) -> list:
    """L2: points for each action the visitor took."""
    out = [Points("L2", label, pts) for name, label, pts in ACTION_POINTS if getattr(lead, name)]
    if lead.product_page_views >= VIEWS_SOME:
        out.append(Points("L2", f"Viewed {lead.product_page_views} product pages", 1))
    if lead.product_page_views >= VIEWS_MANY:
        out.append(Points("L2", "Viewed 5 or more product pages", 1))
    return out


def l5_limit(total: int) -> int:
    """L5: the score is the total, kept between 1 and 10."""
    return max(MIN_SCORE, min(MAX_SCORE, total))


def l5_tier(score: int) -> str:
    """L5: 1-3 cold, 4-6 warm, 7-10 hot."""
    return next(name for lowest, name in TIERS if score >= lowest)


def score_lead(lead: Lead, chat_points: list = None, flags: list = None) -> LeadScore:
    points = [l1_source(lead)] + l2_actions(lead) + list(chat_points or [])
    score = l5_limit(sum(p.points for p in points))
    return LeadScore(lead.submission_id, lead.lead_id, score, l5_tier(score), points, list(flags or []))
