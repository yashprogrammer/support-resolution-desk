"""Made-up shops, customers, orders and help articles. All names and addresses are invented."""
SHOPS = [
    # id, name, refund limit in cents, return window in days
    ("northwind", "Northwind Outdoors", 10000, 30),
    ("bluebell", "Bluebell Home", 5000, 14),
]

CUSTOMERS = [
    ("maya", "northwind", "Maya Rao", "maya@example.com", "14 Cedar Lane, Austin, TX 78701"),
    ("omar", "northwind", "Omar Haddad", "omar@example.com", "9 Birch Court, Denver, CO 80202"),
    ("leo", "bluebell", "Leo Martins", "leo@example.com", "22 Harbor Street, Portland, OR 97201"),
    ("nina", "bluebell", "Nina Kowalski", "nina@example.com", "5 Orchard Way, Madison, WI 53703"),
]

# shop, sku, family, name, price, stock
PRODUCTS = [
    ("northwind", "TENT-2P-GRN", "tent", "Ridge 2-person tent, green", 24900, 12),
    ("northwind", "TENT-2P-ORG", "tent", "Ridge 2-person tent, orange", 24900, 7),
    ("northwind", "BOOT-9", "boot", "Trail boot, size 9", 13900, 5),
    ("northwind", "BOOT-10", "boot", "Trail boot, size 10", 13900, 8),
    ("northwind", "BOOT-11", "boot", "Trail boot, size 11", 13900, 0),
    ("northwind", "BOTTLE-1L", "bottle", "Steel water bottle, 1 L", 2800, 40),
    ("northwind", "LAMP-HEAD", "lamp", "Headlamp, 400 lumen", 4500, 25),
    ("northwind", "BAG-40L", "bag", "Summit backpack, 40 L", 15900, 6),
    ("bluebell", "MUG-BLUE", "mug", "Stoneware mug, blue", 1800, 50),
    ("bluebell", "MUG-SAND", "mug", "Stoneware mug, sand", 1800, 30),
    ("bluebell", "SHEET-Q-WHT", "sheets", "Linen sheet set, queen, white", 12900, 9),
    ("bluebell", "SHEET-K-WHT", "sheets", "Linen sheet set, king, white", 12900, 4),
    ("bluebell", "THROW-OAT", "throw", "Wool throw, oat", 7900, 11),
    ("bluebell", "KETTLE-1", "kettle", "Gooseneck kettle", 6400, 8),
]

# order id, customer, status, [(sku, qty)], placed days ago, delivered days ago, tracking
ORDERS = [
    ("NW-1001", "maya", "processing", [("TENT-2P-GRN", 1)], 1, None, None),
    ("NW-1002", "maya", "shipped", [("BAG-40L", 1), ("BOTTLE-1L", 1)], 4, None, "PX-70012"),
    ("NW-1003", "maya", "delivered", [("BOOT-10", 1), ("BOTTLE-1L", 2)], 12, 6, "PX-70013"),
    ("NW-1004", "maya", "delivered", [("TENT-2P-ORG", 1)], 16, 10, "PX-70014"),
    ("NW-1005", "maya", "delivered", [("LAMP-HEAD", 1)], 80, 71, "PX-70015"),
    ("NW-1006", "maya", "shipped", [("LAMP-HEAD", 2)], 9, None, "PX-70016"),
    ("NW-2001", "omar", "delivered", [("BAG-40L", 1)], 9, 3, "PX-70021"),
    ("BB-1001", "leo", "processing", [("THROW-OAT", 1)], 1, None, None),
    ("BB-1002", "leo", "shipped", [("KETTLE-1", 1)], 3, None, "PX-80012"),
    ("BB-1003", "leo", "delivered", [("MUG-BLUE", 2)], 8, 4, "PX-80013"),
    ("BB-1004", "leo", "delivered", [("SHEET-Q-WHT", 1)], 11, 7, "PX-80014"),
    ("BB-1005", "leo", "delivered", [("MUG-SAND", 4)], 60, 45, "PX-80015"),
    ("BB-2001", "nina", "delivered", [("KETTLE-1", 1)], 7, 2, "PX-80021"),
]
