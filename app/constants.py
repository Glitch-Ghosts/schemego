import re

EDUCATION_LEVELS = ["Under 12th", "12th Pass", "Diploma", "Graduated", "Post Graduated", "PhD"]
SOCIAL_CATEGORIES = ["General", "OBC", "SC", "ST", "EWS"]
GENDERS = ["Male", "Female", "Other"]

STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat",
    "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh",
    "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab",
    "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh",
    "Uttarakhand", "West Bengal", "Andaman and Nicobar Islands", "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh",
    "Lakshadweep", "Puducherry",
]

# Profile facts collected at signup. Scheme rules may reference ONLY these keys for known data;
# every other key is a "dynamic" field discovered by the AI and asked later.
CORE_FIELDS = {
    "age": {"label": "Age", "type": "number", "unit": "years"},
    "annual_income": {"label": "Annual family income", "type": "number", "unit": "INR"},
    "category": {"label": "Category", "type": "select", "options": SOCIAL_CATEGORIES},
    "gender": {"label": "Gender", "type": "select", "options": GENDERS},
    "education": {"label": "Education level", "type": "select", "options": EDUCATION_LEVELS},
    "state": {"label": "State / Region", "type": "select", "options": STATES},
}

FIELD_ALIASES = {
    "income": "annual_income", "family_income": "annual_income", "annual_family_income": "annual_income",
    "caste": "category", "social_category": "category", "caste_category": "category",
    "education_level": "education", "qualification": "education", "minimum_qualification": "education",
    "state_of_residence": "state", "domicile_state": "state", "residence_state": "state",
}

# Home-screen boxes (seeded into DB). color = accent used by the UI for the card.
POPULAR_CATEGORIES = [
    {"slug": "higher-education", "name": "Higher Education", "icon": "graduation-cap", "color": "#2f6bff"},
    {"slug": "commercial-business", "name": "Commercial Business", "icon": "briefcase", "color": "#00b3ff"},
    {"slug": "decoration-business", "name": "Decoration Business", "icon": "palette", "color": "#a855f7"},
    {"slug": "agriculture", "name": "Agriculture", "icon": "sprout", "color": "#16c47f"},
    {"slug": "startups", "name": "Startups & Innovation", "icon": "rocket", "color": "#ff7a18"},
    {"slug": "women-empowerment", "name": "Women Empowerment", "icon": "heart-handshake", "color": "#ff4d8d"},
    {"slug": "skill-development", "name": "Skill Development & Jobs", "icon": "hammer", "color": "#f5c518"},
    {"slug": "housing", "name": "Housing", "icon": "home", "color": "#00c2a8"},
    {"slug": "health-insurance", "name": "Health & Insurance", "icon": "heart-pulse", "color": "#ff4757"},
    {"slug": "senior-citizens", "name": "Senior Citizens", "icon": "users", "color": "#6c5ce7"},
]

SIGNUP_STEPS = [
    {"step": 1, "title": "Personal details", "fields": ["name", "username", "email", "phone", "gender", "age", "password"]},
    {"step": 2, "title": "Family details", "fields": ["annual_income"]},
    {"step": 3, "title": "Social details", "fields": ["category", "country", "state"]},
    {"step": 4, "title": "Education details", "fields": ["education"]},
    {"step": 5, "title": "Financial details", "fields": ["annual_income"]},
    {"step": 6, "title": "Overview", "fields": []},
]

TERMS_TEXT = (
    "SchemeGo is an information service. Scheme details are gathered automatically from public web sources "
    "and may be incomplete or outdated; eligibility and 'chance' percentages are estimates, not guarantees. "
    "Always verify on the official portal before applying. We store your profile only to match schemes and "
    "send you alerts, and you can delete your account and data at any time from Help & Support."
)

FAQ = [
    {"q": "How is my 'chance to get' percentage calculated?",
     "a": "Deterministically from how comfortably your profile meets each rule, priority quotas for your category, and how competitive the scheme is."},
    {"q": "What does subscribing to a category do?",
     "a": "We save your extra answers to your profile and alert you whenever a new scheme you qualify for appears."},
    {"q": "Can I search a topic that is not on the home page?",
     "a": "Yes - any keyword (e.g. 'Event Decoration Business') becomes a temporary category with the same discovery flow."},
]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "general"


def region_key(country: str, state: str) -> str:
    return slugify(f"{country}-{state}")
