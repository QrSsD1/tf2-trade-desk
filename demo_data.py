from pricing import SCRAP_PER_REF, Item, Offer, Side


DEMO_SCRAP_PER_KEY = 60 * SCRAP_PER_REF

SAPPED = Item("Splitting Headache", "Unusual", "Sapped")
GREEN_ENERGY = Item("Splitting Headache", "Unusual", "Green Energy")
ITEMS = (SAPPED, GREEN_ENERGY)

SOURCE_A = "Demo-Handel A"
SOURCE_B = "Demo-Handel B"

OFFERS = (
    Offer(SAPPED, Side.SELL, SOURCE_A, keys=11, metal_scrap=6 * SCRAP_PER_REF),
    Offer(SAPPED, Side.BUY, SOURCE_B, keys=10, metal_scrap=12 * SCRAP_PER_REF),
    Offer(SAPPED, Side.SELL, SOURCE_B, keys=10, metal_scrap=45 * SCRAP_PER_REF),
    Offer(SAPPED, Side.BUY, SOURCE_A, keys=10, metal_scrap=18 * SCRAP_PER_REF),
    Offer(GREEN_ENERGY, Side.SELL, SOURCE_A, keys=8, metal_scrap=24 * SCRAP_PER_REF),
    Offer(GREEN_ENERGY, Side.SELL, SOURCE_B, keys=8, metal_scrap=30 * SCRAP_PER_REF),
)
