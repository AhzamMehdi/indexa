from indexa.audit.models import Issue
from indexa.audit.registry import rule

GALLERY = "https://developers.google.com/search/docs/appearance/structured-data/search-gallery"

# Properties Google documents as *required* for each rich result type. Only
# required properties are checked: recommended ones are matters of judgement.
# Each entry: (all of these, groups where at least one must be present).
LOCAL_BUSINESS_TYPES = {
    "LocalBusiness", "AnimalShelter", "AutomotiveBusiness", "ChildCare", "Dentist", "DryCleaningOrLaundry",
    "EmergencyService", "EmploymentAgency", "EntertainmentBusiness", "FinancialService", "FoodEstablishment",
    "GovernmentOffice", "HealthAndBeautyBusiness", "HomeAndConstructionBusiness", "InternetCafe", "LegalService",
    "Library", "LodgingBusiness", "MedicalBusiness", "ProfessionalService", "RadioStation", "RealEstateAgent",
    "RecyclingCenter", "SelfStorage", "ShoppingCenter", "SportsActivityLocation", "Store", "TelevisionStation",
    "TouristInformationCenter", "TravelAgency", "Restaurant", "Bakery", "CafeOrCoffeeShop", "Hotel",
    "ClothingStore", "ElectronicsStore", "GroceryStore", "Physician",
}
REQUIRED: dict[str, tuple[tuple[str, ...], tuple[tuple[str, ...], ...]]] = {
    "Product": (("name",), (("offers", "review", "aggregateRating"),)),
    "Recipe": (("name", "image"), ()),
    "Event": (("name", "startDate", "location"), ()),
    "LocalBusiness": (("name", "address"), ()),
    "FAQPage": (("mainEntity",), ()),
    "BreadcrumbList": (("itemListElement",), ()),
    "VideoObject": (("name", "thumbnailUrl", "uploadDate"), ()),
}
IDENTITY_TYPES = {"Organization", "Corporation", "NGO", "OnlineBusiness", "OnlineStore", "Person", "WebSite"}
IDENTITY_TYPES |= LOCAL_BUSINESS_TYPES


def short_type(value: str) -> str:
    """'https://schema.org/Product' or 'schema:Product' -> 'Product'."""
    return value.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1]


def _present(node: dict, prop: str) -> bool:
    value = node.get(prop)
    return value not in (None, "", [], {})


def _entities(node):
    """Yield every dict that declares an @type, depth first."""
    if isinstance(node, list):
        for item in node:
            yield from _entities(item)
    elif isinstance(node, dict):
        if "@type" in node:
            yield node
        for child in node.values():
            if isinstance(child, (dict, list)):
                yield from _entities(child)


def _types(entity: dict) -> list[str]:
    value = entity.get("@type")
    values = value if isinstance(value, list) else [value]
    return [short_type(v) for v in values if isinstance(v, str)]


def missing_required_properties(data) -> list[tuple[str, str]]:
    """(type, property) pairs for Google-required properties missing anywhere in a JSON-LD value."""
    missing: list[tuple[str, str]] = []
    for entity in _entities(data):
        for schema_type in _types(entity):
            key = "LocalBusiness" if schema_type in LOCAL_BUSINESS_TYPES else schema_type
            if key not in REQUIRED:
                continue
            required, any_of = REQUIRED[key]
            props = [p for p in required if not _present(entity, p)]
            props += [" or ".join(group) for group in any_of if not any(_present(entity, p) for p in group)]
            missing.extend((schema_type, prop) for prop in props)
    return missing


def has_schema_context(data) -> bool:
    tops = data if isinstance(data, list) else [data]
    return all(not isinstance(top, dict) or "schema.org" in str(top.get("@context", "")) for top in tops)


@rule(
    id="structured-data.jsonld.invalid",
    title="JSON-LD block is not valid JSON",
    category="structured-data",
    severity="error",
    description="A <script type=\"application/ld+json\"> block could not be parsed, so search engines and AI "
    "systems ignore all of it.",
    recommendation="Fix the JSON syntax (commonly trailing commas, unescaped quotes or HTML comments) and "
    "validate it with a structured data testing tool.",
    references=(GALLERY,),
)
def _(ctx):
    for page in ctx.html_pages():
        for index, block in enumerate(page.data.jsonld):
            if block.error:
                yield Issue(
                    f"JSON-LD block {index + 1} is invalid: {block.error}.",
                    url=page.url,
                    evidence={"block": index + 1, "error": block.error, "snippet": block.snippet[:200]},
                )


@rule(
    id="structured-data.jsonld.missing_context",
    title="JSON-LD block has no schema.org @context",
    category="structured-data",
    severity="warning",
    description="A JSON-LD object without an @context pointing to schema.org is not interpreted as schema.org "
    "vocabulary.",
    recommendation="Add \"@context\": \"https://schema.org\" to the top-level object.",
)
def _(ctx):
    for page in ctx.html_pages():
        for index, block in enumerate(page.data.jsonld):
            if block.error:
                continue
            tops = block.data if isinstance(block.data, list) else [block.data]
            for top in tops:
                if isinstance(top, dict) and "schema.org" not in str(top.get("@context", "")):
                    yield Issue(
                        f"JSON-LD block {index + 1} has no schema.org @context.",
                        url=page.url,
                        evidence={"block": index + 1, "type": _types(top)},
                    )
                    break


@rule(
    id="structured-data.required_property",
    title="Structured data is missing a required property",
    category="structured-data",
    severity="warning",
    description="Google documents these properties as required for the rich result type; without them the "
    "markup is not eligible for that rich result.",
    recommendation="Add the missing property with an accurate value taken from the page content.",
    references=(GALLERY,),
)
def _(ctx):
    for page in ctx.html_pages():
        seen: set[tuple[str, str]] = set()
        for block in page.data.jsonld:
            if block.error:
                continue
            for schema_type, prop in missing_required_properties(block.data):
                if (schema_type, prop) in seen:
                    continue
                seen.add((schema_type, prop))
                yield Issue(
                    f"{schema_type} is missing required property '{prop}'.",
                    url=page.url,
                    evidence={"type": schema_type, "property": prop},
                )


@rule(
    id="structured-data.none",
    title="Page has no structured data",
    category="structured-data",
    severity="notice",
    description="The page has no JSON-LD or microdata. Structured data states facts about the page (what it "
    "is, who publishes it, prices, dates) in a form machines can read without guessing.",
    recommendation="Add JSON-LD describing the page's main entity, such as Article, Product, Recipe, "
    "LocalBusiness or FAQPage.",
    references=(GALLERY,),
)
def _(ctx):
    for page in ctx.indexable_pages():
        if not page.data.jsonld and not page.data.has_microdata:
            yield Issue("No JSON-LD or microdata.", url=page.url)


@rule(
    id="structured-data.identity_missing",
    title="Home page does not describe who runs the site",
    category="structured-data",
    severity="notice",
    description="The home page has no Organization, LocalBusiness, Person or WebSite structured data. These "
    "entities state your brand name, logo, contact details and official profiles explicitly, which helps "
    "search engines and AI systems describe your brand consistently.",
    recommendation="Add Organization (or LocalBusiness) JSON-LD to the home page with name, url, logo and "
    "sameAs links to your official profiles.",
    references=("https://developers.google.com/search/docs/appearance/structured-data/organization",),
)
def _(ctx):
    home = ctx.home
    if home is None or not home.is_html_ok:
        return
    types = {short_type(t) for t in home.data.schema_types}
    if not types & IDENTITY_TYPES:
        yield Issue(
            "No Organization, LocalBusiness, Person or WebSite entity on the home page.",
            url=home.url,
            evidence={"types_found": sorted(types)},
        )
