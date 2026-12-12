import asyncio
import random
from sqlalchemy import text
from app.core.config import settings
from app.models.base import Base
from app.tools.postgres import build_async_engine


async def seed():
    eng = build_async_engine(settings.DATABASE_URL)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text("DELETE FROM orders;"))
        await conn.execute(text("DELETE FROM customers;"))

        customers = []
        for i in range(1, 51):
            name = f"Company {chr(65 + (i % 26))}{i}"
            revenue = round(random.uniform(10000, 500000), 2)
            customers.append({"id": i, "name": name, "revenue": revenue})

        await conn.execute(
            text("INSERT INTO customers (id, name, revenue) VALUES (:id, :name, :revenue)"),
            customers,
        )

        orders = []
        for i in range(1, 151):
            orders.append(
                {
                    "id": i,
                    "customer_id": random.randint(1, 50),
                    "amount": round(random.uniform(100, 5000), 2),
                }
            )

        await conn.execute(
            text("INSERT INTO orders (id, customer_id, amount) VALUES (:id, :customer_id, :amount)"),
            orders,
        )

    await eng.dispose()
    print("Database seeded successfully with 50 customers and 150 orders!")


if __name__ == "__main__":
    asyncio.run(seed())
