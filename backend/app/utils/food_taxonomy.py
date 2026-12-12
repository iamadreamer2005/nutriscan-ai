"""Small food-taxonomy helpers shared by the product normaliser and scoring.

Beverage detection is deliberately conservative: Open Food Facts category lists
are hierarchical and start with umbrella tags such as
``en:plant-based-foods-and-beverages``. A naive substring match would classify
noodles as a drink and apply the wrong (beverage) scoring table.
"""
from __future__ import annotations

# Categories that are unambiguously beverages on their own.
_BEVERAGE_EXACT = {
    "beverage",
    "beverages",
    "drink",
    "drinks",
    "water",
    "waters",
    "drinking water",
    "juice",
    "juices",
    "fruit juice",
    "fruit juices",
    "soda",
    "sodas",
    "cola",
    "colas",
    "soft drink",
    "soft drinks",
    "energy drink",
    "energy drinks",
    "sports drink",
    "sports drinks",
    "carbonated drink",
    "carbonated drinks",
    "non alcoholic beverage",
    "non alcoholic beverages",
    "tea",
    "teas",
    "coffee",
    "coffees",
    "lemonade",
    "lemonades",
    "smoothies",
    "milkshakes",
    "nectars",
    "plant based beverages",
    "plant based drinks",
}

# Final word of a category name that implies a drink ("fruit juices", "sodas").
_BEVERAGE_TAILS = {
    "beverage",
    "beverages",
    "drink",
    "drinks",
    "water",
    "waters",
    "juice",
    "juices",
    "soda",
    "sodas",
    "cola",
    "colas",
    "lemonade",
    "lemonades",
    "smoothies",
    "milkshakes",
    "nectars",
}


def normalize_category(name: object) -> str:
    """Lower-case a category, dropping the language prefix and separators."""
    if not isinstance(name, str):
        return ""
    text = name.strip().lower()
    if text.startswith("en:"):
        text = text[3:]
    text = text.replace("-", " ").replace("_", " ")
    return " ".join(text.split())


def categories_indicate_beverage(categories: list | None) -> bool:
    """Return True only when a category clearly describes a drink."""
    for raw in categories or []:
        name = normalize_category(raw)
        if not name:
            continue
        # Umbrella tags ("plant-based foods and beverages") describe a whole
        # supermarket aisle, not this product.
        if " and " in name:
            continue
        if name in _BEVERAGE_EXACT:
            return True
        last_word = name.split()[-1]
        if last_word in _BEVERAGE_TAILS:
            return True
    return False
